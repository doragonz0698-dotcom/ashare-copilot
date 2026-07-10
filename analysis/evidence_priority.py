from typing import Any, Dict, List


EVIDENCE_PRIORITY_VERSION = "2026-07-04-row-evidence-priority-v2"

SHORT_LABELS = {
    "持仓/现金/风险预算": "持仓风险",
    "历史盘面与候选强度": "历史盘面",
    "行业与大盘结构": "行业大盘",
    "国际市场与新闻风险": "国际新闻",
    "公司业绩/公告/事件": "公司事件",
    "历史决策/委托成交活动": "委托记忆",
}

PRIORITY_EXPECTATIONS = {
    "position_cash_and_risk": {
        "expected_proof": "holdings, cash, sellable shares, permissions, and risk budget",
        "decision_effect": "hard constraint; may cap size or mark a row review-only",
        "missing_policy": "missing or stale position/cash/sellable data cannot be replaced by price strength",
        "hard_gate": True,
    },
    "historical_price_action": {
        "expected_proof": "daily bars, trend, volume, drawdown, and candidate strength",
        "decision_effect": "primary filter for candidate strength and price-zone plausibility",
        "missing_policy": "missing history keeps the row in review rather than high-conviction selection",
        "hard_gate": False,
    },
    "sector_market_structure": {
        "expected_proof": "industry, sector, index, peer, and broad-market comparison",
        "decision_effect": "cross-checks whether the stock is moving with or against its structure",
        "missing_policy": "missing sector/market context lowers confidence and asks for AI/manual review",
        "hard_gate": False,
    },
    "global_macro_and_news": {
        "expected_proof": "policy, macro, FX, commodity, international market, and news risk context",
        "decision_effect": "discounts or validates price levels when external risk is relevant",
        "missing_policy": "missing news/macro context must be shown as a gap, not ignored",
        "hard_gate": False,
    },
    "company_fundamentals_events": {
        "expected_proof": "earnings, reports, announcements, events, valuation sensitivity, and explicit risks",
        "decision_effect": "tests whether buy/sell/risk points are consistent with company-specific facts",
        "missing_policy": "missing company evidence prevents treating local price levels as fully justified",
        "hard_gate": False,
    },
    "trading_memory_and_activity": {
        "expected_proof": "read-only orders/trades, activity archives, and AI-approved postmarket memory",
        "decision_effect": "validates execution history and feeds later ranking only after official AI review",
        "missing_policy": "missing activity or memory is an evidence gap; it is not proof of no orders or trades",
        "hard_gate": True,
    },
}


