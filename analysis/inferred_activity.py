from typing import Any, Dict, List


INFERRED_ACTIVITY_VERSION = "2026-07-05-two-layer-inferred-activity-v1"


def build_inferred_activity(plan=None, scenario_targets=None, intraday_trigger_evidence=None, holdings_snapshot=None, activity_scenario_evidence=None, trading_date=""):
    # type: (Any, Any, Any, Any, Any, str) -> Dict[str, Any]
    plan_data = plan if isinstance(plan, dict) else {}
    plan_items = list_or_empty(plan_data.get("items"))
    target_rows = scenario_targets if isinstance(scenario_targets, list) else []
    trigger_rows = list_or_empty(dict_or_empty(intraday_trigger_evidence).get("rows"))
    activity_rows = list_or_empty(dict_or_empty(activity_scenario_evidence).get("rows"))

    holdings_context = build_holdings_context(holdings_snapshot)
    targets_by_code = group_by_code(target_rows)
    triggers_by_code = group_by_code(trigger_rows)
    activity_by_code = group_by_code(activity_rows)
    plan_by_code = index_plan_items(plan_items)

    codes = []
    for item in plan_items:
        code = normalize_code(dict_or_empty(item).get("code"))
        if code and code not in codes:
            codes.append(code)
    for target in target_rows:
        code = normalize_code(dict_or_empty(target).get("code"))
        if code and code not in codes:
            codes.append(code)

    rows = []
    for code in codes:
        item = plan_by_code.get(code) or {}
        rows.append(build_inference_row(
            code,
            item,
            targets_by_code.get(code) or [],
            triggers_by_code.get(code) or [],
            activity_by_code.get(code) or [],
            holdings_context,
        ))

    summary = summarize_rows(rows, holdings_context, target_rows, trigger_rows, activity_rows)
    return {
        "version": INFERRED_ACTIVITY_VERSION,
        "trading_date": trading_date or "",
        "inference_kind": "base_loop_inference",
        "record_type": "inference_package",
        "summary": summary,
        "rows": rows,
        "loop_design": {
            "base_loop": {
                "enabled": True,
                "uses_premarket_frozen_plan": True,
                "uses_intraday_price_trigger_records": True,
                "uses_postmarket_holdings_cash_available_cost_changes": True,
                "direct_order_trade_read_required": False,
                "output_kind": "推断活动，不是真实成交记录",
            },
            "enhanced_loop": {
                "enabled_when_readonly_activity_import_available": True,
                "calibrates_base_inference": True,
                "blocks_base_loop": False,
                "accepted_source": "future read-only same-day order/trade import or date-matched archive",
            },
        },
        "policy": {
            "must_label_every_row_as_inference": True,
            "inference_is_not_actual_trade_record": True,
            "direct_activity_not_required_for_base_loop": True,
            "direct_activity_only_enhances_calibration": True,
            "bad_or_empty_holdings_snapshot_is_not_full_liquidation": True,
            "missing_activity_is_not_no_activity": True,
            "price_trigger_is_not_trade_activity": True,
        },
        "safety_boundary": {
            "read_only_interpretation": True,
            "does_not_query_qmt": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_store_credentials": True,
            "manual_review_only": True,
        },
    }


