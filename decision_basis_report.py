import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

import yaml

from analysis.evidence_priority import build_evidence_priority_status
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


DEFAULT_BASE_URL = "http://127.0.0.1:8765"
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "decision_basis" / "decision-basis-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "decision_basis" / "decision-basis-latest.md"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    if args.direct:
        daily_plan = fetch_direct_daily_plan()
    else:
        try:
            daily_plan = fetch_json(args.base_url, "/api/daily-plan", args.timeout)
        except RuntimeError as exc:
            print("无法读取本地持仓计划：{}".format(exc), file=sys.stderr)
            print("请先运行：.\\open_dashboard.ps1，或使用：python decision_basis_report.py --direct", file=sys.stderr)
            return 2

    report = build_report(daily_plan, args.recommended_only)
    if args.direct:
        report["source"]["type"] = "direct_local_daily_plan"
        report["source"]["base_url"] = ""
        report["source"]["starts_http_server"] = False
        report["source"]["starts_qmt_provider"] = False
    write_yaml(Path(args.output), report)
    write_markdown(Path(args.markdown), report)
    print("已生成选股依据报告：{}".format(args.output))
    print("已生成 Markdown：{}".format(args.markdown))
    print(
        "推荐持仓 {} / 总复核 {} / 互证 warning+missing {} / 自适应复核 {} / 活动证据 {}".format(
            len(report.get("recommended_items") or []),
            int_or_zero((report.get("summary") or {}).get("review_row_count")),
            int_or_zero((report.get("evidence_status") or {}).get("unresolved_cross_evidence_count")),
            int_or_zero((report.get("evidence_status") or {}).get("adaptive_review_total")),
            (report.get("activity_evidence") or {}).get("status") or "--",
        )
    )
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="生成只读选股依据/优先级/互证报告")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP 请求超时秒数")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 YAML 路径")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="输出 Markdown 路径")
    parser.add_argument("--recommended-only", action="store_true", help="Markdown 和明细只保留推荐持仓行")
    parser.add_argument("--direct", action="store_true", help="不启动/读取 HTTP 看板，直接用本地文件构建持仓计划依据报告")
    return parser.parse_args()


def fetch_direct_daily_plan():
    # type: () -> Dict[str, Any]
    from local_dashboard_payloads import build_direct_daily_plan

    daily_plan = build_direct_daily_plan()
    if not isinstance(daily_plan, dict) or not daily_plan:
        raise RuntimeError("本地直构建持仓计划为空")
    return daily_plan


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


def build_report(daily_plan, recommended_only=False):
    # type: (Dict[str, Any], bool) -> Dict[str, Any]
    summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    all_items = daily_plan.get("items") if isinstance(daily_plan.get("items"), list) else []
    recommended_items = daily_plan.get("recommended_items") if isinstance(daily_plan.get("recommended_items"), list) else []
    extended_items = daily_plan.get("extended_review_items") if isinstance(daily_plan.get("extended_review_items"), list) else []
    detail_items = recommended_items if recommended_only else all_items

    return {
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "source": {
            "type": "local_dashboard_daily_plan",
            "base_url": DEFAULT_BASE_URL,
            "daily_plan_generated_at": daily_plan.get("generated_at") or "",
            "read_only": True,
            "ai_called": False,
            "broker_action": False,
        },
        "summary": build_summary(summary, all_items, recommended_items, extended_items),
        "decision_basis_contract": compact_decision_basis_contract(summary),
        "official_workflow": compact_official_workflow(summary),
        "basis_priority": compact_basis_priority(summary),
        "cross_check_requirements": compact_cross_check_requirements(summary),
        "activity_evidence": compact_activity_evidence(summary),
        "evidence_status": summarize_evidence_status(all_items),
        "recommended_items": [compact_item(item) for item in recommended_items],
        "extended_review_items": [] if recommended_only else [compact_item(item) for item in extended_items],
        "automatic_subtraction": compact_automatic_subtraction(summary),
        "detail_items": [compact_item(item) for item in detail_items],
        "disclaimer": "本报告只解释本地持仓计划依据、优先级、互证和缺口；不调用 AI、不联网、不下单、不撤单、不生成券商指令。",
    }


