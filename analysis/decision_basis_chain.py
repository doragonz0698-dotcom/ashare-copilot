from typing import Any, Dict, List

from analysis.cross_evidence_matrix import (
    PAIRWISE_CROSS_EVIDENCE_VERSION,
    REQUIRED_PAIRWISE_ROW_COUNT,
    build_pairwise_cross_evidence_matrix,
    compact_pairwise_cross_evidence_matrix,
    pairwise_matrix_ok,
)
from analysis.evidence_priority import (
    EVIDENCE_PRIORITY_VERSION,
    build_evidence_priority_status,
)


DECISION_BASIS_CHAIN_VERSION = "2026-07-05-decision-basis-chain-v2"
REQUIRED_POINT_SIDES = ("buy", "sell", "risk")
REQUIRED_PAIRWISE_ROWS = REQUIRED_PAIRWISE_ROW_COUNT


def build_decision_basis_chain(item, detail=True):
    # type: (Any, bool) -> Dict[str, Any]
    """Build one canonical row-level explanation chain.

    The chain is an audit and AI-review input only. It summarizes existing
    evidence and point-basis data; it must not change ranking, prices, share
    counts, official status, or any broker path.
    """
    row = item if isinstance(item, dict) else {}
    evidence = row.get("decision_evidence") if isinstance(row.get("decision_evidence"), dict) else {}
    point_basis = row.get("point_basis") if isinstance(row.get("point_basis"), dict) else {}
    priority_status = row.get("evidence_priority_status") if isinstance(row.get("evidence_priority_status"), dict) else {}
    if not priority_status:
        priority_status = build_evidence_priority_status(evidence, point_basis, limit=6)
    pairwise_matrix = (
        row.get("pairwise_cross_evidence_matrix")
        if isinstance(row.get("pairwise_cross_evidence_matrix"), dict)
        else evidence.get("pairwise_cross_evidence_matrix")
    )
    if not isinstance(pairwise_matrix, dict):
        pairwise_matrix = build_pairwise_cross_evidence_matrix(evidence)
    compact_pairwise = compact_pairwise_cross_evidence_matrix(pairwise_matrix, limit=REQUIRED_PAIRWISE_ROWS if detail else REQUIRED_PAIRWISE_ROWS)
    point_sides = build_point_side_chain(point_basis)
    adaptive_queue = row.get("adaptive_review_queue") if isinstance(row.get("adaptive_review_queue"), list) else []
    if not adaptive_queue and isinstance(evidence.get("adaptive_review_queue"), list):
        adaptive_queue = evidence.get("adaptive_review_queue")
    blocker = row.get("cross_evidence_blocker") if isinstance(row.get("cross_evidence_blocker"), dict) else {}
    missing_inputs = list_values(evidence.get("missing_inputs"))
    missing_cross_checks = list_values(evidence.get("missing_cross_checks"))
    coverage = {
        "priority_model_count": len(list_values(evidence.get("priority_model")) or list_values(point_basis.get("priority_model"))),
        "required_basis_count": 6,
        "pairwise_rows": len(list_values(compact_pairwise.get("rows"))),
        "required_pairwise_rows": REQUIRED_PAIRWISE_ROWS,
        "point_side_count": len(point_sides),
        "adaptive_review_count": len(adaptive_queue),
        "missing_input_count": len(missing_inputs),
        "missing_cross_check_count": len(missing_cross_checks),
        "blocker_unresolved_pair_count": int_number(blocker.get("unresolved_pair_count")),
    }
    components = {
        "preselection": build_preselection_component(row),
        "evidence_priority_status": compact_priority_status(priority_status),
        "pairwise_cross_evidence_matrix": compact_pairwise,
        "point_sides": point_sides,
        "blocker": compact_blocker(blocker),
        "missing_inputs": missing_inputs[:8],
        "missing_cross_checks": missing_cross_checks[:8],
        "adaptive_review": compact_adaptive_review(adaptive_queue, row, evidence),
    }
    source_role = "recommended_holding" if row.get("plan_core") else "extended_review"
    if row.get("plan_actionable") is False:
        source_role = "sample_or_extended_review_only"
    summary = build_summary(row, coverage, components)
    return {
        "version": DECISION_BASIS_CHAIN_VERSION,
        "record_type": "decision_basis_chain",
        "code": row.get("code") or "",
        "name": row.get("name") or row.get("code") or "",
        "source_role": source_role,
        "summary": summary,
        "coverage": coverage,
        "components": components,
        "policy": {
            "explanation_only": True,
            "manual_only": True,
            "ai_review_required_for_official": True,
            "broker_instruction": False,
            "order_or_cancel_allowed": False,
            "does_not_change_ranking_or_points": True,
            "sample_pool_is_not_recommendation": row.get("plan_core") is not True,
            "missing_activity_is_gap_not_no_activity": True,
        },
        "contracts": {
            "evidence_priority_version": EVIDENCE_PRIORITY_VERSION,
            "pairwise_cross_evidence_version": PAIRWISE_CROSS_EVIDENCE_VERSION,
        },
    }


