import copy
import json
from pathlib import Path
from typing import Any, Dict, List

import yaml


STRUCTURED_NOTE_BUCKETS = ("us_market", "sectors", "companies", "risks")


def load_research_notes(path):
    # type: (Any) -> Dict[str, Any]
    result = empty_research_notes(path)
    if not path:
        return result
    source = Path(path)
    result["source_path"] = str(source)
    if not source.exists() or not source.is_file():
        return result
    try:
        text = source.read_text(encoding="utf-8")
        if source.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text) or {}
    except Exception as exc:
        result["error"] = str(exc)
        return result
    if not isinstance(data, dict):
        result["error"] = "research notes file must contain a mapping"
        return result

    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    items = []  # type: List[Dict[str, Any]]
    for index, raw in enumerate(data.get("items") or []):
        normalized = normalize_research_note_item(raw, "", index)
        if normalized:
            items.append(normalized)

    legacy_sections = (
        ("us_market", "macro"),
        ("sectors", "sector"),
        ("companies", "company"),
        ("risks", "risk"),
    )
    for key, category in legacy_sections:
        values = data.get(key) or []
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list):
            continue
        for index, raw in enumerate(values):
            normalized = normalize_research_note_item(raw, category, index)
            if normalized:
                normalized["source_section"] = key
                items.append(normalized)

    result["metadata"] = metadata
    result["items"] = items
    result["available"] = bool(items)
    rebuild_research_note_indexes(result)
    return result


def empty_research_notes(path):
    # type: (Any) -> Dict[str, Any]
    return {
        "available": False,
        "source_path": str(path or ""),
        "metadata": {},
        "items": [],
        "us_market": [],
        "sectors": [],
        "companies": [],
        "risks": [],
        "by_code": {},
        "counts": {
            "items": 0,
            "company": 0,
            "sector": 0,
            "macro": 0,
            "risk": 0,
            "neutral": 0,
        },
        "error": "",
    }


def normalize_research_note_item(raw, fallback_category="", index=0):
    # type: (Any, str, int) -> Dict[str, Any]
    if isinstance(raw, str):
        summary = compact_text(raw, 320)
        if not summary:
            return {}
        return {
            "id": "note-{}".format(index + 1),
            "category": normalize_category(fallback_category),
            "evidence_type": "text",
            "code": "",
            "name": "",
            "subject": "",
            "summary": summary,
            "direction": "neutral",
            "confidence": "medium",
            "published_at": "",
            "source": "",
            "source_url": "",
            "related_codes": [],
            "related_sectors": [],
            "price_context": {},
            "ai_questions": [],
            "raw": raw,
        }
    if not isinstance(raw, dict):
        return {}

    code = normalize_code(raw.get("code") or raw.get("symbol") or raw.get("stock_code"))
    related_codes = normalize_codes(raw.get("related_codes") or raw.get("codes") or [])
    if code and code not in related_codes:
        related_codes.insert(0, code)
    category = normalize_category(raw.get("category") or fallback_category)
    subject = compact_text(raw.get("subject") or raw.get("title") or "", 120)
    summary = compact_text(raw.get("summary") or raw.get("note") or raw.get("text") or "", 320)
    if not summary and subject:
        summary = subject
    if not summary:
        return {}

    return {
        "id": compact_text(raw.get("id") or "note-{}".format(index + 1), 80),
        "category": category,
        "evidence_type": compact_text(raw.get("evidence_type") or raw.get("type") or "manual_note", 80),
        "code": code,
        "name": compact_text(raw.get("name") or raw.get("stock_name") or "", 80),
        "subject": subject,
        "summary": summary,
        "direction": normalize_direction(raw.get("direction")),
        "confidence": normalize_confidence(raw.get("confidence")),
        "published_at": compact_text(raw.get("published_at") or raw.get("date") or "", 60),
        "source": compact_text(raw.get("source") or "", 80),
        "source_url": compact_text(raw.get("source_url") or raw.get("url") or "", 220),
        "related_codes": related_codes,
        "related_sectors": normalize_text_list(raw.get("related_sectors") or raw.get("sectors") or []),
        "price_context": raw.get("price_context") if isinstance(raw.get("price_context"), dict) else {},
        "ai_questions": normalize_text_list(raw.get("ai_questions") or raw.get("questions") or []),
        "raw": raw,
    }


