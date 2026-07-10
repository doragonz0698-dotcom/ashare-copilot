from typing import Any, Dict, List

from analysis.cross_evidence_matrix import PAIRWISE_CROSS_EVIDENCE_VERSION


OBJECTIVE_EVIDENCE_CONTRACT_VERSION = "2026-07-05-objective-evidence-matrix-v4"
ROW_EVIDENCE_PRIORITY_VERSION = "2026-07-04-row-evidence-priority-v2"
POINT_EVIDENCE_ADJUSTMENT_VERSION = "2026-07-05-point-evidence-applied-v1"
STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS = 2
STRUCTURED_CONTEXT_EXPANSION_FIELDS = [
    "category",
    "trigger_reason",
    "comparison_target",
    "decision_effect",
    "verification",
]


def build_objective_evidence_contract(kind="", summary=None):
    # type: (str, Any) -> Dict[str, Any]
    summary = summary if isinstance(summary, dict) else {}
    return {
        "version": OBJECTIVE_EVIDENCE_CONTRACT_VERSION,
        "kind": str(kind or "objective_evidence"),
        "purpose": (
            "Force every holding-plan, premarket, and postmarket review to prove that it is not merely using "
            "current price, price action, holdings, or cash. Missing evidence must remain visible."
        ),
        "required_evidence_families": build_required_evidence_families(summary),
        "required_cross_checks": build_required_cross_checks(),
        "priority_order": [
            "1. Hard constraints: current holdings, cash, sellable quantity, permissions, and risk budget.",
            "2. Local historical price action and broad candidate strength.",
            "3. Sector, industry, and broad-market structure.",
            "4. International, macro, policy, FX, commodity, and news context.",
            "5. Company reports, earnings, announcements, events, and explicit risks.",
            "6. Read-only order/trade activity evidence and AI-reviewed postmarket memory.",
            "7. AI-added context-specific checks beyond the fixed list.",
        ],
        "row_evidence_priority_matrix": {
            "required": True,
            "version": ROW_EVIDENCE_PRIORITY_VERSION,
            "required_fields": [
                "priority",
                "key",
                "role",
                "weight",
                "score_band",
                "current_status",
                "expected_proof",
                "decision_effect",
                "missing_policy",
                "hard_gate",
            ],
            "policy": (
                "Every row must state what each evidence family is expected to prove, how it affects the manual "
                "plan, and how missing/conflicting evidence should be treated. Text-only priority summaries are "
                "insufficient for formal AI/manual review."
            ),
            "explanation_only": True,
            "does_not_change_ranking_or_points": True,
        },
        "pairwise_cross_evidence_matrix": {
            "required": True,
            "version": PAIRWISE_CROSS_EVIDENCE_VERSION,
            "required_fields": [
                "priority",
                "key",
                "left_family",
                "right_family",
                "comparison_type",
                "status",
                "decision_effect",
                "missing_policy",
                "postmarket_review_focus",
            ],
            "required_pairs": [
                "company_event_vs_price",
                "news_vs_price_level",
                "price_move_vs_news",
                "sector_market_vs_stock",
                "activity_vs_position_plan",
                "review_memory_vs_selection",
            ],
            "policy": (
                "Every formal row must carry pairwise evidence comparisons so AI/manual review can judge not only "
                "which evidence families exist, but how they support, contradict, or fail to explain each other."
            ),
            "explanation_only": True,
            "does_not_change_ranking_or_points": True,
        },
        "point_evidence_adjustment": {
            "required": True,
            "version": POINT_EVIDENCE_ADJUSTMENT_VERSION,
            "required_fields": [
                "buy_size_multiplier",
                "buy_extra_pullback_pct",
                "sell_cap_above_price_pct",
                "risk_tighten_below_price_pct",
                "evidence_gaps",
                "applied_actions",
                "manual_only",
                "broker_instruction",
            ],
            "policy": (
                "Row evidence must not stop at explanation. Before the frozen plan is AI-reviewed, local draft "
                "buy size, buy observation level, profit-taking, and risk-control observation levels must carry "
                "a read-only evidence adjustment derived from confidence, conflicts, missing company/news/sector "
                "context, and missing read-only order/trade activity. This remains manual reference only."
            ),
            "manual_only": True,
            "broker_instruction_allowed": False,
        },
        "cadence": {
            "premarket_holding_plan": "once_per_trading_day_before_open",
            "premarket_brief": "once_per_trading_day_before_open",
            "premarket_operation_scenario_contract_required": True,
            "premarket_operation_scenario_field": "scenario_plan",
            "intraday_dashboard": "draft_comparison_and_alerts_only",
            "postmarket_review": "after_close_ai_reviewed_before_learning_write",
        },
        "learning_loop": {
            "required": True,
            "official_learning_requires_ai": True,
            "postmarket_must_compare_decision_lineage": True,
            "decision_lineage_field": "decision_lineage",
            "drafts_may_not_change_ranking": True,
            "rank_adjustment_field": "memory_rank_adjustment",
            "current_official_learning_count": int_or_zero(summary.get("official_postmarket_learning_count")),
            "current_memory_rank_adjustment_count": int_or_zero(summary.get("memory_rank_adjustment_count")),
        },
        "activity_policy": {
            "current_day_snapshot_required_for_current_activity": True,
            "historical_activity_requires_archives_or_verified_broker_api": True,
            "historical_activity_min_distinct_archive_days": 20,
            "historical_activity_count_without_distinct_dates_is_insufficient": True,
            "date_matched_archive_required_for_target_day_activity": True,
            "missing_activity_is_not_no_activity": True,
            "status_file_is_diagnostic_only": True,
            "activity_archive_index_required": True,
            "activity_archive_index_path": str(summary.get("activity_archive_index_path") or ""),
            "activity_archive_index_available": bool(summary.get("activity_archive_index_available")),
            "activity_archive_index_generated_at": str(summary.get("activity_archive_index_generated_at") or ""),
            "activity_archive_index_archive_count": int_or_zero(summary.get("activity_archive_index_archive_count")),
            "activity_archive_index_distinct_archive_days": int_or_zero(summary.get("activity_archive_index_distinct_days")),
            "activity_archive_index_required_distinct_archive_days": int_or_zero(summary.get("activity_archive_index_required_days")) or 20,
            "activity_archive_index_code_count": int_or_zero(summary.get("activity_archive_index_code_count")),
            "activity_archive_index_order_count": int_or_zero(summary.get("activity_archive_index_order_count")),
            "activity_archive_index_trade_count": int_or_zero(summary.get("activity_archive_index_trade_count")),
            "activity_archive_index_policy_ready": bool(summary.get("activity_archive_index_policy_ready")),
            "activity_archive_index_day_sample": list_or_empty(summary.get("activity_archive_index_day_sample")),
            "empty_activity_archive_index_is_not_no_activity": True,
            "missing_activity_archives_are_evidence_gap": True,
            "current_status": str(summary.get("activity_evidence_status") or ""),
            "current_label": str(summary.get("activity_evidence_label") or ""),
            "current_snapshot_date": str(summary.get("activity_snapshot_date") or ""),
            "current_snapshot_available": bool(summary.get("activity_snapshot_available")),
            "activity_archive_count": int_or_zero(summary.get("activity_archive_snapshot_count")),
            "historical_activity_distinct_archive_days": int_or_zero(summary.get("activity_distinct_archive_days")),
            "historical_activity_archive_policy_ready": bool(summary.get("activity_archive_policy_ready")),
            "historical_activity_archive_day_sample": list_or_empty(summary.get("activity_archive_day_sample")),
            "activity_historical_code_count": int_or_zero(summary.get("activity_historical_code_count")),
            "broker_historical_backfill_available": bool(summary.get("activity_interface_broker_historical_backfill_available")),
        },
        "ai_context_expansion": {
            "required": True,
            "min_distinct_categories": 2,
            "matched_categories_must_be_exposed": True,
            "matched_categories_field": "quality_gate.matched_extra_context_checks",
            "count_without_category_list_is_insufficient": True,
            "structured_context_expansion_required": True,
            "structured_context_expansion_min_items": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
            "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
            "structured_context_expansion_field": "quality_gate.structured_context_expansion_items",
            "structured_context_expansion_policy": (
                "AI-added checks must include category, trigger reason, comparison target, decision effect, "
                "and later verification. Category hits alone are insufficient."
            ),
            "examples": [
                "liquidity_volume_gap",
                "valuation_earnings_sensitivity",
                "related_index_etf",
                "sector_crowding_rotation",
                "policy_fx_commodity",
                "event_realization_risk",
            ],
            "generic_extra_check_text_is_insufficient": True,
        },
        "safety_boundary": {
            "manual_review_only": True,
            "no_broker_action": True,
            "no_order_or_cancel": True,
            "no_credentials": True,
            "no_raw_tick_ai": True,
            "compact_ai_packages_only": True,
        },
    }


