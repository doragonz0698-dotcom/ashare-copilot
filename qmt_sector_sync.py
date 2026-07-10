import argparse
import io
import socket
import sys
from pathlib import Path
from typing import Any, Iterable, List

import yaml
from rich.console import Console
from rich.table import Table


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_SECTOR_NAME = "AShare Copilot"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    console = Console(legacy_windows=False)

    try:
        from xtquant import xtdata  # type: ignore
    except ImportError as exc:
        console.print("[bold red]无法导入 QMT 官方 xtquant.xtdata：{}[/bold red]".format(exc))
        return 2

    codes = load_codes(args.watchlist, args.codes)
    if not codes:
        console.print("[bold red]没有可同步的股票代码。[/bold red]")
        return 2

    try:
        connect_xtdata(xtdata, args.qmt_port, console)
        existing = get_existing_sector_codes(xtdata, args.sector_name, console)
        merged = merge_codes(existing, codes)
        added = [code for code in codes if code not in set(existing)]

        print_plan(console, args.sector_name, existing, codes, added, merged)

        if not args.apply:
            console.print("[yellow]当前为预览模式，没有写入 QMT。确认后加 --apply 执行。[/yellow]")
            return 0

        if not hasattr(xtdata, "add_sector"):
            console.print("[bold red]当前 xtdata 不提供 add_sector，无法写入 QMT 自选。[/bold red]")
            return 3

        result = xtdata.add_sector(args.sector_name, merged)
        console.print("[bold green]已请求写入 QMT 自定义板块：{}[/bold green]".format(args.sector_name))
        console.print("[dim]xtdata.add_sector 返回：{}[/dim]".format(result))
        console.print("[yellow]注意：这是 xtdata/MiniQMT 自定义板块，不等同于主 QMT 左侧内置“我的自选”列表。[/yellow]")
        return 0
    except Exception as exc:
        console.print("[bold red]同步 QMT 自选失败：{}[/bold red]".format(exc))
        console.print("请确认 QMT/MiniQMT 已启动，miniquote.exe/58610 行情服务可用。")
        return 4


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="同步 AShare Copilot 自选到 xtdata/MiniQMT 自定义板块")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="AShare Copilot watchlist.yaml 路径")
    parser.add_argument("--sector-name", default=DEFAULT_SECTOR_NAME, help="xtdata/MiniQMT 自定义板块名称，默认 AShare Copilot")
    parser.add_argument("--codes", nargs="*", default=[], help="额外指定股票代码，例如 300059.SZ 600000.SH")
    parser.add_argument("--qmt-port", type=int, default=0, help="显式指定本地 xtdata 行情端口，例如 58610")
    parser.add_argument("--apply", action="store_true", help="真正写入 QMT；不加则只预览")
    return parser.parse_args()


def load_codes(watchlist_path, extra_codes):
    # type: (str, Iterable[str]) -> List[str]
    codes = []  # type: List[str]
    path = Path(watchlist_path)
    if path.exists():
        with path.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
        for item in data.get("stocks") or []:
            if isinstance(item, dict):
                code = normalize_code(item.get("code"))
                if code:
                    codes.append(code)

    for code in extra_codes:
        normalized = normalize_code(code)
        if normalized:
            codes.append(normalized)

    return unique_preserve_order(codes)


def normalize_code(value):
    # type: (Any) -> str
    code = str(value or "").strip().upper()
    if not code:
        return ""
    if "." not in code and len(code) == 6:
        if code.startswith(("5", "6", "9")):
            return code + ".SH"
        return code + ".SZ"
    return code


def connect_xtdata(xtdata, preferred_port, console):
    # type: (Any, int, Console) -> None
    if not hasattr(xtdata, "reconnect"):
        return
    last_error = None
    for port in candidate_qmt_ports(preferred_port):
        if port != preferred_port and not local_port_is_open(port):
            continue
        try:
            xtdata.reconnect("localhost", port)
            console.print("[dim]已连接本地 xtdata 行情端口：{}[/dim]".format(port))
            return
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error


def get_existing_sector_codes(xtdata, sector_name, console):
    # type: (Any, str, Console) -> List[str]
    if not hasattr(xtdata, "get_stock_list_in_sector"):
        return []
    try:
        values = xtdata.get_stock_list_in_sector(sector_name) or []
    except Exception as exc:
        console.print("[yellow]读取现有板块失败，将按新板块处理：{}[/yellow]".format(exc))
        return []
    return unique_preserve_order(normalize_code(value) for value in values if normalize_code(value))


def merge_codes(existing, additions):
    # type: (List[str], List[str]) -> List[str]
    return unique_preserve_order(list(existing) + list(additions))


def unique_preserve_order(values):
    # type: (Iterable[str]) -> List[str]
    result = []  # type: List[str]
    seen = set()
    for value in values:
        item = str(value).strip().upper()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def print_plan(console, sector_name, existing, source_codes, added, merged):
    # type: (Console, str, List[str], List[str], List[str], List[str]) -> None
    console.print("[bold cyan]xtdata/MiniQMT 自定义板块同步计划[/bold cyan]")
    console.print("板块：{}".format(sector_name))
    console.print("现有数量：{}，来源数量：{}，新增数量：{}，合并后数量：{}".format(
        len(existing),
        len(source_codes),
        len(added),
        len(merged),
    ))

    table = Table(title="本次新增")
    table.add_column("代码")
    for code in added:
        table.add_row(code)
    if not added:
        table.add_row("无新增，目标板块已包含这些代码")
    console.print(table)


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
    return unique_ints(ports)


def unique_ints(values):
    # type: (Iterable[int]) -> List[int]
    result = []  # type: List[int]
    seen = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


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