def build_inference_row(code, plan_item, scenario_targets, trigger_rows, activity_rows, holdings_context):
    # type: (str, Dict[str, Any], List[Any], List[Any], List[Any], Dict[str, Any]) -> Dict[str, Any]
    current = dict_or_empty(dict_or_empty(holdings_context.get("positions_by_code")).get(code))
    snapshot_valid = bool(holdings_context.get("snapshot_valid"))
    plan_position = number_or_none(plan_item.get("position"))
    plan_available = number_or_none(plan_item.get("available_position"))
    plan_cost = number_or_none(first_present([
        dict_or_empty(plan_item.get("position_reference")).get("cost_price"),
        plan_item.get("cost_price"),
    ]))
    current_position = number_or_none(current.get("position")) if snapshot_valid else None
    current_available = number_or_none(current.get("available_position")) if snapshot_valid else None
    current_cost = number_or_none(current.get("cost_price")) if snapshot_valid else None
    if snapshot_valid and current_position is None:
        current_position = 0.0
        current_available = 0.0

    trigger_summary = summarize_triggers(trigger_rows)
    activity_summary = summarize_activity_rows(activity_rows)
    classification = classify_inference(
        plan_position,
        plan_available,
        plan_cost,
        current_position,
        current_available,
        current_cost,
        snapshot_valid,
        trigger_summary,
        scenario_targets,
    )
    label = inference_label(classification.get("action_type"))
    message = "{}；不是 QMT 委托/成交记录，不能当作真实成交。".format(label)
    return {
        "record_type": "inference",
        "code": code,
        "name": plan_item.get("name") or first_target_name(scenario_targets) or code,
        "plan_rank": plan_item.get("plan_rank"),
        "plan_source_label": plan_item.get("plan_source_label") or "",
        "premarket_primary_action": plan_item.get("primary_action") or "",
        "inference_label": label,
        "message": message,
        "inferred_action_type": classification.get("action_type"),
        "confidence": classification.get("confidence"),
        "confidence_score": classification.get("confidence_score"),
        "confidence_basis": classification.get("basis") or [],
        "explicit_not_actual_trade": True,
        "actual_trade_record": False,
        "basis": {
            "premarket_position": plan_position,
            "premarket_available_position": plan_available,
            "premarket_cost_price": plan_cost,
            "postmarket_position": current_position,
            "postmarket_available_position": current_available,
            "postmarket_cost_price": current_cost,
            "position_delta": delta_or_none(current_position, plan_position),
            "available_position_delta": delta_or_none(current_available, plan_available),
            "cost_price_delta": delta_or_none(current_cost, plan_cost),
            "postmarket_snapshot_valid": snapshot_valid,
            "postmarket_snapshot_quality": holdings_context.get("quality"),
            "postmarket_snapshot_message": holdings_context.get("message"),
            "postmarket_asset": holdings_context.get("asset"),
            "intraday_trigger_summary": trigger_summary,
            "enhanced_activity_summary": activity_summary,
            "planned_scenarios": compact_scenarios(scenario_targets),
        },
        "calibration": {
            "direct_activity_available": activity_summary.get("direct_activity_available"),
            "calibration_status": "calibrated_with_readonly_activity" if activity_summary.get("direct_activity_available") else "not_calibrated_no_direct_activity",
            "direct_activity_required_for_base_loop": False,
            "enhanced_loop_blocks_base_loop": False,
        },
    }


def classify_inference(plan_position, plan_available, plan_cost, current_position, current_available, current_cost, snapshot_valid, trigger_summary, scenario_targets):
    # type: (Any, Any, Any, Any, Any, Any, bool, Dict[str, Any], List[Any]) -> Dict[str, Any]
    if not snapshot_valid:
        return inference_result(
            "unknown",
            "low",
            0.2,
            ["postmarket holdings snapshot failed quality checks; do not infer liquidation from an empty/zero snapshot"],
        )
    if current_position is None or plan_position is None:
        return inference_result(
            "unknown",
            "low",
            0.25,
            ["position before/after is incomplete"],
        )
    position_delta = current_position - plan_position
    available_delta = delta_or_none(current_available, plan_available)
    cost_delta = delta_or_none(current_cost, plan_cost)
    cost_changed = abs(cost_delta) > 0.0001 if cost_delta is not None else False
    available_changed = abs(available_delta) > 0.0001 if available_delta is not None else False
    buy_trigger = bool(trigger_summary.get("buy_triggered_or_near"))
    sell_trigger = bool(trigger_summary.get("sell_triggered_or_near"))
    planned_buy = any(normalize_action_type(dict_or_empty(item).get("action_type")) == "buy_or_replenish" for item in scenario_targets)
    planned_sell = any(normalize_action_type(dict_or_empty(item).get("action_type")) in ("profit_take_or_t", "risk_control") for item in scenario_targets)

    if position_delta > 0:
        action = "possible_replenish" if plan_position > 0 else "possible_buy"
        score = 0.72 if (buy_trigger or planned_buy) else 0.58
        return inference_result(action, confidence_from_score(score), score, [
            "postmarket position increased by {}".format(int_or_float(position_delta)),
            "buy-side trigger/planned scenario={}".format(bool(buy_trigger or planned_buy)),
        ])
    if position_delta < 0:
        action = "possible_sell" if current_position <= 0 else "possible_reduce"
        score = 0.72 if (sell_trigger or planned_sell) else 0.58
        return inference_result(action, confidence_from_score(score), score, [
            "postmarket position decreased by {}".format(int_or_float(abs(position_delta))),
            "sell/risk trigger or planned scenario={}".format(bool(sell_trigger or planned_sell)),
        ])
    if cost_changed or available_changed:
        score = 0.62 if (buy_trigger or sell_trigger or planned_buy or planned_sell) else 0.48
        return inference_result("possible_t", confidence_from_score(score), score, [
            "position unchanged but available quantity or cost changed",
            "available_delta={}".format(int_or_float(available_delta)),
            "cost_delta={}".format(round(cost_delta, 6) if cost_delta is not None else None),
        ])
    score = 0.62 if not (buy_trigger or sell_trigger) else 0.46
    return inference_result("likely_no_action", confidence_from_score(score), score, [
        "position, available quantity, and cost show no observable change",
        "price trigger touched_or_near={}".format(bool(buy_trigger or sell_trigger)),
    ])


