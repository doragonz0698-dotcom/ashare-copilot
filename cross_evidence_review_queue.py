import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from analysis.cross_evidence_review_queue import REVIEW_QUEUE_VERSION
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_BLOCKERS = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.yaml"
DEFAULT_ACTIVITY_PLAN = PROJECT_DIR / "reports" / "activity_evidence" / "daily-activity-archive-plan-latest.yaml"
DEFAULT_POSTMARKET_READINESS = PROJECT_DIR / "reports" / "postmarket" / "postmarket-learning-readiness-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-review-queue-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-review-queue-latest.md"


PAIR_REVIEW_RULES = {
    "company_event_vs_price": {
        "priority": 1,
        "review_type": "company_report_event_to_price",
        "evidence_needed": "Company earnings, announcement, event, valuation or order/backlog evidence mapped to the exact planned price lines.",
        "forbidden_substitute": "Price strength alone cannot confirm company fundamentals.",
        "ai_instruction": "Compare company reports/events with buy, take-profit/T, and downside-risk levels; mark unsupported lines as lower confidence.",
        "can_complete_before_open": True,
    },
    "news_vs_price_level": {
        "priority": 2,
        "review_type": "macro_news_to_price",
        "evidence_needed": "Overnight/intraday macro, policy, overseas market, commodity, FX, or sector-news context mapped to the price level.",
        "forbidden_substitute": "Generic news headlines cannot support a price line without a clear mapping.",
        "ai_instruction": "Check whether news/macro risk validates, contradicts, or leaves the planned price line unexplained.",
        "can_complete_before_open": True,
    },
    "price_move_vs_news": {
        "priority": 3,
        "review_type": "price_move_driver_check",
        "evidence_needed": "A plausible driver for the move, or an explicit note that the move is price-only and lower confidence.",
        "forbidden_substitute": "A price move without a driver is not conviction.",
        "ai_instruction": "Separate event-driven moves from liquidity/technical noise and add follow-up checks that are not already listed.",
        "can_complete_before_open": True,
    },
    "sector_market_vs_stock": {
        "priority": 4,
        "review_type": "sector_market_to_stock",
        "evidence_needed": "Sector index, broad-market, ETF, and peer-stock context compared to the individual stock move.",
        "forbidden_substitute": "An isolated stock move cannot be treated as sector confirmation.",
        "ai_instruction": "Compare the row with industry, broad index, related ETF, and peer behavior before raising conviction.",
        "can_complete_before_open": True,
    },
    "activity_vs_position_plan": {
        "priority": 5,
        "review_type": "readonly_activity_to_position_plan",
        "evidence_needed": "Current-day read-only QMT order/trade snapshot or date-matched archive covering order status, fills, cancellations, and failed entrusts.",
        "forbidden_substitute": "Holdings, available cash, quote ticks, failed probes, and support text are not order/trade activity evidence.",
        "ai_instruction": "Keep sellability, execution history, and order-status claims as gaps until real read-only activity evidence exists.",
        "can_complete_before_open": False,
    },
    "review_memory_vs_selection": {
        "priority": 6,
        "review_type": "official_learning_memory_to_selection",
        "evidence_needed": "Official AI-ok postmarket learning samples with structured learning_rank_signals or approved fallback classification.",
        "forbidden_substitute": "Draft reviews, AI-failed reviews, and local text notes cannot affect ranking as official learning.",
        "ai_instruction": "Do not boost or penalize this selection from learning memory until official AI-reviewed postmarket samples exist.",
        "can_complete_before_open": False,
    },
}


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_report(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
        print("AShare Copilot cross-evidence review queue")
        print("target_date={}".format(report.get("target_date") or ""))
        print("queue_items={}".format(summary.get("queue_item_count") or 0))
        print("blocked_rows={}".format(summary.get("rows_with_unresolved") or 0))
        print("yaml={}".format(output_path))
        print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a prioritized cross-evidence review queue for premarket AI/manual review.")
    parser.add_argument("--blockers", default=str(DEFAULT_BLOCKERS), help="Cross-evidence blocker YAML.")
    parser.add_argument("--activity-plan", default=str(DEFAULT_ACTIVITY_PLAN), help="Daily activity archive plan YAML.")
    parser.add_argument("--postmarket-readiness", default=str(DEFAULT_POSTMARKET_READINESS), help="Postmarket learning readiness YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    blockers = load_yaml(args.blockers)
    activity_plan = load_yaml(args.activity_plan)
    postmarket_readiness = load_yaml(args.postmarket_readiness)
    rows = list_or_empty(blockers.get("rows"))
    queue_items = build_queue_items(rows, activity_plan, postmarket_readiness)
    summary = summarize(blockers, queue_items)
    return {
        "version": REVIEW_QUEUE_VERSION,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "target_date": blockers.get("target_date") or activity_plan.get("target_date") or postmarket_readiness.get("target_date") or "",
        "source_reports": {
            "cross_evidence_blockers": str(args.blockers),
            "daily_activity_archive_plan": str(args.activity_plan),
            "postmarket_learning_readiness": str(args.postmarket_readiness),
        },
        "summary": summary,
        "queue_items": queue_items,
        "ai_review_policy": {
            "must_review_by_priority": True,
            "must_preserve_unresolved_gaps": True,
            "must_add_at_least_two_unlisted_context_checks": True,
            "model_added_checks_are_follow_up_questions_only": True,
            "missing_activity_is_not_no_activity": True,
            "draft_learning_reviews_do_not_affect_ranking": True,
        },
        "safety_boundary": {
            "read_only_report": True,
            "does_not_call_ai": True,
            "does_not_query_qmt": True,
            "does_not_read_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "queue_is_not_evidence": True,
        },
    }


def build_queue_items(rows, activity_plan, postmarket_readiness):
    # type: (List[Any], Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    grouped = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for pair in list_or_empty(row.get("unresolved_pairs")):
            if not isinstance(pair, dict):
                continue
            key = str(pair.get("key") or "")
            bucket = grouped.setdefault(key, {"rows": [], "pairs": []})
            bucket["rows"].append(row)
            bucket["pairs"].append(pair)

    result = []
    for key, bucket in grouped.items():
        rule = PAIR_REVIEW_RULES.get(key, default_rule(key))
        sample_rows = compact_rows(bucket.get("rows") or [])
        blocker_statuses = sorted(unique([str(pair.get("status") or "missing") for pair in bucket.get("pairs") or []]))
        item = {
            "priority": rule.get("priority") or 99,
            "key": key,
            "review_type": rule.get("review_type") or key,
            "statuses": blocker_statuses,
            "row_count": len(bucket.get("rows") or []),
            "core_row_count": len([row for row in bucket.get("rows") or [] if isinstance(row, dict) and row.get("plan_core")]),
            "sample_rows": sample_rows,
            "evidence_needed": rule.get("evidence_needed") or "",
            "forbidden_substitute": rule.get("forbidden_substitute") or "",
            "ai_instruction": rule.get("ai_instruction") or "",
            "can_complete_before_open": bool(rule.get("can_complete_before_open")),
            "current_status": current_status_for_key(key, activity_plan, postmarket_readiness),
            "next_actions": next_actions_for_key(key, activity_plan, postmarket_readiness),
        }
        result.append(item)
    return sorted(result, key=lambda item: (int_number(item.get("priority")), -int_number(item.get("core_row_count")), item.get("key") or ""))


def current_status_for_key(key, activity_plan, postmarket_readiness):
    # type: (str, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if key == "activity_vs_position_plan":
        readiness = dict_or_empty(activity_plan.get("activity_readiness"))
        archive = dict_or_empty(activity_plan.get("archive_status"))
        return {
            "status": activity_plan.get("status") or "",
            "ready_to_probe": bool(readiness.get("ready_to_probe")),
            "archive_days": int_number(archive.get("distinct_archive_days")),
            "archive_days_required": int_number(archive.get("required_distinct_archive_days")) or 20,
            "should_execute_now": bool(activity_plan.get("should_execute_now")),
        }
    if key == "review_memory_vs_selection":
        timing = dict_or_empty(postmarket_readiness.get("timing"))
        policy = dict_or_empty(postmarket_readiness.get("official_run_policy"))
        return {
            "status": postmarket_readiness.get("status") or "",
            "timing_status": timing.get("status") or "",
            "can_request_after_due_if_gap_remains": bool(policy.get("can_request_ai_review_after_due_if_activity_gap_remains")),
            "can_write_now": bool(policy.get("can_write_official_learning_now")),
        }
    return {"status": "requires_external_or_ai_review"}


def next_actions_for_key(key, activity_plan, postmarket_readiness):
    # type: (str, Dict[str, Any], Dict[str, Any]) -> List[str]
    if key == "activity_vs_position_plan":
        commands = dict_or_empty(activity_plan.get("official_commands"))
        return [
            "Keep activity evidence as missing until a confirmed read-only snapshot or date-matched archive exists.",
            commands.get("official_confirmed_archive") or ".\\run_daily_activity_archive.ps1 -ConfirmReadAccount -AutoUserdata -QueryTimeout 60",
        ]
    if key == "review_memory_vs_selection":
        return [
            "After the target session closes, run the official AI postmarket review/write-memory command from readiness.",
            str(postmarket_readiness.get("official_command") or ""),
        ]
    if key == "company_event_vs_price":
        return [
            "Check verified company reports, earnings, announcements, and event realization against planned price lines.",
            "If still unverified, force AI/manual review to keep price lines at reduced confidence.",
        ]
    if key in ("news_vs_price_level", "price_move_vs_news"):
        return [
            "Map overnight/intraday news, macro, policy, commodity, FX, and overseas moves to the price action.",
            "Ask AI to add at least two analogous context checks beyond the fixed list.",
        ]
    if key == "sector_market_vs_stock":
        return [
            "Compare sector index, broad index, related ETF, and peer stocks against the candidate move.",
            "Do not count isolated stock strength as sector confirmation.",
        ]
    return ["Keep this unresolved pair in AI/manual review until evidence is verified."]


def summarize(blockers, queue_items):
    # type: (Dict[str, Any], List[Dict[str, Any]]) -> Dict[str, Any]
    blocker_summary = dict_or_empty(blockers.get("summary"))
    return {
        "queue_item_count": len(queue_items),
        "rows_with_unresolved": int_number(blocker_summary.get("rows_with_unresolved")),
        "missing_pair_count": int_number(blocker_summary.get("missing_pair_count")),
        "needs_ai_review_pair_count": int_number(blocker_summary.get("needs_ai_review_pair_count")),
        "conflict_pair_count": int_number(blocker_summary.get("conflict_pair_count")),
        "activity_queue_rows": row_count_for_key(queue_items, "activity_vs_position_plan"),
        "company_queue_rows": row_count_for_key(queue_items, "company_event_vs_price"),
        "learning_queue_rows": row_count_for_key(queue_items, "review_memory_vs_selection"),
        "before_open_queue_count": len([item for item in queue_items if item.get("can_complete_before_open")]),
        "postmarket_or_qmt_queue_count": len([item for item in queue_items if not item.get("can_complete_before_open")]),
    }


def row_count_for_key(queue_items, key):
    # type: (List[Dict[str, Any]], str) -> int
    for item in queue_items:
        if item.get("key") == key:
            return int_number(item.get("row_count"))
    return 0


def compact_rows(rows):
    # type: (List[Any]) -> List[Dict[str, Any]]
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "")
        if not code or code in seen:
            continue
        seen.add(code)
        result.append({
            "code": code,
            "name": row.get("name") or code,
            "rank": row.get("rank"),
            "plan_core": bool(row.get("plan_core")),
            "plan_reason": short_text(row.get("plan_reason"), 160),
            "evidence_priority_text": short_text(row.get("evidence_priority_text"), 140),
        })
        if len(result) >= 8:
            break
    return result


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    summary = dict_or_empty(report.get("summary"))
    lines = [
        "# AShare Copilot Cross-Evidence Review Queue",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Target date: `{}`".format(report.get("target_date") or ""),
        "- Queue items: `{}`; unresolved rows `{}`; missing pairs `{}`; needs AI review `{}`".format(
            summary.get("queue_item_count") or 0,
            summary.get("rows_with_unresolved") or 0,
            summary.get("missing_pair_count") or 0,
            summary.get("needs_ai_review_pair_count") or 0,
        ),
        "- Before-open review queues: `{}`; QMT/postmarket queues: `{}`".format(
            summary.get("before_open_queue_count") or 0,
            summary.get("postmarket_or_qmt_queue_count") or 0,
        ),
        "",
        "## Queue",
        "",
    ]
    for item in report.get("queue_items") or []:
        if not isinstance(item, dict):
            continue
        lines.append("### P{} `{}`".format(item.get("priority") or "", item.get("key") or ""))
        lines.append("")
        lines.append("- Type: `{}`; rows `{}`; core `{}`; statuses `{}`".format(
            item.get("review_type") or "",
            item.get("row_count") or 0,
            item.get("core_row_count") or 0,
            ", ".join([str(value) for value in item.get("statuses") or []]) or "--",
        ))
        lines.append("- Evidence needed: {}".format(item.get("evidence_needed") or "--"))
        lines.append("- Forbidden substitute: {}".format(item.get("forbidden_substitute") or "--"))
        lines.append("- AI instruction: {}".format(item.get("ai_instruction") or "--"))
        for row in (item.get("sample_rows") or [])[:5]:
            lines.append("  - `{}` {}: {}".format(row.get("code") or "", row.get("name") or "", row.get("evidence_priority_text") or "--"))
        for action in (item.get("next_actions") or [])[:3]:
            if action:
                lines.append("  - Next: {}".format(action))
        lines.append("")
    policy = dict_or_empty(report.get("ai_review_policy"))
    safety = dict_or_empty(report.get("safety_boundary"))
    lines.extend([
        "## Policy",
        "",
        "- Must review by priority: `{}`".format(bool(policy.get("must_review_by_priority"))),
        "- Must add at least two unlisted context checks: `{}`".format(bool(policy.get("must_add_at_least_two_unlisted_context_checks"))),
        "- Queue is not evidence: `{}`".format(bool(safety.get("queue_is_not_evidence"))),
        "- Does not call AI or query QMT: `{}`".format(bool(safety.get("does_not_call_ai")) and bool(safety.get("does_not_query_qmt"))),
        "",
    ])
    return "\n".join(lines)


def default_rule(key):
    # type: (str) -> Dict[str, Any]
    return {
        "priority": 90,
        "review_type": key or "unknown",
        "evidence_needed": "Verified evidence for this unresolved pair.",
        "forbidden_substitute": "Unverified local scores are not evidence.",
        "ai_instruction": "Keep this pair unresolved until evidence is verified.",
        "can_complete_before_open": True,
    }


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def int_number(value):
    # type: (Any) -> int
    try:
        if value is None or value == "":
            return 0
        return int(float(value))
    except Exception:
        return 0


def unique(values):
    # type: (List[str]) -> List[str]
    result = []
    seen = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def short_text(value, limit=180):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    try:
        target = Path(path)
        if not target.exists() or not target.is_file():
            return {}
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
