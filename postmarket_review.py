import argparse
import io
import json
import sys
from datetime import time
from pathlib import Path
from typing import Any, Dict, List

import yaml

from ai.openai_analyzer import analyze_decision_package
from analysis.decision_lineage import (
    build_decision_lineage,
    compact_decision_lineage_for_ai,
    render_decision_lineage_markdown,
)
from analysis.cross_evidence_matrix import (
    build_pairwise_cross_evidence_matrix,
    compact_pairwise_cross_evidence_matrix,
)
from analysis.cross_evidence_blockers import (
    attach_cross_evidence_blockers_to_items,
    compact_cross_evidence_blocker_report_for_ai,
    compact_cross_evidence_blocker_row,
    load_cross_evidence_blocker_report,
)
from analysis.cross_evidence_review_queue import (
    compact_cross_evidence_review_queue_for_ai,
    load_cross_evidence_review_queue_report,
)
from analysis.evidence_priority import build_evidence_priority_status
from analysis.decision_basis_chain import build_decision_basis_chain
from analysis.objective_evidence import build_objective_evidence_contract, compact_objective_evidence_for_ai
from analysis.learning_rank_contract import (
    build_learning_rank_contract,
    build_learning_rank_signal_targets,
    compact_learning_rank_contract_for_ai,
)
from analysis.evidence_learning_attribution import (
    build_evidence_learning_attribution,
    compact_evidence_learning_attribution_for_ai,
)
from analysis.activity_scenario_contract import (
    build_activity_scenario_contract,
    build_activity_scenario_targets,
    compact_activity_scenario_contract_for_ai,
)
from analysis.activity_scenario_evidence import (
    build_activity_scenario_evidence,
    compact_activity_scenario_evidence_for_ai,
)
from analysis.intraday_trigger_evidence import (
    build_intraday_trigger_evidence,
    compact_intraday_trigger_evidence_for_ai,
)
from analysis.inferred_activity import (
    build_inferred_activity,
    compact_inferred_activity_for_ai,
)
from analysis.inference_learning_bridge import (
    build_inference_learning_bridge,
    compact_inference_learning_bridge_for_ai,
)
from analysis.historical_activity_contract import (
    compact_historical_activity_contract_report_for_ai,
    load_historical_activity_contract_report,
)
from analysis.review_contract import build_ai_review_contract
from analysis.ai_context_expansion import (
    build_ai_context_expansion,
    compact_ai_context_expansion_for_ai,
    ensure_ai_context_expansion,
    render_ai_context_expansion_markdown,
)
from analysis.scenario_outcome_contract import compact_scenario_outcome_branches
from storage.db import list_recent_events
from storage.trading_memory_db import insert_outcome_review
from time_utils import CHINA_TIME_LABEL, china_now, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_EVENT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_MEMORY_DB = PROJECT_DIR / "trading_memory.sqlite3"
DEFAULT_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "postmarket"
DEFAULT_HOLDINGS_SNAPSHOT = PROJECT_DIR / "holdings_snapshot.yaml"
DEFAULT_ACTIVITY_SNAPSHOT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
POSTMARKET_MEMORY_READY_TIME = time(15, 30)
ACTIVITY_GAP_POLICY_VERSION = "2026-07-05-postmarket-activity-gap-policy-v1"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    trading_date = args.date or china_today()
    package = build_review_package(args, trading_date)
    if args.write_memory and not (package.get("postmarket_review_timing") or {}).get("memory_write_allowed", True):
        apply_not_due_review_status(package)
        package["ai_context_expansion"] = build_ai_context_expansion(
            package.get("ai_review"),
            package_kind="postmarket_review",
            trading_date=trading_date,
            source_path=str(Path(args.output_dir) / "{}.json".format(trading_date)),
        )
        md_path = write_review_outputs(package, args.output_dir, trading_date)
        print("Postmarket review draft written: {}".format(md_path))
        print(
            (package.get("postmarket_review_timing") or {}).get("memory_write_block_reason")
            or "Postmarket memory write is not allowed for this review date.",
            file=sys.stderr,
        )
        return 8

    ai_requested = bool(args.ai or args.require_ai)
    if ai_requested:
        package["ai_review"] = analyze_decision_package(compact_review_for_ai(package), kind="postmarket_review", enabled=None)
    else:
        package["ai_review"] = {"enabled": False, "status": "skipped", "summary": "本次复盘未请求 AI 审核；默认关闭。"}
    apply_ai_review_status(package, ai_requested)
    package["ai_context_expansion"] = build_ai_context_expansion(
        package.get("ai_review"),
        package_kind="postmarket_review",
        trading_date=trading_date,
        source_path=str(Path(args.output_dir) / "{}.json".format(trading_date)),
    )

    md_path = write_review_outputs(package, args.output_dir, trading_date)
    print("盘后复盘已写入：{}".format(md_path))

    if args.require_ai and package.get("ai_review", {}).get("status") != "ok":
        print("AI 复盘被设置为必须，但未完成：{}".format(package.get("ai_review", {}).get("status")), file=sys.stderr)
        return 6

    if args.write_memory and not package.get("official_review"):
        print(
            "盘后复盘未通过 AI 复核，已保留本地草稿，但不会写入正式学习记忆。",
            file=sys.stderr,
        )
        return 7

    if args.write_memory:
        review_id = insert_outcome_review(args.trading_memory_db, build_memory_review(package))
        print("已写入交易记忆复盘：#{}".format(review_id))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="生成 AShare Copilot 盘后复盘")
    parser.add_argument("--date", default="", help="交易日 YYYY-MM-DD；留空用北京时间今天")
    parser.add_argument("--event-db", default=str(DEFAULT_EVENT_DB), help="提醒事件 SQLite 路径")
    parser.add_argument("--trading-memory-db", default=str(DEFAULT_MEMORY_DB), help="交易记忆 SQLite 路径")
    parser.add_argument("--plan", default="", help="盘前冻结持仓计划 JSON；留空按日期查找")
    parser.add_argument("--holdings-snapshot", default=str(DEFAULT_HOLDINGS_SNAPSHOT), help="持仓快照 YAML")
    parser.add_argument("--activity-snapshot", default=str(DEFAULT_ACTIVITY_SNAPSHOT), help="委托/成交活动快照 YAML")
    parser.add_argument("--activity-archive-dir", default=str(DEFAULT_ACTIVITY_ARCHIVE_DIR), help="委托/成交活动归档目录")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    parser.add_argument("--event-limit", type=int, default=80, help="纳入最近多少条提醒事件")
    parser.add_argument("--ai", action="store_true", help="请求 AI 审核压缩复盘包；仍需环境变量显式启用")
    parser.add_argument("--require-ai", action="store_true", help="要求 AI 复盘成功；未完成时返回非 0，且不写入正式复盘记忆")
    parser.add_argument("--write-memory", action="store_true", help="AI 复核成功后把复盘摘要写入本地交易记忆")
    parser.add_argument("--activity-archive-index", default=str(DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT), help="read-only activity archive index YAML")
    return parser.parse_args()


def build_review_package(args, trading_date):
    # type: (argparse.Namespace, str) -> Dict[str, Any]
    plan_path = Path(args.plan) if args.plan else DEFAULT_PLAN_DIR / "{}.json".format(trading_date)
    plan = load_json(plan_path)
    cross_evidence_blocker_report = plan.get("cross_evidence_blocker_report") if isinstance(plan.get("cross_evidence_blocker_report"), dict) else load_cross_evidence_blocker_report()
    cross_evidence_blocker_compact = compact_cross_evidence_blocker_report_for_ai(
        cross_evidence_blocker_report,
        row_limit=15,
        pair_limit=4,
    )
    cross_evidence_review_queue = compact_cross_evidence_review_queue_for_ai(
        plan.get("cross_evidence_review_queue")
        if isinstance(plan.get("cross_evidence_review_queue"), dict)
        else load_cross_evidence_review_queue_report(),
        item_limit=6,
        row_limit=5,
    )
    if isinstance(plan, dict) and plan:
        plan = dict(plan)
        plan["items"] = attach_cross_evidence_blockers_to_items(plan.get("items"), cross_evidence_blocker_report)
        plan["cross_evidence_blocker_report"] = cross_evidence_blocker_compact
        plan["cross_evidence_review_queue"] = cross_evidence_review_queue
        plan["ai_context_expansion"] = ensure_ai_context_expansion(
            plan,
            package_kind="premarket_holding_plan",
            trading_date=trading_date,
            source_path=str(plan_path),
        )
    holdings = load_yaml(args.holdings_snapshot)
    activity, activity_source = load_activity_for_review(args.activity_snapshot, args.activity_archive_dir, trading_date)
    try:
        events = list_recent_events(args.event_db, limit=args.event_limit)
    except Exception:
        events = []
    event_summary = summarize_events(events)
    scenario_review_targets = build_scenario_review_targets(plan)
    intraday_trigger_evidence = build_intraday_trigger_evidence(
        scenario_review_targets,
        args.event_db,
        trading_date,
    )
    holding_plan_governance = summarize_plan_governance(plan)
    plan_summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    activity_evidence_report = build_activity_evidence_report_for_review(args, trading_date, plan_path, plan)
    latest_historical_activity_contract_report = load_historical_activity_contract_report()
    activity_history_window = build_activity_history_window(
        plan,
        Path(args.activity_archive_dir),
        Path(args.activity_archive_index),
        latest_historical_activity_contract_report,
    )
    plan_historical_activity_contract_report = (
        plan.get("historical_activity_contract_report")
        if isinstance(plan.get("historical_activity_contract_report"), dict)
        else {}
    )
    historical_activity_contract_report = compact_historical_activity_contract_report_for_ai(
        latest_historical_activity_contract_report
        if latest_historical_activity_contract_report.get("contract_ok")
        else plan_historical_activity_contract_report
    )
    review_timing = build_postmarket_review_timing(trading_date)
    activity_snapshot_evidence = build_activity_review_status(activity, trading_date, activity_source)
    activity_gap_policy = build_activity_gap_policy(
        activity_snapshot_evidence,
        activity_evidence_report,
        activity_history_window,
        review_timing,
        trading_date,
    )
    learning_rank_contract = build_learning_rank_contract(
        scenario_review_targets,
        activity_gap_policy,
        activity_history_window,
    )
    learning_rank_signal_targets = build_learning_rank_signal_targets(scenario_review_targets, limit=60)
    activity_scenario_contract = build_activity_scenario_contract(
        scenario_review_targets,
        activity_gap_policy,
        activity_history_window,
    )
    activity_scenario_targets = build_activity_scenario_targets(scenario_review_targets, limit=80)
    activity_scenario_evidence = build_activity_scenario_evidence(
        activity_scenario_targets,
        activity_evidence_report,
    )
    inferred_activity = build_inferred_activity(
        plan,
        scenario_review_targets,
        intraday_trigger_evidence,
        holdings,
        activity_scenario_evidence,
        trading_date,
    )
    evidence_learning_attribution = build_evidence_learning_attribution(
        scenario_review_targets,
        intraday_trigger_evidence,
        activity_scenario_evidence,
    )
    inference_learning_bridge = build_inference_learning_bridge(
        scenario_review_targets,
        inferred_activity,
        evidence_learning_attribution,
    )
    decision_lineage = build_decision_lineage(
        plan,
        kind="postmarket_review",
        source_path=str(plan_path),
    )
    premarket_ai_context_expansion = ensure_ai_context_expansion(
        plan,
        package_kind="premarket_holding_plan",
        trading_date=trading_date,
        source_path=str(plan_path),
    )
    holdings_quality = assess_holdings_snapshot_quality(holdings)
    holdings_snapshot_valid = bool(holdings_quality.get("snapshot_valid"))
    return {
        "review_type": "postmarket_review",
        "trading_date": trading_date,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "postmarket_review_timing": review_timing,
        "premarket_plan_path": str(plan_path),
        "premarket_plan_available": bool(plan),
        "premarket_plan": plan,
        "premarket_plan_compact": compact_plan_for_review(plan),
        "decision_lineage": decision_lineage,
        "premarket_ai_context_expansion": premarket_ai_context_expansion,
        "holding_plan_governance": holding_plan_governance,
        "decision_review_contract": build_ai_review_contract("postmarket_review", plan_summary),
        "objective_evidence_contract": build_objective_evidence_contract("postmarket_review", plan_summary),
        "holdings_snapshot_available": holdings_snapshot_valid,
        "holdings_snapshot_quality": holdings_quality.get("snapshot_quality"),
        "holdings_snapshot_message": holdings_quality.get("message"),
        "holdings_snapshot": compact_holdings(holdings, holdings_quality),
        "activity_snapshot_available": bool(activity),
        "activity_snapshot_source": activity_source,
        "activity_snapshot": compact_activity(activity, trading_date, activity_source),
        "activity_snapshot_evidence": activity_snapshot_evidence,
        "activity_evidence_report": activity_evidence_report,
        "cross_evidence_blocker_report": cross_evidence_blocker_compact,
        "cross_evidence_review_queue": cross_evidence_review_queue,
        "activity_history_window": activity_history_window,
        "historical_activity_contract_report": historical_activity_contract_report,
        "activity_gap_policy": activity_gap_policy,
        "intraday_trigger_evidence": intraday_trigger_evidence,
        "activity_scenario_contract": activity_scenario_contract,
        "activity_scenario_targets": activity_scenario_targets,
        "activity_scenario_evidence": activity_scenario_evidence,
        "inferred_activity": inferred_activity,
        "learning_rank_contract": learning_rank_contract,
        "learning_rank_signal_targets": learning_rank_signal_targets,
        "learning_rank_signals": [],
        "evidence_learning_attribution": evidence_learning_attribution,
        "evidence_learning_attributions": [],
        "inference_learning_bridge": inference_learning_bridge,
        "events": [compact_event(event) for event in events],
        "event_summary": event_summary,
        "scenario_review_targets": scenario_review_targets,
        "review_status": "local_review_draft_pending_ai",
        "review_status_label": "本地复盘草稿，等待 AI 复核",
        "official_review": False,
        "ai_required_for_official_review": True,
        "official_review_policy": "盘后复盘只有在 AI 复核成功后才标记为正式学习样本；未复核版本只作为本地草稿和证据包。",
        "review_questions": [
            "Use cross_evidence_blocker_report to separate genuine failed reasoning from evidence that was already unresolved before the session.",
            "Use cross_evidence_review_queue to check which pre-session review tasks remained unresolved, and do not treat that queue as evidence.",
            "Use historical_activity_contract_report to keep historical order/trade evidence limited to successful read-only archives or broker-verified historical backfill; holdings, cash, quotes, failures, support requests, and AI inference cannot substitute.",
            "Separate intraday price-trigger evidence from order/trade activity evidence: a touched level is not execution, and missing activity is not no action.",
            "Use inferred_activity as base-loop inference only: every conclusion must say 推断 and must not be described as a real QMT order/trade record.",
            "Use inference_learning_bridge to compare each 推断 row against the exact premarket scenario and decision-basis chain before forming learning_rank_signals.",
            "If read-only QMT activity becomes available later, use it only to calibrate inferred_activity; lack of direct activity must not block postmarket review or learning memory.",
            "盘前依据是否仍成立，哪些证据被日内走势推翻？",
            "盘前推荐持仓席位是否控制在小清单内；入选前证据预审和自动减法是否经得起当天结果验证？",
            "买入/补仓/做T/减仓条件是否触发，触发后是否成功？",
            "委托/成交覆盖报告显示的是当前日证据、同日归档、仅历史归档还是缺口？缺口不能被解释为没有操作。",
            "失败动作的原因是价格、行业、消息、仓位、纪律还是证据不足？",
            "哪些复盘样本应影响下一次选股依据和优先级？",
        ],
        "disclaimer": "盘后复盘是本地记忆和学习材料，不是交易指令。",
    }


