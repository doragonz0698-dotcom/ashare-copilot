from pathlib import Path
from typing import Any, Dict, List

import yaml


HISTORICAL_ACTIVITY_CONTRACT_VERSION = "2026-07-05-historical-activity-evidence-contract-v1"
DEFAULT_MIN_DISTINCT_ARCHIVE_DAYS = 20
PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_HISTORICAL_ACTIVITY_CONTRACT_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "historical-activity-contract-latest.yaml"

ALLOWED_HISTORICAL_ACTIVITY_SOURCES = [
    "successful_daily_readonly_activity_archives",
    "broker_verified_readonly_historical_backfill_api",
]

FORBIDDEN_HISTORICAL_ACTIVITY_SUBSTITUTES = [
    "holdings_snapshot",
    "available_cash",
    "current_positions",
    "quote_snapshots_or_ticks",
    "activity_refresh_status",
    "activity_failure_report",
    "qmt_support_request",
    "activity_parser_probe",
    "screenshots_or_manual_notes",
    "empty_archive_index",
    "non_date_matched_activity_archive",
    "ai_text_or_reasoning",
    "generated_gap_reports",
]


def build_historical_activity_contract(interface_report=None, archive_index=None, parser_probe=None, min_distinct_days=DEFAULT_MIN_DISTINCT_ARCHIVE_DAYS):
    # type: (Any, Any, Any, int) -> Dict[str, Any]
    interface_data = interface_report if isinstance(interface_report, dict) else {}
    archive_data = archive_index if isinstance(archive_index, dict) else {}
    parser_data = parser_probe if isinstance(parser_probe, dict) else {}

    capability = dict_or_empty(interface_data.get("xttrader_interface_capability"))
    history_policy = dict_or_empty(interface_data.get("history_policy"))
    archive_coverage = dict_or_empty(archive_data.get("coverage"))
    archive_policy = dict_or_empty(archive_data.get("policy"))
    parser_safety = dict_or_empty(parser_data.get("safety_boundary"))

    required_days = int_number(
        archive_coverage.get("min_distinct_archive_days_required")
        or archive_policy.get("min_distinct_archive_days_required")
        or min_distinct_days
        or DEFAULT_MIN_DISTINCT_ARCHIVE_DAYS
    )
    distinct_days = int_number(archive_coverage.get("distinct_archive_days"))
    code_count = int_number(archive_coverage.get("code_count"))
    archive_policy_ready = bool(archive_coverage.get("archive_policy_ready")) and distinct_days >= required_days and code_count > 0
    broker_backfill_available = bool(
        capability.get("broker_historical_backfill_available")
        or history_policy.get("broker_historical_backfill_available")
    )
    verified_historical_backfill = bool(
        capability.get("verified_historical_backfill")
        or history_policy.get("verified_historical_backfill")
    )
    current_day_methods_ready = bool(
        history_policy.get("current_day_methods_ready")
        or (
            capability.get("has_query_stock_orders")
            and capability.get("has_query_stock_trades")
        )
    )
    parser_ready = bool(parser_data.get("parser_ready"))
    parser_safe = bool(
        parser_safety.get("read_only_report")
        and parser_safety.get("offline_synthetic_cases_only")
        and parser_safety.get("does_not_connect_qmt")
        and parser_safety.get("does_not_query_accounts")
        and parser_safety.get("does_not_read_orders")
        and parser_safety.get("does_not_read_trades")
        and parser_safety.get("does_not_call_ai")
        and parser_safety.get("does_not_create_orders")
        and parser_safety.get("does_not_cancel_orders")
    )

    current_state = {
        "interface_report_available": bool(interface_data),
        "archive_index_available": bool(archive_data),
        "parser_probe_available": bool(parser_data),
        "current_day_methods_ready": current_day_methods_ready,
        "broker_historical_backfill_available": broker_backfill_available,
        "verified_historical_backfill": verified_historical_backfill,
        "archive_count": int_number(archive_coverage.get("archive_count")),
        "distinct_archive_days": distinct_days,
        "required_distinct_archive_days": required_days,
        "archive_policy_ready": archive_policy_ready,
        "code_count": code_count,
        "order_count": int_number(archive_coverage.get("order_count")),
        "trade_count": int_number(archive_coverage.get("trade_count")),
        "latest_archive_date": str(archive_coverage.get("latest_archive_date") or ""),
        "archive_day_sample": list_or_empty(archive_coverage.get("archive_day_sample")),
        "parser_ready": parser_ready,
        "parser_safe_offline_probe": parser_safe,
        "evidence_ready": bool(verified_historical_backfill or archive_policy_ready),
        "evidence_level": "ready" if bool(verified_historical_backfill or archive_policy_ready) else "missing",
    }

    return {
        "version": HISTORICAL_ACTIVITY_CONTRACT_VERSION,
        "required": True,
        "purpose": (
            "Define exactly what may count as historical read-only order/trade activity evidence, "
            "and keep forbidden substitutes from being interpreted as behavior history."
        ),
        "allowed_sources": build_allowed_sources(required_days),
        "forbidden_substitutes": build_forbidden_substitutes(),
        "current_state": current_state,
        "proof_requirements": {
            "historical_behavior_requirement": (
                "Historical order/trade behavior requires either successful read-only activity archives "
                "from at least {} distinct trading days with code coverage, or a broker-verified read-only "
                "historical order/trade backfill API."
            ).format(required_days),
            "date_matched_activity_requirement": (
                "A target-day order/trade claim requires the current-day snapshot or a date-matched archive "
                "covering that code."
            ),
            "per_code_requirement": (
                "Per-code historical evidence must include date coverage plus order/trade counts, direction "
                "status counts, and latest compact order/trade snippets when available."
            ),
            "empty_or_failed_requirement": (
                "Empty indexes, failed probes, refresh status, and support diagnostics must remain evidence gaps."
            ),
        },
        "claim_policy": {
            "missing_activity_is_not_no_activity": True,
            "empty_archive_index_is_not_no_activity": True,
            "method_introspection_is_not_activity_evidence": True,
            "parser_probe_is_not_activity_evidence": True,
            "failure_report_is_diagnostic_only": True,
            "support_request_is_diagnostic_only": True,
            "non_date_matched_archive_is_historical_context_only": True,
            "ai_may_not_fill_missing_activity_evidence": True,
        },
        "safety_boundary": {
            "read_only_contract": True,
            "does_not_query_qmt": True,
            "does_not_query_accounts": True,
            "does_not_read_positions": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "contract_is_not_activity_evidence": True,
        },
    }


