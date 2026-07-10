from typing import Any, Dict, List


PAIRWISE_CROSS_EVIDENCE_VERSION = "2026-07-05-pairwise-cross-evidence-v2"


PAIRWISE_COMPARISON_SPECS = [
    {
        "key": "company_event_vs_price",
        "left_family": "company_fundamentals_events",
        "right_family": "historical_price_action",
        "comparison_type": "company_report_or_event_to_price_level",
        "priority": 1,
        "decision_effect": "validate_or_discount_buy_take_profit_and_risk_lines",
        "missing_policy": "missing company evidence means price levels remain review-only",
        "postmarket_review_focus": "Did company/event evidence actually explain the price reaction and planned levels?",
    },
    {
        "key": "news_vs_price_level",
        "left_family": "global_macro_and_news",
        "right_family": "historical_price_action",
        "comparison_type": "news_macro_risk_to_price_level",
        "priority": 2,
        "decision_effect": "discount_price_levels_when_external_risk_is_unmapped_or_negative",
        "missing_policy": "missing news or macro mapping cannot be counted as support",
        "postmarket_review_focus": "Did overnight or intraday news validate, contradict, or fail to explain the planned level?",
    },
    {
        "key": "price_move_vs_news",
        "left_family": "historical_price_action",
        "right_family": "global_macro_and_news",
        "comparison_type": "price_move_to_news_explanation",
        "priority": 3,
        "decision_effect": "flag_price_only_moves_for_ai_or_manual_review",
        "missing_policy": "price movement without a driver lowers confidence rather than proving conviction",
        "postmarket_review_focus": "Was the move event-driven, liquidity-driven, or only technical noise?",
    },
    {
        "key": "sector_market_vs_stock",
        "left_family": "sector_market_structure",
        "right_family": "historical_price_action",
        "comparison_type": "sector_market_structure_to_stock_trend",
        "priority": 4,
        "decision_effect": "separate broad/sector confirmation from isolated stock moves",
        "missing_policy": "missing sector mapping keeps the row below high-confidence status",
        "postmarket_review_focus": "Did sector or broad-market structure confirm the individual stock move?",
    },
    {
        "key": "activity_vs_position_plan",
        "left_family": "trading_memory_and_activity",
        "right_family": "position_cash_and_risk",
        "comparison_type": "readonly_activity_to_current_position_plan",
        "priority": 5,
        "decision_effect": "hard evidence boundary for sellable quantity and execution-history assumptions",
        "missing_policy": "missing activity is an evidence gap, never proof of no orders or no trades",
        "postmarket_review_focus": "Did order/trade status or missing activity evidence change how the plan should be interpreted?",
    },
    {
        "key": "review_memory_vs_selection",
        "left_family": "trading_memory_and_activity",
        "right_family": "historical_price_action",
        "comparison_type": "ai_reviewed_memory_to_current_selection_reason",
        "priority": 6,
        "decision_effect": "feed only AI-approved postmarket learning back into future ranking",
        "missing_policy": "missing official learning samples means no memory-based boost or penalty",
        "postmarket_review_focus": "Should this outcome become an official learning sample that adjusts future ranking?",
    },
    {
        "key": "global_macro_vs_sector_beta",
        "left_family": "global_macro_and_news",
        "right_family": "sector_market_structure",
        "comparison_type": "international_macro_to_sector_beta_and_risk_appetite",
        "priority": 7,
        "decision_effect": "discount sector-sensitive rows when overseas, FX, commodity, or risk-appetite signals contradict the sector move",
        "missing_policy": "missing international or macro-sector mapping must be an AI review gap, not ignored",
        "postmarket_review_focus": "Did international, FX, commodity, or macro risk explain the sector move before the stock-specific level worked or failed?",
    },
    {
        "key": "industry_policy_vs_company_event",
        "left_family": "sector_market_structure",
        "right_family": "company_fundamentals_events",
        "comparison_type": "industry_policy_and_peer_context_to_company_event",
        "priority": 8,
        "decision_effect": "separate company-specific catalysts from industry-wide policy or peer repricing",
        "missing_policy": "missing industry-policy or peer context prevents treating company news as isolated conviction",
        "postmarket_review_focus": "Was the move driven by the company itself, industry policy, peer comparison, or a mix that should change future ranking?",
    },
    {
        "key": "earnings_report_vs_news_expectation",
        "left_family": "company_fundamentals_events",
        "right_family": "global_macro_and_news",
        "comparison_type": "earnings_report_to_news_expectation_and_sentiment",
        "priority": 9,
        "decision_effect": "test whether reported performance matches market/news expectations before trusting price targets",
        "missing_policy": "missing report-versus-expectation mapping keeps buy and profit-taking points review-only",
        "postmarket_review_focus": "Did earnings, guidance, or report quality match the news expectation embedded in the price move?",
    },
    {
        "key": "historical_activity_vs_price_points",
        "left_family": "trading_memory_and_activity",
        "right_family": "historical_price_action",
        "comparison_type": "historical_orders_trades_and_reviews_to_current_price_points",
        "priority": 10,
        "decision_effect": "prevent repeating failed manual patterns and allow only AI-reviewed historical activity to influence point confidence",
        "missing_policy": "missing historical order/trade archives or official reviews means no behavior-based confidence boost",
        "postmarket_review_focus": "Did prior entrust/trade behavior and AI-reviewed outcomes support or contradict today's buy, stop, take-profit, or T plan?",
    },
    {
        "key": "liquidity_volume_vs_fundamental_conviction",
        "left_family": "historical_price_action",
        "right_family": "company_fundamentals_events",
        "comparison_type": "liquidity_volume_confirmation_to_fundamental_conviction",
        "priority": 11,
        "decision_effect": "avoid sizing up on thin liquidity or volume spikes that are not supported by company evidence",
        "missing_policy": "missing liquidity-volume confirmation lowers point confidence even when company notes look positive",
        "postmarket_review_focus": "Did volume and liquidity confirm the company thesis, or was the price point mostly unsupported flow?",
    },
]