def build_postmarket_review_timing(trading_date):
    # type: (str) -> Dict[str, Any]
    now = china_now()
    today = china_today()
    result = {
        "status": "eligible",
        "label": "Postmarket review may be generated",
        "message": "The requested date is not in the future and the review can be generated.",
        "memory_write_allowed": True,
        "memory_write_block_reason": "",
        "trading_date": trading_date or "",
        "china_today": today,
        "china_now": now.isoformat(timespec="seconds"),
        "time_zone_label": CHINA_TIME_LABEL,
        "memory_ready_after": POSTMARKET_MEMORY_READY_TIME.strftime("%H:%M"),
    }
    if trading_date and trading_date > today:
        result.update(
            {
                "status": "not_due_future_trading_date",
                "label": "Postmarket review is not due yet",
                "message": "The requested trading date is still in the future.",
                "memory_write_allowed": False,
                "memory_write_block_reason": (
                    "Postmarket learning memory was blocked because the requested trading date {} "
                    "is later than the current Mainland China date {}. Run the AI postmarket review "
                    "after that trading day has closed."
                ).format(trading_date, today),
            }
        )
    elif trading_date == today and now.time() < POSTMARKET_MEMORY_READY_TIME:
        result.update(
            {
                "status": "not_due_before_postmarket_window",
                "label": "Postmarket review is before the postmarket window",
                "message": "The requested trading date is today, but Mainland China market close has not passed.",
                "memory_write_allowed": False,
                "memory_write_block_reason": (
                    "Postmarket learning memory was blocked because {} has not reached {} {} yet. "
                    "Generate the official AI review after the trading session is over."
                ).format(today, POSTMARKET_MEMORY_READY_TIME.strftime("%H:%M"), CHINA_TIME_LABEL),
            }
        )
    return result


def build_activity_history_window(plan, archive_dir, archive_index_path=DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT, historical_contract_report=None):
    # type: (Dict[str, Any], Path, Path, Any) -> Dict[str, Any]
    contract = plan.get("objective_evidence_contract") if isinstance(plan.get("objective_evidence_contract"), dict) else {}
    policy = contract.get("activity_policy") if isinstance(contract.get("activity_policy"), dict) else {}
    report = historical_contract_report if isinstance(historical_contract_report, dict) else load_historical_activity_contract_report()
    report_summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    report_claim_policy = report.get("claim_policy") if isinstance(report.get("claim_policy"), dict) else {}
    archive_dates = collect_activity_archive_dates(archive_dir)
    archive_index = load_activity_archive_index(archive_index_path)
    index_coverage = archive_index.get("coverage") if isinstance(archive_index.get("coverage"), dict) else {}
    index_sample = index_coverage.get("archive_day_sample") if isinstance(index_coverage.get("archive_day_sample"), list) else []
    required = int(
        number_or_zero(report_summary.get("required_distinct_archive_days"))
        or number_or_zero(policy.get("historical_activity_min_distinct_archive_days"))
        or 20
    )
    index_count = int(number_or_zero(index_coverage.get("distinct_archive_days")))
    local_count = max(len(archive_dates), index_count)
    contract_count = int(
        number_or_zero(report_summary.get("distinct_archive_days"))
        or number_or_zero(policy.get("historical_activity_distinct_archive_days"))
    )
    contract_index_count = int(
        number_or_zero(report_summary.get("distinct_archive_days"))
        or number_or_zero(policy.get("activity_archive_index_distinct_archive_days"))
    )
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
        "activity_archive_index_archive_count": int(number_or_zero(index_coverage.get("archive_count"))),
        "activity_archive_index_distinct_archive_days": index_count,
        "activity_archive_index_code_count": int(number_or_zero(index_coverage.get("code_count"))),
        "activity_archive_index_order_count": int(number_or_zero(index_coverage.get("order_count"))),
        "activity_archive_index_trade_count": int(number_or_zero(index_coverage.get("trade_count"))),
        "activity_archive_index_policy_ready": bool(index_coverage.get("archive_policy_ready")),
        "activity_archive_index_day_sample": index_sample,
        "local_distinct_archive_days": local_count,
        "required_distinct_archive_days": required,
        "local_archive_policy_ready": bool(local_count >= required),
        "local_archive_day_sample": archive_dates[-5:],
        "formal_contract_distinct_archive_days": contract_count,
        "formal_contract_archive_index_distinct_archive_days": contract_index_count,
        "formal_contract_archive_index_policy_ready": contract_archive_policy_ready,
        "formal_contract_archive_policy_ready": contract_archive_policy_ready,
        "formal_contract_archive_day_sample": policy.get("historical_activity_archive_day_sample") if isinstance(policy.get("historical_activity_archive_day_sample"), list) else [],
        "formal_contract_archive_count": int(number_or_zero(policy.get("activity_archive_count")) or contract_count),
        "formal_contract_historical_code_count": int(number_or_zero(report_summary.get("code_count")) or number_or_zero(policy.get("activity_historical_code_count"))),
        "contract_matches_local_window": bool(contract_count == local_count and contract_index_count == index_count),
        "count_without_distinct_dates_is_insufficient": bool(policy.get("historical_activity_count_without_distinct_dates_is_insufficient")),
        "date_matched_archive_required_for_target_day_activity": bool(policy.get("date_matched_archive_required_for_target_day_activity")),
        "missing_activity_is_not_no_activity": missing_activity_is_not_no_activity,
        "empty_activity_archive_index_is_not_no_activity": empty_archive_index_is_not_no_activity,
        "policy": "Historical order/trade behavior needs distinct read-only activity archive days or verified broker backfill; holdings/cash/current position cannot substitute.",
    }


