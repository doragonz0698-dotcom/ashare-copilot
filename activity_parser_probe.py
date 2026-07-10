import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from providers.qmt_readonly_activity_provider import classify_order_status, normalize_direction
from qmt_activity_interface_report import HISTORY_TOKENS, CURRENT_DAY_TOKENS, has_any_token, infer_scope
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "activity-parser-probe-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "activity-parser-probe-latest.md"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_report()
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot activity parser probe")
    print("parser_ready={}".format(report.get("parser_ready")))
    print("passed={}".format((report.get("summary") or {}).get("passed_count") or 0))
    print("failed={}".format((report.get("summary") or {}).get("failed_count") or 0))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("parser_ready") else 1


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Offline parser probe for read-only QMT activity text normalization.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    return parser.parse_args()


def build_report():
    # type: () -> Dict[str, Any]
    direction_cases = build_direction_cases()
    status_cases = build_status_cases()
    scope_cases = build_scope_cases()
    token_cases = build_token_cases()
    sections = {
        "direction_cases": direction_cases,
        "status_cases": status_cases,
        "scope_cases": scope_cases,
        "token_cases": token_cases,
    }
    all_cases = []
    for rows in sections.values():
        all_cases.extend(rows)
    failed = [row for row in all_cases if not row.get("passed")]
    return {
        "report_type": "activity_parser_probe",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "parser_ready": not failed,
        "summary": {
            "case_count": len(all_cases),
            "passed_count": len(all_cases) - len(failed),
            "failed_count": len(failed),
            "direction_case_count": len(direction_cases),
            "status_case_count": len(status_cases),
            "scope_case_count": len(scope_cases),
            "token_case_count": len(token_cases),
        },
        "direction_cases": direction_cases,
        "status_cases": status_cases,
        "scope_cases": scope_cases,
        "token_cases": token_cases,
        "policy": {
            "purpose": "Verify local text parsing before QMT order/trade activity is trusted by evidence reports.",
            "parser_probe_is_not_activity_evidence": True,
            "does_not_prove_no_activity": True,
            "does_not_verify_broker_permission": True,
        },
        "safety_boundary": {
            "read_only_report": True,
            "offline_synthetic_cases_only": True,
            "does_not_import_xttrader": True,
            "does_not_connect_qmt": True,
            "does_not_query_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
        },
    }


def build_direction_cases():
    # type: () -> List[Dict[str, Any]]
    cases = [
        ("buy_chinese_short", "买", "buy"),
        ("buy_chinese_full", "买入", "buy"),
        ("buy_numeric_xt", "23", "buy"),
        ("buy_english", "buy", "buy"),
        ("sell_chinese_short", "卖", "sell"),
        ("sell_chinese_full", "卖出", "sell"),
        ("sell_numeric_xt", "24", "sell"),
        ("sell_english", "sell", "sell"),
    ]
    return [case_result(name, value, expected, normalize_direction(value)) for name, value, expected in cases]


def build_status_cases():
    # type: () -> List[Dict[str, Any]]
    cases = [
        ("filled_chinese", {"status": "已成", "status_message": "", "volume": 100, "filled_volume": 100}, "filled"),
        ("filled_trade_word", {"status": "全部成交", "status_message": "", "volume": 100, "filled_volume": 100}, "filled"),
        ("partial_by_text", {"status": "部成", "status_message": "部分成交", "volume": 100, "filled_volume": 50}, "partial"),
        ("partial_by_volume", {"status": "", "status_message": "", "volume": 100, "filled_volume": 50}, "partial"),
        ("cancelled_chinese", {"status": "已撤", "status_message": "撤单成功", "volume": 100, "filled_volume": 0}, "cancelled"),
        ("failed_chinese", {"status": "废单", "status_message": "价格错误/失败", "volume": 100, "filled_volume": 0}, "failed"),
        ("active_chinese", {"status": "已报", "status_message": "未成交", "volume": 100, "filled_volume": 0}, "active_or_unfilled"),
    ]
    return [case_result(name, value, expected, classify_order_status(value)) for name, value, expected in cases]


def build_scope_cases():
    # type: () -> List[Dict[str, Any]]
    cases = [
        ("current_day_doc", "查询当日委托和当日成交", "current_day"),
        ("history_doc", "查询历史委托，支持开始日期和结束日期", "historical_or_range_candidate"),
        ("date_range_doc", "query trades by start date and end date", "historical_or_range_candidate"),
        ("unknown_doc", "query stock asset", "unknown"),
    ]
    return [case_result(name, value, expected, infer_scope(value)) for name, value, expected in cases]


def build_token_cases():
    # type: () -> List[Dict[str, Any]]
    cases = [
        ("history_token_chinese", "历史成交", True, HISTORY_TOKENS),
        ("range_token_chinese", "起始日期到结束日期", True, HISTORY_TOKENS),
        ("current_day_token_chinese", "当日委托", True, CURRENT_DAY_TOKENS),
        ("no_history_token", "资金资产", False, HISTORY_TOKENS),
    ]
    rows = []
    for name, value, expected, tokens in cases:
        actual = bool(has_any_token(value, tokens))
        rows.append(case_result(name, value, expected, actual))
    return rows


def case_result(name, input_value, expected, actual):
    # type: (str, Any, Any, Any) -> Dict[str, Any]
    return {
        "name": name,
        "input": input_value,
        "expected": expected,
        "actual": actual,
        "passed": actual == expected,
    }


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    lines = [
        "# Activity Parser Probe",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Parser ready: `{}`".format(report.get("parser_ready")),
        "- Cases: `{}` passed `{}` failed `{}`".format(
            summary.get("case_count") or 0,
            summary.get("passed_count") or 0,
            summary.get("failed_count") or 0,
        ),
        "",
        "## Cases",
        "",
        "| Group | Name | Expected | Actual | Passed |",
        "| --- | --- | --- | --- | --- |",
    ]
    for group in ("direction_cases", "status_cases", "scope_cases", "token_cases"):
        for row in report.get(group) or []:
            lines.append("| {} | {} | {} | {} | {} |".format(
                group,
                row.get("name") or "",
                row.get("expected"),
                row.get("actual"),
                row.get("passed"),
            ))
    lines.extend([
        "",
        "## Safety Boundary",
        "",
        "- Offline synthetic parser probe only.",
        "- Does not connect to QMT, query accounts, read orders/trades, call AI, read credentials, create orders, or cancel orders.",
        "- Passing this probe only proves local parsing logic; it is not activity evidence and does not prove broker permission.",
        "",
    ])
    return "\n".join(lines)


def write_yaml(path, data):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, allow_unicode=True, sort_keys=False)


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
