import sqlite3
from pathlib import Path
from typing import Any, Dict, List


INTRADAY_TRIGGER_EVIDENCE_VERSION = "2026-07-05-intraday-trigger-evidence-v1"


def build_intraday_trigger_evidence(scenario_targets=None, event_db_path=None, trading_date=""):
    # type: (Any, Any, str) -> Dict[str, Any]
    targets = scenario_targets if isinstance(scenario_targets, list) else []
    codes = unique_codes(targets)
    db_path = Path(event_db_path) if event_db_path else Path("")
    bars = fetch_exact_daily_bars(db_path, codes, trading_date)
    events = fetch_event_counts(db_path, codes, trading_date)
    latest_available = fetch_latest_daily_bar_date(db_path, trading_date)
    rows = []
    for target in targets:
        if isinstance(target, dict):
            code = normalize_code(target.get("code"))
            rows.append(build_trigger_row(target, bars.get(code), events.get(code) or {}))
    return {
        "version": INTRADAY_TRIGGER_EVIDENCE_VERSION,
        "trading_date": trading_date or "",
        "generated_from": {
            "event_db_path": str(db_path) if db_path else "",
            "event_db_exists": bool(db_path and db_path.exists()),
            "daily_bar_table": "daily_bars",
            "events_table": "events",
            "latest_available_trade_date": latest_available,
        },
        "summary": summarize_rows(rows, bars, latest_available),
        "rows": rows,
        "policy": {
            "price_trigger_is_not_trade_activity": True,
            "market_data_missing_is_not_not_triggered": True,
            "exact_target_date_bar_required_for_trigger_claim": True,
            "event_alerts_are_context_not_activity_evidence": True,
            "separate_price_trigger_from_order_or_trade_execution": True,
        },
        "safety_boundary": {
            "read_only_local_sqlite": True,
            "does_not_query_qmt": True,
            "does_not_query_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "manual_review_only": True,
        },
    }


def build_trigger_row(target, bar, event_info):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    point_ref = target.get("point_basis_ref") if isinstance(target.get("point_basis_ref"), dict) else {}
    action_type = normalize_action_type(target.get("action_type"))
    trigger_price = number_or_none(point_ref.get("basis_level"))
    result = classify_trigger(action_type, trigger_price, bar)
    return {
        "code": normalize_code(target.get("code")),
        "name": target.get("name") or normalize_code(target.get("code")),
        "scenario_key": target.get("scenario_key") or "",
        "scenario_label": target.get("scenario_label") or "",
        "action_type": action_type,
        "trigger_side": trigger_side_for_action(action_type),
        "trigger_price": trigger_price,
        "trigger_result": result.get("result"),
        "trigger_result_label": result.get("label"),
        "trigger_distance_pct": result.get("distance_pct"),
        "trigger_review_policy": result.get("policy"),
        "market_data_status": "exact_target_date_bar" if bar else "missing_target_date_bar",
        "bar": compact_bar(bar),
        "event_count": int_number(event_info.get("event_count")),
        "event_type_counts": event_info.get("event_type_counts") if isinstance(event_info.get("event_type_counts"), dict) else {},
        "event_price_min": event_info.get("event_price_min"),
        "event_price_max": event_info.get("event_price_max"),
        "review_question": (
            "Did the target-date price action trigger or approach this premarket level, "
            "and if so did read-only activity evidence prove any matching manual action?"
        ),
    }


def classify_trigger(action_type, trigger_price, bar):
    # type: (str, Any, Dict[str, Any]) -> Dict[str, Any]
    if action_type == "wait":
        if not bar:
            return trigger_result("monitor_only_market_data_missing", "Monitor only; market data missing", None, "Wait scenario has no price-trigger claim.")
        return trigger_result("monitor_only_market_data_available", "Monitor only", None, "Wait scenario uses the bar as context, not as a trade trigger.")
    if not trigger_price or trigger_price <= 0:
        return trigger_result("no_price_level", "No price level", None, "No trigger claim can be made without a positive point level.")
    if not bar:
        return trigger_result("market_data_missing", "Market data missing", None, "Missing target-date bar is not the same as not triggered.")
    high = number_or_none(bar.get("high"))
    low = number_or_none(bar.get("low"))
    if high is None or low is None or high <= 0 or low <= 0:
        return trigger_result("market_data_invalid", "Market data invalid", None, "Invalid high/low prevents trigger classification.")
    if action_type in ("buy_or_replenish", "risk_control"):
        distance = (low - trigger_price) / trigger_price * 100.0
        if low <= trigger_price:
            return trigger_result("triggered", "Triggered by intraday low", round(distance, 4), "Price trigger only; activity evidence is still required for execution claims.")
        if low <= trigger_price * 1.01:
            return trigger_result("near_miss", "Near trigger by intraday low", round(distance, 4), "Near trigger should be reviewed, but it is not an execution claim.")
        return trigger_result("not_triggered", "Not triggered by intraday low", round(distance, 4), "No price trigger was observed from the exact target-date bar.")
    if action_type == "profit_take_or_t":
        distance = (trigger_price - high) / trigger_price * 100.0
        if high >= trigger_price:
            return trigger_result("triggered", "Triggered by intraday high", round(distance, 4), "Price trigger only; activity evidence is still required for execution claims.")
        if high >= trigger_price * 0.99:
            return trigger_result("near_miss", "Near trigger by intraday high", round(distance, 4), "Near trigger should be reviewed, but it is not an execution claim.")
        return trigger_result("not_triggered", "Not triggered by intraday high", round(distance, 4), "No price trigger was observed from the exact target-date bar.")
    return trigger_result("unsupported_action_type", "Unsupported action type", None, "Unsupported action type requires manual review.")


