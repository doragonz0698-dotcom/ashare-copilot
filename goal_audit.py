import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, List, Tuple

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


DEFAULT_BASE_URL = "http://127.0.0.1:8765"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    try:
        payloads = fetch_audit_payloads(args.base_url, args.timeout, args.deep_research, args.direct)
    except RuntimeError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print("AShare Copilot 目标审计")
            print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
            print("无法读取本地看板：{}".format(exc))
            print("请先运行：.\\open_dashboard.ps1，或使用：python goal_audit.py --direct")
        return 2

    if args.json:
        print(json.dumps(build_json_output(payloads), ensure_ascii=False, indent=2))
    else:
        print_text_audit(payloads)

    audited_items = enriched_goal_items(
        payloads.get("goal", {}),
        payloads.get("research_coverage", {}),
    )
    if args.strict and has_unfinished_items(audited_items):
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 目标进度只读审计")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=8.0, help="每个接口请求超时秒数，默认 8")
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于复制或自动检查")
    parser.add_argument("--strict", action="store_true", help="只要还有 warning/missing 项就返回非 0")
    parser.add_argument("--direct", action="store_true", help="不启动/读取 HTTP 看板，直接用本地文件构建目标审计 payload")
    parser.add_argument(
        "--deep-research",
        "--deep",
        dest="deep_research",
        action="store_true",
        help="额外读取历史覆盖详情，补充第 1 项证据；会比普通审计慢",
    )
    return parser.parse_args()


def fetch_audit_payloads(base_url, timeout, deep_research=False, direct=False):
    # type: (str, float, bool, bool) -> Dict[str, Any]
    if direct:
        from local_dashboard_payloads import build_direct_goal_payloads

        return build_direct_goal_payloads(deep_research=deep_research)
    payloads = {
        "goal": fetch_json(base_url, "/api/goal-progress", timeout),
        "state": fetch_json(base_url, "/api/state", timeout),
        "holdings": fetch_json(base_url, "/api/holdings-status", timeout),
        "premarket": fetch_json(base_url, "/api/premarket-readiness", timeout),
    }
    if deep_research:
        payloads["research_coverage"] = fetch_json(base_url, "/api/research-coverage", timeout)
    return payloads


def fetch_json(base_url, path, timeout):
    # type: (str, str, float) -> Dict[str, Any]
    url = base_url.rstrip("/") + path
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise RuntimeError("{} 请求失败：{}".format(url, getattr(exc, "reason", exc)))
    except Exception as exc:
        raise RuntimeError("{} 请求失败：{}".format(url, exc))

    try:
        data = json.loads(raw)
    except Exception as exc:
        raise RuntimeError("{} 返回内容不是 JSON：{}".format(url, exc))
    if not isinstance(data, dict):
        raise RuntimeError("{} 返回内容格式异常。".format(url))
    return data


def build_json_output(payloads):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    goal = payloads.get("goal", {})
    state = payloads.get("state", {})
    holdings = payloads.get("holdings", {})
    premarket = payloads.get("premarket", {})
    research_coverage = payloads.get("research_coverage", {})
    items = enriched_goal_items(goal, research_coverage)
    summary = summarize_goal_items(items, goal)
    return {
        "ok": True,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall": {
            "status": summary.get("status"),
            "label": summary.get("label"),
            "ready_count": summary.get("ready_count"),
            "warning_count": summary.get("warning_count"),
            "missing_count": summary.get("missing_count"),
        },
        "runtime": {
            "mode": state.get("mode"),
            "status": state.get("status"),
            "status_message": state.get("status_message"),
            "server_time": state.get("server_time"),
            "stock_count": count_list(state.get("stocks")),
            "event_count": count_list(state.get("events")),
        },
        "items": items,
        "holdings": compact_holdings(holdings),
        "premarket": compact_premarket(premarket),
        "research_coverage": compact_research_coverage(research_coverage),
        "source": payloads.get("source") or {
            "type": "http_dashboard_payloads",
            "base_url": DEFAULT_BASE_URL,
        },
        "next_actions": build_next_actions(items),
        "disclaimer": goal.get("disclaimer") or "只读审计，不查询账户、不调用 AI、不生成交易指令。",
    }


