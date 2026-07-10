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
DEFAULT_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_ACTIVITY_SNAPSHOT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ACTIVITY_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_READINESS_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.yaml"
DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-evidence-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_evidence" / "activity-evidence-latest.md"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    plan_path = resolve_plan_path(args)
    plan = load_json(plan_path) if plan_path else {}
    trading_date = resolve_trading_date(args, plan_path, plan)
    report = build_activity_evidence_report(args, trading_date, plan_path, plan)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot activity evidence report")
    print("trading_date={}".format(trading_date or ""))
    print("plan={}".format(str(plan_path) if plan_path else ""))
    print("rows={}".format(len(report.get("rows") or [])))
    print("current_supported={}".format((report.get("counts") or {}).get("current_day_supported_count") or 0))
    print("missing={}".format((report.get("counts") or {}).get("missing_count") or 0))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only QMT activity evidence coverage report.")
    parser.add_argument("--date", default="", help="Target trading date, YYYY-MM-DD. Defaults to latest frozen holding plan.")
    parser.add_argument("--holding-plan", default="", help="Frozen holding-plan JSON path. Defaults to latest reports/holding_plan/*.json.")
    parser.add_argument("--activity-snapshot", default=str(DEFAULT_ACTIVITY_SNAPSHOT), help="Current read-only activity snapshot YAML.")
    parser.add_argument("--activity-status", default=str(DEFAULT_ACTIVITY_STATUS), help="Read-only activity refresh status YAML.")
    parser.add_argument("--activity-archive-dir", default=str(DEFAULT_ACTIVITY_ARCHIVE_DIR), help="Activity snapshot archive directory.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def resolve_plan_path(args):
    # type: (argparse.Namespace) -> Any
    if args.holding_plan:
        path = Path(args.holding_plan)
        return path if path.exists() else path
    if args.date:
        return DEFAULT_PLAN_DIR / "{}.json".format(args.date)
    candidates = sorted(
        [path for path in DEFAULT_PLAN_DIR.glob("*.json") if path.is_file()],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def resolve_trading_date(args, plan_path, plan):
    # type: (argparse.Namespace, Any, Dict[str, Any]) -> str
    if args.date:
        return str(args.date)
    if isinstance(plan, dict) and plan.get("trading_date"):
        return str(plan.get("trading_date"))
    if plan_path is not None:
        return str(Path(plan_path).stem)
    return ""


def build_activity_evidence_report(args, trading_date, plan_path, plan):
    # type: (argparse.Namespace, str, Any, Dict[str, Any]) -> Dict[str, Any]
    activity_snapshot_path = Path(args.activity_snapshot)
    activity_status_path = Path(args.activity_status)
    archive_dir = Path(args.activity_archive_dir)
    current_snapshot = load_yaml(activity_snapshot_path)
    refresh_status = load_yaml(activity_status_path)
    archive_snapshots = load_activity_archives(archive_dir)
    plan_rows = collect_plan_rows(plan)
    current_source = build_snapshot_source(activity_snapshot_path, current_snapshot, trading_date, "current_snapshot")
    matching_archives = [item for item in archive_snapshots if item.get("snapshot_date") == trading_date]
    rows = []
    for plan_row in plan_rows:
        rows.append(build_code_activity_row(plan_row, current_snapshot, current_source, matching_archives, archive_snapshots, refresh_status))
    counts = summarize_report_counts(rows, current_snapshot, current_source, matching_archives, archive_snapshots)
    failure_diagnostic = build_failure_diagnostic(counts, current_source, refresh_status, archive_snapshots, matching_archives)
    return {
        "report_type": "activity_evidence_coverage",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "trading_date": trading_date,
        "plan_path": str(plan_path or ""),
        "plan_available": bool(plan),
        "plan_summary": summarize_plan(plan),
        "activity_snapshot_path": str(activity_snapshot_path),
        "activity_snapshot_available": bool(current_snapshot),
        "activity_snapshot_source": current_source,
        "activity_refresh_status_path": str(activity_status_path),
        "activity_refresh_status": compact_refresh_status(refresh_status),
        "activity_archive_dir": str(archive_dir),
        "archive_snapshot_count": len(archive_snapshots),
        "date_matched_archive_count": len(matching_archives),
        "counts": counts,
        "failure_diagnostic": failure_diagnostic,
        "rows": rows,
        "interpretation": build_interpretation(counts, current_source, refresh_status),
        "next_actions": build_next_actions(counts, refresh_status),
        "safety_boundary": {
            "read_only_report": True,
            "does_not_query_qmt": True,
            "does_not_read_accounts": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "status_file_is_diagnostic_only": True,
        },
        "policy": (
            "This report reads local snapshots and archives only. A timeout/failed refresh status is diagnostic, "
            "not evidence. A current-day or date-matched snapshot can support activity/no-activity conclusions; "
            "otherwise activity remains a gap."
        ),
    }


def collect_plan_rows(plan):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    rows = []
    if not isinstance(plan, dict):
        return rows
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        if not code:
            continue
        rows.append({
            "code": code,
            "name": str(item.get("name") or code),
            "plan_rank": item.get("plan_rank") or index + 1,
            "plan_core": bool(item.get("plan_core")),
            "plan_source_label": item.get("plan_source_label") or "",
            "position": item.get("position"),
            "available_position": item.get("available_position"),
            "buy_shares": item.get("buy_shares"),
            "sell_shares": item.get("sell_shares"),
            "risk_shares": item.get("risk_shares"),
        })
    return rows


def build_code_activity_row(plan_row, current_snapshot, current_source, matching_archives, all_archives, refresh_status):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(plan_row.get("code"))
    current_summary = lookup_code_summary(current_snapshot, code) if current_source.get("date_matches_target") else {}
    archive_summary = merge_archive_code_summaries(matching_archives, code)
    historical_summary = merge_archive_code_summaries(all_archives, code)
    status = classify_row_status(current_source, current_summary, matching_archives, archive_summary, historical_summary, refresh_status)
    return {
        "code": code,
        "name": plan_row.get("name") or code,
        "plan_rank": plan_row.get("plan_rank"),
        "plan_core": bool(plan_row.get("plan_core")),
        "plan_source_label": plan_row.get("plan_source_label") or "",
        "position": plan_row.get("position"),
        "available_position": plan_row.get("available_position"),
        "buy_shares": plan_row.get("buy_shares"),
        "sell_shares": plan_row.get("sell_shares"),
        "risk_shares": plan_row.get("risk_shares"),
        "activity_status": status,
        "current_day_summary": compact_activity_summary(current_summary),
        "date_matched_archive_summary": compact_activity_summary(archive_summary),
        "historical_archive_summary": compact_activity_summary(historical_summary),
        "review_note": build_row_review_note(status, current_summary, archive_summary, historical_summary),
    }


def classify_row_status(current_source, current_summary, matching_archives, archive_summary, historical_summary, refresh_status):
    # type: (Dict[str, Any], Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if current_source.get("available") and current_source.get("date_matches_target"):
        if current_summary:
            return status_obj("current_day_activity_present", "current_day", True, "Current-day activity snapshot has orders/trades for this code.")
        return status_obj("current_day_snapshot_no_code_activity", "current_day", True, "Current-day activity snapshot was read and contains no activity for this code.")
    if matching_archives:
        if archive_summary:
            return status_obj("date_matched_archive_activity_present", "date_matched_archive", True, "Date-matched activity archive has orders/trades for this code.")
        return status_obj("date_matched_archive_no_code_activity", "date_matched_archive", True, "Date-matched archive exists and contains no activity for this code.")
    if historical_summary:
        return status_obj("historical_archive_only", "historical_only", False, "Historical activity exists for this code, but no date-matched snapshot exists for the target plan.")
    refresh = str((refresh_status or {}).get("status") or "").lower()
    if refresh in ("timeout", "failed", "running"):
        return status_obj("missing_refresh_{}".format(refresh), "missing", False, "Activity evidence is missing; last refresh status was {}.".format(refresh))
    if current_source.get("available") and not current_source.get("date_matches_target"):
        return status_obj("current_snapshot_date_mismatch", "missing", False, "A current snapshot file exists, but its date does not match the target plan.")
    return status_obj("missing_no_snapshot", "missing", False, "No current-day or date-matched activity evidence is available.")


def status_obj(status, evidence_level, can_support_current_plan, message):
    # type: (str, str, bool, str) -> Dict[str, Any]
    return {
        "status": status,
        "evidence_level": evidence_level,
        "can_support_current_plan": bool(can_support_current_plan),
        "message": message,
    }


def build_row_review_note(status, current_summary, archive_summary, historical_summary):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    key = status.get("status") or ""
    if key == "current_day_activity_present":
        return "Use current-day orders/trades to cross-check plan price, quantity, direction, partial fills, cancels, and failed orders."
    if key == "current_day_snapshot_no_code_activity":
        return "The account activity snapshot was read; no activity for this code can be treated as current-day no-activity evidence."
    if key.startswith("date_matched_archive"):
        return "Use the date-matched local archive as activity evidence, and prefer a fresh current snapshot when possible."
    if key == "historical_archive_only":
        return "Historical activity can inform behavior patterns, but cannot prove today's order/trade state."
    return "Keep activity/order-status cross-checks as missing; do not treat timeout, failed status, or absent files as no activity."


def summarize_report_counts(rows, current_snapshot, current_source, matching_archives, archive_snapshots):
    # type: (List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]) -> Dict[str, Any]
    current_supported = 0
    archive_supported = 0
    historical_only = 0
    missing = 0
    core_missing = 0
    for row in rows:
        status = (row.get("activity_status") or {}).get("status") or ""
        level = (row.get("activity_status") or {}).get("evidence_level") or ""
        if level == "current_day":
            current_supported += 1
        elif level == "date_matched_archive":
            archive_supported += 1
        elif level == "historical_only":
            historical_only += 1
        else:
            missing += 1
            if row.get("plan_core"):
                core_missing += 1
    return {
        "row_count": len(rows),
        "recommended_row_count": len([row for row in rows if row.get("plan_core")]),
        "current_day_supported_count": current_supported,
        "date_matched_archive_supported_count": archive_supported,
        "historical_only_count": historical_only,
        "missing_count": missing,
        "recommended_missing_count": core_missing,
        "current_snapshot_available": bool(current_snapshot),
        "current_snapshot_date": current_source.get("snapshot_date") or "",
        "current_snapshot_matches_target": bool(current_source.get("date_matches_target")),
        "date_matched_archive_count": len(matching_archives),
        "archive_snapshot_count": len(archive_snapshots),
    }


def build_interpretation(counts, current_source, refresh_status):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if counts.get("current_day_supported_count"):
        status = "current_day_activity_available"
        message = "Current-day activity snapshot is available for at least one plan row."
    elif counts.get("date_matched_archive_supported_count"):
        status = "date_matched_archive_available"
        message = "A date-matched local archive can support activity review, but a fresh current snapshot is still preferred."
    elif counts.get("historical_only_count"):
        status = "historical_only"
        message = "Only historical activity exists; current-day order/trade state remains missing."
    else:
        status = "missing"
        refresh = str((refresh_status or {}).get("status") or "unknown")
        message = "No usable current-day/date-matched activity evidence exists; last refresh status is {}.".format(refresh)
    return {
        "status": status,
        "message": message,
        "missing_is_not_no_activity": status == "missing",
        "refresh_status_is_not_evidence": True,
        "snapshot_date": current_source.get("snapshot_date") or "",
    }


def build_next_actions(counts, refresh_status):
    # type: (Dict[str, Any], Dict[str, Any]) -> List[str]
    actions = []
    if counts.get("missing_count"):
        actions.append("Retry read-only activity refresh only when QMT account/activity query is stable; keep missing rows as evidence gaps until a snapshot/archive exists.")
        actions.append("Dashboard path: use the holding-plan activity refresh button after starting the dashboard with live holdings.")
        actions.append("CLI path: .\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata")
    if str((refresh_status or {}).get("status") or "").lower() == "timeout":
        actions.append("The latest timeout is diagnostic only; do not interpret it as no orders or no trades.")
    if not actions:
        actions.append("Use the current/date-matched activity rows to cross-check order status, fills, cancellations, and plan quantities.")
    return actions


def build_failure_diagnostic(counts, current_source, refresh_status, archive_snapshots, matching_archives):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]) -> Dict[str, Any]
    if counts.get("current_day_supported_count"):
        status = "current_day_snapshot_available"
        audit_status = "ready"
        message = "Current-day activity evidence exists for at least one holding-plan row."
    elif counts.get("date_matched_archive_supported_count") or matching_archives:
        status = "date_matched_archive_available"
        audit_status = "warning"
        message = "Date-matched archived activity evidence exists; prefer a fresh current snapshot when possible."
    elif counts.get("historical_only_count"):
        status = "historical_archives_only"
        audit_status = "warning"
        message = "Only historical activity exists. It can inform behavior, but cannot prove the target day's order/trade state."
    else:
        refresh = str((refresh_status or {}).get("status") or "").lower()
        if refresh in ("timeout", "failed", "running"):
            status = "refresh_{}_no_snapshot".format(refresh)
            message = "Activity evidence is missing; last refresh status was {} and no usable snapshot/archive exists.".format(refresh)
        elif current_source.get("available") and not current_source.get("date_matches_target"):
            status = "snapshot_date_mismatch"
            message = "An activity snapshot file exists, but its date does not match the target plan."
        elif archive_snapshots:
            status = "archive_date_mismatch"
            message = "Activity archives exist, but none can support the target plan date."
        else:
            status = "not_attempted_no_snapshot"
            message = "No current-day snapshot, date-matched archive, or usable historical activity evidence exists."
        audit_status = "missing"
    details = refresh_status.get("details") if isinstance(refresh_status.get("details"), dict) else {}
    runtime_status = build_embedded_qmt_runtime_status()
    readiness_gate = build_embedded_activity_readiness_gate()
    connection_probe = build_embedded_activity_connection_probe()
    return {
        "status": status,
        "audit_status": audit_status,
        "message": message,
        "last_refresh_status": (refresh_status or {}).get("status") or "",
        "last_refresh_timestamp": (refresh_status or {}).get("timestamp") or "",
        "last_refresh_message": (refresh_status or {}).get("message") or "",
        "last_refresh_error_type": details.get("error_type") or "",
        "last_refresh_mode": details.get("refresh_mode") or "",
        "current_snapshot_date": current_source.get("snapshot_date") or "",
        "current_snapshot_matches_target": bool(current_source.get("date_matches_target")),
        "archive_snapshot_count": len(archive_snapshots or []),
        "date_matched_archive_count": len(matching_archives or []),
        "missing_is_not_no_activity": audit_status == "missing",
        "status_file_is_not_evidence": True,
        "qmt_runtime_status": runtime_status,
        "activity_readiness_gate": readiness_gate,
        "activity_connection_probe": connection_probe,
        "broker_support_request": build_embedded_broker_support_request(runtime_status, readiness_gate, connection_probe),
        "next_probe_command": ".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata",
    }


def build_embedded_qmt_runtime_status():
    # type: () -> Dict[str, Any]
    try:
        from activity_failure_report import build_qmt_runtime_status
        return build_qmt_runtime_status()
    except Exception as exc:
        return {
            "checked_without_account_connection": True,
            "error": str(exc),
            "safe_note": "Runtime status embedding failed; no account connection, activity query, or broker command was attempted.",
        }


def build_embedded_activity_readiness_gate():
    # type: () -> Dict[str, Any]
    try:
        from activity_failure_report import compact_activity_readiness, load_yaml
        return compact_activity_readiness(load_yaml(DEFAULT_ACTIVITY_READINESS_REPORT))
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "ready_to_probe": False,
            "policy": "Readiness gate embedding failed; do not treat activity evidence as present.",
        }


def build_embedded_activity_connection_probe():
    # type: () -> Dict[str, Any]
    try:
        from activity_failure_report import compact_activity_connection_probe, load_yaml
        return compact_activity_connection_probe(load_yaml(DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT))
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "connection_ok": False,
            "policy": "Connect-only preflight embedding failed; do not treat activity evidence as present.",
        }


def build_embedded_broker_support_request(runtime_status, readiness_gate, connection_probe=None):
    # type: (Dict[str, Any], Dict[str, Any], Any) -> Dict[str, Any]
    probe = connection_probe if isinstance(connection_probe, dict) else {}
    try:
        from activity_failure_report import compact_broker_support_request
        request = readiness_gate.get("broker_support_request") if isinstance(readiness_gate.get("broker_support_request"), dict) else {}
        if request:
            support = compact_broker_support_request(request)
            observation = support.get("current_observation") if isinstance(support.get("current_observation"), dict) else {}
            observation.update({
                "connection_probe_available": bool(probe.get("available")),
                "connection_probe_status": probe.get("status") or "",
                "connection_probe_ok": bool(probe.get("connection_ok")),
                "connection_probe_attempt_count": probe.get("attempt_count") or 0,
                "connection_probe_connect_results": [
                    "{}:{}".format(item.get("userdata_label") or "--", item.get("connect_result"))
                    for item in (probe.get("attempts") or [])
                ],
            })
            support["current_observation"] = observation
            return support
    except Exception:
        pass
    runtime = runtime_status if isinstance(runtime_status, dict) else {}
    return {
        "available": True,
        "purpose": "Unblock read-only QMT order/trade activity evidence for AI/manual review.",
        "requested_capability": "Read-only current-day entrust/order status and trade/fill query.",
        "not_requested": ["order placement", "order cancellation", "password storage", "automated broker login"],
        "current_observation": {
            "miniquote_running": bool(runtime.get("miniquote_running")),
            "minibroker_running": bool(runtime.get("minibroker_running")),
            "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
            "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
            "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
            "account_activity_component_hint": runtime.get("account_activity_component_hint") or "",
            "connection_probe_available": bool(probe.get("available")),
            "connection_probe_status": probe.get("status") or "",
            "connection_probe_ok": bool(probe.get("connection_ok")),
            "connection_probe_attempt_count": probe.get("attempt_count") or 0,
        },
        "questions": [
            "Does this QMT account have read-only local Python/XtQuant permission for current-day entrust/order/trade queries?",
            "Which QMT login mode or service starts minibroker.exe or the account activity service?",
            "Is this permission separate from quote permission through miniquote/XtMiniQmt?",
        ],
        "safe_note": "Support request is diagnostic only and does not require trading execution permission.",
    }


def load_activity_archives(directory):
    # type: (Path) -> List[Dict[str, Any]]
    if not directory.exists() or not directory.is_dir():
        return []
    result = []
    for path in sorted(directory.glob("*.yaml")):
        data = load_yaml(path)
        if not data:
            continue
        source = build_snapshot_source(path, data, "", "archive_snapshot")
        result.append({
            "path": str(path),
            "snapshot_date": source.get("snapshot_date") or "",
            "source": source,
            "data": data,
        })
    return result


def build_snapshot_source(path, snapshot, target_date, source_type):
    # type: (Path, Dict[str, Any], str, str) -> Dict[str, Any]
    timestamp = ""
    if isinstance(snapshot, dict):
        timestamp = str(snapshot.get("timestamp") or snapshot.get("generated_at") or "")
    snapshot_date = date_prefix_from_text(timestamp)
    return {
        "source_type": source_type,
        "path": str(path),
        "available": bool(snapshot),
        "timestamp": timestamp,
        "snapshot_date": snapshot_date,
        "target_date": target_date or "",
        "date_matches_target": bool(target_date and snapshot_date == target_date),
        "summary": snapshot.get("summary") if isinstance(snapshot, dict) and isinstance(snapshot.get("summary"), dict) else {},
    }


def lookup_code_summary(snapshot, code):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    if not isinstance(snapshot, dict):
        return {}
    summary_by_code = snapshot.get("summary_by_code")
    if not isinstance(summary_by_code, dict):
        return {}
    return summary_by_code.get(normalize_code(code)) or {}


def merge_archive_code_summaries(archives, code):
    # type: (List[Dict[str, Any]], str) -> Dict[str, Any]
    merged = {}
    for archive in archives or []:
        data = archive.get("data") if isinstance(archive, dict) else {}
        item = lookup_code_summary(data, code)
        if not item:
            continue
        merged = merge_activity_summary(merged, item)
    return merged


def merge_activity_summary(left, right):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if not left:
        result = dict(right)
    else:
        result = dict(left)
        for key in (
            "order_count",
            "trade_count",
            "active_or_unfilled_order_count",
            "partial_order_count",
            "cancelled_order_count",
            "failed_order_count",
            "order_volume_total",
            "order_filled_volume_total",
            "trade_volume_total",
            "trade_amount_total",
        ):
            result[key] = number(result.get(key)) + number(right.get(key))
        for key in ("order_status_counts", "order_direction_counts", "trade_direction_counts"):
            result[key] = merge_count_dicts(result.get(key), right.get(key))
        result["latest_order"] = latest_activity_item(result.get("latest_order"), right.get("latest_order"))
        result["latest_trade"] = latest_activity_item(result.get("latest_trade"), right.get("latest_trade"))
        flags = list(result.get("manual_review_flags") or [])
        for flag in right.get("manual_review_flags") or []:
            if flag not in flags:
                flags.append(flag)
        result["manual_review_flags"] = flags
        notes = list(result.get("notes") or [])
        for note in right.get("notes") or []:
            if note not in notes:
                notes.append(note)
        result["notes"] = notes
    volume = number(result.get("trade_volume_total"))
    amount = number(result.get("trade_amount_total"))
    result["average_trade_price"] = round(amount / volume, 4) if volume > 0 and amount > 0 else number(result.get("average_trade_price"))
    return result


def compact_activity_summary(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(summary, dict) or not summary:
        return {}
    return {
        "order_count": int(number(summary.get("order_count"))),
        "trade_count": int(number(summary.get("trade_count"))),
        "active_or_unfilled_order_count": int(number(summary.get("active_or_unfilled_order_count"))),
        "partial_order_count": int(number(summary.get("partial_order_count"))),
        "cancelled_order_count": int(number(summary.get("cancelled_order_count"))),
        "failed_order_count": int(number(summary.get("failed_order_count"))),
        "order_volume_total": int(number(summary.get("order_volume_total"))),
        "order_filled_volume_total": int(number(summary.get("order_filled_volume_total"))),
        "trade_volume_total": int(number(summary.get("trade_volume_total"))),
        "trade_amount_total": round(number(summary.get("trade_amount_total")), 2),
        "average_trade_price": number(summary.get("average_trade_price")),
        "order_status_counts": summary.get("order_status_counts") if isinstance(summary.get("order_status_counts"), dict) else {},
        "order_direction_counts": summary.get("order_direction_counts") if isinstance(summary.get("order_direction_counts"), dict) else {},
        "trade_direction_counts": summary.get("trade_direction_counts") if isinstance(summary.get("trade_direction_counts"), dict) else {},
        "latest_order": summary.get("latest_order") if isinstance(summary.get("latest_order"), dict) else {},
        "latest_trade": summary.get("latest_trade") if isinstance(summary.get("latest_trade"), dict) else {},
        "manual_review_flags": (summary.get("manual_review_flags") or [])[:8],
        "notes": (summary.get("notes") or [])[:8],
    }


def merge_count_dicts(left, right):
    # type: (Any, Any) -> Dict[str, int]
    result = {}
    for source in (left, right):
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            text = str(key or "")
            if not text:
                continue
            result[text] = int(number(result.get(text))) + int(number(value))
    return result


def latest_activity_item(left, right):
    # type: (Any, Any) -> Dict[str, Any]
    left_data = left if isinstance(left, dict) else {}
    right_data = right if isinstance(right, dict) else {}
    if not left_data:
        return dict(right_data)
    if not right_data:
        return dict(left_data)
    if str(right_data.get("time") or "") >= str(left_data.get("time") or ""):
        return dict(right_data)
    return dict(left_data)


def compact_refresh_status(status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(status, dict):
        return {}
    return {
        "status": status.get("status") or "",
        "timestamp": status.get("timestamp") or "",
        "message": status.get("message") or "",
        "snapshot_path": status.get("snapshot_path") or "",
        "archive_path": status.get("archive_path") or "",
        "details": status.get("details") if isinstance(status.get("details"), dict) else {},
        "read_only": bool(status.get("read_only")),
        "safety_note": status.get("safety_note") or "",
    }


def summarize_plan(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(plan, dict):
        return {}
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    return {
        "trading_date": plan.get("trading_date") or "",
        "decision_status": plan.get("decision_status") or "",
        "official_manual_reference": bool(plan.get("official_manual_reference")),
        "ai_status": (plan.get("ai_review") or {}).get("status") if isinstance(plan.get("ai_review"), dict) else "",
        "recommended_holding_count": summary.get("recommended_holding_count") or summary.get("core_included_count"),
        "review_row_count": summary.get("review_row_count") or summary.get("included_count"),
        "activity_evidence_status": summary.get("activity_evidence_status") or "",
    }


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    counts = report.get("counts") if isinstance(report.get("counts"), dict) else {}
    refresh = report.get("activity_refresh_status") if isinstance(report.get("activity_refresh_status"), dict) else {}
    failure = report.get("failure_diagnostic") if isinstance(report.get("failure_diagnostic"), dict) else {}
    readiness = failure.get("activity_readiness_gate") if isinstance(failure.get("activity_readiness_gate"), dict) else {}
    connection_probe = failure.get("activity_connection_probe") if isinstance(failure.get("activity_connection_probe"), dict) else {}
    support = failure.get("broker_support_request") if isinstance(failure.get("broker_support_request"), dict) else {}
    interpretation = report.get("interpretation") if isinstance(report.get("interpretation"), dict) else {}
    lines = [
        "# AShare Copilot 委托/成交证据状态 {}".format(report.get("trading_date") or ""),
        "",
        "- 生成时间（{}）：{}".format(report.get("time_zone_label") or CHINA_TIME_LABEL, report.get("generated_at") or ""),
        "- 冻结计划：{}；正式：{}；AI：{}".format(
            report.get("plan_path") or "--",
            (report.get("plan_summary") or {}).get("official_manual_reference"),
            (report.get("plan_summary") or {}).get("ai_status") or "--",
        ),
        "- 当前活动快照：{}；日期 {}；匹配目标日：{}".format(
            "有" if report.get("activity_snapshot_available") else "无",
            counts.get("current_snapshot_date") or "--",
            counts.get("current_snapshot_matches_target"),
        ),
        "- 归档快照：{}；匹配目标日：{}".format(counts.get("archive_snapshot_count") or 0, counts.get("date_matched_archive_count") or 0),
        "- 覆盖：当前日 {}，同日归档 {}，仅历史 {}，缺口 {}；推荐缺口 {}".format(
            counts.get("current_day_supported_count") or 0,
            counts.get("date_matched_archive_supported_count") or 0,
            counts.get("historical_only_count") or 0,
            counts.get("missing_count") or 0,
            counts.get("recommended_missing_count") or 0,
        ),
        "- 上次刷新：{}；{}；{}".format(
            refresh.get("status") or "--",
            refresh.get("timestamp") or "--",
            refresh.get("message") or "--",
        ),
        "- Activity readiness gate: status `{}`; ready_to_probe `{}`; component hint `{}`".format(
            readiness.get("status") or "--",
            readiness.get("ready_to_probe"),
            readiness.get("account_activity_component_hint") or "--",
        ),
        "- Connect-only preflight: status `{}`; connection_ok `{}`; attempts `{}`".format(
            connection_probe.get("status") or "--",
            connection_probe.get("connection_ok"),
            connection_probe.get("attempt_count") or 0,
        ),
        "- 解释：{}".format(interpretation.get("message") or ""),
        "",
        "## 逐行证据覆盖",
        "",
        "| 层级 | 代码 | 名称 | 状态 | 当前日委托/成交 | 同日归档委托/成交 | 仅历史委托/成交 | 说明 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report.get("rows") or []:
        status = row.get("activity_status") or {}
        current = row.get("current_day_summary") or {}
        archive = row.get("date_matched_archive_summary") or {}
        history = row.get("historical_archive_summary") or {}
        lines.append("| {} | {} | {} | {} | {} / {} | {} / {} | {} / {} | {} |".format(
            "推荐" if row.get("plan_core") else "复核",
            row.get("code") or "",
            row.get("name") or "",
            status.get("status") or "",
            current.get("order_count", 0),
            current.get("trade_count", 0),
            archive.get("order_count", 0),
            archive.get("trade_count", 0),
            history.get("order_count", 0),
            history.get("trade_count", 0),
            row.get("review_note") or "",
        ))
    lines.extend(["", "## 下一步", ""])
    for action in report.get("next_actions") or []:
        lines.append("- {}".format(action))
    if support:
        observation = support.get("current_observation") if isinstance(support.get("current_observation"), dict) else {}
        lines.extend([
            "",
            "## Broker/QMT Support Request",
            "",
            "- Purpose: {}".format(support.get("purpose") or ""),
            "- Requested capability: {}".format(support.get("requested_capability") or ""),
            "- Not requested: {}".format(", ".join([str(item) for item in (support.get("not_requested") or [])])),
            "- Current observation: miniquote `{}`, minibroker `{}`, minibroker file `{}`, 58610 `{}`, 58600 `{}`, component hint `{}`, connect preflight `{}`/`{}` attempts `{}`".format(
                observation.get("miniquote_running"),
                observation.get("minibroker_running"),
                observation.get("minibroker_file_exists"),
                observation.get("quote_port_58610_open"),
                observation.get("full_client_port_58600_open"),
                observation.get("account_activity_component_hint") or "--",
                observation.get("connection_probe_status") or "--",
                observation.get("connection_probe_ok"),
                observation.get("connection_probe_attempt_count") or 0,
            ),
            "",
            "### Questions",
            "",
        ])
        for item in support.get("questions") or []:
            lines.append("- {}".format(item))
        lines.extend(["", "- Safety note: {}".format(support.get("safe_note") or "")])
    lines.extend([
        "",
        "## 安全边界",
        "",
        "- 本报告只读本地文件，不连接 QMT，不读取账户，不调用 AI，不生成任何交易指令。",
        "- timeout/failed/running 只是刷新诊断，不是委托/成交证据。",
        "- 没有快照或同日归档时，必须继续把委托/成交互证标记为缺口，不能解释为没有委托或没有成交。",
        "",
    ])
    return "\n".join(lines)


def load_json(path):
    # type: (Any) -> Dict[str, Any]
    try:
        if path is None:
            return {}
        target = Path(path)
        if not target.exists():
            return {}
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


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


def number(value):
    # type: (Any) -> float
    try:
        if value is None or value == "":
            return 0.0
        return float(value)
    except Exception:
        return 0.0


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
    raise SystemExit(main())