def decision_basis_chain_ok(chain):
    # type: (Any) -> bool
    data = chain if isinstance(chain, dict) else {}
    coverage = data.get("coverage") if isinstance(data.get("coverage"), dict) else {}
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    components = data.get("components") if isinstance(data.get("components"), dict) else {}
    pairwise = components.get("pairwise_cross_evidence_matrix") if isinstance(components.get("pairwise_cross_evidence_matrix"), dict) else {}
    return bool(
        data.get("version") == DECISION_BASIS_CHAIN_VERSION
        and data.get("record_type") == "decision_basis_chain"
        and str(data.get("summary") or "").strip()
        and int_number(coverage.get("priority_model_count")) >= int_number(coverage.get("required_basis_count") or 6)
        and int_number(coverage.get("pairwise_rows")) >= int_number(coverage.get("required_pairwise_rows") or REQUIRED_PAIRWISE_ROWS)
        and int_number(coverage.get("point_side_count")) >= len(REQUIRED_POINT_SIDES)
        and compact_pairwise_ok(pairwise)
        and policy.get("manual_only") is True
        and policy.get("ai_review_required_for_official") is True
        and policy.get("broker_instruction") is False
        and policy.get("order_or_cancel_allowed") is False
    )


def compact_pairwise_ok(pairwise):
    # type: (Any) -> bool
    data = pairwise if isinstance(pairwise, dict) else {}
    if pairwise_matrix_ok(data):
        return True
    return bool(
        data.get("version") == PAIRWISE_CROSS_EVIDENCE_VERSION
        and len(list_values(data.get("rows"))) >= 6
    )


def build_preselection_component(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "score": row.get("preselection_evidence_score"),
        "confidence": row.get("preselection_evidence_confidence") or "",
        "rank_adjustment": row.get("preselection_rank_adjustment"),
        "supported_count": int_number(row.get("preselection_supported_count")),
        "conflict_count": int_number(row.get("preselection_conflict_count")),
        "needs_review_count": int_number(row.get("preselection_needs_review_count")),
        "missing_count": int_number(row.get("preselection_missing_count")),
        "adaptive_review_count": int_number(row.get("preselection_adaptive_review_count")),
        "summary": short_text(row.get("preselection_evidence_summary"), 180),
    }


def compact_priority_status(priority):
    # type: (Any) -> Dict[str, Any]
    data = priority if isinstance(priority, dict) else {}
    rows = []
    for row in list_values(data.get("rows"))[:6]:
        if not isinstance(row, dict):
            continue
        rows.append({
            "priority": row.get("priority"),
            "key": row.get("key") or "",
            "label": row.get("short_label") or row.get("label") or row.get("key") or "",
            "score_band": row.get("score_band") or "",
            "current_status": row.get("current_status") or "",
            "missing_input_count": int_number(row.get("missing_input_count")),
            "hard_gate": bool(row.get("hard_gate")),
            "decision_effect": short_text(row.get("decision_effect"), 120),
            "missing_policy": short_text(row.get("missing_policy"), 120),
        })
    return {
        "version": data.get("version") or EVIDENCE_PRIORITY_VERSION,
        "text": short_text(data.get("text"), 300),
        "row_count": data.get("row_count") or len(rows),
        "ready_row_count": data.get("ready_row_count"),
        "cross_status_counts": data.get("cross_status_counts") if isinstance(data.get("cross_status_counts"), dict) else {},
        "rows": rows,
    }


def build_point_side_chain(point_basis):
    # type: (Any) -> List[Dict[str, Any]]
    data = point_basis if isinstance(point_basis, dict) else {}
    result = []
    for side in REQUIRED_POINT_SIDES:
        side_data = data.get(side) if isinstance(data.get(side), dict) else {}
        if not side_data:
            continue
        result.append({
            "side": side,
            "basis_level": side_data.get("basis_level"),
            "basis_shares": side_data.get("basis_shares"),
            "status": side_data.get("status") or "",
            "manual_only": bool(side_data.get("manual_only")),
            "ai_required": bool(side_data.get("ai_required")),
            "reason": short_text(side_data.get("reason"), 140),
            "prerequisites": list_text(side_data.get("prerequisites"), 4, 80),
            "invalid_if": list_text(side_data.get("invalid_if"), 4, 80),
            "postmarket_review_focus_items": list_text(side_data.get("postmarket_review_focus_items"), 4, 80),
        })
    return result


