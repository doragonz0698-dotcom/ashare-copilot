import argparse
import csv
import glob
import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import yaml

from activity_refresh_status import write_activity_refresh_status
from providers.qmt_readonly_activity_provider import (
    ORDER_FIELDS,
    TRADE_FIELDS,
    build_activity_snapshot,
    normalize_activity_item,
    normalize_field_key,
    write_activity_snapshot,
)


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_STATUS_FILE = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_EXPORT_DIR = PROJECT_DIR / "qmt_exports"

TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk")
ORDER_FILE_TOKENS = ("委托", "entrust", "order", "orders")
TRADE_FILE_TOKENS = ("成交", "trade", "trades", "deal", "deals", "fill", "fills")


def main():
    configure_output_encoding()
    args = parse_args()
    try:
        order_files, trade_files = resolve_activity_files(args)
        if not order_files and not trade_files:
            raise RuntimeError("未找到 QMT 导出的委托/成交 CSV；请传入 --input-dir，或显式传入 --orders / --trades。")

        orders = read_activity_rows(order_files, ORDER_FIELDS, args.encoding, args.delimiter)
        trades = read_activity_rows(trade_files, TRADE_FIELDS, args.encoding, args.delimiter)
        snapshot = build_activity_snapshot(
            args.account_label,
            args.account_type,
            orders,
            trades,
            source="qmt_gui_csv_export",
            source_details={
                "read_only": True,
                "broker_action": False,
                "queries_qmt_api": False,
                "reads_gui_export_files": True,
                "order_files": compact_file_details(order_files),
                "trade_files": compact_file_details(trade_files),
                "note": "Imported from QMT client GUI data-export CSV files; stale export files mean stale activity evidence.",
            },
        )
    except Exception as exc:
        write_activity_refresh_status(
            "failed",
            str(exc),
            details={
                "refresh_mode": "qmt_gui_csv_export_import",
                "error_type": exc.__class__.__name__,
                "read_only": True,
                "broker_action": False,
            },
            path=args.status_file,
        )
        print("activity import failed: {}".format(exc))
        return 2

    print_snapshot_summary(snapshot, order_files, trade_files)
    archive_path = ""
    if args.dry_run:
        print("dry run: snapshot not written")
        return 0

    output_path = Path(args.output)
    write_activity_snapshot(output_path, snapshot)
    if args.archive:
        archive_path = str(archive_activity_snapshot(Path(args.archive_dir), snapshot))
    write_activity_refresh_status(
        "success",
        "Read-only QMT GUI activity export imported.",
        details={
            "refresh_mode": "qmt_gui_csv_export_import",
            "read_only": True,
            "broker_action": False,
            "queries_qmt_api": False,
            "order_count": len(snapshot.get("orders") or []),
            "trade_count": len(snapshot.get("trades") or []),
            "code_count": len(snapshot.get("summary_by_code") or {}),
            "order_files": compact_file_details(order_files),
            "trade_files": compact_file_details(trade_files),
        },
        export_path=str(output_path),
        archive_path=archive_path,
        path=args.status_file,
    )
    print("wrote activity snapshot: {}".format(output_path.resolve()))
    if archive_path:
        print("archived activity snapshot: {}".format(Path(archive_path).resolve()))
    return 0


