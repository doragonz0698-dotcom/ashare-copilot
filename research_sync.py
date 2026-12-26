import argparse
import io
import math
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List

from analysis.market_scanner import score_stock
from dashboard import normalize_code
from monitor import load_watchlist
from storage.research_db import (
    create_analysis_run,
    fetch_recent_bars,
    get_sync_progress,
    init_research_db,
    insert_candidate_scores,
    reset_sync_progress,
    save_sync_progress,
    upsert_daily_bars,
    upsert_stock_universe,
)
from time_utils import china_date_from_timestamp, china_now, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    if sys.platform != "win32":
        print("QMT sync retired. Run local_research.py against the historical SQLite archive.")
        return 2

    try:
        from xtquant import xtdata  # type: ignore
    except ImportError as exc:
        print("无法导入 QMT 官方 xtquant.xtdata：{}".format(exc))
        return 2

    init_research_db(args.db)
    connect_xtdata(xtdata, args.qmt_port)

    all_codes = unique_codes(xtdata.get_stock_list_in_sector(args.sector) or [])
    if not all_codes:
        print("板块没有返回股票：{}".format(args.sector))
        return 3

    now = china_now_iso()
    universe_rows = [
        {
            "code": code,
            "name": code,
            "market": market_from_code(code),
            "sector": args.sector,
            "source": "qmt_xtdata",
            "is_active": 1,
            "updated_at": now,
        }
        for code in all_codes
    ]
    upserted_universe = upsert_stock_universe(args.db, universe_rows)

    start_time = args.start or start_date_for_days(args.days)
    end_time = args.end or ""
    base_codes = select_base_codes(all_codes, args.limit)
    job_key = build_job_key(args.sector, args.days, start_time, end_time, args.limit)
    if args.reset_progress:
        reset_sync_progress(args.db, job_key)
    progress = get_sync_progress(args.db, job_key) if args.resume else {}
    offset = args.offset if args.offset > 0 else int(progress.get("next_offset", 0) or 0)
    batch_codes, next_offset, completed = select_batch(base_codes, offset, args.batch_size)
    selected_codes = append_watchlist_codes(batch_codes, args.watchlist)
    print(
        "股票池 {}：{} 只；基础范围：{} 只；本次处理：{} 只；offset={} next={}".format(
            args.sector,
            len(all_codes),
            len(base_codes),
            len(selected_codes),
            offset,
            next_offset,
        )
    )

    details = fetch_instrument_details(xtdata, selected_codes)
    detail_rows = [
        {
            "code": code,
            "name": details.get(code, {}).get("InstrumentName") or code,
            "market": details.get(code, {}).get("ExchangeID") or market_from_code(code),
            "sector": args.sector,
            "source": "qmt_xtdata",
            "is_active": 1,
            "updated_at": now,
        }
        for code in selected_codes
    ]
    upsert_stock_universe(args.db, detail_rows)

    bars_count = 0
    if not args.skip_history:
        if args.download_history:
            download_history(xtdata, selected_codes, start_time, end_time)
        bars_count = sync_daily_bars(xtdata, args.db, selected_codes, args.days, start_time, end_time)

    candidates = []
    if not args.skip_scan:
        recent = fetch_recent_bars(args.db, selected_codes, limit=max(args.days, 80))
        for code in selected_codes:
            name = details.get(code, {}).get("InstrumentName") or code
            scored = score_stock(code, name, recent.get(code, []))
            if scored:
                candidates.append(scored)
        candidates = sorted(candidates, key=lambda item: (-float(item["score"]), item["code"]))[: args.top]

    run_id = create_analysis_run(
        args.db,
        {
            "run_at": now,
            "universe": args.sector,
            "stock_count": len(selected_codes),
            "bars_count": bars_count,
            "notes": "research_sync limit={} days={} batch_size={} offset={} next_offset={} download_history={}".format(
                args.limit,
                args.days,
                args.batch_size,
                offset,
                next_offset,
                args.download_history,
            ),
        },
    )
    if candidates:
        insert_candidate_scores(args.db, run_id, candidates, now)

    if args.batch_size > 0 or args.resume:
        save_sync_progress(
            args.db,
            {
                "job_key": job_key,
                "sector": args.sector,
                "days": args.days,
                "start_time": start_time,
                "end_time": end_time,
                "limit_count": args.limit,
                "total_count": len(base_codes),
                "next_offset": next_offset,
                "batch_size": args.batch_size,
                "completed": 1 if completed else 0,
                "updated_at": now,
                "notes": "processed={} selected={} bars={} candidates={}".format(
                    len(batch_codes),
                    len(selected_codes),
                    bars_count,
                    len(candidates),
                ),
            },
        )

    print("已写入股票池：{}；日线记录：{}；候选：{}；进度 {}/{}".format(
        upserted_universe,
        bars_count,
        len(candidates),
        next_offset,
        len(base_codes),
    ))
    for item in candidates[:10]:
        print(
            "{code} {name} score={score} close={close} 20d={pct_20d} reasons={reasons}".format(
                code=item["code"],
                name=item["name"],
                score=item["score"],
                close=item["close"],
                pct_20d=item.get("pct_20d"),
                reasons="；".join(item.get("reasons") or []),
            )
        )
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="同步 AShare Copilot 本地研究数据")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="watchlist.yaml 路径")
    parser.add_argument("--sector", default="沪深A股", help="QMT 股票池板块，例如 沪深A股 或 沪深京A股")
    parser.add_argument("--limit", type=int, default=300, help="本次拉取历史的股票数量；0 表示全量")
    parser.add_argument("--days", type=int, default=120, help="拉取和分析最近多少个自然日附近的数据")
    parser.add_argument("--top", type=int, default=30, help="保留多少只候选")
    parser.add_argument("--start", default="", help="历史开始日期 YYYYMMDD；留空按 --days 自动计算")
    parser.add_argument("--end", default="", help="历史结束日期 YYYYMMDD；留空为最新")
    parser.add_argument("--download-history", action="store_true", help="先让 QMT 下载历史日线缓存")
    parser.add_argument("--skip-history", action="store_true", help="只同步股票池，不拉日线")
    parser.add_argument("--skip-scan", action="store_true", help="只同步数据，不生成候选")
    parser.add_argument("--batch-size", type=int, default=0, help="本次处理多少只；0 表示处理当前范围全部")
    parser.add_argument("--offset", type=int, default=0, help="从基础范围的第几只开始处理")
    parser.add_argument("--resume", action="store_true", help="从上次同参数同步的 next_offset 继续")
    parser.add_argument("--reset-progress", action="store_true", help="重置当前同参数同步进度")
    parser.add_argument("--qmt-port", type=int, default=58610, help="QMT xtdata 行情端口")
    return parser.parse_args()


