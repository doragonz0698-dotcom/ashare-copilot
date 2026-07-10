from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Iterable

TickCallback = Callable[[str, Dict[str, Any]], None]


class MarketDataProvider(ABC):
    """Base class for local market data providers."""

    @abstractmethod
    def subscribe(self, codes, on_tick):
        # type: (Iterable[str], TickCallback) -> None
        """Subscribe to quote ticks and call on_tick(code, normalized_tick)."""