def inference_result(action_type, confidence, score, basis):
    # type: (str, str, float, List[str]) -> Dict[str, Any]
    return {
        "action_type": action_type,
        "confidence": confidence,
        "confidence_score": round(float(score), 3),
        "basis": basis,
    }


def inference_label(action_type):
    # type: (Any) -> str
    labels = {
        "possible_buy": "推断: 可能发生买入",
        "possible_replenish": "推断: 可能发生补仓",
        "possible_sell": "推断: 可能发生卖出",
        "possible_reduce": "推断: 可能发生减仓",
        "possible_t": "推断: 可能发生做T或成本变化",
        "likely_no_action": "推断: 可能未操作",
        "unknown": "推断: 证据不足，无法判断",
    }
    return labels.get(str(action_type or ""), "推断: 证据不足，无法判断")


def summarize_rows(rows, holdings_context, scenario_targets, trigger_rows, activity_rows):
    # type: (List[Dict[str, Any]], Dict[str, Any], List[Any], List[Any], List[Any]) -> Dict[str, Any]
    action_counts = {}
    confidence_counts = {}
    for row in rows:
        add_count(action_counts, row.get("inferred_action_type"))
        add_count(confidence_counts, row.get("confidence"))
    explicit_count = sum(1 for row in rows if row.get("explicit_not_actual_trade") is True and row.get("record_type") == "inference")
    direct_available = any(summarize_activity_rows([row]).get("direct_activity_available") for row in activity_rows)
    return {
        "base_loop_ready": bool(rows),
        "row_count": len(rows),
        "code_count": len(unique_codes(rows)),
        "scenario_target_count": len(scenario_targets),
        "intraday_trigger_row_count": len(trigger_rows),
        "activity_scenario_row_count": len(activity_rows),
        "postmarket_holdings_snapshot_valid": bool(holdings_context.get("snapshot_valid")),
        "postmarket_holdings_snapshot_quality": holdings_context.get("quality"),
        "action_type_counts": action_counts,
        "confidence_counts": confidence_counts,
        "unknown_count": int(action_counts.get("unknown") or 0),
        "possible_trade_like_inference_count": int(sum(action_counts.get(key, 0) for key in [
            "possible_buy",
            "possible_replenish",
            "possible_sell",
            "possible_reduce",
            "possible_t",
        ])),
        "likely_no_action_count": int(action_counts.get("likely_no_action") or 0),
        "explicit_inference_row_count": explicit_count,
        "actual_trade_record_count": 0,
        "direct_activity_required_for_base_loop": False,
        "enhanced_direct_activity_available": bool(direct_available),
        "enhanced_direct_activity_blocks_base_loop": False,
    }


