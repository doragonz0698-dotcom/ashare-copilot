from typing import Any, Dict


HOLDINGS_SNAPSHOT_QUALITY_VERSION = "2026-07-05-holdings-snapshot-quality-v1"

INVALID_HOLDINGS_SNAPSHOT_QUALITIES = set([
    "invalid_or_empty",
    "schema_missing",
    "missing",
    "error",
])


def build_holdings_snapshot_context(summary, existing_context=None):
    # type: (Any, Any) -> Dict[str, Any]
    data = summary if isinstance(summary, dict) else {}
    existing = existing_context if isinstance(existing_context, dict) else {}
    has_contract_fields = any(
        key in data
        for key in (
            "holding_snapshot_quality",
            "holding_snapshot_valid",
            "holding_snapshot_status",
            "holding_snapshot_usable_for_constraints",
        )
    ) or str(existing.get("version") or "") == HOLDINGS_SNAPSHOT_QUALITY_VERSION

    quality = str(
        data.get("holding_snapshot_quality")
        or existing.get("quality")
        or ""
    ).strip()
    status = str(
        data.get("holding_snapshot_status")
        or existing.get("status")
        or ""
    ).strip()
    message = str(
        data.get("holding_snapshot_message")
        or existing.get("message")
        or ""
    ).strip()
    if not has_contract_fields:
        quality = "schema_missing"
        status = status or "schema_missing"
        message = message or "holding snapshot quality contract is missing from this artifact"
    elif not quality:
        quality = "missing"
        message = message or "holding snapshot quality is missing"

    reported_available = bool_value(
        data.get("holding_snapshot_reported_available")
        if "holding_snapshot_reported_available" in data
        else data.get("holding_snapshot_available", existing.get("reported_available"))
    )
    valid = bool_value(
        data.get("holding_snapshot_valid")
        if "holding_snapshot_valid" in data
        else existing.get("valid")
    )
    invalid_empty = quality == "invalid_or_empty" or status == "invalid_empty_snapshot"
    usable = (
        reported_available
        and valid
        and quality not in INVALID_HOLDINGS_SNAPSHOT_QUALITIES
        and not invalid_empty
    )
    raw_cash = number_or_none(data.get("cash"))
    raw_available_cash = number_or_none(data.get("available_cash"))
    raw_total_asset = number_or_none(data.get("total_asset"))
    raw_market_value = number_or_none(data.get("market_value"))
    reference_available = bool_value(
        data.get("holding_reference_snapshot_available")
        if "holding_reference_snapshot_available" in data
        else existing.get("latest_valid_reference_snapshot_available")
    )
    reference_date = (
        data.get("holding_reference_snapshot_date")
        or existing.get("latest_valid_reference_snapshot_date")
        or ""
    )
    reference_at = (
        data.get("holding_reference_snapshot_at")
        or existing.get("latest_valid_reference_snapshot_at")
        or ""
    )
    reference_age_days = (
        data.get("holding_reference_snapshot_age_days")
        if "holding_reference_snapshot_age_days" in data
        else existing.get("latest_valid_reference_snapshot_age_days")
    )
    reference_position_count = (
        data.get("holding_reference_snapshot_position_count")
        if "holding_reference_snapshot_position_count" in data
        else existing.get("latest_valid_reference_snapshot_position_count")
    )
    reference_cash = (
        data.get("holding_reference_snapshot_cash")
        if "holding_reference_snapshot_cash" in data
        else existing.get("latest_valid_reference_snapshot_cash")
    )
    reference_total_asset = (
        data.get("holding_reference_snapshot_total_asset")
        if "holding_reference_snapshot_total_asset" in data
        else existing.get("latest_valid_reference_snapshot_total_asset")
    )
    reference_market_value = (
        data.get("holding_reference_snapshot_market_value")
        if "holding_reference_snapshot_market_value" in data
        else existing.get("latest_valid_reference_snapshot_market_value")
    )
    reference_policy = (
        data.get("holding_reference_snapshot_policy")
        or existing.get("latest_valid_reference_snapshot_policy")
        or "Archived valid holdings snapshots are stale reference context only and cannot replace current cash or sellable constraints."
    )
    return {
        "version": HOLDINGS_SNAPSHOT_QUALITY_VERSION,
        "reported_available": reported_available,
        "available": usable,
        "valid": valid,
        "usable_for_constraints": usable,
        "quality": quality,
        "status": status,
        "message": message,
        "missing_quality_contract": not has_contract_fields,
        "invalid_empty_snapshot": invalid_empty,
        "empty_snapshot_is_not_account_truth": True,
        "valid_required_for_cash_and_sellable_constraints": True,
        "source": existing.get("source") or "daily_plan_summary",
        "cash": raw_cash if usable else None,
        "available_cash": raw_available_cash if usable else None,
        "total_asset": raw_total_asset if usable else None,
        "market_value": raw_market_value if usable else None,
        "raw_cash": raw_cash,
        "raw_available_cash": raw_available_cash,
        "raw_total_asset": raw_total_asset,
        "raw_market_value": raw_market_value,
        "positive_position_count": int_number(data.get("positive_position_count")),
        "latest_valid_reference_snapshot_available": reference_available,
        "latest_valid_reference_snapshot_date": reference_date,
        "latest_valid_reference_snapshot_at": reference_at,
        "latest_valid_reference_snapshot_age_days": reference_age_days,
        "latest_valid_reference_snapshot_position_count": int_number(reference_position_count),
        "latest_valid_reference_snapshot_cash": number_or_none(reference_cash),
        "latest_valid_reference_snapshot_total_asset": number_or_none(reference_total_asset),
        "latest_valid_reference_snapshot_market_value": number_or_none(reference_market_value),
        "latest_valid_reference_snapshot_policy": reference_policy,
        "reference_snapshot_usable_for_current_constraints": False,
        "broker_action_allowed": False,
    }


