import argparse
import io
import sys
from pathlib import Path
from typing import Any, Dict, List, Union

import yaml
from rich.console import Console

from alerts.console_alert import ConsoleAlert
from analysis.event_engine import EventEngine
from analysis.position_advisor import PositionAdvisor, load_risk_profile
from analysis.signals import is_valid_price
from providers.mock_provider import MockProvider, apply_mock_thresholds
from storage.db import init_db, insert_event
from time_utils import china_now_hms


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_RISK_PROFILE = PROJECT_DIR / "risk_profile.yaml"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    if sys.platform != "win32":
        if not args.mock or args.qmt_port or getattr(args, "live_holdings", False) or getattr(args, "live_activity", False):
            print("QMT retired. Use --mock for simulation or local_research.py for archived bars.")
            return 2
        if Path(args.db).resolve() == DEFAULT_DB.resolve():
            args.db = str(PROJECT_DIR / "tmp" / "mock.sqlite3")
    console = Console(legacy_windows=False)

    try:
        stocks = load_watchlist(args.watchlist)
    except Exception as exc:
        console.print("[bold red]读取 watchlist 失败：{}[/bold red]".format(exc))
        return 2

    if args.mock:
        stocks = apply_mock_thresholds(stocks)
        provider = MockProvider(
            interval_seconds=args.interval,
            max_ticks=args.mock_ticks if args.mock_ticks > 0 else None,
        )
        console.print("[bold cyan]使用 mock 行情模式。[/bold cyan]")
        console.print("[dim]mock 模式会在内存中补齐 0 值成本/止损/目标价，方便测试提醒。[/dim]")
    else:
        try:
            from providers.qmt_xtdata_provider import QmtXtDataProvider
            provider = QmtXtDataProvider(qmt_port=args.qmt_port, run_seconds=args.seconds)
        except RuntimeError as exc:
            console.print("[bold red]{}[/bold red]".format(exc))
            console.print("请先确认 QMT 客户端已手动打开并登录，且当前 Python 环境可使用官方 xtquant。")
            return 3
        console.print("[bold cyan]使用 QMT xtdata 行情模式。[/bold cyan]")
        console.print("[dim]本程序只读取行情，不包含真实交易能力。[/dim]")

    codes = [stock["code"] for stock in stocks]
    stock_by_code = dict((stock["code"], stock) for stock in stocks)
    engine = EventEngine(cooldown_seconds=args.cooldown)
    alert = ConsoleAlert(console)
    advisor = None
    if args.advice:
        try:
            risk_profile = load_risk_profile(args.risk_profile)
        except Exception as exc:
            console.print("[bold red]读取 risk profile 失败：{}[/bold red]".format(exc))
            return 2
        advisor = PositionAdvisor(risk_profile, print_interval_seconds=args.advice_interval)
        console.print(
            "[bold magenta]本地仓位/位置建议已开启。[/bold magenta] "
            "[dim]只做风险预算计算，不下单、不读取账户。[/dim]"
        )
    init_db(args.db)

    console.print("已加载 {} 只自选股，事件数据库：{}".format(len(stocks), Path(args.db).resolve()))
    console.print("AI 分析默认关闭；第一阶段只在本地做规则判断和事件记录。")
    console.print("按 Ctrl+C 退出。\n")

    def on_tick(code, tick):
        # type: (str, Dict[str, Any]) -> None
        normalized_code = str(code).strip().upper()
        stock = stock_by_code.get(normalized_code)
        if not stock:
            console.print("[yellow]收到未在 watchlist 中的行情：{}[/yellow]".format(normalized_code))
            return

        price = tick.get("latest_price")
        now_text = china_now_hms()
        if is_valid_price(price):
            numeric_price = float(price)
            console.print(
                "[dim]{}[/dim] {} {} 最新价 [bold]{:.3f}[/bold]".format(
                    now_text,
                    normalized_code,
                    stock.get("name", ""),
                    numeric_price,
                )
            )
            if advisor:
                advice_line = advisor.maybe_format(stock, numeric_price)
                if advice_line:
                    console.print(advice_line)
        else:
            console.print(
                "[dim]{}[/dim] {} {} [yellow]未解析到有效最新价[/yellow]".format(
                    now_text,
                    normalized_code,
                    stock.get("name", ""),
                )
            )
            return

        for event in engine.process_tick(stock, tick):
            alert.send(event)
            event_id = insert_event(args.db, event)
            console.print("[dim]事件已写入 SQLite，id={}[/dim]".format(event_id))

    try:
        provider.subscribe(codes, on_tick)
    except KeyboardInterrupt:
        console.print("\n[bold cyan]已收到退出指令，监控结束。[/bold cyan]")
        return 0
    except Exception as exc:
        console.print("[bold red]监控运行失败：{}[/bold red]".format(exc))
        if not args.mock:
            console.print("请检查 QMT 是否已启动并登录、行情源是否正常、股票代码格式是否正确。")
        return 4

    console.print("[bold cyan]监控结束。[/bold cyan]")
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="A 股 QMT 本地行情监控器")
    parser.add_argument("--mock", action="store_true", help="使用本地模拟行情，非交易时间也可测试")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="自选股 YAML 路径")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 事件数据库路径")
    parser.add_argument("--cooldown", type=int, default=60, help="同一股票同类事件冷却秒数")
    parser.add_argument("--interval", type=float, default=1.2, help="mock 行情刷新间隔秒数")
    parser.add_argument("--mock-ticks", type=int, default=0, help="mock 模式生成多少轮后退出，0 表示持续运行")
    parser.add_argument("--qmt-port", type=int, default=0, help="显式指定本地 xtdata 行情服务端口，例如 58600")
    parser.add_argument("--seconds", type=int, default=0, help="QMT 实盘行情模式运行多少秒后自动退出，0 表示持续运行")
    parser.add_argument("--advice", action="store_true", help="显示本地报价位置和仓位建议，不触发交易")
    parser.add_argument("--risk-profile", default=str(DEFAULT_RISK_PROFILE), help="风险参数 YAML 路径")
    parser.add_argument("--advice-interval", type=int, default=30, help="同一股票仓位建议打印间隔秒数")
    return parser.parse_args()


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


def load_watchlist(path):
    # type: (Union[str, Path]) -> List[Dict[str, Any]]
    watchlist_path = Path(path)
    if not watchlist_path.exists():
        raise FileNotFoundError("文件不存在：{}".format(watchlist_path))

    with watchlist_path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}

    stocks = data.get("stocks")
    if not isinstance(stocks, list):
        raise ValueError("watchlist.yaml 必须包含 stocks 列表。")

    normalized = []  # type: List[Dict[str, Any]]
    for item in stocks:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code", "")).strip().upper()
        if not code:
            continue
        stock = dict(item)
        stock["code"] = code
        stock["name"] = str(stock.get("name") or code)
        normalized.append(stock)

    if not normalized:
        raise ValueError("watchlist.yaml 中没有有效股票代码。")
    return normalized


if __name__ == "__main__":
    sys.exit(main())
