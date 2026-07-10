import argparse
import json
from datetime import datetime
from pathlib import Path

import yaml

from analysis.cross_evidence_matrix import PAIRWISE_CROSS_EVIDENCE_VERSION
from analysis.decision_basis_chain import DECISION_BASIS_CHAIN_VERSION
from analysis.holding_snapshot_quality import HOLDINGS_SNAPSHOT_QUALITY_VERSION
from decision_chain_audit import build_output as build_decision_chain_output
from goal_audit import DEFAULT_BASE_URL, fetch_audit_payloads as fetch_goal_payloads
from goal_completion_audit import build_completion_output
from local_dashboard_payloads import build_direct_dashboard_payloads
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now, china_now_text, china_today


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "preopen"
DEFAULT_HOLDING_PLAN_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_PREMARKET_DIR = PROJECT_DIR / "reports" / "premarket"
DEFAULT_POSTMARKET_DIR = PROJECT_DIR / "reports" / "postmarket"
DEFAULT_ACTIVITY_ARCHIVE_INDEX = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_DAILY_ACTIVITY_ARCHIVE_PLAN = PROJECT_DIR / "reports" / "activity_evidence" / "daily-activity-archive-plan-latest.yaml"
DEFAULT_HOLDINGS_REFRESH_STATUS = DEFAULT_OUTPUT_DIR / "holdings-refresh-latest.json"
DEFAULT_HOLDINGS_RETRY_STATUS = DEFAULT_OUTPUT_DIR / "holdings-retry-latest.json"
DEFAULT_FIXED_REFERENCE_MANIFEST_LATEST = DEFAULT_OUTPUT_DIR / "fixed-reference-manifest-latest.json"


def main():
    configure_output_encoding()
    args = parse_args()
    trading_date = args.date or china_today()
    report = build_preopen_report(trading_date)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    date_json = output_dir / "{}-control.json".format(trading_date)
    date_md = output_dir / "{}-control.md".format(trading_date)
    latest_json = output_dir / "preopen-control-latest.json"
    latest_md = output_dir / "preopen-control-latest.md"

    json_text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    markdown = render_markdown(report)
    date_json.write_text(json_text, encoding="utf-8")
    latest_json.write_text(json_text, encoding="utf-8")
    date_md.write_text(markdown, encoding="utf-8")
    latest_md.write_text(markdown, encoding="utf-8")

    if args.json:
        print(json_text)
    else:
        print("Preopen control report written:")
        print(str(date_md))
        print(str(latest_md))
        print("Overall: {} / official account plan: {} / local reference: {}".format(
            report.get("overall_status"),
            (report.get("readiness") or {}).get("official_account_plan_status"),
            (report.get("readiness") or {}).get("schema_ready_local_reference_status"),
        ))
    if args.strict and report.get("overall_status") != "ready":
        return 1
    return 0


def parse_args():
    parser = argparse.ArgumentParser(description="Build a read-only AShare Copilot pre-open control report.")
    parser.add_argument("--date", default="", help="Trading date YYYY-MM-DD; default uses Mainland China date.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Report output directory.")
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero unless the official account plan is ready.")
    return parser.parse_args()


def build_preopen_report(trading_date):
    decision_payloads = build_direct_dashboard_payloads()
    goal_payloads = fetch_goal_payloads(DEFAULT_BASE_URL, 12.0, False, direct=True)
    decision = build_decision_chain_output(decision_payloads)
    decision.setdefault("runtime", {})["audit_source"] = "direct_local_payloads"
    completion = build_completion_output({
        "decision_payloads": decision_payloads,
        "goal_payloads": goal_payloads,
        "source": {
            "type": "direct_preopen_control_report",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "queries_broker_account": False,
            "calls_ai": False,
            "broker_action": False,
        },
    })
    checks = index_by_key(completion.get("completion_checks") or [])
    decision_checks = index_by_key(decision.get("checks") or [])
    artifacts = build_artifact_status(trading_date)
    readiness = build_readiness(checks, decision_checks, artifacts)
    cards = build_cards(checks, decision_checks, artifacts, readiness)
    summary = build_summary(trading_date, readiness, artifacts)
    objective_matrix = build_objective_requirement_matrix(trading_date, readiness, artifacts)
    summary["objective_requirement_matrix"] = objective_matrix
    overall_status = readiness.get("overall_status") or "missing"
    return {
        "ok": True,
        "report_type": "preopen_control_report",
        "version": "2026-07-05-preopen-control-v2",
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "trading_date": trading_date,
        "overall_status": overall_status,
        "overall_label": status_label(overall_status),
        "summary": summary,
        "readiness": readiness,
        "cards": cards,
        "objective_requirement_matrix": objective_matrix,
        "artifact_status": artifacts,
        "upstream_status": {
            "goal_completion": {
                "overall_status": completion.get("overall_status"),
                "status_counts": completion.get("status_counts") or {},
            },
            "decision_chain": {
                "overall_status": decision.get("overall_status"),
                "status_counts": decision.get("status_counts") or {},
            },
        },
        "manual_use_policy": build_manual_use_policy(readiness),
        "next_steps": build_next_steps(readiness),
        "safety": {
            "read_only": True,
            "calls_ai": False,
            "queries_broker_account": False,
            "starts_qmt_provider": False,
            "opens_env": False,
            "writes_qmt": False,
            "broker_action": False,
            "raw_ticks_sent_to_ai": False,
            "trade_or_cancel_allowed": False,
        },
        "disclaimer": "Read-only pre-open control report. It is a status map for manual review, not a broker instruction and not a QMT order/trade record.",
    }


def build_summary(trading_date, readiness, artifacts):
    if readiness.get("can_use_as_official_current_account_plan"):
        mode = "official_current_account_plan"
        headline = "Official current-account pre-open plan is ready for manual reference."
    elif readiness.get("can_use_for_manual_preopen_review"):
        mode = "ai_reviewed_local_reference"
        headline = "AI-reviewed local reference is available for today's open; official account plan is still blocked."
    else:
        mode = "not_ready"
        headline = "Pre-open artifacts are not ready for plan review."

    blocking_gaps = []
    if readiness.get("holdings_cash_status") != "ready":
        blocking_gaps.append("current_holdings_cash_sellable_snapshot")
    if readiness.get("formal_ai_status") != "ready":
        blocking_gaps.append("official_ai_artifacts")
    if readiness.get("premarket_freeze_status") != "ready":
        blocking_gaps.append("official_premarket_freeze_and_brief")
    if readiness.get("official_plan_stability_status") != "ready":
        blocking_gaps.append("official_plan_stability")
    if readiness.get("direct_activity_evidence_status") != "ready":
        blocking_gaps.append("direct_qmt_activity_evidence_for_calibration")
    if readiness.get("direct_historical_activity_status") != "ready":
        blocking_gaps.append("historical_activity_archives_for_calibration")
    if readiness.get("postmarket_learning_status") != "ready":
        blocking_gaps.append("postmarket_official_ai_learning_memory")

    draft = artifacts.get("draft_plan") or {}
    official = artifacts.get("official_plan") or {}
    premarket_draft = artifacts.get("premarket_brief_draft") or {}
    premarket_decision_basis = artifacts.get("premarket_decision_basis_addendum") or {}
    postmarket = artifacts.get("postmarket") or {}
    holdings_refresh_attempt = artifacts.get("holdings_refresh_attempt") or {}
    holdings_retry_status = artifacts.get("holdings_retry_status") or {}
    fixed_reference_manifest = artifacts.get("fixed_reference_manifest") or {}

    today_open_delivery = build_today_open_delivery_status(trading_date, readiness, artifacts)
    opening_handoff = build_opening_handoff(
        trading_date,
        readiness,
        artifacts,
        mode,
        blocking_gaps,
        today_open_delivery,
    )

    return {
        "trading_date": trading_date,
        "preopen_deadline": "{} 09:30 {}".format(trading_date, CHINA_TIME_LABEL),
        "today_open_delivery_status": today_open_delivery,
        "opening_handoff": opening_handoff,
        "mode": mode,
        "headline": headline,
        "official_account_plan_available": bool(readiness.get("can_use_as_official_current_account_plan")),
        "manual_reference_available": bool(readiness.get("can_use_for_manual_preopen_review")),
        "official_account_plan_status": readiness.get("official_account_plan_status") or "missing",
        "schema_ready_local_reference_status": readiness.get("schema_ready_local_reference_status") or "missing",
        "quote_status": readiness.get("quote_status") or "missing",
        "holdings_cash_status": readiness.get("holdings_cash_status") or "missing",
        "latest_holdings_refresh_attempt": compact_holdings_refresh_attempt(holdings_refresh_attempt),
        "latest_holdings_retry_status": compact_effective_holdings_retry_status(
            holdings_retry_status,
            readiness,
            holdings_refresh_attempt,
            trading_date,
        ),
        "fixed_reference_manifest": compact_fixed_reference_manifest(fixed_reference_manifest),
        "multi_evidence_status": readiness.get("multi_evidence_status") or "missing",
        "activity_calibration_status": readiness.get("activity_history_status") or "missing",
        "postmarket_learning_status": readiness.get("postmarket_learning_status") or "missing",
        "postmarket_official_learning_contract_status": (readiness.get("decision_checks") or {}).get("postmarket_official_learning_contract") or "missing",
        "local_reference_files": {
            "holding_plan_draft": draft.get("path") or "",
            "premarket_brief_draft": premarket_draft.get("path") or "",
            "premarket_decision_basis_addendum": premarket_decision_basis.get("path") or "",
            "postmarket_draft": postmarket.get("path") or "",
            "fixed_reference_manifest": fixed_reference_manifest.get("path") or "",
        },
        "official_files": {
            "holding_plan": official.get("path") or "",
        },
        "local_reference_counts": {
            "holding_plan_rows": draft.get("row_count") or 0,
            "decision_basis_chain_rows": draft.get("decision_basis_chain_rows") or 0,
            "pairwise_matrix_rows": draft.get("pairwise_matrix_rows") or 0,
            "postmarket_scenario_targets": postmarket.get("scenario_target_count") or 0,
            "postmarket_inferred_activity_rows": postmarket.get("inferred_activity_rows") or 0,
            "postmarket_inference_bridge_rows": postmarket.get("inference_bridge_rows") or 0,
        },
        "blocking_gaps": blocking_gaps,
        "preopen_commands": build_preopen_commands(trading_date, readiness),
        "policy": {
            "manual_review_only_when_local_reference": mode == "ai_reviewed_local_reference",
            "official_plan_requires_current_holdings_quality": True,
            "activity_inference_is_not_trade_record": True,
            "no_broker_action": True,
        },
    }


def build_opening_handoff(trading_date, readiness, artifacts, mode, blocking_gaps, delivery):
    official_ready = bool(readiness.get("can_use_as_official_current_account_plan"))
    local_reference_ready = bool(readiness.get("can_use_for_manual_preopen_review"))
    holdings_ready = readiness.get("holdings_cash_status") == "ready"
    activity_ready = (
        readiness.get("direct_activity_evidence_status") == "ready"
        and readiness.get("direct_historical_activity_status") == "ready"
    )
    historical_sample = build_historical_activity_sample(trading_date)
    postmarket_contract_ready = (readiness.get("decision_checks") or {}).get("postmarket_official_learning_contract") == "ready"
    draft = artifacts.get("draft_plan") or {}
    premarket_draft = artifacts.get("premarket_brief_draft") or {}
    postmarket = artifacts.get("postmarket") or {}
    status = "ready" if official_ready else ("warning" if local_reference_ready else "missing")
    if official_ready:
        headline = "正式账户计划可用；仍按人工参考和只读边界执行。"
    elif local_reference_ready:
        headline = "开盘前可用 AI 本地固定参考；正式账户计划等待同日持仓/可用数量质量。"
    else:
        headline = "开盘前参考还不完整；先刷新本地参考和行情证明。"

    use_now = []
    if local_reference_ready:
        use_now.extend([
            "使用 AI 本地固定参考查看推荐持仓、买入观察、止盈/T、下行风控和情景分支。",
            "使用 QMT 行情监控和本地提醒做盘中观察，实时表只作为对照和触发记录。",
            "使用多证据卡查看每个标的的历史盘面、行业/大盘、国际/新闻、公司事件、活动/记忆缺口和 11 项互证。",
        ])
    if official_ready:
        use_now.append("正式账户计划已通过当前持仓/现金/可卖数量质量和 AI 门槛，可作为当天固定人工参考。")
    elif local_reference_ready:
        use_now.append("本地参考可以先用来人工复核，但不得称为正式账户计划。")

    before_open_steps = []
    if not holdings_ready:
        before_open_steps.append("如果 QMT 客户端已打开并登录，可手动触发只读持仓刷新；刷新失败时不阻塞本地参考。")
    if holdings_ready and not official_ready:
        before_open_steps.append("持仓质量通过后，再运行受保护的正式计划刷新，让 compact AI 包生成正式盘前计划和简报。")
    if local_reference_ready:
        before_open_steps.append("开盘前固定看本地参考，不因盘中报价波动自动改变推荐持仓。")
    before_open_steps.append("把阻塞项保留为缺口：缺持仓/可卖数量、缺委托/成交校准、缺盘后学习样本都不能当作支持理由。")

    during_session_rules = [
        "盘中只记录行情触发、提醒和观察，不生成、不预埋、不提交、不撤销任何真实订单。",
        "总持仓不能当作今日全部可卖；没有可用数量时，只能显示风险观察，不能给正式卖出股数口径。",
        "价格触发只证明触及观察线，不证明买入、卖出、成交、撤单或未操作。",
    ]
    if not activity_ready:
        during_session_rules.append("委托/成交直读未校准前，所有盘后活动结论必须写“推断”。")
    if not historical_sample.get("archive_policy_ready"):
        during_session_rules.append("历史委托/成交样本池不足时，只能作为缺口和后续校准任务，不能用来证明没有操作或已经成交。")

    post_close_steps = []
    if postmarket_contract_ready:
        post_close_steps.append("收盘后用固定盘前计划、盘中触发、盘后持仓/现金/可用数量/成本变化生成推断复盘。")
        post_close_steps.append("正式学习记忆只能由严格 AI 盘后复盘写入；草稿和推断不能伪装成真实成交记录。")
    else:
        post_close_steps.append("先补齐盘后学习包，再谈正式记忆写入。")

    gates = [
        {
            "key": "official_account_plan",
            "label": "正式账户计划",
            "status": "ready" if official_ready else "missing",
            "message": "需要同日持仓/现金/可卖数量质量和正式 AI 工件同时通过。",
        },
        {
            "key": "manual_local_reference",
            "label": "本地固定参考",
            "status": "ready" if local_reference_ready else "missing",
            "message": "可用于开盘前人工复核；不是券商指令。",
        },
        {
            "key": "activity_calibration",
            "label": "委托/成交校准",
            "status": "ready" if activity_ready else "warning",
            "message": "缺失时走推断闭环，并明确标注推断。",
        },
        {
            "key": "historical_activity_sample_pool",
            "label": "历史委托/成交样本池",
            "status": historical_sample.get("status") or "warning",
            "message": "本地归档 {}/{} 天；它是增强校准样本，不阻塞开盘前基础闭环。".format(
                historical_sample.get("distinct_archive_days") or 0,
                historical_sample.get("required_distinct_archive_days") or 20,
            ),
        },
        {
            "key": "postmarket_learning",
            "label": "盘后学习入口",
            "status": "ready" if postmarket_contract_ready else "missing",
            "message": "收盘后经 AI 复盘通过后才写正式学习样本。",
        },
    ]

    files = [
        {"label": "持仓计划本地参考", "path": draft.get("path") or ""},
        {"label": "盘前简报本地参考", "path": premarket_draft.get("path") or ""},
        {"label": "盘后复盘草稿", "path": postmarket.get("path") or ""},
    ]

    return {
        "status": status,
        "mode": mode,
        "headline": headline,
        "trading_date": trading_date,
        "deadline": "{} 09:30 {}".format(trading_date, CHINA_TIME_LABEL),
        "minutes_to_open": delivery.get("minutes_to_open") if isinstance(delivery, dict) else None,
        "use_now": use_now,
        "before_open_steps": before_open_steps,
        "during_session_rules": during_session_rules,
        "post_close_steps": post_close_steps,
        "gates": gates,
        "blocking_gaps": blocking_gaps,
        "files": [item for item in files if item.get("path")],
        "manual_only": True,
        "broker_action": False,
        "activity_inference_required": not activity_ready,
        "historical_activity_sample": historical_sample,
    }


def build_historical_activity_sample(trading_date):
    archive_index = load_yaml_file(DEFAULT_ACTIVITY_ARCHIVE_INDEX)
    daily_plan = load_yaml_file(DEFAULT_DAILY_ACTIVITY_ARCHIVE_PLAN)
    coverage = archive_index.get("coverage") if isinstance(archive_index.get("coverage"), dict) else {}
    archive_status = daily_plan.get("archive_status") if isinstance(daily_plan.get("archive_status"), dict) else {}
    commands = daily_plan.get("official_commands") if isinstance(daily_plan.get("official_commands"), dict) else {}
    archive_count = int_number(coverage.get("archive_count"))
    distinct_days = int_number(coverage.get("distinct_archive_days"))
    required_days = int_number(coverage.get("min_distinct_archive_days_required")) or int_number(archive_status.get("required_distinct_archive_days")) or 20
    policy_ready = bool(coverage.get("archive_policy_ready"))
    if policy_ready:
        status = "ready"
    elif archive_index:
        status = "warning"
    else:
        status = "missing"
    next_actions = []
    for item in daily_plan.get("next_actions") or archive_index.get("next_actions") or []:
        text = str(item or "").strip()
        if text and text not in next_actions:
            next_actions.append(text)
    return {
        "status": status,
        "target_date": trading_date,
        "archive_index_path": str(DEFAULT_ACTIVITY_ARCHIVE_INDEX),
        "daily_archive_plan_path": str(DEFAULT_DAILY_ACTIVITY_ARCHIVE_PLAN),
        "archive_count": archive_count,
        "distinct_archive_days": distinct_days,
        "required_distinct_archive_days": required_days,
        "archive_policy_ready": policy_ready,
        "code_count": int_number(coverage.get("code_count")),
        "order_count": int_number(coverage.get("order_count")),
        "trade_count": int_number(coverage.get("trade_count")),
        "latest_archive_date": coverage.get("latest_archive_date") or "",
        "target_date_already_archived": bool(archive_status.get("date_already_archived")),
        "should_execute_now": bool(daily_plan.get("should_execute_now")),
        "daily_archive_status": daily_plan.get("status") or "",
        "daily_archive_status_label": daily_plan.get("status_label") or "",
        "report_only_command": commands.get("report_only") or ".\\run_daily_activity_archive.ps1 -Date {}".format(trading_date),
        "confirmed_archive_command": commands.get("official_confirmed_archive") or ".\\run_daily_activity_archive.ps1 -Date {} -ConfirmReadAccount -AutoUserdata -QueryTimeout 60".format(trading_date),
        "next_actions": next_actions[:4],
        "non_blocking_base_loop": True,
        "missing_is_not_no_activity": True,
        "archive_index_is_not_activity_evidence": True,
        "read_only_report": True,
    }


def build_today_open_delivery_status(trading_date, readiness, artifacts):
    now = china_now()
    deadline = None
    seconds_to_open = None
    deadline_status = "unknown"
    try:
        deadline = datetime.strptime("{} 09:30:00".format(trading_date), "%Y-%m-%d %H:%M:%S")
        deadline = deadline.replace(tzinfo=now.tzinfo)
        seconds_to_open = int((deadline - now).total_seconds())
        deadline_status = "before_open" if seconds_to_open >= 0 else "after_open"
    except Exception:
        deadline = None

    quote_ready = readiness.get("quote_status") == "ready"
    local_reference_ready = bool(readiness.get("can_use_for_manual_preopen_review"))
    multi_evidence_ok = readiness.get("multi_evidence_status") in ("ready", "warning")
    postmarket_contract_ready = (readiness.get("decision_checks") or {}).get("postmarket_official_learning_contract") == "ready"
    base_loop_ready = bool(local_reference_ready and quote_ready and multi_evidence_ok)
    official_ready = bool(readiness.get("can_use_as_official_current_account_plan"))
    activity_ready = bool(
        readiness.get("direct_activity_evidence_status") == "ready"
        and readiness.get("direct_historical_activity_status") == "ready"
    )
    activity_status = "ready" if activity_ready else (readiness.get("activity_history_status") or "missing")
    draft = artifacts.get("draft_plan") or {}
    postmarket = artifacts.get("postmarket") or {}
    items = [
        {
            "key": "base_loop",
            "label": "基础闭环",
            "status": "ready" if base_loop_ready else "missing",
            "message": "AI 本地参考、QMT 行情、证据链和盘后推断复盘包可用于开盘前人工看盘。" if base_loop_ready else "本地参考、行情或证据链仍不完整，不能作为开盘前工作台。",
        },
        {
            "key": "official_account_plan",
            "label": "正式账户计划",
            "status": "ready" if official_ready else "missing",
            "message": "正式账户计划可用。" if official_ready else "仍需同日持仓、现金、可用数量质量通过后，才能刷新正式账户计划。",
        },
        {
            "key": "activity_calibration",
            "label": "委托/成交校准",
            "status": normalize_status(activity_status),
            "message": "已有只读活动证据可校准盘后结论。" if activity_ready else "作为增强校准缺口保留；盘前和盘后基础闭环继续运行，但必须写明“推断”。",
        },
        {
            "key": "postmarket_package",
            "label": "盘后学习包",
            "status": "ready" if postmarket_contract_ready else "missing",
            "message": "盘后 AI 学习输入结构已就绪，收盘后再运行正式复盘。" if postmarket_contract_ready else "盘后学习输入还不完整。",
        },
    ]
    if base_loop_ready and official_ready:
        status_level = "ready"
        headline = "今天开盘前正式账户计划和基础闭环都可用。"
    elif base_loop_ready:
        status_level = "warning"
        headline = "今天开盘前基础闭环可用；正式账户计划仍等持仓/可用数量质量。"
    else:
        status_level = "missing"
        headline = "今天开盘前基础闭环还不完整。"
    return {
        "status": status_level,
        "headline": headline,
        "trading_date": trading_date,
        "deadline": "{} 09:30 {}".format(trading_date, CHINA_TIME_LABEL),
        "deadline_status": deadline_status,
        "seconds_to_open": seconds_to_open,
        "minutes_to_open": int(seconds_to_open / 60) if seconds_to_open is not None else None,
        "generated_at": china_now_text(),
        "usable_before_open": bool(base_loop_ready),
        "official_before_open": bool(official_ready),
        "must_label_activity_as_inference": bool(readiness.get("must_label_activity_as_inference_until_direct_activity_ready")),
        "local_reference_rows": draft.get("row_count") or 0,
        "scenario_targets": postmarket.get("scenario_target_count") or 0,
        "inferred_activity_rows": postmarket.get("inferred_activity_rows") or 0,
        "items": items,
    }


def build_objective_requirement_matrix(trading_date, readiness, artifacts):
    draft = artifacts.get("draft_plan") or {}
    official = artifacts.get("official_plan") or {}
    premarket_draft = artifacts.get("premarket_brief_draft") or {}
    postmarket = artifacts.get("postmarket") or {}
    local_ai_ready = bool(draft.get("ai_status") == "ok" and premarket_draft.get("has_ai_review_ok"))
    local_schema_ready = bool(draft.get("schema_ready") and postmarket.get("schema_ready"))
    official_ready = bool(readiness.get("can_use_as_official_current_account_plan"))
    local_reference_ready = bool(readiness.get("can_use_for_manual_preopen_review"))
    direct_activity_ready = readiness.get("direct_activity_evidence_status") == "ready"
    direct_history_ready = readiness.get("direct_historical_activity_status") == "ready"
    activity_plan_ready = readiness.get("activity_recovery_status") == "ready" or readiness.get("daily_activity_archive_plan_status") == "ready"

    return [
        objective_row(
            "preopen_ai_fixed_plan",
            "盘前固定计划与盘前报告必须经 AI 复核",
            "ready" if official_ready else ("warning" if local_ai_ready and local_reference_ready else "missing"),
            "Local AI reference ok={} schema_ready={} official_account_plan={} official_ai={} premarket_freeze={} stability={}.".format(
                local_ai_ready,
                local_schema_ready,
                official_ready,
                readiness.get("formal_ai_status") or "missing",
                readiness.get("premarket_freeze_status") or "missing",
                readiness.get("official_plan_stability_status") or "missing",
            ),
            "当前可作为本地人工参考；正式账户版仍要同日持仓/现金/可卖质量通过后再刷新官方 AI 产物。" if not official_ready else "正式盘前账户计划可用。",
            blocks_preopen_official=not official_ready,
            blocks_full_goal=not official_ready,
        ),
        objective_row(
            "multi_evidence_priority",
            "选股、买入/止盈/止损点位必须多证据互证，不只看盘面或现价",
            readiness.get("multi_evidence_status"),
            "Decision chain rows {}/{}; pairwise rows {}/{}; required chain {}; required pairwise {}; point basis via decision audit status is embedded in status cards.".format(
                draft.get("decision_basis_chain_rows") or 0,
                draft.get("row_count") or 0,
                draft.get("pairwise_matrix_rows") or 0,
                draft.get("row_count") or 0,
                readiness.get("decision_chain_required_version") or DECISION_BASIS_CHAIN_VERSION,
                readiness.get("pairwise_required_version") or PAIRWISE_CROSS_EVIDENCE_VERSION,
            ),
            "保留缺口和冲突给 AI/人工复核；价格距离不能单独作为支持依据。",
            blocks_preopen_official=False,
            blocks_full_goal=readiness.get("multi_evidence_status") != "ready",
        ),
        objective_row(
            "small_recommended_holding_plan",
            "自选/候选只是样本池，推荐持仓必须是每日小组合并有减法",
            readiness.get("recommendation_boundary_status"),
            "Local reference rows {}; recommendation boundary status {}; official account plan {}.".format(
                draft.get("row_count") or 0,
                readiness.get("recommendation_boundary_status") or "missing",
                official_ready,
            ),
            "推荐持仓才生成买入股数；观察池和扩展复核不自动变成仓位。",
            blocks_preopen_official=False,
            blocks_full_goal=readiness.get("recommendation_boundary_status") != "ready",
        ),
        objective_row(
            "current_holdings_cash_sellable",
            "仓位建议、卖出/风控股数必须受当前持仓、现金、可卖数量约束",
            readiness.get("holdings_cash_status"),
            "holdings_cash_status={}; official_plan_quality={}; draft_holdings_quality={}.".format(
                readiness.get("holdings_cash_status") or "missing",
                official.get("holdings_quality") or "--",
                draft.get("holdings_quality") or "--",
            ),
            "运行带确认的只读持仓刷新；不要把总持仓当作今日可卖数量。",
            blocks_preopen_official=readiness.get("holdings_cash_status") != "ready",
            blocks_full_goal=readiness.get("holdings_cash_status") != "ready",
        ),
        objective_row(
            "qmt_quote_monitoring",
            "盘中行情监控必须接入真实 QMT 行情",
            readiness.get("quote_status"),
            "quote_status={}; local dashboard can still display latest stored control report without querying accounts.".format(readiness.get("quote_status") or "missing"),
            "开盘后保持 QMT 客户端打开；行情证明和账户活动证明分开看。",
            blocks_preopen_official=False,
            blocks_full_goal=readiness.get("quote_status") != "ready",
        ),
        objective_row(
            "historical_entrust_activity_enhancement",
            "历史委托/委托状态/成交记录应作为增强校准，但不能阻塞基础闭环",
            "ready" if direct_activity_ready and direct_history_ready else ("warning" if activity_plan_ready else "missing"),
            "direct_activity={}; direct_historical={}; activity_history_status={}; direct_activity_only_enhances_base_loop={}.".format(
                readiness.get("direct_activity_evidence_status") or "missing",
                readiness.get("direct_historical_activity_status") or "missing",
                readiness.get("activity_history_status") or "missing",
                readiness.get("direct_activity_only_enhances_base_loop"),
            ),
            "继续用推断闭环；等 QMT 只读活动通道 ready 后再归档校准，缺失不能当成无交易。",
            blocks_preopen_official=False,
            blocks_full_goal=not (direct_activity_ready and direct_history_ready),
        ),
        objective_row(
            "postmarket_ai_learning_memory",
            "盘后必须把盘中结果对照盘前形成逻辑，经 AI 复盘后写入学习记忆",
            readiness.get("postmarket_learning_status"),
            "postmarket_contract={}; draft_targets={}; inferred_activity_rows={}; inference_bridge_rows={}.".format(
                readiness.get("postmarket_official_learning_contract_status") or (readiness.get("decision_checks") or {}).get("postmarket_official_learning_contract") or "missing",
                postmarket.get("scenario_target_count") or 0,
                postmarket.get("inferred_activity_rows") or 0,
                postmarket.get("inference_bridge_rows") or 0,
            ),
            "目标交易日收盘后运行严格 AI 盘后复盘；只有 AI ok 后才写正式学习样本。",
            blocks_preopen_official=False,
            blocks_full_goal=readiness.get("postmarket_learning_status") != "ready",
        ),
        objective_row(
            "read_only_safety_boundary",
            "全流程只读/人工参考，禁止下单、撤单、预埋、文件单和凭证泄露",
            "ready",
            "Report is read-only, calls_ai=False, queries_broker_account=False, broker_action=False, raw_ticks_sent_to_ai=False.",
            "继续通过显式确认读取账户；AI 只接收压缩证据包，不接收原始 tick 或凭证。",
            blocks_preopen_official=False,
            blocks_full_goal=False,
        ),
    ]


def objective_row(key, requirement, status, evidence, next_action, blocks_preopen_official=False, blocks_full_goal=False):
    return {
        "key": key,
        "requirement": requirement,
        "status": normalize_status(status),
        "status_label": status_label(status),
        "evidence": evidence,
        "next_action": next_action,
        "blocks_preopen_official": bool(blocks_preopen_official),
        "blocks_full_goal": bool(blocks_full_goal),
    }


def build_preopen_commands(trading_date, readiness):
    commands = [
        ".\\run_preopen_control_report.ps1 -Date {}".format(trading_date),
    ]
    if readiness.get("schema_ready_local_reference_status") != "warning":
        commands.append(".\\run_preopen_local_ai_reference.ps1 -Date {}".format(trading_date))
    if readiness.get("holdings_cash_status") != "ready":
        commands.append(".\\run_preopen_official_refresh.ps1 -Date {} -RefreshHoldings -ConfirmReadAccount".format(trading_date))
    if readiness.get("holdings_cash_status") == "ready":
        commands.append(".\\run_preopen_official_refresh.ps1 -Date {} -ConfirmOfficialRefresh".format(trading_date))
    else:
        commands.append(".\\run_preopen_official_refresh.ps1 -Date {} -RefreshHoldings -ConfirmReadAccount -ConfirmOfficialRefresh".format(trading_date))
    return commands


def build_readiness(checks, decision_checks, artifacts):
    formal_ai = check_status(checks, "formal_ai_artifacts")
    premarket = check_status(checks, "premarket_freeze_and_brief")
    plan_stability = check_status(checks, "official_plan_stability")
    holdings = check_status(checks, "holdings_cash_constraints")
    quote = check_status(checks, "realtime_quote_monitoring")
    multi_evidence = check_status(checks, "multi_evidence_basis")
    boundary = check_status(checks, "selected_holding_plan_boundary")
    postmarket = check_status(checks, "postmarket_review_memory")
    current_activity = check_status(checks, "current_activity_evidence")
    historical_activity = check_status(checks, "historical_activity_coverage")
    direct_activity = check_status(decision_checks, "activity_evidence")
    direct_historical = check_status(decision_checks, "historical_activity_coverage")
    activity_recovery = check_status(decision_checks, "activity_recovery_plan")
    daily_activity_archive = check_status(decision_checks, "daily_activity_archive_plan")
    target_official_artifacts_ready = official_target_artifacts_ready(artifacts)

    if target_official_artifacts_ready:
        formal_ai = "ready"
        premarket = "ready"
        plan_stability = "ready"

    official_ready = all(status == "ready" for status in [
        formal_ai,
        premarket,
        plan_stability,
        holdings,
    ])
    draft = artifacts.get("draft_plan") or {}
    postmarket_artifact = artifacts.get("postmarket") or {}
    local_reference_ready = bool(draft.get("schema_ready")) and bool(postmarket_artifact.get("schema_ready"))
    manual_reference_ready = bool(local_reference_ready or target_official_artifacts_ready)
    local_reference_status = "warning" if local_reference_ready else "missing"
    official_status = "ready" if official_ready else "missing"
    if official_ready:
        overall = "ready"
    elif local_reference_ready and quote == "ready" and multi_evidence in ("ready", "warning"):
        overall = "warning"
    else:
        overall = "missing"
    activity_history_status = activity_enhancement_status(
        current_activity,
        historical_activity,
        direct_activity,
        direct_historical,
        activity_recovery,
        daily_activity_archive,
    )
    return {
        "overall_status": overall,
        "official_account_plan_status": official_status,
        "schema_ready_local_reference_status": local_reference_status,
        "quote_status": quote,
        "multi_evidence_status": multi_evidence,
        "recommendation_boundary_status": boundary,
        "holdings_cash_status": holdings,
        "formal_ai_status": formal_ai,
        "premarket_freeze_status": premarket,
        "official_plan_stability_status": plan_stability,
        "postmarket_learning_status": postmarket,
        "activity_history_status": activity_history_status,
        "current_activity_evidence_status": current_activity,
        "historical_activity_coverage_status": historical_activity,
        "direct_activity_evidence_status": direct_activity,
        "direct_historical_activity_status": direct_historical,
        "activity_recovery_status": activity_recovery,
        "daily_activity_archive_plan_status": daily_activity_archive,
        "official_target_artifacts_ready": bool(target_official_artifacts_ready),
        "can_use_for_manual_preopen_review": bool(manual_reference_ready),
        "can_use_as_official_current_account_plan": bool(official_ready),
        "must_refresh_current_holdings_before_official": holdings != "ready",
        "must_regenerate_official_v2_artifacts_before_official": formal_ai != "ready" or premarket != "ready" or plan_stability != "ready",
        "must_not_treat_inferred_activity_as_trade_records": True,
        "direct_activity_only_enhances_base_loop": True,
        "must_label_activity_as_inference_until_direct_activity_ready": direct_activity != "ready" or direct_historical != "ready",
        "decision_chain_required_version": DECISION_BASIS_CHAIN_VERSION,
        "pairwise_required_version": PAIRWISE_CROSS_EVIDENCE_VERSION,
        "holdings_quality_required_version": HOLDINGS_SNAPSHOT_QUALITY_VERSION,
        "decision_checks": {
            "formal_pairwise_cross_evidence_package": check_status(decision_checks, "formal_pairwise_cross_evidence_package"),
            "formal_decision_basis_chain_package": check_status(decision_checks, "formal_decision_basis_chain_package"),
            "activity_evidence": direct_activity,
            "activity_evidence_report_package": check_status(decision_checks, "activity_evidence_report_package"),
            "activity_recovery_plan": activity_recovery,
            "daily_activity_archive_plan": daily_activity_archive,
            "historical_activity_coverage": direct_historical,
            "historical_activity_contract_package": check_status(decision_checks, "historical_activity_contract_package"),
            "activity_parser_probe": check_status(decision_checks, "activity_parser_probe"),
            "postmarket_official_learning_contract": check_status(decision_checks, "postmarket_official_learning_contract"),
        },
    }


def official_target_artifacts_ready(artifacts):
    # type: (Dict[str, Any]) -> bool
    official = artifacts.get("official_plan") if isinstance(artifacts.get("official_plan"), dict) else {}
    premarket = artifacts.get("premarket_brief") if isinstance(artifacts.get("premarket_brief"), dict) else {}
    official_markdown = official.get("markdown") if isinstance(official.get("markdown"), dict) else {}
    return bool(
        official.get("exists")
        and official.get("official_manual_reference")
        and official.get("ai_status") == "ok"
        and official.get("schema_ready")
        and official.get("holdings_available")
        and official.get("holdings_valid")
        and int(official.get("row_count") or 0) > 0
        and official_markdown.get("exists")
        and premarket.get("exists")
        and premarket.get("has_ai_review_ok")
        and premarket.get("has_decision_basis_chain")
    )


def build_cards(checks, decision_checks, artifacts, readiness):
    cards = []
    cards.append(card(
        "official_account_plan",
        "Official current-account plan",
        readiness.get("official_account_plan_status"),
        "Only ready when the frozen plan, premarket brief, holdings/cash quality, and AI gates are all current.",
        [
            check_line(checks, "formal_ai_artifacts"),
            check_line(checks, "premarket_freeze_and_brief"),
            check_line(checks, "official_plan_stability"),
            check_line(checks, "holdings_cash_constraints"),
        ],
        "Refresh a valid current holdings/cash snapshot and regenerate official v2 compact AI artifacts.",
    ))
    cards.append(card(
        "schema_ready_local_reference",
        "Schema-ready local reference",
        readiness.get("schema_ready_local_reference_status"),
        "The protected draft can be used to inspect evidence chains and points, but it is not an official account plan.",
        [
            artifact_line("draft_plan", artifacts.get("draft_plan") or {}),
            markdown_artifact_line("premarket_brief_draft", artifacts.get("premarket_brief_draft") or {}),
            artifact_line("postmarket", artifacts.get("postmarket") or {}),
            check_line(decision_checks, "formal_pairwise_cross_evidence_package"),
            check_line(decision_checks, "formal_decision_basis_chain_package"),
        ],
        "Use for manual review only until official v2 AI artifacts are regenerated with usable holdings quality.",
    ))
    cards.append(card(
        "multi_evidence_and_points",
        "Evidence and price-point basis",
        readiness.get("multi_evidence_status"),
        "Rows must carry position/cash, historical price, sector/market, macro/news, company events, activity/memory, and pairwise checks.",
        [
            check_line(checks, "multi_evidence_basis"),
            check_line(decision_checks, "decision_basis_chain"),
            check_line(decision_checks, "point_basis"),
        ],
        "Keep missing evidence visible; do not treat price distance alone as support.",
    ))
    cards.append(card(
        "recommendation_boundary",
        "Recommendation versus sample pool",
        readiness.get("recommendation_boundary_status"),
        "The watchlist and candidates are sample breadth; recommended holdings are the small daily allocation surface.",
        [
            check_line(checks, "selected_holding_plan_boundary"),
            check_line(decision_checks, "holding_recommendation_contract"),
        ],
        "Only recommended rows may display buy allocation; observation rows stay research context.",
    ))
    cards.append(card(
        "quote_monitoring",
        "QMT quote monitoring",
        readiness.get("quote_status"),
        "Quote readiness is separate from holdings and activity evidence.",
        [
            check_line(checks, "realtime_quote_monitoring"),
            check_line(decision_checks, "qmt_runtime_diagnostic"),
        ],
        "During market hours, keep QMT open and use the dashboard/runtime report to refresh quote proof.",
    ))
    cards.append(card(
        "activity_and_historical_entrust",
        "Activity and historical entrust evidence",
        readiness.get("activity_history_status"),
        "Current-day entrust/trade snapshots and historical archives are enhanced calibration. Missing them does not block the base inferred-activity loop, but all activity conclusions must stay explicit inference.",
        [
            check_line(checks, "current_activity_evidence"),
            check_line(checks, "historical_activity_coverage"),
            check_line(decision_checks, "activity_evidence"),
            check_line(decision_checks, "activity_evidence_report_package"),
            check_line(decision_checks, "activity_recovery_plan"),
            check_line(decision_checks, "daily_activity_archive_plan"),
            check_line(decision_checks, "historical_activity_coverage"),
            check_line(decision_checks, "historical_activity_contract_package"),
            check_line(decision_checks, "activity_parser_probe"),
        ],
        "Use the base loop with inference labels now; when QMT account-activity readiness is ready, add confirmed read-only archives to calibrate those inferences.",
    ))
    cards.append(card(
        "postmarket_learning",
        "Postmarket review and learning",
        readiness.get("postmarket_learning_status"),
        "The base loop may infer activity, but official learning needs post-close AI-ok review and memory write.",
        [
            check_line(checks, "postmarket_review_memory"),
            check_line(decision_checks, "inferred_activity_package"),
            check_line(decision_checks, "inference_learning_bridge_package"),
            check_line(decision_checks, "postmarket_official_learning_contract"),
        ],
        "After close, run the strict postmarket review path; inferred rows must stay labelled as inference.",
    ))
    return cards


def build_manual_use_policy(readiness):
    if readiness.get("can_use_as_official_current_account_plan"):
        headline = "Official current-account pre-open plan is ready for manual reference."
    elif readiness.get("can_use_for_manual_preopen_review"):
        headline = "Use the protected draft only as a schema-ready manual review reference."
    else:
        headline = "Do not use the current artifacts as a pre-open plan yet."
    return {
        "headline": headline,
        "allowed": [
            "Inspect evidence chains, point-basis cards, scenario branches, and missing-evidence queues.",
            "Use QMT quote monitoring and local alerts as read-only observation.",
            "Prepare postmarket review questions from the premarket formation logic.",
        ],
        "not_allowed": [
            "Treat a draft as an official current-account plan.",
            "Treat total position as today's sellable quantity when available shares are missing.",
            "Treat inferred activity as QMT order, trade, fill, cancel, or no-action records.",
            "Generate, stage, submit, or cancel broker orders.",
        ],
    }


def build_next_steps(readiness):
    steps = []
    if readiness.get("must_refresh_current_holdings_before_official"):
        steps.append("Refresh a valid current QMT holdings/cash/sellable snapshot before treating sizing as official.")
        steps.append("With QMT open and logged in, run: .\\run_preopen_official_refresh.ps1 -Date <trading-date> -RefreshHoldings -ConfirmReadAccount")
    if readiness.get("must_regenerate_official_v2_artifacts_before_official"):
        steps.append("Regenerate the target-date official holding plan and premarket brief through the controlled compact AI workflow after holdings quality is usable.")
        steps.append("After holdings quality is ready, run: .\\run_preopen_official_refresh.ps1 -Date <trading-date> -ConfirmOfficialRefresh")
        steps.append("To refresh holdings first and then official artifacts in one guarded command, run: .\\run_preopen_official_refresh.ps1 -Date <trading-date> -RefreshHoldings -ConfirmReadAccount -ConfirmOfficialRefresh")
    if readiness.get("quote_status") != "ready":
        steps.append("Refresh QMT quote runtime proof during the trading session.")
    if readiness.get("must_label_activity_as_inference_until_direct_activity_ready"):
        steps.append("For activity calibration, first run report-only checks: .\\run_activity_readiness.ps1 and .\\run_daily_activity_archive.ps1 -Date <trading-date> -ReportOnly")
        steps.append("Only after readiness is ready, run the confirmed read-only archive: .\\run_daily_activity_archive.ps1 -Date <trading-date> -ConfirmReadAccount -AutoUserdata -QueryTimeout 60")
    if readiness.get("postmarket_learning_status") != "ready":
        steps.append("After the session closes, run strict AI postmarket review; write memory only if AI status is ok.")
    if not steps:
        steps.append("Use the official manual-reference report and keep postmarket learning gates intact.")
    return steps


