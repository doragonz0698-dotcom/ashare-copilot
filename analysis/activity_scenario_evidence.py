from typing import Any, Dict, List


ACTIVITY_SCENARIO_EVIDENCE_VERSION = "2026-07-05-activity-scenario-evidence-v1"


def build_activity_scenario_evidence(activity_scenario_targets=None, activity_evidence_report=None):
    # type: (Any, Any) -> Dict[str, Any]
    targets = activity_scenario_targets if isinstance(activity_scenario_targets, list) else []
    report = activity_evidence_report if isinstance(activity_evidence_report, dict) else {}
    activity_rows = index_activity_rows(report.get("rows") if isinstance(report.get("rows"), list) else [])
    rows = []
    for target in targets:
        if not isinstance(target, dict):
            continue
        rows.append(build_scenario_evidence_row(target, activity_rows.get(normalize_code(target.get("code"))) or {}))
    summary = summarize_rows(rows, report)
    return {
        "version": ACTIVITY_SCENARIO_EVIDENCE_VERSION,
        "generated_from": {
            "activity_evidence_report_type": report.get("report_type") or "",
            "activity_report_generated_at": report.get("generated_at") or "",
            "activity_report_available": bool(report),
            "activity_report_trading_date": report.get("trading_date") or "",
        },
        "summary": summary,
        "rows": rows,
        "policy": {
            "same_day_or_date_matched_required_for_activity_claim": True,
            "missing_activity_is_not_no_activity": True,
            "historical_only_is_context_not_today_activity": True,
            "direction_unknown_requires_review": True,
        },
        "safety_boundary": {
            "read_only_interpretation": True,
            "does_not_query_qmt": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "manual_review_only": True,
        },
    }


def build_scenario_evidence_row(target, activity_row):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    activity_status = activity_row.get("activity_status") if isinstance(activity_row.get("activity_status"), dict) else {}
    evidence_level = str(activity_status.get("evidence_level") or "missing")
    action_type = normalize_action_type(target.get("action_type"))
    summary = select_activity_summary(activity_row, evidence_level)
    expected_direction = expected_direction_for_action(action_type)
    direction_counts_available = direction_counts_present(summary)
    order_count = int_number(summary.get("order_count"))
    trade_count = int_number(summary.get("trade_count"))
    direction_order_count = direction_count(summary.get("order_direction_counts"), expected_direction)
    direction_trade_count = direction_count(summary.get("trade_direction_counts"), expected_direction)
    result = classify_result(
        action_type,
        evidence_level,
        order_count,
        trade_count,
        expected_direction,
        direction_order_count,
        direction_trade_count,
        direction_counts_available,
    )
    return {
        "code": normalize_code(target.get("code")),
        "name": target.get("name") or normalize_code(target.get("code")),
        "scenario_key": target.get("scenario_key") or "",
        "scenario_label": target.get("scenario_label") or "",
        "action_type": action_type,
        "expected_direction": expected_direction,
        "activity_evidence_level": evidence_level,
        "activity_status": activity_status.get("status") or "",
        "activity_message": activity_status.get("message") or "",
        "activity_result": result.get("result"),
        "activity_result_label": result.get("label"),
        "activity_result_policy": result.get("policy"),
        "order_count": order_count,
        "trade_count": trade_count,
        "direction_order_count": direction_order_count,
        "direction_trade_count": direction_trade_count,
        "direction_counts_available": direction_counts_available,
        "order_status_counts": copy_dict(summary.get("order_status_counts")),
        "order_direction_counts": copy_dict(summary.get("order_direction_counts")),
        "trade_direction_counts": copy_dict(summary.get("trade_direction_counts")),
        "manual_review_flags": summary.get("manual_review_flags") if isinstance(summary.get("manual_review_flags"), list) else [],
        "latest_order": copy_dict(summary.get("latest_order")),
        "latest_trade": copy_dict(summary.get("latest_trade")),
        "claim_rule": target.get("claim_rule") or "",
        "missing_policy": target.get("missing_policy") or "",
        "review_question": target.get("review_question") or "",
    }


def classify_result(action_type, evidence_level, order_count, trade_count, expected_direction, direction_order_count, direction_trade_count, direction_counts_available):
    # type: (str, str, int, int, str, int, int, bool) -> Dict[str, str]
    if evidence_level == "missing":
        return result_obj("unverified_activity_gap", "Activity evidence missing", "Missing activity is not no action.")
    if evidence_level == "historical_only":
        return result_obj("historical_context_only", "Historical context only", "Historical archives cannot prove target-day activity.")
    if evidence_level not in ("current_day", "date_matched_archive"):
        return result_obj("unverified_activity_gap", "Activity evidence unverified", "Only current-day or date-matched archives can support activity claims.")
    if action_type == "wait":
        if order_count == 0 and trade_count == 0:
            return result_obj("covered_no_activity_for_code", "Covered no activity", "No-action may be reviewed only because same-day/date-matched coverage exists.")
        return result_obj("covered_unexpected_activity_needs_review", "Covered activity needs review", "Wait scenario had activity; review whether the scenario was overridden.")
    if order_count == 0 and trade_count == 0:
        return result_obj("covered_no_relevant_activity", "Covered no relevant activity", "Same-day/date-matched coverage exists but no relevant activity was found.")
    if expected_direction in ("buy", "sell"):
        if direction_counts_available:
            if direction_order_count > 0 or direction_trade_count > 0:
                return result_obj("matched_direction_activity_needs_outcome_review", "Matched direction activity", "Review trigger, price, size, fill, cancellation, and result.")
            return result_obj("covered_activity_direction_mismatch", "Activity direction mismatch", "Activity exists but not in the scenario direction.")
        return result_obj("covered_activity_direction_unknown", "Activity direction unknown", "Activity exists but direction fields were unavailable or unrecognized.")
    return result_obj("covered_activity_needs_review", "Covered activity needs review", "Activity exists and should be compared with the scenario.")


