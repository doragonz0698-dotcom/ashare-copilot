import argparse
import json
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any, Dict, List

import yaml

from activity_readiness import build_readiness_report
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_ACTIVITY_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_CONNECTION_PROBE = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_ARCHIVE_INDEX = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_evidence" / "daily-activity-archive-plan-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_evidence" / "daily-activity-archive-plan-latest.md"
ARCHIVE_READY_TIME = time(15, 30)
MIN_DISTINCT_ARCHIVE_DAYS = 20


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_report(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_summary(report, output_path, markdown_path)
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(
        description="Build a read-only daily plan for collecting QMT order/trade activity archives."
    )
    parser.add_argument("--date", default="", help="Target trading date YYYY-MM-DD. Defaults to Mainland China today.")
    parser.add_argument("--allow-before-close", action="store_true", help="Allow an archive plan before the normal postmarket ready time.")
    parser.add_argument("--activity-status", default=str(DEFAULT_ACTIVITY_STATUS), help="Last activity refresh status YAML.")
    parser.add_argument("--connection-probe", default=str(DEFAULT_CONNECTION_PROBE), help="Latest connect-only preflight YAML.")
    parser.add_argument("--archive-index", default=str(DEFAULT_ARCHIVE_INDEX), help="Activity archive index YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    target_date = str(args.date or china_today())
    readiness = build_readiness_report(Path(args.activity_status), Path(args.connection_probe))
    archive_index = load_yaml(args.archive_index)
    coverage = dict_or_empty(archive_index.get("coverage"))
    date_rows = list_or_empty(archive_index.get("date_rows"))
    timing = build_timing(target_date, bool(args.allow_before_close))
    archive_status = build_archive_status(target_date, coverage, date_rows)
    run_policy = build_run_policy()
    should_execute = bool(
        timing.get("archive_window_open")
        and readiness.get("ready_to_probe")
        and not archive_status.get("date_already_archived")
    )
    status = classify_status(timing, readiness, archive_status)
    commands = build_commands(target_date)
    return {
        "report_type": "daily_activity_archive_plan",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "target_date": target_date,
        "status": status,
        "status_label": status_label(status),
        "should_execute_now": should_execute,
        "timing": timing,
        "activity_readiness": compact_readiness(readiness),
        "archive_status": archive_status,
        "official_commands": commands,
        "run_policy": run_policy,
        "next_actions": build_next_actions(status, commands, archive_status),
        "safety_boundary": {
            "read_only_plan": True,
            "does_not_query_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_read_positions": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "plan_is_not_activity_evidence": True,
            "missing_activity_is_not_no_activity": True,
        },
    }


def build_timing(target_date, allow_before_close):
    # type: (str, bool) -> Dict[str, Any]
    now = china_now()
    today = china_today()
    ready_after = ARCHIVE_READY_TIME.strftime("%H:%M")
    if target_date and target_date > today:
        status = "not_due_future_trading_date"
        open_window = False
        reason = "Target date is later than current Mainland China date."
    elif is_weekend_date(target_date):
        status = "not_due_weekend"
        open_window = False
        reason = "Target date falls on a weekend; do not collect a normal A-share daily activity archive."
    elif target_date == today and now.time() < ARCHIVE_READY_TIME and not allow_before_close:
        status = "not_due_before_postmarket_window"
        open_window = False
        reason = "Daily activity archive is normally collected after the postmarket ready time."
    else:
        status = "due"
        open_window = True
        reason = "Archive window is open if QMT read-only activity readiness is ready."
    return {
        "status": status,
        "archive_window_open": bool(open_window),
        "target_date": target_date,
        "china_today": today,
        "china_now": now.isoformat(timespec="seconds"),
        "archive_ready_after": ready_after,
        "allow_before_close": bool(allow_before_close),
        "reason": reason,
    }


def is_weekend_date(value):
    # type: (str) -> bool
    try:
        parsed = datetime.strptime(str(value or ""), "%Y-%m-%d")
    except Exception:
        return False
    return parsed.weekday() >= 5


def build_archive_status(target_date, coverage, date_rows):
    # type: (str, Dict[str, Any], List[Any]) -> Dict[str, Any]
    archived_dates = []
    for row in date_rows:
        if not isinstance(row, dict):
            continue
        day = str(row.get("snapshot_date") or "")
        if day and day != "unknown" and day not in archived_dates:
            archived_dates.append(day)
    return {
        "archive_index_path": str(DEFAULT_ARCHIVE_INDEX),
        "archive_index_available": bool(coverage),
        "date_already_archived": target_date in archived_dates,
        "target_date": target_date,
        "archive_count": int_number(coverage.get("archive_count")),
        "distinct_archive_days": int_number(coverage.get("distinct_archive_days")),
        "required_distinct_archive_days": int_number(coverage.get("min_distinct_archive_days_required")) or MIN_DISTINCT_ARCHIVE_DAYS,
        "archive_policy_ready": bool(coverage.get("archive_policy_ready")),
        "code_count": int_number(coverage.get("code_count")),
        "order_count": int_number(coverage.get("order_count")),
        "trade_count": int_number(coverage.get("trade_count")),
        "archive_day_sample": archived_dates[-10:],
        "empty_archive_index_is_not_no_activity": True,
    }


def build_run_policy():
    # type: () -> Dict[str, Any]
    return {
        "purpose": "Collect one successful read-only QMT order/trade activity archive per trading day when available.",
        "execution_requires_confirm_read_account": True,
        "readiness_gate_required_before_long_probe": True,
        "skip_long_probe_when_readiness_not_ready": True,
        "successful_probe_exports_current_snapshot": True,
        "successful_probe_archives_snapshot": True,
        "successful_probe_refreshes_archive_index": True,
        "successful_probe_refreshes_activity_evidence_report": True,
        "successful_probe_refreshes_recovery_and_contract_reports": True,
        "historical_coverage_requires_distinct_archive_days": MIN_DISTINCT_ARCHIVE_DAYS,
        "missing_activity_is_not_no_activity": True,
        "empty_archive_index_is_not_no_activity": True,
        "diagnostic_reports_are_not_activity_evidence": True,
        "does_not_call_openai": True,
        "does_not_place_or_cancel_orders": True,
    }


def build_commands(target_date):
    # type: (str) -> Dict[str, str]
    suffix = " -Date {}".format(target_date) if target_date else ""
    return {
        "report_only": ".\\run_daily_activity_archive.ps1{}".format(suffix),
        "official_confirmed_archive": ".\\run_daily_activity_archive.ps1{} -ConfirmReadAccount -AutoUserdata -QueryTimeout 60".format(suffix),
        "readiness": ".\\run_activity_readiness.ps1",
        "probe": ".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata",
        "refresh_archive_index": ".\\run_activity_archive_index.ps1",
    }


def classify_status(timing, readiness, archive_status):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    if archive_status.get("date_already_archived"):
        return "already_archived_for_date"
    if not timing.get("archive_window_open"):
        return str(timing.get("status") or "not_due")
    if readiness.get("ready_to_probe"):
        return "ready_to_archive"
    return "waiting_for_activity_readiness"


def status_label(status):
    # type: (str) -> str
    return {
        "already_archived_for_date": "target date already has a local read-only activity archive",
        "not_due": "not due yet",
        "not_due_weekend": "target date is a weekend",
        "not_due_future_trading_date": "target date is in the future",
        "not_due_before_postmarket_window": "postmarket archive window is not open yet",
        "ready_to_archive": "ready to run confirmed read-only activity archive",
        "waiting_for_activity_readiness": "waiting for QMT account activity readiness",
    }.get(str(status or ""), str(status or ""))


def compact_readiness(readiness):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    runtime = dict_or_empty(readiness.get("runtime"))
    connection = dict_or_empty(readiness.get("connection_probe"))
    return {
        "status": readiness.get("status") or "",
        "ready_to_probe": bool(readiness.get("ready_to_probe")),
        "quote_runtime_alive": bool(readiness.get("quote_runtime_alive")),
        "miniquote_running": bool(runtime.get("miniquote_running")),
        "xtmini_running": bool(runtime.get("xtmini_running")),
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "connection_probe_status": connection.get("status") or "",
        "connection_probe_ok": bool(connection.get("connection_ok")),
        "component_hint": runtime.get("account_activity_component_hint") or "",
        "next_actions": readiness.get("next_actions") or [],
    }


def build_next_actions(status, commands, archive_status):
    # type: (str, Dict[str, str], Dict[str, Any]) -> List[str]
    if status == "already_archived_for_date":
        return [
            "Target date already has a local read-only archive. Refresh reports only unless a deliberate replacement is needed.",
            commands.get("refresh_archive_index") or "",
        ]
    if status == "not_due":
        return [
            "Wait until the postmarket archive window opens, then rerun the report-only command.",
            commands.get("report_only") or "",
        ]
    if status == "ready_to_archive":
        return [
            "Run the confirmed read-only daily archive command.",
            commands.get("official_confirmed_archive") or "",
            "After success, verify the archive index distinct day count increased.",
        ]
    return [
        "Do not run the long activity probe yet; keep activity evidence missing.",
        "Open or re-login QMT in a context that starts the broker/account activity service, then rerun readiness.",
        commands.get("readiness") or "",
        "Current archive window: {}/{} distinct days.".format(
            archive_status.get("distinct_archive_days") or 0,
            archive_status.get("required_distinct_archive_days") or MIN_DISTINCT_ARCHIVE_DAYS,
        ),
    ]


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    timing = dict_or_empty(report.get("timing"))
    readiness = dict_or_empty(report.get("activity_readiness"))
    archive = dict_or_empty(report.get("archive_status"))
    commands = dict_or_empty(report.get("official_commands"))
    policy = dict_or_empty(report.get("run_policy"))
    safety = dict_or_empty(report.get("safety_boundary"))
    lines = [
        "# AShare Copilot Daily Activity Archive Plan",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Target date: `{}`".format(report.get("target_date") or ""),
        "- Status: `{}` / `{}`".format(report.get("status") or "", report.get("status_label") or ""),
        "- Should execute now: `{}`".format(bool(report.get("should_execute_now"))),
        "",
        "## Timing",
        "",
        "- Window: `{}` / open `{}` / ready after `{}`".format(timing.get("status") or "", bool(timing.get("archive_window_open")), timing.get("archive_ready_after") or ""),
        "- Reason: {}".format(timing.get("reason") or "--"),
        "",
        "## QMT Activity Readiness",
        "",
        "- Ready to probe: `{}` / status `{}` / hint `{}`".format(bool(readiness.get("ready_to_probe")), readiness.get("status") or "", readiness.get("component_hint") or ""),
        "- Runtime: miniquote `{}` / XtMiniQmt `{}` / minibroker `{}` / 58610 `{}` / 58600 `{}`".format(
            bool(readiness.get("miniquote_running")),
            bool(readiness.get("xtmini_running")),
            bool(readiness.get("minibroker_running")),
            bool(readiness.get("quote_port_58610_open")),
            bool(readiness.get("full_client_port_58600_open")),
        ),
        "",
        "## Archive Window",
        "",
        "- Target already archived: `{}`".format(bool(archive.get("date_already_archived"))),
        "- Distinct archive days: `{}/{}`".format(archive.get("distinct_archive_days") or 0, archive.get("required_distinct_archive_days") or MIN_DISTINCT_ARCHIVE_DAYS),
        "- Codes/orders/trades: `{}` / `{}` / `{}`".format(archive.get("code_count") or 0, archive.get("order_count") or 0, archive.get("trade_count") or 0),
        "- Empty archive index is no-activity proof: `{}`".format(not bool(archive.get("empty_archive_index_is_not_no_activity"))),
        "",
        "## Official Commands",
        "",
        "```powershell",
        commands.get("report_only") or "",
        commands.get("official_confirmed_archive") or "",
        "```",
        "",
        "## Run Policy",
        "",
        "- Execution requires explicit read-account confirmation: `{}`".format(bool(policy.get("execution_requires_confirm_read_account"))),
        "- Readiness gate before long probe: `{}`".format(bool(policy.get("readiness_gate_required_before_long_probe"))),
        "- Skip long probe when readiness is not ready: `{}`".format(bool(policy.get("skip_long_probe_when_readiness_not_ready"))),
        "- Missing activity is no-activity proof: `{}`".format(not bool(policy.get("missing_activity_is_not_no_activity"))),
        "",
        "## Next Actions",
        "",
    ]
    for action in report.get("next_actions") or []:
        lines.append("- {}".format(action))
    lines.extend([
        "",
        "## Safety",
        "",
        "- Read-only plan: `{}`".format(bool(safety.get("read_only_plan"))),
        "- Does not query accounts/orders/trades by itself: `{}`".format(
            bool(safety.get("does_not_query_accounts"))
            and bool(safety.get("does_not_read_orders"))
            and bool(safety.get("does_not_read_trades"))
        ),
        "- Does not call AI or create/cancel orders: `{}`".format(
            bool(safety.get("does_not_call_ai"))
            and bool(safety.get("does_not_create_orders"))
            and bool(safety.get("does_not_cancel_orders"))
        ),
        "",
    ])
    return "\n".join(lines)


def print_summary(report, output_path, markdown_path):
    # type: (Dict[str, Any], Path, Path) -> None
    readiness = dict_or_empty(report.get("activity_readiness"))
    archive = dict_or_empty(report.get("archive_status"))
    print("AShare Copilot daily activity archive plan")
    print("target_date={}".format(report.get("target_date") or ""))
    print("status={}".format(report.get("status") or ""))
    print("should_execute_now={}".format(bool(report.get("should_execute_now"))))
    print("ready_to_probe={}".format(bool(readiness.get("ready_to_probe"))))
    print("archive_days={}/{}".format(
        archive.get("distinct_archive_days") or 0,
        archive.get("required_distinct_archive_days") or MIN_DISTINCT_ARCHIVE_DAYS,
    ))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def int_number(value):
    # type: (Any) -> int
    try:
        if value is None or value == "":
            return 0
        return int(float(value))
    except Exception:
        return 0


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    try:
        target = Path(path)
        if not target.exists() or not target.is_file():
            return {}
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(payload, file, allow_unicode=True, sort_keys=False)


if __name__ == "__main__":
    sys.exit(main())