def trigger_result(result, label, distance_pct, policy):
    # type: (str, str, Any, str) -> Dict[str, Any]
    return {"result": result, "label": label, "distance_pct": distance_pct, "policy": policy}


def summarize_rows(rows, bars, latest_available):
    # type: (List[Dict[str, Any]], Dict[str, Any], str) -> Dict[str, Any]
    result_counts = {}
    action_counts = {}
    counts = {
        "triggered_count": 0,
        "near_miss_count": 0,
        "not_triggered_count": 0,
        "market_data_missing_target_count": 0,
        "monitor_only_count": 0,
        "no_price_level_count": 0,
        "event_covered_target_count": 0,
    }
    for row in rows:
        result = row.get("trigger_result") or ""
        add_count(result_counts, result)
        add_count(action_counts, row.get("action_type") or "")
        if result in counts:
            counts[result + "_count"] = counts.get(result + "_count", 0) + 1
        if result == "triggered":
            counts["triggered_count"] += 1
        elif result == "near_miss":
            counts["near_miss_count"] += 1
        elif result == "not_triggered":
            counts["not_triggered_count"] += 1
        elif result in ("market_data_missing", "monitor_only_market_data_missing"):
            counts["market_data_missing_target_count"] += 1
        elif result == "monitor_only_market_data_available":
            counts["monitor_only_count"] += 1
        elif result == "no_price_level":
            counts["no_price_level_count"] += 1
        if int_number(row.get("event_count")) > 0:
            counts["event_covered_target_count"] += 1
    return {
        "scenario_target_count": len(rows),
        "code_count": len(unique_codes(rows)),
        "exact_market_data_code_count": len(bars),
        "latest_available_trade_date": latest_available,
        "result_counts": result_counts,
        "action_type_counts": action_counts,
        "triggered_count": counts["triggered_count"],
        "near_miss_count": counts["near_miss_count"],
        "not_triggered_count": counts["not_triggered_count"],
        "market_data_missing_target_count": counts["market_data_missing_target_count"],
        "monitor_only_count": counts["monitor_only_count"],
        "no_price_level_count": counts["no_price_level_count"],
        "event_covered_target_count": counts["event_covered_target_count"],
    }


