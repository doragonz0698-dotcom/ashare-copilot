import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from analysis.historical_activity_contract import historical_activity_contract_ok
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_QMT_RUNTIME = PROJECT_DIR / "reports" / "qmt_runtime" / "qmt-runtime-latest.yaml"
DEFAULT_READINESS = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.yaml"
DEFAULT_CONNECTION_PROBE = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_FAILURE = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.yaml"
DEFAULT_INTERFACE = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_ARCHIVE_INDEX = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_HISTORICAL_CONTRACT = PROJECT_DIR / "reports" / "activity_evidence" / "historical-activity-contract-latest.yaml"
DEFAULT_SUPPORT_REQUEST = PROJECT_DIR / "reports" / "activity_failure" / "qmt-support-request-latest.yaml"
DEFAULT_PARSER_PROBE = PROJECT_DIR / "reports" / "activity_failure" / "activity-parser-probe-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "activity-recovery-plan-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "activity-recovery-plan-latest.md"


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
        description="Build a read-only recovery plan for the QMT order/trade activity evidence gap."
    )
    parser.add_argument("--qmt-runtime", default=str(DEFAULT_QMT_RUNTIME), help="QMT runtime report YAML.")
    parser.add_argument("--activity-readiness", default=str(DEFAULT_READINESS), help="Activity readiness YAML.")
    parser.add_argument("--connection-probe", default=str(DEFAULT_CONNECTION_PROBE), help="Connect-only preflight YAML.")
    parser.add_argument("--activity-failure", default=str(DEFAULT_FAILURE), help="Activity failure report YAML.")
    parser.add_argument("--activity-interface", default=str(DEFAULT_INTERFACE), help="QMT activity interface report YAML.")
    parser.add_argument("--archive-index", default=str(DEFAULT_ARCHIVE_INDEX), help="Activity archive index YAML.")
    parser.add_argument("--historical-contract", default=str(DEFAULT_HISTORICAL_CONTRACT), help="Historical activity evidence contract YAML.")
    parser.add_argument("--support-request", default=str(DEFAULT_SUPPORT_REQUEST), help="Broker/QMT support request YAML.")
    parser.add_argument("--parser-probe", default=str(DEFAULT_PARSER_PROBE), help="Offline activity parser probe YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    paths = {
        "qmt_runtime": Path(args.qmt_runtime),
        "activity_readiness": Path(args.activity_readiness),
        "connection_probe": Path(args.connection_probe),
        "activity_failure": Path(args.activity_failure),
        "activity_interface": Path(args.activity_interface),
        "archive_index": Path(args.archive_index),
        "historical_contract": Path(args.historical_contract),
        "support_request": Path(args.support_request),
        "parser_probe": Path(args.parser_probe),
    }
    qmt_runtime = load_yaml(paths["qmt_runtime"])
    readiness = load_yaml(paths["activity_readiness"])
    connection_probe = load_yaml(paths["connection_probe"])
    failure = load_yaml(paths["activity_failure"])
    interface = load_yaml(paths["activity_interface"])
    archive_index = load_yaml(paths["archive_index"])
    historical_contract = load_yaml(paths["historical_contract"])
    support_request = load_yaml(paths["support_request"])
    parser_probe = load_yaml(paths["parser_probe"])
    quote_layer = build_quote_layer(qmt_runtime, readiness, failure)
    account_layer = build_account_activity_layer(readiness, connection_probe, failure)
    interface_layer = build_interface_layer(interface, failure)
    historical_layer = build_historical_layer(archive_index)
    parser_layer = build_parser_layer(parser_probe)
    historical_contract_layer = build_historical_contract_layer(historical_contract)
    status = classify_status(quote_layer, account_layer, interface_layer, historical_layer)
    blockers = build_blockers(account_layer, interface_layer, historical_layer, parser_layer, historical_contract_layer)
    next_steps = build_next_steps(status, account_layer, interface_layer, historical_layer, parser_layer, historical_contract_layer)
    support = build_support_summary(support_request, readiness)
    return {
        "report_type": "activity_evidence_recovery_plan",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "status": status,
        "status_label": status_label(status),
        "purpose": "Make the order/trade activity evidence gap actionable without pretending missing evidence is complete.",
        "quote_layer": quote_layer,
        "account_activity_layer": account_layer,
        "interface_layer": interface_layer,
        "historical_layer": historical_layer,
        "parser_layer": parser_layer,
        "historical_contract_layer": historical_contract_layer,
        "support_request": support,
        "blockers": blockers,
        "next_steps": next_steps,
        "evidence_files": {key: str(value) for key, value in paths.items()},
        "safety_boundary": {
            "read_only_report": True,
            "does_not_query_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_read_positions": True,
            "does_not_start_qmt_components": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "recovery_plan_is_not_activity_evidence": True,
        },
    }


