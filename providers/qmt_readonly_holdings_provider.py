import random
import os
import random
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List

import yaml

from time_utils import china_now_text


DEFAULT_USERDATA = Path(r"D:\DFZQxtqmt_client_real_win64\userdata_mini")


class QmtReadonlyHoldingsProvider(object):
    """Read-only QMT account/position polling helper.

    This class intentionally has no trading/execution methods. It only reads the
    already logged-in local QMT session and writes a masked holdings snapshot.
    """

    def __init__(self, userdata=DEFAULT_USERDATA, account_index=1, account_type="STOCK", connect_retries=3, retry_delay=0.4):
        # type: (Any, int, str, int, float) -> None
        self.userdata = Path(userdata)
        self.account_index = int(account_index or 1)
        self.account_type = str(account_type or "STOCK").upper()
        self.connect_retries = max(1, int(connect_retries or 1))
        self.retry_delay = max(0.0, float(retry_delay or 0.0))
        self.trader_cls = None
        self.account_cls = None
        self.xt_trader = None
        self.account_id = ""
        self.account = None

    def refresh_to_file(self, output_path):
        # type: (Any) -> Dict[str, Any]
        snapshot = self.read_snapshot()
        write_snapshot_atomic(Path(output_path), snapshot)
        return snapshot

    def read_snapshot(self):
        # type: () -> Dict[str, Any]
        if self.xt_trader is None or self.account is None:
            self._connect()
        try:
            return self._query_snapshot()
        except Exception:
            self.stop()
            self._connect()
            return self._query_snapshot()

    def read_activity_snapshot(self):
        # type: () -> Dict[str, Any]
        if self.xt_trader is None or self.account is None:
            self._connect()
        try:
            return self._query_activity_snapshot()
        except Exception:
            self.stop()
            self._connect()
            return self._query_activity_snapshot()

    def stop(self):
        # type: () -> None
        if self.xt_trader is not None:
            try:
                self.xt_trader.stop()
            except Exception:
                pass
        self.xt_trader = None
        self.account = None
        self.account_id = ""

    def _connect(self):
        # type: () -> None
        if not self.userdata.exists():
            raise RuntimeError("MiniQMT userdata path not found: {}".format(self.userdata))
        if self.trader_cls is None or self.account_cls is None:
            self.trader_cls, self.account_cls = import_qmt_trader()

        attempts = []
        xt_trader = None
        for attempt in range(self.connect_retries):
            session_id = make_readonly_session_id(attempt)
            candidate = self.trader_cls(str(self.userdata), session_id)
            candidate.start()
            connect_result = candidate.connect()
            attempts.append({"session_id": session_id, "connect_result": connect_result})
            if connect_result == 0:
                xt_trader = candidate
                break
            try:
                candidate.stop()
            except Exception:
                pass
            if attempt + 1 < self.connect_retries and self.retry_delay > 0:
                time.sleep(self.retry_delay)

        if xt_trader is None:
            raise RuntimeError("QMT read-only account query connect failed after {} attempt(s): {}".format(
                len(attempts),
                format_connect_attempts(attempts),
            ))

        accounts = list(xt_trader.query_account_infos() or [])
        account_id = account_id_from_index(accounts, self.account_index)
        if not account_id:
            try:
                xt_trader.stop()
            except Exception:
                pass
            raise RuntimeError("No readable QMT account at index {}".format(self.account_index))

        self.xt_trader = xt_trader
        self.account_id = account_id
        self.account = self.account_cls(account_id, self.account_type)

    def _query_snapshot(self):
        # type: () -> Dict[str, Any]
        if self.xt_trader is None or self.account is None:
            raise RuntimeError("QMT read-only account session is not connected")
        asset = self.xt_trader.query_stock_asset(self.account)
        positions = list(self.xt_trader.query_stock_positions(self.account) or [])
        snapshot = build_snapshot(self.account_id, self.account_type, asset, positions)
        snapshot["source"] = "qmt_readonly_poll"
        snapshot["refresh_mode"] = "polling"
        return snapshot

    def _query_activity_snapshot(self):
        # type: () -> Dict[str, Any]
        if self.xt_trader is None or self.account is None:
            raise RuntimeError("QMT read-only account session is not connected")
        from providers.qmt_readonly_activity_provider import build_activity_snapshot

        orders = list(self.xt_trader.query_stock_orders(self.account) or [])
        trades = list(self.xt_trader.query_stock_trades(self.account) or [])
        snapshot = build_activity_snapshot(self.account_id, self.account_type, orders, trades)
        snapshot["refresh_mode"] = "dashboard_live_holdings_session"
        return snapshot


