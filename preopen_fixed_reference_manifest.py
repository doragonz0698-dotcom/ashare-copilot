import argparse
import hashlib
import json
from pathlib import Path

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "preopen"
HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
PREMARKET_DIR = PROJECT_DIR / "reports" / "premarket"
POSTMARKET_DIR = PROJECT_DIR / "reports" / "postmarket"

MANIFEST_VERSION = "2026-07-05-preopen-fixed-reference-manifest-v1"


def main():
    configure_output_encoding()
    args = parse_args()
    trading_date = args.date or china_today()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = build_manifest(trading_date)
    json_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
    markdown = render_markdown(manifest)

    date_json = output_dir / "{}-fixed-reference-manifest.json".format(trading_date)
    date_md = output_dir / "{}-fixed-reference-manifest.md".format(trading_date)
    latest_json = output_dir / "fixed-reference-manifest-latest.json"
    latest_md = output_dir / "fixed-reference-manifest-latest.md"
    date_json.write_text(json_text, encoding="utf-8")
    latest_json.write_text(json_text, encoding="utf-8")
    date_md.write_text(markdown, encoding="utf-8")
    latest_md.write_text(markdown, encoding="utf-8")

    if args.json:
        print(json_text)
    else:
        print("Preopen fixed-reference manifest written:")
        print(str(date_json))
        print(str(latest_json))
        print("Status: {} / rows: {} / scenarios: {}".format(
            manifest.get("status"),
            manifest.get("row_count"),
            manifest.get("scenario_count"),
        ))
    if args.strict and manifest.get("status") != "ready":
        return 1
    return 0


def parse_args():
    parser = argparse.ArgumentParser(description="Build a read-only fixed-reference manifest for the pre-open local AI reference.")
    parser.add_argument("--date", default="", help="Trading date YYYY-MM-DD; default uses Mainland China date.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Report output directory.")
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero unless the manifest is ready.")
    return parser.parse_args()


def build_manifest(trading_date):
    plan_path = HOLDING_PLAN_DIR / "{}.draft.json".format(trading_date)
    plan_md_path = HOLDING_PLAN_DIR / "{}.draft.md".format(trading_date)
    premarket_draft_path = PREMARKET_DIR / "{}.draft.md".format(trading_date)
    decision_basis_path = PREMARKET_DIR / "{}.decision-basis.md".format(trading_date)
    postmarket_path = POSTMARKET_DIR / "{}.json".format(trading_date)
    postmarket_md_path = POSTMARKET_DIR / "{}.md".format(trading_date)

    plan = read_json(plan_path)
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    row_count = len(items)
    core_count = sum(1 for item in items if isinstance(item, dict) and item.get("plan_core"))
    decision_basis_rows = sum(1 for item in items if isinstance(item, dict) and isinstance(item.get("decision_basis_chain"), dict))
    pairwise_rows = sum(1 for item in items if isinstance(item, dict) and isinstance(item.get("pairwise_cross_evidence_matrix"), dict))
    scenario_count = 0
    scenario_rows = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        scenario_plan = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
        scenarios = scenario_plan.get("scenarios") if isinstance(scenario_plan.get("scenarios"), list) else []
        if scenarios:
            scenario_rows += 1
            scenario_count += len(scenarios)

    ai_review = plan.get("ai_review") if isinstance(plan.get("ai_review"), dict) else {}
    decision_status = str(plan.get("decision_status") or "")
    ai_status = str(ai_review.get("status") or "missing")
    official_manual_reference = bool(plan.get("official_manual_reference"))
    local_reference_only = bool(plan.get("local_reference_only")) or bool(plan.get("ai_reviewed_local_reference"))

    files = {
        "holding_plan_draft": file_record(plan_path, required=True),
        "holding_plan_markdown": file_record(plan_md_path, required=False),
        "premarket_brief_draft": file_record(premarket_draft_path, required=True),
        "premarket_decision_basis_addendum": file_record(decision_basis_path, required=False),
        "postmarket_draft": file_record(postmarket_path, required=False),
        "postmarket_markdown": file_record(postmarket_md_path, required=False),
    }

    violations = []
    if not files["holding_plan_draft"]["exists"]:
        violations.append("missing_holding_plan_draft")
    if not files["premarket_brief_draft"]["exists"]:
        violations.append("missing_premarket_brief_draft")
    if row_count <= 0:
        violations.append("no_plan_rows")
    if core_count <= 0:
        violations.append("no_core_rows")
    if scenario_count <= 0:
        violations.append("no_scenarios")
    if decision_basis_rows < row_count:
        violations.append("decision_basis_not_full_coverage")
    if pairwise_rows < row_count:
        violations.append("pairwise_matrix_not_full_coverage")
    if ai_status != "ok":
        violations.append("ai_review_not_ok")
    if decision_status != "ai_reviewed_local_reference":
        violations.append("unexpected_decision_status:{}".format(decision_status or "missing"))
    if official_manual_reference:
        violations.append("local_reference_marked_official")
    if not local_reference_only:
        violations.append("local_reference_flag_missing")

    status = "ready" if not violations else "missing"
    return {
        "manifest_version": MANIFEST_VERSION,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "trading_date": trading_date,
        "status": status,
        "violations": violations,
        "fixed_reference_mode": "ai_reviewed_local_reference",
        "fixed_reference_available": status == "ready",
        "official_account_plan": False,
        "official_manual_reference": official_manual_reference,
        "local_reference_only": local_reference_only,
        "decision_status": decision_status,
        "ai_review_status": ai_status,
        "row_count": row_count,
        "core_row_count": core_count,
        "decision_basis_chain_rows": decision_basis_rows,
        "pairwise_matrix_rows": pairwise_rows,
        "scenario_rows": scenario_rows,
        "scenario_count": scenario_count,
        "files": files,
        "hash_policy": {
            "algorithm": "sha256",
            "audit_should_rehash_files": True,
            "purpose": "Prove which local AI-reviewed reference files were fixed before the open.",
        },
        "safety": {
            "read_only": True,
            "manual_review_only": True,
            "calls_ai": False,
            "queries_broker_account": False,
            "queries_orders_or_trades": False,
            "starts_qmt_provider": False,
            "writes_qmt": False,
            "broker_action": False,
            "trade_or_cancel_allowed": False,
            "official_refresh_performed": False,
            "raw_ticks_sent_to_ai": False,
        },
        "policy": {
            "not_official_account_plan": True,
            "does_not_replace_guarded_official_refresh": True,
            "intraday_table_is_comparison_only": True,
            "postmarket_review_should_reference_manifest": True,
        },
    }