def build_activity_gap_policy(activity_evidence, activity_report, activity_history, timing, trading_date):
    # type: (Any, Any, Any, Any, str) -> Dict[str, Any]
    evidence = activity_evidence if isinstance(activity_evidence, dict) else {}
    report = activity_report if isinstance(activity_report, dict) else {}
    history = activity_history if isinstance(activity_history, dict) else {}
    timing_data = timing if isinstance(timing, dict) else {}
    counts = report.get("counts") if isinstance(report.get("counts"), dict) else {}
    refresh = report.get("last_refresh") if isinstance(report.get("last_refresh"), dict) else {}
    status = str(evidence.get("status") or "")
    current_day_ready = bool(status == "matched_trading_date")
    current_supported = int(number_or_zero(counts.get("current_day_supported_count")))
    archive_supported = int(number_or_zero(counts.get("date_matched_archive_supported_count")))
    missing_count = int(number_or_zero(counts.get("missing_count")))
    row_count = int(number_or_zero(counts.get("row_count")))
    return {
        "version": ACTIVITY_GAP_POLICY_VERSION,
        "trading_date": trading_date or "",
        "review_timing_status": timing_data.get("status") or "",
        "activity_snapshot_status": status,
        "activity_snapshot_label": evidence.get("label") or "",
        "activity_snapshot_available": bool(status and status != "missing"),
        "current_day_activity_evidence_ready": current_day_ready,
        "current_day_supported_row_count": current_supported,
        "date_matched_archive_supported_row_count": archive_supported,
        "missing_activity_row_count": missing_count,
        "activity_row_count": row_count,
        "last_refresh_status": refresh.get("status") or "",
        "activity_gap_blocks_ai_review": False,
        "activity_gap_blocks_official_learning_if_ai_ok": False,
        "activity_gap_must_be_visible_to_ai": True,
        "base_loop_uses_inferred_activity": True,
        "direct_activity_not_required_for_base_loop": True,
        "direct_activity_only_enhances_calibration": True,
        "inferred_activity_must_be_labeled_inference": True,
        "missing_activity_is_not_no_activity": True,
        "same_day_snapshot_or_date_matched_archive_required_for_activity_claim": True,
        "status_file_is_diagnostic_only": True,
        "connection_probe_is_diagnostic_only": True,
        "failure_report_is_diagnostic_only": True,
        "historical_activity_window_required": True,
        "historical_activity_gap_must_be_visible_to_ai": True,
        "historical_activity_gap_blocks_ai_review": False,
        "local_distinct_archive_days": int(number_or_zero(history.get("local_distinct_archive_days"))),
        "required_distinct_archive_days": int(number_or_zero(history.get("required_distinct_archive_days"))),
        "local_archive_policy_ready": bool(history.get("local_archive_policy_ready")),
        "activity_archive_index_available": bool(history.get("activity_archive_index_available")),
        "activity_archive_index_distinct_archive_days": int(number_or_zero(history.get("activity_archive_index_distinct_archive_days"))),
        "activity_archive_index_code_count": int(number_or_zero(history.get("activity_archive_index_code_count"))),
        "empty_archive_index_is_not_no_activity": bool(history.get("empty_activity_archive_index_is_not_no_activity", True)),
        "historical_activity_count_without_distinct_dates_is_insufficient": bool(history.get("count_without_distinct_dates_is_insufficient")),
        "review_instruction": "Treat missing QMT activity as an evidence gap, not as no order/no trade. Build base-loop inferred_activity from the frozen plan, intraday triggers, and postmarket holdings/cash/available/cost changes; every such conclusion must say 推断 and remain separate from real order/trade records.",
        "not_evidence_policy": "Refresh status, connection probes, failure reports, cash, holdings, and empty archive indexes are diagnostics/context only; they cannot prove no orders, no trades, no cancellations, or no failed entrusts.",
        "safety_boundary": {
            "read_only_review_context": True,
            "broker_action_allowed": False,
            "raw_tick_stream_allowed": False,
            "credentials_allowed": False,
            "full_account_id_allowed": False,
        },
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


def build_activity_evidence_report_for_review(args, trading_date, plan_path, plan):
    # type: (argparse.Namespace, str, Path, Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(plan, dict) or not plan:
        return {
            "available": False,
            "coverage_report": True,
            "raw_activity_snapshot": False,
            "counts": {},
            "rows": [],
            "policy": "No frozen holding plan was available; keep order/trade activity as an evidence gap.",
        }
    try:
        from activity_evidence_report import DEFAULT_ACTIVITY_STATUS, build_activity_evidence_report

        class ReportArgs(object):
            pass

        report_args = ReportArgs()
        report_args.activity_snapshot = args.activity_snapshot
        report_args.activity_status = str(DEFAULT_ACTIVITY_STATUS)
        report_args.activity_archive_dir = args.activity_archive_dir
        report = build_activity_evidence_report(report_args, trading_date, plan_path, plan)
        return compact_activity_evidence_context_for_review(report)
    except Exception as exc:
        return {
            "available": False,
            "coverage_report": True,
            "raw_activity_snapshot": False,
            "counts": {},
            "rows": [],
            "error": short_text(exc, 180),
            "policy": "Activity evidence report failed to build; keep order/trade activity as an evidence gap.",
        }


def apply_not_due_review_status(package):
    # type: (Dict[str, Any]) -> None
    timing = package.get("postmarket_review_timing") if isinstance(package.get("postmarket_review_timing"), dict) else {}
    status = str(timing.get("status") or "postmarket_review_not_due")
    label = str(timing.get("label") or "Postmarket review is not due yet")
    message = str(timing.get("message") or "Postmarket review is not due yet.")
    package["ai_review"] = {
        "enabled": False,
        "status": status,
        "summary": message,
    }
    package["review_status"] = status
    package["review_status_label"] = label
    package["official_review"] = False
    package["ai_required_for_official_review"] = True
    package["official_review_policy"] = timing.get("memory_write_block_reason") or message


def write_review_outputs(package, output_dir, trading_date):
    # type: (Dict[str, Any], Any, str) -> Path
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "{}.json".format(trading_date)
    md_path = target_dir / "{}.md".format(trading_date)
    json_path.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    md_path.write_text(render_markdown(package), encoding="utf-8")
    return md_path


def apply_ai_review_status(package, ai_requested):
    # type: (Dict[str, Any], bool) -> None
    ai_review = package.get("ai_review") if isinstance(package.get("ai_review"), dict) else {}
    status = str(ai_review.get("status") or "")
    gate = build_official_postmarket_review_gate(package, ai_requested)
    package["official_review_gate"] = gate
    if gate.get("passed"):
        package["review_status"] = "ai_reviewed_postmarket_review"
        package["review_status_label"] = "AI 已复核，正式学习样本"
        package["official_review"] = True
        package["ai_required_for_official_review"] = True
        package["official_review_policy"] = gate.get("message") or "AI 复核和正式学习门槛均已通过。"
        return
    package["review_status"] = "local_review_draft_pending_ai"
    package["review_status_label"] = "AI 已复核但未入库" if ai_requested and status == "ok" else "本地复盘草稿，等待 AI 复核"
    package["official_review"] = False
    package["ai_required_for_official_review"] = True
    if gate.get("failures"):
        package["official_review_policy"] = gate.get("message") or "正式学习门槛未通过。"
    elif not ai_requested:
        package["official_review_policy"] = "本次未请求 AI 复核，因此不能作为正式学习样本写入下一轮权重判断。"
    else:
        package["official_review_policy"] = "已请求 AI 复核但未成功，因此该复盘仍是草稿；请补齐 AI 复核或人工降级处理。"


def build_official_postmarket_review_gate(package, ai_requested):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    ai_review = package.get("ai_review") if isinstance(package.get("ai_review"), dict) else {}
    timing = package.get("postmarket_review_timing") if isinstance(package.get("postmarket_review_timing"), dict) else {}
    quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    scenario_targets = package.get("scenario_review_targets") if isinstance(package.get("scenario_review_targets"), list) else []
    failures = []
    if not ai_requested:
        failures.append("ai_not_requested")
    if str(ai_review.get("status") or "") != "ok":
        failures.append("ai_not_ok")
    if quality_gate and not bool(quality_gate.get("passed")):
        failures.append("ai_quality_gate_failed")
    if not bool(timing.get("memory_write_allowed", True)):
        failures.append("postmarket_learning_window_not_due")
    if not bool(package.get("premarket_plan_available")):
        failures.append("missing_target_date_premarket_plan")
    if not scenario_targets:
        failures.append("missing_scenario_review_targets")
    if ai_review_rejects_formal_learning(ai_review):
        failures.append("ai_rejected_formal_learning")
    return {
        "version": "2026-07-10-postmarket-official-review-gate-v1",
        "passed": not failures,
        "failures": failures,
        "checks": {
            "ai_requested": bool(ai_requested),
            "ai_status_ok": str(ai_review.get("status") or "") == "ok",
            "ai_quality_gate_passed": bool(quality_gate.get("passed", True)),
            "memory_write_allowed": bool(timing.get("memory_write_allowed", True)),
            "premarket_plan_available": bool(package.get("premarket_plan_available")),
            "scenario_review_target_count": len(scenario_targets),
            "ai_rejects_formal_learning": ai_review_rejects_formal_learning(ai_review),
        },
        "message": official_review_gate_message(failures),
    }


def ai_review_rejects_formal_learning(ai_review):
    # type: (Dict[str, Any]) -> bool
    text_parts = [
        str(ai_review.get("summary") or ""),
        str(ai_review.get("content") or ""),
    ]
    text = "\n".join(text_parts)
    reject_phrases = (
        "不宜形成正式学习样本",
        "不能形成正式学习样本",
        "不能作为正式学习样本",
        "不宜作为正式学习样本",
        "不应写入正式学习",
        "不宜写入正式学习",
        "不能写入正式学习",
        "不应进入正式学习",
        "不能进入正式学习",
        "不宜进入正式学习",
        "低置信度人工审稿",
        "只能形成“低置信度人工审稿结论”",
    )
    return any(phrase in text for phrase in reject_phrases)


def official_review_gate_message(failures):
    # type: (List[str]) -> str
    if not failures:
        return "AI 复核通过，且目标日盘前计划、情景目标、学习窗口和质量门槛均满足，可作为正式学习样本。"
    labels = {
        "ai_not_requested": "未请求 AI 复核",
        "ai_not_ok": "AI 复核未成功",
        "ai_quality_gate_failed": "AI 质量门槛未通过",
        "postmarket_learning_window_not_due": "尚未到盘后学习写记忆窗口",
        "missing_target_date_premarket_plan": "缺少目标日盘前冻结计划",
        "missing_scenario_review_targets": "缺少目标日情景复盘目标",
        "ai_rejected_formal_learning": "AI 正文明确不宜作为正式学习样本",
    }
    return "正式学习门槛未通过：{}。本报告只能保留为草稿/人工审稿材料，不写入正式学习记忆。".format(
        "；".join(labels.get(item, item) for item in failures)
    )


def summarize_events(events):
    # type: (Any) -> Dict[str, Any]
    by_type = {}
    by_code = {}
    for event in events or []:
        event_type = str(event.get("event_type") or "")
        code = str(event.get("code") or "")
        by_type[event_type] = by_type.get(event_type, 0) + 1
        by_code[code] = by_code.get(code, 0) + 1
    return {
        "count": len(events or []),
        "by_type": by_type,
        "top_codes": sorted(by_code.items(), key=lambda item: item[1], reverse=True)[:10],
    }


def build_memory_review(package):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    ai_review = package.get("ai_review") or {}
    summary = ai_review.get("summary") or "盘后复盘已生成，等待人工补充操作成败、原因和经验。"
    return {
        "created_at": package["generated_at"],
        "review_date": package["trading_date"],
        "trading_date": package["trading_date"],
        "outcome": summary[:2000],
        "execution_quality": "待人工补充；脚本已汇总盘前计划、提醒事件、持仓和活动快照。",
        "lessons": "后续应把成功/失败样本回写到选股依据权重和盘前交叉验证清单。",
        "raw_data": package,
    }


def compact_review_for_ai(package):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    activity_evidence_report = compact_activity_evidence_context_for_review(package.get("activity_evidence_report"))
    strip_activity_support_copy_message(activity_evidence_report)
    return {
        "review_type": package.get("review_type"),
        "trading_date": package.get("trading_date"),
        "generated_at": package.get("generated_at"),
        "time_zone_label": package.get("time_zone_label"),
        "premarket_plan_available": package.get("premarket_plan_available"),
        "premarket_plan_path": package.get("premarket_plan_path"),
        "premarket_plan_compact": compact_premarket_plan_for_ai(package.get("premarket_plan_compact") or {}),
        "decision_lineage": compact_decision_lineage_summary_for_ai(package.get("decision_lineage")),
        "premarket_ai_context_expansion": compact_ai_context_expansion_for_ai(package.get("premarket_ai_context_expansion")),
        "holding_plan_governance": compact_holding_governance_for_ai(package.get("holding_plan_governance")),
        "decision_review_contract": compact_contract_marker_for_ai(package.get("decision_review_contract")),
        "objective_evidence_contract": compact_contract_marker_for_ai(package.get("objective_evidence_contract")),
        "postmarket_review_timing": package.get("postmarket_review_timing") or {},
        "holdings_snapshot_available": package.get("holdings_snapshot_available"),
        "holdings_snapshot": compact_holdings_for_ai(package.get("holdings_snapshot") or {}),
        "activity_snapshot_available": package.get("activity_snapshot_available"),
        "activity_snapshot_source": package.get("activity_snapshot_source") or {},
        "activity_snapshot": compact_activity_snapshot_marker_for_ai(package.get("activity_snapshot") or {}),
        "activity_snapshot_evidence": package.get("activity_snapshot_evidence") or {},
        "activity_evidence_report": compact_activity_evidence_report_marker_for_ai(activity_evidence_report),
        "cross_evidence_blocker_report": compact_blocker_marker_for_ai(package.get("cross_evidence_blocker_report")),
        "cross_evidence_review_queue": compact_review_queue_marker_for_ai(package.get("cross_evidence_review_queue")),
        "activity_history_window": compact_activity_history_window(package.get("activity_history_window")),
        "historical_activity_contract_report": compact_historical_activity_contract_report_for_ai(
            package.get("historical_activity_contract_report")
        ),
        "activity_gap_policy": compact_activity_gap_policy(package.get("activity_gap_policy")),
        "intraday_trigger_evidence": compact_intraday_trigger_evidence_for_ai(package.get("intraday_trigger_evidence")),
        "activity_scenario_contract": compact_contract_marker_for_ai(package.get("activity_scenario_contract")),
        "activity_scenario_targets": compact_activity_scenario_targets_for_ai(package.get("activity_scenario_targets") or []),
        "activity_scenario_evidence": compact_activity_scenario_evidence_for_ai(package.get("activity_scenario_evidence")),
        "inferred_activity": compact_inferred_activity_for_ai(package.get("inferred_activity")),
        "learning_rank_contract": compact_contract_marker_for_ai(package.get("learning_rank_contract")),
        "learning_rank_signal_targets": compact_learning_rank_signal_targets_for_ai(
            package.get("learning_rank_signal_targets") or []
        ),
        "learning_rank_signals": package.get("learning_rank_signals") if isinstance(package.get("learning_rank_signals"), list) else [],
        "evidence_learning_attribution": compact_evidence_learning_attribution_for_ai(
            package.get("evidence_learning_attribution")
        ),
        "evidence_learning_attributions": package.get("evidence_learning_attributions")
        if isinstance(package.get("evidence_learning_attributions"), list)
        else [],
        "inference_learning_bridge": compact_inference_learning_bridge_for_ai(
            package.get("inference_learning_bridge")
        ),
        "event_summary": package.get("event_summary") or {},
        "events": compact_events_for_ai(package.get("events") or []),
        "scenario_review_targets": compact_scenario_review_targets_for_ai(
            package.get("scenario_review_targets") or []
        ),
        "review_questions": package.get("review_questions") or [],
        "official_review_policy": package.get("official_review_policy") or "",
        "disclaimer": package.get("disclaimer") or "",
    }


def compact_premarket_plan_for_ai(plan):
    # type: (Any) -> Dict[str, Any]
    data = plan if isinstance(plan, dict) else {}
    return {
        "trading_date": data.get("trading_date") or "",
        "generated_at": data.get("generated_at") or "",
        "governance": compact_governance_for_ai(data.get("governance")),
        "items": [compact_plan_item_for_ai(item) for item in (data.get("items") if isinstance(data.get("items"), list) else [])[:8]],
    }


def compact_contract_marker_for_ai(contract):
    # type: (Any) -> Dict[str, Any]
    data = contract if isinstance(contract, dict) else {}
    if not data:
        return {}
    result = {
        "version": data.get("version") or data.get("contract_version") or "",
        "required": bool(data.get("required", data.get("available", True))),
        "available": bool(data.get("available", True)),
    }
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    if summary:
        result["summary"] = summary
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    if safety:
        result["safety_boundary"] = {
            "broker_action_allowed": bool(safety.get("broker_action_allowed")),
            "order_or_cancel_allowed": bool(safety.get("order_or_cancel_allowed")),
            "manual_review_only": bool(safety.get("manual_review_only", True)),
        }
    for key in ("policy", "policy_summary", "review_standard"):
        if data.get(key):
            result[key] = short_text(data.get(key), 100)
            break
    return result


def compact_holding_governance_for_ai(governance):
    # type: (Any) -> Dict[str, Any]
    data = governance if isinstance(governance, dict) else {}
    if not data:
        return {}
    return {
        "recommended_count": data.get("recommended_count"),
        "review_count": data.get("review_count"),
        "candidate_count": data.get("candidate_count"),
        "automatic_subtraction_count": data.get("automatic_subtraction_count"),
        "target_max_holdings": data.get("target_max_holdings"),
        "target_ideal_holdings": data.get("target_ideal_holdings"),
        "observation_pool_is_recommendation": bool(data.get("observation_pool_is_recommendation")),
        "policy": short_text(data.get("policy") or data.get("summary"), 100),
    }


def compact_activity_evidence_report_marker_for_ai(report):
    # type: (Any) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    failure = data.get("failure_diagnostic") if isinstance(data.get("failure_diagnostic"), dict) else {}
    support = failure.get("broker_support_request") if isinstance(failure.get("broker_support_request"), dict) else {}
    return {
        "available": bool(data.get("available", True)),
        "coverage_report": bool(data.get("coverage_report", True)),
        "raw_activity_snapshot": bool(data.get("raw_activity_snapshot")),
        "counts": data.get("counts") if isinstance(data.get("counts"), dict) else {},
        "failure_diagnostic": {
            "status": failure.get("status") or failure.get("activity_status") or "",
            "component_hint": failure.get("component_hint") or "",
            "broker_support_request": {
                "copy_message_zh_present": bool(support.get("copy_message_zh_present")),
                "copy_message_zh_length": support.get("copy_message_zh_length") or 0,
            },
        },
        "policy": short_text(data.get("policy"), 120),
    }


def compact_activity_snapshot_marker_for_ai(snapshot):
    # type: (Any) -> Dict[str, Any]
    data = snapshot if isinstance(snapshot, dict) else {}
    return {
        "available": bool(data),
        "trading_date": data.get("trading_date") or data.get("date") or "",
        "order_count": len(data.get("orders")) if isinstance(data.get("orders"), list) else 0,
        "trade_count": len(data.get("trades")) if isinstance(data.get("trades"), list) else 0,
        "raw_activity_not_included": True,
    }


def compact_review_queue_marker_for_ai(queue):
    # type: (Any) -> Dict[str, Any]
    data = queue if isinstance(queue, dict) else {}
    if not data:
        return {}
    return {
        "available": bool(data.get("available")),
        "version": data.get("version") or "",
        "summary": data.get("summary") if isinstance(data.get("summary"), dict) else {},
        "policy": short_text(data.get("policy"), 100),
    }


def compact_blocker_marker_for_ai(report):
    # type: (Any) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    return {
        "available": bool(data.get("available", True)),
        "version": data.get("version") or "",
        "summary": {
            "row_count": summary.get("row_count") or 0,
            "rows_with_unresolved": summary.get("rows_with_unresolved") or 0,
            "core_rows_with_unresolved": summary.get("core_rows_with_unresolved") or 0,
        },
        "policy": "Cross-evidence blockers are review context only.",
    }


def compact_governance_for_ai(governance):
    # type: (Any) -> Dict[str, Any]
    data = governance if isinstance(governance, dict) else {}
    keys = [
        "recommended_count",
        "review_count",
        "candidate_count",
        "automatic_subtraction_count",
        "target_max_holdings",
        "target_ideal_holdings",
        "cash_available",
        "cash_deployable",
    ]
    result = {key: data.get(key) for key in keys if key in data}
    for key in ("policy", "summary", "boundary_note"):
        if data.get(key):
            result[key] = short_text(data.get(key), 120)
    return result


def compact_decision_lineage_summary_for_ai(lineage):
    # type: (Any) -> Dict[str, Any]
    data = lineage if isinstance(lineage, dict) else {}
    if not data:
        return {}
    boundary = data.get("selection_boundary") if isinstance(data.get("selection_boundary"), dict) else {}
    gap = data.get("evidence_gap_summary") if isinstance(data.get("evidence_gap_summary"), dict) else {}
    official = data.get("official_status") if isinstance(data.get("official_status"), dict) else {}
    rows = []
    for row in (data.get("row_lineage") if isinstance(data.get("row_lineage"), list) else [])[:8]:
        if not isinstance(row, dict):
            continue
        rows.append({
            "code": row.get("code") or "",
            "name": row.get("name") or "",
            "role": row.get("selection_role") or "",
            "reason": short_text(row.get("formation_reason"), 45),
            "focus": short_text(row.get("postmarket_focus"), 45),
        })
    return {
        "version": data.get("version") or "",
        "available": bool(data.get("available")),
        "trading_date": data.get("trading_date") or "",
        "official_status": {
            "decision_status": official.get("decision_status") or "",
            "ai_status": official.get("ai_status") or "",
            "quality_gate_status": official.get("quality_gate_status") or "",
        },
        "selection_boundary": {
            "recommended_holding_count": boundary.get("recommended_holding_count"),
            "recommended_holding_limit": boundary.get("recommended_holding_limit"),
            "review_row_count": boundary.get("review_row_count"),
            "automatic_subtraction_count": boundary.get("automatic_subtraction_count"),
        },
        "evidence_gap_summary": {
            "conflict_count": gap.get("conflict_count") or 0,
            "missing_count": gap.get("missing_count") or 0,
            "adaptive_review_total": gap.get("adaptive_review_total") or 0,
            "activity_evidence_status": gap.get("activity_evidence_status") or "",
        },
        "row_lineage": rows,
        "safety_boundary": {
            "no_broker_action": True,
            "no_order_or_cancel": True,
            "compact_ai_package_only": True,
        },
    }


