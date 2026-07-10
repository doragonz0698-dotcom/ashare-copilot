import argparse
import csv
import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml
from rich.console import Console
from rich.table import Table

from time_utils import china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "holdings_snapshot.yaml"
TEMPLATE_HEADERS = [
    "code",
    "name",
    "position",
    "available_position",
    "cost_price",
    "market_value",
    "frozen_position",
]
TEMPLATE_ROWS = [
    ["300059.SZ", "东方财富", "1000", "1000", "21.00", "21450.00", "0"],
    ["002384.SZ", "东山精密", "500", "500", "25.20", "12950.00", "0"],
    ["600338.SH", "西藏珠峰", "800", "800", "12.80", "10000.00", "0"],
]

CODE_FIELDS = ("code", "stock_code", "symbol", "security_code", "证券代码", "股票代码", "代码", "合约代码", "证券编号")
NAME_FIELDS = ("name", "stock_name", "security_name", "证券名称", "股票名称", "名称", "合约名称")
POSITION_FIELDS = (
    "position",
    "volume",
    "shares",
    "balance",
    "current_amount",
    "持仓",
    "持仓数量",
    "当前持仓",
    "证券数量",
    "股份余额",
    "股票余额",
    "总持仓",
    "实际数量",
    "库存数量",
    "余额",
)
AVAILABLE_FIELDS = (
    "available_position",
    "available",
    "can_use_volume",
    "sellable",
    "可用",
    "可用数量",
    "可用股份",
    "可用余额",
    "可卖数量",
    "可卖股数",
    "可用持仓",
)
COST_FIELDS = (
    "cost_price",
    "cost",
    "open_price",
    "avg_cost",
    "成本价",
    "成本",
    "持仓成本价",
    "买入均价",
    "成本均价",
    "摊薄成本价",
    "参考成本价",
)
MARKET_VALUE_FIELDS = (
    "market_value",
    "value",
    "市值",
    "持仓市值",
    "证券市值",
    "股票市值",
    "最新市值",
    "参考市值",
    "当前市值",
)
FROZEN_FIELDS = (
    "frozen_position",
    "frozen",
    "frozen_volume",
    "冻结",
    "冻结数量",
    "冻结股份",
    "冻结股数",
    "不可用数量",
    "冻结余额",
)
PRICE_FIELDS = ("price", "latest_price", "last_price", "最新价", "现价", "当前价", "市价", "参考价")


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    console = Console(legacy_windows=False)

    if args.print_template or args.write_template:
        text = template_csv_text()
        if args.write_template:
            output_template = Path(args.write_template)
            output_template.parent.mkdir(parents=True, exist_ok=True)
            output_template.write_text(text, encoding="utf-8-sig")
            console.print("[bold cyan]已写入持仓导入模板：{}[/bold cyan]".format(output_template.resolve()))
        if args.print_template:
            console.print(text.rstrip())
        return 0

    if not args.input:
        console.print("[bold red]请提供 --input，或使用 --print-template / --write-template 生成模板。[/bold red]")
        return 2

    input_path = Path(args.input)
    if not input_path.exists() or not input_path.is_file():
        console.print("[bold red]CSV 文件不存在：{}[/bold red]".format(input_path))
        return 2

    try:
        rows = read_csv_rows(input_path, args.encoding, args.delimiter)
        snapshot = build_snapshot_from_rows(
            rows=rows,
            cash=args.cash,
            total_asset=args.total_asset,
            account_label=args.account_label,
            account_type=args.account_type,
            input_path=input_path,
        )
    except Exception as exc:
        console.print("[bold red]导入失败：{}[/bold red]".format(exc))
        return 3

    print_snapshot(console, snapshot)
    output_path = Path(args.output)
    if args.dry_run:
        console.print("[dim]Dry run：未写入文件。[/dim]")
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(snapshot, file, allow_unicode=True, sort_keys=False)
    console.print("[bold cyan]已写入本地持仓快照：{}[/bold cyan]".format(output_path.resolve()))
    console.print("[dim]该文件只供 AShare Copilot 本地读取，不包含完整账号，不会触发任何交易。[/dim]")
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 手动持仓 CSV 导入")
    parser.add_argument("--input", default="", help="本地持仓 CSV 文件路径")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 holdings_snapshot.yaml 路径")
    parser.add_argument("--cash", type=float, default=0.0, help="现金余额，可选")
    parser.add_argument("--total-asset", type=float, default=0.0, help="总资产，可选；不填则按现金+持仓市值估算")
    parser.add_argument("--account-label", default="manual_csv", help="快照标签；不要填写完整资金账号")
    parser.add_argument("--account-type", default="STOCK", help="账号类型标签，默认 STOCK")
    parser.add_argument("--encoding", default="utf-8-sig", help="CSV 编码，默认 utf-8-sig；券商导出可尝试 gbk")
    parser.add_argument("--delimiter", default="", help="CSV 分隔符；默认自动识别")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写入文件")
    parser.add_argument("--print-template", action="store_true", help="在终端打印本地持仓导入 CSV 模板")
    parser.add_argument("--write-template", default="", help="写出本地持仓导入 CSV 模板到指定路径")
    return parser.parse_args()


