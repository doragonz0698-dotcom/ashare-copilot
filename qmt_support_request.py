import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_READINESS = PROJECT_DIR / "reports" / "activity_failure" / "activity-readiness-latest.yaml"
DEFAULT_FAILURE = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.yaml"
DEFAULT_RECOVERY = PROJECT_DIR / "reports" / "activity_failure" / "activity-recovery-plan-latest.yaml"
DEFAULT_CONNECTION = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_INTERFACE = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "qmt-support-request-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "qmt-support-request-latest.md"
SUPPORT_TIME_LABEL = "中国大陆时间/北京时间"

DEFAULT_NOT_REQUESTED = [
    "order placement",
    "order cancellation",
    "basket order",
    "pre-order",
    "CSV order",
    "file order",
    "password storage",
    "automated broker login",
]

DEFAULT_QUESTIONS = [
    "Does this QMT account have permission for local Python/XtQuant read-only account queries such as query_stock_orders and query_stock_trades?",
    "Are current-day entrust/order-status/trade queries available through this broker package, and are they separate from quote permission?",
    "Which client login mode or setting starts minibroker.exe, BrokerProxy.exe, or the account activity service required by local XtQuantTrader queries?",
    "Should local port 58600 be open after a successful account-query-capable login, or is another local service expected?",
    "If quote data works through miniquote/XtMiniQmt on 58610 but minibroker.exe is not running, what account permission, terminal module, or service should be enabled?",
    "Is there any officially supported historical order/trade query API, or should history be accumulated only from successful daily read-only archives?",
]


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
    print("AShare Copilot QMT support request")
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    print("requested_capability={}".format(report.get("requested_capability") or ""))
    print("ready_to_probe={}".format((report.get("current_observation") or {}).get("ready_to_probe")))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(
        description="Build a copy-ready Broker/QMT support request for read-only activity evidence."
    )
    parser.add_argument("--activity-readiness-report", default=str(DEFAULT_READINESS), help="Activity readiness YAML.")
    parser.add_argument("--activity-failure-report", default=str(DEFAULT_FAILURE), help="Activity failure YAML.")
    parser.add_argument("--activity-recovery-plan", default=str(DEFAULT_RECOVERY), help="Latest activity recovery plan YAML.")
    parser.add_argument("--activity-connection-probe", default=str(DEFAULT_CONNECTION), help="Latest connect-only activity probe YAML.")
    parser.add_argument("--qmt-activity-interface", default=str(DEFAULT_INTERFACE), help="Latest QMT activity interface capability YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    readiness_path = Path(args.activity_readiness_report)
    failure_path = Path(args.activity_failure_report)
    recovery_path = Path(args.activity_recovery_plan)
    connection_path = Path(args.activity_connection_probe)
    interface_path = Path(args.qmt_activity_interface)
    readiness = load_yaml(readiness_path)
    failure = load_yaml(failure_path)
    recovery = load_yaml(recovery_path)
    connection_report = load_yaml(connection_path)
    interface_report = load_yaml(interface_path)
    support = choose_support_request(readiness, failure, recovery)
    observation = build_observation(readiness, failure, support, recovery, connection_report, interface_report)
    questions = list_or_empty(support.get("questions")) or list(DEFAULT_QUESTIONS)
    not_requested = list_or_empty(support.get("not_requested")) or list(DEFAULT_NOT_REQUESTED)
    requested_capability = str(
        support.get("requested_capability")
        or "Read-only current-day entrust/order status and trade/fill query through local XtQuantTrader/QMT account activity services."
    )
    copy_message = build_copy_message_clean(requested_capability, not_requested, observation, questions)
    copy_message_encoding_ok = not contains_mojibake_marker(copy_message)
    evidence_files = {
        "activity_readiness_report": str(readiness_path),
        "activity_failure_report": str(failure_path),
        "activity_recovery_plan": str(recovery_path),
        "activity_connection_probe_report": str(connection_path),
        "qmt_activity_interface_report": str(interface_path),
    }
    connection_probe_path = str(failure.get("activity_connection_probe_report_path") or "")
    if connection_probe_path:
        evidence_files["activity_connection_probe_report"] = connection_probe_path
    blocker_context = {
        "recovery_status": recovery.get("status") or "",
        "historical_archive_days": observation.get("historical_archive_days"),
        "required_archive_days": observation.get("required_archive_days"),
        "archive_policy_ready": observation.get("historical_archive_policy_ready"),
        "current_day_snapshot_available": observation.get("current_day_snapshot_available"),
    }
    return {
        "report_type": "qmt_readonly_activity_support_request",
        "generated_at": china_now_iso(),
        "time_zone_label": SUPPORT_TIME_LABEL,
        "purpose": "Ask broker/QMT support how to enable read-only current-day order/trade activity evidence for AShare Copilot.",
        "requested_capability": requested_capability,
        "not_requested": not_requested,
        "current_observation": observation,
        "questions": questions,
        "blocker_context": blocker_context,
        "copy_message_zh": copy_message,
        "copy_message_encoding_ok": copy_message_encoding_ok,
        "copy_message_mojibake_marker_present": not copy_message_encoding_ok,
        "evidence_files": evidence_files,
        "local_next_steps": [
            "Send the copy_message_zh to the broker/QMT support contact or business manager.",
            "After support changes login mode, permission, or service startup, rerun .\\run_activity_readiness.ps1.",
            "Only run .\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata after readiness becomes ready.",
        ],
        "safety_boundary": {
            "read_only": True,
            "does_not_query_accounts": True,
            "does_not_read_activity": True,
            "does_not_start_qmt_components": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "support_request_is_not_activity_evidence": True,
        },
    }


def choose_support_request(readiness, failure, recovery):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    merged = {}  # type: Dict[str, Any]
    for source in (
        dict_or_empty(readiness.get("broker_support_request")),
        dict_or_empty(failure.get("broker_support_request")),
        dict_or_empty(recovery.get("support_request")),
    ):
        for key, value in source.items():
            if value not in (None, "", [], {}):
                merged[key] = value
    return merged


def build_observation(readiness, failure, support, recovery=None, connection_report=None, interface_report=None):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    recovery = dict_or_empty(recovery)
    connection_report = dict_or_empty(connection_report)
    interface_report = dict_or_empty(interface_report)
    observation = dict_or_empty(support.get("current_observation"))
    readiness_gate = readiness or dict_or_empty(failure.get("activity_readiness_gate"))
    runtime = dict_or_empty(failure.get("qmt_runtime_status")) or dict_or_empty(readiness.get("runtime"))
    recovery_quote = dict_or_empty(recovery.get("quote_layer"))
    recovery_account = dict_or_empty(recovery.get("account_activity_layer"))
    recovery_interface = dict_or_empty(recovery.get("interface_layer"))
    recovery_historical = dict_or_empty(recovery.get("historical_layer"))
    connection_probe = (
        connection_report
        or dict_or_empty(failure.get("activity_connection_probe"))
        or dict_or_empty(readiness.get("connection_probe"))
    )
    connection_safety = dict_or_empty(connection_probe.get("safety_boundary"))
    connection_results = format_connection_probe_attempts(connection_probe)
    if not connection_results:
        connection_results = [
            str(item)
            for item in list_or_empty(observation.get("connection_probe_connect_results"))
            if str(item).strip()
        ]
    classification = dict_or_empty(failure.get("classification"))
    refresh_status = dict_or_empty(failure.get("activity_refresh_status"))
    interface_capability = (
        dict_or_empty(failure.get("xttrader_interface_capability"))
        or dict_or_empty(interface_report.get("xttrader_interface_capability"))
    )
    merged = {
        "recovery_plan_status": recovery.get("status") or "",
        "recovery_plan_generated_at": recovery.get("generated_at") or "",
        "activity_failure_status": classification.get("status") or recovery_account.get("failure_status") or "",
        "activity_evidence_level": classification.get("evidence_level") or recovery_account.get("evidence_level") or "",
        "last_refresh_status": refresh_status.get("status") or recovery_account.get("last_refresh_status") or "",
        "last_refresh_message": refresh_status.get("message") or recovery_account.get("last_refresh_message") or "",
        "ready_to_probe": first_present(observation.get("ready_to_probe"), readiness_gate.get("ready_to_probe"), recovery_account.get("ready_to_probe")),
        "readiness_status": readiness_gate.get("status") or recovery_account.get("readiness_status") or "",
        "quote_runtime_alive": first_present(observation.get("quote_runtime_alive"), readiness_gate.get("quote_runtime_alive"), recovery_quote.get("quote_service_online")),
        "miniquote_running": first_present(observation.get("miniquote_running"), runtime.get("miniquote_running"), recovery_quote.get("miniquote_running")),
        "xtmini_running": first_present(observation.get("xtmini_running"), runtime.get("xtmini_running"), recovery_quote.get("xtmini_running")),
        "minibroker_running": first_present(observation.get("minibroker_running"), runtime.get("minibroker_running"), recovery_account.get("minibroker_running")),
        "minibroker_file_exists": first_present(observation.get("minibroker_file_exists"), runtime.get("minibroker_file_exists"), recovery_account.get("minibroker_file_exists")),
        "brokerproxy_file_exists": first_present(observation.get("brokerproxy_file_exists"), runtime.get("brokerproxy_file_exists"), recovery_account.get("brokerproxy_file_exists")),
        "quote_port_58610_open": first_present(observation.get("quote_port_58610_open"), runtime.get("quote_port_58610_open"), recovery_quote.get("quote_port_58610_open")),
        "full_client_port_58600_open": first_present(observation.get("full_client_port_58600_open"), runtime.get("full_client_port_58600_open"), recovery_account.get("full_client_port_58600_open")),
        "account_activity_component_hint": observation.get("account_activity_component_hint")
        or runtime.get("account_activity_component_hint")
        or readiness_gate.get("account_activity_component_hint")
        or recovery_account.get("account_activity_component_hint")
        or "",
        "connection_probe_status": connection_probe.get("status") or recovery_account.get("connection_probe_status") or "",
        "connection_probe_ok": first_present(connection_probe.get("connection_ok"), recovery_account.get("connection_probe_ok")),
        "connection_probe_attempt_count": connection_probe.get("attempt_count") or recovery_account.get("connection_probe_attempt_count") or 0,
        "connection_probe_selected_userdata": connection_probe.get("selected_userdata_label") or connection_probe.get("selected_userdata") or "",
        "connection_probe_generated_at": connection_probe.get("generated_at") or "",
        "connection_probe_connect_results": connection_results,
        "connection_probe_not_activity_evidence": bool(connection_safety.get("connection_probe_is_not_activity_evidence")),
        "connection_probe_interpretation": connection_probe.get("interpretation") or "",
        "orders_scope": interface_capability.get("orders_scope") or recovery_interface.get("orders_scope") or "",
        "trades_scope": interface_capability.get("trades_scope") or recovery_interface.get("trades_scope") or "",
        "historical_backfill_available": bool(interface_capability.get("broker_historical_backfill_available") or recovery_interface.get("historical_backfill_available")),
        "current_day_snapshot_available": bool(recovery_account.get("current_day_snapshot_available")),
        "historical_archive_days": recovery_historical.get("distinct_archive_days"),
        "required_archive_days": recovery_historical.get("required_distinct_archive_days"),
        "historical_archive_policy_ready": bool(recovery_historical.get("archive_policy_ready")),
    }
    return merged


def build_copy_message(requested_capability, not_requested, observation, questions):
    # type: (str, List[str], Dict[str, Any], List[str]) -> str
    connection_results = [
        str(item)
        for item in list_or_empty(observation.get("connection_probe_connect_results"))
        if str(item).strip()
    ]
    connection_result_text = " / ".join(connection_results) if connection_results else "--"
    lines = [
        "您好，我在东方证券迅投 QMT / ThinkTrader QMT 上做本地只读行情和复盘工具，不做自动下单或撤单。",
        "",
        "我需要确认/开通的能力只有：{}".format(requested_capability),
        "",
        "当前本地观察：",
        "- 行情侧可见：miniquote={}，XtMiniQmt={}，本地行情端口 58610={}".format(
            observation.get("miniquote_running"),
            observation.get("xtmini_running"),
            observation.get("quote_port_58610_open"),
        ),
        "- 账户活动侧不可见：minibroker={}，minibroker.exe 文件存在={}，BrokerProxy.exe 文件存在={}，本地 58600={}".format(
            observation.get("minibroker_running"),
            observation.get("minibroker_file_exists"),
            observation.get("brokerproxy_file_exists"),
            observation.get("full_client_port_58600_open"),
        ),
        "- 当前 readiness：{}，最近 activity 状态：{}，证据等级：{}".format(
            observation.get("readiness_status") or "--",
            observation.get("activity_failure_status") or observation.get("last_refresh_status") or "--",
            observation.get("activity_evidence_level") or "--",
        ),
        "- 当前恢复计划：status={}，current_day_snapshot_available={}，historical_archive_days={}/{}，archive_policy_ready={}".format(
            observation.get("recovery_plan_status") or "--",
            observation.get("current_day_snapshot_available"),
            observation.get("historical_archive_days") if observation.get("historical_archive_days") is not None else "--",
            observation.get("required_archive_days") if observation.get("required_archive_days") is not None else "--",
            observation.get("historical_archive_policy_ready"),
        ),
        "- 只连接预检：status={}，connection_ok={}，attempts={}，attempt_results={}，not_activity_evidence={}".format(
            observation.get("connection_probe_status") or "--",
            observation.get("connection_probe_ok"),
            observation.get("connection_probe_attempt_count"),
            connection_result_text,
            observation.get("connection_probe_not_activity_evidence"),
        ),
        "- 本地 XtQuantTrader 接口观察：orders_scope={}，trades_scope={}，historical_backfill_available={}".format(
            observation.get("orders_scope") or "--",
            observation.get("trades_scope") or "--",
            observation.get("historical_backfill_available"),
        ),
        "",
        "请帮确认：",
    ]
    for question in questions:
        lines.append("- {}".format(question))
    lines.extend(
        [
            "",
            "我不需要也不请求以下能力：{}".format("、".join(not_requested) if not_requested else "下单、撤单、篮子单、预埋单、CSV/文件单、密码保存、自动登录"),
            "",
            "安全边界：本项目只需要读取本地只读委托/委托状态/成交快照用于人工复盘和 AI 研究审稿；不会提交订单、撤单、保存密码或自动登录券商账户。",
        ]
    )
    return "\n".join(lines)


def build_copy_message_clean(requested_capability, not_requested, observation, questions):
    # type: (str, List[str], Dict[str, Any], List[str]) -> str
    connection_results = [
        str(item)
        for item in list_or_empty(observation.get("connection_probe_connect_results"))
        if str(item).strip()
    ]
    connection_result_text = " / ".join(connection_results) if connection_results else "--"
    lines = [
        "您好，我在东方证券迅投 QMT / ThinkTrader QMT 上做本地只读行情和复盘工具，不做自动下单或撤单。",
        "",
        "我需要确认/开通的能力只有：{}".format(requested_capability),
        "",
        "当前本地观察：",
        "- 行情侧可见：miniquote={}，XtMiniQmt={}，本地行情端口 58610={}".format(
            observation.get("miniquote_running"),
            observation.get("xtmini_running"),
            observation.get("quote_port_58610_open"),
        ),
        "- 账户活动侧不可见：minibroker={}，minibroker.exe 文件存在={}，BrokerProxy.exe 文件存在={}，本地 58600={}".format(
            observation.get("minibroker_running"),
            observation.get("minibroker_file_exists"),
            observation.get("brokerproxy_file_exists"),
            observation.get("full_client_port_58600_open"),
        ),
        "- 当前 readiness：{}，最近 activity 状态：{}，证据等级：{}".format(
            observation.get("readiness_status") or "--",
            observation.get("activity_failure_status") or observation.get("last_refresh_status") or "--",
            observation.get("activity_evidence_level") or "--",
        ),
        "- 当前恢复计划：status={}，current_day_snapshot_available={}，historical_archive_days={}/{}，archive_policy_ready={}".format(
            observation.get("recovery_plan_status") or "--",
            observation.get("current_day_snapshot_available"),
            observation.get("historical_archive_days") if observation.get("historical_archive_days") is not None else "--",
            observation.get("required_archive_days") if observation.get("required_archive_days") is not None else "--",
            observation.get("historical_archive_policy_ready"),
        ),
        "- 只连接预检：status={}，connection_ok={}，attempts={}，attempt_results={}，not_activity_evidence={}".format(
            observation.get("connection_probe_status") or "--",
            observation.get("connection_probe_ok"),
            observation.get("connection_probe_attempt_count"),
            connection_result_text,
            observation.get("connection_probe_not_activity_evidence"),
        ),
        "- 本地 XtQuantTrader 接口观察：orders_scope={}，trades_scope={}，historical_backfill_available={}".format(
            observation.get("orders_scope") or "--",
            observation.get("trades_scope") or "--",
            observation.get("historical_backfill_available"),
        ),
        "",
        "请帮确认：",
    ]
    for question in questions:
        lines.append("- {}".format(question))
    lines.extend(
        [
            "",
            "我不需要也不请求以下能力：{}".format("、".join(not_requested) if not_requested else "下单、撤单、篮子单、预埋单、CSV/文件单、密码保存、自动登录"),
            "",
            "安全边界：本项目只需要读取本地只读委托/委托状态/成交快照用于人工复盘和 AI 研究审稿；不会提交订单、撤单、保存密码或自动登录券商账户。",
        ]
    )
    return "\n".join(lines)


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    observation = dict_or_empty(report.get("current_observation"))
    lines = [
        "# QMT Read-Only Activity Support Request",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Purpose: {}".format(report.get("purpose") or ""),
        "- Requested capability: {}".format(report.get("requested_capability") or ""),
        "- Not requested: {}".format(", ".join(list_or_empty(report.get("not_requested"))) or "--"),
        "",
        "## Current Observation",
        "",
    ]
    for key in [
        "recovery_plan_status",
        "recovery_plan_generated_at",
        "readiness_status",
        "ready_to_probe",
        "activity_failure_status",
        "activity_evidence_level",
        "last_refresh_status",
        "last_refresh_message",
        "miniquote_running",
        "xtmini_running",
        "quote_port_58610_open",
        "minibroker_running",
        "minibroker_file_exists",
        "brokerproxy_file_exists",
        "full_client_port_58600_open",
        "account_activity_component_hint",
        "connection_probe_status",
        "connection_probe_ok",
        "connection_probe_attempt_count",
        "connection_probe_selected_userdata",
        "connection_probe_generated_at",
        "connection_probe_connect_results",
        "connection_probe_not_activity_evidence",
        "connection_probe_interpretation",
        "orders_scope",
        "trades_scope",
        "historical_backfill_available",
        "current_day_snapshot_available",
        "historical_archive_days",
        "required_archive_days",
        "historical_archive_policy_ready",
    ]:
        value = observation.get(key)
        if isinstance(value, list):
            value = " / ".join(str(item) for item in value)
        lines.append("- {}: `{}`".format(key, value))
    lines.extend(["", "## Questions", ""])
    for question in list_or_empty(report.get("questions")):
        lines.append("- {}".format(question))
    lines.extend(
        [
            "",
            "## Copy Message",
            "",
            "- Encoding OK: `{}`".format(bool(report.get("copy_message_encoding_ok"))),
            "",
            "```text",
            str(report.get("copy_message_zh") or ""),
            "```",
            "",
            "## Safety",
            "",
        ]
    )
    for key, value in dict_or_empty(report.get("safety_boundary")).items():
        lines.append("- {}: `{}`".format(key, value))
    return "\n".join(lines) + "\n"


def load_yaml(path):
    # type: (Path) -> Dict[str, Any]
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data if isinstance(data, dict) else {}


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, allow_unicode=True, sort_keys=False)


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def format_connection_probe_attempts(probe):
    # type: (Dict[str, Any]) -> List[str]
    attempts = list_or_empty(probe.get("attempts")) if isinstance(probe, dict) else []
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


def value_or(value, fallback):
    # type: (Any, Any) -> Any
    return fallback if value is None else value


def first_present(*values):
    # type: (*Any) -> Any
    for value in values:
        if value is not None:
            return value
    return None


def contains_mojibake_marker(text):
    # type: (Any) -> bool
    value = str(text or "")
    markers = ("æ", "å", "ç", "è", "ã", "ï¼", "â€")
    return any(marker in value for marker in markers)


def configure_output_encoding():
    # type: () -> None
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