def compact_plan_item_for_ai(item):
    # type: (Any) -> Dict[str, Any]
    row = item if isinstance(item, dict) else {}
    evidence_status = row.get("evidence_priority_status") if isinstance(row.get("evidence_priority_status"), dict) else {}
    chain = row.get("decision_basis_chain") if isinstance(row.get("decision_basis_chain"), dict) else {}
    return {
        "code": row.get("code") or "",
        "name": row.get("name") or "",
        "plan_rank": row.get("plan_rank"),
        "plan_core": bool(row.get("plan_core")),
        "source": row.get("plan_source_label") or "",
        "reason": short_text(row.get("plan_reason"), 45),
        "latest_price": row.get("latest_price"),
        "position": row.get("position"),
        "available_position": row.get("available_position"),
        "buy": {"price": row.get("buy_price"), "shares": row.get("buy_shares")},
        "profit_take": {"price": row.get("profit_take_price"), "shares": row.get("profit_take_shares")},
        "risk": {"price": row.get("risk_price"), "shares": row.get("risk_shares")},
        "preselection": {
            "score": row.get("preselection_evidence_score"),
            "confidence": row.get("preselection_evidence_confidence") or "",
            "supported": row.get("preselection_supported_count") or 0,
            "conflict": row.get("preselection_conflict_count") or 0,
            "needs_review": row.get("preselection_needs_review_count") or 0,
            "missing": row.get("preselection_missing_count") or 0,
        },
        "decision_summary": short_text(chain.get("summary") or row.get("decision_evidence_summary"), 55),
        "evidence_priority": compact_priority_status_for_ai(evidence_status),
        "scenario_count": row.get("scenario_count") or 0,
    }


def compact_priority_status_for_ai(status):
    # type: (Any) -> Dict[str, Any]
    data = status if isinstance(status, dict) else {}
    return {
        "text": short_text(data.get("text"), 55),
        "row_count": data.get("row_count") or 0,
        "ready_row_count": data.get("ready_row_count") or 0,
        "cross_status_counts": data.get("cross_status_counts")
        if isinstance(data.get("cross_status_counts"), dict)
        else {},
    }


def compact_scenario_review_targets_for_ai(targets, limit=80):
    # type: (Any, int) -> List[Dict[str, Any]]
    result = []
    rows = targets if isinstance(targets, list) else []
    for item in rows[: int(limit or 80)]:
        row = item if isinstance(item, dict) else {}
        result.append(compact_scenario_target_for_ai(row))
    return result


def compact_scenario_target_for_ai(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "code": row.get("code") or "",
        "name": row.get("name") or "",
        "plan_rank": row.get("plan_rank"),
        "plan_core": bool(row.get("plan_core")),
        "scenario_key": row.get("scenario_key") or "",
        "scenario_label": row.get("scenario_label") or "",
        "action_type": row.get("action_type") or "",
        "point_basis_ref": compact_point_ref_for_ai(row.get("point_basis_ref")),
        "outcome_branch_version": row.get("outcome_branch_version") or "",
        "outcome_branches": compact_outcome_branches_for_ai(row.get("outcome_branches")),
    }


def compact_point_ref_for_ai(point_ref):
    # type: (Any) -> Dict[str, Any]
    data = point_ref if isinstance(point_ref, dict) else {}
    return {
        "postmarket_review_focus_items": [
            short_text(item, 42)
            for item in (data.get("postmarket_review_focus_items") if isinstance(data.get("postmarket_review_focus_items"), list) else [])[:3]
        ],
    }


def compact_outcome_branches_for_ai(outcome):
    # type: (Any) -> Dict[str, Any]
    data = outcome if isinstance(outcome, dict) else {}
    branches = []
    for branch in (data.get("branches") if isinstance(data.get("branches"), list) else [])[:4]:
        if not isinstance(branch, dict):
            continue
        branches.append({
            "key": branch.get("key") or "",
            "criteria": "required",
            "activity_evidence_policy": "required",
            "learning_effect": "required",
            "manual_only": bool(branch.get("manual_only")),
            "broker_action_allowed": bool(branch.get("broker_action_allowed")),
        })
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "branches": branches,
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "missing_activity_is_not_no_activity": True,
        },
    }


def compact_activity_scenario_targets_for_ai(targets, limit=8):
    # type: (Any, int) -> List[Dict[str, Any]]
    result = []
    rows = targets if isinstance(targets, list) else []
    for item in rows[: int(limit or 40)]:
        row = item if isinstance(item, dict) else {}
        result.append({
            "code": row.get("code") or "",
            "name": row.get("name") or "",
            "scenario_key": row.get("scenario_key") or "",
            "action_type": row.get("action_type") or "",
            "expected_activity_direction": row.get("expected_activity_direction") or "",
            "target_price": row.get("target_price"),
            "target_shares": row.get("target_shares"),
            "requires_activity_evidence": bool(row.get("requires_activity_evidence")),
        })
    return result


def compact_learning_rank_signal_targets_for_ai(targets, limit=8):
    # type: (Any, int) -> List[Dict[str, Any]]
    result = []
    rows = targets if isinstance(targets, list) else []
    for item in rows[: int(limit or 40)]:
        row = item if isinstance(item, dict) else {}
        result.append({
            "code": row.get("code") or "",
            "name": row.get("name") or "",
            "scenario_key": row.get("scenario_key") or "",
            "action_type": row.get("action_type") or "",
            "plan_core": bool(row.get("plan_core")),
            "plan_rank": row.get("plan_rank"),
            "learning_rule": short_text(row.get("learning_rule"), 80),
        })
    return result


def compact_events_for_ai(events, limit=0):
    # type: (Any, int) -> List[Dict[str, Any]]
    result = []
    rows = events if isinstance(events, list) else []
    for item in rows[: max(0, int(limit))]:
        row = item if isinstance(item, dict) else {}
        result.append({
            "timestamp": row.get("timestamp") or "",
            "code": row.get("code") or "",
            "name": row.get("name") or "",
            "event_type": row.get("event_type") or "",
            "price": row.get("price"),
            "message": short_text(row.get("message"), 80),
        })
    return result


def strip_activity_support_copy_message(activity_evidence_report):
    # type: (Any) -> None
    if not isinstance(activity_evidence_report, dict):
        return
    failure = activity_evidence_report.get("failure_diagnostic")
    if not isinstance(failure, dict):
        return
    support = failure.get("broker_support_request")
    if not isinstance(support, dict):
        return
    copy_message = str(support.get("copy_message_zh") or "").strip()
    support["copy_message_zh_present"] = bool(copy_message)
    support["copy_message_zh_length"] = len(copy_message)
    support.pop("copy_message_zh", None)


