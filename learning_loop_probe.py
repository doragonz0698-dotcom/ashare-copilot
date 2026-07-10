import argparse
import json
import shutil
import sys
from pathlib import Path

from storage.trading_memory_db import (
    insert_decision_plan,
    insert_outcome_review,
    list_recent_outcome_reviews,
)
from time_utils import china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "learning_loop"
DEFAULT_TMP_DIR = PROJECT_DIR / "tmp" / "learning_loop_probe"


def main():
    # type: () -> int
    args = parse_args()
    output = run_probe(args)
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("Learning loop probe: {}".format(output.get("overall_status")))
        print("Report: {}".format(output.get("report_path") or "--"))
        for item in output.get("checks") or []:
            print("- {key}: {status} - {message}".format(**item))
    return 0 if output.get("overall_status") == "ready" else 3


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Verify official postmarket learning can affect later holding-plan ranking")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="report output directory")
    parser.add_argument("--tmp-dir", default=str(DEFAULT_TMP_DIR), help="temporary working directory")
    parser.add_argument("--keep-temp", action="store_true", help="keep the temporary sqlite database for inspection")
    parser.add_argument("--json", action="store_true", help="print JSON")
    return parser.parse_args()


def run_probe(args):
    # type: (argparse.Namespace) -> dict
    from dashboard import (
        apply_holding_plan_memory_adjustments,
        build_holding_plan_memory_adjustments,
    )

    tmp_dir = Path(args.tmp_dir)
    if tmp_dir.exists() and not args.keep_temp:
        shutil.rmtree(str(tmp_dir))
    tmp_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_dir / "learning_loop_probe.sqlite3"
    if db_path.exists():
        db_path.unlink()

    now = china_now_iso()
    trading_date = "2099-01-04"
    negative_plan_id = insert_probe_plan(db_path, now, trading_date, "600000.SH", "负面学习样本")
    positive_plan_id = insert_probe_plan(db_path, now, trading_date, "600519.SH", "正面学习样本")
    draft_plan_id = insert_probe_plan(db_path, now, trading_date, "000001.SZ", "草稿不得生效样本")
    failed_ai_plan_id = insert_probe_plan(db_path, now, trading_date, "000002.SZ", "AI失败不得生效样本")

    insert_probe_review(
        db_path,
        now,
        trading_date,
        negative_plan_id,
        "600000.SH failed risk stop loss breakdown; premarket assumption invalid.",
        "failure",
        "AI official negative sample should reduce future priority.",
        official=True,
        ai_status="ok",
        learning_signals=[
            {
                "code": "600000.SH",
                "direction": "reduce_priority",
                "magnitude": -65,
                "evidence_family": "risk_discipline",
                "scenario_key": "probe_negative",
                "scenario_result": "failed",
                "confidence": "high",
                "reason": "Structured official sample: risk stop-loss scenario failed.",
                "verification": "Future plan should show negative memory rank adjustment.",
            }
        ],
    )
    insert_probe_review(
        db_path,
        now,
        trading_date,
        positive_plan_id,
        "600519.SH success completed; scenario effective and evidence confirmed.",
        "success",
        "AI official positive sample should modestly improve future priority.",
        official=True,
        ai_status="ok",
    )
    insert_probe_review(
        db_path,
        now,
        trading_date,
        draft_plan_id,
        "000001.SZ failed risk but local draft only.",
        "failure",
        "Draft review must not update ranking.",
        official=False,
        ai_status="ok",
    )
    insert_probe_review(
        db_path,
        now,
        trading_date,
        failed_ai_plan_id,
        "000002.SZ success text but AI quality failed.",
        "success",
        "AI failed review must not update ranking.",
        official=True,
        ai_status="quality_failed",
    )

    reviews = list_recent_outcome_reviews(db_path, limit=20)
    memory_context = {
        "available": True,
        "reviews": reviews,
    }
    adjustments = build_holding_plan_memory_adjustments(memory_context)
    plan_by_code = build_probe_plan_pool()
    apply_summary = apply_holding_plan_memory_adjustments(plan_by_code, adjustments)
    checks = build_checks(adjustments, apply_summary, plan_by_code)
    overall_status = "ready" if all(item.get("status") == "ready" for item in checks) else "missing"

    output = {
        "generated_at": now,
        "overall_status": overall_status,
        "checks": checks,
        "review_count": len(reviews),
        "memory_adjustment_summary": adjustments.get("summary") or {},
        "apply_summary": apply_summary,
        "by_code": {
            code: {
                "memory_rank_adjustment": item.get("_memory_rank_adjustment", 0),
                "memory_rank_reason": item.get("_memory_rank_reason", ""),
                "plan_rank_score": item.get("_plan_rank_score", 0),
            }
            for code, item in sorted(plan_by_code.items())
        },
        "safety_boundary": {
            "uses_temporary_sqlite_only": True,
            "does_not_open_env": True,
            "does_not_call_openai": True,
            "does_not_query_qmt": True,
            "does_not_query_broker_account": True,
            "does_not_create_orders": True,
            "does_not_write_trading_memory_sqlite3": True,
        },
        "tmp_db_path": str(db_path) if args.keep_temp else "",
    }
    report_path = write_report(output, args.output_dir)
    output["report_path"] = str(report_path)

    if not args.keep_temp:
        shutil.rmtree(str(tmp_dir), ignore_errors=True)
    return output


