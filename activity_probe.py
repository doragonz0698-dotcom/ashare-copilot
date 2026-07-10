import argparse
import io
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List

from rich.console import Console
from rich.table import Table

from activity_refresh_status import DEFAULT_ACTIVITY_REFRESH_STATUS, write_activity_refresh_status
from providers.qmt_readonly_activity_provider import DEFAULT_USERDATA, QmtReadonlyActivityProvider, write_activity_snapshot


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_EXPORT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_QUERY_TIMEOUT_SECONDS = 20


class ActivityProbeTimeout(RuntimeError):
    pass


class ActivityProbeCandidatesFailed(RuntimeError):
    def __init__(self, message, candidate_errors):
        # type: (str, List[Dict[str, Any]]) -> None
        RuntimeError.__init__(self, message)
        self.candidate_errors = candidate_errors


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    console = Console(legacy_windows=False)
    if not args.confirm_read_account:
        console.print("[bold yellow]这是只读委托/成交活动探针，会读取本地 QMT 会话中的当日活动摘要。[/bold yellow]")
        console.print("如果确认要读取，请重新运行并添加：")
        console.print("[bold]--confirm-read-account[/bold]")
        return 2

    userdata_candidates = resolve_userdata_candidates(args)
    status_path = Path(args.status_file)
    write_activity_refresh_status(
        "running",
        "Read-only QMT activity probe started.",
        details={
            "refresh_mode": "standalone_activity_probe",
            "query_timeout_seconds": int(args.query_timeout),
            "archive_requested": bool(args.archive),
            "export_requested": bool(args.export),
            "auto_userdata": bool(args.auto_userdata),
            "userdata_candidates": [str(path) for path in userdata_candidates],
        },
        path=status_path,
    )
    selected_userdata = ""
    candidate_errors = []
    try:
        snapshot, selected_userdata, candidate_errors = read_snapshot_from_candidates(args, userdata_candidates)
    except ActivityProbeTimeout as exc:
        candidate_errors = getattr(exc, "candidate_errors", candidate_errors)
        message = str(exc)
        write_activity_refresh_status(
            "timeout",
            message,
            details={
                "error_type": "ActivityProbeTimeout",
                "refresh_mode": "standalone_activity_probe",
                "query_timeout_seconds": int(args.query_timeout),
                "archive_requested": bool(args.archive),
                "export_requested": bool(args.export),
                "auto_userdata": bool(args.auto_userdata),
                "userdata_candidates": [str(path) for path in userdata_candidates],
                "candidate_errors": candidate_errors,
            },
            path=status_path,
        )
        console.print("[bold red]活动探测超时：{}[/bold red]".format(message))
        console.print("未写出活动快照；委托/成交证据仍应保持为缺口。")
        return 5
    except ActivityProbeCandidatesFailed as exc:
        candidate_errors = exc.candidate_errors
        write_activity_refresh_status(
            "failed",
            str(exc),
            details={
                "error_type": exc.__class__.__name__,
                "refresh_mode": "standalone_activity_probe",
                "query_timeout_seconds": int(args.query_timeout),
                "archive_requested": bool(args.archive),
                "export_requested": bool(args.export),
                "auto_userdata": bool(args.auto_userdata),
                "userdata_candidates": [str(path) for path in userdata_candidates],
                "candidate_errors": candidate_errors,
            },
            path=status_path,
        )
        console.print("[bold red]activity probe failed:[/bold red] {}".format(exc))
        console.print("QMT GUI may already be logged in; this means the local XtTrader order/trade query channel did not connect.")
        console.print("Check minibroker/BrokerProxy, local account-query service startup, or broker-side read-only query permission.")
        return 4
    except Exception as exc:
        candidate_errors = getattr(exc, "candidate_errors", candidate_errors)
        write_activity_refresh_status(
            "failed",
            str(exc),
            details={
                "error_type": exc.__class__.__name__,
                "refresh_mode": "standalone_activity_probe",
                "query_timeout_seconds": int(args.query_timeout),
            "archive_requested": bool(args.archive),
            "export_requested": bool(args.export),
            "auto_userdata": bool(args.auto_userdata),
            "userdata_candidates": [str(path) for path in userdata_candidates],
            "candidate_errors": candidate_errors,
            },
            path=status_path,
        )
        console.print("[bold red]活动探测失败：{}[/bold red]".format(exc))
        console.print("QMT 客户端可能已经登录；此错误表示本地 XtTrader 委托/成交查询通道没有连上。")
        console.print("请检查 minibroker/BrokerProxy、本地账户查询服务启动状态，或券商侧只读查询权限。")
        return 4

    print_snapshot(console, snapshot)
    export_path = ""
    archive_path = ""
    if args.export:
        export_path = Path(args.export)
        write_activity_snapshot(export_path, snapshot)
        console.print("[dim]已导出只读活动快照：{}[/dim]".format(export_path.resolve()))
    if args.archive:
        archive_path = archive_activity_snapshot(Path(args.archive_dir), snapshot)
        console.print("[dim]已归档只读活动快照：{}[/dim]".format(archive_path.resolve()))
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    write_activity_refresh_status(
        "success",
        "Read-only QMT activity probe refreshed.",
        details={
            "refresh_mode": "standalone_activity_probe",
            "order_count": int(summary.get("order_count") or 0),
            "trade_count": int(summary.get("trade_count") or 0),
            "code_count": int(summary.get("code_count") or 0),
            "archive_requested": bool(args.archive),
            "export_requested": bool(args.export),
            "auto_userdata": bool(args.auto_userdata),
            "userdata_candidates": [str(path) for path in userdata_candidates],
            "selected_userdata": str(selected_userdata or ""),
            "candidate_errors": candidate_errors,
        },
        export_path=str(export_path or ""),
        archive_path=str(archive_path or ""),
        path=status_path,
    )
    return 0


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot QMT 只读委托/成交活动探针")
    parser.add_argument("--confirm-read-account", action="store_true", help="确认读取本地 QMT 账户活动信息")
    parser.add_argument("--userdata", default=str(DEFAULT_USERDATA), help="MiniQMT userdata 路径")
    parser.add_argument("--auto-userdata", action="store_true", help="自动尝试 userdata_mini 和 userdata 只读候选路径")
    parser.add_argument("--account-index", type=int, default=1, help="使用第几个账户，默认 1")
    parser.add_argument("--account-type", default="STOCK", help="账号类型，默认 STOCK")
    parser.add_argument("--connect-retries", type=int, default=3, help="只读账户连接重试次数，默认 3")
    parser.add_argument("--retry-delay", type=float, default=0.4, help="连接重试间隔秒数，默认 0.4")
    parser.add_argument("--query-timeout", type=int, default=DEFAULT_QUERY_TIMEOUT_SECONDS, help="只读活动查询超时秒数，默认 20")
    parser.add_argument("--status-file", default=str(DEFAULT_ACTIVITY_REFRESH_STATUS), help="活动刷新状态 YAML 路径")
    parser.add_argument("--export", nargs="?", const=str(DEFAULT_EXPORT), default="", help="导出活动快照 YAML，不保存账号全号")
    parser.add_argument("--archive", action="store_true", help="把本次只读活动快照按时间归档，用于后续历史样本/复盘")
    parser.add_argument("--archive-dir", default=str(DEFAULT_ARCHIVE_DIR), help="活动快照归档目录")
    return parser.parse_args()