def render_markdown(package):
    # type: (Dict[str, Any]) -> str
    event_summary = package.get("event_summary") or {}
    ai_review = package.get("ai_review") or {}
    governance = package.get("holding_plan_governance") if isinstance(package.get("holding_plan_governance"), dict) else {}
    activity_source = package.get("activity_snapshot_source") if isinstance(package.get("activity_snapshot_source"), dict) else {}
    activity_report = package.get("activity_evidence_report") if isinstance(package.get("activity_evidence_report"), dict) else {}
    activity_counts = activity_report.get("counts") if isinstance(activity_report.get("counts"), dict) else {}
    activity_refresh = activity_report.get("last_refresh") if isinstance(activity_report.get("last_refresh"), dict) else {}
    activity_failure = activity_report.get("failure_diagnostic") if isinstance(activity_report.get("failure_diagnostic"), dict) else {}
    activity_readiness = activity_failure.get("activity_readiness_gate") if isinstance(activity_failure.get("activity_readiness_gate"), dict) else {}
    activity_connection = activity_failure.get("activity_connection_probe") if isinstance(activity_failure.get("activity_connection_probe"), dict) else {}
    activity_support = activity_failure.get("broker_support_request") if isinstance(activity_failure.get("broker_support_request"), dict) else {}
    activity_history = package.get("activity_history_window") if isinstance(package.get("activity_history_window"), dict) else {}
    historical_contract = package.get("historical_activity_contract_report") if isinstance(package.get("historical_activity_contract_report"), dict) else {}
    historical_contract_summary = historical_contract.get("summary") if isinstance(historical_contract.get("summary"), dict) else {}
    activity_gap_policy = package.get("activity_gap_policy") if isinstance(package.get("activity_gap_policy"), dict) else {}
    intraday_trigger_evidence = package.get("intraday_trigger_evidence") if isinstance(package.get("intraday_trigger_evidence"), dict) else {}
    intraday_trigger_summary = intraday_trigger_evidence.get("summary") if isinstance(intraday_trigger_evidence.get("summary"), dict) else {}
    activity_scenario_contract = package.get("activity_scenario_contract") if isinstance(package.get("activity_scenario_contract"), dict) else {}
    activity_scenario_scope = activity_scenario_contract.get("target_scope") if isinstance(activity_scenario_contract.get("target_scope"), dict) else {}
    activity_scenario_policy = activity_scenario_contract.get("evidence_claim_policy") if isinstance(activity_scenario_contract.get("evidence_claim_policy"), dict) else {}
    activity_scenario_targets = package.get("activity_scenario_targets") if isinstance(package.get("activity_scenario_targets"), list) else []
    activity_scenario_evidence = package.get("activity_scenario_evidence") if isinstance(package.get("activity_scenario_evidence"), dict) else {}
    activity_scenario_evidence_summary = activity_scenario_evidence.get("summary") if isinstance(activity_scenario_evidence.get("summary"), dict) else {}
    inferred_activity = package.get("inferred_activity") if isinstance(package.get("inferred_activity"), dict) else {}
    inferred_activity_summary = inferred_activity.get("summary") if isinstance(inferred_activity.get("summary"), dict) else {}
    learning_rank_contract = package.get("learning_rank_contract") if isinstance(package.get("learning_rank_contract"), dict) else {}
    learning_rank_scope = learning_rank_contract.get("target_scope") if isinstance(learning_rank_contract.get("target_scope"), dict) else {}
    learning_rank_targets = package.get("learning_rank_signal_targets") if isinstance(package.get("learning_rank_signal_targets"), list) else []
    evidence_learning_attribution = package.get("evidence_learning_attribution") if isinstance(package.get("evidence_learning_attribution"), dict) else {}
    evidence_learning_summary = evidence_learning_attribution.get("summary") if isinstance(evidence_learning_attribution.get("summary"), dict) else {}
    evidence_learning_targets = evidence_learning_attribution.get("targets") if isinstance(evidence_learning_attribution.get("targets"), list) else []
    inference_learning_bridge = package.get("inference_learning_bridge") if isinstance(package.get("inference_learning_bridge"), dict) else {}
    inference_bridge_summary = inference_learning_bridge.get("summary") if isinstance(inference_learning_bridge.get("summary"), dict) else {}
    premarket_ai_context_expansion = package.get("premarket_ai_context_expansion") if isinstance(package.get("premarket_ai_context_expansion"), dict) else {}
    premarket_ai_context_summary = premarket_ai_context_expansion.get("summary") if isinstance(premarket_ai_context_expansion.get("summary"), dict) else {}
    ai_context_expansion = package.get("ai_context_expansion") if isinstance(package.get("ai_context_expansion"), dict) else {}
    ai_context_summary = ai_context_expansion.get("summary") if isinstance(ai_context_expansion.get("summary"), dict) else {}
    blocker_report = package.get("cross_evidence_blocker_report") if isinstance(package.get("cross_evidence_blocker_report"), dict) else {}
    blocker_summary = blocker_report.get("summary") if isinstance(blocker_report.get("summary"), dict) else {}
    review_queue = package.get("cross_evidence_review_queue") if isinstance(package.get("cross_evidence_review_queue"), dict) else {}
    review_queue_summary = review_queue.get("summary") if isinstance(review_queue.get("summary"), dict) else {}
    lines = [
        "# AShare Copilot 盘后复盘 {}".format(package.get("trading_date")),
        "",
        "- 生成时间（{}）：{}".format(package.get("time_zone_label") or CHINA_TIME_LABEL, package.get("generated_at")),
        "- 盘前计划：{}".format("已读取" if package.get("premarket_plan_available") else "缺失"),
        "- 盘前持仓席位：推荐 {} / 目标 {}，总复核 {} / 上限 {}，自动减法 {}".format(
            governance.get("recommended_holding_count") or "--",
            governance.get("recommended_holding_target") or "--",
            governance.get("review_row_count") or "--",
            governance.get("review_row_limit") or "--",
            governance.get("automatic_subtraction_count") or 0,
        ),
        "- 入选前证据预审：修正 {}，上调 {}，下调 {}，冲突 {}，缺口 {}，自适应复核 {}".format(
            governance.get("evidence_rank_adjustment_count") or 0,
            governance.get("evidence_rank_positive_count") or 0,
            governance.get("evidence_rank_negative_count") or 0,
            governance.get("evidence_rank_conflict_count") or 0,
            governance.get("evidence_rank_missing_count") or 0,
            governance.get("adaptive_review_total") or 0,
        ),
        "- 持仓快照：{}".format("已读取" if package.get("holdings_snapshot_available") else "缺失"),
        "- 委托/成交活动：{}".format("已读取" if package.get("activity_snapshot_available") else "缺失"),
        "- 委托/成交证据状态：{}；{}".format(
            (package.get("activity_snapshot_evidence") or {}).get("label") or "缺失",
            (package.get("activity_snapshot_evidence") or {}).get("message") or "--",
        ),
        "- 委托/成交证据来源：{}".format(format_activity_source(activity_source)),
        "- 委托/成交覆盖报告：缺口 {} / {}，推荐缺口 {}，当前日支持 {}，同日归档支持 {}，上次刷新 {}".format(
            activity_counts.get("missing_count") if activity_counts else "--",
            activity_counts.get("row_count") if activity_counts else "--",
            activity_counts.get("recommended_missing_count") if activity_counts else "--",
            activity_counts.get("current_day_supported_count") if activity_counts else "--",
            activity_counts.get("date_matched_archive_supported_count") if activity_counts else "--",
            activity_refresh.get("status") or "--",
        ),
        "- Cross-evidence blockers: {}; unresolved rows {}; missing pairs {}; needs AI review {}; activity rows {}; learning rows {}".format(
            "available" if blocker_report.get("available") else "missing",
            blocker_summary.get("rows_with_unresolved") or 0,
            blocker_summary.get("missing_pair_count") or 0,
            blocker_summary.get("needs_ai_review_pair_count") or 0,
            blocker_summary.get("activity_blocker_rows") or 0,
            blocker_summary.get("learning_blocker_rows") or 0,
        ),
        "- Cross-evidence review queue: {}; items {}; unresolved rows {}; before-open {}; QMT/postmarket {}; queue_is_not_evidence {}".format(
            "available" if review_queue.get("available") else "missing",
            review_queue_summary.get("queue_item_count") or 0,
            review_queue_summary.get("rows_with_unresolved") or 0,
            review_queue_summary.get("before_open_queue_count") or 0,
            review_queue_summary.get("postmarket_or_qmt_queue_count") or 0,
            (review_queue.get("safety_boundary") or {}).get("queue_is_not_evidence") if isinstance(review_queue.get("safety_boundary"), dict) else "--",
        ),
        "- Activity readiness gate: status {}; ready_to_probe {}; component_hint {}".format(
            activity_readiness.get("status") or "--",
            activity_readiness.get("ready_to_probe"),
            activity_readiness.get("account_activity_component_hint") or "--",
        ),
        "- Activity connect-only preflight: status {}; connection_ok {}; attempts {}; not_activity_evidence {}".format(
            activity_connection.get("status") or "--",
            activity_connection.get("connection_ok"),
            activity_connection.get("attempt_count") or 0,
            (activity_connection.get("safety_boundary") or {}).get("connection_probe_is_not_activity_evidence") if isinstance(activity_connection.get("safety_boundary"), dict) else "--",
        ),
        "- Historical activity window: {}/{} distinct days; ready {}; contract_matches_local {}".format(
            activity_history.get("local_distinct_archive_days") if "local_distinct_archive_days" in activity_history else "--",
            activity_history.get("required_distinct_archive_days") if "required_distinct_archive_days" in activity_history else "--",
            activity_history.get("local_archive_policy_ready") if "local_archive_policy_ready" in activity_history else "--",
            activity_history.get("contract_matches_local_window") if "contract_matches_local_window" in activity_history else "--",
        ),
        "- Activity archive index: available {}; days {}; codes {}; orders {}; trades {}; path {}".format(
            activity_history.get("activity_archive_index_available") if "activity_archive_index_available" in activity_history else "--",
            activity_history.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in activity_history else "--",
            activity_history.get("activity_archive_index_code_count") if "activity_archive_index_code_count" in activity_history else "--",
            activity_history.get("activity_archive_index_order_count") if "activity_archive_index_order_count" in activity_history else "--",
            activity_history.get("activity_archive_index_trade_count") if "activity_archive_index_trade_count" in activity_history else "--",
            activity_history.get("activity_archive_index_path") or "--",
        ),
        "- Historical activity contract: ok {}; evidence_ready {}; days {}/{}; broker_verified_backfill {}; forbidden_substitutes {}".format(
            historical_contract.get("contract_ok") if "contract_ok" in historical_contract else "--",
            historical_contract_summary.get("evidence_ready") if "evidence_ready" in historical_contract_summary else "--",
            historical_contract_summary.get("distinct_archive_days") or 0,
            historical_contract_summary.get("required_distinct_archive_days") or 0,
            historical_contract_summary.get("verified_historical_backfill") if "verified_historical_backfill" in historical_contract_summary else "--",
            len(historical_contract.get("forbidden_substitute_keys") or []),
        ),
        "- Activity gap policy: version {}; gap_blocks_ai_review {}; gap_must_be_visible_to_ai {}; missing_activity_is_not_no_activity {}".format(
            activity_gap_policy.get("version") or "--",
            activity_gap_policy.get("activity_gap_blocks_ai_review") if "activity_gap_blocks_ai_review" in activity_gap_policy else "--",
            activity_gap_policy.get("activity_gap_must_be_visible_to_ai") if "activity_gap_must_be_visible_to_ai" in activity_gap_policy else "--",
            activity_gap_policy.get("missing_activity_is_not_no_activity") if "missing_activity_is_not_no_activity" in activity_gap_policy else "--",
        ),
        "- Activity claim rule: same_day_or_date_matched_archive_required {}; current_day_activity_ready {}; status_file_diagnostic_only {}; connection_probe_diagnostic_only {}".format(
            activity_gap_policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") if "same_day_snapshot_or_date_matched_archive_required_for_activity_claim" in activity_gap_policy else "--",
            activity_gap_policy.get("current_day_activity_evidence_ready") if "current_day_activity_evidence_ready" in activity_gap_policy else "--",
            activity_gap_policy.get("status_file_is_diagnostic_only") if "status_file_is_diagnostic_only" in activity_gap_policy else "--",
            activity_gap_policy.get("connection_probe_is_diagnostic_only") if "connection_probe_is_diagnostic_only" in activity_gap_policy else "--",
        ),
        "- Intraday trigger evidence: version {}; targets {}; exact_bar_codes {}; triggered {}; near {}; not_triggered {}; missing_market_data {}; price_trigger_is_not_activity {}".format(
            intraday_trigger_evidence.get("version") or "--",
            intraday_trigger_summary.get("scenario_target_count") if "scenario_target_count" in intraday_trigger_summary else "--",
            intraday_trigger_summary.get("exact_market_data_code_count") if "exact_market_data_code_count" in intraday_trigger_summary else "--",
            intraday_trigger_summary.get("triggered_count") if "triggered_count" in intraday_trigger_summary else "--",
            intraday_trigger_summary.get("near_miss_count") if "near_miss_count" in intraday_trigger_summary else "--",
            intraday_trigger_summary.get("not_triggered_count") if "not_triggered_count" in intraday_trigger_summary else "--",
            intraday_trigger_summary.get("market_data_missing_target_count") if "market_data_missing_target_count" in intraday_trigger_summary else "--",
            (intraday_trigger_evidence.get("policy") or {}).get("price_trigger_is_not_trade_activity") if isinstance(intraday_trigger_evidence.get("policy"), dict) else "--",
        ),
        "- Historical activity gap policy: window_required {}; historical_gap_must_be_visible_to_ai {}; historical_gap_blocks_ai_review {}; empty_index_is_not_no_activity {}".format(
            activity_gap_policy.get("historical_activity_window_required") if "historical_activity_window_required" in activity_gap_policy else "--",
            activity_gap_policy.get("historical_activity_gap_must_be_visible_to_ai") if "historical_activity_gap_must_be_visible_to_ai" in activity_gap_policy else "--",
            activity_gap_policy.get("historical_activity_gap_blocks_ai_review") if "historical_activity_gap_blocks_ai_review" in activity_gap_policy else "--",
            activity_gap_policy.get("empty_archive_index_is_not_no_activity") if "empty_archive_index_is_not_no_activity" in activity_gap_policy else "--",
        ),
        "- Activity scenario contract: version {}; targets {}; codes {}; same_day_claim_required {}; missing_is_not_no_activity {}".format(
            activity_scenario_contract.get("version") or "--",
            activity_scenario_scope.get("scenario_target_count") if "scenario_target_count" in activity_scenario_scope else len(activity_scenario_targets),
            activity_scenario_scope.get("code_count") if "code_count" in activity_scenario_scope else "--",
            activity_scenario_policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") if "same_day_snapshot_or_date_matched_archive_required_for_activity_claim" in activity_scenario_policy else "--",
            activity_scenario_policy.get("missing_activity_is_not_no_activity") if "missing_activity_is_not_no_activity" in activity_scenario_policy else "--",
        ),
        "- Activity scenario evidence: version {}; targets {}; matched_direction {}; no_relevant {}; missing {}; historical_only {}".format(
            activity_scenario_evidence.get("version") or "--",
            activity_scenario_evidence_summary.get("scenario_target_count") if "scenario_target_count" in activity_scenario_evidence_summary else "--",
            activity_scenario_evidence_summary.get("matched_direction_activity_count") if "matched_direction_activity_count" in activity_scenario_evidence_summary else "--",
            activity_scenario_evidence_summary.get("covered_no_relevant_activity_count") if "covered_no_relevant_activity_count" in activity_scenario_evidence_summary else "--",
            activity_scenario_evidence_summary.get("missing_activity_target_count") if "missing_activity_target_count" in activity_scenario_evidence_summary else "--",
            activity_scenario_evidence_summary.get("historical_only_target_count") if "historical_only_target_count" in activity_scenario_evidence_summary else "--",
        ),
        "- Inferred activity base loop: version {}; rows {}; unknown {}; actual_trade_records {}; direct_activity_required {}; enhanced_direct_available {}".format(
            inferred_activity.get("version") or "--",
            inferred_activity_summary.get("row_count") if "row_count" in inferred_activity_summary else "--",
            inferred_activity_summary.get("unknown_count") if "unknown_count" in inferred_activity_summary else "--",
            inferred_activity_summary.get("actual_trade_record_count") if "actual_trade_record_count" in inferred_activity_summary else "--",
            inferred_activity_summary.get("direct_activity_required_for_base_loop") if "direct_activity_required_for_base_loop" in inferred_activity_summary else "--",
            inferred_activity_summary.get("enhanced_direct_activity_available") if "enhanced_direct_activity_available" in inferred_activity_summary else "--",
        ),
        "- Learning rank contract: version {}; targets {}; codes {}; signal_field {}; official_ai_only {}".format(
            learning_rank_contract.get("version") or "--",
            learning_rank_scope.get("scenario_target_count") if "scenario_target_count" in learning_rank_scope else len(learning_rank_targets),
            learning_rank_scope.get("code_count") if "code_count" in learning_rank_scope else "--",
            learning_rank_contract.get("signal_field") or "--",
            (learning_rank_contract.get("official_source_requirements") or {}).get("official_review_required")
            if isinstance(learning_rank_contract.get("official_source_requirements"), dict)
            else "--",
        ),
        "- Evidence learning attribution: version {}; targets {}; family_rows {}; pairwise_rows {}; missing_activity {}; field {}".format(
            evidence_learning_attribution.get("version") or "--",
            evidence_learning_summary.get("attribution_target_count") if "attribution_target_count" in evidence_learning_summary else len(evidence_learning_targets),
            evidence_learning_summary.get("family_status_target_count") if "family_status_target_count" in evidence_learning_summary else "--",
            evidence_learning_summary.get("pairwise_matrix_target_count") if "pairwise_matrix_target_count" in evidence_learning_summary else "--",
            evidence_learning_summary.get("missing_activity_target_count") if "missing_activity_target_count" in evidence_learning_summary else "--",
            evidence_learning_attribution.get("attribution_field") or "--",
        ),
        "- Inference learning bridge: version {}; rows {}; inference_covered {}; actual_trade_records {}; unknown {}; low_confidence {}; missing_activity {}".format(
            inference_learning_bridge.get("version") or "--",
            inference_bridge_summary.get("bridge_row_count") if "bridge_row_count" in inference_bridge_summary else "--",
            inference_bridge_summary.get("inference_covered_target_count") if "inference_covered_target_count" in inference_bridge_summary else "--",
            inference_bridge_summary.get("actual_trade_record_count") if "actual_trade_record_count" in inference_bridge_summary else "--",
            inference_bridge_summary.get("unknown_inference_target_count") if "unknown_inference_target_count" in inference_bridge_summary else "--",
            inference_bridge_summary.get("low_confidence_target_count") if "low_confidence_target_count" in inference_bridge_summary else "--",
            inference_bridge_summary.get("missing_activity_target_count") if "missing_activity_target_count" in inference_bridge_summary else "--",
        ),
        "- Premarket AI context expansion queue: ready {}; items {}; complete {}; categories {}".format(
            premarket_ai_context_expansion.get("ready") if "ready" in premarket_ai_context_expansion else "--",
            premarket_ai_context_summary.get("item_count") if "item_count" in premarket_ai_context_summary else 0,
            premarket_ai_context_summary.get("complete_item_count") if "complete_item_count" in premarket_ai_context_summary else 0,
            ", ".join([str(item) for item in (premarket_ai_context_summary.get("categories") or [])[:6]]) or "--",
        ),
        "- Postmarket AI context expansion queue: ready {}; items {}; complete {}; categories {}".format(
            ai_context_expansion.get("ready") if "ready" in ai_context_expansion else "--",
            ai_context_summary.get("item_count") if "item_count" in ai_context_summary else 0,
            ai_context_summary.get("complete_item_count") if "complete_item_count" in ai_context_summary else 0,
            ", ".join([str(item) for item in (ai_context_summary.get("categories") or [])[:6]]) or "--",
        ),
        "- Broker/QMT support request: requested_capability {}; not_requested {}; question_1 {}".format(
            activity_support.get("requested_capability") or "--",
            ", ".join([str(item) for item in (activity_support.get("not_requested") or [])[:6]]),
            (activity_support.get("questions") or ["--"])[0] if isinstance(activity_support.get("questions"), list) else "--",
        ),
        "- 提醒事件数：{}".format(event_summary.get("count") or 0),
        "- 复盘状态：{}（正式学习样本：{}）".format(
            package.get("review_status_label") or package.get("review_status") or "--",
            "是" if package.get("official_review") else "否",
        ),
        "- AI 审核：{}".format(ai_review.get("status") or "unknown"),
        "- AI 门槛：{}".format(package.get("official_review_policy") or "AI 复核成功后才标记为正式学习样本。"),
        "",
    ]
    lines.extend(render_decision_lineage_markdown(package.get("decision_lineage")))
    lines.extend(render_ai_context_expansion_markdown(premarket_ai_context_expansion, "Premarket AI Context Expansion Queue"))
    lines.extend(render_ai_context_expansion_markdown(ai_context_expansion, "Postmarket AI Context Expansion Queue"))
    lines.extend([
        "## AI/本地复盘摘要",
        "",
        ai_review.get("summary") or "AI 默认关闭；本文件已汇总复盘所需的本地压缩上下文。",
        "",
        "## 事件分布",
        "",
    ])
    by_type = event_summary.get("by_type") or {}
    if by_type:
        for key, value in sorted(by_type.items()):
            lines.append("- {}：{}".format(key, value))
    else:
        lines.append("- 暂无提醒事件")
    scenario_targets = package.get("scenario_review_targets") or []
    lines.extend(["", "## 盘前情景复盘目标", ""])
    if scenario_targets:
        for item in scenario_targets[:20]:
            priority_status = item.get("evidence_priority_status") if isinstance(item.get("evidence_priority_status"), dict) else {}
            priority_text = priority_status.get("text") or ""
            pairwise_text = pairwise_matrix_summary_text(item.get("pairwise_cross_evidence_matrix"))
            decision_chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
            lines.append("- {} {} / {}：{}；入选预审 {} / 修正 {:+.0f} / 自适应{} / {}；检查：{}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or "",
                item.get("trigger") or "",
                item.get("preselection_evidence_confidence") or "--",
                number_or_zero(item.get("preselection_rank_adjustment")),
                item.get("adaptive_review_count") or item.get("preselection_adaptive_review_count") or 0,
                item.get("preselection_evidence_summary") or "--",
                item.get("review_question") or "",
            ))
            if decision_chain.get("summary"):
                lines.append("  - Decision basis chain: {}".format(short_text(decision_chain.get("summary"), 420)))
            if priority_text:
                lines.append("  - 依据优先级状态：{}".format(priority_text))
            lines.append("  - 互证矩阵：{}".format(pairwise_text))
            if item.get("success_review") or item.get("failure_review"):
                lines.append("  - 成功/失败标准：{} / {}".format(
                    item.get("success_review") or "--",
                    item.get("failure_review") or "--",
                ))
            if item.get("prerequisites") or item.get("invalid_if"):
                lines.append("  - 前提/失效：{} / {}".format(
                    "；".join(item.get("prerequisites") or []) or "--",
                    "；".join(item.get("invalid_if") or []) or "--",
                ))
            point_ref = item.get("point_basis_ref") if isinstance(item.get("point_basis_ref"), dict) else {}
            focus_items = point_ref.get("postmarket_review_focus_items") if isinstance(point_ref.get("postmarket_review_focus_items"), list) else []
            if focus_items:
                lines.append("  - Postmarket point-basis focus: {}".format("; ".join(str(value) for value in focus_items[:3])))
            if item.get("postmarket_evidence_checks"):
                lines.append("  - 需核验：{}".format("；".join((item.get("postmarket_evidence_checks") or [])[:5])))
    else:
        lines.append("- 未读取到盘前情景计划")
    lines.extend(["", "## 复盘问题", ""])
    lines.extend(["", "## Activity Scenario Evidence Targets", ""])
    if activity_scenario_targets:
        for item in activity_scenario_targets[:24]:
            point_ref = item.get("point_basis_ref") if isinstance(item.get("point_basis_ref"), dict) else {}
            expected = item.get("expected_activity_evidence") if isinstance(item.get("expected_activity_evidence"), list) else []
            lines.append("- {} {} / {}: {}; point {} shares {}; expected {}; claim {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("action_type") or "--",
                point_ref.get("basis_level") if "basis_level" in point_ref else "--",
                point_ref.get("basis_shares") if "basis_shares" in point_ref else "--",
                ", ".join([str(value) for value in expected[:4]]) or "--",
                item.get("claim_rule") or "",
            ))
            if item.get("missing_policy"):
                lines.append("  - missing policy: {}".format(item.get("missing_policy")))
    else:
        lines.append("- No activity-scenario evidence targets.")
    trigger_rows = intraday_trigger_evidence.get("rows") if isinstance(intraday_trigger_evidence.get("rows"), list) else []
    lines.extend(["", "## Intraday Price Trigger Evidence", ""])
    if trigger_rows:
        for item in trigger_rows[:24]:
            bar = item.get("bar") if isinstance(item.get("bar"), dict) else {}
            lines.append("- {} {} / {}: {}; level {}; result {}; distance {}; bar {} O/H/L/C {}/{}/{}/{}; event_count {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("action_type") or "--",
                item.get("trigger_price") if item.get("trigger_price") is not None else "--",
                item.get("trigger_result") or "--",
                item.get("trigger_distance_pct") if item.get("trigger_distance_pct") is not None else "--",
                bar.get("trade_date") or "--",
                bar.get("open") if "open" in bar else "--",
                bar.get("high") if "high" in bar else "--",
                bar.get("low") if "low" in bar else "--",
                bar.get("close") if "close" in bar else "--",
                item.get("event_count") if "event_count" in item else "--",
            ))
            if item.get("trigger_review_policy"):
                lines.append("  - policy: {}".format(item.get("trigger_review_policy")))
    else:
        lines.append("- No intraday trigger evidence rows.")
    evidence_rows = activity_scenario_evidence.get("rows") if isinstance(activity_scenario_evidence.get("rows"), list) else []
    lines.extend(["", "## Activity Scenario Evidence Results", ""])
    if evidence_rows:
        for item in evidence_rows[:24]:
            lines.append("- {} {} / {}: {}; evidence {}; result {}; expected {}; orders {} trades {}; direction orders {} trades {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("action_type") or "--",
                item.get("activity_evidence_level") or "--",
                item.get("activity_result") or "--",
                item.get("expected_direction") or "--",
                item.get("order_count") if "order_count" in item else "--",
                item.get("trade_count") if "trade_count" in item else "--",
                item.get("direction_order_count") if "direction_order_count" in item else "--",
                item.get("direction_trade_count") if "direction_trade_count" in item else "--",
            ))
            if item.get("activity_result_policy"):
                lines.append("  - policy: {}".format(item.get("activity_result_policy")))
    else:
        lines.append("- No activity-scenario evidence result rows.")
    inferred_rows = inferred_activity.get("rows") if isinstance(inferred_activity.get("rows"), list) else []
    lines.extend(["", "## Inferred Activity Base Loop (Not Trade Records)", ""])
    lines.append("- Policy: every row below is 推断 only; it is not a real QMT order/trade record. Direct read-only activity can calibrate it later but does not block the base loop.")
    if inferred_rows:
        for item in inferred_rows[:24]:
            basis = item.get("basis") if isinstance(item.get("basis"), dict) else {}
            lines.append("- {} {}: {}; confidence {}; pre_pos {}; post_pos {}; delta {}; snapshot {}; direct_activity_required {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("inference_label") or item.get("inferred_action_type") or "--",
                item.get("confidence") or "--",
                basis.get("premarket_position") if "premarket_position" in basis else "--",
                basis.get("postmarket_position") if "postmarket_position" in basis else "--",
                basis.get("position_delta") if "position_delta" in basis else "--",
                basis.get("postmarket_snapshot_quality") or "--",
                (item.get("calibration") or {}).get("direct_activity_required_for_base_loop") if isinstance(item.get("calibration"), dict) else "--",
            ))
            confidence_basis = item.get("confidence_basis") if isinstance(item.get("confidence_basis"), list) else []
            if confidence_basis:
                lines.append("  - basis: {}".format("; ".join(str(value) for value in confidence_basis[:3])))
            lines.append("  - message: {}".format(item.get("message") or "推断，不是真实成交记录。"))
    else:
        lines.append("- No inferred activity rows.")
    bridge_rows = inference_learning_bridge.get("rows") if isinstance(inference_learning_bridge.get("rows"), list) else []
    lines.extend(["", "## Inference Learning Bridge (Inferences, Not Trade Records)", ""])
    lines.append("- Policy: each row links 推断 activity back to the premarket scenario and decision-basis chain; it is still not a real QMT order/trade record.")
    if bridge_rows:
        for item in bridge_rows[:24]:
            lines.append("- {} {} / {}: {}; inference {}; confidence {}; activity {}; trigger {}; family_rows {}; pairwise_rows {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("action_type") or "--",
                item.get("inference_label") or item.get("inferred_action_type") or "--",
                item.get("confidence") or "--",
                item.get("activity_result") or "--",
                item.get("intraday_trigger_result") or "--",
                item.get("family_status_row_count") if "family_status_row_count" in item else "--",
                item.get("pairwise_matrix_row_count") if "pairwise_matrix_row_count" in item else "--",
            ))
            if item.get("decision_basis_chain_summary"):
                lines.append("  - decision basis: {}".format(item.get("decision_basis_chain_summary")))
            if item.get("learning_use_policy"):
                lines.append("  - policy: {}".format(item.get("learning_use_policy")))
    else:
        lines.append("- No inference learning bridge rows.")
    lines.extend(["", "## Learning Rank Signal Targets", ""])
    if learning_rank_targets:
        for item in learning_rank_targets[:20]:
            pairwise = item.get("pairwise_summary") if isinstance(item.get("pairwise_summary"), dict) else {}
            lines.append("- {} {} / {}: {}; pairwise supported {} conflict {} review {} missing {}; {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("action_type") or "--",
                pairwise.get("supported") or 0,
                pairwise.get("conflict") or 0,
                pairwise.get("needs_ai_review") or 0,
                pairwise.get("missing") or 0,
                item.get("learning_question") or "",
            ))
    else:
        lines.append("- No learning-rank signal targets.")
    lines.extend(["", "## Evidence Learning Attribution Targets", ""])
    if evidence_learning_targets:
        for item in evidence_learning_targets[:20]:
            family = item.get("family_status") if isinstance(item.get("family_status"), dict) else {}
            pairwise = item.get("pairwise_matrix") if isinstance(item.get("pairwise_matrix"), dict) else {}
            pairwise_counts = pairwise.get("status_counts") if isinstance(pairwise.get("status_counts"), dict) else {}
            family_rows = family.get("rows") if isinstance(family.get("rows"), list) else []
            family_text = "; ".join(
                "{}={}/missing{}".format(
                    row.get("key") or "--",
                    row.get("current_status") or "--",
                    row.get("missing_input_count") if "missing_input_count" in row else 0,
                )
                for row in family_rows[:6]
                if isinstance(row, dict)
            )
            lines.append("- {} {} / {}: trigger {}; activity {}; pairwise support {} conflict {} review {} missing {}".format(
                item.get("code") or "",
                item.get("name") or "",
                item.get("scenario_label") or item.get("scenario_key") or "",
                item.get("intraday_trigger_result") or "--",
                item.get("activity_result") or "--",
                pairwise_counts.get("supported") or 0,
                pairwise_counts.get("conflict") or 0,
                pairwise_counts.get("needs_ai_review") or 0,
                pairwise_counts.get("missing") or 0,
            ))
            if family_text:
                lines.append("  - family attribution inputs: {}".format(family_text))
            if item.get("ai_task"):
                lines.append("  - AI task: {}".format(item.get("ai_task")))
    else:
        lines.append("- No evidence learning attribution targets.")
    lines.extend(["", "## Review Questions", ""])
    for item in package.get("review_questions") or []:
        lines.append("- {}".format(item))
    lines.extend(["", "## 边界", "", "- 本复盘只写本地文件/交易记忆，不读取密码，不产生交易指令。"])
    return "\n".join(lines).strip() + "\n"


