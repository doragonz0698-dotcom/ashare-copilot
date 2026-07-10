import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from activity_failure_report import build_qmt_runtime_status, load_yaml, write_yaml
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_STATUS_FILE = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_CONNECTION_PROBE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.md"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_readiness_report(Path(args.status_file), Path(args.connection_probe_report))
    if args.output:
        write_yaml(Path(args.output), report)
    if args.markdown:
        path = Path(args.markdown)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_markdown(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_summary(report)
    return 0 if report.get("ready_to_probe") else 3


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Read-only QMT activity readiness gate. Does not query accounts.")
    parser.add_argument("--status-file", default=str(DEFAULT_STATUS_FILE), help="Last activity refresh status YAML.")
    parser.add_argument("--connection-probe-report", default=str(DEFAULT_CONNECTION_PROBE_REPORT), help="Latest connect-only activity preflight YAML.")
    parser.add_argument("--output", nargs="?", const=str(DEFAULT_OUTPUT), default=str(DEFAULT_OUTPUT), help="Write readiness YAML.")
    parser.add_argument("--markdown", nargs="?", const=str(DEFAULT_MARKDOWN), default=str(DEFAULT_MARKDOWN), help="Write readiness Markdown.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of human summary.")
    return parser.parse_args()


def build_readiness_report(status_path, connection_probe_path=DEFAULT_CONNECTION_PROBE_REPORT):
    # type: (Path, Path) -> Dict[str, Any]
    runtime = build_qmt_runtime_status()
    last_status = load_yaml(status_path)
    connection_probe = load_yaml(Path(connection_probe_path))
    miniquote = bool(runtime.get("miniquote_running"))
    xtmini = bool(runtime.get("xtmini_running"))
    quote_port = bool(runtime.get("quote_port_58610_open"))
    minibroker = bool(runtime.get("minibroker_running"))
    full_port = bool(runtime.get("full_client_port_58600_open"))
    minibroker_file = bool(runtime.get("minibroker_file_exists"))
    component_hint = str(runtime.get("account_activity_component_hint") or "")
    connection_probe_ok = bool(connection_probe.get("connection_ok"))
    connection_probe_status = str(connection_probe.get("status") or "")
    ready = bool(minibroker or full_port or connection_probe_ok)
    quote_alive = bool(miniquote or xtmini or quote_port)
    reasons = []  # type: List[str]
    if connection_probe_ok and not (minibroker or full_port):
        reasons.append("Latest connect-only XtTrader preflight succeeded without reading accounts.")
        reasons.append("A confirmed read-only activity probe is worth retrying even though minibroker/58600 is not visible.")
    elif ready:
        reasons.append("Broker/account runtime is visible, so a confirmed read-only activity probe is worth retrying.")
    elif quote_alive and minibroker_file:
        reasons.append("Quote runtime is alive and broker component files exist, but minibroker.exe is not running.")
        reasons.append("A long read-only activity probe is likely to timeout until QMT starts the broker/account activity service.")
    elif quote_alive:
        reasons.append("Quote runtime is alive, but broker/account component runtime is not visible.")
    else:
        reasons.append("QMT quote/account runtime is not clearly visible.")
    if component_hint:
        reasons.append("Component hint: {}.".format(component_hint))
    if connection_probe and not connection_probe_ok:
        reasons.append("Latest connect-only preflight status: {}.".format(connection_probe_status or "unavailable"))

    next_actions = []  # type: List[str]
    if ready:
        next_actions.append(".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata")
    else:
        next_actions.append("Open or re-login QMT in a context that starts the broker/account service, then rerun this readiness gate.")
        next_actions.append(".\\run_activity_readiness.ps1")
        next_actions.append("Only run the 60-second read-only activity probe after this gate reports ready.")
        if minibroker_file:
            next_actions.append("Because minibroker.exe exists locally, investigate login context, account-service startup, or broker-side account-query permission before reinstalling.")

    support_request = build_broker_support_request(runtime, ready, quote_alive)

    return {
        "report_type": "activity_readiness_gate",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "ready_to_probe": ready,
        "status": "ready_to_retry_activity_probe" if ready else "not_ready_to_retry_activity_probe",
        "quote_runtime_alive": quote_alive,
        "runtime": runtime,
        "connection_probe": compact_connection_probe(connection_probe),
        "last_activity_refresh_status": compact_last_status(last_status),
        "reasons": reasons,
        "next_actions": next_actions,
        "broker_support_request": support_request,
        "safety_boundary": {
            "read_only": True,
            "does_not_query_accounts": True,
            "does_not_read_activity": True,
            "does_not_start_qmt_components": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_read_credentials": True,
        },
    }


def build_broker_support_request(runtime, ready, quote_alive):
    # type: (Dict[str, Any], bool, bool) -> Dict[str, Any]
    requested_capability = "Read-only current-day order status and trade/fill query through the local QMT/XtQuant account activity channel."
    not_requested = [
        "order placement",
        "order cancellation",
        "basket orders",
        "pre-orders",
        "CSV/file orders",
        "password handling",
        "broker account login automation",
    ]
    observation = {
        "quote_runtime_alive": bool(quote_alive),
        "ready_to_probe": bool(ready),
        "miniquote_running": bool(runtime.get("miniquote_running")),
        "xtmini_running": bool(runtime.get("xtmini_running")),
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(runtime.get("brokerproxy_file_exists")),
        "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "account_activity_component_hint": runtime.get("account_activity_component_hint") or "",
    }
    questions = [
        "Does this QMT account have permission for local Python/XtQuant read-only account queries for current-day entrust/order status and trades?",
        "Which login mode or terminal module should start minibroker.exe or the broker/account activity service in ThinkTrader QMT?",
        "After successful login, should minibroker.exe, BrokerProxy.exe, or local port 58600 be visible for read-only XtQuantTrader query_stock_orders/query_stock_trades?",
        "Is MiniQMT account-query permission separate from the normal QMT terminal login and quote permission?",
        "If quote service works on port 58610 but minibroker.exe is not running, what broker-side permission or client setting should be checked?",
    ]
    return {
        "purpose": "Unblock read-only current-day order/trade activity evidence for local portfolio review.",
        "requested_capability": requested_capability,
        "not_requested": not_requested,
        "current_observation": observation,
        "questions": questions,
        "copy_message_zh": build_support_copy_message(requested_capability, not_requested, observation, questions),
        "safe_note": "This support request is about read-only diagnostics only; it does not require or request trading execution permission.",
    }


def build_support_copy_message(requested_capability, not_requested, observation, questions):
    # type: (str, List[str], Dict[str, Any], List[str]) -> str
    try:
        from qmt_support_request import build_copy_message
        return build_copy_message(requested_capability, not_requested, observation, questions)
    except Exception:
        return ""


def compact_last_status(status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(status, dict):
        return {}
    return {
        "status": status.get("status") or "",
        "timestamp": status.get("timestamp") or "",
        "message": status.get("message") or "",
        "read_only": bool(status.get("read_only")),
        "snapshot_path": status.get("snapshot_path") or "",
        "archive_path": status.get("archive_path") or "",
    }


def compact_connection_probe(report):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(report, dict):
        return {}
    return {
        "available": bool(report),
        "status": report.get("status") or "",
        "generated_at": report.get("generated_at") or "",
        "connection_ok": bool(report.get("connection_ok")),
        "selected_userdata": report.get("selected_userdata") or "",
        "connect_timeout_seconds": report.get("connect_timeout_seconds") or 0,
        "attempt_count": len(report.get("attempts") or []),
        "interpretation": report.get("interpretation") or "",
    }


def print_summary(report):
    # type: (Dict[str, Any]) -> None
    runtime = report.get("runtime") if isinstance(report.get("runtime"), dict) else {}
    print("AShare Copilot activity readiness gate")
    print("generated_at: {} ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""))
    print("status: {}".format(report.get("status") or ""))
    print("ready_to_probe: {}".format(bool(report.get("ready_to_probe"))))
    print(
        "runtime: miniquote={} XtMiniQmt={} minibroker={} minibroker_file={} 58610={} 58600={} component_hint={}".format(
            bool(runtime.get("miniquote_running")),
            bool(runtime.get("xtmini_running")),
            bool(runtime.get("minibroker_running")),
            bool(runtime.get("minibroker_file_exists")),
            bool(runtime.get("quote_port_58610_open")),
            bool(runtime.get("full_client_port_58600_open")),
            runtime.get("account_activity_component_hint") or "--",
        )
    )
    connection = report.get("connection_probe") if isinstance(report.get("connection_probe"), dict) else {}
    if connection:
        print(
            "connection_probe: status={} connection_ok={} attempts={} selected_userdata={}".format(
                connection.get("status") or "--",
                bool(connection.get("connection_ok")),
                connection.get("attempt_count") or 0,
                connection.get("selected_userdata") or "--",
            )
        )
    print("reasons:")
    for item in report.get("reasons") or []:
        print("  - {}".format(item))
    print("next_actions:")
    for item in report.get("next_actions") or []:
        print("  - {}".format(item))
    support = report.get("broker_support_request") if isinstance(report.get("broker_support_request"), dict) else {}
    if support:
        print("broker_support_questions:")
        for item in support.get("questions") or []:
            print("  - {}".format(item))


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    runtime = report.get("runtime") if isinstance(report.get("runtime"), dict) else {}
    support = report.get("broker_support_request") if isinstance(report.get("broker_support_request"), dict) else {}
    connection = report.get("connection_probe") if isinstance(report.get("connection_probe"), dict) else {}
    lines = [
        "# AShare Copilot activity readiness gate",
        "",
        "- Generated at ({}): {}".format(report.get("time_zone_label") or "", report.get("generated_at") or ""),
        "- Status: `{}`".format(report.get("status") or ""),
        "- Ready to retry activity probe: `{}`".format(bool(report.get("ready_to_probe"))),
        "- Runtime: miniquote `{}`, XtMiniQmt `{}`, minibroker `{}`, minibroker file `{}`, 58610 `{}`, 58600 `{}`, component hint `{}`".format(
            bool(runtime.get("miniquote_running")),
            bool(runtime.get("xtmini_running")),
            bool(runtime.get("minibroker_running")),
            bool(runtime.get("minibroker_file_exists")),
            bool(runtime.get("quote_port_58610_open")),
            bool(runtime.get("full_client_port_58600_open")),
            runtime.get("account_activity_component_hint") or "--",
        ),
        "- Connect-only preflight: status `{}`, connection_ok `{}`, attempts `{}`, selected userdata `{}`".format(
            connection.get("status") or "--",
            bool(connection.get("connection_ok")),
            connection.get("attempt_count") or 0,
            connection.get("selected_userdata") or "--",
        ),
        "",
        "## Reasons",
        "",
    ]
    for item in report.get("reasons") or []:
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
            "- Current observation: quote runtime `{}`, ready_to_probe `{}`, minibroker `{}`, minibroker file `{}`, 58610 `{}`, 58600 `{}`, component hint `{}`".format(
                observation.get("quote_runtime_alive"),
                observation.get("ready_to_probe"),
                observation.get("minibroker_running"),
                observation.get("minibroker_file_exists"),
                observation.get("quote_port_58610_open"),
                observation.get("full_client_port_58600_open"),
                observation.get("account_activity_component_hint") or "--",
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
        "## Safety",
        "",
        "- This gate reads local process, port, component-file, and last-status diagnostics only.",
        "- It does not query accounts, read activity, start QMT components, call AI, or create broker actions.",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
