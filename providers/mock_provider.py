import itertools
import math
import random
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from providers.base import MarketDataProvider, TickCallback
from time_utils import china_iso_from_datetime, china_now


MOCK_BASE_PRICES = {
    "300059.SZ": 30.0,
    "002384.SZ": 26.0,
    "600338.SH": 13.5,
}


def mock_base_price(code):
    # type: (str) -> float
    if code in MOCK_BASE_PRICES:
        return MOCK_BASE_PRICES[code]
    seed = sum(ord(char) for char in code)
    return round(8 + seed % 40 + (seed % 100) / 100, 2)


def apply_mock_thresholds(stocks):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    """Return in-memory demo thresholds so mock mode can visibly trigger alerts."""
    prepared = []  # type: List[Dict[str, Any]]
    for stock in stocks:
        item = dict(stock)
        base = mock_base_price(str(item.get("code", "")))
        if _as_float(item.get("cost_price")) <= 0:
            item["cost_price"] = round(base * 0.99, 2)
        if _as_float(item.get("stop_loss")) <= 0:
            item["stop_loss"] = round(base * 0.965, 2)
        if _as_float(item.get("target_price")) <= 0:
            item["target_price"] = round(base * 1.035, 2)
        if _as_float(item.get("planned_buy_price")) <= 0:
            item["planned_buy_price"] = round(base * 0.985, 2)
        if _as_float(item.get("planned_sell_price")) <= 0:
            item["planned_sell_price"] = round(base * 1.028, 2)
        prepared.append(item)
    return prepared


class MockProvider(MarketDataProvider):
    """Deterministic-ish quote generator for testing outside market hours."""

    def __init__(self, interval_seconds=1.2, max_ticks=None):
        # type: (float, Optional[int]) -> None
        self.interval_seconds = interval_seconds
        self.max_ticks = max_ticks
        self._pattern = [
            1.000,
            0.995,
            0.982,
            0.955,
            0.988,
            1.012,
            1.035,
            1.066,
            1.028,
            0.985,
            0.942,
            1.000,
        ]
        self._codes = []  # type: List[str]
        self._codes_lock = threading.RLock()

    def subscribe(self, codes, on_tick):
        # type: (Iterable[str], TickCallback) -> None
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        if not codes:
            raise ValueError("watchlist 里没有可订阅的股票代码。")

        self.add_subscriptions(codes, on_tick)

        for sequence in itertools.count():
            if self.max_ticks is not None and sequence >= self.max_ticks:
                return

            with self._codes_lock:
                current_codes = list(self._codes)

            for offset, code in enumerate(current_codes):
                base = mock_base_price(code)
                multiplier = self._pattern[(sequence + offset) % len(self._pattern)]
                noise = random.uniform(-0.0015, 0.0015)
                price = round(base * (multiplier + noise), 3)
                if not math.isfinite(price) or price <= 0:
                    continue

                now = china_now()
                tick = {
                    "code": code,
                    "timestamp": china_iso_from_datetime(now),
                    "latest_price": price,
                    "source": "mock",
                    "raw_data": {
                        "code": code,
                        "datetime": tick_timestamp(now),
                        "price": price,
                        "sequence": sequence,
                        "base_price": base,
                    },
                }
                on_tick(code, tick)

            time.sleep(self.interval_seconds)

    def add_subscriptions(self, codes, on_tick=None):
        # type: (Iterable[str], Any) -> Dict[str, Any]
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        added = {}  # type: Dict[str, str]
        skipped = []  # type: List[str]
        with self._codes_lock:
            for code in codes:
                if code in self._codes:
                    skipped.append(code)
                    continue
                self._codes.append(code)
                added[code] = "mock"
        return {"added": added, "skipped": skipped, "failed": {}}


def tick_timestamp(value):
    # type: (datetime) -> str
    return china_iso_from_datetime(value)


def _as_float(value):
    # type: (Any) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return number
