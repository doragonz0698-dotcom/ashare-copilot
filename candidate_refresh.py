import argparse
import io
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from analysis.market_scanner import score_stock
from storage.research_db import (
    create_analysis_run,
    fetch_recent_bars,
    init_research_db,
    insert_candidate_scores,
    latest_candidate_decisions_for_codes,
    list_scannable_stocks,
    meaningful_stock_name,
    update_stock_names,
)
from time_utils import china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    init_research_db(args.db)
    stocks = list_scannable_stocks(args.db, min_bars=args.min_bars)
    if not stocks:
        print("没有找到足够历史日线的股票，无法刷新候选。")
        return 3
    if sys.platform == "win32" and not args.no_qmt_name_refresh:
        refreshed = refresh_missing_names(args.db, stocks, args.qmt_port)
        if refreshed:
            print("已从 QMT 标的信息补齐股票名称：{} 只".format(refreshed))
            stocks = list_scannable_stocks(args.db, min_bars=args.min_bars)

    candidates = []  # type: List[Dict[str, Any]]
    scanned_count = 0
    total_bars = sum(int(item.get("bar_count", 0) or 0) for item in stocks)

    for batch in chunks(stocks, args.chunk_size):
        codes = [str(item["code"]) for item in batch]
        recent = fetch_recent_bars(args.db, codes, limit=max(args.days, 80))
        for item in batch:
            scanned_count += 1
            code = str(item["code"])
            scored = score_stock(code, str(item.get("name") or code), recent.get(code, []))
            if scored:
                candidates.append(scored)

    candidates = sorted(candidates, key=lambda item: (-float(item["score"]), item["code"]))
    suppressed_codes = set()
    if not args.no_review_suppression:
        candidates, suppressed_codes = suppress_rejected_candidates(args.db, candidates)
    candidates = candidates[: args.top]
    now = china_now_iso()
    run_id = create_analysis_run(
        args.db,
        {
            "run_at": now,
            "universe": args.universe,
            "stock_count": scanned_count,
            "bars_count": total_bars,
            "notes": "candidate_refresh days={} min_bars={} top={} source=all_synced suppressed_rejected={}".format(
                args.days,
                args.min_bars,
                args.top,
                len(suppressed_codes),
            ),
        },
    )
    inserted = insert_candidate_scores(args.db, run_id, candidates, now) if candidates else 0

    print(
        "候选刷新完成：run_id={}；可评分股票={}；历史日线={}；候选={}".format(
            run_id,
            scanned_count,
            total_bars,
            inserted,
        )
    )
    print("suppressed_rejected={}".format(len(suppressed_codes)))
    for item in candidates[: args.print_top]:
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
    parser = argparse.ArgumentParser(description="从已同步历史日线刷新 AShare Copilot 候选清单")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--days", type=int, default=120, help="每只股票使用最近多少条附近日线参与评分")
    parser.add_argument("--min-bars", type=int, default=30, help="至少有多少条日线才参与候选评分")
    parser.add_argument("--top", type=int, default=30, help="保留多少只候选")
    parser.add_argument("--print-top", type=int, default=10, help="打印前多少只候选")
    parser.add_argument("--chunk-size", type=int, default=300, help="分批读取多少只股票的历史日线")
    parser.add_argument("--universe", default="已同步股票池", help="写入 analysis_runs 的股票池名称")
    parser.add_argument("--qmt-port", type=int, default=58610, help="QMT xtdata 行情端口，仅用于补齐股票名称")
    parser.add_argument("--no-qmt-name-refresh", action="store_true", help="不尝试从 QMT 标的信息补齐股票名称")
    parser.add_argument("--no-review-suppression", action="store_true", help="disable rejected-candidate suppression")
    return parser.parse_args()


def suppress_rejected_candidates(db_path, candidates):
    # type: (str, List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], set]
    decisions = latest_candidate_decisions_for_codes(db_path, [item.get("code") for item in candidates])
    filtered = []  # type: List[Dict[str, Any]]
    suppressed = set()
    for item in candidates:
        code = str(item.get("code") or "").strip().upper()
        decision = decisions.get(code) or {}
        if str(decision.get("decision") or "").lower() == "rejected":
            suppressed.add(code)
            continue
        filtered.append(item)
    return filtered, suppressed


def refresh_missing_names(db_path, stocks, qmt_port):
    # type: (str, List[Dict[str, Any]], int) -> int
    codes = [
        str(item["code"])
        for item in stocks
        if not meaningful_stock_name(item.get("name"), str(item["code"]))
    ]
    if not codes:
        return 0

    try:
        from xtquant import xtdata  # type: ignore
    except ImportError:
        return 0

    try:
        if hasattr(xtdata, "reconnect"):
            xtdata.reconnect("localhost", qmt_port)
    except Exception:
        pass

    now = china_now_iso()
    rows = []
    for code in codes:
        try:
            detail = xtdata.get_instrument_detail(code) if hasattr(xtdata, "get_instrument_detail") else {}
        except Exception:
            detail = {}
        if not isinstance(detail, dict):
            continue
        name = detail.get("InstrumentName") or detail.get("instrument_name") or detail.get("name")
        if meaningful_stock_name(name, code):
            rows.append(
                {
                    "code": code,
                    "name": str(name),
                    "market": detail.get("ExchangeID") or "",
                    "sector": "",
                    "source": "qmt_xtdata_detail",
                    "is_active": 1,
                    "updated_at": now,
                }
            )
    if not rows:
        return 0
    return update_stock_names(db_path, rows)


def chunks(values, size):
    # type: (List[Dict[str, Any]], int) -> Iterable[List[Dict[str, Any]]]
    if size <= 0:
        size = 300
    for index in range(0, len(values), size):
        yield values[index : index + size]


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
