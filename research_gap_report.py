import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

import yaml

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_iso, china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_BASE_URL = "http://127.0.0.1:8765"
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "research_gaps" / "research-gaps-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "research_gaps" / "research-gaps-latest.md"


CATEGORY_LABELS = {
    "company": "å…¬å¸ä¸šç»©/å…¬å‘Š/äº‹ä»¶",
    "sector": "è¡Œä¸š/å¤§ç›˜ç»“æž„",
    "macro": "å›½é™…/å®è§‚/æ–°é—»",
    "risk": "é£Žé™©çº¦æŸ",
    "activity": "å§”æ‰˜/æˆäº¤æ´»åŠ¨",
    "memory": "åŽ†å²å¤ç›˜/å†³ç­–è®°å¿†",
    "data_quality": "æ•°æ®è´¨é‡",
    "cross_evidence": "äº’è¯è§£é‡Š",
}


CATEGORY_PRIORITY = {
    "company": 1,
    "sector": 2,
    "macro": 3,
    "risk": 4,
    "activity": 5,
    "memory": 6,
    "data_quality": 7,
    "cross_evidence": 8,
}


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    try:
        daily_plan = fetch_json(args.base_url, "/api/daily-plan", args.timeout)
    except RuntimeError as exc:
        print("æ— æ³•è¯»å–æœ¬åœ°æŒä»“è®¡åˆ’ï¼š{}".format(exc))
        print("è¯·å…ˆè¿è¡Œï¼š.\\open_dashboard.ps1")
        return 2

    package = build_gap_package(
        daily_plan,
        include_extended=not args.recommended_only,
        limit=args.limit,
        max_per_code=args.max_per_code,
        base_url=args.base_url,
    )

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(yaml.safe_dump(package, allow_unicode=True, sort_keys=False), encoding="utf-8")
    else:
        output_path = None

    if args.markdown:
        markdown_path = Path(args.markdown)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(package), encoding="utf-8")
    else:
        markdown_path = None

    if args.json:
        print(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(package, output_path, markdown_path)
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="ç”ŸæˆæŒä»“è®¡åˆ’ç ”ç©¶è¯æ®ç¼ºå£æ¸…å•")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="æœ¬åœ°çœ‹æ¿åœ°å€ï¼Œé»˜è®¤ http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0, help="æŽ¥å£è¯·æ±‚è¶…æ—¶ç§’æ•°")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="è¾“å‡º YAML è·¯å¾„ï¼›ç•™ç©ºåˆ™ä¸å†™ YAML")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="è¾“å‡º Markdown è·¯å¾„ï¼›ç•™ç©ºåˆ™ä¸å†™ Markdown")
    parser.add_argument("--recommended-only", action="store_true", help="åªä¸ºæŽ¨èæŒä»“ç”Ÿæˆç¼ºå£ï¼Œä¸åŒ…å«æ‰©å±•å¤æ ¸è¡Œ")
    parser.add_argument("--limit", type=int, default=15, help="æœ€å¤šå¤„ç†å¤šå°‘è¡ŒæŒä»“è®¡åˆ’")
    parser.add_argument("--max-per-code", type=int, default=8, help="æ¯åªæ ‡çš„æœ€å¤šä¿ç•™å¤šå°‘ä¸ªç¼ºå£ä»»åŠ¡")
    parser.add_argument("--json", action="store_true", help="æ‰“å°å®Œæ•´ JSON")
    return parser.parse_args()


def fetch_json(base_url, path, timeout):
    # type: (str, str, float) -> Dict[str, Any]
    url = base_url.rstrip("/") + path
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise RuntimeError("{} è¯·æ±‚å¤±è´¥ï¼š{}".format(url, getattr(exc, "reason", exc)))
    except Exception as exc:
        raise RuntimeError("{} è¯·æ±‚å¤±è´¥ï¼š{}".format(url, exc))
    try:
        data = json.loads(raw)
    except Exception as exc:
        raise RuntimeError("{} è¿”å›žå†…å®¹ä¸æ˜¯ JSONï¼š{}".format(url, exc))
    if not isinstance(data, dict):
        raise RuntimeError("{} è¿”å›žå†…å®¹æ ¼å¼å¼‚å¸¸ã€‚".format(url))
    return data


def build_gap_package(daily_plan, include_extended=True, limit=15, max_per_code=8, base_url=DEFAULT_BASE_URL):
    # type: (Dict[str, Any], bool, int, int, str) -> Dict[str, Any]
    summary = dict_or_empty(daily_plan.get("summary"))
    rows = select_rows(daily_plan, include_extended, limit)
    todo_items = []  # type: List[Dict[str, Any]]
    for row in rows:
        todo_items.extend(build_row_todos(row, max_per_code=max_per_code))
    todo_items = sort_todos(dedupe_todos(todo_items))
    work_queue = build_work_queue(todo_items)
    counts = count_todos(todo_items)
    counts["work_queue_items"] = len(work_queue)
    return {
        "metadata": {
            "generated_at": china_now_iso(),
            "generated_at_text": china_now_text(),
            "time_zone_label": CHINA_TIME_LABEL,
            "source": "local_daily_plan_gap_scan",
            "base_url": base_url,
            "include_extended": bool(include_extended),
            "limit": int(limit),
            "max_per_code": int(max_per_code),
            "not_evidence": True,
        },
        "plan_summary": {
            "recommended_holding_count": int_number(summary.get("recommended_holding_count")),
            "recommended_holding_limit": int_number(summary.get("recommended_holding_limit") or summary.get("core_target")),
            "review_row_count": int_number(summary.get("review_row_count") or summary.get("included_count")),
            "review_hard_limit": int_number(summary.get("review_hard_limit") or summary.get("max_items")),
            "source_total": int_number(summary.get("source_total")),
            "overflow_count": int_number(summary.get("overflow_count")),
            "research_notes_item_count": int_number(summary.get("research_notes_item_count")),
            "research_notes_company_count": int_number(summary.get("research_notes_company_count")),
            "research_notes_sector_count": int_number(summary.get("research_notes_sector_count")),
            "research_notes_macro_count": int_number(summary.get("research_notes_macro_count")),
            "research_notes_risk_count": int_number(summary.get("research_notes_risk_count")),
            "activity_evidence_status": summary.get("activity_evidence_status") or "",
            "activity_evidence_label": summary.get("activity_evidence_label") or "",
        },
        "counts": counts,
        "work_queue": work_queue,
        "todo_items": todo_items,
        "next_steps": [
            "å…ˆè¡¥æŽ¨èæŒä»“çš„ company/sector/macro/risk è¯æ®ï¼›æ‰©å±•å¤æ ¸è¡Œåªè¡¥å½±å“æ­¢ç›ˆ/é£ŽæŽ§çš„è¯æ®ã€‚",
            "æŠŠå·²æ ¸å®žä¸”æœ‰æ¥æºçš„äº‹å®žå†™å…¥ research_notes.yamlï¼›ä¸è¦æŠŠæœ¬ TODO æ–‡ä»¶å½“ä½œ evidenceã€‚",
            "å§”æ‰˜/æˆäº¤ç±»ç¼ºå£é€šè¿‡åªè¯» activity probe æˆ–å½’æ¡£ activity æŠ¥å‘Šè¡¥ï¼›ä¸è¦æ‰‹å†™æˆå…¬å¸/è¡Œä¸šç ”ç©¶ç¬”è®°ã€‚",
            "ç›˜å‰æ­£å¼è®¡åˆ’ä»å¿…é¡»ç»è¿‡å†»ç»“è®¡åˆ’å’Œ AI å¤æ ¸ï¼›æœ¬æ¸…å•åªè¯´æ˜Žç¼ºä»€ä¹ˆã€‚",
        ],
        "safety": "æœ¬æŠ¥å‘Šåªè¯»æœ¬åœ°æŒä»“è®¡åˆ’å¹¶ç”Ÿæˆç ”ç©¶å¾…åŠžï¼›ä¸è”ç½‘ã€ä¸æŸ¥è¯¢å¯†ç ã€ä¸è°ƒç”¨ AIã€ä¸ä¸‹å•ã€ä¸æ’¤å•ã€ä¸åˆ›å»ºåˆ¸å•†æŒ‡ä»¤ã€‚",
    }


def select_rows(daily_plan, include_extended, limit):
    # type: (Dict[str, Any], bool, int) -> List[Dict[str, Any]]
    recommended = [item for item in list_or_empty(daily_plan.get("recommended_items")) if isinstance(item, dict)]
    if include_extended:
        extended = [item for item in list_or_empty(daily_plan.get("extended_review_items")) if isinstance(item, dict)]
        rows = recommended + extended
    else:
        rows = recommended
    if not rows:
        rows = [item for item in list_or_empty(daily_plan.get("items")) if isinstance(item, dict)]
        if not include_extended:
            rows = [item for item in rows if item.get("plan_core")]
    return rows[: max(0, int(limit))]


def build_row_todos(row, max_per_code=8):
    # type: (Dict[str, Any], int) -> List[Dict[str, Any]]
    evidence = dict_or_empty(row.get("decision_evidence"))
    code = str(row.get("code") or evidence.get("code") or "").strip()
    name = str(row.get("name") or evidence.get("name") or code).strip()
    layer = "recommended" if row.get("plan_core") else "extended_review"
    rank = int_number(row.get("plan_rank"))
    todos = []  # type: List[Dict[str, Any]]

    for factor_item in list_or_empty(evidence.get("factors")):
        if not isinstance(factor_item, dict):
            continue
        for missing in list_or_empty(factor_item.get("missing_inputs")):
            category = category_for_missing(missing, factor_item.get("key"))
            todos.append(todo(
                code,
                name,
                layer,
                rank,
                category,
                "missing_input",
                factor_item.get("label") or factor_item.get("key") or "ä¾æ®ç¼ºå£",
                str(missing),
                ["è¡¥å……å¯éªŒè¯æ¥æº", "è¯´æ˜Žè¯¥è¯æ®å¦‚ä½•å½±å“ä¹°å…¥/æ­¢ç›ˆ/é£ŽæŽ§ç‚¹ä½"],
                ["{} {}".format(code, missing).strip(), "{} {}".format(name, missing).strip()],
                ["factor:{}".format(factor_item.get("key") or "--")],
            ))

    for cross in list_or_empty(evidence.get("cross_evidence_checks")):
        if not isinstance(cross, dict):
            continue
        status = str(cross.get("status") or "")
        if status not in ("missing", "needs_ai_review", "conflict"):
            continue
        category = category_for_cross(cross.get("key"), cross.get("label"))
        required = list_or_empty(cross.get("ai_questions")) or ["è§£é‡Šè¯¥äº’è¯é¡¹ä¸ºä»€ä¹ˆæ”¯æŒã€å†²çªæˆ–ç¼ºå¤±"]
        todos.append(todo(
            code,
            name,
            layer,
            rank,
            category,
            status,
            cross.get("label") or cross.get("key") or "äº’è¯ç¼ºå£",
            cross.get("finding") or "äº’è¯é¡¹éœ€è¦è¡¥å……æˆ–å¤æ ¸ã€‚",
            required,
            search_queries_for_cross(code, name, category, cross),
            ["cross:{}".format(cross.get("key") or "--")],
        ))

    adaptive = list_or_empty(evidence.get("adaptive_review_queue")) or list_or_empty(row.get("adaptive_review_queue"))
    for item in adaptive:
        if not isinstance(item, dict):
            continue
        category = category_for_adaptive(item)
        required = list_or_empty(item.get("required_evidence")) or ["è¡¥å……ä¸Šä¸‹æ–‡è¯æ®"]
        todos.append(todo(
            code,
            name,
            layer,
            rank,
            category,
            "adaptive_review",
            item.get("title") or item.get("key") or "è‡ªé€‚åº”å¤æ ¸",
            item.get("why") or item.get("question") or "è¯¥è¡Œéœ€è¦é¢å¤–å¤æ ¸ã€‚",
            required + ([item.get("question")] if item.get("question") else []),
            search_queries_for_adaptive(code, name, category, item),
            ["adaptive:{}".format(item.get("key") or "--")],
            priority=int_number(item.get("priority")) or 9,
        ))

    return sort_todos(dedupe_todos(todos))[: max(0, int(max_per_code))]


