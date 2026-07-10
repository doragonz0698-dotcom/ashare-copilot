import os
from typing import Any, Dict

from dotenv import load_dotenv

from ai.openai_analyzer import (
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
    STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
    STRUCTURED_CONTEXT_EXPANSION_FIELDS,
    MAX_PACKAGE_CHARS,
    REVIEW_PROTOCOL_VERSION,
    normalize_reasoning_effort_for_model,
)
from time_utils import CHINA_TIME_LABEL, china_now_iso


TRUTHY_FLAGS = ("1", "true", "yes", "on")


def build_ai_readiness_status(env=None):
    # type: (Any) -> Dict[str, Any]
    """Return a sanitized, read-only view of AI gate readiness.

    This never calls OpenAI and never returns the API key value. It exists so the
    formal premarket/postmarket gates are visible before the user launches them.
    """
    load_dotenv()
    source = env if env is not None else os.environ
    enabled_raw = str(
        source.get("ASHARE_COPILOT_AI_ENABLED")
        or source.get("ASHARE_AI_ENABLED")
        or ""
    ).strip()
    enabled_active = enabled_raw.lower() in TRUTHY_FLAGS
    api_key_present = bool(source.get("OPENAI_API_KEY"))
    model = str(source.get("OPENAI_MODEL") or DEFAULT_MODEL)
    missing = []
    warnings = []

    if not enabled_active:
        missing.append("ASHARE_COPILOT_AI_ENABLED=1")
    if not api_key_present:
        missing.append("OPENAI_API_KEY")
    if source.get("ASHARE_AI_ENABLED") and not source.get("ASHARE_COPILOT_AI_ENABLED"):
        warnings.append("Using legacy ASHARE_AI_ENABLED flag; prefer ASHARE_COPILOT_AI_ENABLED.")
    requested_reasoning_effort = str(source.get("OPENAI_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT).strip().lower()
    reasoning_config = normalize_reasoning_effort_for_model(model, requested_reasoning_effort)
    if reasoning_config.get("normalized"):
        warnings.append("OPENAI_REASONING_EFFORT={} is normalized to {} for {}.".format(
            reasoning_config.get("requested"),
            reasoning_config.get("effective"),
            model,
        ))

    can_request_ai = enabled_active and api_key_present
    status = "ready" if can_request_ai else "missing"
    if not enabled_active and not api_key_present:
        label = "AI disabled and API key missing"
        message = "Official AI-reviewed workflows will remain drafts until the enable flag and API key are present."
    elif not enabled_active:
        label = "AI disabled"
        message = "OPENAI_API_KEY is present, but AI calls stay disabled until ASHARE_COPILOT_AI_ENABLED=1."
    elif not api_key_present:
        label = "API key missing"
        message = "AI was explicitly enabled, but OPENAI_API_KEY is not available from the environment."
    else:
        label = "AI ready"
        message = "Official compact-package AI review may be requested by the strict premarket/postmarket workflows."

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "status": status,
        "label": label,
        "message": message,
        "can_request_ai": can_request_ai,
        "no_network_call": True,
        "environment": {
            "enabled_flag_present": bool(enabled_raw),
            "enabled_flag_active": enabled_active,
            "api_key_present": api_key_present,
            "api_key_value_returned": False,
            "model": model,
            "requested_reasoning_effort": requested_reasoning_effort,
            "reasoning_effort": reasoning_config.get("effective"),
            "reasoning_effort_normalized": bool(reasoning_config.get("normalized")),
        },
        "missing_requirements": missing,
        "warnings": warnings,
        "official_requirements": {
            "premarket_brief_requires_ai": True,
            "premarket_holding_plan_requires_ai": True,
            "postmarket_learning_requires_ai": True,
            "quality_gate_required": True,
            "draft_is_not_official": True,
        },
        "package_policy": {
            "compact_packages_only": True,
            "max_package_characters": MAX_PACKAGE_CHARS,
            "review_protocol_version": REVIEW_PROTOCOL_VERSION,
            "specific_extra_context_check_required": True,
            "specific_extra_context_check_min_required": MIN_EXTRA_CONTEXT_CHECK_CATEGORIES,
            "structured_context_expansion_required": True,
            "structured_context_expansion_min_required": STRUCTURED_CONTEXT_EXPANSION_MIN_ITEMS,
            "structured_context_expansion_required_fields": STRUCTURED_CONTEXT_EXPANSION_FIELDS,
            "raw_tick_streams_allowed": False,
            "credentials_allowed": False,
            "full_account_ids_allowed": False,
            "trading_instructions_allowed": False,
        },
        "commands": {
            "official_premarket_pipeline": ".\\daily_premarket_pipeline.ps1 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata",
            "local_preopen_ai_reference": ".\\run_preopen_local_ai_reference.ps1 -Date <trading-date>",
            "holding_plan_ai_gate": ".\\run_holding_plan_snapshot.ps1 -AI -RequireAI",
            "premarket_brief_ai_gate": ".\\run_premarket_brief.ps1 --ai --require-ai",
            "postmarket_learning_ai_gate": ".\\run_postmarket_review.ps1 -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata -WriteMemory",
        },
        "safety_boundary": {
            "read_only_status_check": True,
            "does_not_call_openai": True,
            "does_not_read_or_return_secret_values": True,
            "does_not_query_broker_accounts": True,
            "does_not_create_orders": True,
        },
    }