def build_summary(summary, all_items, recommended_items, extended_items):
    # type: (Dict[str, Any], List[Any], List[Any], List[Any]) -> Dict[str, Any]
    return {
        "decision_status": summary.get("decision_status") or "",
        "decision_status_label": summary.get("decision_status_label") or "",
        "recommended_holding_count": len(recommended_items),
        "recommended_holding_limit": int_or_zero(summary.get("recommended_holding_limit") or summary.get("core_target") or 8),
        "review_row_count": len(all_items),
        "review_row_limit": int_or_zero(summary.get("max_items") or 15),
        "extended_review_count": len(extended_items),
        "source_total": int_or_zero(summary.get("source_total")),
        "automatic_subtraction_count": int_or_zero(summary.get("overflow_count")),
        "suggested_buy_count": int_or_zero(summary.get("suggested_buy")),
        "suggested_sell_count": int_or_zero(summary.get("suggested_sell")),
        "suggested_risk_count": int_or_zero(summary.get("suggested_risk")),
        "policy": summary.get("decision_basis_policy") or "",
        "point_policy": summary.get("point_basis_policy") or "",
        "seat_policy": summary.get("seat_policy") or "",
        "sample_pool_policy": summary.get("sample_pool_policy") or "",
    }


def compact_official_workflow(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    workflow = summary.get("formal_workflow_contract") if isinstance(summary.get("formal_workflow_contract"), dict) else {}
    frozen = summary.get("official_frozen_plan") if isinstance(summary.get("official_frozen_plan"), dict) else {}
    review = summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}
    return {
        "formal_contract_status": workflow.get("status") or "",
        "formal_contract_version": workflow.get("version") or "",
        "live_daily_plan_role": workflow.get("live_daily_plan_role") or "",
        "official_premarket_plan_source": workflow.get("official_premarket_plan_source") or "",
        "official_premarket_brief_source": workflow.get("official_premarket_brief_source") or "",
        "postmarket_learning_source": workflow.get("postmarket_learning_source") or "",
        "official_pipeline_command": workflow.get("official_pipeline_command") or summary.get("ai_gate_command") or "",
        "postmarket_learning_command": workflow.get("postmarket_learning_command") or "",
        "ai_review_contract_version": review.get("version") or "",
        "ai_context_expansion_rule": review.get("context_expansion_rule") or "",
        "frozen_available": bool(frozen.get("available")),
        "frozen_official": bool(frozen.get("official_manual_reference")),
        "frozen_target_date": frozen.get("target_date") or "",
        "frozen_ai_status": frozen.get("ai_status") or "",
        "policy": summary.get("official_plan_policy") or "",
    }


def compact_decision_basis_contract(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    contract = summary.get("decision_basis_contract") if isinstance(summary.get("decision_basis_contract"), dict) else {}
    cadence = contract.get("cadence") if isinstance(contract.get("cadence"), dict) else {}
    ai_policy = contract.get("ai_policy") if isinstance(contract.get("ai_policy"), dict) else {}
    activity = contract.get("historical_activity_policy") if isinstance(contract.get("historical_activity_policy"), dict) else {}
    broker_support_request = compact_broker_support_request(
        activity.get("broker_support_request") or summary.get("activity_broker_support_request")
    )
    return {
        "version": contract.get("version") or "",
        "status": contract.get("status") or "",
        "purpose": contract.get("purpose") or "",
        "priority_policy": contract.get("priority_policy") or "",
        "context_expansion_required": bool(contract.get("context_expansion_required")),
        "context_expansion_policy": contract.get("context_expansion_policy") or "",
        "point_basis_policy": contract.get("point_basis_policy") or "",
        "official_workflow_policy": contract.get("official_workflow_policy") or "",
        "cadence": {
            "official_plan_frequency": cadence.get("official_plan_frequency") or "",
            "intraday_live_plan_role": cadence.get("intraday_live_plan_role") or "",
            "intraday_recompute_can_change_official_plan": cadence.get("intraday_recompute_can_change_official_plan"),
            "postmarket_review_source": cadence.get("postmarket_review_source") or "",
            "draft_outputs_can_update_ranking": cadence.get("draft_outputs_can_update_ranking"),
            "policy": cadence.get("policy") or "",
        },
        "ai_policy": {
            "premarket_plan_requires_ai": bool(ai_policy.get("premarket_plan_requires_ai")),
            "premarket_brief_requires_ai": bool(ai_policy.get("premarket_brief_requires_ai")),
            "postmarket_learning_requires_ai": bool(ai_policy.get("postmarket_learning_requires_ai")),
            "must_add_context_specific_cross_check": bool(ai_policy.get("must_add_context_specific_cross_check")),
            "raw_tick_streams_allowed": bool(ai_policy.get("raw_tick_streams_allowed")),
            "broker_instruction_allowed": bool(ai_policy.get("broker_instruction_allowed")),
        },
        "historical_activity_policy": {
            "source": activity.get("source") or "",
            "broker_historical_backfill_available": bool(activity.get("broker_historical_backfill_available")),
            "historical_activity_requires_local_archives": bool(activity.get("historical_activity_requires_local_archives")),
            "missing_activity_is_evidence_gap": bool(activity.get("missing_activity_is_evidence_gap")),
            "current_status": activity.get("current_status") or "",
            "snapshot_code_count": int_or_zero(activity.get("snapshot_code_count")),
            "historical_code_count": int_or_zero(activity.get("historical_code_count")),
            "broker_support_request": broker_support_request,
        },
        "violations": list_text(contract.get("violations"), 20),
        "summary": contract.get("summary") or "",
    }


def compact_basis_priority(summary):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    review_contract = summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}
    values = review_contract.get("evidence_priority_model") if isinstance(review_contract.get("evidence_priority_model"), list) else []
    if not values:
        values = summary.get("decision_basis_weights") if isinstance(summary.get("decision_basis_weights"), list) else []
    result = []
    for index, item in enumerate(values, start=1):
        if not isinstance(item, dict):
            continue
        result.append({
            "priority": int_or_zero(item.get("priority") or index),
            "key": item.get("key") or "",
            "label": item.get("label") or item.get("key") or "",
            "weight": int_or_zero(item.get("weight")),
            "role": item.get("role") or "",
        })
    return result


def compact_cross_check_requirements(summary):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    review_contract = summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}
    values = review_contract.get("required_cross_checks") if isinstance(review_contract.get("required_cross_checks"), list) else []
    if values:
        result = []
        for index, item in enumerate(values, start=1):
            if isinstance(item, dict):
                result.append({
                    "priority": int_or_zero(item.get("priority") or index),
                    "label": str(item.get("label") or ""),
                    "required": bool(item.get("required", True)),
                })
            else:
                result.append({"priority": index, "label": str(item), "required": True})
        return result
    values = summary.get("decision_cross_check_requirements") if isinstance(summary.get("decision_cross_check_requirements"), list) else []
    return [{"priority": index + 1, "label": str(value), "required": True} for index, value in enumerate(values)]


