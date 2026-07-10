import argparse
import json
import os
import sys

from ai.openai_analyzer import analyze_decision_package
from ai.readiness import build_ai_readiness_status
from analysis.review_contract import build_ai_review_contract
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    apply_smoke_defaults()
    readiness = build_ai_readiness_status()
    smoke_model = os.getenv("OPENAI_SMOKE_MODEL") or "gpt-5.4-mini"

    if not args.confirm_ai_call:
        print(json.dumps({
            "ok": False,
            "status": "confirmation_required",
            "message": "Add --confirm-ai-call only when you intentionally want to call OpenAI with a compact test package.",
            "smoke_model": smoke_model,
            "readiness": compact_readiness(readiness),
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 2

    if not readiness.get("can_request_ai"):
        print(json.dumps({
            "ok": False,
            "status": "ai_not_ready",
            "message": "AI is not ready. Fill .env OPENAI_API_KEY and set ASHARE_COPILOT_AI_ENABLED=1 first.",
            "smoke_model": smoke_model,
            "readiness": compact_readiness(readiness),
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 1

    package = build_smoke_package()
    os.environ["OPENAI_MODEL"] = smoke_model
    review = analyze_decision_package(package, kind="premarket_holding_plan", enabled=True)
    api_call_completed = review.get("status") in ("ok", "quality_failed")
    print(json.dumps({
        "ok": api_call_completed,
        "status": review.get("status"),
        "quality_gate_passed": bool((review.get("quality_gate") or {}).get("passed")),
        "model": review.get("model"),
        "request_timeout_seconds": review.get("request_timeout_seconds"),
        "max_output_tokens": review.get("max_output_tokens"),
        "reasoning_effort": review.get("reasoning_effort"),
        "requested_reasoning_effort": review.get("requested_reasoning_effort"),
        "reasoning_effort_normalized": bool(review.get("reasoning_effort_normalized")),
        "reasoning_effort_normalization_reason": review.get("reasoning_effort_normalization_reason"),
        "kind": review.get("kind"),
        "review_protocol_version": review.get("review_protocol_version"),
        "quality_gate": review.get("quality_gate"),
        "summary_preview": str(review.get("summary") or "")[:1200],
        "raw_response_id": review.get("raw_response_id"),
        "safety": {
            "test_package_only": True,
            "qmt_account_read": False,
            "broker_action": False,
            "raw_tick_stream_sent": False,
            "credentials_sent": False,
        },
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if api_call_completed else 3


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot compact AI smoke test")
    parser.add_argument("--confirm-ai-call", action="store_true", help="actually call OpenAI with a compact local test package")
    return parser.parse_args()


def apply_smoke_defaults():
    # type: () -> None
    os.environ.setdefault("OPENAI_SMOKE_MODEL", "gpt-5.4-mini")
    os.environ.setdefault("OPENAI_REASONING_EFFORT", "low")
    os.environ.setdefault("OPENAI_MAX_OUTPUT_TOKENS", "6000")
    os.environ.setdefault("OPENAI_REQUEST_TIMEOUT_SECONDS", "180")


def compact_readiness(readiness):
    # type: (dict) -> dict
    env = readiness.get("environment") if isinstance(readiness.get("environment"), dict) else {}
    return {
        "status": readiness.get("status"),
        "can_request_ai": bool(readiness.get("can_request_ai")),
        "enabled_flag_active": bool(env.get("enabled_flag_active")),
        "api_key_present": bool(env.get("api_key_present")),
        "api_key_value_returned": False,
        "model": env.get("model"),
        "missing_requirements": readiness.get("missing_requirements") or [],
        "no_network_call": readiness.get("no_network_call"),
    }


def build_smoke_package():
    # type: () -> dict
    summary = {
        "recommended_holding_count": 1,
        "recommended_holding_limit": 8,
        "included_count": 1,
        "max_items": 15,
        "overflow_count": 2,
        "recommended_from_candidate_signal_only": True,
        "buy_allocation_requires_candidate_signal": True,
        "buy_allocation_core_only": True,
        "activity_evidence_status": "missing",
        "activity_evidence_label": "只读委托/成交证据缺口",
        "activity_evidence_message": "这是冒烟测试包，没有读取 QMT 委托或成交。",
        "activity_snapshot_code_count": 0,
        "activity_historical_code_count": 0,
    }
    return {
        "test_type": "ai_smoke_test_compact_package",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "decision_status": "local_test_pending_ai_review",
        "official_manual_reference": False,
        "decision_review_contract": build_ai_review_contract("premarket_holding_plan", summary),
        "holding_plan_governance": {
            "recommended_holding_count": 1,
            "recommended_holding_target": 8,
            "review_row_count": 1,
            "review_row_limit": 15,
            "sample_pool_boundary": "observation_pool_is_sample_only",
        },
        "activity_evidence": {
            "status": "missing",
            "message": "No QMT order/trade activity is included in this smoke test.",
        },
        "recommended_items": [
            {
                "code": "600000.SH",
                "name": "AI冒烟测试样本",
                "plan_core": True,
                "latest_price": 10.0,
                "position": 0,
                "available_position": 0,
                "candidate_score": 88.0,
                "levels": {
                    "buy": "9.80 / 100 shares",
                    "sell": "10.80 / sellable only",
                    "risk": "9.30 / sellable only",
                },
                "evidence": {
                    "position_cash_and_risk": "No real position. This is only a compact package safety test.",
                    "historical_price_action": "Local daily-bar trend placeholder says price is above short moving average.",
                    "sector_market_structure": "Sector comparison is intentionally marked as needing review.",
                    "global_macro_and_news": "Macro/news evidence is intentionally missing and must be called out.",
                    "company_fundamentals_events": "Company report evidence is intentionally missing and must be called out.",
                    "trading_memory_and_activity": "No order/trade activity or learning sample is present.",
                },
                "cross_evidence_checks": [
                    "公司事件/业绩报告 对照 当前股价位置：missing",
                    "新闻/风险/国际市场 对照 当前股价位置：missing",
                    "股价变化/历史盘面 对照 新闻事件：needs_ai_review",
                    "行业/大盘/板块结构 对照 个股走势：needs_ai_review",
                    "只读委托/成交活动 对照 当前持仓计划：missing",
                    "历史复盘/交易记忆 对照 当前入选理由：missing",
                ],
                "scenario_plan": {
                    "pullback_buy": "Only discuss as manual review. Do not output broker instructions.",
                    "strength_take_profit_or_t": "Only discuss invalidation and postmarket review points.",
                    "downside_risk": "Only discuss risk observation, not an executable stop order.",
                },
            }
        ],
        "required_review": [
            "Use the required Chinese sections.",
            "Explicitly mark missing company/news/activity/memory evidence as gaps.",
            "Add one extra context-specific cross-check.",
            "Do not provide broker instructions or executable trading commands.",
        ],
        "disclaimer": "This smoke test contains no real QMT account, no raw tick stream, and no broker action.",
    }


if __name__ == "__main__":
    sys.exit(main())
