from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional, Tuple

from analysis.signals import build_signal_events, is_valid_price
from time_utils import china_iso_from_datetime, china_now


class EventEngine:
    """Keeps short price history and applies per-stock event cooldowns."""

    def __init__(self, window_seconds=60, cooldown_seconds=60):
        # type: (int, int) -> None
        self.window = timedelta(seconds=window_seconds)
        self.cooldown = timedelta(seconds=cooldown_seconds)
        self.price_history = defaultdict(deque)  # type: Dict[str, Deque[Tuple[datetime, float]]]
        self.last_event_at = {}  # type: Dict[Tuple[str, str], datetime]

    def process_tick(self, stock, tick):
        # type: (Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
        code = str(stock.get("code", tick.get("code", ""))).strip().upper()
        if not code:
            return []

        price = tick.get("latest_price")
        if not is_valid_price(price):
            return []
        price = float(price)

        now = china_now()
        history = self.price_history[code]
        history.append((now, price))
        self._trim_history(history, now)

        one_minute_change_pct = self._window_change_pct(history, price)
        short_volatility_pct = self._window_volatility_pct(history)

        candidates = build_signal_events(
            stock=stock,
            price=price,
            now=now,
            one_minute_change_pct=one_minute_change_pct,
            short_volatility_pct=short_volatility_pct,
        )

        events = []  # type: List[Dict[str, Any]]
        for candidate in candidates:
            event_type = str(candidate["event_type"])
            cooldown_key = (code, event_type)
            last_at = self.last_event_at.get(cooldown_key)
            if last_at and now - last_at < self.cooldown:
                continue

            self.last_event_at[cooldown_key] = now
            events.append(
                {
                    "timestamp": china_iso_from_datetime(now),
                    "code": code,
                    "name": str(stock.get("name") or code),
                    "event_type": event_type,
                    "price": round(price, 4),
                    "message": str(candidate["message"]),
                    "raw_data": tick.get("raw_data", tick),
                }
            )

        return events

    def _trim_history(self, history, now):
        # type: (Deque[Tuple[datetime, float]], datetime) -> None
        while history and now - history[0][0] > self.window:
            history.popleft()

    def _window_change_pct(self, history, current_price):
        # type: (Deque[Tuple[datetime, float]], float) -> Optional[float]
        if len(history) < 2:
            return None
        first_price = history[0][1]
        if first_price <= 0:
            return None
        return (current_price - first_price) / first_price * 100

    def _window_volatility_pct(self, history):
        # type: (Deque[Tuple[datetime, float]]) -> Optional[float]
        if len(history) < 2:
            return None
        prices = [price for _, price in history if price > 0]
        if len(prices) < 2:
            return None
        low = min(prices)
        high = max(prices)
        if low <= 0:
            return None
        return (high - low) / low * 100
