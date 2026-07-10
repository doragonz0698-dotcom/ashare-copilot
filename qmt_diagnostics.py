import argparse
import csv
import io
import os
import socket
import subprocess
import sys
import inspect
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from qmt_probe import (
    build_subscribe_attempts,
    candidate_qmt_ports,
    configure_output_encoding,
    connect_xtdata_port,
    local_port_is_open,
    validate_subscribe_result,
)
from time_utils import CHINA_TIME_LABEL, china_now_text


DEFAULT_CODE = "300059.SZ"
DEFAULT_QMT_BIN = r"D:\DFZQxtqmt_client_real_win64\bin.x64"
DEFAULT_QMT_ROOT = Path(r"D:\DFZQxtqmt_client_real_win64")
QMT_PROCESS_NAMES = (
    "XtItClient.exe",
    "XtMiniQmt.exe",
    "miniquote.exe",
    "minibroker.exe",
    "XtDataCenter.exe",
    "XtQuant.exe",
)
READONLY_ACCOUNT_METHODS = (
    "query_account_infos",
    "query_stock_asset",
    "query_stock_positions",
    "query_stock_orders",
    "query_stock_trades",
)
BROKER_ACTIVITY_COMPONENTS = (
    ("minibroker.exe", "MiniQMT broker/account activity process"),
    ("BrokerProxy.exe", "QMT broker proxy process"),
    ("BrokerService.dll", "broker service library"),
    ("TradeClient.dll", "full trading client library"),
    ("TradeClient_mini.dll", "MiniQMT trading client library"),
)


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    print("AShare Copilot QMT 本地诊断")
    print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
    print("安全边界：本诊断只检查本机进程、端口和只读行情接口；不读取账号/密码/资金/持仓，不交易。")
    print()

    process_rows = inspect_processes()
    print_process_summary(process_rows)

    port_rows = inspect_ports(args.qmt_port)
    print_port_summary(port_rows)

    component_rows = inspect_broker_activity_components(args)
    print_broker_component_summary(component_rows)

    xtdata_status = inspect_xtdata(args, port_rows)
    print_xtdata_summary(xtdata_status)

    account_status = inspect_readonly_account_capabilities(args)
    print_readonly_account_summary(account_status)

    print_conclusion(process_rows, port_rows, component_rows, xtdata_status, account_status)
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="QMT 本地只读诊断，不调用交易接口")
    parser.add_argument("--code", default=DEFAULT_CODE, help="用于快照/订阅测试的股票代码，默认 300059.SZ")
    parser.add_argument("--qmt-bin", default=DEFAULT_QMT_BIN, help="QMT bin.x64 路径，仅用于显示参考")
    parser.add_argument("--qmt-root", default=str(DEFAULT_QMT_ROOT), help="QMT 安装根目录，仅用于只读路径诊断")
    parser.add_argument("--qmt-port", type=int, default=0, help="优先测试的本地 xtdata 端口，例如 58610")
    parser.add_argument("--skip-xtdata", action="store_true", help="只检查进程和端口，不导入 xtquant.xtdata")
    parser.add_argument("--subscribe-test", action="store_true", help="额外做一次短 tick 订阅测试；默认不做")
    parser.add_argument("--seconds", type=int, default=3, help="订阅测试等待秒数，默认 3")
    return parser.parse_args()


def inspect_processes():
    # type: () -> List[Dict[str, str]]
    wanted = dict((name.lower(), name) for name in QMT_PROCESS_NAMES)
    rows = []
    tasklist = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tasklist.exe")
    command = [tasklist if os.path.exists(tasklist) else "tasklist", "/FO", "CSV"]
    try:
        output = subprocess.check_output(command, stderr=subprocess.STDOUT)
        text = output.decode("gbk", errors="replace")
    except Exception as exc:
        return inspect_processes_with_powershell(wanted, str(exc))

    reader = csv.DictReader(io.StringIO(text))
    for item in reader:
        image = str(item.get("Image Name") or "").strip()
        canonical = wanted.get(image.lower())
        if not canonical:
            continue
        rows.append(
            {
                "name": canonical,
                "pid": str(item.get("PID") or "").strip(),
                "status": "running",
                "detail": "",
            }
        )
    return rows