def template_csv_text():
    # type: () -> str
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(TEMPLATE_HEADERS)
    for row in TEMPLATE_ROWS:
        writer.writerow(row)
    return buffer.getvalue()


def read_csv_rows(path, encoding, delimiter):
    # type: (Path, str, str) -> List[Dict[str, str]]
    text = path.read_text(encoding=encoding)
    return parse_holdings_table_text(text, delimiter)


def parse_holdings_table_text(text, delimiter=""):
    # type: (str, str) -> List[Dict[str, str]]
    if not str(text or "").strip():
        raise ValueError("CSV 内容为空")
    rows = parse_delimited_rows(text, delimiter)
    if rows and rows_have_required_fields(rows):
        return rows
    fallback_rows = parse_split_table_rows(text)
    if fallback_rows:
        return fallback_rows
    if rows:
        return rows
    raise ValueError("CSV 缺少表头")


def parse_delimited_rows(text, delimiter=""):
    # type: (str, str) -> List[Dict[str, str]]
    if delimiter:
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    else:
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        except Exception:
            dialect = csv.excel
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        return []
    if not fieldnames_have_required_fields(reader.fieldnames) and cells_look_like_position_row(reader.fieldnames):
        return []
    return [normalize_row_keys(row) for row in reader]


def parse_split_table_rows(text):
    # type: (str) -> List[Dict[str, str]]
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return []
    first_cells = split_table_line(lines[0])
    if len(first_cells) < 2:
        return []

    data_lines = lines[1:]
    if cells_look_like_position_row(first_cells):
        headers = positional_headers(first_cells)
        data_lines = lines
    else:
        headers = first_cells
        if not fieldnames_have_required_fields(headers):
            return []

    rows = []
    for line in data_lines:
        cells = split_table_line(line)
        if len(cells) < 2:
            continue
        if len(cells) < len(headers):
            cells = cells + [""] * (len(headers) - len(cells))
        row = {}
        for index, header in enumerate(headers):
            row[header] = cells[index] if index < len(cells) else ""
        rows.append(normalize_row_keys(row))
    return rows


def split_table_line(line):
    # type: (str) -> List[str]
    text = str(line or "").strip()
    if "\t" in text:
        return [cell.strip() for cell in text.split("\t")]
    cells = [cell.strip() for cell in re.split(r"\s{2,}", text) if cell.strip()]
    if len(cells) <= 1:
        cells = [cell.strip() for cell in re.split(r"\s+", text) if cell.strip()]
    return cells


def rows_have_required_fields(rows):
    # type: (List[Dict[str, str]]) -> bool
    if not rows:
        return False
    return row_has_any_field(rows[0], CODE_FIELDS) and row_has_any_field(rows[0], POSITION_FIELDS)


def row_has_any_field(row, names):
    # type: (Dict[str, str], Iterable[str]) -> bool
    normalized = set(normalize_field_key(key) for key in row.keys())
    return any(normalize_field_key(name) in normalized for name in names)


def fieldnames_have_required_fields(fieldnames):
    # type: (Iterable[Any]) -> bool
    normalized = set(normalize_field_key(key) for key in fieldnames)
    code_names = set(normalize_field_key(name) for name in CODE_FIELDS)
    position_names = set(normalize_field_key(name) for name in POSITION_FIELDS)
    return bool(normalized & code_names) and bool(normalized & position_names)


def cells_look_like_position_row(cells):
    # type: (Iterable[Any]) -> bool
    values = [str(cell or "").strip() for cell in cells]
    if not values:
        return False
    code_index = first_code_index(values)
    if code_index < 0:
        return False
    return any(number(value) > 0 for index, value in enumerate(values) if index != code_index)


def first_code_index(cells):
    # type: (List[str]) -> int
    for index, value in enumerate(cells[:3]):
        if normalize_code(value):
            return index
    return -1


def positional_headers(cells):
    # type: (List[str]) -> List[str]
    code_index = first_code_index(cells)
    if code_index == 1:
        return ["name", "code", "position", "available_position", "cost_price", "market_value", "frozen_position", "price"]
    return ["code", "name", "position", "available_position", "cost_price", "market_value", "frozen_position", "price"]


def normalize_row_keys(row):
    # type: (Dict[str, Any]) -> Dict[str, str]
    result = {}
    for key, value in row.items():
        clean_key = str(key or "").strip().lstrip("\ufeff")
        result[clean_key] = "" if value is None else str(value).strip()
    return result