def activity_enhancement_status(current_activity, historical_activity, direct_activity, direct_historical, recovery, archive_plan):
    if direct_activity == "ready" and direct_historical == "ready":
        return "ready"
    if (
        current_activity in ("ready", "warning")
        and historical_activity in ("ready", "warning")
        and recovery in ("ready", "warning")
        and archive_plan in ("ready", "warning")
    ):
        return "warning"
    return "missing"


def build_artifact_status(trading_date):
    official = plan_status(DEFAULT_HOLDING_PLAN_DIR / "{}.json".format(trading_date))
    official_md = markdown_status(DEFAULT_HOLDING_PLAN_DIR / "{}.md".format(trading_date))
    draft = plan_status(DEFAULT_HOLDING_PLAN_DIR / "{}.draft.json".format(trading_date))
    draft_md = markdown_status(DEFAULT_HOLDING_PLAN_DIR / "{}.draft.md".format(trading_date))
    premarket = markdown_status(DEFAULT_PREMARKET_DIR / "{}.md".format(trading_date))
    premarket_draft = markdown_status(DEFAULT_PREMARKET_DIR / "{}.draft.md".format(trading_date))
    premarket_decision_basis = markdown_status(DEFAULT_PREMARKET_DIR / "{}.decision-basis.md".format(trading_date))
    postmarket = postmarket_status(DEFAULT_POSTMARKET_DIR / "{}.json".format(trading_date))
    postmarket_md = markdown_status(DEFAULT_POSTMARKET_DIR / "{}.md".format(trading_date))
    fixed_reference_manifest_path = DEFAULT_OUTPUT_DIR / "{}-fixed-reference-manifest.json".format(trading_date)
    fixed_reference_manifest = read_json(fixed_reference_manifest_path)
    if isinstance(fixed_reference_manifest, dict) and fixed_reference_manifest:
        fixed_reference_manifest["path"] = str(fixed_reference_manifest_path)
    else:
        latest_manifest = read_json(DEFAULT_FIXED_REFERENCE_MANIFEST_LATEST)
        if (
            isinstance(latest_manifest, dict)
            and str(latest_manifest.get("trading_date") or "") == str(trading_date)
        ):
            fixed_reference_manifest = latest_manifest
            fixed_reference_manifest["path"] = str(DEFAULT_FIXED_REFERENCE_MANIFEST_LATEST)
        else:
            fixed_reference_manifest = {}
    official["markdown"] = official_md
    draft["markdown"] = draft_md
    postmarket["markdown"] = postmarket_md
    return {
        "official_plan": official,
        "draft_plan": draft,
        "premarket_brief": premarket,
        "premarket_brief_draft": premarket_draft,
        "premarket_decision_basis_addendum": premarket_decision_basis,
        "postmarket": postmarket,
        "holdings_refresh_attempt": read_json(DEFAULT_HOLDINGS_REFRESH_STATUS),
        "holdings_retry_status": read_json(DEFAULT_HOLDINGS_RETRY_STATUS),
        "fixed_reference_manifest": fixed_reference_manifest,
    }


def compact_holdings_refresh_attempt(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict) or not data.get("status"):
        return {}
    return {
        "generated_at": data.get("generated_at") or "",
        "time_zone_label": data.get("time_zone_label") or CHINA_TIME_LABEL,
        "status": data.get("status") or "",
        "message": data.get("message") or "",
        "exit_code": data.get("exit_code"),
        "read_only": bool(data.get("read_only")),
        "queries_holdings_asset_positions": bool(data.get("queries_holdings_asset_positions")),
        "queries_orders_or_trades": bool(data.get("queries_orders_or_trades")),
        "calls_ai": bool(data.get("calls_ai")),
        "broker_action": bool(data.get("broker_action")),
        "blocks_official_account_plan": bool(data.get("blocks_official_account_plan")),
    }


def compact_holdings_retry_status(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict) or not data.get("status"):
        return {}
    attempts = data.get("attempts") if isinstance(data.get("attempts"), list) else []
    return {
        "date": data.get("date") or "",
        "generated_at": data.get("generated_at") or "",
        "time_zone_label": data.get("time_zone_label") or CHINA_TIME_LABEL,
        "status": data.get("status") or "",
        "message": data.get("message") or "",
        "exit_code": data.get("exit_code"),
        "max_attempts": data.get("max_attempts") or 0,
        "interval_seconds": data.get("interval_seconds") or 0,
        "attempts_count": data.get("attempts_count") or len(attempts),
        "holdings_cash_status": data.get("holdings_cash_status") or "",
        "read_only": bool(data.get("read_only")),
        "confirm_read_account": bool(data.get("confirm_read_account")),
        "queries_holdings_asset_positions": bool(data.get("queries_holdings_asset_positions")),
        "queries_orders_or_trades": bool(data.get("queries_orders_or_trades")),
        "calls_ai": bool(data.get("calls_ai")),
        "broker_action": bool(data.get("broker_action")),
        "official_refresh_performed": bool(data.get("official_refresh_performed")),
        "next_when_ready": data.get("next_when_ready") or "",
    }


def compact_effective_holdings_retry_status(data, readiness, holdings_refresh_attempt, trading_date):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], str) -> Dict[str, Any]
    retry = compact_holdings_retry_status(data)
    if not retry:
        return {}

    retry_date = str(retry.get("date") or "")[:10]
    target_date = str(trading_date or "")[:10]
    current_holdings_ready = readiness.get("holdings_cash_status") == "ready"
    official_plan_ready = (
        readiness.get("official_account_plan_status") == "ready"
        or bool(readiness.get("can_use_as_official_current_account_plan"))
    )
    refresh_success = (
        isinstance(holdings_refresh_attempt, dict)
        and holdings_refresh_attempt.get("status") == "success"
        and not bool(holdings_refresh_attempt.get("blocks_official_account_plan"))
    )
    date_mismatch = bool(retry_date and target_date and retry_date != target_date)

    superseded_reasons = []
    if current_holdings_ready:
        superseded_reasons.append("current_holdings_cash_ready")
    if official_plan_ready:
        superseded_reasons.append("official_account_plan_ready")
    if refresh_success:
        superseded_reasons.append("newer_successful_holdings_refresh")
    if date_mismatch:
        superseded_reasons.append("retry_date_mismatch")

    retry["current_holdings_cash_status"] = readiness.get("holdings_cash_status") or "missing"
    retry["current_official_account_plan_status"] = readiness.get("official_account_plan_status") or "missing"
    retry["blocks_current_plan"] = not bool(superseded_reasons)
    retry["superseded"] = bool(superseded_reasons)
    retry["superseded_by"] = ", ".join(superseded_reasons)
    retry["target_trading_date"] = target_date
    retry["display_as_current"] = not bool(superseded_reasons)
    if superseded_reasons:
        retry["current_relevance"] = "historical_diagnostic_only"
    else:
        retry["current_relevance"] = "current_retry_status"
    return retry


def compact_fixed_reference_manifest(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict) or not data.get("manifest_version"):
        return {}
    safety = data.get("safety") if isinstance(data.get("safety"), dict) else {}
    files = data.get("files") if isinstance(data.get("files"), dict) else {}
    return {
        "path": data.get("path") or "",
        "manifest_version": data.get("manifest_version") or "",
        "generated_at": data.get("generated_at") or "",
        "time_zone_label": data.get("time_zone_label") or CHINA_TIME_LABEL,
        "status": data.get("status") or "",
        "fixed_reference_mode": data.get("fixed_reference_mode") or "",
        "fixed_reference_available": bool(data.get("fixed_reference_available")),
        "official_account_plan": bool(data.get("official_account_plan")),
        "decision_status": data.get("decision_status") or "",
        "ai_review_status": data.get("ai_review_status") or "",
        "row_count": data.get("row_count") or 0,
        "core_row_count": data.get("core_row_count") or 0,
        "scenario_count": data.get("scenario_count") or 0,
        "decision_basis_chain_rows": data.get("decision_basis_chain_rows") or 0,
        "pairwise_matrix_rows": data.get("pairwise_matrix_rows") or 0,
        "file_count": len(files),
        "hash_algorithm": ((data.get("hash_policy") or {}).get("algorithm") if isinstance(data.get("hash_policy"), dict) else "") or "",
        "read_only": bool(safety.get("read_only")),
        "manual_review_only": bool(safety.get("manual_review_only")),
        "calls_ai": bool(safety.get("calls_ai")),
        "queries_broker_account": bool(safety.get("queries_broker_account")),
        "queries_orders_or_trades": bool(safety.get("queries_orders_or_trades")),
        "broker_action": bool(safety.get("broker_action")),
        "official_refresh_performed": bool(safety.get("official_refresh_performed")),
        "trade_or_cancel_allowed": bool(safety.get("trade_or_cancel_allowed")),
        "violations": data.get("violations") if isinstance(data.get("violations"), list) else [],
    }