def compact_activity_evidence(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "status": summary.get("activity_evidence_status") or "",
        "label": summary.get("activity_evidence_label") or "",
        "message": summary.get("activity_evidence_message") or "",
        "current_snapshot_available": bool(summary.get("activity_current_snapshot_available") or summary.get("activity_snapshot_available")),
        "snapshot_date": summary.get("activity_snapshot_date") or "",
        "snapshot_code_count": int_or_zero(summary.get("activity_snapshot_code_count")),
        "evidence_code_count": int_or_zero(summary.get("activity_evidence_code_count")),
        "archive_snapshot_count": int_or_zero(summary.get("activity_archive_snapshot_count")),
        "historical_code_count": int_or_zero(summary.get("activity_historical_code_count")),
        "last_refresh_status": summary.get("activity_refresh_status") or "",
        "last_refresh_timestamp": summary.get("activity_refresh_timestamp") or "",
        "last_refresh_message": summary.get("activity_refresh_message") or "",
        "broker_support_request": compact_broker_support_request(summary.get("activity_broker_support_request")),
        "policy": "当前 QMT 只读 activity 使用当日委托/成交快照；历史证据来自本地归档，不能把缺失快照当作支持依据。",
    }


def summarize_evidence_status(items):
    # type: (List[Any]) -> Dict[str, Any]
    counters = {
        "row_count": 0,
        "supported_cross_evidence_count": 0,
        "conflict_cross_evidence_count": 0,
        "needs_review_cross_evidence_count": 0,
        "missing_cross_evidence_count": 0,
        "unresolved_cross_evidence_count": 0,
        "adaptive_review_total": 0,
        "activity_gap_rows": 0,
        "low_confidence_rows": 0,
    }
    factor_totals = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        counters["row_count"] += 1
        evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
        if evidence.get("confidence") == "low":
            counters["low_confidence_rows"] += 1
        if not evidence.get("activity_context_available"):
            counters["activity_gap_rows"] += 1
        adaptive = evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []
        counters["adaptive_review_total"] += len(adaptive)
        for factor in evidence.get("factors") or []:
            if not isinstance(factor, dict):
                continue
            key = factor.get("key") or ""
            if not key:
                continue
            bucket = factor_totals.setdefault(key, {"score_total": 0.0, "rows": 0, "missing": 0})
            bucket["score_total"] += number(factor.get("score"))
            bucket["rows"] += 1
            if factor.get("missing_inputs"):
                bucket["missing"] += 1
        for check in evidence.get("cross_evidence_checks") or []:
            if not isinstance(check, dict):
                continue
            status = check.get("status") or ""
            if status == "supported":
                counters["supported_cross_evidence_count"] += 1
            elif status == "conflict":
                counters["conflict_cross_evidence_count"] += 1
                counters["unresolved_cross_evidence_count"] += 1
            elif status == "needs_ai_review":
                counters["needs_review_cross_evidence_count"] += 1
                counters["unresolved_cross_evidence_count"] += 1
            elif status == "missing":
                counters["missing_cross_evidence_count"] += 1
                counters["unresolved_cross_evidence_count"] += 1
    factor_summary = []
    for key, value in sorted(factor_totals.items()):
        rows = int_or_zero(value.get("rows"))
        factor_summary.append({
            "key": key,
            "average_score": round(number(value.get("score_total")) / rows, 1) if rows else 0.0,
            "rows": rows,
            "missing_rows": int_or_zero(value.get("missing")),
        })
    counters["factor_summary"] = factor_summary
    return counters


def compact_automatic_subtraction(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    values = summary.get("excluded_preview") if isinstance(summary.get("excluded_preview"), list) else []
    return {
        "count": int_or_zero(summary.get("overflow_count")),
        "evidence_gap_count": int_or_zero(summary.get("automatic_subtraction_evidence_gap_count")),
        "conflict_count": int_or_zero(summary.get("automatic_subtraction_conflict_count")),
        "adaptive_review_count": int_or_zero(summary.get("automatic_subtraction_adaptive_review_count")),
        "preview": [compact_subtraction_item(item) for item in values[:15] if isinstance(item, dict)],
    }


def compact_subtraction_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "rank": int_or_zero(item.get("plan_rank")),
        "source": item.get("plan_source_label") or item.get("plan_source") or "",
        "reason": item.get("subtraction_reason") or item.get("why_excluded") or "",
        "evidence_gaps": list_text(item.get("subtraction_evidence_gaps"), 8),
        "next_action": item.get("subtraction_next_action") or "",
        "evidence_score": number(item.get("preselection_evidence_score")),
        "rank_adjustment": number(item.get("preselection_rank_adjustment")),
    }


