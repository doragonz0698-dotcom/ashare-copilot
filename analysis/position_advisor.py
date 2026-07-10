import math
import time
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from analysis.signals import as_positive_float, is_valid_price


DEFAULT_PROFILE = {
    "capital": 100000.0,
    "risk_per_trade_pct": 1.0,
    "max_single_position_pct": 20.0,
    "default_stop_loss_pct": 5.0,
    "round_lot": 100,
    "restricted_boards": ["创业板"],
}


def load_risk_profile(path):
    # type: (Any) -> Dict[str, Any]
    profile = dict(DEFAULT_PROFILE)
    profile_path = Path(path)
    if profile_path.exists():
        with profile_path.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
        if isinstance(data, dict):
            profile.update(data)
    return normalize_profile(profile)


def normalize_profile(profile):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    capital = _positive_float(profile.get("capital"), DEFAULT_PROFILE["capital"])
    risk_pct = _positive_float(profile.get("risk_per_trade_pct"), DEFAULT_PROFILE["risk_per_trade_pct"])
    max_pct = _positive_float(profile.get("max_single_position_pct"), DEFAULT_PROFILE["max_single_position_pct"])
    default_stop_pct = _positive_float(profile.get("default_stop_loss_pct"), DEFAULT_PROFILE["default_stop_loss_pct"])
    round_lot = int(_positive_float(profile.get("round_lot"), DEFAULT_PROFILE["round_lot"]))
    if round_lot <= 0:
        round_lot = 100

    return {
        "capital": capital,
        "risk_per_trade_pct": risk_pct,
        "max_single_position_pct": max_pct,
        "default_stop_loss_pct": default_stop_pct,
        "round_lot": round_lot,
        "restricted_boards": _normalize_string_list(profile.get("restricted_boards"), DEFAULT_PROFILE["restricted_boards"]),
        "notes": str(profile.get("notes") or ""),
    }


class PositionAdvisor(object):
    """Local risk-budget position helper. It never places or prepares orders."""

    def __init__(self, profile, print_interval_seconds=30):
        # type: (Dict[str, Any], int) -> None
        self.profile = profile
        self.print_interval_seconds = max(1, int(print_interval_seconds))
        self._last_print_at = {}  # type: Dict[str, float]

    def maybe_format(self, stock, price):
        # type: (Dict[str, Any], Any) -> Optional[str]
        if not is_valid_price(price):
            return None

        code = str(stock.get("code", "")).strip().upper()
        now = time.time()
        last_print = self._last_print_at.get(code, 0.0)
        if now - last_print < self.print_interval_seconds:
            return None

        self._last_print_at[code] = now
        advice = build_position_advice(stock, float(price), self.profile)
        return format_advice_line(advice)


def build_position_advice(stock, price, profile, available_cash=None):
    # type: (Dict[str, Any], float, Dict[str, Any], Optional[float]) -> Dict[str, Any]
    code = str(stock.get("code", "")).strip().upper()
    name = str(stock.get("name") or code)
    capital = float(profile["capital"])
    risk_budget = capital * float(profile["risk_per_trade_pct"]) / 100.0
    max_position_value = capital * float(profile["max_single_position_pct"]) / 100.0
    round_lot = int(profile["round_lot"])
    capital_source = str(profile.get("capital_source") or "risk_profile")

    cost_price = as_positive_float(stock.get("cost_price"))
    configured_stop = as_positive_float(stock.get("stop_loss"))
    target_price = as_positive_float(stock.get("target_price"))
    current_shares = int(_positive_float(stock.get("position"), 0.0))

    stop_price = configured_stop
    stop_source = "watchlist"
    if not stop_price:
        stop_price = price * (1.0 - float(profile["default_stop_loss_pct"]) / 100.0)
        stop_source = "default"

    price_zone = classify_price_zone(price, cost_price, stop_price, target_price)
    per_share_risk = price - stop_price if stop_price else 0.0

    shares_by_risk = 0
    risk_note = ""
    if per_share_risk > 0:
        shares_by_risk = round_down_to_lot(risk_budget / per_share_risk, round_lot)
    else:
        risk_note = "价格已到/低于止损线，不给新增风险仓位。"

    shares_by_cap = round_down_to_lot(max_position_value / price, round_lot)
    total_share_cap = min_positive(shares_by_risk, shares_by_cap)
    current_value = current_shares * price
    additional_shares = max(0, total_share_cap - current_shares)
    available_cash_value = _non_negative_float(available_cash)
    shares_by_cash = None
    cash_limited = False
    cash_note = ""
    if available_cash_value is not None:
        shares_by_cash = round_down_to_lot(available_cash_value / price, round_lot)
        if additional_shares > shares_by_cash:
            additional_shares = shares_by_cash
            cash_limited = True
        if shares_by_cash <= 0:
            cash_note = "可用资金不足一手，暂不提示新增观察空间。"
        elif cash_limited:
            cash_note = "新增观察空间已按可用资金限制为 {} 股。".format(shares_by_cash)

    reward_to_risk = None
    if target_price and target_price > price and per_share_risk > 0:
        reward_to_risk = (target_price - price) / per_share_risk

    return {
        "code": code,
        "name": name,
        "price": price,
        "price_zone": price_zone,
        "cost_price": cost_price,
        "stop_price": stop_price,
        "stop_source": stop_source,
        "target_price": target_price,
        "capital": capital,
        "capital_source": capital_source,
        "risk_budget": risk_budget,
        "max_position_value": max_position_value,
        "shares_by_risk": shares_by_risk,
        "shares_by_cap": shares_by_cap,
        "shares_by_cash": shares_by_cash,
        "available_cash": available_cash_value,
        "cash_limited": cash_limited,
        "cash_note": cash_note,
        "total_share_cap": total_share_cap,
        "current_shares": current_shares,
        "current_value": current_value,
        "additional_shares": additional_shares,
        "position_pct": current_value / capital * 100.0 if capital > 0 else 0.0,
        "cap_pct": total_share_cap * price / capital * 100.0 if capital > 0 else 0.0,
        "reward_to_risk": reward_to_risk,
        "risk_note": risk_note,
    }


