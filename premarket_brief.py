import argparse
import io
import json
import sys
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
from analysis.historical_activity_contract import (
    compact_historical_activity_contract_report_for_ai,
    load_historical_activity_contract_report,
)
from analysis.holding_snapshot_quality import build_holdings_snapshot_context
from analysis.review_contract import build_ai_review_contract
from analysis.ai_context_expansion import (
    build_ai_context_expansion,
    compact_ai_context_expansion_for_ai,
    render_ai_context_expansion_markdown,
)
from analysis.scenario_outcome_contract import compact_scenario_outcome_branches
from analysis.research_notes import load_research_notes, merge_research_notes
from monitor import load_watchlist
from providers.qmt_xtdata_provider import QmtXtDataProvider
from storage.research_db import (
    get_research_status,
    insert_premarket_brief,
    list_latest_candidates,
)
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "premarket"
DEFAULT_HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_RESEARCH_NOTES = PROJECT_DIR / "research_notes.yaml"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    target_date = args.date or china_today()
    stocks = load_watchlist(args.watchlist)
    research_status = get_research_status(args.db)
    candidates = list_latest_candidates(args.db, limit=args.candidates)
    quotes = fetch_watchlist_quotes(stocks, args.qmt_port) if not args.no_qmt_quotes else {}
    external_notes = load_external_notes(args.external_notes)
    external_notes = merge_research_notes(external_notes, load_research_notes(args.research_notes))
    holding_plan = load_holding_plan(args.holding_plan, args.holding_plan_dir, target_date)

    brief = build_brief(
        stocks=stocks,
        quotes=quotes,
        research_status=research_status,
        candidates=candidates,
        external_notes=external_notes,
        holding_plan=holding_plan,
        target_date=target_date,
    )
    ai_requested = bool(args.ai or args.require_ai)
    if ai_requested:
        brief["ai_review"] = analyze_brief_with_ai(brief)
    else:
        brief["ai_review"] = {
            "enabled": False,
            "status": "skipped",
            "summary": "本次盘前简报未请求 AI 复核；默认关闭。",
            "kind": "premarket_brief",
        }
    apply_ai_brief_status(brief, ai_requested, args.local_reference_only)
    brief["ai_context_expansion"] = build_ai_context_expansion(
        brief.get("ai_review"),
        package_kind="premarket_brief",
        trading_date=target_date,
        source_path="premarket_briefs",
    )
    brief["markdown"] = render_markdown(brief)
    brief_id = insert_premarket_brief(args.db, brief)

    if args.write_markdown:
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        filename = "{}.draft.md".format(brief["brief_date"]) if args.local_reference_only else "{}.md".format(brief["brief_date"])
        output_path = output_dir / filename
        brief["markdown_output_path"] = str(output_path)
        output_path.write_text(brief["markdown"], encoding="utf-8")
        print("盘前简报已写入：{}".format(output_path))

    print("盘前简报已生成：id={} date={} sections={}".format(
        brief_id,
        brief["brief_date"],
        len(brief.get("sections", [])),
    ))
    print(brief["summary"])
    if args.require_holding_plan and not brief.get("holding_plan_summary", {}).get("available"):
        print("冻结持仓计划被设置为必须，但未读取到。", file=sys.stderr)
        return 5
    if args.require_ai and brief.get("ai_review", {}).get("status") != "ok":
        print("AI 盘前简报复核被设置为必须，但未完成：{}".format(brief.get("ai_review", {}).get("status")), file=sys.stderr)
        return 6
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="生成 AShare Copilot 本地盘前简报")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="watchlist.yaml 路径")
    parser.add_argument("--date", default="", help="简报交易日 YYYY-MM-DD；留空使用北京时间今天")
    parser.add_argument("--candidates", type=int, default=10, help="纳入多少只候选")
    parser.add_argument("--external-notes", default="", help="外部新闻/美股/行业线索 YAML 或 JSON 文件")
    parser.add_argument("--qmt-port", type=int, default=58610, help="QMT xtdata 行情端口")
    parser.add_argument("--no-qmt-quotes", action="store_true", help="不读取 QMT 自选快照")
    parser.add_argument("--write-markdown", action="store_true", help="同时写出 Markdown 报告")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Markdown 输出目录")
    parser.add_argument("--holding-plan", default="", help="冻结持仓计划 JSON 路径；留空时按日期从 reports/holding_plan 查找")
    parser.add_argument("--holding-plan-dir", default=str(DEFAULT_HOLDING_PLAN_DIR), help="冻结持仓计划目录")
    parser.add_argument("--require-holding-plan", action="store_true", help="要求读取冻结持仓计划；缺失时返回非 0，但仍会写本地草稿")
    parser.add_argument("--ai", action="store_true", help="请求 AI 复核压缩盘前简报包；仍需环境变量显式启用")
    parser.add_argument("--require-ai", action="store_true", help="要求 AI 复核成功；未完成时返回非 0，但仍会写本地草稿")
    parser.add_argument(
        "--local-reference-only",
        action="store_true",
        help="request/replay AI review but keep the brief as a non-official local reference draft",
    )
    parser.add_argument("--research-notes", default=str(DEFAULT_RESEARCH_NOTES), help="structured local research notes YAML path")
    return parser.parse_args()


def build_brief(stocks, quotes, research_status, candidates, external_notes, holding_plan, target_date):
    # type: (List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], str) -> Dict[str, Any]
    generated_at = china_now_iso()
    sections = [
        build_research_section(research_status),
        build_watchlist_section(stocks, quotes),
        build_candidate_section(candidates),
        build_external_section(external_notes),
        build_holding_plan_section(holding_plan),
        build_action_section(stocks, candidates, research_status, external_notes, holding_plan),
    ]
    title = "AShare Copilot 盘前简报 {}".format(target_date)
    holding_plan_summary = summarize_holding_plan_for_brief(holding_plan)
    decision_lineage = build_decision_lineage(
        holding_plan,
        kind="premarket_brief",
        source_path=holding_plan_summary.get("source_path") if isinstance(holding_plan_summary, dict) else "",
    )
    sections.insert(5, build_research_gap_queue_section(holding_plan_summary))
    sections.insert(6, build_activity_evidence_report_section(holding_plan_summary))
    summary = "自选{}只，候选{}只，股票池{}只，日线{}条，冻结持仓计划{}。".format(
        len(stocks),
        len(candidates),
        research_status.get("stock_count", 0),
        research_status.get("daily_bars_count", 0),
        "已读取{}行/核心{}行".format(
            holding_plan_summary.get("item_count", 0),
            holding_plan_summary.get("core_count", 0),
        ) if holding_plan_summary.get("available") else "未读取",
    )
    brief = {
        "brief_date": target_date,
        "generated_at": generated_at,
        "time_zone_label": CHINA_TIME_LABEL,
        "title": title,
        "summary": summary,
        "sections": sections,
        "holding_plan_summary": holding_plan_summary,
        "research_gap_work_queue": holding_plan_summary.get("research_gap_work_queue") if isinstance(holding_plan_summary.get("research_gap_work_queue"), dict) else {},
        "activity_evidence_report": holding_plan_summary.get("activity_evidence_report") if isinstance(holding_plan_summary.get("activity_evidence_report"), dict) else {},
        "historical_activity_contract_report": holding_plan_summary.get("historical_activity_contract_report") if isinstance(holding_plan_summary.get("historical_activity_contract_report"), dict) else {},
        "cross_evidence_blocker_report": holding_plan_summary.get("cross_evidence_blocker_report") if isinstance(holding_plan_summary.get("cross_evidence_blocker_report"), dict) else {},
        "cross_evidence_review_queue": holding_plan_summary.get("cross_evidence_review_queue") if isinstance(holding_plan_summary.get("cross_evidence_review_queue"), dict) else {},
        "decision_review_contract": build_ai_review_contract("premarket_brief", holding_plan_summary),
        "objective_evidence_contract": build_objective_evidence_contract("premarket_brief", holding_plan_summary),
        "decision_lineage": decision_lineage,
        "source_status": build_source_status(stocks, quotes, research_status, candidates, external_notes, holding_plan_summary),
        "brief_status": "local_brief_draft_pending_ai",
        "brief_status_label": "本地盘前简报草稿，等待 AI 复核",
        "official_brief": False,
        "ai_required_for_official_brief": True,
        "official_brief_policy": "盘前简报只有在 AI 复核成功后才标记为正式盘前报告；未复核版本只作为本地草稿和证据包。",
        "ai_review_focus": [
            "检查本地研究覆盖、候选质量、实时/收盘价快照、外部市场线索、行业线索和公司事件是否互相支持。",
            "指出公司公告/业绩、行业指数、国际市场、新闻与价格走势之间缺失或冲突的证据。",
            "逐项复核冻结持仓计划里的买入观察、止盈观察、风控观察和做T/补仓/等待情景。",
            "使用 activity_evidence_report 区分当日委托/成交证据、同日归档、仅历史归档和缺口，不能把 timeout/failed 当成没有委托或成交。",
            "使用 historical_activity_contract_report 限定历史委托/成交证据来源，不能让持仓、现金、行情、失败报告、支持请求或 AI 推理替代真实历史活动证据。",
            "给出今日盘前人工复核优先级，但不得生成交易指令或自动执行建议。",
        ],
        "disclaimer": "盘前简报只用于人工复核和后续持仓计划/盘后复盘，不是交易指令。",
    }
    brief["ai_review_focus"].append(
        "Use cross_evidence_blocker_report and row cross_evidence_blocker fields to mark unresolved evidence blockers before treating any price line as well supported."
    )
    brief["ai_review_focus"].append(
        "Use cross_evidence_review_queue as the prioritized task list for company/event, activity, and learning-memory checks; it is not evidence by itself."
    )
    brief["markdown"] = render_markdown(brief)
    return brief


def analyze_brief_with_ai(brief):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    package = compact_brief_for_ai(brief)
    try:
        return analyze_decision_package(package, kind="premarket_brief", enabled=None)
    except Exception as exc:
        return {
            "enabled": True,
            "status": "error",
            "kind": "premarket_brief",
            "summary": "AI 盘前简报复核调用失败：{}".format(exc),
        }


