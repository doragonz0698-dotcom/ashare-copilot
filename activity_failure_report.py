import argparse
import csv
import inspect
import io
import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from qmt_activity_interface_report import build_xttrader_interface_capability
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_ACTIVITY_SNAPSHOT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ACTIVITY_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_EVIDENCE_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-evidence-latest.yaml"
DEFAULT_ACTIVITY_READINESS_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.yaml"
DEFAULT_ACTIVITY_INTERFACE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.md"
DEFAULT_QMT_ROOT = Path(r"D:\DFZQxtqmt_client_real_win64")
QMT_RUNTIME_PROCESS_NAMES = (
    "XtItClient.exe",
    "XtMiniQmt.exe",
    "miniquote.exe",
    "minibroker.exe",
)
QMT_RUNTIME_PORTS = (58610, 58600)
QMT_RUNTIME_COMPONENT_FILES = (
    ("minibroker.exe", "bin.x64/minibroker.exe", "MiniQMT broker/account activity process"),
    ("BrokerProxy.exe", "bin.x64/BrokerProxy.exe", "QMT broker proxy process"),
    ("BrokerService.dll", "bin.x64/BrokerService.dll", "broker service library"),
    ("TradeClient.dll", "bin.x64/TradeClient.dll", "full trading client library"),
    ("TradeClient_mini.dll", "bin.x64/TradeClient_mini.dll", "MiniQMT trading client library"),
)


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_activity_failure_report(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot activity failure report")
    print("status={}".format((report.get("classification") or {}).get("status") or ""))
    print("evidence_level={}".format((report.get("classification") or {}).get("evidence_level") or ""))
    print("snapshot_available={}".format((report.get("local_files") or {}).get("snapshot_available")))
    print("archive_count={}".format((report.get("local_files") or {}).get("archive_snapshot_count") or 0))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only diagnosis for missing QMT order/trade activity evidence.")
    parser.add_argument("--date", default="", help="Target trading date, YYYY-MM-DD. Used only for date-matched archive checks.")
    parser.add_argument("--activity-snapshot", default=str(DEFAULT_ACTIVITY_SNAPSHOT), help="Current activity snapshot YAML.")
    parser.add_argument("--activity-status", default=str(DEFAULT_ACTIVITY_STATUS), help="Activity refresh status YAML.")
    parser.add_argument("--activity-archive-dir", default=str(DEFAULT_ACTIVITY_ARCHIVE_DIR), help="Activity archive directory.")
    parser.add_argument("--activity-evidence-report", default=str(DEFAULT_ACTIVITY_EVIDENCE_REPORT), help="Latest activity evidence coverage report YAML.")
    parser.add_argument("--activity-readiness-report", default=str(DEFAULT_ACTIVITY_READINESS_REPORT), help="Latest activity readiness gate YAML.")
    parser.add_argument("--activity-connection-probe", default=str(DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT), help="Latest connect-only XtTrader preflight YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_activity_failure_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    snapshot_path = Path(args.activity_snapshot)
    status_path = Path(args.activity_status)
    archive_dir = Path(args.activity_archive_dir)
    evidence_path = Path(args.activity_evidence_report)
    readiness_path = Path(args.activity_readiness_report)
    connection_probe_path = Path(args.activity_connection_probe)
    snapshot = load_yaml(snapshot_path)
    refresh_status = load_yaml(status_path)
    evidence_report = load_yaml(evidence_path)
    readiness_report = load_yaml(readiness_path)
    connection_probe_report = load_yaml(connection_probe_path)
    connection_probe = compact_activity_connection_probe(connection_probe_report)
    archives = load_archive_summaries(archive_dir)
    evidence_report_date = str(evidence_report.get("trading_date") or "")
    target_date = str(args.date or china_today())
    target_date_source = "argument" if args.date else "china_today"
    local_files = build_local_file_status(snapshot_path, snapshot, status_path, refresh_status, archive_dir, archives, target_date)
    classification = classify_failure(local_files, refresh_status, evidence_report)
    interface_capability = build_xttrader_interface_capability()
    runtime_status = build_qmt_runtime_status()
    broker_support_request = build_broker_support_request(runtime_status, interface_capability, classification, connection_probe)
    return {
        "report_type": "activity_failure_diagnostic",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "target_date": target_date,
        "target_date_source": target_date_source,
        "activity_evidence_report_trading_date": evidence_report_date,
        "classification": classification,
        "local_files": local_files,
        "activity_refresh_status": compact_refresh_status(refresh_status),
        "activity_evidence_report_path": str(evidence_path),
        "activity_evidence_report_available": bool(evidence_report),
        "activity_evidence_counts": evidence_report.get("counts") if isinstance(evidence_report.get("counts"), dict) else {},
        "activity_readiness_report_path": str(readiness_path),
        "activity_readiness_gate": compact_activity_readiness(readiness_report),
        "activity_connection_probe_report_path": str(connection_probe_path),
        "activity_connection_probe": connection_probe,
        "activity_interface_report_path": str(DEFAULT_ACTIVITY_INTERFACE_REPORT),
        "xttrader_interface_capability": interface_capability,
        "qmt_runtime_status": runtime_status,
        "broker_support_request": broker_support_request,
        "likely_causes": build_likely_causes(classification, refresh_status, local_files, runtime_status, connection_probe),
        "next_actions": build_next_actions(classification, refresh_status, local_files, runtime_status, connection_probe),
        "decision_chain_effect": build_decision_chain_effect(classification, evidence_report),
        "history_policy": {
            "qmt_official_methods_seen": interface_capability.get("summary") or "Current local xttrader methods are treated as current-day read-only order/trade queries.",
            "longer_history_source": "Longer order/trade history must be accumulated from daily local activity archives unless a broker-supported historical query is later verified.",
            "broker_historical_backfill_available": bool(interface_capability.get("historical_order_trade_methods")),
            "missing_is_not_no_activity": True,
            "status_file_is_not_evidence": True,
        },
        "safety_boundary": {
            "read_only_report": True,
            "does_not_query_qmt": True,
            "does_not_read_accounts": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_read_credentials": True,
        },
}


def build_qmt_runtime_status():
    # type: () -> Dict[str, Any]
    processes = inspect_runtime_processes()
    process_map = dict((item.get("name"), item) for item in processes if item.get("name"))
    ports = inspect_runtime_ports()
    port_map = dict((int(item.get("port") or 0), item) for item in ports)
    components = inspect_runtime_component_files(DEFAULT_QMT_ROOT)
    component_map = dict((item.get("name"), item) for item in components if item.get("name"))
    miniquote_running = bool(process_map.get("miniquote.exe"))
    minibroker_running = bool(process_map.get("minibroker.exe"))
    xtmini_running = bool(process_map.get("XtMiniQmt.exe"))
    quote_port_open = bool((port_map.get(58610) or {}).get("open"))
    full_client_port_open = bool((port_map.get(58600) or {}).get("open"))
    minibroker_file_exists = bool((component_map.get("minibroker.exe") or {}).get("exists"))
    brokerproxy_file_exists = bool((component_map.get("BrokerProxy.exe") or {}).get("exists"))
    if minibroker_running:
        account_activity_hint = "broker_process_seen"
    elif xtmini_running or miniquote_running or quote_port_open:
        account_activity_hint = "quote_service_alive_broker_process_missing"
    else:
        account_activity_hint = "qmt_runtime_not_clearly_alive"
    if minibroker_running:
        component_hint = "broker_component_running"
    elif minibroker_file_exists:
        component_hint = "broker_component_installed_not_running"
    else:
        component_hint = "broker_component_not_found"
    return {
        "checked_without_account_connection": True,
        "processes": processes,
        "ports": ports,
        "component_files": components,
        "miniquote_running": miniquote_running,
        "minibroker_running": minibroker_running,
        "xtmini_running": xtmini_running,
        "minibroker_file_exists": minibroker_file_exists,
        "brokerproxy_file_exists": brokerproxy_file_exists,
        "quote_port_58610_open": quote_port_open,
        "full_client_port_58600_open": full_client_port_open,
        "account_activity_service_hint": account_activity_hint,
        "account_activity_component_hint": component_hint,
        "summary": runtime_status_summary(miniquote_running, minibroker_running, xtmini_running, quote_port_open, full_client_port_open),
        "safe_note": "This check inspects local process names, TCP ports, and expected component file presence only. It does not start components, connect to XtQuantTrader, query accounts, read activity, or send broker commands.",
    }


def runtime_status_summary(miniquote_running, minibroker_running, xtmini_running, quote_port_open, full_client_port_open):
    # type: (bool, bool, bool, bool, bool) -> str
    if (miniquote_running or quote_port_open) and not minibroker_running:
        return "Quote runtime appears alive, but the broker/account activity process was not observed."
    if minibroker_running:
        return "Broker/account activity process was observed; if activity still fails, retry the read-only probe and inspect the sanitized error."
    if xtmini_running:
        return "MiniQMT shell is running, but quote/account sub-process state is incomplete."
    if full_client_port_open:
        return "Full-client local port is open, but MiniQMT quote/account process state is incomplete."
    return "QMT quote/account runtime was not clearly observed from local processes and ports."


def inspect_runtime_processes():
    # type: () -> List[Dict[str, Any]]
    wanted = dict((name.lower(), name) for name in QMT_RUNTIME_PROCESS_NAMES)
    tasklist = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tasklist.exe")
    command = [tasklist if os.path.exists(tasklist) else "tasklist", "/FO", "CSV"]
    try:
        output = subprocess.check_output(command, stderr=subprocess.STDOUT)
        text = output.decode("gbk", errors="replace")
    except Exception as exc:
        return inspect_runtime_processes_with_powershell(wanted, str(exc))

    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for item in reader:
        image = str(item.get("Image Name") or "").strip()
        canonical = wanted.get(image.lower())
        if canonical:
            rows.append({
                "name": canonical,
                "pid": str(item.get("PID") or "").strip(),
                "status": "running",
                "detail": "",
            })
    return rows


def inspect_runtime_processes_with_powershell(wanted, first_error):
    # type: (Dict[str, str], str) -> List[Dict[str, Any]]
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-Process | Select-Object ProcessName,Id | ConvertTo-Csv -NoTypeInformation",
    ]
    try:
        output = subprocess.check_output(command, stderr=subprocess.STDOUT)
        text = output.decode("utf-8", errors="replace")
    except Exception as exc:
        return [{"name": "process-check", "pid": "", "status": "error", "detail": "{}; {}".format(first_error, exc)}]

    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for item in reader:
        process_name = str(item.get("ProcessName") or "").strip()
        image = process_name if process_name.lower().endswith(".exe") else "{}.exe".format(process_name)
        canonical = wanted.get(image.lower())
        if canonical:
            rows.append({
                "name": canonical,
                "pid": str(item.get("Id") or "").strip(),
                "status": "running",
                "detail": "tasklist unavailable; used PowerShell Get-Process fallback",
            })
    return rows


def inspect_runtime_ports():
    # type: () -> List[Dict[str, Any]]
    return [
        {
            "port": port,
            "open": local_port_is_open(port),
            "role": "MiniQMT/miniquote quote service" if port == 58610 else "full QMT local service candidate",
        }
        for port in QMT_RUNTIME_PORTS
    ]


def inspect_runtime_component_files(root):
    # type: (Path) -> List[Dict[str, Any]]
    rows = []
    for name, relative_path, role in QMT_RUNTIME_COMPONENT_FILES:
        path = root / relative_path
        item = {
            "name": name,
            "path": str(path),
            "exists": path.exists(),
            "role": role,
            "size": 0,
        }  # type: Dict[str, Any]
        if path.exists():
            try:
                item["size"] = int(path.stat().st_size)
            except Exception:
                item["size"] = 0
        rows.append(item)
    return rows


def local_port_is_open(port):
    # type: (int) -> bool
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.2)
    try:
        return sock.connect_ex(("127.0.0.1", int(port))) == 0
    except Exception:
        return False
    finally:
        try:
            sock.close()
        except Exception:
            pass