def insert_probe_plan(db_path, now, trading_date, code, title):
    # type: (Path, str, str, str, str) -> int
    return insert_decision_plan(
        db_path,
        {
            "created_at": now,
            "trading_date": trading_date,
            "plan_date": trading_date,
            "source": "learning_loop_probe",
            "title": title,
            "scenario": "probe",
            "trigger_condition": "synthetic local probe",
            "planned_manual_action": "manual review only",
            "code": code,
            "name": code,
            "price_area": "probe",
            "share_hint": "0",
            "risk_line": "probe",
            "invalidation": "probe",
            "notes": "Temporary proof row; not real advice.",
        },
    )


def insert_probe_review(db_path, now, trading_date, plan_id, outcome, quality, lessons, official, ai_status, learning_signals=None):
    # type: (Path, str, str, int, str, str, str, bool, str, object) -> int
    return insert_outcome_review(
        db_path,
        {
            "created_at": now,
            "review_date": trading_date,
            "trading_date": trading_date,
            "related_plan_id": plan_id,
            "outcome": outcome,
            "execution_quality": quality,
            "lessons": lessons,
            "raw_data": {
                "official_review": bool(official),
                "review_status": "ai_reviewed_postmarket_review" if official and ai_status == "ok" else "local_review_draft_pending_ai",
                "ai_review": {
                    "status": ai_status,
                    "quality_gate": {
                        "passed": ai_status == "ok",
                    },
                },
                "learning_rank_signals": learning_signals if isinstance(learning_signals, list) else [],
                "probe_only": True,
            },
        },
    )


def build_probe_plan_pool():
    # type: () -> dict
    return {
        "600000.SH": {"code": "600000.SH", "_plan_rank_score": 100.0, "_plan_reason": "probe negative"},
        "600519.SH": {"code": "600519.SH", "_plan_rank_score": 100.0, "_plan_reason": "probe positive"},
        "000001.SZ": {"code": "000001.SZ", "_plan_rank_score": 100.0, "_plan_reason": "probe draft"},
        "000002.SZ": {"code": "000002.SZ", "_plan_rank_score": 100.0, "_plan_reason": "probe failed ai"},
    }


def build_checks(adjustments, apply_summary, plan_by_code):
    # type: (dict, dict, dict) -> list
    summary = adjustments.get("summary") or {}
    by_code = adjustments.get("by_code") or {}
    return [
        check(
            "official_samples_only",
            int(summary.get("eligible_official_review_count") or 0) == 2
            and int(summary.get("skipped_draft_review_count") or 0) == 2,
            "Only official AI-ok reviews are eligible; draft and quality_failed reviews are skipped.",
        ),
        check(
            "negative_learning_adjusts_down",
            number((by_code.get("600000.SH") or {}).get("adjustment")) < 0
            and number((plan_by_code.get("600000.SH") or {}).get("_memory_rank_adjustment")) < 0,
            "A failed/risk official sample reduces the later plan score for its code.",
        ),
        check(
            "positive_learning_adjusts_up",
            number((by_code.get("600519.SH") or {}).get("adjustment")) > 0
            and number((plan_by_code.get("600519.SH") or {}).get("_memory_rank_adjustment")) > 0,
            "A successful official sample modestly increases the later plan score for its code.",
        ),
        check(
            "draft_and_failed_ai_do_not_adjust",
            number((plan_by_code.get("000001.SZ") or {}).get("_memory_rank_adjustment")) == 0
            and number((plan_by_code.get("000002.SZ") or {}).get("_memory_rank_adjustment")) == 0,
            "Draft reviews and AI quality failures do not affect ranking.",
        ),
        check(
            "apply_summary_matches",
            int(apply_summary.get("applied_count") or 0) == 2
            and int(apply_summary.get("positive_applied_count") or 0) == 1
            and int(apply_summary.get("negative_applied_count") or 0) == 1,
            "The rank-application summary exposes applied positive and negative learning counts.",
        ),
        check(
            "structured_signal_and_text_fallback_both_work",
            int(summary.get("structured_signal_count") or 0) == 1
            and int(summary.get("text_fallback_count") or 0) == 1,
            "Structured learning_rank_signals are preferred when present, while AI-ok text classification remains a fallback.",
        ),
    ]


def check(key, ok, message):
    # type: (str, bool, str) -> dict
    return {
        "key": key,
        "status": "ready" if ok else "missing",
        "message": message,
    }


def write_report(output, output_dir):
    # type: (dict, str) -> Path
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "learning-loop-probe-latest.json"
    md_path = out_dir / "learning-loop-probe-latest.md"
    json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    md_path.write_text(render_markdown(output), encoding="utf-8")
    return json_path


def render_markdown(output):
    # type: (dict) -> str
    lines = [
        "# Learning Loop Probe",
        "",
        "- Generated at: {}".format(output.get("generated_at")),
        "- Overall status: {}".format(output.get("overall_status")),
        "- Review count: {}".format(output.get("review_count")),
        "",
        "## Checks",
    ]
    for item in output.get("checks") or []:
        lines.append("- {}: {} - {}".format(item.get("key"), item.get("status"), item.get("message")))
    lines.extend(["", "## By Code"])
    for code, item in sorted((output.get("by_code") or {}).items()):
        lines.append(
            "- {}: adjustment {} / score {} / {}".format(
                code,
                item.get("memory_rank_adjustment"),
                item.get("plan_rank_score"),
                item.get("memory_rank_reason") or "--",
            )
        )
    lines.extend(
        [
            "",
            "## Safety",
        ]
    )
    for key, value in sorted((output.get("safety_boundary") or {}).items()):
        lines.append("- {}: {}".format(key, value))
    return "\n".join(lines) + "\n"


def number(value):
    # type: (object) -> float
    try:
        return float(value or 0)
    except Exception:
        return 0.0


if __name__ == "__main__":
    sys.exit(main())
