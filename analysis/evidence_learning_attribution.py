from typing import Any, Dict, List

from analysis.cross_evidence_matrix import (
    PAIRWISE_COMPARISON_SPECS,
    PAIRWISE_CROSS_EVIDENCE_VERSION,
    compact_pairwise_cross_evidence_matrix,
)


EVIDENCE_LEARNING_ATTRIBUTION_VERSION = "2026-07-05-evidence-learning-attribution-v1"
EVIDENCE_LEARNING_ATTRIBUTION_FIELD = "evidence_learning_attributions"

EVIDENCE_FAMILY_OPTIONS = [
    "position_cash_and_risk",
    "historical_price_action",
    "sector_market_structure",
    "global_macro_and_news",
    "company_fundamentals_events",
    "trading_memory_and_activity",
    "ai_context_expansion",
]

ATTRIBUTION_REQUIRED_FIELDS = [
    "code",
    "scenario_key",
    "scenario_result",
    "primary_outcome_driver",
    "evidence_family_attribution",
    "pairwise_attribution",
    "ranking_effect",
    "next_weight_action",
    "reason",
    "verification",
]

FAMILY_OUTCOME_OPTIONS = [
    "validated",
    "contradicted",
    "insufficient",
    "not_triggered",
    "not_applicable",
]

WEIGHT_ACTION_OPTIONS = [
    "increase_weight",
    "decrease_weight",
    "keep_weight",
    "watch_only",
    "collect_more_evidence",
]

RANKING_EFFECT_OPTIONS = [
    "raise_priority",
    "reduce_priority",
    "watch_only",
    "no_change",
]


def build_evidence_learning_attribution(
    scenario_targets=None,
    intraday_trigger_evidence=None,
    activity_scenario_evidence=None,
    limit=80,
):
    # type: (Any, Any, Any, int) -> Dict[str, Any]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    trigger_index = row_index(dict_or_empty(intraday_trigger_evidence).get("rows"))
    activity_index = row_index(dict_or_empty(activity_scenario_evidence).get("rows"))
    rows = []
    for item in targets[: int(limit)]:
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        scenario_key = str(item.get("scenario_key") or "").strip()
        identity = "{}|{}".format(code, scenario_key)
        trigger_row = trigger_index.get(identity) or {}
        activity_row = activity_index.get(identity) or {}
        rows.append(
            {
                "code": code,
                "name": item.get("name") or code,
                "scenario_key": scenario_key,
                "scenario_label": item.get("scenario_label") or "",
                "action_type": item.get("action_type") or "",
                "plan_core": bool(item.get("plan_core")),
                "plan_reason": compact_text(item.get("plan_reason"), 140),
                "trigger": compact_text(item.get("trigger"), 120),
                "premarket_evidence_summary": compact_text(item.get("preselection_evidence_summary"), 180),
                "family_status": compact_family_status(item.get("evidence_priority_status")),
                "pairwise_matrix": compact_pairwise_cross_evidence_matrix(
                    item.get("pairwise_cross_evidence_matrix"),
                    limit=len(PAIRWISE_COMPARISON_SPECS),
                ),
                "intraday_trigger_result": trigger_row.get("trigger_result") or "",
                "intraday_market_data_status": trigger_row.get("market_data_status") or "",
                "activity_result": activity_row.get("activity_result") or "",
                "activity_evidence_level": activity_row.get("activity_evidence_level") or "",
                "scenario_outcome_branches": compact_outcome_branch_keys(item.get("outcome_branches")),
                "postmarket_focus_items": compact_point_focus(item.get("point_basis_ref")),
                "ai_task": (
                    "For this scenario, attribute the outcome separately to evidence families and "
                    "pairwise checks. Do not merge price trigger, activity evidence, and ranking "
                    "learning into one conclusion."
                ),
            }
        )
    return {
        "version": EVIDENCE_LEARNING_ATTRIBUTION_VERSION,
        "required": True,
        "attribution_field": EVIDENCE_LEARNING_ATTRIBUTION_FIELD,
        "required_attribution_fields": ATTRIBUTION_REQUIRED_FIELDS,
        "family_options": EVIDENCE_FAMILY_OPTIONS,
        "family_outcome_options": FAMILY_OUTCOME_OPTIONS,
        "pairwise_version": PAIRWISE_CROSS_EVIDENCE_VERSION,
        "pairwise_options": [spec.get("key") for spec in PAIRWISE_COMPARISON_SPECS],
        "ranking_effect_options": RANKING_EFFECT_OPTIONS,
        "weight_action_options": WEIGHT_ACTION_OPTIONS,
        "summary": build_summary(targets, rows),
        "targets": rows,
        "ai_instruction": (
            "Official postmarket AI review must state which evidence families helped, which "
            "misled, which were missing, and how each pairwise comparison should affect future "
            "manual ranking. Missing activity or missing market data must stay insufficient, "
            "not a proof of no action or no trigger."
        ),
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "full_account_id_allowed": False,
            "missing_activity_is_not_no_activity": True,
            "price_trigger_is_not_trade_activity": True,
        },
    }