def build_evidence_priority_status(evidence, point_basis=None, limit=6):
    # type: (Any, Any, int) -> Dict[str, Any]
    """Build a compact read-only status for row-level evidence priority.

    This is an explanation layer only. It summarizes existing evidence fields
    and must not alter ranking, prices, share counts, or official workflow
    status.
    """
    evidence = evidence if isinstance(evidence, dict) else {}
    point_basis = point_basis if isinstance(point_basis, dict) else {}
    model = evidence.get("priority_model") if isinstance(evidence.get("priority_model"), list) else []
    if not model and isinstance(point_basis.get("priority_model"), list):
        model = point_basis.get("priority_model")
    factors = evidence.get("factors") if isinstance(evidence.get("factors"), list) else []
    factor_by_key = {}
    for factor in factors:
        if isinstance(factor, dict) and factor.get("key"):
            factor_by_key[str(factor.get("key"))] = factor

    source_rows = model if model else factors
    rows = []
    for index, item in enumerate(sorted_priority_rows(source_rows)[:limit], start=1):
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        factor = factor_by_key.get(key) or item
        score = number_or_none(factor.get("score"))
        missing_inputs = list_values(factor.get("missing_inputs"))
        evidence_items = list_values(factor.get("evidence"))
        expectation = PRIORITY_EXPECTATIONS.get(key, {})
        row = {
            "priority": int_number(item.get("priority") or index),
            "key": key,
            "label": item.get("label") or factor.get("label") or key,
            "short_label": short_basis_label(item.get("label") or factor.get("label") or key),
            "role": item.get("role") or "",
            "weight": item.get("weight") if item.get("weight") is not None else factor.get("weight"),
            "score": score,
            "score_band": score_band(score),
            "current_status": evidence_row_status(score, missing_inputs, evidence_items),
            "missing_input_count": len(missing_inputs),
            "evidence_count": len(evidence_items),
            "expected_proof": expectation.get("expected_proof") or "",
            "decision_effect": expectation.get("decision_effect") or "",
            "missing_policy": expectation.get("missing_policy") or "",
            "hard_gate": bool(expectation.get("hard_gate")),
            "matrix_row_ready": evidence_row_ready(score, missing_inputs, evidence_items),
        }
        rows.append(row)

    counts = cross_evidence_counts(evidence, point_basis)
    text_parts = []
    for row in rows:
        missing = "/缺{}".format(row.get("missing_input_count")) if row.get("missing_input_count") else ""
        text_parts.append("{}{}={}{}".format(
            row.get("priority"),
            row.get("short_label") or row.get("label") or "--",
            row.get("score_band") or "待查",
            missing,
        ))
    if counts.get("supported") or counts.get("conflict") or counts.get("pending"):
        text_parts.append("互证支{}/冲{}/待{}".format(
            counts.get("supported") or 0,
            counts.get("conflict") or 0,
            counts.get("pending") or 0,
        ))
    return {
        "version": EVIDENCE_PRIORITY_VERSION,
        "text": "；".join(text_parts),
        "rows": rows,
        "row_count": len(rows),
        "ready_row_count": len([row for row in rows if row.get("matrix_row_ready")]),
        "cross_status_counts": counts,
        "priority_matrix_required_fields": [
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
        "priority_policy": (
            "Use holdings/cash/sellable shares and activity/memory as hard evidence boundaries; use price action as "
            "the primary filter; use sector/market, macro/news, and company events as mandatory cross-checks. "
            "Missing or conflicting evidence reduces confidence and review status; it must not be counted as support."
        ),
        "matrix_is_explanation_only": True,
        "does_not_change_ranking_or_points": True,
        "policy": "只读解释层；用于显示每行依据优先级、强弱、缺口和互证状态，不改变排序、点位、股数或官方状态。",
    }


def evidence_priority_text(evidence, point_basis=None, limit=6):
    # type: (Any, Any, int) -> str
    return build_evidence_priority_status(evidence, point_basis, limit=limit).get("text") or ""


def sorted_priority_rows(rows):
    # type: (Any) -> List[Dict[str, Any]]
    values = [row for row in (rows or []) if isinstance(row, dict)]
    return sorted(values, key=lambda row: int_number(row.get("priority") or 99))


def cross_evidence_counts(evidence, point_basis):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, int]
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    supported = 0
    conflict = 0
    pending = 0
    if checks:
        for item in checks:
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "")
            if status == "supported":
                supported += 1
            elif status == "conflict":
                conflict += 1
            elif status in ("missing", "needs_ai_review"):
                pending += 1
    elif isinstance(point_basis.get("cross_status_counts"), dict):
        counts = point_basis.get("cross_status_counts") or {}
        supported = int_number(counts.get("supported"))
        conflict = int_number(counts.get("conflict"))
        pending = int_number(counts.get("missing")) + int_number(counts.get("needs_ai_review"))
    return {
        "supported": supported,
        "conflict": conflict,
        "pending": pending,
    }


def short_basis_label(label):
    # type: (Any) -> str
    text = str(label or "").strip()
    if text in SHORT_LABELS:
        return SHORT_LABELS[text]
    text = text.replace("与", "").replace("/公告/事件", "事件")
    return text[:6]


def score_band(score):
    # type: (Any) -> str
    value = number_or_none(score)
    if value is None:
        return "待查"
    if value >= 75:
        return "强"
    if value >= 55:
        return "中"
    if value >= 40:
        return "弱"
    return "缺"


def evidence_row_status(score, missing_inputs, evidence_items):
    # type: (Any, List[Any], List[Any]) -> str
    value = number_or_none(score)
    if not evidence_items and missing_inputs:
        return "missing"
    if value is None:
        return "needs_review"
    if value >= 70 and len(missing_inputs) <= 1:
        return "supported"
    if value >= 45:
        return "partial"
    return "weak_or_missing"


def evidence_row_ready(score, missing_inputs, evidence_items):
    # type: (Any, List[Any], List[Any]) -> bool
    value = number_or_none(score)
    return bool(evidence_items) and value is not None and value >= 45 and len(missing_inputs) <= 3


def number_or_none(value):
    # type: (Any) -> Any
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def list_values(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []
