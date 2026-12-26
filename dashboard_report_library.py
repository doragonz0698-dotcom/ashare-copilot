import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from time_utils import CHINA_TIME_LABEL, china_iso_from_timestamp, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_REPORT_LIBRARY_ROOT = PROJECT_DIR / "reports"
REPORT_LIBRARY_EXTENSIONS = (".md", ".json", ".yaml", ".yml", ".jsonl")
REPORT_LIBRARY_INTERNAL_DIRS = ("daily_plan_levels",)
REPORT_LIBRARY_MAX_ITEMS = 360
REPORT_LIBRARY_PREVIEW_MAX_CHARS = 180000
REPORT_LIBRARY_KIND_PRIORITY = {
    "account_review": 1000,
    "postmarket_review": 900,
    "official_holding_plan": 850,
    "premarket_brief": 800,
    "preopen_control": 760,
    "decision_basis_report": 720,
    "activity_evidence_report": 680,
    "qmt_support_request": 660,
    "research_notes_report": 640,
    "holding_plan_archive": 560,
    "activity_diagnostic": 420,
    "postmarket_readiness": 400,
    "generation_ledger": 300,
    "other_report": 100,
}


def date_prefix_from_text(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = "".join(ch for ch in text[:8] if ch.isdigit())
    if len(digits) == 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return ""


def report_library_category_for_path(path):
    # type: (Path) -> Dict[str, str]
    try:
        relative = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT)
        first = relative.parts[0] if relative.parts else ""
    except Exception:
        first = ""
    mapping = {
        "postmarket": ("postmarket", "盘后复盘"),
        "holding_plan": ("holding_plan", "持仓计划"),
        "premarket": ("premarket", "盘前简报"),
        "preopen": ("preopen", "预开盘控制"),
        "activity": ("activity", "活动证据"),
        "activity_evidence": ("activity_evidence", "活动证据"),
        "activity_failure": ("activity_failure", "活动诊断"),
        "decision_basis": ("decision_basis", "决策依据"),
        "objective_evidence": ("objective_evidence", "目标/互证"),
        "external_notes": ("external_notes", "外部线索"),
        "learning_loop": ("learning_loop", "学习回路"),
    }
    key, label = mapping.get(first, ("other", "其他报告"))
    return {"key": key, "label": label}


def report_library_date_from_name(path):
    # type: (Path) -> str
    text = path.name
    for token in text.replace("_", "-").split("-"):
        pass
    found = date_prefix_from_text(text)
    if found:
        return found
    parent = path.parent.name
    return date_prefix_from_text(parent) or ""


def report_library_title_for_path(path):
    # type: (Path) -> str
    category = report_library_category_for_path(path)
    report_date = report_library_date_from_name(path)
    stem = path.stem
    if category["key"] == "postmarket":
        if "account-review" in stem:
            base = "收盘账户报告"
        elif "learning-readiness" in stem:
            base = "盘后学习就绪"
        else:
            base = "AI盘后复盘"
    elif category["key"] == "holding_plan":
        if "generation-ledger" in path.name:
            base = "持仓计划生成账本"
        elif "draft" in stem:
            base = "持仓计划草稿"
        else:
            base = "正式持仓计划"
    elif category["key"] == "premarket":
        if "decision-basis" in stem:
            base = "盘前决策依据"
        elif "draft" in stem:
            base = "盘前简报草稿"
        else:
            base = "盘前简报"
    elif category["key"] == "preopen":
        base = "预开盘控制"
    elif category["key"] in ("activity", "activity_evidence"):
        base = "委托/成交证据"
    elif category["key"] == "activity_failure":
        if "qmt-support-request" in stem:
            base = "QMT只读支持请求"
        else:
            base = "活动读取诊断"
    elif category["key"] == "decision_basis":
        base = "决策依据报告"
    elif category["key"] == "objective_evidence":
        base = "目标/互证报告"
    elif category["key"] == "external_notes":
        base = "外部线索"
    elif category["key"] == "learning_loop":
        base = "学习回路报告"
    else:
        base = category["label"]
    if report_date:
        return "{} {}".format(base, report_date)
    return "{} · {}".format(base, path.name)


def report_library_document_kind_for_path(path):
    # type: (Path) -> str
    category = report_library_category_for_path(path)
    stem = path.stem
    name = path.name
    relative_parts = ()
    try:
        relative_parts = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT).parts
    except Exception:
        relative_parts = ()
    if category["key"] == "postmarket":
        if "account-review" in stem:
            return "account_review"
        if "learning-readiness" in stem:
            return "postmarket_readiness"
        return "postmarket_review"
    if category["key"] == "holding_plan":
        if "generation-ledger" in name:
            return "generation_ledger"
        if len(relative_parts) > 1 and relative_parts[1] == "archive":
            return "holding_plan_archive"
        return "official_holding_plan"
    if category["key"] == "premarket":
        if "decision-basis" in stem:
            return "decision_basis_report"
        return "premarket_brief"
    if category["key"] == "preopen":
        return "preopen_control"
    if category["key"] in ("activity", "activity_evidence"):
        return "activity_evidence_report"
    if category["key"] == "activity_failure":
        if "qmt-support-request" in stem:
            return "qmt_support_request"
        return "activity_diagnostic"
    if category["key"] in ("decision_basis", "objective_evidence", "learning_loop"):
        return "decision_basis_report"
    if category["key"] == "external_notes":
        return "research_notes_report"
    return "other_report"


