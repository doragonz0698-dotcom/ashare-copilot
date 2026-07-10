import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from qmt_diagnostics import (
    DEFAULT_CODE,
    DEFAULT_QMT_BIN,
    DEFAULT_QMT_ROOT,
    inspect_broker_activity_components,
    inspect_ports,
    inspect_processes,
    inspect_readonly_account_capabilities,
    inspect_xtdata,
)
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "qmt_runtime" / "qmt-runtime-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "qmt_runtime" / "qmt-runtime-latest.md"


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
    quote = report.get("quote_runtime") or {}
    activity = report.get("activity_runtime") or {}
    print("AShare Copilot QMT runtime report")
    print("status={}".format(quote.get("status") or ""))
    print("quote_service_online={}".format(quote.get("quote_service_online")))
    print("snapshot_ok={}".format(quote.get("snapshot_ok")))
    print("subscribe_ok={}".format(quote.get("subscribe_ok")))
    print("subscribe_callback_count={}".format(quote.get("subscribe_callback_count")))
    print("activity_ready_hint={}".format(activity.get("ready_hint") or ""))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only QMT runtime quote/activity diagnostic report.")
    parser.add_argument("--code", default=DEFAULT_CODE, help="Stock code for quote snapshot/subscription probe.")
    parser.add_argument("--qmt-bin", default=DEFAULT_QMT_BIN, help="QMT bin.x64 path, only used as local diagnostic context.")
    parser.add_argument("--qmt-root", default=str(DEFAULT_QMT_ROOT), help="QMT root path, only used as local diagnostic context.")
    parser.add_argument("--qmt-port", type=int, default=58610, help="Preferred local xtdata quote port.")
    parser.add_argument("--seconds", type=int, default=1, help="Subscription probe wait seconds.")
    parser.add_argument("--no-subscribe-test", action="store_true", help="Skip quote subscription probe.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    process_rows = inspect_processes()
    port_rows = inspect_ports(int(args.qmt_port or 0))
    component_rows = inspect_broker_activity_components(args)
    args.skip_xtdata = False
    args.subscribe_test = not bool(args.no_subscribe_test)
    xtdata_status = inspect_xtdata(args, port_rows)
    account_status = inspect_readonly_account_capabilities(args)
    quote_runtime = build_quote_runtime(process_rows, port_rows, xtdata_status)
    activity_runtime = build_activity_runtime(process_rows, port_rows, component_rows, account_status)
    return {
        "report_type": "qmt_runtime_quote_activity_diagnostic",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "probe_code": str(args.code or ""),
        "quote_runtime": quote_runtime,
        "activity_runtime": activity_runtime,
        "processes": process_rows,
        "ports": port_rows,
        "broker_activity_components": component_rows,
        "xtdata": xtdata_status,
        "xttrader_readonly_capability": account_status,
        "safety_boundary": {
            "read_only": True,
            "does_not_query_accounts": True,
            "does_not_read_positions": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_start_qmt_components": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "report_is_diagnostic_not_activity_evidence": True,
        },
    }


def build_quote_runtime(process_rows, port_rows, xtdata_status):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    process_names = set(str(row.get("name") or "").lower() for row in process_rows if isinstance(row, dict))
    open_ports = set(int(row.get("port")) for row in port_rows if isinstance(row, dict) and row.get("open"))
    callback_count = int_number(xtdata_status.get("subscribe_callback_count"))
    quote_service_online = (
        "miniquote.exe" in process_names
        and "xtminiqmt.exe" in process_names
        and 58610 in open_ports
        and bool(xtdata_status.get("import_ok"))
    )
    live_tick_or_snapshot = bool(xtdata_status.get("snapshot_ok")) or callback_count > 0
    subscribe_ok = bool(xtdata_status.get("subscribe_ok"))
    if live_tick_or_snapshot:
        status = "ready"
        label = "live_quote_or_snapshot_proven"
    elif quote_service_online and subscribe_ok:
        status = "warning"
        label = "quote_service_online_no_live_tick"
    elif quote_service_online:
        status = "warning"
        label = "quote_service_online_subscription_unproven"
    else:
        status = "missing"
        label = "quote_service_not_proven"
    return {
        "status": status,
        "label": label,
        "quote_service_online": quote_service_online,
        "live_tick_or_snapshot": live_tick_or_snapshot,
        "miniquote_running": "miniquote.exe" in process_names,
        "xtminiqmt_running": "xtminiqmt.exe" in process_names,
        "port_58610_open": 58610 in open_ports,
        "xtdata_import_ok": bool(xtdata_status.get("import_ok")),
        "snapshot_ok": bool(xtdata_status.get("snapshot_ok")),
        "snapshot_port": int_number(xtdata_status.get("snapshot_port")),
        "snapshot_message": str(xtdata_status.get("snapshot_message") or ""),
        "subscribe_ok": subscribe_ok,
        "subscribe_port": int_number(xtdata_status.get("subscribe_port")),
        "subscribe_result": xtdata_status.get("subscribe_result"),
        "subscribe_callback_count": callback_count,
        "subscribe_message": str(xtdata_status.get("subscribe_message") or ""),
        "interpretation": (
            "A warning state means the local quote service and subscription request are available, "
            "but this run did not prove a live tick or snapshot. This is common outside trading hours and must not be overstated."
        ),
    }


def build_activity_runtime(process_rows, port_rows, component_rows, account_status):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    process_names = set(str(row.get("name") or "").lower() for row in process_rows if isinstance(row, dict))
    open_ports = set(int(row.get("port")) for row in port_rows if isinstance(row, dict) and row.get("open"))
    components = dict((str(row.get("name") or "").lower(), row) for row in component_rows if isinstance(row, dict))
    minibroker_file = bool((components.get("minibroker.exe") or {}).get("exists"))
    minibroker_running = "minibroker.exe" in process_names
    readonly_methods = account_status.get("read_methods") if isinstance(account_status.get("read_methods"), dict) else {}
    readonly_methods_ok = bool(readonly_methods) and all(bool(value) for value in readonly_methods.values())
    if minibroker_running and 58600 in open_ports and readonly_methods_ok:
        ready_hint = "possibly_ready_needs_confirmed_readonly_probe"
    elif minibroker_file and not minibroker_running:
        ready_hint = "broker_component_installed_not_running"
    else:
        ready_hint = "activity_runtime_not_ready"
    return {
        "ready_hint": ready_hint,
        "minibroker_running": minibroker_running,
        "minibroker_file": minibroker_file,
        "port_58600_open": 58600 in open_ports,
        "xttrader_import_ok": bool(account_status.get("import_ok")),
        "readonly_methods_ok": readonly_methods_ok,
        "orders_scope": str(account_status.get("orders_scope") or ""),
        "trades_scope": str(account_status.get("trades_scope") or ""),
        "history_order_trade_methods": account_status.get("history_order_trade_methods") or [],
        "interpretation": (
            "This is only runtime capability context. It is not order/trade activity evidence and does not prove no orders or trades."
        ),
    }


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    quote = report.get("quote_runtime") or {}
    activity = report.get("activity_runtime") or {}
    lines = [
        "# AShare Copilot QMT Runtime Report",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Probe code: `{}`".format(report.get("probe_code") or ""),
        "",
        "## Quote Runtime",
        "",
        "- Status: `{}` / `{}`".format(quote.get("status") or "", quote.get("label") or ""),
        "- Quote service online: `{}`".format(bool(quote.get("quote_service_online"))),
        "- Miniquote running: `{}`".format(bool(quote.get("miniquote_running"))),
        "- XtMiniQmt running: `{}`".format(bool(quote.get("xtminiqmt_running"))),
        "- Port 58610 open: `{}`".format(bool(quote.get("port_58610_open"))),
        "- xtdata import: `{}`".format(bool(quote.get("xtdata_import_ok"))),
        "- Snapshot: `{}` / {}".format(bool(quote.get("snapshot_ok")), quote.get("snapshot_message") or "--"),
        "- Subscribe: `{}` / callbacks `{}` / {}".format(
            bool(quote.get("subscribe_ok")),
            int_number(quote.get("subscribe_callback_count")),
            quote.get("subscribe_message") or "--",
        ),
        "",
        "## Activity Runtime",
        "",
        "- Ready hint: `{}`".format(activity.get("ready_hint") or ""),
        "- minibroker running: `{}`".format(bool(activity.get("minibroker_running"))),
        "- minibroker file: `{}`".format(bool(activity.get("minibroker_file"))),
        "- Port 58600 open: `{}`".format(bool(activity.get("port_58600_open"))),
        "- xttrader import: `{}`".format(bool(activity.get("xttrader_import_ok"))),
        "- Read-only methods: `{}`".format(bool(activity.get("readonly_methods_ok"))),
        "- Historical order/trade methods: `{}`".format(", ".join(activity.get("history_order_trade_methods") or []) or "none"),
        "",
        "## Safety",
        "",
        "- Diagnostic only; no account query, no orders, no cancels, no credentials, no OpenAI call.",
        "- Activity runtime context is not order/trade evidence.",
        "",
    ]
    return "\n".join(lines)


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(payload, file, allow_unicode=True, sort_keys=False)


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


if __name__ == "__main__":
    sys.exit(main())
