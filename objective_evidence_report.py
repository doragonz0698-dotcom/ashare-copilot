import argparse
import json
import sys
from pathlib import Path

import yaml

from analysis.objective_evidence import (
    build_objective_evidence_contract,
    build_objective_evidence_matrix,
)
from goal_completion_audit import build_completion_output, fetch_inputs
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "objective_evidence"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    payloads = fetch_inputs(args)
    completion = build_completion_output(payloads)
    decision_payloads = payloads.get("decision_payloads") or {}
    daily_plan = decision_payloads.get("daily_plan") if isinstance(decision_payloads.get("daily_plan"), dict) else {}
    summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    report = {
        "ok": True,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall_status": completion.get("overall_status"),
        "status_counts": completion.get("status_counts") or {},
        "objective_evidence_contract": build_objective_evidence_contract("objective_evidence_report", summary),
        "objective_evidence_matrix": build_objective_evidence_matrix(completion.get("completion_checks") or []),
        "source": completion.get("source") or {},
        "disclaimer": "Read-only objective evidence report; no OpenAI call, no QMT account query, no broker action, no trading instruction.",
    }
    if not args.no_write:
        write_report(report, Path(args.output_dir))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(report, args.no_write)
    if args.strict and report.get("overall_status") != "ready":
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot objective evidence matrix report")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0)
    parser.add_argument("--direct", action="store_true", default=True)
    parser.add_argument("--http", action="store_true")
    parser.add_argument("--deep-research", "--deep", dest="deep_research", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    return parser.parse_args()


def write_report(report, output_dir):
    # type: (dict, Path) -> None
    output_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = output_dir / "objective-evidence-latest.yaml"
    md_path = output_dir / "objective-evidence-latest.md"
    yaml_path.write_text(yaml.safe_dump(report, allow_unicode=True, sort_keys=False), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")


def render_markdown(report):
    # type: (dict) -> str
    matrix = report.get("objective_evidence_matrix") if isinstance(report.get("objective_evidence_matrix"), dict) else {}
    lines = [
        "# AShare Copilot Objective Evidence Report",
        "",
        "- Generated: {} ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Overall: {}".format(report.get("overall_status") or ""),
        "- Counts: ready {} / warning {} / missing {}".format(
            (report.get("status_counts") or {}).get("ready", 0),
            (report.get("status_counts") or {}).get("warning", 0),
            (report.get("status_counts") or {}).get("missing", 0),
        ),
        "- Safety: {}".format(report.get("disclaimer") or ""),
        "",
        "## Requirement Matrix",
        "",
    ]
    for item in matrix.get("requirements") or []:
        lines.append("### {} - {}".format(item.get("key") or "", item.get("status") or "missing"))
        lines.append("")
        lines.append("- Objective: {}".format(item.get("objective") or ""))
        lines.append("- Detail: {}".format(item.get("detail") or ""))
        lines.append("- Next: {}".format(item.get("next_action") or ""))
        proofs = item.get("proof") if isinstance(item.get("proof"), list) else []
        if proofs:
            lines.append("- Proof:")
            for proof in proofs[:6]:
                lines.append("  - {}".format(proof))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def print_text(report, no_write):
    # type: (dict, bool) -> None
    counts = report.get("status_counts") or {}
    print("AShare Copilot objective evidence report")
    print("Generated: {} ({})".format(report.get("generated_at"), report.get("time_zone_label")))
    print("Overall: {} / ready {} / warning {} / missing {}".format(
        report.get("overall_status"),
        counts.get("ready", 0),
        counts.get("warning", 0),
        counts.get("missing", 0),
    ))
    if no_write:
        print("Write: skipped")
    else:
        print("Write: {}".format(DEFAULT_OUTPUT_DIR))


if __name__ == "__main__":
    sys.exit(main())