def apply_ai_brief_status(brief, ai_requested, local_reference_only=False):
    # type: (Dict[str, Any], bool, bool) -> None
    ai_review = brief.get("ai_review") if isinstance(brief.get("ai_review"), dict) else {}
    status = str(ai_review.get("status") or "")
    if ai_requested and status == "ok":
        if local_reference_only:
            brief["brief_status"] = "ai_reviewed_local_premarket_reference"
            brief["brief_status_label"] = "AI 已复核，本地盘前参考草稿（非正式）"
            brief["official_brief"] = False
            brief["local_reference_only"] = True
            brief["ai_required_for_official_brief"] = True
            brief["official_brief_policy"] = (
                "本次 AI 复核只生成本地盘前参考草稿；在当前持仓/现金/可用数量质量通过并重新走正式流程前，"
                "它不能作为正式盘前报告，也不覆盖正式 Markdown。"
            )
            return
        brief["brief_status"] = "ai_reviewed_premarket_brief"
        brief["brief_status_label"] = "AI 已复核，正式盘前报告"
        brief["official_brief"] = True
        brief["ai_required_for_official_brief"] = True
        brief["official_brief_policy"] = "盘前简报已通过 AI 复核，可作为当天正式盘前人工参考；仍不构成交易指令。"
        return
    brief["brief_status"] = "local_brief_draft_pending_ai"
    brief["brief_status_label"] = "本地盘前简报草稿，等待 AI 复核"
    brief["official_brief"] = False
    brief["local_reference_only"] = bool(local_reference_only)
    brief["ai_required_for_official_brief"] = True
    if not ai_requested:
        brief["official_brief_policy"] = "本次未请求 AI 复核，因此该盘前简报仍是本地草稿，不能作为正式盘前报告。"
    else:
        brief["official_brief_policy"] = "已请求 AI 复核但未成功，因此该盘前简报仍是本地草稿；请补齐 AI 复核或人工降级处理。"


def compact_brief_for_ai(brief):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    holding_plan_summary = brief.get("holding_plan_summary") if isinstance(brief.get("holding_plan_summary"), dict) else {}
    source_status = brief.get("source_status") if isinstance(brief.get("source_status"), dict) else {}
    return {
        "brief_type": "premarket_brief",
        "brief_date": brief.get("brief_date"),
        "generated_at": brief.get("generated_at"),
        "time_zone_label": brief.get("time_zone_label"),
        "summary": brief.get("summary"),
        "section_summaries": [compact_section_for_ai(section) for section in (brief.get("sections") or [])[:6] if isinstance(section, dict)],
        "holding_plan_summary": compact_holding_plan_summary_for_ai(holding_plan_summary),
        "research_gap_work_queue": compact_research_gap_context_for_ai(brief.get("research_gap_work_queue")),
        "activity_evidence_report": compact_activity_evidence_context_for_ai(brief.get("activity_evidence_report")),
        "historical_activity_contract_report": compact_historical_activity_contract_report_for_ai(
            brief.get("historical_activity_contract_report") or holding_plan_summary.get("historical_activity_contract_report")
        ),
        "cross_evidence_blocker_report": compact_cross_evidence_blocker_report_for_ai(
            brief.get("cross_evidence_blocker_report") or holding_plan_summary.get("cross_evidence_blocker_report"),
            row_limit=15,
            pair_limit=3,
        ),
        "cross_evidence_review_queue": compact_cross_evidence_review_queue_for_ai(
            brief.get("cross_evidence_review_queue") or holding_plan_summary.get("cross_evidence_review_queue"),
            item_limit=6,
            row_limit=4,
        ),
        "decision_review_contract": brief.get("decision_review_contract") or {},
        "objective_evidence_contract": compact_objective_evidence_for_ai(brief.get("objective_evidence_contract")),
        "ai_context_expansion": compact_ai_context_expansion_for_ai(brief.get("ai_context_expansion")),
        "decision_lineage": compact_decision_lineage_for_ai(brief.get("decision_lineage")),
        "source_status": compact_source_status_for_ai(source_status),
        "ai_review_focus": brief.get("ai_review_focus") or [],
        "official_brief_policy": brief.get("official_brief_policy") or "",
        "disclaimer": brief.get("disclaimer") or "",
    }


def compact_source_status_for_ai(source_status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(source_status, dict):
        return {}
    holding_plan = source_status.get("holding_plan") if isinstance(source_status.get("holding_plan"), dict) else {}
    return {
        "coverage_label": source_status.get("coverage_label") or "",
        "counts": source_status.get("counts") or {},
        "quote_codes": source_status.get("quote_codes") or [],
        "missing_evidence": [short_text(item, 120) for item in (source_status.get("missing_evidence") or [])[:12]],
        "ai_questions": [short_text(item, 140) for item in (source_status.get("ai_questions") or [])[:8]],
        "activity_evidence_report": compact_activity_evidence_context_for_ai(holding_plan.get("activity_evidence_report")),
        "holding_plan_governance": {
            "available": bool(holding_plan.get("available")),
            "official_manual_reference": bool(holding_plan.get("official_manual_reference")),
            "decision_status_label": holding_plan.get("decision_status_label") or "",
            "holdings_snapshot_context": holding_plan.get("holdings_snapshot_context") if isinstance(holding_plan.get("holdings_snapshot_context"), dict) else {},
            "core_count": holding_plan.get("core_count") or 0,
            "extended_count": holding_plan.get("extended_count") or 0,
            "recommended_holding_target": holding_plan.get("recommended_holding_target"),
            "review_row_limit": holding_plan.get("review_row_limit"),
            "excluded_count": holding_plan.get("excluded_count") or 0,
            "evidence_rank_adjustment_count": holding_plan.get("evidence_rank_adjustment_count") or 0,
            "evidence_rank_positive_count": holding_plan.get("evidence_rank_positive_count") or 0,
            "evidence_rank_negative_count": holding_plan.get("evidence_rank_negative_count") or 0,
            "evidence_rank_conflict_count": holding_plan.get("evidence_rank_conflict_count") or 0,
            "evidence_rank_missing_count": holding_plan.get("evidence_rank_missing_count") or 0,
            "market_benchmark_available": bool(holding_plan.get("market_benchmark_available")),
            "market_benchmark_sample_code_count": holding_plan.get("market_benchmark_sample_code_count") or 0,
        },
    }


def compact_holding_plan_summary_for_ai(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(summary, dict):
        return {}
    return {
        "available": bool(summary.get("available")),
        "trading_date": summary.get("trading_date") or "",
        "generated_at": summary.get("generated_at") or "",
        "decision_status_label": summary.get("decision_status_label") or summary.get("decision_status") or "",
        "official_manual_reference": bool(summary.get("official_manual_reference")),
        "ai_status": summary.get("ai_status") or "",
        "holdings_snapshot_context": summary.get("holdings_snapshot_context") if isinstance(summary.get("holdings_snapshot_context"), dict) else {},
        "item_count": summary.get("item_count") or 0,
        "core_count": summary.get("core_count") or 0,
        "extended_count": summary.get("extended_count") or 0,
        "scenario_count": summary.get("scenario_count") or 0,
        "conflict_count": summary.get("conflict_count") or 0,
        "missing_evidence_count": summary.get("missing_evidence_count") or 0,
        "source_total": summary.get("source_total"),
        "excluded_count": summary.get("excluded_count") or 0,
        "recommended_holding_target": summary.get("recommended_holding_target"),
        "review_row_limit": summary.get("review_row_limit"),
        "seat_policy": short_text(summary.get("seat_policy"), 220),
        "sample_pool_policy": short_text(summary.get("sample_pool_policy"), 180),
        "daily_rebalance_policy": short_text(summary.get("daily_rebalance_policy"), 180),
        "subtraction_policy": short_text(summary.get("subtraction_policy"), 180),
        "buy_allocation_policy": short_text(summary.get("buy_allocation_policy"), 180),
        "evidence_rank_policy": short_text(summary.get("evidence_rank_policy"), 220),
        "evidence_rank_adjustment_count": summary.get("evidence_rank_adjustment_count") or 0,
        "evidence_rank_positive_count": summary.get("evidence_rank_positive_count") or 0,
        "evidence_rank_negative_count": summary.get("evidence_rank_negative_count") or 0,
        "evidence_rank_conflict_count": summary.get("evidence_rank_conflict_count") or 0,
        "evidence_rank_missing_count": summary.get("evidence_rank_missing_count") or 0,
        "adaptive_review_total": summary.get("adaptive_review_total") or 0,
        "adaptive_review_policy": short_text(summary.get("adaptive_review_policy"), 220),
        "activity_history_window": {
            "activity_distinct_archive_days": summary.get("activity_distinct_archive_days") or 0,
            "activity_min_distinct_archive_days_required": summary.get("activity_min_distinct_archive_days_required") or 20,
            "activity_archive_policy_ready": bool(summary.get("activity_archive_policy_ready")),
            "activity_historical_code_count": summary.get("activity_historical_code_count") or 0,
            "activity_archive_index_available": bool(summary.get("activity_archive_index_available")),
            "activity_archive_index_path": summary.get("activity_archive_index_path") or "",
            "activity_archive_index_archive_count": summary.get("activity_archive_index_archive_count") or 0,
            "activity_archive_index_distinct_days": summary.get("activity_archive_index_distinct_days") or 0,
            "activity_archive_index_required_days": summary.get("activity_archive_index_required_days") or 20,
            "activity_archive_index_code_count": summary.get("activity_archive_index_code_count") or 0,
            "activity_archive_index_order_count": summary.get("activity_archive_index_order_count") or 0,
            "activity_archive_index_trade_count": summary.get("activity_archive_index_trade_count") or 0,
            "activity_archive_index_policy_ready": bool(summary.get("activity_archive_index_policy_ready")),
            "empty_activity_archive_index_is_not_no_activity": bool(summary.get("activity_archive_index_empty_is_not_no_activity", True)),
        },
        "market_benchmark": {
            "available": bool(summary.get("market_benchmark_available")),
            "source": summary.get("market_benchmark_source") or "",
            "latest_trade_date": summary.get("market_benchmark_latest_trade_date") or "",
            "sample_code_count": summary.get("market_benchmark_sample_code_count") or 0,
            "pct_20d_median": summary.get("market_benchmark_pct_20d_median"),
            "pct_20d_positive_ratio": summary.get("market_benchmark_pct_20d_positive_ratio"),
            "policy": short_text(summary.get("market_benchmark_policy"), 180),
        },
        "cross_evidence_blocker_report": compact_cross_evidence_blocker_report_for_ai(
            summary.get("cross_evidence_blocker_report"),
            row_limit=15,
            pair_limit=3,
        ),
        "cross_evidence_review_queue": compact_cross_evidence_review_queue_for_ai(
            summary.get("cross_evidence_review_queue"),
            item_limit=6,
            row_limit=4,
        ),
        "recommended_items": [
            compact_holding_plan_item_summary_for_ai(item, detail=True)
            for item in (summary.get("items") or [])[:15]
            if isinstance(item, dict) and item.get("plan_core")
        ][:8],
        "extended_review_items": [
            compact_holding_plan_item_summary_for_ai(item, detail=False)
            for item in (summary.get("items") or [])[:15]
            if isinstance(item, dict) and not item.get("plan_core")
        ][:7],
        "research_gap_work_queue": compact_research_gap_context_for_ai(summary.get("research_gap_work_queue")),
        "activity_evidence_report": compact_activity_evidence_context_for_ai(summary.get("activity_evidence_report")),
        "historical_activity_contract_report": compact_historical_activity_contract_report_for_ai(
            summary.get("historical_activity_contract_report")
        ),
    }


def compact_research_gap_context_for_ai(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    return {
        "available": bool(context.get("available")),
        "not_evidence": True,
        "counts": context.get("counts") if isinstance(context.get("counts"), dict) else {},
        "activity_evidence_status": (context.get("plan_summary") or {}).get("activity_evidence_status") if isinstance(context.get("plan_summary"), dict) else "",
        "work_queue": compact_research_gap_work_queue(context.get("work_queue"), limit=8),
        "top_todo_items": compact_research_gap_todos(context.get("top_todo_items"), limit=8),
        "policy": context.get("policy") or "Missing-evidence queue only; do not treat as support evidence.",
    }


def compact_activity_evidence_context_for_ai(context):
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


def compact_research_gap_work_queue(queue, limit=8):
    # type: (Any, int) -> List[Dict[str, Any]]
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
            "research_note_task_count": item.get("research_note_task_count") or 0,
            "activity_task_count": item.get("activity_task_count") or 0,
            "memory_task_count": item.get("memory_task_count") or 0,
            "blocking_score": item.get("blocking_score") or 0,
            "immediate_research_actions": [short_text(value, 90) for value in (item.get("immediate_research_actions") or [])[:3]],
            "waiting_on": [short_text(value, 90) for value in (item.get("waiting_on") or [])[:3]],
            "top_gaps": [short_text(value, 80) for value in (item.get("top_gaps") or [])[:4]],
        })
    return result


def compact_research_gap_todos(items, limit=8):
    # type: (Any, int) -> List[Dict[str, Any]]
    values = items if isinstance(items, list) else []
    result = []
    for item in values[:limit]:
        if not isinstance(item, dict):
            continue
        result.append({
            "code": item.get("code") or "",
            "name": item.get("name") or item.get("code") or "",
            "category": item.get("category") or "",
            "status": item.get("status") or "",
            "title": short_text(item.get("title"), 80),
            "write_to_research_notes": bool(item.get("write_to_research_notes")),
        })
    return result


def compact_holding_plan_item_summary_for_ai(item, detail=True):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    conflicts = item.get("conflict_summaries") if isinstance(item.get("conflict_summaries"), list) else []
    missing = item.get("missing_evidence") if isinstance(item.get("missing_evidence"), list) else []
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "plan_source_label": item.get("plan_source_label") or "",
        "plan_reason": short_text(item.get("plan_reason"), 120 if detail else 70),
        "latest_price": item.get("latest_price"),
        "position": item.get("position"),
        "available_position": item.get("available_position"),
        "levels": "buy {}/{} / take {}/{} / risk {}/{}".format(
            item.get("buy_price") or "--",
            item.get("buy_shares") or "--",
            item.get("profit_take_price") or "--",
            item.get("profit_take_shares") or "--",
            item.get("risk_price") or "--",
            item.get("risk_shares") or "--",
        ),
        "candidate_score": item.get("candidate_score"),
        "buy_allocation_eligible": bool(item.get("buy_allocation_eligible")),
        "memory": "adj {:+.0f}; {}".format(
            number_or_zero(item.get("memory_rank_adjustment")),
            short_text(item.get("memory_rank_reason"), 55),
        ).strip(),
        "preselection": "score {} conf {} adj {:+.0f} support {} conflict {} review {} missing {} adaptive {}; {}".format(
            item.get("preselection_evidence_score") if item.get("preselection_evidence_score") is not None else "--",
            item.get("preselection_evidence_confidence") or "--",
            number_or_zero(item.get("preselection_rank_adjustment")),
            item.get("preselection_supported_count") or 0,
            item.get("preselection_conflict_count") or 0,
            item.get("preselection_needs_review_count") or 0,
            item.get("preselection_missing_count") or 0,
            item.get("preselection_adaptive_review_count") or item.get("adaptive_review_count") or 0,
            short_text(item.get("preselection_evidence_summary"), 80 if detail else 45),
        ),
        "evidence": "score {} conf {}; conflicts {}; missing {}; {}".format(
            item.get("evidence_score") if item.get("evidence_score") is not None else "--",
            item.get("evidence_confidence") or "--",
            "；".join(short_text(value, 42) for value in conflicts[:(2 if detail else 1)]),
            "；".join(short_text(value, 32) for value in missing[:(3 if detail else 1)]),
            short_text(item.get("evidence_summary"), 70 if detail else 40),
        ),
        "evidence_priority_status": item.get("evidence_priority_status") or {},
        "pairwise_cross_evidence_matrix": compact_pairwise_cross_evidence_matrix(
            item.get("pairwise_cross_evidence_matrix"),
            limit=6 if detail else 4,
        ),
        "cross_evidence_blocker": compact_cross_evidence_blocker_row(
            item.get("cross_evidence_blocker"),
            pair_limit=4 if detail else 2,
            action_limit=3 if detail else 1,
        ),
        "primary_action": item.get("primary_action") or "",
        "adaptive_review": compact_adaptive_review_for_brief(item, detail=detail),
        "scenario": compact_item_scenario_text(item),
    }


