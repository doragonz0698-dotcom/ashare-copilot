import argparse
import io
import json
import random
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml
from rich.console import Console
from rich.table import Table

from time_utils import china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_USERDATA = Path(r"D:\DFZQxtqmt_client_real_win64\userdata_mini")
DEFAULT_EXPORT = PROJECT_DIR / "holdings_snapshot.yaml"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    console = Console(legacy_windows=False)

    if not args.confirm_read_account:
        console.print("[bold yellow]这是只读持仓探针，但会读取本地 QMT 会话中的账户/持仓信息。[/bold yellow]")
        console.print("如果确认要读取，请重新运行并添加：")
        console.print("[bold]--confirm-read-account[/bold]")
        return 2

    try:
        trader, account_cls = import_qmt_trader()
    except RuntimeError as exc:
        console.print("[bold red]{}[/bold red]".format(exc))
        return 3

    userdata = Path(args.userdata)
    if not userdata.exists():
        console.print("[bold red]MiniQMT userdata 路径不存在：{}[/bold red]".format(userdata))
        return 3

    xt_trader = None
    try:
        xt_trader = create_trader(trader, userdata)
        connect_result = xt_trader.connect()
        if connect_result != 0:
            console.print("[bold red]连接 QMT 账户查询服务失败，返回码：{}[/bold red]".format(connect_result))
            console.print("QMT 客户端可能已经登录；此返回码表示 Python XtTrader 本地账户查询通道没有连上。")
            console.print("请检查 minibroker/BrokerProxy 或券商侧只读账户查询权限；行情端口可用并不代表账户查询通道可用。")
            return 4

        accounts = list(xt_trader.query_account_infos() or [])
        if not accounts:
            console.print("[bold red]没有查询到账户列表。[/bold red]")
            return 4

        if args.list_accounts:
            print_accounts(console, accounts)
            if not args.account_id and args.account_index <= 0:
                return 0

        account_id = args.account_id or account_id_from_index(accounts, args.account_index)
        if not account_id:
            console.print("[bold red]请用 --list-accounts 查看账户后，指定 --account-index N 或 --account-id。[/bold red]")
            return 2

        account = account_cls(account_id, args.account_type)
        asset = xt_trader.query_stock_asset(account)
        positions = list(xt_trader.query_stock_positions(account) or [])
        snapshot = build_snapshot(account_id, args.account_type, asset, positions)

        print_snapshot(console, snapshot)

        if args.export:
            export_path = Path(args.export)
            write_snapshot(export_path, snapshot)
            console.print("[dim]已导出只读持仓快照：{}[/dim]".format(export_path.resolve()))

        return 0
    except KeyboardInterrupt:
        console.print("\n[bold cyan]已取消持仓探测。[/bold cyan]")
        return 130
    except Exception as exc:
        console.print("[bold red]持仓探测失败：{}[/bold red]".format(exc))
        return 5
    finally:
        if xt_trader is not None:
            try:
                xt_trader.stop()
            except Exception:
                pass


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot QMT 只读持仓探针")
    parser.add_argument("--confirm-read-account", action="store_true", help="确认读取本地 QMT 账户/持仓信息")
    parser.add_argument("--userdata", default=str(DEFAULT_USERDATA), help="MiniQMT userdata 路径")
    parser.add_argument("--list-accounts", action="store_true", help="列出可查询账户，账号只做遮罩显示")
    parser.add_argument("--account-index", type=int, default=1, help="使用第几个账户，默认 1")
    parser.add_argument("--account-id", default="", help="显式指定账号；不会写入导出文件")
    parser.add_argument("--account-type", default="STOCK", help="账号类型，默认 STOCK")
    parser.add_argument("--export", nargs="?", const=str(DEFAULT_EXPORT), default="", help="导出持仓快照 YAML，不保存账号全号")
    return parser.parse_args()


def import_qmt_trader():
    # type: () -> Any
    try:
        from xtquant.xttrader import XtQuantTrader
        from xtquant.xttype import StockAccount
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境无法导入 QMT 官方 xtquant.xttrader：{}".format(exc))
    return XtQuantTrader, StockAccount


def create_trader(trader_cls, userdata):
    # type: (Any, Path) -> Any
    session_id = int(time.time()) % 1000000 + random.randint(1, 999)
    xt_trader = trader_cls(str(userdata), session_id)
    xt_trader.start()
    return xt_trader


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
    market_value = _number(getattr(asset, "market_value", 0)) if asset is not None else sum(item["market_value"] for item in items)

    return {
        "timestamp": china_now_text(),
        "account_id_masked": mask_account(account_id),
        "account_type": account_type.upper(),
        "asset": {
            "cash": round(cash, 2),
            "market_value": round(market_value, 2),
            "total_asset": round(total_asset, 2),
        },
        "positions": items,
    }


def print_accounts(console, accounts):
    # type: (Console, List[Any]) -> None
    table = Table(title="QMT 账户列表（已遮罩）")
    table.add_column("序号", justify="right")
    table.add_column("账号")
    table.add_column("类型")
    for idx, account in enumerate(accounts, start=1):
        account_id = str(getattr(account, "account_id", "") or "")
        account_type = str(getattr(account, "account_type", "") or "")
        table.add_row(str(idx), mask_account(account_id), account_type)
    console.print(table)


def print_snapshot(console, snapshot):
    # type: (Console, Dict[str, Any]) -> None
    asset = snapshot["asset"]
    console.print(
        "[bold cyan]持仓快照[/bold cyan] {} 现金 {:.2f} / 持仓市值 {:.2f} / 总资产 {:.2f}".format(
            snapshot["account_id_masked"],
            asset["cash"],
            asset["market_value"],
            asset["total_asset"],
        )
    )

    table = Table(title="当前持仓（只读）")
    table.add_column("代码")
    table.add_column("持仓", justify="right")
    table.add_column("可用", justify="right")
    table.add_column("成本", justify="right")
    table.add_column("市值", justify="right")
    table.add_column("冻结", justify="right")
    for item in snapshot["positions"]:
        table.add_row(
            item["code"],
            str(item["position"]),
            str(item["available_position"]),
            "{:.3f}".format(item["cost_price"]),
            "{:.2f}".format(item["market_value"]),
            str(item["frozen_position"]),
        )
    console.print(table)


def write_snapshot(path, snapshot):
    # type: (Path, Dict[str, Any]) -> None
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(snapshot, file, allow_unicode=True, sort_keys=False)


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


def configure_output_encoding():
    # type: () -> None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass

        buffer = getattr(stream, "buffer", None)
        if buffer is not None:
            try:
                setattr(
                    sys,
                    name,
                    io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True),
                )
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