def infer_xttrader_method_scope(cls, name):
    # type: (Any, str) -> str
    method = getattr(cls, name, None)
    if method is None:
        return "missing"
    text = ""
    try:
        text = inspect.getdoc(method) or ""
    except Exception:
        text = ""
    if not text:
        try:
            text = inspect.getsource(method)
        except Exception:
            text = ""
    compact = " ".join(str(text or "").split())
    if "当日" in compact or "å½“æ—¥" in compact:
        return "current_day"
    if has_history_token(compact):
        return "historical_or_range"
    return "unknown"


def has_history_token(value):
    # type: (Any) -> bool
    text = str(value or "")
    lower = text.lower()
    return (
        "history" in lower
        or "histor" in lower
        or "历史" in text
        or "åŽ†å²" in text
    )


def build_local_file_status(snapshot_path, snapshot, status_path, refresh_status, archive_dir, archives, target_date):
    # type: (Path, Dict[str, Any], Path, Dict[str, Any], Path, List[Dict[str, Any]], str) -> Dict[str, Any]
    snapshot_date = date_prefix_from_text(snapshot.get("timestamp") or snapshot.get("generated_at") if isinstance(snapshot, dict) else "")
    matched_archives = [item for item in archives if target_date and item.get("snapshot_date") == target_date]
    latest_archive_date = ""
    for item in archives:
        if item.get("snapshot_date") and item.get("snapshot_date") > latest_archive_date:
            latest_archive_date = item.get("snapshot_date")
    return {
        "snapshot_path": str(snapshot_path),
        "snapshot_available": bool(snapshot),
        "snapshot_date": snapshot_date,
        "snapshot_matches_target": bool(target_date and snapshot_date == target_date),
        "snapshot_summary": snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {},
        "status_path": str(status_path),
        "status_available": bool(refresh_status),
        "archive_dir": str(archive_dir),
        "archive_dir_available": archive_dir.exists() and archive_dir.is_dir(),
        "archive_snapshot_count": len(archives),
        "date_matched_archive_count": len(matched_archives),
        "latest_archive_date": latest_archive_date,
        "target_date": target_date,
    }


def classify_failure(local_files, refresh_status, evidence_report):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if local_files.get("snapshot_available") and local_files.get("snapshot_matches_target"):
        return classification(
            "current_day_snapshot_available",
            "ready",
            "current_day",
            "A current-day read-only activity snapshot exists. Use it as activity evidence.",
        )
    if local_files.get("date_matched_archive_count"):
        return classification(
            "date_matched_archive_available",
            "warning",
            "date_matched_archive",
            "A date-matched archive exists. It can support same-day review, but a fresh snapshot is still preferred.",
        )
    if local_files.get("snapshot_available") and not local_files.get("snapshot_matches_target"):
        return classification(
            "snapshot_date_mismatch",
            "missing",
            "missing",
            "An activity snapshot file exists, but its date does not match the target trading date.",
        )
    refresh = str((refresh_status or {}).get("status") or "").lower()
    if refresh == "timeout":
        return classification(
            "refresh_timeout_no_snapshot",
            "missing",
            "missing",
            "The last read-only activity refresh timed out and wrote no activity snapshot.",
        )
    if refresh == "failed":
        return classification(
            "refresh_failed_no_snapshot",
            "missing",
            "missing",
            "The last read-only activity refresh failed and wrote no activity snapshot.",
        )
    if refresh == "running":
        return classification(
            "refresh_running_no_snapshot",
            "missing",
            "missing",
            "A read-only activity refresh was marked running but no usable snapshot is available.",
        )
    if local_files.get("archive_snapshot_count"):
        return classification(
            "historical_archives_only",
            "warning",
            "historical_only",
            "Historical activity archives exist, but none matches the target trading date.",
        )
    if evidence_report and (evidence_report.get("counts") or {}).get("missing_count"):
        return classification(
            "coverage_report_missing_all_rows",
            "missing",
            "missing",
            "The activity coverage report shows missing rows and no usable activity snapshot/archive.",
        )
    return classification(
        "not_attempted_no_snapshot",
        "missing",
        "missing",
        "No read-only activity snapshot, date-matched archive, or recorded successful refresh is available.",
    )


def classification(status, audit_status, evidence_level, message):
    # type: (str, str, str, str) -> Dict[str, Any]
    return {
        "status": status,
        "audit_status": audit_status,
        "evidence_level": evidence_level,
        "message": message,
        "missing_is_not_no_activity": evidence_level == "missing",
    }


def build_likely_causes(classification_obj, refresh_status, local_files, runtime_status=None, connection_probe=None):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Any, Any) -> List[str]
    status = classification_obj.get("status") or ""
    details = refresh_status.get("details") if isinstance(refresh_status.get("details"), dict) else {}
    runtime = runtime_status if isinstance(runtime_status, dict) else {}
    probe = connection_probe if isinstance(connection_probe, dict) else {}
    causes = []
    if status == "refresh_timeout_no_snapshot":
        causes.append("QMT quote/live-holdings can be alive while the read-only order/trade query is blocked, slow, or unavailable.")
        causes.append("Dashboard live-holdings session reached the activity query timeout before QMT returned current-day orders/trades.")
    if status == "refresh_failed_no_snapshot":
        causes.append("The local QMT read-only account/activity query channel did not connect or returned an exception.")
    if str(details.get("refresh_mode") or "") == "dashboard_live_holdings_session":
        causes.append("The failed attempt reused the dashboard live-holdings session, so the issue is specifically the activity/order-trade query step, not necessarily quotes.")
    if details.get("error_type"):
        causes.append("Last sanitized error type: {}.".format(details.get("error_type")))
    message = str(refresh_status.get("message") or "")
    if "-1" in message or "connect failed" in message.lower():
        causes.append("QMT xttrader connect result suggests the account-query channel was unavailable in that session.")
    if runtime.get("quote_port_58610_open") and not runtime.get("minibroker_running"):
        causes.append("MiniQMT quote service is visible, but minibroker.exe was not observed; quote availability and account/activity availability are separate.")
        if runtime.get("minibroker_file_exists"):
            causes.append("minibroker.exe exists in the QMT installation but is not running, so this looks more like login/permission/service-start state than a missing installation file.")
    elif runtime.get("account_activity_service_hint"):
        causes.append("Runtime hint: {}.".format(runtime.get("account_activity_service_hint")))
    if probe.get("available"):
        if probe.get("connection_ok"):
            causes.append("A connect-only XtTrader preflight succeeded, but usable order/trade activity evidence still requires a real read-only snapshot or date-matched archive.")
        else:
            attempt_results = format_connection_probe_attempt_results(probe)
            causes.append("The short connect-only XtTrader preflight also failed: status `{}`; attempts `{}`.".format(
                probe.get("status") or "--",
                ", ".join(attempt_results) or "--",
            ))
    if not local_files.get("archive_dir_available"):
        causes.append("No local activity archive directory exists yet, so historical order/trade samples have not been accumulated.")
    if not causes:
        causes.append("No local evidence proves current-day activity access; keep the activity cross-check open.")
    return causes