def print_text_audit(payloads):
    # type: (Dict[str, Any]) -> None
    goal = payloads.get("goal", {})
    state = payloads.get("state", {})
    holdings = payloads.get("holdings", {})
    premarket = payloads.get("premarket", {})
    research_coverage = payloads.get("research_coverage", {})
    items = enriched_goal_items(goal, research_coverage)
    summary = summarize_goal_items(items, goal)

    print("AShare Copilot 目标进度审计")
    print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
    print("总体：{} / ready {} / warning {} / missing {}".format(
        summary.get("label") or summary.get("status") or "--",
        summary.get("ready_count", 0),
        summary.get("warning_count", 0),
        summary.get("missing_count", 0),
    ))
    print("看板：{} / {} / {} / 自选 {} / 事件 {}".format(
        state.get("mode") or "--",
        state.get("status") or "--",
        state.get("status_message") or "--",
        count_list(state.get("stocks")),
        count_list(state.get("events")),
    ))
    print("持仓：{} / {} / 持仓 {} / 匹配 {} / 未匹配 {}".format(
        holdings.get("freshness_label") or holdings.get("status") or "--",
        holdings.get("diagnostic_label") or "--",
        holdings.get("position_count", 0),
        holdings.get("watchlist_match_count", 0),
        holdings.get("unmatched_count", 0),
    ))
    print("盘前：{} / 目标日期 {} / {}".format(
        premarket.get("overall_label") or premarket.get("overall_status") or "--",
        premarket.get("target_premarket_date") or "--",
        premarket.get("message") or "--",
    ))
    if research_coverage:
        print("历史覆盖：{}".format(format_research_coverage_summary(research_coverage)))
    print()
    print("逐项状态：")
    for index, item in enumerate(items, 1):
        print_item(index, item)

    next_actions = build_next_actions(items)
    print()
    if next_actions:
        print("下一步优先处理：")
        for index, line in enumerate(next_actions, 1):
            print("  {}. {}".format(index, line))
    else:
        print("下一步优先处理：所有项目都显示 ready；仍需按真实数据复核。")

    print()
    print("安全说明：{}".format(goal.get("disclaimer") or "只读审计，不查询账户、不调用 AI、不生成交易指令。"))


def print_item(index, item):
    # type: (int, Dict[str, Any]) -> None
    status = item.get("status") or "--"
    title = item.get("title") or "目标 {}".format(index)
    label = item.get("status_label") or "--"
    detail = item.get("detail") or "--"
    print("  {}. [{}] {} - {}".format(index, status.upper(), title, label))
    print("     {}".format(detail))
    facts = item.get("facts") if isinstance(item.get("facts"), list) else []
    if facts:
        print("     证据：{}".format("；".join("{} {}".format(fact.get("label", "--"), format_fact_value(fact)) for fact in facts)))
    if item.get("button_label") or item.get("target_id"):
        print("     页面入口：{} / {}".format(item.get("button_label") or "--", item.get("target_id") or "--"))


def enriched_goal_items(goal, research_coverage):
    # type: (Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    source_items = goal.get("items") if isinstance(goal.get("items"), list) else []
    items = []
    for item in source_items:
        copied = dict(item)
        if copied.get("key") == "history" and isinstance(research_coverage, dict) and research_coverage:
            copied = enrich_history_item(copied, research_coverage)
        items.append(copied)
    return items


def summarize_goal_items(items, goal=None):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    ready_count = len([item for item in items if item.get("status") == "ready"])
    warning_count = len([item for item in items if item.get("status") == "warning"])
    missing_count = len([item for item in items if item.get("status") == "missing"])
    if missing_count:
        status = "missing"
        label = "还有 {} 项缺关键资料".format(missing_count)
    elif warning_count:
        status = "warning"
        label = "{} 项可用但需要补强".format(warning_count)
    else:
        status = "ready"
        label = "{} 项目标阶段就绪".format(len(items))
    if goal and not items:
        status = goal.get("overall_status") or status
        label = goal.get("overall_label") or label
    return {
        "status": status,
        "label": label,
        "ready_count": ready_count,
        "warning_count": warning_count,
        "missing_count": missing_count,
    }


def format_fact_value(fact):
    # type: (Dict[str, Any]) -> Any
    label = str(fact.get("label") or "")
    value = fact.get("value", "--")
    if not value or value == "--":
        return "--"
    text = str(value)
    is_time_label = label in ("生成", "更新时间", "最近更新") or "时间" in label
    looks_like_china_timestamp = "+08:00" in text or (len(text) >= 19 and "T" in text[:19])
    if is_time_label and looks_like_china_timestamp and CHINA_TIME_LABEL not in text:
        return "{}（{}）".format(text, CHINA_TIME_LABEL)
    return value