def build_holdings_context(holdings_snapshot):
    # type: (Any) -> Dict[str, Any]
    data = holdings_snapshot if isinstance(holdings_snapshot, dict) else {}
    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    positions = data.get("positions") if isinstance(data.get("positions"), list) else []
    position_count = int_number(data.get("position_count"))
    cash = number_or_none(asset.get("cash"))
    total_asset = number_or_none(asset.get("total_asset"))
    market_value = number_or_none(asset.get("market_value"))
    positive_asset = any(value is not None and value > 0 for value in (cash, total_asset, market_value))
    snapshot_valid = bool(positions or position_count > 0 or positive_asset)
    quality = "usable" if snapshot_valid else "invalid_or_empty"
    message = "usable postmarket holdings snapshot" if snapshot_valid else "empty/zero holdings snapshot is not enough to infer full liquidation"
    return {
        "snapshot_valid": snapshot_valid,
        "quality": quality,
        "message": message,
        "timestamp": data.get("timestamp") or data.get("generated_at") or "",
        "asset": {
            "cash": cash,
            "total_asset": total_asset,
            "market_value": market_value,
        },
        "positions_by_code": index_positions(positions) if snapshot_valid else {},
    }


def summarize_triggers(rows):
    # type: (List[Any]) -> Dict[str, Any]
    result_counts = {}
    buy_touch = False
    sell_touch = False
    compact = []
    for item in rows:
        row = dict_or_empty(item)
        action = normalize_action_type(row.get("action_type"))
        result = str(row.get("trigger_result") or "")
        add_count(result_counts, result)
        touched = result in ("triggered", "near_miss")
        if touched and action == "buy_or_replenish":
            buy_touch = True
        if touched and action in ("profit_take_or_t", "risk_control"):
            sell_touch = True
        compact.append({
            "scenario_key": row.get("scenario_key") or "",
            "scenario_label": row.get("scenario_label") or "",
            "action_type": action,
            "trigger_price": row.get("trigger_price"),
            "trigger_result": result,
            "trigger_distance_pct": row.get("trigger_distance_pct"),
        })
    return {
        "result_counts": result_counts,
        "buy_triggered_or_near": buy_touch,
        "sell_triggered_or_near": sell_touch,
        "rows": compact[:8],
    }


def summarize_activity_rows(rows):
    # type: (List[Any]) -> Dict[str, Any]
    evidence_counts = {}
    result_counts = {}
    direct_available = False
    for item in rows:
        row = dict_or_empty(item)
        evidence_level = str(row.get("activity_evidence_level") or "")
        activity_result = str(row.get("activity_result") or "")
        add_count(evidence_counts, evidence_level)
        add_count(result_counts, activity_result)
        if evidence_level in ("current_day", "date_matched_archive"):
            direct_available = True
    return {
        "evidence_level_counts": evidence_counts,
        "result_counts": result_counts,
        "direct_activity_available": direct_available,
        "direct_activity_is_enhancement_only": True,
    }