def report_library_document_kind_label(kind):
    # type: (str) -> str
    labels = {
        "account_review": "收盘账户报告",
        "postmarket_review": "盘后复盘",
        "postmarket_readiness": "盘后就绪诊断",
        "official_holding_plan": "正式持仓计划",
        "holding_plan_archive": "持仓计划归档",
        "generation_ledger": "生成账本",
        "premarket_brief": "盘前简报",
        "preopen_control": "预开盘控制",
        "decision_basis_report": "决策依据",
        "activity_evidence_report": "活动证据",
        "qmt_support_request": "QMT支持请求",
        "activity_diagnostic": "活动诊断",
        "research_notes_report": "研究线索",
        "other_report": "其他报告",
    }
    return labels.get(kind or "", "其他报告")


def report_library_sort_key(item):
    # type: (Dict[str, Any]) -> Tuple[int, str, str]
    kind = str(item.get("document_kind") or "other_report")
    priority = int(item.get("sort_priority") or REPORT_LIBRARY_KIND_PRIORITY.get(kind, 0))
    return (
        priority,
        str(item.get("updated_at") or ""),
        str(item.get("relative_path") or ""),
    )


def report_library_path_from_relative(relative_path):
    # type: (Any) -> Path
    raw = str(relative_path or "").strip().replace("\\", "/")
    root = DEFAULT_REPORT_LIBRARY_ROOT.resolve()
    candidate = (DEFAULT_REPORT_LIBRARY_ROOT / raw).resolve()
    candidate.relative_to(root)
    return candidate


def build_latest_account_review_summary(items):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    json_item = None
    for item in items:
        if item.get("document_kind") == "account_review" and item.get("suffix") == ".json":
            json_item = item
            break
    if not json_item:
        return {}
    try:
        json_path = report_library_path_from_relative(json_item.get("relative_path"))
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "relative_path": json_item.get("relative_path"),
            "title": json_item.get("title"),
        }
    if not isinstance(data, dict):
        return {
            "available": False,
            "error": "account review json is not an object",
            "relative_path": json_item.get("relative_path"),
            "title": json_item.get("title"),
        }
    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    activity = data.get("activity") if isinstance(data.get("activity"), dict) else {}
    actions = data.get("tomorrow_actions") if isinstance(data.get("tomorrow_actions"), list) else []
    gaps = data.get("data_gaps") if isinstance(data.get("data_gaps"), list) else []
    markdown_path = str(json_item.get("relative_path") or "").replace(".json", ".md")
    markdown_abs = DEFAULT_REPORT_LIBRARY_ROOT / markdown_path
    return {
        "available": True,
        "title": json_item.get("title") or report_library_title_for_path(json_path),
        "relative_path": json_item.get("relative_path"),
        "markdown_path": markdown_path if markdown_abs.exists() else "",
        "json_path": json_item.get("relative_path"),
        "trading_date": data.get("trading_date") or json_item.get("report_date") or "",
        "generated_at": data.get("generated_at") or json_item.get("updated_at") or "",
        "time_zone_label": data.get("time_zone_label") or CHINA_TIME_LABEL,
        "read_only": bool(data.get("read_only", True)),
        "broker_action": bool(data.get("broker_action", False)),
        "calls_ai": bool(data.get("calls_ai", False)),
        "asset": {
            "total_asset": asset.get("total_asset"),
            "cash": asset.get("cash"),
            "market_value": asset.get("market_value"),
            "invested_pct": asset.get("invested_pct"),
            "position_count": asset.get("position_count"),
            "timestamp": asset.get("timestamp") or "",
            "source": asset.get("source") or "",
        },
        "pnl": {
            "label": summary.get("reported_pnl_label") or "当前持仓浮盈亏",
            "reported_pnl": summary.get("reported_pnl"),
            "floating_pnl_pct": summary.get("floating_pnl_pct"),
            "intraday_buy_mtm_available": bool(summary.get("intraday_buy_mtm_available")),
            "intraday_buy_mtm_pnl_estimate": summary.get("intraday_buy_mtm_pnl_estimate"),
            "winner_count": summary.get("winner_count"),
            "loser_count": summary.get("loser_count"),
            "basis": summary.get("asset_change_basis") or "",
            "note": summary.get("reported_pnl_note") or "",
            "intraday_buy_note": summary.get("intraday_buy_mtm_note") or "",
        },
        "activity": {
            "available": bool(activity.get("available")),
            "timestamp": activity.get("timestamp") or "",
            "snapshot_date": activity.get("snapshot_date") or "",
            "report_trading_date": activity.get("report_trading_date") or data.get("trading_date") or "",
            "matches_report_date": bool(activity.get("matches_report_date")),
            "usable_for_report_date": bool(activity.get("usable_for_report_date")),
            "status": activity.get("status") or "",
            "status_label": activity.get("status_label") or "",
            "date_mismatch_message": activity.get("date_mismatch_message") or "",
            "source": activity.get("source") or "",
            "order_count": activity.get("order_count"),
            "trade_count": activity.get("trade_count"),
            "buy_amount": activity.get("buy_amount"),
            "sell_amount": activity.get("sell_amount"),
            "net_buy_amount": activity.get("net_buy_amount"),
            "raw_buy_amount": activity.get("raw_buy_amount"),
            "raw_sell_amount": activity.get("raw_sell_amount"),
            "raw_net_buy_amount": activity.get("raw_net_buy_amount"),
            "realized_pnl_available": bool(activity.get("realized_pnl_available")),
            "realized_pnl_note": activity.get("realized_pnl_note") or "",
        },
        "tomorrow_actions": actions[:5],
        "tomorrow_action_count": len(actions),
        "data_gaps": gaps[:3],
        "data_gap_count": len(gaps),
        "safety_note": data.get("safety_note") or "本报告是本地只读复盘文档，不是券商逐笔已实现盈亏账单。",
    }