def build_objective_evidence_matrix(completion_checks):
    # type: (Any) -> Dict[str, Any]
    checks = completion_checks if isinstance(completion_checks, list) else []
    requirements = [
        matrix_item("selected_holding_plan_boundary", "Recommended holdings are a small subtractive portfolio, not the watchlist/sample pool.", checks),
        matrix_item("multi_evidence_basis", "Selection and price levels use cross-evidence, not only price/cash/position.", checks),
        matrix_item("formal_ai_artifacts", "Premarket brief and frozen holding plan are AI-reviewed and pass context-expansion quality gates.", checks),
        matrix_item("premarket_freeze_and_brief", "Plan and brief are frozen before open with operation scenarios for buy/replenish, profit-taking/T, risk-control, and wait cases.", checks),
        matrix_item("today_open_base_loop", "The base manual loop is usable before today's open without claiming formal account-plan readiness.", checks),
        matrix_item("official_plan_stability", "The AI-reviewed official premarket plan remains fixed and cannot be overwritten by non-AI drafts.", checks),
        matrix_item("realtime_quote_monitoring", "Live quote monitoring is proven in the current runtime, not assumed from direct mode.", checks),
        matrix_item("holdings_cash_constraints", "Holdings, cash, and sellable shares constrain analysis without becoming execution.", checks),
        matrix_item("current_activity_evidence", "Base activity loop uses explicit inferred_activity; read-only order/trade evidence calibrates it when available.", checks),
        matrix_item("historical_activity_coverage", "Historical order/trade behavior is enhanced calibration; missing archives are gaps, not blockers for the base loop.", checks),
        matrix_item("postmarket_review_memory", "Postmarket review compares outcomes against the premarket formation lineage and writes memory only after AI approval.", checks),
        matrix_item("learning_affects_future_ranking", "Official learning samples visibly affect future ranking only after AI-reviewed write-memory.", checks),
        matrix_item("secret_and_ai_package_safety", "OpenAI and local secret boundaries remain compact-package only and no raw ticks/credentials.", checks),
        matrix_item("read_only_execution_safety", "No trading execution functions or broker-control paths exist in this phase.", checks),
    ]
    counts = {"ready": 0, "warning": 0, "missing": 0}
    for item in requirements:
        status = item.get("status") if item.get("status") in counts else "missing"
        counts[status] += 1
    overall = "ready"
    if counts.get("missing"):
        overall = "missing"
    elif counts.get("warning"):
        overall = "warning"
    return {
        "version": OBJECTIVE_EVIDENCE_CONTRACT_VERSION,
        "overall_status": overall,
        "status_counts": counts,
        "requirements": requirements,
        "rule": "A requirement is complete only when its authoritative proof check is ready; diagnostics and drafts do not count as evidence.",
    }


