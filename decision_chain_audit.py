import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request
from datetime import time
from pathlib import Path
from typing import Any, Dict, List

import yaml

from analysis.review_contract import (
    CONTRACT_VERSION as AI_REVIEW_CONTRACT_VERSION,
    MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
    STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
)
from analysis.decision_lineage import DECISION_LINEAGE_VERSION
from analysis.decision_basis_contract import (
    CONTRACT_VERSION as DECISION_BASIS_CONTRACT_VERSION,
    POINT_EVIDENCE_ADJUSTMENT_VERSION as DECISION_BASIS_POINT_EVIDENCE_ADJUSTMENT_VERSION,
)
from analysis.decision_basis_chain import (
    DECISION_BASIS_CHAIN_VERSION,
    decision_basis_chain_ok,
)
from analysis.cross_evidence_matrix import (
    PAIRWISE_CROSS_EVIDENCE_VERSION,
    pairwise_matrix_ok,
)
from analysis.decision_evidence import REQUIRED_CROSS_CHECKS
from analysis.evidence_priority import EVIDENCE_PRIORITY_VERSION
from analysis.objective_evidence import OBJECTIVE_EVIDENCE_CONTRACT_VERSION
from analysis.learning_rank_contract import (
    LEARNING_RANK_CONTRACT_VERSION,
    learning_rank_contract_ok,
)
from analysis.activity_scenario_contract import (
    ACTIVITY_SCENARIO_CONTRACT_VERSION,
    activity_scenario_contract_ok,
)
from analysis.activity_scenario_evidence import (
    ACTIVITY_SCENARIO_EVIDENCE_VERSION,
    activity_scenario_evidence_ok,
)
from analysis.intraday_trigger_evidence import (
    INTRADAY_TRIGGER_EVIDENCE_VERSION,
    intraday_trigger_evidence_ok,
)
from analysis.inferred_activity import (
    INFERRED_ACTIVITY_VERSION,
    inferred_activity_ok,
)
from analysis.evidence_learning_attribution import (
    EVIDENCE_LEARNING_ATTRIBUTION_VERSION,
    evidence_learning_attribution_ok,
)
from analysis.inference_learning_bridge import (
    INFERENCE_LEARNING_BRIDGE_VERSION,
    inference_learning_bridge_ok,
)
from analysis.scenario_outcome_contract import (
    SCENARIO_OUTCOME_BRANCH_VERSION,
    scenario_outcome_branches_ok,
)
from analysis.ai_context_expansion import (
    AI_CONTEXT_EXPANSION_VERSION,
    active_context_scope_summary,
    ai_context_expansion_ok,
)
from analysis.historical_activity_contract import (
    HISTORICAL_ACTIVITY_CONTRACT_VERSION,
    historical_activity_contract_ok,
)
from analysis.holding_snapshot_quality import (
    HOLDINGS_SNAPSHOT_QUALITY_VERSION,
    build_holdings_snapshot_context,
    holdings_snapshot_context_ok,
)
from analysis.cross_evidence_review_queue import REVIEW_QUEUE_VERSION as CROSS_EVIDENCE_REVIEW_QUEUE_VERSION
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now, china_now_text, china_today


DEFAULT_BASE_URL = "http://127.0.0.1:8765"
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_RESEARCH_GAP_REPORT = PROJECT_DIR / "reports" / "research_gaps" / "research-gaps-latest.yaml"
DEFAULT_HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_PREMARKET_REPORT_DIR = PROJECT_DIR / "reports" / "premarket"
DEFAULT_POSTMARKET_REPORT_DIR = PROJECT_DIR / "reports" / "postmarket"
DEFAULT_ACTIVITY_FAILURE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.yaml"
DEFAULT_ACTIVITY_INTERFACE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "qmt-activity-interface-latest.yaml"
DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_ACTIVITY_PARSER_PROBE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-parser-probe-latest.yaml"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_DAILY_ACTIVITY_ARCHIVE_PLAN = PROJECT_DIR / "reports" / "activity_evidence" / "daily-activity-archive-plan-latest.yaml"
DEFAULT_HISTORICAL_ACTIVITY_CONTRACT_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "historical-activity-contract-latest.yaml"
DEFAULT_QMT_SUPPORT_REQUEST_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "qmt-support-request-latest.yaml"
DEFAULT_ACTIVITY_RECOVERY_PLAN_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-recovery-plan-latest.yaml"
DEFAULT_LEARNING_LOOP_PROBE_REPORT = PROJECT_DIR / "reports" / "learning_loop" / "learning-loop-probe-latest.json"
DEFAULT_QMT_RUNTIME_REPORT = PROJECT_DIR / "reports" / "qmt_runtime" / "qmt-runtime-latest.yaml"
DEFAULT_PREOPEN_CONTROL_REPORT = PROJECT_DIR / "reports" / "preopen" / "preopen-control-latest.json"
DEFAULT_PREOPEN_FIXED_REFERENCE_MANIFEST = PROJECT_DIR / "reports" / "preopen" / "fixed-reference-manifest-latest.json"
DEFAULT_POSTMARKET_LEARNING_READINESS_REPORT = PROJECT_DIR / "reports" / "postmarket" / "postmarket-learning-readiness-latest.yaml"
DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.yaml"
DEFAULT_CROSS_EVIDENCE_REVIEW_QUEUE_REPORT = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-review-queue-latest.yaml"
DEFAULT_HOLDING_PLAN_SNAPSHOT_SCRIPT = PROJECT_DIR / "holding_plan_snapshot.py"
DEFAULT_HOLDING_PLAN_SNAPSHOT_WRAPPER = PROJECT_DIR / "run_holding_plan_snapshot.ps1"
DEFAULT_POSTMARKET_REVIEW_WRAPPER = PROJECT_DIR / "run_postmarket_review.ps1"

REQUIRED_BASIS_KEYS = [
    "position_cash_and_risk",
    "historical_price_action",
    "sector_market_structure",
    "global_macro_and_news",
    "company_fundamentals_events",
    "trading_memory_and_activity",
]

FORMAL_WORKFLOW_CONTRACT_VERSION = "2026-07-04-formal-decision-workflow-v1"
MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS = 20
SCENARIO_CONTRACT_VERSION = "2026-07-05-scenario-learning-outcome-v2"
POINT_EVIDENCE_ADJUSTMENT_VERSION = "2026-07-05-point-evidence-applied-v1"
POSTMARKET_ACTIVITY_GAP_POLICY_VERSION = "2026-07-05-postmarket-activity-gap-policy-v1"
POSTMARKET_REVIEW_READY_TIME = time(15, 30)


def postmarket_due_for_target(target_date):
    # type: (str) -> bool
    if not target_date:
        return False
    today = china_today()
    if target_date < today:
        return True
    if target_date > today:
        return False
    return china_now().time() >= POSTMARKET_REVIEW_READY_TIME


def postmarket_due_status(target_date):
    # type: (str) -> str
    if not target_date:
        return "no_target"
    today = china_today()
    if target_date > today:
        return "not_due_future_trading_date"
    if target_date == today and china_now().time() < POSTMARKET_REVIEW_READY_TIME:
        return "not_due_before_postmarket_window"
    return "due"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    if args.direct:
        payloads = fetch_direct_payloads()
    else:
        try:
            payloads = fetch_payloads(args.base_url, args.timeout)
        except RuntimeError as exc:
            if args.json:
                print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                print("AShare Copilot 决策链路审计")
                print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
                print("无法读取本地看板：{}".format(exc))
                print("请先运行：.\\open_dashboard.ps1，或使用：python decision_chain_audit.py --direct")
            return 2

    output = build_output(payloads)
    if args.direct:
        output["runtime"]["audit_source"] = "direct_local_payloads"
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(output)
    if args.strict and output.get("overall_status") != "ready":
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 决策链路只读审计")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0, help="每个接口请求超时秒数，默认 12")
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于复制或自动检查")
    parser.add_argument("--strict", action="store_true", help="只要有 warning/missing 就返回非 0")
    parser.add_argument("--direct", action="store_true", help="不启动/读取 HTTP 看板，直接用本地文件构建审计 payload")
    return parser.parse_args()


def fetch_direct_payloads():
    # type: () -> Dict[str, Any]
    from local_dashboard_payloads import build_direct_dashboard_payloads

    return build_direct_dashboard_payloads()


def fetch_payloads(base_url, timeout):
    # type: (str, float) -> Dict[str, Any]
    return {
        "state": fetch_json(base_url, "/api/state", timeout),
        "daily_plan": fetch_json(base_url, "/api/daily-plan", timeout),
        "analysis_context": fetch_json(base_url, "/api/analysis-context", timeout),
        "external_notes": fetch_json(base_url, "/api/external-notes-status", timeout),
        "premarket": fetch_json(base_url, "/api/premarket-readiness", timeout),
        "trading_memory": fetch_json(base_url, "/api/trading-memory-status", timeout),
        "holdings": fetch_json(base_url, "/api/holdings-status", timeout),
        "ai_readiness": fetch_optional_json(base_url, "/api/ai-readiness", timeout),
    }


def fetch_optional_json(base_url, path, timeout):
    # type: (str, str, float) -> Dict[str, Any]
    try:
        return fetch_json(base_url, path, timeout)
    except RuntimeError as exc:
        return {"available": False, "error": str(exc)}


def fetch_json(base_url, path, timeout):
    # type: (str, str, float) -> Dict[str, Any]
    url = base_url.rstrip("/") + path
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise RuntimeError("{} 请求失败：{}".format(url, getattr(exc, "reason", exc)))
    except Exception as exc:
        raise RuntimeError("{} 请求失败：{}".format(url, exc))
    try:
        data = json.loads(raw)
    except Exception as exc:
        raise RuntimeError("{} 返回内容不是 JSON：{}".format(url, exc))
    if not isinstance(data, dict):
        raise RuntimeError("{} 返回内容格式异常。".format(url))
    return data


def build_output(payloads):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    daily_plan = payloads.get("daily_plan") or {}
    summary = dict_or_empty(daily_plan.get("summary"))
    items = list_or_empty(daily_plan.get("items"))
    checks = [
        check_recommendation_boundary(summary, items),
        check_holding_recommendation_contract(summary, items),
        check_ai_review_contract(summary),
        check_formal_workflow_contract(summary),
        check_decision_basis_contract(summary),
        check_ai_readiness(summary, payloads.get("ai_readiness") or {}),
        check_qmt_runtime_diagnostic(DEFAULT_QMT_RUNTIME_REPORT),
        check_preopen_opening_handoff_contract(DEFAULT_PREOPEN_CONTROL_REPORT),
        check_preopen_fixed_reference_manifest(DEFAULT_PREOPEN_FIXED_REFERENCE_MANIFEST),
        check_basis_priority(summary, items),
        check_decision_basis_chain(summary, items),
        check_formal_decision_basis_chain_package(payloads.get("premarket") or {}),
        check_formal_evidence_priority_package(payloads.get("premarket") or {}),
        check_formal_pairwise_cross_evidence_package(payloads.get("premarket") or {}),
        check_row_evidence(summary, items, DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT),
        check_cross_evidence_review_queue(DEFAULT_CROSS_EVIDENCE_REVIEW_QUEUE_REPORT),
        check_point_basis(summary, items),
        check_point_evidence_adjustment(summary, items),
        check_source_coverage(summary, payloads.get("external_notes") or {}, load_research_gap_report(DEFAULT_RESEARCH_GAP_REPORT)),
        check_activity_evidence(summary, payloads.get("premarket") or {}),
        check_activity_interface_capability(DEFAULT_ACTIVITY_INTERFACE_REPORT, DEFAULT_ACTIVITY_FAILURE_REPORT),
        check_activity_parser_probe(DEFAULT_ACTIVITY_PARSER_PROBE_REPORT),
        check_historical_activity_contract(DEFAULT_HISTORICAL_ACTIVITY_CONTRACT_REPORT),
        check_historical_activity_contract_package(payloads.get("premarket") or {}),
        check_historical_activity_coverage(summary, DEFAULT_ACTIVITY_FAILURE_REPORT, DEFAULT_ACTIVITY_INTERFACE_REPORT),
        check_activity_evidence_report_package(payloads.get("premarket") or {}),
        check_objective_evidence_contract_package(payloads.get("premarket") or {}),
        check_scenario_contract_package(payloads.get("premarket") or {}),
        check_decision_lineage_package(payloads.get("premarket") or {}),
        check_activity_failure_diagnostic(DEFAULT_ACTIVITY_FAILURE_REPORT),
        check_activity_connection_probe(DEFAULT_ACTIVITY_CONNECTION_PROBE_REPORT),
        check_qmt_support_request_artifact(DEFAULT_QMT_SUPPORT_REQUEST_REPORT),
        check_activity_recovery_plan(DEFAULT_ACTIVITY_RECOVERY_PLAN_REPORT),
        check_daily_activity_archive_plan(DEFAULT_DAILY_ACTIVITY_ARCHIVE_PLAN),
        check_cross_evidence_review_queue_package(payloads.get("premarket") or {}),
        check_ai_context_expansion_queue_package(payloads.get("premarket") or {}),
        check_ai_gate(summary, payloads.get("premarket") or {}),
        check_premarket_freeze(payloads.get("premarket") or {}),
        check_holding_snapshot_quality_package(payloads.get("premarket") or {}),
        check_official_plan_overwrite_protection(payloads.get("premarket") or {}),
        check_postmarket_learning(summary, payloads.get("trading_memory") or {}, payloads.get("premarket") or {}),
        check_postmarket_learning_readiness(DEFAULT_POSTMARKET_LEARNING_READINESS_REPORT),
        check_postmarket_official_learning_contract(payloads.get("premarket") or {}, DEFAULT_POSTMARKET_LEARNING_READINESS_REPORT, DEFAULT_POSTMARKET_REVIEW_WRAPPER),
        check_postmarket_wrapper_safety(DEFAULT_POSTMARKET_REVIEW_WRAPPER),
        check_evidence_learning_attribution_package(payloads.get("premarket") or {}),
        check_intraday_trigger_evidence_package(payloads.get("premarket") or {}),
        check_inferred_activity_package(payloads.get("premarket") or {}),
        check_inference_learning_bridge_package(payloads.get("premarket") or {}),
        check_activity_scenario_contract_package(payloads.get("premarket") or {}),
        check_activity_scenario_evidence_package(payloads.get("premarket") or {}),
        check_learning_rank_contract_package(payloads.get("premarket") or {}),
        check_learning_loop_probe(DEFAULT_LEARNING_LOOP_PROBE_REPORT),
        check_analysis_context_split(payloads.get("analysis_context") or {}),
        check_holdings_context(payloads.get("holdings") or {}),
    ]
    status_counts = count_statuses(checks)
    overall = "ready"
    if status_counts.get("missing", 0) > 0:
        overall = "missing"
    elif status_counts.get("warning", 0) > 0:
        overall = "warning"
    return {
        "ok": True,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall_status": overall,
        "overall_label": status_label(overall),
        "status_counts": status_counts,
        "checks": checks,
        "runtime": compact_runtime(payloads.get("state") or {}),
        "disclaimer": "只读决策链路审计；不运行流水线、不联网、不查询交易密码、不调用 AI、不生成交易指令。",
    }


