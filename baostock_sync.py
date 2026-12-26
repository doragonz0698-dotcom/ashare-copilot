"""Pure-Linux non-QMT daily bar sync using Baostock (unadjusted, China trading dates).

Read-only market data ingestion only. No broker connection, no account queries,
no order/trade paths, no OpenAI calls, and no .env reads.
"""
import argparse
import fcntl
import math
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from monitor import load_watchlist
from storage.research_db import (
    get_sync_progress,
    init_research_db,
    reset_sync_progress,
    save_sync_progress,
    upsert_daily_bars,
    upsert_stock_universe,
)
from time_utils import china_now, china_now_iso

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "ashare_baostock.sqlite3"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
SOURCE_TAG = "baostock_d_unadj"
LOCK_PATH = Path(tempfile.gettempdir()) / "ashare_baostock_sync.lock"


def normalize_to_ashare_code(raw_code: str) -> str:
    """Convert 'sz.000001' or '000001.SZ' to canonical '000001.SZ'."""
    text = str(raw_code or "").strip().upper()
    if not text:
        return ""
    if "." in text:
        left, right = text.split(".", 1)
        if left in ("SH", "SZ", "BJ") and len(right) == 6 and right.isdigit():
            return f"{right}.{left}"
        if right in ("SH", "SZ", "BJ") and len(left) == 6 and left.isdigit():
            return f"{left}.{right}"
    return ""


def to_baostock_code(ashare_code: str) -> Optional[str]:
    """Convert canonical '000001.SZ' to Baostock 'sz.000001' (SH/SZ only)."""
    canonical = normalize_to_ashare_code(ashare_code)
    if not canonical:
        return None
    symbol, market = canonical.split(".", 1)
    if market not in ("SH", "SZ"):
        return None
    return f"{market.lower()}.{symbol}"


def is_a_share_stock_code(ashare_code: str) -> bool:
    """Return True for Shanghai/Shenzhen A-share equities (excludes indices/bonds)."""
    canonical = normalize_to_ashare_code(ashare_code)
    if not canonical:
        return False
    symbol, market = canonical.split(".", 1)
    if market == "SH":
        return symbol.startswith(("600", "601", "603", "605", "688", "689"))
    if market == "SZ":
        return symbol.startswith(("000", "001", "002", "003", "300", "301"))
    return False


