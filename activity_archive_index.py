import argparse
import io
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.md"
DEFAULT_MIN_DISTINCT_DAYS = 20


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_activity_archive_index(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    coverage = report.get("coverage") if isinstance(report.get("coverage"), dict) else {}
    print("AShare Copilot activity archive index")
    print("archive_dir={}".format(report.get("archive_dir") or ""))
    print("archive_count={}".format(coverage.get("archive_count") or 0))
    print("distinct_archive_days={}".format(coverage.get("distinct_archive_days") or 0))
    print("code_count={}".format(coverage.get("code_count") or 0))
    print("archive_policy_ready={}".format(coverage.get("archive_policy_ready")))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only index of local QMT activity archives.")
    parser.add_argument("--activity-archive-dir", default=str(DEFAULT_ACTIVITY_ARCHIVE_DIR), help="Directory containing read-only activity snapshot archives.")
    parser.add_argument("--min-distinct-days", type=int, default=DEFAULT_MIN_DISTINCT_DAYS, help="Minimum distinct archive days required for history coverage.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_activity_archive_index(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    archive_dir = Path(args.activity_archive_dir)
    snapshots = load_archive_snapshots(archive_dir)
    date_rows = build_date_rows(snapshots)
    code_rows = build_code_rows(snapshots)
    coverage = build_coverage(snapshots, date_rows, code_rows, int(args.min_distinct_days or DEFAULT_MIN_DISTINCT_DAYS))
    return {
        "report_type": "activity_archive_index",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "archive_dir": str(archive_dir),
        "coverage": coverage,
        "date_rows": date_rows,
        "code_rows": code_rows,
        "snapshots": [snapshot.get("summary_row") for snapshot in snapshots],
        "policy": {
            "purpose": "Index successful read-only QMT activity archives for historical order/trade evidence.",
            "history_source": "Successful daily read-only activity snapshots under reports/activity unless a broker-supported historical backfill API is later verified.",
            "min_distinct_archive_days_required": int(args.min_distinct_days or DEFAULT_MIN_DISTINCT_DAYS),
            "empty_index_is_not_no_activity": True,
            "missing_archives_are_evidence_gap": True,
            "date_matched_archive_required_for_target_day_activity": True,
        },
        "next_actions": build_next_actions(coverage),
        "safety_boundary": {
            "read_only_report": True,
            "does_not_query_qmt": True,
            "does_not_read_accounts": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_read_credentials": True,
        },
    }


def load_archive_snapshots(archive_dir):
    # type: (Path) -> List[Dict[str, Any]]
    if not archive_dir.exists() or not archive_dir.is_dir():
        return []
    result = []
    for path in sorted(archive_dir.glob("*.yaml")):
        data = load_yaml(path)
        if not is_activity_snapshot(data):
            continue
        snapshot_date = snapshot_date_from_data(data)
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
        summary_by_code = data.get("summary_by_code") if isinstance(data.get("summary_by_code"), dict) else {}
        result.append({
            "path": str(path),
            "timestamp": str(data.get("timestamp") or data.get("generated_at") or ""),
            "snapshot_date": snapshot_date,
            "account_id_masked": str(data.get("account_id_masked") or ""),
            "summary": summary,
            "summary_by_code": summary_by_code,
            "summary_row": build_snapshot_summary_row(path, data, snapshot_date, summary, summary_by_code),
        })
    return result


def is_activity_snapshot(data):
    # type: (Any) -> bool
    if not isinstance(data, dict):
        return False
    if data.get("source") == "qmt_readonly_activity":
        return True
    if isinstance(data.get("summary_by_code"), dict) and (
        isinstance(data.get("orders"), list) or isinstance(data.get("trades"), list)
    ):
        return True
    return False


def build_snapshot_summary_row(path, data, snapshot_date, summary, summary_by_code):
    # type: (Path, Dict[str, Any], str, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    return {
        "path": str(path),
        "timestamp": str(data.get("timestamp") or data.get("generated_at") or ""),
        "snapshot_date": snapshot_date,
        "account_id_masked": str(data.get("account_id_masked") or ""),
        "order_count": int_number(summary.get("order_count")),
        "trade_count": int_number(summary.get("trade_count")),
        "code_count": len(summary_by_code),
        "active_or_unfilled_order_count": int_number(summary.get("active_or_unfilled_order_count")),
        "failed_or_cancelled_order_count": int_number(summary.get("failed_or_cancelled_order_count")),
    }


def build_date_rows(snapshots):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    buckets = {}
    for snapshot in snapshots:
        day = str(snapshot.get("snapshot_date") or "")
        if not day:
            day = "unknown"
        bucket = buckets.setdefault(day, empty_date_bucket(day))
        summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
        bucket["archive_count"] += 1
        bucket["order_count"] += int_number(summary.get("order_count"))
        bucket["trade_count"] += int_number(summary.get("trade_count"))
        bucket["active_or_unfilled_order_count"] += int_number(summary.get("active_or_unfilled_order_count"))
        bucket["failed_or_cancelled_order_count"] += int_number(summary.get("failed_or_cancelled_order_count"))
        bucket["paths"].append(snapshot.get("path") or "")
        for code in (snapshot.get("summary_by_code") or {}).keys():
            if code not in bucket["codes"]:
                bucket["codes"].append(code)
    rows = []
    for bucket in buckets.values():
        bucket["codes"] = sorted(bucket.get("codes") or [])
        bucket["code_count"] = len(bucket.get("codes") or [])
        rows.append(bucket)
    return sorted(rows, key=lambda item: item.get("snapshot_date") or "")


def empty_date_bucket(day):
    # type: (str) -> Dict[str, Any]
    return {
        "snapshot_date": day,
        "archive_count": 0,
        "order_count": 0,
        "trade_count": 0,
        "code_count": 0,
        "active_or_unfilled_order_count": 0,
        "failed_or_cancelled_order_count": 0,
        "codes": [],
        "paths": [],
    }


def build_code_rows(snapshots):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    buckets = {}
    for snapshot in snapshots:
        day = str(snapshot.get("snapshot_date") or "")
        summary_by_code = snapshot.get("summary_by_code") if isinstance(snapshot.get("summary_by_code"), dict) else {}
        for code, summary in summary_by_code.items():
            norm = normalize_code(code)
            if not norm or not isinstance(summary, dict):
                continue
            bucket = buckets.setdefault(norm, empty_code_bucket(norm))
            if summary.get("name") and not bucket.get("name"):
                bucket["name"] = str(summary.get("name") or "")
            bucket["archive_count"] += 1
            if day and day not in bucket["distinct_dates"]:
                bucket["distinct_dates"].append(day)
            add_summary_counts(bucket, summary)
            merge_flags(bucket, summary)
    rows = []
    for bucket in buckets.values():
        bucket["distinct_dates"] = sorted(bucket.get("distinct_dates") or [])
        bucket["distinct_day_count"] = len(bucket.get("distinct_dates") or [])
        rows.append(bucket)
    return sorted(rows, key=lambda item: (-int_number(item.get("trade_count")) - int_number(item.get("order_count")), item.get("code") or ""))


def empty_code_bucket(code):
    # type: (str) -> Dict[str, Any]
    return {
        "code": code,
        "name": "",
        "archive_count": 0,
        "distinct_day_count": 0,
        "distinct_dates": [],
        "order_count": 0,
        "trade_count": 0,
        "active_or_unfilled_order_count": 0,
        "partial_order_count": 0,
        "cancelled_order_count": 0,
        "failed_order_count": 0,
        "trade_volume_total": 0,
        "trade_amount_total": 0.0,
        "average_trade_price": 0.0,
        "manual_review_flags": [],
    }


def add_summary_counts(bucket, summary):
    # type: (Dict[str, Any], Dict[str, Any]) -> None
    for key in (
        "order_count",
        "trade_count",
        "active_or_unfilled_order_count",
        "partial_order_count",
        "cancelled_order_count",
        "failed_order_count",
        "trade_volume_total",
    ):
        bucket[key] = int_number(bucket.get(key)) + int_number(summary.get(key))
    bucket["trade_amount_total"] = float_number(bucket.get("trade_amount_total")) + float_number(summary.get("trade_amount_total"))
    if int_number(bucket.get("trade_volume_total")) > 0 and float_number(bucket.get("trade_amount_total")) > 0:
        bucket["average_trade_price"] = round(float_number(bucket.get("trade_amount_total")) / int_number(bucket.get("trade_volume_total")), 4)


def merge_flags(bucket, summary):
    # type: (Dict[str, Any], Dict[str, Any]) -> None
    flags = bucket.get("manual_review_flags") if isinstance(bucket.get("manual_review_flags"), list) else []
    for flag in summary.get("manual_review_flags") or []:
        text = str(flag or "")
        if text and text not in flags:
            flags.append(text)
    bucket["manual_review_flags"] = flags[:12]


def build_coverage(snapshots, date_rows, code_rows, min_days):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], int) -> Dict[str, Any]
    distinct_days = sorted([row.get("snapshot_date") for row in date_rows if row.get("snapshot_date") and row.get("snapshot_date") != "unknown"])
    archive_count = len(snapshots)
    order_total = sum(int_number((snapshot.get("summary") or {}).get("order_count")) for snapshot in snapshots)
    trade_total = sum(int_number((snapshot.get("summary") or {}).get("trade_count")) for snapshot in snapshots)
    code_count = len(code_rows)
    ready = len(distinct_days) >= int(min_days or DEFAULT_MIN_DISTINCT_DAYS) and code_count > 0
    incomplete_history = not ready
    return {
        "archive_count": archive_count,
        "distinct_archive_days": len(distinct_days),
        "min_distinct_archive_days_required": int(min_days or DEFAULT_MIN_DISTINCT_DAYS),
        "archive_policy_ready": ready,
        "code_count": code_count,
        "order_count": order_total,
        "trade_count": trade_total,
        "first_archive_date": distinct_days[0] if distinct_days else "",
        "latest_archive_date": distinct_days[-1] if distinct_days else "",
        "archive_day_sample": distinct_days[-10:],
        "has_activity_evidence": archive_count > 0,
        "missing_is_not_no_activity": incomplete_history,
    }


