import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from time_utils import china_now_iso, china_now_text


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_QMT_PYTHON = Path(r"D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe")
DEFAULT_USERDATA = Path(r"D:\DFZQxtqmt_client_real_win64\userdata_mini")
DEFAULT_OUTPUT = PROJECT_DIR / "holdings_snapshot.yaml"
DEFAULT_STATUS_FILE = PROJECT_DIR / "reports" / "preopen" / "holdings-refresh-latest.json"
DEFAULT_LOG_DIR = PROJECT_DIR / "logs"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_hidden_child(command, cwd, env, stdout, stderr, timeout):
    kwargs = {
        "cwd": cwd,
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": stdout,
        "stderr": stderr,
        "timeout": timeout,
    }
    if os.name == "nt" and CREATE_NO_WINDOW:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return subprocess.run(command, **kwargs)


def main():
    args = parse_args()
    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    status_file = Path(args.status_file)
    output_path = Path(args.output)
    env = os.environ.copy()
    deps = PROJECT_DIR / ".deps" / "qmt36"
    if deps.exists():
        env["PYTHONPATH"] = str(deps) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"

    write_status(
        status_file,
        "running",
        "Read-only QMT holdings polling sidecar started.",
        {
            "refresh_mode": "standalone_holdings_poll_sidecar",
            "interval_seconds": args.interval,
            "query_timeout_seconds": args.query_timeout,
            "outer_timeout_seconds": args.outer_timeout,
            "snapshot_path": str(output_path),
        },
    )

    while True:
        started_at = china_now_iso()
        command = [
            str(args.qmt_python),
            "positions_probe.py",
            "--confirm-read-account",
            "--userdata",
            str(args.userdata),
            "--account-index",
            str(args.account_index),
            "--export",
            str(output_path),
        ]
        out_path = log_dir / "holdings-sidecar-probe.out.log"
        err_path = log_dir / "holdings-sidecar-probe.err.log"
        timeout_seconds = max(args.query_timeout + 5, args.outer_timeout)
        with out_path.open("ab", buffering=0) as out, err_path.open("ab", buffering=0) as err:
            try:
                completed = run_hidden_child(
                    command,
                    cwd=str(PROJECT_DIR),
                    env=env,
                    stdout=out,
                    stderr=err,
                    timeout=timeout_seconds,
                )
                if completed.returncode == 0:
                    write_status(
                        status_file,
                        "success",
                        "Read-only QMT holdings snapshot refreshed.",
                        {
                            "refresh_mode": "standalone_holdings_poll_sidecar",
                            "started_at": started_at,
                            "interval_seconds": args.interval,
                            "query_timeout_seconds": args.query_timeout,
                            "snapshot_path": str(output_path),
                            "exit_code": completed.returncode,
                        },
                    )
                else:
                    write_status(
                        status_file,
                        "failed",
                        "Read-only QMT holdings probe exited with code {}.".format(completed.returncode),
                        {
                            "refresh_mode": "standalone_holdings_poll_sidecar",
                            "started_at": started_at,
                            "interval_seconds": args.interval,
                            "query_timeout_seconds": args.query_timeout,
                            "snapshot_path": str(output_path),
                            "exit_code": completed.returncode,
                        },
                    )
            except subprocess.TimeoutExpired as exc:
                write_status(
                    status_file,
                    "timeout",
                    "Read-only QMT holdings polling sidecar killed a stuck probe after {} seconds.".format(
                        timeout_seconds
                    ),
                    {
                        "refresh_mode": "standalone_holdings_poll_sidecar",
                        "error_type": exc.__class__.__name__,
                        "started_at": started_at,
                        "interval_seconds": args.interval,
                        "query_timeout_seconds": args.query_timeout,
                        "snapshot_path": str(output_path),
                    },
                )
            except Exception as exc:
                write_status(
                    status_file,
                    "failed",
                    str(exc),
                    {
                        "refresh_mode": "standalone_holdings_poll_sidecar",
                        "error_type": exc.__class__.__name__,
                        "started_at": started_at,
                        "interval_seconds": args.interval,
                        "query_timeout_seconds": args.query_timeout,
                        "snapshot_path": str(output_path),
                    },
                )
        time.sleep(max(30, int(args.interval or 60)))


def parse_args():
    parser = argparse.ArgumentParser(description="Read-only QMT holdings polling sidecar")
    parser.add_argument("--interval", type=int, default=60, help="Polling interval seconds, minimum 30")
    parser.add_argument("--query-timeout", type=int, default=20, help="Per-probe QMT query timeout seconds")
    parser.add_argument("--outer-timeout", type=int, default=35, help="Outer process timeout seconds")
    parser.add_argument("--qmt-python", default=str(DEFAULT_QMT_PYTHON), help="QMT Python executable")
    parser.add_argument("--userdata", default=str(DEFAULT_USERDATA), help="QMT userdata path")
    parser.add_argument("--account-index", type=int, default=1, help="QMT account index")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Latest holdings snapshot YAML path")
    parser.add_argument("--status-file", default=str(DEFAULT_STATUS_FILE), help="Holdings refresh status JSON path")
    parser.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR), help="Sidecar log directory")
    return parser.parse_args()


def write_status(path, status, message, details):
    payload = {
        "generated_at": china_now_text(),
        "timestamp": china_now_iso(),
        "time_zone_label": "China Mainland time / Beijing time",
        "status": status,
        "message": message,
        "read_only": True,
        "queries_holdings_asset_positions": True,
        "queries_orders_or_trades": False,
        "calls_ai": False,
        "broker_action": False,
        "blocks_official_account_plan": status != "success",
        "details": details or {},
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(path)


if __name__ == "__main__":
    raise SystemExit(main())