def compact_adaptive_review_for_brief(item, detail=True):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    queue = item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else []
    limit = 4 if detail else 2
    values = []
    for row in queue[:limit]:
        if not isinstance(row, dict):
            continue
        values.append({
            "title": short_text(row.get("title") or row.get("key"), 45 if detail else 28),
            "why": short_text(row.get("why"), 70 if detail else 38),
            "ai_question": short_text(row.get("ai_question"), 70 if detail else 38),
        })
    return {
        "count": item.get("adaptive_review_count") or len(queue),
        "summary": short_text(item.get("adaptive_review_summary"), 100 if detail else 60),
        "items": values,
    }


def compact_item_scenario_text(item):
    # type: (Dict[str, Any]) -> str
    scenarios = item.get("scenarios") if isinstance(item.get("scenarios"), list) else []
    if not scenarios:
        return ""
    scenario = scenarios[0]
    if not isinstance(scenario, dict):
        return ""
    return "{}: {} / {}".format(
        scenario.get("label") or "",
        short_text(scenario.get("trigger"), 45),
        short_text(scenario.get("manual_review_action"), 45),
    )


def compact_section_for_ai(section):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    title = section.get("title") or ""
    items = section.get("items") if isinstance(section.get("items"), list) else []
    limit = 1 if "持仓计划" in title else 3
    return {
        "title": title,
        "item_count": len(items),
        "items": [short_text(item, 120) for item in items[:limit]],
    }


