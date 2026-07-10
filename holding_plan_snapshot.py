import argparse
import hashlib
import io
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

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
from analysis.evidence_priority import build_evidence_priority_status, evidence_priority_text
from analysis.decision_basis_chain import build_decision_basis_chain
from analysis.objective_evidence import build_objective_evidence_contract, compact_objective_evidence_for_ai
from analysis.historical_activity_contract import (
    compact_historical_activity_contract_report_for_ai,
    load_historical_activity_contract_report,
)
from analysis.holding_snapshot_quality import (
    apply_holdings_snapshot_context_to_summary,
    build_holdings_snapshot_context,
)
from analysis.review_contract import build_ai_review_contract
from analysis.ai_context_expansion import (
    build_ai_context_expansion,
    compact_ai_context_expansion_for_ai,
    render_ai_context_expansion_markdown,
)
from analysis.scenario_outcome_contract import (
    SCENARIO_OUTCOME_BRANCH_VERSION,
    build_scenario_outcome_branches,
)
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_DASHBOARD_URL = "http://127.0.0.1:8765"
DEFAULT_PREMARKET_REPORT_DIR = PROJECT_DIR / "reports" / "premarket"
SCENARIO_CONTRACT_VERSION = "2026-07-05-scenario-learning-outcome-v2"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    trading_date = args.date or china_today()
    source_label = "dashboard_http"
    try:
        if args.direct:
            plan = fetch_direct_daily_plan()
            source_label = "direct_local_payloads"
        else:
            plan = fetch_daily_plan(args.dashboard_url)
    except Exception as exc:
        print("读取本地看板持仓计划失败：{}".format(exc), file=sys.stderr)
        print("请先启动看板，例如：powershell -NoProfile -ExecutionPolicy Bypass -File .\\open_dashboard.ps1 -NoBrowser", file=sys.stderr)
        return 4

    snapshot = build_snapshot(plan, trading_date, "" if args.direct else args.dashboard_url, source_label)
    ai_requested = bool(args.ai or args.require_ai)
    if ai_requested:
        snapshot["ai_review"] = analyze_decision_package(compact_snapshot_for_ai(snapshot), kind="premarket_holding_plan", enabled=None)
    else:
        snapshot["ai_review"] = {
            "enabled": False,
            "status": "skipped",
            "summary": "本次冻结未请求 AI 审核；默认关闭。",
        }
    apply_ai_decision_status(snapshot, ai_requested, args.local_reference_only)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "{}.json".format(trading_date)
    md_path = output_dir / "{}.md".format(trading_date)
    target_json_path = json_path
    target_md_path = md_path
    if should_protect_existing_official_plan(json_path, snapshot, args.allow_draft_overwrite_official):
        target_json_path = output_dir / "{}.draft.json".format(trading_date)
        target_md_path = output_dir / "{}.draft.md".format(trading_date)
        snapshot["protected_existing_official_plan"] = {
            "protected": True,
            "canonical_json_path": str(json_path),
            "canonical_markdown_path": str(md_path),
            "draft_json_path": str(target_json_path),
            "draft_markdown_path": str(target_md_path),
            "reason": "Existing AI-reviewed official plan is protected from non-official draft overwrite.",
        }
        print("Protected existing official AI holding plan; draft output: {}".format(target_json_path))
    run_id = build_generation_run_id(snapshot, target_json_path)
    pre_overwrite_backup = backup_existing_generation_outputs(
        target_json_path,
        target_md_path,
        output_dir,
        trading_date,
        run_id,
    )
    if pre_overwrite_backup.get("written"):
        snapshot["pre_overwrite_backup"] = pre_overwrite_backup
    archive_plan = build_generation_archive_plan(
        snapshot,
        target_json_path,
        target_md_path,
        output_dir,
        trading_date,
        run_id,
    )
    snapshot["generation_archive"] = archive_plan
    snapshot["ai_context_expansion"] = build_ai_context_expansion(
        snapshot.get("ai_review"),
        package_kind="premarket_holding_plan",
        trading_date=trading_date,
        source_path=str(target_json_path),
    )
    target_json_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    target_md_path.write_text(render_markdown(snapshot), encoding="utf-8")
    archive_record = write_generation_archive(
        snapshot,
        target_json_path,
        target_md_path,
        output_dir,
        trading_date,
        run_id,
        archive_plan,
        pre_overwrite_backup,
    )
    print("已冻结今日持仓计划：{}".format(target_json_path))
    print("已写入 Markdown：{}".format(target_md_path))
    print("Archived holding plan generation: {}".format(archive_record.get("archive_json_path") or "--"))
    print("Appended holding plan ledger: {}".format(archive_record.get("ledger_path") or "--"))
    if args.require_ai and snapshot.get("ai_review", {}).get("status") != "ok":
        print("AI 审核被设置为必须，但未完成：{}".format(snapshot.get("ai_review", {}).get("status")), file=sys.stderr)
        return 6
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="冻结 AShare Copilot 盘前持仓计划")
    parser.add_argument("--dashboard-url", default=DEFAULT_DASHBOARD_URL, help="本地看板地址")
    parser.add_argument("--date", default="", help="交易日 YYYY-MM-DD；留空用北京时间今天")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    parser.add_argument("--ai", action="store_true", help="请求 AI 审核压缩依据包；仍需环境变量显式启用")
    parser.add_argument("--require-ai", action="store_true", help="要求 AI 审核成功；未完成时返回非 0，但仍会写本地文件")
    parser.add_argument("--direct", action="store_true", help="build from local files without reading the HTTP dashboard")
    parser.add_argument(
        "--local-reference-only",
        action="store_true",
        help="request/replay AI review but keep the output as a non-official local reference draft",
    )
    parser.add_argument(
        "--allow-draft-overwrite-official",
        action="store_true",
        help="allow a non-official draft to overwrite an existing official AI-reviewed plan",
    )
    return parser.parse_args()


def should_protect_existing_official_plan(json_path, snapshot, allow_draft_overwrite_official=False):
    # type: (Path, Dict[str, Any], bool) -> bool
    if allow_draft_overwrite_official:
        return False
    if is_official_ai_ok_snapshot(snapshot):
        return False
    existing = load_json_object(json_path)
    return is_official_ai_ok_snapshot(existing)


def load_json_object(path):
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


def is_official_ai_ok_snapshot(snapshot):
    # type: (Dict[str, Any]) -> bool
    if not isinstance(snapshot, dict):
        return False
    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    quality_status = str(quality_gate.get("status") or "")
    quality_passed = bool(quality_gate.get("passed")) or quality_status == "passed"
    return (
        bool(snapshot.get("official_manual_reference"))
        and str(snapshot.get("decision_status") or "") == "ai_reviewed_manual_plan"
        and str(ai_review.get("status") or "") == "ok"
        and quality_passed
    )


def build_generation_run_id(snapshot, target_json_path):
    # type: (Dict[str, Any], Path) -> str
    generated_at = str(snapshot.get("generated_at") or china_now_iso())
    stamp = safe_stamp(generated_at)
    status = safe_slug(snapshot.get("decision_status") or "unknown")
    target_kind = "draft" if ".draft." in str(target_json_path) else "official"
    return "{}-{}-{}".format(stamp, target_kind, status)


def build_generation_archive_plan(snapshot, target_json_path, target_md_path, output_dir, trading_date, run_id):
    # type: (Dict[str, Any], Path, Path, Path, str, str) -> Dict[str, Any]
    archive_dir = Path(output_dir) / "archive" / str(trading_date)
    archive_json_path = archive_dir / "{}.json".format(run_id)
    archive_md_path = archive_dir / "{}.md".format(run_id)
    ledger_path = Path(output_dir) / "generation-ledger.jsonl"
    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    return {
        "archive_policy": "Every generated holding plan is copied to an immutable timestamped archive and appended to generation-ledger.jsonl. This is local learning evidence, not a broker action.",
        "run_id": run_id,
        "trading_date": trading_date,
        "decision_status": snapshot.get("decision_status") or "",
        "official_manual_reference": bool(snapshot.get("official_manual_reference")),
        "target_json_path": str(target_json_path),
        "target_markdown_path": str(target_md_path),
        "archive_json_path": str(archive_json_path),
        "archive_markdown_path": str(archive_md_path),
        "ledger_path": str(ledger_path),
        "read_only": True,
        "broker_action": False,
        "calls_ai": bool(ai_review.get("enabled")),
    }


def backup_existing_generation_outputs(target_json_path, target_md_path, output_dir, trading_date, run_id):
    # type: (Path, Path, Path, str, str) -> Dict[str, Any]
    archive_dir = Path(output_dir) / "archive" / str(trading_date)
    archive_dir.mkdir(parents=True, exist_ok=True)
    backup_json_path = archive_dir / "{}-previous.json".format(run_id)
    backup_md_path = archive_dir / "{}-previous.md".format(run_id)
    record = {
        "written": False,
        "backup_json_path": str(backup_json_path),
        "backup_markdown_path": str(backup_md_path),
        "source_json_path": str(target_json_path),
        "source_markdown_path": str(target_md_path),
    }
    if target_json_path.exists():
        backup_json_path.write_bytes(target_json_path.read_bytes())
        record["written"] = True
        record["json_sha256"] = sha256_file(backup_json_path)
    if target_md_path.exists():
        backup_md_path.write_bytes(target_md_path.read_bytes())
        record["written"] = True
        record["markdown_sha256"] = sha256_file(backup_md_path)
    return record


def write_generation_archive(snapshot, target_json_path, target_md_path, output_dir, trading_date, run_id, archive_plan, pre_overwrite_backup):
    # type: (Dict[str, Any], Path, Path, Path, str, str, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    archive_json_path = Path(archive_plan.get("archive_json_path") or "")
    archive_md_path = Path(archive_plan.get("archive_markdown_path") or "")
    ledger_path = Path(archive_plan.get("ledger_path") or Path(output_dir) / "generation-ledger.jsonl")
    archive_json_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    if target_json_path.exists():
        archive_json_path.write_bytes(target_json_path.read_bytes())
    if target_md_path.exists():
        archive_md_path.write_bytes(target_md_path.read_bytes())

    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    holdings_context = snapshot.get("holdings_snapshot_context") if isinstance(snapshot.get("holdings_snapshot_context"), dict) else {}
    items = snapshot.get("items") if isinstance(snapshot.get("items"), list) else []
    archive_record = {
        "event": "holding_plan_generated",
        "run_id": run_id,
        "trading_date": trading_date,
        "generated_at": snapshot.get("generated_at") or china_now_iso(),
        "decision_status": snapshot.get("decision_status") or "",
        "decision_status_label": snapshot.get("decision_status_label") or "",
        "official_manual_reference": bool(snapshot.get("official_manual_reference")),
        "local_reference_only": bool(snapshot.get("local_reference_only")),
        "target_json_path": str(target_json_path),
        "target_markdown_path": str(target_md_path),
        "archive_json_path": str(archive_json_path),
        "archive_markdown_path": str(archive_md_path),
        "ledger_path": str(ledger_path),
        "json_sha256": sha256_file(archive_json_path) if archive_json_path.exists() else "",
        "markdown_sha256": sha256_file(archive_md_path) if archive_md_path.exists() else "",
        "row_count": len(items),
        "recommended_holding_count": summary.get("recommended_holding_count") or summary.get("core_included_count") or 0,
        "review_row_count": summary.get("review_row_count") or summary.get("included_count") or len(items),
        "activity_snapshot_available": bool(summary.get("activity_snapshot_available")),
        "activity_snapshot_date": summary.get("activity_snapshot_date") or "",
        "holdings_snapshot_status": holdings_context.get("status") or "",
        "ai_status": ai_review.get("status") or "",
        "ai_model": ai_review.get("model") or ai_review.get("requested_model") or "",
        "quality_gate_status": quality_gate.get("status") or "",
        "quality_gate_passed": bool(quality_gate.get("passed")) or str(quality_gate.get("status") or "") == "passed",
        "pre_overwrite_backup": pre_overwrite_backup if pre_overwrite_backup.get("written") else {},
        "read_only": True,
        "broker_action": False,
        "order_action": False,
        "cancel_action": False,
    }
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(archive_record, ensure_ascii=False, sort_keys=True) + "\n")
    return archive_record


