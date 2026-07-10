from typing import Any, Dict, List


SCENARIO_OUTCOME_BRANCH_VERSION = "2026-07-05-scenario-outcome-branch-v1"

REQUIRED_OUTCOME_KEYS = [
    "success",
    "partial_success",
    "failure",
    "unverified",
]


def build_scenario_outcome_branches(action_type):
    # type: (Any) -> Dict[str, Any]
    action = normalize_action_type(action_type)
    return {
        "version": SCENARIO_OUTCOME_BRANCH_VERSION,
        "required": True,
        "action_type": action,
        "branch_keys": REQUIRED_OUTCOME_KEYS,
        "branches": [
            outcome_branch(action, "success"),
            outcome_branch(action, "partial_success"),
            outcome_branch(action, "failure"),
            outcome_branch(action, "unverified"),
        ],
        "policy": (
            "Premarket scenarios must define success, partial success, failure, and unverified outcomes. "
            "Postmarket learning may only use verified or explicitly unverified evidence, and these branches "
            "are manual-review context only."
        ),
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "credentials_allowed": False,
            "raw_tick_stream_allowed": False,
            "missing_activity_is_not_no_activity": True,
        },
    }


def scenario_outcome_branches_ok(scenario):
    # type: (Any) -> bool
    data = scenario if isinstance(scenario, dict) else {}
    outcome = data.get("outcome_branches") if isinstance(data.get("outcome_branches"), dict) else {}
    branches = outcome.get("branches") if isinstance(outcome.get("branches"), list) else []
    keys = [
        str(branch.get("key") or "")
        for branch in branches
        if isinstance(branch, dict)
    ]
    safety = outcome.get("safety_boundary") if isinstance(outcome.get("safety_boundary"), dict) else {}
    return bool(
        data.get("outcome_branch_version") == SCENARIO_OUTCOME_BRANCH_VERSION
        and outcome.get("version") == SCENARIO_OUTCOME_BRANCH_VERSION
        and outcome.get("required") is True
        and all(key in keys for key in REQUIRED_OUTCOME_KEYS)
        and all(outcome_branch_ok(branch) for branch in branches)
        and safety.get("manual_review_only") is True
        and safety.get("broker_action_allowed") is False
        and safety.get("order_or_cancel_allowed") is False
        and safety.get("credentials_allowed") is False
        and safety.get("raw_tick_stream_allowed") is False
        and safety.get("missing_activity_is_not_no_activity") is True
    )


def compact_scenario_outcome_branches(outcome, limit=4):
    # type: (Any, int) -> Dict[str, Any]
    data = outcome if isinstance(outcome, dict) else {}
    branches = []
    for branch in (data.get("branches") if isinstance(data.get("branches"), list) else [])[: max(0, int(limit or 0))]:
        if not isinstance(branch, dict):
            continue
        branches.append({
            "key": branch.get("key") or "",
            "label": branch.get("label") or "",
            "criteria": short_text(branch.get("criteria"), 180),
            "activity_evidence_policy": short_text(branch.get("activity_evidence_policy"), 180),
            "learning_effect": short_text(branch.get("learning_effect"), 180),
            "manual_only": bool(branch.get("manual_only")),
            "broker_action_allowed": bool(branch.get("broker_action_allowed")),
        })
    return {
        "version": data.get("version") or "",
        "required": bool(data.get("required")),
        "action_type": data.get("action_type") or "",
        "branch_keys": data.get("branch_keys") if isinstance(data.get("branch_keys"), list) else [],
        "branches": branches,
        "policy": short_text(data.get("policy"), 260),
        "safety_boundary": data.get("safety_boundary") if isinstance(data.get("safety_boundary"), dict) else {},
    }


def outcome_branch(action, key):
    # type: (str, str) -> Dict[str, Any]
    text = outcome_branch_text(action, key)
    return {
        "key": key,
        "label": text.get("label"),
        "criteria": text.get("criteria"),
        "activity_evidence_policy": text.get("activity_evidence_policy"),
        "learning_effect": text.get("learning_effect"),
        "postmarket_question": text.get("postmarket_question"),
        "manual_only": True,
        "broker_action_allowed": False,
    }


def outcome_branch_ok(branch):
    # type: (Any) -> bool
    data = branch if isinstance(branch, dict) else {}
    return bool(
        data.get("key") in REQUIRED_OUTCOME_KEYS
        and str(data.get("criteria") or "").strip()
        and str(data.get("activity_evidence_policy") or "").strip()
        and str(data.get("learning_effect") or "").strip()
        and data.get("manual_only") is True
        and data.get("broker_action_allowed") is False
    )


def outcome_branch_text(action, key):
    # type: (str, str) -> Dict[str, str]
    action_label = {
        "buy_or_replenish": "buy/replenish",
        "profit_take_or_t": "profit-taking/T",
        "risk_control": "risk-control",
        "wait": "wait",
    }.get(action, "wait")
    if key == "success":
        return {
            "label": "success",
            "criteria": "{} scenario triggered and later price/evidence confirmed the premarket premise.".format(action_label),
            "activity_evidence_policy": "If the branch claims activity, same-day or date-matched read-only order/trade evidence is required.",
            "learning_effect": "Eligible for positive or reinforcing learning only after official AI postmarket review.",
            "postmarket_question": "Did the scenario work for the reason stated before open?",
        }
    if key == "partial_success":
        return {
            "label": "partial success",
            "criteria": "{} scenario partially protected risk or captured opportunity, but sizing, timing, or evidence quality was imperfect.".format(action_label),
            "activity_evidence_policy": "Partial fills, cancelled remainders, unfilled orders, or missing sellable-share context must stay explicit.",
            "learning_effect": "Eligible for mixed learning; refine price line, size, or evidence priority instead of blindly increasing rank.",
            "postmarket_question": "Which part worked, and which part should be tightened next time?",
        }
    if key == "failure":
        return {
            "label": "failure",
            "criteria": "{} scenario triggered but the outcome contradicted the premise, or the intended discipline was not supported by evidence.".format(action_label),
            "activity_evidence_policy": "A failure claim needs price path plus read-only activity evidence when activity is part of the claim.",
            "learning_effect": "Eligible for negative or caution learning after official AI postmarket review.",
            "postmarket_question": "Was the failure caused by point level, evidence priority, missing source, or execution-process uncertainty?",
        }
    return {
        "label": "unverified",
        "criteria": "{} scenario cannot be classified because quote path, activity evidence, company/news context, or historical archive support is missing.".format(action_label),
        "activity_evidence_policy": "Missing activity evidence is an evidence gap, not proof of no action and not proof of failed discipline.",
        "learning_effect": "No ranking change from this branch until a later official review obtains stronger evidence.",
        "postmarket_question": "Which missing evidence blocked classification?",
    }


def normalize_action_type(value):
    # type: (Any) -> str
    action = str(value or "").strip()
    if action in ("buy", "replenish", "add", "buy_or_add", "buy_or_replenish"):
        return "buy_or_replenish"
    if action in ("profit_take", "t", "sell_high", "profit_take_or_t"):
        return "profit_take_or_t"
    if action in ("risk", "risk_sell", "stop_loss", "risk_control"):
        return "risk_control"
    return "wait"


def short_text(value, limit=240):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."