def compact_evidence_learning_attribution_for_ai(report, limit=80):
    # type: (Any, int) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "attribution_field": data.get("attribution_field") or EVIDENCE_LEARNING_ATTRIBUTION_FIELD,
        "required_attribution_fields": data.get("required_attribution_fields")
        if isinstance(data.get("required_attribution_fields"), list)
        else [],
        "family_options": data.get("family_options") if isinstance(data.get("family_options"), list) else [],
        "family_outcome_options": data.get("family_outcome_options")
        if isinstance(data.get("family_outcome_options"), list)
        else [],
        "pairwise_version": data.get("pairwise_version") or "",
        "pairwise_options": data.get("pairwise_options") if isinstance(data.get("pairwise_options"), list) else [],
        "ranking_effect_options": data.get("ranking_effect_options")
        if isinstance(data.get("ranking_effect_options"), list)
        else [],
        "weight_action_options": data.get("weight_action_options")
        if isinstance(data.get("weight_action_options"), list)
        else [],
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "targets": [compact_attribution_target(item) for item in list_or_empty(data.get("targets"))[: int(limit)]],
        "ai_instruction": compact_text(data.get("ai_instruction"), 500),
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def evidence_learning_attribution_ok(report):
    # type: (Any) -> bool
    data = report if isinstance(report, dict) else {}
    required = data.get("required_attribution_fields") if isinstance(data.get("required_attribution_fields"), list) else []
    families = data.get("family_options") if isinstance(data.get("family_options"), list) else []
    pairwise = data.get("pairwise_options") if isinstance(data.get("pairwise_options"), list) else []
    targets = data.get("targets") if isinstance(data.get("targets"), list) else []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    return bool(
        data.get("version") == EVIDENCE_LEARNING_ATTRIBUTION_VERSION
        and data.get("required") is True
        and data.get("attribution_field") == EVIDENCE_LEARNING_ATTRIBUTION_FIELD
        and all(field in required for field in ATTRIBUTION_REQUIRED_FIELDS)
        and all(family in families for family in EVIDENCE_FAMILY_OPTIONS)
        and len(pairwise) >= len(PAIRWISE_COMPARISON_SPECS)
        and data.get("pairwise_version") == PAIRWISE_CROSS_EVIDENCE_VERSION
        and int_number(summary.get("scenario_target_count")) > 0
        and int_number(summary.get("attribution_target_count")) == len(targets)
        and len(targets) > 0
        and all(attribution_target_ok(item) for item in targets)
        and safety.get("manual_review_only") is True
        and safety.get("broker_action_allowed") is False
        and safety.get("order_or_cancel_allowed") is False
        and safety.get("credentials_allowed") is False
        and safety.get("raw_tick_stream_allowed") is False
        and safety.get("price_trigger_is_not_trade_activity") is True
        and safety.get("missing_activity_is_not_no_activity") is True
    )


def attribution_target_ok(item):
    # type: (Any) -> bool
    data = item if isinstance(item, dict) else {}
    family = data.get("family_status") if isinstance(data.get("family_status"), dict) else {}
    pairwise = data.get("pairwise_matrix") if isinstance(data.get("pairwise_matrix"), dict) else {}
    family_rows = list_or_empty(family.get("rows"))
    family_statuses = list_or_empty(family.get("statuses"))
    pairwise_rows = list_or_empty(pairwise.get("rows"))
    pairwise_statuses = list_or_empty(pairwise.get("statuses"))
    return bool(
        data.get("code")
        and data.get("scenario_key")
        and (len(family_rows) >= 6 or len(family_statuses) >= len(EVIDENCE_FAMILY_OPTIONS))
        and pairwise.get("version") == PAIRWISE_CROSS_EVIDENCE_VERSION
        and (len(pairwise_rows) >= len(PAIRWISE_COMPARISON_SPECS) or len(pairwise_statuses) >= len(PAIRWISE_COMPARISON_SPECS))
    )


