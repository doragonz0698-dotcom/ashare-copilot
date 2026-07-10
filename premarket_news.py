import argparse
import io
import re
import sys
import time
from datetime import timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import yaml

from monitor import load_watchlist
from storage.research_db import list_latest_candidates
from time_utils import CHINA_TZ, china_now, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "reports" / "external_notes"
DEFAULT_CONFIG = PROJECT_DIR / "premarket_news_config.yaml"

DEFAULT_MARKET_QUERIES = [
    "US stock market futures S&P 500 Nasdaq Dow",
    "US stocks market close S&P 500 Nasdaq Dow",
    "China ADR premarket US stocks",
]

DEFAULT_RISK_QUERIES = [
    "US Treasury yields dollar index crude oil gold market risk",
    "Federal Reserve rate expectations stock market",
]

RSS_URL_TEMPLATE = "https://news.google.com/rss/search?q={query}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
USER_AGENT = "AShareCopilot/0.1 local premarket news collector"

COMPANY_QUERY_SUFFIX = " 股票 新闻 公告"
SECTOR_QUERY_SUFFIX = " 行业 新闻 A股 产业"

COMPANY_SIGNAL_WORDS = [
    "公告",
    "股票",
    "A股",
    "主力",
    "资金",
    "融资",
    "调研",
    "股价",
    "涨停",
    "跌停",
    "证券",
    "股份",
    "净买入",
    "净卖出",
    "公司",
    "业绩",
    "增持",
    "减持",
    "发行",
    "上市",
    "龙虎榜",
    "研报",
]

COMPANY_NOISE_PATTERNS = [
    "旅游",
    "行程",
    "大本营",
    "纳木措",
    "羊卓雍错",
    "色林措",
    "唐卡",
    "景区",
    "酒店",
    "门票",
    "越野小团",
    "自驾",
    "机票",
]

COMPANY_RELATION_NOISE_PATTERNS = [
    r"接待.*(证券|基金|资管|投资)",
    r"递表.*(保荐人|独家保荐)",
    r"(证券|基金|资管|投资).*调研",
]

