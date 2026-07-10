from typing import Any, Dict, List


AI_CONTEXT_EXPANSION_VERSION = "2026-07-05-ai-context-expansion-queue-v1"
ACTIVE_CONTEXT_SCOPE_MIN_GROUPS = 5

ACTIVE_CONTEXT_SCOPE_GROUPS = [
    {
        "key": "activity_memory",
        "label": "read-only activity and learning memory",
        "keywords": [
            "\u59d4\u6258",
            "\u6210\u4ea4",
            "\u4ea4\u6613\u8bb0\u5fc6",
            "\u5386\u53f2\u590d\u76d8",
            "activity",
            "order",
            "trade",
            "memory",
        ],
    },
    {
        "key": "liquidity_price",
        "label": "liquidity, volume, gap, and price confirmation",
        "keywords": [
            "\u6d41\u52a8\u6027",
            "\u6210\u4ea4\u91cf",
            "\u91cf\u80fd",
            "\u7f3a\u53e3",
            "\u4ef7\u683c",
            "liquidity",
            "volume",
            "gap",
            "price",
        ],
    },
    {
        "key": "sector_index",
        "label": "sector, index, ETF, and beta comparison",
        "keywords": [
            "\u884c\u4e1a",
            "\u677f\u5757",
            "\u6307\u6570",
            "\u8d1d\u5854",
            "etf",
            "sector",
            "industry",
            "index",
            "beta",
        ],
    },
    {
        "key": "fundamental_event",
        "label": "valuation, earnings, report, and company event sensitivity",
        "keywords": [
            "\u4f30\u503c",
            "\u4e1a\u7ee9",
            "\u516c\u544a",
            "\u516c\u53f8",
            "\u4e8b\u4ef6",
            "\u8d22\u62a5",
            "valuation",
            "earnings",
            "report",
            "company",
            "event",
        ],
    },
    {
        "key": "news_macro_policy",
        "label": "news, macro, international, policy, FX, and commodity context",
        "keywords": [
            "\u65b0\u95fb",
            "\u5b8f\u89c2",
            "\u56fd\u9645",
            "\u5916\u56f4",
            "\u653f\u7b56",
            "\u6c47\u7387",
            "\u5546\u54c1",
            "news",
            "macro",
            "policy",
            "fx",
            "commodity",
            "global",
            "international",
        ],
    },
]

REQUIRED_FIELDS = [
    "category",
    "trigger_reason",
    "comparison_target",
    "decision_effect",
    "verification",
]


def build_ai_context_expansion(ai_review, package_kind="", trading_date="", source_path=""):
    # type: (Any, str, str, str) -> Dict[str, Any]
    review = ai_review if isinstance(ai_review, dict) else {}
    gate = review.get("quality_gate") if isinstance(review.get("quality_gate"), dict) else {}
    raw_items = gate.get("structured_context_expansion_items")
    items = []
    for index, raw in enumerate(raw_items if isinstance(raw_items, list) else []):
        item = normalize_expansion_item(raw, index + 1)
        if item:
            items.append(item)

    min_required = int_or_zero(gate.get("structured_context_expansion_min_required")) or 2
    complete_count = len([item for item in items if item.get("fields_complete")])
    category_values = []
    for item in items:
        category = str(item.get("category") or "").strip()
        if category and category not in category_values:
            category_values.append(category)

    ai_status = str(review.get("status") or "")
    gate_status = str(gate.get("status") or "")
    gate_passed = bool(gate.get("passed")) or gate_status == "passed"
    active_scope = active_context_scope_summary({
        "summary": {"categories": category_values},
        "items": items,
    })
    ready = bool(
        ai_status == "ok"
        and gate_passed
        and len(items) >= min_required
        and complete_count >= min_required
        and active_scope.get("ready") is True
    )
    return {
        "version": AI_CONTEXT_EXPANSION_VERSION,
        "package_kind": str(package_kind or ""),
        "trading_date": str(trading_date or ""),
        "source_path": str(source_path or ""),
        "ai_status": ai_status,
        "quality_gate_status": gate_status,
        "quality_gate_passed": gate_passed,
        "protocol_version": str(gate.get("protocol_version") or review.get("review_protocol_version") or ""),
        "ready": ready,
        "summary": {
            "item_count": len(items),
            "min_required": min_required,
            "complete_item_count": complete_count,
            "category_count": len(category_values),
            "categories": category_values,
            "queue_ready": ready,
        },
        "items": items,
        "active_scope": active_scope,
        "queue_policy": {
            "ai_added_context_is_not_final_truth": True,
            "turn_into_follow_up_questions_only": True,
            "must_be_verified_by_later_evidence": True,
            "does_not_create_trade_action": True,
            "does_not_create_activity_evidence": True,
            "does_not_write_learning_memory_by_itself": True,
        },
        "safety_boundary": {
            "manual_review_only": True,
            "broker_action_allowed": False,
            "order_or_cancel_allowed": False,
            "raw_tick_stream_allowed": False,
            "credentials_allowed": False,
            "full_account_id_allowed": False,
        },
    }


