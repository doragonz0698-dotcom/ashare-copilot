from typing import Any, Dict

from analysis.decision_evidence import (
    DEFAULT_DECISION_BASIS_WEIGHTS,
    REQUIRED_CROSS_CHECKS,
    decision_basis_priority_model,
)


CONTRACT_VERSION = "2026-07-05-ai-review-contract-v2"
MIN_EXTRA_CONTEXT_CHECK_CATEGORIES = 2
STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS = 2
STRUCTURED_CONTEXT_EXPANSION_FIELDS = [
    "category",
    "trigger_reason",
    "comparison_target",
    "decision_effect",
    "verification",
]


def build_ai_review_contract(kind="", summary=None):
    # type: (str, Any) -> Dict[str, Any]
    """Build the shared review contract used by premarket and postmarket AI packages.

    The contract is deliberately descriptive. It does not score rows or create
    instructions; it tells AI and humans which evidence families must be
    challenged before a local plan can become an official manual reference.
    """
    summary = summary if isinstance(summary, dict) else {}
    return {
        "version": CONTRACT_VERSION,
        "kind": str(kind or "decision_review"),
        "language": "zh-CN",
        "purpose": "把大样本观察池转化为少量持仓计划，并强制审查点位、仓位、事件和盘后学习的证据来源。",
        "portfolio_boundary": build_portfolio_boundary(summary),
        "evidence_priority_model": decision_basis_priority_model(),
        "evidence_priority_note": (
            "优先级不是只看盘面。持仓/现金/风险是硬约束，历史盘面和候选强度是初筛，"
            "行业/大盘、国际/新闻、公司事件、委托/成交活动和复盘记忆必须互证；"
            "缺失或冲突的证据只能降低置信度或进入复核，不能当成支持依据。"
        ),
        "required_cross_checks": build_required_cross_checks(),
        "context_expansion_rule": (
            "用户列举的历史交易记录、盘面、行业、大盘、国际信息、公司业绩报告只是最低清单。"
            "AI 必须根据当日上下文额外提出至少两个不同类别的相关对照，例如流动性、估值/业绩敏感性、"
            "相关 ETF/指数、板块拥挤度、政策/汇率/商品价格、事件兑现风险或缺口/量能确认。"
        ),
        "context_expansion_min_required": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
        "structured_context_expansion_required": True,
        "structured_context_expansion_min_required": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
        "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
        "structured_context_expansion_policy": (
            "AI 主动补充的对照必须写明类别、触发原因、对照对象、对计划影响、需补证/盘后验证。"
            "只命中两个额外类别名称不足以通过正式复核。"
        ),
        "activity_refresh": compact_activity_refresh_status(summary),
        "official_gate": {
            "premarket_plan_requires_ai": True,
            "premarket_brief_requires_ai": True,
            "postmarket_learning_requires_ai": True,
            "draft_is_not_official": True,
            "policy": "本地计算只能生成草稿；盘前报告、冻结持仓计划和盘后学习样本必须经过 AI 复核后才可标记为正式人工参考或学习记忆。",
        },
        "review_output_requirements": [
            "列出核心结论和置信度。",
            "逐条说明支持证据、反证/冲突、缺口和失效条件。",
            "对买入、止盈/做T、风控点位分别审查依据优先级。",
            "对补仓、做T、减仓、等待等情景给出触发、成功、失败和盘后验证标准。",
            "第 7 节必须给出至少两条结构化主动补充对照，字段包括类别、触发原因、对照对象、对计划影响、需补证/盘后验证。",
            "明确哪些缺失证据必须补齐，哪些只能作为低置信度观察。",
            "禁止输出下单、撤单、条件单、券商菜单路径、账户控制或自动执行步骤。",
        ],
        "safety_boundary": {
            "manual_review_only": True,
            "no_broker_instruction": True,
            "no_credentials": True,
            "no_raw_tick_ai": True,
        },
    }


def build_portfolio_boundary(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "observation_pool_role": "sample_pool_only",
        "recommended_holding_limit": int_or_zero(
            summary.get("recommended_holding_limit")
            or summary.get("core_target")
            or summary.get("recommended_holding_hard_limit")
            or summary.get("recommended_holding_target")
            or 8
        ),
        "recommended_holding_count": int_or_zero(
            summary.get("recommended_holding_count")
            or summary.get("core_included_count")
            or summary.get("core_count")
        ),
        "review_row_limit": int_or_zero(
            summary.get("max_items") or summary.get("review_hard_limit") or summary.get("review_row_limit") or 15
        ),
        "review_row_count": int_or_zero(
            summary.get("included_count") or summary.get("review_row_count") or summary.get("item_count")
        ),
        "automatic_subtraction_count": int_or_zero(summary.get("overflow_count") or summary.get("excluded_count")),
        "candidate_signal_only": bool(summary.get("recommended_from_candidate_signal_only", True)),
        "buy_allocation_requires_candidate_signal": bool(summary.get("buy_allocation_requires_candidate_signal", True)),
        "buy_allocation_core_only": bool(summary.get("buy_allocation_core_only", True)),
        "policy": "观察池和候选池可以很大，但推荐持仓必须是每天重新排序后的少量席位；样本增加只扩大研究面，不扩大推荐组合。",
    }


def build_required_cross_checks():
    # type: () -> Any
    result = []
    for index, label in enumerate(REQUIRED_CROSS_CHECKS, start=1):
        result.append({
            "priority": index,
            "label": label,
            "required": True,
        })
    result.append({
        "priority": len(result) + 1,
        "label": "AI 主动补充的至少两个上下文相关对照",
        "required": True,
        "min_categories": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
    })
    return result


def compact_activity_refresh_status(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    details = summary.get("activity_refresh_details") if isinstance(summary.get("activity_refresh_details"), dict) else {}
    return {
        "last_status": str(summary.get("activity_refresh_status") or ""),
        "last_timestamp": str(summary.get("activity_refresh_timestamp") or ""),
        "last_message": compact_text(summary.get("activity_refresh_message"), 240),
        "details": sanitize_details(details),
        "current_activity_status": str(summary.get("activity_evidence_status") or ""),
        "current_activity_label": str(summary.get("activity_evidence_label") or ""),
        "current_activity_message": compact_text(summary.get("activity_evidence_message"), 260),
        "snapshot_date": str(summary.get("activity_snapshot_date") or ""),
        "snapshot_code_count": int_or_zero(summary.get("activity_snapshot_code_count")),
        "evidence_code_count": int_or_zero(summary.get("activity_evidence_code_count")),
        "historical_code_count": int_or_zero(summary.get("activity_historical_code_count")),
        "policy": "刷新状态只说明最近一次只读刷新是否成功；只有 current_day_snapshot 才能作为当日委托/成交活动证据。",
    }


def sanitize_details(details):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    result = {}
    for key, value in details.items():
        key_text = str(key or "")
        if not key_text:
            continue
        lower_key = key_text.lower()
        if any(token in lower_key for token in ("password", "token", "cookie", "secret", "account_id")):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            result[key_text] = value
        else:
            result[key_text] = compact_text(value, 120)
    return result


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def compact_text(value, limit):
    # type: (Any, int) -> str
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "..."