REQUIRED_PAIRWISE_ROW_COUNT = len(PAIRWISE_COMPARISON_SPECS)


def build_pairwise_cross_evidence_matrix(evidence):
    # type: (Any) -> Dict[str, Any]
    """Build a machine-checkable pairwise evidence-comparison matrix.

    This is a read-only explanation contract. It summarizes existing row
    evidence and must not change ranking, prices, share counts, or workflow
    status.
    """
    evidence = evidence if isinstance(evidence, dict) else {}
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    by_key = {}
    for check in checks:
        if isinstance(check, dict) and check.get("key"):
            by_key[str(check.get("key"))] = check

    rows = []
    for spec in PAIRWISE_COMPARISON_SPECS:
        check = by_key.get(spec["key"]) or {}
        evidence_items = check.get("evidence") if isinstance(check.get("evidence"), list) else []
        ai_questions = check.get("ai_questions") if isinstance(check.get("ai_questions"), list) else []
        status = normalize_status(check.get("status") or "missing")
        rows.append({
            "priority": spec["priority"],
            "key": spec["key"],
            "left_family": spec["left_family"],
            "right_family": spec["right_family"],
            "comparison_type": spec["comparison_type"],
            "status": status,
            "finding": compact_text(check.get("finding"), 220),
            "evidence_count": len(evidence_items),
            "ai_question_count": len(ai_questions),
            "decision_effect": spec["decision_effect"],
            "missing_policy": spec["missing_policy"],
            "postmarket_review_focus": spec["postmarket_review_focus"],
            "matrix_row_ready": True,
            "evidence_gap_visible": bool(not check or status == "missing"),
            "evidence": [compact_text(item, 140) for item in evidence_items[:4]],
            "ai_questions": [compact_text(item, 140) for item in ai_questions[:4]],
        })

    counts = count_rows(rows)
    return {
        "version": PAIRWISE_CROSS_EVIDENCE_VERSION,
        "required": True,
        "row_count": len(rows),
        "ready_row_count": len([row for row in rows if row.get("matrix_row_ready")]),
        "status_counts": counts,
        "rows": rows,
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
        "policy": (
            "Every formal row must compare evidence families in pairs: company/event versus price, "
            "news/macro versus price, price versus news, sector/market versus stock, activity versus "
            "position plan, official learning memory versus selection reason, global macro versus sector, "
            "industry policy versus company events, earnings versus news expectations, historical activity "
            "versus current price points, and liquidity/volume versus company conviction. Missing or conflicting "
            "pairs must remain visible and cannot be counted as support. AI review must add context-specific "
            "cross-checks beyond this fixed minimum when the row's facts require it."
        ),
        "explanation_only": True,
        "does_not_change_ranking_or_points": True,
    }


