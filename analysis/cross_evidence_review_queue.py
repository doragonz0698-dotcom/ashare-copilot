from pathlib import Path
from typing import Any, Dict, List

import yaml


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CROSS_EVIDENCE_REVIEW_QUEUE_REPORT = (
    PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-review-queue-latest.yaml"
)
REVIEW_QUEUE_VERSION = "2026-07-05-cross-evidence-review-queue-v1"


def load_cross_evidence_review_queue_report(path=None):
    # type: (Any) -> Dict[str, Any]
    report_path = Path(path) if path else DEFAULT_CROSS_EVIDENCE_REVIEW_QUEUE_REPORT
    try:
        if not report_path.exists():
            return {
                "available": False,
                "path": str(report_path),
                "summary": {},
                "queue_items": [],
                "error": "cross-evidence review queue report is missing",
            }
        data = yaml.safe_load(report_path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            return {
                "available": False,
                "path": str(report_path),
                "summary": {},
                "queue_items": [],
                "error": "cross-evidence review queue report is not an object",
            }
        data["available"] = True
        data["path"] = str(report_path)
        if not isinstance(data.get("summary"), dict):
            data["summary"] = {}
        if not isinstance(data.get("queue_items"), list):
            data["queue_items"] = []
        return data
    except Exception as exc:
        return {
            "available": False,
            "path": str(report_path),
            "summary": {},
            "queue_items": [],
            "error": short_text(exc, 180),
        }


def compact_cross_evidence_review_queue_for_ai(report, item_limit=6, row_limit=5):
    # type: (Any, int, int) -> Dict[str, Any]
    if not isinstance(report, dict):
        return {"available": False, "policy": review_queue_policy_text()}

    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    items = report.get("queue_items") if isinstance(report.get("queue_items"), list) else []
    compact_items = []
    for item in items[:item_limit]:
        compact = compact_review_queue_item(item, row_limit=row_limit)
        if compact:
            compact_items.append(compact)

    return {
        "available": bool(report.get("available", True)),
        "path": report.get("path") or "",
        "version": report.get("version") or "",
        "generated_at": report.get("generated_at") or "",
        "time_zone_label": report.get("time_zone_label") or "",
        "target_date": report.get("target_date") or "",
        "summary": compact_review_queue_summary(summary),
        "queue_items": compact_items,
        "ai_review_policy": compact_policy(report.get("ai_review_policy")),
        "safety_boundary": compact_safety(report.get("safety_boundary")),
        "policy": review_queue_policy_text(),
    }


def compact_review_queue_item(item, row_limit=5):
    # type: (Any, int) -> Dict[str, Any]
    if not isinstance(item, dict) or not item:
        return {}
    rows = item.get("sample_rows") if isinstance(item.get("sample_rows"), list) else []
    sample_rows = []
    for row in rows[:row_limit]:
        if not isinstance(row, dict):
            continue
        sample_rows.append({
            "code": row.get("code") or "",
            "name": row.get("name") or row.get("code") or "",
            "rank": row.get("rank"),
            "plan_core": bool(row.get("plan_core")),
            "plan_reason": short_text(row.get("plan_reason"), 120),
            "evidence_priority_text": short_text(row.get("evidence_priority_text"), 140),
        })

    return {
        "priority": item.get("priority"),
        "key": item.get("key") or "",
        "review_type": item.get("review_type") or "",
        "statuses": [short_text(value, 60) for value in list_or_empty(item.get("statuses"))[:6]],
        "row_count": int_number(item.get("row_count")),
        "core_row_count": int_number(item.get("core_row_count")),
        "evidence_needed": short_text(item.get("evidence_needed"), 220),
        "forbidden_substitute": short_text(item.get("forbidden_substitute"), 220),
        "ai_instruction": short_text(item.get("ai_instruction"), 260),
        "can_complete_before_open": bool(item.get("can_complete_before_open")),
        "current_status": compact_status(item.get("current_status")),
        "next_actions": [short_text(value, 180) for value in list_or_empty(item.get("next_actions"))[:4]],
        "sample_rows": sample_rows,
    }


def compact_review_queue_summary(summary):
    # type: (Any) -> Dict[str, Any]
    data = summary if isinstance(summary, dict) else {}
    return {
        "queue_item_count": int_number(data.get("queue_item_count")),
        "rows_with_unresolved": int_number(data.get("rows_with_unresolved")),
        "missing_pair_count": int_number(data.get("missing_pair_count")),
        "needs_ai_review_pair_count": int_number(data.get("needs_ai_review_pair_count")),
        "conflict_pair_count": int_number(data.get("conflict_pair_count")),
        "activity_queue_rows": int_number(data.get("activity_queue_rows")),
        "company_queue_rows": int_number(data.get("company_queue_rows")),
        "learning_queue_rows": int_number(data.get("learning_queue_rows")),
        "before_open_queue_count": int_number(data.get("before_open_queue_count")),
        "postmarket_or_qmt_queue_count": int_number(data.get("postmarket_or_qmt_queue_count")),
    }


def compact_policy(value):
    # type: (Any) -> Dict[str, Any]
    data = value if isinstance(value, dict) else {}
    return {
        "must_review_by_priority": bool(data.get("must_review_by_priority")),
        "must_preserve_unresolved_gaps": bool(data.get("must_preserve_unresolved_gaps")),
        "must_add_at_least_two_unlisted_context_checks": bool(data.get("must_add_at_least_two_unlisted_context_checks")),
        "model_added_checks_are_follow_up_questions_only": bool(data.get("model_added_checks_are_follow_up_questions_only")),
        "missing_activity_is_not_no_activity": bool(data.get("missing_activity_is_not_no_activity")),
        "draft_learning_reviews_do_not_affect_ranking": bool(data.get("draft_learning_reviews_do_not_affect_ranking")),
    }


def compact_safety(value):
    # type: (Any) -> Dict[str, Any]
    data = value if isinstance(value, dict) else {}
    return {
        "read_only_report": bool(data.get("read_only_report")),
        "does_not_call_ai": bool(data.get("does_not_call_ai")),
        "does_not_query_qmt": bool(data.get("does_not_query_qmt")),
        "does_not_read_accounts": bool(data.get("does_not_read_accounts")),
        "does_not_read_orders": bool(data.get("does_not_read_orders")),
        "does_not_read_trades": bool(data.get("does_not_read_trades")),
        "does_not_create_orders": bool(data.get("does_not_create_orders")),
        "does_not_cancel_orders": bool(data.get("does_not_cancel_orders")),
        "does_not_read_credentials": bool(data.get("does_not_read_credentials")),
        "queue_is_not_evidence": bool(data.get("queue_is_not_evidence")),
    }


def compact_status(value):
    # type: (Any) -> Dict[str, Any]
    data = value if isinstance(value, dict) else {}
    result = {}
    for key, raw in data.items():
        if isinstance(raw, bool):
            result[key] = raw
        elif isinstance(raw, (int, float)):
            result[key] = raw
        else:
            result[key] = short_text(raw, 120)
    return result


def review_queue_policy_text():
    # type: () -> str
    return (
        "Read-only AI/manual task queue derived from unresolved cross-evidence blockers. "
        "It prioritizes what to review next, but it is not evidence, not QMT activity, "
        "not learning memory, and not a broker action."
    )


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


def short_text(value, limit=240):
    # type: (Any, int) -> str
    text = str(value or "").strip()
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:max(0, int(limit) - 3)] + "..."