def enrich_history_item(item, coverage):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    stats = coverage.get("stats") if isinstance(coverage.get("stats"), dict) else {}
    item["status"] = coverage.get("status") or item.get("status")
    item["status_label"] = coverage.get("label") or item.get("status_label")
    item["detail"] = coverage.get("message") or item.get("detail")
    sync_fact = find_fact_value(item.get("facts"), "同步")
    facts = [
        {"label": "股票数", "value": stats.get("stock_count", "--")},
        {"label": "有日线", "value": stats.get("codes_with_bars", "--")},
        {
            "label": "达门槛",
            "value": "{}/{}".format(
                stats.get("codes_with_min_bars", "--"),
                stats.get("min_bars_per_stock", "--"),
            ),
        },
        {"label": "日线数", "value": stats.get("daily_bars_count", "--")},
        {"label": "交易日", "value": stats.get("trade_date_count", "--")},
        {
            "label": "区间",
            "value": "{} 至 {}".format(
                stats.get("first_trade_date") or "--",
                stats.get("latest_trade_date") or "--",
            ),
        },
        {
            "label": "长期覆盖",
            "value": "{}% / 目标 {}%".format(
                coverage.get("long_history_coverage_pct", "--"),
                coverage.get("completion_target_pct", "--"),
            ),
        },
        {"label": "目标起点", "value": stats.get("target_start") or "--"},
    ]
    if sync_fact:
        facts.append({"label": "同步", "value": sync_fact})
    item["facts"] = facts
    return item


def find_fact_value(facts, label):
    # type: (Any, str) -> Any
    if not isinstance(facts, list):
        return ""
    for fact in facts:
        if isinstance(fact, dict) and fact.get("label") == label:
            return fact.get("value")
    return ""


def format_research_coverage_summary(data):
    # type: (Dict[str, Any]) -> str
    compact = compact_research_coverage(data)
    stats = compact.get("stats") or {}
    return "{} / {} / 股票 {} / 达门槛 {} / 日线 {} / 区间 {} 至 {} / 覆盖 {}%".format(
        compact.get("label") or compact.get("status") or "--",
        compact.get("generated_at") or "--",
        stats.get("stock_count", "--"),
        stats.get("codes_with_min_bars", "--"),
        stats.get("daily_bars_count", "--"),
        stats.get("first_trade_date") or "--",
        stats.get("latest_trade_date") or "--",
        compact.get("long_history_coverage_pct", "--"),
    )


def build_next_actions(goal):
    # type: (Any) -> List[str]
    if isinstance(goal, list):
        items = goal
    else:
        items = goal.get("items") if isinstance(goal, dict) and isinstance(goal.get("items"), list) else []
    actions = []
    for item in items:
        status = str(item.get("status") or "")
        if status == "ready":
            continue
        actions.append("{}：{}。{}".format(
            item.get("title") or item.get("key") or "目标",
            item.get("status_label") or status or "--",
            item.get("detail") or "",
        ))
    return actions


def has_unfinished_items(goal):
    # type: (Any) -> bool
    if isinstance(goal, list):
        items = goal
    else:
        items = goal.get("items") if isinstance(goal, dict) and isinstance(goal.get("items"), list) else []
    for item in items:
        if item.get("status") != "ready":
            return True
    return False


def compact_holdings(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "status": data.get("status"),
        "freshness_label": data.get("freshness_label"),
        "diagnostic_label": data.get("diagnostic_label"),
        "position_count": data.get("position_count"),
        "watchlist_match_count": data.get("watchlist_match_count"),
        "unmatched_count": data.get("unmatched_count"),
        "current_china_date": data.get("current_china_date"),
    }


def compact_premarket(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "status": data.get("overall_status"),
        "label": data.get("overall_label"),
        "current_china_date": data.get("current_china_date"),
        "target_premarket_date": data.get("target_premarket_date"),
        "message": data.get("message"),
    }


def compact_research_coverage(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(data, dict) or not data:
        return {}
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else {}
    return {
        "status": data.get("status"),
        "label": data.get("label"),
        "generated_at": data.get("generated_at"),
        "time_zone_label": data.get("time_zone_label"),
        "long_history_coverage_pct": data.get("long_history_coverage_pct"),
        "completion_target_pct": data.get("completion_target_pct"),
        "stats": {
            "stock_count": stats.get("stock_count"),
            "codes_with_bars": stats.get("codes_with_bars"),
            "codes_with_min_bars": stats.get("codes_with_min_bars"),
            "daily_bars_count": stats.get("daily_bars_count"),
            "trade_date_count": stats.get("trade_date_count"),
            "first_trade_date": stats.get("first_trade_date"),
            "latest_trade_date": stats.get("latest_trade_date"),
            "target_start": stats.get("target_start"),
            "min_bars_per_stock": stats.get("min_bars_per_stock"),
        },
    }


def count_list(value):
    # type: (Any) -> int
    return len(value) if isinstance(value, list) else 0


if __name__ == "__main__":
    sys.exit(main())