def compact_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    suggestion = item.get("suggestion") if isinstance(item.get("suggestion"), dict) else {}
    point_basis = item.get("point_basis") if isinstance(item.get("point_basis"), dict) else {}
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "role": "recommended_holding" if item.get("plan_core") else "extended_review",
        "rank": int_or_zero(item.get("plan_rank")),
        "source": item.get("plan_source_label") or item.get("plan_source") or "",
        "plan_reason": item.get("plan_reason") or "",
        "latest_price": number(item.get("latest_price")),
        "price_source": item.get("price_source_label") or item.get("price_source") or "",
        "position": int_or_zero(item.get("position")),
        "available_position": int_or_zero(item.get("available_position")),
        "candidate_score": number(item.get("candidate_score")),
        "preselection": {
            "score": number(item.get("preselection_evidence_score")),
            "confidence": item.get("preselection_evidence_confidence") or "",
            "rank_adjustment": number(item.get("preselection_rank_adjustment")),
            "supported": int_or_zero(item.get("preselection_supported_count")),
            "conflict": int_or_zero(item.get("preselection_conflict_count")),
            "needs_review": int_or_zero(item.get("preselection_needs_review_count")),
            "missing": int_or_zero(item.get("preselection_missing_count")),
            "adaptive_review_count": int_or_zero(item.get("preselection_adaptive_review_count")),
            "summary": item.get("preselection_evidence_summary") or "",
            "adaptive_review_summary": item.get("preselection_adaptive_review_summary") or "",
        },
        "scan_levels": {
            "buy_price": number(suggestion.get("planned_buy_price")),
            "buy_shares": int_or_zero(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares")),
            "buy_value": number(suggestion.get("planned_buy_value")),
            "sell_price": number(suggestion.get("planned_sell_price")),
            "sell_shares": int_or_zero(suggestion.get("sell_shares")),
            "risk_price": number(suggestion.get("planned_risk_price")),
            "risk_shares": int_or_zero(suggestion.get("risk_shares")),
        },
        "decision_evidence": {
            "basis_version": evidence.get("basis_version") or "",
            "score": number(evidence.get("score")),
            "confidence": evidence.get("confidence") or "",
            "summary": evidence.get("rationale_summary") or evidence.get("cross_evidence_summary") or "",
            "priority_status": build_evidence_priority_status(evidence, point_basis, limit=6),
            "missing_inputs": list_text(evidence.get("missing_inputs"), 10),
            "missing_cross_checks": list_text(evidence.get("missing_cross_checks"), 10),
            "factor_scores": compact_factor_scores(evidence),
            "cross_evidence": compact_cross_evidence(evidence),
            "adaptive_review": compact_adaptive_review(evidence),
            "ai_review_questions": list_text(evidence.get("ai_review_questions"), 8),
        },
        "point_basis": {
            "summary": point_basis.get("summary") or "",
            "activity_status": point_basis.get("activity_status") or "",
            "buy_status": (point_basis.get("buy") or {}).get("status") if isinstance(point_basis.get("buy"), dict) else "",
            "sell_status": (point_basis.get("sell") or {}).get("status") if isinstance(point_basis.get("sell"), dict) else "",
            "risk_status": (point_basis.get("risk") or {}).get("status") if isinstance(point_basis.get("risk"), dict) else "",
        },
    }


def compact_factor_scores(evidence):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    result = []
    for factor in evidence.get("factors") or []:
        if not isinstance(factor, dict):
            continue
        result.append({
            "key": factor.get("key") or "",
            "label": factor.get("label") or factor.get("key") or "",
            "weight": int_or_zero(factor.get("weight")),
            "score": number(factor.get("score")),
            "missing_inputs": list_text(factor.get("missing_inputs"), 4),
            "evidence": list_text(factor.get("evidence"), 4),
        })
    return result


def compact_cross_evidence(evidence):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    result = []
    for item in evidence.get("cross_evidence_checks") or []:
        if not isinstance(item, dict):
            continue
        result.append({
            "key": item.get("key") or "",
            "label": item.get("label") or "",
            "priority": int_or_zero(item.get("priority")),
            "status": item.get("status") or "",
            "finding": item.get("finding") or "",
            "questions": list_text(item.get("ai_questions"), 3),
        })
    return result


def compact_adaptive_review(evidence):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    queue = evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []
    return {
        "version": evidence.get("adaptive_review_version") or "",
        "summary": evidence.get("adaptive_review_summary") or "",
        "count": len(queue),
        "items": [
            {
                "key": item.get("key") or "",
                "priority": int_or_zero(item.get("priority")),
                "category": item.get("category") or "",
                "title": item.get("title") or "",
                "why": item.get("why") or "",
                "question": item.get("ai_question") or "",
                "required_evidence": list_text(item.get("required_evidence"), 5),
            }
            for item in queue[:6]
            if isinstance(item, dict)
        ],
    }


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    ensure_parent(path)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)


def write_markdown(path, report):
    # type: (Path, Dict[str, Any]) -> None
    ensure_parent(path)
    lines = build_markdown(report)
    with path.open("w", encoding="utf-8") as handle:
        handle.write("\n".join(lines).rstrip() + "\n")


