from typing import Any, Dict, List

from analysis.cross_evidence_matrix import build_pairwise_cross_evidence_matrix, compact_pairwise_cross_evidence_matrix
from analysis.evidence_priority import build_evidence_priority_status


DECISION_LINEAGE_VERSION = "2026-07-04-decision-lineage-v1"


def build_decision_lineage(plan, kind="", source_path="", max_rows=15):
    # type: (Any, str, str, int) -> Dict[str, Any]
    """Build a compact, auditable record of how the premarket plan was formed."""
    if not isinstance(plan, dict) or not plan:
        return {
            "version": DECISION_LINEAGE_VERSION,
            "kind": str(kind or "decision_lineage"),
            "available": False,
            "reason": "No premarket holding plan was available.",
        }

    summary = dict_or_empty(plan.get("summary"))
    governance = dict_or_empty(plan.get("holding_plan_governance"))
    items = list_or_empty(plan.get("items"))
    ai_review = dict_or_empty(plan.get("ai_review"))
    quality_gate = dict_or_empty(ai_review.get("quality_gate"))
    row_lineage = build_row_lineage(items, max_rows=max_rows)
    evidence_gap = build_evidence_gap_summary(summary, governance, row_lineage)

    return {
        "version": DECISION_LINEAGE_VERSION,
        "kind": str(kind or "decision_lineage"),
        "available": True,
        "trading_date": plan.get("trading_date") or summary.get("trading_date") or "",
        "generated_at": plan.get("generated_at") or summary.get("generated_at") or "",
        "source_path": str(source_path or plan.get("_source_path") or ""),
        "source_artifacts": build_source_artifacts(plan, summary, source_path),
        "official_status": {
            "decision_status": plan.get("decision_status") or summary.get("decision_status") or "",
            "decision_status_label": plan.get("decision_status_label") or summary.get("decision_status_label") or "",
            "official_manual_reference": bool(plan.get("official_manual_reference")),
            "ai_status": ai_review.get("status") or summary.get("ai_status") or "",
            "quality_gate_status": quality_gate.get("status") or "",
            "official_policy": compact_text(plan.get("official_reference_policy"), 260),
        },
        "formation_cadence": {
            "premarket_plan_once_before_open": True,
            "intraday_dashboard_is_comparison_only": True,
            "postmarket_review_compares_against_this_trace": True,
            "official_learning_requires_ai": True,
        },
        "selection_boundary": build_selection_boundary(summary, governance),
        "formation_inputs": build_formation_inputs(summary),
        "evidence_gap_summary": evidence_gap,
        "row_lineage": row_lineage,
        "postmarket_review_requirements": {
            "compare_intraday_outcome_to_premarket_reasons": True,
            "compare_scenario_trigger_success_failure": True,
            "verify_activity_snapshot_or_same_day_archive": True,
            "missing_activity_is_not_no_activity": True,
            "review_whether_evidence_priority_was_validated": True,
            "write_learning_only_after_ai_ok": True,
            "required_questions": [
                "Did the intraday outcome validate or contradict the row's plan_reason and evidence_priority_status?",
                "Were buy, profit-taking, risk, or wait scenarios triggered, invalidated, or left untested?",
                "Which missing or conflicting evidence should change the next ranking weight?",
            ],
        },
        "safety_boundary": {
            "manual_review_only": True,
            "read_only_context": True,
            "no_broker_action": True,
            "no_order_or_cancel": True,
            "no_credentials": True,
            "no_raw_tick_ai": True,
            "compact_ai_package_only": True,
        },
    }


def compact_decision_lineage_for_ai(lineage, max_rows=12):
    # type: (Any, int) -> Dict[str, Any]
    data = dict_or_empty(lineage)
    if not data:
        return {}
    rows = list_or_empty(data.get("row_lineage"))
    return {
        "version": data.get("version") or DECISION_LINEAGE_VERSION,
        "available": bool(data.get("available")),
        "kind": data.get("kind") or "",
        "trading_date": data.get("trading_date") or "",
        "official_status": data.get("official_status") or {},
        "formation_cadence": data.get("formation_cadence") or {},
        "selection_boundary": data.get("selection_boundary") or {},
        "formation_inputs": data.get("formation_inputs") or {},
        "evidence_gap_summary": data.get("evidence_gap_summary") or {},
        "row_lineage": rows[:max_rows],
        "postmarket_review_requirements": data.get("postmarket_review_requirements") or {},
        "safety_boundary": data.get("safety_boundary") or {},
    }