def file_record(path, required):
    exists = path.exists() and path.is_file()
    return {
        "path": str(path),
        "required": bool(required),
        "exists": bool(exists),
        "sha256": sha256_file(path) if exists else "",
        "bytes": path.stat().st_size if exists else 0,
    }


def read_json(path):
    if not path.exists() or not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_markdown(manifest):
    lines = []
    lines.append("# Preopen Fixed Reference Manifest")
    lines.append("")
    lines.append("- Trading date: `{}`".format(manifest.get("trading_date") or "--"))
    lines.append("- Generated: `{}` ({})".format(manifest.get("generated_at") or "--", manifest.get("time_zone_label") or CHINA_TIME_LABEL))
    lines.append("- Status: `{}`".format(manifest.get("status") or "--"))
    lines.append("- Mode: `{}`".format(manifest.get("fixed_reference_mode") or "--"))
    lines.append("- AI review: `{}`".format(manifest.get("ai_review_status") or "--"))
    lines.append("- Rows: `{}` / core `{}` / scenarios `{}`".format(
        manifest.get("row_count") or 0,
        manifest.get("core_row_count") or 0,
        manifest.get("scenario_count") or 0,
    ))
    lines.append("- Official account plan: `{}`".format(manifest.get("official_account_plan")))
    lines.append("- Manual review only: `{}`".format((manifest.get("safety") or {}).get("manual_review_only")))
    lines.append("")
    lines.append("## Files")
    lines.append("")
    lines.append("| Key | Exists | Required | Bytes | SHA256 |")
    lines.append("| --- | --- | --- | ---: | --- |")
    for key, item in sorted((manifest.get("files") or {}).items()):
        lines.append("| {} | `{}` | `{}` | {} | `{}` |".format(
            key,
            item.get("exists"),
            item.get("required"),
            item.get("bytes") or 0,
            item.get("sha256") or "",
        ))
    lines.append("")
    lines.append("## Safety")
    lines.append("")
    for key, value in sorted((manifest.get("safety") or {}).items()):
        lines.append("- {}: `{}`".format(key, value))
    if manifest.get("violations"):
        lines.append("")
        lines.append("## Violations")
        lines.append("")
        for item in manifest.get("violations") or []:
            lines.append("- `{}`".format(item))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
