import random
import re
import time
from pathlib import Path
from typing import Any, Dict, List

import yaml

from providers.qmt_readonly_holdings_provider import (
    account_id_from_index,
    format_connect_attempts,
    import_qmt_trader,
    make_readonly_session_id,
    mask_account,
)
from time_utils import china_now_text


DEFAULT_USERDATA = Path(r"D:\DFZQxtqmt_client_real_win64\userdata_mini")


class QmtReadonlyActivityProvider(object):
    """Read-only QMT activity snapshot helper.

    This helper only queries the already logged-in local QMT session for current
    day entrust/fill activity. It has no execution methods and writes no broker
    instructions.
    """

    def __init__(self, userdata=DEFAULT_USERDATA, account_index=1, account_type="STOCK", connect_retries=3, retry_delay=0.4):
        # type: (Any, int, str, int, float) -> None
        self.userdata = Path(userdata)
        self.account_index = int(account_index or 1)
        self.account_type = str(account_type or "STOCK").upper()
        self.connect_retries = max(1, int(connect_retries or 1))
        self.retry_delay = max(0.0, float(retry_delay or 0.0))

    def read_snapshot(self):
        # type: () -> Dict[str, Any]
        if not self.userdata.exists():
            raise RuntimeError("MiniQMT userdata path not found: {}".format(self.userdata))
        trader_cls, account_cls = import_qmt_trader()
        xt_trader = None
        attempts = []
        try:
            for attempt in range(self.connect_retries):
                session_id = make_readonly_session_id(attempt)
                candidate = trader_cls(str(self.userdata), session_id)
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
                raise RuntimeError(
                    "QMT read-only activity query connect failed after {} attempt(s): {}. "
                    "Quote and holdings snapshots can still be available while the local order/trade activity "
                    "query channel is unavailable; no activity snapshot was read.".format(
                        len(attempts),
                        format_connect_attempts(attempts),
                    )
                )
            accounts = list(xt_trader.query_account_infos() or [])
            account_id = account_id_from_index(accounts, self.account_index)
            if not account_id:
                raise RuntimeError("No readable QMT account at index {}".format(self.account_index))
            account = account_cls(account_id, self.account_type)
            orders = list(xt_trader.query_stock_orders(account) or [])
            trades = list(xt_trader.query_stock_trades(account) or [])
            return build_activity_snapshot(account_id, self.account_type, orders, trades)
        finally:
            if xt_trader is not None:
                try:
                    xt_trader.stop()
                except Exception:
                    pass

    def refresh_to_file(self, output_path):
        # type: (Any) -> Dict[str, Any]
        snapshot = self.read_snapshot()
        write_activity_snapshot(Path(output_path), snapshot)
        return snapshot


def build_activity_snapshot(account_id, account_type, orders, trades, source="qmt_readonly_activity", source_details=None):
    # type: (str, str, List[Any], List[Any], str, Any) -> Dict[str, Any]
    order_items = [normalize_activity_item(item, ORDER_FIELDS) for item in orders]
    trade_items = [normalize_activity_item(item, TRADE_FIELDS) for item in trades]
    summary_by_code = build_activity_code_summary(order_items, trade_items)
    payload = {
        "timestamp": china_now_text(),
        "account_id_masked": mask_account(account_id),
        "account_type": str(account_type or "STOCK").upper(),
        "source": str(source or "qmt_readonly_activity"),
        "orders": order_items,
        "trades": trade_items,
        "summary_by_code": summary_by_code,
        "summary": {
            "order_count": len(order_items),
            "trade_count": len(trade_items),
            "code_count": len(summary_by_code),
            "active_or_unfilled_order_count": sum(
                int(item.get("active_or_unfilled_order_count") or 0) for item in summary_by_code.values()
            ),
            "failed_or_cancelled_order_count": sum(
                int(item.get("failed_order_count") or 0) + int(item.get("cancelled_order_count") or 0)
                for item in summary_by_code.values()
            ),
            "codes": sorted(list(set([item.get("code") for item in order_items + trade_items if item.get("code")]))),
        },
    }
    if isinstance(source_details, dict) and source_details:
        payload["source_details"] = source_details
    return payload