SECTOR_ALIASES = {
    "PCB": ["PCB", "印制电路", "电路板", "线路板", "电子产业链", "AI算力", "算力"],
    "消费电子": ["消费电子", "电子产业链", "电子行业", "半导体", "芯片", "AI算力", "算力"],
    "券商": ["券商", "证券", "投行", "股权承销", "资本市场", "金融"],
    "证券": ["券商", "证券", "投行", "股权承销", "资本市场", "金融"],
    "互联网金融": ["互联网金融", "金融科技", "东方财富", "券商", "证券"],
    "锂矿": ["锂矿", "锂价", "锂电", "电池", "储能", "宁德时代"],
    "有色金属": ["有色", "金属", "钛", "铜", "铝", "锂"],
}


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    config = load_news_config(args.config)

    stocks = safe_load_watchlist(args.watchlist)
    candidates = list_latest_candidates(args.db, limit=args.candidates)
    queries = build_queries(stocks, candidates, config)

    if args.dry_run:
        print("盘前外部新闻采集 dry-run，以下为将要搜索的关键词：")
        print("配置：{}{}".format(
            config.get("_path") or "",
            "（已加载）" if config.get("_loaded") else "（未加载，使用内置默认）",
        ))
        for section, values in queries.items():
            print("[{}]".format(section))
            for value in values:
                print("  - {}".format(value))
        return 0

    if args.offline_sample:
        notes = build_offline_sample(stocks, candidates, config)
    else:
        notes = collect_notes(
            queries,
            args.max_per_query,
            args.max_per_section,
            args.timeout,
            args.pause,
            args.max_age_days,
            config,
        )

    notes["metadata"] = {
        "generated_at": china_now_iso(),
        "source": "google_news_rss",
        "query_count": sum(len(values) for values in queries.values()),
        "max_age_days": args.max_age_days,
        "dry_run": False,
        "offline_sample": bool(args.offline_sample),
        "filters": {
            "dedupe": "normalized_title",
            "company_relevance": "strict_title_target_or_code",
            "sector_relevance": "target_alias_match",
            "noise_filter": "company_travel_and_institutional_relation_terms",
            "source_allowlist": config_list(config, "source_allowlist"),
            "source_blocklist": config_list(config, "source_blocklist"),
            "title_allowlist": config_list(config, "title_allowlist"),
            "title_blocklist": config_list(config, "title_blocklist"),
        },
        "config": config_metadata(config),
    }

    output_path = Path(args.output) if args.output else default_output_path(args.output_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(yaml.safe_dump(notes, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print("外部新闻线索已写入：{}".format(output_path))
    print("美股/全球 {} 条，行业 {} 条，公司 {} 条，风险 {} 条。".format(
        len(notes.get("us_market") or []),
        len(notes.get("sectors") or []),
        len(notes.get("companies") or []),
        len(notes.get("risks") or []),
    ))
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="采集 AShare Copilot 盘前外部新闻线索")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 数据库路径")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="watchlist.yaml 路径")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="盘前新闻采集配置 YAML 路径")
    parser.add_argument("--output", default="", help="输出 YAML 路径；留空自动写入 reports/external_notes")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="自动输出目录")
    parser.add_argument("--candidates", type=int, default=8, help="纳入多少只最新候选股做公司搜索")
    parser.add_argument("--max-per-query", type=int, default=3, help="每个关键词保留多少条")
    parser.add_argument("--max-per-section", type=int, default=18, help="每个简报分区最多保留多少条")
    parser.add_argument("--max-age-days", type=int, default=14, help="只保留最近多少天的新闻，0 表示不过滤")
    parser.add_argument("--timeout", type=int, default=8, help="单个 RSS 请求超时秒数")
    parser.add_argument("--pause", type=float, default=0.2, help="RSS 请求之间的暂停秒数")
    parser.add_argument("--dry-run", action="store_true", help="只打印搜索关键词，不联网")
    parser.add_argument("--offline-sample", action="store_true", help="生成本地样例输出，不联网")
    return parser.parse_args()


def load_news_config(path):
    # type: (Any) -> Dict[str, Any]
    if not path:
        return {"_loaded": False, "_path": ""}
    target = Path(path)
    result = {"_loaded": False, "_path": str(target)}  # type: Dict[str, Any]
    if not target.exists() or not target.is_file():
        return result
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        result["_error"] = str(exc)
        return result
    if not isinstance(data, dict):
        result["_error"] = "config_root_must_be_mapping"
        return result
    data["_loaded"] = True
    data["_path"] = str(target)
    return data


def config_metadata(config):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(config, dict):
        config = {}
    keys = [
        "market_queries",
        "extra_market_queries",
        "risk_queries",
        "extra_risk_queries",
        "sector_terms",
        "extra_sector_terms",
        "company_terms",
        "extra_company_terms",
        "source_allowlist",
        "source_blocklist",
        "title_allowlist",
        "title_blocklist",
    ]
    counts = {}
    for key in keys:
        counts[key] = len(config_list(config, key))
    return {
        "path": config.get("_path") or "",
        "loaded": bool(config.get("_loaded")),
        "error": config.get("_error") or "",
        "counts": counts,
    }


def config_list(config, key):
    # type: (Dict[str, Any], str) -> List[str]
    if not isinstance(config, dict):
        return []
    value = config.get(key)
    if value is None:
        return []
    if isinstance(value, list):
        values = value
    else:
        values = [value]
    result = []
    for item in values:
        text = clean_term(item)
        if text and text not in result:
            result.append(text)
    return result


def configured_terms(default_values, config, replace_key, extra_key):
    # type: (List[str], Dict[str, Any], str, str) -> List[str]
    replacement = config_list(config, replace_key)
    result = list(replacement) if replacement else list(default_values)
    for term in config_list(config, extra_key):
        if term not in result:
            result.append(term)
    return result


def build_queries(stocks, candidates, config=None):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], Any) -> Dict[str, List[str]]
    if not isinstance(config, dict):
        config = {}
    sector_terms = configured_terms(extract_sector_terms(stocks), config, "sector_terms", "extra_sector_terms")
    company_terms = configured_terms(extract_company_terms(stocks, candidates), config, "company_terms", "extra_company_terms")
    market_queries = configured_terms(list(DEFAULT_MARKET_QUERIES), config, "market_queries", "extra_market_queries")
    risk_queries = configured_terms(list(DEFAULT_RISK_QUERIES), config, "risk_queries", "extra_risk_queries")
    return {
        "us_market": market_queries,
        "sectors": ["{} 行业 新闻 A股 产业".format(term) for term in sector_terms],
        "companies": ["{} 股票 新闻 公告".format(term) for term in company_terms],
        "risks": risk_queries,
    }