def build_allowed_sources(required_days):
    # type: (int) -> List[Dict[str, Any]]
    return [
        {
            "key": "successful_daily_readonly_activity_archives",
            "accepted": True,
            "required_proof": [
                "source=qmt_readonly_activity or equivalent validated snapshot shape",
                "timestamp or generated_at with extractable trading date",
                "summary_by_code with order/trade coverage",
                "{} distinct archive days for behavior-level history".format(int(required_days or DEFAULT_MIN_DISTINCT_ARCHIVE_DAYS)),
            ],
        },
        {
            "key": "broker_verified_readonly_historical_backfill_api",
            "accepted": True,
            "required_proof": [
                "Broker/QMT support confirms a read-only historical order/trade method",
                "method is query/get/fetch style and does not submit, cancel, stage, or route orders",
                "local proof report marks verified_historical_backfill=True",
            ],
        },
    ]


def build_forbidden_substitutes():
    # type: () -> List[Dict[str, Any]]
    reasons = {
        "holdings_snapshot": "Holdings show current position state, not order/trade behavior history.",
        "available_cash": "Cash constrains plans but does not prove orders, trades, cancels, or no activity.",
        "current_positions": "Positions cannot distinguish buys, sells, cancellations, or failed entrusts.",
        "quote_snapshots_or_ticks": "Quotes prove market data only, not account activity.",
        "activity_refresh_status": "Refresh status is an attempt log, not successful order/trade evidence.",
        "activity_failure_report": "Failure diagnostics explain a gap but cannot close it.",
        "qmt_support_request": "Support handoff text is diagnostic only.",
        "activity_parser_probe": "Parser tests synthetic strings and does not read QMT activity.",
        "screenshots_or_manual_notes": "Manual notes can guide review but are not structured evidence.",
        "empty_archive_index": "An empty ledger means missing evidence, not no orders or no trades.",
        "non_date_matched_activity_archive": "Older archives can inform behavior context but cannot prove target-day activity.",
        "ai_text_or_reasoning": "AI cannot fabricate missing broker evidence.",
        "generated_gap_reports": "Reports expose gaps; they are not underlying activity evidence.",
    }
    return [
        {
            "key": key,
            "accepted": False,
            "reason": reasons.get(key) or "Not an accepted historical activity evidence source.",
        }
        for key in FORBIDDEN_HISTORICAL_ACTIVITY_SUBSTITUTES
    ]