def import_qmt_trader():
    # type: () -> Any
    try:
        from xtquant.xttrader import XtQuantTrader
        from xtquant.xttype import StockAccount
    except ImportError as exc:
        raise RuntimeError("Cannot import QMT official xtquant.xttrader: {}".format(exc))
    return XtQuantTrader, StockAccount


def make_readonly_session_id(attempt=0):
    # type: (int) -> int
    base = int(time.time() * 1000) % 1000000000
    pid_part = (os.getpid() % 10000) * 10000
    random_part = random.randint(1, 9999)
    return int((base + pid_part + random_part + int(attempt or 0) * 10007) % 2147480000)


def format_connect_attempts(attempts):
    # type: (List[Dict[str, Any]]) -> str
    parts = []
    for item in attempts or []:
        parts.append("session {} -> {}".format(item.get("session_id"), item.get("connect_result")))
    return "; ".join(parts) or "no attempts"


def account_id_from_index(accounts, index):
    # type: (List[Any], int) -> str
    if index <= 0 or index > len(accounts):
        return ""
    return str(getattr(accounts[index - 1], "account_id", "") or "")


def build_snapshot(account_id, account_type, asset, positions):
    # type: (str, str, Any, Iterable[Any]) -> Dict[str, Any]
    items = []
    for position in positions:
        volume = _number(getattr(position, "volume", 0))
        if volume <= 0:
            continue
        items.append(
            {
                "code": str(getattr(position, "stock_code", "") or "").upper(),
                "position": int(volume),
                "available_position": int(_number(getattr(position, "can_use_volume", 0))),
                "cost_price": position_cost_price(position),
                "cost_price_source": position_cost_price_source(position),
                "market_value": _number(getattr(position, "market_value", 0)),
                "frozen_position": int(_number(getattr(position, "frozen_volume", 0))),
            }
        )

    total_asset = _number(getattr(asset, "total_asset", 0)) if asset is not None else 0.0
    cash = _number(getattr(asset, "cash", 0)) if asset is not None else 0.0
    market_value = _number(getattr(asset, "market_value", 0)) if asset is not None else sum(
        item["market_value"] for item in items
    )

    return {
        "timestamp": china_now_text(),
        "account_id_masked": mask_account(account_id),
        "account_type": str(account_type or "STOCK").upper(),
        "asset": {
            "cash": round(cash, 2),
            "market_value": round(market_value, 2),
            "total_asset": round(total_asset, 2),
        },
        "positions": items,
    }


def write_snapshot_atomic(path, snapshot):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(snapshot, file, allow_unicode=True, sort_keys=False)
    temp_path.replace(path)


def mask_account(value):
    # type: (str) -> str
    text = str(value or "")
    if len(text) <= 4:
        return "*" * len(text)
    return "{}{}".format("*" * (len(text) - 4), text[-4:])


def _number(value):
    # type: (Any) -> float
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def position_cost_price(position):
    # type: (Any) -> float
    avg_price = _number(getattr(position, "avg_price", 0))
    if avg_price > 0:
        return avg_price
    return _number(getattr(position, "open_price", 0))


def position_cost_price_source(position):
    # type: (Any) -> str
    if _number(getattr(position, "avg_price", 0)) > 0:
        return "avg_price"
    if _number(getattr(position, "open_price", 0)) > 0:
        return "open_price"
    return ""