def sha256_file(path):
    # type: (Path) -> str
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_stamp(value):
    # type: (str) -> str
    text = str(value or china_now_iso())
    return "".join(ch if ch.isdigit() else "-" for ch in text).strip("-")[:32] or "unknown-time"


def safe_slug(value):
    # type: (str) -> str
    text = str(value or "unknown").lower()
    chars = []
    for ch in text:
        if ch.isalnum():
            chars.append(ch)
        elif ch in ("-", "_"):
            chars.append("-")
        else:
            chars.append("-")
    slug = "-".join(part for part in "".join(chars).split("-") if part)
    return slug[:60] or "unknown"


def fetch_daily_plan(base_url):
    # type: (str) -> Dict[str, Any]
    url = str(base_url).rstrip("/") + "/api/daily-plan"
    with urllib.request.urlopen(url, timeout=30) as response:
        text = response.read().decode("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise RuntimeError("daily-plan payload is not an object")
    return data


def fetch_direct_daily_plan():
    # type: () -> Dict[str, Any]
    from local_dashboard_payloads import build_direct_daily_plan

    data = build_direct_daily_plan()
    if not isinstance(data, dict):
        raise RuntimeError("direct daily-plan payload is not an object")
    return data


def build_snapshot(plan, trading_date, dashboard_url, source_label="dashboard_http"):
    # type: (Dict[str, Any], str, str, str) -> Dict[str, Any]
    summary = dict(plan.get("summary")) if isinstance(plan.get("summary"), dict) else {}
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    premarket_report_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(trading_date)
    research_gap_context = build_research_gap_context(plan)
    activity_evidence_context = build_activity_evidence_context(plan, trading_date)
    historical_activity_contract_report = compact_historical_activity_contract_report_for_ai(
        load_historical_activity_contract_report()
    )
    cross_evidence_blocker_report = load_cross_evidence_blocker_report()
    cross_evidence_blocker_compact = compact_cross_evidence_blocker_report_for_ai(
        cross_evidence_blocker_report,
        row_limit=15,
        pair_limit=4,
    )
    cross_evidence_review_queue = compact_cross_evidence_review_queue_for_ai(
        load_cross_evidence_review_queue_report(),
        item_limit=6,
        row_limit=5,
    )
    blocker_summary = cross_evidence_blocker_compact.get("summary") if isinstance(cross_evidence_blocker_compact.get("summary"), dict) else {}
    review_queue_summary = cross_evidence_review_queue.get("summary") if isinstance(cross_evidence_review_queue.get("summary"), dict) else {}
    summary.update({
        "cross_evidence_blocker_report_available": bool(cross_evidence_blocker_compact.get("available")),
        "cross_evidence_blocker_rows_with_unresolved": blocker_summary.get("rows_with_unresolved") or 0,
        "cross_evidence_blocker_missing_pair_count": blocker_summary.get("missing_pair_count") or 0,
        "cross_evidence_blocker_needs_ai_review_pair_count": blocker_summary.get("needs_ai_review_pair_count") or 0,
        "cross_evidence_blocker_conflict_pair_count": blocker_summary.get("conflict_pair_count") or 0,
        "cross_evidence_blocker_activity_rows": blocker_summary.get("activity_blocker_rows") or 0,
        "cross_evidence_blocker_learning_rows": blocker_summary.get("learning_blocker_rows") or 0,
        "cross_evidence_blocker_company_rows": blocker_summary.get("company_blocker_rows") or 0,
        "cross_evidence_review_queue_available": bool(cross_evidence_review_queue.get("available")),
        "cross_evidence_review_queue_item_count": review_queue_summary.get("queue_item_count") or 0,
        "cross_evidence_review_queue_unresolved_rows": review_queue_summary.get("rows_with_unresolved") or 0,
        "cross_evidence_review_queue_before_open_count": review_queue_summary.get("before_open_queue_count") or 0,
        "cross_evidence_review_queue_qmt_postmarket_count": review_queue_summary.get("postmarket_or_qmt_queue_count") or 0,
    })
    holdings_snapshot_context = build_holdings_snapshot_context(summary)
    apply_holdings_snapshot_context_to_summary(summary, holdings_snapshot_context)
    items = attach_cross_evidence_blockers_to_items(items, cross_evidence_blocker_report)
    snapshot = {
        "snapshot_type": "premarket_holding_plan",
        "trading_date": trading_date,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "dashboard_url": dashboard_url,
        "snapshot_source": source_label,
        "source_read_only": True,
        "source_starts_http_server": False,
        "source_starts_qmt_provider": False,
        "source_calls_ai": False,
        "source_broker_action": False,
        "premarket_report_path": str(premarket_report_path),
        "premarket_report_available": premarket_report_path.exists(),
        "source_generated_at": plan.get("generated_at"),
        "summary": summary,
        "holdings_snapshot_context": holdings_snapshot_context,
        "holding_plan_governance": {
            "seat_policy": summary.get("seat_policy") or "",
            "sample_pool_policy": summary.get("sample_pool_policy") or "",
            "daily_rebalance_policy": summary.get("daily_rebalance_policy") or "",
            "selection_policy": summary.get("selection_policy") or "",
            "core_selection_policy": summary.get("core_selection_policy") or "",
            "subtraction_policy": summary.get("subtraction_policy") or "",
            "buy_allocation_policy": summary.get("buy_allocation_policy") or "",
            "evidence_rank_policy": summary.get("evidence_rank_policy") or "",
            "recommended_holding_target": summary.get("core_target"),
            "recommended_holding_count": summary.get("recommended_holding_count") or summary.get("core_included_count"),
            "review_row_limit": summary.get("max_items"),
            "review_row_count": summary.get("review_row_count") or summary.get("included_count"),
            "source_total": summary.get("source_total"),
            "automatic_subtraction_count": summary.get("overflow_count"),
            "evidence_rank_adjustment_count": summary.get("evidence_rank_adjustment_count"),
            "evidence_rank_positive_count": summary.get("evidence_rank_positive_count"),
            "evidence_rank_negative_count": summary.get("evidence_rank_negative_count"),
            "evidence_rank_conflict_count": summary.get("evidence_rank_conflict_count"),
            "evidence_rank_missing_count": summary.get("evidence_rank_missing_count"),
            "market_benchmark": {
                "available": bool(summary.get("market_benchmark_available")),
                "source": summary.get("market_benchmark_source") or "",
                "latest_trade_date": summary.get("market_benchmark_latest_trade_date") or "",
                "sample_code_count": summary.get("market_benchmark_sample_code_count") or 0,
                "pct_5d_median": summary.get("market_benchmark_pct_5d_median"),
                "pct_20d_median": summary.get("market_benchmark_pct_20d_median"),
                "pct_60d_median": summary.get("market_benchmark_pct_60d_median"),
                "pct_20d_positive_ratio": summary.get("market_benchmark_pct_20d_positive_ratio"),
                "policy": summary.get("market_benchmark_policy") or "",
            },
        },
        "decision_review_contract": build_ai_review_contract("premarket_holding_plan", summary),
        "objective_evidence_contract": build_objective_evidence_contract("premarket_holding_plan", summary),
        "research_gap_work_queue": research_gap_context,
        "activity_evidence_report": activity_evidence_context,
        "historical_activity_contract_report": historical_activity_contract_report,
        "cross_evidence_blocker_report": cross_evidence_blocker_compact,
        "cross_evidence_review_queue": cross_evidence_review_queue,
        "items": [compact_plan_item(item) for item in items],
        "decision_status": "local_draft_pending_ai",
        "decision_status_label": "本地草稿，等待 AI 复核",
        "official_manual_reference": False,
        "ai_required_for_official_reference": True,
        "official_reference_policy": "冻结持仓计划只有在 AI 复核成功后才标记为当天正式人工参考；未复核版本只能作为本地草稿和证据包。",
        "scenario_plan_policy": {
            "manual_only": True,
            "max_holdings": summary.get("max_items"),
            "core_target": summary.get("core_target"),
            "buy_allocation_requires_candidate_signal": summary.get("buy_allocation_requires_candidate_signal"),
            "description": "日内情景只用于盘前 AI/人工复核和盘后复盘，不是交易指令。",
        },
        "ai_review_focus": [
            "先审查推荐持仓席位是否真的应该进入当天 8 个以内的核心清单，不要把观察池样本等同于持仓建议。",
            "检查每一行的买入/止盈/风控价位是否被历史盘面、行业/大盘、国际/新闻、公司事件、历史决策/委托成交交叉验证。",
            "复核 preselection_evidence：哪些证据把标的推入推荐席位，哪些冲突、缺口或低置信度应触发自动减法。",
            "逐项检查 decision_evidence.cross_evidence_checks：哪些互证、哪些冲突、哪些只是待审或缺失，并说明对排序和点位的影响。",
            "使用 research_gap_work_queue 优先审稿推荐持仓的证据短板：哪些可以通过 research_notes.yaml 补，哪些必须等 QMT 只读委托/成交快照或盘后学习样本。",
            "使用 activity_evidence_report 区分真实同日委托/成交证据、同日归档、仅历史归档和完全缺口；不能把 timeout/failed 当成没有委托或没有成交。",
            "使用 historical_activity_contract_report 审查历史委托/成交证据来源：只有成功只读归档或券商确认的只读历史回填 API 可算证据，持仓/现金/行情/失败报告/AI 文本都不能替代。",
            "分别评估做T、补仓、减仓/风控、等待四类情景，并指出触发后成功/失败的复盘标准。",
            "明确标出缺失证据，不将未覆盖的公告、新闻、行业映射、委托活动或复盘样本当成支持理由。",
        ],
        "disclaimer": "冻结持仓计划只用于盘前人工复核、日内提醒和盘后复盘，不是交易指令。",
    }
    snapshot["ai_review_focus"].append(
        "Use cross_evidence_blocker_report and each row cross_evidence_blocker to identify unresolved activity, company/event, sector/news, and learning-memory blockers; blocker visibility is not evidence completion."
    )
    snapshot["ai_review_focus"].append(
        "Use cross_evidence_review_queue by priority as the actionable review task list; the queue is tasking only and must not be counted as evidence."
    )
    snapshot["ai_review_focus"].append(
        "Use holdings_snapshot_context before trusting cash, sellable shares, cost changes, or inferred activity; schema_missing or invalid_or_empty is an evidence gap, not account truth."
    )
    snapshot["decision_lineage"] = build_decision_lineage(
        snapshot,
        kind="premarket_holding_plan",
        source_path=snapshot.get("premarket_report_path") or "",
    )
    return snapshot


def apply_ai_decision_status(snapshot, ai_requested, local_reference_only=False):
    # type: (Dict[str, Any], bool, bool) -> None
    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    status = str(ai_review.get("status") or "")
    if ai_requested and status == "ok":
        if local_reference_only:
            snapshot["decision_status"] = "ai_reviewed_local_reference"
            snapshot["decision_status_label"] = "AI 已复核，本地参考草稿（非正式账户计划）"
            snapshot["official_manual_reference"] = False
            snapshot["ai_reviewed_local_reference"] = True
            snapshot["local_reference_only"] = True
            snapshot["ai_required_for_official_reference"] = True
            snapshot["official_reference_policy"] = (
                "本次 AI 复核只生成本地参考草稿；由于当前持仓/现金/可用数量质量尚未通过，"
                "该文件不能作为正式当前账户计划，也不能覆盖正式盘前计划。"
            )
            sync_summary_decision_status(snapshot)
            return
        snapshot["decision_status"] = "ai_reviewed_manual_plan"
        snapshot["decision_status_label"] = "AI 已复核，正式人工参考"
        snapshot["official_manual_reference"] = True
        snapshot["ai_required_for_official_reference"] = True
        sync_summary_decision_status(snapshot)
        return
    snapshot["decision_status"] = "local_draft_pending_ai"
    snapshot["decision_status_label"] = "本地草稿，等待 AI 复核"
    snapshot["official_manual_reference"] = False
    snapshot["local_reference_only"] = bool(local_reference_only)
    snapshot["ai_required_for_official_reference"] = True
    if not ai_requested:
        snapshot["official_reference_policy"] = "本次未请求 AI 复核，因此该冻结计划仍是本地草稿，不能作为正式人工参考。"
    else:
        snapshot["official_reference_policy"] = "已请求 AI 复核但未成功，因此该冻结计划仍是本地草稿，需补齐 AI 复核或人工降级处理。"
    sync_summary_decision_status(snapshot)


def sync_summary_decision_status(snapshot):
    # type: (Dict[str, Any]) -> None
    summary = snapshot.get("summary")
    if not isinstance(summary, dict):
        return
    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    ai_status = str(ai_review.get("status") or "missing")
    decision_status = str(snapshot.get("decision_status") or "")
    decision_label = str(snapshot.get("decision_status_label") or decision_status)
    official = bool(snapshot.get("official_manual_reference"))

    summary.setdefault("live_plan_ai_status", summary.get("ai_status") or "")
    summary.setdefault("live_plan_decision_status", summary.get("decision_status") or "")
    summary.setdefault("live_plan_decision_status_label", summary.get("decision_status_label") or "")
    summary["snapshot_ai_status"] = ai_status
    summary["snapshot_decision_status"] = decision_status
    summary["snapshot_decision_status_label"] = decision_label
    summary["snapshot_official_manual_reference"] = official
    summary["official_plan_available"] = official and ai_status == "ok"
    summary["official_plan_ai_status"] = ai_status
    summary["official_plan_decision_status"] = decision_status
    summary["official_plan_decision_status_label"] = decision_label
    if ai_status == "ok":
        summary["ai_status"] = "ok"
        summary["decision_status"] = decision_status
        summary["decision_status_label"] = decision_label


def compact_snapshot_for_ai(snapshot):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    excluded = summary.get("excluded_preview") if isinstance(summary.get("excluded_preview"), list) else []
    items = [item for item in (snapshot.get("items") or []) if isinstance(item, dict)]
    core_items = [item for item in items if item.get("plan_core")]
    extended_items = [item for item in items if not item.get("plan_core")]
    return {
        "snapshot_type": snapshot.get("snapshot_type") or "premarket_holding_plan",
        "trading_date": snapshot.get("trading_date"),
        "generated_at": snapshot.get("generated_at"),
        "time_zone_label": snapshot.get("time_zone_label"),
        "source_generated_at": snapshot.get("source_generated_at"),
        "decision_status": snapshot.get("decision_status"),
        "decision_status_label": snapshot.get("decision_status_label"),
        "official_manual_reference": bool(snapshot.get("official_manual_reference")),
        "official_reference_policy": snapshot.get("official_reference_policy") or "",
        "decision_review_contract": snapshot.get("decision_review_contract") or {},
        "objective_evidence_contract": compact_objective_evidence_for_ai(snapshot.get("objective_evidence_contract")),
        "holdings_snapshot_context": snapshot.get("holdings_snapshot_context") or {},
        "ai_context_expansion": compact_ai_context_expansion_for_ai(snapshot.get("ai_context_expansion")),
        "decision_lineage": compact_decision_lineage_for_ai(snapshot.get("decision_lineage")),
        "research_gap_work_queue": compact_research_gap_context_for_ai(snapshot.get("research_gap_work_queue")),
        "activity_evidence_report": compact_activity_evidence_context_for_ai(snapshot.get("activity_evidence_report")),
        "historical_activity_contract_report": compact_historical_activity_contract_report_for_ai(
            snapshot.get("historical_activity_contract_report")
        ),
        "cross_evidence_blocker_report": compact_cross_evidence_blocker_report_for_ai(
            snapshot.get("cross_evidence_blocker_report"),
            row_limit=15,
            pair_limit=3,
        ),
        "cross_evidence_review_queue": compact_cross_evidence_review_queue_for_ai(
            snapshot.get("cross_evidence_review_queue"),
            item_limit=6,
            row_limit=4,
        ),
        "holding_plan_governance": snapshot.get("holding_plan_governance") or {},
        "scenario_plan_policy": snapshot.get("scenario_plan_policy") or {},
        "activity_evidence": {
            "status": summary.get("activity_evidence_status") or "",
            "label": summary.get("activity_evidence_label") or "",
            "message": summary.get("activity_evidence_message") or "",
            "snapshot_date": summary.get("activity_snapshot_date") or "",
            "latest_archive_date": summary.get("activity_latest_archive_date") or "",
            "snapshot_available": bool(summary.get("activity_snapshot_available")),
            "snapshot_code_count": summary.get("activity_snapshot_code_count") or 0,
            "evidence_code_count": summary.get("activity_evidence_code_count") or 0,
            "historical_code_count": summary.get("activity_historical_code_count") or 0,
        },
        "source_pool": {
            "included_count": summary.get("included_count"),
            "source_total": summary.get("source_total"),
            "recommended_holding_count": summary.get("recommended_holding_count") or summary.get("core_included_count"),
            "extended_review_count": summary.get("extended_included_count"),
            "automatic_subtraction_count": summary.get("overflow_count"),
            "watchlist_pool_count": summary.get("watchlist_pool_count"),
            "candidate_pool_count": summary.get("candidate_pool_count"),
            "holding_count": summary.get("holding_count"),
            "restricted_excluded": summary.get("restricted_excluded"),
        },
        "evidence_rank_summary": {
            "applied": bool(summary.get("evidence_ranking_applied")),
            "adjusted": summary.get("evidence_rank_adjustment_count") or 0,
            "positive": summary.get("evidence_rank_positive_count") or 0,
            "negative": summary.get("evidence_rank_negative_count") or 0,
            "conflict": summary.get("evidence_rank_conflict_count") or 0,
            "missing": summary.get("evidence_rank_missing_count") or 0,
            "policy": summary.get("evidence_rank_policy") or "",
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
        "recommended_items": [compact_plan_item_for_ai(item, detail=True) for item in core_items[:8]],
        "extended_review_items": [compact_plan_item_for_ai(item, detail=False) for item in extended_items[:4]],
        "automatic_subtraction_preview": [compact_excluded_item_for_ai(item) for item in excluded[:2] if isinstance(item, dict)],
        "ai_review_focus": snapshot.get("ai_review_focus") or [],
        "disclaimer": snapshot.get("disclaimer") or "",
    }


def build_research_gap_context(plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    try:
        from research_gap_report import build_gap_package

        package = build_gap_package(
            plan,
            include_extended=False,
            limit=15,
            max_per_code=8,
            base_url="snapshot_local_payload",
        )
    except Exception as exc:
        return {
            "available": False,
            "not_evidence": True,
            "error": short_text(exc, 180),
            "work_queue": [],
            "counts": {},
        }
    return {
        "available": True,
        "not_evidence": True,
        "generated_at": (package.get("metadata") or {}).get("generated_at") or "",
        "generated_at_text": (package.get("metadata") or {}).get("generated_at_text") or "",
        "counts": package.get("counts") if isinstance(package.get("counts"), dict) else {},
        "plan_summary": package.get("plan_summary") if isinstance(package.get("plan_summary"), dict) else {},
        "work_queue": compact_research_gap_work_queue(package.get("work_queue"), limit=8),
        "top_todo_items": compact_research_gap_todos(package.get("todo_items"), limit=10),
        "policy": "This is a missing-evidence work queue, not evidence. Research-note tasks need verified sources; activity tasks need a real QMT read-only snapshot/archive; memory tasks need official AI postmarket review samples.",
    }


def build_activity_evidence_context(plan, trading_date):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    try:
        from activity_evidence_report import (
            DEFAULT_ACTIVITY_ARCHIVE_DIR,
            DEFAULT_ACTIVITY_SNAPSHOT,
            DEFAULT_ACTIVITY_STATUS,
            build_activity_evidence_report,
        )

        class Args(object):
            pass

        args = Args()
        args.activity_snapshot = str(DEFAULT_ACTIVITY_SNAPSHOT)
        args.activity_status = str(DEFAULT_ACTIVITY_STATUS)
        args.activity_archive_dir = str(DEFAULT_ACTIVITY_ARCHIVE_DIR)
        report = build_activity_evidence_report(args, trading_date, None, plan)
    except Exception as exc:
        return {
            "available": False,
            "coverage_report": True,
            "raw_activity_snapshot": False,
            "error": short_text(exc, 180),
            "counts": {},
            "rows": [],
            "policy": "Activity evidence report failed to build; keep order/trade activity as an evidence gap.",
        }
    return compact_activity_evidence_context_for_ai(report)


def compact_activity_evidence_context_for_ai(context):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(context, dict):
        return {}
    counts = context.get("counts") if isinstance(context.get("counts"), dict) else {}
    interpretation = context.get("interpretation") if isinstance(context.get("interpretation"), dict) else {}
    refresh = context.get("activity_refresh_status") if isinstance(context.get("activity_refresh_status"), dict) else {}
    if not refresh:
        refresh = context.get("last_refresh") if isinstance(context.get("last_refresh"), dict) else {}
    failure = context.get("failure_diagnostic") if isinstance(context.get("failure_diagnostic"), dict) else {}
    qmt_runtime = compact_qmt_runtime_status(failure.get("qmt_runtime_status"))
    readiness_gate = compact_activity_readiness_gate(failure.get("activity_readiness_gate"))
    connection_probe = compact_activity_connection_probe(failure.get("activity_connection_probe"))
    broker_support = compact_broker_support_request(failure.get("broker_support_request"))
    rows = context.get("rows") if isinstance(context.get("rows"), list) else []
    compact_rows = []
    for item in rows[:15]:
        if not isinstance(item, dict):
            continue
        status = item.get("activity_status") if isinstance(item.get("activity_status"), dict) else {}
        if not status and ("status" in item or "evidence_level" in item):
            status = item
        current_summary = item.get("current_day_summary") if isinstance(item.get("current_day_summary"), dict) else {}
        archive_summary = item.get("date_matched_archive_summary") if isinstance(item.get("date_matched_archive_summary"), dict) else {}
        historical_summary = item.get("historical_archive_summary") if isinstance(item.get("historical_archive_summary"), dict) else {}
        compact_rows.append({
            "code": item.get("code") or "",
            "name": item.get("name") or item.get("code") or "",
            "plan_rank": item.get("plan_rank"),
            "plan_core": bool(item.get("plan_core")),
            "status": status.get("status") or "",
            "evidence_level": status.get("evidence_level") or "",
            "can_support_current_plan": bool(status.get("can_support_current_plan")),
            "current_day_order_count": item.get("current_day_order_count") if item.get("current_day_order_count") is not None else current_summary.get("order_count") or 0,
            "current_day_trade_count": item.get("current_day_trade_count") if item.get("current_day_trade_count") is not None else current_summary.get("trade_count") or 0,
            "date_matched_archive_order_count": item.get("date_matched_archive_order_count") if item.get("date_matched_archive_order_count") is not None else archive_summary.get("order_count") or 0,
            "date_matched_archive_trade_count": item.get("date_matched_archive_trade_count") if item.get("date_matched_archive_trade_count") is not None else archive_summary.get("trade_count") or 0,
            "historical_order_count": item.get("historical_order_count") if item.get("historical_order_count") is not None else historical_summary.get("order_count") or 0,
            "historical_trade_count": item.get("historical_trade_count") if item.get("historical_trade_count") is not None else historical_summary.get("trade_count") or 0,
            "review_note": short_text(item.get("review_note"), 140),
        })
    return {
        "available": bool(context.get("available", True)),
        "coverage_report": True,
        "raw_activity_snapshot": False,
        "status_file_is_not_evidence": True,
        "trading_date": context.get("trading_date") or "",
        "counts": counts,
        "interpretation": interpretation,
        "failure_diagnostic": {
            "status": failure.get("status") or "",
            "audit_status": failure.get("audit_status") or "",
            "message": short_text(failure.get("message"), 180),
            "last_refresh_status": failure.get("last_refresh_status") or refresh.get("status") or "",
            "last_refresh_mode": failure.get("last_refresh_mode") or "",
            "last_refresh_error_type": failure.get("last_refresh_error_type") or "",
            "missing_is_not_no_activity": bool(failure.get("missing_is_not_no_activity")),
            "status_file_is_not_evidence": bool(failure.get("status_file_is_not_evidence", True)),
            "qmt_runtime_status": qmt_runtime,
            "activity_readiness_gate": readiness_gate,
            "activity_connection_probe": connection_probe,
            "broker_support_request": broker_support,
            "next_probe_command": failure.get("next_probe_command") or "",
        },
        "last_refresh": {
            "status": refresh.get("status") or "",
            "timestamp": refresh.get("timestamp") or "",
            "message": short_text(refresh.get("message"), 180),
            "details": refresh.get("details") if isinstance(refresh.get("details"), dict) else {},
        },
        "rows": compact_rows,
        "policy": context.get("policy") or "Activity evidence coverage only; timeout/failed/missing is not no-activity evidence.",
    }


def compact_qmt_runtime_status(status):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(status, dict):
        return {}
    component_files = []
    for item in status.get("component_files") or []:
        if not isinstance(item, dict):
            continue
        component_files.append({
            "name": item.get("name") or "",
            "exists": bool(item.get("exists")),
            "role": item.get("role") or "",
        })
    return {
        "checked_without_account_connection": bool(status.get("checked_without_account_connection")),
        "miniquote_running": bool(status.get("miniquote_running")),
        "minibroker_running": bool(status.get("minibroker_running")),
        "xtmini_running": bool(status.get("xtmini_running")),
        "minibroker_file_exists": bool(status.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(status.get("brokerproxy_file_exists")),
        "quote_port_58610_open": bool(status.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(status.get("full_client_port_58600_open")),
        "account_activity_service_hint": status.get("account_activity_service_hint") or "",
        "account_activity_component_hint": status.get("account_activity_component_hint") or "",
        "component_files": component_files[:8],
        "summary": short_text(status.get("summary"), 180),
    }


def compact_activity_readiness_gate(gate):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(gate, dict):
        return {}
    return {
        "available": bool(gate.get("available")),
        "status": gate.get("status") or "",
        "ready_to_probe": bool(gate.get("ready_to_probe")),
        "quote_runtime_alive": bool(gate.get("quote_runtime_alive")),
        "miniquote_running": bool(gate.get("miniquote_running")),
        "xtmini_running": bool(gate.get("xtmini_running")),
        "minibroker_running": bool(gate.get("minibroker_running")),
        "minibroker_file_exists": bool(gate.get("minibroker_file_exists")),
        "brokerproxy_file_exists": bool(gate.get("brokerproxy_file_exists")),
        "quote_port_58610_open": bool(gate.get("quote_port_58610_open")),
        "full_client_port_58600_open": bool(gate.get("full_client_port_58600_open")),
        "account_activity_component_hint": gate.get("account_activity_component_hint") or "",
        "reasons": [short_text(item, 120) for item in (gate.get("reasons") or [])[:3]],
        "policy": short_text(gate.get("policy"), 180),
    }


def compact_activity_connection_probe(probe):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(probe, dict):
        return {}
    attempts = []
    for item in (probe.get("attempts") or [])[:4]:
        if not isinstance(item, dict):
            continue
        attempts.append({
            "userdata_label": item.get("userdata_label") or "",
            "exists": bool(item.get("exists")),
            "status": item.get("status") or "",
            "connect_result": item.get("connect_result"),
            "message": short_text(item.get("message"), 120),
        })
    safety = probe.get("safety_boundary") if isinstance(probe.get("safety_boundary"), dict) else {}
    return {
        "available": bool(probe.get("available")),
        "status": probe.get("status") or "",
        "connection_ok": bool(probe.get("connection_ok")),
        "import_ok": bool(probe.get("import_ok")),
        "selected_userdata_label": probe.get("selected_userdata_label") or "",
        "attempt_count": int(number_or_zero(probe.get("attempt_count"))),
        "attempts": attempts,
        "interpretation": short_text(probe.get("interpretation"), 180),
        "connect_timeout_seconds": int(number_or_zero(probe.get("connect_timeout_seconds"))),
        "safety_boundary": {
            "connect_only": bool(safety.get("connect_only")),
            "does_not_query_accounts": bool(safety.get("does_not_query_accounts")),
            "does_not_read_orders": bool(safety.get("does_not_read_orders")),
            "does_not_read_trades": bool(safety.get("does_not_read_trades")),
            "does_not_call_ai": bool(safety.get("does_not_call_ai")),
            "does_not_create_orders": bool(safety.get("does_not_create_orders")),
            "does_not_cancel_orders": bool(safety.get("does_not_cancel_orders")),
            "connection_probe_is_not_activity_evidence": bool(safety.get("connection_probe_is_not_activity_evidence")),
        },
        "policy": short_text(probe.get("policy"), 180) or "Diagnostic only; not activity evidence.",
    }


def compact_broker_support_request(request):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(request, dict):
        return {}
    observation = request.get("current_observation") if isinstance(request.get("current_observation"), dict) else {}
    questions = request.get("questions") if isinstance(request.get("questions"), list) else []
    copy_message_zh = str(request.get("copy_message_zh") or "").strip()
    return {
        "available": bool(request.get("available", True)),
        "requested_capability": short_text(request.get("requested_capability"), 180),
        "not_requested": [short_text(item, 80) for item in (request.get("not_requested") or [])[:6]],
        "current_observation": observation,
        "questions": [short_text(item, 180) for item in questions[:4]],
        "copy_message_zh": copy_message_zh[:4000],
        "safe_note": short_text(request.get("safe_note"), 180),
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


def compact_research_gap_todos(items, limit=10):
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


def compact_plan_item_for_ai(item, detail=True):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
    adaptive_queue = item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else []
    if not adaptive_queue and isinstance(evidence.get("adaptive_review_queue"), list):
        adaptive_queue = evidence.get("adaptive_review_queue")
    decision_basis_chain = (
        item.get("decision_basis_chain")
        if isinstance(item.get("decision_basis_chain"), dict)
        else build_decision_basis_chain(item, detail=detail)
    )
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "source": item.get("plan_source_label") or "",
        "plan_reason": short_text(item.get("plan_reason"), 90 if detail else 45),
        "latest_price": item.get("latest_price"),
        "position": item.get("position"),
        "available_position": item.get("available_position"),
        "candidate_score": item.get("candidate_score"),
        "buy_allocation_eligible": bool(item.get("buy_allocation_eligible")),
        "levels": compact_level_text(item),
        "point_basis": compact_point_basis_for_ai(item.get("point_basis"), detail=detail),
        "decision_basis_chain": decision_basis_chain,
        "evidence_priority_status": build_evidence_priority_status(evidence, item.get("point_basis"), limit=6 if detail else 4),
        "pairwise_cross_evidence_matrix": compact_pairwise_cross_evidence_matrix(
            evidence.get("pairwise_cross_evidence_matrix") or build_pairwise_cross_evidence_matrix(evidence),
            limit=6 if detail else 4,
        ),
        "activity_review": compact_activity_review_for_ai(item.get("activity_review"), detail=detail),
        "cross_evidence_blocker": compact_cross_evidence_blocker_row(
            item.get("cross_evidence_blocker"),
            pair_limit=4 if detail else 2,
            action_limit=3 if detail else 1,
        ),
        "preselection": compact_preselection_text(item, detail=detail),
        "evidence": compact_decision_evidence_text(evidence, detail=detail),
        "adaptive_review": compact_adaptive_review_for_ai(
            adaptive_queue,
            item.get("adaptive_review_summary") or evidence.get("adaptive_review_summary") or "",
            detail=detail,
        ),
        "memory": compact_memory_text(item),
        "scenario": compact_scenario_text(scenario, detail=detail),
    }


def compact_excluded_item_for_ai(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "plan_rank": item.get("plan_rank"),
        "source": item.get("plan_source_label") or "",
        "reason": short_text(item.get("plan_reason"), 50),
        "preselection_evidence_score": item.get("preselection_evidence_score"),
        "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
        "preselection": "conf {}; conflict {}; missing {}; {}".format(
            item.get("preselection_evidence_confidence") or "--",
            item.get("preselection_conflict_count") or 0,
            item.get("preselection_missing_count") or 0,
            short_text(item.get("preselection_evidence_summary"), 35),
        ),
    }


def compact_level_text(item):
    # type: (Dict[str, Any]) -> str
    return "buy {}/{} / take {}/{} / risk {}/{}".format(
        item.get("planned_buy_price") or "--",
        item.get("buy_shares") or "--",
        item.get("planned_sell_price") or "--",
        item.get("sell_shares") or "--",
        item.get("planned_risk_price") or "--",
        item.get("risk_shares") or "--",
    )


def compact_point_basis_for_ai(point_basis, detail=True):
    # type: (Any, bool) -> Dict[str, Any]
    if not isinstance(point_basis, dict):
        return {}
    result = {
        "version": point_basis.get("version") or "",
        "summary": short_text(point_basis.get("summary"), 120 if detail else 70),
        "activity_status": point_basis.get("activity_status") or "",
        "manual_only": bool(point_basis.get("manual_only")),
        "extra_context_check_required": bool(point_basis.get("extra_context_check_required")),
        "evidence_point_adjustment": compact_evidence_point_adjustment_for_ai(
            point_basis.get("evidence_point_adjustment"),
            detail=detail,
        ),
        "risk_flags": [short_text(item, 80 if detail else 45) for item in (point_basis.get("risk_flags") or [])[:(4 if detail else 2)]],
        "missing_cross_checks": [short_text(item, 60 if detail else 35) for item in (point_basis.get("missing_cross_checks") or [])[:(4 if detail else 2)]],
    }
    sides = {}
    for key in ("buy", "sell", "risk"):
        side = point_basis.get(key) if isinstance(point_basis.get(key), dict) else {}
        if not side:
            continue
        sides[key] = {
            "status": side.get("status") or "",
            "level": side.get("level"),
            "shares": side.get("shares") or 0,
            "reason": short_text(side.get("local_formula_reason"), 90 if detail else 45),
            "invalid_if": [short_text(item, 60 if detail else 35) for item in (side.get("invalid_if") or [])[:(3 if detail else 1)]],
            "postmarket_review_focus": short_text(side.get("postmarket_review_focus"), 90 if detail else 45),
            "postmarket_review_focus_items": [
                short_text(item, 70 if detail else 35)
                for item in (side.get("postmarket_review_focus_items") or [])[:(3 if detail else 1)]
            ],
        }
    result["sides"] = sides
    return result


def compact_evidence_point_adjustment_for_ai(adjustment, detail=True):
    # type: (Any, bool) -> Dict[str, Any]
    data = adjustment if isinstance(adjustment, dict) else {}
    return {
        "version": data.get("version") or "",
        "applied": bool(data.get("applied")),
        "applied_actions": [short_text(item, 60 if detail else 35) for item in (data.get("applied_actions") or [])[:(5 if detail else 2)]],
        "buy_size_multiplier": data.get("buy_size_multiplier"),
        "buy_extra_pullback_pct": data.get("buy_extra_pullback_pct"),
        "sell_cap_above_price_pct": data.get("sell_cap_above_price_pct"),
        "risk_tighten_below_price_pct": data.get("risk_tighten_below_price_pct"),
        "evidence_gaps": [short_text(item, 60 if detail else 35) for item in (data.get("evidence_gaps") or [])[:(5 if detail else 2)]],
        "reason_summary": short_text(data.get("reason_summary"), 120 if detail else 60),
        "manual_only": True,
        "broker_instruction": False,
    }


def compact_activity_review_for_ai(activity_review, detail=True):
    # type: (Any, bool) -> Dict[str, Any]
    data = activity_review if isinstance(activity_review, dict) else {}
    if not data:
        return {}
    return {
        "status": data.get("status") or "",
        "label": short_text(data.get("label"), 50 if detail else 30),
        "finding": short_text(data.get("finding"), 90 if detail else 45),
        "decision_impact": short_text(data.get("decision_impact"), 120 if detail else 60),
        "matched": bool(data.get("matched")),
        "fresh": bool(data.get("fresh")),
        "order_count": data.get("order_count") or 0,
        "trade_count": data.get("trade_count") or 0,
        "active_or_unfilled_order_count": data.get("active_or_unfilled_order_count") or 0,
        "cancelled_order_count": data.get("cancelled_order_count") or 0,
        "failed_order_count": data.get("failed_order_count") or 0,
        "historical_snapshot_count": data.get("historical_snapshot_count") or 0,
        "matches": [short_text(item, 70 if detail else 35) for item in (data.get("matches") or [])[:(3 if detail else 1)]],
    }


def compact_adaptive_review_for_ai(queue, summary="", detail=True):
    # type: (Any, str, bool) -> Dict[str, Any]
    values = queue if isinstance(queue, list) else []
    limit = 5 if detail else 2
    items = []
    for item in values[:limit]:
        if not isinstance(item, dict):
            continue
        items.append({
            "key": item.get("key") or "",
            "priority": item.get("priority") or 0,
            "category": item.get("category") or "",
            "title": short_text(item.get("title"), 50 if detail else 30),
            "why": short_text(item.get("why"), 90 if detail else 45),
            "ai_question": short_text(item.get("ai_question"), 90 if detail else 45),
        })
    return {
        "count": len(values),
        "summary": short_text(summary, 120 if detail else 70),
        "items": items,
    }


def compact_preselection_text(item, detail=True):
    # type: (Dict[str, Any], bool) -> str
    return "score {} conf {} adj {:+.0f} support {} conflict {} review {} missing {} adaptive {}; {}".format(
        item.get("preselection_evidence_score") if item.get("preselection_evidence_score") is not None else "--",
        item.get("preselection_evidence_confidence") or "--",
        number_or_zero(item.get("preselection_rank_adjustment")),
        item.get("preselection_supported_count") or 0,
        item.get("preselection_conflict_count") or 0,
        item.get("preselection_needs_review_count") or 0,
        item.get("preselection_missing_count") or 0,
        item.get("preselection_adaptive_review_count") or 0,
        short_text(item.get("preselection_evidence_summary"), 50 if detail else 30),
    )


def compact_decision_evidence_text(evidence, detail=True):
    # type: (Dict[str, Any], bool) -> str
    adaptive_queue = evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []
    return "score {} conf {}; factors {}; cross {}; adaptive {}; missing {}; {}".format(
        evidence.get("score") if evidence.get("score") is not None else "--",
        evidence.get("confidence") or "--",
        compact_evidence_factor_scores_text(evidence),
        ",".join(compact_cross_evidence_statuses(evidence)[:4]),
        len(adaptive_queue),
        ",".join(short_text(value, 20) for value in (evidence.get("missing_cross_checks") or [])[:2]),
        short_text(evidence.get("rationale_summary"), 45 if detail else 25),
    )


def compact_evidence_factor_scores_text(evidence):
    # type: (Dict[str, Any]) -> str
    factors = evidence.get("factors") if isinstance(evidence.get("factors"), list) else []
    result = []
    for factor in factors[:4]:
        if not isinstance(factor, dict):
            continue
        label = short_text(factor.get("label") or factor.get("key") or "", 6)
        result.append("{}{}m{}".format(label, factor.get("score") if factor.get("score") is not None else "--", len(factor.get("missing_inputs") or [])))
    return ",".join(result)


def compact_cross_evidence_statuses(evidence):
    # type: (Dict[str, Any]) -> List[str]
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    result = []
    for check in checks[:4]:
        if not isinstance(check, dict):
            continue
        label = short_text(check.get("label") or check.get("key") or "", 18)
        status = check.get("status") or "missing"
        result.append("{}={}".format(label, status))
    return result


def compact_scenario_plan_for_ai(scenario, detail=True):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    if not isinstance(scenario, dict):
        return {}
    scenarios = []
    limit = 3 if detail else 1
    for item in (scenario.get("scenarios") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        point_ref = item.get("point_basis_ref") if isinstance(item.get("point_basis_ref"), dict) else {}
        row = {
            "key": item.get("key") or "",
            "label": item.get("label") or "",
            "action_type": item.get("action_type") or "",
            "trigger": short_text(item.get("trigger"), 60),
            "manual_review_action": short_text(item.get("manual_review_action"), 60),
            "success_review": short_text(item.get("success_review"), 70 if detail else 40),
            "failure_review": short_text(item.get("failure_review"), 70 if detail else 40),
            "prerequisites": [short_text(value, 55 if detail else 30) for value in (item.get("prerequisites") or [])[:(4 if detail else 2)]],
            "invalid_if": [short_text(value, 55 if detail else 30) for value in (item.get("invalid_if") or [])[:(4 if detail else 2)]],
            "postmarket_evidence_checks": [short_text(value, 55 if detail else 30) for value in (item.get("postmarket_evidence_checks") or [])[:(5 if detail else 2)]],
            "point_basis_ref": {
                "side": point_ref.get("side") or "",
                "basis_status": point_ref.get("basis_status") or "",
                "basis_level": point_ref.get("basis_level"),
                "basis_shares": point_ref.get("basis_shares") or 0,
                "basis_reason": short_text(point_ref.get("basis_reason"), 55 if detail else 30),
                "activity_status": point_ref.get("activity_status") or "",
                "missing_cross_checks": [short_text(value, 35) for value in (point_ref.get("missing_cross_checks") or [])[:2]],
            },
            "learning_rule": short_text(item.get("learning_rule"), 80 if detail else 45),
        }
        scenarios.append(row)
    return {
        "scenario_contract_version": scenario.get("scenario_contract_version") or "",
        "manual_only": True,
        "primary_action": scenario.get("primary_action") or "",
        "official_plan_requires_ai": bool(scenario.get("official_plan_requires_ai")),
        "postmarket_review_required": bool(scenario.get("postmarket_review_required")),
        "official_learning_requires_ai": bool(scenario.get("official_learning_requires_ai")),
        "scenario_review_policy": short_text(scenario.get("scenario_review_policy"), 120 if detail else 60),
        "scenarios": scenarios,
        "missing_cross_checks": [short_text(value, 50) for value in (scenario.get("missing_cross_checks") or [])[:3]],
    }


def compact_memory_text(item):
    # type: (Dict[str, Any]) -> str
    adjustment = number_or_zero(item.get("memory_rank_adjustment"))
    if adjustment == 0 and not item.get("memory_rank_reason"):
        return ""
    return "adj {:+.0f}; signals {}; {}".format(
        adjustment,
        item.get("memory_rank_signal_count") or 0,
        short_text(item.get("memory_rank_reason"), 60),
    )


def compact_scenario_text(scenario, detail=True):
    # type: (Dict[str, Any], bool) -> str
    if not isinstance(scenario, dict):
        return ""
    parts = [str(scenario.get("primary_action") or "wait")]
    for item in (scenario.get("scenarios") or [])[:1]:
        if not isinstance(item, dict):
            continue
        parts.append("{}: {} / {}".format(
            item.get("label") or "",
            short_text(item.get("trigger"), 35),
            short_text(item.get("manual_review_action"), 35),
        ))
    missing = scenario.get("missing_cross_checks") or []
    if missing:
        parts.append("missing {}".format(",".join(short_text(value, 18) for value in missing[:1])))
    return "；".join(part for part in parts if part)


def compact_plan_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    suggestion = item.get("suggestion") if isinstance(item.get("suggestion"), dict) else {}
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    decision_basis_chain = (
        item.get("decision_basis_chain")
        if isinstance(item.get("decision_basis_chain"), dict)
        else build_decision_basis_chain(item)
    )
    result = {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "latest_price": item.get("latest_price"),
        "position": item.get("position"),
        "available_position": item.get("available_position"),
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "plan_core_score": item.get("plan_core_score"),
        "plan_actionable": item.get("plan_actionable"),
        "plan_source_label": item.get("plan_source_label") or "",
        "plan_reason": item.get("plan_reason") or "",
        "memory_rank_adjustment": item.get("memory_rank_adjustment"),
        "memory_rank_reason": item.get("memory_rank_reason") or "",
        "memory_rank_signal_count": item.get("memory_rank_signal_count"),
        "memory_rank_signals": item.get("memory_rank_signals") if isinstance(item.get("memory_rank_signals"), list) else [],
        "preselection_evidence_score": item.get("preselection_evidence_score"),
        "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
        "preselection_evidence_confidence": item.get("preselection_evidence_confidence") or "",
        "preselection_supported_count": item.get("preselection_supported_count"),
        "preselection_conflict_count": item.get("preselection_conflict_count"),
        "preselection_needs_review_count": item.get("preselection_needs_review_count"),
        "preselection_missing_count": item.get("preselection_missing_count"),
        "preselection_missing_input_count": item.get("preselection_missing_input_count"),
        "preselection_missing_cross_count": item.get("preselection_missing_cross_count"),
        "preselection_adaptive_review_count": item.get("preselection_adaptive_review_count"),
        "preselection_adaptive_review_summary": item.get("preselection_adaptive_review_summary") or "",
        "preselection_evidence_summary": item.get("preselection_evidence_summary") or "",
        "candidate_score": item.get("candidate_score"),
        "candidate_reasons": item.get("candidate_reasons") if isinstance(item.get("candidate_reasons"), list) else [],
        "buy_allocation_eligible": item.get("buy_allocation_eligible"),
        "planned_buy_price": suggestion.get("planned_buy_price"),
        "buy_shares": suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares"),
        "planned_buy_value": suggestion.get("planned_buy_value"),
        "planned_sell_price": suggestion.get("planned_sell_price"),
        "sell_shares": suggestion.get("sell_shares"),
        "planned_risk_price": suggestion.get("planned_risk_price"),
        "risk_shares": suggestion.get("risk_shares"),
        "position_reference": (item.get("position_advice") or {}).get("position_reference") if isinstance(item.get("position_advice"), dict) else "",
        "point_basis": item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {},
        "decision_basis_chain": decision_basis_chain,
        "evidence_priority_status": build_evidence_priority_status(
            evidence,
            item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {},
            limit=6,
        ),
        "pairwise_cross_evidence_matrix": build_pairwise_cross_evidence_matrix(evidence),
        "activity_review": item.get("activity_review") if isinstance(item.get("activity_review"), dict) else {},
        "cross_evidence_blocker": compact_cross_evidence_blocker_row(item.get("cross_evidence_blocker")),
        "decision_evidence": evidence,
        "adaptive_review_summary": item.get("adaptive_review_summary") or evidence.get("adaptive_review_summary") or "",
        "adaptive_review_queue": item.get("adaptive_review_queue") if isinstance(item.get("adaptive_review_queue"), list) else (evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []),
    }
    source_scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
    if source_scenario and isinstance(source_scenario.get("scenarios"), list):
        result["scenario_plan"] = source_scenario
    else:
        result["scenario_plan"] = build_intraday_scenario_plan(result)
    return result


def build_intraday_scenario_plan(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    code = item.get("code") or ""
    name = item.get("name") or code
    latest_price = number_or_zero(item.get("latest_price"))
    position = int_number(item.get("position"))
    available_position = int_number(item.get("available_position"))
    buy_price = number_or_zero(item.get("planned_buy_price"))
    buy_shares = int_number(item.get("buy_shares"))
    sell_price = number_or_zero(item.get("planned_sell_price"))
    sell_shares = int_number(item.get("sell_shares"))
    risk_price = number_or_zero(item.get("planned_risk_price"))
    risk_shares = int_number(item.get("risk_shares"))
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    missing_cross = evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else []
    scenarios = []
    primary_action = "wait_and_review"

    if buy_price > 0 and item.get("plan_core") and buy_shares > 0:
        primary_action = "core_buy_observation"
        scenarios.append({
            "key": "pullback_buy_or_replenish",
            "label": "回落买入/补仓观察",
            "trigger": "价格接近或低于买入观察价 {:.3f}，且风控价 {:.3f} 未失守。".format(buy_price, risk_price) if risk_price > 0 else "价格接近或低于买入观察价 {:.3f}。".format(buy_price),
            "manual_review_action": "只做人工复核：是否允许小额补仓/新买观察，参考股数 {}，不得自动执行。".format(buy_shares),
            "success_review": "若触发后价格重新站回观察价上方，并且行业/新闻/公司事件没有推翻依据，记录为有效低吸样本。",
            "failure_review": "若触发后继续跌破风控线或放量走弱，记录为买点失败，并降低类似形态权重。",
        })

    if position > 0 and sell_price > 0 and sell_shares > 0:
        primary_action = "position_profit_take_or_t" if primary_action == "wait_and_review" else primary_action
        t_text = "；若同日后续回落到买入观察价，可作为做T回补复核样本" if buy_price > 0 else ""
        scenarios.append({
            "key": "strength_profit_take_or_t",
            "label": "上冲止盈/做T观察",
            "trigger": "价格接近或突破止盈观察价 {:.3f}。".format(sell_price),
            "manual_review_action": "只做人工复核：是否对可卖 {} 股做止盈/降仓观察{}，不得自动执行。".format(sell_shares, t_text),
            "success_review": "若触发后冲高回落，且减仓/做T观察保护了收益，记录为成功的强势处理样本。",
            "failure_review": "若触发后继续趋势上行并明显跑输持有方案，记录为过早处理样本，复核止盈线设置。",
        })

    if position > 0 and risk_price > 0:
        primary_action = "risk_control_watch" if primary_action == "wait_and_review" else primary_action
        scenarios.append({
            "key": "risk_break",
            "label": "跌破风控观察",
            "trigger": "价格跌破或连续弱于风控观察价 {:.3f}。".format(risk_price),
            "manual_review_action": "只做人工复核：是否对可卖 {} 股做风险降档观察，先检查是否有行业/新闻/业绩负反馈。".format(risk_shares or available_position),
            "success_review": "若风险处理后继续下行或证据恶化，记录为风险线有效。",
            "failure_review": "若快速收复风控价且负面证据未确认，记录为假跌破样本，复核风控线敏感度。",
        })

    if not scenarios:
        scenarios.append({
            "key": "no_action_wait",
            "label": "无触发等待",
            "trigger": "价格未触及买入、止盈或风控观察线。",
            "manual_review_action": "只观察，不扩大仓位；等待盘面、行业、新闻或公司事件给出更清晰证据。",
            "success_review": "若等待避免了低质量操作，记录为纪律有效。",
            "failure_review": "若错过高质量机会，复核候选筛选和买入观察价是否过窄。",
        })

    enriched_scenarios = []
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            continue
        enriched_scenarios.append(enrich_intraday_scenario(
            item,
            scenario_side_for_key(scenario.get("key") or ""),
            scenario,
        ))

    return {
        "scenario_contract_version": SCENARIO_CONTRACT_VERSION,
        "manual_only": True,
        "code": code,
        "name": name,
        "primary_action": primary_action,
        "official_plan_requires_ai": True,
        "postmarket_review_required": True,
        "official_learning_requires_ai": True,
        "scenario_review_policy": "每个操作情景必须在盘后对照价格、成交/委托、行业/大盘、国际/新闻、公司事件和决策记忆；只有 AI 复盘通过后才能写入学习样本。",
        "levels": {
            "latest_price": latest_price or None,
            "buy_observation_price": buy_price or None,
            "profit_take_price": sell_price or None,
            "risk_price": risk_price or None,
            "reference_buy_shares": buy_shares,
            "sellable_profit_take_shares": sell_shares,
            "sellable_risk_shares": risk_shares,
        },
        "scenarios": enriched_scenarios,
        "ai_questions": [
            "该标的今天是否真的适合做T/补仓/降仓，还是只应等待？",
            "这些价位是否被历史盘面、行业/大盘、国际/新闻、公司事件、委托成交活动共同支持？",
            "若触发后成功或失败，盘后应如何回写到复盘样本和下一次权重？",
        ],
        "missing_cross_checks": missing_cross[:6],
    }


def enrich_intraday_scenario(item, side, scenario):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> Dict[str, Any]
    key = scenario.get("key") or ""
    side_basis = scenario_side_basis(item, side)
    scenario["action_type"] = scenario_action_type(key)
    scenario["manual_only"] = True
    scenario["ai_required_for_official_plan"] = True
    scenario["official_learning_requires_ai"] = True
    scenario["prerequisites"] = build_scenario_prerequisites(item, side, side_basis)
    scenario["invalid_if"] = build_scenario_invalid_if(item, side, side_basis)
    scenario["postmarket_evidence_checks"] = build_scenario_postmarket_checks(side)
    scenario["point_basis_ref"] = build_scenario_point_basis_ref(item, side, side_basis)
    scenario["outcome_branch_version"] = SCENARIO_OUTCOME_BRANCH_VERSION
    scenario["outcome_branches"] = build_scenario_outcome_branches(scenario["action_type"])
    scenario["review_outcome_template"] = {
        "triggered": None,
        "trigger_time": "",
        "intraday_price_path": "",
        "activity_evidence_status": "",
        "sector_market_confirmation": "",
        "news_company_confirmation": "",
        "outcome_branch": "",
        "outcome": "",
        "lesson": "",
        "next_weight_adjustment": "",
    }
    scenario["learning_rule"] = "盘后只能由 AI 复盘通过的正式样本影响下一次排名权重；本情景不是交易指令。"
    return scenario


def scenario_action_type(key):
    # type: (str) -> str
    if key == "pullback_buy_or_replenish":
        return "buy_or_replenish"
    if key == "strength_profit_take_or_t":
        return "profit_take_or_t"
    if key == "risk_break":
        return "risk_control"
    return "wait"


def scenario_side_for_key(key):
    # type: (str) -> str
    if key == "pullback_buy_or_replenish":
        return "buy"
    if key == "strength_profit_take_or_t":
        return "sell"
    if key == "risk_break":
        return "risk"
    return "wait"


def scenario_side_basis(item, side):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
    side_key = side if side in ("buy", "sell", "risk") else ""
    if side_key and isinstance(point_basis.get(side_key), dict):
        return point_basis.get(side_key)
    return {}


def build_scenario_prerequisites(item, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> List[str]
    values = []
    values.extend(list_text_values(side_basis.get("prerequisites"), 5))
    if side == "buy":
        values.extend([
            "仍属于精选持仓/买入分配允许范围，且可用资金与风险预算支持参考股数。",
            "买入观察价不能只来自现价距离，必须对照历史盘面、行业/大盘、新闻/国际信息和公司事件。",
        ])
    elif side == "sell":
        values.extend([
            "必须有真实持仓和今日可卖数量；T+1/冻结数量不能计入可操作股数。",
            "止盈/做T必须对照趋势强度、行业同步性和是否可能过早处理。",
        ])
    elif side == "risk":
        values.extend([
            "必须有真实持仓和今日可卖数量；风险动作先区分技术假跌破与证据恶化。",
            "风险线必须对照成本、波动、行业/新闻/公司负反馈，不能只看单一价格。",
        ])
    else:
        values.extend([
            "没有足够互证或点位未触发时保持等待，不因观察池存在而扩大仓位。",
            "若盘中出现新证据，只能作为人工复核输入，不能自动执行。",
        ])
    values.extend([
        "历史交易/委托、盘面、行业大盘、国际/新闻、公司业绩公告和决策记忆需相互对照。",
        "关键证据缺口必须留给 AI/人工复核，不能被本地公式自动视为通过。",
    ])
    return unique_text_values(values, 8)


def build_scenario_invalid_if(item, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> List[str]
    values = []
    values.extend(list_text_values(side_basis.get("invalid_if"), 5))
    if side == "buy":
        values.extend([
            "触发买入观察后继续跌破风控价且不能快速收复。",
            "行业/大盘、新闻或公司事件与买入理由相反。",
        ])
    elif side == "sell":
        values.extend([
            "突破后趋势和行业/公司证据继续增强，原止盈距离显著过窄。",
            "只读持仓显示今日可卖数量不足或与计划不匹配。",
        ])
    elif side == "risk":
        values.extend([
            "跌破后快速收复且负面证据未确认。",
            "风险触发只来自默认比例，缺少行业/新闻/公司负反馈互证。",
        ])
    else:
        values.extend([
            "盘中出现强互证机会但等待规则没有识别原因。",
            "等待导致错过高质量样本且盘后复盘无法解释。",
        ])
    values.extend([
        "只读委托/成交或持仓快照与计划数量冲突。",
        "盘后 AI 学习样本显示同类情景连续失败且尚未重新校准。",
    ])
    return unique_text_values(values, 8)


def build_scenario_postmarket_checks(side):
    # type: (str) -> List[str]
    values = [
        "是否实际触发观察价、触发时间和触发后高低点。",
        "收盘价相对买入/止盈/风险线的位置。",
        "成交量、分时强弱和同类标的/行业 ETF 同步性。",
        "行业大盘、国际信息、新闻和公司事件是否验证或推翻盘前依据。",
        "只读委托/成交快照或同日归档是否支持当天操作过程；缺失时必须标记为证据缺口。",
        "真实持仓、今日可卖数量、可用资金是否与计划股数匹配。",
        "是否应写入成功/失败学习样本及下一次权重调整方向。",
    ]
    if side == "buy":
        values.extend([
            "触发后是否重新站回买入观察价。",
            "是否跌破风控价并形成买点失败。",
        ])
    elif side == "sell":
        values.extend([
            "触发后是否冲高回落并保护收益。",
            "是否明显跑输继续持有方案，构成过早处理。",
        ])
    elif side == "risk":
        values.extend([
            "跌破后是否继续下行或证据恶化。",
            "是否快速收复形成假跌破。",
        ])
    else:
        values.extend([
            "等待是否避免低质量动作。",
            "等待是否错过高质量机会及原因。",
        ])
    return unique_text_values(values, 10)


def build_scenario_point_basis_ref(item, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> Dict[str, Any]
    point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
    focus_items = list_text_values(side_basis.get("postmarket_review_focus_items"), 3)
    if len(focus_items) < 3:
        focus_items = build_scenario_postmarket_checks(side)[:3]
    return {
        "side": side,
        "basis_label": side_basis.get("label") or "",
        "basis_status": side_basis.get("status") or "",
        "basis_level": side_basis.get("level"),
        "basis_shares": side_basis.get("shares") or 0,
        "basis_reason": short_text(side_basis.get("local_formula_reason"), 120),
        "point_basis_summary": short_text(point_basis.get("summary"), 140),
        "activity_status": point_basis.get("activity_status") or "",
        "evidence_confidence": point_basis.get("evidence_confidence") or "",
        "evidence_point_adjustment": compact_evidence_point_adjustment_for_ai(
            point_basis.get("evidence_point_adjustment"),
            detail=True,
        ),
        "supported_checks": list_text_values(point_basis.get("supported_checks"), 3),
        "risk_flags": list_text_values(point_basis.get("risk_flags"), 4),
        "missing_cross_checks": list_text_values(point_basis.get("missing_cross_checks"), 4),
        "ai_review_questions": list_text_values(point_basis.get("ai_review_questions"), 3),
        "postmarket_review_focus_items": focus_items,
    }


def list_text_values(value, limit):
    # type: (Any, int) -> List[str]
    if not isinstance(value, list):
        return []
    result = []
    for item in value[:limit]:
        text = short_text(item, 120)
        if text:
            result.append(text)
    return result


def unique_text_values(values, limit):
    # type: (List[str], int) -> List[str]
    result = []
    seen = set()
    for value in values:
        text = short_text(value, 160)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= limit:
            break
    return result


def render_markdown(snapshot):
    # type: (Dict[str, Any]) -> str
    summary = snapshot.get("summary") or {}
    holdings_snapshot_context = snapshot.get("holdings_snapshot_context") if isinstance(snapshot.get("holdings_snapshot_context"), dict) else {}
    governance = snapshot.get("holding_plan_governance") if isinstance(snapshot.get("holding_plan_governance"), dict) else {}
    activity_report = snapshot.get("activity_evidence_report") if isinstance(snapshot.get("activity_evidence_report"), dict) else {}
    activity_counts = activity_report.get("counts") if isinstance(activity_report.get("counts"), dict) else {}
    activity_refresh = activity_report.get("last_refresh") if isinstance(activity_report.get("last_refresh"), dict) else {}
    activity_failure = activity_report.get("failure_diagnostic") if isinstance(activity_report.get("failure_diagnostic"), dict) else {}
    activity_connection = activity_failure.get("activity_connection_probe") if isinstance(activity_failure.get("activity_connection_probe"), dict) else {}
    historical_contract = snapshot.get("historical_activity_contract_report") if isinstance(snapshot.get("historical_activity_contract_report"), dict) else {}
    historical_contract_summary = historical_contract.get("summary") if isinstance(historical_contract.get("summary"), dict) else {}
    blocker_report = snapshot.get("cross_evidence_blocker_report") if isinstance(snapshot.get("cross_evidence_blocker_report"), dict) else {}
    blocker_summary = blocker_report.get("summary") if isinstance(blocker_report.get("summary"), dict) else {}
    review_queue = snapshot.get("cross_evidence_review_queue") if isinstance(snapshot.get("cross_evidence_review_queue"), dict) else {}
    review_queue_summary = review_queue.get("summary") if isinstance(review_queue.get("summary"), dict) else {}
    ai_context_expansion = snapshot.get("ai_context_expansion") if isinstance(snapshot.get("ai_context_expansion"), dict) else {}
    ai_context_summary = ai_context_expansion.get("summary") if isinstance(ai_context_expansion.get("summary"), dict) else {}
    generation_archive = snapshot.get("generation_archive") if isinstance(snapshot.get("generation_archive"), dict) else {}
    items = snapshot.get("items") or []
    lines = [
        "# AShare Copilot 盘前持仓计划 {}".format(snapshot.get("trading_date")),
        "",
        "- 生成时间（{}）：{}".format(snapshot.get("time_zone_label") or CHINA_TIME_LABEL, snapshot.get("generated_at")),
        "- 生成留档：run {}；JSON {}；Markdown {}；账本 {}".format(
            generation_archive.get("run_id") or "--",
            generation_archive.get("archive_json_path") or "--",
            generation_archive.get("archive_markdown_path") or "--",
            generation_archive.get("ledger_path") or "--",
        ),
        "- 来源看板：{}".format(snapshot.get("dashboard_url")),
        "- 对应盘前简报：{}".format(snapshot.get("premarket_report_path") if snapshot.get("premarket_report_available") else "未找到"),
        "- 入选/来源：{} / {}".format(summary.get("included_count"), summary.get("source_total")),
        "- 核心/扩展：{} / {}".format(summary.get("core_included_count"), summary.get("extended_included_count")),
        "- 席位机制：推荐持仓 {} / 目标 {}，总复核 {} / 上限 {}，自动减法剔除 {}".format(
            governance.get("recommended_holding_count") or "--",
            governance.get("recommended_holding_target") or "--",
            governance.get("review_row_count") or "--",
            governance.get("review_row_limit") or "--",
            governance.get("automatic_subtraction_count") or 0,
        ),
        "- 样本池边界：{}".format(governance.get("sample_pool_policy") or summary.get("sample_pool_policy") or "观察池只是样本池，不等同于推荐持仓。"),
        "- 每日减法：{}".format(governance.get("daily_rebalance_policy") or summary.get("daily_rebalance_policy") or "每天重新排序，只保留小席位计划。"),
        "- 入选前证据预审：调整 {}，上调 {}，下调 {}，冲突 {}，缺口 {}".format(
            governance.get("evidence_rank_adjustment_count") or 0,
            governance.get("evidence_rank_positive_count") or 0,
            governance.get("evidence_rank_negative_count") or 0,
            governance.get("evidence_rank_conflict_count") or 0,
            governance.get("evidence_rank_missing_count") or 0,
        ),
        "- 本地宽基市场对照：{}，样本 {} 只，最新日期 {}，20日中位 {}%，20日上涨占比 {}%；{}".format(
            "已读取" if summary.get("market_benchmark_available") else "缺失",
            summary.get("market_benchmark_sample_code_count") or 0,
            summary.get("market_benchmark_latest_trade_date") or "--",
            summary.get("market_benchmark_pct_20d_median") if summary.get("market_benchmark_pct_20d_median") is not None else "--",
            summary.get("market_benchmark_pct_20d_positive_ratio") if summary.get("market_benchmark_pct_20d_positive_ratio") is not None else "--",
            summary.get("market_benchmark_policy") or "行业/大盘对照会保留为证据缺口。",
        ),
        "- 买入资金：只分配给推荐持仓且有当日研究候选信号支持的行",
        "- 决策状态：{}（正式人工参考：{}）".format(
            snapshot.get("decision_status_label") or snapshot.get("decision_status") or "--",
            "是" if snapshot.get("official_manual_reference") else "否",
        ),
        "- 委托/成交活动快照：{}，覆盖代码 {}，委托 {}，成交 {}".format(
            "已读取" if summary.get("activity_snapshot_available") else "缺失",
            summary.get("activity_snapshot_code_count") or 0,
            summary.get("activity_snapshot_order_count") or 0,
            summary.get("activity_snapshot_trade_count") or 0,
        ),
        "- 历史委托/成交归档：快照 {}，覆盖代码 {}".format(
            summary.get("activity_archive_snapshot_count") or 0,
            summary.get("activity_historical_code_count") or 0,
        ),
        "- Historical activity contract: ok {}; evidence_ready {}; days {}/{}; broker_verified_backfill {}; forbidden_substitutes {}".format(
            historical_contract.get("contract_ok"),
            historical_contract_summary.get("evidence_ready"),
            historical_contract_summary.get("distinct_archive_days") or 0,
            historical_contract_summary.get("required_distinct_archive_days") or 0,
            historical_contract_summary.get("verified_historical_backfill"),
            len(historical_contract.get("forbidden_substitute_keys") or []),
        ),
        "- 委托/成交证据状态：{}；{}；当前快照日期 {}，最近归档日期 {}".format(
            summary.get("activity_evidence_label") or summary.get("activity_evidence_status") or "未知",
            summary.get("activity_evidence_message") or "--",
            summary.get("activity_snapshot_date") or "--",
            summary.get("activity_latest_archive_date") or "--",
        ),
        "- 委托/成交证据报告：缺口 {} / {}，推荐缺口 {}，当前日支持 {}，同日归档支持 {}，上次刷新 {}".format(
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
        "- Activity connect-only preflight: status {}; connection_ok {}; attempts {}; not_activity_evidence {}".format(
            activity_connection.get("status") or "--",
            activity_connection.get("connection_ok"),
            activity_connection.get("attempt_count") or 0,
            (activity_connection.get("safety_boundary") or {}).get("connection_probe_is_not_activity_evidence") if isinstance(activity_connection.get("safety_boundary"), dict) else "--",
        ),
        "- 盘前补证队列：{} 条，只是缺口排队，不是证据".format(
            len((snapshot.get("research_gap_work_queue") or {}).get("work_queue") or []) if isinstance(snapshot.get("research_gap_work_queue"), dict) else 0
        ),
        "- AI 审核：{}".format((snapshot.get("ai_review") or {}).get("status") or "unknown"),
        "- AI context expansion queue: ready {}; items {}; complete {}; categories {}".format(
            ai_context_expansion.get("ready") if "ready" in ai_context_expansion else "--",
            ai_context_summary.get("item_count") if "item_count" in ai_context_summary else 0,
            ai_context_summary.get("complete_item_count") if "complete_item_count" in ai_context_summary else 0,
            ", ".join([str(item) for item in (ai_context_summary.get("categories") or [])[:6]]) or "--",
        ),
        "- AI 门槛：{}".format(snapshot.get("official_reference_policy") or "AI 复核成功后才标记为正式人工参考。"),
        "",
    ]
    lines.insert(5, "- Holdings snapshot quality: available {}; reported_available {}; valid {}; usable {}; quality {}; status {}; message {}".format(
        holdings_snapshot_context.get("available"),
        holdings_snapshot_context.get("reported_available"),
        holdings_snapshot_context.get("valid"),
        holdings_snapshot_context.get("usable_for_constraints"),
        holdings_snapshot_context.get("quality") or "--",
        holdings_snapshot_context.get("status") or "--",
        holdings_snapshot_context.get("message") or "--",
    ))
    if holdings_snapshot_context.get("latest_valid_reference_snapshot_available"):
        lines.insert(6, "- Latest valid holdings reference: date {}; age_days {}; positions {}; total_asset {}; cash {}; usable_for_current_constraints {}; policy {}".format(
            holdings_snapshot_context.get("latest_valid_reference_snapshot_date") or "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") if holdings_snapshot_context.get("latest_valid_reference_snapshot_age_days") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_position_count") or 0,
            holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") if holdings_snapshot_context.get("latest_valid_reference_snapshot_total_asset") is not None else "--",
            holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") if holdings_snapshot_context.get("latest_valid_reference_snapshot_cash") is not None else "--",
            holdings_snapshot_context.get("reference_snapshot_usable_for_current_constraints"),
            holdings_snapshot_context.get("latest_valid_reference_snapshot_policy") or "--",
        ))
    lines.extend(render_decision_lineage_markdown(snapshot.get("decision_lineage")))
    lines.extend(render_ai_context_expansion_markdown(ai_context_expansion, "AI Context Expansion Queue"))
    lines.extend([
        "## 行动边界",
        "",
        "- 本文件是本地人工复核计划，不是交易指令。",
        "- 保存提醒线只会写本地 watchlist.yaml，不会触发券商操作。",
        "- AI 只允许读取本文件里的压缩依据包，不读取原始 tick 或密码。",
        "",
        "## 明细",
        "",
    ])
    if activity_failure:
        lines.append("- Activity failure diagnostic: status={} audit_status={} message={} next_probe={}".format(
            activity_failure.get("status") or "--",
            activity_failure.get("audit_status") or "--",
            activity_failure.get("message") or "--",
            activity_failure.get("next_probe_command") or "--",
        ))
        lines.append("")
    gap_context = snapshot.get("research_gap_work_queue") if isinstance(snapshot.get("research_gap_work_queue"), dict) else {}
    gap_queue = gap_context.get("work_queue") if isinstance(gap_context.get("work_queue"), list) else []
    if gap_queue:
        lines.extend([
            "## 盘前补证队列（不是证据）",
            "",
        ])
        for item in gap_queue[:8]:
            if not isinstance(item, dict):
                continue
            lines.append("- #{} {} {}：缺口 {}，可补 {}，等待 {}，主要缺口 {}".format(
                item.get("plan_rank") or "--",
                item.get("code") or "",
                item.get("name") or "",
                item.get("todo_count") or 0,
                "；".join(str(value) for value in (item.get("immediate_research_actions") or [])[:2]) or "--",
                "；".join(str(value) for value in (item.get("waiting_on") or [])[:2]) or "--",
                "；".join(str(value) for value in (item.get("top_gaps") or [])[:3]) or "--",
            ))
        lines.append("")
    for index, item in enumerate(items, start=1):
        evidence = item.get("decision_evidence") or {}
        lines.append("### {}. {} {}".format(index, item.get("code") or "", item.get("name") or ""))
        lines.append("")
        lines.append("- 层级：{} #{} / {}".format("核心" if item.get("plan_core") else "扩展", item.get("plan_rank"), item.get("plan_source_label") or "--"))
        lines.append("- 入选理由：{}".format(item.get("plan_reason") or "--"))
        lines.append("- 入选前证据预审：分数 {} / 置信度 {} / 排序修正 {:+.0f} / 互证 {} 冲突 {} 待审 {} 缺口 {} / {}".format(
            item.get("preselection_evidence_score") if item.get("preselection_evidence_score") is not None else "--",
            item.get("preselection_evidence_confidence") or "--",
            number_or_zero(item.get("preselection_rank_adjustment")),
            int_number(item.get("preselection_supported_count")),
            int_number(item.get("preselection_conflict_count")),
            int_number(item.get("preselection_needs_review_count")),
            int_number(item.get("preselection_missing_count")),
            item.get("preselection_evidence_summary") or "--",
        ))
        if item.get("preselection_adaptive_review_count") or item.get("adaptive_review_summary"):
            lines.append("- 自适应复核：预审 {} 项；{}".format(
                item.get("preselection_adaptive_review_count") or 0,
                item.get("adaptive_review_summary") or item.get("preselection_adaptive_review_summary") or "--",
            ))
        lines.append("- 价格/持仓：{} / {} 股，可用 {} 股".format(item.get("latest_price"), item.get("position"), item.get("available_position")))
        lines.append("- 扫描买入：{} / {} 股 / 约 {}".format(item.get("planned_buy_price") or "--", item.get("buy_shares") or "--", item.get("planned_buy_value") or "--"))
        lines.append("- 止盈观察：{} / 可卖 {} 股".format(item.get("planned_sell_price") or "--", item.get("sell_shares") or "--"))
        lines.append("- 风控观察：{} / 可卖 {} 股".format(item.get("planned_risk_price") or "--", item.get("risk_shares") or "--"))
        lines.append("- 仓位参考：{}".format(item.get("position_reference") or "--"))
        lines.append("- 多因子依据：{} / {} / {}".format(evidence.get("score") or "--", evidence.get("confidence") or "--", evidence.get("rationale_summary") or "--"))
        priority_text = item.get("evidence_priority_status", {}).get("text") if isinstance(item.get("evidence_priority_status"), dict) else ""
        if not priority_text:
            priority_text = evidence_priority_text(evidence, item.get("point_basis"))
        if priority_text:
            lines.append("- 依据优先级状态：{}".format(priority_text))
        decision_chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
        if decision_chain.get("summary"):
            lines.append("- Decision basis chain: {}".format(decision_chain.get("summary")))
        factor_lines = compact_evidence_factors(evidence)
        if factor_lines:
            lines.append("- 依据明细：{}".format("；".join(factor_lines)))
        cross_check_lines = compact_cross_check_matrix(evidence)
        if cross_check_lines:
            lines.append("- 交叉验证状态：{}".format("；".join(cross_check_lines)))
        cross_evidence_lines = compact_cross_evidence_checks(evidence)
        if cross_evidence_lines:
            lines.append("- 跨证据对照：{}".format("；".join(cross_evidence_lines)))
        blocker = item.get("cross_evidence_blocker") if isinstance(item.get("cross_evidence_blocker"), dict) else {}
        if blocker:
            pair_keys = [
                str(pair.get("key") or "")
                for pair in (blocker.get("unresolved_pairs") or [])[:4]
                if isinstance(pair, dict) and pair.get("key")
            ]
            lines.append("- Cross-evidence blockers: {} unresolved; {}".format(
                blocker.get("unresolved_pair_count") or 0,
                ", ".join(pair_keys) or blocker.get("summary") or "--",
            ))
        adaptive_review_lines = compact_adaptive_review_lines(evidence.get("adaptive_review_queue") or item.get("adaptive_review_queue") or [])
        if adaptive_review_lines:
            lines.append("- 自适应追问：{}".format("；".join(adaptive_review_lines)))
        missing = evidence.get("missing_cross_checks") or []
        if missing:
            lines.append("- 待补交叉验证：{}".format("；".join(str(value) for value in missing[:6])))
        if number_or_zero(item.get("memory_rank_adjustment")) != 0:
            lines.append("- 复盘学习修正：{:+.0f} / {}".format(number_or_zero(item.get("memory_rank_adjustment")), item.get("memory_rank_reason") or "--"))
        scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
        if scenario:
            lines.append("- 日内主情景：{}（人工复核，不自动执行）".format(scenario.get("primary_action") or "--"))
            for scenario_item in (scenario.get("scenarios") or [])[:3]:
                if not isinstance(scenario_item, dict):
                    continue
                lines.append(
                    "  - {}：{}；{}；成功复盘：{}；失败复盘：{}".format(
                        scenario_item.get("label") or "--",
                        scenario_item.get("trigger") or "--",
                        scenario_item.get("manual_review_action") or "--",
                        scenario_item.get("success_review") or "--",
                        scenario_item.get("failure_review") or "--",
                    )
                )
                if scenario_item.get("prerequisites"):
                    lines.append("    - 前提：{}".format("；".join(str(value) for value in (scenario_item.get("prerequisites") or [])[:3])))
                if scenario_item.get("invalid_if"):
                    lines.append("    - 失效：{}".format("；".join(str(value) for value in (scenario_item.get("invalid_if") or [])[:3])))
                point_ref = scenario_item.get("point_basis_ref") if isinstance(scenario_item.get("point_basis_ref"), dict) else {}
                focus_items = point_ref.get("postmarket_review_focus_items") if isinstance(point_ref.get("postmarket_review_focus_items"), list) else []
                if focus_items:
                    lines.append("    - Postmarket point-basis focus: {}".format("; ".join(str(value) for value in focus_items[:3])))
                outcome = scenario_item.get("outcome_branches") if isinstance(scenario_item.get("outcome_branches"), dict) else {}
                branches = outcome.get("branches") if isinstance(outcome.get("branches"), list) else []
                if branches:
                    branch_text = []
                    for branch in branches[:4]:
                        if isinstance(branch, dict):
                            branch_text.append("{}: {}".format(branch.get("key") or "--", branch.get("label") or "--"))
                    if branch_text:
                        lines.append("    - Outcome branches: {}".format("; ".join(branch_text)))
                if scenario_item.get("postmarket_evidence_checks"):
                    lines.append("    - 盘后核验：{}".format("；".join(str(value) for value in (scenario_item.get("postmarket_evidence_checks") or [])[:4])))
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def compact_evidence_factors(evidence):
    # type: (Dict[str, Any]) -> List[str]
    if not isinstance(evidence, dict):
        return []
    factors = evidence.get("factors") if isinstance(evidence.get("factors"), list) else []
    result = []
    for item in factors[:6]:
        if not isinstance(item, dict):
            continue
        label = item.get("label") or item.get("key") or "--"
        score = item.get("score")
        evidence_count = len(item.get("evidence") or [])
        missing_count = len(item.get("missing_inputs") or [])
        result.append("{} {} 证据{} 缺口{}".format(label, score if score is not None else "--", evidence_count, missing_count))
    return result


def compact_cross_check_matrix(evidence):
    # type: (Dict[str, Any]) -> List[str]
    if not isinstance(evidence, dict):
        return []
    matrix = evidence.get("cross_check_matrix") if isinstance(evidence.get("cross_check_matrix"), list) else []
    result = []
    for item in matrix[:6]:
        if not isinstance(item, dict):
            continue
        label = item.get("label") or "--"
        status = item.get("status") or "missing"
        result.append("{}={}".format(label, "已覆盖" if status == "covered" else "缺失"))
    return result


def compact_cross_evidence_checks(evidence):
    # type: (Dict[str, Any]) -> List[str]
    if not isinstance(evidence, dict):
        return []
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    result = []
    for item in checks[:6]:
        if not isinstance(item, dict):
            continue
        label = item.get("label") or "--"
        status = item.get("status") or "missing"
        finding = item.get("finding") or ""
        result.append("{}={} {}".format(label, cross_evidence_status_text(status), finding))
    return result


def cross_evidence_status_text(status):
    # type: (Any) -> str
    value = str(status or "")
    if value == "supported":
        return "互证"
    if value == "conflict":
        return "冲突"
    if value == "needs_ai_review":
        return "待审"
    return "缺失"


def compact_adaptive_review_lines(queue):
    # type: (Any) -> List[str]
    values = queue if isinstance(queue, list) else []
    result = []
    for item in values[:4]:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("key") or "--"
        question = item.get("ai_question") or item.get("why") or ""
        result.append("{}：{}".format(short_text(title, 32), short_text(question, 70)))
    return result


def number_or_zero(value):
    # type: (Any) -> float
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def int_number(value):
    # type: (Any) -> int
    return int(number_or_zero(value))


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