def compact_historical_activity_contract_for_ai(contract):
    # type: (Any) -> Dict[str, Any]
    data = contract if isinstance(contract, dict) else {}
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "allowed_source_keys": [item.get("key") for item in list_or_empty(data.get("allowed_sources")) if isinstance(item, dict)],
        "forbidden_substitute_keys": [item.get("key") for item in list_or_empty(data.get("forbidden_substitutes")) if isinstance(item, dict)],
        "current_state": dict_or_empty(data.get("current_state")),
        "claim_policy": dict_or_empty(data.get("claim_policy")),
        "safety_boundary": dict_or_empty(data.get("safety_boundary")),
    }


def load_historical_activity_contract_report(path=None):
    # type: (Any) -> Dict[str, Any]
    target = Path(path) if path else DEFAULT_HISTORICAL_ACTIVITY_CONTRACT_REPORT
    if not target.exists() or not target.is_file():
        return {
            "available": False,
            "path": str(target),
            "contract_ok": False,
            "summary": {},
            "contract": {},
            "policy": "Historical activity contract report is missing; keep historical order/trade evidence as a gap.",
        }
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {
            "available": False,
            "path": str(target),
            "contract_ok": False,
            "summary": {},
            "contract": {},
            "error": str(exc),
            "policy": "Historical activity contract report could not be parsed; keep historical order/trade evidence as a gap.",
        }
    if not isinstance(data, dict):
        data = {}
    data["available"] = bool(data)
    data["path"] = str(target)
    return data