def inspect_processes_with_powershell(wanted, first_error):
    # type: (Dict[str, str], str) -> List[Dict[str, str]]
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-Process | Select-Object ProcessName,Id | ConvertTo-Csv -NoTypeInformation",
    ]
    try:
        output = subprocess.check_output(command, stderr=subprocess.STDOUT)
        text = output.decode("utf-8", errors="replace")
    except Exception as exc:
        return [{"name": "process-check", "pid": "", "status": "error", "detail": "{}; {}".format(first_error, exc)}]

    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for item in reader:
        process_name = str(item.get("ProcessName") or "").strip()
        image = process_name if process_name.lower().endswith(".exe") else "{}.exe".format(process_name)
        canonical = wanted.get(image.lower())
        if not canonical:
            continue
        rows.append({
            "name": canonical,
            "pid": str(item.get("Id") or "").strip(),
            "status": "running",
            "detail": "tasklist unavailable; used PowerShell Get-Process fallback",
        })
    return rows


def inspect_ports(preferred_port):
    # type: (int) -> List[Dict[str, Any]]
    rows = []
    for port in candidate_qmt_ports(preferred_port):
        rows.append(
            {
                "port": port,
                "open": local_port_is_open(port),
                "role": port_role(port),
            }
        )
    return rows


def inspect_broker_activity_components(args):
    # type: (argparse.Namespace) -> List[Dict[str, Any]]
    root = Path(str(args.qmt_root or DEFAULT_QMT_ROOT))
    bin_path = root / "bin.x64"
    rows = []
    for filename, role in BROKER_ACTIVITY_COMPONENTS:
        path = bin_path / filename
        row = {
            "name": filename,
            "path": str(path),
            "exists": path.exists(),
            "role": role,
            "size": 0,
            "modified": "",
        }  # type: Dict[str, Any]
        if path.exists():
            try:
                stat = path.stat()
                row["size"] = int(stat.st_size)
                row["modified"] = str(stat.st_mtime)
            except Exception:
                pass
        rows.append(row)
    return rows


def inspect_xtdata(args, port_rows):
    # type: (argparse.Namespace, List[Dict[str, Any]]) -> Dict[str, Any]
    status = {
        "skipped": bool(args.skip_xtdata),
        "import_ok": False,
        "import_error": "",
        "snapshot_ok": False,
        "snapshot_port": 0,
        "snapshot_message": "",
        "subscribe_ok": False,
        "subscribe_port": 0,
        "subscribe_result": None,
        "subscribe_message": "",
    }  # type: Dict[str, Any]
    if args.skip_xtdata:
        return status

    try:
        from xtquant import xtdata  # type: ignore
        status["import_ok"] = True
    except Exception as exc:
        status["import_error"] = str(exc)
        return status

    open_ports = [int(row["port"]) for row in port_rows if row.get("open")]
    if args.qmt_port and args.qmt_port not in open_ports:
        open_ports.insert(0, args.qmt_port)

    status.update(run_snapshot_probe(xtdata, args.code, open_ports))
    if args.subscribe_test:
        status.update(run_subscribe_probe(xtdata, args.code, open_ports, args.seconds))
    return status


