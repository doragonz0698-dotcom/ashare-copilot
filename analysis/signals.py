import math
from datetime import datetime
from typing import Any, Dict, List, Optional


NEAR_TARGET_PCT = 1.0
NEAR_PLAN_PCT = 1.0
FAST_MOVE_PCT = 2.0
VOLATILITY_PCT = 3.0


def build_signal_events(stock, price, now, one_minute_change_pct, short_volatility_pct):
    # type: (Dict[str, Any], float, datetime, Optional[float], Optional[float]) -> List[Dict[str, Any]]
    """Evaluate local rules and return candidate events without cooldown filtering."""
    if not is_valid_price(price):
        return []

    code = str(stock.get("code", "")).strip().upper()
    name = str(stock.get("name") or code)
    events = []  # type: List[Dict[str, Any]]

    cost_price = as_positive_float(stock.get("cost_price"))
    stop_loss = as_positive_float(stock.get("stop_loss"))
    target_price = as_positive_float(stock.get("target_price"))
    planned_buy_price = as_positive_float(stock.get("planned_buy_price"))
    planned_sell_price = as_positive_float(stock.get("planned_sell_price"))

    if cost_price and price <= cost_price:
        events.append(
            {
                "event_type": "below_cost",
                "message": "{} 跌破成本价 {:.3f}，当前 {:.3f}".format(name, cost_price, price),
            }
        )

    if stop_loss and price <= stop_loss:
        events.append(
            {
                "event_type": "stop_loss",
                "message": "{} 跌破止损价 {:.3f}，当前 {:.3f}".format(name, stop_loss, price),
            }
        )

    if target_price:
        distance_pct = (target_price - price) / target_price * 100
        if distance_pct <= NEAR_TARGET_PCT:
            events.append(
                {
                    "event_type": "near_target",
                    "message": "{} 接近目标价 {:.3f}，当前 {:.3f}，距离 {:.2f}%".format(
                        name,
                        target_price,
                        price,
                        distance_pct,
                    ),
                }
            )

    if planned_buy_price:
        buy_distance_pct = (price - planned_buy_price) / planned_buy_price * 100
        if buy_distance_pct <= NEAR_PLAN_PCT:
            if price <= planned_buy_price:
                message = "{} 到达计划买入观察价 {:.3f}，当前 {:.3f}".format(
                    name,
                    planned_buy_price,
                    price,
                )
            else:
                message = "{} 接近计划买入观察价 {:.3f}，当前 {:.3f}，距离 {:.2f}%".format(
                    name,
                    planned_buy_price,
                    price,
                    buy_distance_pct,
                )
            events.append({"event_type": "planned_buy", "message": message})

    if planned_sell_price:
        sell_distance_pct = (planned_sell_price - price) / planned_sell_price * 100
        if sell_distance_pct <= NEAR_PLAN_PCT:
            if price >= planned_sell_price:
                message = "{} 到达止盈观察价 {:.3f}，当前 {:.3f}".format(
                    name,
                    planned_sell_price,
                    price,
                )
            else:
                message = "{} 接近止盈观察价 {:.3f}，当前 {:.3f}，距离 {:.2f}%".format(
                    name,
                    planned_sell_price,
                    price,
                    sell_distance_pct,
                )
            events.append({"event_type": "planned_sell", "message": message})

    if one_minute_change_pct is not None:
        if one_minute_change_pct >= FAST_MOVE_PCT:
            events.append(
                {
                    "event_type": "rapid_rise",
                    "message": "{} 1 分钟内快速上涨 {:.2f}%，当前 {:.3f}".format(
                        name,
                        one_minute_change_pct,
                        price,
                    ),
                }
            )
        elif one_minute_change_pct <= -FAST_MOVE_PCT:
            events.append(
                {
                    "event_type": "rapid_fall",
                    "message": "{} 1 分钟内快速下跌 {:.2f}%，当前 {:.3f}".format(
                        name,
                        one_minute_change_pct,
                        price,
                    ),
                }
            )

    if short_volatility_pct is not None and short_volatility_pct >= VOLATILITY_PCT:
        events.append(
            {
                "event_type": "high_volatility",
                "message": "{} 短时间波动过大，区间振幅 {:.2f}%，当前 {:.3f}".format(
                    name,
                    short_volatility_pct,
                    price,
                ),
            }
        )

    return events


def is_valid_price(value):
    # type: (Any) -> bool
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number > 0 and math.isfinite(number)


def as_positive_float(value):
    # type: (Any) -> Optional[float]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 0 and math.isfinite(number):
        return number
    return None
