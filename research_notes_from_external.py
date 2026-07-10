import argparse
import io
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

from monitor import load_watchlist
from time_utils import china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_EXTERNAL_NOTES = PROJECT_DIR / "reports" / "external_notes" / "external-notes-latest.yaml"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_OUTPUT = PROJECT_DIR / "research_notes.yaml"

SECTOR_KEYWORDS = {
    "brokerage": ["券商", "证券", "资本市场", "投行", "两融"],
    "pcb_ai_hardware": ["PCB", "HDI", "消费电子", "AI算力", "服务器", "光模块", "电子产业链"],
    "lithium_battery": ["锂", "电池", "储能", "新能源车", "碳酸锂"],
    "nonferrous": ["有色", "金属", "铜", "铝", "钛"],
    "semiconductor": ["半导体", "芯片", "电子材料", "氢氟酸"],
    "ai_robotics": ["人工智能", "AI", "机器人", "低空经济"],
    "medicine": ["医药", "创新药", "临床", "药物"],
    "gold_fx": ["黄金", "美元", "美债", "汇率", "利率"],
}

SUPPORT_WORDS = ["涨", "走高", "净买入", "扩产", "获批", "增长", "回购", "gain", "rise", "rally"]
RISK_WORDS = ["跌", "抛售", "风险", "警示", "减持", "回调", "休市", "弱", "fall", "slip", "risk", "pullback"]


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    external = load_yaml(args.external_notes)
    stocks = normalize_watchlist(load_watchlist(args.watchlist))
    notes = build_research_notes(external, stocks, args)
    output_path = Path(args.output)
    if args.dry_run:
        print(yaml.safe_dump(notes, allow_unicode=True, sort_keys=False))
        return 0
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(yaml.safe_dump(notes, allow_unicode=True, sort_keys=False), encoding="utf-8")
    counts = count_categories(notes.get("items") or [])
    print("structured research notes written: {}".format(output_path))
    print("items={} company={} sector={} macro={} risk={}".format(
        counts.get("items", 0),
        counts.get("company", 0),
        counts.get("sector", 0),
        counts.get("macro", 0),
        counts.get("risk", 0),
    ))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="Build structured research_notes.yaml from external notes")
    parser.add_argument("--external-notes", default=str(DEFAULT_EXTERNAL_NOTES), help="external notes YAML path")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="watchlist.yaml path")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="research_notes.yaml output path")
    parser.add_argument("--max-macro", type=int, default=4)
    parser.add_argument("--max-sector", type=int, default=10)
    parser.add_argument("--max-company", type=int, default=14)
    parser.add_argument("--max-risk", type=int, default=6)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def load_yaml(path):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def normalize_watchlist(watchlist):
    # type: (List[Dict[str, Any]]) -> List[Dict[str, Any]]
    result = []
    for stock in watchlist or []:
        if not isinstance(stock, dict):
            continue
        code = normalize_code(stock.get("code"))
        if not code:
            continue
        result.append({
            "code": code,
            "digits": code.split(".", 1)[0],
            "name": str(stock.get("name") or "").strip(),
            "notes": str(stock.get("notes") or "").strip(),
            "sectors": infer_sectors("{} {}".format(stock.get("name") or "", stock.get("notes") or "")),
        })
    return result


def build_research_notes(external, stocks, args):
    # type: (Dict[str, Any], List[Dict[str, Any]], argparse.Namespace) -> Dict[str, Any]
    metadata = external.get("metadata") if isinstance(external.get("metadata"), dict) else {}
    items = []  # type: List[Dict[str, Any]]
    seen = set()
    add_section_items(items, seen, external.get("us_market") or [], "macro", "global_market", stocks, args.max_macro)
    add_section_items(items, seen, external.get("sectors") or [], "sector", "industry_context", stocks, args.max_sector)
    add_section_items(items, seen, external.get("companies") or [], "company", "company_event", stocks, args.max_company)
    add_section_items(items, seen, external.get("risks") or [], "risk", "macro_or_event_risk", stocks, args.max_risk)
    for index, item in enumerate(items, start=1):
        item["id"] = "rss-digest-{:03d}".format(index)
    return {
        "metadata": {
            "generated_at": china_now_iso(),
            "source": "external_notes_digest",
            "source_external_notes": str(Path(args.external_notes)),
            "source_generated_at": metadata.get("generated_at") or "",
            "review_status": "rss_digest_unverified",
            "not_final_truth": True,
            "policy": (
                "These notes are structured from public RSS/external notes for AI/manual cross-evidence review. "
                "They are not broker instructions, not verified final facts, and must be checked against price, "
                "industry, holdings, activity evidence, and postmarket outcomes."
            ),
        },
        "items": items,
        "us_market": [],
        "sectors": [],
        "companies": [],
        "risks": [],
    }


def add_section_items(items, seen, lines, category, evidence_type, stocks, limit):
    # type: (List[Dict[str, Any]], set, List[Any], str, str, List[Dict[str, Any]], int) -> None
    count = 0
    for raw in lines:
        if count >= limit:
            break
        parsed = parse_external_line(raw)
        title = parsed.get("title") or ""
        if not title:
            continue
        key = normalize_seen_key(title)
        if key in seen:
            continue
        seen.add(key)
        matched = match_stocks(title, stocks)
        sectors = infer_sectors("{} {}".format(title, " ".join(stock.get("notes") or "" for stock in matched)))
        related_codes = [stock["code"] for stock in matched[:6]]
        name = matched[0]["name"] if len(matched) == 1 else ""
        code = matched[0]["code"] if len(matched) == 1 and category == "company" else ""
        if category == "sector" and not related_codes:
            related_codes = related_codes_for_sectors(stocks, sectors, 6)
        direction = infer_direction(title, category)
        items.append({
            "category": category,
            "evidence_type": evidence_type if category != "company" else "{}_from_rss".format(evidence_type),
            "code": code,
            "name": name,
            "subject": compact_text(title, 110),
            "summary": build_summary(parsed, category),
            "direction": direction,
            "confidence": confidence_for(category, direction, bool(related_codes)),
            "published_at": parsed.get("published_at") or "",
            "source": parsed.get("source") or "",
            "source_url": parsed.get("source_url") or "",
            "related_codes": related_codes,
            "related_sectors": sectors,
            "ai_questions": questions_for(category),
        })
        count += 1