def render_decision_lineage_markdown(lineage, heading="## 盘前形成脉络"):
    # type: (Any, str) -> List[str]
    data = dict_or_empty(lineage)
    if not data or not data.get("available"):
        return [
            heading,
            "",
            "- formation_lineage_version: {}".format(DECISION_LINEAGE_VERSION),
            "- 状态：缺少盘前形成脉络。",
            "",
        ]

    boundary = dict_or_empty(data.get("selection_boundary"))
    gap = dict_or_empty(data.get("evidence_gap_summary"))
    official = dict_or_empty(data.get("official_status"))
    lines = [
        heading,
        "",
        "- formation_lineage_version: {}".format(data.get("version") or DECISION_LINEAGE_VERSION),
        "- 计划状态：{}；AI={}；质量门={}".format(
            official.get("decision_status_label") or official.get("decision_status") or "--",
            official.get("ai_status") or "--",
            official.get("quality_gate_status") or "--",
        ),
        "- 小组合边界：推荐 {}/{}，总复核 {}/{}，自动减法 {}".format(
            boundary.get("recommended_holding_count") or 0,
            boundary.get("recommended_holding_limit") or 0,
            boundary.get("review_row_count") or 0,
            boundary.get("review_row_limit") or 0,
            boundary.get("automatic_subtraction_count") or 0,
        ),
        "- 形成证据缺口：冲突 {}，缺口 {}，自适应追问 {}，活动证据状态 {}".format(
            gap.get("conflict_count") or 0,
            gap.get("missing_count") or 0,
            gap.get("adaptive_review_total") or 0,
            gap.get("activity_evidence_status") or "--",
        ),
        "- 盘后复盘要求：按盘前理由、证据优先级、场景触发/失效、委托成交证据和自动减法结果逐项反查；只有 AI 复核通过后才写入正式学习记忆。",
        "",
    ]
    rows = list_or_empty(data.get("row_lineage"))
    if rows:
        lines.extend(["| 代码 | 名称 | 角色 | 形成理由 | 盘后反查重点 |", "|---|---|---|---|---|"])
        for row in rows[:8]:
            lines.append("| {} | {} | {} | {} | {} |".format(
                compact_table_text(row.get("code"), 18),
                compact_table_text(row.get("name"), 18),
                compact_table_text(row.get("selection_role"), 18),
                compact_table_text(row.get("formation_reason"), 60),
                compact_table_text(row.get("postmarket_focus"), 70),
            ))
        lines.append("")
    return lines


def build_source_artifacts(plan, summary, source_path):
    # type: (Dict[str, Any], Dict[str, Any], str) -> Dict[str, Any]
    return {
        "holding_plan_source_path": str(source_path or plan.get("_source_path") or ""),
        "premarket_report_path": str(plan.get("premarket_report_path") or ""),
        "source_generated_at": plan.get("source_generated_at") or summary.get("source_generated_at") or "",
        "snapshot_source": plan.get("snapshot_source") or "",
        "dashboard_url": plan.get("dashboard_url") or "",
    }


def build_selection_boundary(summary, governance):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    return {
        "observation_pool_role": "sample_pool_only",
        "recommended_holding_limit": int_or_zero(
            governance.get("recommended_holding_target")
            or summary.get("core_target")
            or summary.get("recommended_holding_limit")
            or 8
        ),
        "recommended_holding_count": int_or_zero(
            governance.get("recommended_holding_count")
            or summary.get("recommended_holding_count")
            or summary.get("core_included_count")
        ),
        "review_row_limit": int_or_zero(governance.get("review_row_limit") or summary.get("max_items") or 15),
        "review_row_count": int_or_zero(
            governance.get("review_row_count") or summary.get("review_row_count") or summary.get("included_count")
        ),
        "source_total": int_or_zero(governance.get("source_total") or summary.get("source_total")),
        "automatic_subtraction_count": int_or_zero(
            governance.get("automatic_subtraction_count") or summary.get("overflow_count")
        ),
        "buy_allocation_core_only": bool(summary.get("buy_allocation_core_only", True)),
        "buy_allocation_requires_candidate_signal": bool(summary.get("buy_allocation_requires_candidate_signal", True)),
        "daily_rebalance_policy": compact_text(
            governance.get("daily_rebalance_policy") or summary.get("daily_rebalance_policy"),
            220,
        ),
        "selection_policy": compact_text(governance.get("selection_policy") or summary.get("selection_policy"), 220),
        "subtraction_policy": compact_text(governance.get("subtraction_policy") or summary.get("subtraction_policy"), 220),
    }