def connect_xtdata(xtdata, qmt_port):
    # type: (Any, int) -> None
    if hasattr(xtdata, "reconnect"):
        xtdata.reconnect("localhost", qmt_port)


def unique_codes(codes):
    # type: (Iterable[Any]) -> List[str]
    result = []
    seen = set()
    for value in codes:
        code = normalize_code(value)
        if code and code not in seen:
            seen.add(code)
            result.append(code)
    return sorted(result)


def select_base_codes(all_codes, limit):
    # type: (List[str], int) -> List[str]
    if limit and limit > 0:
        return all_codes[:limit]
    return list(all_codes)


def select_batch(base_codes, offset, batch_size):
    # type: (List[str], int, int) -> Any
    if offset < 0:
        offset = 0
    if offset >= len(base_codes):
        return [], len(base_codes), True
    if batch_size and batch_size > 0:
        selected = base_codes[offset : offset + batch_size]
    else:
        selected = base_codes[offset:]
    next_offset = min(len(base_codes), offset + len(selected))
    return selected, next_offset, next_offset >= len(base_codes)


def append_watchlist_codes(selected, watchlist_path):
    # type: (List[str], str) -> List[str]
    result = list(selected)
    for stock in safe_load_watchlist(watchlist_path):
        code = normalize_code(stock.get("code"))
        if code and code not in result:
            result.append(code)
    return result


