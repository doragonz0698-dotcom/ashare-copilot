import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_PREMARKET_DIR = PROJECT_DIR / "reports" / "premarket"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    trading_date = args.date or china_today()
    plan_path = resolve_plan_path(args.holding_plan, trading_date)
    output_path = Path(args.output) if args.output else DEFAULT_PREMARKET_DIR / "{}.decision-basis.md".format(trading_date)
    plan = load_json(plan_path)
    report = build_report(plan, trading_date, plan_path, output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot premarket decision-basis addendum")
    print("date={}".format(trading_date))
    print("rows={}".format(report.get("row_count") or 0))
    print("valid_chain_rows={}".format(report.get("valid_chain_rows") or 0))
    print("output={}".format(output_path))
    return 0 if report.get("row_count") else 1


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only decision-basis addendum for the premarket report.")
    parser.add_argument("--date", default="", help="Trading date YYYY-MM-DD. Defaults to Mainland China today.")
    parser.add_argument("--holding-plan", default="", help="Holding-plan JSON path. Defaults to reports/holding_plan/YYYY-MM-DD.json.")
    parser.add_argument("--output", default="", help="Output Markdown path. Defaults to reports/premarket/YYYY-MM-DD.decision-basis.md.")
    return parser.parse_args()


def resolve_plan_path(path, trading_date):
    # type: (str, str) -> Path
    if path:
        return Path(path)
    official_path = DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(trading_date)
    draft_path = DEFAULT_HOLDING_PLAN_DIR / "{}.draft.json".format(trading_date)
    official = load_json(official_path)
    draft = load_json(draft_path)
    if count_valid_chain_rows(official) > 0:
        return official_path
    if count_valid_chain_rows(draft) > 0:
        return draft_path
    return official_path


def count_valid_chain_rows(plan):
    # type: (Dict[str, Any]) -> int
    items = plan.get("items") if isinstance(plan, dict) and isinstance(plan.get("items"), list) else []
    count = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
        if chain.get("summary"):
            count += 1
    return count


def build_report(plan, trading_date, plan_path, output_path):
    # type: (Dict[str, Any], str, Path, Path) -> Dict[str, Any]
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    rows = []
    valid_chain_rows = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        row = build_row(item)
        if row.get("decision_basis_summary"):
            valid_chain_rows += 1
        rows.append(row)
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    return {
        "report_type": "premarket_decision_basis_addendum",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "trading_date": trading_date,
        "holding_plan_path": str(plan_path),
        "output_path": str(output_path),
        "decision_status": plan.get("decision_status") or "",
        "decision_status_label": plan.get("decision_status_label") or "",
        "official_manual_reference": bool(plan.get("official_manual_reference")),
        "ai_status": (plan.get("ai_review") or {}).get("status") if isinstance(plan.get("ai_review"), dict) else "",
        "row_count": len(rows),
        "valid_chain_rows": valid_chain_rows,
        "recommended_count": len([row for row in rows if row.get("plan_core")]),
        "extended_count": len([row for row in rows if not row.get("plan_core")]),
        "selection_policy": summary.get("selection_policy") or "",
        "evidence_rank_policy": summary.get("evidence_rank_policy") or "",
        "activity_policy": "Missing order/trade activity remains an evidence gap and is not proof of no action.",
        "manual_only": True,
        "broker_instruction": False,
        "rows": rows,
    }


def build_row(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
    point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
    blocker = item.get("cross_evidence_blocker") if isinstance(item.get("cross_evidence_blocker"), dict) else {}
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or "",
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "recommendation_status": item.get("recommendation_status") or "",
        "primary_action": item.get("primary_action") or "",
        "latest_price": item.get("latest_price"),
        "buy_price": item.get("buy_price"),
        "buy_shares": item.get("buy_shares"),
        "profit_take_price": item.get("profit_take_price"),
        "profit_take_shares": item.get("profit_take_shares"),
        "risk_price": item.get("risk_price"),
        "risk_shares": item.get("risk_shares"),
        "decision_basis_summary": chain.get("summary") or "",
        "priority_families": len(chain.get("priority_families") or []),
        "pairwise_rows": len(chain.get("pairwise_cross_evidence") or []),
        "point_sides": len(chain.get("point_basis_sides") or []),
        "blocker_summary": blocker.get("summary") or "",
        "unresolved_pair_count": blocker.get("unresolved_pair_count") or 0,
        "missing_inputs": list_text_values(chain.get("missing_inputs"), 4),
        "ai_followups": list_text_values(chain.get("ai_followups"), 4),
        "point_basis_summary": point_basis.get("summary") or "",
        "manual_only": chain.get("manual_only") is True or point_basis.get("manual_only") is True,
        "broker_instruction": bool(chain.get("broker_instruction") or point_basis.get("broker_instruction")),
    }


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    lines = [
        "# AShare Copilot Premarket Decision Basis Addendum {}".format(report.get("trading_date") or ""),
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Holding plan: `{}`".format(report.get("holding_plan_path") or ""),
        "- Decision status: `{}` / AI `{}` / official `{}`".format(
            report.get("decision_status") or "--",
            report.get("ai_status") or "--",
            report.get("official_manual_reference"),
        ),
        "- Rows: `{}`; valid decision-basis chains: `{}`; recommended: `{}`; extended review: `{}`".format(
            report.get("row_count") or 0,
            report.get("valid_chain_rows") or 0,
            report.get("recommended_count") or 0,
            report.get("extended_count") or 0,
        ),
        "- Manual only: `{}`; broker instruction: `{}`".format(report.get("manual_only"), report.get("broker_instruction")),
        "- Activity policy: {}".format(report.get("activity_policy") or ""),
        "",
        "This addendum is part of the local premarket report package. It explains why the selected rows and point levels exist; it does not place, stage, cancel, or route any order.",
        "",
        "## Portfolio-Level Policy",
        "",
        "- Selection policy: {}".format(report.get("selection_policy") or "--"),
        "- Evidence rank policy: {}".format(report.get("evidence_rank_policy") or "--"),
        "",
        "## Row Decision Basis Chain",
        "",
    ]
    for row in report.get("rows") or []:
        lines.extend(render_row(row))
    return "\n".join(lines) + "\n"


def render_row(row):
    # type: (Dict[str, Any]) -> List[str]
    title = "{} {} rank {}".format(row.get("code") or "--", row.get("name") or "--", row.get("plan_rank") if row.get("plan_rank") is not None else "--")
    output = [
        "### {}".format(title),
        "",
        "- Seat: `{}` / status `{}` / action `{}`".format(
            "recommended" if row.get("plan_core") else "extended_review",
            row.get("recommendation_status") or "--",
            row.get("primary_action") or "--",
        ),
        "- Price plan: latest `{}`; buy `{}` / `{}`; take-profit `{}` / `{}`; risk `{}` / `{}`".format(
            value_or_dash(row.get("latest_price")),
            value_or_dash(row.get("buy_price")),
            value_or_dash(row.get("buy_shares")),
            value_or_dash(row.get("profit_take_price")),
            value_or_dash(row.get("profit_take_shares")),
            value_or_dash(row.get("risk_price")),
            value_or_dash(row.get("risk_shares")),
        ),
        "- Decision basis chain: {}".format(row.get("decision_basis_summary") or "--"),
        "- Chain coverage: priority families `{}`; pairwise rows `{}`; point sides `{}`".format(
            row.get("priority_families") or 0,
            row.get("pairwise_rows") or 0,
            row.get("point_sides") or 0,
        ),
        "- Point basis: {}".format(row.get("point_basis_summary") or "--"),
        "- Cross-evidence blockers: `{}`; {}".format(row.get("unresolved_pair_count") or 0, row.get("blocker_summary") or "--"),
        "- Missing inputs: {}".format("; ".join(row.get("missing_inputs") or []) or "--"),
        "- AI followups: {}".format("; ".join(row.get("ai_followups") or []) or "--"),
        "- Boundary: manual_only `{}`; broker_instruction `{}`".format(row.get("manual_only"), row.get("broker_instruction")),
        "",
    ]
    return output


def list_text_values(value, limit):
    # type: (Any, int) -> List[str]
    values = value if isinstance(value, list) else []
    result = []
    for item in values[:limit]:
        text = str(item or "").strip()
        if text:
            result.append(text[:220])
    return result


def value_or_dash(value):
    # type: (Any) -> Any
    if value is None or value == "":
        return "--"
    return value


def load_json(path):
    # type: (Path) -> Dict[str, Any]
    try:
        target = Path(path)
        if not target.exists():
            return {}
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def configure_stream_encoding():
    # type: () -> None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass
        buffer = getattr(stream, "buffer", None)
        if buffer is not None:
            try:
                setattr(sys, name, io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True))
            except Exception:
                pass


if __name__ == "__main__":
    configure_stream_encoding()
    raise SystemExit(main())
