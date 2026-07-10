import math
import socket
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from providers.base import MarketDataProvider, TickCallback
from time_utils import china_iso_from_datetime, china_iso_from_timestamp, china_now_iso


PRICE_FIELDS = (
    "latest_price",
    "lastPrice",
    "last_price",
    "price",
    "last",
    "now",
    "close",
)

NAME_FIELDS = (
    "InstrumentName",
    "instrument_name",
    "name",
    "Name",
    "ProductName",
    "product_name",
    "security_name",
    "stock_name",
)


class QmtXtDataProvider(MarketDataProvider):
    """QMT xtdata quote provider. This class only reads market data."""

    def __init__(self, qmt_port=0, run_seconds=0, use_xtdata_run=True):
        # type: (int, int, bool) -> None
        try:
            from xtquant import xtdata  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "未找到 xtquant。请使用 QMT/迅投官方推荐方式安装或配置官方 Python 包，"
                "并确认当前 Python 环境能 import xtquant。"
            ) from exc

        self.xtdata = xtdata
        self.qmt_port = qmt_port
        self.run_seconds = run_seconds
        self.use_xtdata_run = bool(use_xtdata_run)
        self._subscription_ids = {}  # type: Dict[str, Any]
        self._subscription_lock = threading.RLock()

    def subscribe(self, codes, on_tick):
        # type: (Iterable[str], TickCallback) -> None
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        if not codes:
            raise ValueError("watchlist 里没有可订阅的股票代码。")

        self._connect_quote_service()

        success_count = 0
        subscription_ids = []
        for code in codes:
            try:
                subscribe_result = self._subscribe_one(code, on_tick)
                validate_subscribe_result(subscribe_result)
                with self._subscription_lock:
                    self._subscription_ids[code] = subscribe_result
                subscription_ids.append(subscribe_result)
                success_count += 1
                print("[QMT] 已订阅 {}，订阅号：{}".format(code, subscribe_result))
            except Exception as exc:
                print("[QMT] 订阅 {} 失败：{}".format(code, exc))
                print("请检查 QMT 是否已启动并登录、行情源是否正常、股票代码格式是否正确。")

        if success_count == 0:
            raise RuntimeError("所有股票订阅均失败，请先检查 QMT 客户端和行情源。")

        print("[QMT] 订阅完成，等待实时行情。按 Ctrl+C 退出。")
        if self.run_seconds and self.run_seconds > 0:
            time.sleep(self.run_seconds)
            self._unsubscribe_all(subscription_ids)
            return

        if self.use_xtdata_run and hasattr(self.xtdata, "run"):
            try:
                self.xtdata.run()
                return
            except OSError as exc:
                if getattr(exc, "errno", None) != 22:
                    raise
                print("[QMT] xtdata.run 在当前后台环境不可用，改为保持进程存活模式：{}".format(exc))

        while True:
            time.sleep(1)

    def add_subscriptions(self, codes, on_tick):
        # type: (Iterable[str], TickCallback) -> Dict[str, Any]
        """Add read-only quote subscriptions without restarting the provider loop."""
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        if not codes:
            return {"added": {}, "skipped": [], "failed": {}}

        added = {}  # type: Dict[str, Any]
        skipped = []  # type: List[str]
        failed = {}  # type: Dict[str, str]
        pending = []  # type: List[str]
        with self._subscription_lock:
            for code in codes:
                if code in self._subscription_ids:
                    skipped.append(code)
                else:
                    pending.append(code)

        if not pending:
            return {"added": added, "skipped": skipped, "failed": failed}

        self._connect_quote_service()

        for code in pending:
            with self._subscription_lock:
                if code in self._subscription_ids:
                    skipped.append(code)
                    continue
            try:
                subscribe_result = self._subscribe_one(code, on_tick)
                validate_subscribe_result(subscribe_result)
                with self._subscription_lock:
                    self._subscription_ids[code] = subscribe_result
                added[code] = subscribe_result
                print("[QMT] 已追加订阅 {}，订阅号：{}".format(code, subscribe_result))
            except Exception as exc:
                failed[code] = str(exc)
                print("[QMT] 追加订阅 {} 失败：{}".format(code, exc))

        return {"added": added, "skipped": skipped, "failed": failed}

    def fetch_snapshots(self, codes):
        # type: (Iterable[str]) -> Dict[str, Dict[str, Any]]
        """Fetch the latest read-only quote snapshot.

        This is useful outside trading hours, when subscriptions can succeed but
        no fresh tick callback arrives. It uses quote APIs only.
        """
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        if not codes:
            return {}
        if not hasattr(self.xtdata, "get_full_tick"):
            return {}

        self._connect_quote_service()
        raw_result = self.xtdata.get_full_tick(codes) or {}
        snapshots = {}  # type: Dict[str, Dict[str, Any]]
        for code in codes:
            raw = raw_result.get(code)
            if raw is None:
                continue
            try:
                normalized = normalize_tick(code, raw)
                raw_dict = normalized.get("raw_data", {})
                if not isinstance(raw_dict, dict):
                    raw_dict = to_plain_dict(raw)

                if normalized.get("latest_price") is None:
                    normalized["latest_price"] = extract_numeric_field(
                        raw_dict,
                        ("lastClose", "preClose", "pre_close", "close"),
                    )

                normalized["source"] = "qmt_full_tick"
                normalized["previous_close"] = extract_numeric_field(
                    raw_dict,
                    ("lastClose", "preClose", "pre_close"),
                )
                normalized["open"] = extract_numeric_field(raw_dict, ("open",))
                normalized["high"] = extract_numeric_field(raw_dict, ("high",))
                normalized["low"] = extract_numeric_field(raw_dict, ("low",))
                normalized["volume"] = extract_numeric_field(raw_dict, ("volume", "pvolume"))
                normalized["amount"] = extract_numeric_field(raw_dict, ("amount",))
                snapshots[code] = normalized
            except Exception as exc:
                print("[QMT] 读取 {} 快照失败：{}".format(code, exc))
        return snapshots

    def fetch_instrument_names(self, codes):
        # type: (Iterable[str]) -> Dict[str, str]
        """Read instrument names from QMT's local quote metadata only."""
        codes = [str(code).strip().upper() for code in codes if str(code).strip()]
        if not codes or not hasattr(self.xtdata, "get_instrument_detail"):
            return {}

        self._connect_quote_service()
        names = {}  # type: Dict[str, str]
        for code in codes:
            try:
                raw = self.xtdata.get_instrument_detail(code) or {}
                raw_dict = to_plain_dict(raw)
                name = extract_instrument_name(raw_dict)
                if name and not name_looks_like_code(name, code):
                    names[code] = name
            except Exception as exc:
                print("[QMT] 读取 {} 证券名称失败：{}".format(code, exc))
        return names

    def _unsubscribe_all(self, subscription_ids):
        # type: (List[Any]) -> None
        if not hasattr(self.xtdata, "unsubscribe_quote"):
            return
        for subscription_id in subscription_ids:
            try:
                if subscription_id is not None:
                    self.xtdata.unsubscribe_quote(subscription_id)
            except Exception:
                pass

    def _subscribe_one(self, code, on_tick):
        # type: (str, TickCallback) -> Any
        def callback(data):
            # type: (Any) -> None
            try:
                for tick_code, raw in iter_tick_items(data, default_code=code):
                    normalized = normalize_tick(tick_code, raw)
                    on_tick(tick_code, normalized)
            except Exception as exc:
                print("[QMT] 处理 {} 行情时发生异常：{}".format(code, exc))

        if not hasattr(self.xtdata, "subscribe_quote"):
            raise RuntimeError("当前 xtdata 未提供 subscribe_quote，无法订阅 tick 行情。")

        attempts = (
            lambda: self.xtdata.subscribe_quote(
                stock_code=code,
                period="tick",
                count=-1,
                callback=callback,
            ),
            lambda: self.xtdata.subscribe_quote(
                code,
                period="tick",
                count=-1,
                callback=callback,
            ),
            lambda: self.xtdata.subscribe_quote(code, "tick", -1, callback),
            lambda: self.xtdata.subscribe_quote(code, callback=callback),
        )

        last_error = None  # type: Optional[Exception]
        for attempt in attempts:
            try:
                return attempt()
            except TypeError as exc:
                last_error = exc
                continue

        raise RuntimeError("subscribe_quote 调用失败：{}".format(last_error))

    def _connect_quote_service(self):
        # type: () -> None
        if not hasattr(self.xtdata, "reconnect"):
            return

        last_error = None  # type: Optional[Exception]
        for port in candidate_qmt_ports(self.qmt_port):
            if port != self.qmt_port and not local_port_is_open(port):
                continue
            try:
                self.xtdata.reconnect("localhost", port)
                print("[QMT] 已尝试连接本地行情服务端口：{}".format(port))
                return
            except Exception as exc:
                last_error = exc

        if self.qmt_port and last_error:
            raise RuntimeError("连接指定 QMT 行情端口 {} 失败：{}".format(self.qmt_port, last_error))