def pairwise_matrix_summary_text(matrix):
    # type: (Any) -> str
    if not isinstance(matrix, dict):
        return "--"
    counts = matrix.get("status_counts") if isinstance(matrix.get("status_counts"), dict) else {}
    return "支{}/冲{}/审{}/缺{}".format(
        counts.get("supported") or 0,
        counts.get("conflict") or 0,
        counts.get("needs_ai_review") or 0,
        counts.get("missing") or 0,
    )


def compact_event(event):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "timestamp": event.get("timestamp"),
        "code": event.get("code"),
        "name": event.get("name"),
        "event_type": event.get("event_type"),
        "price": event.get("price"),
        "message": event.get("message"),
    }


def compact_holdings(data, quality=None):
    # type: (Dict[str, Any], Any) -> Dict[str, Any]
    if not isinstance(data, dict):
        return {}
    quality_data = quality if isinstance(quality, dict) else assess_holdings_snapshot_quality(data)
    return {
        "timestamp": data.get("timestamp"),
        "asset": data.get("asset") or {},
        "position_count": len(data.get("positions") or []),
        "snapshot_valid": bool(quality_data.get("snapshot_valid")),
        "snapshot_quality": quality_data.get("snapshot_quality"),
        "message": quality_data.get("message"),
        "positive_position_count": quality_data.get("positive_position_count"),
        "positive_asset": quality_data.get("positive_asset"),
        "positions": (data.get("positions") or [])[:40],
    }


def assess_holdings_snapshot_quality(data):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(data, dict) or not data:
        return {
            "snapshot_valid": False,
            "snapshot_quality": "missing",
            "message": "postmarket holdings snapshot is missing",
            "positive_position_count": 0,
            "positive_asset": False,
        }
    positions = data.get("positions") if isinstance(data.get("positions"), list) else []
    positive_position_count = 0
    for item in positions:
        if isinstance(item, dict) and number_or_zero(item.get("position")) > 0:
            positive_position_count += 1
    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    cash = number_or_zero(asset.get("cash"))
    market_value = number_or_zero(asset.get("market_value"))
    total_asset = number_or_zero(asset.get("total_asset"))
    positive_asset = cash > 0 or market_value > 0 or total_asset > 0
    snapshot_valid = positive_position_count > 0 or positive_asset
    return {
        "snapshot_valid": snapshot_valid,
        "snapshot_quality": "valid" if snapshot_valid else "invalid_or_empty",
        "message": (
            "usable postmarket holdings snapshot"
            if snapshot_valid
            else "empty/zero holdings snapshot is not a valid holdings or cash basis"
        ),
        "positive_position_count": positive_position_count,
        "positive_asset": positive_asset,
    }


def compact_activity(data, trading_date="", source=None):
    # type: (Dict[str, Any], str, Any) -> Dict[str, Any]
    if not isinstance(data, dict):
        return {}
    return {
        "timestamp": data.get("timestamp"),
        "source": source if isinstance(source, dict) else {},
        "evidence_status": build_activity_review_status(data, trading_date, source),
        "summary": data.get("summary") or {},
        "summary_by_code": compact_activity_by_code(data.get("summary_by_code") or {}),
        "orders": (data.get("orders") or [])[:80],
        "trades": (data.get("trades") or [])[:80],
    }