def matrix_item(key, objective, checks):
    # type: (str, str, List[Any]) -> Dict[str, Any]
    check = find_check(checks, key)
    return {
        "key": key,
        "objective": objective,
        "status": str(check.get("status") or "missing"),
        "status_label": str(check.get("status_label") or ""),
        "detail": compact_text(check.get("detail"), 240),
        "proof": [compact_text(item, 220) for item in (check.get("evidence") or [])[:6]],
        "next_action": compact_text(check.get("next_action"), 220),
    }


def compact_objective_evidence_for_ai(contract):
    # type: (Any) -> Dict[str, Any]
    contract = contract if isinstance(contract, dict) else {}
    return {
        "version": contract.get("version") or OBJECTIVE_EVIDENCE_CONTRACT_VERSION,
        "kind": contract.get("kind") or "",
        "purpose": compact_text(contract.get("purpose"), 260),
        "required_evidence_families": contract.get("required_evidence_families") or [],
        "required_cross_checks": contract.get("required_cross_checks") or [],
        "priority_order": contract.get("priority_order") or [],
        "row_evidence_priority_matrix": contract.get("row_evidence_priority_matrix") or {},
        "pairwise_cross_evidence_matrix": contract.get("pairwise_cross_evidence_matrix") or {},
        "point_evidence_adjustment": contract.get("point_evidence_adjustment") or {},
        "cadence": contract.get("cadence") or {},
        "learning_loop": contract.get("learning_loop") or {},
        "activity_policy": contract.get("activity_policy") or {},
        "ai_context_expansion": contract.get("ai_context_expansion") or {},
        "safety_boundary": contract.get("safety_boundary") or {},
    }