def iter_tick_items(data, default_code):
    # type: (Any, str) -> Iterable[Tuple[str, Any]]
    if isinstance(data, dict):
        if looks_like_tick(data):
            yield str(data.get("code") or data.get("stock_code") or default_code).upper(), data
            return

        for key, value in data.items():
            if isinstance(value, (list, tuple)):
                for item in value:
                    yield str(key).upper(), item
            elif isinstance(value, dict) or looks_like_structured(value):
                yield str(key).upper(), value
            else:
                yield default_code, data
                return
        return

    if isinstance(data, (list, tuple)):
        for item in data:
            code = default_code
            if isinstance(item, dict):
                code = str(item.get("code") or item.get("stock_code") or default_code).upper()
            yield code, item
        return

    yield default_code, data


def validate_subscribe_result(subscribe_result):
    # type: (Any) -> None
    if isinstance(subscribe_result, int) and subscribe_result < 0:
        raise RuntimeError("subscribe_quote 返回失败码：{}".format(subscribe_result))


def normalize_tick(code, raw):
    # type: (str, Any) -> Dict[str, Any]
    raw_dict = to_plain_dict(raw)
    latest_price = extract_latest_price(raw_dict)
    timestamp = extract_timestamp(raw_dict)
    return {
        "code": code,
        "timestamp": timestamp,
        "latest_price": latest_price,
        "source": "qmt_xtdata",
        "raw_data": raw_dict,
    }