def build_summary(scenario_targets, rows):
    # type: (Any, List[Dict[str, Any]]) -> Dict[str, Any]
    codes = []
    trigger_context = 0
    activity_context = 0
    missing_activity = 0
    family_ready = 0
    pairwise_ready = 0
    for item in rows:
        code = normalize_code(item.get("code"))
        if code and code not in codes:
            codes.append(code)
        if item.get("intraday_trigger_result"):
            trigger_context += 1
        if item.get("activity_result"):
            activity_context += 1
        if item.get("activity_result") == "unverified_activity_gap":
            missing_activity += 1
        if len(list_or_empty(dict_or_empty(item.get("family_status")).get("rows"))) >= 6:
            family_ready += 1
        if len(list_or_empty(dict_or_empty(item.get("pairwise_matrix")).get("rows"))) >= len(PAIRWISE_COMPARISON_SPECS):
            pairwise_ready += 1
    return {
        "scenario_target_count": len(scenario_targets) if isinstance(scenario_targets, list) else 0,
        "attribution_target_count": len(rows),
        "code_count": len(codes),
        "code_sample": codes[:20],
        "target_with_intraday_trigger_context_count": trigger_context,
        "target_with_activity_context_count": activity_context,
        "missing_activity_target_count": missing_activity,
        "family_status_target_count": family_ready,
        "pairwise_matrix_target_count": pairwise_ready,
    }


def compact_attribution_target(item):
    # type: (Any) -> Dict[str, Any]
    data = item if isinstance(item, dict) else {}
    return {
        "code": data.get("code") or "",
        "scenario_key": data.get("scenario_key") or "",
        "action_type": data.get("action_type") or "",
        "family_status": compact_family_status_minimal(data.get("family_status")),
        "pairwise_matrix": compact_pairwise_matrix_minimal(data.get("pairwise_matrix")),
        "intraday_trigger_result": data.get("intraday_trigger_result") or "",
        "intraday_market_data_status": data.get("intraday_market_data_status") or "",
        "activity_result": data.get("activity_result") or "",
        "activity_evidence_level": data.get("activity_evidence_level") or "",
    }


def compact_family_status_minimal(priority_status):
    # type: (Any) -> Dict[str, Any]
    data = priority_status if isinstance(priority_status, dict) else {}
    row_by_key = {}
    for row in list_or_empty(data.get("rows"))[:6]:
        if not isinstance(row, dict):
            continue
        row_by_key[str(row.get("key") or "")] = row.get("current_status") or ""
    return {
        "statuses": [row_by_key.get(key, "") for key in EVIDENCE_FAMILY_OPTIONS],
    }


def compact_pairwise_matrix_minimal(matrix):
    # type: (Any) -> Dict[str, Any]
    data = matrix if isinstance(matrix, dict) else {}
    row_by_key = {}
    for row in list_or_empty(data.get("rows"))[: len(PAIRWISE_COMPARISON_SPECS)]:
        if not isinstance(row, dict):
            continue
        row_by_key[str(row.get("key") or "")] = row.get("status") or ""
    return {
        "version": data.get("version") or PAIRWISE_CROSS_EVIDENCE_VERSION,
        "statuses": [row_by_key.get(spec.get("key") or "", "") for spec in PAIRWISE_COMPARISON_SPECS],
    }


def compact_family_status(priority_status):
    # type: (Any) -> Dict[str, Any]
    data = priority_status if isinstance(priority_status, dict) else {}
    rows = []
    for row in list_or_empty(data.get("rows"))[:8]:
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                "priority": row.get("priority"),
                "key": row.get("key") or "",
                "role": row.get("role") or "",
                "current_status": row.get("current_status") or "",
                "score_band": row.get("score_band") or "",
                "score": row.get("score"),
                "hard_gate": bool(row.get("hard_gate")),
                "missing_input_count": int_number(row.get("missing_input_count")),
                "decision_effect": compact_text(row.get("decision_effect"), 120),
                "missing_policy": compact_text(row.get("missing_policy"), 120),
            }
        )
    return {
        "version": data.get("version") or "",
        "text": compact_text(data.get("text"), 200),
        "row_count": data.get("row_count") or len(rows),
        "ready_row_count": data.get("ready_row_count") or 0,
        "cross_status_counts": data.get("cross_status_counts")
        if isinstance(data.get("cross_status_counts"), dict)
        else {},
        "rows": rows,
    }


def compact_outcome_branch_keys(outcome):
    # type: (Any) -> List[str]
    data = outcome if isinstance(outcome, dict) else {}
    branches = data.get("branches") if isinstance(data.get("branches"), list) else []
    result = []
    for item in branches[:6]:
        if isinstance(item, dict) and item.get("key"):
            result.append(str(item.get("key")))
    return result


def compact_point_focus(point_ref):
    # type: (Any) -> List[str]
    data = point_ref if isinstance(point_ref, dict) else {}
    return [compact_text(item, 90) for item in list_or_empty(data.get("postmarket_review_focus_items"))[:5]]


def row_index(rows):
    # type: (Any) -> Dict[str, Dict[str, Any]]
    result = {}
    for row in list_or_empty(rows):
        if not isinstance(row, dict):
            continue
        code = normalize_code(row.get("code"))
        scenario_key = str(row.get("scenario_key") or "").strip()
        key = "{}|{}".format(code, scenario_key)
        if code and scenario_key and key not in result:
            result[key] = row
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


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= int(limit):
        return text
    return text[: max(0, int(limit) - 3)] + "..."