def resolve_userdata_candidates(args):
    # type: (argparse.Namespace) -> List[Path]
    primary = Path(args.userdata)
    candidates = [primary]
    if args.auto_userdata:
        root = primary.parent if primary.name in ("userdata_mini", "userdata") else primary
        for path in (root / "userdata_mini", root / "userdata"):
            if path not in candidates:
                candidates.append(path)
    result = []
    seen = set()
    for path in candidates:
        text = str(path)
        if text in seen:
            continue
        seen.add(text)
        result.append(path)
    return result


def read_snapshot_from_candidates(args, userdata_candidates):
    # type: (argparse.Namespace, List[Path]) -> Any
    errors = []
    for userdata in userdata_candidates:
        if not userdata.exists():
            errors.append({
                "userdata": str(userdata),
                "error_type": "PathNotFound",
                "message": "userdata path not found",
            })
            continue
        provider = QmtReadonlyActivityProvider(
            userdata=userdata,
            account_index=args.account_index,
            account_type=args.account_type,
            connect_retries=args.connect_retries,
            retry_delay=args.retry_delay,
        )
        try:
            snapshot = read_snapshot_with_timeout(provider, args.query_timeout)
            snapshot["activity_probe"] = {
                "selected_userdata": str(userdata),
                "auto_userdata": bool(args.auto_userdata),
                "candidate_count": len(userdata_candidates),
                "candidate_errors": errors,
            }
            return snapshot, str(userdata), errors
        except ActivityProbeTimeout as exc:
            errors.append({
                "userdata": str(userdata),
                "error_type": exc.__class__.__name__,
                "message": str(exc),
            })
            exc.candidate_errors = errors
            raise
        except Exception as exc:
            errors.append({
                "userdata": str(userdata),
                "error_type": exc.__class__.__name__,
                "message": str(exc),
            })
    raise ActivityProbeCandidatesFailed(
        "QMT read-only activity query failed for all userdata candidates: {}".format(
            format_candidate_errors(errors)
        ),
        errors,
    )


