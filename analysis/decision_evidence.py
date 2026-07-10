from typing import Any, Dict, List

from analysis.cross_evidence_matrix import build_pairwise_cross_evidence_matrix


BASIS_VERSION = "2026-07-03-multifactor-v2-cross-evidence"
ADAPTIVE_REVIEW_VERSION = "2026-07-04-adaptive-review-v1"

DEFAULT_DECISION_BASIS_WEIGHTS = [
    {
        "key": "position_cash_and_risk",
        "label": "持仓/现金/风险预算",
        "weight": 20,
    },
    {
        "key": "historical_price_action",
        "label": "历史盘面与候选强度",
        "weight": 20,
    },
    {
        "key": "sector_market_structure",
        "label": "行业与大盘结构",
        "weight": 15,
    },
    {
        "key": "global_macro_and_news",
        "label": "国际市场与新闻风险",
        "weight": 15,
    },
    {
        "key": "company_fundamentals_events",
        "label": "公司业绩/公告/事件",
        "weight": 15,
    },
    {
        "key": "trading_memory_and_activity",
        "label": "历史决策/委托成交活动",
        "weight": 15,
    },
]


REQUIRED_CROSS_CHECKS = [
    "业绩/公告 vs 特定股价位置",
    "新闻事件 vs 特定股价位置",
    "股价变化 vs 新闻事件",
    "行业/大盘结构 vs 个股走势",
    "历史委托/成交行为 vs 当前仓位计划",
    "过往复盘结论 vs 当前选股理由",
]


DECISION_BASIS_PRIORITY = {
    "position_cash_and_risk": {"priority": 1, "role": "gating"},
    "historical_price_action": {"priority": 2, "role": "primary_evidence"},
    "sector_market_structure": {"priority": 3, "role": "cross_check"},
    "global_macro_and_news": {"priority": 4, "role": "cross_check"},
    "company_fundamentals_events": {"priority": 5, "role": "cross_check"},
    "trading_memory_and_activity": {"priority": 6, "role": "learning_feedback"},
}


CROSS_CHECK_PRIORITY = {
    REQUIRED_CROSS_CHECKS[0]: 1,
    REQUIRED_CROSS_CHECKS[1]: 2,
    REQUIRED_CROSS_CHECKS[2]: 3,
    REQUIRED_CROSS_CHECKS[3]: 4,
    REQUIRED_CROSS_CHECKS[4]: 5,
    REQUIRED_CROSS_CHECKS[5]: 6,
}

REQUIRED_CROSS_CHECKS.extend([
    "国际宏观/外盘/商品/汇率 vs 行业 beta",
    "行业政策/同业重估 vs 公司事件",
    "业绩报告/指引 vs 新闻预期",
    "历史委托/成交/复盘 vs 当前买卖点位",
    "流动性/量能确认 vs 公司基本面确信度",
])
CROSS_CHECK_PRIORITY = {
    label: index
    for index, label in enumerate(REQUIRED_CROSS_CHECKS, start=1)
}


def decision_basis_priority_model():
    # type: () -> List[Dict[str, Any]]
    result = []
    for item in DEFAULT_DECISION_BASIS_WEIGHTS:
        enriched = dict(item)
        enriched.update(DECISION_BASIS_PRIORITY.get(item.get("key"), {}))
        result.append(enriched)
    return result


def build_cross_check_matrix(cross_checks):
    # type: (List[str]) -> List[Dict[str, Any]]
    covered = set(cross_checks or [])
    result = []
    for label in REQUIRED_CROSS_CHECKS:
        result.append({
            "label": label,
            "priority": CROSS_CHECK_PRIORITY.get(label, 99),
            "status": "covered" if label in covered else "missing",
        })
    return result


def build_decision_evidence(row, external_notes=None, memory_context=None, activity_context=None, research_context=None):
    # type: (Dict[str, Any], Any, Any, Any, Any) -> Dict[str, Any]
    code = normalize_code(row.get("code"))
    name = str(row.get("name") or code)
    external_notes = external_notes if isinstance(external_notes, dict) else {}
    memory_context = memory_context if isinstance(memory_context, dict) else {}
    activity_context = activity_context if isinstance(activity_context, dict) else {}
    research_context = research_context if isinstance(research_context, dict) else {}

    factors = [
        factor_position_cash_and_risk(row),
        factor_historical_price_action(row, research_context),
        factor_sector_market(row, external_notes, research_context),
        factor_global_macro_news(external_notes),
        factor_company_events(code, name, external_notes),
        factor_memory_activity(row, code, name, memory_context, activity_context),
    ]
    score = weighted_score(factors)
    missing_inputs = unique_flatten([factor.get("missing_inputs") or [] for factor in factors])
    cross_checks = unique_flatten([factor.get("cross_checks") or [] for factor in factors])
    missing_cross_checks = [item for item in REQUIRED_CROSS_CHECKS if item not in cross_checks]
    cross_check_matrix = build_cross_check_matrix(cross_checks)
    cross_evidence_checks = build_cross_evidence_checks(
        row,
        code,
        name,
        factors,
        external_notes,
        memory_context,
        activity_context,
        research_context,
    )
    pairwise_matrix = build_pairwise_cross_evidence_matrix({
        "cross_evidence_checks": cross_evidence_checks,
    })
    unresolved_cross_evidence = [
        item for item in cross_evidence_checks
        if item.get("status") in ("missing", "needs_ai_review", "conflict")
    ]
    conflict_count = len([item for item in cross_evidence_checks if item.get("status") == "conflict"])
    adaptive_review_queue = build_adaptive_review_queue(
        row,
        code,
        name,
        factors,
        cross_evidence_checks,
        missing_inputs,
        external_notes,
        memory_context,
        activity_context,
        research_context,
    )

    confidence = "low"
    if score >= 70 and len(missing_cross_checks) <= 2:
        confidence = "high"
    elif score >= 50:
        confidence = "medium"
    if conflict_count > 0 and confidence == "high":
        confidence = "medium"
    if len(unresolved_cross_evidence) >= 4 and confidence != "low":
        confidence = "medium"

    summary = summarize_factors(code, name, score, confidence, factors, missing_cross_checks, cross_evidence_checks)
    return {
        "basis_version": BASIS_VERSION,
        "code": code,
        "name": name,
        "score": round(score, 1),
        "confidence": confidence,
        "priority_model": decision_basis_priority_model(),
        "factors": factors,
        "cross_check_matrix": cross_check_matrix,
        "cross_evidence_checks": cross_evidence_checks,
        "pairwise_cross_evidence_matrix": pairwise_matrix,
        "cross_evidence_summary": summarize_cross_evidence_checks(cross_evidence_checks),
        "adaptive_review_version": ADAPTIVE_REVIEW_VERSION,
        "adaptive_review_queue": adaptive_review_queue,
        "adaptive_review_summary": summarize_adaptive_review_queue(adaptive_review_queue),
        "unresolved_cross_evidence_count": len(unresolved_cross_evidence),
        "conflict_cross_evidence_count": conflict_count,
        "cross_checks": cross_checks,
        "missing_cross_checks": missing_cross_checks,
        "missing_inputs": missing_inputs,
        "ai_review_questions": unique_flatten([
            item.get("ai_questions") or [] for item in cross_evidence_checks if isinstance(item, dict)
        ])[:12],
        "research_context_available": bool((research_context.get("stocks") or {}).get(code, {}).get("available")),
        "activity_context_available": bool(activity_context.get("available")),
        "ai_required": True,
        "ai_status": "pending",
        "rationale_summary": summary,
        "disclaimer": "多因子依据包只用于盘前/复盘分析，不是交易指令；AI 只应接收此类压缩摘要，不接收原始 tick 流。",
    }


