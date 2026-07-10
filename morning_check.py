import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Tuple

from goal_audit import compact_research_coverage, enriched_goal_items, summarize_goal_items
from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


DEFAULT_BASE_URL = "http://127.0.0.1:8765"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    if args.wait_premarket:
        return run_waiting_check(args)
    return run_single_check(args)


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 早盘只读体检")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0, help="每个接口请求超时秒数，默认 12")
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于复制或自动检查")
    parser.add_argument("--strict", action="store_true", help="只要早盘体检仍有 warning/missing 就返回非 0")
    parser.add_argument(
        "--deep-goal",
        "--deep",
        dest="deep_goal",
        action="store_true",
        help="read research coverage so objective 1 uses deep evidence",
    )
    parser.add_argument(
        "--wait-premarket",
        action="store_true",
        help="等待盘前准备 ready 或达到最大等待时间；只轮询本地看板",
    )
    parser.add_argument("--max-wait-minutes", type=float, default=120.0, help="等待盘前最多分钟数，默认 120")
    parser.add_argument("--poll-seconds", type=float, default=60.0, help="等待盘前轮询间隔秒数，默认 60，最小 5")
    return parser.parse_args()


def run_single_check(args):
    # type: (argparse.Namespace) -> int
    try:
        output = build_morning_output(fetch_morning_payloads(args.base_url, args.timeout, args.deep_goal))
    except RuntimeError as exc:
        print_fetch_error(exc, args.json)
        return 2

    print_output(output, args.json)
    if args.strict and output.get("morning_status") != "ready":
        return 1
    return 0