def extract_latest_price(raw):
    # type: (Dict[str, Any]) -> Optional[float]
    for field in PRICE_FIELDS:
        if field in raw:
            price = to_float(raw[field])
            if price is not None:
                return price

    for value in raw.values():
        if isinstance(value, dict):
            nested = extract_latest_price(value)
            if nested is not None:
                return nested
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    nested = extract_latest_price(item)
                    if nested is not None:
                        return nested

    return None


def extract_timestamp(raw):
    # type: (Dict[str, Any]) -> str
    for field in ("datetime", "timestamp", "timetag", "time"):
        if field not in raw:
            continue
        value = raw[field]
        if isinstance(value, datetime):
            return china_iso_from_datetime(value)
        if isinstance(value, (int, float)):
            converted = timestamp_from_number(value)
            if converted:
                return converted
        if value:
            return str(value)
    return china_now_iso()


def extract_numeric_field(raw, fields):
    # type: (Dict[str, Any], Iterable[str]) -> Optional[float]
    for field in fields:
        if field in raw:
            number = to_float(raw[field])
            if number is not None:
                return number
    return None


def extract_instrument_name(raw):
    # type: (Dict[str, Any]) -> str
    for field in NAME_FIELDS:
        if field not in raw:
            continue
        name = str(raw.get(field) or "").strip()
        if name:
            return name
    return ""


def name_looks_like_code(name, code):
    # type: (str, str) -> bool
    text = str(name or "").strip().upper()
    code_text = str(code or "").strip().upper()
    if not text:
        return True
    if code_text and text == code_text:
        return True
    if "." in text and code_text and text.split(".", 1)[0] == code_text.split(".", 1)[0]:
        return True
    return len(text) == 6 and text.isdigit()


def timestamp_from_number(value):
    # type: (Union[int, float]) -> Optional[str]
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        return None
    try:
        if number > 10000000000:
            number = number / 1000
        if number > 1000000000:
            return china_iso_from_timestamp(number)
    except (OSError, OverflowError, ValueError):
        return None
    return str(value)


def to_float(value):
    # type: (Any) -> Optional[float]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 0 and math.isfinite(number):
        return number
    return None


def looks_like_tick(data):
    # type: (Dict[str, Any]) -> bool
    return any(field in data for field in PRICE_FIELDS) or "code" in data or "stock_code" in data


def looks_like_structured(value):
    # type: (Any) -> bool
    return isinstance(value, (dict, list, tuple)) or hasattr(value, "to_dict")


def to_plain_dict(value):
    # type: (Any) -> Dict[str, Any]
    if isinstance(value, dict):
        return dict((str(key), make_jsonable(item)) for key, item in value.items())
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            converted = to_dict()
            if isinstance(converted, dict):
                return dict((str(key), make_jsonable(item)) for key, item in converted.items())
        except Exception:
            pass
    return {"value": make_jsonable(value)}


def make_jsonable(value):
    # type: (Any) -> Any
    if isinstance(value, dict):
        return dict((str(key), make_jsonable(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return [make_jsonable(item) for item in value]
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except Exception:
            pass
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def local_port_is_open(port):
    # type: (int) -> bool
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.2)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def candidate_qmt_ports(preferred_port):
    # type: (int) -> List[int]
    ports = []
    if preferred_port:
        ports.append(preferred_port)
    ports.extend([58610, 58600, 58601, 58602, 58603, 58604, 58605])
    seen = set()
    result = []
    for port in ports:
        if port not in seen:
            seen.add(port)
            result.append(port)
    return result
