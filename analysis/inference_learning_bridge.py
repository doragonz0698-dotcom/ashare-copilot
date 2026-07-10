from typing import Any, Dict, List


INFERENCE_LEARNING_BRIDGE_VERSION = "2026-07-05-inference-learning-bridge-v1"


def build_inference_learning_bridge(scenario_targets=None, inferred_activity=None, evidence_learning_attribution=None, limit=80):
    # type: (Any, Any, Any, int) -> Dict[str, Any]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    inferred = inferred_activity if isinstance(inferred_activity, dict) else {}
    attribution = evidence_learning_attribution if isinstance(evidence_learning_attribution, dict) else {}
    inference_by_code = index_inference_rows(inferred.get("rows"))
    attribution_by_target = index_attribution_targets(attribution.get("targets"))

    rows = []
    for item in targets[: int(limit or 80)]:
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        scenario_key = str(item.get("scenario_key") or "").strip()
        inference = inference_by_code.get(code) or {}
        attribution_row = attribution_by_target.get("{}|{}".format(code, scenario_key)) or {}
        basis = dict_or_empty(inference.get("basis"))
        priority = item.get("evidence_priority_status") if isinstance(item.get("evidence_priority_status"), dict) else {}
        decision_chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
        rows.append(
            {
                "code": code,
                "name": item.get("name") or code,
                "scenario_key": scenario_key,
                "scenario_label": item.get("scenario_label") or "",
                "action_type": item.get("action_type") or "",
                "plan_core": bool(item.get("plan_core")),
                "plan_rank": item.get("plan_rank"),
                "plan_reason": compact_text(item.get("plan_reason"), 140),
                "decision_basis_chain_summary": compact_text(decision_chain.get("summary"), 260),
                "evidence_priority_text": compact_text(priority.get("text"), 220),
                "inference_label": inference.get("inference_label") or "",
                "inferred_action_type": inference.get("inferred_action_type") or "",
                "confidence": inference.get("confidence") or "",
                "confidence_score": inference.get("confidence_score"),
                "confidence_basis": compact_list(inference.get("confidence_basis"), 3, 100),
                "actual_trade_record": bool(inference.get("actual_trade_record")),
                "explicit_not_actual_trade": bool(inference.get("explicit_not_actual_trade")),
                "postmarket_snapshot_quality": basis.get("postmarket_snapshot_quality") or "",
                "postmarket_snapshot_valid": bool(basis.get("postmarket_snapshot_valid")),
                "premarket_position": basis.get("premarket_position"),
                "postmarket_position": basis.get("postmarket_position"),
                "position_delta": basis.get("position_delta"),
                "intraday_trigger_result": attribution_row.get("intraday_trigger_result") or "",
                "intraday_market_data_status": attribution_row.get("intraday_market_data_status") or "",
                "activity_result": attribution_row.get("activity_result") or "",
                "activity_evidence_level": attribution_row.get("activity_evidence_level") or "",
                "family_status_row_count": len(list_or_empty(dict_or_empty(attribution_row.get("family_status")).get("rows"))),
                "pairwise_matrix_row_count": len(list_or_empty(dict_or_empty(attribution_row.get("pairwise_matrix")).get("rows"))),
                "learning_use_policy": (
                    "AI may use this row to compare the inferred process against the premarket scenario "
                    "and evidence chain, but it must keep the conclusion labeled 推断 unless a real "
                    "same-day/date-matched read-only activity record calibrates it."
                ),
            }
        )

    return {
        "version": INFERENCE_LEARNING_BRIDGE_VERSION,
        "required": True,
        "summary": build_summary(targets, rows, inferred),
        "rows": rows,
        "ai_instruction": (
            "Use this bridge to connect inferred_activity back to the exact premarket scenario, "
            "decision-basis chain, evidence-priority rows, intraday trigger result, and activity "
            "gap. Do not turn an inference into an actual trade record."
        ),
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "inference_is_not_actual_trade_record": True,
            "missing_activity_is_not_no_activity": True,
            "direct_activity_required_for_base_loop": False,
        },
    }


