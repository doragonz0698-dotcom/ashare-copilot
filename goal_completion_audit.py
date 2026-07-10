import argparse
import json
import sys
import urllib.error

from decision_chain_audit import (
    DEFAULT_BASE_URL,
    build_output as build_decision_chain_output,
    fetch_payloads as fetch_decision_chain_payloads,
)
from analysis.objective_evidence import (
    build_objective_evidence_contract,
    build_objective_evidence_matrix,
)
from goal_audit import (
    build_json_output as build_goal_output,
    fetch_audit_payloads as fetch_goal_payloads,
)
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


STATUS_PRIORITY = {
    "ready": 0,
    "warning": 1,
    "missing": 2,
}

EXTRA_CONTEXT_CHECK_LABELS = {
    "liquidity_volume_gap": "流动性/量能/缺口确认",
    "valuation_earnings_sensitivity": "估值/业绩敏感性",
    "related_index_etf": "相关指数/ETF 对照",
    "sector_crowding_rotation": "行业拥挤度/轮动",
    "policy_fx_commodity": "政策/汇率/商品敏感性",
    "event_realization_risk": "事件兑现风险",
}


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    try:
        payloads = fetch_inputs(args)
    except RuntimeError as exc:
        error = {
            "ok": False,
            "generated_at": china_now_text(),
            "time_zone_label": CHINA_TIME_LABEL,
            "error": str(exc),
        }
        if args.json:
            print(json.dumps(error, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print("AShare Copilot 总目标完成度审计")
            print("生成时间：{}（{}）".format(error.get("generated_at"), CHINA_TIME_LABEL))
            print("无法读取本地证据：{}".format(exc))
            print("可改用：.\\run_goal_completion_audit.ps1 --direct")
        return 2

    output = build_completion_output(payloads)
    render_output = build_summary_output(output) if args.summary else output
    if args.json:
        print(json.dumps(render_output, ensure_ascii=False, indent=2, sort_keys=True))
    elif args.summary:
        print_summary(output)
    else:
        print_text(output)
    if args.strict and output.get("overall_status") != "ready":
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 总目标完成度只读审计")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0, help="HTTP 看板接口超时秒数")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--strict", action="store_true", help="只要有 warning/missing 就返回非 0")
    parser.add_argument("--summary", action="store_true", help="只输出 warning/missing 的简短摘要")
    parser.add_argument("--direct", action="store_true", default=True, help="直接读取本地文件和 helper，不要求网页看板运行")
    parser.add_argument("--http", action="store_true", help="从已经运行的网页看板 HTTP 接口读取")
    parser.add_argument("--deep-research", "--deep", dest="deep_research", action="store_true", help="为顶层目标审计补充较慢的历史覆盖详情")
    return parser.parse_args()


def fetch_inputs(args):
    # type: (argparse.Namespace) -> dict
    direct = not bool(args.http)
    if direct:
        from local_dashboard_payloads import build_direct_dashboard_payloads

        decision_payloads = build_direct_dashboard_payloads()
        goal_payloads = fetch_goal_payloads(
            args.base_url,
            args.timeout,
            args.deep_research,
            direct=True,
        )
        source = {
            "type": "direct_local_completion_audit",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "queries_broker_account": False,
            "calls_ai": False,
            "broker_action": False,
        }
    else:
        decision_payloads = fetch_decision_chain_payloads(args.base_url, args.timeout)
        goal_payloads = fetch_goal_payloads(
            args.base_url,
            args.timeout,
            args.deep_research,
            direct=False,
        )
        source = {
            "type": "http_dashboard_completion_audit",
            "base_url": args.base_url,
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "queries_broker_account": False,
            "calls_ai": False,
            "broker_action": False,
        }
    return {
        "decision_payloads": decision_payloads,
        "goal_payloads": goal_payloads,
        "source": source,
    }


def build_completion_output(payloads):
    # type: (dict) -> dict
    decision_payloads = payloads.get("decision_payloads") or {}
    goal_payloads = payloads.get("goal_payloads") or {}
    decision = build_decision_chain_output(decision_payloads)
    if (payloads.get("source") or {}).get("type") == "direct_local_completion_audit":
        decision.setdefault("runtime", {})["audit_source"] = "direct_local_payloads"
    goal = build_goal_output(goal_payloads)
    checks = build_completion_checks(decision, goal, decision_payloads, goal_payloads)
    status_counts = count_statuses(checks)
    daily_plan = decision_payloads.get("daily_plan") if isinstance(decision_payloads.get("daily_plan"), dict) else {}
    daily_summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    overall_status = "ready"
    if status_counts.get("missing", 0):
        overall_status = "missing"
    elif status_counts.get("warning", 0):
        overall_status = "warning"
    return {
        "ok": True,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall_status": overall_status,
        "overall_label": status_label(overall_status),
        "status_counts": status_counts,
        "completion_checks": checks,
        "objective_evidence_contract": build_objective_evidence_contract("goal_completion_audit", daily_summary),
        "objective_evidence_matrix": build_objective_evidence_matrix(checks),
        "upstream": {
            "goal": {
                "status": (goal.get("overall") or {}).get("status"),
                "ready_count": (goal.get("overall") or {}).get("ready_count"),
                "warning_count": (goal.get("overall") or {}).get("warning_count"),
                "missing_count": (goal.get("overall") or {}).get("missing_count"),
            },
            "decision_chain": {
                "status": decision.get("overall_status"),
                "ready_count": (decision.get("status_counts") or {}).get("ready"),
                "warning_count": (decision.get("status_counts") or {}).get("warning"),
                "missing_count": (decision.get("status_counts") or {}).get("missing"),
            },
        },
        "source": payloads.get("source") or {},
        "disclaimer": "只读总目标完成度审计；不启动交易、不查询密码、不调用 OpenAI、不发送原始 tick、不写 QMT、不生成任何交易指令。",
    }


def classify_completion_blocker(item):
    # type: (dict) -> dict
    key = str(item.get("key") or "")
    text_parts = [
        key,
        str(item.get("label") or ""),
        str(item.get("detail") or ""),
        str(item.get("next_action") or ""),
    ]
    text_parts.extend(str(value) for value in (item.get("evidence") or []))
    text = " ".join(text_parts)
    if key == "historical_activity_coverage":
        return {
            "blocker_type": "historical_activity_archive_window",
            "blocker_label": "历史活动样本积累",
            "blocker_owner": "成功的每日只读活动归档或券商确认历史回填",
            "can_code_complete_now": False,
            "blocking_reason": "当前真实归档窗口不足，必须通过后续交易日成功只读归档或官方回填积累。",
        }
    if key == "current_activity_evidence" or "blocked_by_account_activity_service" in text:
        return {
            "blocker_type": "qmt_broker_activity_channel",
            "blocker_label": "QMT/券商只读活动通道",
            "blocker_owner": "QMT/券商权限、登录模式或本地账户活动服务",
            "can_code_complete_now": False,
            "blocking_reason": "需要真实只读委托/成交通道或确认过的本地导出/归档；代码不能伪造为已完成。",
        }
    if key == "postmarket_review_memory" or "15:30" in text:
        return {
            "blocker_type": "postmarket_time_gate",
            "blocker_label": "盘后学习时间窗口",
            "blocker_owner": "北京时间 15:30 后的严格 AI 盘后复盘/写记忆流程",
            "can_code_complete_now": False,
            "blocking_reason": "盘后窗口前不能把预生成草稿写入正式学习记忆。",
        }
    return {
        "blocker_type": "needs_review",
        "blocker_label": "需要复核",
        "blocker_owner": "本地证据或人工复核",
        "can_code_complete_now": True,
        "blocking_reason": str(item.get("next_action") or item.get("detail") or ""),
    }


def build_summary_output(output):
    # type: (dict) -> dict
    checks = output.get("completion_checks") or []
    open_checks = [
        item for item in checks
        if isinstance(item, dict) and item.get("status") in ("missing", "warning")
    ]
    open_checks.sort(
        key=lambda item: STATUS_PRIORITY.get(item.get("status") or "missing", 2),
        reverse=True,
    )
    open_rows = [summary_open_check(item) for item in open_checks]
    summary_status = build_completion_summary_status(output, open_rows)
    result = {
        "ok": output.get("ok"),
        "generated_at": output.get("generated_at"),
        "time_zone_label": output.get("time_zone_label"),
        "overall_status": output.get("overall_status"),
        "overall_label": output.get("overall_label"),
        "status_counts": output.get("status_counts") or {},
        "open_count": len(open_checks),
        "ready_count": (output.get("status_counts") or {}).get("ready", 0),
        "open_checks": open_rows,
        "source": output.get("source") or {},
        "disclaimer": output.get("disclaimer") or "",
    }
    result.update(summary_status)
    return result


def build_completion_summary_status(output, open_rows):
    # type: (dict, list) -> dict
    status_counts = output.get("status_counts") or {}
    missing_count = int(status_counts.get("missing") or 0)
    code_open = sum(1 for item in open_rows if item.get("can_code_complete_now") is not False)
    external_or_timing_open = sum(1 for item in open_rows if item.get("can_code_complete_now") is False)
    base_loop_usable = bool(missing_count == 0 and code_open == 0)
    if base_loop_usable:
        operator_summary = "基础闭环可用；剩余开放项属于外部服务、真实样本积累或盘后时间窗。"
    elif missing_count == 0:
        operator_summary = "基础闭环接近可用；仍有本地复核/代码项需要处理。"
    else:
        operator_summary = "仍有缺失项；不能把总目标视为完成。"
    return {
        "base_loop_usable": base_loop_usable,
        "open_code_completable_count": code_open,
        "open_external_or_timing_count": external_or_timing_open,
        "operator_summary": operator_summary,
        "completion_scope_note": "基础闭环可用不等于总目标完成；总目标仍需等待外部通道、真实样本或盘后流程补齐。",
        "dashboard_note": "该摘要只解释当前只读证据状态；不创建委托/成交证据，不调用 AI，不触发交易。",
    }


def summary_open_check(item):
    # type: (dict) -> dict
    row = {
        "key": item.get("key"),
        "label": item.get("label"),
        "status": item.get("status"),
        "status_label": item.get("status_label"),
        "detail": item.get("detail"),
        "next_action": item.get("next_action"),
        "evidence": (item.get("evidence") or [])[:6],
    }
    row.update(classify_completion_blocker(item))
    return row


def build_completion_checks(decision, goal, decision_payloads, goal_payloads):
    # type: (dict, dict, dict, dict) -> list
    return [
        check_selected_holding_plan_boundary(decision, goal),
        check_multi_evidence_basis(decision, goal),
        check_formal_ai_artifacts(decision, decision_payloads),
        check_premarket_freeze_and_brief(decision, goal),
        check_today_open_base_loop(decision, decision_payloads),
        check_official_plan_stability(decision),
        check_realtime_quote_monitoring(decision, goal),
        check_holdings_and_cash_constraints(decision, goal),
        check_current_activity_evidence(decision, goal),
        check_historical_activity_coverage(decision),
        check_postmarket_review_memory(decision, goal),
        check_learning_affects_future_ranking(decision, goal),
        check_secret_and_ai_package_safety(decision),
        check_read_only_execution_safety(),
    ]


def check_selected_holding_plan_boundary(decision, goal):
    # type: (dict, dict) -> dict
    upstream = [
        decision_check(decision, "recommendation_boundary"),
        decision_check(decision, "holding_recommendation_contract"),
    ]
    status = worst_statuses([item_status(item) for item in upstream])
    background = [goal_item(goal, "holding_plan")]
    return completion_check(
        "selected_holding_plan_boundary",
        "小组合推荐边界",
        status,
        "推荐持仓必须独立于观察池数量，推荐买入股数只允许出现在每日少数席位。",
        evidence_from(upstream + background, [
            "decision:recommendation_boundary",
            "decision:holding_recommendation_contract",
        ]),
        "继续把观察池当样本池；只把推荐持仓组当作买入分配表。正式账户计划状态由盘前冻结和持仓质量卡片单独判断。",
    )


def check_multi_evidence_basis(decision, goal):
    # type: (dict, dict) -> dict
    critical = [
        decision_check(decision, "decision_review_contract"),
        decision_check(decision, "decision_basis_contract"),
        decision_check(decision, "basis_priority"),
        decision_check(decision, "point_basis"),
        decision_check(decision, "point_evidence_adjustment"),
    ]
    supporting = [
        decision_check(decision, "source_coverage"),
        decision_check(decision, "cross_evidence"),
        decision_check(decision, "cross_evidence_review_queue"),
    ]
    status = worst_statuses([item_status(item) for item in critical + supporting])
    background = [goal_item(goal, "decision_basis")]
    return completion_check(
        "multi_evidence_basis",
        "多证据互证依据",
        status,
        "系统必须覆盖持仓/现金、历史盘面、行业大盘、国际新闻、公司事件、交易记忆/活动等证据族，且把冲突和缺口显式留给 AI/人工复核。",
        evidence_from(critical + supporting + background, [
            "decision:review_contract",
            "decision:basis_contract",
            "decision:basis_priority",
            "decision:point_basis",
            "decision:point_evidence_adjustment",
            "decision:source_coverage",
            "decision:cross_evidence",
            "decision:cross_evidence_review_queue",
        ]),
        "盘前报告和持仓计划必须继续带这些互证依据；活动和学习缺口由独立卡片跟踪，不能被隐藏或当成支持。",
    )


def check_formal_ai_artifacts(decision, decision_payloads):
    # type: (dict, dict) -> dict
    ai_gate = decision_check(decision, "ai_gate")
    ai_readiness = decision_check(decision, "ai_readiness")
    review_contract = decision_check(decision, "decision_review_contract")
    objective_contract = decision_check(decision, "objective_evidence_contract_package")
    historical_contract_package = decision_check(decision, "historical_activity_contract_package")
    holding_snapshot_quality_package = decision_check(decision, "holding_snapshot_quality_package")
    cross_evidence_review_queue_package = decision_check(decision, "cross_evidence_review_queue_package")
    ai_context_queue = decision_check(decision, "ai_context_expansion_queue_package")
    premarket = decision_payloads.get("premarket") or {}
    brief = premarket.get("brief") if isinstance(premarket.get("brief"), dict) else {}
    frozen = premarket.get("frozen_holding_plan") if isinstance(premarket.get("frozen_holding_plan"), dict) else {}
    brief_count = int_number(brief.get("ai_quality_gate_extra_context_check_count"))
    frozen_count = int_number(frozen.get("ai_quality_gate_extra_context_check_count"))
    brief_min = int_number(brief.get("ai_quality_gate_extra_context_check_min_required"))
    frozen_min = int_number(frozen.get("ai_quality_gate_extra_context_check_min_required"))
    expected_min = max(2, brief_min, frozen_min)
    brief_categories = string_list(brief.get("ai_quality_gate_matched_extra_context_checks"))
    frozen_categories = string_list(frozen.get("ai_quality_gate_matched_extra_context_checks"))
    brief_category_ready = len(brief_categories) >= expected_min
    frozen_category_ready = len(frozen_categories) >= expected_min
    brief_structured_count = int_number(brief.get("ai_quality_gate_structured_context_expansion_count"))
    frozen_structured_count = int_number(frozen.get("ai_quality_gate_structured_context_expansion_count"))
    brief_structured_min = max(2, int_number(brief.get("ai_quality_gate_structured_context_expansion_min_required")))
    frozen_structured_min = max(2, int_number(frozen.get("ai_quality_gate_structured_context_expansion_min_required")))
    brief_structured_ready = bool(brief.get("ai_quality_gate_structured_context_expansion")) and brief_structured_count >= brief_structured_min
    frozen_structured_ready = bool(frozen.get("ai_quality_gate_structured_context_expansion")) and frozen_structured_count >= frozen_structured_min
    counts_ready = (
        brief_count >= expected_min
        and frozen_count >= expected_min
        and brief_category_ready
        and frozen_category_ready
        and brief_structured_ready
        and frozen_structured_ready
    )
    status = worst_statuses([
        item_status(ai_gate),
        item_status(ai_readiness),
        item_status(review_contract),
        item_status(objective_contract),
        item_status(historical_contract_package),
        item_status(holding_snapshot_quality_package),
        item_status(cross_evidence_review_queue_package),
        item_status(ai_context_queue),
    ])
    if status == "ready" and not counts_ready:
        status = "missing"
    return completion_check(
        "formal_ai_artifacts",
        "正式 AI 复核与举一反三门槛",
        status,
        "盘前简报和冻结持仓计划必须都通过 AI，且每个正式 AI 输出至少命中两个具体额外对照类别，并给出结构化主动补充对照。",
        evidence_from([ai_gate, ai_readiness, review_contract, objective_contract, historical_contract_package, holding_snapshot_quality_package, cross_evidence_review_queue_package, ai_context_queue], [
            "decision:ai_gate",
            "decision:ai_readiness",
            "decision:review_contract",
            "decision:objective_evidence_contract_package",
            "decision:historical_activity_contract_package",
            "decision:holding_snapshot_quality_package",
            "decision:cross_evidence_review_queue_package",
            "decision:ai_context_expansion_queue_package",
        ]) + [
            "brief_extra_context_count={}".format(brief_count),
            "frozen_plan_extra_context_count={}".format(frozen_count),
            "brief_extra_context_categories={}".format(format_extra_context_categories(brief_categories)),
            "frozen_plan_extra_context_categories={}".format(format_extra_context_categories(frozen_categories)),
            "extra_context_categories_visible={}".format(brief_category_ready and frozen_category_ready),
            "brief_structured_context_expansion_count={}".format(brief_structured_count),
            "frozen_structured_context_expansion_count={}".format(frozen_structured_count),
            "brief_structured_context_expansion_ready={}".format(brief_structured_ready),
            "frozen_structured_context_expansion_ready={}".format(frozen_structured_ready),
            "min_required={}".format(expected_min),
        ],
        "只有 compact-package AI 复核通过并满足本地质量门槛后，正式工件才可作为人工参考。",
    )


def check_premarket_freeze_and_brief(decision, goal):
    # type: (dict, dict) -> dict
    upstream = [
        decision_check(decision, "premarket_freeze"),
        decision_check(decision, "ai_gate"),
        goal_item(goal, "premarket"),
        decision_check(decision, "scenario_contract_package"),
    ]
    status = worst_statuses([
        item_status(upstream[0]),
        item_status(upstream[1]),
        item_status(upstream[3]),
    ])
    premarket_status = item_status(upstream[2])
    if status == "ready" and premarket_status == "missing":
        status = "warning"
    if status == "ready" and premarket_status == "warning":
        next_action = "冻结计划、AI 复核和情景合同已就绪；外部线索或活动校准黄灯由独立检查项继续跟踪。"
    else:
        next_action = "下一交易日开盘前仍需按 08:30 盘前流程刷新候选、外部线索、情景合同和 AI 复核简报。"
    return completion_check(
        "premarket_freeze_and_brief",
        "盘前冻结计划与简报",
        status,
        "正式计划应在目标交易日前冻结并生成 AI 复核简报；盘前报告必须带买入/补仓、止盈/T、风控和等待情景合同；盘中实时表只能做对照和提醒。",
        evidence_from(upstream, [
            "decision:premarket_freeze",
            "decision:ai_gate",
            "goal:premarket",
            "decision:scenario_contract_package",
        ]),
        next_action,
    )


def check_today_open_base_loop(decision, decision_payloads):
    # type: (dict, dict) -> dict
    premarket = decision_payloads.get("premarket") or {}
    brief = premarket.get("brief") if isinstance(premarket.get("brief"), dict) else {}
    frozen = premarket.get("frozen_holding_plan") if isinstance(premarket.get("frozen_holding_plan"), dict) else {}
    target_date = str(premarket.get("target_premarket_date") or frozen.get("target_date") or brief.get("target_premarket_date") or "")
    quote = decision_check(decision, "qmt_runtime_diagnostic")
    review_contract = decision_check(decision, "decision_review_contract")
    basis_contract = decision_check(decision, "decision_basis_contract")
    basis_priority = decision_check(decision, "basis_priority")
    chain = decision_check(decision, "decision_basis_chain")
    point_basis = decision_check(decision, "point_basis")
    scenario = decision_check(decision, "scenario_contract_package")
    inferred = decision_check(decision, "inferred_activity_package")
    bridge = decision_check(decision, "inference_learning_bridge_package")
    postmarket_contract = decision_check(decision, "postmarket_official_learning_contract")
    opening_handoff = decision_check(decision, "preopen_opening_handoff_contract")
    quote_ready = item_status(quote) == "ready"
    local_ai_ready = (
        str(frozen.get("ai_status") or "") == "ok"
        and str(brief.get("ai_status") or "") == "ok"
        and int_number(frozen.get("item_count")) > 0
        and int_number(frozen.get("scenario_count")) > 0
    )
    proof_statuses = [
        item_status(review_contract),
        item_status(basis_contract),
        item_status(basis_priority),
        item_status(chain),
        item_status(point_basis),
        item_status(scenario),
        item_status(inferred),
        item_status(bridge),
        item_status(postmarket_contract),
        item_status(opening_handoff),
    ]
    proof_ready = all(status == "ready" for status in proof_statuses)
    official_account_ready = bool(frozen.get("official_manual_reference") and brief.get("official_brief"))
    status = "ready" if (quote_ready and local_ai_ready and proof_ready) else "missing"
    if status == "missing" and (quote_ready or local_ai_ready):
        status = "warning"
    return completion_check(
        "today_open_base_loop",
        "今日开盘前基础闭环",
        status,
        "基础闭环只证明今天开盘前可以用 AI 本地参考、QMT 行情、多证据点位和盘后推断复盘包进行人工看盘；它不是正式账户计划。",
        [
            "target_date={}".format(target_date or "--"),
            "base_loop_ready={}".format(status == "ready"),
            "quote_status={}".format(item_status(quote)),
            "local_reference_ai_ready={}".format(local_ai_ready),
            "frozen_ai_status={}".format(frozen.get("ai_status") or "--"),
            "premarket_brief_ai_status={}".format(brief.get("ai_status") or "--"),
            "holding_plan_rows={}".format(int_number(frozen.get("item_count"))),
            "scenario_count={}".format(int_number(frozen.get("scenario_count"))),
            "official_account_plan={}".format(official_account_ready),
            "frozen_effective_official={}".format(bool(frozen.get("official_manual_reference"))),
            "brief_effective_official={}".format(bool(brief.get("official_brief"))),
            "activity_must_be_inference_until_calibrated=True",
        ] + evidence_from(
            [review_contract, basis_contract, basis_priority, chain, point_basis, scenario, inferred, bridge, postmarket_contract, opening_handoff],
            [
                "decision:review_contract",
                "decision:basis_contract",
                "decision:basis_priority",
                "decision:decision_basis_chain",
                "decision:point_basis",
                "decision:scenario_contract_package",
                "decision:inferred_activity_package",
                "decision:inference_learning_bridge_package",
                "decision:postmarket_official_learning_contract",
                "decision:preopen_opening_handoff_contract",
            ],
        ),
        "开盘前可用这个基础闭环；正式账户计划仍需同日持仓/现金/可卖质量通过后再刷新。",
    )


def check_official_plan_stability(decision):
    # type: (dict) -> dict
    upstream = [
        decision_check(decision, "premarket_freeze"),
        decision_check(decision, "official_plan_overwrite_protection"),
    ]
    status = worst_statuses([item_status(item) for item in upstream])
    return completion_check(
        "official_plan_stability",
        "正式盘前计划稳定性",
        status,
        "AI 复核过的目标日正式持仓计划应该成为固定早盘参考，不能被盘中、诊断或非 AI 本地草稿默认覆盖。",
        evidence_from(upstream, [
            "decision:premarket_freeze",
            "decision:official_plan_overwrite_protection",
        ]),
        "正常刷新走 strict AI 官方路径；非 AI 草稿只能写到 .draft 文件，不能替换正式早盘计划。",
    )


def check_realtime_quote_monitoring(decision, goal):
    # type: (dict, dict) -> dict
    item = goal_item(goal, "realtime")
    runtime = decision_check(decision, "qmt_runtime_diagnostic")
    status = item_status(item)
    runtime_status = item_status(runtime)
    if runtime_status == "ready":
        status = "ready"
        item["detail"] = "QMT runtime diagnostic proves the local quote path is usable through snapshot/subscription evidence; direct goal payload does not start a quote subscriber."
    elif status == "missing" and runtime_status == "warning":
        status = "warning"
    return completion_check(
        "realtime_quote_monitoring",
        "真实行情监控",
        status,
        item.get("detail") or "需要 QMT 行情或可用快照覆盖观察池。",
        evidence_from([item, runtime], ["goal:realtime", "decision:qmt_runtime_diagnostic"]),
        "开着 QMT 和网页看板时用 HTTP 审计复查；direct 模式不会启动行情订阅。若 runtime 诊断只是 warning，等待交易时段或快照恢复后再确认实时 tick。",
    )


def check_holdings_and_cash_constraints(decision, goal):
    # type: (dict, dict) -> dict
    upstream = [
        decision_check(decision, "holdings_context"),
        goal_item(goal, "holdings"),
    ]
    status = worst_statuses([item_status(item) for item in upstream])
    return completion_check(
        "holdings_cash_constraints",
        "持仓/现金/可卖约束",
        status,
        "持仓快照和可卖数量只作为分析约束；总持仓不得被当作今日全部可卖。",
        evidence_from(upstream, [
            "decision:holdings_context",
            "goal:holdings",
        ]),
        "刷新持仓快照后再复查可卖数量和仓位建议。",
    )


def check_current_activity_evidence(decision, goal):
    # type: (dict, dict) -> dict
    recovery = decision_check(decision, "activity_recovery_plan")
    recovery_text = " ".join(
        [str(recovery.get("detail") or "")]
        + [str(item) for item in (recovery.get("evidence") or [])]
    )
    recovery_summary = []
    if recovery:
        recovery_summary.append("activity_recovery_gate status={} label={}".format(
            recovery.get("status") or "--",
            recovery.get("status_label") or "--",
        ))
        if recovery.get("detail"):
            recovery_summary.append("activity_recovery_gate detail={}".format(short(recovery.get("detail"), 260)))
        for text in recovery.get("evidence") or []:
            if any(token in str(text) for token in [
                "status=",
                "ready_to_probe=",
                "component_hint=",
                "minibroker",
                "58600",
                "current_day_snapshot",
                "historical_days",
            ]):
                recovery_summary.append("activity_recovery_gate evidence={}".format(short(text, 220)))
            if len(recovery_summary) >= 6:
                break
    upstream = [
        decision_check(decision, "inferred_activity_package"),
        decision_check(decision, "activity_evidence"),
        goal_item(goal, "activity_evidence"),
        decision_check(decision, "activity_evidence_report_package"),
        decision_check(decision, "activity_failure_diagnostic"),
        recovery,
        decision_check(decision, "daily_activity_archive_plan"),
    ]
    inferred_status = item_status(upstream[0])
    direct_status = worst_statuses([item_status(upstream[1]), item_status(upstream[2])])
    if inferred_status == "ready" and direct_status != "ready":
        status = "warning"
    else:
        status = inferred_status
    next_action = "Use inferred_activity for the base postmarket loop; when QMT account activity is ready, use confirmed read-only export/archive only to calibrate it."
    if "blocked_by_account_activity_service" in recovery_text or "ready_to_probe=False" in recovery_text:
        next_action = "当前只读委托/成交通道被 QMT 账户活动服务、登录模式或权限阻塞；不要重复长探测。继续使用明确标注的 inferred_activity 做基础复盘，等 QMT/券商只读活动通道可用后，再用确认过的只读导出/归档做校准。"
    return completion_check(
        "current_activity_evidence",
        "Current-day activity base inference / enhanced read-only calibration",
        status,
        "Base loop uses explicit inferred_activity from frozen plan, intraday triggers, and postmarket holdings/cash/available/cost changes; real current-day activity snapshots or date-matched archives are enhanced calibration only.",
        recovery_summary + evidence_from(upstream, [
            "decision:inferred_activity_package",
            "decision:activity_evidence",
            "goal:activity_evidence",
            "decision:activity_evidence_report_package",
            "decision:activity_failure_diagnostic",
            "decision:activity_recovery_plan",
            "decision:daily_activity_archive_plan",
        ]),
        next_action,
    )


def check_historical_activity_coverage(decision):
    # type: (dict) -> dict
    item = decision_check(decision, "historical_activity_coverage")
    recovery = decision_check(decision, "activity_recovery_plan")
    archive_plan = decision_check(decision, "daily_activity_archive_plan")
    direct_status = item_status(item)
    status = "ready" if direct_status == "ready" else "warning"
    item_text = " ".join([str(item.get("detail") or "")] + [str(evidence) for evidence in (item.get("evidence") or [])])
    recovery_text = " ".join([str(recovery.get("detail") or "")] + [str(evidence) for evidence in (recovery.get("evidence") or [])])
    next_action = "Keep accumulating real read-only activity archives when available; use them to calibrate, not to block the base loop."
    if "blocked_by_account_activity_service" in recovery_text:
        next_action = "历史委托/成交归档只能来自成功的只读活动通道或券商确认的历史回填 API；当前账户活动服务仍阻塞，不能靠代码补齐。先保留 1/20 的真实归档窗口，后续每个交易日成功只读快照后再累计到 20/20。"
    elif "distinct_archive_days=1" in item_text or "1/20" in item_text:
        next_action = "继续累计真实只读活动归档，直到覆盖窗口达到要求；缺失天数是校准样本不足，不是没有委托/成交的证明，也不阻塞基础推断复盘。"
    return completion_check(
        "historical_activity_coverage",
        "Historical activity enhanced calibration samples",
        status,
        "Historical order/trade archives improve calibration, but the base loop may still use explicit inferred_activity. Missing archives remain an evidence gap, not proof of no activity.",
        evidence_from([item, recovery, archive_plan], [
            "decision:historical_activity_coverage",
            "decision:activity_recovery_plan",
            "decision:daily_activity_archive_plan",
        ]),
        next_action,
    )


def check_postmarket_review_memory(decision, goal):
    # type: (dict, dict) -> dict
    official_contract = decision_check(decision, "postmarket_official_learning_contract")
    ai_package_evidence = []
    for evidence in official_contract.get("evidence") or []:
        if str(evidence).startswith("ai_package_"):
            ai_package_evidence.append("official_learning_contract {}".format(short(evidence, 220)))
    upstream = [
        decision_check(decision, "postmarket_learning"),
        decision_check(decision, "postmarket_learning_readiness"),
        goal_item(goal, "postmarket_learning"),
        decision_check(decision, "scenario_contract_package"),
        decision_check(decision, "formal_evidence_priority_package"),
        decision_check(decision, "decision_lineage_package"),
        decision_check(decision, "postmarket_wrapper_safety"),
        official_contract,
        decision_check(decision, "inferred_activity_package"),
        decision_check(decision, "activity_scenario_contract_package"),
        decision_check(decision, "activity_scenario_evidence_package"),
        decision_check(decision, "ai_context_expansion_queue_package"),
    ]
    status = worst_statuses([
        item_status(upstream[0]),
        item_status(upstream[2]),
        item_status(upstream[3]),
        item_status(upstream[4]),
        item_status(upstream[5]),
        item_status(upstream[6]),
        item_status(upstream[7]),
        item_status(upstream[8]),
        item_status(upstream[9]),
        item_status(upstream[10]),
        item_status(upstream[11]),
    ])
    readiness_text = " ".join(
        [str(upstream[1].get("detail") or ""), str(upstream[2].get("detail") or ""), str(upstream[2].get("status_label") or "")]
        + [str(evidence) for evidence in (upstream[1].get("evidence") or [])]
    )
    next_action = "目标交易日收盘后运行严格 postmarket review，确认其对照盘前形成脉络，并仅在 AI ok 时写入记忆。"
    if "not_due_before_postmarket_window" in readiness_text or "未到盘后" in readiness_text:
        next_action = "当前尚未到北京时间 15:30 盘后学习窗口；不要把预生成草稿写入记忆。收盘并到达窗口后，再运行严格 AI 盘后复盘/写记忆路径。"
    return completion_check(
        "postmarket_review_memory",
        "盘后 AI 复盘写入记忆",
        status,
        "盘后复盘必须对照盘前形成脉络、目标日情景合同、盘中结果，并仅在 AI 复核通过后写入正式学习样本；草稿不能算完成。",
        ai_package_evidence + evidence_from(upstream, [
            "decision:postmarket_learning",
            "decision:postmarket_learning_readiness",
            "goal:postmarket_learning",
            "decision:scenario_contract_package",
            "decision:formal_evidence_priority_package",
            "decision:decision_lineage_package",
            "decision:postmarket_wrapper_safety",
            "decision:postmarket_official_learning_contract",
            "decision:inferred_activity_package",
            "decision:activity_scenario_contract_package",
            "decision:activity_scenario_evidence_package",
            "decision:ai_context_expansion_queue_package",
        ]),
        next_action,
    )


def check_learning_affects_future_ranking(decision, goal):
    # type: (dict, dict) -> dict
    postmarket = decision_check(decision, "postmarket_learning")
    contract = decision_check(decision, "learning_rank_contract_package")
    probe = decision_check(decision, "learning_loop_probe")
    basis = goal_item(goal, "decision_basis")
    learning_summary = [
        "official_learning_sample_status={}".format(item_status(postmarket)),
        "learning_rank_contract_status={}".format(item_status(contract)),
        "learning_mechanism_probe_status={}".format(item_status(probe)),
    ]
    if probe.get("detail"):
        learning_summary.append("learning_mechanism_probe detail={}".format(short(probe.get("detail"), 260)))
    for text in probe.get("evidence") or []:
        if any(token in str(text) for token in [
            "eligible_official_review_count",
            "skipped_draft_review_count",
            "applied_count",
            "positive_applied_count",
            "negative_applied_count",
        ]):
            learning_summary.append("learning_mechanism_probe evidence={}".format(short(text, 220)))
    if postmarket.get("detail"):
        learning_summary.append("official_learning_sample detail={}".format(short(postmarket.get("detail"), 260)))
    status = worst_statuses([
        item_status(postmarket),
        item_status(contract),
        item_status(probe),
    ])
    return completion_check(
        "learning_affects_future_ranking",
        "学习样本影响后续排序",
        status,
        "只有正式 AI 复盘样本才允许通过可见的 memory_rank_adjustment 影响后续推荐排序。",
        learning_summary + evidence_from([postmarket, contract, probe, basis], [
            "decision:postmarket_learning",
            "decision:learning_rank_contract_package",
            "decision:learning_loop_probe",
            "goal:decision_basis",
        ]),
        "先生成至少一个 AI 通过的目标日复盘样本，再验证后续排序是否显示记忆修正。",
    )


def check_secret_and_ai_package_safety(decision):
    # type: (dict) -> dict
    ai_readiness = decision_check(decision, "ai_readiness")
    status = item_status(ai_readiness)
    evidence_text = " ".join([str(value) for value in (ai_readiness.get("evidence") or [])])
    safety_ready = (
        "api_key_value_returned=False" in evidence_text
        and "raw_tick_streams_allowed=False" in evidence_text
        and "credentials_allowed=False" in evidence_text
        and "compact_packages_only=True" in evidence_text
    )
    if status == "ready" and not safety_ready:
        status = "missing"
    return completion_check(
        "secret_and_ai_package_safety",
        "密钥与 AI 输入边界",
        status,
        "AI 只接收 compact 事件/决策包；密钥、原始 tick、凭据和完整账号信息不得进入输出或请求。",
        evidence_from([ai_readiness], ["decision:ai_readiness"]),
        "继续只通过安全 compact-package 路径调用 OpenAI，不再打开或打印 .env。",
    )


def check_read_only_execution_safety():
    # type: () -> dict
    hits = scan_for_blocked_execution_names()
    status = "ready" if not hits else "missing"
    evidence = ["blocked_name_hits={}".format(len(hits))]
    evidence.extend(hits[:8])
    return completion_check(
        "read_only_execution_safety",
        "只读无交易执行边界",
        status,
        "项目第一阶段不得包含真实下单、撤单、埋单、文件单或交易封装入口。",
        evidence,
        "如果出现命中，先删除/重命名任何真实交易入口，再继续行情和分析功能。",
    )


def scan_for_blocked_execution_names():
    # type: () -> list
    from pathlib import Path

    root = Path(__file__).resolve().parent
    blocked = [
        "".join(("order", "_stock")),
        "".join(("cancel", "_order", "_stock")),
        "".join(("place", "_order")),
        "".join(("pass", "order")),
    ]
    suffixes = set([".py", ".ps1", ".js"])
    skipped_dirs = set([".git", ".deps", "__pycache__", "tmp"])
    hits = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        parts = set(path.relative_to(root).parts)
        if parts.intersection(skipped_dirs):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        lowered = text.lower()
        for name in blocked:
            if name in lowered:
                hits.append("{}:{}".format(path.relative_to(root), name))
    return hits


def completion_check(key, label, status, detail, evidence, next_action):
    # type: (str, str, str, str, list, str) -> dict
    status = status if status in STATUS_PRIORITY else "missing"
    return {
        "key": key,
        "label": label,
        "status": status,
        "status_label": status_label(status),
        "detail": detail,
        "evidence": [str(item) for item in evidence if item is not None and str(item) != ""],
        "next_action": next_action,
    }


def decision_check(decision, key):
    # type: (dict, str) -> dict
    for item in decision.get("checks") or []:
        if isinstance(item, dict) and item.get("key") == key:
            return item
    return {}


def goal_item(goal, key):
    # type: (dict, str) -> dict
    for item in goal.get("items") or []:
        if isinstance(item, dict) and item.get("key") == key:
            return item
    return {}


def item_status(item):
    # type: (dict) -> str
    return str((item or {}).get("status") or "missing")


def worst_statuses(statuses):
    # type: (list) -> str
    worst = "ready"
    for status in statuses:
        if STATUS_PRIORITY.get(status, 2) > STATUS_PRIORITY.get(worst, 0):
            worst = status
    return worst


def evidence_from(items, labels):
    # type: (list, list) -> list
    result = []
    for index, item in enumerate(items):
        label = labels[index] if index < len(labels) else "source"
        if not isinstance(item, dict) or not item:
            result.append("{}=missing".format(label))
            continue
        result.append("{} status={} label={}".format(
            label,
            item.get("status") or "--",
            item.get("status_label") or "--",
        ))
        detail = str(item.get("detail") or "")
        if detail:
            result.append("{} detail={}".format(label, short(detail, 180)))
        for evidence in (item.get("evidence") or [])[:3]:
            result.append("{} evidence={}".format(label, short(evidence, 180)))
    return result


def count_statuses(checks):
    # type: (list) -> dict
    counts = {"ready": 0, "warning": 0, "missing": 0}
    for item in checks:
        status = item.get("status") if isinstance(item, dict) else "missing"
        counts[status if status in counts else "missing"] += 1
    return counts


def status_label(status):
    # type: (str) -> str
    if status == "ready":
        return "已完成"
    if status == "warning":
        return "需复核"
    return "缺口"


def print_text(output):
    # type: (dict) -> None
    print("AShare Copilot 总目标完成度审计")
    print("生成时间：{}（{}）".format(output.get("generated_at"), output.get("time_zone_label")))
    print("总体：{} / ready {} / warning {} / missing {}".format(
        output.get("overall_label"),
        (output.get("status_counts") or {}).get("ready", 0),
        (output.get("status_counts") or {}).get("warning", 0),
        (output.get("status_counts") or {}).get("missing", 0),
    ))
    upstream = output.get("upstream") or {}
    print("上游：goal={}，decision_chain={}".format(
        (upstream.get("goal") or {}).get("status") or "--",
        (upstream.get("decision_chain") or {}).get("status") or "--",
    ))
    print()
    for index, item in enumerate(output.get("completion_checks") or [], 1):
        print("{}. [{}] {} - {}".format(
            index,
            str(item.get("status") or "").upper(),
            item.get("label") or item.get("key") or "--",
            item.get("status_label") or "--",
        ))
        print("   {}".format(item.get("detail") or "--"))
        for evidence in (item.get("evidence") or [])[:6]:
            print("   - {}".format(evidence))
        if item.get("next_action"):
            print("   下一步：{}".format(item.get("next_action")))
    print()
    print("安全说明：{}".format(output.get("disclaimer") or "--"))


def print_summary(output):
    # type: (dict) -> None
    summary = build_summary_output(output)
    counts = summary.get("status_counts") or {}
    print("AShare Copilot 总目标完成度摘要")
    print("生成时间：{}（{}）".format(summary.get("generated_at"), summary.get("time_zone_label")))
    print("总体：{} / ready {} / warning {} / missing {}".format(
        summary.get("overall_label"),
        counts.get("ready", 0),
        counts.get("warning", 0),
        counts.get("missing", 0),
    ))
    open_checks = summary.get("open_checks") or []
    if not open_checks:
        print("未完成项：0")
        print("所有完成项已通过当前只读证据覆盖。")
    else:
        print("未完成项：{}".format(len(open_checks)))
        for index, item in enumerate(open_checks, 1):
            print()
            print("{}. [{}] {} - {}".format(
                index,
                str(item.get("status") or "").upper(),
                item.get("label") or item.get("key") or "--",
                item.get("status_label") or "--",
            ))
            print("   说明：{}".format(item.get("detail") or "--"))
            print("   下一步：{}".format(item.get("next_action") or "--"))
            evidence = item.get("evidence") or []
            if evidence:
                print("   证据：")
                for proof in evidence[:4]:
                    print("   - {}".format(proof))
    print()
    print("安全说明：{}".format(summary.get("disclaimer") or "--"))


def short(value, limit=160):
    # type: (object, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def string_list(value):
    # type: (object) -> list
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        text = str(item or "").strip()
        if text:
            result.append(text)
    return result


def format_extra_context_categories(categories):
    # type: (list) -> str
    parts = []
    for key in categories:
        label = EXTRA_CONTEXT_CHECK_LABELS.get(key, "")
        if label:
            parts.append("{}({})".format(key, label))
        else:
            parts.append(str(key))
    return ", ".join(parts) if parts else "none"


def int_number(value):
    # type: (object) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


if __name__ == "__main__":
    sys.exit(main())