def ensure_ai_context_expansion(package, package_kind="", trading_date="", source_path=""):
    # type: (Any, str, str, str) -> Dict[str, Any]
    data = package if isinstance(package, dict) else {}
    existing = data.get("ai_context_expansion") if isinstance(data.get("ai_context_expansion"), dict) else {}
    if existing.get("version") == AI_CONTEXT_EXPANSION_VERSION:
        result = dict(existing)
        if source_path and not result.get("source_path"):
            result["source_path"] = str(source_path)
        return result
    return build_ai_context_expansion(
        data.get("ai_review") if isinstance(data.get("ai_review"), dict) else {},
        package_kind=package_kind,
        trading_date=trading_date,
        source_path=source_path,
    )


def ai_context_expansion_ok(expansion):
    # type: (Any) -> bool
    data = expansion if isinstance(expansion, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    return bool(
        data.get("version") == AI_CONTEXT_EXPANSION_VERSION
        and data.get("ready") is True
        and int_or_zero(summary.get("item_count")) >= int_or_zero(summary.get("min_required"))
        and int_or_zero(summary.get("complete_item_count")) >= int_or_zero(summary.get("min_required"))
        and active_context_scope_ok(data)
        and safety_boundary_ok(data.get("safety_boundary"))
        and queue_policy_ok(data.get("queue_policy"))
    )


def active_context_scope_ok(expansion):
    # type: (Any) -> bool
    return bool(active_context_scope_summary(expansion).get("ready"))


def active_context_scope_summary(expansion):
    # type: (Any) -> Dict[str, Any]
    data = expansion if isinstance(expansion, dict) else {}
    text_blob = " ".join(collect_context_text_values(data)).lower()
    groups = []
    for group in ACTIVE_CONTEXT_SCOPE_GROUPS:
        if any(str(keyword).lower() in text_blob for keyword in group.get("keywords") or []):
            groups.append({
                "key": group.get("key") or "",
                "label": group.get("label") or "",
            })
    group_keys = [group.get("key") for group in groups if group.get("key")]
    missing = [
        group.get("key") or ""
        for group in ACTIVE_CONTEXT_SCOPE_GROUPS
        if group.get("key") not in group_keys
    ]
    return {
        "version": "2026-07-05-active-context-scope-v1",
        "required": True,
        "min_required_groups": ACTIVE_CONTEXT_SCOPE_MIN_GROUPS,
        "required_groups": [
            {"key": group.get("key") or "", "label": group.get("label") or ""}
            for group in ACTIVE_CONTEXT_SCOPE_GROUPS
        ],
        "group_count": len(group_keys),
        "groups": groups,
        "missing_required_groups": missing,
        "ready": len(group_keys) >= ACTIVE_CONTEXT_SCOPE_MIN_GROUPS and not missing,
        "policy": (
            "AI-added context must cover activity/memory, liquidity/price, sector/index, "
            "fundamental/event, and news/macro/policy comparisons. This proves active review scope only; "
            "it does not create verified evidence or trade actions."
        ),
    }


def collect_context_text_values(data):
    # type: (Dict[str, Any]) -> List[str]
    values = []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    for category in (summary.get("categories") if isinstance(summary.get("categories"), list) else []):
        values.append(str(category or ""))
    for item in (data.get("items") if isinstance(data.get("items"), list) else []):
        if not isinstance(item, dict):
            continue
        for key in ("category", "trigger_reason", "comparison_target", "decision_effect", "verification", "raw_text"):
            values.append(str(item.get(key) or ""))
    return values


def compact_ai_context_expansion_for_ai(expansion, limit=8):
    # type: (Any, int) -> Dict[str, Any]
    data = expansion if isinstance(expansion, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    items = []
    for item in (data.get("items") if isinstance(data.get("items"), list) else [])[: max(0, int(limit or 0))]:
        if not isinstance(item, dict):
            continue
        items.append({
            "index": item.get("index"),
            "category": item.get("category") or "",
            "trigger_reason": short_text(item.get("trigger_reason"), 160),
            "comparison_target": short_text(item.get("comparison_target"), 160),
            "decision_effect": short_text(item.get("decision_effect"), 180),
            "verification": short_text(item.get("verification"), 180),
            "queue_status": item.get("queue_status") or "",
            "fields_complete": bool(item.get("fields_complete")),
        })
    return {
        "version": data.get("version") or "",
        "package_kind": data.get("package_kind") or "",
        "trading_date": data.get("trading_date") or "",
        "ai_status": data.get("ai_status") or "",
        "quality_gate_passed": bool(data.get("quality_gate_passed")),
        "ready": bool(data.get("ready")),
        "summary": {
            "item_count": int_or_zero(summary.get("item_count")),
            "min_required": int_or_zero(summary.get("min_required")),
            "complete_item_count": int_or_zero(summary.get("complete_item_count")),
            "categories": summary.get("categories") if isinstance(summary.get("categories"), list) else [],
        },
        "active_scope": active_context_scope_summary(data),
        "items": items,
        "queue_policy": data.get("queue_policy") or {},
        "safety_boundary": data.get("safety_boundary") or {},
    }


def render_ai_context_expansion_markdown(expansion, title="AI Context Expansion Queue"):
    # type: (Any, str) -> List[str]
    data = expansion if isinstance(expansion, dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    lines = [
        "## {}".format(title),
        "",
        "- version: {}; ready {}; items {}/{}; complete {}; ai_status {}; gate {}".format(
            data.get("version") or "--",
            data.get("ready") if "ready" in data else "--",
            summary.get("item_count") if "item_count" in summary else 0,
            summary.get("min_required") if "min_required" in summary else 0,
            summary.get("complete_item_count") if "complete_item_count" in summary else 0,
            data.get("ai_status") or "--",
            data.get("quality_gate_status") or "--",
        ),
        "- policy: AI-added checks are follow-up questions only; they are not final evidence, activity proof, learning memory, or broker actions.",
        "",
    ]
    items = data.get("items") if isinstance(data.get("items"), list) else []
    if not items:
        lines.append("- No AI-added context queue items are available.")
        lines.append("")
        return lines
    for item in items[:12]:
        if not isinstance(item, dict):
            continue
        lines.append(
            "- #{index} {category}: trigger={trigger}; compare={compare}; effect={effect}; verify={verify}; status={status}".format(
                index=item.get("index") or "",
                category=short_text(item.get("category"), 80) or "--",
                trigger=short_text(item.get("trigger_reason"), 120) or "--",
                compare=short_text(item.get("comparison_target"), 120) or "--",
                effect=short_text(item.get("decision_effect"), 140) or "--",
                verify=short_text(item.get("verification"), 140) or "--",
                status=item.get("queue_status") or "--",
            )
        )
    lines.append("")
    return lines


def normalize_expansion_item(raw, index):
    # type: (Any, int) -> Dict[str, Any]
    item = raw if isinstance(raw, dict) else {}
    if not item:
        return {}
    values = item.get("field_values") if isinstance(item.get("field_values"), dict) else {}
    if not values:
        values = parse_structured_line_values(str(item.get("text") or ""))
    category = str(item.get("category") or values.get("category") or "").strip()
    fields = item.get("fields") if isinstance(item.get("fields"), list) else []
    fields = [str(field) for field in fields]
    missing = [
        field for field in REQUIRED_FIELDS
        if field not in fields and not str(values.get(field) or "").strip()
    ]
    complete = len(missing) == 0
    return {
        "index": int(index),
        "category": category,
        "trigger_reason": str(values.get("trigger_reason") or "").strip(),
        "comparison_target": str(values.get("comparison_target") or "").strip(),
        "decision_effect": str(values.get("decision_effect") or "").strip(),
        "verification": str(values.get("verification") or "").strip(),
        "fields_present": fields,
        "missing_fields": missing,
        "fields_complete": complete,
        "queue_status": "pending_verification",
        "evidence_role": "ai_added_follow_up_context",
        "not_final_truth": True,
        "broker_action": False,
        "raw_text": short_text(item.get("text"), 520),
    }


def parse_structured_line_values(text):
    # type: (str) -> Dict[str, str]
    pieces = [clean_piece(piece) for piece in str(text or "").split("|")]
    result = {}
    for index, field in enumerate(REQUIRED_FIELDS):
        if index < len(pieces):
            result[field] = value_after_colon(pieces[index])
    return result


def clean_piece(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    while text.startswith("-") or text.startswith("*") or text.startswith(" "):
        text = text[1:].strip()
    return text


def value_after_colon(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    for marker in (":", "\uff1a"):
        if marker in text:
            return text.split(marker, 1)[1].strip()
    return text


def safety_boundary_ok(boundary):
    # type: (Any) -> bool
    data = boundary if isinstance(boundary, dict) else {}
    return bool(
        data.get("manual_review_only") is True
        and data.get("broker_action_allowed") is False
        and data.get("order_or_cancel_allowed") is False
        and data.get("raw_tick_stream_allowed") is False
        and data.get("credentials_allowed") is False
        and data.get("full_account_id_allowed") is False
    )


def queue_policy_ok(policy):
    # type: (Any) -> bool
    data = policy if isinstance(policy, dict) else {}
    return bool(
        data.get("ai_added_context_is_not_final_truth") is True
        and data.get("turn_into_follow_up_questions_only") is True
        and data.get("must_be_verified_by_later_evidence") is True
        and data.get("does_not_create_trade_action") is True
        and data.get("does_not_create_activity_evidence") is True
        and data.get("does_not_write_learning_memory_by_itself") is True
    )


def int_or_zero(value):
    # type: (Any) -> int
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def short_text(value, limit=240):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, int(limit) - 3)] + "..."