def build_next_actions(classification_obj, refresh_status, local_files, runtime_status=None, connection_probe=None):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Any, Any) -> List[str]
    status = classification_obj.get("status") or ""
    runtime = runtime_status if isinstance(runtime_status, dict) else {}
    probe = connection_probe if isinstance(connection_probe, dict) else {}
    actions = []
    if status in ("current_day_snapshot_available", "date_matched_archive_available"):
        actions.append("Rerun the activity evidence report and use the snapshot/archive rows to cross-check plan quantities, order status, fills, cancellations, and failed orders.")
        return actions
    actions.append("Keep activity/order-status cross-checks as missing; do not treat the current state as no orders or no trades.")
    if not probe.get("available"):
        actions.append("Run the short no-account connection preflight first: .\\run_activity_connection_probe.ps1 -AutoUserdata")
    elif not probe.get("connection_ok"):
        actions.append("Because the connect-only preflight is unavailable, use the broker/QMT support request before repeatedly retrying the 60-second activity probe.")
    actions.append("Run no-account diagnostics first: .\\run_qmt_diagnostics.ps1 --skip-xtdata")
    if runtime.get("quote_port_58610_open") and not runtime.get("minibroker_running"):
        actions.append("Because quote service is visible but minibroker.exe is missing, restart/login QMT in a mode that starts the broker/account service before retrying activity export.")
        if runtime.get("minibroker_file_exists"):
            actions.append("The minibroker.exe component exists locally, so focus on QMT login context, account service startup, and broker-side MiniQMT/account-query permission instead of reinstalling first.")
    actions.append("When QMT is logged in and stable, retry the explicit read-only export: .\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata")
    actions.append("After a successful export/archive, rerun: .\\run_activity_evidence_report.ps1 --date {} --holding-plan .\\reports\\holding_plan\\{}.json".format(local_files.get("target_date") or "YYYY-MM-DD", local_files.get("target_date") or "YYYY-MM-DD"))
    if str((refresh_status or {}).get("status") or "").lower() == "timeout":
        actions.append("If positions remain readable but activity keeps timing out, ask the broker/QMT support whether current-day entrust/trade query permission or MiniQMT account service is separately gated.")
    return actions


def build_broker_support_request(runtime_status, interface_capability, classification_obj, connection_probe=None):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Any) -> Dict[str, Any]
    runtime = runtime_status if isinstance(runtime_status, dict) else {}
    interface = interface_capability if isinstance(interface_capability, dict) else {}
    classification = classification_obj if isinstance(classification_obj, dict) else {}
    probe = connection_probe if isinstance(connection_probe, dict) else {}
    probe_safety = probe.get("safety_boundary") if isinstance(probe.get("safety_boundary"), dict) else {}
    requested_capability = "Read-only current-day entrust/order status and trade/fill query through local XtQuantTrader/QMT account activity services."
    not_requested = [
        "order placement",
        "order cancellation",
        "basket order",
        "pre-order",
        "CSV order",
        "file order",
        "password storage",
        "automated broker login",
    ]
    observation = {
        "activity_failure_status": classification.get("status") or "",
        "activity_evidence_level": classification.get("evidence_level") or "",
        "failure_status": classification.get("status") or "",
        "evidence_level": classification.get("evidence_level") or "",
        "orders_scope": interface.get("orders_scope") or "",
        "trades_scope": interface.get("trades_scope") or "",
        "historical_backfill_available": bool(interface.get("broker_historical_backfill_available")),
        "miniquote_running": bool(runtime.get("miniquote_running")),
        "xtmini_running": bool(runtime.get("xtmini_running")),
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(runtime.get("brokerproxy_file_exists")),
        "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "account_activity_service_hint": runtime.get("account_activity_service_hint") or "",
        "account_activity_component_hint": runtime.get("account_activity_component_hint") or "",
        "connection_probe_available": bool(probe.get("available")),
        "connection_probe_status": probe.get("status") or "",
        "connection_probe_ok": bool(probe.get("connection_ok")),
        "connection_probe_attempt_count": probe.get("attempt_count") or 0,
        "connection_probe_connect_results": format_connection_probe_attempt_results(probe),
        "connection_probe_not_activity_evidence": bool(probe_safety.get("connection_probe_is_not_activity_evidence")),
    }
    questions = [
        "Does this QMT account have permission for local Python/XtQuant read-only account queries such as query_stock_orders and query_stock_trades?",
        "Are current-day entrust/order-status/trade queries available through this broker package, and are they separate from quote permission?",
        "Which client login mode or setting starts minibroker.exe, BrokerProxy.exe, or the account activity service required by local XtQuantTrader queries?",
        "Should local port 58600 be open after a successful account-query-capable login, or is another local service expected?",
        "If quote data works through miniquote/XtMiniQmt on 58610 but minibroker.exe is not running, what account permission, terminal module, or service should be enabled?",
        "Is there any officially supported historical order/trade query API, or should history be accumulated only from successful daily read-only archives?",
    ]
    return {
        "purpose": "Unblock read-only QMT order/trade activity evidence for AShare Copilot decision review.",
        "requested_capability": requested_capability,
        "not_requested": not_requested,
        "current_observation": observation,
        "questions": questions,
        "copy_message_zh": build_support_copy_message(requested_capability, not_requested, observation, questions),
        "safe_note": "The project is asking only for read-only evidence needed by AI/manual review; it does not implement order/cancel/trading execution.",
    }