def check_recommendation_boundary(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    recommended = int_number(summary.get("recommended_holding_count") or summary.get("core_included_count"))
    recommended_limit = int_number(summary.get("recommended_holding_limit") or summary.get("core_target") or 8)
    recommended_hard_limit = int_number(summary.get("recommended_holding_hard_limit") or recommended_limit or 8)
    review_count = int_number(summary.get("included_count") or summary.get("review_row_count") or len(items))
    review_limit = int_number(summary.get("max_items") or summary.get("review_hard_limit") or 15)
    review_hard_limit = int_number(summary.get("review_hard_limit") or review_limit or 15)
    obs_source = bool(summary.get("observation_pool_is_recommendation_source"))
    candidate_signal_only = bool(summary.get("recommended_from_candidate_signal_only"))
    requires_candidate_signal = bool(summary.get("buy_allocation_requires_candidate_signal"))
    non_core_buy_rows = []
    core_without_candidate = []
    core_without_candidate_signal = []
    restricted_core_rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        suggestion = dict_or_empty(item.get("suggestion"))
        buy_shares = int_number(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares"))
        if not item.get("plan_core") and buy_shares > 0:
            non_core_buy_rows.append(item.get("code") or "")
        if item.get("plan_core") and not item.get("buy_allocation_eligible") and buy_shares > 0:
            core_without_candidate.append(item.get("code") or "")
        if item.get("plan_core") and int_number(item.get("candidate_score")) <= 0:
            core_without_candidate_signal.append(item.get("code") or "")
        access = dict_or_empty(item.get("market_access"))
        if item.get("plan_core") and access.get("restricted"):
            restricted_core_rows.append(item.get("code") or "")
    ready = (
        recommended <= recommended_limit
        and recommended <= recommended_hard_limit
        and review_count <= review_limit
        and review_count <= review_hard_limit
        and not obs_source
        and not non_core_buy_rows
        and not core_without_candidate_signal
        and not restricted_core_rows
        and candidate_signal_only
        and requires_candidate_signal
        and bool(summary.get("buy_allocation_core_only"))
    )
    status = "ready" if ready else "missing"
    return check(
        "recommendation_boundary",
        "推荐持仓与观察池边界",
        status,
        "推荐 {} / 上限 {}，总复核 {} / 上限 {}，来源样本 {}，自动剔除 {}。".format(
            recommended,
            recommended_limit,
            review_count,
            review_limit,
            int_number(summary.get("source_total")),
            int_number(summary.get("overflow_count")),
        ),
        [
            "observation_pool_is_recommendation_source={}".format(bool(summary.get("observation_pool_is_recommendation_source"))),
            "buy_allocation_core_only={}".format(bool(summary.get("buy_allocation_core_only"))),
            "recommended_from_candidate_signal_only={}".format(candidate_signal_only),
            "buy_allocation_requires_candidate_signal={}".format(requires_candidate_signal),
            "non_core_buy_rows={}".format(",".join(non_core_buy_rows) or "none"),
            "core_without_candidate_buy={}".format(",".join(core_without_candidate) or "none"),
            "core_without_candidate_signal={}".format(",".join(core_without_candidate_signal) or "none"),
            "restricted_core_rows={}".format(",".join(restricted_core_rows) or "none"),
        ],
        "只把小的推荐持仓组作为买入分配表；观察池只提供样本和证据。",
    )


def check_holding_recommendation_contract(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    contract = dict_or_empty(summary.get("holding_recommendation_contract"))
    if not contract:
        return check(
            "holding_recommendation_contract",
            "持仓推荐契约",
            "missing",
            "daily-plan summary 尚未暴露 holding_recommendation_contract。",
            [
                "recommended_holding_count={}".format(int_number(summary.get("recommended_holding_count") or summary.get("core_included_count"))),
                "review_row_count={}".format(int_number(summary.get("included_count") or len(items))),
            ],
            "升级/重启看板，让持仓计划 API 显式输出自选样本池、推荐席位、每日减法和买入分配边界。",
        )
    violations = list_or_empty(contract.get("violations"))
    hard_rules = dict_or_empty(contract.get("hard_rules"))
    recommended_limit = int_number(contract.get("recommended_holding_hard_limit"))
    review_limit = int_number(contract.get("review_hard_limit"))
    sample_pool_buy_allocation_allowed = bool(contract.get("sample_pool_buy_allocation_allowed"))
    sample_pool_buy_sizing_visible = bool(contract.get("sample_pool_buy_sizing_visible"))
    watchlist_count_changes_recommended_count = bool(hard_rules.get("watchlist_count_changes_recommended_count"))
    expected_ok = (
        contract.get("sample_pool_role") == "observation_only"
        and contract.get("self_select_impact") == "expands_sample_pool_only"
        and contract.get("candidate_tracking_impact") == "local_tracking_only"
        and contract.get("daily_update_mode") == "rerank_and_subtract_each_refresh"
        and contract.get("recommendation_count_independent_from_watchlist_count") is True
        and sample_pool_buy_allocation_allowed is False
        and sample_pool_buy_sizing_visible is False
        and 0 < recommended_limit <= 8
        and 0 < review_limit <= 15
        and hard_rules.get("observation_pool_is_recommendation_source") is False
        and hard_rules.get("recommended_from_candidate_signal_only") is True
        and hard_rules.get("buy_allocation_core_only") is True
        and hard_rules.get("buy_allocation_requires_candidate_signal") is True
        and hard_rules.get("extended_rows_receive_buy_allocation") is False
        and hard_rules.get("sample_pool_rows_receive_buy_sizing") is False
        and watchlist_count_changes_recommended_count is False
    )
    status = "ready" if expected_ok and not violations and contract.get("status") == "ready" else "missing"
    return check(
        "holding_recommendation_contract",
        "持仓推荐契约",
        status,
        "契约 {}；推荐 {} / 硬上限 {}，总复核 {} / 硬上限 {}，样本 {}，自动减法 {}。".format(
            contract.get("version") or "--",
            int_number(contract.get("recommended_holding_count")),
            int_number(contract.get("recommended_holding_hard_limit")),
            int_number(contract.get("review_row_count")),
            int_number(contract.get("review_hard_limit")),
            int_number(contract.get("source_total")),
            int_number(contract.get("automatic_subtraction_count")),
        ),
        [
            "sample_pool_role={}".format(contract.get("sample_pool_role") or "--"),
            "self_select_impact={}".format(contract.get("self_select_impact") or "--"),
            "candidate_tracking_impact={}".format(contract.get("candidate_tracking_impact") or "--"),
            "daily_update_mode={}".format(contract.get("daily_update_mode") or "--"),
            "sample_pool_buy_allocation_allowed={}".format(sample_pool_buy_allocation_allowed),
            "sample_pool_buy_sizing_visible={}".format(sample_pool_buy_sizing_visible),
            "recommendation_count_independent_from_watchlist_count={}".format(bool(contract.get("recommendation_count_independent_from_watchlist_count"))),
            "watchlist_count_changes_recommended_count={}".format(watchlist_count_changes_recommended_count),
            "violations={}".format(",".join(str(item) for item in violations) or "none"),
            "summary={}".format(short(contract.get("summary"), 220)),
        ],
        "把观察池/候选当成样本量，把推荐持仓当成每日少数席位；任何违反契约的行都先修复再谈仓位。",
    )


def check_ai_review_contract(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    contract = dict_or_empty(summary.get("decision_review_contract"))
    if not contract:
        return check(
            "decision_review_contract",
            "AI/多证据复核契约",
            "missing",
            "daily-plan summary 尚未暴露 decision_review_contract。",
            [
                "ai_required_for_final_plan={}".format(bool(summary.get("ai_required_for_final_plan"))),
                "decision_status={}".format(summary.get("decision_status") or "--"),
            ],
            "重启/升级看板，让实时持仓计划把多证据复核、AI 正式门槛和安全边界作为机器可审计契约输出。",
        )
    boundary = dict_or_empty(contract.get("portfolio_boundary"))
    evidence_model = list_or_empty(contract.get("evidence_priority_model"))
    evidence_keys = [
        str(item.get("key") or "")
        for item in evidence_model
        if isinstance(item, dict)
    ]
    missing_basis = [key for key in REQUIRED_BASIS_KEYS if key not in evidence_keys]
    cross_checks = list_or_empty(contract.get("required_cross_checks"))
    context_expansion_min = int_number(contract.get("context_expansion_min_required"))
    structured_context_min = int_number(contract.get("structured_context_expansion_min_required"))
    structured_context_fields = list_or_empty(contract.get("structured_context_expansion_required_fields"))
    official_gate = dict_or_empty(contract.get("official_gate"))
    safety = dict_or_empty(contract.get("safety_boundary"))
    activity = dict_or_empty(contract.get("activity_refresh"))
    boundary_ready = (
        boundary.get("observation_pool_role") == "sample_pool_only"
        and 0 < int_number(boundary.get("recommended_holding_limit")) <= 8
        and 0 < int_number(boundary.get("review_row_limit")) <= 15
        and boundary.get("candidate_signal_only") is True
        and boundary.get("buy_allocation_requires_candidate_signal") is True
    )
    gate_ready = (
        official_gate.get("premarket_plan_requires_ai") is True
        and official_gate.get("premarket_brief_requires_ai") is True
        and official_gate.get("postmarket_learning_requires_ai") is True
        and official_gate.get("draft_is_not_official") is True
    )
    safety_ready = (
        safety.get("manual_review_only") is True
        and safety.get("no_broker_instruction") is True
        and safety.get("no_credentials") is True
        and safety.get("no_raw_tick_ai") is True
    )
    expected_ok = (
        contract.get("version") == AI_REVIEW_CONTRACT_VERSION
        and boundary_ready
        and not missing_basis
        and len(cross_checks) >= 7
        and bool(contract.get("context_expansion_rule"))
        and context_expansion_min >= MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
        and contract.get("structured_context_expansion_required") is True
        and structured_context_min >= STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
        and all(field in structured_context_fields for field in ("category", "trigger_reason", "comparison_target", "decision_effect", "verification"))
        and bool(activity)
        and gate_ready
        and safety_ready
    )
    status = "ready" if expected_ok else "missing"
    return check(
        "decision_review_contract",
        "AI/多证据复核契约",
        status,
        "契约 {}；依据族 {}/{}，交叉验证 {} 项，AI 额外对照下限 {} 类，结构化主动补充 {} 条，推荐上限 {}，总复核上限 {}，活动状态 {}。".format(
            contract.get("version") or "--",
            len(evidence_keys),
            len(REQUIRED_BASIS_KEYS),
            len(cross_checks),
            context_expansion_min,
            structured_context_min,
            int_number(boundary.get("recommended_holding_limit")),
            int_number(boundary.get("review_row_limit")),
            activity.get("current_activity_status") or activity.get("last_status") or "--",
        ),
        [
            "kind={}".format(contract.get("kind") or "--"),
            "missing_basis={}".format(",".join(missing_basis) or "none"),
            "boundary_ready={}".format(boundary_ready),
            "official_gate_ready={}".format(gate_ready),
            "safety_ready={}".format(safety_ready),
            "context_expansion_rule={}".format(short(contract.get("context_expansion_rule"), 220)),
            "context_expansion_min_required={}".format(context_expansion_min),
            "structured_context_expansion_required={}".format(bool(contract.get("structured_context_expansion_required"))),
            "structured_context_expansion_min_required={}".format(structured_context_min),
            "structured_context_expansion_fields={}".format(",".join(str(field) for field in structured_context_fields) or "--"),
        ],
        "正式盘前持仓计划和盘前报告必须让 AI 按这份契约复核；缺证据、缺活动、缺复盘样本时只能保留为草稿。",
    )


def check_formal_workflow_contract(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    contract = dict_or_empty(summary.get("formal_workflow_contract"))
    if not contract:
        return check(
            "formal_workflow_contract",
            "正式盘前/盘后工作流契约",
            "missing",
            "daily-plan summary 尚未暴露 formal_workflow_contract。",
            [
                "decision_status={}".format(summary.get("decision_status") or "--"),
                "official_plan={}".format(bool(summary.get("official_plan"))),
                "ai_gate_command={}".format(summary.get("ai_gate_command") or "--"),
            ],
            "要求实时表只能是草稿，盘前冻结+AI 成功才能成为正式参考，盘后 AI 复盘才能写入学习记忆。",
        )
    hard_rules = dict_or_empty(contract.get("hard_rules"))
    current_state = dict_or_empty(contract.get("current_state"))
    command = str(contract.get("official_pipeline_command") or "")
    postmarket_command = str(contract.get("postmarket_learning_command") or "")
    activity_refresh_command = str(contract.get("activity_refresh_command") or "")
    activity_readiness_command = str(contract.get("activity_readiness_command") or "")
    auto_userdata_ready = (
        "-AutoUserdata" in command
        and "-AutoUserdata" in postmarket_command
        and "-AutoUserdata" in activity_refresh_command
    )
    explicit_read_confirmation_ready = (
        "-ConfirmReadAccount" in command
        and "-ConfirmReadAccount" in postmarket_command
        and "-ConfirmReadAccount" in activity_refresh_command
    )
    expected_ok = (
        contract.get("version") == FORMAL_WORKFLOW_CONTRACT_VERSION
        and contract.get("status") == "ready"
        and contract.get("live_daily_plan_role") == "draft_and_intraday_comparison_only"
        and contract.get("official_premarket_plan_source") == "ai_reviewed_frozen_holding_plan"
        and contract.get("official_premarket_brief_source") == "ai_reviewed_final_premarket_brief"
        and contract.get("postmarket_learning_source") == "ai_reviewed_postmarket_review_only"
        and contract.get("premarket_freeze_required") is True
        and contract.get("premarket_plan_requires_ai") is True
        and contract.get("premarket_brief_requires_ai") is True
        and contract.get("postmarket_learning_requires_ai") is True
        and contract.get("intraday_live_recompute_can_change_official_plan") is False
        and contract.get("context_expansion_required") is True
        and contract.get("activity_readiness_gate") == "enabled_before_long_probe_for_premarket_and_postmarket_collect_activity"
        and "run_activity_readiness.ps1" in activity_readiness_command
        and contract.get("historical_activity_requires_local_archives") is True
        and contract.get("broker_historical_backfill_available") is False
        and contract.get("draft_outputs_can_update_ranking") is False
        and hard_rules.get("live_daily_plan_is_not_official") is True
        and hard_rules.get("official_reference_requires_frozen_plan_ai_ok") is True
        and hard_rules.get("postmarket_memory_write_requires_ai_ok") is True
        and hard_rules.get("ai_must_add_context_specific_cross_check") is True
        and hard_rules.get("activity_read_requires_explicit_confirmation") is True
        and hard_rules.get("activity_long_probe_uses_readiness_gate") is True
        and hard_rules.get("activity_missing_remains_evidence_gap") is True
        and hard_rules.get("draft_reviews_do_not_change_future_ranking") is True
        and "-Official" in command
        and auto_userdata_ready
        and explicit_read_confirmation_ready
        and not bool(current_state.get("official_plan"))
    )
    status = "ready" if expected_ok else "missing"
    return check(
        "formal_workflow_contract",
        "正式盘前/盘后工作流契约",
        status,
        "契约 {}；状态 {}；实时表 {}；冻结 official={} AI={}；活动证据 {}。".format(
            contract.get("version") or "--",
            contract.get("status") or "--",
            contract.get("live_daily_plan_role") or "--",
            bool(current_state.get("frozen_official")),
            current_state.get("frozen_ai_status") or "--",
            current_state.get("activity_evidence_status") or contract.get("activity_evidence_scope") or "--",
        ),
        [
            "violations={}".format(",".join(str(item) for item in list_or_empty(contract.get("violations"))) or "none"),
            "official_command={}".format(short(command, 180) or "--"),
            "postmarket_command={}".format(short(postmarket_command, 180) or "--"),
            "activity_refresh_command={}".format(short(activity_refresh_command, 180) or "--"),
            "activity_readiness_command={}".format(short(activity_readiness_command, 180) or "--"),
            "activity_readiness_gate={}".format(contract.get("activity_readiness_gate") or "--"),
            "auto_userdata_ready={}".format(auto_userdata_ready),
            "explicit_read_confirmation_ready={}".format(explicit_read_confirmation_ready),
            "activity_scope={}".format(contract.get("activity_evidence_scope") or "--"),
            "broker_historical_backfill_available={}".format(contract.get("broker_historical_backfill_available")),
        ],
        "用 Official 盘前流程冻结并 AI 复核；盘后用 AI 复盘写入正式学习样本；委托/成交只能以只读当日快照和本地归档形成证据。",
    )


def check_decision_basis_contract(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    contract = dict_or_empty(summary.get("decision_basis_contract"))
    if not contract:
        return check(
            "decision_basis_contract",
            "选股依据与节奏契约",
            "missing",
            "daily-plan summary 尚未暴露 decision_basis_contract。",
            [
                "decision_basis_version={}".format(summary.get("decision_basis_version") or "--"),
                "decision_status={}".format(summary.get("decision_status") or "--"),
            ],
            "让持仓计划接口输出依据优先级、互证要求、AI 举一反三、历史委托证据口径和盘前/盘后节奏的机器可检查契约。",
        )
    cadence = dict_or_empty(contract.get("cadence"))
    ai_policy = dict_or_empty(contract.get("ai_policy"))
    context_expansion_min = int_number(contract.get("context_expansion_min_required"))
    structured_context_min = int_number(contract.get("structured_context_expansion_min_required"))
    structured_context_fields = list_or_empty(contract.get("structured_context_expansion_required_fields"))
    ai_policy_extra_min = int_number(ai_policy.get("specific_extra_context_check_min_required"))
    activity = dict_or_empty(contract.get("historical_activity_policy"))
    support_request = dict_or_empty(activity.get("broker_support_request"))
    requested_capability = str(support_request.get("requested_capability") or "")
    support_copy_message = str(support_request.get("copy_message_zh") or "").strip()
    support_required = str(activity.get("current_status") or "") != "current_day_snapshot"
    support_present = bool(support_request) and bool(requested_capability)
    support_copy_message_present = bool(support_copy_message)
    support_copy_message_ready = (not support_required) or (
        support_present
        and support_copy_message_present
        and len(support_copy_message) >= 200
    )
    evidence_model = list_or_empty(contract.get("evidence_priority_model"))
    cross_checks = list_or_empty(contract.get("required_cross_checks"))
    matrix_required_fields = list_or_empty(contract.get("row_evidence_priority_required_fields"))
    matrix_required = contract.get("row_evidence_priority_matrix_required") is True
    matrix_version_ok = contract.get("row_evidence_priority_status_version") == EVIDENCE_PRIORITY_VERSION
    pairwise_required_fields = list_or_empty(contract.get("pairwise_cross_evidence_required_fields"))
    pairwise_required = contract.get("pairwise_cross_evidence_matrix_required") is True
    pairwise_version_ok = contract.get("pairwise_cross_evidence_matrix_version") == PAIRWISE_CROSS_EVIDENCE_VERSION
    point_adjustment_required = contract.get("point_evidence_adjustment_required") is True
    point_adjustment_version_ok = (
        contract.get("point_evidence_adjustment_version")
        == DECISION_BASIS_POINT_EVIDENCE_ADJUSTMENT_VERSION
    )
    pairwise_fields_ok = all(
        key in pairwise_required_fields
        for key in (
            "priority",
            "key",
            "left_family",
            "right_family",
            "comparison_type",
            "status",
            "decision_effect",
            "missing_policy",
            "postmarket_review_focus",
        )
    )
    matrix_fields_ok = all(
        key in matrix_required_fields
        for key in (
            "priority",
            "key",
            "role",
            "weight",
            "score_band",
            "current_status",
            "expected_proof",
            "decision_effect",
            "missing_policy",
            "hard_gate",
        )
    )
    evidence_keys = [
        str(item.get("key") or "")
        for item in evidence_model
        if isinstance(item, dict)
    ]
    missing_basis = [key for key in REQUIRED_BASIS_KEYS if key not in evidence_keys]
    expected_ok = (
        contract.get("version") == DECISION_BASIS_CONTRACT_VERSION
        and contract.get("status") == "ready"
        and matrix_required
        and matrix_version_ok
        and matrix_fields_ok
        and pairwise_required
        and pairwise_version_ok
        and pairwise_fields_ok
        and point_adjustment_required
        and point_adjustment_version_ok
        and not missing_basis
        and len(cross_checks) >= 7
        and contract.get("context_expansion_required") is True
        and context_expansion_min >= MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
        and contract.get("structured_context_expansion_required") is True
        and structured_context_min >= STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
        and all(field in structured_context_fields for field in ("category", "trigger_reason", "comparison_target", "decision_effect", "verification"))
        and ai_policy.get("premarket_plan_requires_ai") is True
        and ai_policy.get("premarket_brief_requires_ai") is True
        and ai_policy.get("postmarket_learning_requires_ai") is True
        and ai_policy.get("draft_is_not_official") is True
        and ai_policy.get("must_add_context_specific_cross_check") is True
        and ai_policy_extra_min >= MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
        and ai_policy.get("raw_tick_streams_allowed") is False
        and ai_policy.get("broker_instruction_allowed") is False
        and cadence.get("official_plan_frequency") == "once_per_trading_day_before_open"
        and cadence.get("intraday_recompute_can_change_official_plan") is False
        and cadence.get("draft_outputs_can_update_ranking") is False
        and activity.get("missing_activity_is_evidence_gap") is True
        and activity.get("broker_historical_backfill_available") is False
        and activity.get("historical_activity_requires_local_archives") is True
        and (not support_required or support_present)
        and support_copy_message_ready
        and not bool(dict_or_empty(contract.get("current_state")).get("official_plan"))
    )
    status = "ready" if expected_ok else "missing"
    return check(
        "decision_basis_contract",
        "选股依据与节奏契约",
        status,
        "契约 {}；状态 {}；依据族 {}/{}，互证 {} 项；矩阵版本 {}；AI 额外对照下限 {} 类；正式频率 {}；活动证据 {}。".format(
            contract.get("version") or "--",
            contract.get("status") or "--",
            len(evidence_keys),
            len(REQUIRED_BASIS_KEYS),
            len(cross_checks),
            contract.get("row_evidence_priority_status_version") or "--",
            context_expansion_min,
            cadence.get("official_plan_frequency") or "--",
            activity.get("current_status") or activity.get("last_refresh_status") or "--",
        ),
        [
            "missing_basis={}".format(",".join(missing_basis) or "none"),
            "violations={}".format(",".join(str(item) for item in list_or_empty(contract.get("violations"))) or "none"),
            "intraday_recompute_can_change_official_plan={}".format(cadence.get("intraday_recompute_can_change_official_plan")),
            "postmarket_learning_requires_ai={}".format(ai_policy.get("postmarket_learning_requires_ai")),
            "must_add_context_specific_cross_check={}".format(ai_policy.get("must_add_context_specific_cross_check")),
            "specific_extra_context_check_min_required={}".format(ai_policy_extra_min),
            "structured_context_expansion_required={}".format(bool(contract.get("structured_context_expansion_required"))),
            "structured_context_expansion_min_required={}".format(structured_context_min),
            "structured_context_expansion_fields={}".format(",".join(str(field) for field in structured_context_fields) or "--"),
            "row_evidence_priority_matrix_required={}".format(matrix_required),
            "row_evidence_priority_status_version={}".format(contract.get("row_evidence_priority_status_version") or "--"),
            "row_evidence_priority_matrix_fields_ok={}".format(matrix_fields_ok),
            "pairwise_cross_evidence_matrix_required={}".format(pairwise_required),
            "pairwise_cross_evidence_matrix_version={}".format(contract.get("pairwise_cross_evidence_matrix_version") or "--"),
            "pairwise_cross_evidence_matrix_fields_ok={}".format(pairwise_fields_ok),
            "point_evidence_adjustment_required={}".format(point_adjustment_required),
            "point_evidence_adjustment_version={}".format(contract.get("point_evidence_adjustment_version") or "--"),
            "point_evidence_adjustment_version_ok={}".format(point_adjustment_version_ok),
            "broker_historical_backfill_available={}".format(activity.get("broker_historical_backfill_available")),
            "broker_support_required={}".format(support_required),
            "broker_support_request_present={}".format(support_present),
            "broker_support_requested_capability={}".format(short(requested_capability, 160) or "--"),
            "broker_support_copy_message_present={}".format(support_copy_message_present),
            "broker_support_copy_message_length={}".format(len(support_copy_message)),
            "broker_support_copy_message_ready={}".format(support_copy_message_ready),
        ],
        "正式使用前跑盘前冻结和 AI 复核；盘中表只做对照；盘后 AI 复盘通过后才写入学习样本。",
    )


def check_ai_readiness(summary, ai_readiness):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    readiness = dict_or_empty(ai_readiness) or dict_or_empty(summary.get("ai_readiness"))
    if not readiness:
        return check(
            "ai_readiness",
            "AI 环境就绪状态",
            "missing",
            "daily-plan/API 尚未暴露 AI readiness 状态。",
            ["no_network_call=unknown", "api_key_value_returned=unknown"],
            "需要只读的 AI readiness 接口，明确告知正式 AI 复核缺什么。",
        )
    if readiness.get("available") is False and readiness.get("error"):
        return check(
            "ai_readiness",
            "AI 环境就绪状态",
            "missing",
            "AI readiness 接口暂不可用：{}".format(short(readiness.get("error"), 220)),
            ["no_network_call=unknown", "api_key_value_returned=unknown"],
            "重启看板后再查；新看板会在 /api/ai-readiness 输出只读 AI 门槛状态。",
        )
    env = dict_or_empty(readiness.get("environment"))
    package_policy = dict_or_empty(readiness.get("package_policy"))
    requirements = dict_or_empty(readiness.get("official_requirements"))
    safety = dict_or_empty(readiness.get("safety_boundary"))
    missing = list_or_empty(readiness.get("missing_requirements"))
    warnings = list_or_empty(readiness.get("warnings"))
    extra_context_min = int_number(package_policy.get("specific_extra_context_check_min_required"))
    structured_context_min = int_number(package_policy.get("structured_context_expansion_min_required"))
    structured_context_fields = list_or_empty(package_policy.get("structured_context_expansion_required_fields"))
    safe = (
        readiness.get("no_network_call") is True
        and env.get("api_key_value_returned") is False
        and package_policy.get("compact_packages_only") is True
        and package_policy.get("specific_extra_context_check_required") is True
        and extra_context_min >= MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
        and package_policy.get("structured_context_expansion_required") is True
        and structured_context_min >= STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
        and all(field in structured_context_fields for field in ("category", "trigger_reason", "comparison_target", "decision_effect", "verification"))
        and package_policy.get("raw_tick_streams_allowed") is False
        and package_policy.get("credentials_allowed") is False
        and safety.get("does_not_call_openai") is True
        and safety.get("does_not_create_orders") is True
    )
    gate_rules = (
        requirements.get("premarket_brief_requires_ai") is True
        and requirements.get("premarket_holding_plan_requires_ai") is True
        and requirements.get("postmarket_learning_requires_ai") is True
        and requirements.get("quality_gate_required") is True
        and requirements.get("draft_is_not_official") is True
    )
    can_request_ai = bool(readiness.get("can_request_ai"))
    status = "ready" if safe and gate_rules and can_request_ai else "missing"
    return check(
        "ai_readiness",
        "AI 环境就绪状态",
        status,
        "{}；can_request_ai={}，model={}，missing={}。".format(
            readiness.get("label") or readiness.get("status") or "--",
            can_request_ai,
            env.get("model") or "--",
            ", ".join(str(item) for item in missing) or "none",
        ),
        [
            "enabled_flag_active={}".format(bool(env.get("enabled_flag_active"))),
            "api_key_present={}".format(bool(env.get("api_key_present"))),
            "api_key_value_returned={}".format(bool(env.get("api_key_value_returned"))),
            "requested_reasoning_effort={}".format(env.get("requested_reasoning_effort") or "--"),
            "effective_reasoning_effort={}".format(env.get("reasoning_effort") or "--"),
            "reasoning_effort_normalized={}".format(bool(env.get("reasoning_effort_normalized"))),
            "warnings={}".format(short("；".join(str(item) for item in warnings), 220) if warnings else "none"),
            "no_network_call={}".format(bool(readiness.get("no_network_call"))),
            "compact_packages_only={}".format(bool(package_policy.get("compact_packages_only"))),
            "specific_extra_context_check_required={}".format(bool(package_policy.get("specific_extra_context_check_required"))),
            "specific_extra_context_check_min_required={}".format(extra_context_min),
            "structured_context_expansion_required={}".format(bool(package_policy.get("structured_context_expansion_required"))),
            "structured_context_expansion_min_required={}".format(structured_context_min),
            "structured_context_expansion_fields={}".format(",".join(str(field) for field in structured_context_fields) or "--"),
            "raw_tick_streams_allowed={}".format(bool(package_policy.get("raw_tick_streams_allowed"))),
            "credentials_allowed={}".format(bool(package_policy.get("credentials_allowed"))),
            "safety_ok={}".format(bool(safe)),
            "gate_rules_ok={}".format(bool(gate_rules)),
        ],
        "设置 ASHARE_COPILOT_AI_ENABLED=1 并从环境提供 OPENAI_API_KEY 后，再运行 Official 盘前流程或 AI 盘后复盘。",
    )


def check_basis_priority(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    weights = list_or_empty(summary.get("decision_basis_weights"))
    keys = [str(item.get("key") or "") for item in weights if isinstance(item, dict)]
    missing = [key for key in REQUIRED_BASIS_KEYS if key not in keys]
    row_models = 0
    for item in items:
        evidence = dict_or_empty(item.get("decision_evidence"))
        if list_or_empty(evidence.get("priority_model")):
            row_models += 1
    status = "ready" if not missing and row_models == len(items) and len(items) > 0 else "missing"
    return check(
        "basis_priority",
        "依据优先级模型",
        status,
        "要求 6 类依据；summary 覆盖 {} 类，行级 priority_model 覆盖 {}/{} 行。".format(len(keys), row_models, len(items)),
        [
            "missing_basis={}".format(",".join(missing) or "none"),
            "basis_version={}".format(summary.get("decision_basis_version") or "--"),
            "policy={}".format(short(summary.get("decision_basis_policy"), 220)),
        ],
        "补齐缺失依据后再让盘前 AI 审核，不允许只看盘面或现价。",
    )


def check_decision_basis_chain(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    chain_rows = 0
    ok_rows = 0
    first_missing = ""
    first_bad = ""
    first_summary = ""
    min_priority = None
    min_pairwise = None
    min_sides = None
    for item in items:
        if not isinstance(item, dict):
            continue
        chain = dict_or_empty(item.get("decision_basis_chain"))
        coverage = dict_or_empty(chain.get("coverage"))
        if chain:
            chain_rows += 1
        if chain and not first_summary:
            first_summary = str(chain.get("summary") or "")
        if decision_basis_chain_ok(chain):
            ok_rows += 1
        else:
            if not chain and not first_missing:
                first_missing = str(item.get("code") or "--")
            elif chain and not first_bad:
                first_bad = str(item.get("code") or "--")
        if chain:
            priority_count = int_number(coverage.get("priority_model_count"))
            pairwise_count = int_number(coverage.get("pairwise_rows"))
            side_count = int_number(coverage.get("point_side_count"))
            min_priority = priority_count if min_priority is None else min(min_priority, priority_count)
            min_pairwise = pairwise_count if min_pairwise is None else min(min_pairwise, pairwise_count)
            min_sides = side_count if min_sides is None else min(min_sides, side_count)

    summary_version_ok = summary.get("decision_basis_chain_version") == DECISION_BASIS_CHAIN_VERSION
    summary_count_ok = int_number(summary.get("decision_basis_chain_row_count")) == len(items)
    status = "ready" if (
        bool(items)
        and chain_rows == len(items)
        and ok_rows == len(items)
        and summary_version_ok
        and summary_count_ok
    ) else "missing"
    return check(
        "decision_basis_chain",
        "Backend decision-basis chain",
        status,
        "backend chain covers {}/{} rows; valid {}/{}; min priority/pairwise/sides {}/{}/{}.".format(
            chain_rows,
            len(items),
            ok_rows,
            len(items),
            min_priority if min_priority is not None else "--",
            min_pairwise if min_pairwise is not None else "--",
            min_sides if min_sides is not None else "--",
        ),
        [
            "required_version={}".format(DECISION_BASIS_CHAIN_VERSION),
            "summary_version={}".format(summary.get("decision_basis_chain_version") or "--"),
            "summary_row_count={}".format(summary.get("decision_basis_chain_row_count") if "decision_basis_chain_row_count" in summary else "--"),
            "first_missing={}".format(first_missing or "none"),
            "first_bad={}".format(first_bad or "none"),
            "first_summary={}".format(short(first_summary, 260)),
            "requires_priority_families=6",
            "requires_pairwise_rows=6",
            "requires_point_sides=buy,sell,risk",
            "manual_only=True",
            "broker_instruction=False",
        ],
        "Keep decision_basis_chain in backend rows and formal packages so AI/manual review sees the full evidence chain, not only frontend text.",
    )


def check_formal_decision_basis_chain_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    target_date = target_date or china_today()
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date)
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan_md_path = plan_path.with_suffix(".md")
    draft_path = plan_path.with_name("{}.draft.json".format(plan_path.stem))
    draft_md_path = draft_path.with_suffix(".md")
    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date)
    brief_addendum_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.decision-basis.md".format(target_date)
    postmarket_json_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date)

    plan = load_json_file(plan_path)
    items = list_or_empty(plan.get("items"))
    official_chain_rows = count_decision_basis_chain_rows(items)
    official_valid_rows = count_valid_decision_basis_chain_rows(items)
    official_md_visible = file_contains_text(plan_md_path, "Decision basis chain") or file_contains_text(plan_md_path, "decision_basis_chain")

    draft = load_json_file(draft_path)
    draft_items = list_or_empty(draft.get("items"))
    draft_chain_rows = count_decision_basis_chain_rows(draft_items)
    draft_valid_rows = count_valid_decision_basis_chain_rows(draft_items)
    draft_md_visible = file_contains_text(draft_md_path, "Decision basis chain") or file_contains_text(draft_md_path, "decision_basis_chain")

    brief_visible = file_contains_text(brief_path, "Decision basis chain") or file_contains_text(brief_path, "decision_basis_chain")
    brief_addendum_visible = (
        file_contains_text(brief_addendum_path, "Decision basis chain")
        or file_contains_text(brief_addendum_path, "decision_basis_chain")
    )
    brief_addendum_valid = bool(
        brief_addendum_visible
        and not file_contains_text(brief_addendum_path, "valid decision-basis chains: `0`")
        and not file_contains_text(brief_addendum_path, "valid decision-basis chains: 0")
    )
    brief_package_visible = bool(brief_visible or brief_addendum_valid)

    postmarket = load_json_file(postmarket_json_path)
    scenario_targets = list_or_empty(postmarket.get("scenario_review_targets"))
    postmarket_chain_rows = count_decision_basis_chain_rows(scenario_targets)
    postmarket_valid_rows = count_valid_decision_basis_chain_rows(scenario_targets)
    postmarket_exists = bool(postmarket)
    postmarket_due = postmarket_due_for_target(target_date)
    postmarket_ok = (
        (not postmarket_exists and not postmarket_due)
        or (
            postmarket_exists
            and scenario_targets
            and postmarket_chain_rows == len(scenario_targets)
            and postmarket_valid_rows == len(scenario_targets)
        )
    )

    official_ok = (
        bool(items)
        and official_chain_rows == len(items)
        and official_valid_rows == len(items)
        and official_md_visible
    )
    draft_ok = bool(draft_items) and draft_chain_rows == len(draft_items) and draft_valid_rows == len(draft_items)
    if official_ok and brief_package_visible and postmarket_ok:
        status = "ready"
    elif draft_ok or postmarket_ok:
        status = "warning"
    else:
        status = "missing"
    return check(
        "formal_decision_basis_chain_package",
        "Formal decision-basis chain package",
        status,
        "target {} official {}/{} valid {}/{}; draft {}/{} valid {}/{}; postmarket {}/{} valid {}/{}; brief_package_visible={}.".format(
            target_date,
            official_chain_rows,
            len(items),
            official_valid_rows,
            len(items),
            draft_chain_rows,
            len(draft_items),
            draft_valid_rows,
            len(draft_items),
            postmarket_chain_rows,
            len(scenario_targets),
            postmarket_valid_rows,
            len(scenario_targets),
            brief_package_visible,
        ),
        [
            "required_version={}".format(DECISION_BASIS_CHAIN_VERSION),
            "official_plan_path={}".format(str(plan_path)),
            "official_plan_md_path={}".format(str(plan_md_path)),
            "official_plan_md_visible={}".format(official_md_visible),
            "draft_path={}".format(str(draft_path)),
            "draft_md_visible={}".format(draft_md_visible),
            "brief_path={}".format(str(brief_path)),
            "brief_visible={}".format(brief_visible),
            "brief_addendum_path={}".format(str(brief_addendum_path)),
            "brief_addendum_visible={}".format(brief_addendum_visible),
            "brief_addendum_valid={}".format(brief_addendum_valid),
            "brief_package_visible={}".format(brief_package_visible),
            "postmarket_path={}".format(str(postmarket_json_path)),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_ok={}".format(postmarket_ok),
            "draft_ready_but_not_official={}".format(draft_ok and not official_ok),
            "manual_only=True",
            "broker_instruction=False",
        ],
        "Regenerate the official frozen plan and premarket brief through the controlled AI workflow when holdings quality is usable; drafts prove schema readiness but do not replace official artifacts.",
    )


def count_decision_basis_chain_rows(items):
    # type: (List[Any]) -> int
    return len([
        item for item in items
        if isinstance(item, dict) and isinstance(item.get("decision_basis_chain"), dict)
    ])


def count_valid_decision_basis_chain_rows(items):
    # type: (List[Any]) -> int
    return len([
        item for item in items
        if isinstance(item, dict) and decision_basis_chain_ok(item.get("decision_basis_chain"))
    ])


def check_formal_evidence_priority_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    target_date = target_date or china_today()
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date)
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan_md_path = plan_path.with_suffix(".md")
    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date)
    postmarket_json_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date)
    postmarket_md_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.md".format(target_date)

    plan = load_json_file(plan_path)
    items = list_or_empty(plan.get("items"))
    priority_rows = 0
    priority_text_rows = 0
    priority_version_rows = 0
    priority_matrix_rows = 0
    point_focus_rows = 0
    first_missing = ""
    first_matrix_missing = ""
    first_focus_missing = ""
    for item in items:
        if not isinstance(item, dict):
            continue
        priority = dict_or_empty(item.get("evidence_priority_status"))
        if priority:
            priority_rows += 1
        if str(priority.get("text") or "").strip():
            priority_text_rows += 1
        if str(priority.get("version") or "").strip():
            priority_version_rows += 1
        if evidence_priority_matrix_ok(priority):
            priority_matrix_rows += 1
        elif not first_matrix_missing:
            first_matrix_missing = str(item.get("code") or "--")
        if not priority and not first_missing:
            first_missing = str(item.get("code") or "--")
        point_basis = dict_or_empty(item.get("point_basis"))
        focus_ok = True
        for side_key in ("buy", "sell", "risk"):
            side = dict_or_empty(point_basis.get(side_key))
            if len(list_or_empty(side.get("postmarket_review_focus_items"))) < 3:
                focus_ok = False
                break
        if focus_ok:
            point_focus_rows += 1
        elif not first_focus_missing:
            first_focus_missing = str(item.get("code") or "--")

    plan_has_priority = (
        bool(items)
        and priority_rows == len(items)
        and priority_text_rows == len(items)
        and priority_matrix_rows == len(items)
        and point_focus_rows == len(items)
    )
    plan_md_visible = file_contains_text(plan_md_path, "依据优先级状态")
    plan_focus_visible = file_contains_text(plan_md_path, "Postmarket point-basis focus")
    brief_exists = brief_path.exists() and brief_path.is_file()
    brief_visible = brief_exists and file_contains_text(brief_path, "依据优先级状态")

    brief_focus_visible = brief_exists and file_contains_text(brief_path, "Postmarket point-basis focus")

    postmarket = load_json_file(postmarket_json_path)
    postmarket_exists = bool(postmarket)
    scenario_targets = list_or_empty(postmarket.get("scenario_review_targets"))
    target_priority_rows = 0
    target_priority_text_rows = 0
    target_priority_matrix_rows = 0
    target_focus_rows = 0
    first_target_focus_missing = ""
    for target in scenario_targets:
        if not isinstance(target, dict):
            continue
        priority = dict_or_empty(target.get("evidence_priority_status"))
        if priority:
            target_priority_rows += 1
        if str(priority.get("text") or "").strip():
            target_priority_text_rows += 1
        if evidence_priority_matrix_ok(priority):
            target_priority_matrix_rows += 1
        point_ref = dict_or_empty(target.get("point_basis_ref"))
        if len(list_or_empty(point_ref.get("postmarket_review_focus_items"))) >= 3:
            target_focus_rows += 1
        elif not first_target_focus_missing:
            first_target_focus_missing = str(target.get("code") or "--")
    postmarket_md_visible = postmarket_md_path.exists() and postmarket_md_path.is_file() and file_contains_text(postmarket_md_path, "依据优先级状态")
    postmarket_focus_visible = postmarket_md_path.exists() and postmarket_md_path.is_file() and file_contains_text(postmarket_md_path, "Postmarket point-basis focus")
    postmarket_due = postmarket_due_for_target(target_date)
    postmarket_priority_ok = (
        (not postmarket_exists and not postmarket_due)
        or (
            postmarket_exists
            and scenario_targets
            and target_priority_rows == len(scenario_targets)
            and target_priority_text_rows == len(scenario_targets)
            and target_priority_matrix_rows == len(scenario_targets)
            and target_focus_rows == len(scenario_targets)
            and postmarket_md_visible
            and postmarket_focus_visible
        )
    )

    if plan_has_priority and plan_md_visible and plan_focus_visible and brief_visible and brief_focus_visible and postmarket_priority_ok:
        status = "ready"
    elif plan_has_priority and plan_md_visible and plan_focus_visible:
        status = "warning"
    else:
        status = "missing"
    return check(
        "formal_evidence_priority_package",
        "正式工件依据优先级包",
        status,
        "目标日 {}；冻结行 {}/{}，文本 {}/{}，版本 {}/{}，矩阵 {}/{}；冻结报告可见={}，盘前报告可见={}，盘后目标 {}/{}，盘后矩阵 {}/{}。".format(
            target_date,
            priority_rows,
            len(items),
            priority_text_rows,
            len(items),
            priority_version_rows,
            len(items),
            priority_matrix_rows,
            len(items),
            plan_md_visible,
            brief_visible,
            target_priority_text_rows,
            len(scenario_targets),
            target_priority_matrix_rows,
            len(scenario_targets),
        ),
        [
            "plan_path={}".format(str(plan_path)),
            "plan_md_path={}".format(str(plan_md_path)),
            "brief_path={}".format(str(brief_path)),
            "postmarket_json_path={}".format(str(postmarket_json_path)),
            "postmarket_md_path={}".format(str(postmarket_md_path)),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_priority_ok={}".format(postmarket_priority_ok),
            "first_missing={}".format(first_missing or "none"),
            "first_matrix_missing={}".format(first_matrix_missing or "none"),
            "point_focus_rows={}/{}".format(point_focus_rows, len(items)),
            "plan_focus_visible={}".format(plan_focus_visible),
            "brief_focus_visible={}".format(brief_focus_visible),
            "postmarket_target_focus_rows={}/{}".format(target_focus_rows, len(scenario_targets)),
            "postmarket_focus_visible={}".format(postmarket_focus_visible),
            "first_focus_missing={}".format(first_focus_missing or "none"),
            "first_target_focus_missing={}".format(first_target_focus_missing or "none"),
            "required_priority_version={}".format(EVIDENCE_PRIORITY_VERSION),
            "priority_matrix_role=explain_and_gate_evidence",
            "point_or_size_adjustment_field=point_evidence_adjustment",
        ],
        "正式冻结计划、盘前报告和盘后复盘目标都必须保留 evidence_priority_status；缺失时重新生成目标日正式工件，避免 AI 包退回到只看盘面/现价。",
    )


def check_formal_pairwise_cross_evidence_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    target_date = target_date or china_today()
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date)
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    draft_path = DEFAULT_HOLDING_PLAN_DIR / "{}.draft.json".format(target_date)
    draft_md_path = DEFAULT_HOLDING_PLAN_DIR / "{}.draft.md".format(target_date)
    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date)
    postmarket_json_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date)
    postmarket_md_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.md".format(target_date)

    plan = load_json_file(plan_path)
    items = list_or_empty(plan.get("items"))
    plan_pairwise_rows = 0
    first_missing = ""
    for item in items:
        if not isinstance(item, dict):
            continue
        matrix = pairwise_matrix_from_item(item)
        if pairwise_matrix_ok(matrix):
            plan_pairwise_rows += 1
        elif not first_missing:
            first_missing = str(item.get("code") or "--")

    brief_visible = pairwise_markdown_visible(brief_path)

    postmarket = load_json_file(postmarket_json_path)
    postmarket_exists = bool(postmarket)
    scenario_targets = list_or_empty(postmarket.get("scenario_review_targets"))
    target_pairwise_rows = 0
    first_target_missing = ""
    for target in scenario_targets:
        if not isinstance(target, dict):
            continue
        matrix = target.get("pairwise_cross_evidence_matrix")
        if pairwise_matrix_ok(matrix):
            target_pairwise_rows += 1
        elif not first_target_missing:
            first_target_missing = str(target.get("code") or "--")
    postmarket_visible = pairwise_markdown_visible(postmarket_md_path)
    postmarket_due = postmarket_due_for_target(target_date)
    postmarket_ok = (
        (not postmarket_exists and not postmarket_due)
        or (
            postmarket_exists
            and scenario_targets
            and target_pairwise_rows == len(scenario_targets)
            and postmarket_visible
        )
    )
    draft = load_json_file(draft_path)
    draft_items = list_or_empty(draft.get("items"))
    draft_pairwise_rows = 0
    first_draft_missing = ""
    for item in draft_items:
        if not isinstance(item, dict):
            continue
        matrix = pairwise_matrix_from_item(item)
        if pairwise_matrix_ok(matrix):
            draft_pairwise_rows += 1
        elif not first_draft_missing:
            first_draft_missing = str(item.get("code") or "--")
    draft_visible = pairwise_markdown_visible(draft_md_path)
    draft_ok = bool(draft_items) and draft_pairwise_rows == len(draft_items) and draft_visible

    plan_ok = bool(items) and plan_pairwise_rows == len(items)
    if plan_ok and brief_visible and postmarket_ok:
        status = "ready"
    elif plan_ok or draft_ok:
        status = "warning"
    else:
        status = "missing"
    return check(
        "formal_pairwise_cross_evidence_package",
        "正式工件成对互证矩阵",
        status,
        "目标日 {}；冻结互证矩阵 {}/{}，盘前可见={}，盘后目标互证矩阵 {}/{}，盘后可见={}。".format(
            target_date,
            plan_pairwise_rows,
            len(items),
            brief_visible,
            target_pairwise_rows,
            len(scenario_targets),
            postmarket_visible,
        ),
        [
            "plan_path={}".format(str(plan_path)),
            "draft_path={}".format(str(draft_path)),
            "draft_markdown_path={}".format(str(draft_md_path)),
            "brief_path={}".format(str(brief_path)),
            "postmarket_json_path={}".format(str(postmarket_json_path)),
            "postmarket_md_path={}".format(str(postmarket_md_path)),
            "required_pairwise_version={}".format(PAIRWISE_CROSS_EVIDENCE_VERSION),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_ok={}".format(postmarket_ok),
            "draft_pairwise_ready={}".format(draft_ok),
            "draft_pairwise_rows={}/{}".format(draft_pairwise_rows, len(draft_items)),
            "draft_visible={}".format(draft_visible),
            "first_plan_missing={}".format(first_missing or "none"),
            "first_draft_missing={}".format(first_draft_missing or "none"),
            "first_target_missing={}".format(first_target_missing or "none"),
            "pairwise_matrix_role=explain_and_gate_evidence",
            "point_or_size_adjustment_field=point_evidence_adjustment",
        ],
        "重新生成目标日冻结计划、盘前报告和盘后复盘草稿，让 AI 包携带 company/news/price/sector/activity/memory 的成对互证矩阵。",
    )


def pairwise_matrix_from_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    matrix = item.get("pairwise_cross_evidence_matrix")
    if isinstance(matrix, dict):
        return matrix
    evidence = dict_or_empty(item.get("decision_evidence"))
    matrix = evidence.get("pairwise_cross_evidence_matrix")
    if isinstance(matrix, dict):
        return matrix
    return {}


def evidence_priority_matrix_ok(priority):
    # type: (Dict[str, Any]) -> bool
    if not priority:
        return False
    rows = list_or_empty(priority.get("rows"))
    if priority.get("version") != EVIDENCE_PRIORITY_VERSION:
        return False
    if len(rows) < len(REQUIRED_BASIS_KEYS):
        return False
    if priority.get("matrix_is_explanation_only") is not True:
        return False
    if priority.get("does_not_change_ranking_or_points") is not True:
        return False
    if not evidence_priority_required_fields_ok(priority):
        return False
    expected_keys = set(REQUIRED_BASIS_KEYS)
    row_keys = set()
    for row in rows:
        if not isinstance(row, dict):
            return False
        key = str(row.get("key") or "")
        row_keys.add(key)
        if not str(row.get("expected_proof") or "").strip():
            return False
        if not str(row.get("decision_effect") or "").strip():
            return False
        if not str(row.get("missing_policy") or "").strip():
            return False
        if not str(row.get("current_status") or "").strip():
            return False
        if "hard_gate" not in row:
            return False
    return expected_keys.issubset(row_keys)


def evidence_priority_required_fields_ok(priority):
    # type: (Dict[str, Any]) -> bool
    fields = list_or_empty(priority.get("priority_matrix_required_fields"))
    return all(
        field in fields
        for field in (
            "priority",
            "key",
            "role",
            "weight",
            "score_band",
            "current_status",
            "expected_proof",
            "decision_effect",
            "missing_policy",
            "hard_gate",
        )
    )


def check_row_evidence(summary, items, blocker_report_path=None):
    # type: (Dict[str, Any], List[Any], Any) -> Dict[str, Any]
    required_cross_check_count = len(REQUIRED_CROSS_CHECKS)
    evidence_rows = 0
    cross_rows = 0
    pairwise_rows = 0
    supported = 0
    conflict = 0
    review = 0
    missing = 0
    core_rows = 0
    core_cross_rows = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        evidence = dict_or_empty(item.get("decision_evidence"))
        checks = list_or_empty(evidence.get("cross_evidence_checks"))
        pairwise_matrix = evidence.get("pairwise_cross_evidence_matrix")
        if evidence:
            evidence_rows += 1
        if len(checks) >= required_cross_check_count:
            cross_rows += 1
        if pairwise_matrix_ok(pairwise_matrix):
            pairwise_rows += 1
        if item.get("plan_core"):
            core_rows += 1
            if len(checks) >= required_cross_check_count:
                core_cross_rows += 1
        for cross in checks:
            if not isinstance(cross, dict):
                continue
            status = str(cross.get("status") or "")
            if status == "supported":
                supported += 1
            elif status == "conflict":
                conflict += 1
            elif status == "needs_ai_review":
                review += 1
            elif status == "missing":
                missing += 1
    status = "ready" if evidence_rows == len(items) and cross_rows == len(items) and pairwise_rows == len(items) and core_cross_rows == core_rows and len(items) > 0 else "missing"
    blocker_report = load_cross_evidence_blocker_report(blocker_report_path)
    blocker_summary = dict_or_empty(blocker_report.get("summary"))
    return check(
        "cross_evidence",
        "逐行互证矩阵",
        status,
        "decision_evidence 覆盖 {}/{} 行，{} 项互证结构覆盖 {}/{} 行，推荐行互证结构覆盖 {}/{} 行；缺口/待审/冲突保留为复核证据。".format(
            evidence_rows,
            len(items),
            required_cross_check_count,
            cross_rows,
            len(items),
            core_cross_rows,
            core_rows,
        ),
        [
            "supported={}".format(supported),
            "conflict={}".format(conflict),
            "needs_ai_review={}".format(review),
            "missing={}".format(missing),
            "unresolved_visible={}".format(bool(conflict or review or missing)),
            "blocker_report_available={}".format(bool(blocker_report.get("available"))),
            "blocker_report_path={}".format(blocker_report.get("path") or "--"),
            "blocker_report_rows_with_unresolved={}".format(int_number(blocker_summary.get("rows_with_unresolved"))),
            "blocker_report_activity_rows={}".format(int_number(blocker_summary.get("activity_blocker_rows"))),
            "blocker_report_learning_rows={}".format(int_number(blocker_summary.get("learning_blocker_rows"))),
            "required={}".format("；".join(list_or_empty(summary.get("decision_cross_check_requirements"))) or "--"),
        ],
        "冲突、待审、缺失项必须进入盘前 AI 和人工复核问题清单；结构覆盖 ready 不等于证据全部支持。",
    )


