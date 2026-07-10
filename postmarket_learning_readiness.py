import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from activity_readiness import build_readiness_report as build_activity_readiness_report
from analysis.intraday_trigger_evidence import intraday_trigger_evidence_ok
from analysis.scenario_outcome_contract import scenario_outcome_branches_ok
from analysis.evidence_learning_attribution import evidence_learning_attribution_ok
from analysis.inferred_activity import inferred_activity_ok
from analysis.inference_learning_bridge import inference_learning_bridge_ok
from analysis.historical_activity_contract import load_historical_activity_contract_report
from ai.readiness import build_ai_readiness_status
from ai.openai_analyzer import MAX_PACKAGE_CHARS, dump_package_for_prompt
from postmarket_review import POSTMARKET_MEMORY_READY_TIME, compact_review_for_ai
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_POSTMARKET_DIR = PROJECT_DIR / "reports" / "postmarket"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_ACTIVITY_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "postmarket" / "postmarket-learning-readiness-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "postmarket" / "postmarket-learning-readiness-latest.md"
MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS = 20


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    target_date = args.date or infer_target_date(args)
    report = build_report(args, target_date)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot postmarket learning readiness")
    print("target_date={}".format(report.get("target_date") or ""))
    print("status={}".format(report.get("status") or ""))
    print("due_status={}".format((report.get("timing") or {}).get("status") or ""))
    print("ai_ready={}".format((report.get("ai_readiness") or {}).get("can_request_ai")))
    print("official_plan_ready={}".format((report.get("official_plan") or {}).get("ready")))
    print("activity_ready_to_probe={}".format((report.get("activity_readiness") or {}).get("ready_to_probe")))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0 if report.get("status") in ("ready_to_run", "not_due", "ready_with_activity_gap") else 1


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build a read-only postmarket AI learning readiness report.")
    parser.add_argument("--date", default="", help="Target trading date YYYY-MM-DD. Defaults to latest official holding-plan date.")
    parser.add_argument("--plan-dir", default=str(DEFAULT_PLAN_DIR), help="Holding-plan report directory.")
    parser.add_argument("--postmarket-dir", default=str(DEFAULT_POSTMARKET_DIR), help="Postmarket report directory.")
    parser.add_argument("--activity-archive-dir", default=str(DEFAULT_ACTIVITY_ARCHIVE_DIR), help="Local read-only activity archive directory.")
    parser.add_argument("--activity-archive-index", default=str(DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT), help="Read-only activity archive index YAML.")
    parser.add_argument("--activity-status-file", default=str(DEFAULT_ACTIVITY_STATUS), help="Activity refresh status YAML.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def infer_target_date(args):
    # type: (argparse.Namespace) -> str
    plan_dir = Path(args.plan_dir)
    candidates = []
    try:
        for path in plan_dir.glob("*.json"):
            if path.name.endswith(".draft.json"):
                continue
            candidates.append(path.stem)
    except Exception:
        candidates = []
    if candidates:
        return sorted(candidates)[-1]
    return china_today()


def build_report(args, target_date):
    # type: (argparse.Namespace, str) -> Dict[str, Any]
    plan_path = Path(args.plan_dir) / "{}.json".format(target_date)
    postmarket_path = Path(args.postmarket_dir) / "{}.json".format(target_date)
    plan = load_json(plan_path)
    postmarket = load_json(postmarket_path)
    ai_readiness = build_ai_readiness_status()
    activity_readiness = build_activity_readiness_report(Path(args.activity_status_file))
    activity_history = summarize_activity_history(plan, Path(args.activity_archive_dir), Path(args.activity_archive_index))
    timing = build_timing(target_date)
    official_plan = summarize_official_plan(plan, plan_path)
    existing_review = summarize_existing_postmarket_review(postmarket, postmarket_path)
    ai_package_preflight = summarize_ai_package_preflight(postmarket, postmarket_path)
    command = build_official_command(target_date, plan_path)
    status = classify_status(timing, official_plan, ai_readiness, existing_review, activity_readiness)
    run_policy = build_official_run_policy(timing, official_plan, ai_readiness, existing_review, activity_readiness)
    return {
        "report_type": "postmarket_learning_readiness",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "target_date": target_date,
        "status": status,
        "status_label": status_label(status),
        "timing": timing,
        "official_plan": official_plan,
        "existing_postmarket_review": existing_review,
        "ai_package_preflight": ai_package_preflight,
        "ai_readiness": compact_ai_readiness(ai_readiness),
        "activity_readiness": compact_activity_readiness(activity_readiness),
        "activity_history_window": activity_history,
        "official_command": command,
        "official_run_policy": run_policy,
        "local_checks": {
            "requires_ai_ok_before_memory_write": True,
            "requires_official_plan": True,
            "activity_gap_is_allowed_but_must_be_visible": True,
            "historical_activity_requires_20_distinct_archive_days": True,
            "activity_archive_count_without_distinct_dates_is_insufficient": True,
            "drafts_do_not_write_learning_memory": True,
            "missing_activity_is_not_no_activity": True,
        },
        "next_actions": next_actions(status, target_date, activity_history, run_policy),
        "safety_boundary": {
            "read_only": True,
            "does_not_call_openai": True,
            "does_not_query_accounts": True,
            "does_not_read_activity": True,
            "does_not_write_memory": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
        },
    }


def build_timing(target_date):
    # type: (str) -> Dict[str, Any]
    now = china_now()
    today = china_today()
    ready_after = POSTMARKET_MEMORY_READY_TIME.strftime("%H:%M")
    if target_date and target_date > today:
        status = "not_due_future_trading_date"
        allowed = False
        message = "Target date {} is later than current Mainland China date {}.".format(target_date, today)
    elif target_date == today and now.time() < POSTMARKET_MEMORY_READY_TIME:
        status = "not_due_before_postmarket_window"
        allowed = False
        message = "Target date is today, but the postmarket learning window starts after {} {}.".format(ready_after, CHINA_TIME_LABEL)
    else:
        status = "due"
        allowed = True
        message = "Postmarket learning review may run if AI and official-plan requirements are ready."
    return {
        "status": status,
        "memory_write_allowed_by_time": allowed,
        "message": message,
        "target_date": target_date,
        "china_today": today,
        "china_now": now.isoformat(timespec="seconds"),
        "memory_ready_after": ready_after,
    }


def summarize_official_plan(plan, path):
    # type: (Dict[str, Any], Path) -> Dict[str, Any]
    ai = plan.get("ai_review") if isinstance(plan.get("ai_review"), dict) else {}
    quality = ai.get("quality_gate") if isinstance(ai.get("quality_gate"), dict) else {}
    quality_status = str(quality.get("status") or "")
    quality_ok = bool(quality.get("passed")) or quality_status == "passed"
    ready = (
        bool(plan)
        and bool(plan.get("official_manual_reference"))
        and str(plan.get("decision_status") or "") == "ai_reviewed_manual_plan"
        and str(ai.get("status") or "") == "ok"
        and quality_ok
    )
    return {
        "ready": ready,
        "path": str(path),
        "exists": path.exists(),
        "decision_status": str(plan.get("decision_status") or ""),
        "official_manual_reference": bool(plan.get("official_manual_reference")),
        "ai_status": str(ai.get("status") or ""),
        "quality_status": quality_status or str(quality.get("passed") or ""),
        "item_count": len(plan.get("items") or []) if isinstance(plan.get("items"), list) else 0,
    }


def summarize_existing_postmarket_review(review, path):
    # type: (Dict[str, Any], Path) -> Dict[str, Any]
    ai = review.get("ai_review") if isinstance(review.get("ai_review"), dict) else {}
    timing = review.get("postmarket_review_timing") if isinstance(review.get("postmarket_review_timing"), dict) else {}
    ready = bool(review.get("official_review")) and str(ai.get("status") or "") == "ok"
    return {
        "ready": ready,
        "path": str(path),
        "exists": path.exists(),
        "official_review": bool(review.get("official_review")),
        "review_status": str(review.get("review_status") or ""),
        "ai_status": str(ai.get("status") or ""),
        "timing_status": str(timing.get("status") or ""),
        "scenario_target_count": len(review.get("scenario_review_targets") or []) if isinstance(review.get("scenario_review_targets"), list) else 0,
    }


def summarize_ai_package_preflight(review, path):
    # type: (Dict[str, Any], Path) -> Dict[str, Any]
    if not isinstance(review, dict) or not review:
        return {
            "available": False,
            "ready": False,
            "path": str(path),
            "package_char_count": 0,
            "max_package_chars": MAX_PACKAGE_CHARS,
            "package_within_char_cap": False,
            "package_would_be_truncated": False,
            "reason": "postmarket_review_missing",
            "policy": "Preflight only; does not call OpenAI, query QMT, or write memory.",
        }
    try:
        compact = compact_review_for_ai(review)
        compact_json = dump_package_for_prompt(compact)
    except Exception as exc:
        return {
            "available": True,
            "ready": False,
            "path": str(path),
            "package_char_count": 0,
            "max_package_chars": MAX_PACKAGE_CHARS,
            "package_within_char_cap": False,
            "package_would_be_truncated": False,
            "error": str(exc)[:240],
            "policy": "Preflight only; compact package failed to build.",
        }
    package_char_count = len(compact_json)
    package_within_char_cap = package_char_count <= MAX_PACKAGE_CHARS
    activity_report = dict_or_empty(compact.get("activity_evidence_report"))
    intraday_trigger = dict_or_empty(compact.get("intraday_trigger_evidence"))
    intraday_trigger_summary = dict_or_empty(intraday_trigger.get("summary"))
    inferred_activity = dict_or_empty(compact.get("inferred_activity"))
    inferred_activity_summary = dict_or_empty(inferred_activity.get("summary"))
    evidence_learning = dict_or_empty(compact.get("evidence_learning_attribution"))
    evidence_learning_summary = dict_or_empty(evidence_learning.get("summary"))
    inference_bridge = dict_or_empty(compact.get("inference_learning_bridge"))
    inference_bridge_summary = dict_or_empty(inference_bridge.get("summary"))
    failure = dict_or_empty(activity_report.get("failure_diagnostic"))
    support = dict_or_empty(failure.get("broker_support_request"))
    support_copy_body_present = bool(str(support.get("copy_message_zh") or "").strip())
    support_copy_marker_present = bool(support.get("copy_message_zh_present")) or int_or_zero(support.get("copy_message_zh_length")) > 0
    scenario_targets = list_or_empty(compact.get("scenario_review_targets"))
    premarket_ai_context = dict_or_empty(compact.get("premarket_ai_context_expansion"))
    premarket_active_scope = dict_or_empty(premarket_ai_context.get("active_scope"))
    scenario_focus_count = 0
    scenario_outcome_count = 0
    for target in scenario_targets:
        if not isinstance(target, dict):
            continue
        point_ref = dict_or_empty(target.get("point_basis_ref"))
        if len(list_or_empty(point_ref.get("postmarket_review_focus_items"))) >= 3:
            scenario_focus_count += 1
        if scenario_outcome_branches_ok(target):
            scenario_outcome_count += 1
    required_inputs = {
        "official_ai_reviewed_holding_plan": bool(compact.get("premarket_plan_compact")),
        "decision_lineage": bool(dict_or_empty(compact.get("decision_lineage")).get("available")),
        "objective_evidence_contract": bool(compact.get("objective_evidence_contract")),
        "decision_review_contract": bool(compact.get("decision_review_contract")),
        "postmarket_review_timing": bool(compact.get("postmarket_review_timing")),
        "activity_evidence_report": bool(activity_report),
        "activity_gap_policy": bool(dict_or_empty(compact.get("activity_gap_policy")).get("version")),
        "activity_history_window": bool(compact.get("activity_history_window")),
        "historical_activity_contract_report": bool(compact.get("historical_activity_contract_report")),
        "intraday_trigger_evidence": intraday_trigger_evidence_ok(intraday_trigger),
        "inferred_activity": inferred_activity_ok(inferred_activity),
        "activity_scenario_contract": bool(dict_or_empty(compact.get("activity_scenario_contract")).get("version")),
        "activity_scenario_evidence": bool(dict_or_empty(compact.get("activity_scenario_evidence")).get("version")),
        "learning_rank_contract": bool(dict_or_empty(compact.get("learning_rank_contract")).get("version")),
        "evidence_learning_attribution": evidence_learning_attribution_ok(evidence_learning),
        "inference_learning_bridge": inference_learning_bridge_ok(inference_bridge),
        "scenario_review_targets": len(scenario_targets) > 0,
        "scenario_review_focus_items": bool(scenario_targets) and scenario_focus_count == len(scenario_targets),
        "scenario_outcome_branches": bool(scenario_targets) and scenario_outcome_count == len(scenario_targets),
        "learning_rank_signal_targets": len(list_or_empty(compact.get("learning_rank_signal_targets"))) > 0,
        "premarket_ai_context_expansion": bool(compact.get("premarket_ai_context_expansion")),
        "premarket_ai_context_active_scope": premarket_active_scope.get("ready") is True,
        "cross_evidence_review_queue": bool(dict_or_empty(compact.get("cross_evidence_review_queue")).get("available")),
    }
    missing_inputs = [key for key, value in required_inputs.items() if not value]
    ready = bool(not missing_inputs and not support_copy_body_present and package_within_char_cap)
    return {
        "available": True,
        "ready": ready,
        "path": str(path),
        "package_char_count": package_char_count,
        "max_package_chars": MAX_PACKAGE_CHARS,
        "package_within_char_cap": package_within_char_cap,
        "package_would_be_truncated": not package_within_char_cap,
        "required_inputs": required_inputs,
        "missing_inputs": missing_inputs,
        "support_copy_body_present_in_ai_input": support_copy_body_present,
        "support_copy_body_removed": not support_copy_body_present,
        "support_copy_marker_present": support_copy_marker_present,
        "support_copy_marker_length": int_or_zero(support.get("copy_message_zh_length")),
        "activity_gap_policy_visible": required_inputs.get("activity_gap_policy"),
        "historical_activity_contract_visible": required_inputs.get("historical_activity_contract_report"),
        "learning_rank_contract_visible": required_inputs.get("learning_rank_contract"),
        "evidence_learning_attribution_visible": required_inputs.get("evidence_learning_attribution"),
        "evidence_learning_attribution_target_count": int_or_zero(evidence_learning_summary.get("attribution_target_count")),
        "evidence_learning_family_status_target_count": int_or_zero(evidence_learning_summary.get("family_status_target_count")),
        "evidence_learning_pairwise_matrix_target_count": int_or_zero(evidence_learning_summary.get("pairwise_matrix_target_count")),
        "evidence_learning_missing_activity_target_count": int_or_zero(evidence_learning_summary.get("missing_activity_target_count")),
        "inference_learning_bridge_visible": required_inputs.get("inference_learning_bridge"),
        "inference_learning_bridge_row_count": int_or_zero(inference_bridge_summary.get("bridge_row_count")),
        "inference_learning_bridge_covered_count": int_or_zero(inference_bridge_summary.get("inference_covered_target_count")),
        "inference_learning_bridge_actual_trade_record_count": int_or_zero(inference_bridge_summary.get("actual_trade_record_count")),
        "inference_learning_bridge_unknown_count": int_or_zero(inference_bridge_summary.get("unknown_inference_target_count")),
        "inference_learning_bridge_low_confidence_count": int_or_zero(inference_bridge_summary.get("low_confidence_target_count")),
        "intraday_trigger_evidence_visible": required_inputs.get("intraday_trigger_evidence"),
        "intraday_trigger_target_count": int_or_zero(intraday_trigger_summary.get("scenario_target_count")),
        "intraday_triggered_count": int_or_zero(intraday_trigger_summary.get("triggered_count")),
        "intraday_near_miss_count": int_or_zero(intraday_trigger_summary.get("near_miss_count")),
        "intraday_market_data_missing_target_count": int_or_zero(intraday_trigger_summary.get("market_data_missing_target_count")),
        "inferred_activity_visible": required_inputs.get("inferred_activity"),
        "inferred_activity_row_count": int_or_zero(inferred_activity_summary.get("row_count")),
        "inferred_activity_unknown_count": int_or_zero(inferred_activity_summary.get("unknown_count")),
        "inferred_activity_actual_trade_record_count": int_or_zero(inferred_activity_summary.get("actual_trade_record_count")),
        "inferred_activity_direct_required_for_base_loop": bool(inferred_activity_summary.get("direct_activity_required_for_base_loop")),
        "inferred_activity_enhanced_direct_available": bool(inferred_activity_summary.get("enhanced_direct_activity_available")),
        "inferred_activity_snapshot_quality": inferred_activity_summary.get("postmarket_holdings_snapshot_quality") or "",
        "scenario_target_count": len(scenario_targets),
        "scenario_focus_item_target_count": scenario_focus_count,
        "scenario_outcome_branch_target_count": scenario_outcome_count,
        "premarket_ai_context_active_scope_ready": premarket_active_scope.get("ready") is True,
        "premarket_ai_context_active_scope_group_count": int_or_zero(premarket_active_scope.get("group_count")),
        "premarket_ai_context_active_scope_missing": list_or_empty(premarket_active_scope.get("missing_required_groups")),
        "learning_rank_signal_target_count": len(list_or_empty(compact.get("learning_rank_signal_targets"))),
        "policy": "Local compact-package preflight only; does not call OpenAI, query QMT, read activity, write memory, send support copy text, or allow a package that would be truncated.",
    }


def classify_status(timing, official_plan, ai_readiness, existing_review, activity_readiness):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    if existing_review.get("ready"):
        return "already_official"
    if not timing.get("memory_write_allowed_by_time"):
        return "not_due"
    if not official_plan.get("ready"):
        return "missing_official_plan"
    if not ai_readiness.get("can_request_ai"):
        return "missing_ai_readiness"
    if not activity_readiness.get("ready_to_probe"):
        return "ready_with_activity_gap"
    return "ready_to_run"


def build_official_run_policy(timing, official_plan, ai_readiness, existing_review, activity_readiness):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    official_and_ai_ready = bool(official_plan.get("ready")) and bool(ai_readiness.get("can_request_ai"))
    existing_ready = bool(existing_review.get("ready"))
    due_now = bool(timing.get("memory_write_allowed_by_time"))
    activity_ready = bool(activity_readiness.get("ready_to_probe"))
    can_request_now = bool(official_and_ai_ready and due_now and not existing_ready)
    can_request_after_due_if_gap_remains = bool(official_and_ai_ready and not existing_ready and not activity_ready)
    return {
        "can_request_ai_review_now": can_request_now,
        "can_request_ai_review_after_due_if_activity_gap_remains": can_request_after_due_if_gap_remains,
        "can_write_official_learning_now": can_request_now,
        "write_memory_requires_ai_ok": True,
        "write_memory_requires_official_review": True,
        "official_review_requires_ai_quality_gate": True,
        "draft_review_is_not_learning_sample": True,
        "requires_official_plan": True,
        "requires_ai_readiness": True,
        "requires_due_window": True,
        "activity_gap_blocks_ai_review": False,
        "activity_gap_blocks_memory_write_if_ai_ok": False,
        "activity_gap_must_be_visible_to_ai": True,
        "base_loop_uses_inferred_activity": True,
        "direct_activity_not_required_for_base_loop": True,
        "direct_activity_only_enhances_calibration": True,
        "inferred_activity_must_be_labeled_inference": True,
        "historical_activity_gap_must_be_visible_to_ai": True,
        "historical_activity_gap_blocks_ai_review": False,
        "missing_activity_is_not_no_activity": True,
        "empty_archive_index_is_not_no_activity": True,
        "official_command_collects_activity_when_readiness_ready": True,
        "official_command_skips_long_activity_probe_when_readiness_not_ready": True,
        "official_command_preserves_activity_gap_in_review_package": True,
        "official_command_requires_confirm_read_account_for_activity_probe": True,
        "official_command_requires_collect_activity_confirm": True,
        "official_command_requires_auto_userdata": True,
        "official_command_requires_archive_activity": True,
        "official_command_requires_ai_require_ai_write_memory": True,
        "activity_gap_preserved_when_probe_skipped": True,
        "postmarket_package_must_include_decision_lineage": True,
        "postmarket_package_must_include_activity_gap_policy": True,
        "postmarket_package_must_include_learning_rank_contract": True,
        "postmarket_package_must_include_inferred_activity": True,
        "postmarket_package_must_include_evidence_learning_attribution": True,
        "postmarket_package_must_include_inference_learning_bridge": True,
        "postmarket_package_must_include_historical_activity_contract_report": True,
        "policy_summary": (
            "After the postmarket window, the official AI review can run from the base loop "
            "with inferred_activity labeled as 推断, plus a visible direct-activity gap when "
            "the official plan and AI gate are ready. The wrapper "
            "checks activity readiness first; if the account-activity channel is not ready, "
            "it skips the long read-only activity probe and keeps missing activity as an "
            "explicit review gap instead of treating it as no activity. Future read-only "
            "activity imports calibrate the inference but do not block the base loop."
        ),
        "postmarket_package_required_inputs": [
            "official_ai_reviewed_holding_plan",
            "premarket_decision_lineage",
            "scenario_review_targets",
            "current_holdings_snapshot_when_available",
            "event_summary",
            "activity_snapshot_or_visible_gap",
            "historical_activity_archive_window",
            "historical_activity_contract_report",
            "intraday_trigger_evidence",
            "inferred_activity_base_loop",
            "activity_scenario_contract",
            "activity_scenario_evidence",
            "learning_rank_contract",
            "evidence_learning_attribution",
            "inference_learning_bridge",
            "premarket_ai_context_expansion",
            "ai_review_quality_gate",
        ],
    }


def build_official_command(target_date, plan_path):
    # type: (str, Path) -> str
    return (
        ".\\run_postmarket_review.ps1 -Date {date} -Plan \"{plan}\" -CollectActivity "
        "-ConfirmReadAccount -ArchiveActivity -AutoUserdata -ActivityQueryTimeout 60 "
        "-AI -RequireAI -WriteMemory"
    ).format(date=target_date, plan=str(plan_path))


def compact_ai_readiness(readiness):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    environment = readiness.get("environment") if isinstance(readiness.get("environment"), dict) else {}
    safety = readiness.get("safety_boundary") if isinstance(readiness.get("safety_boundary"), dict) else {}
    return {
        "status": readiness.get("status") or "",
        "can_request_ai": bool(readiness.get("can_request_ai")),
        "api_key_present": bool(environment.get("api_key_present")),
        "api_key_value_returned": bool(environment.get("api_key_value_returned")),
        "enabled_flag_active": bool(environment.get("enabled_flag_active")),
        "model": environment.get("model") or "",
        "no_network_call": bool(readiness.get("no_network_call")),
        "does_not_read_or_return_secret_values": bool(safety.get("does_not_read_or_return_secret_values")),
    }


def compact_activity_readiness(readiness):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    runtime = readiness.get("runtime") if isinstance(readiness.get("runtime"), dict) else {}
    return {
        "status": readiness.get("status") or "",
        "ready_to_probe": bool(readiness.get("ready_to_probe")),
        "quote_runtime_alive": bool(readiness.get("quote_runtime_alive")),
        "miniquote_running": bool(runtime.get("miniquote_running")),
        "xtmini_running": bool(runtime.get("xtmini_running")),
        "minibroker_running": bool(runtime.get("minibroker_running")),
        "minibroker_file_exists": bool(runtime.get("minibroker_file_exists")),
        "quote_port_58610_open": bool(runtime.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(runtime.get("full_client_port_58600_open")),
        "component_hint": runtime.get("account_activity_component_hint") or "",
        "next_actions": readiness.get("next_actions") or [],
    }


def summarize_activity_history(plan, archive_dir, archive_index_path=DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT):
    # type: (Dict[str, Any], Path, Path) -> Dict[str, Any]
    contract = plan.get("objective_evidence_contract") if isinstance(plan.get("objective_evidence_contract"), dict) else {}
    policy = contract.get("activity_policy") if isinstance(contract.get("activity_policy"), dict) else {}
    latest_contract_report = load_historical_activity_contract_report()
    report_summary = latest_contract_report.get("summary") if isinstance(latest_contract_report.get("summary"), dict) else {}
    report_claim_policy = latest_contract_report.get("claim_policy") if isinstance(latest_contract_report.get("claim_policy"), dict) else {}
    archive_dates = collect_activity_archive_dates(archive_dir)
    archive_index = load_activity_archive_index(archive_index_path)
    index_coverage = archive_index.get("coverage") if isinstance(archive_index.get("coverage"), dict) else {}
    index_sample = index_coverage.get("archive_day_sample") if isinstance(index_coverage.get("archive_day_sample"), list) else []
    required = (
        int_or_zero(report_summary.get("required_distinct_archive_days"))
        or int_or_zero(policy.get("historical_activity_min_distinct_archive_days"))
        or MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
    )
    index_count = int_or_zero(index_coverage.get("distinct_archive_days"))
    local_count = max(len(archive_dates), index_count)
    policy_count = int_or_zero(report_summary.get("distinct_archive_days")) or int_or_zero(policy.get("historical_activity_distinct_archive_days"))
    contract_index_count = int_or_zero(report_summary.get("distinct_archive_days")) or int_or_zero(policy.get("activity_archive_index_distinct_archive_days"))
    contract_archive_policy_ready = bool(
        report_summary.get("archive_policy_ready")
        if "archive_policy_ready" in report_summary
        else policy.get("historical_activity_archive_policy_ready")
    )
    missing_activity_is_not_no_activity = bool(
        report_claim_policy.get("missing_activity_is_not_no_activity")
        if "missing_activity_is_not_no_activity" in report_claim_policy
        else policy.get("missing_activity_is_not_no_activity")
    )
    empty_archive_index_is_not_no_activity = bool(
        report_claim_policy.get("empty_archive_index_is_not_no_activity")
        if "empty_archive_index_is_not_no_activity" in report_claim_policy
        else policy.get("empty_activity_archive_index_is_not_no_activity", True)
    )
    return {
        "archive_dir": str(archive_dir),
        "activity_archive_index_path": str(archive_index.get("path") or archive_index_path),
        "activity_archive_index_available": bool(archive_index.get("available")),
        "activity_archive_index_generated_at": str(archive_index.get("generated_at") or ""),
        "activity_archive_index_archive_count": int_or_zero(index_coverage.get("archive_count")),
        "activity_archive_index_distinct_archive_days": index_count,
        "activity_archive_index_code_count": int_or_zero(index_coverage.get("code_count")),
        "activity_archive_index_order_count": int_or_zero(index_coverage.get("order_count")),
        "activity_archive_index_trade_count": int_or_zero(index_coverage.get("trade_count")),
        "activity_archive_index_policy_ready": bool(index_coverage.get("archive_policy_ready")),
        "activity_archive_index_day_sample": index_sample,
        "local_distinct_archive_days": local_count,
        "required_distinct_archive_days": required,
        "local_archive_policy_ready": bool(local_count >= required),
        "local_archive_day_sample": archive_dates[-5:],
        "formal_contract_distinct_archive_days": policy_count,
        "formal_contract_archive_index_distinct_archive_days": contract_index_count,
        "formal_contract_archive_index_policy_ready": contract_archive_policy_ready,
        "formal_contract_archive_policy_ready": contract_archive_policy_ready,
        "formal_contract_archive_day_sample": policy.get("historical_activity_archive_day_sample") if isinstance(policy.get("historical_activity_archive_day_sample"), list) else [],
        "formal_contract_archive_count": int_or_zero(policy.get("activity_archive_count")) or policy_count,
        "formal_contract_historical_code_count": int_or_zero(report_summary.get("code_count")) or int_or_zero(policy.get("activity_historical_code_count")),
        "contract_matches_local_window": bool(policy_count == local_count and contract_index_count == index_count),
        "count_without_distinct_dates_is_insufficient": bool(policy.get("historical_activity_count_without_distinct_dates_is_insufficient")),
        "date_matched_archive_required_for_target_day_activity": bool(policy.get("date_matched_archive_required_for_target_day_activity")),
        "missing_activity_is_not_no_activity": missing_activity_is_not_no_activity,
        "empty_activity_archive_index_is_not_no_activity": empty_archive_index_is_not_no_activity,
    }


def load_activity_archive_index(path):
    # type: (Path) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {"available": False, "path": str(target), "coverage": {}, "policy": {}}
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {"available": False, "path": str(target), "coverage": {}, "policy": {}, "error": str(exc)}
    if not isinstance(data, dict):
        data = {}
    data = dict(data)
    data["available"] = True
    data["path"] = str(target)
    data["coverage"] = data.get("coverage") if isinstance(data.get("coverage"), dict) else {}
    data["policy"] = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    return data


def collect_activity_archive_dates(directory):
    # type: (Path) -> List[str]
    target_dir = Path(directory)
    if not target_dir.exists() or not target_dir.is_dir():
        return []
    dates = set()
    for path in target_dir.glob("*.yaml"):
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        date_text = activity_archive_date(data, path)
        if date_text:
            dates.add(date_text)
    return sorted(dates)


def activity_archive_date(snapshot, path):
    # type: (Dict[str, Any], Path) -> str
    candidates = []
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(snapshot.get(key))
    metadata = snapshot.get("metadata") if isinstance(snapshot.get("metadata"), dict) else {}
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(metadata.get(key))
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(summary.get(key))
    candidates.append(path.stem)
    for value in candidates:
        date_text = date_prefix_anywhere(value)
        if date_text:
            return date_text
    return ""


def date_prefix_anywhere(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    for index in range(0, max(0, len(text) - 9)):
        chunk = text[index:index + 10]
        if len(chunk) == 10 and chunk[4] == "-" and chunk[7] == "-":
            year, month, day = chunk[:4], chunk[5:7], chunk[8:10]
            if year.isdigit() and month.isdigit() and day.isdigit():
                return chunk
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return ""


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def next_actions(status, target_date, activity_history=None, run_policy=None):
    # type: (str, str, Any, Any) -> list
    activity_history = activity_history if isinstance(activity_history, dict) else {}
    run_policy = run_policy if isinstance(run_policy, dict) else {}
    history_note = "Historical activity archive window is {}/{} distinct days; keep accumulating successful read-only archives.".format(
        int_or_zero(activity_history.get("local_distinct_archive_days")),
        int_or_zero(activity_history.get("required_distinct_archive_days")) or MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS,
    )
    gap_run_note = (
        "If activity readiness is still false after close, the base loop may still run from inferred_activity; "
        "the official command will skip the long read-only activity probe and preserve the direct-activity gap for later calibration."
    )
    if status == "already_official":
        return ["The target-date official AI postmarket learning review already exists; verify memory rank adjustments on the next plan."]
    if status == "not_due":
        actions = [
            "Wait until {} reaches the postmarket window, then rerun this readiness report.".format(target_date),
            history_note,
        ]
        if run_policy.get("can_request_ai_review_after_due_if_activity_gap_remains"):
            actions.append(gap_run_note)
        return actions
    if status == "missing_official_plan":
        return ["Regenerate the target-date official AI holding plan before running postmarket learning."]
    if status == "missing_ai_readiness":
        return ["Fix sanitized AI readiness first; do not open or print .env in the process."]
    if status == "ready_with_activity_gap":
        return [
            "Base postmarket learning can proceed with inferred_activity after the due window; direct QMT activity remains an enhanced calibration gap.",
            "Rerun .\\run_activity_readiness.ps1 only after QMT login/support changes, not as a blocker for base review.",
            gap_run_note,
            history_note,
        ]
    return ["Run the official command shown in this report after the market has closed.", history_note]


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    timing = report.get("timing") or {}
    plan = report.get("official_plan") or {}
    existing = report.get("existing_postmarket_review") or {}
    ai_package = report.get("ai_package_preflight") or {}
    ai = report.get("ai_readiness") or {}
    activity = report.get("activity_readiness") or {}
    history = report.get("activity_history_window") or {}
    run_policy = report.get("official_run_policy") or {}
    lines = [
        "# AShare Copilot Postmarket Learning Readiness",
        "",
        "- Generated: `{}` ({})".format(report.get("generated_at") or "", report.get("time_zone_label") or ""),
        "- Target date: `{}`".format(report.get("target_date") or ""),
        "- Status: `{}` / `{}`".format(report.get("status") or "", report.get("status_label") or ""),
        "",
        "## Timing",
        "",
        "- Timing status: `{}`".format(timing.get("status") or ""),
        "- Memory write allowed by time: `{}`".format(bool(timing.get("memory_write_allowed_by_time"))),
        "- Message: {}".format(timing.get("message") or "--"),
        "",
        "## Official Plan",
        "",
        "- Ready: `{}`".format(bool(plan.get("ready"))),
        "- Path: `{}`".format(plan.get("path") or ""),
        "- Status: `{}` / AI `{}` / quality `{}`".format(plan.get("decision_status") or "", plan.get("ai_status") or "", plan.get("quality_status") or ""),
        "",
        "## Existing Review",
        "",
        "- Official review ready: `{}`".format(bool(existing.get("ready"))),
        "- Path: `{}`".format(existing.get("path") or ""),
        "- Review status: `{}` / AI `{}` / targets `{}`".format(existing.get("review_status") or "", existing.get("ai_status") or "", existing.get("scenario_target_count") or 0),
        "",
        "## AI Package Preflight",
        "",
        "- Ready: `{}` / available `{}`".format(bool(ai_package.get("ready")), bool(ai_package.get("available"))),
        "- Compact package size: `{}` / `{}` / within cap `{}`".format(
            ai_package.get("package_char_count") if "package_char_count" in ai_package else "--",
            ai_package.get("max_package_chars") if "max_package_chars" in ai_package else "--",
            ai_package.get("package_within_char_cap") if "package_within_char_cap" in ai_package else "--",
        ),
        "- Missing inputs: `{}`".format(", ".join(ai_package.get("missing_inputs") or []) or "none"),
        "- Activity gap policy visible: `{}` / historical contract visible `{}` / learning-rank contract visible `{}`".format(
            bool(ai_package.get("activity_gap_policy_visible")),
            bool(ai_package.get("historical_activity_contract_visible")),
            bool(ai_package.get("learning_rank_contract_visible")),
        ),
        "- Evidence learning attribution visible: `{}` / targets `{}` / family rows `{}` / pairwise rows `{}` / missing activity `{}`".format(
            bool(ai_package.get("evidence_learning_attribution_visible")),
            ai_package.get("evidence_learning_attribution_target_count") or 0,
            ai_package.get("evidence_learning_family_status_target_count") or 0,
            ai_package.get("evidence_learning_pairwise_matrix_target_count") or 0,
            ai_package.get("evidence_learning_missing_activity_target_count") or 0,
        ),
        "- Intraday trigger evidence visible: `{}` / targets `{}` / triggered `{}` / near `{}` / missing market data `{}`".format(
            bool(ai_package.get("intraday_trigger_evidence_visible")),
            ai_package.get("intraday_trigger_target_count") or 0,
            ai_package.get("intraday_triggered_count") or 0,
            ai_package.get("intraday_near_miss_count") or 0,
            ai_package.get("intraday_market_data_missing_target_count") or 0,
        ),
        "- Inferred activity visible: `{}` / rows `{}` / unknown `{}` / actual trade records `{}` / direct required `{}` / enhanced direct available `{}`".format(
            bool(ai_package.get("inferred_activity_visible")),
            ai_package.get("inferred_activity_row_count") or 0,
            ai_package.get("inferred_activity_unknown_count") or 0,
            ai_package.get("inferred_activity_actual_trade_record_count") or 0,
            bool(ai_package.get("inferred_activity_direct_required_for_base_loop")),
            bool(ai_package.get("inferred_activity_enhanced_direct_available")),
        ),
        "- Inference learning bridge visible: `{}` / rows `{}` / covered `{}` / actual trade records `{}` / unknown `{}` / low confidence `{}`".format(
            bool(ai_package.get("inference_learning_bridge_visible")),
            ai_package.get("inference_learning_bridge_row_count") or 0,
            ai_package.get("inference_learning_bridge_covered_count") or 0,
            ai_package.get("inference_learning_bridge_actual_trade_record_count") or 0,
            ai_package.get("inference_learning_bridge_unknown_count") or 0,
            ai_package.get("inference_learning_bridge_low_confidence_count") or 0,
        ),
        "- Scenario targets: `{}` / learning signal targets `{}`".format(
            ai_package.get("scenario_target_count") or 0,
            ai_package.get("learning_rank_signal_target_count") or 0,
        ),
        "- Support copy body sent to AI: `{}` / marker present `{}` / marker length `{}`".format(
            bool(ai_package.get("support_copy_body_present_in_ai_input")),
            bool(ai_package.get("support_copy_marker_present")),
            ai_package.get("support_copy_marker_length") or 0,
        ),
        "",
        "## AI And Activity",
        "",
        "- AI ready: `{}` / key present `{}` / key value returned `{}`".format(bool(ai.get("can_request_ai")), bool(ai.get("api_key_present")), bool(ai.get("api_key_value_returned"))),
        "- Activity ready to probe: `{}` / status `{}` / hint `{}`".format(bool(activity.get("ready_to_probe")), activity.get("status") or "", activity.get("component_hint") or ""),
        "- Historical activity window: `{}/{}` distinct days / ready `{}` / contract matches local `{}`".format(
            history.get("local_distinct_archive_days") or 0,
            history.get("required_distinct_archive_days") or MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS,
            bool(history.get("local_archive_policy_ready")),
            bool(history.get("contract_matches_local_window")),
        ),
        "- Activity archive index: available `{}` / days `{}` / codes `{}` / orders `{}` / trades `{}`".format(
            bool(history.get("activity_archive_index_available")),
            history.get("activity_archive_index_distinct_archive_days") or 0,
            history.get("activity_archive_index_code_count") or 0,
            history.get("activity_archive_index_order_count") or 0,
            history.get("activity_archive_index_trade_count") or 0,
        ),
        "- Activity archive index path: `{}`".format(history.get("activity_archive_index_path") or ""),
        "",
        "## Official Run Policy",
        "",
        "- Can request AI review now: `{}`".format(bool(run_policy.get("can_request_ai_review_now"))),
        "- Can request AI review after due if activity gap remains: `{}`".format(bool(run_policy.get("can_request_ai_review_after_due_if_activity_gap_remains"))),
        "- Activity gap blocks AI review: `{}`".format(bool(run_policy.get("activity_gap_blocks_ai_review"))),
        "- Direct activity required for base loop: `{}`".format(bool(not run_policy.get("direct_activity_not_required_for_base_loop"))),
        "- Direct activity only enhances calibration: `{}`".format(bool(run_policy.get("direct_activity_only_enhances_calibration"))),
        "- Long activity probe skipped when readiness is not ready: `{}`".format(bool(run_policy.get("official_command_skips_long_activity_probe_when_readiness_not_ready"))),
        "- Activity gap must be visible to AI: `{}`".format(bool(run_policy.get("activity_gap_must_be_visible_to_ai"))),
        "- Inference learning bridge required: `{}`".format(bool(run_policy.get("postmarket_package_must_include_inference_learning_bridge"))),
        "- Missing activity is no-activity proof: `{}`".format(not bool(run_policy.get("missing_activity_is_not_no_activity"))),
        "- Policy: {}".format(run_policy.get("policy_summary") or "--"),
        "",
        "## Official Command",
        "",
        "```powershell",
        report.get("official_command") or "",
        "```",
        "",
        "## Next Actions",
        "",
    ]
    for action in report.get("next_actions") or []:
        lines.append("- {}".format(action))
    lines.extend([
        "",
        "## Safety",
        "",
        "- Read-only readiness report only.",
        "- Does not call OpenAI, query accounts, read activity, write memory, or create/cancel orders.",
        "",
    ])
    return "\n".join(lines)


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(payload, file, allow_unicode=True, sort_keys=False)


def load_json(path):
    # type: (Path) -> Dict[str, Any]
    try:
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def status_label(status):
    # type: (str) -> str
    return {
        "already_official": "official learning review already exists",
        "not_due": "not due yet",
        "missing_official_plan": "missing official AI plan",
        "missing_ai_readiness": "AI readiness missing",
        "ready_with_activity_gap": "ready after close, but activity evidence gap remains",
        "ready_to_run": "ready to run official AI postmarket learning",
    }.get(str(status or ""), str(status or ""))


if __name__ == "__main__":
    sys.exit(main())