def extract_sector_terms(stocks):
    # type: (List[Dict[str, Any]]) -> List[str]
    result = []
    for stock in stocks:
        notes = str(stock.get("notes") or "")
        for part in re.split(r"[/,，、;；\s]+", notes):
            term = clean_term(part)
            if term and term not in result:
                result.append(term)
    defaults = ["券商", "PCB", "消费电子", "锂矿", "有色金属", "互联网金融"]
    for term in defaults:
        if term not in result:
            result.append(term)
    return result[:10]


def extract_company_terms(stocks, candidates):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]]) -> List[str]
    names = []
    codes = []
    for item in list(stocks) + list(candidates):
        name = clean_term(item.get("name") or "")
        code = clean_term(item.get("code") or "")
        if name and name not in names:
            names.append(name)
        if code and code not in codes:
            codes.append(code)
    result = []
    for term in names + codes:
        if term and term not in result:
            result.append(term)
    return result[:16]


def collect_notes(queries, max_per_query, max_per_section, timeout, pause, max_age_days, config=None):
    # type: (Dict[str, List[str]], int, int, int, float, int, Any) -> Dict[str, List[str]]
    if not isinstance(config, dict):
        config = {}
    notes = {"us_market": [], "sectors": [], "companies": [], "risks": []}  # type: Dict[str, List[str]]
    seen = set()
    errors = []
    cutoff = None
    if max_age_days and max_age_days > 0:
        cutoff = china_now() - timedelta(days=max_age_days)

    for section, section_queries in queries.items():
        for query in section_queries:
            try:
                items = fetch_google_news_items(query, timeout)
            except Exception as exc:
                errors.append("{}: {}".format(query, exc))
                continue

            fresh_items = [item for item in items if item_is_recent(item, cutoff)]
            selected_for_query = 0
            for item in fresh_items:
                if selected_for_query >= max_per_query:
                    break
                item = normalize_google_item(item)
                if not item_passes_config_filters(item, config):
                    continue
                if not item_is_relevant(section, query, item):
                    continue
                line = format_item(item)
                key = normalize_item_key(item)
                if not key or key in seen:
                    continue
                seen.add(key)
                notes[section].append(line)
                selected_for_query += 1
                if len(notes[section]) >= max_per_section:
                    break
            if pause > 0:
                time.sleep(pause)
            if len(notes[section]) >= max_per_section:
                break

    if errors:
        notes["risks"].append("外部新闻采集部分失败：{}".format("；".join(errors[:3])))
    if not any(notes.get(key) for key in ("us_market", "sectors", "companies")):
        notes["risks"].append("外部新闻采集未返回有效标题；请检查网络或改用 --external-notes 手工导入。")
    if cutoff is not None:
        notes["risks"].append("新闻时效过滤：仅保留北京时间 {} 之后发布的条目。".format(cutoff.strftime("%Y-%m-%d %H:%M:%S")))
    return notes


