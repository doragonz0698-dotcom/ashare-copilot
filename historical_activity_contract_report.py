import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict

import yaml

from analysis.historical_activity_contract import (
    HISTORICAL_ACTIVITY_CONTRACT_VERSION,
    build_historical_activity_contract,
    historical_activity_contract_ok,
)
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_INTERFACE = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_ARCHIVE_INDEX = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_PARSER_PROBE = PROJECT_DIR / "reports" / "activity_failure" / "activity-parser-probe-latest.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_evidence" / "historical-activity-contract-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_evidence" / "historical-activity-contract-latest.md"
DEFAULT_MIN_DISTINCT_DAYS = 20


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
    return 0 if report.get("contract_ok") else 1


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build the historical read-only activity evidence contract report.")
    parser.add_argument("--activity-interface", default=str(DEFAULT_INTERFACE), help="QMT activity interface report YAML.")
    parser.add_argument("--archive-index", default=str(DEFAULT_ARCHIVE_INDEX), help="Activity archive index YAML.")
    parser.add_argument("--parser-probe", default=str(DEFAULT_PARSER_PROBE), help="Offline activity parser probe YAML.")
    parser.add_argument("--min-distinct-days", type=int, default=DEFAULT_MIN_DISTINCT_DAYS, help="Distinct archive days required for behavior-level history.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    return parser.parse_args()


def build_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    interface_path = Path(args.activity_interface)
    archive_index_path = Path(args.archive_index)
    parser_probe_path = Path(args.parser_probe)
    interface_report = load_yaml(interface_path)
    archive_index = load_yaml(archive_index_path)
    parser_probe = load_yaml(parser_probe_path)
    contract = build_historical_activity_contract(
        interface_report=interface_report,
        archive_index=archive_index,
        parser_probe=parser_probe,
        min_distinct_days=int(args.min_distinct_days or DEFAULT_MIN_DISTINCT_DAYS),
    )
    contract_ok = historical_activity_contract_ok(contract)
    current = dict_or_empty(contract.get("current_state"))
    return {
        "report_type": "historical_activity_evidence_contract_report",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "contract_ok": contract_ok,
        "contract_version": HISTORICAL_ACTIVITY_CONTRACT_VERSION,
        "summary": {
            "evidence_ready": bool(current.get("evidence_ready")),
            "evidence_level": current.get("evidence_level") or "missing",
            "distinct_archive_days": current.get("distinct_archive_days") or 0,
            "required_distinct_archive_days": current.get("required_distinct_archive_days") or DEFAULT_MIN_DISTINCT_DAYS,
            "archive_policy_ready": bool(current.get("archive_policy_ready")),
            "code_count": current.get("code_count") or 0,
            "order_count": current.get("order_count") or 0,
            "trade_count": current.get("trade_count") or 0,
            "broker_historical_backfill_available": bool(current.get("broker_historical_backfill_available")),
            "verified_historical_backfill": bool(current.get("verified_historical_backfill")),
            "parser_ready": bool(current.get("parser_ready")),
        },
        "contract": contract,
        "evidence_files": {
            "activity_interface": str(interface_path),
            "archive_index": str(archive_index_path),
            "parser_probe": str(parser_probe_path),
        },
        "safety_boundary": {
            "read_only_report": True,
            "does_not_query_qmt": True,
            "does_not_query_accounts": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "contract_report_is_not_activity_evidence": True,
        },
    }


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    summary = dict_or_empty(report.get("summary"))
    contract = dict_or_empty(report.get("contract"))
    current = dict_or_empty(contract.get("current_state"))
    lines = [
        "# Historical Activity Evidence Contract",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Contract version: `{}`".format(report.get("contract_version") or ""),
        "- Contract OK: `{}`".format(report.get("contract_ok")),
        "- Evidence ready: `{}` ({})".format(summary.get("evidence_ready"), summary.get("evidence_level") or ""),
        "- Historical archive days: `{}/{}`; codes `{}`; orders `{}`; trades `{}`".format(
            summary.get("distinct_archive_days") or 0,
            summary.get("required_distinct_archive_days") or 0,
            summary.get("code_count") or 0,
            summary.get("order_count") or 0,
            summary.get("trade_count") or 0,
        ),
        "",
        "## Allowed Sources",
        "",
    ]
    for item in contract.get("allowed_sources") or []:
        if isinstance(item, dict):
            lines.append("- `{}`: accepted `{}`".format(item.get("key") or "", item.get("accepted")))
            for proof in item.get("required_proof") or []:
                lines.append("  - {}".format(proof))
    lines.extend(["", "## Forbidden Substitutes", ""])
    for item in contract.get("forbidden_substitutes") or []:
        if isinstance(item, dict):
            lines.append("- `{}`: {}".format(item.get("key") or "", item.get("reason") or ""))
    lines.extend(["", "## Current State", ""])
    for key in sorted(current.keys()):
        lines.append("- `{}`: `{}`".format(key, current.get(key)))
    lines.extend(["", "## Claim Policy", ""])
    for key, value in sorted(dict_or_empty(contract.get("claim_policy")).items()):
        lines.append("- `{}`: `{}`".format(key, value))
    lines.extend(["", "## Safety Boundary", ""])
    for key, value in sorted(dict_or_empty(report.get("safety_boundary")).items()):
        lines.append("- `{}`: `{}`".format(key, value))
    return "\n".join(lines) + "\n"


def print_summary(report, output_path, markdown_path):
    # type: (Dict[str, Any], Path, Path) -> None
    summary = dict_or_empty(report.get("summary"))
    print("AShare Copilot historical activity evidence contract")
    print("contract_ok={}".format(report.get("contract_ok")))
    print("evidence_ready={}".format(summary.get("evidence_ready")))
    print("historical_days={}/{}".format(
        summary.get("distinct_archive_days") or 0,
        summary.get("required_distinct_archive_days") or 0,
    ))
    print("broker_verified_backfill={}".format(summary.get("verified_historical_backfill")))
    print("parser_ready={}".format(summary.get("parser_ready")))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))


def load_yaml(path):
    # type: (Path) -> Dict[str, Any]
    try:
        if not path.exists():
            return {}
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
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