def load_cross_evidence_blocker_report(path):
    # type: (Any) -> Dict[str, Any]
    if not path:
        return {"available": False, "path": "", "summary": {}, "error": ""}
    target = Path(path)
    result = {"available": False, "path": str(target), "summary": {}, "error": ""}
    if not target.exists() or not target.is_file():
        return result
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        result["error"] = str(exc)
        return result
    if not isinstance(data, dict):
        result["error"] = "cross-evidence blocker report must contain a mapping"
        return result
    result.update(data)
    result["available"] = True
    result["path"] = str(target)
    return result


def check_cross_evidence_review_queue(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    markdown_path = Path(str(path)).with_suffix(".md")
    summary = dict_or_empty(report.get("summary"))
    queue_items = list_or_empty(report.get("queue_items"))
    policy = dict_or_empty(report.get("ai_review_policy"))
    safety = dict_or_empty(report.get("safety_boundary"))
    queue_keys = [str(item.get("key") or "") for item in queue_items if isinstance(item, dict)]
    queue_item_count = int_number(summary.get("queue_item_count")) or len(queue_items)
    unresolved_rows = int_number(summary.get("rows_with_unresolved"))
    version_ok = report.get("version") == CROSS_EVIDENCE_REVIEW_QUEUE_VERSION
    safety_ok = all(bool(safety.get(key)) for key in [
        "read_only_report",
        "does_not_call_ai",
        "does_not_query_qmt",
        "does_not_read_accounts",
        "does_not_read_orders",
        "does_not_read_trades",
        "does_not_create_orders",
        "does_not_cancel_orders",
        "does_not_read_credentials",
        "queue_is_not_evidence",
    ])
    policy_ok = all(bool(policy.get(key)) for key in [
        "must_review_by_priority",
        "must_preserve_unresolved_gaps",
        "must_add_at_least_two_unlisted_context_checks",
        "model_added_checks_are_follow_up_questions_only",
        "missing_activity_is_not_no_activity",
        "draft_learning_reviews_do_not_affect_ranking",
    ])
    queue_shape_ok = all(
        isinstance(item, dict)
        and item.get("priority") is not None
        and item.get("key")
        and item.get("evidence_needed")
        and item.get("forbidden_substitute")
        and isinstance(item.get("current_status"), dict)
        and isinstance(item.get("next_actions"), list)
        for item in queue_items
    )
    queue_presence_ok = queue_item_count > 0 or unresolved_rows == 0
    markdown_ok = (
        markdown_path.exists()
        and file_contains_text(markdown_path, "AShare Copilot Cross-Evidence Review Queue")
        and file_contains_text(markdown_path, "## Queue")
    )
    if not report:
        status = "missing"
    elif version_ok and safety_ok and policy_ok and queue_shape_ok and queue_presence_ok and markdown_ok:
        status = "ready"
    else:
        status = "missing"
    return check(
        "cross_evidence_review_queue",
        "Cross-Evidence Review Queue",
        status,
        "queue_items={} unresolved_rows={} before_open={} qmt_or_postmarket={}.".format(
            queue_item_count,
            unresolved_rows,
            int_number(summary.get("before_open_queue_count")),
            int_number(summary.get("postmarket_or_qmt_queue_count")),
        ),
        [
            "path={}".format(str(path)),
            "markdown={}".format(str(markdown_path)),
            "version={}".format(report.get("version") or "--"),
            "version_ok={}".format(version_ok),
            "keys={}".format(",".join(queue_keys) or "--"),
            "activity_queue_rows={}".format(int_number(summary.get("activity_queue_rows"))),
            "company_queue_rows={}".format(int_number(summary.get("company_queue_rows"))),
            "learning_queue_rows={}".format(int_number(summary.get("learning_queue_rows"))),
            "policy_ok={}".format(policy_ok),
            "safety_queue_is_not_evidence={}".format(bool(safety.get("queue_is_not_evidence"))),
            "safety_no_ai_no_qmt={}".format(bool(safety.get("does_not_call_ai")) and bool(safety.get("does_not_query_qmt"))),
        ],
        "Run .\\run_cross_evidence_review_queue.ps1 after refreshing the blocker report; this is AI/manual tasking, not evidence.",
    )


def check_point_basis(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    point_rows = 0
    side_rows = 0
    ai_required_rows = 0
    priority_model_rows = 0
    cross_status_rows = 0
    review_queue_rows = 0
    ai_question_rows = 0
    manual_only_rows = 0
    side_contract_rows = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        point_basis = dict_or_empty(item.get("point_basis") or dict_or_empty(item.get("suggestion")).get("point_basis"))
        if point_basis:
            point_rows += 1
        side_cards = [
            dict_or_empty(point_basis.get(side))
            for side in ("buy", "sell", "risk")
        ]
        if all(side_cards):
            side_rows += 1
        if point_basis.get("ai_required") or any(
            dict_or_empty(point_basis.get(side)).get("ai_required")
            for side in ("buy", "sell", "risk")
        ):
            ai_required_rows += 1
        if point_basis.get("manual_only") is True and all(card.get("manual_only") is True for card in side_cards):
            manual_only_rows += 1
        priority_keys = [
            str(row.get("key") or "")
            for row in list_or_empty(point_basis.get("priority_model"))
            if isinstance(row, dict)
        ]
        if all(key in priority_keys for key in REQUIRED_BASIS_KEYS):
            priority_model_rows += 1
        cross_counts = dict_or_empty(point_basis.get("cross_status_counts"))
        if all(key in cross_counts for key in ("supported", "conflict", "needs_ai_review", "missing")):
            cross_status_rows += 1
        if (
            isinstance(point_basis.get("adaptive_review_queue"), list)
            and point_basis.get("adaptive_review_version")
            and point_basis.get("extra_context_check_required") is True
            and isinstance(point_basis.get("missing_inputs"), list)
        ):
            review_queue_rows += 1
        if isinstance(point_basis.get("ai_review_questions"), list):
            ai_question_rows += 1
        if all(
            isinstance(card.get("prerequisites"), list)
            and isinstance(card.get("must_cross_check"), list)
            and len(card.get("must_cross_check") or []) >= 5
            and isinstance(card.get("invalid_if"), list)
            and isinstance(card.get("postmarket_review_focus_items"), list)
            and len(card.get("postmarket_review_focus_items") or []) >= 3
            and card.get("ai_required") is True
            for card in side_cards
        ):
            side_contract_rows += 1
    status = "ready" if (
        point_rows == len(items)
        and side_rows == len(items)
        and ai_required_rows == len(items)
        and manual_only_rows == len(items)
        and priority_model_rows == len(items)
        and cross_status_rows == len(items)
        and review_queue_rows == len(items)
        and ai_question_rows == len(items)
        and side_contract_rows == len(items)
        and len(items) > 0
    ) else "missing"
    return check(
        "point_basis",
        "买入/止盈/风控点位依据",
        status,
        "point_basis 覆盖 {}/{} 行，买入/卖出/风控侧卡覆盖 {}/{} 行，AI 要求 {}/{} 行。".format(
            point_rows,
            len(items),
            side_rows,
            len(items),
            ai_required_rows,
            len(items),
        ),
        [
            "point_basis_version={}".format(summary.get("point_basis_version") or "--"),
            "policy={}".format(short(summary.get("point_basis_policy"), 220)),
            "manual_only_rows={}/{}".format(manual_only_rows, len(items)),
            "priority_model_required_keys={}".format(",".join(REQUIRED_BASIS_KEYS)),
            "priority_model_rows={}/{}".format(priority_model_rows, len(items)),
            "cross_status_rows={}/{}".format(cross_status_rows, len(items)),
            "review_queue_rows={}/{}".format(review_queue_rows, len(items)),
            "ai_question_rows={}/{}".format(ai_question_rows, len(items)),
            "side_contract_rows={}/{}".format(side_contract_rows, len(items)),
        ],
        "点位只是人工观察线，正式使用必须经过冻结计划和 AI 复核。",
    )


def check_point_evidence_adjustment(summary, items):
    # type: (Dict[str, Any], List[Any]) -> Dict[str, Any]
    adjustment_rows = 0
    applied_rows = 0
    manual_only_rows = 0
    broker_instruction_rows = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        suggestion = dict_or_empty(item.get("suggestion"))
        point_basis = dict_or_empty(item.get("point_basis") or suggestion.get("point_basis"))
        adjustment = dict_or_empty(
            point_basis.get("evidence_point_adjustment")
            or suggestion.get("evidence_point_adjustment")
            or item.get("evidence_point_adjustment")
        )
        if adjustment.get("version") == POINT_EVIDENCE_ADJUSTMENT_VERSION:
            adjustment_rows += 1
        if adjustment.get("applied"):
            applied_rows += 1
        if adjustment.get("manual_only") is True:
            manual_only_rows += 1
        if adjustment.get("broker_instruction") is True:
            broker_instruction_rows += 1

    summary_version_ok = summary.get("point_evidence_adjustment_version") == POINT_EVIDENCE_ADJUSTMENT_VERSION
    stats_visible = any(
        int_number(summary.get(key)) > 0
        for key in (
            "point_evidence_adjusted_row_count",
            "point_evidence_gap_row_count",
            "point_evidence_buy_size_reduced_count",
            "point_evidence_buy_deeper_count",
            "point_evidence_sell_tightened_count",
            "point_evidence_risk_tightened_count",
        )
    )
    status = "ready" if (
        summary_version_ok
        and adjustment_rows == len(items)
        and manual_only_rows == len(items)
        and broker_instruction_rows == 0
        and len(items) > 0
    ) else "missing"
    label = "\u8bc1\u636e\u5e94\u7528\u5230\u70b9\u4f4d/\u80a1\u6570"
    detail = (
        "\u8bc1\u636e\u8c03\u8282\u8986\u76d6 {}/{} \u884c\uff0c"
        "\u5df2\u5e94\u7528 {}/{} \u884c\uff0c"
        "\u4eba\u5de5\u53c2\u8003 {}/{} \u884c\u3002"
    ).format(adjustment_rows, len(items), applied_rows, len(items), manual_only_rows, len(items))
    next_action = (
        "\u70b9\u4f4d/\u80a1\u6570\u4e0d\u5e94\u53ea\u6765\u81ea\u73b0\u4ef7\u516c\u5f0f\uff1b"
        "\u8fd9\u4ecd\u662f\u76d8\u524d\u51bb\u7ed3\u548c AI \u590d\u6838\u524d\u7684\u4eba\u5de5\u53c2\u8003\u3002"
    )
    return check(
        "point_evidence_adjustment",
        label,
        status,
        detail,
        [
            "point_evidence_adjustment_version={}".format(summary.get("point_evidence_adjustment_version") or "--"),
            "adjusted_rows={}".format(summary.get("point_evidence_adjusted_row_count") or 0),
            "gap_rows={}".format(summary.get("point_evidence_gap_row_count") or 0),
            "buy_size_reduced={}".format(summary.get("point_evidence_buy_size_reduced_count") or 0),
            "buy_deeper={}".format(summary.get("point_evidence_buy_deeper_count") or 0),
            "sell_tightened={}".format(summary.get("point_evidence_sell_tightened_count") or 0),
            "risk_tightened={}".format(summary.get("point_evidence_risk_tightened_count") or 0),
            "stats_visible={}".format(stats_visible),
            "broker_instruction_rows={}".format(broker_instruction_rows),
        ],
        next_action,
    )
    return check(
        "point_evidence_adjustment",
        "è¯æ®åº”ç”¨åˆ°ç‚¹ä½/è‚¡æ•°",
        status,
        "è¯æ®è°ƒèŠ‚è¦†ç›– {}/{} è¡Œï¼Œå·²åº”ç”¨ {}/{} è¡Œï¼Œäººå·¥å‚è€ƒ {}/{} è¡Œã€‚".format(
            adjustment_rows,
            len(items),
            applied_rows,
            len(items),
            manual_only_rows,
            len(items),
        ),
        [
            "point_evidence_adjustment_version={}".format(summary.get("point_evidence_adjustment_version") or "--"),
            "adjusted_rows={}".format(summary.get("point_evidence_adjusted_row_count") or 0),
            "gap_rows={}".format(summary.get("point_evidence_gap_row_count") or 0),
            "buy_size_reduced={}".format(summary.get("point_evidence_buy_size_reduced_count") or 0),
            "buy_deeper={}".format(summary.get("point_evidence_buy_deeper_count") or 0),
            "sell_tightened={}".format(summary.get("point_evidence_sell_tightened_count") or 0),
            "risk_tightened={}".format(summary.get("point_evidence_risk_tightened_count") or 0),
            "stats_visible={}".format(stats_visible),
            "broker_instruction_rows={}".format(broker_instruction_rows),
        ],
        "ç‚¹ä½/è‚¡æ•°ä¸åº”åªæ¥è‡ªçŽ°ä»·å…¬å¼ï¼›ä½†è¿™ä»ç„¶åªæ˜¯ç›˜å‰å†»ç»“å’Œ AI å¤æ ¸å‰çš„äººå·¥å‚è€ƒã€‚",
    )


def check_source_coverage(summary, external_notes=None, gap_report=None):
    # type: (Dict[str, Any], Any, Any) -> Dict[str, Any]
    market_ready = bool(summary.get("market_benchmark_available"))
    research_notes_count = int_number(summary.get("research_notes_item_count"))
    external_notes = external_notes if isinstance(external_notes, dict) else {}
    research_notes = external_notes.get("research_notes") if isinstance(external_notes.get("research_notes"), dict) else {}
    research_metadata = research_notes.get("metadata") if isinstance(research_notes.get("metadata"), dict) else {}
    research_review_status = str(research_metadata.get("review_status") or "").strip()
    research_ai_status = str(research_metadata.get("ai_review_status") or "").strip()
    research_ai_report = str(research_metadata.get("ai_review_report") or "").strip()
    research_ai_report_ready = report_path_exists(research_ai_report)
    research_ai_reviewed = (
        research_review_status in ("ai_reviewed_research_source", "ai_reviewed_research_context")
        and research_ai_status == "ok"
        and research_ai_report_ready
    )
    research_not_final_truth = bool(research_metadata.get("not_final_truth"))
    external_market = external_section_count(external_notes, "us_market")
    external_sector = external_section_count(external_notes, "sectors")
    external_company = external_section_count(external_notes, "companies")
    external_risk = external_section_count(external_notes, "risks")
    gap_report = gap_report if isinstance(gap_report, dict) else {}
    gap_counts = dict_or_empty(gap_report.get("counts"))
    external_gaps = []
    if not market_ready:
        external_gaps.append("market_benchmark")
    if external_market <= 0:
        external_gaps.append("external_macro")
    if external_sector <= 0:
        external_gaps.append("external_sector")
    if external_company <= 0:
        external_gaps.append("external_company")
    if external_risk <= 0:
        external_gaps.append("external_risk")
    structured_gap = research_notes_count <= 0
    if structured_gap:
        external_gaps.append("structured_research_notes")
    if research_notes_count > 0 and not research_ai_reviewed and (
        research_not_final_truth or research_review_status in ("rss_digest_unverified", "unverified")
    ):
        external_gaps.append("structured_research_notes_unverified")
    status = "ready" if not external_gaps else "warning"
    return check(
        "source_coverage",
        "行业/大盘/国际/公司事件来源覆盖",
        status,
        "宽基样本 {}，最新日期 {}；外部线索 宏观 {} / 行业 {} / 公司 {} / 风险 {}；research_notes {} 条，公司 {} / 行业 {} / 宏观 {} / 风险 {}。".format(
            int_number(summary.get("market_benchmark_sample_code_count")),
            summary.get("market_benchmark_latest_trade_date") or "--",
            external_market,
            external_sector,
            external_company,
            external_risk,
            research_notes_count,
            int_number(summary.get("research_notes_company_count")),
            int_number(summary.get("research_notes_sector_count")),
            int_number(summary.get("research_notes_macro_count")),
            int_number(summary.get("research_notes_risk_count")),
        ),
        [
            "market_benchmark_available={}".format(market_ready),
            "external_notes_available={}".format(bool(external_notes.get("available"))),
            "external_notes_generated_at={}".format(external_notes.get("generated_at") or "--"),
            "research_notes_review_status={}".format(research_review_status or "--"),
            "research_notes_ai_review_status={}".format(research_ai_status or "--"),
            "research_notes_ai_review_report={}".format(research_ai_report or "--"),
            "research_notes_ai_review_report_ready={}".format(research_ai_report_ready),
            "research_notes_not_final_truth={}".format(research_not_final_truth),
            "research_notes_ai_reviewed_context={}".format(research_ai_reviewed),
            "gap_report_available={}".format(bool(gap_report.get("available"))),
            "gap_report_todo_count={}".format(int_number(gap_counts.get("total"))),
            "market_policy={}".format(short(summary.get("market_benchmark_policy"), 200)),
            "gaps={}".format(",".join(external_gaps) or "none"),
        ],
        "先运行 .\\run_research_gap_report.ps1 生成待补证据清单，再把已核实事实写入 research_notes.yaml。",
    )


def report_path_exists(value):
    # type: (Any) -> bool
    text = str(value or "").strip()
    if not text:
        return False
    target = Path(text)
    if not target.is_absolute():
        target = PROJECT_DIR / target
    return target.exists() and target.is_file()


def external_section_count(external_notes, key):
    # type: (Dict[str, Any], str) -> int
    for section in list_or_empty(external_notes.get("sections")):
        if isinstance(section, dict) and section.get("key") == key:
            return int_number(section.get("count"))
    value = external_notes.get(key)
    if isinstance(value, list):
        return len(value)
    return int_number(external_notes.get("{}_count".format(key)))


def load_research_gap_report(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    result = {"available": False, "path": str(target), "counts": {}, "error": ""}
    if not target.exists() or not target.is_file():
        return result
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        result["error"] = str(exc)
        return result
    if not isinstance(data, dict):
        result["error"] = "research gap report must contain a mapping"
        return result
    result.update(data)
    result["available"] = True
    result["path"] = str(target)
    return result


def check_activity_evidence(summary, premarket):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    status_key = str(summary.get("activity_evidence_status") or "")
    archive_count = int_number(summary.get("activity_archive_snapshot_count"))
    historical_codes = int_number(summary.get("activity_historical_code_count"))
    if status_key == "current_day_snapshot":
        status = "ready"
    elif archive_count > 0 or historical_codes > 0 or status_key in ("historical_archive_only", "stale_current_snapshot"):
        status = "warning"
    else:
        status = "missing"
    premarket_activity = dict_or_empty(premarket.get("activity_evidence"))
    refresh_status = str(summary.get("activity_refresh_status") or "")
    refresh_timestamp = str(summary.get("activity_refresh_timestamp") or "")
    refresh_message = str(summary.get("activity_refresh_message") or "")
    snapshot_file_available = bool(summary.get("activity_snapshot_available"))
    target_snapshot_available = bool(
        summary.get("activity_target_snapshot_available")
        or summary.get("activity_snapshot_matches_target")
        or status_key == "current_day_snapshot"
    )
    snapshot_date = str(summary.get("activity_snapshot_date") or "--")
    return check(
        "activity_evidence",
        "历史委托/委托状态/成交证据",
        status,
        "{}；快照文件={}，目标日快照={}，快照日期 {}，快照代码 {}，证据代码 {}，历史快照 {}，历史代码 {}。".format(
            summary.get("activity_evidence_label") or status_key or "--",
            snapshot_file_available,
            target_snapshot_available,
            snapshot_date,
            int_number(summary.get("activity_snapshot_code_count")),
            int_number(summary.get("activity_evidence_code_count")),
            archive_count,
            historical_codes,
        ),
        [
            "message={}".format(short(summary.get("activity_evidence_message"), 220)),
            "premarket_activity_status={}".format(premarket_activity.get("status") or "--"),
            "snapshot_file_available={}".format(snapshot_file_available),
            "target_day_snapshot_available={}".format(target_snapshot_available),
            "snapshot_date={}".format(snapshot_date),
            "legacy_current_snapshot_available={}".format(bool(summary.get("activity_current_snapshot_available"))),
            "last_refresh_status={}".format(refresh_status or "--"),
            "last_refresh_time={}".format(refresh_timestamp or "--"),
            "last_refresh_message={}".format(short(refresh_message, 180) or "--"),
        ],
        "运行只读 activity refresh 并归档；没有快照时必须保持为证据缺口。",
    )


def _check_activity_interface_capability_legacy_corrupt(interface_path, failure_path):
    # type: (Any, Any) -> Dict[str, Any]
    report = load_yaml_file(interface_path)
    failure = load_yaml_file(failure_path)
    if report:
        interface = dict_or_empty(report.get("xttrader_interface_capability"))
        policy = dict_or_empty(report.get("history_policy"))
        safety = dict_or_empty(report.get("safety_boundary"))
        path_used = interface_path
    else:
        interface = dict_or_empty(failure.get("xttrader_interface_capability"))
        policy = dict_or_empty(failure.get("history_policy"))
        safety = {"read_only_report": True}
        path_used = failure_path
    read_methods = dict_or_empty(interface.get("read_methods"))
    current_day_ready = bool(
        interface.get("has_query_stock_orders")
        and interface.get("has_query_stock_trades")
    ) or bool(read_methods.get("query_stock_orders") and read_methods.get("query_stock_trades"))
    historical_methods = list_or_empty(interface.get("historical_order_trade_methods") or policy.get("historical_method_candidates"))
    date_range_methods = list_or_empty(interface.get("date_or_range_activity_methods") or policy.get("date_or_range_activity_methods"))
    safe = bool(
        safety.get("read_only_report", True)
        and safety.get("does_not_query_accounts", True)
        and safety.get("does_not_read_orders", True)
        and safety.get("does_not_read_trades", True)
        and safety.get("does_not_create_orders", True)
        and safety.get("does_not_cancel_orders", True)
    )
    if not interface:
        status = "missing"
    elif not safe:
        status = "missing"
    elif current_day_ready:
        status = "warning" if not historical_methods else "warning"
    else:
        status = "missing"
    return check(
        "activity_interface_capability",
        "QMT åªè¯»å§”æ‰˜/æˆäº¤æŽ¥å£èƒ½åŠ›",
        status,
        "å½“æ—¥æ–¹æ³•={}ï¼ŒåŽ†å²å›žå¡«å€™é€‰ {}ï¼ŒæŠ¥å‘Š={}ã€‚".format(
            current_day_ready,
            len(historical_methods),
            "standalone" if report else "failure_fallback",
        ),
        [
            "interface_report={}".format(str(path_used)),
            "import_ok={}".format(interface.get("import_ok")),
            "read_methods={}".format(read_methods),
            "orders_scope={}".format(interface.get("orders_scope") or policy.get("orders_scope") or "--"),
            "trades_scope={}".format(interface.get("trades_scope") or policy.get("trades_scope") or "--"),
            "historical_order_trade_methods={}".format(",".join(str(item) for item in historical_methods) or "none"),
            "date_or_range_activity_methods={}".format(",".join(str(item) for item in date_range_methods) or "none"),
            "method_introspection_is_not_activity_evidence={}".format(bool(policy.get("method_introspection_is_not_activity_evidence", True))),
            "verified_historical_backfill={}".format(bool(policy.get("verified_historical_backfill"))),
            "safety_read_only={}".format(safe),
        ],
        "ç”¨ .\\run_qmt_activity_interface_report.ps1 åˆ·æ–°ï¼›æ–¹æ³•å/ç­¾åæ£€æŸ¥åªè¯æ˜ŽæŽ¥å£èƒ½åŠ›ï¼Œä¸æ˜¯å§”æ‰˜/æˆäº¤è¯æ®ã€‚",
    )


def check_activity_interface_capability(interface_path, failure_path):
    # type: (Any, Any) -> Dict[str, Any]
    report = load_yaml_file(interface_path)
    failure = load_yaml_file(failure_path)
    if report:
        interface = dict_or_empty(report.get("xttrader_interface_capability"))
        policy = dict_or_empty(report.get("history_policy"))
        safety = dict_or_empty(report.get("safety_boundary"))
        path_used = interface_path
    else:
        interface = dict_or_empty(failure.get("xttrader_interface_capability"))
        policy = dict_or_empty(failure.get("history_policy"))
        safety = {"read_only_report": True}
        path_used = failure_path
    read_methods = dict_or_empty(interface.get("read_methods"))
    current_day_ready = bool(
        interface.get("has_query_stock_orders")
        and interface.get("has_query_stock_trades")
    ) or bool(read_methods.get("query_stock_orders") and read_methods.get("query_stock_trades"))
    historical_methods = list_or_empty(interface.get("historical_order_trade_methods") or policy.get("historical_method_candidates"))
    date_range_methods = list_or_empty(interface.get("date_or_range_activity_methods") or policy.get("date_or_range_activity_methods"))
    safe = bool(
        safety.get("read_only_report", True)
        and safety.get("does_not_query_accounts", True)
        and safety.get("does_not_read_orders", True)
        and safety.get("does_not_read_trades", True)
        and safety.get("does_not_create_orders", True)
        and safety.get("does_not_cancel_orders", True)
    )
    if not interface:
        status = "missing"
    elif not safe:
        status = "missing"
    elif current_day_ready:
        status = "warning"
    else:
        status = "missing"
    return check(
        "activity_interface_capability",
        "QMT 只读委托/成交接口能力",
        status,
        "当日方法={}，历史回填候选 {}，报告={}。".format(
            current_day_ready,
            len(historical_methods),
            "standalone" if report else "failure_fallback",
        ),
        [
            "interface_report={}".format(str(path_used)),
            "import_ok={}".format(interface.get("import_ok")),
            "read_methods={}".format(read_methods),
            "orders_scope={}".format(interface.get("orders_scope") or policy.get("orders_scope") or "--"),
            "trades_scope={}".format(interface.get("trades_scope") or policy.get("trades_scope") or "--"),
            "historical_order_trade_methods={}".format(",".join(str(item) for item in historical_methods) or "none"),
            "date_or_range_activity_methods={}".format(",".join(str(item) for item in date_range_methods) or "none"),
            "method_introspection_is_not_activity_evidence={}".format(bool(policy.get("method_introspection_is_not_activity_evidence", True))),
            "verified_historical_backfill={}".format(bool(policy.get("verified_historical_backfill"))),
            "safety_read_only={}".format(safe),
        ],
        "用 .\\run_qmt_activity_interface_report.ps1 刷新；方法名/签名检查只证明接口能力，不是委托/成交证据。",
    )


def check_activity_parser_probe(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    summary = dict_or_empty(report.get("summary"))
    safety = dict_or_empty(report.get("safety_boundary"))
    policy = dict_or_empty(report.get("policy"))
    safe = bool(
        safety.get("read_only_report")
        and safety.get("offline_synthetic_cases_only")
        and safety.get("does_not_connect_qmt")
        and safety.get("does_not_query_accounts")
        and safety.get("does_not_read_orders")
        and safety.get("does_not_read_trades")
        and safety.get("does_not_create_orders")
        and safety.get("does_not_cancel_orders")
        and safety.get("does_not_call_ai")
    )
    parser_ready = bool(report.get("parser_ready"))
    not_evidence = bool(policy.get("parser_probe_is_not_activity_evidence"))
    if not report:
        status = "warning"
    elif not safe:
        status = "missing"
    elif not parser_ready:
        status = "warning"
    else:
        status = "ready"
    return check(
        "activity_parser_probe",
        "委托/成交解析器自检",
        status,
        "解析器 ready={}；样例 {}，通过 {}，失败 {}。".format(
            parser_ready,
            int_number(summary.get("case_count")),
            int_number(summary.get("passed_count")),
            int_number(summary.get("failed_count")),
        ),
        [
            "path={}".format(str(path)),
            "direction_cases={}".format(int_number(summary.get("direction_case_count"))),
            "status_cases={}".format(int_number(summary.get("status_case_count"))),
            "scope_cases={}".format(int_number(summary.get("scope_case_count"))),
            "token_cases={}".format(int_number(summary.get("token_case_count"))),
            "parser_probe_is_not_activity_evidence={}".format(not_evidence),
            "safe_offline_probe={}".format(safe),
        ],
        "运行 .\\run_activity_parser_probe.ps1；这只证明本地解析器能识别买卖/状态/当日历史关键词，不是委托或成交证据。",
    )


def check_historical_activity_contract(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    contract = dict_or_empty(report.get("contract"))
    summary = dict_or_empty(report.get("summary"))
    current = dict_or_empty(contract.get("current_state"))
    safety = dict_or_empty(report.get("safety_boundary"))
    contract_ok = bool(report.get("contract_ok")) and historical_activity_contract_ok(contract)
    safety_ok = bool(
        safety.get("read_only_report")
        and safety.get("does_not_query_qmt")
        and safety.get("does_not_query_accounts")
        and safety.get("does_not_read_orders")
        and safety.get("does_not_read_trades")
        and safety.get("does_not_call_ai")
        and safety.get("does_not_create_orders")
        and safety.get("does_not_cancel_orders")
        and safety.get("does_not_read_credentials")
        and safety.get("contract_report_is_not_activity_evidence")
    )
    evidence_ready = bool(summary.get("evidence_ready") or current.get("evidence_ready"))
    allowed_count = len(list_or_empty(contract.get("allowed_sources")))
    forbidden_count = len(list_or_empty(contract.get("forbidden_substitutes")))
    distinct_days = summary.get("distinct_archive_days") if "distinct_archive_days" in summary else current.get("distinct_archive_days")
    required_days = summary.get("required_distinct_archive_days") if "required_distinct_archive_days" in summary else current.get("required_distinct_archive_days")
    verified_backfill = summary.get("verified_historical_backfill") if "verified_historical_backfill" in summary else current.get("verified_historical_backfill")
    if not report:
        status = "warning"
    elif not contract_ok or not safety_ok:
        status = "missing"
    else:
        status = "ready"
    return check(
        "historical_activity_contract",
        "历史委托/成交证据契约",
        status,
        "contract={} ok={} evidence_ready={} history_days={}/{} broker_verified_backfill={}.".format(
            contract.get("version") or report.get("contract_version") or "--",
            contract_ok,
            evidence_ready,
            distinct_days or 0,
            required_days or 0,
            verified_backfill,
        ),
        [
            "path={}".format(str(path)),
            "required_contract_version={}".format(HISTORICAL_ACTIVITY_CONTRACT_VERSION),
            "contract_ok={}".format(contract_ok),
            "safety_ok={}".format(safety_ok),
            "allowed_source_count={}".format(allowed_count),
            "forbidden_substitute_count={}".format(forbidden_count),
            "archive_policy_ready={}".format(summary.get("archive_policy_ready") if "archive_policy_ready" in summary else current.get("archive_policy_ready")),
            "code_count={}".format(summary.get("code_count") if "code_count" in summary else current.get("code_count")),
            "order_count={}".format(summary.get("order_count") if "order_count" in summary else current.get("order_count")),
            "trade_count={}".format(summary.get("trade_count") if "trade_count" in summary else current.get("trade_count")),
            "missing_activity_is_not_no_activity={}".format(dict_or_empty(contract.get("claim_policy")).get("missing_activity_is_not_no_activity") if contract else "--"),
            "empty_archive_index_is_not_no_activity={}".format(dict_or_empty(contract.get("claim_policy")).get("empty_archive_index_is_not_no_activity") if contract else "--"),
            "ai_may_not_fill_missing_activity_evidence={}".format(dict_or_empty(contract.get("claim_policy")).get("ai_may_not_fill_missing_activity_evidence") if contract else "--"),
        ],
        "Run .\\run_historical_activity_contract_report.ps1. This proves source/forbidden-substitute rules only; it does not replace real archives or broker-verified backfill.",
    )


def check_historical_activity_contract_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    brief = dict_or_empty(premarket_data.get("brief"))
    frozen_status = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen_status.get("target_date") or brief.get("brief_date") or "")

    plan_path_text = str(frozen_status.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    plan_report = dict_or_empty(plan.get("historical_activity_contract_report"))
    plan_md_path = plan_path.with_suffix(".md")

    brief_report = dict_or_empty(brief.get("historical_activity_contract_report"))
    brief_markdown = str(brief.get("markdown") or "")
    brief_md_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date or brief.get("brief_date") or china_today())

    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    postmarket_report = dict_or_empty(postmarket.get("historical_activity_contract_report"))
    postmarket_md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    postmarket_due = postmarket_due_for_target(target_date)
    postmarket_ok = historical_activity_contract_report_current(postmarket_report) if postmarket else not postmarket_due
    postmarket_md_visible = (
        file_contains_text(postmarket_md_path, "Historical activity contract")
        if postmarket
        else not postmarket_due
    )

    plan_ok = historical_activity_contract_report_current(plan_report)
    brief_ok = historical_activity_contract_report_current(brief_report)
    plan_md_visible = file_contains_text(plan_md_path, "Historical activity contract")
    brief_md_visible = ("Historical activity contract" in brief_markdown) or file_contains_text(brief_md_path, "Historical activity contract")

    if plan_ok and brief_ok and postmarket_ok and plan_md_visible and brief_md_visible and postmarket_md_visible:
        status = "ready"
    elif plan_report or brief_report or postmarket_report:
        status = "warning"
    else:
        status = "missing"

    plan_summary = dict_or_empty(plan_report.get("summary"))
    brief_summary = dict_or_empty(brief_report.get("summary"))
    postmarket_summary = dict_or_empty(postmarket_report.get("summary"))
    return check(
        "historical_activity_contract_package",
        "正式工件历史活动证据契约包",
        status,
        "目标日 {}；冻结计划契约 {}；盘前简报契约 {}；盘后契约 {}。".format(
            target_date or "--",
            plan_report.get("contract_version") or "missing",
            brief_report.get("contract_version") or "missing",
            postmarket_report.get("contract_version") if postmarket else ("not_due" if not postmarket_due else "missing"),
        ),
        [
            "required_contract_version={}".format(HISTORICAL_ACTIVITY_CONTRACT_VERSION),
            "plan_path={}".format(str(plan_path)),
            "plan_contract_ready={}".format(plan_ok),
            "plan_markdown_visible={}".format(plan_md_visible),
            "plan_evidence_ready={}".format(plan_summary.get("evidence_ready") if "evidence_ready" in plan_summary else "--"),
            "plan_days={}/{}".format(plan_summary.get("distinct_archive_days") or 0, plan_summary.get("required_distinct_archive_days") or 0),
            "plan_forbidden_substitutes={}".format(len(list_or_empty(plan_report.get("forbidden_substitute_keys")))),
            "brief_id={}".format(brief.get("id") or "--"),
            "brief_contract_ready={}".format(brief_ok),
            "brief_markdown_visible={}".format(brief_md_visible),
            "brief_evidence_ready={}".format(brief_summary.get("evidence_ready") if "evidence_ready" in brief_summary else "--"),
            "brief_days={}/{}".format(brief_summary.get("distinct_archive_days") or 0, brief_summary.get("required_distinct_archive_days") or 0),
            "brief_forbidden_substitutes={}".format(len(list_or_empty(brief_report.get("forbidden_substitute_keys")))),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(bool(postmarket)),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_contract_ready={}".format(postmarket_ok),
            "postmarket_markdown_visible={}".format(postmarket_md_visible),
            "postmarket_evidence_ready={}".format(postmarket_summary.get("evidence_ready") if "evidence_ready" in postmarket_summary else "--"),
            "postmarket_days={}/{}".format(postmarket_summary.get("distinct_archive_days") or 0, postmarket_summary.get("required_distinct_archive_days") or 0),
            "postmarket_forbidden_substitutes={}".format(len(list_or_empty(postmarket_report.get("forbidden_substitute_keys")))),
        ],
        "重新生成目标日冻结计划、盘前简报和盘后草稿，让正式 AI 包都携带 historical_activity_contract_report；这仍不是活动证据。",
    )


def historical_activity_contract_report_current(report):
    # type: (Dict[str, Any]) -> bool
    data = dict_or_empty(report)
    summary = dict_or_empty(data.get("summary"))
    claim_policy = dict_or_empty(data.get("claim_policy"))
    safety = dict_or_empty(data.get("safety_boundary"))
    allowed = list_or_empty(data.get("allowed_source_keys"))
    forbidden = list_or_empty(data.get("forbidden_substitute_keys"))
    return bool(
        data.get("contract_ok") is True
        and data.get("contract_version") == HISTORICAL_ACTIVITY_CONTRACT_VERSION
        and "evidence_ready" in summary
        and "distinct_archive_days" in summary
        and "required_distinct_archive_days" in summary
        and int_number(summary.get("required_distinct_archive_days")) >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
        and len(allowed) >= 2
        and len(forbidden) >= 10
        and claim_policy.get("missing_activity_is_not_no_activity") is True
        and claim_policy.get("empty_archive_index_is_not_no_activity") is True
        and claim_policy.get("ai_may_not_fill_missing_activity_evidence") is True
        and safety.get("read_only_contract") is True
        and safety.get("contract_is_not_activity_evidence") is True
    )


def check_historical_activity_coverage(summary, failure_path, interface_path):
    # type: (Dict[str, Any], Any, Any) -> Dict[str, Any]
    report = load_yaml_file(failure_path)
    interface_report = load_yaml_file(interface_path)
    archive_index = load_yaml_file(DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT)
    archive_index_coverage = dict_or_empty(archive_index.get("coverage"))
    local_files = dict_or_empty(report.get("local_files"))
    interface = dict_or_empty(interface_report.get("xttrader_interface_capability")) or dict_or_empty(report.get("xttrader_interface_capability"))
    history_policy = dict_or_empty(interface_report.get("history_policy")) or dict_or_empty(report.get("history_policy"))
    support = dict_or_empty(report.get("broker_support_request"))
    archive_count = max(
        int_number(summary.get("activity_archive_snapshot_count")),
        int_number(local_files.get("archive_snapshot_count")),
        int_number(archive_index_coverage.get("archive_count")),
    )
    historical_codes = max(
        int_number(summary.get("activity_historical_code_count")),
        int_number(archive_index_coverage.get("code_count")),
    )
    date_matched_archives = int_number(local_files.get("date_matched_archive_count"))
    latest_archive_date = str(
        summary.get("activity_latest_archive_date")
        or local_files.get("latest_archive_date")
        or archive_index_coverage.get("latest_archive_date")
        or ""
    )
    archive_dates = collect_activity_archive_dates(DEFAULT_ACTIVITY_ARCHIVE_DIR)
    archive_day_count = max(
        len(archive_dates),
        int_number(archive_index_coverage.get("distinct_archive_days")),
    )
    archive_policy_ready = archive_day_count >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
    historical_methods = list_or_empty(interface.get("historical_order_trade_methods"))
    broker_backfill = bool(interface.get("broker_historical_backfill_available") or history_policy.get("broker_historical_backfill_available"))
    current_day_methods = [
        item for item in [
            "query_stock_orders" if interface.get("has_query_stock_orders") else "",
            "query_stock_trades" if interface.get("has_query_stock_trades") else "",
        ]
        if item
    ]
    if (archive_policy_ready and historical_codes > 0) or broker_backfill:
        status = "ready"
    elif archive_count > 0 or archive_day_count > 0 or historical_codes > 0:
        status = "warning"
    else:
        status = "missing"
    support_questions = support.get("questions") if isinstance(support.get("questions"), list) else []
    return check(
        "historical_activity_coverage",
        "历史委托/成交样本覆盖",
        status,
        "历史归档 {}，历史代码 {}，同日归档 {}，最近归档 {}，券商历史回填 {}。".format(
            archive_count,
            historical_codes,
            date_matched_archives,
            latest_archive_date or "--",
            broker_backfill,
        ),
        [
            "min_distinct_archive_days_required={}".format(MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS),
            "distinct_archive_days={}".format(archive_day_count),
            "archive_policy_ready={}".format(archive_policy_ready),
            "archive_day_sample={}".format(",".join(archive_dates[-5:]) if archive_dates else "none"),
            "failure_report={}".format(str(failure_path)),
            "interface_report={}".format(str(interface_path) if interface_report else "not_generated"),
            "archive_index_report={}".format(str(DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT) if archive_index else "not_generated"),
            "archive_index_archive_count={}".format(archive_index_coverage.get("archive_count") or 0),
            "archive_index_distinct_days={}".format(archive_index_coverage.get("distinct_archive_days") or 0),
            "archive_index_code_count={}".format(archive_index_coverage.get("code_count") or 0),
            "archive_index_policy_ready={}".format(archive_index_coverage.get("archive_policy_ready") if archive_index_coverage else False),
            "archive_dir={}".format(str(DEFAULT_ACTIVITY_ARCHIVE_DIR)),
            "daily_plan_activity_status={}".format(summary.get("activity_evidence_status") or "--"),
            "current_day_methods={}".format(",".join(current_day_methods) or "query_stock_orders/query_stock_trades"),
            "orders_scope={}".format(interface.get("orders_scope") or summary.get("activity_interface_orders_scope") or "--"),
            "trades_scope={}".format(interface.get("trades_scope") or summary.get("activity_interface_trades_scope") or "--"),
            "historical_order_trade_methods={}".format(",".join(str(item) for item in historical_methods) or "none"),
            "date_or_range_activity_methods={}".format(",".join(str(item) for item in list_or_empty(interface.get("date_or_range_activity_methods") or history_policy.get("date_or_range_activity_methods"))) or "none"),
            "method_introspection_is_not_activity_evidence={}".format(bool(history_policy.get("method_introspection_is_not_activity_evidence", True))),
            "history_source={}".format(history_policy.get("longer_history_source") or "daily local activity archives"),
            "missing_is_not_no_activity={}".format(bool(history_policy.get("missing_is_not_no_activity", True))),
            "support_request_present={}".format(bool(support)),
            "support_question={}".format(short(support_questions[-1] if support_questions else "", 180) or "--"),
        ],
        "历史委托/成交不能用持仓和可用资金替代；在官方历史 API 未验证前，只能靠每日成功的只读 activity export/archive 累积样本。",
    )


def check_activity_evidence_report_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    report = dict_or_empty(plan.get("activity_evidence_report"))
    counts = dict_or_empty(report.get("counts"))
    rows = list_or_empty(report.get("rows"))
    refresh = dict_or_empty(report.get("last_refresh"))
    failure = dict_or_empty(report.get("failure_diagnostic"))
    runtime = dict_or_empty(failure.get("qmt_runtime_status"))
    readiness = dict_or_empty(failure.get("activity_readiness_gate"))
    connection_probe = dict_or_empty(failure.get("activity_connection_probe"))
    support_request = dict_or_empty(failure.get("broker_support_request"))
    runtime_hint = str(runtime.get("account_activity_service_hint") or "")
    readiness_status = str(readiness.get("status") or "")
    connection_status = str(connection_probe.get("status") or "")
    connection_safety = dict_or_empty(connection_probe.get("safety_boundary"))
    requested_capability = str(support_request.get("requested_capability") or "")
    first_row = dict_or_empty(rows[0]) if rows else {}
    report_present = bool(report) and int_number(counts.get("row_count")) > 0 and bool(rows)

    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date or plan.get("trading_date") or china_today())
    brief_has_section = file_contains_text(brief_path, "委托/成交证据报告")
    brief_has_runtime = (not runtime_hint) or file_contains_text(brief_path, "QMT runtime diagnostic") or file_contains_text(brief_path, runtime_hint)
    brief_has_readiness = (not readiness) or file_contains_text(brief_path, "Activity readiness gate") or file_contains_text(brief_path, readiness_status)
    brief_has_connection = (not connection_probe) or file_contains_text(brief_path, "Activity connect-only preflight") or file_contains_text(brief_path, connection_status)
    support_present = bool(support_request) and bool(requested_capability)
    brief_has_support = (not support_present) or file_contains_text(brief_path, "Broker/QMT support request") or file_contains_text(brief_path, requested_capability)
    if report_present and brief_has_section and brief_has_runtime and brief_has_readiness and brief_has_connection and brief_has_support:
        status = "ready"
    elif report_present:
        status = "warning"
    else:
        status = "missing"
    return check(
        "activity_evidence_report_package",
        "正式 AI 包委托/成交覆盖报告",
        status,
        "冻结计划报告={}，盘前报告可见={}，runtime诊断可见={}，connect预检可见={}；行 {}，缺口 {}，推荐缺口 {}，当前日支持 {}，同日归档支持 {}。".format(
            report_present,
            brief_has_section,
            brief_has_runtime,
            brief_has_connection,
            int_number(counts.get("row_count")),
            int_number(counts.get("missing_count")),
            int_number(counts.get("recommended_missing_count")),
            int_number(counts.get("current_day_supported_count")),
            int_number(counts.get("date_matched_archive_supported_count")),
        ),
        [
            "plan_path={}".format(str(plan_path)),
            "brief_path={}".format(str(brief_path)),
            "last_refresh_status={}".format(refresh.get("status") or "--"),
            "runtime_hint={}".format(runtime_hint or "--"),
            "runtime_component_hint={}".format(runtime.get("account_activity_component_hint") or "--"),
            "readiness_visible={}".format(brief_has_readiness),
            "readiness_status={}".format(readiness_status or "--"),
            "readiness_ready_to_probe={}".format(readiness.get("ready_to_probe")),
            "readiness_component_hint={}".format(readiness.get("account_activity_component_hint") or "--"),
            "connection_probe_visible={}".format(brief_has_connection),
            "connection_probe_status={}".format(connection_status or "--"),
            "connection_probe_ok={}".format(connection_probe.get("connection_ok")),
            "connection_probe_attempt_count={}".format(connection_probe.get("attempt_count") or 0),
            "connection_probe_not_activity_evidence={}".format(bool(connection_safety.get("connection_probe_is_not_activity_evidence"))),
            "broker_support_request_present={}".format(support_present),
            "broker_support_visible={}".format(brief_has_support),
            "broker_support_requested_capability={}".format(short(requested_capability, 160) or "--"),
            "runtime_miniquote={}".format(bool(runtime.get("miniquote_running"))),
            "runtime_minibroker={}".format(bool(runtime.get("minibroker_running"))),
            "runtime_minibroker_file_exists={}".format(bool(runtime.get("minibroker_file_exists"))),
            "first_row_status={}".format(first_row.get("status") or "--"),
            "first_row_evidence_level={}".format(first_row.get("evidence_level") or "--"),
            "coverage_report_only=True",
            "missing_is_not_no_activity=True",
        ],
        "正式冻结计划和盘前报告必须携带 activity_evidence_report；缺口行继续等待真实只读 QMT 快照/归档，不能解释为没有委托或成交。",
    )


def check_objective_evidence_contract_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    brief = dict_or_empty(premarket.get("brief"))
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    brief_contract = dict_or_empty(brief.get("objective_evidence_contract"))
    frozen_contract = dict_or_empty(frozen.get("objective_evidence_contract"))
    postmarket_contract = dict_or_empty(postmarket.get("objective_evidence_contract"))
    brief_policy = dict_or_empty(brief_contract.get("activity_policy"))
    frozen_policy = dict_or_empty(frozen_contract.get("activity_policy"))
    postmarket_policy = dict_or_empty(postmarket_contract.get("activity_policy"))
    postmarket_history = dict_or_empty(postmarket.get("activity_history_window"))
    postmarket_gap_policy = dict_or_empty(postmarket.get("activity_gap_policy"))
    postmarket_exists = bool(postmarket)
    postmarket_due = postmarket_due_for_target(target_date)
    brief_priority_matrix_ready = objective_priority_matrix_current(brief_contract)
    frozen_priority_matrix_ready = objective_priority_matrix_current(frozen_contract)
    postmarket_priority_matrix_ready = objective_priority_matrix_current(postmarket_contract) if postmarket_exists else not postmarket_due
    brief_pairwise_matrix_ready = objective_pairwise_matrix_current(brief_contract)
    frozen_pairwise_matrix_ready = objective_pairwise_matrix_current(frozen_contract)
    postmarket_pairwise_matrix_ready = objective_pairwise_matrix_current(postmarket_contract) if postmarket_exists else not postmarket_due
    brief_point_adjustment_ready = objective_point_evidence_adjustment_current(brief_contract)
    frozen_point_adjustment_ready = objective_point_evidence_adjustment_current(frozen_contract)
    postmarket_point_adjustment_ready = objective_point_evidence_adjustment_current(postmarket_contract) if postmarket_exists else not postmarket_due
    brief_ai_context_ready = objective_ai_context_expansion_current(brief_contract)
    frozen_ai_context_ready = objective_ai_context_expansion_current(frozen_contract)
    postmarket_ai_context_ready = objective_ai_context_expansion_current(postmarket_contract) if postmarket_exists else not postmarket_due
    brief_ready = objective_activity_policy_current(brief_contract)
    frozen_ready = objective_activity_policy_current(frozen_contract)
    postmarket_history_ready = activity_history_window_current(postmarket_history) if postmarket_exists else not postmarket_due
    postmarket_gap_policy_ready = activity_gap_policy_current(postmarket_gap_policy) if postmarket_exists else not postmarket_due
    postmarket_ready = (
        objective_activity_policy_current(postmarket_contract)
        and postmarket_history_ready
        and postmarket_gap_policy_ready
        and postmarket_priority_matrix_ready
        and postmarket_pairwise_matrix_ready
        and postmarket_point_adjustment_ready
        and postmarket_ai_context_ready
        if postmarket_exists
        else not postmarket_due
    )
    if (
        brief_ready
        and frozen_ready
        and postmarket_ready
        and brief_priority_matrix_ready
        and frozen_priority_matrix_ready
        and brief_pairwise_matrix_ready
        and frozen_pairwise_matrix_ready
        and brief_point_adjustment_ready
        and frozen_point_adjustment_ready
        and brief_ai_context_ready
        and frozen_ai_context_ready
    ):
        status = "ready"
    elif brief_contract or frozen_contract or postmarket_contract:
        status = "warning"
    else:
        status = "missing"
    return check(
        "objective_evidence_contract_package",
        "正式产物目标证据契约",
        status,
        "目标日 {}；简报契约 {}；冻结计划契约 {}；历史活动样本窗口 {} / {}。".format(
            target_date or "--",
            brief_contract.get("version") or "missing",
            frozen_contract.get("version") or "missing",
            frozen_policy.get("historical_activity_min_distinct_archive_days")
            or brief_policy.get("historical_activity_min_distinct_archive_days")
            or postmarket_policy.get("historical_activity_min_distinct_archive_days")
            or "--",
            MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS,
        ),
        [
            "required_contract_version={}".format(OBJECTIVE_EVIDENCE_CONTRACT_VERSION),
            "brief_contract_present={}".format(bool(brief_contract)),
            "brief_activity_policy_ready={}".format(brief_ready),
            "brief_row_evidence_priority_matrix_ready={}".format(brief_priority_matrix_ready),
            "brief_pairwise_cross_evidence_matrix_ready={}".format(brief_pairwise_matrix_ready),
            "brief_point_evidence_adjustment_ready={}".format(brief_point_adjustment_ready),
            "brief_ai_context_expansion_ready={}".format(brief_ai_context_ready),
            "brief_min_distinct_archive_days={}".format(brief_policy.get("historical_activity_min_distinct_archive_days") or "--"),
            "brief_distinct_archive_days={}".format(brief_policy.get("historical_activity_distinct_archive_days") if "historical_activity_distinct_archive_days" in brief_policy else "--"),
            "brief_archive_policy_ready={}".format(brief_policy.get("historical_activity_archive_policy_ready") if "historical_activity_archive_policy_ready" in brief_policy else "--"),
            "brief_activity_archive_index_available={}".format(brief_policy.get("activity_archive_index_available") if "activity_archive_index_available" in brief_policy else "--"),
            "brief_activity_archive_index_days={}".format(brief_policy.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in brief_policy else "--"),
            "brief_activity_archive_index_codes={}".format(brief_policy.get("activity_archive_index_code_count") if "activity_archive_index_code_count" in brief_policy else "--"),
            "brief_count_without_distinct_dates_insufficient={}".format(brief_policy.get("historical_activity_count_without_distinct_dates_is_insufficient")),
            "brief_date_matched_archive_required={}".format(brief_policy.get("date_matched_archive_required_for_target_day_activity")),
            "frozen_contract_present={}".format(bool(frozen_contract)),
            "frozen_activity_policy_ready={}".format(frozen_ready),
            "frozen_row_evidence_priority_matrix_ready={}".format(frozen_priority_matrix_ready),
            "frozen_pairwise_cross_evidence_matrix_ready={}".format(frozen_pairwise_matrix_ready),
            "frozen_point_evidence_adjustment_ready={}".format(frozen_point_adjustment_ready),
            "frozen_ai_context_expansion_ready={}".format(frozen_ai_context_ready),
            "frozen_min_distinct_archive_days={}".format(frozen_policy.get("historical_activity_min_distinct_archive_days") or "--"),
            "frozen_distinct_archive_days={}".format(frozen_policy.get("historical_activity_distinct_archive_days") if "historical_activity_distinct_archive_days" in frozen_policy else "--"),
            "frozen_archive_policy_ready={}".format(frozen_policy.get("historical_activity_archive_policy_ready") if "historical_activity_archive_policy_ready" in frozen_policy else "--"),
            "frozen_activity_archive_index_available={}".format(frozen_policy.get("activity_archive_index_available") if "activity_archive_index_available" in frozen_policy else "--"),
            "frozen_activity_archive_index_days={}".format(frozen_policy.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in frozen_policy else "--"),
            "frozen_activity_archive_index_codes={}".format(frozen_policy.get("activity_archive_index_code_count") if "activity_archive_index_code_count" in frozen_policy else "--"),
            "frozen_count_without_distinct_dates_insufficient={}".format(frozen_policy.get("historical_activity_count_without_distinct_dates_is_insufficient")),
            "frozen_date_matched_archive_required={}".format(frozen_policy.get("date_matched_archive_required_for_target_day_activity")),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_contract_present={}".format(bool(postmarket_contract)),
            "postmarket_activity_policy_ready={}".format(postmarket_ready),
            "postmarket_row_evidence_priority_matrix_ready={}".format(postmarket_priority_matrix_ready),
            "postmarket_pairwise_cross_evidence_matrix_ready={}".format(postmarket_pairwise_matrix_ready),
            "postmarket_point_evidence_adjustment_ready={}".format(postmarket_point_adjustment_ready),
            "postmarket_ai_context_expansion_ready={}".format(postmarket_ai_context_ready),
            "postmarket_min_distinct_archive_days={}".format(postmarket_policy.get("historical_activity_min_distinct_archive_days") or "--"),
            "postmarket_distinct_archive_days={}".format(postmarket_policy.get("historical_activity_distinct_archive_days") if "historical_activity_distinct_archive_days" in postmarket_policy else "--"),
            "postmarket_archive_policy_ready={}".format(postmarket_policy.get("historical_activity_archive_policy_ready") if "historical_activity_archive_policy_ready" in postmarket_policy else "--"),
            "postmarket_activity_archive_index_available={}".format(postmarket_policy.get("activity_archive_index_available") if "activity_archive_index_available" in postmarket_policy else "--"),
            "postmarket_activity_archive_index_days={}".format(postmarket_policy.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in postmarket_policy else "--"),
            "postmarket_activity_archive_index_codes={}".format(postmarket_policy.get("activity_archive_index_code_count") if "activity_archive_index_code_count" in postmarket_policy else "--"),
            "postmarket_activity_history_window_ready={}".format(postmarket_history_ready),
            "postmarket_activity_gap_policy_ready={}".format(postmarket_gap_policy_ready),
            "postmarket_activity_gap_policy_version={}".format(postmarket_gap_policy.get("version") or "--"),
            "postmarket_activity_gap_blocks_ai_review={}".format(postmarket_gap_policy.get("activity_gap_blocks_ai_review") if "activity_gap_blocks_ai_review" in postmarket_gap_policy else "--"),
            "postmarket_activity_gap_must_be_visible_to_ai={}".format(postmarket_gap_policy.get("activity_gap_must_be_visible_to_ai") if "activity_gap_must_be_visible_to_ai" in postmarket_gap_policy else "--"),
            "postmarket_missing_activity_is_not_no_activity={}".format(postmarket_gap_policy.get("missing_activity_is_not_no_activity") if "missing_activity_is_not_no_activity" in postmarket_gap_policy else "--"),
            "postmarket_same_day_activity_claim_rule={}".format(postmarket_gap_policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") if "same_day_snapshot_or_date_matched_archive_required_for_activity_claim" in postmarket_gap_policy else "--"),
            "postmarket_historical_gap_must_be_visible_to_ai={}".format(postmarket_gap_policy.get("historical_activity_gap_must_be_visible_to_ai") if "historical_activity_gap_must_be_visible_to_ai" in postmarket_gap_policy else "--"),
            "postmarket_history_local_distinct_archive_days={}".format(postmarket_history.get("local_distinct_archive_days") if "local_distinct_archive_days" in postmarket_history else "--"),
            "postmarket_history_required_distinct_archive_days={}".format(postmarket_history.get("required_distinct_archive_days") if "required_distinct_archive_days" in postmarket_history else "--"),
            "postmarket_history_activity_archive_index_days={}".format(postmarket_history.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in postmarket_history else "--"),
            "postmarket_history_activity_archive_index_path={}".format(postmarket_history.get("activity_archive_index_path") if "activity_archive_index_path" in postmarket_history else "--"),
            "postmarket_history_contract_matches_local={}".format(postmarket_history.get("contract_matches_local_window") if "contract_matches_local_window" in postmarket_history else "--"),
            "postmarket_count_without_distinct_dates_insufficient={}".format(postmarket_policy.get("historical_activity_count_without_distinct_dates_is_insufficient")),
            "postmarket_date_matched_archive_required={}".format(postmarket_policy.get("date_matched_archive_required_for_target_day_activity")),
        ],
        "重新生成目标日冻结持仓计划和盘前简报，确保 AI 复核的 compact package 带最新 objective evidence contract。",
    )


def objective_activity_policy_current(contract):
    # type: (Dict[str, Any]) -> bool
    policy = dict_or_empty(contract.get("activity_policy"))
    return bool(
        contract.get("version") == OBJECTIVE_EVIDENCE_CONTRACT_VERSION
        and policy.get("current_day_snapshot_required_for_current_activity") is True
        and policy.get("historical_activity_requires_archives_or_verified_broker_api") is True
        and int_number(policy.get("historical_activity_min_distinct_archive_days")) >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
        and policy.get("activity_archive_index_required") is True
        and "activity_archive_index_path" in policy
        and "activity_archive_index_available" in policy
        and "activity_archive_index_archive_count" in policy
        and "activity_archive_index_distinct_archive_days" in policy
        and int_number(policy.get("activity_archive_index_distinct_archive_days")) >= 0
        and "activity_archive_index_code_count" in policy
        and "activity_archive_index_order_count" in policy
        and "activity_archive_index_trade_count" in policy
        and "activity_archive_index_policy_ready" in policy
        and "activity_archive_index_day_sample" in policy
        and policy.get("empty_activity_archive_index_is_not_no_activity") is True
        and policy.get("missing_activity_archives_are_evidence_gap") is True
        and "historical_activity_distinct_archive_days" in policy
        and int_number(policy.get("historical_activity_distinct_archive_days")) >= 0
        and "historical_activity_archive_policy_ready" in policy
        and "historical_activity_archive_day_sample" in policy
        and policy.get("historical_activity_count_without_distinct_dates_is_insufficient") is True
        and policy.get("date_matched_archive_required_for_target_day_activity") is True
        and policy.get("missing_activity_is_not_no_activity") is True
        and policy.get("status_file_is_diagnostic_only") is True
    )


def objective_ai_context_expansion_current(contract):
    # type: (Dict[str, Any]) -> bool
    context = dict_or_empty(contract.get("ai_context_expansion"))
    fields = list_or_empty(context.get("structured_context_expansion_required_fields"))
    return bool(
        contract.get("version") == OBJECTIVE_EVIDENCE_CONTRACT_VERSION
        and context.get("required") is True
        and int_number(context.get("min_distinct_categories")) >= MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
        and context.get("matched_categories_must_be_exposed") is True
        and context.get("count_without_category_list_is_insufficient") is True
        and context.get("structured_context_expansion_required") is True
        and int_number(context.get("structured_context_expansion_min_items")) >= STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS
        and all(field in fields for field in ("category", "trigger_reason", "comparison_target", "decision_effect", "verification"))
        and bool(context.get("structured_context_expansion_field"))
        and context.get("generic_extra_check_text_is_insufficient") is True
    )


def objective_priority_matrix_current(contract):
    # type: (Dict[str, Any]) -> bool
    matrix = dict_or_empty(contract.get("row_evidence_priority_matrix"))
    fields = list_or_empty(matrix.get("required_fields"))
    return bool(
        contract.get("version") == OBJECTIVE_EVIDENCE_CONTRACT_VERSION
        and matrix.get("required") is True
        and matrix.get("version") == EVIDENCE_PRIORITY_VERSION
        and matrix.get("explanation_only") is True
        and matrix.get("does_not_change_ranking_or_points") is True
        and all(
            field in fields
            for field in (
                "priority",
                "key",
                "role",
                "weight",
                "score_band",
                "current_status",
                "expected_proof",
                "decision_effect",
                "missing_policy",
                "hard_gate",
            )
        )
    )


def objective_pairwise_matrix_current(contract):
    # type: (Dict[str, Any]) -> bool
    matrix = dict_or_empty(contract.get("pairwise_cross_evidence_matrix"))
    fields = list_or_empty(matrix.get("required_fields"))
    required_pairs = list_or_empty(matrix.get("required_pairs"))
    return bool(
        contract.get("version") == OBJECTIVE_EVIDENCE_CONTRACT_VERSION
        and matrix.get("required") is True
        and matrix.get("version") == PAIRWISE_CROSS_EVIDENCE_VERSION
        and matrix.get("explanation_only") is True
        and matrix.get("does_not_change_ranking_or_points") is True
        and len(required_pairs) >= 6
        and all(
            field in fields
            for field in (
                "priority",
                "key",
                "left_family",
                "right_family",
                "comparison_type",
                "status",
                "decision_effect",
                "missing_policy",
                "postmarket_review_focus",
            )
        )
    )


def objective_point_evidence_adjustment_current(contract):
    # type: (Dict[str, Any]) -> bool
    adjustment = dict_or_empty(contract.get("point_evidence_adjustment"))
    fields = list_or_empty(adjustment.get("required_fields"))
    return bool(
        contract.get("version") == OBJECTIVE_EVIDENCE_CONTRACT_VERSION
        and adjustment.get("required") is True
        and adjustment.get("version") == POINT_EVIDENCE_ADJUSTMENT_VERSION
        and adjustment.get("manual_only") is True
        and adjustment.get("broker_instruction_allowed") is False
        and all(
            field in fields
            for field in (
                "buy_size_multiplier",
                "buy_extra_pullback_pct",
                "sell_cap_above_price_pct",
                "risk_tighten_below_price_pct",
                "evidence_gaps",
                "applied_actions",
                "manual_only",
                "broker_instruction",
            )
        )
    )


def activity_history_window_current(history):
    # type: (Dict[str, Any]) -> bool
    return bool(
        "local_distinct_archive_days" in history
        and "required_distinct_archive_days" in history
        and "activity_archive_index_path" in history
        and "activity_archive_index_available" in history
        and "activity_archive_index_distinct_archive_days" in history
        and int_number(history.get("activity_archive_index_distinct_archive_days")) >= 0
        and "activity_archive_index_code_count" in history
        and "activity_archive_index_policy_ready" in history
        and "formal_contract_archive_index_distinct_archive_days" in history
        and int_number(history.get("required_distinct_archive_days")) >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
        and "local_archive_policy_ready" in history
        and "contract_matches_local_window" in history
        and history.get("contract_matches_local_window") is True
        and history.get("count_without_distinct_dates_is_insufficient") is True
        and history.get("date_matched_archive_required_for_target_day_activity") is True
        and history.get("missing_activity_is_not_no_activity") is True
    )


def activity_gap_policy_current(policy):
    # type: (Dict[str, Any]) -> bool
    return bool(
        policy.get("version") == POSTMARKET_ACTIVITY_GAP_POLICY_VERSION
        and policy.get("activity_gap_blocks_ai_review") is False
        and policy.get("activity_gap_blocks_official_learning_if_ai_ok") is False
        and policy.get("activity_gap_must_be_visible_to_ai") is True
        and policy.get("missing_activity_is_not_no_activity") is True
        and policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") is True
        and policy.get("status_file_is_diagnostic_only") is True
        and policy.get("connection_probe_is_diagnostic_only") is True
        and policy.get("failure_report_is_diagnostic_only") is True
        and policy.get("historical_activity_window_required") is True
        and policy.get("historical_activity_gap_must_be_visible_to_ai") is True
        and policy.get("historical_activity_gap_blocks_ai_review") is False
        and policy.get("empty_archive_index_is_not_no_activity") is True
        and policy.get("historical_activity_count_without_distinct_dates_is_insufficient") is True
    )


def check_scenario_contract_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    items = list_or_empty(plan.get("items"))
    scenario_rows = []
    contract_rows = 0
    fully_structured_rows = 0
    scenario_count = 0
    first_missing = ""
    for item in items:
        if not isinstance(item, dict):
            continue
        scenario_plan = dict_or_empty(item.get("scenario_plan"))
        scenarios = list_or_empty(scenario_plan.get("scenarios"))
        if not scenarios:
            continue
        scenario_rows.append(item)
        if scenario_plan.get("scenario_contract_version") == SCENARIO_CONTRACT_VERSION:
            contract_rows += 1
        row_ok = True
        for scenario in scenarios:
            if not isinstance(scenario, dict):
                continue
            scenario_count += 1
            required_fields = [
                "action_type",
                "prerequisites",
                "invalid_if",
                "postmarket_evidence_checks",
                "point_basis_ref",
                "outcome_branch_version",
                "outcome_branches",
                "review_outcome_template",
                "learning_rule",
            ]
            missing = [
                field for field in required_fields
                if not scenario_contract_field_present(scenario, field)
            ]
            if missing:
                row_ok = False
                if not first_missing:
                    first_missing = "{} missing {}".format(item.get("code") or "--", ",".join(missing))
            if not scenario_outcome_branches_ok(scenario):
                row_ok = False
                if not first_missing:
                    first_missing = "{} missing outcome_branches".format(item.get("code") or "--")
        if row_ok and scenario_plan.get("postmarket_review_required") and scenario_plan.get("official_learning_requires_ai"):
            fully_structured_rows += 1

    row_count = len(scenario_rows)
    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date or plan.get("trading_date") or china_today())
    brief_has_scenarios = (
        file_contains_text(brief_path, "前提/失效")
        and file_contains_text(brief_path, "盘后核验")
    )
    if row_count > 0 and contract_rows == row_count and fully_structured_rows == row_count and brief_has_scenarios:
        status = "ready"
    elif row_count > 0 and (contract_rows > 0 or fully_structured_rows > 0):
        status = "warning"
    else:
        status = "missing"
    return check(
        "scenario_contract_package",
        "正式 AI 包日内情景合同",
        status,
        "目标日 {}；情景行 {}，合同版本行 {}，完整结构行 {}，情景数 {}，盘前可见={}。".format(
            target_date or plan.get("trading_date") or "--",
            row_count,
            contract_rows,
            fully_structured_rows,
            scenario_count,
            brief_has_scenarios,
        ),
        [
            "plan_path={}".format(str(plan_path)),
            "brief_path={}".format(str(brief_path)),
            "required_contract={}".format(SCENARIO_CONTRACT_VERSION),
            "required_outcome_branch_version={}".format(SCENARIO_OUTCOME_BRANCH_VERSION),
            "first_missing={}".format(first_missing or "none"),
            "postmarket_review_required=True",
            "official_learning_requires_ai=True",
            "manual_only=True",
        ],
        "正式冻结计划、盘前报告和盘后复盘目标必须共享结构化情景合同；旧版 AI ok 文件缺字段时要重新冻结/复核。",
    )


def scenario_contract_field_present(scenario, field):
    # type: (Dict[str, Any], str) -> bool
    value = scenario.get(field)
    if field in ("prerequisites", "invalid_if", "postmarket_evidence_checks"):
        return isinstance(value, list) and len(value) > 0
    if field in ("point_basis_ref", "review_outcome_template", "outcome_branches"):
        return isinstance(value, dict) and bool(value)
    if field == "outcome_branch_version":
        return value == SCENARIO_OUTCOME_BRANCH_VERSION
    if field == "learning_rule":
        return bool(str(value or "").strip())
    return bool(value)


def check_decision_lineage_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    plan_lineage = dict_or_empty(plan.get("decision_lineage"))
    plan_ok, plan_reason = decision_lineage_ready(plan_lineage)

    target = target_date or plan.get("trading_date") or china_today()
    brief_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target)
    brief_visible = file_contains_text(brief_path, "formation_lineage_version") or file_contains_text(brief_path, "盘前形成脉络")

    post_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target)
    post = load_json_file(post_path)
    post_lineage = dict_or_empty(post.get("decision_lineage"))
    post_ok, post_reason = decision_lineage_ready(post_lineage)

    if plan_ok and brief_visible and post_ok:
        status = "ready"
    elif plan_ok and (brief_visible or post):
        status = "warning"
    else:
        status = "missing"

    boundary = dict_or_empty(plan_lineage.get("selection_boundary"))
    gap = dict_or_empty(plan_lineage.get("evidence_gap_summary"))
    return check(
        "decision_lineage_package",
        "盘前形成脉络与盘后对照包",
        status,
        "目标日 {}；冻结计划脉络={}，盘前可见={}，盘后包脉络={}；推荐 {}/{}，总复核 {}/{}。".format(
            target,
            plan_ok,
            brief_visible,
            post_ok,
            boundary.get("recommended_holding_count") or 0,
            boundary.get("recommended_holding_limit") or 0,
            boundary.get("review_row_count") or 0,
            boundary.get("review_row_limit") or 0,
        ),
        [
            "required_version={}".format(DECISION_LINEAGE_VERSION),
            "plan_path={}".format(str(plan_path)),
            "brief_path={}".format(str(brief_path)),
            "postmarket_path={}".format(str(post_path)),
            "plan_reason={}".format(plan_reason or "ok"),
            "postmarket_reason={}".format(post_reason or "ok"),
            "row_lineage_count={}".format(len(list_or_empty(plan_lineage.get("row_lineage")))),
            "conflict_count={}".format(gap.get("conflict_count") or 0),
            "missing_count={}".format(gap.get("missing_count") or 0),
            "manual_only=True",
        ],
        "重新生成冻结持仓计划、盘前简报和盘后复盘草稿，使 AI/人工复盘能按盘前形成理由、证据缺口、情景触发和委托成交证据逐项对照。",
    )


def decision_lineage_ready(lineage):
    # type: (Dict[str, Any]) -> Any
    if not lineage:
        return False, "missing decision_lineage"
    if lineage.get("version") != DECISION_LINEAGE_VERSION:
        return False, "version {}".format(lineage.get("version") or "--")
    if not lineage.get("available"):
        return False, "lineage not available"
    if not list_or_empty(lineage.get("row_lineage")):
        return False, "row_lineage empty"
    if not dict_or_empty(lineage.get("selection_boundary")):
        return False, "selection_boundary missing"
    if not dict_or_empty(lineage.get("formation_inputs")):
        return False, "formation_inputs missing"
    requirements = dict_or_empty(lineage.get("postmarket_review_requirements"))
    if requirements.get("compare_intraday_outcome_to_premarket_reasons") is not True:
        return False, "postmarket comparison rule missing"
    safety = dict_or_empty(lineage.get("safety_boundary"))
    if safety.get("no_broker_action") is not True or safety.get("no_order_or_cancel") is not True:
        return False, "safety boundary missing"
    return True, ""


def check_activity_failure_diagnostic(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    classification = dict_or_empty(report.get("classification"))
    local_files = dict_or_empty(report.get("local_files"))
    effect = dict_or_empty(report.get("decision_chain_effect"))
    safety = dict_or_empty(report.get("safety_boundary"))
    interface = dict_or_empty(report.get("xttrader_interface_capability"))
    runtime = dict_or_empty(report.get("qmt_runtime_status"))
    readiness = dict_or_empty(report.get("activity_readiness_gate"))
    connection_probe = dict_or_empty(report.get("activity_connection_probe"))
    connection_safety = dict_or_empty(connection_probe.get("safety_boundary"))
    support_request = dict_or_empty(report.get("broker_support_request"))
    support_capability = str(support_request.get("requested_capability") or "")
    available = bool(report)
    status_key = str(classification.get("status") or "")
    if not available:
        status = "warning"
    elif safety.get("read_only_report") and classification.get("missing_is_not_no_activity"):
        status = "ready"
    elif safety.get("read_only_report") and classification.get("evidence_level") in ("current_day", "date_matched_archive", "historical_only"):
        status = "ready"
    else:
        status = "warning"
    return check(
        "activity_failure_diagnostic",
        "Activity Failure Diagnostic",
        status,
        "diagnostic_report={} status={} evidence_level={} current_snapshot={} archives={} date_matched_archives={} runtime_hint={} readiness={} connect_preflight={} minibroker={}".format(
            available,
            status_key or "--",
            classification.get("evidence_level") or "--",
            local_files.get("snapshot_available"),
            int_number(local_files.get("archive_snapshot_count")),
            int_number(local_files.get("date_matched_archive_count")),
            runtime.get("account_activity_service_hint") or "--",
            readiness.get("status") or "--",
            connection_probe.get("status") or "--",
            bool(runtime.get("minibroker_running")),
        ),
        [
            "path={}".format(str(path)),
            "message={}".format(short(classification.get("message"), 180)),
            "last_refresh_status={}".format((report.get("activity_refresh_status") or {}).get("status") if isinstance(report.get("activity_refresh_status"), dict) else "--"),
            "missing_is_not_no_activity={}".format(bool(classification.get("missing_is_not_no_activity"))),
            "can_support_same_day_plan={}".format(effect.get("can_support_same_day_plan")),
            "xttrader_orders_scope={}".format(interface.get("orders_scope") or "--"),
            "xttrader_trades_scope={}".format(interface.get("trades_scope") or "--"),
            "broker_historical_backfill_available={}".format(bool(interface.get("broker_historical_backfill_available"))),
            "qmt_runtime_hint={}".format(runtime.get("account_activity_service_hint") or "--"),
            "qmt_component_hint={}".format(runtime.get("account_activity_component_hint") or "--"),
            "activity_readiness_status={}".format(readiness.get("status") or "--"),
            "activity_readiness_ready_to_probe={}".format(readiness.get("ready_to_probe")),
            "activity_readiness_component_hint={}".format(readiness.get("account_activity_component_hint") or "--"),
            "connection_probe_available={}".format(bool(connection_probe.get("available"))),
            "connection_probe_status={}".format(connection_probe.get("status") or "--"),
            "connection_probe_ok={}".format(connection_probe.get("connection_ok")),
            "connection_probe_attempt_count={}".format(connection_probe.get("attempt_count") or 0),
            "connection_probe_not_activity_evidence={}".format(bool(connection_safety.get("connection_probe_is_not_activity_evidence"))),
            "broker_support_request_present={}".format(bool(support_request)),
            "broker_support_requested_capability={}".format(short(support_capability, 160) or "--"),
            "miniquote_running={}".format(bool(runtime.get("miniquote_running"))),
            "minibroker_running={}".format(bool(runtime.get("minibroker_running"))),
            "minibroker_file_exists={}".format(bool(runtime.get("minibroker_file_exists"))),
            "quote_port_58610_open={}".format(bool(runtime.get("quote_port_58610_open"))),
        ],
        "Run .\\run_activity_failure_report.ps1; this explains the gap cause but cannot replace a real read-only order/trade snapshot.",
    )


def check_qmt_support_request_artifact(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    markdown_path = Path(str(path)).with_suffix(".md")
    observation = dict_or_empty(report.get("current_observation"))
    safety = dict_or_empty(report.get("safety_boundary"))
    questions = list_or_empty(report.get("questions"))
    not_requested = list_or_empty(report.get("not_requested"))
    requested_capability = str(report.get("requested_capability") or "")
    requested_lower = requested_capability.lower()
    not_requested_text = " ".join(str(item) for item in not_requested).lower()
    copy_message = str(report.get("copy_message_zh") or "")
    connection_results = list_or_empty(observation.get("connection_probe_connect_results"))
    available = bool(report)
    markdown_present = markdown_path.exists() and markdown_path.is_file()
    copy_message_encoding_ok = bool(report.get("copy_message_encoding_ok", not contains_mojibake_marker(copy_message)))
    markdown_encoding_ok = markdown_present and not file_has_mojibake_marker(markdown_path)
    read_only_requested = "read-only" in requested_lower or "read only" in requested_lower
    activity_scope_requested = any(term in requested_lower for term in ["entrust", "order status", "trade", "fill", "account activity"])
    excluded_trade_controls = all(term in not_requested_text for term in [
        "order placement",
        "order cancellation",
        "basket order",
        "pre-order",
        "csv order",
        "file order",
        "password storage",
        "automated broker login",
    ])
    safety_ok = all(bool(safety.get(key)) for key in [
        "read_only",
        "does_not_query_accounts",
        "does_not_read_activity",
        "does_not_start_qmt_components",
        "does_not_call_ai",
        "does_not_create_orders",
        "does_not_cancel_orders",
        "does_not_read_credentials",
        "support_request_is_not_activity_evidence",
    ])
    markdown_ok = (
        markdown_present
        and file_contains_text(markdown_path, "Copy Message")
        and (
            file_contains_text(markdown_path, "Read-only current-day")
            or file_contains_text(markdown_path, requested_capability)
            or file_contains_text(markdown_path, "只读")
        )
    )
    core_ok = available and read_only_requested and activity_scope_requested and excluded_trade_controls and safety_ok
    if not available:
        status = "missing"
    elif core_ok and markdown_ok and copy_message and copy_message_encoding_ok and markdown_encoding_ok and len(questions) >= 3:
        status = "ready"
    elif core_ok:
        status = "warning"
    else:
        status = "missing"
    return check(
        "qmt_support_request_artifact",
        "QMT Support Request Artifact",
        status,
        "support_report={} markdown={} ready_to_probe={} requested={}".format(
            available,
            markdown_present,
            observation.get("ready_to_probe"),
            short(requested_capability, 120) or "--",
        ),
        [
            "path={}".format(str(path)),
            "markdown_path={}".format(str(markdown_path)),
            "markdown_present={}".format(markdown_present),
            "markdown_copy_message={}".format(markdown_ok),
            "requested_capability={}".format(short(requested_capability, 180) or "--"),
            "read_only_requested={}".format(read_only_requested),
            "activity_scope_requested={}".format(activity_scope_requested),
            "not_requested={}".format(", ".join(str(item) for item in not_requested) or "--"),
            "excluded_trade_controls={}".format(excluded_trade_controls),
            "question_count={}".format(len(questions)),
            "copy_message_present={}".format(bool(copy_message)),
            "copy_message_encoding_ok={}".format(copy_message_encoding_ok),
            "markdown_encoding_ok={}".format(markdown_encoding_ok),
            "ready_to_probe={}".format(observation.get("ready_to_probe")),
            "readiness_status={}".format(observation.get("readiness_status") or "--"),
            "connection_probe_status={}".format(observation.get("connection_probe_status") or "--"),
            "connection_probe_ok={}".format(bool(observation.get("connection_probe_ok"))),
            "connection_probe_attempt_count={}".format(int_number(observation.get("connection_probe_attempt_count"))),
            "connection_probe_attempt_results={}".format(", ".join(str(item) for item in connection_results[:6]) or "--"),
            "connection_probe_not_activity_evidence={}".format(bool(observation.get("connection_probe_not_activity_evidence"))),
            "miniquote_running={}".format(bool(observation.get("miniquote_running"))),
            "minibroker_running={}".format(bool(observation.get("minibroker_running"))),
            "quote_port_58610_open={}".format(bool(observation.get("quote_port_58610_open"))),
            "full_client_port_58600_open={}".format(bool(observation.get("full_client_port_58600_open"))),
            "safety_read_only={}".format(bool(safety.get("read_only"))),
            "safety_not_activity_evidence={}".format(bool(safety.get("support_request_is_not_activity_evidence"))),
        ],
        "Send the Copy Message to broker/QMT support, then rerun readiness after support changes anything; this artifact is not activity evidence.",
    )


def check_daily_activity_archive_plan(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    markdown_path = Path(str(path)).with_suffix(".md")
    safety = dict_or_empty(report.get("safety_boundary"))
    policy = dict_or_empty(report.get("run_policy"))
    readiness = dict_or_empty(report.get("activity_readiness"))
    archive = dict_or_empty(report.get("archive_status"))
    commands = dict_or_empty(report.get("official_commands"))
    timing = dict_or_empty(report.get("timing"))
    safety_ok = all(bool(safety.get(key)) for key in [
        "read_only_plan",
        "does_not_query_accounts",
        "does_not_read_orders",
        "does_not_read_trades",
        "does_not_read_positions",
        "does_not_call_ai",
        "does_not_create_orders",
        "does_not_cancel_orders",
        "does_not_read_credentials",
        "plan_is_not_activity_evidence",
        "missing_activity_is_not_no_activity",
    ])
    policy_ok = (
        policy.get("execution_requires_confirm_read_account") is True
        and policy.get("readiness_gate_required_before_long_probe") is True
        and policy.get("skip_long_probe_when_readiness_not_ready") is True
        and policy.get("successful_probe_exports_current_snapshot") is True
        and policy.get("successful_probe_archives_snapshot") is True
        and policy.get("successful_probe_refreshes_archive_index") is True
        and int_number(policy.get("historical_coverage_requires_distinct_archive_days")) >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
        and policy.get("missing_activity_is_not_no_activity") is True
        and policy.get("empty_archive_index_is_not_no_activity") is True
        and policy.get("diagnostic_reports_are_not_activity_evidence") is True
        and policy.get("does_not_call_openai") is True
        and policy.get("does_not_place_or_cancel_orders") is True
    )
    command_ok = (
        "run_daily_activity_archive.ps1" in str(commands.get("official_confirmed_archive") or "")
        and "-ConfirmReadAccount" in str(commands.get("official_confirmed_archive") or "")
        and "-AutoUserdata" in str(commands.get("official_confirmed_archive") or "")
        and "run_activity_readiness.ps1" in str(commands.get("readiness") or "")
        and "run_activity_probe.ps1" in str(commands.get("probe") or "")
        and "-ConfirmReadAccount" in str(commands.get("probe") or "")
        and "-Archive" in str(commands.get("probe") or "")
    )
    archive_window_visible = (
        "distinct_archive_days" in archive
        and "required_distinct_archive_days" in archive
        and int_number(archive.get("required_distinct_archive_days")) >= MIN_HISTORICAL_ACTIVITY_ARCHIVE_DAYS
        and archive.get("empty_archive_index_is_not_no_activity") is True
    )
    readiness_visible = bool("ready_to_probe" in readiness and "status" in readiness)
    timing_visible = bool("archive_window_open" in timing and "status" in timing)
    markdown_ok = (
        markdown_path.exists()
        and markdown_path.is_file()
        and file_contains_text(markdown_path, "Daily Activity Archive Plan")
        and file_contains_text(markdown_path, "Run Policy")
    )
    if not report:
        status = "warning"
    elif safety_ok and policy_ok and command_ok and archive_window_visible and readiness_visible and timing_visible and markdown_ok:
        status = "ready"
    elif safety_ok:
        status = "warning"
    else:
        status = "missing"
    return check(
        "daily_activity_archive_plan",
        "Daily Activity Archive Plan",
        status,
        "target_date={} status={} should_execute={} ready_to_probe={} archive_days={}/{}.".format(
            report.get("target_date") or "--",
            report.get("status") or "--",
            report.get("should_execute_now"),
            readiness.get("ready_to_probe"),
            archive.get("distinct_archive_days") or 0,
            archive.get("required_distinct_archive_days") or 0,
        ),
        [
            "path={}".format(str(path)),
            "markdown_path={}".format(str(markdown_path)),
            "available={}".format(bool(report)),
            "markdown_ok={}".format(markdown_ok),
            "timing_status={}".format(timing.get("status") or "--"),
            "archive_window_open={}".format(timing.get("archive_window_open") if "archive_window_open" in timing else "--"),
            "ready_to_probe={}".format(readiness.get("ready_to_probe") if "ready_to_probe" in readiness else "--"),
            "readiness_status={}".format(readiness.get("status") or "--"),
            "archive_date_already_archived={}".format(archive.get("date_already_archived") if "date_already_archived" in archive else "--"),
            "archive_days={}".format(archive.get("distinct_archive_days") or 0),
            "archive_days_required={}".format(archive.get("required_distinct_archive_days") or 0),
            "official_confirmed_archive={}".format(short(commands.get("official_confirmed_archive"), 220) or "--"),
            "safety_read_only_plan={}".format(bool(safety.get("read_only_plan"))),
            "safety_not_activity_evidence={}".format(bool(safety.get("plan_is_not_activity_evidence"))),
            "policy_ok={}".format(policy_ok),
            "command_ok={}".format(command_ok),
        ],
        "Use .\\run_daily_activity_archive.ps1 after the postmarket window; it will run the long read-only probe only with explicit confirmation and readiness.",
    )


def check_activity_recovery_plan(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    markdown_path = Path(str(path)).with_suffix(".md")
    safety = dict_or_empty(report.get("safety_boundary"))
    account = dict_or_empty(report.get("account_activity_layer"))
    interface = dict_or_empty(report.get("interface_layer"))
    historical = dict_or_empty(report.get("historical_layer"))
    historical_contract = dict_or_empty(report.get("historical_contract_layer"))
    blockers = list_or_empty(report.get("blockers"))
    next_steps = list_or_empty(report.get("next_steps"))
    safety_ok = all(bool(safety.get(key)) for key in [
        "read_only_report",
        "does_not_query_accounts",
        "does_not_read_orders",
        "does_not_read_trades",
        "does_not_read_positions",
        "does_not_start_qmt_components",
        "does_not_call_ai",
        "does_not_create_orders",
        "does_not_cancel_orders",
        "does_not_read_credentials",
        "recovery_plan_is_not_activity_evidence",
    ])
    markdown_ok = (
        markdown_path.exists()
        and markdown_path.is_file()
        and file_contains_text(markdown_path, "Activity Evidence Recovery Plan")
        and file_contains_text(markdown_path, "Next Steps")
    )
    current_day_gap_visible = bool(account.get("current_day_activity_is_missing") or account.get("current_day_snapshot_available"))
    historical_gap_visible = bool(historical.get("required_distinct_archive_days") is not None and historical.get("distinct_archive_days") is not None)
    historical_contract_visible = bool(
        historical_contract.get("contract_ok") is not None
        and historical_contract.get("forbidden_substitute_count") is not None
    )
    interface_gap_visible = bool(interface.get("historical_backfill_available") is not None)
    if not report:
        status = "warning"
    elif safety_ok and markdown_ok and current_day_gap_visible and historical_gap_visible and historical_contract_visible and interface_gap_visible and len(next_steps) >= 3:
        status = "ready"
    elif safety_ok:
        status = "warning"
    else:
        status = "missing"
    return check(
        "activity_recovery_plan",
        "Activity Evidence Recovery Plan",
        status,
        "status={} ready_to_probe={} current_snapshot={} history_days={}/{} blockers={}.".format(
            report.get("status") or "--",
            account.get("ready_to_probe"),
            account.get("current_day_snapshot_available"),
            historical.get("distinct_archive_days") or 0,
            historical.get("required_distinct_archive_days") or 0,
            len(blockers),
        ),
        [
            "path={}".format(str(path)),
            "markdown_path={}".format(str(markdown_path)),
            "available={}".format(bool(report)),
            "markdown_ok={}".format(markdown_ok),
            "plan_status={}".format(report.get("status") or "--"),
            "ready_to_probe={}".format(account.get("ready_to_probe")),
            "current_day_snapshot_available={}".format(account.get("current_day_snapshot_available")),
            "current_day_activity_is_missing={}".format(account.get("current_day_activity_is_missing")),
            "historical_backfill_available={}".format(interface.get("historical_backfill_available")),
            "archive_days={}".format(historical.get("distinct_archive_days") or 0),
            "archive_days_required={}".format(historical.get("required_distinct_archive_days") or 0),
            "archive_policy_ready={}".format(historical.get("archive_policy_ready")),
            "historical_contract_ok={}".format(historical_contract.get("contract_ok")),
            "historical_contract_evidence_ready={}".format(historical_contract.get("evidence_ready")),
            "historical_contract_forbidden_substitutes={}".format(historical_contract.get("forbidden_substitute_count")),
            "blocker_count={}".format(len(blockers)),
            "next_step_count={}".format(len(next_steps)),
            "safety_read_only={}".format(bool(safety.get("read_only_report"))),
            "safety_not_activity_evidence={}".format(bool(safety.get("recovery_plan_is_not_activity_evidence"))),
        ],
        "Run .\\run_activity_recovery_plan.ps1 after refreshing readiness/runtime reports; this makes the recovery route explicit but is not activity evidence.",
    )


def check_activity_connection_probe(path):
    # type: (Any) -> Dict[str, Any]
    report = load_yaml_file(path)
    safety = dict_or_empty(report.get("safety_boundary"))
    attempts = list_or_empty(report.get("attempts"))
    safety_ok = all(bool(safety.get(key)) for key in [
        "read_only",
        "connect_only",
        "does_not_query_accounts",
        "does_not_read_positions",
        "does_not_read_orders",
        "does_not_read_trades",
        "does_not_call_ai",
        "does_not_create_orders",
        "does_not_cancel_orders",
        "does_not_read_credentials",
        "connection_probe_is_not_activity_evidence",
    ])
    connection_ok = bool(report.get("connection_ok"))
    if not report:
        status = "warning"
    elif not safety_ok:
        status = "missing"
    elif connection_ok:
        status = "ready"
    else:
        status = "warning"
    attempt_statuses = []
    for item in attempts:
        if isinstance(item, dict):
            userdata = str(item.get("userdata") or "")
            label = str(item.get("userdata_label") or "")
            if not label and userdata:
                label = Path(userdata).name
            connect_result = item.get("connect_result")
            if connect_result is None or str(connect_result) == "":
                attempt_statuses.append("{}:{}".format(label or "--", item.get("status") or "--"))
            else:
                attempt_statuses.append("{}:{} result={}".format(label or "--", item.get("status") or "--", connect_result))
    probe_status = str(report.get("status") or "")
    if not report:
        next_action = "Run .\\run_activity_connection_probe.ps1 -AutoUserdata for a short connect-only preflight; it does not read account/activity data."
    elif safety_ok and not connection_ok and attempts:
        next_action = "Latest connect-only preflight already failed; keep QMT logged in and use the support request/login-mode check for the account-activity service before repeating long activity probes."
    elif connection_ok:
        next_action = "Connect-only preflight is ready; use a confirmed read-only activity probe only when current-day order/trade calibration is needed."
    else:
        next_action = "Fix the connection-probe safety/report shape first; connect-only diagnostics must not query accounts or activity data."
    return check(
        "activity_connection_probe",
        "QMT Activity Connect-Only Preflight",
        status,
        "connection_ok={} status={} attempts={} selected_userdata={}.".format(
            connection_ok,
            probe_status or "--",
            len(attempts),
            report.get("selected_userdata") or "--",
        ),
        [
            "path={}".format(str(path)),
            "available={}".format(bool(report)),
            "import_ok={}".format(bool(report.get("import_ok"))),
            "connection_ok={}".format(connection_ok),
            "probe_status={}".format(report.get("status") or "--"),
            "attempt_statuses={}".format(", ".join(attempt_statuses[:6]) or "--"),
            "auto_userdata={}".format(bool(report.get("auto_userdata"))),
            "connect_timeout_seconds={}".format(report.get("connect_timeout_seconds") or "--"),
            "safety_connect_only={}".format(bool(safety.get("connect_only"))),
            "safety_not_activity_evidence={}".format(bool(safety.get("connection_probe_is_not_activity_evidence"))),
        ],
        next_action,
    )


def check_ai_context_expansion_queue_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    brief = dict_or_empty(premarket.get("brief"))
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    postmarket_exists = bool(postmarket)
    postmarket_due = postmarket_due_for_target(target_date)

    brief_expansion = dict_or_empty(brief.get("ai_context_expansion"))
    frozen_expansion = dict_or_empty(plan.get("ai_context_expansion"))
    postmarket_premarket_expansion = dict_or_empty(postmarket.get("premarket_ai_context_expansion"))
    postmarket_expansion = dict_or_empty(postmarket.get("ai_context_expansion"))

    brief_ready = ai_context_expansion_ok(brief_expansion)
    frozen_ready = ai_context_expansion_ok(frozen_expansion)
    postmarket_premarket_ready = (
        ai_context_expansion_ok(postmarket_premarket_expansion)
        if postmarket_exists
        else not postmarket_due
    )
    postmarket_review_ready = (
        ai_context_expansion_ok(postmarket_expansion)
        if postmarket_exists and bool(postmarket.get("official_review"))
        else True
    )
    if brief_ready and frozen_ready and postmarket_premarket_ready and postmarket_review_ready:
        status = "ready"
    elif brief_expansion or frozen_expansion or postmarket_premarket_expansion or postmarket_expansion:
        status = "warning"
    else:
        status = "missing"
    brief_summary = dict_or_empty(brief_expansion.get("summary"))
    frozen_summary = dict_or_empty(frozen_expansion.get("summary"))
    postmarket_premarket_summary = dict_or_empty(postmarket_premarket_expansion.get("summary"))
    postmarket_summary = dict_or_empty(postmarket_expansion.get("summary"))
    brief_scope = active_context_scope_summary(brief_expansion)
    frozen_scope = active_context_scope_summary(frozen_expansion)
    postmarket_premarket_scope = active_context_scope_summary(postmarket_premarket_expansion)
    postmarket_scope = active_context_scope_summary(postmarket_expansion)
    return check(
        "ai_context_expansion_queue_package",
        "AI 主动补充检查队列",
        status,
        "目标日 {}；简报队列 {} 条，冻结队列 {} 条，盘后携带盘前队列 {} 条，盘后自有队列 {} 条。".format(
            target_date or "--",
            int_number(brief_summary.get("item_count")),
            int_number(frozen_summary.get("item_count")),
            int_number(postmarket_premarket_summary.get("item_count")),
            int_number(postmarket_summary.get("item_count")),
        ),
        [
            "required_version={}".format(AI_CONTEXT_EXPANSION_VERSION),
            "brief_version={}".format(brief_expansion.get("version") or "--"),
            "brief_ready={}".format(brief_ready),
            "brief_ai_status={}".format(brief_expansion.get("ai_status") or "--"),
            "brief_item_count={}".format(int_number(brief_summary.get("item_count"))),
            "brief_complete_item_count={}".format(int_number(brief_summary.get("complete_item_count"))),
            "brief_categories={}".format(format_categories(brief_summary.get("categories"))),
            "brief_active_scope_ready={}".format(bool(brief_scope.get("ready"))),
            "brief_active_scope_groups={}".format(format_categories([group.get("key") for group in list_or_empty(brief_scope.get("groups"))])),
            "brief_active_scope_missing={}".format(format_categories(brief_scope.get("missing_required_groups"))),
            "frozen_path={}".format(str(plan_path)),
            "frozen_version={}".format(frozen_expansion.get("version") or "--"),
            "frozen_ready={}".format(frozen_ready),
            "frozen_ai_status={}".format(frozen_expansion.get("ai_status") or "--"),
            "frozen_item_count={}".format(int_number(frozen_summary.get("item_count"))),
            "frozen_complete_item_count={}".format(int_number(frozen_summary.get("complete_item_count"))),
            "frozen_categories={}".format(format_categories(frozen_summary.get("categories"))),
            "frozen_active_scope_ready={}".format(bool(frozen_scope.get("ready"))),
            "frozen_active_scope_groups={}".format(format_categories([group.get("key") for group in list_or_empty(frozen_scope.get("groups"))])),
            "frozen_active_scope_missing={}".format(format_categories(frozen_scope.get("missing_required_groups"))),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_premarket_ready={}".format(postmarket_premarket_ready),
            "postmarket_premarket_item_count={}".format(int_number(postmarket_premarket_summary.get("item_count"))),
            "postmarket_premarket_active_scope_ready={}".format(bool(postmarket_premarket_scope.get("ready"))),
            "postmarket_premarket_active_scope_groups={}".format(format_categories([group.get("key") for group in list_or_empty(postmarket_premarket_scope.get("groups"))])),
            "postmarket_premarket_active_scope_missing={}".format(format_categories(postmarket_premarket_scope.get("missing_required_groups"))),
            "postmarket_review_ready={}".format(postmarket_review_ready),
            "postmarket_review_item_count={}".format(int_number(postmarket_summary.get("item_count"))),
            "postmarket_review_active_scope_ready={}".format(
                bool(postmarket_scope.get("ready"))
                if postmarket_exists and bool(postmarket.get("official_review"))
                else "not_required_until_official"
            ),
            "queue_policy_not_final_truth={}".format(queue_policy_flag(frozen_expansion, "ai_added_context_is_not_final_truth")),
            "queue_policy_follow_up_only={}".format(queue_policy_flag(frozen_expansion, "turn_into_follow_up_questions_only")),
            "queue_policy_no_trade_action={}".format(queue_policy_flag(frozen_expansion, "does_not_create_trade_action")),
            "safety_no_broker_action={}".format(safety_flag(frozen_expansion, "broker_action_allowed") is False),
        ],
        "正式 AI 工件必须把模型主动补充的检查项保存为待验证队列；这些检查项不能直接变成事实、委托/成交证据、学习记忆或交易动作。",
    )


def check_cross_evidence_review_queue_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    brief = dict_or_empty(premarket.get("brief"))
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or brief.get("brief_date") or "")
    plan_path_text = str(frozen.get("path") or "")
    plan_path = Path(plan_path_text) if plan_path_text else DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today())
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    plan_md_path = plan_path.with_suffix(".md")
    brief_md_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date) if target_date else Path("")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket_md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    postmarket_exists = bool(postmarket)
    postmarket_due = postmarket_due_for_target(target_date)

    frozen_queue = dict_or_empty(plan.get("cross_evidence_review_queue"))
    brief_queue = dict_or_empty(brief.get("cross_evidence_review_queue"))
    postmarket_queue = dict_or_empty(postmarket.get("cross_evidence_review_queue"))

    frozen_ready = cross_evidence_review_queue_package_ok(frozen_queue)
    brief_ready = cross_evidence_review_queue_package_ok(brief_queue)
    postmarket_ready = (
        cross_evidence_review_queue_package_ok(postmarket_queue)
        if postmarket_exists
        else not postmarket_due
    )
    frozen_md_ok = file_contains_text(plan_md_path, "Cross-evidence review queue")
    brief_md_ok = bool(target_date and file_contains_text(brief_md_path, "Cross-evidence review queue"))
    postmarket_md_ok = (
        file_contains_text(postmarket_md_path, "Cross-evidence review queue")
        if postmarket_exists
        else not postmarket_due
    )
    if frozen_ready and brief_ready and postmarket_ready and frozen_md_ok and brief_md_ok and postmarket_md_ok:
        status = "ready"
    elif frozen_queue or brief_queue or postmarket_queue:
        status = "warning"
    else:
        status = "missing"
    frozen_summary = dict_or_empty(frozen_queue.get("summary"))
    brief_summary = dict_or_empty(brief_queue.get("summary"))
    postmarket_summary = dict_or_empty(postmarket_queue.get("summary"))
    return check(
        "cross_evidence_review_queue_package",
        "Cross-Evidence Review Queue Package",
        status,
        "target_date={} frozen_items={} brief_items={} postmarket_items={}.".format(
            target_date or "--",
            int_number(frozen_summary.get("queue_item_count")),
            int_number(brief_summary.get("queue_item_count")),
            int_number(postmarket_summary.get("queue_item_count")),
        ),
        [
            "required_version={}".format(CROSS_EVIDENCE_REVIEW_QUEUE_VERSION),
            "frozen_path={}".format(str(plan_path)),
            "frozen_version={}".format(frozen_queue.get("version") or "--"),
            "frozen_ready={}".format(frozen_ready),
            "frozen_md_ok={}".format(frozen_md_ok),
            "frozen_unresolved_rows={}".format(int_number(frozen_summary.get("rows_with_unresolved"))),
            "brief_version={}".format(brief_queue.get("version") or "--"),
            "brief_ready={}".format(brief_ready),
            "brief_md_path={}".format(str(brief_md_path) if target_date else "--"),
            "brief_md_ok={}".format(brief_md_ok),
            "brief_unresolved_rows={}".format(int_number(brief_summary.get("rows_with_unresolved"))),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(postmarket_exists),
            "postmarket_due={}".format(postmarket_due),
            "postmarket_version={}".format(postmarket_queue.get("version") or "--"),
            "postmarket_ready={}".format(postmarket_ready),
            "postmarket_md_ok={}".format(postmarket_md_ok),
            "postmarket_unresolved_rows={}".format(int_number(postmarket_summary.get("rows_with_unresolved"))),
            "queue_is_not_evidence={}".format(queue_safety_flag(frozen_queue, "queue_is_not_evidence")),
            "no_ai_no_qmt={}".format(
                queue_safety_flag(frozen_queue, "does_not_call_ai")
                and queue_safety_flag(frozen_queue, "does_not_query_qmt")
            ),
        ],
        "Regenerate the frozen plan, premarket brief, and postmarket draft after refreshing the review queue so AI sees the same prioritized unresolved-task list.",
    )


def cross_evidence_review_queue_package_ok(queue):
    # type: (Any) -> bool
    if not isinstance(queue, dict) or not queue:
        return False
    summary = dict_or_empty(queue.get("summary"))
    policy = dict_or_empty(queue.get("ai_review_policy"))
    return (
        queue.get("version") == CROSS_EVIDENCE_REVIEW_QUEUE_VERSION
        and bool(queue.get("available"))
        and (int_number(summary.get("queue_item_count")) > 0 or int_number(summary.get("rows_with_unresolved")) == 0)
        and bool(policy.get("must_review_by_priority"))
        and bool(policy.get("must_preserve_unresolved_gaps"))
        and bool(policy.get("missing_activity_is_not_no_activity"))
        and queue_safety_flag(queue, "queue_is_not_evidence")
        and queue_safety_flag(queue, "does_not_call_ai")
        and queue_safety_flag(queue, "does_not_query_qmt")
        and queue_safety_flag(queue, "does_not_create_orders")
        and queue_safety_flag(queue, "does_not_cancel_orders")
    )


def queue_safety_flag(queue, key):
    # type: (Any, str) -> bool
    data = dict_or_empty(queue)
    safety = dict_or_empty(data.get("safety_boundary"))
    return bool(safety.get(key))


def check_ai_gate(summary, premarket):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    ai_required = bool(summary.get("ai_required_for_final_plan"))
    live_official = bool(summary.get("official_plan"))
    command = str(summary.get("ai_gate_command") or "")
    checks = list_or_empty(premarket.get("checks"))
    brief = find_check(checks, "brief")
    frozen = find_check(checks, "frozen_holding_plan")
    brief_payload = dict_or_empty(premarket.get("brief"))
    frozen_payload = dict_or_empty(premarket.get("frozen_holding_plan"))
    brief_ai_status = str(brief_payload.get("ai_status") or "missing")
    frozen_ai_status = str(frozen_payload.get("ai_status") or "missing")
    target_date = str(premarket.get("target_premarket_date") or frozen_payload.get("target_date") or "")
    brief_ready = str(brief.get("status") or "") == "ready"
    frozen_ready = str(frozen.get("status") or "") == "ready"
    status = "ready" if ai_required and not live_official and command and brief_ready and frozen_ready else "missing"
    return check(
        "ai_gate",
        "AI 正式门槛",
        status,
        "实时计划 official_plan={}，目标日 {}，简报 AI={}，冻结 AI={}，ai_required_for_final_plan={}。".format(
            live_official,
            target_date or "--",
            brief_ai_status,
            frozen_ai_status,
            ai_required,
        ),
        [
            "brief_status={}".format(brief.get("status") or "--"),
            "brief_ai_status={}".format(brief_ai_status),
            "frozen_plan_status={}".format(frozen.get("status") or "--"),
            "frozen_plan_ai_status={}".format(frozen_ai_status),
            "brief_ready={}".format(brief_ready),
            "frozen_plan_ready={}".format(frozen_ready),
            "formal_ai_artifacts_ready={}".format(brief_ready and frozen_ready),
            "ai_gate_command={}".format(command or "--"),
            "policy={}".format(short(summary.get("official_plan_policy"), 220)),
        ],
        "正式盘前报告和冻结持仓计划都必须 AI 复核成功，否则只能是草稿。",
    )


def check_qmt_runtime_diagnostic(path):
    # type: (Path) -> Dict[str, Any]
    report = load_yaml_file(path)
    quote = dict_or_empty(report.get("quote_runtime"))
    activity = dict_or_empty(report.get("activity_runtime"))
    safety = dict_or_empty(report.get("safety_boundary"))
    report_status = str(quote.get("status") or "")
    safety_ready = (
        safety.get("read_only") is True
        and safety.get("does_not_query_accounts") is True
        and safety.get("does_not_read_orders") is True
        and safety.get("does_not_read_trades") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
    )
    if not report:
        status = "missing"
    elif not safety_ready:
        status = "missing"
    elif report_status in ("ready", "warning"):
        status = report_status
    else:
        status = "missing"
    return check(
        "qmt_runtime_diagnostic",
        "QMT 行情 runtime 诊断",
        status,
        "报告={}，quote_status={}，行情服务在线={}，snapshot={}，subscribe={}，callbacks={}。".format(
            str(path),
            report_status or "--",
            bool(quote.get("quote_service_online")),
            bool(quote.get("snapshot_ok")),
            bool(quote.get("subscribe_ok")),
            int_number(quote.get("subscribe_callback_count")),
        ),
        [
            "generated_at={}".format(report.get("generated_at") or "--"),
            "probe_code={}".format(report.get("probe_code") or "--"),
            "miniquote_running={}".format(bool(quote.get("miniquote_running"))),
            "xtminiqmt_running={}".format(bool(quote.get("xtminiqmt_running"))),
            "port_58610_open={}".format(bool(quote.get("port_58610_open"))),
            "xtdata_import_ok={}".format(bool(quote.get("xtdata_import_ok"))),
            "snapshot_message={}".format(short(quote.get("snapshot_message"), 160) or "--"),
            "subscribe_message={}".format(short(quote.get("subscribe_message"), 160) or "--"),
            "activity_ready_hint={}".format(activity.get("ready_hint") or "--"),
            "diagnostic_not_activity_evidence={}".format(bool(safety.get("report_is_diagnostic_not_activity_evidence"))),
        ],
        "运行 .\\run_qmt_runtime_report.ps1 刷新；warning 表示行情通道在线但本次没有证明实时 tick/snapshot。",
    )


def check_preopen_fixed_reference_manifest(path):
    # type: (Path) -> Dict[str, Any]
    official = current_official_preopen_plan_status(DEFAULT_PREOPEN_CONTROL_REPORT)
    if official.get("ready"):
        return check(
            "preopen_fixed_reference_manifest",
            "Preopen fixed-reference manifest",
            "ready",
            "target_date={} 已有正式账户计划；local fixed-reference manifest is superseded by the official plan.".format(
                official.get("target_date") or "--"
            ),
            [
                "preopen_control_path={}".format(str(DEFAULT_PREOPEN_CONTROL_REPORT)),
                "mode={}".format(official.get("mode") or "--"),
                "official_account_plan_status={}".format(official.get("official_status") or "--"),
                "official_target_artifacts_ready={}".format(bool(official.get("target_artifacts_ready"))),
                "can_use_as_official_current_account_plan={}".format(bool(official.get("can_use_official"))),
                "official_plan_exists={}".format(bool(official.get("official_plan_exists"))),
                "official_plan_ai_status={}".format(official.get("official_plan_ai_status") or "--"),
                "premarket_brief_exists={}".format(bool(official.get("premarket_brief_exists"))),
                "manifest_not_required_when_official_ready=True",
            ],
            "No fixed local-reference manifest is needed while the target-date official account plan is ready; regenerate fixed-reference manifest only for local-reference fallback days.",
        )

    manifest = load_json_file(path)
    if not manifest:
        return check(
            "preopen_fixed_reference_manifest",
            "Preopen fixed-reference manifest",
            "missing",
            "Fixed local-reference manifest is missing.",
            ["path={}".format(path)],
            "Run .\\run_preopen_fixed_reference_manifest.ps1 -Date <trading-date> before using the local AI reference as a fixed pre-open package.",
        )

    files = dict_or_empty(manifest.get("files"))
    safety = dict_or_empty(manifest.get("safety"))
    violations = []
    hash_mismatches = []
    missing_required = []
    for key, item in files.items():
        if not isinstance(item, dict):
            continue
        file_path = Path(str(item.get("path") or ""))
        expected_hash = str(item.get("sha256") or "")
        exists = file_path.exists() and file_path.is_file()
        if bool(item.get("required")) and not exists:
            missing_required.append(key)
        if exists and expected_hash:
            actual_hash = sha256_file(file_path)
            if actual_hash != expected_hash:
                hash_mismatches.append(key)

    if manifest.get("manifest_version") != "2026-07-05-preopen-fixed-reference-manifest-v1":
        violations.append("unexpected_manifest_version")
    if manifest.get("status") != "ready":
        violations.append("manifest_status_not_ready")
    if manifest.get("fixed_reference_available") is not True:
        violations.append("fixed_reference_not_available")
    if manifest.get("official_account_plan") is not False:
        violations.append("marked_as_official_account_plan")
    if manifest.get("official_manual_reference") is not False:
        violations.append("marked_as_official_manual_reference")
    if manifest.get("ai_review_status") != "ok":
        violations.append("ai_review_not_ok")
    if int_number(manifest.get("row_count")) <= 0:
        violations.append("no_rows")
    if int_number(manifest.get("core_row_count")) <= 0:
        violations.append("no_core_rows")
    if int_number(manifest.get("scenario_count")) <= 0:
        violations.append("no_scenarios")
    if int_number(manifest.get("decision_basis_chain_rows")) < int_number(manifest.get("row_count")):
        violations.append("decision_basis_not_full_coverage")
    if int_number(manifest.get("pairwise_matrix_rows")) < int_number(manifest.get("row_count")):
        violations.append("pairwise_not_full_coverage")
    if safety.get("read_only") is not True:
        violations.append("not_read_only")
    if safety.get("manual_review_only") is not True:
        violations.append("manual_review_only_missing")
    if bool(safety.get("calls_ai")):
        violations.append("calls_ai")
    if bool(safety.get("queries_broker_account")):
        violations.append("queries_broker_account")
    if bool(safety.get("queries_orders_or_trades")):
        violations.append("queries_orders_or_trades")
    if bool(safety.get("broker_action")):
        violations.append("broker_action")
    if bool(safety.get("trade_or_cancel_allowed")):
        violations.append("trade_or_cancel_allowed")
    if bool(safety.get("official_refresh_performed")):
        violations.append("official_refresh_performed")
    if missing_required:
        violations.append("missing_required_files:{}".format(",".join(sorted(missing_required))))
    if hash_mismatches:
        violations.append("hash_mismatches:{}".format(",".join(sorted(hash_mismatches))))

    status = "ready" if not violations else "missing"
    return check(
        "preopen_fixed_reference_manifest",
        "Preopen fixed-reference manifest",
        status,
        "target_date={} rows={} scenarios={} ai={} files={} hash_mismatches={}.".format(
            manifest.get("trading_date") or "--",
            int_number(manifest.get("row_count")),
            int_number(manifest.get("scenario_count")),
            manifest.get("ai_review_status") or "--",
            len(files),
            len(hash_mismatches),
        ),
        [
            "path={}".format(path),
            "manifest_version={}".format(manifest.get("manifest_version") or "--"),
            "status={}".format(manifest.get("status") or "--"),
            "fixed_reference_mode={}".format(manifest.get("fixed_reference_mode") or "--"),
            "official_account_plan={}".format(manifest.get("official_account_plan")),
            "manual_review_only={}".format(safety.get("manual_review_only")),
            "read_only={}".format(safety.get("read_only")),
            "queries_orders_or_trades={}".format(safety.get("queries_orders_or_trades")),
            "calls_ai={}".format(safety.get("calls_ai")),
            "broker_action={}".format(safety.get("broker_action")),
            "official_refresh_performed={}".format(safety.get("official_refresh_performed")),
            "hashes_rechecked=True",
            "hash_mismatches={}".format(",".join(sorted(hash_mismatches)) or "none"),
            "missing_required_files={}".format(",".join(sorted(missing_required)) or "none"),
            "violations={}".format(",".join(violations) or "none"),
        ],
        "Regenerate the fixed-reference manifest after any intentional local-reference refresh; do not treat it as the official account plan.",
    )


def current_official_preopen_plan_status(path):
    # type: (Path) -> Dict[str, Any]
    report = load_json_file(path)
    if not isinstance(report, dict) or not report:
        return {"ready": False}
    summary = dict_or_empty(report.get("summary"))
    readiness = dict_or_empty(report.get("readiness"))
    artifacts = dict_or_empty(report.get("artifact_status"))
    official_plan = dict_or_empty(artifacts.get("official_plan"))
    premarket_brief = dict_or_empty(artifacts.get("premarket_brief"))
    target_date = str(report.get("trading_date") or summary.get("trading_date") or "").strip()
    mode = str(summary.get("mode") or "").strip()
    official_status = str(readiness.get("official_account_plan_status") or "").strip()
    target_artifacts_ready = bool(readiness.get("official_target_artifacts_ready"))
    can_use_official = bool(readiness.get("can_use_as_official_current_account_plan"))
    official_plan_exists = bool(official_plan.get("exists"))
    official_plan_ai_status = str(official_plan.get("ai_status") or "").strip()
    premarket_brief_exists = bool(premarket_brief.get("exists"))
    ready = bool(
        mode == "official_current_account_plan"
        and bool(summary.get("official_account_plan_available"))
        and official_status == "ready"
        and target_artifacts_ready
        and can_use_official
        and official_plan_exists
        and official_plan_ai_status == "ok"
        and premarket_brief_exists
    )
    return {
        "ready": ready,
        "target_date": target_date,
        "mode": mode,
        "official_status": official_status,
        "target_artifacts_ready": target_artifacts_ready,
        "can_use_official": can_use_official,
        "official_plan_exists": official_plan_exists,
        "official_plan_ai_status": official_plan_ai_status,
        "premarket_brief_exists": premarket_brief_exists,
    }


def check_preopen_opening_handoff_contract(path):
    # type: (Path) -> Dict[str, Any]
    report = load_json_file(path)
    target = Path(path)
    if not report:
        return check(
            "preopen_opening_handoff_contract",
            "开盘前交接卡契约",
            "missing",
            "preopen-control-latest.json 不存在或不可读，无法证明开盘前交接卡。",
            ["path={}".format(str(target))],
            "先运行 .\\run_preopen_control_report.ps1 -Date <trading-date> 生成只读盘前控制报告。",
        )
    summary = dict_or_empty(report.get("summary"))
    handoff = dict_or_empty(summary.get("opening_handoff"))
    delivery = dict_or_empty(summary.get("today_open_delivery_status"))
    holdings_attempt = dict_or_empty(summary.get("latest_holdings_refresh_attempt"))
    holdings_retry = dict_or_empty(summary.get("latest_holdings_retry_status"))
    gates = list_or_empty(handoff.get("gates"))
    gate_by_key = {
        str(item.get("key") or ""): item
        for item in gates
        if isinstance(item, dict)
    }
    required_gates = [
        "official_account_plan",
        "manual_local_reference",
        "activity_calibration",
        "historical_activity_sample_pool",
        "postmarket_learning",
    ]
    missing_gates = [key for key in required_gates if key not in gate_by_key]
    official_available = bool(summary.get("official_account_plan_available"))
    manual_available = bool(summary.get("manual_reference_available"))
    activity_inference_required = bool(handoff.get("activity_inference_required"))
    delivery_requires_inference = bool(delivery.get("must_label_activity_as_inference"))
    use_now = list_or_empty(handoff.get("use_now"))
    before_open = list_or_empty(handoff.get("before_open_steps"))
    during = list_or_empty(handoff.get("during_session_rules"))
    post_close = list_or_empty(handoff.get("post_close_steps"))
    official_gate = dict_or_empty(gate_by_key.get("official_account_plan"))
    manual_gate = dict_or_empty(gate_by_key.get("manual_local_reference"))
    activity_gate = dict_or_empty(gate_by_key.get("activity_calibration"))
    historical_gate = dict_or_empty(gate_by_key.get("historical_activity_sample_pool"))
    postmarket_gate = dict_or_empty(gate_by_key.get("postmarket_learning"))
    official_gate_status = str(official_gate.get("status") or "")
    manual_gate_status = str(manual_gate.get("status") or "")
    activity_gate_status = str(activity_gate.get("status") or "")
    historical_gate_status = str(historical_gate.get("status") or "")
    postmarket_gate_status = str(postmarket_gate.get("status") or "")
    historical_sample = dict_or_empty(handoff.get("historical_activity_sample"))
    handoff_status = str(handoff.get("status") or "")
    violations = []
    if not handoff:
        violations.append("missing_opening_handoff")
    if missing_gates:
        violations.append("missing_gates:{}".format(",".join(missing_gates)))
    if not bool(handoff.get("manual_only")):
        violations.append("manual_only_not_true")
    if bool(handoff.get("broker_action")):
        violations.append("broker_action_true")
    if not official_available and official_gate_status == "ready":
        violations.append("official_missing_but_gate_ready")
    if not official_available and handoff_status == "ready":
        violations.append("official_missing_but_handoff_ready")
    if manual_available and manual_gate_status != "ready":
        violations.append("manual_available_but_gate_not_ready")
    if delivery_requires_inference and not activity_inference_required:
        violations.append("inference_required_not_propagated")
    if not historical_sample:
        violations.append("historical_activity_sample_missing")
    if historical_sample and historical_sample.get("non_blocking_base_loop") is not True:
        violations.append("historical_sample_blocks_base_loop")
    if historical_sample and historical_sample.get("missing_is_not_no_activity") is not True:
        violations.append("historical_missing_not_no_activity_policy_missing")
    if historical_sample and historical_sample.get("archive_index_is_not_activity_evidence") is not True:
        violations.append("archive_index_evidence_policy_missing")
    if historical_sample and not bool(historical_sample.get("archive_policy_ready")) and historical_gate_status == "ready":
        violations.append("historical_archive_incomplete_but_gate_ready")
    if not use_now:
        violations.append("use_now_empty")
    if not before_open:
        violations.append("before_open_steps_empty")
    if not during:
        violations.append("during_session_rules_empty")
    if not post_close:
        violations.append("post_close_steps_empty")
    if activity_inference_required and not any("推断" in str(item) for item in during + post_close):
        violations.append("inference_word_not_visible")
    if holdings_attempt:
        attempt_status = str(holdings_attempt.get("status") or "")
        if holdings_attempt.get("read_only") is not True:
            violations.append("holdings_attempt_not_read_only")
        if bool(holdings_attempt.get("queries_orders_or_trades")):
            violations.append("holdings_attempt_queries_orders_or_trades")
        if bool(holdings_attempt.get("calls_ai")):
            violations.append("holdings_attempt_calls_ai")
        if bool(holdings_attempt.get("broker_action")):
            violations.append("holdings_attempt_broker_action")
        if attempt_status != "success" and holdings_attempt.get("blocks_official_account_plan") is not True:
            violations.append("failed_holdings_attempt_not_blocking_official")
    if holdings_retry:
        if holdings_retry.get("read_only") is not True:
            violations.append("holdings_retry_not_read_only")
        if holdings_retry.get("confirm_read_account") is not True:
            violations.append("holdings_retry_missing_confirm_read_account")
        if bool(holdings_retry.get("queries_orders_or_trades")):
            violations.append("holdings_retry_queries_orders_or_trades")
        if bool(holdings_retry.get("calls_ai")):
            violations.append("holdings_retry_calls_ai")
        if bool(holdings_retry.get("broker_action")):
            violations.append("holdings_retry_broker_action")
        if bool(holdings_retry.get("official_refresh_performed")):
            violations.append("holdings_retry_performed_official_refresh")
    status = "ready" if not violations else "missing"
    return check(
        "preopen_opening_handoff_contract",
        "开盘前交接卡契约",
        status,
        "target_date={} handoff_status={} manual_reference={} official_account_plan={} gates={}/{}.".format(
            report.get("trading_date") or summary.get("trading_date") or "--",
            handoff_status or "--",
            manual_available,
            official_available,
            len(gates),
            len(required_gates),
        ),
        [
            "path={}".format(str(target)),
            "mode={}".format(summary.get("mode") or "--"),
            "manual_only={}".format(bool(handoff.get("manual_only"))),
            "broker_action={}".format(bool(handoff.get("broker_action"))),
            "activity_inference_required={}".format(activity_inference_required),
            "delivery_requires_inference={}".format(delivery_requires_inference),
            "official_gate_status={}".format(official_gate_status or "--"),
            "manual_gate_status={}".format(manual_gate_status or "--"),
            "activity_gate_status={}".format(activity_gate_status or "--"),
            "historical_gate_status={}".format(historical_gate_status or "--"),
            "historical_archive_days={}/{}".format(
                int_number(historical_sample.get("distinct_archive_days")),
                int_number(historical_sample.get("required_distinct_archive_days")) or 20,
            ),
            "historical_archive_policy_ready={}".format(bool(historical_sample.get("archive_policy_ready"))),
            "historical_missing_is_not_no_activity={}".format(bool(historical_sample.get("missing_is_not_no_activity"))),
            "postmarket_gate_status={}".format(postmarket_gate_status or "--"),
            "holdings_refresh_status={}".format(holdings_attempt.get("status") or "--"),
            "holdings_refresh_blocks_official={}".format(bool(holdings_attempt.get("blocks_official_account_plan"))),
            "holdings_refresh_read_only={}".format(bool(holdings_attempt.get("read_only"))),
            "holdings_refresh_queries_orders_or_trades={}".format(bool(holdings_attempt.get("queries_orders_or_trades"))),
            "holdings_refresh_calls_ai={}".format(bool(holdings_attempt.get("calls_ai"))),
            "holdings_refresh_broker_action={}".format(bool(holdings_attempt.get("broker_action"))),
            "holdings_retry_status={}".format(holdings_retry.get("status") or "--"),
            "holdings_retry_date={}".format(holdings_retry.get("date") or "--"),
            "holdings_retry_superseded={}".format(bool(holdings_retry.get("superseded"))),
            "holdings_retry_current_relevance={}".format(holdings_retry.get("current_relevance") or "--"),
            "holdings_retry_blocks_current_plan={}".format(bool(holdings_retry.get("blocks_current_plan"))),
            "holdings_retry_superseded_by={}".format(holdings_retry.get("superseded_by") or "--"),
            "holdings_retry_current_holdings_cash_status={}".format(holdings_retry.get("current_holdings_cash_status") or "--"),
            "holdings_retry_current_official_account_plan_status={}".format(holdings_retry.get("current_official_account_plan_status") or "--"),
            "holdings_retry_attempts={}/{}".format(
                int_number(holdings_retry.get("attempts_count")),
                int_number(holdings_retry.get("max_attempts")),
            ),
            "holdings_retry_read_only={}".format(bool(holdings_retry.get("read_only"))),
            "holdings_retry_confirm_read_account={}".format(bool(holdings_retry.get("confirm_read_account"))),
            "holdings_retry_queries_orders_or_trades={}".format(bool(holdings_retry.get("queries_orders_or_trades"))),
            "holdings_retry_calls_ai={}".format(bool(holdings_retry.get("calls_ai"))),
            "holdings_retry_broker_action={}".format(bool(holdings_retry.get("broker_action"))),
            "holdings_retry_official_refresh_performed={}".format(bool(holdings_retry.get("official_refresh_performed"))),
            "use_now_count={}".format(len(use_now)),
            "before_open_count={}".format(len(before_open)),
            "during_session_count={}".format(len(during)),
            "post_close_count={}".format(len(post_close)),
            "violations={}".format(",".join(violations) or "none"),
        ],
        "盘前控制报告必须先给出开盘前交接卡；它只能说明操作口径，不能把本地参考升级成正式账户计划，也不能隐藏活动推断要求。",
    )


def check_premarket_freeze(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    available = bool(frozen.get("available"))
    official = bool(frozen.get("official_manual_reference"))
    ai_status = str(frozen.get("ai_status") or "")
    status = "ready" if available and official and ai_status == "ok" else "missing"
    return check(
        "premarket_freeze",
        "盘前冻结计划",
        status,
        "目标日 {}，available={}，official={}，AI={}。".format(
            premarket.get("target_premarket_date") or frozen.get("target_date") or "--",
            available,
            official,
            ai_status or "--",
        ),
        [
            "overall={}".format(premarket.get("overall_status") or "--"),
            "message={}".format(short(premarket.get("message"), 220)),
            "path={}".format(frozen.get("path") or "--"),
        ],
        "盘前正式使用前运行 Official pipeline，生成并 AI 复核目标交易日冻结计划。",
    )


def check_holding_snapshot_quality_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    raw_path = str(frozen.get("path") or "")
    plan_path = Path(raw_path) if raw_path else (DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date or china_today()))
    if not plan_path.is_absolute():
        plan_path = PROJECT_DIR / plan_path
    plan = load_json_file(plan_path)
    summary = dict_or_empty(plan.get("summary"))
    context = build_holdings_snapshot_context(summary, plan.get("holdings_snapshot_context"))
    context_ok = bool(plan) and holdings_snapshot_context_ok(context)
    plan_md_path = plan_path.with_suffix(".md")
    brief_md_path = DEFAULT_PREMARKET_REPORT_DIR / "{}.md".format(target_date or plan.get("trading_date") or china_today())
    plan_md_visible = file_contains_text(plan_md_path, "Holdings snapshot quality")
    brief_md_visible = file_contains_text(brief_md_path, "Holdings snapshot quality")
    if context_ok and plan_md_visible and brief_md_visible:
        status = "ready"
    elif not plan or context.get("missing_quality_contract"):
        status = "missing"
    else:
        status = "warning"
    return check(
        "holding_snapshot_quality_package",
        "Holding snapshot quality package",
        status,
        "target_date {}; available={}; valid={}; quality={}; status={}; usable={}.".format(
            target_date or "--",
            context.get("available"),
            context.get("valid"),
            context.get("quality") or "--",
            context.get("status") or "--",
            context.get("usable_for_constraints"),
        ),
        [
            "required_version={}".format(HOLDINGS_SNAPSHOT_QUALITY_VERSION),
            "plan_path={}".format(str(plan_path)),
            "plan_context_version={}".format(context.get("version") or "--"),
            "plan_context_ok={}".format(context_ok),
            "missing_quality_contract={}".format(bool(context.get("missing_quality_contract"))),
            "invalid_empty_snapshot={}".format(bool(context.get("invalid_empty_snapshot"))),
            "reported_available={}".format(context.get("reported_available")),
            "plan_markdown_visible={}".format(plan_md_visible),
            "brief_markdown_visible={}".format(brief_md_visible),
            "message={}".format(short(context.get("message"), 180) or "--"),
        ],
        "Regenerate the frozen holding plan and final premarket brief after holdings snapshot quality schema changes; invalid_or_empty must remain an evidence gap, not account truth.",
    )


def check_official_plan_overwrite_protection(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    frozen = dict_or_empty(premarket.get("frozen_holding_plan"))
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or "")
    raw_path = str(frozen.get("path") or "")
    canonical_path = Path(raw_path) if raw_path else (DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(target_date) if target_date else Path(""))
    canonical = load_json_file(canonical_path) if str(canonical_path) else {}
    canonical_ai = dict_or_empty(canonical.get("ai_review"))
    canonical_quality = dict_or_empty(canonical_ai.get("quality_gate"))
    canonical_quality_status = str(canonical_quality.get("status") or "")
    canonical_quality_passed = bool(canonical_quality.get("passed")) or canonical_quality_status == "passed"
    canonical_official = (
        bool(canonical.get("official_manual_reference"))
        and str(canonical.get("decision_status") or "") == "ai_reviewed_manual_plan"
        and str(canonical_ai.get("status") or "") == "ok"
        and canonical_quality_passed
    )
    generator_text = read_text_file(DEFAULT_HOLDING_PLAN_SNAPSHOT_SCRIPT)
    wrapper_text = read_text_file(DEFAULT_HOLDING_PLAN_SNAPSHOT_WRAPPER)
    generator_ready = all(
        token in generator_text
        for token in [
            "should_protect_existing_official_plan",
            "is_official_ai_ok_snapshot",
            "protected_existing_official_plan",
            "--allow-draft-overwrite-official",
            "{}.draft.json",
            "{}.draft.md",
        ]
    )
    wrapper_ready = (
        "AllowDraftOverwriteOfficial" in wrapper_text
        and "--allow-draft-overwrite-official" in wrapper_text
    )
    status = "ready" if canonical_official and generator_ready and wrapper_ready else "missing"
    return check(
        "official_plan_overwrite_protection",
        "盘前正式计划防覆盖保护",
        status,
        "目标日 {}，canonical_official={}，生成器保护={}，包装脚本保护={}。".format(
            target_date or "--",
            canonical_official,
            generator_ready,
            wrapper_ready,
        ),
        [
            "canonical_path={}".format(str(canonical_path) if str(canonical_path) else "--"),
            "canonical_decision_status={}".format(canonical.get("decision_status") or "--"),
            "canonical_official_manual_reference={}".format(bool(canonical.get("official_manual_reference"))),
            "canonical_ai_status={}".format(canonical_ai.get("status") or "--"),
            "canonical_quality={}".format(canonical_quality_status or canonical_quality.get("passed") or "--"),
            "generator_has_draft_protection={}".format(generator_ready),
            "wrapper_has_explicit_override={}".format(wrapper_ready),
            "override_flag=--allow-draft-overwrite-official / -AllowDraftOverwriteOfficial",
        ],
        "默认不要让本地草稿覆盖 AI 已复核的正式盘前计划；只有显式维护开关才可放行。",
    )


def check_postmarket_learning(summary, memory, premarket=None):
    # type: (Dict[str, Any], Dict[str, Any], Any) -> Dict[str, Any]
    memory_summary = dict_or_empty(memory.get("summary"))
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    today = china_today()
    official_reviews = int_number(summary.get("memory_official_review_count"))
    review_count = int_number(memory_summary.get("review_count"))
    due_count = int_number(memory_summary.get("due_review_count"))
    if official_reviews > 0:
        status = "ready"
    elif review_count > 0:
        status = "warning"
    else:
        status = "missing"
    return check(
        "postmarket_learning",
        "盘后复盘写入记忆",
        status,
        "正式 AI 复盘样本 {}，交易记忆 review_count {}，待复核建议 {}。".format(official_reviews, review_count, due_count),
        [
            "memory_rank_adjustment_count={}".format(int_number(summary.get("memory_rank_adjustment_count"))),
            "memory_policy={}".format(short(summary.get("memory_rank_policy"), 220)),
            "memory_status={}".format(memory.get("status") or "--"),
            "target_date={}".format(target_date or "--"),
            "china_today={}".format(today),
            "postmarket_due_status={}".format(postmarket_due_status(target_date)),
        ],
        "收盘后用 AI 复核的 postmarket review 写入正式学习样本；草稿不能调整权重。",
    )


def check_postmarket_learning_readiness(path):
    # type: (Path) -> Dict[str, Any]
    report = load_yaml_file(path)
    timing = dict_or_empty(report.get("timing"))
    plan = dict_or_empty(report.get("official_plan"))
    ai = dict_or_empty(report.get("ai_readiness"))
    activity = dict_or_empty(report.get("activity_readiness"))
    history = dict_or_empty(report.get("activity_history_window"))
    ai_package = dict_or_empty(report.get("ai_package_preflight"))
    run_policy = dict_or_empty(report.get("official_run_policy"))
    safety = dict_or_empty(report.get("safety_boundary"))
    report_status = str(report.get("status") or "")
    safety_ready = (
        safety.get("read_only") is True
        and safety.get("does_not_call_openai") is True
        and safety.get("does_not_query_accounts") is True
        and safety.get("does_not_read_activity") is True
        and safety.get("does_not_write_memory") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
    )
    run_policy_ready = (
        run_policy.get("activity_gap_blocks_ai_review") is False
        and run_policy.get("activity_gap_must_be_visible_to_ai") is True
        and run_policy.get("base_loop_uses_inferred_activity") is True
        and run_policy.get("direct_activity_not_required_for_base_loop") is True
        and run_policy.get("direct_activity_only_enhances_calibration") is True
        and run_policy.get("inferred_activity_must_be_labeled_inference") is True
        and run_policy.get("historical_activity_gap_must_be_visible_to_ai") is True
        and run_policy.get("official_command_skips_long_activity_probe_when_readiness_not_ready") is True
        and run_policy.get("official_command_preserves_activity_gap_in_review_package") is True
        and run_policy.get("missing_activity_is_not_no_activity") is True
        and run_policy.get("postmarket_package_must_include_inferred_activity") is True
        and run_policy.get("postmarket_package_must_include_inference_learning_bridge") is True
    )
    ai_package_ready = (
        ai_package.get("ready") is True
        and ai_package.get("support_copy_body_removed") is True
        and ai_package.get("package_within_char_cap") is True
        and ai_package.get("package_would_be_truncated") is False
        and int_number(ai_package.get("package_char_count")) > 0
        and int_number(ai_package.get("package_char_count")) <= int_number(ai_package.get("max_package_chars"))
        and ai_package.get("activity_gap_policy_visible") is True
        and ai_package.get("historical_activity_contract_visible") is True
        and ai_package.get("learning_rank_contract_visible") is True
        and ai_package.get("inferred_activity_visible") is True
        and int_number(ai_package.get("inferred_activity_row_count")) > 0
        and int_number(ai_package.get("inferred_activity_actual_trade_record_count")) == 0
        and ai_package.get("inferred_activity_direct_required_for_base_loop") is False
        and ai_package.get("evidence_learning_attribution_visible") is True
        and ai_package.get("inference_learning_bridge_visible") is True
        and int_number(ai_package.get("scenario_target_count")) > 0
        and int_number(ai_package.get("inference_learning_bridge_row_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("inference_learning_bridge_covered_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("inference_learning_bridge_actual_trade_record_count")) == 0
        and int_number(ai_package.get("evidence_learning_attribution_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("evidence_learning_family_status_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("evidence_learning_pairwise_matrix_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("scenario_focus_item_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("scenario_outcome_branch_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and ai_package.get("premarket_ai_context_active_scope_ready") is True
        and int_number(ai_package.get("premarket_ai_context_active_scope_group_count")) >= 5
    )
    if not report:
        status = "missing"
    elif not safety_ready:
        status = "missing"
    elif not run_policy_ready:
        status = "missing"
    elif not ai_package_ready:
        status = "missing"
    elif report_status == "ready_to_run":
        status = "ready"
    elif report_status in ("not_due", "ready_with_activity_gap", "already_official"):
        status = "warning" if report_status != "already_official" else "ready"
    else:
        status = "missing"
    return check(
        "postmarket_learning_readiness",
        "盘后 AI 学习 readiness",
        status,
        "目标日 {}，readiness={}，timing={}，official_plan={}，AI={}，activity_ready={}。".format(
            report.get("target_date") or "--",
            report_status or "--",
            timing.get("status") or "--",
            bool(plan.get("ready")),
            bool(ai.get("can_request_ai")),
            bool(activity.get("ready_to_probe")),
        ),
        [
            "path={}".format(str(path)),
            "official_command={}".format(short(report.get("official_command"), 220) or "--"),
            "official_run_policy_ready={}".format(run_policy_ready),
            "ai_package_preflight_ready={}".format(ai_package_ready),
            "ai_package_available={}".format(bool(ai_package.get("available"))),
            "ai_package_missing_inputs={}".format(",".join(list_or_empty(ai_package.get("missing_inputs"))) or "none"),
            "ai_package_chars={}".format(ai_package.get("package_char_count") if "package_char_count" in ai_package else "--"),
            "ai_package_max_chars={}".format(ai_package.get("max_package_chars") if "max_package_chars" in ai_package else "--"),
            "ai_package_within_char_cap={}".format(ai_package.get("package_within_char_cap") if "package_within_char_cap" in ai_package else "--"),
            "ai_package_would_be_truncated={}".format(ai_package.get("package_would_be_truncated") if "package_would_be_truncated" in ai_package else "--"),
            "ai_package_support_copy_body_removed={}".format(ai_package.get("support_copy_body_removed") if "support_copy_body_removed" in ai_package else "--"),
            "ai_package_support_copy_marker_present={}".format(ai_package.get("support_copy_marker_present") if "support_copy_marker_present" in ai_package else "--"),
            "ai_package_support_copy_marker_length={}".format(ai_package.get("support_copy_marker_length") if "support_copy_marker_length" in ai_package else "--"),
            "ai_package_activity_gap_policy_visible={}".format(ai_package.get("activity_gap_policy_visible") if "activity_gap_policy_visible" in ai_package else "--"),
            "ai_package_historical_contract_visible={}".format(ai_package.get("historical_activity_contract_visible") if "historical_activity_contract_visible" in ai_package else "--"),
            "ai_package_learning_rank_contract_visible={}".format(ai_package.get("learning_rank_contract_visible") if "learning_rank_contract_visible" in ai_package else "--"),
            "ai_package_inferred_activity_visible={}".format(ai_package.get("inferred_activity_visible") if "inferred_activity_visible" in ai_package else "--"),
            "ai_package_inferred_activity_rows={}".format(ai_package.get("inferred_activity_row_count") if "inferred_activity_row_count" in ai_package else "--"),
            "ai_package_inferred_activity_unknown={}".format(ai_package.get("inferred_activity_unknown_count") if "inferred_activity_unknown_count" in ai_package else "--"),
            "ai_package_inferred_activity_actual_trade_records={}".format(ai_package.get("inferred_activity_actual_trade_record_count") if "inferred_activity_actual_trade_record_count" in ai_package else "--"),
            "ai_package_inferred_activity_direct_required={}".format(ai_package.get("inferred_activity_direct_required_for_base_loop") if "inferred_activity_direct_required_for_base_loop" in ai_package else "--"),
            "ai_package_inferred_activity_enhanced_direct_available={}".format(ai_package.get("inferred_activity_enhanced_direct_available") if "inferred_activity_enhanced_direct_available" in ai_package else "--"),
            "ai_package_evidence_learning_attribution_visible={}".format(ai_package.get("evidence_learning_attribution_visible") if "evidence_learning_attribution_visible" in ai_package else "--"),
            "ai_package_evidence_learning_targets={}/{}".format(
                ai_package.get("evidence_learning_attribution_target_count") if "evidence_learning_attribution_target_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_evidence_learning_family_rows={}/{}".format(
                ai_package.get("evidence_learning_family_status_target_count") if "evidence_learning_family_status_target_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_evidence_learning_pairwise_rows={}/{}".format(
                ai_package.get("evidence_learning_pairwise_matrix_target_count") if "evidence_learning_pairwise_matrix_target_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_evidence_learning_missing_activity_targets={}".format(ai_package.get("evidence_learning_missing_activity_target_count") if "evidence_learning_missing_activity_target_count" in ai_package else "--"),
            "ai_package_inference_learning_bridge_visible={}".format(ai_package.get("inference_learning_bridge_visible") if "inference_learning_bridge_visible" in ai_package else "--"),
            "ai_package_inference_learning_bridge_rows={}/{}".format(
                ai_package.get("inference_learning_bridge_row_count") if "inference_learning_bridge_row_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_inference_learning_bridge_covered={}/{}".format(
                ai_package.get("inference_learning_bridge_covered_count") if "inference_learning_bridge_covered_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_inference_learning_bridge_actual_trade_records={}".format(ai_package.get("inference_learning_bridge_actual_trade_record_count") if "inference_learning_bridge_actual_trade_record_count" in ai_package else "--"),
            "ai_package_inference_learning_bridge_unknown={}".format(ai_package.get("inference_learning_bridge_unknown_count") if "inference_learning_bridge_unknown_count" in ai_package else "--"),
            "ai_package_inference_learning_bridge_low_confidence={}".format(ai_package.get("inference_learning_bridge_low_confidence_count") if "inference_learning_bridge_low_confidence_count" in ai_package else "--"),
            "ai_package_scenario_focus_targets={}/{}".format(
                ai_package.get("scenario_focus_item_target_count") if "scenario_focus_item_target_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_outcome_branch_targets={}/{}".format(
                ai_package.get("scenario_outcome_branch_target_count") if "scenario_outcome_branch_target_count" in ai_package else "--",
                ai_package.get("scenario_target_count") if "scenario_target_count" in ai_package else "--",
            ),
            "ai_package_active_scope_ready={}".format(ai_package.get("premarket_ai_context_active_scope_ready") if "premarket_ai_context_active_scope_ready" in ai_package else "--"),
            "ai_package_active_scope_groups={}".format(ai_package.get("premarket_ai_context_active_scope_group_count") if "premarket_ai_context_active_scope_group_count" in ai_package else "--"),
            "ai_package_active_scope_missing={}".format(",".join(list_or_empty(ai_package.get("premarket_ai_context_active_scope_missing"))) or "none"),
            "can_request_ai_review_now={}".format(run_policy.get("can_request_ai_review_now") if "can_request_ai_review_now" in run_policy else "--"),
            "can_request_ai_after_due_if_activity_gap_remains={}".format(run_policy.get("can_request_ai_review_after_due_if_activity_gap_remains") if "can_request_ai_review_after_due_if_activity_gap_remains" in run_policy else "--"),
            "activity_gap_blocks_ai_review={}".format(run_policy.get("activity_gap_blocks_ai_review") if "activity_gap_blocks_ai_review" in run_policy else "--"),
            "activity_gap_must_be_visible_to_ai={}".format(run_policy.get("activity_gap_must_be_visible_to_ai") if "activity_gap_must_be_visible_to_ai" in run_policy else "--"),
            "base_loop_uses_inferred_activity={}".format(run_policy.get("base_loop_uses_inferred_activity") if "base_loop_uses_inferred_activity" in run_policy else "--"),
            "direct_activity_not_required_for_base_loop={}".format(run_policy.get("direct_activity_not_required_for_base_loop") if "direct_activity_not_required_for_base_loop" in run_policy else "--"),
            "direct_activity_only_enhances_calibration={}".format(run_policy.get("direct_activity_only_enhances_calibration") if "direct_activity_only_enhances_calibration" in run_policy else "--"),
            "inferred_activity_must_be_labeled_inference={}".format(run_policy.get("inferred_activity_must_be_labeled_inference") if "inferred_activity_must_be_labeled_inference" in run_policy else "--"),
            "postmarket_package_must_include_inferred_activity={}".format(run_policy.get("postmarket_package_must_include_inferred_activity") if "postmarket_package_must_include_inferred_activity" in run_policy else "--"),
            "postmarket_package_must_include_inference_learning_bridge={}".format(run_policy.get("postmarket_package_must_include_inference_learning_bridge") if "postmarket_package_must_include_inference_learning_bridge" in run_policy else "--"),
            "long_activity_probe_skipped_when_not_ready={}".format(run_policy.get("official_command_skips_long_activity_probe_when_readiness_not_ready") if "official_command_skips_long_activity_probe_when_readiness_not_ready" in run_policy else "--"),
            "missing_activity_is_not_no_activity={}".format(run_policy.get("missing_activity_is_not_no_activity") if "missing_activity_is_not_no_activity" in run_policy else "--"),
            "existing_review_ready={}".format(bool(dict_or_empty(report.get("existing_postmarket_review")).get("ready"))),
            "memory_write_allowed_by_time={}".format(bool(timing.get("memory_write_allowed_by_time"))),
            "activity_component_hint={}".format(activity.get("component_hint") or "--"),
            "historical_activity_distinct_archive_days={}".format(history.get("local_distinct_archive_days") if "local_distinct_archive_days" in history else "--"),
            "historical_activity_required_distinct_archive_days={}".format(history.get("required_distinct_archive_days") if "required_distinct_archive_days" in history else "--"),
            "historical_activity_archive_policy_ready={}".format(history.get("local_archive_policy_ready") if "local_archive_policy_ready" in history else "--"),
            "historical_activity_contract_matches_local={}".format(history.get("contract_matches_local_window") if "contract_matches_local_window" in history else "--"),
            "activity_archive_index_available={}".format(history.get("activity_archive_index_available") if "activity_archive_index_available" in history else "--"),
            "activity_archive_index_path={}".format(history.get("activity_archive_index_path") if "activity_archive_index_path" in history else "--"),
            "activity_archive_index_distinct_days={}".format(history.get("activity_archive_index_distinct_archive_days") if "activity_archive_index_distinct_archive_days" in history else "--"),
            "activity_archive_index_code_count={}".format(history.get("activity_archive_index_code_count") if "activity_archive_index_code_count" in history else "--"),
            "activity_archive_index_order_count={}".format(history.get("activity_archive_index_order_count") if "activity_archive_index_order_count" in history else "--"),
            "activity_archive_index_trade_count={}".format(history.get("activity_archive_index_trade_count") if "activity_archive_index_trade_count" in history else "--"),
            "activity_archive_index_policy_ready={}".format(history.get("activity_archive_index_policy_ready") if "activity_archive_index_policy_ready" in history else "--"),
            "safety_read_only={}".format(safety_ready),
        ],
        "运行 .\\run_postmarket_learning_readiness.ps1 刷新；到盘后后再运行报告中的 official command。",
    )


def check_postmarket_official_learning_contract(premarket, readiness_path, wrapper_path):
    # type: (Dict[str, Any], Path, Path) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    readiness = load_yaml_file(readiness_path)
    run_policy = dict_or_empty(readiness.get("official_run_policy"))
    ai_package = dict_or_empty(readiness.get("ai_package_preflight"))
    command = str(readiness.get("official_command") or "")
    timing = dict_or_empty(postmarket.get("postmarket_review_timing"))
    activity_history = dict_or_empty(postmarket.get("activity_history_window"))
    activity_gap_policy = dict_or_empty(postmarket.get("activity_gap_policy"))
    intraday_trigger = dict_or_empty(postmarket.get("intraday_trigger_evidence"))
    inferred_activity = dict_or_empty(postmarket.get("inferred_activity"))
    activity_contract = dict_or_empty(postmarket.get("activity_scenario_contract"))
    activity_evidence = dict_or_empty(postmarket.get("activity_scenario_evidence"))
    learning_contract = dict_or_empty(postmarket.get("learning_rank_contract"))
    evidence_learning = dict_or_empty(postmarket.get("evidence_learning_attribution"))
    inference_bridge = dict_or_empty(postmarket.get("inference_learning_bridge"))
    historical_contract = dict_or_empty(postmarket.get("historical_activity_contract_report"))
    decision_lineage = dict_or_empty(postmarket.get("decision_lineage"))
    premarket_ai_context = dict_or_empty(postmarket.get("premarket_ai_context_expansion"))
    review_questions = list_or_empty(postmarket.get("review_questions"))
    wrapper_text = ""
    try:
        wrapper_file = Path(wrapper_path)
        if wrapper_file.exists() and wrapper_file.is_file():
            wrapper_text = wrapper_file.read_text(encoding="utf-8")
    except Exception:
        wrapper_text = ""

    required_command_flags = [
        "-CollectActivity",
        "-ConfirmReadAccount",
        "-ArchiveActivity",
        "-AutoUserdata",
        "-AI",
        "-RequireAI",
        "-WriteMemory",
    ]
    command_ready = bool(command) and all(flag in command for flag in required_command_flags)
    policy_ready = (
        run_policy.get("write_memory_requires_ai_ok") is True
        and run_policy.get("write_memory_requires_official_review") is True
        and run_policy.get("official_review_requires_ai_quality_gate") is True
        and run_policy.get("draft_review_is_not_learning_sample") is True
        and run_policy.get("activity_gap_blocks_ai_review") is False
        and run_policy.get("activity_gap_blocks_memory_write_if_ai_ok") is False
        and run_policy.get("activity_gap_must_be_visible_to_ai") is True
        and run_policy.get("base_loop_uses_inferred_activity") is True
        and run_policy.get("direct_activity_not_required_for_base_loop") is True
        and run_policy.get("direct_activity_only_enhances_calibration") is True
        and run_policy.get("inferred_activity_must_be_labeled_inference") is True
        and run_policy.get("historical_activity_gap_must_be_visible_to_ai") is True
        and run_policy.get("missing_activity_is_not_no_activity") is True
        and run_policy.get("empty_archive_index_is_not_no_activity") is True
        and run_policy.get("official_command_skips_long_activity_probe_when_readiness_not_ready") is True
        and run_policy.get("official_command_preserves_activity_gap_in_review_package") is True
        and run_policy.get("activity_gap_preserved_when_probe_skipped") is True
        and run_policy.get("official_command_requires_collect_activity_confirm") is True
        and run_policy.get("official_command_requires_auto_userdata") is True
        and run_policy.get("official_command_requires_archive_activity") is True
        and run_policy.get("official_command_requires_ai_require_ai_write_memory") is True
        and run_policy.get("postmarket_package_must_include_decision_lineage") is True
        and run_policy.get("postmarket_package_must_include_activity_gap_policy") is True
        and run_policy.get("postmarket_package_must_include_learning_rank_contract") is True
        and run_policy.get("postmarket_package_must_include_inferred_activity") is True
        and run_policy.get("postmarket_package_must_include_evidence_learning_attribution") is True
        and run_policy.get("postmarket_package_must_include_inference_learning_bridge") is True
        and run_policy.get("postmarket_package_must_include_historical_activity_contract_report") is True
    )
    wrapper_forces_ai = (
        "if ($WriteMemory)" in wrapper_text
        and "$AI = $true" in wrapper_text
        and "$RequireAI = $true" in wrapper_text
        and '"--write-memory"' in wrapper_text
    )
    wrapper_activity_confirmed = (
        "CollectActivity requires -ConfirmReadAccount" in wrapper_text
        and '"-ConfirmReadAccount"' in wrapper_text
        and '"-Archive"' in wrapper_text
        and '"-AutoUserdata"' in wrapper_text
    )
    wrapper_gap_preserved = (
        "activity readiness gate is not ready" in wrapper_text
        and "skipping the long read-only order/trade probe" in wrapper_text
        and "activity evidence will remain visible as a review gap" in wrapper_text
    )
    package_ready = (
        bool(postmarket)
        and "memory_write_allowed" in timing
        and postmarket.get("ai_required_for_official_review") is True
        and str(postmarket.get("review_status") or "") in (
            "local_review_draft_pending_ai",
            "ai_reviewed_postmarket_review",
            "not_due_for_official_postmarket_learning",
            "not_due_before_postmarket_window",
        )
        and dict_or_empty(decision_lineage).get("available") is True
        and activity_history_window_current(activity_history)
        and activity_gap_policy_current(activity_gap_policy)
        and intraday_trigger_evidence_ok(intraday_trigger)
        and inferred_activity_ok(inferred_activity)
        and activity_scenario_contract_ok(activity_contract)
        and activity_scenario_evidence_ok(activity_evidence)
        and learning_rank_contract_ok(learning_contract)
        and evidence_learning_attribution_ok(evidence_learning)
        and inference_learning_bridge_ok(inference_bridge)
        and historical_activity_contract_report_current(historical_contract)
        and ai_context_expansion_ok(premarket_ai_context)
        and len(review_questions) >= 6
    )
    ai_package_ready = (
        ai_package.get("ready") is True
        and ai_package.get("available") is True
        and not list_or_empty(ai_package.get("missing_inputs"))
        and ai_package.get("package_within_char_cap") is True
        and ai_package.get("package_would_be_truncated") is False
        and int_number(ai_package.get("package_char_count")) > 0
        and int_number(ai_package.get("package_char_count")) <= int_number(ai_package.get("max_package_chars"))
        and ai_package.get("support_copy_body_removed") is True
        and ai_package.get("support_copy_body_present_in_ai_input") is False
        and ai_package.get("support_copy_marker_present") is True
        and ai_package.get("activity_gap_policy_visible") is True
        and ai_package.get("historical_activity_contract_visible") is True
        and ai_package.get("learning_rank_contract_visible") is True
        and ai_package.get("evidence_learning_attribution_visible") is True
        and ai_package.get("inference_learning_bridge_visible") is True
        and ai_package.get("intraday_trigger_evidence_visible") is True
        and ai_package.get("inferred_activity_visible") is True
        and int_number(ai_package.get("inferred_activity_row_count")) > 0
        and int_number(ai_package.get("inferred_activity_actual_trade_record_count")) == 0
        and ai_package.get("inferred_activity_direct_required_for_base_loop") is False
        and int_number(ai_package.get("scenario_target_count")) > 0
        and int_number(ai_package.get("evidence_learning_attribution_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("evidence_learning_family_status_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("evidence_learning_pairwise_matrix_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("inference_learning_bridge_row_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("inference_learning_bridge_covered_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("inference_learning_bridge_actual_trade_record_count")) == 0
        and int_number(ai_package.get("intraday_trigger_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("scenario_focus_item_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and int_number(ai_package.get("scenario_outcome_branch_target_count")) == int_number(ai_package.get("scenario_target_count"))
        and ai_package.get("premarket_ai_context_active_scope_ready") is True
        and int_number(ai_package.get("premarket_ai_context_active_scope_group_count")) >= 5
        and int_number(ai_package.get("learning_rank_signal_target_count")) > 0
    )
    ready = bool(policy_ready and command_ready and wrapper_forces_ai and wrapper_activity_confirmed and wrapper_gap_preserved and package_ready and ai_package_ready)
    return check(
        "postmarket_official_learning_contract",
        "Official Postmarket Learning Contract",
        "ready" if ready else "missing",
        "target_date={} postmarket={} command_ready={} policy_ready={} package_ready={} ai_package_ready={} wrapper_ai_gate={}.".format(
            target_date or "--",
            "available" if bool(postmarket) else "missing",
            command_ready,
            policy_ready,
            package_ready,
            ai_package_ready,
            wrapper_forces_ai,
        ),
        [
            "readiness_path={}".format(str(readiness_path)),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "official_command={}".format(short(command, 220) or "--"),
            "required_command_flags={}".format(",".join(required_command_flags)),
            "write_memory_requires_ai_ok={}".format(run_policy.get("write_memory_requires_ai_ok") if run_policy else "--"),
            "write_memory_requires_official_review={}".format(run_policy.get("write_memory_requires_official_review") if run_policy else "--"),
            "official_review_requires_ai_quality_gate={}".format(run_policy.get("official_review_requires_ai_quality_gate") if run_policy else "--"),
            "draft_review_is_not_learning_sample={}".format(run_policy.get("draft_review_is_not_learning_sample") if run_policy else "--"),
            "activity_gap_blocks_ai_review={}".format(run_policy.get("activity_gap_blocks_ai_review") if run_policy else "--"),
            "activity_gap_preserved_when_probe_skipped={}".format(run_policy.get("activity_gap_preserved_when_probe_skipped") if run_policy else "--"),
            "base_loop_uses_inferred_activity={}".format(run_policy.get("base_loop_uses_inferred_activity") if run_policy else "--"),
            "direct_activity_not_required_for_base_loop={}".format(run_policy.get("direct_activity_not_required_for_base_loop") if run_policy else "--"),
            "direct_activity_only_enhances_calibration={}".format(run_policy.get("direct_activity_only_enhances_calibration") if run_policy else "--"),
            "inferred_activity_must_be_labeled_inference={}".format(run_policy.get("inferred_activity_must_be_labeled_inference") if run_policy else "--"),
            "postmarket_package_must_include_inferred_activity={}".format(run_policy.get("postmarket_package_must_include_inferred_activity") if run_policy else "--"),
            "postmarket_package_must_include_inference_learning_bridge={}".format(run_policy.get("postmarket_package_must_include_inference_learning_bridge") if run_policy else "--"),
            "wrapper_write_memory_forces_ai={}".format(wrapper_forces_ai),
            "wrapper_activity_confirmed={}".format(wrapper_activity_confirmed),
            "wrapper_gap_preserved={}".format(wrapper_gap_preserved),
            "ai_package_preflight_ready={}".format(ai_package_ready),
            "ai_package_available={}".format(ai_package.get("available") if ai_package else "--"),
            "ai_package_missing_inputs={}".format(",".join(list_or_empty(ai_package.get("missing_inputs"))) or "none"),
            "ai_package_chars={}".format(ai_package.get("package_char_count") if ai_package else "--"),
            "ai_package_max_chars={}".format(ai_package.get("max_package_chars") if ai_package else "--"),
            "ai_package_within_char_cap={}".format(ai_package.get("package_within_char_cap") if ai_package else "--"),
            "ai_package_would_be_truncated={}".format(ai_package.get("package_would_be_truncated") if ai_package else "--"),
            "ai_package_support_copy_body_removed={}".format(ai_package.get("support_copy_body_removed") if ai_package else "--"),
            "ai_package_support_copy_body_present={}".format(ai_package.get("support_copy_body_present_in_ai_input") if ai_package else "--"),
            "ai_package_support_copy_marker_present={}".format(ai_package.get("support_copy_marker_present") if ai_package else "--"),
            "ai_package_support_copy_marker_length={}".format(ai_package.get("support_copy_marker_length") if ai_package else "--"),
            "ai_package_activity_gap_policy_visible={}".format(ai_package.get("activity_gap_policy_visible") if ai_package else "--"),
            "ai_package_historical_contract_visible={}".format(ai_package.get("historical_activity_contract_visible") if ai_package else "--"),
            "ai_package_learning_rank_contract_visible={}".format(ai_package.get("learning_rank_contract_visible") if ai_package else "--"),
            "ai_package_inferred_activity_visible={}".format(ai_package.get("inferred_activity_visible") if ai_package else "--"),
            "ai_package_inferred_activity_rows={}".format(ai_package.get("inferred_activity_row_count") if ai_package else "--"),
            "ai_package_inferred_activity_unknown={}".format(ai_package.get("inferred_activity_unknown_count") if ai_package else "--"),
            "ai_package_inferred_activity_actual_trade_records={}".format(ai_package.get("inferred_activity_actual_trade_record_count") if ai_package else "--"),
            "ai_package_inferred_activity_direct_required={}".format(ai_package.get("inferred_activity_direct_required_for_base_loop") if ai_package else "--"),
            "ai_package_inferred_activity_enhanced_direct_available={}".format(ai_package.get("inferred_activity_enhanced_direct_available") if ai_package else "--"),
            "ai_package_evidence_learning_attribution_visible={}".format(ai_package.get("evidence_learning_attribution_visible") if ai_package else "--"),
            "ai_package_evidence_learning_targets={}/{}".format(
                ai_package.get("evidence_learning_attribution_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_evidence_learning_family_rows={}/{}".format(
                ai_package.get("evidence_learning_family_status_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_evidence_learning_pairwise_rows={}/{}".format(
                ai_package.get("evidence_learning_pairwise_matrix_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_evidence_learning_missing_activity_targets={}".format(ai_package.get("evidence_learning_missing_activity_target_count") if ai_package else "--"),
            "ai_package_inference_learning_bridge_visible={}".format(ai_package.get("inference_learning_bridge_visible") if ai_package else "--"),
            "ai_package_inference_learning_bridge_rows={}/{}".format(
                ai_package.get("inference_learning_bridge_row_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_inference_learning_bridge_covered={}/{}".format(
                ai_package.get("inference_learning_bridge_covered_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_inference_learning_bridge_actual_trade_records={}".format(ai_package.get("inference_learning_bridge_actual_trade_record_count") if ai_package else "--"),
            "ai_package_inference_learning_bridge_unknown={}".format(ai_package.get("inference_learning_bridge_unknown_count") if ai_package else "--"),
            "ai_package_inference_learning_bridge_low_confidence={}".format(ai_package.get("inference_learning_bridge_low_confidence_count") if ai_package else "--"),
            "ai_package_intraday_trigger_visible={}".format(ai_package.get("intraday_trigger_evidence_visible") if ai_package else "--"),
            "ai_package_intraday_trigger_targets={}/{}".format(
                ai_package.get("intraday_trigger_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_intraday_triggered={}".format(ai_package.get("intraday_triggered_count") if ai_package else "--"),
            "ai_package_intraday_near_miss={}".format(ai_package.get("intraday_near_miss_count") if ai_package else "--"),
            "ai_package_intraday_market_data_missing_targets={}".format(ai_package.get("intraday_market_data_missing_target_count") if ai_package else "--"),
            "ai_package_scenario_targets={}".format(ai_package.get("scenario_target_count") if ai_package else "--"),
            "ai_package_scenario_focus_targets={}/{}".format(
                ai_package.get("scenario_focus_item_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_outcome_branch_targets={}/{}".format(
                ai_package.get("scenario_outcome_branch_target_count") if ai_package else "--",
                ai_package.get("scenario_target_count") if ai_package else "--",
            ),
            "ai_package_active_scope_ready={}".format(ai_package.get("premarket_ai_context_active_scope_ready") if ai_package else "--"),
            "ai_package_active_scope_groups={}".format(ai_package.get("premarket_ai_context_active_scope_group_count") if ai_package else "--"),
            "ai_package_active_scope_missing={}".format(
                (",".join(list_or_empty(ai_package.get("premarket_ai_context_active_scope_missing"))) or "none")
                if ai_package else "--"
            ),
            "ai_package_learning_rank_signal_targets={}".format(ai_package.get("learning_rank_signal_target_count") if ai_package else "--"),
            "postmarket_review_status={}".format(postmarket.get("review_status") or "--"),
            "postmarket_official_review={}".format(postmarket.get("official_review") if postmarket else "--"),
            "postmarket_timing={}".format(timing.get("status") or "--"),
            "decision_lineage_ready={}".format(dict_or_empty(decision_lineage).get("available") is True),
            "activity_history_window_ready={}".format(activity_history_window_current(activity_history)),
            "activity_gap_policy_ready={}".format(activity_gap_policy_current(activity_gap_policy)),
            "intraday_trigger_evidence_ready={}".format(intraday_trigger_evidence_ok(intraday_trigger)),
            "inferred_activity_ready={}".format(inferred_activity_ok(inferred_activity)),
            "activity_scenario_contract_ready={}".format(activity_scenario_contract_ok(activity_contract)),
            "activity_scenario_evidence_ready={}".format(activity_scenario_evidence_ok(activity_evidence)),
            "learning_rank_contract_ready={}".format(learning_rank_contract_ok(learning_contract)),
            "evidence_learning_attribution_ready={}".format(evidence_learning_attribution_ok(evidence_learning)),
            "inference_learning_bridge_ready={}".format(inference_learning_bridge_ok(inference_bridge)),
            "historical_activity_contract_report_ready={}".format(historical_activity_contract_report_current(historical_contract)),
            "premarket_ai_context_ready={}".format(ai_context_expansion_ok(premarket_ai_context)),
            "review_questions={}".format(len(review_questions)),
        ],
        "Refresh postmarket learning readiness and target-date postmarket package; after close, use only the official command with AI/RequireAI/WriteMemory to create a formal memory sample.",
    )


def check_postmarket_wrapper_safety(path):
    # type: (Path) -> Dict[str, Any]
    if not path.exists() or not path.is_file():
        return check(
            "postmarket_wrapper_safety",
            "Postmarket Wrapper Safety",
            "missing",
            "Wrapper script is missing: {}.".format(str(path)),
            ["path={}".format(str(path))],
            "Restore run_postmarket_review.ps1 before using the official postmarket AI learning command.",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        return check(
            "postmarket_wrapper_safety",
            "Postmarket Wrapper Safety",
            "missing",
            "Wrapper script could not be read: {}.".format(exc),
            ["path={}".format(str(path))],
            "Fix file permissions or encoding, then rerun this read-only audit.",
        )
    banned_names = ["order_" + "stock", "cancel_order_" + "stock", "place_" + "order", "pass" + "order"]
    banned_hits = [name for name in banned_names if name in text]
    write_memory_forces_ai = (
        "if ($WriteMemory)" in text
        and "$AI = $true" in text
        and "$RequireAI = $true" in text
        and '"--write-memory"' in text
    )
    collect_requires_confirm = (
        "if ($CollectActivity)" in text
        and "if (-not $ConfirmReadAccount)" in text
        and "CollectActivity requires -ConfirmReadAccount" in text
    )
    readiness_gate_present = (
        "run_activity_readiness.ps1" in text
        and "$ActivityReadinessScript" in text
        and "if (-not $SkipActivityReadinessGate)" in text
        and "--output" in text
        and "--markdown" in text
    )
    skip_on_not_ready = (
        "$LASTEXITCODE -ne 0" in text
        and "$activityProbeAllowed = $false" in text
        and "skipping the long read-only order/trade probe" in text
        and "activity evidence will remain visible as a review gap" in text
    )
    bounded_probe = (
        "-QueryTimeout" in text
        and "$ActivityQueryTimeout" in text
        and "-StatusFile" in text
        and "$ActivityStatusFile" in text
    )
    activity_probe_confirmed = (
        '"-ConfirmReadAccount"' in text
        and '"-Export"' in text
        and '"-Archive"' in text
        and '"-AutoUserdata"' in text
    )
    ai_args_present = (
        '"--ai"' in text
        and '"--require-ai"' in text
        and '"--write-memory"' in text
    )
    ready = (
        not banned_hits
        and write_memory_forces_ai
        and collect_requires_confirm
        and readiness_gate_present
        and skip_on_not_ready
        and bounded_probe
        and activity_probe_confirmed
        and ai_args_present
    )
    return check(
        "postmarket_wrapper_safety",
        "Postmarket Wrapper Safety",
        "ready" if ready else "missing",
        "Wrapper source gate: write_memory_forces_ai={}, collect_requires_confirm={}, readiness_gate={}, skip_when_not_ready={}, bounded_probe={}, banned_hits={}.".format(
            write_memory_forces_ai,
            collect_requires_confirm,
            readiness_gate_present,
            skip_on_not_ready,
            bounded_probe,
            len(banned_hits),
        ),
        [
            "path={}".format(str(path)),
            "write_memory_forces_ai={}".format(write_memory_forces_ai),
            "collect_activity_requires_confirm_read_account={}".format(collect_requires_confirm),
            "activity_readiness_gate_present={}".format(readiness_gate_present),
            "long_probe_skipped_when_readiness_not_ready={}".format(skip_on_not_ready),
            "bounded_probe_status_file_present={}".format(bounded_probe),
            "confirmed_activity_probe_args_present={}".format(activity_probe_confirmed),
            "ai_require_write_memory_args_present={}".format(ai_args_present),
            "banned_trading_wrapper_hits={}".format(",".join(banned_hits) or "none"),
        ],
        "Keep the official postmarket wrapper as the only write-memory entrypoint: compact AI review required, read-only activity confirmation required, readiness gate before long probe, and no trading wrapper names.",
    )


def check_learning_loop_probe(path):
    # type: (Path) -> Dict[str, Any]
    report = load_json_file(path)
    checks = list_or_empty(report.get("checks"))
    safety = dict_or_empty(report.get("safety_boundary"))
    check_statuses = [str(item.get("status") or "") for item in checks if isinstance(item, dict)]
    required_ready = bool(checks) and all(status == "ready" for status in check_statuses)
    safety_ready = (
        safety.get("uses_temporary_sqlite_only") is True
        and safety.get("does_not_write_trading_memory_sqlite3") is True
        and safety.get("does_not_call_openai") is True
        and safety.get("does_not_query_qmt") is True
        and safety.get("does_not_create_orders") is True
    )
    status = "ready" if report.get("overall_status") == "ready" and required_ready and safety_ready else "warning"
    if not report:
        status = "missing"
    memory_summary = dict_or_empty(report.get("memory_adjustment_summary"))
    apply_summary = dict_or_empty(report.get("apply_summary"))
    return check(
        "learning_loop_probe",
        "盘后学习影响排序机制证明",
        status,
        "机制报告={}，overall={}，检查 {} 项，安全边界={}。".format(
            str(path),
            report.get("overall_status") or "--",
            len(checks),
            "ok" if safety_ready else "missing",
        ),
        [
            "eligible_official_review_count={}".format(int_number(memory_summary.get("eligible_official_review_count"))),
            "skipped_draft_review_count={}".format(int_number(memory_summary.get("skipped_draft_review_count"))),
            "applied_count={}".format(int_number(apply_summary.get("applied_count"))),
            "positive_applied_count={}".format(int_number(apply_summary.get("positive_applied_count"))),
            "negative_applied_count={}".format(int_number(apply_summary.get("negative_applied_count"))),
        ],
        "如果本检查不是 ready，运行 .\\run_learning_loop_probe.ps1 --json；这只验证机制，不替代真实盘后 AI 学习样本。",
    )


def check_activity_scenario_contract_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    report = load_json_file(postmarket_path) if target_date else {}
    contract = dict_or_empty(report.get("activity_scenario_contract"))
    targets = list_or_empty(report.get("activity_scenario_targets"))
    safety = dict_or_empty(contract.get("safety_boundary"))
    policy = dict_or_empty(contract.get("evidence_claim_policy"))
    scope = dict_or_empty(contract.get("target_scope"))
    required_fields = contract.get("target_required_fields") if isinstance(contract.get("target_required_fields"), list) else []
    target_complete_count = 0
    first_missing = ""
    for item in targets:
        if not isinstance(item, dict):
            continue
        missing = [field for field in required_fields if field not in item or item.get(field) in (None, "")]
        if not missing:
            target_complete_count += 1
        elif not first_missing:
            first_missing = "{} missing {}".format(item.get("code") or "--", ",".join(missing))

    contract_ready = activity_scenario_contract_ok(contract)
    targets_ready = bool(targets) and target_complete_count == len(targets)
    status = "ready" if report and contract_ready and targets_ready else "warning"
    if not report:
        status = "missing"
    return check(
        "activity_scenario_contract_package",
        "Postmarket activity-scenario evidence contract",
        status,
        "target_date={}; postmarket={}; contract={}; targets={}; complete_targets={}; codes={}.".format(
            target_date or "--",
            "available" if bool(report) else "missing",
            contract.get("version") or "--",
            len(targets),
            target_complete_count,
            scope.get("code_count") if "code_count" in scope else "--",
        ),
        [
            "required_contract_version={}".format(ACTIVITY_SCENARIO_CONTRACT_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "contract_ready={}".format(contract_ready),
            "targets_ready={}".format(targets_ready),
            "first_missing={}".format(first_missing or "none"),
            "same_day_claim_required={}".format(policy.get("same_day_snapshot_or_date_matched_archive_required_for_activity_claim") if contract else "--"),
            "missing_activity_is_not_no_activity={}".format(policy.get("missing_activity_is_not_no_activity") if contract else "--"),
            "status_file_diagnostic_only={}".format(policy.get("status_file_is_diagnostic_only") if contract else "--"),
            "connection_probe_diagnostic_only={}".format(policy.get("connection_probe_is_diagnostic_only") if contract else "--"),
            "manual_review_only={}".format(safety.get("manual_review_only") if contract else "--"),
            "broker_action_allowed={}".format(safety.get("broker_action_allowed") if contract else "--"),
            "order_or_cancel_allowed={}".format(safety.get("order_or_cancel_allowed") if contract else "--"),
        ],
        "Regenerate the target-date postmarket draft after activity-scenario contract changes; true activity claims still require same-day or date-matched read-only evidence.",
    )


def check_evidence_learning_attribution_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    report = dict_or_empty(postmarket.get("evidence_learning_attribution"))
    summary = dict_or_empty(report.get("summary"))
    safety = dict_or_empty(report.get("safety_boundary"))
    targets = list_or_empty(report.get("targets"))
    md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    markdown_visible = file_contains_text(md_path, "Evidence Learning Attribution Targets") if postmarket else False
    ok = evidence_learning_attribution_ok(report)
    target_count = int_number(summary.get("attribution_target_count"))
    scenario_count = int_number(summary.get("scenario_target_count"))
    family_count = int_number(summary.get("family_status_target_count"))
    pairwise_count = int_number(summary.get("pairwise_matrix_target_count"))
    target_rows_ready = bool(target_count and target_count == scenario_count and family_count == scenario_count and pairwise_count == scenario_count)
    status = "ready" if postmarket and ok and target_rows_ready and markdown_visible else "warning"
    if not postmarket:
        status = "missing"
    return check(
        "evidence_learning_attribution_package",
        "Postmarket evidence-learning attribution package",
        status,
        "target_date={} attribution={} targets={} family_rows={} pairwise_rows={} markdown_visible={}.".format(
            target_date or "--",
            report.get("version") or "missing",
            target_count,
            family_count,
            pairwise_count,
            markdown_visible,
        ),
        [
            "required_version={}".format(EVIDENCE_LEARNING_ATTRIBUTION_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "markdown_path={}".format(str(md_path) if target_date else "--"),
            "postmarket_exists={}".format(bool(postmarket)),
            "contract_ready={}".format(ok),
            "target_rows_ready={}".format(target_rows_ready),
            "attribution_field={}".format(report.get("attribution_field") or "--"),
            "scenario_target_count={}".format(scenario_count if "scenario_target_count" in summary else "--"),
            "attribution_target_count={}".format(target_count if "attribution_target_count" in summary else "--"),
            "family_status_target_count={}".format(family_count if "family_status_target_count" in summary else "--"),
            "pairwise_matrix_target_count={}".format(pairwise_count if "pairwise_matrix_target_count" in summary else "--"),
            "missing_activity_target_count={}".format(summary.get("missing_activity_target_count") if "missing_activity_target_count" in summary else "--"),
            "target_with_intraday_trigger_context_count={}".format(summary.get("target_with_intraday_trigger_context_count") if "target_with_intraday_trigger_context_count" in summary else "--"),
            "target_with_activity_context_count={}".format(summary.get("target_with_activity_context_count") if "target_with_activity_context_count" in summary else "--"),
            "target_row_count={}".format(len(targets)),
            "manual_review_only={}".format(safety.get("manual_review_only") if report else "--"),
            "broker_action_allowed={}".format(safety.get("broker_action_allowed") if report else "--"),
            "order_or_cancel_allowed={}".format(safety.get("order_or_cancel_allowed") if report else "--"),
            "price_trigger_is_not_trade_activity={}".format(safety.get("price_trigger_is_not_trade_activity") if report else "--"),
            "missing_activity_is_not_no_activity={}".format(safety.get("missing_activity_is_not_no_activity") if report else "--"),
        ],
        "Regenerate the target-date postmarket draft/readiness so AI receives family-level and pairwise attribution tasks before official learning memory is written.",
    )


def check_intraday_trigger_evidence_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    evidence = dict_or_empty(postmarket.get("intraday_trigger_evidence"))
    summary = dict_or_empty(evidence.get("summary"))
    policy = dict_or_empty(evidence.get("policy"))
    safety = dict_or_empty(evidence.get("safety_boundary"))
    rows = list_or_empty(evidence.get("rows"))
    postmarket_due = postmarket_due_for_target(target_date)
    md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    markdown_visible = file_contains_text(md_path, "Intraday Price Trigger Evidence") if postmarket else not postmarket_due
    ok = intraday_trigger_evidence_ok(evidence)
    if ok and markdown_visible:
        status = "ready"
    elif evidence:
        status = "warning"
    else:
        status = "missing" if postmarket_due else "warning"
    return check(
        "intraday_trigger_evidence_package",
        "盘后日内价格触发证据包",
        status,
        "target_date={} evidence={} rows={} triggered={} near={} missing_market_data={} markdown_visible={}.".format(
            target_date or "--",
            evidence.get("version") or "missing",
            len(rows),
            summary.get("triggered_count") if "triggered_count" in summary else "--",
            summary.get("near_miss_count") if "near_miss_count" in summary else "--",
            summary.get("market_data_missing_target_count") if "market_data_missing_target_count" in summary else "--",
            markdown_visible,
        ),
        [
            "required_version={}".format(INTRADAY_TRIGGER_EVIDENCE_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(bool(postmarket)),
            "postmarket_due={}".format(postmarket_due),
            "markdown_path={}".format(str(md_path) if target_date else "--"),
            "markdown_visible={}".format(markdown_visible),
            "scenario_targets={}".format(summary.get("scenario_target_count") if "scenario_target_count" in summary else "--"),
            "exact_market_data_codes={}".format(summary.get("exact_market_data_code_count") if "exact_market_data_code_count" in summary else "--"),
            "latest_available_trade_date={}".format(summary.get("latest_available_trade_date") or "--"),
            "triggered_count={}".format(summary.get("triggered_count") if "triggered_count" in summary else "--"),
            "near_miss_count={}".format(summary.get("near_miss_count") if "near_miss_count" in summary else "--"),
            "not_triggered_count={}".format(summary.get("not_triggered_count") if "not_triggered_count" in summary else "--"),
            "market_data_missing_target_count={}".format(summary.get("market_data_missing_target_count") if "market_data_missing_target_count" in summary else "--"),
            "event_covered_target_count={}".format(summary.get("event_covered_target_count") if "event_covered_target_count" in summary else "--"),
            "price_trigger_is_not_trade_activity={}".format(policy.get("price_trigger_is_not_trade_activity") if policy else "--"),
            "market_data_missing_is_not_not_triggered={}".format(policy.get("market_data_missing_is_not_not_triggered") if policy else "--"),
            "exact_target_date_bar_required={}".format(policy.get("exact_target_date_bar_required_for_trigger_claim") if policy else "--"),
            "does_not_query_qmt={}".format(safety.get("does_not_query_qmt") if safety else "--"),
            "does_not_read_orders={}".format(safety.get("does_not_read_orders") if safety else "--"),
            "does_not_read_trades={}".format(safety.get("does_not_read_trades") if safety else "--"),
        ],
        "Refresh the target-date postmarket draft so AI can compare price-trigger evidence against activity evidence; price triggers are not orders or trades.",
    )


def check_inferred_activity_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    report = dict_or_empty(postmarket.get("inferred_activity"))
    summary = dict_or_empty(report.get("summary"))
    policy = dict_or_empty(report.get("policy"))
    safety = dict_or_empty(report.get("safety_boundary"))
    rows = list_or_empty(report.get("rows"))
    postmarket_due = postmarket_due_for_target(target_date)
    md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    markdown_visible = file_contains_text(md_path, "Inferred Activity Base Loop") if postmarket else not postmarket_due
    ok = inferred_activity_ok(report)
    if ok and markdown_visible:
        status = "ready"
    elif report:
        status = "warning"
    else:
        status = "missing" if postmarket_due else "warning"
    return check(
        "inferred_activity_package",
        "Postmarket inferred activity base loop",
        status,
        "target_date={} inferred_activity={} rows={} unknown={} actual_trade_records={} markdown_visible={}.".format(
            target_date or "--",
            report.get("version") or "missing",
            len(rows),
            summary.get("unknown_count") if "unknown_count" in summary else "--",
            summary.get("actual_trade_record_count") if "actual_trade_record_count" in summary else "--",
            markdown_visible,
        ),
        [
            "required_version={}".format(INFERRED_ACTIVITY_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(bool(postmarket)),
            "postmarket_due={}".format(postmarket_due),
            "markdown_path={}".format(str(md_path) if target_date else "--"),
            "markdown_visible={}".format(markdown_visible),
            "base_loop_ready={}".format(summary.get("base_loop_ready") if "base_loop_ready" in summary else "--"),
            "row_count={}".format(summary.get("row_count") if "row_count" in summary else "--"),
            "postmarket_snapshot_quality={}".format(summary.get("postmarket_holdings_snapshot_quality") or "--"),
            "direct_activity_required_for_base_loop={}".format(summary.get("direct_activity_required_for_base_loop") if "direct_activity_required_for_base_loop" in summary else "--"),
            "enhanced_direct_activity_available={}".format(summary.get("enhanced_direct_activity_available") if "enhanced_direct_activity_available" in summary else "--"),
            "inference_is_not_actual_trade_record={}".format(policy.get("inference_is_not_actual_trade_record") if policy else "--"),
            "direct_activity_not_required_for_base_loop={}".format(policy.get("direct_activity_not_required_for_base_loop") if policy else "--"),
            "direct_activity_only_enhances_calibration={}".format(policy.get("direct_activity_only_enhances_calibration") if policy else "--"),
            "bad_or_empty_snapshot_not_liquidation={}".format(policy.get("bad_or_empty_holdings_snapshot_is_not_full_liquidation") if policy else "--"),
            "does_not_query_qmt={}".format(safety.get("does_not_query_qmt") if safety else "--"),
            "does_not_create_orders={}".format(safety.get("does_not_create_orders") if safety else "--"),
            "does_not_cancel_orders={}".format(safety.get("does_not_cancel_orders") if safety else "--"),
        ],
        "Regenerate the target-date postmarket draft/readiness so the base loop shows explicit inferred activity; direct QMT activity can calibrate it later but must not block base review.",
    )


def check_inference_learning_bridge_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    postmarket = load_json_file(postmarket_path) if target_date else {}
    report = dict_or_empty(postmarket.get("inference_learning_bridge"))
    summary = dict_or_empty(report.get("summary"))
    safety = dict_or_empty(report.get("safety_boundary"))
    rows = list_or_empty(report.get("rows"))
    postmarket_due = postmarket_due_for_target(target_date)
    md_path = postmarket_path.with_suffix(".md") if target_date else Path("")
    markdown_visible = file_contains_text(md_path, "Inference Learning Bridge") if postmarket else not postmarket_due
    ok = inference_learning_bridge_ok(report)
    if ok and markdown_visible:
        status = "ready"
    elif report:
        status = "warning"
    else:
        status = "missing" if postmarket_due else "warning"
    return check(
        "inference_learning_bridge_package",
        "Postmarket inference-to-learning bridge",
        status,
        "target_date={} bridge={} rows={} covered={} actual_trade_records={} markdown_visible={}.".format(
            target_date or "--",
            report.get("version") or "missing",
            len(rows),
            summary.get("inference_covered_target_count") if "inference_covered_target_count" in summary else "--",
            summary.get("actual_trade_record_count") if "actual_trade_record_count" in summary else "--",
            markdown_visible,
        ),
        [
            "required_version={}".format(INFERENCE_LEARNING_BRIDGE_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "postmarket_exists={}".format(bool(postmarket)),
            "postmarket_due={}".format(postmarket_due),
            "markdown_path={}".format(str(md_path) if target_date else "--"),
            "markdown_visible={}".format(markdown_visible),
            "scenario_target_count={}".format(summary.get("scenario_target_count") if "scenario_target_count" in summary else "--"),
            "bridge_row_count={}".format(summary.get("bridge_row_count") if "bridge_row_count" in summary else "--"),
            "inference_covered_target_count={}".format(summary.get("inference_covered_target_count") if "inference_covered_target_count" in summary else "--"),
            "explicit_not_actual_trade_target_count={}".format(summary.get("explicit_not_actual_trade_target_count") if "explicit_not_actual_trade_target_count" in summary else "--"),
            "actual_trade_record_count={}".format(summary.get("actual_trade_record_count") if "actual_trade_record_count" in summary else "--"),
            "unknown_inference_target_count={}".format(summary.get("unknown_inference_target_count") if "unknown_inference_target_count" in summary else "--"),
            "low_confidence_target_count={}".format(summary.get("low_confidence_target_count") if "low_confidence_target_count" in summary else "--"),
            "missing_activity_target_count={}".format(summary.get("missing_activity_target_count") if "missing_activity_target_count" in summary else "--"),
            "family_status_target_count={}".format(summary.get("family_status_target_count") if "family_status_target_count" in summary else "--"),
            "pairwise_matrix_target_count={}".format(summary.get("pairwise_matrix_target_count") if "pairwise_matrix_target_count" in summary else "--"),
            "manual_review_only={}".format(safety.get("manual_review_only") if report else "--"),
            "broker_action_allowed={}".format(safety.get("broker_action_allowed") if report else "--"),
            "order_or_cancel_allowed={}".format(safety.get("order_or_cancel_allowed") if report else "--"),
            "inference_is_not_actual_trade_record={}".format(safety.get("inference_is_not_actual_trade_record") if report else "--"),
            "direct_activity_required_for_base_loop={}".format(safety.get("direct_activity_required_for_base_loop") if report else "--"),
        ],
        "Regenerate the target-date postmarket draft/readiness so every inferred activity row is tied back to the exact premarket scenario and evidence chain before AI learning.",
    )


def check_activity_scenario_evidence_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    report = load_json_file(postmarket_path) if target_date else {}
    evidence = dict_or_empty(report.get("activity_scenario_evidence"))
    summary = dict_or_empty(evidence.get("summary"))
    rows = list_or_empty(evidence.get("rows"))
    safety = dict_or_empty(evidence.get("safety_boundary"))
    policy = dict_or_empty(evidence.get("policy"))
    ok = activity_scenario_evidence_ok(evidence)
    status = "ready" if report and ok else "warning"
    if not report:
        status = "missing"
    return check(
        "activity_scenario_evidence_package",
        "Postmarket activity-scenario evidence results",
        status,
        "target_date={}; postmarket={}; evidence={}; rows={}; missing_targets={}; matched_direction={}.".format(
            target_date or "--",
            "available" if bool(report) else "missing",
            evidence.get("version") or "--",
            len(rows),
            summary.get("missing_activity_target_count") if "missing_activity_target_count" in summary else "--",
            summary.get("matched_direction_activity_count") if "matched_direction_activity_count" in summary else "--",
        ),
        [
            "required_evidence_version={}".format(ACTIVITY_SCENARIO_EVIDENCE_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "evidence_ready={}".format(ok),
            "scenario_target_count={}".format(summary.get("scenario_target_count") if "scenario_target_count" in summary else "--"),
            "code_count={}".format(summary.get("code_count") if "code_count" in summary else "--"),
            "covered_no_relevant_activity_count={}".format(summary.get("covered_no_relevant_activity_count") if "covered_no_relevant_activity_count" in summary else "--"),
            "historical_only_target_count={}".format(summary.get("historical_only_target_count") if "historical_only_target_count" in summary else "--"),
            "same_day_or_date_matched_required={}".format(policy.get("same_day_or_date_matched_required_for_activity_claim") if evidence else "--"),
            "missing_activity_is_not_no_activity={}".format(policy.get("missing_activity_is_not_no_activity") if evidence else "--"),
            "does_not_query_qmt={}".format(safety.get("does_not_query_qmt") if evidence else "--"),
            "does_not_create_orders={}".format(safety.get("does_not_create_orders") if evidence else "--"),
            "does_not_cancel_orders={}".format(safety.get("does_not_cancel_orders") if evidence else "--"),
        ],
        "Regenerate the target-date postmarket draft after activity-scenario evidence changes; missing rows remain gaps until real same-day/date-matched activity evidence exists.",
    )


def check_learning_rank_contract_package(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    premarket_data = dict_or_empty(premarket)
    frozen = dict_or_empty(premarket_data.get("frozen_holding_plan"))
    target_date = str(premarket_data.get("target_premarket_date") or frozen.get("target_date") or "")
    postmarket_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date) if target_date else Path("")
    report = load_json_file(postmarket_path) if target_date else {}
    contract = dict_or_empty(report.get("learning_rank_contract"))
    targets = list_or_empty(report.get("learning_rank_signal_targets"))
    safety = dict_or_empty(contract.get("safety_boundary"))
    scope = dict_or_empty(contract.get("target_scope"))
    status = "ready" if report and learning_rank_contract_ok(contract) and len(targets) > 0 else "warning"
    if not report:
        status = "missing"
    source = dict_or_empty(contract.get("official_source_requirements"))
    return check(
        "learning_rank_contract_package",
        "ç›˜åŽå­¦ä¹ æŽ’åºå¥‘çº¦",
        status,
        "ç›®æ ‡æ—¥ {}ï¼›postmarket={}ï¼›contract={}ï¼›signal_targets={}ï¼›codes={}ã€‚".format(
            target_date or "--",
            "available" if bool(report) else "missing",
            contract.get("version") or "--",
            len(targets),
            scope.get("code_count") if "code_count" in scope else "--",
        ),
        [
            "required_contract_version={}".format(LEARNING_RANK_CONTRACT_VERSION),
            "postmarket_path={}".format(str(postmarket_path) if target_date else "--"),
            "contract_ready={}".format(learning_rank_contract_ok(contract)),
            "signal_field={}".format(contract.get("signal_field") or "--"),
            "signal_targets={}".format(len(targets)),
            "source_official_review_required={}".format(source.get("official_review_required") if contract else "--"),
            "source_ai_status_required={}".format(source.get("ai_review_status_required") if contract else "--"),
            "raw_text_fallback_only={}".format(source.get("raw_text_classification_is_fallback_only") if contract else "--"),
            "manual_review_only={}".format(safety.get("manual_review_only") if contract else "--"),
            "broker_action_allowed={}".format(safety.get("broker_action_allowed") if contract else "--"),
            "order_or_cancel_allowed={}".format(safety.get("order_or_cancel_allowed") if contract else "--"),
        ],
        "Regenerate the target-date postmarket draft after learning-rank contract changes; this contract prepares the official AI review to emit structured learning signals, but does not replace a real official sample.",
    )


def check_analysis_context_split(context):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    daily = dict_or_empty(context.get("daily_plan"))
    recommended = len(list_or_empty(daily.get("recommended_items")))
    extended = len(list_or_empty(daily.get("extended_review_items")))
    boundary = bool(daily.get("boundary_note"))
    status = "ready" if recommended > 0 and boundary else "missing"
    return check(
        "analysis_context_split",
        "复制给 AI/人工的上下文分层",
        status,
        "recommended_items={}，extended_review_items={}，boundary_note={}。".format(recommended, extended, boundary),
        [
            "daily_plan_available={}".format(bool(daily)),
        ],
        "手工讨论只把 recommended_items 当作推荐持仓面，extended 只作复核上下文。",
    )


def check_holdings_context(holdings):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    position_count = int_number(holdings.get("position_count"))
    live = dict_or_empty(holdings.get("live_refresh"))
    live_status = str(live.get("status") or "")
    asset = holdings.get("asset", {}) if isinstance(holdings.get("asset"), dict) else {}
    total_asset = int_number(asset.get("total_asset"))
    cash = int_number(asset.get("cash"))
    market_value = int_number(asset.get("market_value"))
    snapshot_quality = str(holdings.get("snapshot_quality") or "")
    snapshot_status = str(holdings.get("status") or "")
    snapshot_available = bool(holdings.get("snapshot_available") or holdings.get("available"))
    snapshot_fresh = bool(holdings.get("snapshot_fresh") or holdings.get("freshness_status") == "fresh")
    live_running = live_status in ("running", "ok", "ready")
    invalid_empty_snapshot = snapshot_quality == "invalid_or_empty" or snapshot_status == "invalid_empty_snapshot"
    reference_available = bool(holdings.get("latest_valid_reference_snapshot_available"))
    reference_date = str(holdings.get("latest_valid_reference_snapshot_date") or "")
    reference_age_days = holdings.get("latest_valid_reference_snapshot_age_days")
    reference_position_count = int_number(holdings.get("latest_valid_reference_snapshot_position_count"))
    reference_cash = holdings.get("latest_valid_reference_snapshot_cash")
    reference_total_asset = holdings.get("latest_valid_reference_snapshot_total_asset")
    reference_usable = bool(holdings.get("latest_valid_reference_snapshot_usable_for_constraints"))
    reference_policy = str(holdings.get("latest_valid_reference_snapshot_policy") or "")
    has_position_or_cash_constraints = position_count > 0 or total_asset > 0 or cash > 0 or market_value > 0
    status = "ready" if has_position_or_cash_constraints and (live_running or snapshot_available) else "warning"
    if invalid_empty_snapshot or not has_position_or_cash_constraints:
        status = "missing"
    elif not snapshot_fresh and not live_running:
        status = "warning"
    return check(
        "holdings_context",
        "持仓/现金基础约束",
        status,
        "持仓 {}，live_refresh={}，现金 {}，总资产 {}，快照质量 {}，reference_snapshot {} / positions {} / usable {}。".format(
            position_count,
            live_status or "--",
            asset.get("cash"),
            asset.get("total_asset"),
            snapshot_quality or snapshot_status or "--",
            reference_date or "--",
            reference_position_count,
            reference_usable,
        ),
        [
            "snapshot_available={}".format(snapshot_available),
            "snapshot_fresh={}".format(snapshot_fresh),
            "snapshot_status={}".format(snapshot_status or "--"),
            "snapshot_quality={}".format(snapshot_quality or "--"),
            "invalid_empty_snapshot={}".format(invalid_empty_snapshot),
            "positive_position_count={}".format(holdings.get("positive_position_count") if "positive_position_count" in holdings else "--"),
            "positive_asset={}".format(holdings.get("positive_asset") if "positive_asset" in holdings else "--"),
            "last_error={}".format(live.get("last_error") or "--"),
            "market_value={}".format(asset.get("market_value")),
            "position_market_value_sum={}".format(asset.get("position_market_value_sum")),
            "market_value_derived_from_positions={}".format(bool(asset.get("market_value_derived_from_positions"))),
            "total_asset_derived_from_positions={}".format(bool(asset.get("total_asset_derived_from_positions"))),
            "latest_valid_reference_snapshot_available={}".format(reference_available),
            "latest_valid_reference_snapshot_date={}".format(reference_date or "--"),
            "latest_valid_reference_snapshot_age_days={}".format(reference_age_days if reference_age_days is not None else "--"),
            "latest_valid_reference_snapshot_position_count={}".format(reference_position_count),
            "latest_valid_reference_snapshot_cash={}".format(reference_cash if reference_cash is not None else "--"),
            "latest_valid_reference_snapshot_total_asset={}".format(reference_total_asset if reference_total_asset is not None else "--"),
            "latest_valid_reference_snapshot_usable_for_constraints={}".format(reference_usable),
            "latest_valid_reference_snapshot_policy={}".format(reference_policy or "--"),
        ],
        "持仓和现金只作为约束与复核输入，不是交易执行接口；最近有效归档快照只能作背景参考，不能替代今日 QMT 现金/可卖约束。",
    )


def check(key, label, status, detail, evidence, action):
    # type: (str, str, str, str, List[str], str) -> Dict[str, Any]
    return {
        "key": key,
        "label": label,
        "status": status,
        "status_label": status_label(status),
        "detail": detail,
        "evidence": [str(item) for item in evidence if str(item or "").strip()],
        "next_action": action,
    }


def count_statuses(checks):
    # type: (List[Dict[str, Any]]) -> Dict[str, int]
    result = {"ready": 0, "warning": 0, "missing": 0}
    for item in checks:
        status = str(item.get("status") or "missing")
        result[status] = int(result.get(status) or 0) + 1
    return result


def status_label(status):
    # type: (str) -> str
    if status == "ready":
        return "已覆盖"
    if status == "warning":
        return "需复核"
    return "缺口"


def print_text(output):
    # type: (Dict[str, Any]) -> None
    print("AShare Copilot 决策链路审计")
    print("生成时间：{}（{}）".format(output.get("generated_at"), output.get("time_zone_label")))
    print("总体：{} / ready {} / warning {} / missing {}".format(
        output.get("overall_label"),
        output.get("status_counts", {}).get("ready", 0),
        output.get("status_counts", {}).get("warning", 0),
        output.get("status_counts", {}).get("missing", 0),
    ))
    runtime = dict_or_empty(output.get("runtime"))
    print("看板：{} / {} / 自选 {} / 事件 {}".format(
        runtime.get("mode") or "--",
        runtime.get("status") or "--",
        runtime.get("stock_count") or 0,
        runtime.get("event_count") or 0,
    ))
    print()
    for index, item in enumerate(list_or_empty(output.get("checks")), 1):
        print("{}. [{}] {} - {}".format(index, str(item.get("status") or "").upper(), item.get("label"), item.get("status_label")))
        print("   {}".format(item.get("detail") or "--"))
        for evidence in list_or_empty(item.get("evidence"))[:5]:
            print("   - {}".format(evidence))
        if item.get("next_action"):
            print("   下一步：{}".format(item.get("next_action")))
    print()
    print("安全说明：{}".format(output.get("disclaimer")))


def compact_runtime(state):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "mode": state.get("mode"),
        "status": state.get("status"),
        "status_message": state.get("status_message"),
        "stock_count": len(list_or_empty(state.get("stocks"))),
        "event_count": len(list_or_empty(state.get("events"))),
        "server_time": state.get("server_time"),
    }


def find_check(checks, key):
    # type: (List[Any], str) -> Dict[str, Any]
    for item in checks:
        if isinstance(item, dict) and item.get("key") == key:
            return item
    return {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def short(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    limit = int(limit or 160)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def load_json_file(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def sha256_file(path):
    # type: (Path) -> str
    target = Path(path)
    digest = hashlib.sha256()
    try:
        with target.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except Exception:
        return ""
    return digest.hexdigest()


def load_yaml_file(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def collect_activity_archive_dates(directory):
    # type: (Any) -> List[str]
    target = Path(directory)
    if not target.exists() or not target.is_dir():
        return []
    dates = set()
    for path in target.glob("*.yaml"):
        data = load_yaml_file(path)
        candidate_values = [
            data.get("snapshot_date"),
            data.get("date"),
            data.get("trading_date"),
            data.get("generated_at"),
            data.get("timestamp"),
        ]
        meta = dict_or_empty(data.get("metadata"))
        candidate_values.extend([
            meta.get("snapshot_date"),
            meta.get("date"),
            meta.get("trading_date"),
            meta.get("generated_at"),
            meta.get("timestamp"),
        ])
        for value in candidate_values:
            date_text = extract_date_prefix(value)
            if date_text:
                dates.add(date_text)
                break
    return sorted(dates)


def extract_date_prefix(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
        return text[:10]
    if len(text) >= 8 and text[:8].isdigit():
        return "{}-{}-{}".format(text[:4], text[4:6], text[6:8])
    return ""


def read_text_file(path):
    # type: (Any) -> str
    target = Path(path)
    if not target.exists() or not target.is_file():
        return ""
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def file_contains_text(path, needle):
    # type: (Any, str) -> bool
    target = Path(path)
    if not target.exists() or not target.is_file():
        return False
    try:
        return str(needle or "") in target.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return False


def pairwise_markdown_visible(path):
    # type: (Any) -> bool
    text = read_text_file(path)
    if not text:
        return False
    markers = (
        "互证矩阵",
        "交叉验证状态",
        "跨证据对照",
        "pairwise rows",
        "pairwise support",
        "Decision basis chain",
        "pairwise_cross_evidence_matrix",
    )
    return any(marker in text for marker in markers)


def contains_mojibake_marker(text):
    # type: (Any) -> bool
    value = str(text or "")
    markers = ("æ", "å", "ç", "è", "ã", "ï¼", "â€")
    return any(marker in value for marker in markers)


def file_has_mojibake_marker(path):
    # type: (Any) -> bool
    return contains_mojibake_marker(read_text_file(path))


def format_categories(values):
    # type: (Any) -> str
    if not isinstance(values, list):
        return "--"
    result = []
    for value in values:
        text = str(value or "").strip()
        if text:
            result.append(text)
        if len(result) >= 8:
            break
    return ",".join(result) or "--"


def queue_policy_flag(expansion, key):
    # type: (Any, str) -> Any
    data = expansion if isinstance(expansion, dict) else {}
    policy = data.get("queue_policy") if isinstance(data.get("queue_policy"), dict) else {}
    return policy.get(key)


def safety_flag(expansion, key):
    # type: (Any, str) -> Any
    data = expansion if isinstance(expansion, dict) else {}
    safety = data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {}
    return safety.get(key)


if __name__ == "__main__":
    sys.exit(main())