def todo(code, name, layer, rank, category, status, title, reason, required_evidence, queries, sources, priority=None):
    # type: (str, str, str, int, str, str, Any, Any, List[Any], List[Any], List[Any], Any) -> Dict[str, Any]
    return {
        "id": "",
        "code": code,
        "name": name,
        "plan_layer": layer,
        "plan_rank": rank,
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, category),
        "status": status,
        "priority": int_number(priority) or CATEGORY_PRIORITY.get(category, 9),
        "title": compact_text(title, 120),
        "reason": compact_text(reason, 260),
        "required_evidence": normalize_texts(required_evidence, 8, 160),
        "suggested_queries": normalize_texts(queries, 5, 120),
        "source_refs": normalize_texts(sources, 6, 120),
        "write_to_research_notes": category in ("company", "sector", "macro", "risk"),
        "note": "æ ¸å®žæ¥æºåŽå†å†™å…¥ research_notes.yamlï¼›æœ¬æ¡ä¸æ˜¯äº‹å®žè¯æ®ã€‚",
    }


def category_for_missing(text, factor_key):
    # type: (Any, Any) -> str
    value = str(text or "")
    factor = str(factor_key or "")
    if factor == "company_fundamentals_events" or any(word in value for word in ("å…¬å¸", "å…¬å‘Š", "ä¸šç»©", "é¾™è™Žæ¦œ", "èµ„é‡‘æµ", "äº‹ä»¶")):
        return "company"
    if factor == "sector_market_structure" or any(word in value for word in ("è¡Œä¸š", "æ¿å—", "å¤§ç›˜", "å®½åŸº", "å¸‚åœºæ ·æœ¬")):
        return "sector"
    if factor == "global_macro_and_news" or any(word in value for word in ("éš”å¤œ", "å…¨çƒ", "ç¾Žè‚¡", "æ±‡çŽ‡", "å•†å“", "å®è§‚", "æ–°é—»")):
        return "macro"
    if any(word in value for word in ("é£Žé™©", "æ”¿ç­–", "ç›‘ç®¡")):
        return "risk"
    if factor == "trading_memory_and_activity" and any(word in value for word in ("å§”æ‰˜", "æˆäº¤", "æ’¤å•", "æ´»åŠ¨")):
        return "activity"
    if factor == "trading_memory_and_activity" or any(word in value for word in ("å¤ç›˜", "åŽ†å²å»ºè®®", "è®°å¿†")):
        return "memory"
    return "data_quality"


def category_for_cross(key, label):
    # type: (Any, Any) -> str
    text = "{} {}".format(key or "", label or "")
    if "company" in text or "ä¸šç»©" in text or "å…¬å‘Š" in text:
        return "company"
    if "sector" in text or "è¡Œä¸š" in text or "å¤§ç›˜" in text:
        return "sector"
    if "news" in text or "æ–°é—»" in text:
        return "macro"
    if "activity" in text or "å§”æ‰˜" in text or "æˆäº¤" in text:
        return "activity"
    if "memory" in text or "å¤ç›˜" in text:
        return "memory"
    return "cross_evidence"


def category_for_adaptive(item):
    # type: (Dict[str, Any]) -> str
    key = str(item.get("key") or "")
    category = str(item.get("category") or "")
    text = "{} {}".format(key, category)
    if "company" in text or "fundamental" in text:
        return "company"
    if "sector" in text or "market_structure" in text or "driver" in text:
        return "sector"
    if "macro" in text or "news" in text:
        return "macro"
    if "risk" in text:
        return "risk"
    if "activity" in text or "order" in text or "trade" in text:
        return "activity"
    if "memory" in text or "learning" in text:
        return "memory"
    if "data" in text:
        return "data_quality"
    return "cross_evidence"