def build_formation_inputs(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "position_cash_and_risk": {
            "required": True,
            "holding_count": int_or_zero(summary.get("holding_count")),
            "available_cash": summary.get("available_cash"),
            "sellable_constraint_visible": True,
        },
        "historical_price_action": {
            "required": True,
            "candidate_pool_count": int_or_zero(summary.get("candidate_pool_count")),
            "daily_bars_count": int_or_zero(summary.get("daily_bars_count")),
        },
        "sector_market_structure": {
            "required": True,
            "market_benchmark_available": bool(summary.get("market_benchmark_available")),
            "market_benchmark_sample_code_count": int_or_zero(summary.get("market_benchmark_sample_code_count")),
            "market_benchmark_latest_trade_date": summary.get("market_benchmark_latest_trade_date") or "",
        },
        "global_macro_and_news": {
            "required": True,
            "external_note_count": int_or_zero(summary.get("external_note_count")),
            "research_notes_macro_count": int_or_zero(summary.get("research_notes_macro_count")),
            "research_notes_risk_count": int_or_zero(summary.get("research_notes_risk_count")),
        },
        "company_fundamentals_events": {
            "required": True,
            "research_notes_company_count": int_or_zero(summary.get("research_notes_company_count")),
            "research_notes_sector_count": int_or_zero(summary.get("research_notes_sector_count")),
        },
        "trading_memory_and_activity": {
            "required": True,
            "activity_evidence_status": summary.get("activity_evidence_status") or "",
            "activity_snapshot_available": bool(summary.get("activity_snapshot_available")),
            "activity_archive_snapshot_count": int_or_zero(summary.get("activity_archive_snapshot_count")),
            "official_postmarket_learning_count": int_or_zero(summary.get("official_postmarket_learning_count")),
            "memory_rank_adjustment_count": int_or_zero(summary.get("memory_rank_adjustment_count")),
            "missing_activity_is_not_no_activity": True,
        },
    }


def build_evidence_gap_summary(summary, governance, rows):
    # type: (Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]) -> Dict[str, Any]
    conflict_count = int_or_zero(governance.get("evidence_rank_conflict_count") or summary.get("evidence_rank_conflict_count"))
    missing_count = int_or_zero(governance.get("evidence_rank_missing_count") or summary.get("evidence_rank_missing_count"))
    adaptive_total = int_or_zero(governance.get("adaptive_review_total") or summary.get("adaptive_review_total"))
    if not conflict_count:
        conflict_count = sum(int_or_zero(row.get("preselection_conflict_count")) for row in rows)
    if not missing_count:
        missing_count = sum(int_or_zero(row.get("preselection_missing_count")) for row in rows)
    if not adaptive_total:
        adaptive_total = sum(int_or_zero(row.get("adaptive_review_count")) for row in rows)
    return {
        "conflict_count": conflict_count,
        "missing_count": missing_count,
        "adaptive_review_total": adaptive_total,
        "evidence_rank_adjustment_count": int_or_zero(
            governance.get("evidence_rank_adjustment_count") or summary.get("evidence_rank_adjustment_count")
        ),
        "activity_evidence_status": summary.get("activity_evidence_status") or "",
        "activity_evidence_label": summary.get("activity_evidence_label") or "",
        "activity_snapshot_date": summary.get("activity_snapshot_date") or "",
        "activity_latest_archive_date": summary.get("activity_latest_archive_date") or "",
        "missing_activity_is_not_no_activity": True,
    }