def compact_inferred_activity_for_ai(report, row_limit=80):
    # type: (Any, int) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    rows = list_or_empty(data.get("rows"))
    compact_rows = []
    for row in rows[: int(row_limit or 80)]:
        if not isinstance(row, dict):
            continue
        basis = dict_or_empty(row.get("basis"))
        compact_rows.append({
            "record_type": row.get("record_type") or "",
            "code": row.get("code") or "",
            "inference_label": row.get("inference_label") or "",
            "message": row.get("message") or "",
            "inferred_action_type": row.get("inferred_action_type") or "",
            "confidence": row.get("confidence") or "",
            "explicit_not_actual_trade": bool(row.get("explicit_not_actual_trade")),
            "actual_trade_record": bool(row.get("actual_trade_record")),
            "position_delta": basis.get("position_delta"),
            "postmarket_snapshot_quality": basis.get("postmarket_snapshot_quality") or "",
        })
    return {
        "version": data.get("version") or "",
        "inference_kind": data.get("inference_kind") or "",
        "record_type": data.get("record_type") or "",
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "rows": compact_rows,
        "loop_design": data.get("loop_design") if isinstance(data.get("loop_design"), dict) else {},
        "policy": data.get("policy") if isinstance(data.get("policy"), dict) else {},
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def inferred_activity_ok(report):
    # type: (Any) -> bool
    data = report if isinstance(report, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    return bool(
        data.get("version") == INFERRED_ACTIVITY_VERSION
        and data.get("inference_kind") == "base_loop_inference"
        and data.get("record_type") == "inference_package"
        and int_number(summary.get("row_count")) == len(rows)
        and len(rows) > 0
        and summary.get("direct_activity_required_for_base_loop") is False
        and int_number(summary.get("actual_trade_record_count")) == 0
        and policy.get("must_label_every_row_as_inference") is True
        and policy.get("inference_is_not_actual_trade_record") is True
        and policy.get("direct_activity_not_required_for_base_loop") is True
        and policy.get("direct_activity_only_enhances_calibration") is True
        and safety.get("read_only_interpretation") is True
        and safety.get("does_not_query_qmt") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
        and all(row_is_explicit_inference(row) for row in rows)
    )


def row_is_explicit_inference(row):
    # type: (Any) -> bool
    data = row if isinstance(row, dict) else {}
    label = str(data.get("inference_label") or "")
    message = str(data.get("message") or "")
    return bool(
        data.get("record_type") == "inference"
        and data.get("explicit_not_actual_trade") is True
        and data.get("actual_trade_record") is False
        and "推断" in label
        and "不是" in message
    )


def compact_scenarios(rows):
    # type: (List[Any]) -> List[Dict[str, Any]]
    result = []
    for item in rows[:8]:
        row = dict_or_empty(item)
        result.append({
            "scenario_key": row.get("scenario_key") or "",
            "scenario_label": row.get("scenario_label") or "",
            "action_type": normalize_action_type(row.get("action_type")),
            "point_level": dict_or_empty(row.get("point_basis_ref")).get("basis_level"),
            "point_shares": dict_or_empty(row.get("point_basis_ref")).get("basis_shares") or 0,
        })
    return result


def index_plan_items(items):
    # type: (List[Any]) -> Dict[str, Dict[str, Any]]
    result = {}
    for item in items:
        row = dict_or_empty(item)
        code = normalize_code(row.get("code"))
        if code and code not in result:
            result[code] = row
    return result


def index_positions(positions):
    # type: (List[Any]) -> Dict[str, Dict[str, Any]]
    result = {}
    for item in positions:
        row = dict_or_empty(item)
        code = normalize_code(row.get("code"))
        if code:
            result[code] = row
    return result


def group_by_code(rows):
    # type: (List[Any]) -> Dict[str, List[Any]]
    result = {}
    for item in rows:
        row = dict_or_empty(item)
        code = normalize_code(row.get("code"))
        if not code:
            continue
        result.setdefault(code, []).append(row)
    return result


def unique_codes(rows):
    # type: (List[Any]) -> List[str]
    values = []
    for item in rows:
        code = normalize_code(dict_or_empty(item).get("code"))
        if code and code not in values:
            values.append(code)
    return values


def first_target_name(rows):
    # type: (List[Any]) -> str
    for item in rows:
        name = dict_or_empty(item).get("name")
        if name:
            return str(name)
    return ""


def normalize_action_type(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if text in ("buy", "buy_or_replenish", "replenish", "position_buy", "candidate_buy"):
        return "buy_or_replenish"
    if text in ("sell", "profit_take", "profit_take_or_t", "position_profit_take_or_t"):
        return "profit_take_or_t"
    if text in ("risk", "risk_control", "stop_loss", "position_risk_control"):
        return "risk_control"
    if text in ("wait", "wait_and_review", "no_action_wait"):
        return "wait"
    return text


def confidence_from_score(score):
    # type: (float) -> str
    if score >= 0.7:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def delta_or_none(current, previous):
    # type: (Any, Any) -> Any
    if current is None or previous is None:
        return None
    return current - previous


def first_present(values):
    # type: (List[Any]) -> Any
    for value in values:
        if value not in (None, ""):
            return value
    return None


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def number_or_none(value):
    # type: (Any) -> Any
    if value in (None, ""):
        return None
    try:
        return float(value)
    except Exception:
        return None


def int_number(value):
    # type: (Any) -> int
    numeric = number_or_none(value)
    if numeric is None:
        return 0
    return int(numeric)


def int_or_float(value):
    # type: (Any) -> Any
    if value is None:
        return None
    try:
        if abs(float(value) - int(float(value))) < 0.000001:
            return int(float(value))
        return round(float(value), 4)
    except Exception:
        return value


def add_count(counts, key):
    # type: (Dict[str, int], Any) -> None
    text = str(key or "unknown")
    counts[text] = int(counts.get(text) or 0) + 1