def build_markdown(report):
    # type: (Dict[str, Any]) -> List[str]
    summary = report.get("summary") or {}
    official = report.get("official_workflow") or {}
    activity = report.get("activity_evidence") or {}
    evidence_status = report.get("evidence_status") or {}
    lines = [
        "# AShare Copilot 选股依据报告",
        "",
        "- 生成时间：{}（{}）".format(report.get("generated_at"), report.get("time_zone_label")),
        "- 推荐持仓：{} / {}；总复核：{} / {}；自动减法：{}".format(
            summary.get("recommended_holding_count"),
            summary.get("recommended_holding_limit"),
            summary.get("review_row_count"),
            summary.get("review_row_limit"),
            summary.get("automatic_subtraction_count"),
        ),
        "- 正式状态：{}；冻结计划：{} / AI {}".format(
            summary.get("decision_status_label") or summary.get("decision_status") or "--",
            "official" if official.get("frozen_official") else "missing_or_draft",
            official.get("frozen_ai_status") or "--",
        ),
        "- 委托/成交证据：{}；{}；快照代码 {}；历史快照 {}".format(
            activity.get("label") or activity.get("status") or "--",
            activity.get("message") or "--",
            activity.get("snapshot_code_count"),
            activity.get("archive_snapshot_count"),
        ),
        "- 互证状态：支持 {}；冲突 {}；待 AI/人工 {}；缺失 {}；自适应复核 {}".format(
            evidence_status.get("supported_cross_evidence_count"),
            evidence_status.get("conflict_cross_evidence_count"),
            evidence_status.get("needs_review_cross_evidence_count"),
            evidence_status.get("missing_cross_evidence_count"),
            evidence_status.get("adaptive_review_total"),
        ),
        "",
        "## 依据优先级",
        "",
    ]
    contract = report.get("decision_basis_contract") or {}
    if contract:
        cadence = contract.get("cadence") or {}
        ai_policy = contract.get("ai_policy") or {}
        activity_policy = contract.get("historical_activity_policy") or {}
        broker_support = activity_policy.get("broker_support_request") if isinstance(activity_policy.get("broker_support_request"), dict) else {}
        lines.extend([
            "## 选股依据与节奏契约",
            "",
            "- 状态：{} / {}".format(contract.get("status") or "--", contract.get("version") or "--"),
            "- 正式节奏：{}；盘中角色：{}；盘中重算改变正式计划：{}".format(
                cadence.get("official_plan_frequency") or "--",
                cadence.get("intraday_live_plan_role") or "--",
                cadence.get("intraday_recompute_can_change_official_plan"),
            ),
            "- AI 门槛：盘前计划 {}；盘前报告 {}；盘后学习 {}；AI 主动补充对照 {}".format(
                ai_policy.get("premarket_plan_requires_ai"),
                ai_policy.get("premarket_brief_requires_ai"),
                ai_policy.get("postmarket_learning_requires_ai"),
                ai_policy.get("must_add_context_specific_cross_check"),
            ),
            "- 历史委托/成交：{}；券商历史回填 {}；缺失 activity 作为证据缺口 {}".format(
                activity_policy.get("source") or "--",
                activity_policy.get("broker_historical_backfill_available"),
                activity_policy.get("missing_activity_is_evidence_gap"),
            ),
            "- 说明：{}".format(contract.get("summary") or contract.get("official_workflow_policy") or "--"),
            "",
        ])
        if broker_support:
            lines.extend([
                "- Broker/QMT support request: {}; not requested: {}; first question: {}".format(
                    broker_support.get("requested_capability") or "--",
                    " / ".join(broker_support.get("not_requested") or []) if broker_support else "--",
                    (broker_support.get("questions") or ["--"])[0] if isinstance(broker_support.get("questions"), list) else "--",
                ),
                "",
            ])
    for item in report.get("basis_priority") or []:
        lines.append(
            "- {}. {}（权重 {}，{}）".format(
                item.get("priority"),
                item.get("label") or item.get("key"),
                item.get("weight"),
                item.get("role") or "--",
            )
        )
    lines.extend(["", "## 必须互证", ""])
    for item in report.get("cross_check_requirements") or []:
        lines.append("- {}. {}".format(item.get("priority"), item.get("label")))
    lines.extend(["", "## 推荐持仓明细", ""])
    append_item_section(lines, report.get("recommended_items") or [])
    if report.get("extended_review_items"):
        lines.extend(["", "## 扩展仅复核", ""])
        append_item_section(lines, report.get("extended_review_items") or [])
    subtraction = report.get("automatic_subtraction") or {}
    if subtraction.get("preview"):
        lines.extend(["", "## 今日自动减法", ""])
        for item in subtraction.get("preview") or []:
            lines.append(
                "- #{} {} {}：{}；待补 {}；下一步 {}".format(
                    item.get("rank") or "--",
                    item.get("code") or "--",
                    item.get("name") or "",
                    item.get("reason") or "--",
                    " / ".join(item.get("evidence_gaps") or []) or "--",
                    item.get("next_action") or "--",
                )
            )
    lines.extend(["", "## 边界", "", report.get("disclaimer") or "只读报告。"])
    return lines