def build_activity_review_status(data, trading_date, source=None):
    # type: (Any, str, Any) -> Dict[str, Any]
    source_data = source if isinstance(source, dict) else {}
    if not isinstance(data, dict) or not data:
        return {
            "status": "missing",
            "label": "委托/成交活动缺失",
            "message": "盘后复盘没有读取到只读委托/成交快照，不能判断委托状态或成交过程。",
            "timestamp": "",
            "snapshot_date": "",
            "trading_date": trading_date or "",
            "source": source_data,
        }
    timestamp = str(data.get("timestamp") or data.get("generated_at") or "")
    snapshot_date = date_prefix_from_text(timestamp)
    if trading_date and snapshot_date == trading_date:
        status = "matched_trading_date"
        label = "委托/成交活动匹配复盘日期"
        message = "活动快照日期与本次复盘交易日一致，可作为当天操作过程证据。"
    elif snapshot_date:
        status = "date_mismatch"
        label = "委托/成交活动日期不匹配"
        message = "活动快照日期与本次复盘交易日不同，只能作为历史背景，不能当成当天操作过程。"
    else:
        status = "unknown_date"
        label = "委托/成交活动日期未知"
        message = "活动快照存在但无法识别日期，只能作为待审证据。"
    return {
        "status": status,
        "label": label,
        "message": message,
        "timestamp": timestamp,
        "snapshot_date": snapshot_date,
        "trading_date": trading_date or "",
        "source": source_data,
        "source_type": source_data.get("source_type") or "",
        "source_path": source_data.get("path") or "",
        "archive_fallback_used": source_data.get("source_type") == "archive_fallback",
    }


def compact_activity_by_code(summary_by_code):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(summary_by_code, dict):
        return {}
    result = {}
    for code, item in list(summary_by_code.items())[:80]:
        if not isinstance(item, dict):
            continue
        result[str(code)] = {
            "code": item.get("code") or code,
            "name": item.get("name") or "",
            "order_count": item.get("order_count") or 0,
            "trade_count": item.get("trade_count") or 0,
            "active_or_unfilled_order_count": item.get("active_or_unfilled_order_count") or 0,
            "partial_order_count": item.get("partial_order_count") or 0,
            "cancelled_order_count": item.get("cancelled_order_count") or 0,
            "failed_order_count": item.get("failed_order_count") or 0,
            "trade_volume_total": item.get("trade_volume_total") or 0,
            "average_trade_price": item.get("average_trade_price") or 0,
            "manual_review_flags": item.get("manual_review_flags") or [],
            "notes": item.get("notes") or [],
        }
    return result


def compact_holdings_for_ai(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict):
        return {}
    positions = []
    for item in (data.get("positions") or [])[:30]:
        if not isinstance(item, dict):
            continue
        positions.append({
            "code": item.get("code") or "",
            "name": item.get("name") or "",
            "position": item.get("position"),
            "available_position": item.get("available_position"),
            "cost_price": item.get("cost_price"),
            "market_value": item.get("market_value"),
            "profit_loss": item.get("profit_loss"),
        })
    return {
        "timestamp": data.get("timestamp") or "",
        "asset": data.get("asset") or {},
        "position_count": data.get("position_count") or len(positions),
        "snapshot_valid": bool(data.get("snapshot_valid")),
        "snapshot_quality": data.get("snapshot_quality") or "",
        "message": data.get("message") or "",
        "positive_position_count": data.get("positive_position_count") or 0,
        "positive_asset": bool(data.get("positive_asset")),
        "positions": positions,
    }


def compact_activity_for_ai(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict):
        return {}
    review_orders = []
    for item in (data.get("orders") or [])[:20]:
        if not isinstance(item, dict):
            continue
        review_orders.append({
            "code": item.get("code") or item.get("stock_code") or "",
            "name": item.get("name") or item.get("stock_name") or "",
            "status": item.get("status") or item.get("order_status") or "",
            "direction": item.get("direction") or item.get("entrust_bs") or "",
            "price": item.get("price") or item.get("entrust_price"),
            "volume": item.get("volume") or item.get("entrust_volume"),
            "traded_volume": item.get("traded_volume") or item.get("business_volume"),
        })
    review_trades = []
    for item in (data.get("trades") or [])[:20]:
        if not isinstance(item, dict):
            continue
        review_trades.append({
            "code": item.get("code") or item.get("stock_code") or "",
            "name": item.get("name") or item.get("stock_name") or "",
            "direction": item.get("direction") or item.get("entrust_bs") or "",
            "price": item.get("price") or item.get("business_price"),
            "volume": item.get("volume") or item.get("business_volume"),
        })
    return {
        "timestamp": data.get("timestamp") or "",
        "source": data.get("source") or {},
        "evidence_status": data.get("evidence_status") or {},
        "summary": data.get("summary") or {},
        "summary_by_code": data.get("summary_by_code") or {},
        "review_orders": review_orders,
        "review_trades": review_trades,
    }