def plan_status(path):
    data = read_json(path)
    items = data.get("items") if isinstance(data.get("items"), list) else []
    row_count = len(items)
    chain_count = 0
    pairwise_count = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        chain = item.get("decision_basis_chain") if isinstance(item.get("decision_basis_chain"), dict) else {}
        matrix = item.get("pairwise_cross_evidence_matrix") if isinstance(item.get("pairwise_cross_evidence_matrix"), dict) else {}
        if chain.get("version") == DECISION_BASIS_CHAIN_VERSION:
            chain_count += 1
        if matrix.get("version") == PAIRWISE_CROSS_EVIDENCE_VERSION:
            pairwise_count += 1
    holdings_context = data.get("holdings_snapshot_context") if isinstance(data.get("holdings_snapshot_context"), dict) else {}
    ai_review = data.get("ai_review") if isinstance(data.get("ai_review"), dict) else {}
    schema_ready = bool(row_count) and chain_count == row_count and pairwise_count == row_count
    return {
        "path": str(path),
        "exists": path.exists(),
        "decision_status": data.get("decision_status") or "",
        "official_manual_reference": bool(data.get("official_manual_reference")),
        "ai_status": ai_review.get("status") or "",
        "row_count": row_count,
        "decision_basis_chain_rows": chain_count,
        "pairwise_matrix_rows": pairwise_count,
        "schema_ready": schema_ready,
        "holdings_snapshot_context_version": holdings_context.get("version") or "",
        "holdings_quality": holdings_context.get("quality") or "",
        "holdings_available": bool(holdings_context.get("available")),
        "holdings_valid": bool(holdings_context.get("valid")),
    }


def postmarket_status(path):
    data = read_json(path)
    targets = data.get("scenario_review_targets") if isinstance(data.get("scenario_review_targets"), list) else []
    target_count = len(targets)
    chain_count = 0
    pairwise_count = 0
    for target in targets:
        if not isinstance(target, dict):
            continue
        chain = target.get("decision_basis_chain") if isinstance(target.get("decision_basis_chain"), dict) else {}
        matrix = target.get("pairwise_cross_evidence_matrix") if isinstance(target.get("pairwise_cross_evidence_matrix"), dict) else {}
        if chain.get("version") == DECISION_BASIS_CHAIN_VERSION:
            chain_count += 1
        if matrix.get("version") == PAIRWISE_CROSS_EVIDENCE_VERSION:
            pairwise_count += 1
    return {
        "path": str(path),
        "exists": path.exists(),
        "review_status": data.get("review_status") or "",
        "official_review": bool(data.get("official_review")),
        "ai_status": ((data.get("ai_review") if isinstance(data.get("ai_review"), dict) else {}) or {}).get("status") or "",
        "scenario_target_count": target_count,
        "decision_basis_chain_rows": chain_count,
        "pairwise_matrix_rows": pairwise_count,
        "schema_ready": bool(target_count) and chain_count == target_count and pairwise_count == target_count,
        "holdings_quality": data.get("holdings_snapshot_quality") or "",
        "inferred_activity_rows": len(((data.get("inferred_activity") if isinstance(data.get("inferred_activity"), dict) else {}) or {}).get("rows") or []),
        "inference_bridge_rows": len(((data.get("inference_learning_bridge") if isinstance(data.get("inference_learning_bridge"), dict) else {}) or {}).get("rows") or []),
    }


def markdown_status(path):
    text = ""
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            text = ""
    ai_ok_markers = [
        "AI review: ok",
        "AI=ok",
        "ai_review.status=ok",
        "AI 复核：ok",
        "AI 复核: ok",
        "AI 状态：ok",
        "AI 状态: ok",
    ]
    return {
        "path": str(path),
        "exists": path.exists(),
        "has_decision_basis_chain": "Decision basis chain" in text,
        "has_pairwise_matrix": "pairwise_cross_evidence_matrix" in text or "互证" in text,
        "has_ai_review_ok": any(marker in text for marker in ai_ok_markers),
    }