def search_queries_for_cross(code, name, category, cross):
    # type: (str, str, str, Dict[str, Any]) -> List[str]
    label = str(cross.get("label") or "")
    base = "{} {}".format(name or code, code).strip()
    if category == "company":
        return [base + " å…¬å‘Š ä¸šç»© äº‹ä»¶", base + " é¾™è™Žæ¦œ èµ„é‡‘æµ è°ƒç ”"]
    if category == "sector":
        return [base + " æ‰€å±žè¡Œä¸š è¡Œä¸šæ™¯æ°”", base + " è¡Œä¸šæŒ‡æ•° åŒæ¿å— å¯¹æ¯”"]
    if category == "macro":
        return [base + " æ–°é—» å‚¬åŒ– é£Žé™©", "éš”å¤œ ç¾Žè‚¡ æ±‡çŽ‡ å•†å“ Aè‚¡ é£Žé™©"]
    if category == "activity":
        return [base + " æœ¬åœ°åªè¯»å§”æ‰˜æˆäº¤å¿«ç…§", "run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata"]
    if category == "memory":
        return [base + " æœ¬åœ°å¤ç›˜ å†³ç­–è®°å¿†", "run_postmarket_review.ps1 -AI -RequireAI -WriteMemory"]
    return [base + " " + label]


def search_queries_for_adaptive(code, name, category, item):
    # type: (str, str, str, Dict[str, Any]) -> List[str]
    title = str(item.get("title") or item.get("key") or "")
    return search_queries_for_cross(code, name, category, {"label": title})