def compact_blocker(blocker):
    # type: (Any) -> Dict[str, Any]
    data = blocker if isinstance(blocker, dict) else {}
    if not data:
        return {}
    pairs = []
    for pair in list_values(data.get("unresolved_pairs"))[:4]:
        if not isinstance(pair, dict):
            continue
        pairs.append({
            "key": pair.get("key") or "",
            "status": pair.get("status") or "",
            "finding": short_text(pair.get("finding"), 100),
        })
    return {
        "summary": short_text(data.get("summary"), 180),
        "unresolved_pair_count": int_number(data.get("unresolved_pair_count")),
        "activity_blocker": bool(data.get("activity_blocker")),
        "learning_blocker": bool(data.get("learning_blocker")),
        "unresolved_pairs": pairs,
    }


def compact_adaptive_review(queue, row, evidence):
    # type: (Any, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    values = []
    for item in list_values(queue)[:5]:
        if not isinstance(item, dict):
            continue
        values.append({
            "key": item.get("key") or "",
            "title": short_text(item.get("title"), 60),
            "why": short_text(item.get("why"), 100),
            "ai_question": short_text(item.get("ai_question"), 120),
        })
    return {
        "count": len(list_values(queue)),
        "summary": short_text(row.get("adaptive_review_summary") or evidence.get("adaptive_review_summary"), 180),
        "items": values,
    }


def build_summary(row, coverage, components):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    pre = components.get("preselection") if isinstance(components.get("preselection"), dict) else {}
    priority = components.get("evidence_priority_status") if isinstance(components.get("evidence_priority_status"), dict) else {}
    pairwise = components.get("pairwise_cross_evidence_matrix") if isinstance(components.get("pairwise_cross_evidence_matrix"), dict) else {}
    point_sides = components.get("point_sides") if isinstance(components.get("point_sides"), list) else []
    blocker = components.get("blocker") if isinstance(components.get("blocker"), dict) else {}
    adaptive = components.get("adaptive_review") if isinstance(components.get("adaptive_review"), dict) else {}
    pair_counts = pairwise.get("status_counts") if isinstance(pairwise.get("status_counts"), dict) else {}
    side_text = "/".join(
        "{}:{}@{}".format(item.get("side"), item.get("status") or "--", item.get("basis_level") or "--")
        for item in point_sides
        if isinstance(item, dict)
    )
    parts = [
        "preselection score {} conf {} adj {}".format(
            pre.get("score") if pre.get("score") is not None else "--",
            pre.get("confidence") or "--",
            pre.get("rank_adjustment") if pre.get("rank_adjustment") is not None else "--",
        ),
        "priority families {}/{}".format(
            coverage.get("priority_model_count") or 0,
            coverage.get("required_basis_count") or 6,
        ),
        "pairwise rows {} support/conflict/review/missing {}/{}/{}/{}".format(
            coverage.get("pairwise_rows") or 0,
            pair_counts.get("supported") or 0,
            pair_counts.get("conflict") or 0,
            pair_counts.get("needs_ai_review") or 0,
            pair_counts.get("missing") or 0,
        ),
    ]
    if priority.get("text"):
        parts.append("priority {}".format(priority.get("text")))
    if side_text:
        parts.append("points {}".format(side_text))
    if blocker:
        parts.append("blockers {}".format(blocker.get("unresolved_pair_count") or 0))
    if coverage.get("missing_input_count") or coverage.get("missing_cross_check_count"):
        parts.append("gaps inputs {} cross {}".format(
            coverage.get("missing_input_count") or 0,
            coverage.get("missing_cross_check_count") or 0,
        ))
    if adaptive.get("count"):
        parts.append("AI followups {}".format(adaptive.get("count")))
    if row.get("plan_core") is not True:
        parts.append("sample/extended only, not a buy allocation seat")
    parts.append("manual reference only; no broker instruction")
    return "; ".join(short_text(part, 240) for part in parts if part)


def list_values(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def list_text(value, limit, text_limit):
    # type: (Any, int, int) -> List[str]
    result = []
    for item in list_values(value)[:limit]:
        text = short_text(item, text_limit)
        if text:
            result.append(text)
    return result


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def short_text(value, limit):
    # type: (Any, int) -> str
    text = str(value or "").strip()
    if limit and len(text) > limit:
        return text[: max(0, limit - 3)].rstrip() + "..."
    return text