def inspect_readonly_account_capabilities(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    status = {
        "import_ok": False,
        "import_error": "",
        "read_methods": {},
        "execution_method_count": 0,
        "history_order_trade_methods": [],
        "orders_scope": "",
        "trades_scope": "",
        "userdata_candidates": [],
        "safe_note": (
            "本检查只导入类、检查方法名和本地路径；不创建 XtQuantTrader 连接，"
            "不 query_account_infos，不读取资金/持仓/委托/成交。"
        ),
    }  # type: Dict[str, Any]

    try:
        from xtquant.xttrader import XtQuantTrader  # type: ignore
        status["import_ok"] = True
    except Exception as exc:
        status["import_error"] = str(exc)
        status["userdata_candidates"] = inspect_userdata_candidates(args)
        return status

    method_names = [name for name in dir(XtQuantTrader) if not name.startswith("_")]
    status["read_methods"] = dict((name, hasattr(XtQuantTrader, name)) for name in READONLY_ACCOUNT_METHODS)
    status["execution_method_count"] = len([
        name for name in method_names
        if name.lower().startswith(("order", "cancel"))
    ])
    status["history_order_trade_methods"] = [
        name for name in method_names
        if contains_history_token(name) and ("order" in name.lower() or "trade" in name.lower())
    ]
    status["orders_scope"] = infer_method_scope(XtQuantTrader, "query_stock_orders")
    status["trades_scope"] = infer_method_scope(XtQuantTrader, "query_stock_trades")
    status["userdata_candidates"] = inspect_userdata_candidates(args)
    return status


def infer_method_scope(cls, name):
    # type: (Any, str) -> str
    method = getattr(cls, name, None)
    if method is None:
        return "missing"
    text = ""
    try:
        text = inspect.getdoc(method) or ""
    except Exception:
        text = ""
    if not text:
        try:
            text = inspect.getsource(method)
        except Exception:
            text = ""
    compact = " ".join(str(text or "").split())
    if "当日" in compact:
        return "current_day"
    if contains_history_token(compact):
        return "historical_or_range"
    return "unknown"


def contains_history_token(text):
    # type: (str) -> bool
    lower = str(text or "").lower()
    return "history" in lower or "histor" in lower or "历史" in lower


def inspect_userdata_candidates(args):
    # type: (argparse.Namespace) -> List[Dict[str, Any]]
    root = Path(str(args.qmt_root or DEFAULT_QMT_ROOT))
    candidates = []
    seen = set()
    for path in [root / "userdata_mini", root / "userdata"]:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(inspect_userdata_path(path))
    return candidates


def inspect_userdata_path(path):
    # type: (Path) -> Dict[str, Any]
    users_path = path / "users"
    user_dirs = []
    if users_path.exists():
        try:
            for child in sorted(users_path.iterdir()):
                if child.is_dir():
                    user_dirs.append({
                        "name_masked": mask_account_like(child.name),
                        "has_xt_trade_data": (child / "XtTradeData").exists(),
                        "has_account_info": (child / "accountInfo.ini").exists(),
                    })
        except Exception:
            user_dirs = []
    return {
        "path": str(path),
        "exists": path.exists(),
        "users_dir_exists": users_path.exists(),
        "user_count": len(user_dirs),
        "users": user_dirs[:5],
    }


def mask_account_like(value):
    # type: (Any) -> str
    text = str(value or "")
    if len(text) <= 4:
        return "*" * len(text)
    return "{}{}".format("*" * (len(text) - 4), text[-4:])


def run_snapshot_probe(xtdata, code, ports):
    # type: (Any, str, List[int]) -> Dict[str, Any]
    if not hasattr(xtdata, "get_full_tick"):
        return {"snapshot_ok": False, "snapshot_message": "当前 xtdata 没有 get_full_tick。"}

    last_error = ""  # type: str
    for port in ports or [0]:
        try:
            if port:
                connect_xtdata_port(xtdata, port)
            result = xtdata.get_full_tick([code])
            if isinstance(result, dict) and result:
                item = result.get(code) or next(iter(result.values()))
                price = latest_price_from_snapshot(item)
                return {
                    "snapshot_ok": True,
                    "snapshot_port": port,
                    "snapshot_message": "读取到 {} 快照{}。".format(code, "，价格 {}".format(price) if price else ""),
                }
            last_error = "get_full_tick 返回空结果"
        except Exception as exc:
            last_error = str(exc)

    return {
        "snapshot_ok": False,
        "snapshot_message": last_error or "没有可用快照结果；非交易时间或行情源异常时可能出现。",
    }


def run_subscribe_probe(xtdata, code, ports, seconds):
    # type: (Any, str, List[int], int) -> Dict[str, Any]
    if not hasattr(xtdata, "subscribe_quote"):
        return {"subscribe_ok": False, "subscribe_message": "当前 xtdata 没有 subscribe_quote。"}

    received = []  # type: List[Any]

    def on_tick(data):
        # type: (Any) -> None
        received.append(data)

    last_error = ""  # type: str
    for port in ports or [0]:
        try:
            if port:
                connect_xtdata_port(xtdata, port)
            subscribe_result = try_subscribe(xtdata, code, on_tick)
            validate_subscribe_result(subscribe_result)
            wait_seconds(seconds)
            unsubscribe_safely(xtdata, subscribe_result)
            return {
                "subscribe_ok": True,
                "subscribe_port": port,
                "subscribe_result": subscribe_result,
                "subscribe_callback_count": len(received),
                "subscribe_message": "订阅请求成功；{} 秒内收到 {} 次回调。".format(max(0, seconds), len(received)),
            }
        except Exception as exc:
            last_error = str(exc)

    return {"subscribe_ok": False, "subscribe_message": last_error or "订阅测试失败。"}


def try_subscribe(xtdata, code, callback):
    # type: (Any, str, Any) -> Any
    last_error = None  # type: Optional[Exception]
    for attempt in build_subscribe_attempts(xtdata, code, callback):
        try:
            return attempt()
        except TypeError as exc:
            last_error = exc
            continue
    raise RuntimeError("subscribe_quote 调用失败：{}".format(last_error))


def wait_seconds(seconds):
    # type: (int) -> None
    import time

    end_at = time.time() + max(0, seconds)
    while time.time() < end_at:
        time.sleep(0.2)


def unsubscribe_safely(xtdata, subscribe_result):
    # type: (Any, Any) -> None
    if subscribe_result is not None and hasattr(xtdata, "unsubscribe_quote"):
        try:
            xtdata.unsubscribe_quote(subscribe_result)
        except Exception:
            pass


def latest_price_from_snapshot(item):
    # type: (Any) -> str
    if not isinstance(item, dict):
        return ""
    for key in ("lastPrice", "last_price", "latest_price", "price", "last", "now", "close"):
        value = item.get(key)
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            return "{:.3f}".format(number)
    return ""


def print_process_summary(rows):
    # type: (List[Dict[str, str]]) -> None
    print("进程检查：")
    if not rows:
        print("  - 未发现常见 QMT/MiniQMT 相关进程。")
    else:
        for row in rows:
            print("  - {name}: {status}{pid}".format(name=row["name"], status=row["status"], pid=" / PID {}".format(row["pid"]) if row.get("pid") else ""))
    print()


def print_port_summary(rows):
    # type: (List[Dict[str, Any]]) -> None
    print("本地端口检查：")
    for row in rows:
        print("  - {port}: {state} / {role}".format(port=row["port"], state="open" if row["open"] else "closed", role=row["role"]))
    print()


def print_broker_component_summary(rows):
    # type: (List[Dict[str, Any]]) -> None
    print("broker/account local component check (no start, no connect):")
    if not rows:
        print("  - no component rows")
    for row in rows:
        print("  - {name}: {state} / {role}".format(
            name=row.get("name") or "--",
            state="exists" if row.get("exists") else "missing",
            role=row.get("role") or "--",
        ))
    print()


def print_xtdata_summary(status):
    # type: (Dict[str, Any]) -> None
    print("xtdata 行情接口检查：")
    if status.get("skipped"):
        print("  - 已跳过 xtdata 导入/快照测试。")
        print()
        return
    if not status.get("import_ok"):
        print("  - xtquant.xtdata: 不可用 / {}".format(status.get("import_error") or "import 失败"))
        print()
        return
    print("  - xtquant.xtdata: 可导入")
    print("  - 快照测试: {state}{port} / {msg}".format(
        state="通过" if status.get("snapshot_ok") else "未通过",
        port=" / 端口 {}".format(status.get("snapshot_port")) if status.get("snapshot_port") else "",
        msg=status.get("snapshot_message") or "--",
    ))
    if status.get("subscribe_message"):
        print("  - 订阅测试: {state}{port} / {msg}".format(
            state="通过" if status.get("subscribe_ok") else "未通过",
            port=" / 端口 {}".format(status.get("subscribe_port")) if status.get("subscribe_port") else "",
            msg=status.get("subscribe_message") or "--",
        ))
    else:
        print("  - 订阅测试: 未执行（需要时加 --subscribe-test）")
    print()


def print_readonly_account_summary(status):
    # type: (Dict[str, Any]) -> None
    print("xttrader 只读账户/活动能力检查（不连接账户）：")
    print("  - 安全说明：{}".format(status.get("safe_note") or "只做本地能力检查。"))
    if not status.get("import_ok"):
        print("  - xtquant.xttrader: 不可用 / {}".format(status.get("import_error") or "import 失败"))
    else:
        print("  - xtquant.xttrader: 可导入")
        read_methods = status.get("read_methods") if isinstance(status.get("read_methods"), dict) else {}
        missing_read = [name for name, ok in read_methods.items() if not ok]
        print("  - 只读查询方法: {}".format("齐全" if not missing_read else "缺少 {}".format(", ".join(missing_read))))
        print("  - 当日委托方法范围: {}".format(scope_label(status.get("orders_scope"))))
        print("  - 当日成交方法范围: {}".format(scope_label(status.get("trades_scope"))))
        history_methods = status.get("history_order_trade_methods") or []
        if history_methods:
            print("  - 历史委托/成交候选方法: {}".format(", ".join(history_methods[:8])))
        else:
            print("  - 历史委托/成交候选方法: 未在当前官方 xttrader 类中发现；历史证据需要靠每日只读快照归档累计。")
        execution_count = int(status.get("execution_method_count") or 0)
        if execution_count:
            print("  - 官方包存在执行类方法 {} 个；本项目不列出、不封装、不调用这些能力。".format(execution_count))

    print("  - userdata 候选路径：")
    for item in status.get("userdata_candidates") or []:
        print("    * {path}: {state}，users={count}".format(
            path=item.get("path"),
            state="exists" if item.get("exists") else "missing",
            count=item.get("user_count") or 0,
        ))
        for user in item.get("users") or []:
            print("      - user {} / XtTradeData={} / accountInfo.ini={}".format(
                user.get("name_masked") or "--",
                bool(user.get("has_xt_trade_data")),
                bool(user.get("has_account_info")),
            ))
    print()


def scope_label(scope):
    # type: (Any) -> str
    text = str(scope or "")
    if text == "current_day":
        return "当前官方注释/源码显示为当日范围"
    if text == "historical_or_range":
        return "可能支持历史/区间，请进一步人工核对官方文档"
    if text == "missing":
        return "方法缺失"
    return "未能从注释判断"


def print_conclusion(process_rows, port_rows, component_rows, xtdata_status, account_status):
    # type: (List[Dict[str, str]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]) -> None
    process_error = any(row.get("status") == "error" for row in process_rows)
    process_names = set(str(row.get("name") or "").lower() for row in process_rows)
    open_ports = set(int(row.get("port")) for row in port_rows if row.get("open"))
    component_names = dict((str(row.get("name") or "").lower(), row) for row in component_rows)
    minibroker_component_exists = bool((component_names.get("minibroker.exe") or {}).get("exists"))
    print("结论：")

    if 58610 in open_ports or xtdata_status.get("snapshot_ok") or xtdata_status.get("subscribe_ok"):
        print("  - 行情服务：看起来可用。58610/miniquote 是当前项目优先使用的 xtdata 行情通道。")
    elif 58600 in open_ports:
        print("  - 行情服务：只看到 58600 开着；它更像完整 QMT 客户端服务，未必能用于 xtdata 行情订阅。")
    else:
        print("  - 行情服务：未看到常用本地行情端口。请确认 QMT/MiniQMT 已启动，必要时运行 .\\start_qmt_mini.ps1。")

    if process_error:
        print("  - 持仓/活动读取：进程检查失败，不能仅凭本次诊断判断 minibroker 是否存在。请结合 .\\run_activity_probe.ps1 的只读连接结果。")
    elif "minibroker.exe" in process_names:
        print("  - 持仓读取：minibroker.exe 正在运行，但是否有只读账号查询权限仍需用 positions_probe 单独确认。")
    elif minibroker_component_exists:
        print("  - 持仓/活动读取：minibroker.exe 组件存在于 bin.x64，但当前未运行；这更像 QMT 登录/权限/服务未拉起，而不是安装文件缺失。")
    else:
        print("  - 持仓/活动读取：未看到 minibroker.exe 进程，也未在默认 bin.x64 中确认该组件；请检查 QMT 安装完整性。")

    if "XtMiniQmt.exe" in process_names and "miniquote.exe" in process_names:
        print("  - MiniQMT：后台进程和行情进程都在；MiniQMT 登录权限提示不等同于行情服务不可用。")
    elif "miniquote.exe" in process_names:
        print("  - MiniQMT：miniquote.exe 在，行情路径可能可用；UI 登录/交易权限仍是另一件事。")

    if account_status.get("import_ok"):
        history_methods = account_status.get("history_order_trade_methods") or []
        if not history_methods:
            print("  - 委托/成交历史：当前官方 xttrader 暴露的是当日委托/当日成交只读查询；项目需要每天归档快照来形成历史样本。")

    print("  - 安全边界：本诊断没有调用任何下单、撤单、批量、文件单或账户密码相关能力。")


def port_role(port):
    # type: (int) -> str
    if port == 58610:
        return "MiniQMT/miniquote xtdata 行情服务优先端口"
    if port == 58600:
        return "完整 QMT 客户端本地服务；本项目曾观察到订阅返回 -2"
    return "候选 xtdata 本地服务端口"


if __name__ == "__main__":
    sys.exit(main())