def dedupe_todos(items):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    result = []
    seen = set()
    for item in items:
        key = (
            item.get("code"),
            item.get("category"),
            item.get("status"),
            compact_text(item.get("title"), 80),
            compact_text(item.get("reason"), 100),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    for index, item in enumerate(result, 1):
        item["id"] = "research-gap-{:03d}".format(index)
    return result


def sort_todos(items):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    severity = {"conflict": 0, "missing": 1, "needs_ai_review": 2, "adaptive_review": 3, "missing_input": 4}
    return sorted(items, key=lambda item: (
        0 if item.get("plan_layer") == "recommended" else 1,
        int_number(item.get("plan_rank")) or 999,
        severity.get(str(item.get("status")), 5),
        int_number(item.get("priority")) or 9,
        str(item.get("code") or ""),
    ))


def count_todos(items):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    by_category = {}
    by_layer = {}
    by_status = {}
    for item in items:
        by_category[item.get("category")] = int(by_category.get(item.get("category")) or 0) + 1
        by_layer[item.get("plan_layer")] = int(by_layer.get(item.get("plan_layer")) or 0) + 1
        by_status[item.get("status")] = int(by_status.get(item.get("status")) or 0) + 1
    return {
        "total": len(items),
        "by_category": by_category,
        "by_layer": by_layer,
        "by_status": by_status,
        "research_notes_convertible": len([item for item in items if item.get("write_to_research_notes")]),
        "activity_or_memory": len([item for item in items if item.get("category") in ("activity", "memory")]),
    }


def build_work_queue(items):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    groups = {}  # type: Dict[str, Dict[str, Any]]
    for item in items:
        code = str(item.get("code") or "")
        if not code:
            continue
        group = groups.setdefault(code, {
            "code": code,
            "name": item.get("name") or code,
            "plan_layer": item.get("plan_layer") or "",
            "plan_rank": int_number(item.get("plan_rank")),
            "todo_count": 0,
            "research_note_task_count": 0,
            "activity_task_count": 0,
            "memory_task_count": 0,
            "quality_or_cross_task_count": 0,
            "blocking_score": 0,
            "categories": {},
            "statuses": {},
            "immediate_research_actions": [],
            "waiting_on": [],
            "top_gaps": [],
        })
        category = str(item.get("category") or "")
        status = str(item.get("status") or "")
        group["todo_count"] = int(group.get("todo_count") or 0) + 1
        group["categories"][category] = int(group["categories"].get(category) or 0) + 1
        group["statuses"][status] = int(group["statuses"].get(status) or 0) + 1
        title = compact_text(item.get("title"), 80)
        if title and title not in group["top_gaps"]:
            group["top_gaps"].append(title)
        if len(group["top_gaps"]) > 5:
            group["top_gaps"] = group["top_gaps"][:5]

        if item.get("write_to_research_notes"):
            group["research_note_task_count"] = int(group.get("research_note_task_count") or 0) + 1
            add_unique(group["immediate_research_actions"], "{}: {}".format(CATEGORY_LABELS.get(category, category), title), 4)
        elif category == "activity":
            group["activity_task_count"] = int(group.get("activity_task_count") or 0) + 1
            add_unique(group["waiting_on"], "QMT read-only activity snapshot/archive", 4)
        elif category == "memory":
            group["memory_task_count"] = int(group.get("memory_task_count") or 0) + 1
            add_unique(group["waiting_on"], "AI postmarket review memory after market close", 4)
        else:
            group["quality_or_cross_task_count"] = int(group.get("quality_or_cross_task_count") or 0) + 1
            add_unique(group["immediate_research_actions"], "{}: {}".format(CATEGORY_LABELS.get(category, category), title), 4)

        group["blocking_score"] = int(group.get("blocking_score") or 0) + score_gap(item)

    queue = []
    for group in groups.values():
        if not group["immediate_research_actions"]:
            group["immediate_research_actions"] = ["No immediate research-note task; keep as explicit evidence gap."]
        if not group["waiting_on"]:
            group["waiting_on"] = ["None; can improve through verified research notes or local data cleanup."]
        group["categories"] = sorted_map(group.get("categories"))
        group["statuses"] = sorted_map(group.get("statuses"))
        queue.append(group)
    return sorted(queue, key=lambda group: (
        0 if group.get("plan_layer") == "recommended" else 1,
        int_number(group.get("plan_rank")) or 999,
        -int_number(group.get("blocking_score")),
        str(group.get("code") or ""),
    ))


def add_unique(values, text, limit):
    # type: (List[str], str, int) -> None
    text = compact_text(text, 140)
    if text and text not in values and len(values) < limit:
        values.append(text)


def score_gap(item):
    # type: (Dict[str, Any]) -> int
    status_weight = {
        "conflict": 8,
        "missing": 7,
        "needs_ai_review": 5,
        "adaptive_review": 4,
        "missing_input": 3,
    }
    category_weight = {
        "activity": 5,
        "memory": 4,
        "company": 4,
        "sector": 3,
        "macro": 3,
        "risk": 3,
        "data_quality": 2,
        "cross_evidence": 2,
    }
    status = str(item.get("status") or "")
    category = str(item.get("category") or "")
    return int(status_weight.get(status, 1) + category_weight.get(category, 1))


def sorted_map(value):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(value, dict):
        return {}
    return {key: value[key] for key in sorted(value)}


def render_markdown(package):
    # type: (Dict[str, Any]) -> str
    counts = dict_or_empty(package.get("counts"))
    summary = dict_or_empty(package.get("plan_summary"))
    lines = [
        "# AShare Copilot Research Gap Report",
        "",
        "- Generated: {} ({})".format(package.get("metadata", {}).get("generated_at_text"), CHINA_TIME_LABEL),
        "- Recommended holdings: {} / {}".format(summary.get("recommended_holding_count"), summary.get("recommended_holding_limit")),
        "- Review rows: {} / {}".format(summary.get("review_row_count"), summary.get("review_hard_limit")),
        "- Todo total: {}".format(counts.get("total")),
        "- Safety: {}".format(package.get("safety")),
        "",
        "This file is a TODO list, not evidence. Verified facts should be moved into `research_notes.yaml` with source/date/confidence.",
        "",
        "## Premarket Evidence Work Queue",
        "",
        "| Rank | Code | Name | Todo | Research-note actions | Waiting on | Top gaps |",
        "| --- | --- | --- | ---: | --- | --- | --- |",
    ]
    for item in list_or_empty(package.get("work_queue")):
        lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            item.get("plan_rank"),
            item.get("code"),
            escape_md(item.get("name")),
            item.get("todo_count"),
            escape_md("ï¼›".join(list_or_empty(item.get("immediate_research_actions")))),
            escape_md("ï¼›".join(list_or_empty(item.get("waiting_on")))),
            escape_md("ï¼›".join(list_or_empty(item.get("top_gaps")))),
        ))
    lines.extend([
        "",
        "## Raw Gap Items",
        "",
        "| å±‚çº§ | ä»£ç  | åç§° | ç±»åˆ« | çŠ¶æ€ | å¾…è¡¥è¯æ® |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for item in list_or_empty(package.get("todo_items")):
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            item.get("plan_layer"),
            item.get("code"),
            escape_md(item.get("name")),
            escape_md(item.get("category_label")),
            item.get("status"),
            escape_md(item.get("title")),
        ))
    lines.append("")
    lines.append("## Next Steps")
    for step in list_or_empty(package.get("next_steps")):
        lines.append("- {}".format(step))
    lines.append("")
    return "\n".join(lines)