def parse_args():
    parser = argparse.ArgumentParser(description="Import read-only QMT GUI exported order/trade CSV files.")
    parser.add_argument("--input-dir", default="", help="QMT 数据导出目录；自动寻找委托/成交 CSV。")
    parser.add_argument("--orders", action="append", default=[], help="委托 CSV 文件或通配符，可重复。")
    parser.add_argument("--trades", action="append", default=[], help="成交 CSV 文件或通配符，可重复。")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 trading_activity_snapshot.yaml。")
    parser.add_argument("--status-file", default=str(DEFAULT_STATUS_FILE), help="活动刷新状态 YAML。")
    parser.add_argument("--archive", action="store_true", help="同时归档到 reports/activity。")
    parser.add_argument("--archive-dir", default=str(DEFAULT_ARCHIVE_DIR), help="活动归档目录。")
    parser.add_argument("--account-label", default="qmt_gui_export", help="本地快照账号标签；如果填完整账号会自动遮蔽。")
    parser.add_argument("--account-type", default="STOCK", help="账号类型标签，默认 STOCK。")
    parser.add_argument("--encoding", default="", help="指定 CSV 编码；默认自动尝试 UTF-8/GB18030/GBK。")
    parser.add_argument("--delimiter", default="", help="指定分隔符；默认自动识别 CSV/TSV。")
    parser.add_argument("--dry-run", action="store_true", help="只解析预览，不写快照。")
    return parser.parse_args()


def resolve_activity_files(args):
    # type: (Any) -> Tuple[List[Path], List[Path]]
    order_files = expand_file_args(args.orders)
    trade_files = expand_file_args(args.trades)
    input_dir = Path(args.input_dir) if args.input_dir else None
    if input_dir:
        if not input_dir.exists() or not input_dir.is_dir():
            if order_files or trade_files:
                return order_files, trade_files
            raise RuntimeError("导出目录不存在：{}".format(input_dir))
        if not order_files:
            candidate = pick_latest_activity_file(input_dir, "order")
            if candidate:
                order_files = [candidate]
        if not trade_files:
            candidate = pick_latest_activity_file(input_dir, "trade")
            if candidate:
                trade_files = [candidate]
    return order_files, trade_files


def expand_file_args(values):
    # type: (Iterable[str]) -> List[Path]
    results = []
    seen = set()
    for value in values or []:
        for part in split_path_arg(value):
            matches = [Path(item) for item in sorted(glob.glob(part))] if has_glob(part) else [Path(part)]
            for match in matches:
                path = match.resolve()
                if path.exists() and path.is_file() and str(path) not in seen:
                    results.append(path)
                    seen.add(str(path))
    return results


def split_path_arg(value):
    # type: (str) -> List[str]
    text = str(value or "").strip()
    if not text:
        return []
    parts = []
    for chunk in text.replace(";", "\n").splitlines():
        chunk = chunk.strip()
        if chunk:
            parts.append(chunk)
    return parts


def has_glob(value):
    # type: (str) -> bool
    return any(char in str(value or "") for char in ("*", "?"))


def pick_latest_activity_file(directory, kind):
    # type: (Path, str) -> Any
    files = []
    for pattern in ("*.csv", "*.txt", "*.tsv"):
        files.extend(directory.glob(pattern))
    scored = []
    for path in files:
        if not path.is_file():
            continue
        score = activity_file_score(path, kind)
        if score > 0:
            scored.append((score, path.stat().st_mtime, path))
    if not scored:
        return None
    scored.sort(reverse=True)
    return scored[0][2]


