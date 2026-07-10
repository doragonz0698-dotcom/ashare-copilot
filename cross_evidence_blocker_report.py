import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

import yaml

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.md"
BLOCKER_REPORT_VERSION = "2026-07-05-cross-evidence-blockers-v1"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    plan_path = resolve_plan_path(args)
    plan = load_json(plan_path)
    rows = [build_row(item) for item in list_value(plan.get("items")) if isinstance(item, dict)]
    rows = [row for row in rows if row.get("code")]
    output = {
        "version": BLOCKER_REPORT_VERSION,
        "generated_at": china_now_iso(),
        "generated_at_text": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "source_plan": str(plan_path),
        "target_date": args.date or plan_path.stem,
        "summary": summarize_rows(rows),
        "rows": rows,
        "policy": {
            "read_only": True,
            "does_not_change_plan": True,
            "does_not_call_ai": True,
            "does_not_query_qmt_account": True,
            "does_not_create_activity_evidence": True,
            "purpose": "Expose unresolved evidence pairs behind buy, take-profit/T, and downside-risk lines.",
        },
    }
    write_yaml(args.output, output)
    write_text(args.markdown, render_markdown(output))
    summary = output["summary"]
    print("cross evidence blocker report written: {}".format(args.output))
    print("rows={} unresolved={} missing={} needs_review={}".format(
        summary.get("row_count", 0),
        summary.get("rows_with_unresolved", 0),
        summary.get("missing_pair_count", 0),
        summary.get("needs_ai_review_pair_count", 0),
    ))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build cross-evidence blocker report from frozen holding plan")
    parser.add_argument("--date", default="")
    parser.add_argument("--plan", default="")
    parser.add_argument("--holding-plan-dir", default=str(DEFAULT_HOLDING_PLAN_DIR))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN))
    return parser.parse_args()


