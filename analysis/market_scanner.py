import math
from typing import Any, Dict, List, Optional


def score_stock(code, name, bars):
    # type: (str, str, List[Dict[str, Any]]) -> Optional[Dict[str, Any]]
    """Return a deterministic candidate score from local daily bars."""
    clean = [row for row in bars if positive(row.get("close"))]
    if len(clean) < 30:
        return None

    closes = [float(row["close"]) for row in clean]
    amounts = [safe_float(row.get("amount")) for row in clean]
    last_close = closes[-1]
    pct_5d = pct_change(closes, 5)
    pct_20d = pct_change(closes, 20)
    pct_60d = pct_change(closes, 60)
    ma20 = average(closes[-20:])
    ma60 = average(closes[-60:]) if len(closes) >= 60 else None
    volatility_20d = range_pct(closes[-20:])
    amount20 = average(amounts[-20:])

    score = 0.0
    reasons = []  # type: List[str]

    if ma20 and last_close > ma20:
        score += 18
        reasons.append("收盘价站上20日均线")
    if ma60 and ma20 and ma20 > ma60:
        score += 18
        reasons.append("20日均线高于60日均线")
    if pct_20d is not None and 3 <= pct_20d <= 35:
        score += 20
        reasons.append("20日涨幅处于强势但未极端区间")
    if pct_5d is not None and -6 <= pct_5d <= 12:
        score += 12
        reasons.append("5日走势未明显过热")
    if amount20 and amount20 >= 100000000:
        score += 12
        reasons.append("近20日成交额具备流动性")
    if volatility_20d is not None:
        if volatility_20d <= 35:
            score += 10
            reasons.append("近20日波动可控")
        elif volatility_20d >= 70:
            score -= 12
            reasons.append("近20日波动偏大，风险较高")
    if pct_60d is not None and pct_60d < -25:
        score -= 10
        reasons.append("60日趋势偏弱")

    score += quality_adjustment(
        pct_5d=pct_5d,
        pct_20d=pct_20d,
        volatility_20d=volatility_20d,
        amount20=amount20,
    )
    score = max(0.0, min(100.0, score))
    if score < 35:
        return None

    return {
        "code": code,
        "name": name or code,
        "score": round(score, 2),
        "close": round(last_close, 4),
        "pct_5d": rounded(pct_5d),
        "pct_20d": rounded(pct_20d),
        "pct_60d": rounded(pct_60d),
        "volatility_20d": rounded(volatility_20d),
        "reasons": reasons,
    }


def quality_adjustment(pct_5d, pct_20d, volatility_20d, amount20):
    # type: (Optional[float], Optional[float], Optional[float], Optional[float]) -> float
    """Small tie-breaker for candidates that pass the same base rules."""
    adjustment = 0.0

    if pct_20d is not None:
        if 8 <= pct_20d <= 25:
            adjustment += 4.0
        elif 3 <= pct_20d < 8:
            adjustment += 2.0
        elif 25 < pct_20d <= 35:
            adjustment += 1.0
        elif pct_20d > 45:
            adjustment -= 4.0

    if pct_5d is not None:
        if 0 <= pct_5d <= 8:
            adjustment += 2.5
        elif -3 <= pct_5d < 0:
            adjustment += 1.5
        elif 8 < pct_5d <= 12:
            adjustment -= 1.0
        elif pct_5d > 16:
            adjustment -= 3.0

    if volatility_20d is not None:
        if volatility_20d <= 18:
            adjustment += 2.0
        elif volatility_20d <= 25:
            adjustment += 1.0
        elif volatility_20d > 45:
            adjustment -= 3.0

    if amount20 is not None:
        if amount20 >= 1000000000:
            adjustment += 1.5
        elif amount20 >= 300000000:
            adjustment += 0.8

    return adjustment


def pct_change(values, periods):
    # type: (List[float], int) -> Optional[float]
    if len(values) <= periods:
        return None
    base = values[-periods - 1]
    if base <= 0:
        return None
    return (values[-1] - base) / base * 100


def range_pct(values):
    # type: (List[float]) -> Optional[float]
    if not values:
        return None
    low = min(values)
    high = max(values)
    if low <= 0:
        return None
    return (high - low) / low * 100


def average(values):
    # type: (List[float]) -> Optional[float]
    clean = [float(value) for value in values if positive(value) or value == 0]
    if not clean:
        return None
    return sum(clean) / len(clean)


def positive(value):
    # type: (Any) -> bool
    number = safe_float(value)
    return number is not None and number > 0


def safe_float(value):
    # type: (Any) -> Optional[float]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def rounded(value):
    # type: (Optional[float]) -> Optional[float]
    if value is None:
        return None
    return round(float(value), 3)