def build_support_copy_message(requested_capability, not_requested, observation, questions):
    # type: (str, List[str], Dict[str, Any], List[str]) -> str
    try:
        from qmt_support_request import build_copy_message
        return build_copy_message(requested_capability, not_requested, observation, questions)
    except Exception:
        return ""


def format_connection_probe_attempt_results(probe):
    # type: (Dict[str, Any]) -> List[str]
    attempts = probe.get("attempts") if isinstance(probe.get("attempts"), list) else []
    results = []
    for item in attempts[:6]:
        if not isinstance(item, dict):
            continue
        userdata = str(item.get("userdata") or "")
        label = str(item.get("userdata_label") or "")
        if not label and userdata:
            label = Path(userdata).name
        status = str(item.get("status") or "--")
        connect_result = item.get("connect_result")
        if connect_result is None or str(connect_result) == "":
            results.append("{}:{}".format(label or "--", status))
        else:
            results.append("{}:{} result={}".format(label or "--", status, connect_result))
    return results


def build_decision_chain_effect(classification_obj, evidence_report):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    counts = evidence_report.get("counts") if isinstance(evidence_report.get("counts"), dict) else {}
    return {
        "activity_evidence_should_be": classification_obj.get("audit_status") or "missing",
        "can_support_same_day_plan": classification_obj.get("evidence_level") in ("current_day", "date_matched_archive"),
        "recommended_missing_count": counts.get("recommended_missing_count") or 0,
        "missing_count": counts.get("missing_count") or 0,
        "should_block_official_interpretation_as_no_activity": True,
        "ai_package_note": "AI should treat this as an evidence gap unless current-day or date-matched activity evidence exists.",
    }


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
    }


def compact_activity_readiness(report):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(report, dict):
        return {
            "available": False,
            "status": "",
            "ready_to_probe": False,
            "policy": "No readiness gate report was available; activity evidence must still require a real snapshot/archive.",
        }
    runtime = report.get("runtime") if isinstance(report.get("runtime"), dict) else {}
    reasons = report.get("reasons") if isinstance(report.get("reasons"), list) else []
    next_actions = report.get("next_actions") if isinstance(report.get("next_actions"), list) else []
    return {
        "available": True,
        "report_type": report.get("report_type") or "activity_readiness_gate",
        "generated_at": report.get("generated_at") or "",
        "status": report.get("status") or "",
        "ready_to_probe": bool(report.get("ready_to_probe")),
        "quote_runtime_alive": bool(report.get("quote_runtime_alive")),
        "miniquote_running": bool(runtime.get("miniquote_running")),
        "xtmini_running": bool(runtime.get("xtmini_running")),
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(runtime.get("brokerproxy_file_exists")),
        "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "account_activity_component_hint": runtime.get("account_activity_component_hint") or "",
        "reasons": [str(item) for item in reasons[:4]],
        "next_actions": [str(item) for item in next_actions[:4]],
        "broker_support_request": compact_broker_support_request(report.get("broker_support_request")),
        "policy": "Readiness is diagnostic only. A not-ready gate means skip long probes and keep activity evidence missing; it is not proof of no orders or trades.",
    }


def compact_activity_connection_probe(report):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(report, dict):
        return {
            "available": False,
            "status": "",
            "connection_ok": False,
            "attempt_count": 0,
            "policy": "No connect-only preflight report was available; activity evidence still requires a real snapshot/archive.",
        }
    attempts_raw = report.get("attempts") if isinstance(report.get("attempts"), list) else []
    attempts = []
    for item in attempts_raw[:4]:
        if not isinstance(item, dict):
            continue
        userdata = str(item.get("userdata") or "")
        label = Path(userdata).name if userdata else ""
        attempts.append({
            "userdata_label": label,
            "exists": bool(item.get("exists")),
            "status": item.get("status") or "",
            "connect_result": item.get("connect_result"),
            "message": str(item.get("message") or "")[:180],
        })
    selected_userdata = str(report.get("selected_userdata") or "")
    safety = report.get("safety_boundary") if isinstance(report.get("safety_boundary"), dict) else {}
    return {
        "available": True,
        "report_type": report.get("report_type") or "qmt_activity_connection_probe",
        "generated_at": report.get("generated_at") or "",
        "status": report.get("status") or "",
        "connection_ok": bool(report.get("connection_ok")),
        "import_ok": bool(report.get("import_ok")),
        "selected_userdata_label": Path(selected_userdata).name if selected_userdata else "",
        "auto_userdata": bool(report.get("auto_userdata")),
        "connect_retries": report.get("connect_retries") or 0,
        "connect_timeout_seconds": report.get("connect_timeout_seconds") or 0,
        "attempt_count": len(attempts_raw),
        "attempts": attempts,
        "interpretation": report.get("interpretation") or "",
        "safety_boundary": {
            "read_only": bool(safety.get("read_only")),
            "connect_only": bool(safety.get("connect_only")),
            "does_not_query_accounts": bool(safety.get("does_not_query_accounts")),
            "does_not_read_orders": bool(safety.get("does_not_read_orders")),
            "does_not_read_trades": bool(safety.get("does_not_read_trades")),
            "does_not_call_ai": bool(safety.get("does_not_call_ai")),
            "does_not_create_orders": bool(safety.get("does_not_create_orders")),
            "does_not_cancel_orders": bool(safety.get("does_not_cancel_orders")),
            "does_not_read_credentials": bool(safety.get("does_not_read_credentials")),
            "connection_probe_is_not_activity_evidence": bool(safety.get("connection_probe_is_not_activity_evidence")),
        },
        "policy": "Connect-only preflight is diagnostic only. It does not read positions/orders/trades and never counts as activity evidence.",
    }