def classify_price_zone(price, cost_price, stop_price, target_price):
    # type: (float, Optional[float], Optional[float], Optional[float]) -> str
    if stop_price and price <= stop_price:
        return "防守区"
    if target_price and price >= target_price * 0.99:
        return "目标附近"
    if cost_price and price < cost_price:
        return "成本下方"
    if cost_price and target_price and target_price > cost_price:
        progress = (price - cost_price) / (target_price - cost_price)
        if progress < 0.33:
            return "低位观察"
        if progress < 0.66:
            return "中段观察"
        return "高位观察"
    return "普通观察"


def format_advice_line(advice):
    # type: (Dict[str, Any]) -> str
    rr = advice.get("reward_to_risk")
    rr_text = ""
    if rr is not None and math.isfinite(float(rr)):
        rr_text = "，盈亏比约 {:.2f}".format(float(rr))

    stop_source = "手填" if advice["stop_source"] == "watchlist" else "默认"
    note = ""
    if advice.get("risk_note"):
        note = "；{}".format(advice["risk_note"])
    if advice.get("cash_note"):
        note = "{}；{}".format(note, advice["cash_note"]) if note else "；{}".format(advice["cash_note"])

    return (
        "[magenta]风险测算[/magenta] {code} {name} 位置: {zone}，"
        "价 {price:.3f}，风险线 {stop:.3f}({stop_source})，"
        "总仓位上限 {cap_shares}股/{cap_pct:.1f}%，当前 {current_shares}股/{pos_pct:.1f}%，"
        "理论余量 {add_shares}股（非推荐股数）{rr_text}{note}"
    ).format(
        code=advice["code"],
        name=advice["name"],
        zone=advice["price_zone"],
        price=advice["price"],
        stop=advice["stop_price"],
        stop_source=stop_source,
        cap_shares=advice["total_share_cap"],
        cap_pct=advice["cap_pct"],
        current_shares=advice["current_shares"],
        pos_pct=advice["position_pct"],
        add_shares=advice["additional_shares"],
        rr_text=rr_text,
        note=note,
    )


def round_down_to_lot(shares, lot):
    # type: (float, int) -> int
    if shares <= 0 or lot <= 0:
        return 0
    return int(math.floor(shares / lot) * lot)


def min_positive(left, right):
    # type: (int, int) -> int
    values = [value for value in (int(left), int(right)) if value > 0]
    if not values:
        return 0
    return min(values)


def _positive_float(value, default):
    # type: (Any, float) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    if number > 0 and math.isfinite(number):
        return number
    return float(default)


def _non_negative_float(value):
    # type: (Any) -> Optional[float]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number >= 0 and math.isfinite(number):
        return number
    return None


def _normalize_string_list(value, default):
    # type: (Any, Any) -> list
    if isinstance(value, (list, tuple, set)):
        source = value
    elif value is None:
        source = default
    else:
        source = [value]
    result = []
    for item in source:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result
