from typing import Any, Dict, List


ACTIVITY_SCENARIO_CONTRACT_VERSION = "2026-07-05-activity-scenario-contract-v1"

ACTIVITY_SCENARIO_TARGET_REQUIRED_FIELDS = [
    "code",
    "name",
    "scenario_key",
    "scenario_label",
    "action_type",
    "outcome_branch_version",
    "outcome_branches",
    "expected_activity_evidence",
    "claim_rule",
    "missing_policy",
    "success_mapping",
    "failure_mapping",
]


def build_activity_scenario_contract(scenario_targets=None, activity_gap_policy=None, activity_history=None):
    # type: (Any, Any, Any) -> Dict[str, Any]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    activity_gap = activity_gap_policy if isinstance(activity_gap_policy, dict) else {}
    history = activity_history if isinstance(activity_history, dict) else {}
    codes = unique_codes(targets)
    action_counts = count_action_types(targets)
    return {
        "version": ACTIVITY_SCENARIO_CONTRACT_VERSION,
        "required": True,
        "purpose": (
            "Map premarket operation scenarios to read-only order/trade evidence so a postmarket "
            "review can judge triggered, executed, missed, or unverified scenarios without turning "
            "the review into broker control."
        ),
        "target_scope": {
            "scenario_target_count": len(targets),
            "code_count": len(codes),
            "code_sample": codes[:20],
            "action_type_counts": action_counts,
        },
        "evidence_claim_policy": {
            "same_day_snapshot_or_date_matched_archive_required_for_activity_claim": bool(
                activity_gap.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim", True)
            ),
            "missing_activity_is_not_no_activity": bool(activity_gap.get("missing_activity_is_not_no_activity", True)),
            "status_file_is_diagnostic_only": bool(activity_gap.get("status_file_is_diagnostic_only", True)),
            "connection_probe_is_diagnostic_only": bool(activity_gap.get("connection_probe_is_diagnostic_only", True)),
            "failure_report_is_diagnostic_only": bool(activity_gap.get("failure_report_is_diagnostic_only", True)),
            "historical_activity_gap_must_be_visible_to_ai": bool(
                activity_gap.get("historical_activity_gap_must_be_visible_to_ai", True)
            ),
            "local_distinct_archive_days": int_number(history.get("local_distinct_archive_days")),
            "required_distinct_archive_days": int_number(history.get("required_distinct_archive_days")),
        },
        "action_mapping": build_action_mapping(),
        "target_required_fields": ACTIVITY_SCENARIO_TARGET_REQUIRED_FIELDS,
        "safety_boundary": {
            "read_only_activity_interpretation": True,
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "full_account_id_allowed": False,
            "missing_activity_may_not_be_interpreted_as_no_action": True,
        },
    }


def build_activity_scenario_targets(scenario_targets, limit=80):
    # type: (Any, int) -> List[Dict[str, Any]]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    result = []
    seen = set()
    for item in targets:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip().upper()
        scenario_key = str(item.get("scenario_key") or "").strip()
        identity = "{}|{}".format(code, scenario_key)
        if identity in seen:
            continue
        seen.add(identity)
        action_type = normalize_action_type(item.get("action_type"))
        mapping = scenario_activity_mapping(action_type)
        point_ref = item.get("point_basis_ref") if isinstance(item.get("point_basis_ref"), dict) else {}
        result.append({
            "code": code,
            "name": item.get("name") or code,
            "scenario_key": scenario_key,
            "scenario_label": item.get("scenario_label") or "",
            "action_type": action_type,
            "trigger": item.get("trigger") or "",
            "outcome_branch_version": item.get("outcome_branch_version") or "",
            "outcome_branches": item.get("outcome_branches") if isinstance(item.get("outcome_branches"), dict) else {},
            "point_basis_ref": {
                "side": point_ref.get("side") or "",
                "basis_level": point_ref.get("basis_level"),
                "basis_shares": point_ref.get("basis_shares") or 0,
                "activity_status": point_ref.get("activity_status") or "",
            },
            "expected_activity_evidence": mapping.get("expected_activity_evidence") or [],
            "expected_order_status_fields": mapping.get("expected_order_status_fields") or [],
            "expected_trade_fields": mapping.get("expected_trade_fields") or [],
            "claim_rule": mapping.get("claim_rule") or "",
            "missing_policy": mapping.get("missing_policy") or "",
            "success_mapping": mapping.get("success_mapping") or "",
            "failure_mapping": mapping.get("failure_mapping") or "",
            "review_question": mapping.get("review_question") or "",
        })
        if len(result) >= int(limit):
            break
    return result