def compact_intraday_trigger_evidence_for_ai(report, row_limit=80):
    # type: (Any, int) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    compact_rows = []
    for row in rows[: int(row_limit or 80)]:
        if not isinstance(row, dict):
            continue
        compact_rows.append({
            "code": row.get("code") or "",
            "scenario_key": row.get("scenario_key") or "",
            "action_type": row.get("action_type") or "",
            "trigger_price": row.get("trigger_price"),
            "trigger_result": row.get("trigger_result") or "",
            "trigger_distance_pct": row.get("trigger_distance_pct"),
            "market_data_status": row.get("market_data_status") or "",
            "event_count": int_number(row.get("event_count")),
        })
    return {
        "version": data.get("version") or "",
        "trading_date": data.get("trading_date") or "",
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "rows": compact_rows,
        "policy": data.get("policy") if isinstance(data.get("policy"), dict) else {},
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def intraday_trigger_evidence_ok(report):
    # type: (Any) -> bool
    data = report if isinstance(report, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    return bool(
        data.get("version") == INTRADAY_TRIGGER_EVIDENCE_VERSION
        and len(rows) > 0
        and int_number(summary.get("scenario_target_count")) == len(rows)
        and policy.get("price_trigger_is_not_trade_activity") is True
        and policy.get("market_data_missing_is_not_not_triggered") is True
        and policy.get("exact_target_date_bar_required_for_trigger_claim") is True
        and policy.get("separate_price_trigger_from_order_or_trade_execution") is True
        and safety.get("read_only_local_sqlite") is True
        and safety.get("does_not_query_qmt") is True
        and safety.get("does_not_query_accounts") is True
        and safety.get("does_not_read_orders") is True
        and safety.get("does_not_read_trades") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
        and all(bool(row.get("trigger_result")) for row in rows if isinstance(row, dict))
    )


def fetch_exact_daily_bars(db_path, codes, trading_date):
    # type: (Path, List[str], str) -> Dict[str, Dict[str, Any]]
    if not db_path or not db_path.exists() or not codes or not trading_date:
        return {}
    trade_date = compact_trade_date(trading_date)
    if not trade_date:
        return {}
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        if not table_exists(conn, "daily_bars"):
            conn.close()
            return {}
        placeholders = ",".join(["?"] * len(codes))
        sql = (
            "SELECT code, trade_date, open, high, low, close, volume, amount, source "
            "FROM daily_bars WHERE trade_date = ? AND code IN ({})"
        ).format(placeholders)
        rows = conn.execute(sql, [trade_date] + codes).fetchall()
        conn.close()
    except Exception:
        return {}
    result = {}
    for row in rows:
        data = dict(row)
        result[normalize_code(data.get("code"))] = data
    return result


def fetch_latest_daily_bar_date(db_path, trading_date):
    # type: (Path, str) -> str
    if not db_path or not db_path.exists():
        return ""
    target = compact_trade_date(trading_date)
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        if not table_exists(conn, "daily_bars"):
            conn.close()
            return ""
        if target:
            row = conn.execute("SELECT MAX(trade_date) AS trade_date FROM daily_bars WHERE trade_date <= ?", (target,)).fetchone()
        else:
            row = conn.execute("SELECT MAX(trade_date) AS trade_date FROM daily_bars").fetchone()
        conn.close()
        return expand_trade_date(row["trade_date"] if row else "")
    except Exception:
        return ""


def fetch_event_counts(db_path, codes, trading_date):
    # type: (Path, List[str], str) -> Dict[str, Dict[str, Any]]
    if not db_path or not db_path.exists() or not codes or not trading_date:
        return {}
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        if not table_exists(conn, "events"):
            conn.close()
            return {}
        placeholders = ",".join(["?"] * len(codes))
        sql = (
            "SELECT code, event_type, COUNT(*) AS count, MIN(price) AS price_min, MAX(price) AS price_max "
            "FROM events WHERE timestamp LIKE ? AND code IN ({}) GROUP BY code, event_type"
        ).format(placeholders)
        rows = conn.execute(sql, [trading_date + "%"] + codes).fetchall()
        conn.close()
    except Exception:
        return {}
    result = {}
    for row in rows:
        code = normalize_code(row["code"])
        info = result.setdefault(code, {"event_count": 0, "event_type_counts": {}, "event_price_min": None, "event_price_max": None})
        count = int_number(row["count"])
        info["event_count"] += count
        info["event_type_counts"][str(row["event_type"] or "")] = count
        price_min = number_or_none(row["price_min"])
        price_max = number_or_none(row["price_max"])
        if price_min is not None:
            info["event_price_min"] = price_min if info["event_price_min"] is None else min(info["event_price_min"], price_min)
        if price_max is not None:
            info["event_price_max"] = price_max if info["event_price_max"] is None else max(info["event_price_max"], price_max)
    return result


def table_exists(conn, table_name):
    # type: (sqlite3.Connection, str) -> bool
    row = conn.execute("SELECT COUNT(*) AS count FROM sqlite_master WHERE type='table' AND name=?", (table_name,)).fetchone()
    return bool(row and int_number(row["count"]) > 0)


def compact_bar(bar):
    # type: (Any) -> Dict[str, Any]
    data = bar if isinstance(bar, dict) else {}
    if not data:
        return {}
    return {
        "trade_date": expand_trade_date(data.get("trade_date")),
        "open": number_or_none(data.get("open")),
        "high": number_or_none(data.get("high")),
        "low": number_or_none(data.get("low")),
        "close": number_or_none(data.get("close")),
        "volume": number_or_none(data.get("volume")),
        "amount": number_or_none(data.get("amount")),
        "source": data.get("source") or "",
    }


def normalize_action_type(value):
    # type: (Any) -> str
    text = str(value or "").strip().lower()
    if text in ("buy", "replenish", "add", "buy_or_replenish"):
        return "buy_or_replenish"
    if text in ("profit_take", "profit_take_or_t", "t", "sell_high", "sell"):
        return "profit_take_or_t"
    if text in ("risk", "risk_control", "stop_loss", "reduce_risk"):
        return "risk_control"
    if text in ("wait", "observe", "hold"):
        return "wait"
    return text or "unknown"


def trigger_side_for_action(action_type):
    # type: (str) -> str
    if action_type == "profit_take_or_t":
        return "high_above_profit_level"
    if action_type == "buy_or_replenish":
        return "low_below_buy_level"
    if action_type == "risk_control":
        return "low_below_risk_level"
    if action_type == "wait":
        return "monitor_only"
    return "manual_review"


def unique_codes(items):
    # type: (Any) -> List[str]
    result = []
    seen = set()
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            code = normalize_code(item.get("code"))
            if code and code not in seen:
                seen.add(code)
                result.append(code)
    return result


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def number_or_none(value):
    # type: (Any) -> Any
    try:
        number = float(value)
        if number != number:
            return None
        return number
    except Exception:
        return None


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def add_count(target, key):
    # type: (Dict[str, int], Any) -> None
    text = str(key or "unknown")
    target[text] = int(target.get(text) or 0) + 1


def compact_trade_date(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def expand_trade_date(value):
    # type: (Any) -> str
    digits = compact_trade_date(value)
    if len(digits) == 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return str(value or "")