def build_required_evidence_families(summary):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    return [
        evidence_family("position_cash_risk", "Holdings/cash/risk and sellable-share constraints", "hard_constraint", True, summary.get("holdings_status") or summary.get("position_status") or ""),
        evidence_family("historical_price_action", "Local historical bars, trend, volume, drawdown, and candidate strength", "primary_filter", True, summary.get("basis_historical_price_action_status") or ""),
        evidence_family("sector_market_structure", "Industry, sector, index, and broad-market comparison", "cross_check", True, "available" if summary.get("market_benchmark_available") else ""),
        evidence_family("global_macro_news", "International, macro, policy, FX, commodity, and news context", "cross_check", True, "available" if int_or_zero(summary.get("research_notes_macro_count")) or int_or_zero(summary.get("external_macro_count")) else ""),
        evidence_family("company_events_reports", "Company reports, earnings, announcements, events, and explicit risks", "cross_check", True, "available" if int_or_zero(summary.get("research_notes_company_count")) or int_or_zero(summary.get("external_company_count")) else ""),
        evidence_family("trading_activity_memory", "Read-only order/trade activity and AI-reviewed postmarket memory", "hard_gap_if_missing", True, summary.get("activity_evidence_status") or ""),
        evidence_family("ai_context_expansion", "AI-added context-specific checks beyond the fixed list", "quality_gate", True, "required_min_2"),
    ]


def evidence_family(key, label, priority_role, required, current_status):
    # type: (str, str, str, bool, Any) -> Dict[str, Any]
    return {
        "key": key,
        "label": label,
        "priority_role": priority_role,
        "required": bool(required),
        "current_status": str(current_status or ""),
    }


def build_required_cross_checks():
    # type: () -> List[Dict[str, Any]]
    labels = [
        "Company reports/events versus specific price levels.",
        "News and risk events versus specific price levels.",
        "Price action versus the claimed news/event explanation.",
        "Industry and broad-market structure versus the individual stock trend.",
        "Read-only order/trade behavior versus the current position plan.",
        "Prior AI-reviewed postmarket lessons versus the current selection reason.",
        "AI-added context checks beyond the user's examples.",
    ]
    result = []
    for index, label in enumerate(labels, start=1):
        item = {
            "priority": index,
            "label": label,
            "required": True,
        }
        if index == len(labels):
            item["min_distinct_categories"] = 2
        result.append(item)
    return result


def find_check(checks, key):
    # type: (List[Any], str) -> Dict[str, Any]
    for item in checks:
        if isinstance(item, dict) and item.get("key") == key:
            return item
    return {}


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."