def build_next_actions(coverage):
    # type: (Dict[str, Any]) -> List[str]
    if not coverage.get("archive_count"):
        return [
            "No read-only activity archive exists yet. Keep order/trade activity as an evidence gap.",
            "After QMT account activity readiness becomes ready, run .\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata.",
            "Do not infer no orders or no trades from an empty archive index.",
        ]
    if not coverage.get("archive_policy_ready"):
        return [
            "Continue collecting successful read-only activity archives across distinct trading days.",
            "Use date-matched archives for target-day review; use older archives only as behavior-history context.",
            "Do not treat fewer than the required distinct archive days as complete historical order/trade coverage.",
        ]
    return [
        "Historical activity archive coverage is ready for behavior-level review.",
        "Still prefer date-matched current-day snapshots for target-day order/trade status.",
    ]


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    coverage = report.get("coverage") if isinstance(report.get("coverage"), dict) else {}
    lines = [
        "# AShare Copilot Activity Archive Index",
        "",
        "- Generated at ({}): {}".format(report.get("time_zone_label") or CHINA_TIME_LABEL, report.get("generated_at") or ""),
        "- Archive dir: `{}`".format(report.get("archive_dir") or ""),
        "- Archives: {}; distinct days: {}/{}; codes: {}; orders: {}; trades: {}; ready: {}".format(
            coverage.get("archive_count") or 0,
            coverage.get("distinct_archive_days") or 0,
            coverage.get("min_distinct_archive_days_required") or DEFAULT_MIN_DISTINCT_DAYS,
            coverage.get("code_count") or 0,
            coverage.get("order_count") or 0,
            coverage.get("trade_count") or 0,
            coverage.get("archive_policy_ready"),
        ),
        "- Date range: {} -> {}".format(coverage.get("first_archive_date") or "--", coverage.get("latest_archive_date") or "--"),
        "- Incomplete archive window is not no-activity evidence: {}".format(coverage.get("missing_is_not_no_activity")),
        "",
        "## Dates",
        "",
        "| Date | Archives | Codes | Orders | Trades | Active/Unfilled | Failed/Cancelled |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in report.get("date_rows") or []:
        lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            row.get("snapshot_date") or "--",
            row.get("archive_count") or 0,
            row.get("code_count") or 0,
            row.get("order_count") or 0,
            row.get("trade_count") or 0,
            row.get("active_or_unfilled_order_count") or 0,
            row.get("failed_or_cancelled_order_count") or 0,
        ))
    if not report.get("date_rows"):
        lines.append("| -- | 0 | 0 | 0 | 0 | 0 | 0 |")
    lines.extend([
        "",
        "## Codes",
        "",
        "| Code | Name | Days | Archives | Orders | Trades | Trade Vol | Avg Trade Price | Flags |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for row in (report.get("code_rows") or [])[:80]:
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            row.get("code") or "",
            row.get("name") or "",
            row.get("distinct_day_count") or 0,
            row.get("archive_count") or 0,
            row.get("order_count") or 0,
            row.get("trade_count") or 0,
            row.get("trade_volume_total") or 0,
            row.get("average_trade_price") or 0,
            ", ".join([str(flag) for flag in (row.get("manual_review_flags") or [])[:5]]),
        ))
    if not report.get("code_rows"):
        lines.append("| -- | -- | 0 | 0 | 0 | 0 | 0 | 0 | -- |")
    lines.extend(["", "## Next Actions", ""])
    for item in report.get("next_actions") or []:
        lines.append("- {}".format(item))
    lines.extend([
        "",
        "## Safety Boundary",
        "",
        "- This report reads local archive files only.",
        "- It does not connect to QMT, read accounts, call AI, read credentials, create orders, or create broker instructions.",
        "- Missing archives remain an evidence gap and must not be interpreted as no orders or no trades.",
        "",
    ])
    return "\n".join(lines)


def snapshot_date_from_data(data):
    # type: (Dict[str, Any]) -> str
    return date_prefix_from_text(data.get("timestamp") or data.get("generated_at") or "")


def date_prefix_from_text(value):
    # type: (Any) -> str
    text = str(value or "")
    match = re.search(r"(20\d{2})[-/]?(\d{2})[-/]?(\d{2})", text)
    if not match:
        return ""
    return "{}-{}-{}".format(match.group(1), match.group(2), match.group(3))


def normalize_code(value):
    # type: (Any) -> str
    return str(value or "").strip().upper()


def int_number(value):
    # type: (Any) -> int
    try:
        if value is None or value == "":
            return 0
        return int(float(value))
    except Exception:
        return 0


def float_number(value):
    # type: (Any) -> float
    try:
        if value is None or value == "":
            return 0.0
        return float(value)
    except Exception:
        return 0.0


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    try:
        target = Path(path)
        if not target.exists():
            return {}
        with target.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, allow_unicode=True, sort_keys=False)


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