def run_waiting_check(args):
    # type: (argparse.Namespace) -> int
    started = time.time()
    deadline = started + max(0.0, float(args.max_wait_minutes) * 60.0)
    poll_seconds = max(5.0, float(args.poll_seconds))
    output = None
    timed_out = False

    if not args.json:
        print("AShare Copilot 早盘等待体检")
        print("开始时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
        print("等待设置：最多 {} 分钟，每 {} 秒检查一次。".format(args.max_wait_minutes, int(poll_seconds)))
        print("安全说明：只轮询本地看板；不运行流水线、不联网、不查询账户、不调用 AI、不生成交易指令。")

    while True:
        try:
            output = build_morning_output(fetch_morning_payloads(args.base_url, args.timeout, args.deep_goal))
        except RuntimeError as exc:
            if time.time() >= deadline:
                print_fetch_error(exc, args.json)
                return 2
            if not args.json:
                print("等待检查：暂时无法读取本地看板：{}。".format(exc))
            time.sleep(min(poll_seconds, max(0.0, deadline - time.time())))
            continue

        premarket_status = ((output.get("premarket") or {}).get("status") or "")
        if premarket_status == "ready":
            break

        remaining = deadline - time.time()
        if remaining <= 0:
            timed_out = True
            break

        schedule = output.get("schedule") or {}
        countdown = schedule.get("countdown_label") or ""
        if not args.json:
            print("等待检查：{} / 盘前 {} / {}".format(
                china_now_text(),
                premarket_status or "--",
                countdown or "暂无倒计时",
            ))

        seconds_until_next = schedule.get("seconds_until_next_run")
        sleep_for = poll_seconds
        if isinstance(seconds_until_next, (int, float)) and seconds_until_next > 0:
            sleep_for = min(sleep_for, float(seconds_until_next))
        sleep_for = min(sleep_for, max(0.0, remaining))
        if sleep_for <= 0:
            timed_out = True
            break
        time.sleep(sleep_for)

    if output is None:
        if not args.json:
            print("等待结束：没有取得可用体检结果。")
        return 2

    output["wait"] = {
        "enabled": True,
        "timed_out": timed_out,
        "elapsed_seconds": int(time.time() - started),
        "max_wait_minutes": args.max_wait_minutes,
        "poll_seconds": int(poll_seconds),
        "waited_for": "premarket_ready",
    }
    if not args.json:
        print()
        if timed_out:
            print("等待结束：达到最大等待时间，下面输出最后一次只读体检结果。")
        else:
            print("等待结束：盘前准备已 ready，下面输出最终只读体检结果。")
        print()

    print_output(output, args.json)
    if args.strict and output.get("morning_status") != "ready":
        return 1
    return 0


def fetch_morning_payloads(base_url, timeout, deep_goal=False):
    # type: (str, float, bool) -> Dict[str, Any]
    payloads = {
        "state": fetch_json(base_url, "/api/state", timeout),
        "goal": fetch_json(base_url, "/api/goal-progress", timeout),
        "today": fetch_json(base_url, "/api/today-actions", timeout),
        "premarket": fetch_json(base_url, "/api/premarket-readiness", timeout),
        "schedule": fetch_json(base_url, "/api/schedule-status", timeout),
        "candidates": fetch_json(base_url, "/api/candidates", timeout),
        "daily_plan": fetch_json(base_url, "/api/daily-plan", timeout),
        "holdings": fetch_json(base_url, "/api/holdings-status", timeout),
    }
    if deep_goal:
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


def build_morning_output(payloads):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    state = payloads.get("state") or {}
    goal = payloads.get("goal") or {}
    today = payloads.get("today") or {}
    premarket = payloads.get("premarket") or {}
    schedule = payloads.get("schedule") or {}
    candidates = payloads.get("candidates") or {}
    daily_plan = payloads.get("daily_plan") or {}
    holdings = payloads.get("holdings") or {}
    research_coverage = payloads.get("research_coverage") or {}

    runtime = compact_runtime(state)
    goals = compact_goal(goal, research_coverage)
    today_summary = compact_today(today)
    premarket_summary = compact_premarket(premarket)
    schedule_summary = compact_schedule(schedule, premarket)
    candidates_summary = compact_candidates(candidates)
    daily_plan_summary = compact_daily_plan(daily_plan)
    holdings_summary = compact_holdings(holdings)
    next_actions = build_next_actions(goals, today_summary, premarket_summary, daily_plan_summary, holdings_summary)
    morning_status = compute_morning_status(runtime, goals, premarket_summary, daily_plan_summary, holdings_summary)

    return {
        "ok": True,
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "morning_status": morning_status,
        "morning_label": morning_label(morning_status),
        "runtime": runtime,
        "goals": goals,
        "today_actions": today_summary,
        "premarket": premarket_summary,
        "schedule": schedule_summary,
        "candidates": candidates_summary,
        "daily_plan": daily_plan_summary,
        "holdings": holdings_summary,
        "research_coverage": compact_research_coverage(research_coverage) if research_coverage else {},
        "next_actions": next_actions,
        "disclaimer": "只读早盘体检；不运行流水线、不联网、不查询账户、不调用 AI、不生成交易指令。",
    }


def compact_runtime(state):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    stocks = state.get("stocks") if isinstance(state.get("stocks"), list) else []
    events = state.get("events") if isinstance(state.get("events"), list) else []
    quoted = 0
    source_counts = {}  # type: Dict[str, int]
    samples = []
    for stock in stocks:
        if not isinstance(stock, dict):
            continue
        quote = stock.get("quote") if isinstance(stock.get("quote"), dict) else {}
        price = to_float(quote.get("latest_price"))
        if price and price > 0:
            quoted += 1
            source = str(quote.get("source") or "available")
            source_counts[source] = source_counts.get(source, 0) + 1
            if len(samples) < 5:
                samples.append({
                    "code": stock.get("code"),
                    "name": stock.get("name") or stock.get("code"),
                    "price": price,
                    "source": source,
                    "received_at": quote.get("received_at"),
                    "quote_time": quote.get("updated_at"),
                })
    return {
        "mode": state.get("mode"),
        "status": state.get("status"),
        "status_message": state.get("status_message"),
        "server_time": state.get("server_time"),
        "time_zone_label": state.get("time_zone_label") or CHINA_TIME_LABEL,
        "tick_count": state.get("tick_count"),
        "stock_count": len(stocks),
        "quoted_count": quoted,
        "quote_coverage": "{}/{}".format(quoted, len(stocks)),
        "source_counts": source_counts,
        "event_count": len(events),
        "quote_samples": samples,
    }


def compact_goal(goal, research_coverage=None):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if isinstance(research_coverage, dict) and research_coverage:
        items = enriched_goal_items(goal, research_coverage)
        summary = summarize_goal_items(items, goal)
    else:
        items = goal.get("items") if isinstance(goal.get("items"), list) else []
        summary = {
            "status": goal.get("overall_status"),
            "label": goal.get("overall_label"),
            "ready_count": goal.get("ready_count"),
            "warning_count": goal.get("warning_count"),
            "missing_count": goal.get("missing_count"),
        }
    unfinished = []
    ready = []
    for item in items:
        if not isinstance(item, dict):
            continue
        compact = {
            "key": item.get("key"),
            "title": item.get("title"),
            "status": item.get("status"),
            "status_label": item.get("status_label"),
            "detail": item.get("detail"),
            "facts": item.get("facts") if isinstance(item.get("facts"), list) else [],
            "target_id": item.get("target_id"),
        }
        if item.get("status") == "ready":
            ready.append(compact)
        else:
            unfinished.append(compact)
    return {
        "overall_status": summary.get("status"),
        "overall_label": summary.get("label"),
        "ready_count": summary.get("ready_count"),
        "warning_count": summary.get("warning_count"),
        "missing_count": summary.get("missing_count"),
        "deep_research": bool(research_coverage),
        "ready": ready,
        "unfinished": unfinished,
    }


def compact_today(today):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    actions = today.get("actions") if isinstance(today.get("actions"), list) else []
    unfinished = []
    ready = []
    for action in actions:
        if not isinstance(action, dict):
            continue
        item = {
            "key": action.get("key"),
            "title": action.get("title"),
            "status": action.get("status"),
            "status_label": action.get("status_label"),
            "priority": action.get("priority"),
            "detail": action.get("detail"),
            "facts": action.get("facts") if isinstance(action.get("facts"), list) else [],
            "target_id": action.get("target_id"),
        }
        if action.get("status") == "ready":
            ready.append(item)
        else:
            unfinished.append(item)
    return {
        "overall_status": today.get("overall_status"),
        "overall_label": today.get("overall_label"),
        "attention_count": today.get("attention_count"),
        "unfinished": unfinished,
        "ready": ready,
    }


def compact_premarket(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    checks = premarket.get("checks") if isinstance(premarket.get("checks"), list) else []
    unfinished = []
    ready_count = 0
    for check in checks:
        if not isinstance(check, dict):
            continue
        if check.get("status") == "ready":
            ready_count += 1
        else:
            unfinished.append({
                "key": check.get("key"),
                "label": check.get("label"),
                "status": check.get("status"),
                "status_label": check.get("status_label"),
                "detail": check.get("detail"),
                "updated_at": check.get("updated_at"),
                "critical": bool(check.get("critical")),
            })
    return {
        "status": premarket.get("overall_status"),
        "label": premarket.get("overall_label"),
        "message": premarket.get("message"),
        "current_china_date": premarket.get("current_china_date"),
        "target_premarket_date": premarket.get("target_premarket_date"),
        "ready_check_count": ready_count,
        "warning_check_count": len(unfinished),
        "unfinished_checks": unfinished,
    }


def compact_schedule(schedule, premarket):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if not schedule:
        schedule = premarket.get("schedule") if isinstance(premarket.get("schedule"), dict) else {}
    task = schedule.get("task") if isinstance(schedule.get("task"), dict) else {}
    health = schedule.get("health") if isinstance(schedule.get("health"), dict) else {}
    return {
        "status": schedule.get("status"),
        "registered": bool(schedule.get("registered")),
        "task_name": schedule.get("task_name"),
        "target_china_time": schedule.get("target_china_time"),
        "next_run_time_china": task.get("next_run_time_china") or health.get("next_run_time_china"),
        "last_run_time_china": task.get("last_run_time_china") or health.get("last_run_time_china"),
        "health_status": health.get("status"),
        "health_title": health.get("title"),
        "health_message": health.get("message"),
        "seconds_until_next_run": health.get("seconds_until_next_run"),
        "countdown_label": health.get("countdown_label"),
        "pipeline_status": health.get("pipeline_status"),
        "result_label": health.get("result_label"),
    }


def compact_candidates(candidates):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    meta = candidates.get("metadata") if isinstance(candidates.get("metadata"), dict) else {}
    rows = candidates.get("candidates") if isinstance(candidates.get("candidates"), list) else []
    samples = []
    for row in rows:
        if not isinstance(row, dict) or len(samples) >= 5:
            continue
        decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
        if decision.get("decision") == "accepted":
            continue
        reasons = row.get("reasons") if isinstance(row.get("reasons"), list) else []
        tags = row.get("reason_tags") if isinstance(row.get("reason_tags"), list) else []
        samples.append({
            "code": row.get("code"),
            "name": row.get("name") or row.get("code"),
            "score": row.get("score"),
            "close": row.get("close"),
            "pct_5d": row.get("pct_5d"),
            "pct_20d": row.get("pct_20d"),
            "pct_60d": row.get("pct_60d"),
            "volatility_20d": row.get("volatility_20d"),
            "reason": reasons[0] if reasons else "",
            "tags": [tag.get("label") for tag in tags if isinstance(tag, dict) and tag.get("label")][:5],
            "in_watchlist": bool(row.get("in_watchlist")),
        })
    return {
        "run_id": meta.get("run_id"),
        "generated_at": meta.get("generated_at"),
        "generated_date": meta.get("generated_date"),
        "freshness_status": meta.get("freshness_status"),
        "freshness_label": meta.get("freshness_label"),
        "candidate_count": meta.get("candidate_count"),
        "pending_count": meta.get("pending_count"),
        "accepted_count": meta.get("accepted_count"),
        "rejected_count": meta.get("rejected_count"),
        "stock_count": meta.get("stock_count"),
        "bars_count": meta.get("bars_count"),
        "samples": samples,
    }


def compact_daily_plan(daily_plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    items = daily_plan.get("items") if isinstance(daily_plan.get("items"), list) else []
    draft_samples = []
    for item in items:
        if not isinstance(item, dict):
            continue
        suggestion = item.get("suggestion") if isinstance(item.get("suggestion"), dict) else {}
        if suggestion.get("status") == "draft" and len(draft_samples) < 5:
            draft_samples.append({
                "code": item.get("code"),
                "name": item.get("name") or item.get("code"),
                "plan_rank": item.get("plan_rank"),
                "plan_core": item.get("plan_core"),
                "plan_source_label": item.get("plan_source_label"),
                "planned_buy_price": suggestion.get("planned_buy_price"),
                "planned_sell_price": suggestion.get("planned_sell_price"),
                "planned_risk_price": suggestion.get("planned_risk_price"),
                "position_reference": ((item.get("position_advice") or {}).get("position_reference")
                                       if isinstance(item.get("position_advice"), dict) else ""),
            })
    return {
        "generated_at": daily_plan.get("generated_at"),
        "included_count": summary.get("included_count", len(items)),
        "source_total": summary.get("source_total", len(items)),
        "core_target": summary.get("core_target", 8),
        "max_items": summary.get("max_items", 15),
        "overflow_count": summary.get("overflow_count", 0),
        "configured_buy": summary.get("configured_buy", 0),
        "configured_sell": summary.get("configured_sell", 0),
        "configured_risk": summary.get("configured_risk", 0),
        "suggested_buy": summary.get("suggested_buy", 0),
        "suggested_sell": summary.get("suggested_sell", 0),
        "suggested_risk": summary.get("suggested_risk", 0),
        "near_or_reached_buy": summary.get("near_or_reached_buy", 0),
        "near_or_reached_sell": summary.get("near_or_reached_sell", 0),
        "near_or_reached_risk": summary.get("near_or_reached_risk", 0),
        "draft_samples": draft_samples,
    }


def compact_holdings(holdings):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "status": holdings.get("status"),
        "freshness_status": holdings.get("freshness_status"),
        "freshness_label": holdings.get("freshness_label"),
        "diagnostic_label": holdings.get("diagnostic_label"),
        "diagnostic_message": holdings.get("diagnostic_message"),
        "current_china_date": holdings.get("current_china_date"),
        "snapshot_date": holdings.get("snapshot_date"),
        "position_count": holdings.get("position_count"),
        "watchlist_match_count": holdings.get("watchlist_match_count"),
        "unmatched_count": holdings.get("unmatched_count"),
        "manual_import_command": holdings.get("manual_import_command"),
        "probe_note": holdings.get("probe_note"),
    }


def compute_morning_status(runtime, goals, premarket, daily_plan, holdings):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    if runtime.get("status") not in ("running", "starting"):
        return "missing"
    if not runtime.get("stock_count") or runtime.get("quoted_count", 0) <= 0:
        return "missing"
    if premarket.get("status") != "ready":
        return "warning"
    if goals.get("warning_count") or goals.get("missing_count"):
        return "warning"
    if holding_plan_goal_unfinished(goals) and (
        daily_plan.get("suggested_buy") or daily_plan.get("suggested_sell") or daily_plan.get("suggested_risk")
    ):
        return "warning"
    if holdings.get("freshness_status") != "fresh":
        return "warning"
    return "ready"


def morning_label(status):
    # type: (str) -> str
    labels = {
        "ready": "早盘体检已就绪",
        "warning": "早盘体检可用但仍需处理",
        "missing": "早盘体检缺少关键数据",
    }
    return labels.get(status) or status or "--"


def build_next_actions(goals, today, premarket, daily_plan, holdings):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[str]
    actions = []
    if premarket.get("status") != "ready":
        actions.append("盘前包：等待 08:30 自动刷新后运行 .\\run_morning_check.ps1；若仍未 ready，再看盘前准备面板。")
    if holding_plan_goal_unfinished(goals) and (
        daily_plan.get("suggested_buy") or daily_plan.get("suggested_sell") or daily_plan.get("suggested_risk")
    ):
        actions.append("持仓计划：在看板里先看推荐持仓和真实持仓风控，再按需查看扩展复核；把扫描买入、上行处理、下行风控当作盘中触发对照，不是手动价格线编辑任务。")
    if holdings.get("freshness_status") != "fresh":
        actions.append("持仓：从券商持仓页复制/导出表格，在看板持仓面板先“预览”，确认后再“导入快照”。")

    high_today = [
        item for item in today.get("unfinished", [])
        if item.get("priority") == "high" and item.get("key") not in ("premarket", "daily_plan", "holdings")
    ]
    for item in high_today[:3]:
        actions.append("{}：{}".format(item.get("title") or item.get("key") or "待办", item.get("detail") or ""))

    for item in goals.get("unfinished", []):
        key = item.get("key")
        if key in ("premarket", "holding_plan", "price_plan", "holdings"):
            continue
        if len(actions) >= 7:
            break
        actions.append("{}：{}".format(item.get("title") or key or "目标", item.get("detail") or ""))
    return actions


def goal_item_unfinished(goals, key):
    # type: (Dict[str, Any], str) -> bool
    unfinished = goals.get("unfinished") if isinstance(goals.get("unfinished"), list) else []
    return any(item.get("key") == key for item in unfinished if isinstance(item, dict))


def holding_plan_goal_unfinished(goals):
    # type: (Dict[str, Any]) -> bool
    return goal_item_unfinished(goals, "holding_plan") or goal_item_unfinished(goals, "price_plan")


def print_output(output, as_json):
    # type: (Dict[str, Any], bool) -> None
    if as_json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print_text(output)


def print_text(data):
    # type: (Dict[str, Any]) -> None
    runtime = data.get("runtime") or {}
    goals = data.get("goals") or {}
    premarket = data.get("premarket") or {}
    schedule = data.get("schedule") or {}
    candidates = data.get("candidates") or {}
    daily_plan = data.get("daily_plan") or {}
    holdings = data.get("holdings") or {}
    today = data.get("today_actions") or {}
    research_coverage = data.get("research_coverage") or {}

    print("AShare Copilot 早盘体检")
    print("生成时间：{}（{}）".format(data.get("generated_at") or "--", data.get("time_zone_label") or CHINA_TIME_LABEL))
    print("状态：{} / {}".format(data.get("morning_label") or "--", data.get("morning_status") or "--"))
    print("看板：{} / {} / {} / 自选 {} / 报价 {} / tick {} / 事件 {}".format(
        runtime.get("mode") or "--",
        runtime.get("status") or "--",
        runtime.get("status_message") or "--",
        runtime.get("stock_count", 0),
        runtime.get("quote_coverage") or "--",
        runtime.get("tick_count", 0),
        runtime.get("event_count", 0),
    ))
    print("看板时间：{}（{}）".format(runtime.get("server_time") or "--", runtime.get("time_zone_label") or CHINA_TIME_LABEL))
    print("行情来源：{}".format(format_source_counts(runtime.get("source_counts"))))
    print("盘前：{} / 目标 {} / 检查 ready {} warning {} / {}".format(
        premarket.get("label") or premarket.get("status") or "--",
        premarket.get("target_premarket_date") or "--",
        premarket.get("ready_check_count", 0),
        premarket.get("warning_check_count", 0),
        premarket.get("message") or "--",
    ))
    print("定时：{} / {} / 下次 {} / {}".format(
        schedule.get("status") or "--",
        schedule.get("health_status") or "--",
        format_time(schedule.get("next_run_time_china")),
        schedule.get("countdown_label") or schedule.get("health_message") or "--",
    ))
    print("目标：{} / ready {} / warning {} / missing {}".format(
        goals.get("overall_label") or goals.get("overall_status") or "--",
        goals.get("ready_count", 0),
        goals.get("warning_count", 0),
        goals.get("missing_count", 0),
    ))
    if research_coverage:
        stats = research_coverage.get("stats") or {}
        print("历史覆盖：{} / 股票 {} / 日线 {} / 覆盖 {}%".format(
            research_coverage.get("label") or research_coverage.get("status") or "--",
            stats.get("stock_count", "--"),
            stats.get("daily_bars_count", "--"),
            research_coverage.get("long_history_coverage_pct", "--"),
        ))
    print("今日待办：{} / 需处理 {}".format(
        today.get("overall_label") or today.get("overall_status") or "--",
        today.get("attention_count", 0),
    ))
    print("候选：{} / 候选 {} / 待决定 {} / 生成 {}".format(
        candidates.get("freshness_label") or candidates.get("freshness_status") or "--",
        candidates.get("candidate_count", 0),
        candidates.get("pending_count", 0),
        format_time(candidates.get("generated_at")),
    ))
    print("持仓计划：入选 {}/{}，推荐持仓≤{}，复核上限{}，剔除{}；已存买/上行/下行 {}/{}/{}，草案买/上行/下行 {}/{}/{}，近/到 {}/{}/{}".format(
        daily_plan.get("included_count", 0),
        daily_plan.get("source_total", 0),
        daily_plan.get("core_target", 8),
        daily_plan.get("max_items", 15),
        daily_plan.get("overflow_count", 0),
        daily_plan.get("configured_buy", 0),
        daily_plan.get("configured_sell", 0),
        daily_plan.get("configured_risk", 0),
        daily_plan.get("suggested_buy", 0),
        daily_plan.get("suggested_sell", 0),
        daily_plan.get("suggested_risk", 0),
        daily_plan.get("near_or_reached_buy", 0),
        daily_plan.get("near_or_reached_sell", 0),
        daily_plan.get("near_or_reached_risk", 0),
    ))
    print("持仓：{} / {} / 持仓 {} / 匹配 {} / 未匹配 {}".format(
        holdings.get("freshness_label") or holdings.get("status") or "--",
        holdings.get("diagnostic_label") or "--",
        holdings.get("position_count", 0),
        holdings.get("watchlist_match_count", 0),
        holdings.get("unmatched_count", 0),
    ))

    quote_samples = runtime.get("quote_samples") or []
    if quote_samples:
        print()
        print("行情样例：")
        for item in quote_samples[:5]:
            print("  - {} {}：{} / {} / 接收 {}".format(
                item.get("code") or "--",
                item.get("name") or "--",
                format_price(item.get("price")),
                source_label(item.get("source")),
                format_time(item.get("received_at")),
            ))

    candidate_samples = candidates.get("samples") or []
    if candidate_samples:
        print()
        print("候选样例：")
        for item in candidate_samples[:5]:
            print("  - {} {}：分 {} / 收 {} / 5日 {}% / 20日 {}% / {}".format(
                item.get("code") or "--",
                item.get("name") or "--",
                format_price(item.get("score")),
                format_price(item.get("close")),
                format_price(item.get("pct_5d")),
                format_price(item.get("pct_20d")),
                item.get("reason") or "待复核",
            ))

    draft_samples = daily_plan.get("draft_samples") or []
    if draft_samples:
        print()
        print("持仓计划草案：")
        for item in draft_samples[:5]:
            plan_label = "{}#{} {}".format("核心" if item.get("plan_core") else "扩展", item.get("plan_rank") or "-", item.get("plan_source_label") or "")
            print("  - {} {}：{} / 买入 {} / 止盈 {} / 风控 {} / {}".format(
                item.get("code") or "--",
                item.get("name") or "--",
                plan_label.strip(),
                format_price(item.get("planned_buy_price")),
                format_price(item.get("planned_sell_price")),
                format_price(item.get("planned_risk_price")),
                item.get("position_reference") or "暂无仓位参考",
            ))

    unfinished_goals = goals.get("unfinished") or []
    if unfinished_goals:
        print()
        print("未完成目标：")
        for item in unfinished_goals:
            print("  - [{}] {}：{}".format(
                str(item.get("status") or "--").upper(),
                item.get("title") or item.get("key") or "--",
                item.get("status_label") or item.get("detail") or "--",
            ))

    if premarket.get("unfinished_checks"):
        print()
        print("盘前需复核：")
        for item in premarket.get("unfinished_checks") or []:
            print("  - [{}] {}：{}".format(
                str(item.get("status") or "--").upper(),
                item.get("label") or item.get("key") or "--",
                item.get("detail") or "--",
            ))

    if data.get("next_actions"):
        print()
        print("下一步：")
        for index, action in enumerate(data.get("next_actions") or [], 1):
            print("  {}. {}".format(index, action))

    print()
    print("安全说明：{}".format(data.get("disclaimer") or "只读体检。"))


def format_source_counts(source_counts):
    # type: (Any) -> str
    if not isinstance(source_counts, dict) or not source_counts:
        return "--"
    labels = {
        "qmt_xtdata": "QMT实时",
        "qmt_full_tick": "QMT快照",
        "mock": "模拟",
    }
    parts = []
    for key in sorted(source_counts):
        parts.append("{} {}".format(labels.get(key, key), source_counts.get(key)))
    return " / ".join(parts)


def source_label(value):
    # type: (Any) -> str
    labels = {
        "qmt_xtdata": "QMT实时",
        "qmt_full_tick": "QMT快照",
        "mock": "模拟",
    }
    return labels.get(str(value or ""), str(value or "--"))


def format_price(value):
    # type: (Any) -> str
    number = to_float(value)
    if number == 0:
        return "--"
    text = "{:.3f}".format(number)
    return text.rstrip("0").rstrip(".")


def format_time(value):
    # type: (Any) -> str
    if not value:
        return "--"
    text = str(value)
    if CHINA_TIME_LABEL in text or "中国大陆时间" in text or "北京时间" in text:
        return text
    return "{}（{}）".format(text, CHINA_TIME_LABEL)


def print_fetch_error(exc, as_json):
    # type: (Exception, bool) -> None
    if as_json:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
    else:
        print("AShare Copilot 早盘体检")
        print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
        print("无法读取本地看板：{}".format(exc))
        print("请先运行：.\\open_dashboard.ps1")


def to_float(value):
    # type: (Any) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:
        return 0.0
    return number


if __name__ == "__main__":
    sys.exit(main())