def fetch_google_news_items(query, timeout):
    # type: (str, int) -> List[Dict[str, str]]
    url = RSS_URL_TEMPLATE.format(query=quote_plus(query))
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read()
    root = ET.fromstring(raw)
    result = []
    for item in root.findall("./channel/item"):
        title = get_child_text(item, "title")
        link = get_child_text(item, "link")
        published = get_child_text(item, "pubDate")
        source = ""
        for child in item:
            if child.tag.endswith("source"):
                source = child.text or ""
                break
        if title:
            result.append(
                {
                    "title": clean_rss_text(title),
                    "source": clean_rss_text(source),
                    "published": published,
                    "link": link,
                }
            )
    return result


def format_item(item):
    # type: (Dict[str, str]) -> str
    title = item.get("title") or ""
    source = item.get("source") or "unknown"
    published = compact_pubdate(item.get("published") or "")
    link = item.get("link") or ""
    parts = [title, source]
    if published:
        parts.append(published)
    if link:
        parts.append(link)
    return " | ".join(parts)


def normalize_google_item(item):
    # type: (Dict[str, str]) -> Dict[str, str]
    normalized = dict(item)
    source = clean_rss_text(normalized.get("source") or "")
    title = clean_rss_text(normalized.get("title") or "")
    if source:
        for suffix in (" - {}".format(source), " | {}".format(source)):
            if title.endswith(suffix):
                title = title[:-len(suffix)].strip()
                break
    title = re.sub(r"\s+-\s+Google News$", "", title).strip()
    normalized["title"] = title
    normalized["source"] = source
    return normalized


def item_passes_config_filters(item, config):
    # type: (Dict[str, str], Dict[str, Any]) -> bool
    title = item.get("title") or ""
    source = item.get("source") or ""

    source_blocklist = config_list(config, "source_blocklist")
    if source_blocklist and text_matches_any(source, source_blocklist):
        return False

    source_allowlist = config_list(config, "source_allowlist")
    if source_allowlist and not text_matches_any(source, source_allowlist):
        return False

    title_blocklist = config_list(config, "title_blocklist")
    if title_blocklist and text_matches_any(title, title_blocklist):
        return False

    title_allowlist = config_list(config, "title_allowlist")
    if title_allowlist and not text_matches_any(title, title_allowlist):
        return False

    return True


def text_matches_any(text, patterns):
    # type: (Any, List[str]) -> bool
    source = str(text or "").lower()
    compact_source = compact_text(source)
    for pattern in patterns:
        raw = str(pattern or "").lower().strip()
        if not raw:
            continue
        if raw in source:
            return True
        compact_pattern = compact_text(raw)
        if compact_pattern and compact_pattern in compact_source:
            return True
    return False


def item_is_relevant(section, query, item):
    # type: (str, str, Dict[str, str]) -> bool
    title = item.get("title") or ""
    if section == "companies":
        return company_item_is_relevant(query_target(query, COMPANY_QUERY_SUFFIX), title)
    if section == "sectors":
        return sector_item_is_relevant(query_target(query, SECTOR_QUERY_SUFFIX), title)
    return True


def company_item_is_relevant(target, title):
    # type: (str, str) -> bool
    if not target:
        return False
    if contains_any(title, COMPANY_NOISE_PATTERNS):
        return False
    for pattern in COMPANY_RELATION_NOISE_PATTERNS:
        if re.search(pattern, title):
            return False

    compact_title = compact_text(title)
    compact_target = compact_text(target)
    if not compact_title or not compact_target:
        return False

    if looks_like_stock_code(target):
        return stock_code_digits(target) in compact_title

    if compact_title.startswith(compact_target):
        return True
    if "：{}".format(target) in title or ":{}".format(target) in title:
        return True
    if "{}：".format(target) in title or "{}:".format(target) in title:
        return True
    if "{}（".format(target) in title or "{}(".format(target) in title:
        return True

    return False


def sector_item_is_relevant(target, title):
    # type: (str, str) -> bool
    if not target:
        return False
    compact_title = compact_text(title)
    compact_target = compact_text(target)
    if compact_target and compact_target in compact_title:
        return True
    aliases = SECTOR_ALIASES.get(target) or []
    for alias in aliases:
        if compact_text(alias) in compact_title:
            return True
    return "A股" in title and contains_any(title, aliases + [target])