def build_quote_layer(qmt_runtime, readiness, failure):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    quote_runtime = dict_or_empty(qmt_runtime.get("quote_runtime"))
    runtime = dict_or_empty(qmt_runtime.get("runtime")) or dict_or_empty(readiness.get("runtime")) or dict_or_empty(failure.get("qmt_runtime_status"))
    status = str(quote_runtime.get("status") or qmt_runtime.get("status") or "")
    return {
        "report_available": bool(qmt_runtime or runtime),
        "status": status,
        "quote_service_online": bool(quote_runtime.get("quote_service_online") or qmt_runtime.get("quote_service_online") or readiness.get("quote_runtime_alive")),
        "snapshot_ok": bool(quote_runtime.get("snapshot_ok") or qmt_runtime.get("snapshot_ok")),
        "subscribe_ok": bool(quote_runtime.get("subscribe_ok") or qmt_runtime.get("subscribe_ok")),
        "subscribe_callback_count": int_number(quote_runtime.get("subscribe_callback_count") or qmt_runtime.get("subscribe_callback_count")),
        "miniquote_running": bool(quote_runtime.get("miniquote_running") or runtime.get("miniquote_running")),
        "xtmini_running": bool(quote_runtime.get("xtminiqmt_running") or runtime.get("xtmini_running")),
        "quote_port_58610_open": bool(quote_runtime.get("port_58610_open") or runtime.get("quote_port_58610_open")),
        "activity_ready_hint": qmt_runtime.get("activity_ready_hint")
        or runtime.get("account_activity_component_hint")
        or runtime.get("account_activity_service_hint")
        or "",
    }


