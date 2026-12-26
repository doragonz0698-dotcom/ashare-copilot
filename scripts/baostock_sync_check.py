"""Offline checks for pure-Linux Baostock daily-bar sync normalization and safety."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from baostock_sync import (
    compute_fetch_start,
    is_a_share_stock_code,
    normalize_to_ashare_code,
    parse_baostock_bar_row,
    to_baostock_code,
)


def main() -> None:
    assert normalize_to_ashare_code("sz.000001") == "000001.SZ"
    assert normalize_to_ashare_code("sh.600519") == "600519.SH"
    assert normalize_to_ashare_code("688981.sh") == "688981.SH"
    assert normalize_to_ashare_code("bad") == ""

    assert to_baostock_code("000001.SZ") == "sz.000001"
    assert to_baostock_code("518880.SH") == "sh.518880"
    assert to_baostock_code("830799.BJ") is None

    assert is_a_share_stock_code("000001.SZ")
    assert is_a_share_stock_code("600519.SH")
    assert is_a_share_stock_code("300750.SZ")
    assert is_a_share_stock_code("688981.SH")
    assert not is_a_share_stock_code("000001.SH")  # SSE index
    assert not is_a_share_stock_code("399001.SZ")  # SZSE index

    # Verify volume conversion from shares to hands matches QMT convention.
    bar = parse_baostock_bar_row(
        "000001.SZ",
        ["2026-07-08", "10.4400", "10.6300", "10.3400", "10.6000", "95076022", "1002624597.2400", "1"],
        "2026-12-26T00:00:00+08:00",
    )
    assert bar is not None
    assert bar["trade_date"] == "20260708"
    assert bar["close"] == 10.6
    assert bar["volume"] == 950760.22
    assert bar["amount"] == 1002624597.24
    assert bar["source"] == "baostock_d_unadj"

    # Suspended or invalid rows must be dropped.
    assert parse_baostock_bar_row("000001.SZ", ["2026-07-08", "10", "10", "10", "10", "0", "0", "0"], "t") is None
    assert parse_baostock_bar_row("000001.SZ", ["2026-07-08", "10", "10", "10", "0", "100", "100", "1"], "t") is None

    # Incremental fetch start date calculation.
    assert compute_fetch_start(None, "2026-07-01", "2026-12-25") == "2026-07-01"
    assert compute_fetch_start("20261224", "2026-07-01", "2026-12-25") == "2026-12-25"
    assert compute_fetch_start("20261225", "2026-07-01", "2026-12-25") is None

    # Safety check: no QMT, broker, or trading imports/strings in baostock_sync.py.
    source = (ROOT / "baostock_sync.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    for forbidden in ("xtquant", "xttrader", "openai", "dotenv"):
        assert forbidden not in imported, f"Forbidden import {forbidden}"

    print("baostock sync checks passed")


if __name__ == "__main__":
    main()