def compact_activity_scenario_contract_for_ai(contract):
    # type: (Any) -> Dict[str, Any]
    data = contract if isinstance(contract, dict) else {}
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "target_scope": data.get("target_scope") if isinstance(data.get("target_scope"), dict) else {},
        "evidence_claim_policy": data.get("evidence_claim_policy") if isinstance(data.get("evidence_claim_policy"), dict) else {},
        "action_mapping": data.get("action_mapping") if isinstance(data.get("action_mapping"), dict) else {},
        "target_required_fields": data.get("target_required_fields") if isinstance(data.get("target_required_fields"), list) else [],
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def activity_scenario_contract_ok(contract):
    # type: (Any) -> bool
    data = contract if isinstance(contract, dict) else {}
    policy = data.get("evidence_claim_policy") if isinstance(data.get("evidence_claim_policy"), dict) else {}
    mapping = data.get("action_mapping") if isinstance(data.get("action_mapping"), dict) else {}
    required_fields = data.get("target_required_fields") if isinstance(data.get("target_required_fields"), list) else []
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    required_actions = ["buy_or_replenish", "profit_take_or_t", "risk_control", "wait"]
    return bool(
        data.get("version") == ACTIVITY_SCENARIO_CONTRACT_VERSION
        and data.get("required") is True
        and all(field in required_fields for field in ACTIVITY_SCENARIO_TARGET_REQUIRED_FIELDS)
        and all(action in mapping for action in required_actions)
        and policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") is True
        and policy.get("missing_activity_is_not_no_activity") is True
        and policy.get("status_file_is_diagnostic_only") is True
        and policy.get("connection_probe_is_diagnostic_only") is True
        and policy.get("failure_report_is_diagnostic_only") is True
        and policy.get("historical_activity_gap_must_be_visible_to_ai") is True
        and safety.get("read_only_activity_interpretation") is True
        and safety.get("manual_review_only") is True
        and safety.get("broker_action_allowed") is False
        and safety.get("order_or_cancel_allowed") is False
        and safety.get("credentials_allowed") is False
        and safety.get("raw_tick_stream_allowed") is False
        and safety.get("missing_activity_may_not_be_interpreted_as_no_action") is True
    )


def build_action_mapping():
    # type: () -> Dict[str, Dict[str, Any]]
    return {
        "buy_or_replenish": scenario_activity_mapping("buy_or_replenish"),
        "profit_take_or_t": scenario_activity_mapping("profit_take_or_t"),
        "risk_control": scenario_activity_mapping("risk_control"),
        "wait": scenario_activity_mapping("wait"),
    }