def print_text(package, output_path, markdown_path):
    # type: (Dict[str, Any], Any, Any) -> None
    counts = dict_or_empty(package.get("counts"))
    summary = dict_or_empty(package.get("plan_summary"))
    print("AShare Copilot ç ”ç©¶è¯æ®ç¼ºå£æ¸…å•")
    print("ç”Ÿæˆæ—¶é—´ï¼š{}ï¼ˆ{}ï¼‰".format(china_now_text(), CHINA_TIME_LABEL))
    print("æŽ¨èæŒä»“ï¼š{} / {}ï¼›æ€»å¤æ ¸ï¼š{} / {}ï¼›å¾…è¡¥è¯æ®ï¼š{}ã€‚".format(
        summary.get("recommended_holding_count"),
        summary.get("recommended_holding_limit"),
        summary.get("review_row_count"),
        summary.get("review_hard_limit"),
        counts.get("total"),
    ))
    print("æŒ‰ç±»åˆ«ï¼š{}".format(compact_text(json.dumps(counts.get("by_category") or {}, ensure_ascii=False, sort_keys=True), 260)))
    queue = list_or_empty(package.get("work_queue"))
    if queue:
        print("ç›˜å‰è¡¥è¯é˜Ÿåˆ— Top {}ï¼š".format(min(3, len(queue))))
        for item in queue[:3]:
            print("- {} {}ï¼š{} ä¸ªç¼ºå£ï¼›å¯è¡¥ï¼š{}ï¼›ç­‰å¾…ï¼š{}".format(
                item.get("code"),
                compact_text(item.get("name"), 30),
                item.get("todo_count"),
                compact_text("ï¼›".join(list_or_empty(item.get("immediate_research_actions"))), 140),
                compact_text("ï¼›".join(list_or_empty(item.get("waiting_on"))), 120),
            ))
    if output_path:
        print("YAMLï¼š{}".format(output_path))
    if markdown_path:
        print("Markdownï¼š{}".format(markdown_path))
    print("æ³¨æ„ï¼šè¿™æ˜¯å¾…åŠžæ¸…å•ï¼Œä¸æ˜¯çœŸå®žè¯æ®ï¼›æ ¸å®žæ¥æºåŽå†å†™å…¥ research_notes.yamlã€‚")


def normalize_texts(values, max_items, limit):
    # type: (Any, int, int) -> List[str]
    if isinstance(values, str):
        raw_values = [values]
    elif isinstance(values, (list, tuple)):
        raw_values = list(values)
    else:
        raw_values = []
    result = []
    for value in raw_values:
        text = compact_text(value, limit)
        if text and text not in result:
            result.append(text)
        if len(result) >= max_items:
            break
    return result


def list_or_empty(value):
    # type: (Any) -> List[Any]
    return value if isinstance(value, list) else []


def dict_or_empty(value):
    # type: (Any) -> Dict[str, Any]
    return value if isinstance(value, dict) else {}


def int_number(value):
    # type: (Any) -> int
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def compact_text(value, limit=160):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "..."


def escape_md(value):
    # type: (Any) -> str
    return str(value or "").replace("|", "\\|").replace("\n", " ")


if __name__ == "__main__":
    sys.exit(main())