def build_account_activity_layer(readiness, connection_probe, failure):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    runtime = dict_or_empty(readiness.get("runtime")) or dict_or_empty(failure.get("qmt_runtime_status"))
    failure_classification = dict_or_empty(failure.get("classification"))
    refresh_status = dict_or_empty(failure.get("activity_refresh_status"))
    compact_probe = dict_or_empty(readiness.get("connection_probe"))
    attempts = list_or_empty(connection_probe.get("attempts"))
    return {
        "readiness_report_available": bool(readiness),
        "ready_to_probe": bool(readiness.get("ready_to_probe")),
        "readiness_status": readiness.get("status") or "",
        "failure_status": failure_classification.get("status") or "",
        "evidence_level": failure_classification.get("evidence_level") or "",
        "last_refresh_status": refresh_status.get("status") or "",
        "last_refresh_message": refresh_status.get("message") or "",
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(runtime.get("brokerproxy_file_exists")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "account_activity_component_hint": runtime.get("account_activity_component_hint") or "",
        "connection_probe_available": bool(connection_probe or compact_probe),
        "connection_probe_status": connection_probe.get("status") or compact_probe.get("status") or "",
        "connection_probe_ok": bool(connection_probe.get("connection_ok") or compact_probe.get("connection_ok")),
        "connection_probe_attempt_count": len(attempts) or int_number(compact_probe.get("attempt_count")),
        "connection_probe_attempt_results": format_attempts(attempts),
        "current_day_snapshot_available": bool(failure.get("snapshot_available")),
        "current_day_activity_is_missing": not bool(failure.get("snapshot_available")),
    }


def build_interface_layer(interface, failure):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    history_policy = dict_or_empty(interface.get("history_policy"))
    interface = dict_or_empty(interface.get("xttrader_interface_capability")) or interface
    if not interface:
        interface = dict_or_empty(failure.get("xttrader_interface_capability"))
    return {
        "report_available": bool(interface),
        "import_ok": bool(interface.get("import_ok")),
        "current_day_methods_ready": bool(history_policy.get("current_day_methods_ready") or interface.get("current_day_methods_ready")),
        "orders_scope": interface.get("orders_scope") or history_policy.get("orders_scope") or "",
        "trades_scope": interface.get("trades_scope") or history_policy.get("trades_scope") or "",
        "historical_backfill_available": bool(
            interface.get("historical_backfill_available")
            or interface.get("broker_historical_backfill_available")
            or history_policy.get("broker_historical_backfill_available")
            or history_policy.get("verified_historical_backfill")
        ),
        "history_candidate_count": int_number(
            interface.get("history_candidate_count")
            or interface.get("historical_method_candidate_count")
            or len(list_or_empty(interface.get("historical_order_trade_methods")))
            or len(list_or_empty(history_policy.get("historical_method_candidates")))
        ),
    }


def build_historical_layer(archive_index):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    coverage = dict_or_empty(archive_index.get("coverage"))
    policy = dict_or_empty(archive_index.get("policy"))
    required = int_number(coverage.get("min_distinct_archive_days_required") or policy.get("min_distinct_archive_days_required"))
    distinct = int_number(coverage.get("distinct_archive_days"))
    return {
        "archive_index_available": bool(archive_index),
        "archive_count": int_number(coverage.get("archive_count")),
        "distinct_archive_days": distinct,
        "required_distinct_archive_days": required,
        "code_count": int_number(coverage.get("code_count")),
        "order_count": int_number(coverage.get("order_count")),
        "trade_count": int_number(coverage.get("trade_count")),
        "archive_policy_ready": bool(coverage.get("archive_policy_ready")),
        "empty_index_is_not_no_activity": bool(policy.get("empty_index_is_not_no_activity")),
        "missing_archives_are_evidence_gap": bool(policy.get("missing_archives_are_evidence_gap")),
        "days_remaining": max(required - distinct, 0) if required else 0,
    }


def build_parser_layer(parser_probe):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = dict_or_empty(parser_probe.get("summary"))
    safety = dict_or_empty(parser_probe.get("safety_boundary"))
    safe = bool(
        safety.get("read_only_report")
        and safety.get("offline_synthetic_cases_only")
        and safety.get("does_not_connect_qmt")
        and safety.get("does_not_query_accounts")
        and safety.get("does_not_read_orders")
        and safety.get("does_not_read_trades")
        and safety.get("does_not_create_orders")
        and safety.get("does_not_cancel_orders")
    )
    return {
        "parser_probe_available": bool(parser_probe),
        "parser_ready": bool(parser_probe.get("parser_ready")),
        "case_count": int_number(summary.get("case_count")),
        "passed_count": int_number(summary.get("passed_count")),
        "failed_count": int_number(summary.get("failed_count")),
        "direction_case_count": int_number(summary.get("direction_case_count")),
        "status_case_count": int_number(summary.get("status_case_count")),
        "scope_case_count": int_number(summary.get("scope_case_count")),
        "safe_offline_probe": safe,
        "parser_probe_is_not_activity_evidence": bool(dict_or_empty(parser_probe.get("policy")).get("parser_probe_is_not_activity_evidence")),
    }


def build_historical_contract_layer(contract_report):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    contract = dict_or_empty(contract_report.get("contract")) or contract_report
    summary = dict_or_empty(contract_report.get("summary"))
    current = dict_or_empty(contract.get("current_state"))
    safety = dict_or_empty(contract_report.get("safety_boundary"))
    allowed_sources = list_or_empty(contract.get("allowed_sources"))
    forbidden = list_or_empty(contract.get("forbidden_substitutes"))
    contract_ok = bool(contract_report.get("contract_ok")) or historical_activity_contract_ok(contract)
    safe = bool(
        safety.get("read_only_report", True)
        and safety.get("does_not_query_qmt", True)
        and safety.get("does_not_query_accounts", True)
        and safety.get("does_not_read_orders", True)
        and safety.get("does_not_read_trades", True)
        and safety.get("does_not_call_ai", True)
        and safety.get("does_not_create_orders", True)
        and safety.get("does_not_cancel_orders", True)
        and safety.get("does_not_read_credentials", True)
        and dict_or_empty(contract.get("safety_boundary")).get("contract_is_not_activity_evidence", True)
    )
    return {
        "contract_report_available": bool(contract_report),
        "contract_version": contract.get("version") or contract_report.get("contract_version") or "",
        "contract_ok": contract_ok,
        "safe_contract_report": safe,
        "evidence_ready": bool(summary.get("evidence_ready") or current.get("evidence_ready")),
        "evidence_level": summary.get("evidence_level") or current.get("evidence_level") or "",
        "distinct_archive_days": int_number(summary.get("distinct_archive_days") or current.get("distinct_archive_days")),
        "required_distinct_archive_days": int_number(summary.get("required_distinct_archive_days") or current.get("required_distinct_archive_days")),
        "archive_policy_ready": bool(summary.get("archive_policy_ready") or current.get("archive_policy_ready")),
        "code_count": int_number(summary.get("code_count") or current.get("code_count")),
        "broker_historical_backfill_available": bool(summary.get("broker_historical_backfill_available") or current.get("broker_historical_backfill_available")),
        "verified_historical_backfill": bool(summary.get("verified_historical_backfill") or current.get("verified_historical_backfill")),
        "allowed_source_count": len(allowed_sources),
        "forbidden_substitute_count": len(forbidden),
    }


def build_support_summary(support_request, readiness):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    support = support_request or dict_or_empty(readiness.get("broker_support_request"))
    return {
        "report_available": bool(support_request),
        "requested_capability": support.get("requested_capability") or "",
        "question_count": len(list_or_empty(support.get("questions"))),
        "questions": list_or_empty(support.get("questions")),
        "copy_message_available": bool(support.get("copy_message_zh")),
    }


def classify_status(quote_layer, account_layer, interface_layer, historical_layer):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    if account_layer.get("current_day_snapshot_available") and historical_layer.get("archive_policy_ready"):
        return "activity_evidence_ready"
    if account_layer.get("ready_to_probe"):
        return "ready_to_collect_current_day_activity"
    if interface_layer.get("current_day_methods_ready") and not account_layer.get("ready_to_probe"):
        return "blocked_by_account_activity_service"
    if quote_layer.get("quote_service_online"):
        return "quote_ready_activity_blocked"
    return "qmt_runtime_not_ready"


def build_blockers(account_layer, interface_layer, historical_layer, parser_layer, historical_contract_layer):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    blockers = []  # type: List[Dict[str, Any]]
    if not account_layer.get("ready_to_probe"):
        blockers.append({
            "key": "account_activity_service_not_ready",
            "severity": "hard",
            "detail": "Read-only account activity probe is not ready; minibroker/58600 or connect-only preflight is unavailable.",
        })
    if account_layer.get("current_day_activity_is_missing"):
        blockers.append({
            "key": "current_day_activity_snapshot_missing",
            "severity": "hard",
            "detail": "No current-day read-only order/trade snapshot is available.",
        })
    if not interface_layer.get("historical_backfill_available"):
        blockers.append({
            "key": "historical_backfill_api_not_verified",
            "severity": "hard",
            "detail": "Local XtQuantTrader inspection has not found a read-like historical order/trade backfill method.",
        })
    if not historical_layer.get("archive_policy_ready"):
        blockers.append({
            "key": "historical_activity_archive_window_incomplete",
            "severity": "hard",
            "detail": "Historical activity sample window is {}/{} distinct archive days.".format(
                historical_layer.get("distinct_archive_days") or 0,
                historical_layer.get("required_distinct_archive_days") or 0,
            ),
        })
    if parser_layer.get("parser_probe_available") and not parser_layer.get("parser_ready"):
        blockers.append({
            "key": "activity_parser_probe_failed",
            "severity": "medium",
            "detail": "Local parser probe failed; order/trade direction or status parsing should be fixed before trusting new activity snapshots.",
        })
    if not historical_contract_layer.get("contract_ok"):
        blockers.append({
            "key": "historical_activity_contract_not_ready",
            "severity": "medium",
            "detail": "Historical activity evidence contract is missing or unsafe; forbidden substitutes are not yet machine-checked.",
        })
    return blockers


def build_next_steps(status, account_layer, interface_layer, historical_layer, parser_layer, historical_contract_layer):
    # type: (str, Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[str]
    steps = []  # type: List[str]
    if status == "ready_to_collect_current_day_activity":
        steps.append(".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata")
    else:
        steps.append(".\\run_activity_readiness.ps1")
        steps.append("Open or re-login QMT in a mode that starts the broker/account activity service, then rerun readiness.")
        steps.append("Use reports\\activity_failure\\qmt-support-request-latest.md with broker/QMT support if readiness remains false.")
    if not interface_layer.get("historical_backfill_available"):
        steps.append("Ask broker/QMT support whether a read-only historical order/trade backfill API exists; otherwise rely on daily archives.")
    if not historical_layer.get("archive_policy_ready"):
        steps.append("After current-day activity snapshots work, archive one successful read-only snapshot per trading day until the 20-day historical window is filled.")
    if not parser_layer.get("parser_probe_available") or not parser_layer.get("parser_ready"):
        steps.append("Run .\\run_activity_parser_probe.ps1 to verify local order/trade text parsing before trusting activity snapshots.")
    if not historical_contract_layer.get("contract_ok"):
        steps.append("Run .\\run_historical_activity_contract_report.ps1 so historical activity evidence sources and forbidden substitutes are machine-checkable.")
    steps.append("Do not treat holdings, cash, quote snapshots, failed probes, or empty archives as no-order/no-trade evidence.")
    return steps


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    lines = [
        "# Activity Evidence Recovery Plan",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Status: `{}` ({})".format(report.get("status") or "", report.get("status_label") or ""),
        "- Purpose: {}".format(report.get("purpose") or ""),
        "",
        "## Summary",
        "",
    ]
    for section_name in ["quote_layer", "account_activity_layer", "interface_layer", "historical_layer", "parser_layer", "historical_contract_layer"]:
        lines.append("### {}".format(section_name))
        section = dict_or_empty(report.get(section_name))
        for key in sorted(section.keys()):
            lines.append("- `{}`: `{}`".format(key, section.get(key)))
        lines.append("")
    lines.extend(["## Blockers", ""])
    for blocker in list_or_empty(report.get("blockers")):
        if isinstance(blocker, dict):
            lines.append("- `{}` [{}]: {}".format(blocker.get("key") or "", blocker.get("severity") or "", blocker.get("detail") or ""))
    if not report.get("blockers"):
        lines.append("- None")
    lines.extend(["", "## Next Steps", ""])
    for item in list_or_empty(report.get("next_steps")):
        lines.append("- {}".format(item))
    lines.extend(["", "## Support Questions", ""])
    support = dict_or_empty(report.get("support_request"))
    for item in list_or_empty(support.get("questions")):
        lines.append("- {}".format(item))
    lines.extend(["", "## Safety Boundary", ""])
    safety = dict_or_empty(report.get("safety_boundary"))
    for key in sorted(safety.keys()):
        lines.append("- `{}`: `{}`".format(key, safety.get(key)))
    return "\n".join(lines) + "\n"


def print_summary(report, output_path, markdown_path):
    # type: (Dict[str, Any], Path, Path) -> None
    historical = dict_or_empty(report.get("historical_layer"))
    account = dict_or_empty(report.get("account_activity_layer"))
    parser = dict_or_empty(report.get("parser_layer"))
    contract = dict_or_empty(report.get("historical_contract_layer"))
    print("AShare Copilot activity recovery plan")
    print("status={}".format(report.get("status") or ""))
    print("ready_to_probe={}".format(account.get("ready_to_probe")))
    print("current_day_snapshot_available={}".format(account.get("current_day_snapshot_available")))
    print("historical_days={}/{}".format(
        historical.get("distinct_archive_days") or 0,
        historical.get("required_distinct_archive_days") or 0,
    ))
    print("parser_ready={}".format(parser.get("parser_ready")))
    print("historical_contract_ok={}".format(contract.get("contract_ok")))
    print("historical_contract_evidence_ready={}".format(contract.get("evidence_ready")))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))