def compact_broker_support_request(request):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(request, dict):
        return {}
    observation = request.get("current_observation") if isinstance(request.get("current_observation"), dict) else {}
    questions = request.get("questions") if isinstance(request.get("questions"), list) else []
    copy_message_zh = str(request.get("copy_message_zh") or "").strip()
    return {
        "available": True,
        "purpose": request.get("purpose") or "",
        "requested_capability": request.get("requested_capability") or "",
        "not_requested": [str(item) for item in (request.get("not_requested") or [])[:8]],
        "current_observation": observation,
        "questions": [str(item) for item in questions[:6]],
        "copy_message_zh": copy_message_zh[:4000],
        "safe_note": request.get("safe_note") or "",
    }


def load_archive_summaries(directory):
    # type: (Path) -> List[Dict[str, Any]]
    if not directory.exists() or not directory.is_dir():
        return []
    result = []
    for path in sorted(directory.glob("*.yaml")):
        data = load_yaml(path)
        if not data:
            continue
        timestamp = str(data.get("timestamp") or data.get("generated_at") or "")
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
        result.append({
            "path": str(path),
            "timestamp": timestamp,
            "snapshot_date": date_prefix_from_text(timestamp),
            "order_count": summary.get("order_count") or 0,
            "trade_count": summary.get("trade_count") or 0,
            "code_count": summary.get("code_count") or 0,
        })
    return result


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    classification_obj = report.get("classification") if isinstance(report.get("classification"), dict) else {}
    local_files = report.get("local_files") if isinstance(report.get("local_files"), dict) else {}
    refresh = report.get("activity_refresh_status") if isinstance(report.get("activity_refresh_status"), dict) else {}
    effect = report.get("decision_chain_effect") if isinstance(report.get("decision_chain_effect"), dict) else {}
    interface = report.get("xttrader_interface_capability") if isinstance(report.get("xttrader_interface_capability"), dict) else {}
    runtime = report.get("qmt_runtime_status") if isinstance(report.get("qmt_runtime_status"), dict) else {}
    readiness = report.get("activity_readiness_gate") if isinstance(report.get("activity_readiness_gate"), dict) else {}
    connection_probe = report.get("activity_connection_probe") if isinstance(report.get("activity_connection_probe"), dict) else {}
    support = report.get("broker_support_request") if isinstance(report.get("broker_support_request"), dict) else {}
    lines = [
        "# AShare Copilot activity failure diagnostic {}".format(report.get("target_date") or ""),
        "",
        "- Generated at ({}): {}".format(report.get("time_zone_label") or CHINA_TIME_LABEL, report.get("generated_at") or ""),
        "- Status: `{}` / evidence `{}`".format(classification_obj.get("status") or "", classification_obj.get("evidence_level") or ""),
        "- Message: {}".format(classification_obj.get("message") or ""),
        "- Snapshot: available `{}` date `{}` target match `{}`".format(
            local_files.get("snapshot_available"),
            local_files.get("snapshot_date") or "--",
            local_files.get("snapshot_matches_target"),
        ),
        "- Archives: `{}` total, `{}` date-matched, latest `{}`".format(
            local_files.get("archive_snapshot_count") or 0,
            local_files.get("date_matched_archive_count") or 0,
            local_files.get("latest_archive_date") or "--",
        ),
        "- Last refresh: `{}` at `{}`; {}".format(
            refresh.get("status") or "--",
            refresh.get("timestamp") or "--",
            refresh.get("message") or "--",
        ),
        "- Decision-chain effect: activity evidence should stay `{}`; same-day support `{}`; missing rows `{}`; recommended missing `{}`".format(
            effect.get("activity_evidence_should_be") or "--",
            effect.get("can_support_same_day_plan"),
            effect.get("missing_count") or 0,
            effect.get("recommended_missing_count") or 0,
        ),
        "- XtTrader interface scope: orders `{}`, trades `{}`, historical backfill `{}`".format(
            interface.get("orders_scope") or "--",
            interface.get("trades_scope") or "--",
            interface.get("broker_historical_backfill_available"),
        ),
        "- QMT runtime: miniquote `{}`, minibroker `{}`, 58610 `{}`, 58600 `{}`; hint `{}`".format(
            runtime.get("miniquote_running"),
            runtime.get("minibroker_running"),
            runtime.get("quote_port_58610_open"),
            runtime.get("full_client_port_58600_open"),
            runtime.get("account_activity_service_hint") or "--",
        ),
        "- QMT broker components: minibroker file `{}`, BrokerProxy file `{}`; component hint `{}`".format(
            runtime.get("minibroker_file_exists"),
            runtime.get("brokerproxy_file_exists"),
            runtime.get("account_activity_component_hint") or "--",
        ),
        "- Activity readiness gate: available `{}`, status `{}`, ready_to_probe `{}`, component hint `{}`".format(
            readiness.get("available"),
            readiness.get("status") or "--",
            readiness.get("ready_to_probe"),
            readiness.get("account_activity_component_hint") or "--",
        ),
        "- Connect-only preflight: available `{}`, status `{}`, connection_ok `{}`, attempts `{}`".format(
            connection_probe.get("available"),
            connection_probe.get("status") or "--",
            connection_probe.get("connection_ok"),
            connection_probe.get("attempt_count") or 0,
        ),
        "",
        "## Interface Capability",
        "",
        "- Import OK: `{}`".format(interface.get("import_ok")),
        "- Read methods: `{}`".format(interface.get("read_methods") or {}),
        "- Historical order/trade method candidates: `{}`".format(interface.get("historical_order_trade_methods") or []),
        "- Summary: {}".format(interface.get("summary") or "--"),
        "- Safety: {}".format(interface.get("safe_note") or "method inspection only"),
        "",
        "## QMT Runtime Status",
        "",
        "- Summary: {}".format(runtime.get("summary") or "--"),
        "- Processes: `{}`".format(runtime.get("processes") or []),
        "- Ports: `{}`".format(runtime.get("ports") or []),
        "- Component files: `{}`".format(runtime.get("component_files") or []),
        "- Safety: {}".format(runtime.get("safe_note") or "process/port inspection only"),
        "",
        "## Connect-Only Preflight",
        "",
        "- Status: `{}`; connection OK `{}`; import OK `{}`; attempts `{}`".format(
            connection_probe.get("status") or "--",
            connection_probe.get("connection_ok"),
            connection_probe.get("import_ok"),
            connection_probe.get("attempt_count") or 0,
        ),
        "- Attempts: `{}`".format(connection_probe.get("attempts") or []),
        "- Interpretation: {}".format(connection_probe.get("interpretation") or "--"),
        "- Policy: {}".format(connection_probe.get("policy") or "diagnostic only"),
        "",
        "## Likely Causes",
        "",
    ]
    for item in report.get("likely_causes") or []:
        lines.append("- {}".format(item))
    lines.extend(["", "## Next Actions", ""])
    for item in report.get("next_actions") or []:
        lines.append("- {}".format(item))
    if support:
        observation = support.get("current_observation") if isinstance(support.get("current_observation"), dict) else {}
        lines.extend([
            "",
            "## Broker/QMT Support Request",
            "",
            "- Purpose: {}".format(support.get("purpose") or ""),
            "- Requested capability: {}".format(support.get("requested_capability") or ""),
            "- Not requested: {}".format(", ".join([str(item) for item in (support.get("not_requested") or [])])),
            "- Current observation: status `{}`, evidence `{}`, orders scope `{}`, trades scope `{}`, miniquote `{}`, minibroker `{}`, minibroker file `{}`, 58610 `{}`, 58600 `{}`, component hint `{}`, connect preflight `{}`/`{}` attempts `{}` results `{}`".format(
                observation.get("failure_status") or "--",
                observation.get("evidence_level") or "--",
                observation.get("orders_scope") or "--",
                observation.get("trades_scope") or "--",
                observation.get("miniquote_running"),
                observation.get("minibroker_running"),
                observation.get("minibroker_file_exists"),
                observation.get("quote_port_58610_open"),
                observation.get("full_client_port_58600_open"),
                observation.get("account_activity_component_hint") or "--",
                observation.get("connection_probe_status") or "--",
                observation.get("connection_probe_ok"),
                observation.get("connection_probe_attempt_count") or 0,
                ", ".join([str(item) for item in (observation.get("connection_probe_connect_results") or [])]) or "--",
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
        "## Safety Boundary",
        "",
        "- This diagnostic reads local files only.",
        "- It does not query QMT, read accounts, call AI, read credentials, or create any order/trade action.",
        "- A timeout, failed refresh, or missing file is not no-activity evidence.",
        "",
    ])
    return "\n".join(lines)


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    try:
        target = Path(path)
        if not target.exists() or not target.is_file():
            return {}
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, allow_unicode=True, sort_keys=False)


def date_prefix_from_text(value):
    # type: (Any) -> str
    text = str(value or "")
    match = re.search(r"(20\d{2})[-/]?(\d{2})[-/]?(\d{2})", text)
    if not match:
        return ""
    return "{}-{}-{}".format(match.group(1), match.group(2), match.group(3))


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