def summarize_plan_governance(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(plan, dict):
        return {}
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    core_count = len([item for item in items if isinstance(item, dict) and item.get("plan_core")])
    return {
        "decision_status": plan.get("decision_status") or "",
        "decision_status_label": plan.get("decision_status_label") or "",
        "official_manual_reference": bool(plan.get("official_manual_reference")),
        "ai_status": (plan.get("ai_review") or {}).get("status") if isinstance(plan.get("ai_review"), dict) else "",
        "seat_policy": summary.get("seat_policy") or "",
        "sample_pool_policy": summary.get("sample_pool_policy") or "",
        "daily_rebalance_policy": summary.get("daily_rebalance_policy") or "",
        "selection_policy": summary.get("selection_policy") or "",
        "subtraction_policy": summary.get("subtraction_policy") or "",
        "evidence_rank_policy": summary.get("evidence_rank_policy") or "",
        "recommended_holding_target": summary.get("core_target"),
        "recommended_holding_count": summary.get("recommended_holding_count") or summary.get("core_included_count") or core_count,
        "review_row_limit": summary.get("max_items"),
        "review_row_count": summary.get("review_row_count") or summary.get("included_count") or len(items),
        "source_total": summary.get("source_total"),
        "automatic_subtraction_count": summary.get("overflow_count"),
        "evidence_rank_adjustment_count": summary.get("evidence_rank_adjustment_count"),
        "evidence_rank_positive_count": summary.get("evidence_rank_positive_count"),
        "evidence_rank_negative_count": summary.get("evidence_rank_negative_count"),
        "evidence_rank_conflict_count": summary.get("evidence_rank_conflict_count"),
        "evidence_rank_missing_count": summary.get("evidence_rank_missing_count"),
        "adaptive_review_total": summary.get("adaptive_review_total"),
        "adaptive_review_policy": summary.get("adaptive_review_policy") or "",
    }


def compact_plan_for_review(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(plan, dict):
        return {}
    items = []
    for item in (plan.get("items") or [])[:15]:
        if not isinstance(item, dict):
            continue
        evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
        point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
        scenario_plan = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
        adaptive_queue = item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else []
        if not adaptive_queue and isinstance(evidence.get("adaptive_review_queue"), list):
            adaptive_queue = evidence.get("adaptive_review_queue")
        decision_basis_chain = (
            item.get("decision_basis_chain")
            if isinstance(item.get("decision_basis_chain"), dict)
            else build_decision_basis_chain(item)
        )
        items.append({
            "code": item.get("code") or "",
            "name": item.get("name") or "",
            "plan_rank": item.get("plan_rank"),
            "plan_core": bool(item.get("plan_core")),
            "plan_source_label": item.get("plan_source_label") or "",
            "plan_reason": item.get("plan_reason") or "",
            "latest_price": item.get("latest_price"),
            "position": item.get("position"),
            "available_position": item.get("available_position"),
            "buy_price": item.get("planned_buy_price"),
            "buy_shares": item.get("buy_shares"),
            "profit_take_price": item.get("planned_sell_price"),
            "profit_take_shares": item.get("sell_shares"),
            "risk_price": item.get("planned_risk_price"),
            "risk_shares": item.get("risk_shares"),
            "preselection_evidence_score": item.get("preselection_evidence_score"),
            "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
            "preselection_evidence_confidence": item.get("preselection_evidence_confidence") or "",
            "preselection_supported_count": item.get("preselection_supported_count") or 0,
            "preselection_conflict_count": item.get("preselection_conflict_count") or 0,
            "preselection_needs_review_count": item.get("preselection_needs_review_count") or 0,
            "preselection_missing_count": item.get("preselection_missing_count") or 0,
            "preselection_adaptive_review_count": item.get("preselection_adaptive_review_count") or 0,
            "preselection_adaptive_review_summary": item.get("preselection_adaptive_review_summary") or "",
            "preselection_evidence_summary": item.get("preselection_evidence_summary") or "",
            "adaptive_review_count": len(adaptive_queue),
            "adaptive_review_summary": item.get("adaptive_review_summary") or evidence.get("adaptive_review_summary") or "",
            "adaptive_review_queue": compact_adaptive_queue(adaptive_queue, 5),
            "decision_evidence_score": evidence.get("score"),
            "decision_evidence_confidence": evidence.get("confidence") or "",
            "decision_evidence_summary": evidence.get("rationale_summary") or "",
            "decision_basis_chain": decision_basis_chain,
            "evidence_priority_status": build_evidence_priority_status(evidence, point_basis, limit=6),
            "pairwise_cross_evidence_matrix": compact_pairwise_cross_evidence_matrix(
                item.get("pairwise_cross_evidence_matrix")
                or evidence.get("pairwise_cross_evidence_matrix")
                or build_pairwise_cross_evidence_matrix(evidence),
                limit=6,
            ),
            "cross_evidence_blocker": compact_cross_evidence_blocker_row(item.get("cross_evidence_blocker")),
            "cross_evidence_checks": evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else [],
            "missing_cross_checks": evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else [],
            "scenario_count": len(scenario_plan.get("scenarios") or []),
        })
    return {
        "trading_date": plan.get("trading_date") or "",
        "generated_at": plan.get("generated_at") or "",
        "governance": summarize_plan_governance(plan),
        "ai_context_expansion": compact_ai_context_expansion_for_ai(plan.get("ai_context_expansion")),
        "cross_evidence_review_queue": compact_cross_evidence_review_queue_for_ai(
            plan.get("cross_evidence_review_queue"),
            item_limit=6,
            row_limit=4,
        ),
        "research_gap_work_queue": compact_research_gap_context_for_review(plan.get("research_gap_work_queue")),
        "activity_evidence_report": compact_activity_evidence_context_for_review(plan.get("activity_evidence_report")),
        "items": items,
    }


def compact_activity_evidence_context_for_review(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    try:
        from holding_plan_snapshot import compact_activity_evidence_context_for_ai as compact_context

        return compact_context(context)
    except Exception as exc:
        counts = context.get("counts") if isinstance(context.get("counts"), dict) else {}
        return {
            "available": bool(context.get("available", True)),
            "coverage_report": True,
            "raw_activity_snapshot": False,
            "status_file_is_not_evidence": True,
            "trading_date": context.get("trading_date") or "",
            "counts": counts,
            "rows": [],
            "compact_error": short_text(exc, 160),
            "policy": "Activity evidence coverage only; timeout/failed/missing is not no-activity evidence.",
        }


def compact_activity_history_window(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    return {
        "archive_dir": context.get("archive_dir") or "",
        "activity_archive_index_path": context.get("activity_archive_index_path") or "",
        "activity_archive_index_available": bool(context.get("activity_archive_index_available")),
        "activity_archive_index_generated_at": context.get("activity_archive_index_generated_at") or "",
        "activity_archive_index_archive_count": int(number_or_zero(context.get("activity_archive_index_archive_count"))),
        "activity_archive_index_distinct_archive_days": int(number_or_zero(context.get("activity_archive_index_distinct_archive_days"))),
        "activity_archive_index_code_count": int(number_or_zero(context.get("activity_archive_index_code_count"))),
        "activity_archive_index_order_count": int(number_or_zero(context.get("activity_archive_index_order_count"))),
        "activity_archive_index_trade_count": int(number_or_zero(context.get("activity_archive_index_trade_count"))),
        "activity_archive_index_policy_ready": bool(context.get("activity_archive_index_policy_ready")),
        "local_distinct_archive_days": int(number_or_zero(context.get("local_distinct_archive_days"))),
        "required_distinct_archive_days": int(number_or_zero(context.get("required_distinct_archive_days"))),
        "local_archive_policy_ready": bool(context.get("local_archive_policy_ready")),
        "local_archive_day_sample": context.get("local_archive_day_sample") if isinstance(context.get("local_archive_day_sample"), list) else [],
        "formal_contract_distinct_archive_days": int(number_or_zero(context.get("formal_contract_distinct_archive_days"))),
        "formal_contract_archive_index_distinct_archive_days": int(number_or_zero(context.get("formal_contract_archive_index_distinct_archive_days"))),
        "formal_contract_archive_index_policy_ready": bool(context.get("formal_contract_archive_index_policy_ready")),
        "formal_contract_archive_policy_ready": bool(context.get("formal_contract_archive_policy_ready")),
        "contract_matches_local_window": bool(context.get("contract_matches_local_window")),
        "count_without_distinct_dates_is_insufficient": bool(context.get("count_without_distinct_dates_is_insufficient")),
        "date_matched_archive_required_for_target_day_activity": bool(context.get("date_matched_archive_required_for_target_day_activity")),
        "missing_activity_is_not_no_activity": bool(context.get("missing_activity_is_not_no_activity")),
        "empty_activity_archive_index_is_not_no_activity": bool(context.get("empty_activity_archive_index_is_not_no_activity")),
        "policy": context.get("policy") or "Historical activity window only; not a broker action and not evidence by itself.",
    }


def compact_activity_gap_policy(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    return {
        "version": context.get("version") or "",
        "trading_date": context.get("trading_date") or "",
        "review_timing_status": context.get("review_timing_status") or "",
        "activity_snapshot_status": context.get("activity_snapshot_status") or "",
        "current_day_activity_evidence_ready": bool(context.get("current_day_activity_evidence_ready")),
        "current_day_supported_row_count": int(number_or_zero(context.get("current_day_supported_row_count"))),
        "date_matched_archive_supported_row_count": int(number_or_zero(context.get("date_matched_archive_supported_row_count"))),
        "missing_activity_row_count": int(number_or_zero(context.get("missing_activity_row_count"))),
        "activity_row_count": int(number_or_zero(context.get("activity_row_count"))),
        "last_refresh_status": context.get("last_refresh_status") or "",
        "activity_gap_blocks_ai_review": bool(context.get("activity_gap_blocks_ai_review")),
        "activity_gap_blocks_official_learning_if_ai_ok": bool(context.get("activity_gap_blocks_official_learning_if_ai_ok")),
        "activity_gap_must_be_visible_to_ai": bool(context.get("activity_gap_must_be_visible_to_ai")),
        "base_loop_uses_inferred_activity": bool(context.get("base_loop_uses_inferred_activity")),
        "direct_activity_not_required_for_base_loop": bool(context.get("direct_activity_not_required_for_base_loop")),
        "direct_activity_only_enhances_calibration": bool(context.get("direct_activity_only_enhances_calibration")),
        "inferred_activity_must_be_labeled_inference": bool(context.get("inferred_activity_must_be_labeled_inference")),
        "missing_activity_is_not_no_activity": bool(context.get("missing_activity_is_not_no_activity")),
        "same_day_snapshot_or_date_matched_archive_required_for_activity_claim": bool(context.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim")),
        "status_file_is_diagnostic_only": bool(context.get("status_file_is_diagnostic_only")),
        "connection_probe_is_diagnostic_only": bool(context.get("connection_probe_is_diagnostic_only")),
        "failure_report_is_diagnostic_only": bool(context.get("failure_report_is_diagnostic_only")),
        "historical_activity_window_required": bool(context.get("historical_activity_window_required")),
        "historical_activity_gap_must_be_visible_to_ai": bool(context.get("historical_activity_gap_must_be_visible_to_ai")),
        "historical_activity_gap_blocks_ai_review": bool(context.get("historical_activity_gap_blocks_ai_review")),
        "local_distinct_archive_days": int(number_or_zero(context.get("local_distinct_archive_days"))),
        "required_distinct_archive_days": int(number_or_zero(context.get("required_distinct_archive_days"))),
        "local_archive_policy_ready": bool(context.get("local_archive_policy_ready")),
        "activity_archive_index_available": bool(context.get("activity_archive_index_available")),
        "activity_archive_index_distinct_archive_days": int(number_or_zero(context.get("activity_archive_index_distinct_archive_days"))),
        "activity_archive_index_code_count": int(number_or_zero(context.get("activity_archive_index_code_count"))),
        "empty_archive_index_is_not_no_activity": bool(context.get("empty_archive_index_is_not_no_activity")),
        "historical_activity_count_without_distinct_dates_is_insufficient": bool(context.get("historical_activity_count_without_distinct_dates_is_insufficient")),
        "review_instruction": context.get("review_instruction") or "",
        "not_evidence_policy": context.get("not_evidence_policy") or "",
        "safety_boundary": context.get("safety_boundary") if isinstance(context.get("safety_boundary"), dict) else {},
    }


def compact_research_gap_context_for_review(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    return {
        "available": bool(context.get("available")),
        "not_evidence": True,
        "counts": context.get("counts") if isinstance(context.get("counts"), dict) else {},
        "activity_evidence_status": (context.get("plan_summary") or {}).get("activity_evidence_status") if isinstance(context.get("plan_summary"), dict) else "",
        "work_queue": compact_research_gap_work_queue(context.get("work_queue"), limit=8),
        "policy": context.get("policy") or "Missing-evidence queue only; review whether the day validated or contradicted these gaps.",
    }


def compact_research_gap_work_queue(queue, limit=8):
    # type: (Any, int) -> Any
    values = queue if isinstance(queue, list) else []
    result = []
    for item in values[:limit]:
        if not isinstance(item, dict):
            continue
        result.append({
            "code": item.get("code") or "",
            "name": item.get("name") or item.get("code") or "",
            "plan_rank": item.get("plan_rank"),
            "todo_count": item.get("todo_count") or 0,
            "activity_task_count": item.get("activity_task_count") or 0,
            "memory_task_count": item.get("memory_task_count") or 0,
            "blocking_score": item.get("blocking_score") or 0,
            "waiting_on": [short_text(value, 90) for value in (item.get("waiting_on") or [])[:3]],
            "top_gaps": [short_text(value, 80) for value in (item.get("top_gaps") or [])[:4]],
        })
    return result


def build_scenario_review_targets(plan):
    # type: (Dict[str, Any]) -> Any
    if not isinstance(plan, dict):
        return []
    targets = []
    for item in plan.get("items") or []:
        if not isinstance(item, dict):
            continue
        evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
        point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
        evidence_priority_status = build_evidence_priority_status(evidence, point_basis, limit=6)
        pairwise_cross_evidence_matrix = (
            item.get("pairwise_cross_evidence_matrix")
            or evidence.get("pairwise_cross_evidence_matrix")
            or build_pairwise_cross_evidence_matrix(evidence)
        )
        adaptive_queue = item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else []
        if not adaptive_queue and isinstance(evidence.get("adaptive_review_queue"), list):
            adaptive_queue = evidence.get("adaptive_review_queue")
        decision_basis_chain = (
            item.get("decision_basis_chain")
            if isinstance(item.get("decision_basis_chain"), dict)
            else build_decision_basis_chain(item)
        )
        scenario_plan = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
        for scenario in scenario_plan.get("scenarios") or []:
            if not isinstance(scenario, dict):
                continue
            targets.append({
                "code": item.get("code") or scenario_plan.get("code") or "",
                "name": item.get("name") or scenario_plan.get("name") or "",
                "plan_rank": item.get("plan_rank"),
                "plan_core": bool(item.get("plan_core")),
                "plan_source_label": item.get("plan_source_label") or "",
                "plan_reason": item.get("plan_reason") or "",
                "buy_allocation_eligible": bool(item.get("buy_allocation_eligible")),
                "preselection_evidence_score": item.get("preselection_evidence_score"),
                "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
                "preselection_evidence_confidence": item.get("preselection_evidence_confidence") or "",
                "preselection_supported_count": item.get("preselection_supported_count") or 0,
                "preselection_conflict_count": item.get("preselection_conflict_count") or 0,
                "preselection_needs_review_count": item.get("preselection_needs_review_count") or 0,
                "preselection_missing_count": item.get("preselection_missing_count") or 0,
                "preselection_adaptive_review_count": item.get("preselection_adaptive_review_count") or 0,
                "preselection_evidence_summary": item.get("preselection_evidence_summary") or "",
                "decision_basis_chain": decision_basis_chain,
                "evidence_priority_status": evidence_priority_status,
                "pairwise_cross_evidence_matrix": pairwise_cross_evidence_matrix,
                "cross_evidence_blocker": compact_cross_evidence_blocker_row(item.get("cross_evidence_blocker")),
                "adaptive_review_count": len(adaptive_queue),
                "adaptive_review_summary": item.get("adaptive_review_summary") or evidence.get("adaptive_review_summary") or "",
                "adaptive_review_queue": compact_adaptive_queue(adaptive_queue, 4),
                "primary_action": scenario_plan.get("primary_action") or "",
                "scenario_contract_version": scenario_plan.get("scenario_contract_version") or "",
                "postmarket_review_required": bool(scenario_plan.get("postmarket_review_required")),
                "official_learning_requires_ai": bool(scenario_plan.get("official_learning_requires_ai")),
                "scenario_review_policy": scenario_plan.get("scenario_review_policy") or "",
                "scenario_key": scenario.get("key") or "",
                "scenario_label": scenario.get("label") or "",
                "action_type": scenario.get("action_type") or "",
                "trigger": scenario.get("trigger") or "",
                "manual_review_action": scenario.get("manual_review_action") or "",
                "success_review": scenario.get("success_review") or "",
                "failure_review": scenario.get("failure_review") or "",
                "prerequisites": [short_text(value, 90) for value in (scenario.get("prerequisites") or [])[:5]],
                "invalid_if": [short_text(value, 90) for value in (scenario.get("invalid_if") or [])[:5]],
                "postmarket_evidence_checks": [short_text(value, 90) for value in (scenario.get("postmarket_evidence_checks") or [])[:8]],
                "point_basis_ref": compact_scenario_point_ref(scenario.get("point_basis_ref")),
                "outcome_branch_version": scenario.get("outcome_branch_version") or "",
                "outcome_branches": compact_scenario_outcome_branches(scenario.get("outcome_branches")),
                "review_outcome_template": scenario.get("review_outcome_template") if isinstance(scenario.get("review_outcome_template"), dict) else {},
                "learning_rule": short_text(scenario.get("learning_rule"), 120),
                "review_question": "今天是否触发；触发后更接近成功标准还是失败标准；入选前证据预审、自适应追问和自动减法是否被验证或推翻；是否应调整下一次依据权重。",
            })
    return targets


def compact_scenario_point_ref(point_ref):
    # type: (Any) -> Dict[str, Any]
    data = point_ref if isinstance(point_ref, dict) else {}
    if not data:
        return {}
    return {
        "side": data.get("side") or "",
        "basis_status": data.get("basis_status") or "",
        "basis_level": data.get("basis_level"),
        "basis_shares": data.get("basis_shares") or 0,
        "basis_reason": short_text(data.get("basis_reason"), 80),
        "activity_status": data.get("activity_status") or "",
        "evidence_point_adjustment": compact_scenario_point_adjustment(
            data.get("evidence_point_adjustment"),
        ),
        "missing_cross_checks": [short_text(value, 45) for value in (data.get("missing_cross_checks") or [])[:3]],
        "postmarket_review_focus_items": [
            short_text(value, 55)
            for value in (data.get("postmarket_review_focus_items") or [])[:3]
        ],
    }


def compact_scenario_point_adjustment(adjustment):
    # type: (Any) -> Dict[str, Any]
    data = adjustment if isinstance(adjustment, dict) else {}
    if not data:
        return {}
    return {
        "version": data.get("version") or "",
        "applied": bool(data.get("applied")),
        "applied_actions": [short_text(value, 45) for value in (data.get("applied_actions") or [])[:4]],
        "evidence_confidence": data.get("evidence_confidence") or "",
        "buy_size_multiplier": data.get("buy_size_multiplier"),
        "buy_extra_pullback_pct": data.get("buy_extra_pullback_pct"),
        "sell_cap_above_price_pct": data.get("sell_cap_above_price_pct"),
        "risk_tighten_below_price_pct": data.get("risk_tighten_below_price_pct"),
        "evidence_gaps": [short_text(value, 45) for value in (data.get("evidence_gaps") or [])[:4]],
        "manual_only": bool(data.get("manual_only")),
        "broker_instruction": bool(data.get("broker_instruction")),
    }


def compact_adaptive_queue(queue, limit):
    # type: (Any, int) -> Any
    values = queue if isinstance(queue, list) else []
    result = []
    for item in values[:limit]:
        if not isinstance(item, dict):
            continue
        result.append({
            "key": item.get("key") or "",
            "priority": item.get("priority") or 0,
            "category": item.get("category") or "",
            "title": short_text(item.get("title"), 45),
            "why": short_text(item.get("why"), 80),
            "ai_question": short_text(item.get("ai_question"), 80),
        })
    return result


def load_activity_for_review(snapshot_path, archive_dir, trading_date):
    # type: (Any, Any, str) -> Any
    current_path = Path(snapshot_path)
    archive_path = Path(archive_dir)
    current = load_yaml(current_path)
    current_source = build_activity_source(
        "current_snapshot",
        current_path,
        current,
        trading_date,
        fallback_reason="",
    )
    if current and activity_snapshot_date(current) == trading_date:
        return current, current_source

    archived, archive_source = find_activity_archive_for_date(archive_path, trading_date, current_path)
    if archived:
        if current:
            archive_source["fallback_reason"] = "current_snapshot_not_matching_review_date"
            archive_source["current_snapshot"] = current_source
        else:
            archive_source["fallback_reason"] = "current_snapshot_missing"
        return archived, archive_source

    if current:
        current_source["fallback_reason"] = "no_matching_archive_found"
        return current, current_source

    return {}, build_activity_source(
        "missing",
        current_path,
        {},
        trading_date,
        archive_dir=archive_path,
        fallback_reason="current_snapshot_and_matching_archive_missing",
    )


def find_activity_archive_for_date(archive_dir, trading_date, current_path):
    # type: (Path, str, Path) -> Any
    if not trading_date or not archive_dir.exists() or not archive_dir.is_dir():
        return {}, {}
    candidates = []
    for pattern in ("*.yaml", "*.yml"):
        for path in archive_dir.glob(pattern):
            if same_path(path, current_path):
                continue
            data = load_yaml(path)
            if not data:
                continue
            snapshot_date = activity_snapshot_date(data) or date_prefix_from_text(path.name)
            if snapshot_date != trading_date:
                continue
            timestamp = str(data.get("timestamp") or data.get("generated_at") or path.stem)
            candidates.append((timestamp, str(path), path, data))
    if not candidates:
        return {}, {}
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _, _, path, data = candidates[0]
    return data, build_activity_source("archive_fallback", path, data, trading_date)


def build_activity_source(source_type, path, data, trading_date, archive_dir=None, fallback_reason=""):
    # type: (str, Any, Any, str, Any, str) -> Dict[str, Any]
    snapshot_date = activity_snapshot_date(data)
    timestamp = ""
    if isinstance(data, dict):
        timestamp = str(data.get("timestamp") or data.get("generated_at") or "")
    result = {
        "source_type": source_type,
        "path": str(path) if path else "",
        "archive_dir": str(archive_dir) if archive_dir else "",
        "timestamp": timestamp,
        "snapshot_date": snapshot_date,
        "requested_trading_date": trading_date or "",
        "matched_date": bool(trading_date and snapshot_date == trading_date),
        "fallback_reason": fallback_reason or "",
    }
    result["label"] = format_activity_source(result)
    return result


def activity_snapshot_date(data):
    # type: (Any) -> str
    if not isinstance(data, dict):
        return ""
    return date_prefix_from_text(data.get("timestamp") or data.get("generated_at") or "")


def format_activity_source(source):
    # type: (Any) -> str
    if not isinstance(source, dict) or not source:
        return "未记录"
    source_type = source.get("source_type") or ""
    snapshot_date = source.get("snapshot_date") or "未知日期"
    path = source.get("path") or ""
    if source_type == "archive_fallback":
        return "本地归档回退，快照日期 {}，路径 {}".format(snapshot_date, path or "--")
    if source_type == "current_snapshot":
        return "当前快照，快照日期 {}，路径 {}".format(snapshot_date, path or "--")
    if source_type == "missing":
        return "未找到当前快照或同日归档"
    return "{}，快照日期 {}，路径 {}".format(source_type or "未知来源", snapshot_date, path or "--")


def same_path(left, right):
    # type: (Any, Any) -> bool
    try:
        return Path(left).resolve() == Path(right).resolve()
    except Exception:
        return str(left).lower() == str(right).lower()


def date_prefix_from_text(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = "".join(ch for ch in text[:8] if ch.isdigit())
    if len(digits) == 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return ""


def number_or_zero(value):
    # type: (Any) -> float
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def short_text(value, limit=240):
    # type: (Any, int) -> str
    text = str(value or "").strip()
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 3)] + "..."


def load_json(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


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