def build_job_key(sector, days, start_time, end_time, limit):
    # type: (str, int, str, str, int) -> str
    return "{}|days={}|start={}|end={}|limit={}".format(sector, days, start_time, end_time, limit)


def safe_load_watchlist(path):
    # type: (str) -> List[Dict[str, Any]]
    try:
        return load_watchlist(path)
    except Exception:
        return []


def fetch_instrument_details(xtdata, codes):
    # type: (Any, List[str]) -> Dict[str, Dict[str, Any]]
    details = {}
    if not hasattr(xtdata, "get_instrument_detail"):
        return details
    for code in codes:
        try:
            detail = xtdata.get_instrument_detail(code) or {}
        except Exception:
            detail = {}
        if isinstance(detail, dict):
            details[code] = detail
    return details


def download_history(xtdata, codes, start_time, end_time):
    # type: (Any, List[str], str, str) -> None
    if not hasattr(xtdata, "download_history_data"):
        return
    for index, code in enumerate(codes, 1):
        try:
            xtdata.download_history_data(code, "1d", start_time, end_time)
        except Exception as exc:
            print("下载 {} 历史日线失败：{}".format(code, exc))
        if index % 50 == 0:
            print("已请求下载历史日线：{} / {}".format(index, len(codes)))


def sync_daily_bars(xtdata, db_path, codes, days, start_time, end_time):
    # type: (Any, str, List[str], int, str, str) -> int
    fields = ["time", "open", "high", "low", "close", "volume", "amount"]
    total = 0
    batch_size = 80
    for batch in chunks(codes, batch_size):
        try:
            data = xtdata.get_market_data_ex(
                fields,
                batch,
                period="1d",
                start_time=start_time,
                end_time=end_time,
                count=days,
                dividend_type="none",
                fill_data=False,
            )
        except Exception as exc:
            print("读取历史日线失败：{}".format(exc))
            continue

        rows = []
        now = china_now_iso()
        for code, frame in (data or {}).items():
            rows.extend(dataframe_to_bar_rows(code, frame, now))
        total += upsert_daily_bars(db_path, rows)
        print("已同步日线批次：{} 只，记录 {}".format(len(batch), len(rows)))
    return total


def dataframe_to_bar_rows(code, frame, updated_at):
    # type: (str, Any, str) -> List[Dict[str, Any]]
    rows = []
    if frame is None:
        return rows
    try:
        iterator = frame.iterrows()
    except Exception:
        return rows
    for index, row in iterator:
        close = to_float(row.get("close"))
        if close is None or close <= 0:
            continue
        rows.append(
            {
                "code": code,
                "trade_date": trade_date_from_row(index, row),
                "open": to_float(row.get("open")),
                "high": to_float(row.get("high")),
                "low": to_float(row.get("low")),
                "close": close,
                "volume": to_float(row.get("volume")),
                "amount": to_float(row.get("amount")),
                "source": "qmt_xtdata",
                "updated_at": updated_at,
            }
        )
    return rows


def trade_date_from_row(index, row):
    # type: (Any, Any) -> str
    text = str(index)
    if len(text) >= 8 and text[:8].isdigit():
        return text[:8]
    raw_time = row.get("time")
    number = to_float(raw_time)
    if number:
        if number > 10000000000:
            number = number / 1000
        trade_date = china_date_from_timestamp(number)
        if trade_date:
            return trade_date
    return text[:8]


def start_date_for_days(days):
    # type: (int) -> str
    start = china_now() - timedelta(days=max(days * 2, days + 30))
    return start.strftime("%Y%m%d")


def market_from_code(code):
    # type: (str) -> str
    if "." in code:
        return code.split(".")[-1]
    return ""


def chunks(values, size):
    # type: (List[str], int) -> Iterable[List[str]]
    for index in range(0, len(values), size):
        yield values[index : index + size]


def to_float(value):
    # type: (Any) -> Any
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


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
                setattr(sys, name, io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True))
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