def build_snapshot_from_rows(rows, cash, total_asset, account_label, account_type, input_path):
    # type: (Iterable[Dict[str, str]], float, float, str, str, Path) -> Dict[str, Any]
    positions = []
    for index, row in enumerate(rows, start=2):
        code = normalize_code(pick(row, CODE_FIELDS))
        if not code:
            continue
        position = int(max(0.0, number(pick(row, POSITION_FIELDS))))
        if position <= 0:
            continue
        frozen = int(max(0.0, number(pick(row, FROZEN_FIELDS))))
        available = pick(row, AVAILABLE_FIELDS)
        available_position = int(max(0.0, number(available))) if available != "" else max(0, position - frozen)
        cost_price = number(pick(row, COST_FIELDS))
        market_value = number(pick(row, MARKET_VALUE_FIELDS))
        latest_price = number(pick(row, PRICE_FIELDS))
        if market_value <= 0 and latest_price > 0:
            market_value = latest_price * position

        positions.append(
            {
                "code": code,
                "name": pick(row, NAME_FIELDS),
                "position": position,
                "available_position": available_position,
                "cost_price": round(cost_price, 4),
                "market_value": round(market_value, 2),
                "frozen_position": frozen,
            }
        )

    if not positions:
        raise ValueError("CSV 中没有有效持仓行；请确认代码和持仓数量列")

    market_value_total = sum(item["market_value"] for item in positions)
    cash_value = max(0.0, float(cash or 0.0))
    total_asset_value = float(total_asset or 0.0)
    if total_asset_value <= 0:
        total_asset_value = cash_value + market_value_total

    return {
        "timestamp": china_now_text(),
        "account_id_masked": safe_account_label(account_label),
        "account_type": str(account_type or "STOCK").upper(),
        "source": "manual_csv_import",
        "source_file": input_path.name,
        "asset": {
            "cash": round(cash_value, 2),
            "market_value": round(market_value_total, 2),
            "total_asset": round(total_asset_value, 2),
        },
        "positions": positions,
    }


def pick(row, names):
    # type: (Dict[str, str], Iterable[str]) -> str
    lowered = dict((key.lower(), value) for key, value in row.items())
    normalized = {}
    for key, value in row.items():
        clean_key = normalize_field_key(key)
        if clean_key and clean_key not in normalized:
            normalized[clean_key] = value
    for name in names:
        if name in row and row[name] != "":
            return row[name]
        lowered_name = str(name).lower()
        if lowered_name in lowered and lowered[lowered_name] != "":
            return lowered[lowered_name]
        normalized_name = normalize_field_key(name)
        if normalized_name in normalized and normalized[normalized_name] != "":
            return normalized[normalized_name]
    return ""


def normalize_field_key(value):
    # type: (Any) -> str
    text = str(value or "").strip().lstrip("\ufeff").lower()
    remove_chars = " \t\r\n_-—-/／.。:：()（）[]【】"
    for char in remove_chars:
        text = text.replace(char, "")
    return text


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
    text = compact
    if "." in text:
        left, right = text.split(".", 1)
        if len(left) == 6 and right in ("SH", "SZ", "BJ"):
            return left + "." + right
        if len(right) == 6 and left in ("SH", "SZ", "BJ"):
            return right + "." + left
    digit_match = re.search(r"([0-9]{6})", text)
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
    text = str(value or "").strip()
    if not text:
        return 0.0
    text = text.replace(",", "").replace("，", "")
    text = text.replace("￥", "").replace("元", "").replace("股", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def safe_account_label(value):
    # type: (Any) -> str
    text = str(value or "manual_csv").strip()
    digits = "".join(char for char in text if char.isdigit())
    if text == digits and len(digits) > 4:
        return "{}{}".format("*" * (len(digits) - 4), digits[-4:])
    return text[:40]


def print_snapshot(console, snapshot):
    # type: (Console, Dict[str, Any]) -> None
    asset = snapshot["asset"]
    console.print(
        "[bold cyan]手动持仓快照[/bold cyan] {} 现金 {:.2f} / 持仓市值 {:.2f} / 总资产 {:.2f}".format(
            snapshot["account_id_masked"],
            asset["cash"],
            asset["market_value"],
            asset["total_asset"],
        )
    )
    table = Table(title="导入持仓")
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("持仓", justify="right")
    table.add_column("可用", justify="right")
    table.add_column("成本", justify="right")
    table.add_column("市值", justify="right")
    table.add_column("冻结", justify="right")
    for item in snapshot["positions"]:
        table.add_row(
            item.get("code", ""),
            item.get("name", ""),
            str(item.get("position", 0)),
            str(item.get("available_position", 0)),
            "{:.3f}".format(float(item.get("cost_price", 0))),
            "{:.2f}".format(float(item.get("market_value", 0))),
            str(item.get("frozen_position", 0)),
        )
    console.print(table)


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
