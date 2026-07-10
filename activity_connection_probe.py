import argparse
import io
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List

import yaml

from providers.qmt_readonly_activity_provider import DEFAULT_USERDATA
from providers.qmt_readonly_holdings_provider import import_qmt_trader, make_readonly_session_id
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.yaml"
DEFAULT_MARKDOWN = PROJECT_DIR / "reports" / "activity_failure" / "activity-connection-probe-latest.md"
DEFAULT_CONNECT_TIMEOUT_SECONDS = 3


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()
    report = build_connection_probe_report(args)
    output_path = Path(args.output)
    markdown_path = Path(args.markdown)
    write_yaml(output_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print("AShare Copilot QMT activity connection probe")
    print("status={}".format(report.get("status") or ""))
    print("connection_ok={}".format(bool(report.get("connection_ok"))))
    print("selected_userdata={}".format(report.get("selected_userdata") or ""))
    print("yaml={}".format(output_path))
    print("markdown={}".format(markdown_path))
    return 0 if report.get("connection_ok") else 3


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(
        description=(
            "Connect-only QMT/XtTrader preflight. It does not query accounts, "
            "positions, orders, or trades."
        )
    )
    parser.add_argument("--userdata", default=str(DEFAULT_USERDATA), help="Primary QMT userdata path.")
    parser.add_argument("--auto-userdata", action="store_true", help="Try both userdata_mini and userdata.")
    parser.add_argument("--connect-retries", type=int, default=3, help="Connect-only retry count per userdata path.")
    parser.add_argument("--retry-delay", type=float, default=0.2, help="Reserved delay hint for report consistency.")
    parser.add_argument("--connect-timeout", type=int, default=DEFAULT_CONNECT_TIMEOUT_SECONDS, help="Seconds per connect attempt.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output YAML path.")
    parser.add_argument("--markdown", default=str(DEFAULT_MARKDOWN), help="Output Markdown path.")
    return parser.parse_args()


def build_connection_probe_report(args):
    # type: (argparse.Namespace) -> Dict[str, Any]
    attempts = []  # type: List[Dict[str, Any]]
    candidates = resolve_userdata_candidates(args)
    selected_userdata = ""
    import_ok = False
    import_error = ""
    connection_ok = False
    try:
        trader_cls, _account_cls = import_qmt_trader()
        import_ok = True
    except Exception as exc:
        trader_cls = None
        import_error = str(exc)

    if import_ok and trader_cls is not None:
        for userdata in candidates:
            if not userdata.exists():
                attempts.append({
                    "userdata": str(userdata),
                    "exists": False,
                    "session_id": "",
                    "connect_result": "",
                    "status": "path_not_found",
                    "message": "userdata path not found",
                })
                continue
            for index in range(max(1, int(args.connect_retries or 1))):
                session_id = make_readonly_session_id(index)
                attempt = connect_once_with_timeout(
                    trader_cls,
                    userdata,
                    session_id,
                    max(1, int(args.connect_timeout or DEFAULT_CONNECT_TIMEOUT_SECONDS)),
                )
                attempts.append(attempt)
                if attempt.get("connect_result") == 0:
                    connection_ok = True
                    selected_userdata = str(userdata)
                    break
            if connection_ok:
                break

    status = "connect_ready" if connection_ok else "connect_unavailable"
    return {
        "report_type": "qmt_activity_connection_probe",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "status": status,
        "connection_ok": connection_ok,
        "import_ok": import_ok,
        "import_error": import_error,
        "selected_userdata": selected_userdata,
        "auto_userdata": bool(args.auto_userdata),
        "connect_retries": max(1, int(args.connect_retries or 1)),
        "connect_timeout_seconds": max(1, int(args.connect_timeout or DEFAULT_CONNECT_TIMEOUT_SECONDS)),
        "userdata_candidates": [str(item) for item in candidates],
        "attempts": attempts,
        "next_actions": build_next_actions(connection_ok),
        "interpretation": build_interpretation(connection_ok, import_ok),
        "safety_boundary": {
            "read_only": True,
            "connect_only": True,
            "does_not_query_accounts": True,
            "does_not_read_positions": True,
            "does_not_read_orders": True,
            "does_not_read_trades": True,
            "does_not_call_ai": True,
            "does_not_create_orders": True,
            "does_not_cancel_orders": True,
            "does_not_read_credentials": True,
            "connection_probe_is_not_activity_evidence": True,
        },
    }


def resolve_userdata_candidates(args):
    # type: (argparse.Namespace) -> List[Path]
    primary = Path(args.userdata)
    candidates = [primary]
    if args.auto_userdata:
        root = primary.parent if primary.name in ("userdata_mini", "userdata") else primary
        candidates.extend([root / "userdata_mini", root / "userdata"])
    result = []
    seen = set()
    for path in candidates:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result


def connect_once_with_timeout(trader_cls, userdata, session_id, timeout_seconds):
    # type: (Any, Path, int, int) -> Dict[str, Any]
    result = {"connect_result": "", "error": None}

    def worker():
        candidate = None
        try:
            candidate = trader_cls(str(userdata), session_id)
            candidate.start()
            result["connect_result"] = candidate.connect()
        except Exception as exc:
            result["error"] = exc
        finally:
            if candidate is not None:
                try:
                    candidate.stop()
                except Exception:
                    pass

    thread = threading.Thread(target=worker)
    thread.daemon = True
    thread.start()
    thread.join(timeout_seconds)
    base = {
        "userdata": str(userdata),
        "exists": userdata.exists(),
        "session_id": session_id,
        "connect_result": result.get("connect_result"),
    }
    if thread.is_alive():
        if result.get("connect_result") != "":
            connect_result = result.get("connect_result")
            base.update({
                "status": "connected_cleanup_timeout" if connect_result == 0 else "connect_failed_cleanup_timeout",
                "message": "connect_result={} returned, but cleanup did not finish within {} seconds".format(
                    connect_result,
                    timeout_seconds,
                ),
            })
            return base
        base.update({
            "status": "timeout",
            "message": "connect-only probe timed out after {} seconds".format(timeout_seconds),
        })
        return base
    if result.get("error") is not None:
        base.update({
            "status": "error",
            "message": str(result.get("error")),
            "error_type": result.get("error").__class__.__name__,
        })
        return base
    connect_result = result.get("connect_result")
    base.update({
        "status": "connected" if connect_result == 0 else "connect_failed",
        "message": "connect_result={}".format(connect_result),
    })
    return base


def build_next_actions(connection_ok):
    # type: (bool) -> List[str]
    if connection_ok:
        return [
            ".\\run_activity_readiness.ps1",
            ".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata",
            "If the confirmed probe succeeds, refresh activity archive index and decision-chain audit.",
        ]
    return [
        "Keep QMT open and logged in, then rerun .\\run_activity_connection_probe.ps1 -AutoUserdata.",
        "If connect-only remains unavailable while quotes work, use the QMT support request for read-only activity permission/service startup.",
        "Do not treat this failed connection preflight as proof of no orders or trades.",
    ]


def build_interpretation(connection_ok, import_ok):
    # type: (bool, bool) -> str
    if not import_ok:
        return "xtquant.xttrader import failed, so the local account-activity connection path is unavailable."
    if connection_ok:
        return (
            "A connect-only XtTrader session succeeded without reading accounts. "
            "This is still not activity evidence, but it is enough to justify a confirmed read-only activity probe."
        )
    return (
        "No connect-only XtTrader session succeeded. Quote data may still work, but current-day order/trade "
        "activity evidence remains blocked until the local account-activity service or permission is available."
    )


def render_markdown(report):
    # type: (Dict[str, Any]) -> str
    lines = [
        "# AShare Copilot QMT activity connection probe",
        "",
        "- Generated at ({}): {}".format(report.get("time_zone_label") or "", report.get("generated_at") or ""),
        "- Status: `{}`".format(report.get("status") or ""),
        "- Connection OK: `{}`".format(bool(report.get("connection_ok"))),
        "- Import OK: `{}`".format(bool(report.get("import_ok"))),
        "- Selected userdata: `{}`".format(report.get("selected_userdata") or "--"),
        "- Interpretation: {}".format(report.get("interpretation") or ""),
        "",
        "## Attempts",
        "",
    ]
    for item in report.get("attempts") or []:
        lines.append("- `{}` session `{}` status `{}` result `{}` message `{}`".format(
            item.get("userdata") or "",
            item.get("session_id") or "",
            item.get("status") or "",
            item.get("connect_result"),
            item.get("message") or "",
        ))
    lines.extend(["", "## Next Actions", ""])
    for item in report.get("next_actions") or []:
        lines.append("- {}".format(item))
    lines.extend(["", "## Safety", ""])
    safety = report.get("safety_boundary") if isinstance(report.get("safety_boundary"), dict) else {}
    for key, value in safety.items():
        lines.append("- {}: `{}`".format(key, value))
    lines.append("")
    return "\n".join(lines)


def write_yaml(path, payload):
    # type: (Path, Dict[str, Any]) -> None
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    temp_path.replace(path)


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