def compact_historical_activity_contract_report_for_ai(report):
    # type: (Any) -> Dict[str, Any]
    data = report if isinstance(report, dict) else {}
    if isinstance(data.get("allowed_source_keys"), list) and isinstance(data.get("forbidden_substitute_keys"), list):
        summary = dict_or_empty(data.get("summary"))
        return {
            "available": bool(data.get("available", bool(data))),
            "path": data.get("path") or "",
            "generated_at": data.get("generated_at") or "",
            "contract_ok": bool(data.get("contract_ok")),
            "contract_version": data.get("contract_version") or "",
            "summary": {
                "evidence_ready": bool(summary.get("evidence_ready")),
                "evidence_level": summary.get("evidence_level") or "",
                "distinct_archive_days": int_number(summary.get("distinct_archive_days")),
                "required_distinct_archive_days": int_number(summary.get("required_distinct_archive_days")),
                "archive_policy_ready": bool(summary.get("archive_policy_ready")),
                "code_count": int_number(summary.get("code_count")),
                "order_count": int_number(summary.get("order_count")),
                "trade_count": int_number(summary.get("trade_count")),
                "broker_historical_backfill_available": bool(summary.get("broker_historical_backfill_available")),
                "verified_historical_backfill": bool(summary.get("verified_historical_backfill")),
                "parser_ready": bool(summary.get("parser_ready")),
            },
            "allowed_source_keys": data.get("allowed_source_keys") or [],
            "forbidden_substitute_keys": data.get("forbidden_substitute_keys") or [],
            "claim_policy": dict_or_empty(data.get("claim_policy")),
            "safety_boundary": dict_or_empty(data.get("safety_boundary")),
            "policy": data.get("policy") or "This is source-governance proof only; it is not historical activity evidence.",
        }
    contract = dict_or_empty(data.get("contract"))
    summary = dict_or_empty(data.get("summary"))
    compact_contract = compact_historical_activity_contract_for_ai(contract)
    return {
        "available": bool(data.get("available", bool(data))),
        "path": data.get("path") or "",
        "generated_at": data.get("generated_at") or "",
        "contract_ok": bool(data.get("contract_ok")) and historical_activity_contract_ok(contract),
        "contract_version": data.get("contract_version") or contract.get("version") or "",
        "summary": {
            "evidence_ready": bool(summary.get("evidence_ready")),
            "evidence_level": summary.get("evidence_level") or "",
            "distinct_archive_days": int_number(summary.get("distinct_archive_days")),
            "required_distinct_archive_days": int_number(summary.get("required_distinct_archive_days")),
            "archive_policy_ready": bool(summary.get("archive_policy_ready")),
            "code_count": int_number(summary.get("code_count")),
            "order_count": int_number(summary.get("order_count")),
            "trade_count": int_number(summary.get("trade_count")),
            "broker_historical_backfill_available": bool(summary.get("broker_historical_backfill_available")),
            "verified_historical_backfill": bool(summary.get("verified_historical_backfill")),
            "parser_ready": bool(summary.get("parser_ready")),
        },
        "allowed_source_keys": compact_contract.get("allowed_source_keys") or [],
        "forbidden_substitute_keys": compact_contract.get("forbidden_substitute_keys") or [],
        "claim_policy": compact_contract.get("claim_policy") or {},
        "safety_boundary": compact_contract.get("safety_boundary") or {},
        "policy": "This is source-governance proof only; it is not historical activity evidence.",
    }


def historical_activity_contract_ok(contract):
    # type: (Any) -> bool
    data = contract if isinstance(contract, dict) else {}
    allowed = set()
    for item in list_or_empty(data.get("allowed_sources")):
        if isinstance(item, dict) and item.get("accepted") is True:
            allowed.add(str(item.get("key") or ""))
    forbidden = set()
    for item in list_or_empty(data.get("forbidden_substitutes")):
        if isinstance(item, dict) and item.get("accepted") is False:
            forbidden.add(str(item.get("key") or ""))
    policy = dict_or_empty(data.get("claim_policy"))
    safety = dict_or_empty(data.get("safety_boundary"))
    return bool(
        data.get("version") == HISTORICAL_ACTIVITY_CONTRACT_VERSION
        and data.get("required") is True
        and all(key in allowed for key in ALLOWED_HISTORICAL_ACTIVITY_SOURCES)
        and all(key in forbidden for key in FORBIDDEN_HISTORICAL_ACTIVITY_SUBSTITUTES)
        and policy.get("missing_activity_is_not_no_activity") is True
        and policy.get("empty_archive_index_is_not_no_activity") is True
        and policy.get("method_introspection_is_not_activity_evidence") is True
        and policy.get("parser_probe_is_not_activity_evidence") is True
        and policy.get("failure_report_is_diagnostic_only") is True
        and policy.get("support_request_is_diagnostic_only") is True
        and policy.get("ai_may_not_fill_missing_activity_evidence") is True
        and safety.get("read_only_contract") is True
        and safety.get("does_not_query_qmt") is True
        and safety.get("does_not_query_accounts") is True
        and safety.get("does_not_read_orders") is True
        and safety.get("does_not_read_trades") is True
        and safety.get("does_not_call_ai") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
        and safety.get("does_not_read_credentials") is True
        and safety.get("contract_is_not_activity_evidence") is True
    )


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def int_number(value):
    # type: (Any) -> int
    try:
        if value is None or value == "":
            return 0
        return int(float(value))
    except Exception:
        return 0