def build_source_status(stocks, quotes, research_status, candidates, external_notes, holding_plan_summary):
    # type: (List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    quote_codes = [code for code, quote in quotes.items() if quote and quote.get("latest_price")]
    research_notes = external_notes.get("research_notes") if isinstance(external_notes.get("research_notes"), dict) else {}
    research_note_counts = research_notes.get("counts") if isinstance(research_notes.get("counts"), dict) else {}
    research_note_metadata = research_notes.get("metadata") if isinstance(research_notes.get("metadata"), dict) else {}
    activity_report = holding_plan_summary.get("activity_evidence_report") if isinstance(holding_plan_summary.get("activity_evidence_report"), dict) else {}
    activity_counts = activity_report.get("counts") if isinstance(activity_report.get("counts"), dict) else {}
    holdings_snapshot_context = holding_plan_summary.get("holdings_snapshot_context") if isinstance(holding_plan_summary.get("holdings_snapshot_context"), dict) else {}
    counts = {
        "watchlist_count": len(stocks),
        "quote_snapshot_count": len(quote_codes),
        "candidate_count": len(candidates),
        "stock_universe_count": int(research_status.get("stock_count") or 0),
        "daily_bars_count": int(research_status.get("daily_bars_count") or 0),
        "external_us_market_count": external_note_count(external_notes, "us_market"),
        "external_sector_count": external_note_count(external_notes, "sectors"),
        "external_company_count": external_note_count(external_notes, "companies"),
        "external_risk_count": external_note_count(external_notes, "risks"),
        "holding_plan_item_count": int(holding_plan_summary.get("item_count") or 0),
        "holding_plan_core_count": int(holding_plan_summary.get("core_count") or 0),
        "holding_plan_scenario_count": int(holding_plan_summary.get("scenario_count") or 0),
        "holding_plan_conflict_count": int(holding_plan_summary.get("conflict_count") or 0),
        "holding_plan_evidence_rank_adjustment_count": int(holding_plan_summary.get("evidence_rank_adjustment_count") or 0),
        "holding_plan_automatic_subtraction_count": int(holding_plan_summary.get("excluded_count") or 0),
        "holding_plan_market_benchmark_available": 1 if holding_plan_summary.get("market_benchmark_available") else 0,
        "holding_plan_market_benchmark_sample_count": int(holding_plan_summary.get("market_benchmark_sample_code_count") or 0),
        "holding_plan_holdings_snapshot_available": 1 if holdings_snapshot_context.get("available") else 0,
        "holding_plan_holdings_snapshot_valid": 1 if holdings_snapshot_context.get("valid") else 0,
        "holding_plan_activity_row_count": int(activity_counts.get("row_count") or 0),
        "holding_plan_activity_missing_count": int(activity_counts.get("missing_count") or 0),
        "holding_plan_activity_recommended_missing_count": int(activity_counts.get("recommended_missing_count") or 0),
        "holding_plan_activity_current_supported_count": int(activity_counts.get("current_day_supported_count") or 0),
        "holding_plan_activity_date_matched_archive_supported_count": int(activity_counts.get("date_matched_archive_supported_count") or 0),
        "research_notes_item_count": int(research_note_counts.get("items") or 0),
        "research_notes_company_count": int(research_note_counts.get("company") or 0),
        "research_notes_sector_count": int(research_note_counts.get("sector") or 0),
        "research_notes_macro_count": int(research_note_counts.get("macro") or 0),
        "research_notes_risk_count": int(research_note_counts.get("risk") or 0),
        "research_notes_review_status": research_note_metadata.get("review_status") or "",
        "research_notes_ai_review_status": research_note_metadata.get("ai_review_status") or "",
        "research_notes_ai_review_report": research_note_metadata.get("ai_review_report") or "",
        "research_notes_not_final_truth": bool(research_note_metadata.get("not_final_truth")),
    }
    missing = []
    if counts["quote_snapshot_count"] <= 0:
        missing.append("缺少 QMT 快照或非交易时段价格快照")
    if counts["candidate_count"] <= 0:
        missing.append("缺少最新候选清单")
    if counts["daily_bars_count"] <= 0:
        missing.append("缺少本地历史日线")
    if counts["external_us_market_count"] <= 0:
        missing.append("缺少国际/美股市场线索")
    if counts["external_sector_count"] <= 0:
        missing.append("缺少行业线索或行业指数对照")
    if counts["external_company_count"] <= 0:
        missing.append("缺少公司公告/业绩/事件线索")
    if counts["external_risk_count"] <= 0:
        missing.append("缺少显式风险线索")
    if counts["research_notes_item_count"] <= 0:
        missing.append("缺少结构化本地研究笔记（公司/行业/宏观/风险）")
    if counts["research_notes_item_count"] > 0 and not (
        counts.get("research_notes_review_status") == "ai_reviewed_research_source"
        and counts.get("research_notes_ai_review_status") == "ok"
    ):
        missing.append("structured research notes are not AI-reviewed yet; RSS digest remains unverified research context")
    if not holding_plan_summary.get("available"):
        missing.append("缺少冻结持仓计划，盘前简报无法列出当天点位和做T/补仓/风控情景")
    elif not holding_plan_summary.get("official_manual_reference"):
        if str(holding_plan_summary.get("ai_status") or "") == "ok":
            missing.append("冻结持仓计划已通过 AI 复核，但仍是本地参考草稿；当前持仓/现金/可用数量质量未通过前，不能作为正式账户计划")
        else:
            missing.append("冻结持仓计划尚未通过 AI 复核，点位和情景仍是本地草稿")
    if holding_plan_summary.get("available") and not holdings_snapshot_context.get("available"):
        missing.append("Frozen holding plan holdings/cash snapshot is not usable; cash, sellable shares, cost changes, and inferred activity must be treated as evidence gaps.")
    if counts["holding_plan_activity_missing_count"] > 0:
        missing.append("冻结持仓计划委托/成交证据报告仍有 {} 行缺口，其中推荐持仓缺口 {} 行；缺口不能解释为没有委托或成交".format(
            counts["holding_plan_activity_missing_count"],
            counts["holding_plan_activity_recommended_missing_count"],
        ))
    return {
        "counts": counts,
        "quote_codes": quote_codes[:40],
        "holding_plan": holding_plan_summary,
        "missing_evidence": missing,
        "coverage_label": "证据较完整" if not missing else "存在证据缺口",
        "ai_questions": [
            "今天候选/持仓是否有公司事件与价格走势不一致的地方？",
            "行业线索和个股趋势是否互相确认，还是只是单股技术形态？",
            "国际市场或风险新闻是否需要降低仓位计划优先级？",
            "哪些证据缺口必须在持仓计划冻结前补齐？",
            "冻结计划中的买入/止盈/风控点位和做T/补仓情景是否被多因素证据支持？",
        ],
    }


def external_note_count(external_notes, key):
    # type: (Dict[str, Any], str) -> int
    value = external_notes.get(key) if isinstance(external_notes, dict) else None
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str) and value.strip():
        return 1
    return 0


def load_holding_plan(path, holding_plan_dir, target_date):
    # type: (str, str, str) -> Dict[str, Any]
    source = Path(path) if path else Path(holding_plan_dir) / "{}.json".format(target_date)
    if not source.exists():
        return {}
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(data, dict):
        data["_source_path"] = str(source)
        return data
    return {}


def summarize_holding_plan_for_brief(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(plan, dict) or not plan:
        return {"available": False}
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    cross_evidence_blocker_report = plan.get("cross_evidence_blocker_report") if isinstance(plan.get("cross_evidence_blocker_report"), dict) else load_cross_evidence_blocker_report()
    items = attach_cross_evidence_blockers_to_items(items, cross_evidence_blocker_report)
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
    blocker_summary = cross_evidence_blocker_compact.get("summary") if isinstance(cross_evidence_blocker_compact.get("summary"), dict) else {}
    review_queue_summary = cross_evidence_review_queue.get("summary") if isinstance(cross_evidence_review_queue.get("summary"), dict) else {}
    compact_items = [compact_holding_plan_item_for_brief(item) for item in items[:15] if isinstance(item, dict)]
    core_items = [item for item in compact_items if item.get("plan_core")]
    scenario_count = sum(int(item.get("scenario_count") or 0) for item in compact_items)
    conflict_count = sum(int(item.get("conflict_count") or 0) for item in compact_items)
    missing_count = sum(int(item.get("missing_evidence_count") or 0) for item in compact_items)
    adaptive_review_count = sum(int(item.get("adaptive_review_count") or 0) for item in compact_items)
    summary = plan.get("summary") if isinstance(plan.get("summary"), dict) else {}
    holdings_snapshot_context = build_holdings_snapshot_context(summary, plan.get("holdings_snapshot_context"))
    research_gap_context = plan.get("research_gap_work_queue") if isinstance(plan.get("research_gap_work_queue"), dict) else {}
    activity_evidence_context = plan.get("activity_evidence_report") if isinstance(plan.get("activity_evidence_report"), dict) else {}
    historical_activity_contract_report = compact_historical_activity_contract_report_for_ai(
        plan.get("historical_activity_contract_report")
        if isinstance(plan.get("historical_activity_contract_report"), dict)
        else load_historical_activity_contract_report()
    )
    return {
        "available": True,
        "source_path": plan.get("_source_path") or "",
        "trading_date": plan.get("trading_date") or "",
        "generated_at": plan.get("generated_at") or "",
        "decision_status": plan.get("decision_status") or "",
        "decision_status_label": plan.get("decision_status_label") or "",
        "official_manual_reference": bool(plan.get("official_manual_reference")),
        "ai_status": (plan.get("ai_review") or {}).get("status") if isinstance(plan.get("ai_review"), dict) else "",
        "official_reference_policy": plan.get("official_reference_policy") or "",
        "holdings_snapshot_context": holdings_snapshot_context,
        "holding_snapshot_quality_version": holdings_snapshot_context.get("version") or "",
        "holding_snapshot_available": bool(holdings_snapshot_context.get("available")),
        "holding_snapshot_reported_available": bool(holdings_snapshot_context.get("reported_available")),
        "holding_snapshot_valid": bool(holdings_snapshot_context.get("valid")),
        "holding_snapshot_quality": holdings_snapshot_context.get("quality") or "",
        "holding_snapshot_status": holdings_snapshot_context.get("status") or "",
        "holding_snapshot_message": holdings_snapshot_context.get("message") or "",
        "item_count": len(compact_items),
        "core_count": len(core_items),
        "extended_count": max(0, len(compact_items) - len(core_items)),
        "scenario_count": scenario_count,
        "conflict_count": conflict_count,
        "missing_evidence_count": missing_count,
        "source_total": summary.get("source_total"),
        "excluded_count": summary.get("overflow_count"),
        "recommended_holding_target": summary.get("core_target"),
        "review_row_limit": summary.get("max_items"),
        "seat_policy": summary.get("seat_policy") or "",
        "sample_pool_policy": summary.get("sample_pool_policy") or "",
        "daily_rebalance_policy": summary.get("daily_rebalance_policy") or "",
        "selection_policy": summary.get("selection_policy") or "",
        "subtraction_policy": summary.get("subtraction_policy") or "",
        "buy_allocation_policy": summary.get("buy_allocation_policy") or "",
        "evidence_rank_policy": summary.get("evidence_rank_policy") or "",
        "evidence_rank_adjustment_count": summary.get("evidence_rank_adjustment_count"),
        "evidence_rank_positive_count": summary.get("evidence_rank_positive_count"),
        "evidence_rank_negative_count": summary.get("evidence_rank_negative_count"),
        "evidence_rank_conflict_count": summary.get("evidence_rank_conflict_count"),
        "evidence_rank_missing_count": summary.get("evidence_rank_missing_count"),
        "adaptive_review_total": summary.get("adaptive_review_total") or adaptive_review_count,
        "adaptive_review_policy": summary.get("adaptive_review_policy") or "",
        "activity_archive_snapshot_count": summary.get("activity_archive_snapshot_count"),
        "activity_distinct_archive_days": summary.get("activity_distinct_archive_days"),
        "activity_min_distinct_archive_days_required": summary.get("activity_min_distinct_archive_days_required"),
        "activity_archive_policy_ready": bool(summary.get("activity_archive_policy_ready")),
        "activity_archive_day_sample": summary.get("activity_archive_day_sample") if isinstance(summary.get("activity_archive_day_sample"), list) else [],
        "activity_historical_code_count": summary.get("activity_historical_code_count"),
        "activity_archive_index_available": bool(summary.get("activity_archive_index_available")),
        "activity_archive_index_path": summary.get("activity_archive_index_path") or "",
        "activity_archive_index_generated_at": summary.get("activity_archive_index_generated_at") or "",
        "activity_archive_index_archive_count": summary.get("activity_archive_index_archive_count"),
        "activity_archive_index_distinct_days": summary.get("activity_archive_index_distinct_days"),
        "activity_archive_index_required_days": summary.get("activity_archive_index_required_days"),
        "activity_archive_index_code_count": summary.get("activity_archive_index_code_count"),
        "activity_archive_index_order_count": summary.get("activity_archive_index_order_count"),
        "activity_archive_index_trade_count": summary.get("activity_archive_index_trade_count"),
        "activity_archive_index_policy_ready": bool(summary.get("activity_archive_index_policy_ready")),
        "activity_archive_index_day_sample": summary.get("activity_archive_index_day_sample") if isinstance(summary.get("activity_archive_index_day_sample"), list) else [],
        "activity_archive_index_empty_is_not_no_activity": bool(summary.get("activity_archive_index_empty_is_not_no_activity", True)),
        "activity_archive_index_missing_is_evidence_gap": bool(summary.get("activity_archive_index_missing_is_evidence_gap", True)),
        "activity_evidence_status": summary.get("activity_evidence_status") or "",
        "activity_evidence_label": summary.get("activity_evidence_label") or "",
        "activity_evidence_message": summary.get("activity_evidence_message") or "",
        "activity_snapshot_date": summary.get("activity_snapshot_date") or "",
        "activity_snapshot_code_count": summary.get("activity_snapshot_code_count") or 0,
        "activity_evidence_code_count": summary.get("activity_evidence_code_count"),
        "cross_evidence_blocker_report": cross_evidence_blocker_compact,
        "cross_evidence_blocker_report_available": bool(cross_evidence_blocker_compact.get("available")),
        "cross_evidence_blocker_rows_with_unresolved": blocker_summary.get("rows_with_unresolved") or 0,
        "cross_evidence_blocker_missing_pair_count": blocker_summary.get("missing_pair_count") or 0,
        "cross_evidence_blocker_needs_ai_review_pair_count": blocker_summary.get("needs_ai_review_pair_count") or 0,
        "cross_evidence_blocker_activity_rows": blocker_summary.get("activity_blocker_rows") or 0,
        "cross_evidence_blocker_learning_rows": blocker_summary.get("learning_blocker_rows") or 0,
        "cross_evidence_review_queue": cross_evidence_review_queue,
        "cross_evidence_review_queue_available": bool(cross_evidence_review_queue.get("available")),
        "cross_evidence_review_queue_item_count": review_queue_summary.get("queue_item_count") or 0,
        "cross_evidence_review_queue_unresolved_rows": review_queue_summary.get("rows_with_unresolved") or 0,
        "cross_evidence_review_queue_before_open_count": review_queue_summary.get("before_open_queue_count") or 0,
        "cross_evidence_review_queue_qmt_postmarket_count": review_queue_summary.get("postmarket_or_qmt_queue_count") or 0,
        "market_benchmark_available": bool(summary.get("market_benchmark_available")),
        "activity_refresh_status": summary.get("activity_refresh_status") or "",
        "activity_refresh_timestamp": summary.get("activity_refresh_timestamp") or "",
        "activity_refresh_message": summary.get("activity_refresh_message") or "",
        "activity_refresh_details": summary.get("activity_refresh_details") if isinstance(summary.get("activity_refresh_details"), dict) else {},
        "market_benchmark_source": summary.get("market_benchmark_source") or "",
        "market_benchmark_latest_trade_date": summary.get("market_benchmark_latest_trade_date") or "",
        "market_benchmark_sample_code_count": summary.get("market_benchmark_sample_code_count") or 0,
        "market_benchmark_pct_5d_median": summary.get("market_benchmark_pct_5d_median"),
        "market_benchmark_pct_20d_median": summary.get("market_benchmark_pct_20d_median"),
        "market_benchmark_pct_60d_median": summary.get("market_benchmark_pct_60d_median"),
        "market_benchmark_pct_20d_positive_ratio": summary.get("market_benchmark_pct_20d_positive_ratio"),
        "market_benchmark_policy": summary.get("market_benchmark_policy") or "",
        "research_gap_work_queue": compact_research_gap_context_for_ai(research_gap_context),
        "activity_evidence_report": compact_activity_evidence_context_for_ai(activity_evidence_context),
        "historical_activity_contract_report": historical_activity_contract_report,
        "items": compact_items,
    }


def compact_holding_plan_item_for_brief(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
    cross_checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    conflict_checks = [
        check for check in cross_checks
        if isinstance(check, dict) and str(check.get("status") or "") in ("conflict", "needs_ai_review")
    ]
    missing = evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else []
    adaptive_queue = item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else []
    if not adaptive_queue and isinstance(evidence.get("adaptive_review_queue"), list):
        adaptive_queue = evidence.get("adaptive_review_queue")
    decision_basis_chain = (
        item.get("decision_basis_chain")
        if isinstance(item.get("decision_basis_chain"), dict)
        else build_decision_basis_chain(item)
    )
    scenarios = []
    for scenario_item in (scenario.get("scenarios") or [])[:3]:
        if not isinstance(scenario_item, dict):
            continue
        scenarios.append({
            "key": scenario_item.get("key") or "",
            "label": scenario_item.get("label") or "",
            "action_type": scenario_item.get("action_type") or "",
            "trigger": scenario_item.get("trigger") or "",
            "manual_review_action": scenario_item.get("manual_review_action") or "",
            "success_review": scenario_item.get("success_review") or "",
            "failure_review": scenario_item.get("failure_review") or "",
            "prerequisites": [short_text(value, 80) for value in (scenario_item.get("prerequisites") or [])[:4]],
            "invalid_if": [short_text(value, 80) for value in (scenario_item.get("invalid_if") or [])[:4]],
            "postmarket_evidence_checks": [short_text(value, 80) for value in (scenario_item.get("postmarket_evidence_checks") or [])[:5]],
            "point_basis_ref": compact_scenario_point_ref_for_brief(scenario_item.get("point_basis_ref")),
            "outcome_branch_version": scenario_item.get("outcome_branch_version") or "",
            "outcome_branches": compact_scenario_outcome_branches(scenario_item.get("outcome_branches")),
            "learning_rule": short_text(scenario_item.get("learning_rule"), 120),
        })
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "plan_core_score": item.get("plan_core_score"),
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
        "point_basis": compact_point_basis_for_brief(point_basis),
        "decision_basis_chain": decision_basis_chain,
        "evidence_priority_status": build_evidence_priority_status(evidence, point_basis, limit=6),
        "pairwise_cross_evidence_matrix": compact_pairwise_cross_evidence_matrix(
            item.get("pairwise_cross_evidence_matrix")
            or evidence.get("pairwise_cross_evidence_matrix")
            or build_pairwise_cross_evidence_matrix(evidence),
            limit=6,
        ),
        "activity_review": compact_activity_review_for_brief(item.get("activity_review")),
        "cross_evidence_blocker": compact_cross_evidence_blocker_row(item.get("cross_evidence_blocker")),
        "candidate_score": item.get("candidate_score"),
        "buy_allocation_eligible": bool(item.get("buy_allocation_eligible")),
        "memory_rank_adjustment": item.get("memory_rank_adjustment"),
        "memory_rank_reason": item.get("memory_rank_reason") or "",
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
        "primary_action": scenario.get("primary_action") or "",
        "scenario_contract_version": scenario.get("scenario_contract_version") or "",
        "scenario_review_policy": scenario.get("scenario_review_policy") or "",
        "postmarket_review_required": bool(scenario.get("postmarket_review_required")),
        "official_learning_requires_ai": bool(scenario.get("official_learning_requires_ai")),
        "scenarios": scenarios,
        "scenario_count": len(scenarios),
        "evidence_score": evidence.get("score"),
        "evidence_confidence": evidence.get("confidence"),
        "evidence_summary": evidence.get("rationale_summary") or "",
        "conflict_count": len(conflict_checks),
        "conflict_summaries": [compact_cross_check_text(check) for check in conflict_checks[:4]],
        "missing_evidence_count": len(missing),
        "missing_evidence": [str(value) for value in missing[:5]],
    }


def compact_scenario_point_ref_for_brief(point_ref):
    # type: (Any) -> Dict[str, Any]
    data = point_ref if isinstance(point_ref, dict) else {}
    if not data:
        return {}
    return {
        "side": data.get("side") or "",
        "basis_status": data.get("basis_status") or "",
        "basis_level": data.get("basis_level"),
        "basis_shares": data.get("basis_shares") or 0,
        "basis_reason": short_text(data.get("basis_reason"), 70),
        "activity_status": data.get("activity_status") or "",
        "missing_cross_checks": [short_text(value, 40) for value in (data.get("missing_cross_checks") or [])[:2]],
        "postmarket_review_focus_items": [
            short_text(value, 45)
            for value in (data.get("postmarket_review_focus_items") or [])[:3]
        ],
    }


def compact_point_basis_for_brief(point_basis):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(point_basis, dict):
        return {}
    sides = {}
    for key in ("buy", "sell", "risk"):
        side = point_basis.get(key) if isinstance(point_basis.get(key), dict) else {}
        if not side:
            continue
        sides[key] = {
            "status": side.get("status") or "",
            "level": side.get("level"),
            "shares": side.get("shares") or 0,
            "invalid_if": [short_text(item, 45) for item in (side.get("invalid_if") or [])[:2]],
            "postmarket_review_focus": short_text(side.get("postmarket_review_focus"), 70),
            "postmarket_review_focus_items": [
                short_text(item, 55)
                for item in (side.get("postmarket_review_focus_items") or [])[:3]
            ],
        }
    return {
        "version": point_basis.get("version") or "",
        "summary": short_text(point_basis.get("summary"), 100),
        "activity_status": point_basis.get("activity_status") or "",
        "evidence_point_adjustment": compact_evidence_point_adjustment_for_brief(
            point_basis.get("evidence_point_adjustment"),
        ),
        "risk_flags": [short_text(item, 60) for item in (point_basis.get("risk_flags") or [])[:3]],
        "missing_cross_checks": [short_text(item, 45) for item in (point_basis.get("missing_cross_checks") or [])[:3]],
        "extra_context_check_required": bool(point_basis.get("extra_context_check_required")),
        "sides": sides,
    }


def compact_evidence_point_adjustment_for_brief(adjustment):
    # type: (Any) -> Dict[str, Any]
    data = adjustment if isinstance(adjustment, dict) else {}
    return {
        "version": data.get("version") or "",
        "applied": bool(data.get("applied")),
        "applied_actions": [short_text(item, 45) for item in (data.get("applied_actions") or [])[:3]],
        "buy_size_multiplier": data.get("buy_size_multiplier"),
        "buy_extra_pullback_pct": data.get("buy_extra_pullback_pct"),
        "sell_cap_above_price_pct": data.get("sell_cap_above_price_pct"),
        "risk_tighten_below_price_pct": data.get("risk_tighten_below_price_pct"),
        "evidence_gaps": [short_text(item, 45) for item in (data.get("evidence_gaps") or [])[:3]],
        "reason_summary": short_text(data.get("reason_summary"), 90),
        "manual_only": True,
        "broker_instruction": False,
    }


def compact_activity_review_for_brief(activity_review):
    # type: (Any) -> Dict[str, Any]
    data = activity_review if isinstance(activity_review, dict) else {}
    if not data:
        return {}
    return {
        "status": data.get("status") or "",
        "label": short_text(data.get("label"), 50),
        "finding": short_text(data.get("finding"), 90),
        "decision_impact": short_text(data.get("decision_impact"), 120),
        "matched": bool(data.get("matched")),
        "fresh": bool(data.get("fresh")),
        "order_count": data.get("order_count") or 0,
        "trade_count": data.get("trade_count") or 0,
        "active_or_unfilled_order_count": data.get("active_or_unfilled_order_count") or 0,
        "cancelled_order_count": data.get("cancelled_order_count") or 0,
        "failed_order_count": data.get("failed_order_count") or 0,
        "historical_snapshot_count": data.get("historical_snapshot_count") or 0,
        "matches": [short_text(item, 70) for item in (data.get("matches") or [])[:3]],
    }


def compact_cross_check_text(check):
    # type: (Dict[str, Any]) -> str
    label = check.get("label") or check.get("key") or "交叉证据"
    status = check.get("status") or "missing"
    finding = check.get("finding") or check.get("message") or ""
    return "{}={} {}".format(label, status, finding).strip()


def compact_adaptive_queue(queue, limit):
    # type: (Any, int) -> List[Dict[str, Any]]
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


def build_holding_plan_section(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = summarize_holding_plan_for_brief(plan)
    if not summary.get("available"):
        return {
            "title": "今日持仓计划与情景点位",
            "items": [
                "尚未读取冻结持仓计划；本简报只能作为研究/新闻摘要，无法给出当天买入、止盈、风控、做T或补仓情景。",
                "正式流程应先冻结 `reports/holding_plan/YYYY-MM-DD.json`，再生成包含点位和情景的最终盘前简报。",
            ],
        }
    holdings_snapshot_context = summary.get("holdings_snapshot_context") if isinstance(summary.get("holdings_snapshot_context"), dict) else {}
    items = [
        "冻结计划状态：{}；正式人工参考：{}；AI：{}；来源：{}".format(
            summary.get("decision_status_label") or summary.get("decision_status") or "--",
            "是" if summary.get("official_manual_reference") else "否",
            summary.get("ai_status") or "unknown",
            summary.get("source_path") or "--",
        ),
        "计划行数：{}，推荐持仓：{}，扩展复核：{}，情景：{}，证据冲突/待审：{}，证据缺口：{}。".format(
            summary.get("item_count", 0),
            summary.get("core_count", 0),
            summary.get("extended_count", 0),
            summary.get("scenario_count", 0),
            summary.get("conflict_count", 0),
            summary.get("missing_evidence_count", 0),
        ),
        "席位规则：推荐持仓目标 {} 行以内，总复核上限 {} 行；自动减法剔除 {} 个样本。".format(
            summary.get("recommended_holding_target") or "--",
            summary.get("review_row_limit") or "--",
            summary.get("excluded_count") or 0,
        ),
        "证据预审：排序修正 {} 项，上调 {}，下调 {}，冲突 {}，缺口 {}，自适应复核 {}；观察池不是推荐仓位来源。".format(
            summary.get("evidence_rank_adjustment_count") or 0,
            summary.get("evidence_rank_positive_count") or 0,
            summary.get("evidence_rank_negative_count") or 0,
            summary.get("evidence_rank_conflict_count") or 0,
            summary.get("evidence_rank_missing_count") or 0,
            summary.get("adaptive_review_total") or 0,
        ),
        "宽基市场对照：{}，样本 {} 只，最新日期 {}，20日中位 {}%，20日上涨占比 {}%；{}".format(
            "已读取" if summary.get("market_benchmark_available") else "缺失",
            summary.get("market_benchmark_sample_code_count") or 0,
            summary.get("market_benchmark_latest_trade_date") or "--",
            summary.get("market_benchmark_pct_20d_median") if summary.get("market_benchmark_pct_20d_median") is not None else "--",
            summary.get("market_benchmark_pct_20d_positive_ratio") if summary.get("market_benchmark_pct_20d_positive_ratio") is not None else "--",
            summary.get("market_benchmark_policy") or "行业/大盘对照会保留为证据缺口。",
        ),
    ]
    items.append("Holdings snapshot quality: available {}; reported_available {}; valid {}; usable {}; quality {}; status {}; message {}.".format(
        holdings_snapshot_context.get("available"),
        holdings_snapshot_context.get("reported_available"),
        holdings_snapshot_context.get("valid"),
        holdings_snapshot_context.get("usable_for_constraints"),
        holdings_snapshot_context.get("quality") or "--",
        holdings_snapshot_context.get("status") or "--",
        holdings_snapshot_context.get("message") or "--",
    ))
    if holdings_snapshot_context.get("latest_valid_reference_snapshot_available"):
        items.append("Latest valid holdings reference: date {}; age_days {}; positions {}; total_asset {}; cash {}; usable_for_current_constraints {}; policy {}.".format(
            holdings_snapshot_context.get("latest_valid_reference_snapshot_date") or "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") if holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_position_count") or 0,
            holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") if holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") if holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") is not None else "--",
            holdings_snapshot_context.get("reference_snapshot_usable_for_current_constraints"),
            holdings_snapshot_context.get("latest_valid_reference_snapshot_policy") or "--",
        ))
    items.append("Cross-evidence blockers: {}; unresolved rows {}; missing pairs {}; needs AI review {}; activity rows {}; learning rows {}.".format(
        "available" if summary.get("cross_evidence_blocker_report_available") else "missing",
        summary.get("cross_evidence_blocker_rows_with_unresolved") or 0,
        summary.get("cross_evidence_blocker_missing_pair_count") or 0,
        summary.get("cross_evidence_blocker_needs_ai_review_pair_count") or 0,
        summary.get("cross_evidence_blocker_activity_rows") or 0,
        summary.get("cross_evidence_blocker_learning_rows") or 0,
    ))
    if summary.get("sample_pool_policy"):
        items.append("样本池边界：{}".format(summary.get("sample_pool_policy")))
    if summary.get("daily_rebalance_policy"):
        items.append("每日更新/减法：{}".format(summary.get("daily_rebalance_policy")))
    for item in summary.get("items") or []:
        if not item.get("plan_core") and len(items) >= 10:
            continue
        items.append(format_holding_plan_item_line(item))
        decision_chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
        if decision_chain.get("summary"):
            items.append("  - Decision basis chain: {}".format(short_text(decision_chain.get("summary"), 420)))
        blocker = item.get("cross_evidence_blocker") if isinstance(item.get("cross_evidence_blocker"), dict) else {}
        if blocker:
            pair_keys = [
                str(pair.get("key") or "")
                for pair in (blocker.get("unresolved_pairs") or [])[:3]
                if isinstance(pair, dict) and pair.get("key")
            ]
            items.append("  - Cross-evidence blockers: {} unresolved; {}".format(
                blocker.get("unresolved_pair_count") or 0,
                ", ".join(pair_keys) or blocker.get("summary") or "--",
            ))
        for scenario in item.get("scenarios") or []:
            items.append("  - {}：{}；{}".format(
                scenario.get("label") or "情景",
                scenario.get("trigger") or "--",
                scenario.get("manual_review_action") or "--",
            ))
            items.append("    - 成功/失败复盘：{} / {}".format(
                scenario.get("success_review") or "--",
                scenario.get("failure_review") or "--",
            ))
            if scenario.get("prerequisites") or scenario.get("invalid_if"):
                items.append("    - 前提/失效：{} / {}".format(
                    "；".join(scenario.get("prerequisites") or []) or "--",
                    "；".join(scenario.get("invalid_if") or []) or "--",
                ))
            point_ref = scenario.get("point_basis_ref") if isinstance(scenario.get("point_basis_ref"), dict) else {}
            focus_items = point_ref.get("postmarket_review_focus_items") if isinstance(point_ref.get("postmarket_review_focus_items"), list) else []
            if focus_items:
                items.append("    - Postmarket point-basis focus: {}".format("; ".join(str(value) for value in focus_items[:3])))
            outcome = scenario.get("outcome_branches") if isinstance(scenario.get("outcome_branches"), dict) else {}
            branches = outcome.get("branches") if isinstance(outcome.get("branches"), list) else []
            if branches:
                branch_text = []
                for branch in branches[:4]:
                    if isinstance(branch, dict):
                        branch_text.append("{}: {}".format(branch.get("key") or "--", branch.get("label") or "--"))
                if branch_text:
                    items.append("    - Outcome branches: {}".format("; ".join(branch_text)))
            if scenario.get("postmarket_evidence_checks"):
                items.append("    - 盘后核验：{}".format("；".join((scenario.get("postmarket_evidence_checks") or [])[:4])))
        for conflict in item.get("conflict_summaries") or []:
            items.append("  - 证据待审/冲突：{}".format(conflict))
        if item.get("missing_evidence"):
            items.append("  - 待补证据：{}".format("；".join(item.get("missing_evidence") or [])))
        if item.get("adaptive_review_summary"):
            items.append("  - 自适应复核：{}".format(item.get("adaptive_review_summary")))
    items.append("以上点位和情景只用于人工复核、日内提醒和盘后复盘，不是交易指令，不会自动下单。")
    return {"title": "今日持仓计划与情景点位", "items": items}


def build_activity_evidence_report_section(holding_plan_summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    context = holding_plan_summary.get("activity_evidence_report") if isinstance(holding_plan_summary.get("activity_evidence_report"), dict) else {}
    counts = context.get("counts") if isinstance(context.get("counts"), dict) else {}
    refresh = context.get("last_refresh") if isinstance(context.get("last_refresh"), dict) else {}
    failure = context.get("failure_diagnostic") if isinstance(context.get("failure_diagnostic"), dict) else {}
    rows = context.get("rows") if isinstance(context.get("rows"), list) else []
    if not context:
        return {
            "title": "委托/成交证据报告",
            "items": ["未读取到委托/成交证据覆盖报告；不能把缺失解释为没有委托或成交。"],
        }
    items = [
        "覆盖 {} 行，缺口 {} 行，推荐持仓缺口 {} 行；当前日支持 {} 行，同日归档支持 {} 行，最近刷新状态 {}。".format(
            counts.get("row_count") or 0,
            counts.get("missing_count") or 0,
            counts.get("recommended_missing_count") or 0,
            counts.get("current_day_supported_count") or 0,
            counts.get("date_matched_archive_supported_count") or 0,
            refresh.get("status") or "--",
        ),
        "刷新状态文件只是诊断，不是委托/成交证据；timeout/failed/missing 不能解释为没有委托或没有成交。",
    ]
    if failure:
        items.append("Activity failure diagnostic: status={} audit_status={} message={} next_probe={}".format(
            failure.get("status") or "--",
            failure.get("audit_status") or "--",
            failure.get("message") or "--",
            failure.get("next_probe_command") or "--",
        ))
        runtime = failure.get("qmt_runtime_status") if isinstance(failure.get("qmt_runtime_status"), dict) else {}
        if runtime:
            items.append("QMT runtime diagnostic: hint={} component_hint={} summary={} miniquote={} XtMiniQmt={} minibroker={} minibroker_file={} BrokerProxy_file={} quote_port_58610={} full_client_port_58600={}.".format(
                runtime.get("account_activity_service_hint") or "--",
                runtime.get("account_activity_component_hint") or "--",
                runtime.get("summary") or "--",
                runtime.get("miniquote_running"),
                runtime.get("xtmini_running"),
                runtime.get("minibroker_running"),
                runtime.get("minibroker_file_exists"),
                runtime.get("brokerproxy_file_exists"),
                runtime.get("quote_port_58610_open"),
                runtime.get("full_client_port_58600_open"),
            ))
        readiness = failure.get("activity_readiness_gate") if isinstance(failure.get("activity_readiness_gate"), dict) else {}
        if readiness:
            items.append("Activity readiness gate: status={} ready_to_probe={} quote_alive={} minibroker={} minibroker_file={} component_hint={}.".format(
                readiness.get("status") or "--",
                readiness.get("ready_to_probe"),
                readiness.get("quote_runtime_alive"),
                readiness.get("minibroker_running"),
                readiness.get("minibroker_file_exists"),
                readiness.get("account_activity_component_hint") or "--",
            ))
        connection_probe = failure.get("activity_connection_probe") if isinstance(failure.get("activity_connection_probe"), dict) else {}
        if connection_probe:
            safety = connection_probe.get("safety_boundary") if isinstance(connection_probe.get("safety_boundary"), dict) else {}
            items.append("Activity connect-only preflight: status={} connection_ok={} attempts={} not_activity_evidence={}.".format(
                connection_probe.get("status") or "--",
                connection_probe.get("connection_ok"),
                connection_probe.get("attempt_count") or 0,
                safety.get("connection_probe_is_not_activity_evidence"),
            ))
        support = failure.get("broker_support_request") if isinstance(failure.get("broker_support_request"), dict) else {}
        if support:
            questions = support.get("questions") if isinstance(support.get("questions"), list) else []
            items.append("Broker/QMT support request: requested_capability={}; not_requested={}; question_1={}".format(
                support.get("requested_capability") or "--",
                ", ".join([str(item) for item in (support.get("not_requested") or [])[:6]]),
                questions[0] if questions else "--",
            ))
    for row in rows[:8]:
        if not isinstance(row, dict):
            continue
        items.append("#{} {} {}：{} / {}；当日委托{} 成交{}，同日归档委托{} 成交{}，历史委托{} 成交{}。{}".format(
            row.get("plan_rank") or "--",
            row.get("code") or "",
            row.get("name") or "",
            row.get("status") or "",
            row.get("evidence_level") or "",
            row.get("current_day_order_count") or 0,
            row.get("current_day_trade_count") or 0,
            row.get("date_matched_archive_order_count") or 0,
            row.get("date_matched_archive_trade_count") or 0,
            row.get("historical_order_count") or 0,
            row.get("historical_trade_count") or 0,
            row.get("review_note") or "",
        ))
    return {"title": "委托/成交证据报告", "items": items}


def build_research_gap_queue_section(holding_plan_summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    context = holding_plan_summary.get("research_gap_work_queue") if isinstance(holding_plan_summary.get("research_gap_work_queue"), dict) else {}
    queue = context.get("work_queue") if isinstance(context.get("work_queue"), list) else []
    if not queue:
        return {
            "title": "盘前补证队列",
            "items": ["未读取到盘前补证队列；若需要正式 AI 审稿，请先重新冻结持仓计划。"],
        }
    counts = context.get("counts") if isinstance(context.get("counts"), dict) else {}
    items = [
        "原始缺口 {} 条，队列 {} 行；本节只是缺口排队，不是证据。".format(
            counts.get("total") or 0,
            counts.get("work_queue_items") or len(queue),
        )
    ]
    for item in queue[:8]:
        if not isinstance(item, dict):
            continue
        items.append("#{} {} {}：缺口 {}；可补 {}；等待 {}；主要缺口 {}".format(
            item.get("plan_rank") or "--",
            item.get("code") or "",
            item.get("name") or "",
            item.get("todo_count") or 0,
            "；".join(str(value) for value in (item.get("immediate_research_actions") or [])[:2]) or "--",
            "；".join(str(value) for value in (item.get("waiting_on") or [])[:2]) or "--",
            "；".join(str(value) for value in (item.get("top_gaps") or [])[:3]) or "--",
        ))
    items.append("研究类缺口需要核实来源后写入 research_notes.yaml；委托/成交缺口只能等真实 QMT 只读快照/归档；复盘缺口只能等正式 AI 盘后复盘样本。")
    return {"title": "盘前补证队列", "items": items}


def format_holding_plan_item_line(item):
    # type: (Dict[str, Any]) -> str
    tier = "核心" if item.get("plan_core") else "扩展"
    priority_status = item.get("evidence_priority_status") if isinstance(item.get("evidence_priority_status"), dict) else {}
    priority_text = priority_status.get("text") or "--"
    pairwise_text = pairwise_matrix_summary_text(item.get("pairwise_cross_evidence_matrix"))
    return (
        "{} #{} {} {}：现价 {}，持仓 {}/可用 {}；买入观察 {} / {}股；"
        "止盈观察 {} / {}股；风控观察 {} / {}股；主情景 {}；"
        "入选预审 {} / {} / 修正 {:+.0f} / 自适应{}；依据 {} / {} / {}；依据优先级状态 {}；互证矩阵 {}"
    ).format(
        tier,
        item.get("plan_rank") or "--",
        item.get("code") or "",
        item.get("name") or "",
        format_number(item.get("latest_price"), digits=3),
        item.get("position") or 0,
        item.get("available_position") or 0,
        format_number(item.get("buy_price"), digits=3),
        item.get("buy_shares") or "--",
        format_number(item.get("profit_take_price"), digits=3),
        item.get("profit_take_shares") or "--",
        format_number(item.get("risk_price"), digits=3),
        item.get("risk_shares") or "--",
        item.get("primary_action") or "wait_and_review",
        item.get("preselection_evidence_score") if item.get("preselection_evidence_score") is not None else "--",
        item.get("preselection_evidence_confidence") or "--",
        number_or_zero(item.get("preselection_rank_adjustment")),
        item.get("adaptive_review_count") or item.get("preselection_adaptive_review_count") or 0,
        item.get("evidence_score") if item.get("evidence_score") is not None else "--",
        item.get("evidence_confidence") or "--",
        item.get("evidence_summary") or "--",
        priority_text,
        pairwise_text,
    )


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


def build_research_section(status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    progress = status.get("latest_progress") or {}
    items = [
        "股票池：{} 只".format(status.get("stock_count", 0)),
        "历史日线：{} 条".format(status.get("daily_bars_count", 0)),
        "最新候选：{} 只".format(status.get("candidate_count", 0)),
    ]
    if progress:
        items.append(
            "同步进度：{}/{}，批次大小 {}，完成状态 {}".format(
                progress.get("next_offset", 0),
                progress.get("total_count", 0),
                progress.get("batch_size", 0),
                "已完成" if int(progress.get("completed", 0) or 0) else "进行中",
            )
        )
    latest_run = status.get("latest_run") or {}
    if latest_run:
        items.append("最近分析时间：{}".format(latest_run.get("run_at", "")))
    return {"title": "本地研究状态", "items": items}


def build_watchlist_section(stocks, quotes):
    # type: (List[Dict[str, Any]], Dict[str, Dict[str, Any]]) -> Dict[str, Any]
    items = []
    for stock in stocks:
        code = stock.get("code", "")
        quote = quotes.get(code) or {}
        price = format_number(quote.get("latest_price"))
        change = format_pct(quote.get("day_change_pct"))
        items.append(
            "{} {}：最新 {}，涨跌 {}，计划买入 {}，计划卖出 {}，止损 {}，目标 {}".format(
                code,
                stock.get("name") or code,
                price,
                change,
                format_number(stock.get("planned_buy_price")),
                format_number(stock.get("planned_sell_price")),
                format_number(stock.get("stop_loss")),
                format_number(stock.get("target_price")),
            )
        )
    return {"title": "自选股盘前检查", "items": items or ["暂无自选股"]}


def build_candidate_section(candidates):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    items = []
    for item in candidates:
        reasons = "；".join(item.get("reasons") or [])
        items.append(
            "{} {}：评分 {}，20日 {}，理由：{}".format(
                item.get("code"),
                item.get("name") or item.get("code"),
                format_number(item.get("score"), digits=1),
                format_pct(item.get("pct_20d")),
                reasons or "无",
            )
        )
    return {"title": "候选观察清单", "items": items or ["暂无候选，请先运行研究同步"]}


def build_external_section(external_notes):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    items = []
    for key, label in (
        ("us_market", "美股/全球市场"),
        ("sectors", "行业线索"),
        ("companies", "公司事件"),
        ("risks", "风险提示"),
    ):
        values = external_notes.get(key) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            items.append("{}：{}".format(label, value))
    if not items:
        items.append("外部新闻/美股/行业搜索尚未接入；可通过 --external-notes 导入人工或后续自动搜索结果。")
    return {"title": "外部市场与事件线索", "items": items}


def build_action_section(stocks, candidates, research_status, external_notes, holding_plan):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    items = []
    holding_summary = summarize_holding_plan_for_brief(holding_plan)
    if holding_summary.get("available"):
        items.append(
            "优先复核冻结持仓计划推荐持仓 {} 行的买入/止盈/风控点位和日内情景；扩展行只作观察和风险复核。".format(
                holding_summary.get("core_count", 0)
            )
        )
        if holding_summary.get("conflict_count") or holding_summary.get("missing_evidence_count"):
            items.append(
                "先处理证据冲突/待审 {} 项、证据缺口 {} 项；缺口不得当作支持理由。".format(
                    holding_summary.get("conflict_count", 0),
                    holding_summary.get("missing_evidence_count", 0),
                )
            )
        if holding_summary.get("evidence_rank_adjustment_count"):
            items.append(
                "重点复核入选前证据预审：{} 项排序修正，其中上调 {}、下调 {}；被减掉的样本不进入今日持仓席位。".format(
                    holding_summary.get("evidence_rank_adjustment_count", 0),
                    holding_summary.get("evidence_rank_positive_count", 0),
                    holding_summary.get("evidence_rank_negative_count", 0),
                )
            )
    elif candidates:
        items.append("冻结持仓计划尚未读取；候选清单前 {} 只只能作为研究样本，不能替代当天持仓计划。".format(min(5, len(candidates))))
    if any(not stock.get("planned_buy_price") and not stock.get("planned_sell_price") for stock in stocks):
        items.append("补齐自选股的计划买入/计划卖出观察价。")
    progress = research_status.get("latest_progress") or {}
    if progress and not int(progress.get("completed", 0) or 0):
        items.append("继续运行研究同步，当前进度 {}/{}。".format(
            progress.get("next_offset", 0),
            progress.get("total_count", 0),
        ))
    if not external_notes:
        items.append("盘前外部信息源尚为空，后续接入美股/行业/公司新闻搜索。")
    return {"title": "今日行动清单", "items": items or ["暂无额外动作"]}


def fetch_watchlist_quotes(stocks, qmt_port):
    # type: (List[Dict[str, Any]], int) -> Dict[str, Dict[str, Any]]
    try:
        provider = QmtXtDataProvider(qmt_port=qmt_port, run_seconds=0)
        codes = [str(stock.get("code", "")).strip().upper() for stock in stocks if stock.get("code")]
        return provider.fetch_snapshots(codes)
    except Exception:
        return {}


def load_external_notes(path):
    # type: (str) -> Dict[str, Any]
    if not path:
        return {}
    source = Path(path)
    if not source.exists():
        return {}
    text = source.read_text(encoding="utf-8")
    if source.suffix.lower() == ".json":
        data = json.loads(text)
    else:
        data = yaml.safe_load(text)
    return data if isinstance(data, dict) else {}


def render_markdown(brief):
    # type: (Dict[str, Any]) -> str
    source_status = brief.get("source_status") if isinstance(brief.get("source_status"), dict) else {}
    source_counts = source_status.get("counts") if isinstance(source_status.get("counts"), dict) else {}
    holding_plan_status = source_status.get("holding_plan") if isinstance(source_status.get("holding_plan"), dict) else {}
    holdings_snapshot_context = holding_plan_status.get("holdings_snapshot_context") if isinstance(holding_plan_status.get("holdings_snapshot_context"), dict) else {}
    ai_review = brief.get("ai_review") if isinstance(brief.get("ai_review"), dict) else {}
    ai_context_expansion = brief.get("ai_context_expansion") if isinstance(brief.get("ai_context_expansion"), dict) else {}
    ai_context_summary = ai_context_expansion.get("summary") if isinstance(ai_context_expansion.get("summary"), dict) else {}
    historical_contract = brief.get("historical_activity_contract_report") if isinstance(brief.get("historical_activity_contract_report"), dict) else {}
    historical_contract_summary = historical_contract.get("summary") if isinstance(historical_contract.get("summary"), dict) else {}
    review_queue = brief.get("cross_evidence_review_queue") if isinstance(brief.get("cross_evidence_review_queue"), dict) else {}
    review_queue_summary = review_queue.get("summary") if isinstance(review_queue.get("summary"), dict) else {}
    lines = [
        "# {}".format(brief.get("title") or "AShare Copilot 盘前简报"),
        "",
        "- 生成时间（{}）：{}".format(brief.get("time_zone_label") or CHINA_TIME_LABEL, brief.get("generated_at")),
        "- 摘要：{}".format(brief.get("summary") or ""),
        "- 简报状态：{}（正式盘前报告：{}）".format(
            brief.get("brief_status_label") or brief.get("brief_status") or "--",
            "是" if brief.get("official_brief") else "否",
        ),
        "- AI 复核：{}".format(ai_review.get("status") or "unknown"),
        "- AI context expansion queue: ready {}; items {}; complete {}; categories {}".format(
            ai_context_expansion.get("ready") if "ready" in ai_context_expansion else "--",
            ai_context_summary.get("item_count") if "item_count" in ai_context_summary else 0,
            ai_context_summary.get("complete_item_count") if "complete_item_count" in ai_context_summary else 0,
            ", ".join([str(item) for item in (ai_context_summary.get("categories") or [])[:6]]) or "--",
        ),
        "- Historical activity contract: ok {}; evidence_ready {}; days {}/{}; broker_verified_backfill {}; forbidden_substitutes {}".format(
            historical_contract.get("contract_ok") if "contract_ok" in historical_contract else "--",
            historical_contract_summary.get("evidence_ready") if "evidence_ready" in historical_contract_summary else "--",
            historical_contract_summary.get("distinct_archive_days") or 0,
            historical_contract_summary.get("required_distinct_archive_days") or 0,
            historical_contract_summary.get("verified_historical_backfill") if "verified_historical_backfill" in historical_contract_summary else "--",
            len(historical_contract.get("forbidden_substitute_keys") or []),
        ),
        "- Cross-evidence review queue: {}; items {}; unresolved rows {}; before-open {}; QMT/postmarket {}; queue_is_not_evidence {}".format(
            "available" if review_queue.get("available") else "missing",
            review_queue_summary.get("queue_item_count") or 0,
            review_queue_summary.get("rows_with_unresolved") or 0,
            review_queue_summary.get("before_open_queue_count") or 0,
            review_queue_summary.get("postmarket_or_qmt_queue_count") or 0,
            (review_queue.get("safety_boundary") or {}).get("queue_is_not_evidence") if isinstance(review_queue.get("safety_boundary"), dict) else "--",
        ),
        "- AI 门槛：{}".format(brief.get("official_brief_policy") or "AI 复核成功后才标记为正式盘前报告。"),
        "- 证据覆盖：{}；自选 {}，快照 {}，候选 {}，股票池 {}，日线 {}，外部线索 美股/全球 {} 行业 {} 公司 {} 风险 {}，持仓计划 {}/推荐{}/情景{}".format(
            source_status.get("coverage_label") or "--",
            source_counts.get("watchlist_count", 0),
            source_counts.get("quote_snapshot_count", 0),
            source_counts.get("candidate_count", 0),
            source_counts.get("stock_universe_count", 0),
            source_counts.get("daily_bars_count", 0),
            source_counts.get("external_us_market_count", 0),
            source_counts.get("external_sector_count", 0),
            source_counts.get("external_company_count", 0),
            source_counts.get("external_risk_count", 0),
            source_counts.get("holding_plan_item_count", 0),
            source_counts.get("holding_plan_core_count", 0),
            source_counts.get("holding_plan_scenario_count", 0),
        ),
        "- 结构化研究笔记：共 {}，公司 {}，行业 {}，宏观 {}，风险 {}".format(
            source_counts.get("research_notes_item_count", 0),
            source_counts.get("research_notes_company_count", 0),
            source_counts.get("research_notes_sector_count", 0),
            source_counts.get("research_notes_macro_count", 0),
            source_counts.get("research_notes_risk_count", 0),
        ),
        "- 持仓席位预审：排序修正 {}，自动减法剔除 {}".format(
            source_counts.get("holding_plan_evidence_rank_adjustment_count", 0),
            source_counts.get("holding_plan_automatic_subtraction_count", 0),
        ),
        "- 宽基市场对照：{}，样本 {} 只".format(
            "已读取" if source_counts.get("holding_plan_market_benchmark_available") else "缺失",
            source_counts.get("holding_plan_market_benchmark_sample_count", 0),
        ),
        "- Research source review: {} / {}, not_final_truth={}, report {}".format(
            source_counts.get("research_notes_review_status") or "--",
            source_counts.get("research_notes_ai_review_status") or "--",
            source_counts.get("research_notes_not_final_truth"),
            source_counts.get("research_notes_ai_review_report") or "--",
        ),
        "",
    ]
    lines.insert(6, "- Holdings snapshot quality: available {}; reported_available {}; valid {}; usable {}; quality {}; status {}; message {}".format(
        holdings_snapshot_context.get("available"),
        holdings_snapshot_context.get("reported_available"),
        holdings_snapshot_context.get("valid"),
        holdings_snapshot_context.get("usable_for_constraints"),
        holdings_snapshot_context.get("quality") or "--",
        holdings_snapshot_context.get("status") or "--",
        holdings_snapshot_context.get("message") or "--",
    ))
    if holdings_snapshot_context.get("latest_valid_reference_snapshot_available"):
        lines.insert(7, "- Latest valid holdings reference: date {}; age_days {}; positions {}; total_asset {}; cash {}; usable_for_current_constraints {}; policy {}".format(
            holdings_snapshot_context.get("latest_valid_reference_snapshot_date") or "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") if holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_position_count") or 0,
            holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") if holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") if holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") is not None else "--",
            holdings_snapshot_context.get("reference_snapshot_usable_for_current_constraints"),
            holdings_snapshot_context.get("latest_valid_reference_snapshot_policy") or "--",
        ))
    lines.extend(render_decision_lineage_markdown(brief.get("decision_lineage")))
    lines.extend(render_ai_context_expansion_markdown(ai_context_expansion, "AI Context Expansion Queue"))
    missing = source_status.get("missing_evidence") if isinstance(source_status.get("missing_evidence"), list) else []
    if missing:
        lines.append("## 证据缺口")
        lines.append("")
        for item in missing:
            lines.append("- {}".format(item))
        lines.append("")
    if ai_review.get("summary"):
        lines.append("## AI/本地复核摘要")
        lines.append("")
        lines.append(str(ai_review.get("summary")))
        lines.append("")
    for section in brief.get("sections") or []:
        lines.append("## {}".format(section.get("title", "")))
        lines.append("")
        for item in section.get("items") or []:
            lines.append("- {}".format(item))
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def format_number(value, digits=2):
    # type: (Any, int) -> str
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"
    if number <= 0:
        return "--"
    return ("{:.%df}" % digits).format(number)


def format_pct(value):
    # type: (Any) -> str
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"
    sign = "+" if number > 0 else ""
    return "{}{:.2f}%".format(sign, number)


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