def report_library_file_item(path):
    # type: (Path) -> Dict[str, Any]
    stat = path.stat()
    try:
        relative = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT).as_posix()
    except Exception:
        relative = path.name
    category = report_library_category_for_path(path)
    document_kind = report_library_document_kind_for_path(path)
    priority = int(REPORT_LIBRARY_KIND_PRIORITY.get(document_kind, REPORT_LIBRARY_KIND_PRIORITY["other_report"]))
    if document_kind == "qmt_support_request" and path.suffix.lower() == ".md":
        priority += 1
    return {
        "title": report_library_title_for_path(path),
        "relative_path": relative,
        "name": path.name,
        "category": category["key"],
        "category_label": category["label"],
        "document_kind": document_kind,
        "document_kind_label": report_library_document_kind_label(document_kind),
        "sort_priority": priority,
        "primary_report": priority >= REPORT_LIBRARY_KIND_PRIORITY["preopen_control"],
        "report_date": report_library_date_from_name(path),
        "suffix": path.suffix.lower(),
        "updated_at": china_iso_from_timestamp(stat.st_mtime),
        "size_bytes": stat.st_size,
        "can_preview": path.suffix.lower() in REPORT_LIBRARY_EXTENSIONS,
    }


def build_report_library_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    root = DEFAULT_REPORT_LIBRARY_ROOT
    items = []
    if root.exists() and root.is_dir():
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                relative = path.relative_to(root)
                if relative.parts and relative.parts[0] in REPORT_LIBRARY_INTERNAL_DIRS:
                    continue
            except Exception:
                pass
            suffix = path.suffix.lower()
            if suffix not in REPORT_LIBRARY_EXTENSIONS:
                continue
            if path.name.startswith("dashboard-server."):
                continue
            try:
                items.append(report_library_file_item(path))
            except Exception:
                continue
    items.sort(key=report_library_sort_key, reverse=True)
    items = items[:REPORT_LIBRARY_MAX_ITEMS]
    counts = {}
    kind_counts = {}
    primary_count = 0
    for item in items:
        key = item.get("category") or "other"
        counts[key] = int(counts.get(key) or 0) + 1
        kind = item.get("document_kind") or "other_report"
        kind_counts[kind] = int(kind_counts.get(kind) or 0) + 1
        if item.get("primary_report"):
            primary_count += 1
    latest_account_review = build_latest_account_review_summary(items)
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "root": str(root),
        "items": items,
        "counts": counts,
        "kind_counts": kind_counts,
        "primary_report_count": primary_count,
        "latest_account_review": latest_account_review,
        "item_count": len(items),
        "safety_note": "报告库只列出本地 reports 目录里的 Markdown/JSON/YAML 文档；不会查询账户、不会调用 AI、不会交易。",
    }


def safe_report_document_path(relative_path):
    # type: (Any) -> Path
    raw = str(relative_path or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("报告路径为空。")
    try:
        candidate = report_library_path_from_relative(raw)
    except Exception:
        raise ValueError("报告路径越界。")
    if not candidate.exists() or not candidate.is_file():
        raise ValueError("报告文件不存在。")
    if candidate.suffix.lower() not in REPORT_LIBRARY_EXTENSIONS:
        raise ValueError("该文件类型不支持预览。")
    return candidate


def build_report_document_payload(relative_path):
    # type: (Any) -> Dict[str, Any]
    path = safe_report_document_path(relative_path)
    text = path.read_text(encoding="utf-8", errors="replace")
    max_chars = REPORT_LIBRARY_PREVIEW_MAX_CHARS
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars] + "\n\n[内容过长，已在网页预览中截断；完整文件仍保留在本地 reports 目录。]"
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "file": report_library_file_item(path),
        "content": text,
        "truncated": truncated,
    }
