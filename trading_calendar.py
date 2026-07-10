import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

from time_utils import CHINA_TIME_LABEL, CHINA_TIME_ZONE, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CALENDAR = PROJECT_DIR / "trading_calendar.yaml"


def normalize_date_text(value):
    # type: (Any) -> str
    if value is None:
        return ""
    formatter = getattr(value, "strftime", None)
    if callable(formatter):
        return formatter("%Y-%m-%d")
    text = str(value).strip()
    if not text:
        return ""
    if len(text) == 8 and text.isdigit():
        return "{}-{}-{}".format(text[:4], text[4:6], text[6:8])
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return ""


def parse_date(date_text):
    # type: (str) -> datetime
    normalized = normalize_date_text(date_text)
    if not normalized:
        raise ValueError("date must use YYYY-MM-DD or YYYYMMDD format")
    return datetime.strptime(normalized, "%Y-%m-%d")


def load_calendar(path):
    # type: (Path) -> Dict[str, Any]
    if not path.exists():
        return {
            "timezone": CHINA_TIME_ZONE,
            "default_weekday_open": True,
            "closed_dates": [],
            "open_dates": [],
            "missing_calendar": True,
        }
    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError("trading calendar YAML must be a mapping")
    return data


def normalize_date_entries(values):
    # type: (Any) -> Dict[str, str]
    result = {}  # type: Dict[str, str]
    if not isinstance(values, list):
        return result
    for item in values:
        if isinstance(item, dict):
            date_text = normalize_date_text(item.get("date"))
            reason = str(item.get("reason") or "configured").strip() or "configured"
        else:
            date_text = normalize_date_text(item)
            reason = "configured"
        if date_text:
            result[date_text] = reason
    return result


def check_trading_day(date_text="", calendar_path=DEFAULT_CALENDAR):
    # type: (str, Path) -> Dict[str, Any]
    target_date = parse_date(date_text or china_today())
    normalized = target_date.strftime("%Y-%m-%d")
    calendar = load_calendar(Path(calendar_path))
    closed_dates = normalize_date_entries(calendar.get("closed_dates"))
    open_dates = normalize_date_entries(calendar.get("open_dates"))
    weekday = target_date.weekday()

    if normalized in closed_dates:
        is_trading_day = False
        reason_code = "configured_closed"
        reason = closed_dates[normalized]
        source = "closed_dates"
    elif normalized in open_dates:
        is_trading_day = True
        reason_code = "configured_open"
        reason = open_dates[normalized]
        source = "open_dates"
    elif weekday >= 5:
        is_trading_day = False
        reason_code = "weekend"
        reason = "Saturday/Sunday are non-trading days by default."
        source = "default_weekend_rule"
    else:
        is_trading_day = bool(calendar.get("default_weekday_open", True))
        reason_code = "weekday" if is_trading_day else "weekday_closed_by_default"
        reason = "Weekday trading day by default." if is_trading_day else "Weekdays are closed by default in calendar config."
        source = "default_weekday_rule"

    return {
        "date": normalized,
        "is_trading_day": is_trading_day,
        "status": "trading_day" if is_trading_day else "non_trading_day",
        "reason_code": reason_code,
        "reason": reason,
        "source": source,
        "weekday": weekday,
        "calendar_path": str(Path(calendar_path)),
        "calendar_missing": bool(calendar.get("missing_calendar")),
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "generated_at": china_now_iso(),
    }


def build_parser():
    # type: () -> argparse.ArgumentParser
    parser = argparse.ArgumentParser(description="AShare Copilot local A-share trading day check")
    parser.add_argument("--date", default="", help="China trading date, YYYY-MM-DD or YYYYMMDD. Defaults to today in Beijing time.")
    parser.add_argument("--calendar", default=str(DEFAULT_CALENDAR), help="trading_calendar.yaml path")
    parser.add_argument("--json", action="store_true", help="print JSON result")
    parser.add_argument("--quiet", action="store_true", help="suppress plain-text output")
    return parser


def main(argv=None):
    # type: (List[str]) -> int
    args = build_parser().parse_args(argv)
    try:
        result = check_trading_day(args.date, Path(args.calendar))
    except Exception as exc:
        sys.stderr.write("trading calendar check failed: {}\n".format(exc))
        return 3

    if args.json:
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    elif not args.quiet:
        label = "trading day" if result.get("is_trading_day") else "non-trading day"
        print("{} is a {}: {}".format(result.get("date"), label, result.get("reason")))

    return 0 if result.get("is_trading_day") else 2


if __name__ == "__main__":
    sys.exit(main())