def result_obj(result, label, policy):
    # type: (str, str, str) -> Dict[str, str]
    return {"result": result, "label": label, "policy": policy}


def select_activity_summary(activity_row, evidence_level):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    if not isinstance(activity_row, dict):
        return {}
    key = {
        "current_day": "current_day_summary",
        "date_matched_archive": "date_matched_archive_summary",
        "historical_only": "historical_archive_summary",
    }.get(evidence_level, "")
    data = activity_row.get(key) if key and isinstance(activity_row.get(key), dict) else {}
    return data if isinstance(data, dict) else {}


def summarize_rows(rows, report):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    result_counts = {}
    evidence_counts = {}
    matched_direction = 0
    no_relevant = 0
    missing = 0
    historical_only = 0
    for row in rows:
        add_count(result_counts, row.get("activity_result"))
        add_count(evidence_counts, row.get("activity_evidence_level"))
        if row.get("activity_result") == "matched_direction_activity_needs_outcome_review":
            matched_direction += 1
        if row.get("activity_result") == "covered_no_relevant_activity":
            no_relevant += 1
        if row.get("activity_evidence_level") == "missing":
            missing += 1
        if row.get("activity_evidence_level") == "historical_only":
            historical_only += 1
    counts = report.get("counts") if isinstance(report.get("counts"), dict) else {}
    return {
        "scenario_target_count": len(rows),
        "code_count": len(unique_codes(rows)),
        "result_counts": result_counts,
        "evidence_level_counts": evidence_counts,
        "matched_direction_activity_count": matched_direction,
        "covered_no_relevant_activity_count": no_relevant,
        "missing_activity_target_count": missing,
        "historical_only_target_count": historical_only,
        "activity_report_missing_count": int_number(counts.get("missing_count")),
        "activity_report_current_day_supported_count": int_number(counts.get("current_day_supported_count")),
        "activity_report_date_matched_archive_supported_count": int_number(counts.get("date_matched_archive_supported_count")),
    }


def compact_activity_scenario_evidence_for_ai(report, row_limit=80):
    # type: (Any, int) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    compact_rows = []
    for row in rows[: int(row_limit or 80)]:
        if not isinstance(row, dict):
            continue
        compact_rows.append({
            "code": row.get("code") or "",
            "scenario_key": row.get("scenario_key") or "",
            "action_type": row.get("action_type") or "",
            "expected_direction": row.get("expected_direction") or "",
            "activity_evidence_level": row.get("activity_evidence_level") or "",
            "activity_result": row.get("activity_result") or "",
            "order_count": int_number(row.get("order_count")),
            "trade_count": int_number(row.get("trade_count")),
        })
    return {
        "version": data.get("version") or "",
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "rows": compact_rows,
        "policy": data.get("policy") if isinstance(data.get("policy"), dict) else {},
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def activity_scenario_evidence_ok(report):
    # type: (Any) -> bool
    data = report if isinstance(report, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    return bool(
        data.get("version") == ACTIVITY_SCENARIO_EVIDENCE_VERSION
        and int_number(summary.get("scenario_target_count")) == len(rows)
        and len(rows) > 0
        and policy.get("same_day_or_date_matched_required_for_activity_claim") is True
        and policy.get("missing_activity_is_not_no_activity") is True
        and safety.get("read_only_interpretation") is True
        and safety.get("does_not_query_qmt") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
    )


def index_activity_rows(rows):
    # type: (List[Any]) -> Dict[str, Dict[str, Any]]
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = normalize_code(row.get("code"))
        if code:
            result[code] = row
    return result


def expected_direction_for_action(action_type):
    # type: (str) -> str
    if action_type == "buy_or_replenish":
        return "buy"
    if action_type in ("profit_take_or_t", "risk_control"):
        return "sell"
    return "none"


def direction_counts_present(summary):
    # type: (Dict[str, Any]) -> bool
    return isinstance(summary.get("order_direction_counts"), dict) or isinstance(summary.get("trade_direction_counts"), dict)


def direction_count(counts, direction):
    # type: (Any, str) -> int
    if direction not in ("buy", "sell"):
        return 0
    data = counts if isinstance(counts, dict) else {}
    return int_number(data.get(direction))


def normalize_action_type(value):
    # type: (Any) -> str
    action = str(value or "").strip()
    if action in ("buy", "replenish", "add", "buy_or_add", "buy_or_replenish"):
        return "buy_or_replenish"
    if action in ("profit_take", "t", "sell_high", "profit_take_or_t"):
        return "profit_take_or_t"
    if action in ("risk", "risk_sell", "stop_loss", "risk_control"):
        return "risk_control"
    return "wait"


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def unique_codes(rows):
    # type: (List[Dict[str, Any]]) -> List[str]
    result = []
    for row in rows:
        code = normalize_code(row.get("code"))
        if code and code not in result:
            result.append(code)
    return result


def add_count(counts, key):
    # type: (Dict[str, int], Any) -> None
    text = str(key or "unknown")
    counts[text] = int_number(counts.get(text)) + 1


def copy_dict(value):
    # type: (Any) -> Dict[str, Any]
    return dict(value) if isinstance(value, dict) else {}


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0