def append_item_section(lines, items):
    # type: (List[str], List[Dict[str, Any]]) -> None
    if not items:
        lines.append("暂无。")
        return
    for item in items:
        evidence = item.get("decision_evidence") or {}
        levels = item.get("scan_levels") or {}
        preselection = item.get("preselection") or {}
        point = item.get("point_basis") or {}
        lines.append(
            "### #{} {} {}".format(
                item.get("rank") or "--",
                item.get("code") or "--",
                item.get("name") or "",
            )
        )
        lines.append(
            "- 角色：{}；来源：{}；价格：{}（{}）；持仓/可用：{} / {}".format(
                item.get("role"),
                item.get("source") or "--",
                format_number(item.get("latest_price")),
                item.get("price_source") or "--",
                item.get("position"),
                item.get("available_position"),
            )
        )
        lines.append(
            "- 扫描点位：买 {} / {} 股；止盈 {} / {} 股；风控 {} / {} 股".format(
                format_number(levels.get("buy_price")),
                levels.get("buy_shares"),
                format_number(levels.get("sell_price")),
                levels.get("sell_shares"),
                format_number(levels.get("risk_price")),
                levels.get("risk_shares"),
            )
        )
        lines.append(
            "- 入选/减法依据：{}；证据预审 {} {}，排序 {}，支持/冲突/待审/缺失 {}/{}/{}/{}".format(
                item.get("plan_reason") or "--",
                format_number(preselection.get("score")),
                preselection.get("confidence") or "",
                format_signed(preselection.get("rank_adjustment")),
                preselection.get("supported"),
                preselection.get("conflict"),
                preselection.get("needs_review"),
                preselection.get("missing"),
            )
        )
        lines.append(
            "- 多因素依据：{} {}；{}".format(
                format_number(evidence.get("score")),
                evidence.get("confidence") or "",
                evidence.get("summary") or "--",
            )
        )
        priority_status = evidence.get("priority_status") if isinstance(evidence.get("priority_status"), dict) else {}
        if priority_status.get("text"):
            lines.append("- 依据优先级状态：{}".format(priority_status.get("text")))
        if evidence.get("missing_inputs") or evidence.get("missing_cross_checks"):
            lines.append(
                "- 缺口：输入 {}；互证 {}".format(
                    " / ".join(evidence.get("missing_inputs") or []) or "--",
                    " / ".join(evidence.get("missing_cross_checks") or []) or "--",
                )
            )
        unresolved = [
            value for value in evidence.get("cross_evidence") or []
            if value.get("status") in ("conflict", "needs_ai_review", "missing")
        ]
        if unresolved:
            lines.append("- 待复核互证：{}".format("；".join(
                "{}={}".format(value.get("label") or value.get("key"), value.get("status"))
                for value in unresolved[:4]
            )))
        adaptive = evidence.get("adaptive_review") or {}
        if adaptive.get("items"):
            lines.append("- AI 需追问：{}".format("；".join(
                value.get("question") or value.get("title") or value.get("key")
                for value in adaptive.get("items")[:3]
            )))
        if point.get("summary"):
            lines.append("- 点位依据：{}；买/卖/风控状态：{} / {} / {}".format(
                point.get("summary"),
                point.get("buy_status") or "--",
                point.get("sell_status") or "--",
                point.get("risk_status") or "--",
            ))
        lines.append("")


def ensure_parent(path):
    # type: (Path) -> None
    parent = path.parent
    if parent and not parent.exists():
        parent.mkdir(parents=True, exist_ok=True)


def list_text(value, limit):
    # type: (Any, int) -> List[str]
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item or "").strip()][:limit]


def compact_broker_support_request(request):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(request, dict) or not request:
        return {}
    questions = request.get("questions") if isinstance(request.get("questions"), list) else []
    not_requested = request.get("not_requested") if isinstance(request.get("not_requested"), list) else []
    current_observation = request.get("current_observation") if isinstance(request.get("current_observation"), dict) else {}
    requested_capability = str(request.get("requested_capability") or "").strip()
    purpose = str(request.get("purpose") or "").strip()
    safe_note = str(request.get("safe_note") or "").strip()
    if not (requested_capability or questions or not_requested or current_observation):
        return {}
    return {
        "available": True,
        "purpose": purpose[:260],
        "requested_capability": requested_capability[:320],
        "not_requested": [str(item or "")[:80] for item in not_requested[:10] if str(item or "").strip()],
        "questions": [str(item or "")[:260] for item in questions[:8] if str(item or "").strip()],
        "current_observation": {
            str(key): value
            for key, value in current_observation.items()
            if isinstance(value, (str, int, float, bool)) or value is None
        },
        "safe_note": safe_note[:260],
    }


def number(value):
    # type: (Any) -> float
    try:
        return float(value or 0)
    except Exception:
        return 0.0


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(float(value or 0))
    except Exception:
        return 0


def format_number(value):
    # type: (Any) -> str
    value = number(value)
    if value == 0:
        return "0"
    return "{:.3f}".format(value).rstrip("0").rstrip(".")


def format_signed(value):
    # type: (Any) -> str
    value = number(value)
    return "{:+.1f}".format(value)


if __name__ == "__main__":
    sys.exit(main())