def status_label(status):
    # type: (str) -> str
    labels = {
        "activity_evidence_ready": "current and historical activity evidence ready",
        "ready_to_collect_current_day_activity": "ready to run confirmed read-only activity collection",
        "blocked_by_account_activity_service": "QMT quote path works but account activity service is blocked",
        "quote_ready_activity_blocked": "quote path works but activity evidence is blocked",
        "qmt_runtime_not_ready": "QMT runtime is not ready",
    }
    return labels.get(status, status or "")


def format_attempts(attempts):
    # type: (List[Any]) -> List[str]
    result = []  # type: List[str]
    for item in attempts:
        if not isinstance(item, dict):
            continue
        label = str(item.get("userdata_label") or item.get("userdata") or "--")
        status = str(item.get("status") or "--")
        connect_result = item.get("connect_result")
        if connect_result is None or str(connect_result) == "":
            result.append("{}:{}".format(label, status))
        else:
            result.append("{}:{} result={}".format(label, status, connect_result))
    return result


def load_yaml(path):
    # type: (Path) -> Dict[str, Any]
    try:
        if not path.exists():
            return {}
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def int_number(value):
    # type: (Any) -> int
    try:
        return int(value)
    except Exception:
        return 0


if __name__ == "__main__":
    sys.exit(main())