def to_float(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def parse_baostock_bar_row(ashare_code: str, row: Sequence[str], updated_at: str) -> Optional[Dict[str, Any]]:
    """Parse [date, open, high, low, close, volume_shares, amount_cny, tradestatus]."""
    if len(row) < 7:
        return None
    raw_date = str(row[0] or "").strip()
    if len(raw_date) == 10 and raw_date[4] == "-" and raw_date[7] == "-":
        trade_date = raw_date.replace("-", "")
    elif len(raw_date) == 8 and raw_date.isdigit():
        trade_date = raw_date
    else:
        return None

    if len(row) >= 8 and str(row[7]).strip() == "0":
        return None

    open_p = to_float(row[1])
    high_p = to_float(row[2])
    low_p = to_float(row[3])
    close_p = to_float(row[4])
    vol_shares = to_float(row[5])
    amount_cny = to_float(row[6])

    if close_p is None or close_p <= 0:
        return None
    if vol_shares is not None and vol_shares < 0:
        vol_shares = None
    # Convert shares to hands (1 hand = 100 shares) to match legacy QMT convention.
    volume_hands = round(vol_shares / 100.0, 2) if vol_shares is not None else None

    return {
        "code": ashare_code,
        "trade_date": trade_date,
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "close": close_p,
        "volume": volume_hands,
        "amount": amount_cny,
        "source": SOURCE_TAG,
        "updated_at": updated_at,
    }


def next_day_iso(yyyymmdd: str) -> str:
    dt = datetime.strptime(yyyymmdd, "%Y%m%d").date() + timedelta(days=1)
    return dt.isoformat()


def format_iso_date(value: str) -> str:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def compute_fetch_start(existing_max_date: Optional[str], default_start_iso: str, end_iso: str) -> Optional[str]:
    """Return start date ISO for incremental fetch, or None if already up to date."""
    if not existing_max_date:
        return default_start_iso
    nxt = next_day_iso(existing_max_date)
    if nxt > end_iso:
        return None
    return nxt


def load_watchlist_entries(watchlist_path: Path) -> List[Tuple[str, str]]:
    if not watchlist_path.is_file():
        return []
    try:
        items = load_watchlist(str(watchlist_path))
    except Exception:
        return []
    entries: List[Tuple[str, str]] = []
    seen = set()
    for item in items:
        code = normalize_to_ashare_code(item.get("code") or "")
        if code and code not in seen:
            seen.add(code)
            entries.append((code, str(item.get("name") or code)))
    return entries


def get_existing_max_dates(db_path: Path) -> Dict[str, str]:
    if not db_path.is_file():
        return {}
    with closing(sqlite3.connect(str(db_path))) as conn:
        rows = conn.execute("SELECT code, max(trade_date) FROM daily_bars GROUP BY code").fetchall()
    return {str(code): str(max_d) for code, max_d in rows if code and max_d}


def query_latest_trade_date(bs: Any, reference_day: date) -> str:
    start = (reference_day - timedelta(days=30)).isoformat()
    end = reference_day.isoformat()
    rs = bs.query_trade_dates(start_date=start, end_date=end)
    trade_days: List[str] = []
    while rs.error_code == "0" and rs.next():
        row = rs.get_row_data()
        if len(row) >= 2 and row[1] == "1":
            trade_days.append(row[0])
    if not trade_days:
        raise RuntimeError(f"Baostock returned no trading dates in {start}..{end}")
    # If today is a China trading day before 18:00 CST, Baostock EOD bars may not be published yet.
    now_cn = china_now()
    latest = trade_days[-1]
    if latest == now_cn.date().isoformat() and now_cn.hour < 18 and len(trade_days) >= 2:
        return trade_days[-2]
    return latest


def fetch_universe_entries(bs: Any, universe: str, trade_date_iso: str, watchlist_path: Path, explicit_codes: Sequence[str]) -> List[Tuple[str, str, str]]:
    """Return list of (ashare_code, name, sector)."""
    result: Dict[str, Tuple[str, str]] = {}

    if explicit_codes:
        for raw in explicit_codes:
            code = normalize_to_ashare_code(raw)
            if code:
                result[code] = (code, "explicit")
    else:
        if universe in ("hs300", "core"):
            rs = bs.query_hs300_stocks()
            while rs.error_code == "0" and rs.next():
                row = rs.get_row_data()
                if len(row) >= 3:
                    code = normalize_to_ashare_code(row[1])
                    if code:
                        result[code] = (row[2] or code, "沪深300")
        if universe == "core":
            rs = bs.query_zz500_stocks()
            while rs.error_code == "0" and rs.next():
                row = rs.get_row_data()
                if len(row) >= 3:
                    code = normalize_to_ashare_code(row[1])
                    if code and code not in result:
                        result[code] = (row[2] or code, "中证500")
        if universe == "all":
            rs = bs.query_all_stock(day=trade_date_iso)
            while rs.error_code == "0" and rs.next():
                row = rs.get_row_data()
                if len(row) >= 3:
                    code = normalize_to_ashare_code(row[0])
                    if code and is_a_share_stock_code(code):
                        result[code] = (row[2] or code, "沪深A股")

        # Always include watchlist instruments (stocks + ETFs).
        for code, name in load_watchlist_entries(watchlist_path):
            if code not in result:
                result[code] = (name, "watchlist")
            elif result[code][0] == code and name != code:
                result[code] = (name, result[code][1])

    return [(code, name, sector) for code, (name, sector) in sorted(result.items())]


def fetch_stock_bars(bs: Any, ashare_code: str, start_iso: str, end_iso: str, updated_at: str) -> Tuple[List[Dict[str, Any]], str]:
    bs_code = to_baostock_code(ashare_code)
    if not bs_code:
        return [], "unsupported_market"
    for attempt in range(2):
        rs = bs.query_history_k_data_plus(
            bs_code,
            "date,open,high,low,close,volume,amount,tradestatus",
            start_date=start_iso,
            end_date=end_iso,
            frequency="d",
            adjustflag="3",
        )
        if rs.error_code == "10001001" and attempt == 0:
            bs.logout()
            time.sleep(1.0)
            lg = bs.login()
            if lg.error_code != "0":
                return [], f"relogin_failed:{lg.error_code}"
            continue
        if rs.error_code != "0":
            return [], f"err:{rs.error_code}"
        rows: List[Dict[str, Any]] = []
        while rs.next():
            parsed = parse_baostock_bar_row(ashare_code, rs.get_row_data(), updated_at)
            if parsed:
                rows.append(parsed)
        return rows, "ok"
    return [], "retry_exhausted"


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Target SQLite DB (default: ashare_baostock.sqlite3)")
    parser.add_argument("--watchlist", type=Path, default=DEFAULT_WATCHLIST, help="watchlist.yaml path")
    parser.add_argument(
        "--universe",
        choices=("watchlist", "hs300", "core", "all"),
        default="hs300",
        help="Instrument universe: watchlist only, hs300+watchlist, core(hs300+zz500+watchlist), or all A-shares+watchlist",
    )
    parser.add_argument("--codes", nargs="*", default=[], help="Explicit stock/ETF codes (e.g. 000001.SZ 518880.SH)")
    parser.add_argument("--days", type=int, default=180, help="Initial lookback in calendar days for symbols without bars")
    parser.add_argument("--start", default="", help="Override start date (YYYY-MM-DD or YYYYMMDD)")
    parser.add_argument("--end", default="", help="Override end date (YYYY-MM-DD or YYYYMMDD)")
    parser.add_argument("--batch-size", type=int, default=0, help="Process at most N symbols per run (0 = all)")
    parser.add_argument("--offset", type=int, default=0, help="Start offset into sorted universe")
    parser.add_argument("--resume", action="store_true", help="Resume from research_sync_progress")
    parser.add_argument("--reset-progress", action="store_true", help="Reset saved progress for this job key")
    parser.add_argument("--dry-run", action="store_true", help="Discover universe and print plan without writing DB")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    import baostock as bs  # Imported lazily so offline tests run without session state.

    with open(LOCK_PATH, "w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another baostock_sync.py process is already running.", file=sys.stderr)
            return 4

        lg = bs.login()
        if lg.error_code != "0":
            print(f"Baostock login failed: {lg.error_code} {lg.error_msg}", file=sys.stderr)
            return 2

        try:
            today_cn = china_now().date()
            end_iso = format_iso_date(args.end) if args.end else query_latest_trade_date(bs, today_cn)
            default_start_iso = (
                format_iso_date(args.start)
                if args.start
                else (datetime.strptime(end_iso, "%Y-%m-%d").date() - timedelta(days=max(args.days, 90))).isoformat()
            )
            entries = fetch_universe_entries(bs, args.universe, end_iso, args.watchlist, args.codes)
            if not entries:
                print("No instruments selected.", file=sys.stderr)
                return 3

            if args.dry_run:
                print(
                    f"[dry-run] db={args.db} universe={args.universe} count={len(entries)} "
                    f"default_start={default_start_iso} end={end_iso}"
                )
                return 0

            init_research_db(args.db)
            now_iso = china_now_iso()
            job_key = f"baostock|{args.universe}|days={args.days}"
            if args.reset_progress:
                reset_sync_progress(args.db, job_key)
            progress = get_sync_progress(args.db, job_key) if args.resume else {}
            offset = args.offset if args.offset > 0 else int(progress.get("next_offset", 0) or 0)
            if offset >= len(entries):
                offset = 0

            if args.batch_size and args.batch_size > 0:
                batch = entries[offset : offset + args.batch_size]
            else:
                batch = entries[offset:]
            next_offset = min(len(entries), offset + len(batch))
            completed = next_offset >= len(entries)

            universe_rows = [
                {
                    "code": code,
                    "name": name,
                    "market": code.split(".")[-1] if "." in code else "",
                    "sector": sector,
                    "source": SOURCE_TAG,
                    "is_active": 1,
                    "updated_at": now_iso,
                }
                for code, name, sector in batch
            ]
            upsert_stock_universe(args.db, universe_rows)

            existing_max = get_existing_max_dates(args.db)
            total_bars = 0
            fetched_symbols = 0
            skipped_current = 0
            failed_symbols = 0
            pending_rows: List[Dict[str, Any]] = []
            t0 = time.time()

            for idx, (code, _name, _sector) in enumerate(batch, 1):
                fetch_start = (
                    format_iso_date(args.start)
                    if args.start
                    else compute_fetch_start(existing_max.get(code), default_start_iso, end_iso)
                )
                if fetch_start is None:
                    skipped_current += 1
                    continue
                rows, status = fetch_stock_bars(bs, code, fetch_start, end_iso, now_iso)
                if status != "ok":
                    failed_symbols += 1
                else:
                    fetched_symbols += 1
                    pending_rows.extend(rows)
                if len(pending_rows) >= 2000:
                    total_bars += upsert_daily_bars(args.db, pending_rows)
                    pending_rows.clear()
                if idx % 50 == 0 or idx == len(batch):
                    if pending_rows:
                        total_bars += upsert_daily_bars(args.db, pending_rows)
                        pending_rows.clear()
                    print(
                        f"Progress {idx}/{len(batch)} (offset={offset}..{next_offset}/{len(entries)}): "
                        f"fetched={fetched_symbols}, up_to_date={skipped_current}, "
                        f"failed={failed_symbols}, bars={total_bars}, elapsed={time.time()-t0:.1f}s",
                        flush=True,
                    )

            if pending_rows:
                total_bars += upsert_daily_bars(args.db, pending_rows)
                pending_rows.clear()

            save_sync_progress(
                args.db,
                {
                    "job_key": job_key,
                    "sector": args.universe,
                    "days": args.days,
                    "start_time": default_start_iso.replace("-", ""),
                    "end_time": end_iso.replace("-", ""),
                    "limit_count": len(entries),
                    "total_count": len(entries),
                    "next_offset": next_offset,
                    "batch_size": args.batch_size,
                    "completed": 1 if completed else 0,
                    "updated_at": china_now_iso(),
                    "notes": f"fetched={fetched_symbols} skipped={skipped_current} failed={failed_symbols} bars={total_bars}",
                },
            )
            print(
                f"Baostock sync done: db={args.db.name} universe={args.universe} end={end_iso} "
                f"symbols={len(batch)}/{len(entries)} fetched={fetched_symbols} "
                f"up_to_date={skipped_current} failed={failed_symbols} bars_written={total_bars}"
            )
            return 0 if failed_symbols < max(1, len(batch) // 4) else 5
        finally:
            bs.logout()


if __name__ == "__main__":
    sys.exit(main())