def read_json(path):
    try:
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def render_markdown(report):
    lines = []
    readiness = report.get("readiness") or {}
    summary = report.get("summary") or {}
    policy = report.get("manual_use_policy") or {}
    lines.append("# AShare Copilot Preopen Control Report")
    lines.append("")
    lines.append("- Trading date: `{}`".format(report.get("trading_date") or "--"))
    lines.append("- Generated: `{}` ({})".format(report.get("generated_at") or "--", report.get("time_zone_label") or CHINA_TIME_LABEL))
    lines.append("- Overall: **{}**".format(report.get("overall_label") or report.get("overall_status") or "--"))
    lines.append("- Official current-account plan: `{}`".format(readiness.get("official_account_plan_status") or "--"))
    lines.append("- Schema-ready local reference: `{}`".format(readiness.get("schema_ready_local_reference_status") or "--"))
    lines.append("- QMT quote proof: `{}`".format(readiness.get("quote_status") or "--"))
    lines.append("")
    lines.append("## Quick Summary")
    lines.append("")
    lines.append("- Mode: `{}`".format(summary.get("mode") or "--"))
    lines.append("- Headline: {}".format(summary.get("headline") or "--"))
    lines.append("- Pre-open deadline: `{}`".format(summary.get("preopen_deadline") or "--"))
    delivery = summary.get("today_open_delivery_status") if isinstance(summary.get("today_open_delivery_status"), dict) else {}
    if delivery:
        lines.append("- Today open delivery: `{}` / {}".format(delivery.get("status") or "--", delivery.get("headline") or "--"))
        lines.append("- Base loop usable before open: `{}`".format(delivery.get("usable_before_open")))
        lines.append("- Activity must be labelled inference: `{}`".format(delivery.get("must_label_activity_as_inference")))
    lines.append("- Manual reference available: `{}`".format(summary.get("manual_reference_available")))
    lines.append("- Official account plan available: `{}`".format(summary.get("official_account_plan_available")))
    holdings_attempt = summary.get("latest_holdings_refresh_attempt") if isinstance(summary.get("latest_holdings_refresh_attempt"), dict) else {}
    if holdings_attempt:
        lines.append("- Latest read-only holdings refresh: `{}` at `{}`; blocks official plan `{}`; message: {}".format(
            holdings_attempt.get("status") or "--",
            holdings_attempt.get("generated_at") or "--",
            holdings_attempt.get("blocks_official_account_plan"),
            holdings_attempt.get("message") or "--",
        ))
    holdings_retry = summary.get("latest_holdings_retry_status") if isinstance(summary.get("latest_holdings_retry_status"), dict) else {}
    if holdings_retry:
        if holdings_retry.get("superseded"):
            lines.append("- Historical read-only holdings retry: `{}` from `{}` is superseded by `{}`; current holdings_cash `{}`; current official plan `{}`; kept as diagnostic history only.".format(
                holdings_retry.get("status") or "--",
                holdings_retry.get("date") or holdings_retry.get("generated_at") or "--",
                holdings_retry.get("superseded_by") or "--",
                holdings_retry.get("current_holdings_cash_status") or "--",
                holdings_retry.get("current_official_account_plan_status") or "--",
            ))
        else:
            lines.append("- Latest read-only holdings retry: `{}` attempts `{}/{}`; holdings_cash `{}`; message: {}".format(
                holdings_retry.get("status") or "--",
                holdings_retry.get("attempts_count") or 0,
                holdings_retry.get("max_attempts") or 0,
                holdings_retry.get("holdings_cash_status") or "--",
                holdings_retry.get("message") or "--",
            ))
    fixed_manifest = summary.get("fixed_reference_manifest") if isinstance(summary.get("fixed_reference_manifest"), dict) else {}
    if fixed_manifest:
        lines.append("- Fixed local reference manifest: `{}` rows `{}` scenarios `{}` AI `{}`; official account plan `{}`; hashes `{}`".format(
            fixed_manifest.get("status") or "--",
            fixed_manifest.get("row_count") or 0,
            fixed_manifest.get("scenario_count") or 0,
            fixed_manifest.get("ai_review_status") or "--",
            fixed_manifest.get("official_account_plan"),
            fixed_manifest.get("hash_algorithm") or "--",
        ))
    lines.append("- Postmarket learning contract: `{}`".format(summary.get("postmarket_official_learning_contract_status") or "--"))
    lines.append("- Blocking gaps: `{}`".format(", ".join(summary.get("blocking_gaps") or []) or "none"))
    lines.append("")
    handoff = summary.get("opening_handoff") if isinstance(summary.get("opening_handoff"), dict) else {}
    if handoff:
        lines.append("## Opening Handoff")
        lines.append("")
        lines.append("- Status: `{}`".format(status_label(handoff.get("status"))))
        lines.append("- Headline: {}".format(handoff.get("headline") or "--"))
        lines.append("- Deadline: `{}`".format(handoff.get("deadline") or "--"))
        lines.append("- Manual only: `{}`".format(handoff.get("manual_only")))
        lines.append("- Broker action: `{}`".format(handoff.get("broker_action")))
        lines.append("- Activity inference required: `{}`".format(handoff.get("activity_inference_required")))
        historical_sample = handoff.get("historical_activity_sample") if isinstance(handoff.get("historical_activity_sample"), dict) else {}
        if historical_sample:
            lines.append("- Historical activity sample pool: `{}` / days `{}/{}` / codes `{}` / orders `{}` / trades `{}`".format(
                status_label(historical_sample.get("status")),
                historical_sample.get("distinct_archive_days") or 0,
                historical_sample.get("required_distinct_archive_days") or 20,
                historical_sample.get("code_count") or 0,
                historical_sample.get("order_count") or 0,
                historical_sample.get("trade_count") or 0,
            ))
            lines.append("- Historical activity sample policy: non-blocking `{}` / missing is not no-activity `{}` / index is not activity evidence `{}`".format(
                historical_sample.get("non_blocking_base_loop"),
                historical_sample.get("missing_is_not_no_activity"),
                historical_sample.get("archive_index_is_not_activity_evidence"),
            ))
        lines.append("")
        for title, key in [
            ("Use Now", "use_now"),
            ("Before Open", "before_open_steps"),
            ("During Session", "during_session_rules"),
            ("Post Close", "post_close_steps"),
        ]:
            rows = handoff.get(key) if isinstance(handoff.get(key), list) else []
            if rows:
                lines.append("### {}".format(title))
                lines.append("")
                for row in rows:
                    lines.append("- {}".format(row))
                lines.append("")
        gates = handoff.get("gates") if isinstance(handoff.get("gates"), list) else []
        if gates:
            lines.append("### Gates")
            lines.append("")
            for gate in gates:
                lines.append("- `{}` {}: {}".format(
                    status_label(gate.get("status")),
                    gate.get("label") or gate.get("key") or "--",
                    gate.get("message") or "--",
                ))
            lines.append("")
        if historical_sample:
            actions = historical_sample.get("next_actions") if isinstance(historical_sample.get("next_actions"), list) else []
            if actions:
                lines.append("### Historical Activity Sample Pool")
                lines.append("")
                for action in actions:
                    lines.append("- {}".format(action))
                lines.append("- Report only: `{}`".format(historical_sample.get("report_only_command") or "--"))
                lines.append("- Confirmed archive: `{}`".format(historical_sample.get("confirmed_archive_command") or "--"))
                lines.append("")
    matrix = report.get("objective_requirement_matrix") or summary.get("objective_requirement_matrix") or []
    if matrix:
        lines.append("## Objective Requirement Matrix")
        lines.append("")
        for item in matrix:
            lines.append("### {} - {}".format(item.get("requirement") or item.get("key"), status_label(item.get("status"))))
            lines.append("")
            lines.append("- Blocks official pre-open account plan: `{}`".format(bool(item.get("blocks_preopen_official"))))
            lines.append("- Blocks full objective: `{}`".format(bool(item.get("blocks_full_goal"))))
            lines.append("- Evidence: {}".format(item.get("evidence") or "--"))
            lines.append("- Next: {}".format(item.get("next_action") or "--"))
            lines.append("")
    lines.append("Primary files:")
    reference_files = summary.get("local_reference_files") if isinstance(summary.get("local_reference_files"), dict) else {}
    official_files = summary.get("official_files") if isinstance(summary.get("official_files"), dict) else {}
    for key in ["holding_plan_draft", "premarket_brief_draft", "premarket_decision_basis_addendum", "postmarket_draft"]:
        if reference_files.get(key):
            lines.append("- {}: `{}`".format(key, reference_files.get(key)))
    for key in ["holding_plan"]:
        if official_files.get(key):
            lines.append("- official_{}: `{}`".format(key, official_files.get(key)))
    lines.append("")
    lines.append("Pre-open commands:")
    for item in summary.get("preopen_commands") or []:
        lines.append("- `{}`".format(item))
    lines.append("")
    lines.append("## Manual Use")
    lines.append("")
    lines.append(policy.get("headline") or "")
    lines.append("")
    lines.append("Allowed:")
    for item in policy.get("allowed") or []:
        lines.append("- {}".format(item))
    lines.append("")
    lines.append("Not allowed:")
    for item in policy.get("not_allowed") or []:
        lines.append("- {}".format(item))
    lines.append("")
    lines.append("## Status Cards")
    lines.append("")
    for item in report.get("cards") or []:
        lines.append("### {} - {}".format(item.get("label") or item.get("key"), status_label(item.get("status"))))
        lines.append("")
        lines.append(item.get("detail") or "")
        lines.append("")
        for evidence in item.get("evidence") or []:
            lines.append("- {}".format(evidence))
        lines.append("")
        lines.append("Next: {}".format(item.get("next_action") or "--"))
        lines.append("")
    lines.append("## Next Steps")
    lines.append("")
    for item in report.get("next_steps") or []:
        lines.append("- {}".format(item))
    lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append("- Read-only: `{}`".format((report.get("safety") or {}).get("read_only")))
    lines.append("- Calls AI: `{}`".format((report.get("safety") or {}).get("calls_ai")))
    lines.append("- Queries broker account: `{}`".format((report.get("safety") or {}).get("queries_broker_account")))
    lines.append("- Broker action: `{}`".format((report.get("safety") or {}).get("broker_action")))
    lines.append("")
    lines.append(report.get("disclaimer") or "")
    lines.append("")
    return "\n".join(lines)


def card(key, label, status, detail, evidence, next_action):
    return {
        "key": key,
        "label": label,
        "status": normalize_status(status),
        "status_label": status_label(status),
        "detail": detail,
        "evidence": [item for item in evidence if item],
        "next_action": next_action,
    }


def check_line(checks, key):
    item = checks.get(key) if isinstance(checks, dict) else {}
    if not isinstance(item, dict):
        return ""
    return "{}: {} / {}".format(key, item.get("status") or "--", item.get("detail") or "")


def artifact_line(key, item):
    if not isinstance(item, dict):
        return ""
    count = item.get("row_count")
    if count is None:
        count = item.get("scenario_target_count")
    return "{}: exists={} schema_ready={} ai={} rows={} path={}".format(
        key,
        item.get("exists"),
        item.get("schema_ready"),
        item.get("ai_status") or "--",
        count,
        item.get("path") or "--",
    )


def markdown_artifact_line(key, item):
    if not isinstance(item, dict):
        return ""
    return "{}: exists={} ai_review_ok={} decision_chain={} pairwise={} path={}".format(
        key,
        item.get("exists"),
        item.get("has_ai_review_ok"),
        item.get("has_decision_basis_chain"),
        item.get("has_pairwise_matrix"),
        item.get("path") or "--",
    )


def check_status(checks, key):
    item = checks.get(key) if isinstance(checks, dict) else {}
    if isinstance(item, dict):
        return normalize_status(item.get("status"))
    return "missing"


def index_by_key(items):
    output = {}
    for item in items:
        if isinstance(item, dict) and item.get("key"):
            output[item.get("key")] = item
    return output


def load_yaml_file(path):
    try:
        target = Path(path)
        if not target.exists():
            return {}
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def int_number(value):
    try:
        if value is None or value == "":
            return 0
        return int(float(value))
    except Exception:
        return 0


def normalize_status(status):
    status = str(status or "")
    if status in ("ready", "warning", "missing"):
        return status
    return "missing"


def status_label(status):
    status = normalize_status(status)
    if status == "ready":
        return "ready"
    if status == "warning":
        return "warning"
    return "missing"


if __name__ == "__main__":
    raise SystemExit(main())