def parse_external_line(raw):
    # type: (Any) -> Dict[str, str]
    text = " ".join(str(raw or "").split())
    if not text:
        return {}
    url = ""
    match = re.search(r"https?://\S+", text)
    if match:
        url = match.group(0).rstrip("。；;，,")
        text = text[: match.start()].strip(" |")
    parts = [part.strip() for part in text.split("|")]
    title = parts[0] if parts else text
    source = ""
    published = ""
    for part in parts[1:]:
        if re.search(r"20\d{2}-\d{2}-\d{2}", part):
            published = part
        elif part and not source:
            source = part
    return {"title": title.strip("'\" "), "source": source, "published_at": published, "source_url": url}


def build_summary(parsed, category):
    # type: (Dict[str, str], str) -> str
    labels = {
        "company": "公开RSS公司/标的线索",
        "sector": "公开RSS行业/板块线索",
        "risk": "公开RSS风险线索",
        "macro": "公开RSS宏观/海外市场线索",
    }
    return compact_text("{}：{}；来源 {}；时间 {}。用于盘前互证，不单独构成推荐依据。".format(
        labels.get(category, "公开RSS线索"),
        parsed.get("title") or "",
        parsed.get("source") or "unknown source",
        parsed.get("published_at") or "unknown time",
    ), 300)


def match_stocks(text, stocks):
    # type: (str, List[Dict[str, Any]]) -> List[Dict[str, Any]]
    result = []
    normalized = normalize_for_match(text)
    for stock in stocks:
        name = normalize_for_match(stock.get("name"))
        digits = str(stock.get("digits") or "")
        code = str(stock.get("code") or "")
        if (name and name in normalized) or (digits and digits in normalized) or (code and code.upper() in text.upper()):
            result.append(stock)
    return result


def related_codes_for_sectors(stocks, sectors, limit):
    # type: (List[Dict[str, Any]], List[str], int) -> List[str]
    if not sectors:
        return []
    result = []
    for stock in stocks:
        if set(stock.get("sectors") or []).intersection(set(sectors)):
            result.append(stock["code"])
        if len(result) >= limit:
            break
    return result


def infer_sectors(text):
    # type: (str) -> List[str]
    result = []
    normalized = normalize_for_match(text)
    for sector, words in SECTOR_KEYWORDS.items():
        if any(normalize_for_match(word) in normalized for word in words):
            result.append(sector)
    return result


def infer_direction(title, category):
    # type: (str, str) -> str
    lower = title.lower()
    support = any(word.lower() in lower for word in SUPPORT_WORDS)
    risk = any(word.lower() in lower for word in RISK_WORDS)
    if support and risk:
        return "conflict"
    if risk or category == "risk":
        return "risk"
    if support:
        return "support"
    return "neutral"


def confidence_for(category, direction, mapped):
    # type: (str, str, bool) -> str
    if category in ("macro", "risk"):
        return "medium" if direction == "risk" else "low"
    return "medium" if mapped else "low"


def questions_for(category):
    # type: (str) -> List[str]
    if category == "company":
        return ["这条公司线索是否已经被当前价格消化？", "若只是资金异动，是否应降低推荐席位置信度？"]
    if category == "sector":
        return ["该行业线索能否映射到当前标的？", "行业强弱是否与个股价格、成交量和宽基样本互相确认？"]
    if category == "risk":
        return ["该风险线索是否会改变买入、做T、补仓、止盈或风控优先级？", "是否需要等待A股开盘后的板块确认？"]
    return ["宏观/海外线索是否支持今日风险偏好？", "是否需要增加一个与今日持仓行业相关的额外交叉检查？"]


def count_categories(items):
    # type: (List[Dict[str, Any]]) -> Dict[str, int]
    counts = {"items": 0, "company": 0, "sector": 0, "macro": 0, "risk": 0}
    for item in items:
        category = item.get("category") if isinstance(item, dict) else ""
        counts["items"] += 1
        counts[category] = int(counts.get(category, 0)) + 1
    return counts


def normalize_code(value):
    # type: (Any) -> str
    text = str(value or "").strip().upper()
    if "." in text:
        left, right = text.split(".", 1)
        suffix = "SH" if right.startswith("SH") else "SZ" if right.startswith("SZ") else right[:2]
        return "{}.{}".format(left.zfill(6), suffix)
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) == 6:
        suffix = "SH" if digits.startswith(("5", "6", "9")) else "SZ"
        return "{}.{}".format(digits, suffix)
    return text


def normalize_seen_key(value):
    # type: (Any) -> str
    return re.sub(r"\s+", "", str(value or "").lower())[:180]


def normalize_for_match(value):
    # type: (Any) -> str
    return re.sub(r"\s+", "", str(value or "").lower())


def compact_text(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "..."


def configure_output_encoding():
    # type: () -> None
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