def activity_file_score(path, kind):
    # type: (Path, str) -> int
    name = path.name.lower()
    tokens = ORDER_FILE_TOKENS if kind == "order" else TRADE_FILE_TOKENS
    other_tokens = TRADE_FILE_TOKENS if kind == "order" else ORDER_FILE_TOKENS
    score = 0
    if any(token.lower() in name for token in tokens):
        score += 10
    if any(token.lower() in name for token in other_tokens):
        score -= 8
    try:
        rows = parse_table_text(read_text_auto(path, ""), "")
    except Exception:
        rows = []
    if rows:
        headers = list(rows[0].keys())
        score += header_score(headers, ORDER_FIELDS if kind == "order" else TRADE_FIELDS)
        score -= min(3, header_score(headers, TRADE_FIELDS if kind == "order" else ORDER_FIELDS) // 2)
    return score


def header_score(headers, fields):
    # type: (Iterable[Any], Dict[str, Any]) -> int
    aliases = set()
    for names in fields.values():
        for name in names:
            aliases.add(normalize_field_key(name))
    score = 0
    for header in headers:
        if normalize_field_key(header) in aliases:
            score += 1
    return score


def read_activity_rows(paths, fields, encoding, delimiter):
    # type: (List[Path], Dict[str, Any], str, str) -> List[Dict[str, Any]]
    items = []
    for path in paths or []:
        text = read_text_auto(path, encoding)
        rows = parse_table_text(text, delimiter)
        for row in rows:
            item = normalize_activity_item(row, fields)
            if item.get("code"):
                items.append(row)
    return items


def read_text_auto(path, preferred_encoding):
    # type: (Path, str) -> str
    encodings = [preferred_encoding] if preferred_encoding else []
    for encoding in TEXT_ENCODINGS:
        if encoding not in encodings:
            encodings.append(encoding)
    last_error = None
    for encoding in encodings:
        try:
            return Path(path).read_text(encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error:
        raise last_error
    return Path(path).read_text()


def parse_table_text(text, delimiter):
    # type: (str, str) -> List[Dict[str, str]]
    if not str(text or "").strip():
        return []
    rows = parse_delimited_rows(text, delimiter)
    if rows:
        return rows
    return parse_split_rows(text)


def parse_delimited_rows(text, delimiter):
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
    return [normalize_row(row) for row in reader]


def parse_split_rows(text):
    # type: (str) -> List[Dict[str, str]]
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if len(lines) < 2:
        return []
    headers = split_line(lines[0])
    if len(headers) < 2:
        return []
    rows = []
    for line in lines[1:]:
        cells = split_line(line)
        if len(cells) < 2:
            continue
        if len(cells) < len(headers):
            cells = cells + [""] * (len(headers) - len(cells))
        rows.append(normalize_row(dict((header, cells[index] if index < len(cells) else "") for index, header in enumerate(headers))))
    return rows


def split_line(line):
    # type: (str) -> List[str]
    text = str(line or "").strip()
    if "\t" in text:
        return [cell.strip() for cell in text.split("\t")]
    return [cell.strip() for cell in text.split(",")]


def normalize_row(row):
    # type: (Dict[str, Any]) -> Dict[str, str]
    return dict((str(key or "").strip().lstrip("\ufeff"), "" if value is None else str(value).strip()) for key, value in row.items())


def compact_file_details(paths):
    # type: (List[Path]) -> List[Dict[str, Any]]
    details = []
    for path in paths or []:
        stat = path.stat()
        details.append({"name": mask_sensitive_filename(path.name), "size": stat.st_size, "mtime": int(stat.st_mtime)})
    return details


def mask_sensitive_filename(name):
    # type: (str) -> str
    def replace(match):
        text = match.group(0)
        if len(text) <= 4:
            return "*" * len(text)
        return "{}{}".format("*" * (len(text) - 4), text[-4:])

    return re.sub(r"\d{6,}", replace, str(name or ""))


def archive_activity_snapshot(directory, snapshot):
    # type: (Path, Dict[str, Any]) -> Path
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = str(snapshot.get("timestamp") or "").replace(":", "").replace("-", "").replace(" ", "-")
    if not timestamp:
        timestamp = "activity"
    target = directory / "{}-gui-export.yaml".format(timestamp)
    write_activity_snapshot(target, snapshot)
    return target


def print_snapshot_summary(snapshot, order_files, trade_files):
    # type: (Dict[str, Any], List[Path], List[Path]) -> None
    summary = snapshot.get("summary") or {}
    print(
        "QMT GUI activity import: orders={} trades={} codes={} source=qmt_gui_csv_export".format(
            summary.get("order_count") or 0,
            summary.get("trade_count") or 0,
            summary.get("code_count") or 0,
        )
    )
    if order_files:
        print("order files: {}".format(", ".join(mask_sensitive_filename(path.name) for path in order_files)))
    if trade_files:
        print("trade files: {}".format(", ".join(mask_sensitive_filename(path.name) for path in trade_files)))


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
    raise SystemExit(main())