def rebuild_research_note_indexes(package):
    # type: (Dict[str, Any]) -> None
    for key in STRUCTURED_NOTE_BUCKETS:
        package[key] = []
    by_code = {}  # type: Dict[str, List[Dict[str, Any]]]
    counts = {"items": 0, "company": 0, "sector": 0, "macro": 0, "risk": 0, "neutral": 0}
    items = package.get("items") if isinstance(package.get("items"), list) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        counts["items"] += 1
        category = normalize_category(item.get("category"))
        counts[category] = int(counts.get(category, 0)) + 1
        bucket = bucket_for_category(category)
        package.setdefault(bucket, []).append(research_note_to_text(item))
        for code in normalize_codes(item.get("related_codes") or []):
            by_code.setdefault(code, []).append(item)
    package["by_code"] = by_code
    package["counts"] = counts


def merge_research_notes(external_notes, research_notes):
    # type: (Any, Any) -> Dict[str, Any]
    merged = copy.deepcopy(external_notes) if isinstance(external_notes, dict) else {}
    normalized = research_notes if isinstance(research_notes, dict) else {}
    if not normalized.get("available"):
        merged["research_notes"] = normalized or empty_research_notes("")
        return merged
    for key in STRUCTURED_NOTE_BUCKETS:
        existing = merged.get(key)
        if isinstance(existing, str):
            values = [existing]
        elif isinstance(existing, list):
            values = list(existing)
        else:
            values = []
        for line in normalized.get(key) or []:
            if line and line not in values:
                values.append(line)
        merged[key] = values
    merged["research_notes"] = normalized
    return merged


def research_note_to_text(item):
    # type: (Dict[str, Any]) -> str
    label_parts = []
    code = normalize_code(item.get("code"))
    name = compact_text(item.get("name") or "", 60)
    if code or name:
        label_parts.append("{} {}".format(code, name).strip())
    subject = compact_text(item.get("subject") or "", 100)
    if subject:
        label_parts.append(subject)
    prefix = " - ".join(label_parts)
    summary = compact_text(item.get("summary") or "", 220)
    meta = []
    if item.get("evidence_type"):
        meta.append(str(item.get("evidence_type")))
    if item.get("direction"):
        meta.append("direction={}".format(item.get("direction")))
    if item.get("confidence"):
        meta.append("confidence={}".format(item.get("confidence")))
    if item.get("published_at"):
        meta.append(str(item.get("published_at")))
    if item.get("source"):
        meta.append(str(item.get("source")))
    text = "{}: {}".format(prefix, summary) if prefix else summary
    if meta:
        text = "{} | {}".format(text, " | ".join(meta))
    if item.get("source_url"):
        text = "{} | {}".format(text, item.get("source_url"))
    return compact_text(text, 420)


def bucket_for_category(category):
    # type: (str) -> str
    value = normalize_category(category)
    if value == "company":
        return "companies"
    if value == "sector":
        return "sectors"
    if value == "risk":
        return "risks"
    return "us_market"


def normalize_category(value):
    # type: (Any) -> str
    text = str(value or "").strip().lower()
    if text in ("company", "stock", "announcement", "earnings", "fundamental", "companies"):
        return "company"
    if text in ("sector", "industry", "market_structure", "index", "sectors"):
        return "sector"
    if text in ("risk", "policy_risk", "event_risk", "risks"):
        return "risk"
    if text in ("macro", "global", "us_market", "overseas", "market", "macro_global"):
        return "macro"
    return "neutral"


def normalize_direction(value):
    # type: (Any) -> str
    text = str(value or "").strip().lower()
    if text in ("support", "positive", "bullish", "利好"):
        return "support"
    if text in ("risk", "negative", "bearish", "caution", "利空"):
        return "risk"
    if text in ("conflict", "mixed", "contradiction", "矛盾"):
        return "conflict"
    return "neutral"


def normalize_confidence(value):
    # type: (Any) -> str
    text = str(value or "").strip().lower()
    if text in ("high", "medium", "low"):
        return text
    return "medium"


def normalize_text_list(value):
    # type: (Any) -> List[str]
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        values = []
    result = []
    for item in values:
        text = compact_text(item, 160)
        if text and text not in result:
            result.append(text)
    return result


def normalize_codes(value):
    # type: (Any) -> List[str]
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        values = []
    result = []
    for item in values:
        code = normalize_code(item)
        if code and code not in result:
            result.append(code)
    return result


def normalize_code(value):
    # type: (Any) -> str
    text = str(value or "").strip().upper()
    if not text:
        return ""
    text = text.replace("SHSE.", "").replace("SZSE.", "")
    text = text.replace(".XSHE", ".SZ").replace(".XSHG", ".SH")
    if "." in text:
        left, right = text.split(".", 1)
        suffix = "SH" if right.startswith("SH") else "SZ" if right.startswith("SZ") else right[:2]
        return "{}.{}".format(left.zfill(6), suffix)
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) == 6:
        suffix = "SH" if digits.startswith(("5", "6", "9")) else "SZ"
        return "{}.{}".format(digits, suffix)
    return text


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "..."
