from typing import Any, Dict, List


LEARNING_RANK_CONTRACT_VERSION = "2026-07-05-learning-rank-contract-v1"

LEARNING_SIGNAL_REQUIRED_FIELDS = [
    "code",
    "direction",
    "magnitude",
    "reason",
    "evidence_family",
    "scenario_key",
    "scenario_result",
    "confidence",
    "verification",
]

LEARNING_SIGNAL_DIRECTIONS = [
    "raise_priority",
    "reduce_priority",
    "watch_only",
    "no_change",
]


def build_learning_rank_contract(scenario_targets=None, activity_gap_policy=None, activity_history=None):
    # type: (Any, Any, Any) -> Dict[str, Any]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    activity_gap = activity_gap_policy if isinstance(activity_gap_policy, dict) else {}
    history = activity_history if isinstance(activity_history, dict) else {}
    codes = unique_codes(targets)
    return {
        "version": LEARNING_RANK_CONTRACT_VERSION,
        "required": True,
        "purpose": (
            "Make postmarket learning actionable for later holding-plan ranking without turning "
            "a review into a broker action. The AI review should identify which premarket "
            "assumptions were validated, invalidated, not triggered, or still unverified."
        ),
        "official_source_requirements": {
            "official_review_required": True,
            "ai_review_status_required": "ok",
            "drafts_may_not_affect_ranking": True,
            "quality_failed_reviews_may_not_affect_ranking": True,
            "raw_text_classification_is_fallback_only": True,
        },
        "signal_field": "learning_rank_signals",
        "required_signal_fields": LEARNING_SIGNAL_REQUIRED_FIELDS,
        "allowed_directions": LEARNING_SIGNAL_DIRECTIONS,
        "direction_policy": {
            "raise_priority": "Use only when the scenario was validated by price/sector/company context and evidence gaps did not drive the result.",
            "reduce_priority": "Use when the scenario failed, risk broke, evidence contradicted the premise, or the same error should be avoided.",
            "watch_only": "Use when the idea remains plausible but was not triggered or evidence is incomplete.",
            "no_change": "Use when the outcome does not teach a durable ranking lesson.",
        },
        "magnitude_policy": {
            "min": -90,
            "max": 45,
            "default_raise_priority": 25,
            "default_reduce_priority": -65,
            "default_watch_only": -15,
            "cap_policy": "Local ranking clamps every applied memory adjustment again before sorting.",
        },
        "evidence_family_options": [
            "price_action",
            "sector_market",
            "global_macro_news",
            "company_event",
            "activity_execution",
            "risk_discipline",
            "liquidity_volume",
            "valuation_earnings",
            "memory_pattern",
            "missing_evidence",
        ],
        "activity_gap_policy": {
            "missing_activity_is_not_no_activity": bool(activity_gap.get("missing_activity_is_not_no_activity", True)),
            "same_day_snapshot_or_date_matched_archive_required_for_activity_claim": bool(
                activity_gap.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim", True)
            ),
            "activity_gap_must_be_visible_to_ai": bool(activity_gap.get("activity_gap_must_be_visible_to_ai", True)),
            "historical_activity_gap_must_be_visible_to_ai": bool(
                activity_gap.get("historical_activity_gap_must_be_visible_to_ai", True)
            ),
            "local_distinct_archive_days": int_number(history.get("local_distinct_archive_days")),
            "required_distinct_archive_days": int_number(history.get("required_distinct_archive_days")),
        },
        "target_scope": {
            "scenario_target_count": len(targets),
            "code_count": len(codes),
            "code_sample": codes[:20],
        },
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "full_account_id_allowed": False,
        },
    }


def build_learning_rank_signal_targets(scenario_targets, limit=60):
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
        result.append(
            {
                "code": code,
                "name": item.get("name") or code,
                "scenario_key": scenario_key,
                "scenario_label": item.get("scenario_label") or "",
                "action_type": item.get("action_type") or "",
                "trigger": item.get("trigger") or "",
                "plan_core": bool(item.get("plan_core")),
                "preselection_confidence": item.get("preselection_evidence_confidence") or "",
                "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
                "evidence_priority_text": (item.get("evidence_priority_status") or {}).get("text")
                if isinstance(item.get("evidence_priority_status"), dict)
                else "",
                "pairwise_summary": summarize_pairwise(item.get("pairwise_cross_evidence_matrix")),
                "success_review": item.get("success_review") or "",
                "failure_review": item.get("failure_review") or "",
                "learning_question": (
                    "If this scenario teaches a durable lesson, emit one learning_rank_signals item "
                    "for this code with direction, magnitude, evidence_family, scenario_result, "
                    "confidence, reason, and verification."
                ),
            }
        )
        if len(result) >= int(limit):
            break
    return result


def compact_learning_rank_contract_for_ai(contract):
    # type: (Any) -> Dict[str, Any]
    data = contract if isinstance(contract, dict) else {}
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "signal_field": data.get("signal_field") or "learning_rank_signals",
        "required_signal_fields": data.get("required_signal_fields") if isinstance(data.get("required_signal_fields"), list) else [],
        "allowed_directions": data.get("allowed_directions") if isinstance(data.get("allowed_directions"), list) else [],
        "official_source_requirements": data.get("official_source_requirements") if isinstance(data.get("official_source_requirements"), dict) else {},
        "magnitude_policy": data.get("magnitude_policy") if isinstance(data.get("magnitude_policy"), dict) else {},
        "activity_gap_policy": data.get("activity_gap_policy") if isinstance(data.get("activity_gap_policy"), dict) else {},
        "target_scope": data.get("target_scope") if isinstance(data.get("target_scope"), dict) else {},
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def learning_rank_contract_ok(contract):
    # type: (Any) -> bool
    data = contract if isinstance(contract, dict) else {}
    required_fields = data.get("required_signal_fields") if isinstance(data.get("required_signal_fields"), list) else []
    directions = data.get("allowed_directions") if isinstance(data.get("allowed_directions"), list) else []
    source = data.get("official_source_requirements") if isinstance(data.get("official_source_requirements"), dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    return bool(
        data.get("version") == LEARNING_RANK_CONTRACT_VERSION
        and data.get("required") is True
        and data.get("signal_field") == "learning_rank_signals"
        and all(field in required_fields for field in LEARNING_SIGNAL_REQUIRED_FIELDS)
        and all(direction in directions for direction in LEARNING_SIGNAL_DIRECTIONS)
        and source.get("official_review_required") is True
        and source.get("ai_review_status_required") == "ok"
        and source.get("drafts_may_not_affect_ranking") is True
        and source.get("quality_failed_reviews_may_not_affect_ranking") is True
        and source.get("raw_text_classification_is_fallback_only") is True
        and safety.get("manual_review_only") is True
        and safety.get("broker_action_allowed") is False
        and safety.get("order_or_cancel_allowed") is False
        and safety.get("credentials_allowed") is False
        and safety.get("raw_tick_stream_allowed") is False
    )


def summarize_pairwise(matrix):
    # type: (Any) -> Dict[str, int]
    data = matrix if isinstance(matrix, dict) else {}
    counts = data.get("status_counts") if isinstance(data.get("status_counts"), dict) else {}
    return {
        "supported": int_number(counts.get("supported")),
        "conflict": int_number(counts.get("conflict")),
        "needs_ai_review": int_number(counts.get("needs_ai_review")),
        "missing": int_number(counts.get("missing")),
    }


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