ORDER_FIELDS = {
    "code": ("stock_code", "m_strStockCode", "code", "证券代码", "股票代码", "代码", "合约代码"),
    "name": ("stock_name", "m_strStockName", "name", "证券名称", "股票名称", "名称", "合约名称"),
    "activity_id": ("order_id", "m_nOrderID", "entrust_no", "order_sysid", "委托编号", "委托号", "合同编号", "订单编号", "申报编号"),
    "time": ("order_time", "m_strOrderTime", "entrust_time", "time", "委托时间", "申报时间", "下单时间", "时间"),
    "status": ("order_status", "m_nOrderStatus", "status", "委托状态", "订单状态", "状态", "状态说明"),
    "status_message": ("status_msg", "m_strStatusMsg", "status_message", "状态说明", "备注", "错误信息", "废单原因"),
    "direction": ("direction", "m_nDirection", "entrust_bs", "operation_type", "买卖方向", "买卖标志", "操作", "业务名称", "委托方向"),
    "price": ("price", "order_price", "entrust_price", "m_dPrice", "委托价格", "委托价", "价格", "申报价格"),
    "volume": ("order_volume", "entrust_volume", "volume", "m_nVolume", "委托数量", "委托股数", "数量", "申报数量"),
    "filled_volume": ("traded_volume", "filled_volume", "m_nTradedVolume", "成交数量", "成交股数", "已成数量", "成交量"),
    "filled_amount": ("traded_amount", "filled_amount", "m_dTradedAmount", "成交金额", "已成金额"),
}


TRADE_FIELDS = {
    "code": ("stock_code", "m_strStockCode", "code", "证券代码", "股票代码", "代码", "合约代码"),
    "name": ("stock_name", "m_strStockName", "name", "证券名称", "股票名称", "名称", "合约名称"),
    "activity_id": ("traded_id", "trade_id", "m_strTradeID", "order_id", "成交编号", "成交号", "成交序号", "合同编号"),
    "time": ("traded_time", "trade_time", "m_strTradeTime", "time", "成交时间", "交易时间", "时间"),
    "direction": ("direction", "m_nDirection", "entrust_bs", "operation_type", "买卖方向", "买卖标志", "操作", "业务名称", "成交方向"),
    "price": ("traded_price", "trade_price", "price", "m_dPrice", "成交价格", "成交价", "价格"),
    "volume": ("traded_volume", "trade_volume", "volume", "m_nVolume", "成交数量", "成交股数", "成交量", "数量"),
    "amount": ("traded_amount", "trade_amount", "amount", "m_dAmount", "成交金额", "金额"),
    "related_activity_id": ("order_id", "m_nOrderID", "entrust_no", "委托编号", "委托号", "合同编号", "订单编号"),
}


def normalize_activity_item(source, fields):
    # type: (Any, Dict[str, Any]) -> Dict[str, Any]
    item = {}
    for key, names in fields.items():
        value = first_attr(source, names)
        if key == "code":
            value = normalize_code(value)
        item[key] = clean_value(value)
    return item


def build_activity_code_summary(orders, trades):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]
    buckets = {}
    for item in orders or []:
        code = normalize_code(item.get("code"))
        if not code:
            continue
        bucket = activity_bucket(buckets, code, item.get("name"))
        bucket["order_count"] += 1
        direction = normalize_direction(item.get("direction"))
        status_category = classify_order_status(item)
        add_count(bucket["order_direction_counts"], direction)
        add_count(bucket["order_status_counts"], status_category)
        bucket["order_volume_total"] += number(item.get("volume"))
        bucket["order_filled_volume_total"] += number(item.get("filled_volume"))
        if status_category == "filled":
            bucket["filled_order_count"] += 1
        elif status_category == "partial":
            bucket["partial_order_count"] += 1
            bucket["active_or_unfilled_order_count"] += 1
        elif status_category == "cancelled":
            bucket["cancelled_order_count"] += 1
        elif status_category == "failed":
            bucket["failed_order_count"] += 1
        else:
            bucket["active_or_unfilled_order_count"] += 1
        update_latest(bucket, "latest_order", item)

    for item in trades or []:
        code = normalize_code(item.get("code"))
        if not code:
            continue
        bucket = activity_bucket(buckets, code, item.get("name"))
        bucket["trade_count"] += 1
        direction = normalize_direction(item.get("direction"))
        add_count(bucket["trade_direction_counts"], direction)
        volume = number(item.get("volume"))
        amount = number(item.get("amount"))
        price = number(item.get("price"))
        if amount <= 0 and volume > 0 and price > 0:
            amount = volume * price
        bucket["trade_volume_total"] += volume
        bucket["trade_amount_total"] += amount
        update_latest(bucket, "latest_trade", item)

    for bucket in buckets.values():
        if bucket["trade_volume_total"] > 0 and bucket["trade_amount_total"] > 0:
            bucket["average_trade_price"] = round(bucket["trade_amount_total"] / bucket["trade_volume_total"], 4)
        else:
            bucket["average_trade_price"] = 0.0
        bucket["trade_volume_total"] = int(bucket["trade_volume_total"])
        bucket["order_volume_total"] = int(bucket["order_volume_total"])
        bucket["order_filled_volume_total"] = int(bucket["order_filled_volume_total"])
        bucket["trade_amount_total"] = round(bucket["trade_amount_total"], 2)
        bucket["manual_review_flags"] = build_manual_review_flags(bucket)
        bucket["notes"] = build_activity_notes(bucket)
    return buckets