def compact_pairwise_cross_evidence_matrix(matrix, limit=6):
    # type: (Any, int) -> Dict[str, Any]
    matrix = matrix if isinstance(matrix, dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    effective_limit = max(int(limit or 0), REQUIRED_PAIRWISE_ROW_COUNT)
    compact_rows = []
    for row in rows[:effective_limit]:
        if not isinstance(row, dict):
            continue
        compact_rows.append({
            "priority": row.get("priority"),
            "key": row.get("key") or "",
            "left_family": row.get("left_family") or "",
            "right_family": row.get("right_family") or "",
            "comparison_type": row.get("comparison_type") or "",
            "status": row.get("status") or "",
            "finding": compact_text(row.get("finding"), 120),
            "decision_effect": compact_text(row.get("decision_effect"), 120),
            "missing_policy": compact_text(row.get("missing_policy"), 120),
            "postmarket_review_focus": compact_text(row.get("postmarket_review_focus"), 120),
            "evidence_gap_visible": bool(row.get("evidence_gap_visible")),
        })
    return {
        "version": matrix.get("version") or PAIRWISE_CROSS_EVIDENCE_VERSION,
        "row_count": matrix.get("row_count") or len(rows),
        "ready_row_count": matrix.get("ready_row_count") or 0,
        "status_counts": matrix.get("status_counts") if isinstance(matrix.get("status_counts"), dict) else {},
        "rows": compact_rows,
        "policy": compact_text(matrix.get("policy"), 260),
        "explanation_only": bool(matrix.get("explanation_only", True)),
    }


def pairwise_matrix_ok(matrix):
    # type: (Any) -> bool
    matrix = matrix if isinstance(matrix, dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    if matrix.get("version") != PAIRWISE_CROSS_EVIDENCE_VERSION:
        return False
    if len(rows) < REQUIRED_PAIRWISE_ROW_COUNT:
        return False
    required = set(matrix.get("required_fields") if isinstance(matrix.get("required_fields"), list) else [])
    for field in (
        "priority",
        "key",
        "left_family",
        "right_family",
        "comparison_type",
        "status",
        "decision_effect",
        "missing_policy",
        "postmarket_review_focus",
    ):
        if field not in required:
            return False
    required_keys = set(spec.get("key") for spec in PAIRWISE_COMPARISON_SPECS)
    row_keys = set()
    for row in rows[:REQUIRED_PAIRWISE_ROW_COUNT]:
        if not isinstance(row, dict) or not row.get("matrix_row_ready"):
            return False
        key = row.get("key")
        if key:
            row_keys.add(key)
        if not str(row.get("decision_effect") or "").strip():
            return False
        if not str(row.get("missing_policy") or "").strip():
            return False
        if not str(row.get("postmarket_review_focus") or "").strip():
            return False
    return required_keys.issubset(row_keys)


def count_rows(rows):
    # type: (List[Dict[str, Any]]) -> Dict[str, int]
    result = {"supported": 0, "conflict": 0, "needs_ai_review": 0, "missing": 0}
    for row in rows:
        status = str(row.get("status") or "missing")
        if status not in result:
            status = "missing"
        result[status] += 1
    return result


def normalize_status(status):
    # type: (Any) -> str
    text = str(status or "").strip()
    if text in ("supported", "conflict", "needs_ai_review", "missing"):
        return text
    return "missing"


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."