def compact_inference_learning_bridge_for_ai(report, limit=80):
    # type: (Any, int) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "rows": [compact_bridge_row(item) for item in list_or_empty(data.get("rows"))[: int(limit or 80)]],
        "ai_instruction": compact_text(data.get("ai_instruction"), 500),
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def inference_learning_bridge_ok(report):
    # type: (Any) -> bool
    data = report if isinstance(report, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    return bool(
        data.get("version") == INFERENCE_LEARNING_BRIDGE_VERSION
        and data.get("required") is True
        and int_number(summary.get("scenario_target_count")) > 0
        and int_number(summary.get("bridge_row_count")) == len(rows)
        and len(rows) > 0
        and int_number(summary.get("actual_trade_record_count")) == 0
        and int_number(summary.get("explicit_not_actual_trade_target_count")) == len(rows)
        and int_number(summary.get("inference_covered_target_count")) == len(rows)
        and safety.get("manual_review_only") is True
        and safety.get("broker_action_allowed") is False
        and safety.get("order_or_cancel_allowed") is False
        and safety.get("inference_is_not_actual_trade_record") is True
        and safety.get("missing_activity_is_not_no_activity") is True
        and safety.get("direct_activity_required_for_base_loop") is False
        and all(bridge_row_ok(item) for item in rows)
    )


def bridge_row_ok(item):
    # type: (Any) -> bool
    row = item if isinstance(item, dict) else {}
    return bool(
        row.get("code")
        and row.get("scenario_key")
        and "推断" in str(row.get("inference_label") or "")
        and row.get("actual_trade_record") is False
        and row.get("explicit_not_actual_trade") is True
        and int_number(row.get("family_status_row_count")) >= 6
        and int_number(row.get("pairwise_matrix_row_count")) >= 6
    )


def build_summary(scenario_targets, rows, inferred):
    # type: (Any, List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    action_counts = {}
    confidence_counts = {}
    low_confidence = 0
    unknown = 0
    missing_activity = 0
    family_ready = 0
    pairwise_ready = 0
    explicit = 0
    actual_trade = 0
    inference_covered = 0
    for row in rows:
        add_count(action_counts, row.get("inferred_action_type"))
        add_count(confidence_counts, row.get("confidence"))
        if row.get("confidence") == "low":
            low_confidence += 1
        if row.get("inferred_action_type") == "unknown":
            unknown += 1
        if row.get("activity_result") in ("unverified_activity_gap", "") or row.get("activity_evidence_level") in ("missing", ""):
            missing_activity += 1
        if int_number(row.get("family_status_row_count")) >= 6:
            family_ready += 1
        if int_number(row.get("pairwise_matrix_row_count")) >= 6:
            pairwise_ready += 1
        if row.get("explicit_not_actual_trade") is True and row.get("actual_trade_record") is False:
            explicit += 1
        if row.get("actual_trade_record") is True:
            actual_trade += 1
        if row.get("inference_label"):
            inference_covered += 1
    inferred_summary = dict_or_empty(inferred.get("summary"))
    return {
        "scenario_target_count": len(scenario_targets) if isinstance(scenario_targets, list) else 0,
        "bridge_row_count": len(rows),
        "inferred_activity_version": inferred.get("version") or "",
        "inferred_activity_row_count": int_number(inferred_summary.get("row_count")),
        "inference_covered_target_count": inference_covered,
        "explicit_not_actual_trade_target_count": explicit,
        "actual_trade_record_count": actual_trade,
        "unknown_inference_target_count": unknown,
        "low_confidence_target_count": low_confidence,
        "missing_activity_target_count": missing_activity,
        "family_status_target_count": family_ready,
        "pairwise_matrix_target_count": pairwise_ready,
        "action_type_counts": action_counts,
        "confidence_counts": confidence_counts,
        "direct_activity_required_for_base_loop": False,
        "requires_ai_attribution": True,
    }


def compact_bridge_row(item):
    # type: (Any) -> Dict[str, Any]
    row = item if isinstance(item, dict) else {}
    return {
        "code": row.get("code") or "",
        "name": row.get("name") or row.get("code") or "",
        "scenario_key": row.get("scenario_key") or "",
        "action_type": row.get("action_type") or "",
        "inference_label": row.get("inference_label") or "",
        "inferred_action_type": row.get("inferred_action_type") or "",
        "confidence": row.get("confidence") or "",
        "actual_trade_record": bool(row.get("actual_trade_record")),
        "explicit_not_actual_trade": bool(row.get("explicit_not_actual_trade")),
        "family_status_row_count": int_number(row.get("family_status_row_count")),
        "pairwise_matrix_row_count": int_number(row.get("pairwise_matrix_row_count")),
    }


def index_inference_rows(rows):
    # type: (Any) -> Dict[str, Dict[str, Any]]
    result = {}
    for item in list_or_empty(rows):
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        if code and code not in result:
            result[code] = item
    return result


def index_attribution_targets(rows):
    # type: (Any) -> Dict[str, Dict[str, Any]]
    result = {}
    for item in list_or_empty(rows):
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        scenario_key = str(item.get("scenario_key") or "").strip()
        key = "{}|{}".format(code, scenario_key)
        if code and scenario_key and key not in result:
            result[key] = item
    return result


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def add_count(target, key):
    # type: (Dict[str, int], Any) -> None
    text = str(key or "missing")
    target[text] = int(target.get(text) or 0) + 1


def compact_list(values, limit=3, text_limit=100):
    # type: (Any, int, int) -> List[str]
    result = []
    for value in list_or_empty(values)[: int(limit or 3)]:
        result.append(compact_text(value, text_limit))
    return result


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= int(limit):
        return text
    return text[: max(0, int(limit) - 3)] + "..."