def activity_bucket(buckets, code, name):
    # type: (Dict[str, Dict[str, Any]], str, Any) -> Dict[str, Any]
    if code not in buckets:
        buckets[code] = {
            "code": code,
            "name": str(name or ""),
            "order_count": 0,
            "trade_count": 0,
            "order_volume_total": 0.0,
            "order_filled_volume_total": 0.0,
            "trade_volume_total": 0.0,
            "trade_amount_total": 0.0,
            "average_trade_price": 0.0,
            "filled_order_count": 0,
            "partial_order_count": 0,
            "active_or_unfilled_order_count": 0,
            "cancelled_order_count": 0,
            "failed_order_count": 0,
            "order_status_counts": {},
            "order_direction_counts": {},
            "trade_direction_counts": {},
            "latest_order": {},
            "latest_trade": {},
            "manual_review_flags": [],
            "notes": [],
        }
    elif name and not buckets[code].get("name"):
        buckets[code]["name"] = str(name)
    return buckets[code]


def update_latest(bucket, key, item):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> None
    current = bucket.get(key) or {}
    current_time = str(current.get("time") or "")
    new_time = str(item.get("time") or "")
    if not current or new_time >= current_time:
        bucket[key] = compact_activity_item(item)


def compact_activity_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "time": item.get("time") or "",
        "direction": normalize_direction(item.get("direction")),
        "raw_direction": item.get("direction") or "",
        "price": item.get("price") or "",
        "volume": item.get("volume") or "",
        "filled_volume": item.get("filled_volume") or "",
        "status": item.get("status") or "",
        "status_message": item.get("status_message") or "",
        "activity_id": item.get("activity_id") or "",
    }


def classify_order_status(item):
    # type: (Dict[str, Any]) -> str
    text = "{} {}".format(item.get("status") or "", item.get("status_message") or "").lower()
    volume = number(item.get("volume"))
    filled_volume = number(item.get("filled_volume"))
    if contains_any(text, ("撤", "已撤", "撤单", "cancel", "cancelled", "canceled")):
        return "cancelled"
    if contains_any(text, ("废", "拒", "错", "失败", "fail", "reject", "invalid")):
        return "failed"
    if volume > 0 and filled_volume > 0 and filled_volume < volume:
        return "partial"
    if contains_any(text, ("全部成交", "全成", "已成", "filled", "done")):
        return "filled"
    if contains_any(text, ("部成", "部分", "partial")):
        return "partial"
    if contains_any(text, ("未成交", "未成", "已报", "待", "pending", "submitted", "queue")) and filled_volume <= 0:
        return "active_or_unfilled"
    if contains_any(text, ("已成", "全成", "成交", "filled", "done")):
        return "filled"
    if volume > 0 and filled_volume >= volume:
        return "filled"
    if contains_any(text, ("未", "已报", "待", "pending", "submitted", "queue")):
        return "active_or_unfilled"
    return "unknown"