def summarize_decision_evidence(evidence):
    # type: (Dict[str, Any]) -> str
    if not isinstance(evidence, dict):
        return ""
    return str(evidence.get("rationale_summary") or "")


def factor_position_cash_and_risk(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
    market_access = row.get("market_access") if isinstance(row.get("market_access"), dict) else {}
    input_status = row.get("input_recovery_status") if isinstance(row.get("input_recovery_status"), dict) else {}
    current_shares = int_number(row.get("position"))
    available_position = int_number(row.get("available_position"))
    buy_shares = int_number(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares"))
    sell_shares = int_number(suggestion.get("sell_shares"))
    risk_shares = int_number(suggestion.get("risk_shares"))
    available_cash = number(suggestion.get("available_cash") or advice.get("available_cash"))
    score = 40
    evidence = []
    missing = []
    cross_checks = []

    evidence.append("当前持仓 {} 股；可用/可卖 {} 股。".format(current_shares, available_position))
    if current_shares > 0:
        score += 15
        evidence.append("当前持仓只证明仓位存在，不能替代历史委托/成交状态证据。")
    if available_cash > 0:
        score += 15
        evidence.append("读取到可用资金/现金约 {:.0f}。".format(available_cash))
    else:
        if input_status.get("holding_reference_available") and not input_status.get("current_holding_snapshot_valid"):
            ref_date = input_status.get("holding_reference_snapshot_date") or input_status.get("holding_reference_snapshot_at") or "最近有效快照"
            evidence.append("已有{}的持仓/现金参考；它只作背景复核，不替代今日可用资金、可卖数量或成本约束。".format(ref_date))
            missing.append("今日可用资金/现金约束未确认（已有最近有效参考）")
        else:
            missing.append("可用资金或现金快照")
    if buy_shares > 0:
        score += 10
        evidence.append("核心买入观察参考 {} 股，约 {:.0f}。".format(buy_shares, number(suggestion.get("planned_buy_value"))))
    if sell_shares > 0 or risk_shares > 0:
        score += 10
        evidence.append("止盈可卖 {} 股；风控可卖 {} 股，均应按可卖数量复核。".format(sell_shares, risk_shares))
    if market_access.get("restricted"):
        score -= 15
        evidence.append("本地交易权限限制：{}。".format(market_access.get("reason") or "受限"))
    if row.get("plan_core"):
        score += 10
        evidence.append("入选今日核心持仓计划。")
    elif row.get("plan_actionable") is False:
        score -= 10
        evidence.append("仅保留观察，不作为今日持仓动作。")

    return factor("position_cash_and_risk", "持仓/现金/风险预算", 20, score, evidence, cross_checks, missing)


def factor_historical_price_action(row, research_context=None):
    # type: (Dict[str, Any], Any) -> Dict[str, Any]
    score_value = number(row.get("candidate_score"))
    reasons = row.get("candidate_reasons") if isinstance(row.get("candidate_reasons"), list) else []
    evidence = []
    missing = []
    cross_checks = []
    score = 35
    research_context = research_context if isinstance(research_context, dict) else {}
    research = (research_context.get("stocks") or {}).get(normalize_code(row.get("code"))) or {}

    if score_value > 0:
        score = min(95, max(45, score_value))
        evidence.append("研究候选评分 {:.1f}。".format(score_value))
        cross_checks.append("行业/大盘结构 vs 个股走势")
    else:
        missing.append("全市场候选评分或历史技术强度")
    if research.get("available"):
        score = max(score, score_from_research_summary(research))
        evidence.extend(research_evidence_lines(research))
        cross_checks.append("行业/大盘结构 vs 个股走势")
        if research.get("latest_trade_date"):
            evidence.append("本地日线最新日期：{}。".format(research.get("latest_trade_date")))
    else:
        missing.append("该标的本地历史日线摘要")
    if reasons:
        evidence.extend(["候选理由：{}".format(compact_text(item, 80)) for item in reasons[:3]])
        cross_checks.append("股价变化 vs 新闻事件")
    plan_reason = str(row.get("plan_reason") or "").strip()
    if plan_reason:
        evidence.append("入选依据：{}".format(compact_text(plan_reason, 120)))
    latest_price = number(row.get("latest_price"))
    if latest_price > 0:
        evidence.append("最新/收盘价 {:.3f}。".format(latest_price))
    else:
        missing.append("最新价或收盘价")
    if not reasons and not plan_reason:
        missing.append("盘面强弱、趋势、量能、波动等历史拆解")
    return factor("historical_price_action", "历史盘面与候选强度", 20, score, evidence, cross_checks, missing)


def score_from_research_summary(research):
    # type: (Dict[str, Any]) -> float
    score = 45.0
    trend = str(research.get("trend_label") or "")
    pct_20d = optional_number(research.get("pct_20d"))
    pct_60d = optional_number(research.get("pct_60d"))
    drawdown = optional_number(research.get("drawdown_from_60d_high_pct"))
    distance_low = optional_number(research.get("distance_from_20d_low_pct"))
    amount20 = optional_number(research.get("amount20"))
    if trend == "uptrend":
        score += 20
    elif trend == "reclaiming":
        score += 10
    elif trend == "downtrend":
        score -= 15
    if pct_20d is not None:
        if 3 <= pct_20d <= 35:
            score += 15
        elif pct_20d > 45:
            score -= 8
        elif pct_20d < -10:
            score -= 8
    if pct_60d is not None and pct_60d < -25:
        score -= 8
    if drawdown is not None and drawdown < -20:
        score -= 6
    if distance_low is not None and 0 <= distance_low <= 6:
        score += 5
    if amount20 is not None and amount20 >= 100000000:
        score += 8
    return max(0.0, min(100.0, score))


def research_evidence_lines(research):
    # type: (Dict[str, Any]) -> List[str]
    lines = []
    lines.append(
        "本地日线{}条；趋势={}，收盘={}，MA20={}，MA60={}。".format(
            int_number(research.get("bar_count")),
            research.get("trend_label") or "--",
            fmt_optional(research.get("last_close")),
            fmt_optional(research.get("ma20")),
            fmt_optional(research.get("ma60")),
        )
    )
    lines.append(
        "涨跌：5日{}，20日{}，60日{}；距20日高点{}，距20日低点{}。".format(
            fmt_pct(research.get("pct_5d")),
            fmt_pct(research.get("pct_20d")),
            fmt_pct(research.get("pct_60d")),
            fmt_pct(research.get("distance_from_20d_high_pct")),
            fmt_pct(research.get("distance_from_20d_low_pct")),
        )
    )
    if research.get("amount20") is not None:
        lines.append("近20日平均成交额约 {:.0f}。".format(number(research.get("amount20"))))
    return lines


def fmt_optional(value):
    # type: (Any) -> str
    parsed = optional_number(value)
    return "--" if parsed is None else "{:.3f}".format(parsed)


def fmt_pct(value):
    # type: (Any) -> str
    parsed = optional_number(value)
    if parsed is None:
        return "--"
    sign = "+" if parsed > 0 else ""
    return "{}{:.2f}%".format(sign, parsed)


def optional_number(value):
    # type: (Any) -> Any
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def factor_sector_market(row, external_notes, research_context=None):
    # type: (Dict[str, Any], Dict[str, Any], Any) -> Dict[str, Any]
    notes = note_items(external_notes, "sectors")
    code = normalize_code(row.get("code"))
    name = str(row.get("name") or code)
    matched = match_notes(notes, code, name, row.get("notes"))
    research_context = research_context if isinstance(research_context, dict) else {}
    research = (research_context.get("stocks") or {}).get(code) or {}
    market_signal = market_relative_signal(research)
    evidence = []
    missing = []
    cross_checks = []
    score = 35
    if matched:
        score = 70
        evidence.extend(["行业线索：{}".format(compact_text(item, 100)) for item in matched[:3]])
        cross_checks.append("行业/大盘结构 vs 个股走势")
    elif notes:
        score = 50
        evidence.append("已有行业/大盘线索，但未命中该标的，需要 AI 做行业映射。")
        missing.append("外部行业线索已恢复，该标的行业映射待校准")
    else:
        missing.append("行业/板块/大盘结构线索")
    if market_signal.get("available"):
        evidence.extend(market_signal.get("evidence") or [])
        cross_checks.append("行业/大盘结构 vs 个股走势")
        direction = market_signal.get("direction")
        if direction == "outperform":
            score += 18
        elif direction == "underperform":
            score -= 12
        else:
            score += 8
    else:
        missing.append("本地宽基市场样本对照")
    return factor("sector_market_structure", "行业与大盘结构", 15, score, evidence, cross_checks, missing)


def factor_global_macro_news(external_notes):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    market = note_items(external_notes, "us_market")
    risks = note_items(external_notes, "risks")
    evidence = []
    missing = []
    score = 35
    if market:
        score += 20
        evidence.extend(["全球/美股：{}".format(compact_text(item, 90)) for item in market[:2]])
    else:
        missing.append("隔夜美股/全球市场/汇率/商品线索")
    if risks:
        score += 15
        evidence.extend(["风险线索：{}".format(compact_text(item, 90)) for item in risks[:2]])
    else:
        missing.append("宏观风险线索")
    return factor("global_macro_and_news", "国际市场与新闻风险", 15, score, evidence, ["新闻事件 vs 特定股价位置"] if evidence else [], missing)


def factor_company_events(code, name, external_notes):
    # type: (str, str, Dict[str, Any]) -> Dict[str, Any]
    notes = note_items(external_notes, "companies")
    matched = match_notes(notes, code, name)
    evidence = []
    missing = []
    score = 35
    cross_checks = []
    if matched:
        score = 75
        evidence.extend(["公司事件：{}".format(compact_text(item, 100)) for item in matched[:3]])
        cross_checks.extend(["业绩/公告 vs 特定股价位置", "新闻事件 vs 特定股价位置"])
    else:
        if notes:
            missing.append("公司事件线索已恢复但未命中该标的，需映射或补充公告")
        else:
            missing.append("公司公告、业绩报告、龙虎榜、资金流或事件线索")
    return factor("company_fundamentals_events", "公司业绩/公告/事件", 15, score, evidence, cross_checks, missing)


def factor_memory_activity(row, code, name, memory_context, activity_context):
    # type: (Dict[str, Any], str, str, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    evidence = []
    missing = []
    cross_checks = []
    score = 35
    memory_matches = memory_matches_for_code(code, name, memory_context)
    activity_matches = activity_matches_for_code(code, name, activity_context)
    memory_rank_adjustment = number(row.get("memory_rank_adjustment"))
    memory_rank_reason = str(row.get("memory_rank_reason") or "").strip()
    if memory_matches or memory_rank_adjustment != 0:
        if memory_rank_adjustment < 0:
            score += max(-25.0, memory_rank_adjustment / 2.0)
        elif memory_rank_adjustment > 0:
            score += min(25.0, memory_rank_adjustment / 2.0)
        else:
            score += 10
        if memory_matches:
            evidence.extend(["历史记忆：{}".format(compact_text(item, 100)) for item in memory_matches[:3]])
        cross_checks.append("过往复盘结论 vs 当前选股理由")
    else:
        missing.append("该标的历史建议/盘后复盘样本")
    if memory_rank_adjustment != 0:
        evidence.append("历史复盘已进入今日排序，修正 {:+.0f}；{}。".format(memory_rank_adjustment, compact_text(memory_rank_reason or "复盘样本修正", 100)))
    if activity_matches:
        if activity_context_is_fresh(activity_context):
            score += 25
        else:
            score += 10
        evidence.extend(["委托/成交活动：{}".format(compact_text(item, 100)) for item in activity_matches[:3]])
        cross_checks.append("历史委托/成交行为 vs 当前仓位计划")
    else:
        if activity_context_is_fresh(activity_context):
            score += 10
            evidence.append("已读取今日只读委托/成交快照，未命中该标的；用于盘后复盘校准，不阻断盘中仓位计划。")
            cross_checks.append("历史委托/成交行为 vs 当前仓位计划")
        elif activity_context.get("available"):
            missing.append("该标的当日委托状态/成交快照匹配")
        else:
            missing.append("历史委托、委托状态、成交记录快照")
    return factor("trading_memory_and_activity", "历史决策/委托成交活动", 15, score, evidence, cross_checks, missing)


def factor(key, label, weight, score, evidence, cross_checks, missing):
    # type: (str, str, int, float, List[str], List[str], List[str]) -> Dict[str, Any]
    return {
        "key": key,
        "label": label,
        "weight": weight,
        "score": max(0, min(100, round(number(score), 1))),
        "evidence": [compact_text(item, 160) for item in evidence if str(item or "").strip()],
        "cross_checks": unique([str(item) for item in cross_checks if str(item or "").strip()]),
        "missing_inputs": unique([str(item) for item in missing if str(item or "").strip()]),
    }


def weighted_score(factors):
    # type: (List[Dict[str, Any]]) -> float
    total_weight = 0.0
    total = 0.0
    for item in factors:
        weight = number(item.get("weight"))
        total_weight += weight
        total += number(item.get("score")) * weight
    return total / total_weight if total_weight > 0 else 0.0


def build_cross_evidence_checks(row, code, name, factors, external_notes, memory_context, activity_context, research_context):
    # type: (Dict[str, Any], str, str, List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    research = (research_context.get("stocks") or {}).get(code) or {}
    price_signal = research_price_signal(row, research)
    sector_matches = match_notes(note_items(external_notes, "sectors"), code, name, row.get("notes"))
    market_signal = market_relative_signal(research)
    company_matches = match_notes(note_items(external_notes, "companies"), code, name)
    market_notes = note_items(external_notes, "us_market")
    risk_notes = note_items(external_notes, "risks")
    memory_matches = memory_matches_for_code(code, name, memory_context)
    activity_matches = activity_matches_for_code(code, name, activity_context)
    result = []

    result.append(cross_evidence_item(
        "company_event_vs_price",
        "业绩/公告 vs 特定股价位置",
        1,
        ["company_fundamentals_events", "historical_price_action"],
        status_for_pair(bool(company_matches), price_signal.get("available")),
        company_price_finding(company_matches, price_signal),
        [
            "公司事件是否解释当前价位、买入观察线、止盈线或风控线？",
            "如果公司事件与价格方向不一致，是市场提前反应、信息不足，还是计划线需要降权？",
        ],
        company_matches[:2] + price_signal.get("evidence", [])[:2],
    ))

    result.append(cross_evidence_item(
        "news_vs_price_level",
        "新闻事件 vs 特定股价位置",
        2,
        ["global_macro_and_news", "company_fundamentals_events", "historical_price_action"],
        status_for_pair(bool(market_notes or risk_notes or company_matches), price_signal.get("available")),
        news_price_finding(market_notes, risk_notes, company_matches, price_signal),
        [
            "隔夜全球/风险/公司新闻是否支持今日观察价，还是只说明需要等待？",
            "新闻影响是行业共振、公司特异事件，还是与该股价位缺少明确映射？",
        ],
        (market_notes[:1] + risk_notes[:1] + company_matches[:1] + price_signal.get("evidence", [])[:2]),
    ))

    result.append(cross_evidence_item(
        "price_move_vs_news",
        "股价变化 vs 新闻事件",
        3,
        ["historical_price_action", "global_macro_and_news", "company_fundamentals_events"],
        price_news_status(price_signal, bool(market_notes or risk_notes or company_matches)),
        price_news_finding(price_signal, market_notes, risk_notes, company_matches),
        [
            "价格强弱是否能被新闻、行业或公司事件解释？",
            "若价格先动但新闻缺失，是否需要降低置信度并等待盘前 AI/人工复核？",
        ],
        price_signal.get("evidence", [])[:2] + market_notes[:1] + risk_notes[:1] + company_matches[:1],
    ))

    result.append(cross_evidence_item(
        "sector_market_vs_stock",
        "行业/大盘结构 vs 个股走势",
        4,
        ["sector_market_structure", "historical_price_action"],
        sector_price_status(sector_matches, price_signal, bool(note_items(external_notes, "sectors")), market_signal),
        sector_price_finding(sector_matches, price_signal, bool(note_items(external_notes, "sectors")), market_signal),
        [
            "个股走势是行业共振还是孤立异动？",
            "若行业线索未命中该股，是否需要补行业映射或降低排名置信度？",
        ],
        sector_matches[:2] + (market_signal.get("evidence") or [])[:2] + price_signal.get("evidence", [])[:2],
    ))

    result.append(cross_evidence_item(
        "activity_vs_position_plan",
        "历史委托/成交行为 vs 当前仓位计划",
        5,
        ["trading_memory_and_activity", "position_cash_and_risk"],
        activity_plan_status(activity_matches, row, activity_context),
        activity_plan_finding(activity_matches, row, activity_context),
        [
            "今日或历史委托/成交状态是否支持当前买入、止盈或风控数量？",
            "若有未完、失败、部分成交或撤单记录，当前计划是否需要改为只观察？",
        ],
        activity_matches[:3],
    ))

    result.append(cross_evidence_item(
        "review_memory_vs_selection",
        "过往复盘结论 vs 当前选股理由",
        6,
        ["trading_memory_and_activity", "historical_price_action"],
        review_selection_status(row, memory_matches),
        review_selection_finding(row, memory_matches),
        [
            "过往复盘是在支持本次入选，还是提醒同类形态曾失败？",
            "复盘排序修正是否应该继续保留、扩大、缩小，还是等待更多样本？",
        ],
        memory_matches[:3],
    ))

    result.append(cross_evidence_item(
        "global_macro_vs_sector_beta",
        "国际宏观/外盘/商品/汇率 vs 行业 beta",
        7,
        ["global_macro_and_news", "sector_market_structure"],
        status_for_pair(bool(market_notes or risk_notes), bool(sector_matches or market_signal.get("available"))),
        "外部宏观/风险线索与行业/大盘结构必须互相解释；缺一侧时只作为 AI 复核问题，不能把行业强弱直接映射到个股点位。",
        [
            "隔夜国际、汇率、商品或风险偏好是否会放大或削弱该行业 beta？",
            "如果行业走强但外部风险相反，今天的买入/做T/风控优先级是否要下调？",
        ],
        market_notes[:1] + risk_notes[:1] + sector_matches[:1] + (market_signal.get("evidence") or [])[:2],
    ))

    result.append(cross_evidence_item(
        "industry_policy_vs_company_event",
        "行业政策/同业重估 vs 公司事件",
        8,
        ["sector_market_structure", "company_fundamentals_events"],
        status_for_pair(bool(sector_matches), bool(company_matches)),
        "公司事件需要和行业政策、同业重估、板块归因分开；否则无法判断是公司 alpha 还是行业 beta。",
        [
            "当前催化更像公司自身事件、行业政策、同业映射，还是三者混合？",
            "如果只是行业带动，公司层面的买入/止盈/风控点位是否应降低权重？",
        ],
        sector_matches[:2] + company_matches[:2],
    ))

    result.append(cross_evidence_item(
        "earnings_report_vs_news_expectation",
        "业绩报告/指引 vs 新闻预期",
        9,
        ["company_fundamentals_events", "global_macro_and_news"],
        status_for_pair(bool(company_matches), bool(market_notes or risk_notes)),
        "业绩、指引、公告质量需要对照新闻预期和情绪；只看到新闻或只看到公告都不足以确认价格点位。",
        [
            "公司业绩/指引是否符合新闻和市场预期，还是已经被价格提前消化？",
            "如果业绩和新闻预期不一致，买入线、止盈线或止损线应如何降权？",
        ],
        company_matches[:2] + market_notes[:1] + risk_notes[:1],
    ))

    result.append(cross_evidence_item(
        "historical_activity_vs_price_points",
        "历史委托/成交/复盘 vs 当前买卖点位",
        10,
        ["trading_memory_and_activity", "historical_price_action"],
        status_for_pair(bool(activity_matches or memory_matches or activity_context_is_fresh(activity_context)), bool(price_signal.get("available"))),
        "历史委托、成交、失败/成功复盘需要对照当前买入、止盈、风控点位；缺失时不能给行为习惯加分。",
        [
            "过去同类点位的委托/成交/复盘结果支持还是反驳今天的点位？",
            "如果历史活动缺失，今天是否只能保留低置信度观察而不能扩大仓位建议？",
        ],
        activity_matches[:2] + memory_matches[:2] + price_signal.get("evidence", [])[:2],
    ))

    result.append(cross_evidence_item(
        "liquidity_volume_vs_fundamental_conviction",
        "流动性/量能确认 vs 公司基本面确信度",
        11,
        ["historical_price_action", "company_fundamentals_events"],
        status_for_pair(bool(price_signal.get("available")), bool(company_matches)),
        "量能、流动性和价格结构需要确认公司逻辑；薄流动性或单日放量不能自动变成基本面确信度。",
        [
            "成交量/流动性是否确认公司逻辑，还是只是短线资金推动？",
            "如果公司逻辑存在但量能不确认，买入股数和做T/止盈线是否应缩小或推迟？",
        ],
        price_signal.get("evidence", [])[:3] + company_matches[:2],
    ))

    return result


def build_adaptive_review_queue(row, code, name, factors, cross_checks, missing_inputs, external_notes, memory_context, activity_context, research_context):
    # type: (Dict[str, Any], str, str, List[Dict[str, Any]], List[Dict[str, Any]], List[str], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    """Build context-driven checks beyond the fixed cross-evidence matrix."""
    research = (research_context.get("stocks") or {}).get(code) or {}
    price_signal = research_price_signal(row, research)
    market_signal = market_relative_signal(research)
    company_matches = match_notes(note_items(external_notes, "companies"), code, name)
    sector_matches = match_notes(note_items(external_notes, "sectors"), code, name, row.get("notes"))
    market_notes = note_items(external_notes, "us_market")
    risk_notes = note_items(external_notes, "risks")
    memory_matches = memory_matches_for_code(code, name, memory_context)
    activity_matches = activity_matches_for_code(code, name, activity_context)
    queue = []  # type: List[Dict[str, Any]]
    conflict_items = [item for item in cross_checks if isinstance(item, dict) and item.get("status") == "conflict"]
    needs_review_items = [item for item in cross_checks if isinstance(item, dict) and item.get("status") == "needs_ai_review"]
    missing_items = [item for item in cross_checks if isinstance(item, dict) and item.get("status") == "missing"]

    if conflict_items:
        queue.append(adaptive_review_item(
            "resolve_cross_evidence_conflict",
            1,
            "conflict",
            "先处理互证冲突",
            "存在 {} 个互证冲突，不能只按候选分或价格点位给结论。".format(len(conflict_items)),
            ["逐条解释冲突来源", "判断是否降权、剔除、或只保留风控观察"],
            "哪些冲突足以推翻今日推荐席位或买入/止盈/风控点位？",
        ))

    if price_signal.get("direction") in ("strong", "weak") and not (company_matches or sector_matches or market_notes or risk_notes):
        queue.append(adaptive_review_item(
            "price_move_without_driver",
            2,
            "price_news_mismatch",
            "价格先动但缺少解释",
            "价格/趋势已有方向，但缺少公司、行业、宏观或新闻解释，容易退化成只看盘面。",
            ["补公司公告/业绩", "补行业与新闻催化", "判断是否只是技术波动"],
            "这次价格变化是否能被事件解释，还是应降低点位置信度？",
        ))

    if market_signal.get("direction") == "underperform" and price_signal.get("available"):
        queue.append(adaptive_review_item(
            "market_relative_underperform",
            3,
            "market_structure",
            "弱于本地宽基样本",
            "个股相对本地市场样本落后，不能只因价格接近买入线就补仓。",
            ["对照行业指数/同类 ETF", "检查是否有个股特异性利空", "确认是否只做风控/等待"],
            "弱于大盘/行业时，今天是否还配得上推荐席位？",
        ))
    elif market_signal.get("direction") == "outperform" and not (sector_matches or company_matches):
        queue.append(adaptive_review_item(
            "outperform_without_specific_driver",
            4,
            "driver_gap",
            "强于市场但驱动未说明",
            "个股强于本地市场样本，但缺少行业或公司事件映射，需防止把强势误当成确定性。",
            ["补行业归属", "补公司事件", "检查是否高位拥挤或消息已兑现"],
            "超额表现来自真实催化、行业共振，还是短线资金推动？",
        ))

    if not company_matches:
        queue.append(adaptive_review_item(
            "company_fundamental_gap",
            5,
            "fundamental_gap",
            "公司业绩/公告缺口",
            "缺少公司业绩、公告或事件对照，点位依据不能被基本面确认。",
            ["最近业绩/预告/公告", "估值与业绩是否匹配", "是否有减持、诉讼、监管、龙虎榜等事件"],
            "公司层面是否支持当前价格和仓位计划？",
        ))

    if not (market_notes or risk_notes):
        queue.append(adaptive_review_item(
            "macro_global_news_gap",
            6,
            "macro_gap",
            "国际/宏观风险缺口",
            "缺少隔夜全球市场、汇率、商品、政策或风险新闻对照。",
            ["隔夜美股/汇率/商品", "行业相关国际事件", "政策与风险偏好变化"],
            "外部环境是否会改变今天的买入、做 T 或风控优先级？",
        ))

    if not activity_matches and not activity_context_is_fresh(activity_context):
        label = activity_context.get("evidence_status_label") or activity_context.get("evidence_status") or "委托/成交证据缺失"
        queue.append(adaptive_review_item(
            "order_trade_activity_gap",
            7,
            "activity_gap",
            "委托/成交活动缺口",
            "{}；当前持仓和可用股数不能替代历史委托、成交、撤单、失败、部分成交状态。".format(label),
            ["今日只读委托", "今日只读成交", "历史归档 activity", "异常状态/未完单/部分成交"],
            "历史委托/成交行为是否支持当前仓位、卖出数量和点位计划？",
        ))
    elif not activity_context_is_fresh(activity_context):
        queue.append(adaptive_review_item(
            "stale_order_trade_activity",
            7,
            "activity_stale",
            "委托/成交证据不是今日确认",
            "命中委托/成交活动，但不是今日强证据，只能作为历史背景。",
            ["核对归档日期", "区分历史习惯和今日状态", "避免把旧成交当今日可操作依据"],
            "旧活动记录是否仍能解释今天计划，还是应等待今日 activity 快照？",
        ))

    if not memory_matches and number(row.get("memory_rank_adjustment")) == 0:
        queue.append(adaptive_review_item(
            "review_memory_gap",
            8,
            "learning_gap",
            "复盘样本缺口",
            "缺少该标的或相似场景的正式盘后复盘样本，系统还不能声称已经学到稳定模式。",
            ["过往建议结果", "盘前假设是否曾成功/失败", "相似行业或形态复盘"],
            "没有复盘样本时，是否应降低推荐权重或缩小仓位建议？",
        ))

    if number(row.get("candidate_score")) >= 85 and (conflict_items or len(needs_review_items) + len(missing_items) >= 3):
        queue.append(adaptive_review_item(
            "high_score_low_evidence_consistency",
            9,
            "score_evidence_mismatch",
            "高候选分但互证不足",
            "候选分较高，但互证仍有冲突、待审或缺失，不能让量化分数直接吞掉证据缺口。",
            ["拆分候选分来源", "检查证据缺口是否足以降权", "确认是否只进观察而非推荐席位"],
            "高分是否真的被多因素确认，还是只是盘面/量化筛选结果？",
        ))

    position = int_number(row.get("position"))
    available_position = int_number(row.get("available_position"))
    if position > 0 and available_position >= 0 and available_position < position:
        queue.append(adaptive_review_item(
            "sellable_vs_total_position",
            10,
            "position_constraint",
            "可卖数量小于总持仓",
            "总持仓 {} 股，可卖/可用 {} 股；止盈和风控数量必须按可卖数量复核。".format(position, available_position),
            ["区分 T+1 不可卖数量", "检查今日买入/冻结/未成交影响", "卖出提醒只按可卖数量"],
            "今天的止盈/风控计划是否错误使用了总持仓？",
        ))

    if missing_inputs:
        queue.append(adaptive_review_item(
            "missing_input_audit",
            11,
            "data_quality",
            "输入数据质量复核",
            "仍有 {} 项输入缺口：{}。".format(len(missing_inputs), compact_text("；".join(missing_inputs[:4]), 120)),
            ["区分缺失和反证", "标记无法判断的字段", "决定是否允许进入正式盘前计划"],
            "哪些缺口必须在 AI 审核前补齐，哪些只能作为低置信度继续观察？",
        ))

    return dedupe_adaptive_review_queue(queue)[:8]


def adaptive_review_item(key, priority, category, title, why, required_evidence, question):
    # type: (str, int, str, str, str, List[str], str) -> Dict[str, Any]
    return {
        "key": key,
        "priority": priority,
        "category": category,
        "title": title,
        "why": compact_text(why, 180),
        "required_evidence": [compact_text(item, 60) for item in required_evidence if str(item or "").strip()][:6],
        "ai_question": compact_text(question, 140),
        "status": "requires_ai_review",
    }


def dedupe_adaptive_review_queue(queue):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    seen = set()
    result = []
    for item in sorted(queue, key=lambda value: int_number(value.get("priority"))):
        key = str(item.get("key") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def summarize_adaptive_review_queue(queue):
    # type: (List[Dict[str, Any]]) -> str
    if not queue:
        return "暂无额外自适应复核项；仍需按固定互证矩阵审查。"
    titles = [str(item.get("title") or item.get("key") or "") for item in queue[:4] if isinstance(item, dict)]
    return "自适应复核 {} 项：{}。".format(len(queue), "；".join(titles))


def cross_evidence_item(key, label, priority, source_factors, status, finding, ai_questions, evidence):
    # type: (str, str, int, List[str], str, str, List[str], List[str]) -> Dict[str, Any]
    return {
        "key": key,
        "label": label,
        "priority": priority,
        "source_factors": source_factors,
        "status": status,
        "finding": compact_text(finding, 180),
        "evidence": [compact_text(item, 130) for item in evidence if str(item or "").strip()][:5],
        "ai_questions": [compact_text(item, 120) for item in ai_questions if str(item or "").strip()][:4],
    }


def status_for_pair(left_available, right_available):
    # type: (bool, bool) -> str
    if left_available and right_available:
        return "supported"
    if left_available or right_available:
        return "needs_ai_review"
    return "missing"


def research_price_signal(row, research):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    evidence = []
    latest = optional_number(row.get("latest_price"))
    trend = str(research.get("trend_label") or "")
    pct_20d = optional_number(research.get("pct_20d"))
    pct_60d = optional_number(research.get("pct_60d"))
    if research.get("available"):
        evidence.extend(research_evidence_lines(research)[:2])
    elif latest is not None and latest > 0:
        evidence.append("最新/收盘价 {:.3f}，但缺少本地日线结构。".format(latest))
    direction = "unknown"
    if trend in ("uptrend", "reclaiming") or (pct_20d is not None and pct_20d >= 3):
        direction = "strong"
    elif trend == "downtrend" or (pct_20d is not None and pct_20d <= -5) or (pct_60d is not None and pct_60d <= -20):
        direction = "weak"
    elif research.get("available") or latest is not None:
        direction = "neutral"
    return {
        "available": bool(research.get("available") or (latest is not None and latest > 0)),
        "direction": direction,
        "trend": trend,
        "pct_20d": pct_20d,
        "pct_60d": pct_60d,
        "latest_price": latest,
        "evidence": evidence,
    }


def company_price_finding(company_matches, price_signal):
    # type: (List[str], Dict[str, Any]) -> str
    if company_matches and price_signal.get("available"):
        return "已有公司事件/公告线索和价格结构，可由 AI 检查事件是否已经反映在当前价位与计划线中。"
    if company_matches:
        return "公司事件/公告有线索，但缺少价格结构摘要，不能直接判断事件是否已经反映。"
    if price_signal.get("available"):
        return "价格结构存在，但缺少公司业绩、公告或事件线索，不能把盘面强弱单独当成基本面确认。"
    return "公司事件和价格结构都缺失，必须保持低置信度。"


def news_price_finding(market_notes, risk_notes, company_matches, price_signal):
    # type: (List[str], List[str], List[str], Dict[str, Any]) -> str
    has_news = bool(market_notes or risk_notes or company_matches)
    if has_news and price_signal.get("available"):
        return "已有新闻/风险/公司事件和价格位置，可检查新闻是否支持买入、止盈或风控线。"
    if has_news:
        return "有新闻线索但缺少价格位置摘要，需要等待价格结构或 AI 映射。"
    if price_signal.get("available"):
        return "有价格位置但缺少新闻事件解释，不能把当前价位视为已被外部信息验证。"
    return "新闻和价格位置均缺失。"


def price_news_status(price_signal, has_news):
    # type: (Dict[str, Any], bool) -> str
    if price_signal.get("direction") in ("strong", "weak") and not has_news:
        return "needs_ai_review"
    return status_for_pair(price_signal.get("available"), has_news)


def price_news_finding(price_signal, market_notes, risk_notes, company_matches):
    # type: (Dict[str, Any], List[str], List[str], List[str]) -> str
    has_news = bool(market_notes or risk_notes or company_matches)
    direction = price_signal.get("direction")
    if direction == "strong" and not has_news:
        return "股价/趋势偏强，但新闻、行业或公司事件未解释，需要防止只追盘面。"
    if direction == "weak" and not has_news:
        return "股价/趋势偏弱，但缺少负面事件解释，需要区分技术破位和信息缺口。"
    if direction in ("strong", "weak") and has_news:
        return "价格已经有方向，且有外部线索；需要判断是互相确认还是消息已被价格消化。"
    if has_news:
        return "有新闻线索但价格未给出强方向，盘前计划应偏观察并等待触发。"
    return "价格方向和新闻解释都不充分。"


def sector_price_status(sector_matches, price_signal, sector_notes_available, market_signal=None):
    # type: (List[str], Dict[str, Any], bool, Any) -> str
    market_signal = market_signal if isinstance(market_signal, dict) else {}
    if sector_matches and price_signal.get("direction") == "weak":
        return "conflict"
    if market_signal.get("direction") == "underperform" and price_signal.get("direction") == "weak":
        return "conflict"
    if market_signal.get("direction") == "underperform" and price_signal.get("available"):
        return "needs_ai_review"
    if sector_matches and price_signal.get("available"):
        return "supported"
    if market_signal.get("available") and price_signal.get("available"):
        return "supported"
    if sector_notes_available or market_signal.get("available") or price_signal.get("available"):
        return "needs_ai_review"
    return "missing"


def sector_price_finding(sector_matches, price_signal, sector_notes_available, market_signal=None):
    # type: (List[str], Dict[str, Any], bool, Any) -> str
    market_signal = market_signal if isinstance(market_signal, dict) else {}
    if sector_matches and price_signal.get("direction") == "weak":
        return "行业/板块线索命中，但个股走势偏弱，不能直接按行业强度给买入权重。"
    if market_signal.get("direction") == "underperform" and price_signal.get("available"):
        return "个股相对本地宽基市场样本落后，不能只按自身价位给买入/补仓权重。"
    if market_signal.get("direction") == "outperform" and price_signal.get("available"):
        return "个股走势强于本地宽基市场样本，可作为大盘对照支持，但仍需行业/公司/新闻确认。"
    if market_signal.get("direction") == "near_market" and price_signal.get("available"):
        return "个股走势接近本地宽基市场样本，需要行业、公司或新闻证据决定是否有超额理由。"
    if sector_matches and price_signal.get("available"):
        return "行业/板块线索命中且有个股价格结构，可检查是否为行业共振。"
    if sector_notes_available and not sector_matches:
        return "有行业/大盘线索但未映射到该股，需要补行业归属或让 AI 做语义映射。"
    if price_signal.get("available"):
        return "有个股价格结构但缺少行业/大盘对照，需防止孤立看图。"
    return "行业结构和个股价格结构均不足。"


def market_relative_signal(research):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    relative = research.get("market_relative") if isinstance(research.get("market_relative"), dict) else {}
    if not relative.get("available"):
        return {"available": False, "direction": "unknown", "evidence": []}
    rel20 = optional_number(relative.get("pct_20d_relative_to_market"))
    pct20 = optional_number(research.get("pct_20d"))
    market20 = optional_number(relative.get("pct_20d_market_median"))
    sample_count = int_number(relative.get("benchmark_sample_code_count"))
    label = relative.get("relative_label") or "unknown"
    if rel20 is None:
        direction = "unknown"
    elif rel20 >= 5:
        direction = "outperform"
    elif rel20 <= -5:
        direction = "underperform"
    else:
        direction = "near_market"
    evidence = []
    if pct20 is not None and market20 is not None and rel20 is not None:
        evidence.append(
            "本地宽基对照：个股20日{}，市场样本中位{}，超额{}，样本{}只。".format(
                fmt_pct(pct20),
                fmt_pct(market20),
                fmt_pct(rel20),
                sample_count,
            )
        )
    latest_date = relative.get("benchmark_latest_trade_date")
    if latest_date:
        evidence.append("宽基样本最新日期：{}。".format(latest_date))
    return {
        "available": True,
        "direction": direction,
        "relative_label": label,
        "pct_20d_relative_to_market": rel20,
        "evidence": evidence,
    }


def has_position_plan(row):
    # type: (Dict[str, Any]) -> bool
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    return bool(
        int_number(row.get("position")) > 0
        or int_number(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares")) > 0
        or int_number(suggestion.get("sell_shares")) > 0
        or int_number(suggestion.get("risk_shares")) > 0
    )


def activity_plan_finding(activity_matches, row, activity_context):
    # type: (List[str], Dict[str, Any], Dict[str, Any]) -> str
    label = str(activity_context.get("evidence_status_label") or activity_context.get("evidence_status") or "").strip()
    if activity_matches and has_position_plan(row):
        if activity_context_is_fresh(activity_context):
            return "今日只读委托/成交活动已命中该标的，可复核当前计划数量是否与当日行为一致。"
        if label:
            return "{}；命中该标的但不能当成今日委托状态确认，只能作为历史/待审证据。".format(label)
        return "委托/成交活动已命中该标的，可复核当前计划数量是否与历史/当日行为一致。"
    if activity_matches:
        if label:
            return "{}；有委托/成交活动，但当前计划没有明确数量，适合保留为复盘背景。".format(label)
        return "有委托/成交活动，但当前计划没有明确数量，适合保留为复盘背景。"
    if activity_context_is_fresh(activity_context):
        return "已读取今日只读委托/成交快照，未命中该标的；盘中计划按持仓、现金、可卖数量和价格触发处理，收盘后用活动快照与持仓变化复盘。"
    if activity_context.get("available"):
        return "已读取活动快照但未命中该标的，不能用委托/成交行为确认当前计划。"
    return "缺少委托、委托状态和成交活动快照。"


def activity_plan_status(activity_matches, row, activity_context):
    # type: (List[str], Dict[str, Any], Dict[str, Any]) -> str
    has_plan = has_position_plan(row)
    if not activity_matches:
        if activity_context_is_fresh(activity_context):
            return "supported"
        return status_for_pair(False, has_plan)
    if not has_plan:
        return "needs_ai_review"
    if activity_context_is_fresh(activity_context):
        return "supported"
    return "needs_ai_review"


def activity_context_is_fresh(activity_context):
    # type: (Dict[str, Any]) -> bool
    status = str(activity_context.get("evidence_status") or "").strip()
    quality = str(activity_context.get("evidence_quality") or "").strip()
    evidence = activity_context.get("activity_evidence") if isinstance(activity_context.get("activity_evidence"), dict) else {}
    return bool(
        status == "current_day_snapshot"
        or quality == "fresh"
        or evidence.get("status") == "current_day_snapshot"
        or evidence.get("quality") == "fresh"
    )


def review_selection_status(row, memory_matches):
    # type: (Dict[str, Any], List[str]) -> str
    adjustment = number(row.get("memory_rank_adjustment"))
    if adjustment < 0:
        return "conflict"
    if adjustment > 0 or memory_matches:
        return "supported"
    return "missing"


def review_selection_finding(row, memory_matches):
    # type: (Dict[str, Any], List[str]) -> str
    adjustment = number(row.get("memory_rank_adjustment"))
    reason = str(row.get("memory_rank_reason") or "").strip()
    if adjustment < 0:
        return "历史复盘对本次入选形成负向修正：{:+.0f}。{}。".format(adjustment, reason or "需谨慎复用同类逻辑")
    if adjustment > 0:
        return "历史复盘对本次入选形成正向修正：{:+.0f}。{}。".format(adjustment, reason or "但仍需当前证据确认")
    if memory_matches:
        return "存在历史建议/复盘记录，但尚未形成排序修正，需要人工判断是否仍适用。"
    return "缺少该标的可复用复盘样本。"


def summarize_cross_evidence_checks(items):
    # type: (List[Dict[str, Any]]) -> str
    if not items:
        return ""
    supported = [item for item in items if item.get("status") == "supported"]
    conflict = [item for item in items if item.get("status") == "conflict"]
    pending = [item for item in items if item.get("status") in ("needs_ai_review", "missing")]
    parts = []
    if supported:
        parts.append("已互证 {}".format(len(supported)))
    if conflict:
        parts.append("冲突 {}".format(len(conflict)))
    if pending:
        parts.append("待补/待审 {}".format(len(pending)))
    focus = [item.get("label") for item in (conflict or pending)[:2] if item.get("label")]
    if focus:
        parts.append("重点 {}".format("、".join(focus)))
    return "；".join(parts)


def summarize_factors(code, name, score, confidence, factors, missing_cross_checks, cross_evidence_checks=None):
    # type: (str, str, float, str, List[Dict[str, Any]], List[str], Any) -> str
    strongest = sorted(factors, key=lambda item: number(item.get("score")), reverse=True)[:2]
    weakest = sorted(factors, key=lambda item: number(item.get("score")))[:2]
    strong_text = "；".join("{} {:.0f}".format(item.get("label"), number(item.get("score"))) for item in strongest)
    weak_text = "；".join("{} {:.0f}".format(item.get("label"), number(item.get("score"))) for item in weakest)
    missing_text = "；".join(missing_cross_checks[:3])
    cross_text = summarize_cross_evidence_checks(cross_evidence_checks or [])
    return "{} {} 多因子依据分 {:.1f}，置信度 {}。强项：{}。短板：{}。交叉对照：{}。待补交叉验证：{}。".format(
        code,
        name,
        score,
        confidence,
        strong_text or "--",
        weak_text or "--",
        cross_text or "--",
        missing_text or "--",
    )


def note_items(notes, key):
    # type: (Dict[str, Any], str) -> List[str]
    values = notes.get(key) or []
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    return [str(item) for item in values if str(item or "").strip()]


def match_notes(notes, code, name, extra=None):
    # type: (List[str], str, str, Any) -> List[str]
    keywords = keywords_for(code, name, extra)
    result = []
    for item in notes:
        text = str(item or "").lower()
        if any(keyword and keyword.lower() in text for keyword in keywords):
            result.append(str(item))
    return result


def keywords_for(code, name, extra=None):
    # type: (str, str, Any) -> List[str]
    values = [normalize_code(code), str(name or "").strip()]
    if extra:
        for part in str(extra).replace("/", " ").replace("；", " ").split():
            if len(part) >= 2:
                values.append(part)
    return unique([item for item in values if item and item.upper() != normalize_code(code)[:6]])


def memory_matches_for_code(code, name, memory_context):
    # type: (str, str, Dict[str, Any]) -> List[str]
    matches = []
    for section in ("plans", "advice", "reviews"):
        values = memory_context.get(section) or []
        if not isinstance(values, list):
            continue
        for item in values:
            text = memory_item_text(item)
            if text_matches(text, code, name):
                matches.append(text)
    return unique(matches)


def activity_matches_for_code(code, name, activity_context):
    # type: (str, str, Dict[str, Any]) -> List[str]
    matches = []
    summary = activity_summary_for_code(code, activity_context)
    if summary:
        matches.extend(activity_summary_lines(summary))
    for section in ("orders", "trades", "activities"):
        values = activity_context.get(section) or []
        if not isinstance(values, list):
            continue
        for item in values:
            text = activity_item_text(item)
            if text_matches(text, code, name):
                matches.append(text)
    return unique(matches)


def activity_summary_for_code(code, activity_context):
    # type: (str, Dict[str, Any]) -> Dict[str, Any]
    summaries = activity_context.get("summary_by_code") if isinstance(activity_context.get("summary_by_code"), dict) else {}
    normalized = normalize_code(code)
    if normalized in summaries and isinstance(summaries.get(normalized), dict):
        return summaries.get(normalized) or {}
    short_code = normalized.split(".")[0]
    if short_code and short_code in summaries and isinstance(summaries.get(short_code), dict):
        return summaries.get(short_code) or {}
    for key, value in summaries.items():
        if not isinstance(value, dict):
            continue
        if normalize_code(key).split(".")[0] == short_code:
            return value
    return {}


def activity_summary_lines(summary):
    # type: (Dict[str, Any]) -> List[str]
    lines = []
    history_count = int_number(summary.get("historical_snapshot_count"))
    notes = summary.get("notes") if isinstance(summary.get("notes"), list) else []
    if notes:
        lines.extend([str(item) for item in notes[:3] if str(item or "").strip()])
    else:
        lines.append(
            "当日委托{}笔，成交{}笔，未完/未知{}笔，撤单{}笔，失败{}笔。".format(
                int_number(summary.get("order_count")),
                int_number(summary.get("trade_count")),
                int_number(summary.get("active_or_unfilled_order_count")),
                int_number(summary.get("cancelled_order_count")),
                int_number(summary.get("failed_order_count")),
            )
        )
    if history_count > 1:
        lines.append("历史委托/成交归档样本 {} 个快照，需结合盘后复盘判断是否可复用。".format(history_count))
    latest_avg = optional_number(summary.get("latest_average_trade_price") or summary.get("average_trade_price"))
    if latest_avg is not None and latest_avg > 0:
        lines.append("历史/最新成交均价线索 {:.3f}，仅作复盘对照。".format(latest_avg))
    flags = summary.get("manual_review_flags") if isinstance(summary.get("manual_review_flags"), list) else []
    if flags:
        lines.append("活动复核标记：{}。".format(",".join(str(item) for item in flags[:6])))
    return lines


def activity_item_text(item):
    # type: (Any) -> str
    if isinstance(item, dict):
        parts = []
        for key in (
            "code",
            "name",
            "time",
            "direction",
            "raw_direction",
            "price",
            "volume",
            "filled_volume",
            "amount",
            "status",
            "status_message",
            "activity_id",
            "related_activity_id",
            "notes",
        ):
            if item.get(key) is not None:
                parts.append(str(item.get(key)))
        return " | ".join(parts)
    return str(item)


def text_matches(text, code, name):
    # type: (str, str, str) -> bool
    clean = str(text or "").lower()
    normalized = normalize_code(code).lower()
    short_code = normalized.split(".")[0]
    return bool(
        normalized in clean
        or (len(short_code) >= 6 and short_code in clean)
        or (name and str(name).lower() in clean)
    )


def memory_item_text(item):
    # type: (Any) -> str
    if isinstance(item, dict):
        parts = []
        for key in (
            "code",
            "name",
            "plan_code",
            "plan_name",
            "title",
            "summary",
            "scenario",
            "planned_manual_action",
            "outcome",
            "lessons",
            "execution_quality",
            "notes",
        ):
            if item.get(key) is not None:
                parts.append(str(item.get(key)))
        return " | ".join(parts)
    return str(item)


def unique_flatten(groups):
    # type: (List[List[str]]) -> List[str]
    result = []
    for group in groups:
        for item in group:
            if item not in result:
                result.append(item)
    return result


def unique(values):
    # type: (List[str]) -> List[str]
    result = []
    for item in values:
        if item not in result:
            result.append(item)
    return result


def compact_text(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    limit = int(limit or 120)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def number(value):
    # type: (Any) -> float
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def int_number(value):
    # type: (Any) -> int
    return int(number(value))
