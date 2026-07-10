import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List

from qmt_probe import configure_output_encoding
from time_utils import CHINA_TIME_LABEL, china_now_text


DEFAULT_BASE_URL = "http://127.0.0.1:8765"


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    if args.wait:
        return run_waiting_audit(args)
    return run_single_audit(args)


def run_single_audit(args):
    # type: (argparse.Namespace) -> int
    try:
        output = fetch_premarket_output(args.base_url, args.timeout)
    except RuntimeError as exc:
        print_fetch_error(exc, args.json)
        return 2

    print_audit_output(output, args.json)

    if args.strict and output.get("ready") is not True:
        return 1
    return 0


def run_waiting_audit(args):
    # type: (argparse.Namespace) -> int
    started = time.time()
    deadline = started + max(0.0, float(args.max_wait_minutes) * 60.0)
    poll_seconds = max(5.0, float(args.poll_seconds))
    output = None
    timed_out = False

    if not args.json:
        print("AShare Copilot 盘前等待审计")
        print("开始时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
        print("等待设置：最多 {} 分钟，每 {} 秒检查一次。".format(args.max_wait_minutes, int(poll_seconds)))
        print("安全说明：只轮询本地看板；不运行流水线、不联网、不查询账户、不调用 AI、不生成交易指令。")

    while True:
        try:
            output = fetch_premarket_output(args.base_url, args.timeout)
        except RuntimeError as exc:
            if time.time() >= deadline:
                print_fetch_error(exc, args.json)
                return 2
            if not args.json:
                print("等待检查：暂时无法读取本地看板：{}。".format(exc))
            sleep_for = min(poll_seconds, max(0.0, deadline - time.time()))
            if sleep_for <= 0:
                continue
            time.sleep(sleep_for)
            continue

        if output.get("ready") is True:
            break

        remaining_wait = deadline - time.time()
        if remaining_wait <= 0:
            timed_out = True
            break

        schedule_health = ((output.get("schedule") or {}).get("health") or {})
        schedule_status = schedule_health.get("status") or "--"
        countdown = schedule_health.get("countdown_label") or ""
        overall = output.get("overall") or {}
        if not args.json:
            print("等待检查：{} / {} / {}{}".format(
                china_now_text(),
                overall.get("label") or overall.get("status") or "--",
                schedule_status,
                " / {}".format(countdown) if countdown else "",
            ))

        seconds_until_next = schedule_health.get("seconds_until_next_run")
        sleep_for = poll_seconds
        if isinstance(seconds_until_next, (int, float)) and seconds_until_next > 0:
            sleep_for = min(sleep_for, float(seconds_until_next))
        sleep_for = min(sleep_for, max(0.0, remaining_wait))
        if sleep_for <= 0:
            timed_out = True
            break
        time.sleep(sleep_for)

    if output is None:
        if not args.json:
            print("等待结束：没有取得可用审计结果。")
        return 2

    elapsed_seconds = int(time.time() - started)
    output["wait"] = {
        "enabled": True,
        "timed_out": timed_out,
        "elapsed_seconds": elapsed_seconds,
        "max_wait_minutes": args.max_wait_minutes,
        "poll_seconds": int(poll_seconds),
    }
    if not args.json:
        print()
        if timed_out:
            print("等待结束：达到最大等待时间，下面输出最后一次只读审计结果。")
        else:
            print("等待结束：盘前检查已 ready，下面输出最终只读审计结果。")
        print()
    print_audit_output(output, args.json)

    if args.strict and output.get("ready") is not True:
        return 1
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 盘前准备只读审计")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="本地看板地址，默认 http://127.0.0.1:8765")
    parser.add_argument("--timeout", type=float, default=12.0, help="每个接口请求超时秒数，默认 12")
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于复制或自动检查")
    parser.add_argument("--strict", action="store_true", help="盘前未完全 ready 时返回非 0")
    parser.add_argument("--wait", action="store_true", help="等待到盘前检查 ready 或达到最大等待时间；只轮询本地看板")
    parser.add_argument("--max-wait-minutes", type=float, default=120.0, help="--wait 模式最多等待分钟数，默认 120")
    parser.add_argument("--poll-seconds", type=float, default=60.0, help="--wait 模式轮询间隔秒数，默认 60，最小 5")
    return parser.parse_args()


def fetch_premarket_output(base_url, timeout):
    # type: (str, float) -> Dict[str, Any]
    return build_json_output(fetch_premarket_payloads(base_url, timeout))


def print_fetch_error(exc, as_json):
    # type: (Exception, bool) -> None
    if as_json:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
    else:
        print("AShare Copilot 盘前审计")
        print("生成时间：{}（{}）".format(china_now_text(), CHINA_TIME_LABEL))
        print("无法读取本地看板：{}".format(exc))
        print("请先运行：.\\open_dashboard.ps1")


def print_audit_output(output, as_json):
    # type: (Dict[str, Any], bool) -> None
    if as_json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print_text_audit(output)


def fetch_premarket_payloads(base_url, timeout):
    # type: (str, float) -> Dict[str, Any]
    return {
        "readiness": fetch_json(base_url, "/api/premarket-readiness", timeout),
        "schedule": fetch_json(base_url, "/api/schedule-status", timeout),
        "candidates": fetch_json(base_url, "/api/candidates", timeout),
        "brief": fetch_json(base_url, "/api/premarket-brief", timeout),
        "external": fetch_json(base_url, "/api/external-notes-status", timeout),
    }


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
    readiness = payloads.get("readiness") or {}
    schedule = payloads.get("schedule") or {}
    candidates = payloads.get("candidates") or {}
    brief = payloads.get("brief") or {}
    external = payloads.get("external") or {}
    checks = compact_checks(readiness.get("checks"))
    next_actions = build_next_actions(checks)
    status = readiness.get("overall_status") or "missing"
    return {
        "ok": True,
        "ready": status == "ready",
        "generated_at": china_now_text(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall": {
            "status": status,
            "label": readiness.get("overall_label"),
            "message": readiness.get("message"),
            "current_china_date": readiness.get("current_china_date"),
            "target_premarket_date": readiness.get("target_premarket_date"),
            "source_generated_at": readiness.get("generated_at"),
        },
        "checks": checks,
        "schedule": compact_schedule(schedule),
        "candidates": compact_candidates(candidates),
        "brief": compact_brief(brief),
        "external_notes": compact_external(external),
        "next_actions": next_actions,
        "disclaimer": "只读盘前审计；不运行流水线、不联网、不查询账户、不调用 AI、不生成交易指令。",
    }


def print_text_audit(data):
    # type: (Dict[str, Any]) -> None
    overall = data.get("overall") or {}
    schedule = data.get("schedule") or {}
    candidates = data.get("candidates") or {}
    brief = data.get("brief") or {}
    external = data.get("external_notes") or {}
    time_label = data.get("time_zone_label") or CHINA_TIME_LABEL
    schedule_task = schedule.get("task") or {}
    schedule_health = schedule.get("health") or {}

    print("AShare Copilot 盘前审计")
    print("生成时间：{}（{}）".format(data.get("generated_at") or "--", time_label))
    print("目标日期：{} / 当前中国日期：{}".format(
        overall.get("target_premarket_date") or "--",
        overall.get("current_china_date") or "--",
    ))
    print("总体：{} / {} / {}".format(
        overall.get("label") or overall.get("status") or "--",
        overall.get("status") or "--",
        overall.get("message") or "--",
    ))
    print("定时任务：{} / {} / 下次 {} / 上次 {} / {}".format(
        schedule.get("status") or "--",
        schedule_health.get("status") or "--",
        format_time_with_label(schedule_task.get("next_run_time_china"), time_label),
        format_time_with_label(schedule_task.get("last_run_time_china"), time_label),
        schedule_health.get("message") or "--",
    ))
    if schedule_health.get("countdown_label"):
        print("定时等待：{}".format(schedule_health.get("countdown_label")))
    print("候选：{} / {} 只 / 待决策 {} / 生成 {}".format(
        candidates.get("freshness_label") or candidates.get("freshness_status") or "--",
        candidates.get("candidate_count", 0),
        candidates.get("pending_count", 0),
        format_time_with_label(candidates.get("generated_at"), time_label),
    ))
    print("简报：{} / 日期 {} / 生成 {}".format(
        brief.get("freshness_label") or brief.get("freshness_status") or "--",
        brief.get("brief_date") or "--",
        format_time_with_label(brief.get("generated_at"), time_label),
    ))
    print("外部线索：{} / {} 条 / 生成 {} / {}".format(
        "可用" if external.get("available") else "不可用",
        external.get("total_count", 0),
        format_time_with_label(external.get("generated_at"), time_label),
        format_section_counts(external.get("sections")),
    ))
    print()
    print("检查项：")
    for index, check in enumerate(data.get("checks") or [], 1):
        print("  {}. [{}] {} - {}".format(
            index,
            str(check.get("status") or "--").upper(),
            check.get("label") or check.get("key") or "--",
            check.get("status_label") or "--",
        ))
        print("     {}".format(check.get("detail") or "--"))
        if check.get("updated_at"):
            print("     更新时间：{}".format(format_time_with_label(check.get("updated_at"), time_label)))
        if check.get("command"):
            print("     命令提示：{}".format(check.get("command")))

    print()
    if data.get("next_actions"):
        print("下一步优先处理：")
        for index, action in enumerate(data.get("next_actions") or [], 1):
            print("  {}. {}".format(index, action))
    else:
        print("下一步优先处理：盘前检查项当前全部 ready；仍需盘前人工复核。")
    print()
    print("安全说明：{}".format(data.get("disclaimer") or "只读审计。"))


def format_time_with_label(value, label):
    # type: (Any, str) -> str
    if not value:
        return "--"
    text = str(value)
    if CHINA_TIME_LABEL in text or "中国大陆时间" in text or "北京时间" in text:
        return text
    return "{}（{}）".format(text, label or CHINA_TIME_LABEL)


def compact_checks(checks):
    # type: (Any) -> List[Dict[str, Any]]
    if not isinstance(checks, list):
        return []
    result = []
    for check in checks:
        if not isinstance(check, dict):
            continue
        result.append({
            "key": check.get("key"),
            "label": check.get("label"),
            "status": check.get("status"),
            "status_label": check.get("status_label"),
            "detail": check.get("detail"),
            "updated_at": check.get("updated_at"),
            "critical": bool(check.get("critical")),
            "action": check.get("action"),
            "command": check.get("command"),
        })
    return result


def compact_schedule(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    task = data.get("task") if isinstance(data.get("task"), dict) else {}
    health = data.get("health") if isinstance(data.get("health"), dict) else {}
    return {
        "status": data.get("status"),
        "registered": bool(data.get("registered")),
        "task_name": data.get("task_name"),
        "target_china_time": data.get("target_china_time"),
        "generated_at": data.get("generated_at"),
        "task": {
            "status": task.get("status"),
            "next_run_time_china": task.get("next_run_time_china"),
            "last_run_time_china": task.get("last_run_time_china"),
            "last_result": task.get("last_result"),
        },
        "health": {
            "status": health.get("status"),
            "title": health.get("title"),
            "message": health.get("message"),
            "result_label": health.get("result_label"),
            "pipeline_status": health.get("pipeline_status"),
            "seconds_until_next_run": health.get("seconds_until_next_run"),
            "countdown_label": health.get("countdown_label"),
        },
    }


def compact_candidates(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    return {
        "run_id": meta.get("run_id"),
        "generated_at": meta.get("generated_at"),
        "generated_date": meta.get("generated_date"),
        "freshness_status": meta.get("freshness_status"),
        "freshness_label": meta.get("freshness_label"),
        "stock_count": meta.get("stock_count"),
        "bars_count": meta.get("bars_count"),
        "candidate_count": meta.get("candidate_count"),
        "pending_count": meta.get("pending_count"),
        "accepted_count": meta.get("accepted_count"),
        "rejected_count": meta.get("rejected_count"),
    }


def compact_brief(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "id": data.get("id"),
        "brief_date": data.get("brief_date"),
        "generated_at": data.get("generated_at"),
        "title": data.get("title"),
        "summary": data.get("summary"),
        "freshness_status": data.get("freshness_status"),
        "freshness_label": data.get("freshness_label"),
        "target_premarket_date": data.get("target_premarket_date"),
    }


def compact_external(data):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    sections = []
    raw_sections = data.get("sections") if isinstance(data.get("sections"), list) else []
    for section in raw_sections:
        if not isinstance(section, dict):
            continue
        sections.append({
            "key": section.get("key"),
            "label": section.get("label"),
            "count": section.get("count"),
            "sample": section.get("sample"),
        })
    return {
        "available": bool(data.get("available")),
        "generated_at": data.get("generated_at"),
        "source": data.get("source"),
        "query_count": data.get("query_count"),
        "max_age_days": data.get("max_age_days"),
        "total_count": data.get("total_count"),
        "sections": sections,
    }


def build_next_actions(checks):
    # type: (List[Dict[str, Any]]) -> List[str]
    actions = []
    for check in checks:
        if check.get("status") == "ready":
            continue
        text = "{}：{}。{}".format(
            check.get("label") or check.get("key") or "检查项",
            check.get("status_label") or check.get("status") or "--",
            check.get("detail") or "",
        )
        command = check.get("command")
        if command:
            text = "{} 命令提示：{}".format(text, command)
        actions.append(text)
    return actions


def format_section_counts(sections):
    # type: (Any) -> str
    if not isinstance(sections, list):
        return "--"
    parts = []
    for section in sections:
        if isinstance(section, dict):
            parts.append("{} {}".format(section.get("label") or section.get("key") or "--", section.get("count", 0)))
    return " / ".join(parts) if parts else "--"


if __name__ == "__main__":
    sys.exit(main())