def normalize_direction(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    lower = text.lower()
    if text in ("23", "买", "买入", "买进", "证券买入", "1") or lower in ("buy", "b"):
        return "buy"
    if text in ("24", "卖", "卖出", "证券卖出", "2") or lower in ("sell", "s"):
        return "sell"
    if "买" in text and "卖" not in text:
        return "buy"
    if "卖" in text and "买" not in text:
        return "sell"
    return text or "unknown"


def build_manual_review_flags(bucket):
    # type: (Dict[str, Any]) -> List[str]
    flags = []
    if int(bucket.get("active_or_unfilled_order_count") or 0) > 0:
        flags.append("active_or_unfilled_order")
    if int(bucket.get("partial_order_count") or 0) > 0:
        flags.append("partial_fill")
    if int(bucket.get("failed_order_count") or 0) > 0:
        flags.append("failed_order")
    if int(bucket.get("cancelled_order_count") or 0) > 0:
        flags.append("cancelled_order")
    if int(bucket.get("trade_count") or 0) > 0:
        flags.append("has_trade")
    return flags


def build_activity_notes(bucket):
    # type: (Dict[str, Any]) -> List[str]
    notes = [
        "当日只读活动：委托{}笔，成交{}笔，成交量{}，成交均价{}；未完/未知{}，部分{}，撤单{}，失败{}。".format(
            bucket.get("order_count") or 0,
            bucket.get("trade_count") or 0,
            bucket.get("trade_volume_total") or 0,
            bucket.get("average_trade_price") or "--",
            bucket.get("active_or_unfilled_order_count") or 0,
            bucket.get("partial_order_count") or 0,
            bucket.get("cancelled_order_count") or 0,
            bucket.get("failed_order_count") or 0,
        )
    ]
    latest_order = bucket.get("latest_order") or {}
    if latest_order:
        notes.append(
            "最新委托：{} {} {} x {}，状态 {}{}。".format(
                latest_order.get("time") or "--",
                latest_order.get("direction") or "--",
                latest_order.get("price") or "--",
                latest_order.get("volume") or "--",
                latest_order.get("status") or "--",
                " / {}".format(latest_order.get("status_message")) if latest_order.get("status_message") else "",
            )
        )
    latest_trade = bucket.get("latest_trade") or {}
    if latest_trade:
        notes.append(
            "最新成交：{} {} {} x {}。".format(
                latest_trade.get("time") or "--",
                latest_trade.get("direction") or "--",
                latest_trade.get("price") or "--",
                latest_trade.get("volume") or "--",
            )
        )
    return notes


def add_count(target, key):
    # type: (Dict[str, int], str) -> None
    target[key] = int(target.get(key) or 0) + 1


def contains_any(text, needles):
    # type: (str, Any) -> bool
    return any(needle in text for needle in needles)


def normalize_code(value):
    # type: (Any) -> str
    text = str(value or "").strip().upper()
    if not text:
        return ""
    compact = text.replace("_", ".").replace(" ", "")
    match = re.search(r"([0-9]{6})[.\-/]?(SH|SZ|BJ)", compact)
    if match:
        return match.group(1) + "." + match.group(2)
    match = re.search(r"(SH|SZ|BJ)[.\-/]?([0-9]{6})", compact)
    if match:
        return match.group(2) + "." + match.group(1)
    if "." in compact:
        left, right = compact.split(".", 1)
        if len(left) == 6 and right in ("SH", "SZ", "BJ"):
            return left + "." + right
        if len(right) == 6 and left in ("SH", "SZ", "BJ"):
            return right + "." + left
    digit_match = re.search(r"([0-9]{6})", compact)
    if not digit_match:
        return ""
    digits = digit_match.group(1)
    if digits.startswith(("5", "6", "9")):
        return digits + ".SH"
    if digits.startswith(("4", "8")):
        return digits + ".BJ"
    return digits + ".SZ"


def number(value):
    # type: (Any) -> float
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def first_attr(source, names):
    # type: (Any, Any) -> Any
    if isinstance(source, dict):
        lowered = dict((str(key).lower(), value) for key, value in source.items())
        normalized = {}
        for key, value in source.items():
            clean_key = normalize_field_key(key)
            if clean_key and clean_key not in normalized:
                normalized[clean_key] = value
        for name in names:
            if name in source and source[name] not in (None, ""):
                return source[name]
            lowered_name = str(name).lower()
            if lowered_name in lowered and lowered[lowered_name] not in (None, ""):
                return lowered[lowered_name]
            normalized_name = normalize_field_key(name)
            if normalized_name in normalized and normalized[normalized_name] not in (None, ""):
                return normalized[normalized_name]
        return None
    for name in names:
        if hasattr(source, name):
            value = getattr(source, name)
            if value not in (None, ""):
                return value
    return None


def normalize_field_key(value):
    # type: (Any) -> str
    text = str(value or "").strip().lstrip("\ufeff").lower()
    for char in (" ", "\t", "\r", "\n", "_", "-", "—", "/", "\\", ".", "。", ":", "：", "(", ")", "（", "）", "[", "]", "【", "】"):
        text = text.replace(char, "")
    return text


def clean_value(value):
    # type: (Any) -> Any
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    return str(value)


def write_activity_snapshot(path, snapshot):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(snapshot, file, allow_unicode=True, sort_keys=False)
    temp_path.replace(path)