def build_row_lineage(items, max_rows=15):
    # type: (List[Any], int) -> List[Dict[str, Any]]
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        evidence = dict_or_empty(item.get("decision_evidence"))
        point_basis = dict_or_empty(item.get("point_basis"))
        scenario_plan = dict_or_empty(item.get("scenario_plan"))
        scenarios = list_or_empty(scenario_plan.get("scenarios"))
        evidence_status = item.get("evidence_priority_status") or build_evidence_priority_status(evidence, point_basis, limit=6)
        pairwise_matrix = (
            item.get("pairwise_cross_evidence_matrix")
            or evidence.get("pairwise_cross_evidence_matrix")
            or build_pairwise_cross_evidence_matrix(evidence)
        )
        action_types = []
        for scenario in scenarios[:4]:
            if isinstance(scenario, dict) and scenario.get("action_type"):
                action_types.append(str(scenario.get("action_type")))
        result.append({
            "code": item.get("code") or "",
            "name": item.get("name") or item.get("code") or "",
            "plan_rank": item.get("plan_rank"),
            "selection_role": selection_role(item),
            "plan_core": bool(item.get("plan_core")),
            "buy_allocation_eligible": bool(item.get("buy_allocation_eligible")),
            "formation_reason": compact_text(
                item.get("plan_reason")
                or item.get("preselection_evidence_summary")
                or evidence.get("rationale_summary"),
                220,
            ),
            "evidence_priority_status": compact_text(evidence_status, 220),
            "pairwise_cross_evidence_matrix": compact_pairwise_cross_evidence_matrix(pairwise_matrix, limit=6),
            "preselection_evidence_score": item.get("preselection_evidence_score"),
            "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
            "preselection_confidence": item.get("preselection_evidence_confidence") or "",
            "preselection_supported_count": int_or_zero(item.get("preselection_supported_count")),
            "preselection_conflict_count": int_or_zero(item.get("preselection_conflict_count")),
            "preselection_missing_count": int_or_zero(item.get("preselection_missing_count")),
            "adaptive_review_count": int_or_zero(item.get("preselection_adaptive_review_count") or item.get("adaptive_review_count")),
            "point_levels": build_point_levels(item),
            "scenario_count": len(scenarios),
            "scenario_action_types": action_types,
            "primary_action": scenario_plan.get("primary_action") or "",
            "memory_rank_adjustment": item.get("memory_rank_adjustment"),
            "memory_rank_reason": compact_text(item.get("memory_rank_reason"), 160),
            "postmarket_focus": build_postmarket_focus(item, evidence_status, scenarios),
        })
        if len(result) >= max_rows:
            break
    return result


def selection_role(item):
    # type: (Dict[str, Any]) -> str
    if item.get("plan_core"):
        return "recommended_holding"
    if item.get("position") or item.get("available_position"):
        return "held_review"
    return "extended_review"


def build_point_levels(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "buy_price": item.get("planned_buy_price") if item.get("planned_buy_price") is not None else item.get("buy_price"),
        "buy_shares": item.get("buy_shares"),
        "profit_take_price": item.get("planned_sell_price") if item.get("planned_sell_price") is not None else item.get("profit_take_price"),
        "profit_take_shares": item.get("sell_shares") if item.get("sell_shares") is not None else item.get("profit_take_shares"),
        "risk_price": item.get("planned_risk_price") if item.get("planned_risk_price") is not None else item.get("risk_price"),
        "risk_shares": item.get("risk_shares"),
        "position": item.get("position"),
        "available_position": item.get("available_position"),
    }


def build_postmarket_focus(item, evidence_status, scenarios):
    # type: (Dict[str, Any], Any, List[Any]) -> str
    scenario_labels = []
    for scenario in scenarios[:3]:
        if isinstance(scenario, dict):
            label = scenario.get("label") or scenario.get("action_type") or scenario.get("key")
            if label:
                scenario_labels.append(str(label))
    parts = []
    if item.get("plan_reason"):
        parts.append("reason: {}".format(compact_text(item.get("plan_reason"), 80)))
    if evidence_status:
        parts.append("evidence: {}".format(compact_text(evidence_status, 80)))
    if scenario_labels:
        parts.append("scenarios: {}".format(",".join(scenario_labels)))
    parts.append("review trigger success/failure and whether ranking weight should change")
    return compact_text("; ".join(parts), 260)


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def compact_text(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    limit = int(limit or 120)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def compact_table_text(value, limit):
    # type: (Any, int) -> str
    return compact_text(value, limit).replace("|", "/")