def query_target(query, suffix):
    # type: (str, str) -> str
    text = str(query or "").strip()
    if suffix and text.endswith(suffix):
        text = text[:-len(suffix)].strip()
    return text


def contains_any(text, patterns):
    # type: (str, List[str]) -> bool
    source = str(text or "")
    for pattern in patterns:
        if pattern and pattern in source:
            return True
    return False


def compact_text(value):
    # type: (Any) -> str
    return re.sub(r"[\W_]+", "", str(value or "").lower(), flags=re.UNICODE)


def looks_like_stock_code(value):
    # type: (Any) -> bool
    return bool(re.match(r"^\d{6}(\.(SZ|SH|BJ))?$", str(value or "").strip().upper()))


def stock_code_digits(value):
    # type: (Any) -> str
    match = re.search(r"\d{6}", str(value or ""))
    return match.group(0) if match else ""


def item_is_recent(item, cutoff):
    # type: (Dict[str, str], Any) -> bool
    if cutoff is None:
        return True
    published_at = parse_pubdate(item.get("published") or "")
    if published_at is None:
        return False
    return published_at >= cutoff


def build_offline_sample(stocks, candidates, config=None):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]], Any) -> Dict[str, List[str]]
    stock_names = [stock.get("name") or stock.get("code") for stock in stocks[:3]]
    candidate_names = [item.get("name") or item.get("code") for item in candidates[:3]]
    extra_terms = config_list(config if isinstance(config, dict) else {}, "extra_sector_terms")
    sector_hint = "、".join(extra_terms[:3]) if extra_terms else "自选股"
    return {
        "us_market": [
            "样例：隔夜美股主要指数、美元、美债收益率、热门科技股需要在盘前复核 | offline-sample",
        ],
        "sectors": [
            "样例：关注 {} 相关行业新闻和产业链催化 | offline-sample".format("、".join([name for name in stock_names if name]) or sector_hint),
        ],
        "companies": [
            "样例：复核 {} 的公告、研报和新闻异动 | offline-sample".format("、".join([name for name in candidate_names if name]) or "候选股"),
        ],
        "risks": [
            "样例：该文件为离线样例，不代表真实新闻；正式盘前请运行联网采集或手工导入 external notes。",
        ],
    }


def safe_load_watchlist(path):
    # type: (str) -> List[Dict[str, Any]]
    try:
        return load_watchlist(path)
    except Exception:
        return []


def clean_term(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    text = re.sub(r"观察$", "", text)
    text = re.sub(r"\s+", " ", text)
    if not text or text in ("0", "nan", "None"):
        return ""
    return text


def clean_rss_text(value):
    # type: (str) -> str
    text = unescape(str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text


def compact_pubdate(value):
    # type: (str) -> str
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = parse_pubdate(text)
    if parsed is not None:
        return parsed.strftime("%Y-%m-%d %H:%M:%S +08:00")
    return text.replace("GMT", "UTC")


def parse_pubdate(value):
    # type: (str) -> Any
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = parsedate_to_datetime(text)
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CHINA_TZ)
    return parsed.astimezone(CHINA_TZ)


def normalize_item_key(item):
    # type: (Dict[str, str]) -> str
    title = item.get("title") or ""
    return normalize_seen_key(title)


def normalize_seen_key(value):
    # type: (str) -> str
    return re.sub(r"[\W_]+", "", value.lower(), flags=re.UNICODE)[:160]


def get_child_text(parent, name):
    # type: (Any, str) -> str
    child = parent.find(name)
    if child is None or child.text is None:
        return ""
    return child.text


def default_output_path(output_dir):
    # type: (str) -> Path
    now = china_now()
    today = now.strftime("%Y-%m-%d")
    stamp = now.strftime("%H%M%S")
    return Path(output_dir) / "{}-external-notes-{}.yaml".format(today, stamp)


def configure_output_encoding():
    # type: () -> None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass
        buffer = getattr(stream, "buffer", None)
        if buffer is not None:
            try:
                setattr(sys, name, io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True))
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