def apply_holdings_snapshot_context_to_summary(summary, context):
    # type: (Dict[str, Any], Dict[str, Any]) -> None
    if not isinstance(summary, dict) or not isinstance(context, dict):
        return
    summary["holding_snapshot_quality_version"] = context.get("version")
    summary["holding_snapshot_reported_available"] = bool(context.get("reported_available"))
    summary["holding_snapshot_available"] = bool(context.get("available"))
    summary["holding_snapshot_valid"] = bool(context.get("valid"))
    summary["holding_snapshot_usable_for_constraints"] = bool(context.get("usable_for_constraints"))
    summary["holding_snapshot_quality"] = context.get("quality") or ""
    summary["holding_snapshot_status"] = context.get("status") or ""
    summary["holding_snapshot_message"] = context.get("message") or ""
    summary["holding_snapshot_missing_quality_contract"] = bool(context.get("missing_quality_contract"))
    summary["holding_snapshot_invalid_empty_snapshot"] = bool(context.get("invalid_empty_snapshot"))
    summary["holding_reference_snapshot_available"] = bool(context.get("latest_valid_reference_snapshot_available"))
    summary["holding_reference_snapshot_date"] = context.get("latest_valid_reference_snapshot_date") or ""
    summary["holding_reference_snapshot_at"] = context.get("latest_valid_reference_snapshot_at") or ""
    summary["holding_reference_snapshot_age_days"] = context.get("latest_valid_reference_snapshot_age_days")
    summary["holding_reference_snapshot_position_count"] = context.get("latest_valid_reference_snapshot_position_count")
    summary["holding_reference_snapshot_cash"] = context.get("latest_valid_reference_snapshot_cash")
    summary["holding_reference_snapshot_total_asset"] = context.get("latest_valid_reference_snapshot_total_asset")
    summary["holding_reference_snapshot_market_value"] = context.get("latest_valid_reference_snapshot_market_value")
    summary["holding_reference_snapshot_policy"] = context.get("latest_valid_reference_snapshot_policy") or ""
    summary["holding_reference_snapshot_usable_for_constraints"] = False


def holdings_snapshot_context_ok(context):
    # type: (Any) -> bool
    data = context if isinstance(context, dict) else {}
    if data.get("version") != HOLDINGS_SNAPSHOT_QUALITY_VERSION:
        return False
    if not str(data.get("quality") or "").strip():
        return False
    if bool(data.get("missing_quality_contract")):
        return False
    if bool(data.get("invalid_empty_snapshot")) and bool(data.get("available")):
        return False
    if bool(data.get("available")) and not bool(data.get("valid")):
        return False
    return True


def bool_value(value):
    # type: (Any) -> bool
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value or "").strip().lower()
    return text in ("1", "true", "yes", "y", "ok", "ready", "available", "valid")


def number_or_none(value):
    # type: (Any) -> Any
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0