def format_candidate_errors(errors):
    # type: (List[Dict[str, Any]]) -> str
    parts = []
    for item in errors or []:
        parts.append("{} -> {}: {}".format(
            item.get("userdata") or "--",
            item.get("error_type") or "--",
            item.get("message") or "--",
        ))
    return "; ".join(parts) or "no candidate attempts"


def read_snapshot_with_timeout(provider, timeout_seconds):
    # type: (QmtReadonlyActivityProvider, int) -> Dict[str, Any]
    result = {"snapshot": None, "error": None}

    def worker():
        try:
            result["snapshot"] = provider.read_snapshot()
        except Exception as exc:
            result["error"] = exc

    timeout = max(1, int(timeout_seconds or DEFAULT_QUERY_TIMEOUT_SECONDS))
    thread = threading.Thread(target=worker)
    thread.daemon = True
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise ActivityProbeTimeout(
            "Read-only QMT activity probe timed out after {} seconds; no activity snapshot was written.".format(
                timeout
            )
        )
    if result.get("error") is not None:
        raise result["error"]
    return result["snapshot"] or {}


def print_snapshot(console, snapshot):
    # type: (Console, Dict[str, Any]) -> None
    summary = snapshot.get("summary") or {}
    console.print(
        "[bold cyan]只读活动快照[/bold cyan] {} 委托 {} / 成交 {}".format(
            snapshot.get("account_id_masked") or "",
            summary.get("order_count") or 0,
            summary.get("trade_count") or 0,
        )
    )
    print_table(console, "当日委托摘要", snapshot.get("orders") or [])
    print_table(console, "当日成交摘要", snapshot.get("trades") or [])
    print_code_summary(console, snapshot.get("summary_by_code") or {})


def print_table(console, title, rows):
    # type: (Console, str, Any) -> None
    table = Table(title=title)
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("时间")
    table.add_column("方向")
    table.add_column("价格", justify="right")
    table.add_column("数量", justify="right")
    table.add_column("状态")
    for item in rows[:30]:
        table.add_row(
            str(item.get("code") or ""),
            str(item.get("name") or ""),
            str(item.get("time") or ""),
            str(item.get("direction") or ""),
            str(item.get("price") or ""),
            str(item.get("volume") or ""),
            str(item.get("status") or item.get("status_message") or ""),
        )
    if not rows:
        table.add_row("--", "--", "--", "--", "--", "--", "暂无")
    console.print(table)


def print_code_summary(console, summary_by_code):
    # type: (Console, Dict[str, Any]) -> None
    table = Table(title="按代码活动复核摘要")
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("委托", justify="right")
    table.add_column("成交", justify="right")
    table.add_column("成交量", justify="right")
    table.add_column("均价", justify="right")
    table.add_column("复核标记")
    rows = []
    if isinstance(summary_by_code, dict):
        rows = sorted(summary_by_code.values(), key=lambda item: str(item.get("code") or ""))
    for item in rows[:40]:
        table.add_row(
            str(item.get("code") or ""),
            str(item.get("name") or ""),
            str(item.get("order_count") or 0),
            str(item.get("trade_count") or 0),
            str(item.get("trade_volume_total") or 0),
            str(item.get("average_trade_price") or ""),
            ",".join(str(flag) for flag in (item.get("manual_review_flags") or [])[:4]),
        )
    if not rows:
        table.add_row("--", "--", "0", "0", "0", "--", "暂无")
    console.print(table)


def archive_activity_snapshot(directory, snapshot):
    # type: (Path, Dict[str, Any]) -> Path
    timestamp = str(snapshot.get("timestamp") or "").replace(":", "").replace("-", "").replace(" ", "-")
    if not timestamp:
        timestamp = "activity"
    target = directory / "{}.yaml".format(timestamp)
    write_activity_snapshot(target, snapshot)
    return target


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