def resolve_plan_path(args):
    # type: (argparse.Namespace) -> Path
    if args.plan:
        return Path(args.plan)
    plan_dir = Path(args.holding_plan_dir)
    if args.date:
        return plan_dir / "{}.json".format(args.date)
    candidates = sorted(plan_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in candidates:
        if not path.name.endswith(".draft.json"):
            return path
    raise RuntimeError("No holding-plan JSON found in {}".format(plan_dir))


def load_json(path):
    # type: (Path) -> Dict[str, Any]
    if not path.exists() or not path.is_file():
        raise RuntimeError("Holding-plan JSON not found: {}".format(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def build_row(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    evidence = dict_value(item.get("decision_evidence"))
    matrix = dict_value(item.get("pairwise_cross_evidence_matrix") or evidence.get("pairwise_cross_evidence_matrix"))
    blockers = []
    for row in list_value(matrix.get("rows")):
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "missing")
        if status in ("missing", "needs_ai_review", "conflict"):
            blockers.append(compact_pairwise_blocker(row))
    if not blockers:
        for check in list_value(evidence.get("cross_evidence_checks")):
            if not isinstance(check, dict):
                continue
            status = str(check.get("status") or "missing")
            if status in ("missing", "needs_ai_review", "conflict"):
                blockers.append(compact_cross_check_blocker(check))
    point_basis = dict_value(item.get("point_basis"))
    priority = item.get("evidence_priority_status")
    priority_text = short(priority.get("text"), 260) if isinstance(priority, dict) else short(priority, 260)
    return {
        "code": short(item.get("code"), 20),
        "name": short(item.get("name"), 60),
        "role": short(item.get("role") or item.get("plan_layer") or item.get("source"), 80),
        "rank": item.get("rank") or item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "plan_reason": short(item.get("plan_reason") or item.get("formation_reason") or "", 260),
        "evidence_priority_text": priority_text,
        "point_basis_summary": short(point_basis.get("summary") or point_basis.get("basis_summary") or "", 260),
        "unresolved_pair_count": len(blockers),
        "unresolved_pairs": blockers,
        "next_actions": build_next_actions(blockers),
    }


def compact_pairwise_blocker(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "priority": row.get("priority"),
        "key": short(row.get("key"), 80),
        "status": short(row.get("status") or "missing", 40),
        "comparison_type": short(row.get("comparison_type"), 100),
        "left_family": short(row.get("left_family"), 80),
        "right_family": short(row.get("right_family"), 80),
        "finding": short(row.get("finding"), 260),
        "decision_effect": short(row.get("decision_effect"), 180),
        "missing_policy": short(row.get("missing_policy"), 180),
        "postmarket_review_focus": short(row.get("postmarket_review_focus"), 180),
    }


def compact_cross_check_blocker(check):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "priority": check.get("priority"),
        "key": short(check.get("key"), 80),
        "status": short(check.get("status") or "missing", 40),
        "comparison_type": short(check.get("label"), 100),
        "finding": short(check.get("finding"), 260),
        "decision_effect": "",
        "missing_policy": "",
        "postmarket_review_focus": "",
    }


def build_next_actions(blockers):
    # type: (List[Dict[str, Any]]) -> List[str]
    keys = set(str(item.get("key") or "") for item in blockers)
    actions = []
    if "activity_vs_position_plan" in keys:
        actions.append("Wait for confirmed read-only QMT activity snapshot/archive before trusting sellable quantity or execution-history assumptions.")
    if "review_memory_vs_selection" in keys:
        actions.append("Run official AI postmarket review after the target session closes before allowing learning memory to affect ranking.")
    if "company_event_vs_price" in keys:
        actions.append("Verify company report/event evidence against the specific buy, take-profit/T, and downside-risk price lines.")
    if "sector_market_vs_stock" in keys:
        actions.append("Compare the stock move with sector/index/ETF structure before treating the row as high conviction.")
    if "price_move_vs_news" in keys or "news_vs_price_level" in keys:
        actions.append("Check whether news/macro/risk explains the price move or whether the move is price-only noise.")
    if not actions and blockers:
        actions.append("Keep unresolved pairs in manual/AI review before using point lines.")
    return actions


def summarize_rows(rows):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    status_counts = {"missing": 0, "needs_ai_review": 0, "conflict": 0}
    key_counts = {}
    for row in rows:
        for blocker in list_value(row.get("unresolved_pairs")):
            status = str(blocker.get("status") or "missing")
            if status in status_counts:
                status_counts[status] += 1
            key = str(blocker.get("key") or "unknown")
            key_counts[key] = int(key_counts.get(key, 0)) + 1
    return {
        "row_count": len(rows),
        "core_row_count": len([row for row in rows if row.get("plan_core")]),
        "rows_with_unresolved": len([row for row in rows if row.get("unresolved_pair_count")]),
        "missing_pair_count": status_counts["missing"],
        "needs_ai_review_pair_count": status_counts["needs_ai_review"],
        "conflict_pair_count": status_counts["conflict"],
        "unresolved_key_counts": key_counts,
        "activity_blocker_rows": key_counts.get("activity_vs_position_plan", 0),
        "learning_blocker_rows": key_counts.get("review_memory_vs_selection", 0),
        "company_blocker_rows": key_counts.get("company_event_vs_price", 0),
        "sector_blocker_rows": key_counts.get("sector_market_vs_stock", 0),
    }


def render_markdown(output):
    # type: (Dict[str, Any]) -> str
    summary = dict_value(output.get("summary"))
    lines = [
        "# Cross-Evidence Blocker Report",
        "",
        "- Generated: `{}` ({})".format(output.get("generated_at_text") or output.get("generated_at"), CHINA_TIME_LABEL),
        "- Source plan: `{}`".format(output.get("source_plan") or ""),
        "- Rows: `{}`; core `{}`; rows with unresolved `{}`".format(summary.get("row_count", 0), summary.get("core_row_count", 0), summary.get("rows_with_unresolved", 0)),
        "- Missing pairs: `{}`; needs review: `{}`; conflicts: `{}`".format(summary.get("missing_pair_count", 0), summary.get("needs_ai_review_pair_count", 0), summary.get("conflict_pair_count", 0)),
        "",
        "## Top Rows",
        "",
    ]
    for row in list_value(output.get("rows"))[:20]:
        if not row.get("unresolved_pairs"):
            continue
        lines.append("- `{}` {}: unresolved `{}`; priority `{}`".format(row.get("code") or "", row.get("name") or "", row.get("unresolved_pair_count") or 0, row.get("evidence_priority_text") or "--"))
        for blocker in list_value(row.get("unresolved_pairs"))[:4]:
            lines.append("  - P{} `{}` `{}`: {}".format(blocker.get("priority") or "", blocker.get("key") or "", blocker.get("status") or "", blocker.get("finding") or blocker.get("missing_policy") or ""))
        for action in list_value(row.get("next_actions"))[:3]:
            lines.append("  - Next: {}".format(action))
    lines.extend(["", "## Boundary", "", "Read-only report. It exposes why point lines remain manual-review items; it does not change the plan, call AI, query QMT accounts, or create activity evidence.", ""])
    return "\n".join(lines)


def write_yaml(path, data):
    # type: (Any, Dict[str, Any]) -> None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def write_text(path, text):
    # type: (Any, str) -> None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def dict_value(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_value(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def short(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."


if __name__ == "__main__":
    raise SystemExit(main())
