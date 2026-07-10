from typing import Any, Dict, List

from analysis.cross_evidence_matrix import PAIRWISE_CROSS_EVIDENCE_VERSION
from analysis.decision_evidence import REQUIRED_CROSS_CHECKS, decision_basis_priority_model
from analysis.evidence_priority import EVIDENCE_PRIORITY_VERSION


CONTRACT_VERSION = "2026-07-05-decision-basis-cadence-v4"
MIN_EXTRA_CONTEXT_CHECK_CATEGORIES = 2
STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS = 2
STRUCTURED_CONTEXT_EXPANSION_FIELDS = [
    "category",
    "trigger_reason",
    "comparison_target",
    "decision_effect",
    "verification",
]
POINT_EVIDENCE_ADJUSTMENT_VERSION = "2026-07-05-point-evidence-applied-v1"


def build_decision_basis_contract(summary):
    # type: (Any) -> Dict[str, Any]
    """Machine-checkable basis/cadence contract for the daily holding plan.

    This contract is deliberately policy/evidence metadata. It does not score a
    row, call AI, query a broker account, or create any trading instruction.
    """
    summary = summary if isinstance(summary, dict) else {}
    evidence_model = decision_basis_priority_model()
    formal = summary.get("formal_workflow_contract") if isinstance(summary.get("formal_workflow_contract"), dict) else {}
    review = summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}
    holding = summary.get("holding_recommendation_contract") if isinstance(summary.get("holding_recommendation_contract"), dict) else {}
    frozen = summary.get("official_frozen_plan") if isinstance(summary.get("official_frozen_plan"), dict) else {}
    activity = build_activity_policy(summary)
    cadence = build_cadence_policy(summary, formal, frozen)
    ai_policy = build_ai_policy(review, formal)
    cross_checks = build_required_cross_checks()
    evidence_keys = [str(item.get("key") or "") for item in evidence_model if isinstance(item, dict)]
    missing_basis = [
        key
        for key in (
            "position_cash_and_risk",
            "historical_price_action",
            "sector_market_structure",
            "global_macro_and_news",
            "company_fundamentals_events",
            "trading_memory_and_activity",
        )
        if key not in evidence_keys
    ]
    violations = []
    if missing_basis:
        violations.append("missing_evidence_priority_family")
    if len(cross_checks) < len(REQUIRED_CROSS_CHECKS) + 1:
        violations.append("missing_required_cross_checks")
    if not bool(summary.get("ai_required_for_final_plan")):
        violations.append("final_plan_ai_gate_missing")
    if bool(summary.get("official_plan")):
        violations.append("live_daily_plan_marked_official")
    if formal and formal.get("live_daily_plan_role") != "draft_and_intraday_comparison_only":
        violations.append("live_daily_plan_role_drift")
    if formal and formal.get("intraday_live_recompute_can_change_official_plan") is not False:
        violations.append("intraday_recompute_can_change_official_plan")
    if formal and formal.get("postmarket_learning_source") != "ai_reviewed_postmarket_review_only":
        violations.append("postmarket_learning_gate_drift")
    if holding and holding.get("recommended_holding_hard_limit") and int_or_zero(holding.get("recommended_holding_hard_limit")) > 8:
        violations.append("recommended_holding_limit_drift")
    if holding and holding.get("review_hard_limit") and int_or_zero(holding.get("review_hard_limit")) > 15:
        violations.append("review_row_limit_drift")

    return {
        "version": CONTRACT_VERSION,
        "status": "ready" if not violations else "violation",
        "purpose": "把选股依据、点位依据、盘前/盘中/盘后节奏和学习闭环变成可审计规则，防止系统退化成只看盘面或资金的普通扫描器。",
        "evidence_priority_model": evidence_model,
        "row_evidence_priority_status_version": EVIDENCE_PRIORITY_VERSION,
        "row_evidence_priority_matrix_required": True,
        "row_evidence_priority_required_fields": [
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
        "row_evidence_priority_policy": (
            "Every recommended or review row must carry a machine-readable evidence priority matrix, not only a "
            "short text summary. The matrix must explain what each evidence family proves, how it can affect the "
            "manual plan, and why missing evidence cannot be counted as support."
        ),
        "pairwise_cross_evidence_matrix_required": True,
        "pairwise_cross_evidence_matrix_version": PAIRWISE_CROSS_EVIDENCE_VERSION,
        "pairwise_cross_evidence_required_fields": [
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
        "pairwise_cross_evidence_policy": (
            "Every recommended or review row must compare the full fixed pairwise matrix, including company/event "
            "versus price, news/macro versus price, price versus news, sector/market versus stock, read-only "
            "activity versus position plan, official learning memory versus selection reason, global macro versus "
            "sector beta, industry policy versus company events, earnings/report versus news expectations, "
            "historical activity versus price points, and liquidity/volume versus fundamental conviction."
        ),
        "priority_policy": (
            "先用持仓/现金/风险预算做硬约束，再用历史盘面和全市场候选强度做初筛；"
            "行业/大盘、国际/新闻、公司业绩公告、历史决策与只读委托成交必须相互对照。"
            "缺失、过期或冲突的数据只能降低置信度或进入复核，不能当成支持理由。"
        ),
        "required_cross_checks": cross_checks,
        "context_expansion_required": True,
        "context_expansion_min_required": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
        "context_expansion_policy": (
            "用户列举的因素只是最低清单。AI 审核必须根据当日上下文主动补充至少两个不同类别的额外对照，"
            "例如流动性、估值/业绩敏感性、相关 ETF/指数、政策/汇率/商品价格、事件兑现风险或缺口/量能确认。"
        ),
        "structured_context_expansion_required": True,
        "structured_context_expansion_min_required": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
        "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
        "structured_context_expansion_policy": (
            "AI 主动补充的每条对照必须说明类别、触发原因、对照对象、对计划影响、需补证/盘后验证；"
            "只给额外类别名称不能证明真正举一反三。"
        ),
        "point_basis_policy": (
            "买入、上行卖出、下行风控点位不能只按现价距离或可用资金生成；"
            "每个点位都必须携带 point_basis，并在正式使用前经过盘前冻结和 AI 复核。"
        ),
        "point_evidence_adjustment_required": True,
        "point_evidence_adjustment_version": POINT_EVIDENCE_ADJUSTMENT_VERSION,
        "point_evidence_adjustment_policy": (
            "Decision evidence must be applied to draft point levels and share counts, not only displayed as text. "
            "Lower confidence, conflicts, missing company/news/sector context, and missing read-only activity evidence "
            "must reduce buy size, require a deeper buy observation level, or tighten holding-side profit/risk lines. "
            "This remains manual reference only and never creates broker instructions."
        ),
        "cadence": cadence,
        "ai_policy": ai_policy,
        "historical_activity_policy": activity,
        "official_workflow_policy": (
            "持仓计划只在每天盘前冻结并 AI 复核成功后成为当天正式人工参考；"
            "盘中实时表只用于比较、提醒线和风险复核，不得改变当天正式计划；"
            "盘后复盘只有 AI 复核成功后才可写入正式学习样本并影响下一次排序。"
        ),
        "current_state": {
            "decision_status": summary.get("decision_status") or "",
            "official_plan": bool(summary.get("official_plan")),
            "frozen_available": bool(frozen.get("available")),
            "frozen_official": bool(frozen.get("official_manual_reference")),
            "frozen_ai_status": frozen.get("ai_status") or "",
            "activity_status": activity.get("current_status") or "",
            "activity_snapshot_code_count": activity.get("snapshot_code_count") or 0,
            "activity_historical_code_count": activity.get("historical_code_count") or 0,
            "official_postmarket_review_count": int_or_zero(summary.get("memory_official_review_count")),
        },
        "violations": violations,
        "violation_count": len(violations),
        "summary": (
            "依据优先级、互证关系、AI 举一反三、历史委托/成交证据和盘前/盘后节奏已结构化；"
            "当前实时表仍是草稿/对照面，正式计划必须走盘前冻结与 AI 复核。"
        ),
    }


def build_required_cross_checks():
    # type: () -> List[Dict[str, Any]]
    result = []
    for index, label in enumerate(REQUIRED_CROSS_CHECKS, start=1):
        result.append({
            "priority": index,
            "label": label,
            "required": True,
            "source": "fixed_cross_evidence_matrix",
        })
    result.append({
        "priority": len(result) + 1,
        "label": "AI 主动补充的至少两个上下文相关对照",
        "required": True,
        "source": "ai_context_expansion",
        "min_categories": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
    })
    return result


def build_cadence_policy(summary, formal, frozen):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    return {
        "official_plan_frequency": "once_per_trading_day_before_open",
        "official_plan_source": formal.get("official_premarket_plan_source") or "ai_reviewed_frozen_holding_plan",
        "official_brief_source": formal.get("official_premarket_brief_source") or "ai_reviewed_final_premarket_brief",
        "scheduled_premarket_time": "08:30 Mainland China time / Beijing time",
        "intraday_live_plan_role": formal.get("live_daily_plan_role") or "draft_and_intraday_comparison_only",
        "intraday_recompute_can_change_official_plan": False,
        "postmarket_review_source": formal.get("postmarket_learning_source") or "ai_reviewed_postmarket_review_only",
        "postmarket_learning_can_update_ranking": True,
        "draft_outputs_can_update_ranking": False,
        "target_date": frozen.get("target_date") or "",
        "frozen_available": bool(frozen.get("available")),
        "frozen_official": bool(frozen.get("official_manual_reference")),
        "frozen_ai_status": frozen.get("ai_status") or "",
        "policy": (
            "盘前报告和精选持仓计划每天只形成一次正式版本；盘中变化只能作为风险/提醒对照；"
            "盘后用当日过程复盘盘前假设、触发结果、成功/失败和下一次权重。"
        ),
    }


def build_ai_policy(review, formal):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    gate = review.get("official_gate") if isinstance(review.get("official_gate"), dict) else {}
    hard_rules = formal.get("hard_rules") if isinstance(formal.get("hard_rules"), dict) else {}
    return {
        "premarket_plan_requires_ai": gate.get("premarket_plan_requires_ai") is True or formal.get("premarket_plan_requires_ai") is True,
        "premarket_brief_requires_ai": gate.get("premarket_brief_requires_ai") is True or formal.get("premarket_brief_requires_ai") is True,
        "postmarket_learning_requires_ai": gate.get("postmarket_learning_requires_ai") is True or formal.get("postmarket_learning_requires_ai") is True,
        "quality_gate_required": True,
        "specific_extra_context_check_min_required": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
        "structured_context_expansion_required": True,
        "structured_context_expansion_min_required": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
        "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
        "draft_is_not_official": gate.get("draft_is_not_official") is True or hard_rules.get("live_daily_plan_is_not_official") is True,
        "must_add_context_specific_cross_check": hard_rules.get("ai_must_add_context_specific_cross_check") is True or bool(review.get("context_expansion_rule")),
        "raw_tick_streams_allowed": False,
        "credentials_allowed": False,
        "broker_instruction_allowed": False,
    }


def build_activity_policy(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    historical_methods = summary.get("activity_interface_historical_order_trade_methods")
    if not isinstance(historical_methods, list):
        historical_methods = []
    broker_historical_backfill_available = True if summary.get("activity_interface_broker_historical_backfill_available") is True else False
    interface_orders_scope = str(summary.get("activity_interface_orders_scope") or "")
    interface_trades_scope = str(summary.get("activity_interface_trades_scope") or "")
    broker_support_request = compact_broker_support_request(summary.get("activity_broker_support_request"))
    return {
        "required_for_full_confidence": True,
        "source": "qmt_readonly_current_day_orders_trades_plus_local_archives",
        "qmt_current_day_methods": ["query_stock_orders", "query_stock_trades"],
        "interface_orders_scope": interface_orders_scope,
        "interface_trades_scope": interface_trades_scope,
        "historical_order_trade_methods": historical_methods,
        "broker_historical_backfill_available": broker_historical_backfill_available,
        "historical_activity_requires_local_archives": True,
        "missing_activity_is_evidence_gap": True,
        "refresh_requires_explicit_confirmation": True,
        "interface_summary": str(summary.get("activity_interface_summary") or ""),
        "broker_support_request": broker_support_request,
        "broker_support_requested_capability": broker_support_request.get("requested_capability") if broker_support_request else "",
        "broker_support_first_question": (
            (broker_support_request.get("questions") or [""])[0]
            if broker_support_request and isinstance(broker_support_request.get("questions"), list)
            else ""
        ),
        "failure_status": str(summary.get("activity_failure_status") or ""),
        "failure_message": str(summary.get("activity_failure_message") or ""),
        "current_status": str(summary.get("activity_evidence_status") or ""),
        "current_label": str(summary.get("activity_evidence_label") or ""),
        "current_message": str(summary.get("activity_evidence_message") or ""),
        "snapshot_date": str(summary.get("activity_snapshot_date") or ""),
        "snapshot_code_count": int_or_zero(summary.get("activity_snapshot_code_count")),
        "archive_snapshot_count": int_or_zero(summary.get("activity_archive_snapshot_count")),
        "historical_code_count": int_or_zero(summary.get("activity_historical_code_count")),
        "last_refresh_status": str(summary.get("activity_refresh_status") or ""),
        "last_refresh_message": str(summary.get("activity_refresh_message") or ""),
        "policy": (
            "当前 QMT 只读 activity 能力以当日委托/成交快照为主；历史委托/成交证据来自本地归档。"
            "没有快照或归档时必须显示为证据缺口，不能用持仓和现金推断历史执行过程。"
        ),
    }


def compact_broker_support_request(request):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(request, dict) or not request:
        return {}
    questions = request.get("questions") if isinstance(request.get("questions"), list) else []
    not_requested = request.get("not_requested") if isinstance(request.get("not_requested"), list) else []
    current_observation = request.get("current_observation") if isinstance(request.get("current_observation"), dict) else {}
    requested_capability = str(request.get("requested_capability") or "").strip()
    purpose = str(request.get("purpose") or "").strip()
    safe_note = str(request.get("safe_note") or "").strip()
    copy_message_zh = str(request.get("copy_message_zh") or "").strip()
    if not (requested_capability or questions or not_requested or current_observation):
        return {}
    return {
        "available": True,
        "purpose": purpose[:260],
        "requested_capability": requested_capability[:320],
        "not_requested": [str(item or "")[:80] for item in not_requested[:10] if str(item or "").strip()],
        "questions": [str(item or "")[:260] for item in questions[:8] if str(item or "").strip()],
        "current_observation": {
            str(key): value
            for key, value in current_observation.items()
            if isinstance(value, (str, int, float, bool)) or value is None
        },
        "safe_note": safe_note[:260],
        "copy_message_zh": copy_message_zh[:4000],
    }


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0