def scenario_activity_mapping(action_type):
    # type: (Any) -> Dict[str, Any]
    action = normalize_action_type(action_type)
    if action == "buy_or_replenish":
        return {
            "expected_activity_evidence": ["buy_side_order_status", "buy_side_trade_fill"],
            "expected_order_status_fields": ["order_time", "code", "side", "price", "volume", "status"],
            "expected_trade_fields": ["trade_time", "code", "side", "price", "volume", "amount"],
            "claim_rule": "A buy/replenish scenario is confirmed only by same-day or date-matched read-only buy order/trade evidence.",
            "missing_policy": "If activity evidence is missing, classify execution as unverified, not as no buy and not as failed discipline.",
            "success_mapping": "Triggered price plus verified buy fill can support success or partial-success review.",
            "failure_mapping": "Triggered price without verified order/trade evidence is an evidence gap unless a same-day snapshot proves no relevant buy activity.",
            "review_question": "Did the planned buy/replenish trigger, and did read-only order/trade evidence confirm the action or leave an execution gap?",
        }
    if action == "profit_take_or_t":
        return {
            "expected_activity_evidence": ["sell_side_order_status", "sell_side_trade_fill", "sellable_position_context"],
            "expected_order_status_fields": ["order_time", "code", "side", "price", "volume", "status"],
            "expected_trade_fields": ["trade_time", "code", "side", "price", "volume", "amount"],
            "claim_rule": "A profit-taking or T scenario is confirmed only by same-day or date-matched sell order/trade evidence capped by sellable shares.",
            "missing_policy": "If activity evidence or sellable-share context is missing, classify as unverified; total position may not be treated as fully sellable.",
            "success_mapping": "Trigger plus verified sell fill can support success or partial-success review.",
            "failure_mapping": "A price trigger without sell-side evidence is a gap unless a same-day activity snapshot covers the code and proves no relevant sell activity.",
            "review_question": "Did the planned upper sell/T line trigger, and did sell-side activity evidence confirm execution within sellable quantity?",
        }
    if action == "risk_control":
        return {
            "expected_activity_evidence": ["risk_sell_order_status", "risk_sell_trade_fill", "sellable_position_context"],
            "expected_order_status_fields": ["order_time", "code", "side", "price", "volume", "status"],
            "expected_trade_fields": ["trade_time", "code", "side", "price", "volume", "amount"],
            "claim_rule": "A risk-control scenario is confirmed only by same-day or date-matched sell order/trade evidence plus sellable-share context.",
            "missing_policy": "If activity evidence is missing, classify the risk response as unverified; do not infer no stop-loss action or full sellability.",
            "success_mapping": "Downside trigger plus verified risk sell activity can support discipline-success review.",
            "failure_mapping": "Downside trigger without activity evidence is an evidence gap unless same-day coverage proves no relevant risk-control activity.",
            "review_question": "Did the lower risk line trigger, and did read-only sell evidence show whether risk discipline was followed?",
        }
    return {
        "expected_activity_evidence": ["same_day_activity_coverage_for_code"],
        "expected_order_status_fields": ["order_time", "code", "side", "price", "volume", "status"],
        "expected_trade_fields": ["trade_time", "code", "side", "price", "volume", "amount"],
        "claim_rule": "A wait/no-action scenario can be confirmed only when same-day activity evidence covers the code and shows no relevant order/trade.",
        "missing_policy": "If the activity channel is missing or stale, keep wait/no-action unverified instead of calling it no action.",
        "success_mapping": "No trigger plus covered activity evidence showing no relevant activity can support wait discipline.",
        "failure_mapping": "Unexpected activity or contradicted price/event evidence should be reviewed as a scenario failure or manual override.",
        "review_question": "Was waiting still the right scenario, and is there actual same-day coverage to prove no relevant activity?",
    }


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


def count_action_types(targets):
    # type: (Any) -> Dict[str, int]
    counts = {
        "buy_or_replenish": 0,
        "profit_take_or_t": 0,
        "risk_control": 0,
        "wait": 0,
    }
    for item in targets if isinstance(targets, list) else []:
        if not isinstance(item, dict):
            continue
        action = normalize_action_type(item.get("action_type"))
        counts[action] = counts.get(action, 0) + 1
    return counts


def unique_codes(targets):
    # type: (Any) -> List[str]
    result = []
    for item in targets if isinstance(targets, list) else []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip().upper()
        if code and code not in result:
            result.append(code)
    return result


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0
