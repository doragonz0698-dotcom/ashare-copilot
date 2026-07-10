import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

import yaml

from storage.trading_memory_db import (
    build_snapshot_from_holdings_snapshot,
    init_trading_memory_db,
    insert_advice_record,
    insert_decision_plan,
    insert_outcome_review,
    insert_portfolio_snapshot,
    list_recent_advice,
    list_recent_portfolio_snapshots,
)
from time_utils import china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "trading_memory.sqlite3"
DEFAULT_HOLDINGS_SNAPSHOT = PROJECT_DIR / "holdings_snapshot.yaml"


def main():
    # type: () -> int
    args = parse_args()
    if not args.command:
        print("Missing command. Use --help for available commands.")
        return 2

    db_path = Path(args.db)
    if args.command == "init":
        init_trading_memory_db(db_path)
        print("Trading memory database is ready: {}".format(db_path.resolve()))
        return 0
    if args.command == "import-holdings-snapshot":
        return import_holdings_snapshot(args, db_path)
    if args.command == "record-advice":
        return record_advice(args, db_path)
    if args.command == "record-plan":
        return record_plan(args, db_path)
    if args.command == "record-review":
        return record_review(args, db_path)
    if args.command == "list-advice":
        return print_json(list_recent_advice(db_path, limit=args.limit))
    if args.command == "list-snapshots":
        return print_json(list_recent_portfolio_snapshots(db_path, limit=args.limit))
    print("Unknown command: {}".format(args.command))
    return 2


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(
        description="Local trading memory journal. Records decisions and snapshots only; it has no order path."
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Trading memory SQLite path")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("init", help="Create or migrate the trading memory database")

    holdings = subparsers.add_parser(
        "import-holdings-snapshot",
        help="Archive the current local holdings_snapshot.yaml into trading memory",
    )
    holdings.add_argument("--input", default=str(DEFAULT_HOLDINGS_SNAPSHOT), help="holdings_snapshot.yaml path")
    holdings.add_argument("--trading-date", default=china_today(), help="Trading date, YYYY-MM-DD")
    holdings.add_argument("--source", default="holdings_snapshot", help="Snapshot source label")
    holdings.add_argument("--notes", default="", help="Optional notes")

    advice = subparsers.add_parser("record-advice", help="Record a concrete assistant/user decision note")
    advice.add_argument("--title", required=True, help="Short title")
    advice.add_argument("--summary", required=True, help="Decision summary")
    advice.add_argument("--trading-date", default=china_today(), help="Trading date, YYYY-MM-DD")
    advice.add_argument("--source", default="codex_chat", help="Source label")
    advice.add_argument("--author", default="codex", help="Author label")
    advice.add_argument("--advice-type", default="portfolio", help="Advice type")
    advice.add_argument("--rationale", default="", help="Why this advice was given")
    advice.add_argument("--risk-notes", default="", help="Risk notes")
    advice.add_argument("--action-plan", default="", help="Plain-text plan to store as JSON text")
    advice.add_argument("--portfolio-state-json", default="", help="Inline JSON object")
    advice.add_argument("--portfolio-state-file", default="", help="JSON file path")
    advice.add_argument("--market-context-json", default="", help="Inline JSON object")
    advice.add_argument("--market-context-file", default="", help="JSON file path")
    advice.add_argument("--action-plan-json", default="", help="Inline JSON object")
    advice.add_argument("--action-plan-file", default="", help="JSON file path")
    advice.add_argument("--tags", default="", help="Comma-separated tags")
    advice.add_argument("--related-snapshot-id", default="", help="Portfolio snapshot id")
    advice.add_argument("--next-review-at", default="", help="Optional review timestamp")

    plan = subparsers.add_parser("record-plan", help="Record a scenario plan for manual review")
    plan.add_argument("--title", required=True, help="Short title")
    plan.add_argument("--scenario", required=True, help="Scenario label")
    plan.add_argument("--manual-action", required=True, help="Manual action text")
    plan.add_argument("--trading-date", default=china_today(), help="Trading date, YYYY-MM-DD")
    plan.add_argument("--plan-date", default=china_today(), help="Plan date, YYYY-MM-DD")
    plan.add_argument("--source", default="codex_chat", help="Source label")
    plan.add_argument("--condition", default="", help="Trigger condition")
    plan.add_argument("--code", default="", help="Related symbol")
    plan.add_argument("--name", default="", help="Related symbol name")
    plan.add_argument("--price-area", default="", help="Price area or threshold")
    plan.add_argument("--share-hint", default="", help="Share/size hint")
    plan.add_argument("--risk-line", default="", help="Risk line")
    plan.add_argument("--invalidation", default="", help="Invalidation rule")
    plan.add_argument("--notes", default="", help="Optional notes")
    plan.add_argument("--related-advice-id", default="", help="Advice journal id")

    review = subparsers.add_parser("record-review", help="Record an outcome review")
    review.add_argument("--outcome", required=True, help="Outcome summary")
    review.add_argument("--trading-date", default=china_today(), help="Original trading date, YYYY-MM-DD")
    review.add_argument("--review-date", default=china_today(), help="Review date, YYYY-MM-DD")
    review.add_argument("--related-advice-id", default="", help="Advice journal id")
    review.add_argument("--related-plan-id", default="", help="Decision plan id")
    review.add_argument("--pnl-amount", default="", help="PnL amount")
    review.add_argument("--pnl-pct", default="", help="PnL percent")
    review.add_argument("--execution-quality", default="", help="Execution quality note")
    review.add_argument("--lessons", default="", help="Lessons learned")
    review.add_argument("--raw-json", default="", help="Inline JSON object")
    review.add_argument("--raw-file", default="", help="JSON file path")

    list_advice = subparsers.add_parser("list-advice", help="List recent advice records")
    list_advice.add_argument("--limit", type=int, default=20)
    list_snapshots = subparsers.add_parser("list-snapshots", help="List recent portfolio snapshots")
    list_snapshots.add_argument("--limit", type=int, default=10)
    return parser.parse_args()


def import_holdings_snapshot(args, db_path):
    # type: (argparse.Namespace, Path) -> int
    input_path = Path(args.input)
    if not input_path.exists() or not input_path.is_file():
        print("Holdings snapshot not found: {}".format(input_path))
        return 3
    with input_path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        print("Holdings snapshot is not a mapping: {}".format(input_path))
        return 3

    now = china_now_iso()
    snapshot, positions = build_snapshot_from_holdings_snapshot(
        data=data,
        created_at=now,
        trading_date=args.trading_date,
        source=args.source,
        notes=args.notes,
    )
    snapshot_id = insert_portfolio_snapshot(db_path, snapshot, positions)
    print(
        "Imported portfolio snapshot #{} with {} positions into {}".format(
            snapshot_id, len(positions), db_path.resolve()
        )
    )
    return 0


def record_advice(args, db_path):
    # type: (argparse.Namespace, Path) -> int
    action_plan = read_json_value(args.action_plan_json, args.action_plan_file)
    if args.action_plan and not action_plan:
        action_plan = {"text": args.action_plan}
    advice = {
        "created_at": china_now_iso(),
        "trading_date": args.trading_date,
        "source": args.source,
        "author": args.author,
        "advice_type": args.advice_type,
        "title": args.title,
        "summary": args.summary,
        "rationale": args.rationale,
        "risk_notes": args.risk_notes,
        "portfolio_state": read_json_value(args.portfolio_state_json, args.portfolio_state_file),
        "market_context": read_json_value(args.market_context_json, args.market_context_file),
        "action_plan": action_plan,
        "tags": parse_tags(args.tags),
        "related_snapshot_id": args.related_snapshot_id,
        "next_review_at": args.next_review_at,
    }
    advice_id = insert_advice_record(db_path, advice)
    print("Recorded advice #{} into {}".format(advice_id, db_path.resolve()))
    return 0


def record_plan(args, db_path):
    # type: (argparse.Namespace, Path) -> int
    plan = {
        "created_at": china_now_iso(),
        "trading_date": args.trading_date,
        "plan_date": args.plan_date,
        "source": args.source,
        "title": args.title,
        "scenario": args.scenario,
        "trigger_condition": args.condition,
        "planned_manual_action": args.manual_action,
        "code": args.code,
        "name": args.name,
        "price_area": args.price_area,
        "share_hint": args.share_hint,
        "risk_line": args.risk_line,
        "invalidation": args.invalidation,
        "notes": args.notes,
        "related_advice_id": args.related_advice_id,
    }
    plan_id = insert_decision_plan(db_path, plan)
    print("Recorded decision plan #{} into {}".format(plan_id, db_path.resolve()))
    return 0


def record_review(args, db_path):
    # type: (argparse.Namespace, Path) -> int
    review = {
        "created_at": china_now_iso(),
        "review_date": args.review_date,
        "trading_date": args.trading_date,
        "related_advice_id": args.related_advice_id,
        "related_plan_id": args.related_plan_id,
        "outcome": args.outcome,
        "pnl_amount": args.pnl_amount,
        "pnl_pct": args.pnl_pct,
        "execution_quality": args.execution_quality,
        "lessons": args.lessons,
        "raw_data": read_json_value(args.raw_json, args.raw_file),
    }
    review_id = insert_outcome_review(db_path, review)
    print("Recorded outcome review #{} into {}".format(review_id, db_path.resolve()))
    return 0


def read_json_value(inline_value, file_path):
    # type: (str, str) -> Dict[str, Any]
    if file_path:
        path = Path(file_path)
        text = path.read_text(encoding="utf-8")
        return ensure_mapping(json.loads(text))
    if inline_value:
        return ensure_mapping(json.loads(inline_value))
    return {}


def ensure_mapping(value):
    # type: (Any) -> Dict[str, Any]
    if isinstance(value, dict):
        return value
    return {"value": value}


def parse_tags(value):
    # type: (str) -> Any
    tags = []
    for item in str(value or "").split(","):
        clean = item.strip()
        if clean:
            tags.append(clean)
    return tags


def print_json(value):
    # type: (Any) -> int
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
