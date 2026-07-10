from pathlib import Path
from typing import Any, Dict, List

import yaml


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT = (
    PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.yaml"
)


def load_cross_evidence_blocker_report(path=None):
    # type: (Any) -> Dict[str, Any]
    report_path = Path(path) if path else DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT
    try:
        if not report_path.exists():
            return {
                "available": False,
                "path": str(report_path),
                "summary": {},
                "rows": [],
                "error": "cross-evidence blocker report is missing",
            }
        data = yaml.safe_load(report_path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            return {
                "available": False,
                "path": str(report_path),
                "summary": {},
                "rows": [],
                "error": "cross-evidence blocker report is not an object",
            }
        data["available"] = True
        data["path"] = str(report_path)
        if not isinstance(data.get("summary"), dict):
            data["summary"] = {}
        if not isinstance(data.get("rows"), list):
            data["rows"] = []
        return data
    except Exception as exc:
        return {
            "available": False,
            "path": str(report_path),
            "summary": {},
            "rows": [],
            "error": short_text(exc, 180),
        }


def cross_evidence_blocker_rows_by_code(report):
    # type: (Any) -> Dict[str, Dict[str, Any]]
    if not isinstance(report, dict):
        return {}
    result = {}
    rows = report.get("rows") if isinstance(report.get("rows"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = normalize_code(row.get("code"))
        if code:
            result[code] = row
    return result


def attach_cross_evidence_blockers_to_items(items, report):
    # type: (Any, Any) -> List[Dict[str, Any]]
    blocker_by_code = cross_evidence_blocker_rows_by_code(report)
    result = []
    values = items if isinstance(items, list) else []
    for item in values:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        existing = row.get("cross_evidence_blocker")
        blocker = compact_cross_evidence_blocker_row(existing)
        if not blocker:
            blocker = compact_cross_evidence_blocker_row(blocker_by_code.get(normalize_code(row.get("code"))))
        if blocker:
            row["cross_evidence_blocker"] = blocker
        result.append(row)
    return result


def compact_cross_evidence_blocker_report_for_ai(report, row_limit=15, pair_limit=3):
    # type: (Any, int, int) -> Dict[str, Any]
    if not isinstance(report, dict):
        return {"available": False, "policy": blocker_policy_text()}

    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    rows = report.get("rows") if isinstance(report.get("rows"), list) else []
    compact_rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if int_number(row.get("unresolved_pair_count")) <= 0 and not row.get("unresolved_pairs"):
            continue
        compact = compact_cross_evidence_blocker_row(row, pair_limit=pair_limit, action_limit=3)
        if not compact:
            continue
        compact.update({
            "code": row.get("code") or "",
            "name": row.get("name") or row.get("code") or "",
            "rank": row.get("rank"),
            "plan_core": bool(row.get("plan_core")),
            "plan_reason": short_text(row.get("plan_reason"), 140),
            "evidence_priority_text": short_text(row.get("evidence_priority_text"), 140),
            "point_basis_summary": short_text(row.get("point_basis_summary"), 140),
        })
        compact_rows.append(compact)
        if len(compact_rows) >= row_limit:
            break

    return {
        "available": bool(report.get("available", True)),
        "path": report.get("path") or "",
        "version": report.get("version") or "",
        "generated_at": report.get("generated_at") or "",
        "generated_at_text": report.get("generated_at_text") or "",
        "time_zone_label": report.get("time_zone_label") or "",
        "source_plan": report.get("source_plan") or "",
        "target_date": report.get("target_date") or "",
        "summary": compact_blocker_summary(summary),
        "rows": compact_rows,
        "policy": blocker_policy_text(),
    }


def compact_cross_evidence_blocker_row(row, pair_limit=4, action_limit=3):
    # type: (Any, int, int) -> Dict[str, Any]
    if not isinstance(row, dict) or not row:
        return {}
    pairs = row.get("unresolved_pairs") if isinstance(row.get("unresolved_pairs"), list) else []
    compact_pairs = []
    for pair in pairs[:pair_limit]:
        if not isinstance(pair, dict):
            continue
        compact_pairs.append({
            "priority": pair.get("priority"),
            "key": pair.get("key") or "",
            "status": pair.get("status") or "",
            "comparison_type": pair.get("comparison_type") or "",
            "left_family": pair.get("left_family") or "",
            "right_family": pair.get("right_family") or "",
            "finding": short_text(pair.get("finding"), 140),
            "decision_effect": short_text(pair.get("decision_effect"), 120),
            "missing_policy": short_text(pair.get("missing_policy"), 120),
            "postmarket_review_focus": short_text(pair.get("postmarket_review_focus"), 120),
        })
    return {
        "available": True,
        "unresolved_pair_count": int_number(row.get("unresolved_pair_count") or len(pairs)),
        "unresolved_pairs": compact_pairs,
        "next_actions": [short_text(value, 140) for value in (row.get("next_actions") or [])[:action_limit]],
        "summary": blocker_row_summary(row, compact_pairs),
    }


def compact_blocker_summary(summary):
    # type: (Any) -> Dict[str, Any]
    data = summary if isinstance(summary, dict) else {}
    return {
        "row_count": int_number(data.get("row_count")),
        "core_row_count": int_number(data.get("core_row_count")),
        "rows_with_unresolved": int_number(data.get("rows_with_unresolved")),
        "missing_pair_count": int_number(data.get("missing_pair_count")),
        "needs_ai_review_pair_count": int_number(data.get("needs_ai_review_pair_count")),
        "conflict_pair_count": int_number(data.get("conflict_pair_count")),
        "activity_blocker_rows": int_number(data.get("activity_blocker_rows")),
        "learning_blocker_rows": int_number(data.get("learning_blocker_rows")),
        "company_blocker_rows": int_number(data.get("company_blocker_rows")),
        "sector_blocker_rows": int_number(data.get("sector_blocker_rows")),
        "unresolved_key_counts": data.get("unresolved_key_counts") if isinstance(data.get("unresolved_key_counts"), dict) else {},
    }


def blocker_row_summary(row, compact_pairs):
    # type: (Dict[str, Any], List[Dict[str, Any]]) -> str
    keys = [str(pair.get("key") or "") for pair in compact_pairs if pair.get("key")]
    if keys:
        return "{} unresolved: {}".format(
            int_number(row.get("unresolved_pair_count") or len(keys)),
            ", ".join(keys[:4]),
        )
    return "{} unresolved blocker pairs".format(int_number(row.get("unresolved_pair_count")))


def blocker_policy_text():
    # type: () -> str
    return (
        "Read-only blocker context for AI/manual review. It explains which price, "
        "position, activity, company/event, sector/news, or learning-memory checks "
        "remain unresolved. It is not support evidence, not a broker action, and "
        "must not be treated as proof that no order/trade activity exists."
    )


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def short_text(value, limit=240):
    # type: (Any, int) -> str
    text = str(value or "").strip()
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 3)] + "..."
