import argparse
import os
import subprocess
import time
from pathlib import Path

from activity_refresh_status import write_activity_refresh_status
from time_utils import china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_QMT_PYTHON = Path(r"D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe")
DEFAULT_STATUS_FILE = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_EXPORT = PROJECT_DIR / "trading_activity_snapshot.yaml"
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
    env = os.environ.copy()
    deps = PROJECT_DIR / ".deps" / "qmt36"
    if deps.exists():
        env["PYTHONPATH"] = str(deps) + os.pathsep + env.get("PYTHONPATH", "")

    write_activity_refresh_status(
        "running",
        "Read-only QMT activity polling sidecar started.",
        details={
            "refresh_mode": "standalone_activity_poll_sidecar",
            "interval_seconds": args.interval,
            "query_timeout_seconds": args.query_timeout,
            "outer_timeout_seconds": args.outer_timeout,
            "export_requested": True,
            "auto_userdata": True,
        },
        path=status_file,
    )

    while True:
        started_at = china_now_iso()
        command = [
            str(args.qmt_python),
            "activity_probe.py",
            "--confirm-read-account",
            "--auto-userdata",
            "--export",
            str(args.output),
            "--query-timeout",
            str(args.query_timeout),
            "--status-file",
            str(status_file),
        ]
        out_path = log_dir / "activity-sidecar-probe.out.log"
        err_path = log_dir / "activity-sidecar-probe.err.log"
        direct_success = False
        with out_path.open("ab", buffering=0) as out, err_path.open("ab", buffering=0) as err:
            try:
                if args.gui_export_mode != "prefer":
                    result = run_hidden_child(
                        command,
                        cwd=str(PROJECT_DIR),
                        env=env,
                        stdout=out,
                        stderr=err,
                        timeout=max(args.query_timeout + 5, args.outer_timeout),
                    )
                    direct_success = result.returncode == 0
            except subprocess.TimeoutExpired as exc:
                write_activity_refresh_status(
                    "timeout",
                    "Read-only QMT activity polling sidecar killed a stuck probe after {} seconds.".format(
                        max(args.query_timeout + 5, args.outer_timeout)
                    ),
                    details={
                        "refresh_mode": "standalone_activity_poll_sidecar",
                        "error_type": exc.__class__.__name__,
                        "started_at": started_at,
                        "interval_seconds": args.interval,
                        "query_timeout_seconds": args.query_timeout,
                    },
                    path=status_file,
                )
            except Exception as exc:
                write_activity_refresh_status(
                    "failed",
                    str(exc),
                    details={
                        "refresh_mode": "standalone_activity_poll_sidecar",
                        "error_type": exc.__class__.__name__,
                        "started_at": started_at,
                        "interval_seconds": args.interval,
                        "query_timeout_seconds": args.query_timeout,
                    },
                    path=status_file,
                )
        if should_import_gui_export(args, direct_success):
            run_gui_export_import(args, env, log_dir, status_file)
        time.sleep(max(60, int(args.interval or 120)))


def parse_args():
    parser = argparse.ArgumentParser(description="Read-only QMT activity polling sidecar")
    parser.add_argument("--interval", type=int, default=120, help="Polling interval seconds, minimum 60")
    parser.add_argument("--query-timeout", type=int, default=20, help="Per-probe QMT query timeout seconds")
    parser.add_argument("--outer-timeout", type=int, default=30, help="Outer process timeout seconds")
    parser.add_argument("--qmt-python", default=str(DEFAULT_QMT_PYTHON), help="QMT Python executable")
    parser.add_argument("--status-file", default=str(DEFAULT_STATUS_FILE), help="Activity refresh status YAML path")
    parser.add_argument("--output", default=str(DEFAULT_EXPORT), help="Latest activity snapshot YAML path")
    parser.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR), help="Sidecar log directory")
    parser.add_argument("--gui-export-dir", default="", help="Optional QMT GUI data-export directory for order/trade CSV fallback")
    parser.add_argument(
        "--gui-export-mode",
        choices=("fallback", "always", "prefer"),
        default="fallback",
        help="fallback imports GUI CSV only when XtTrader probing fails; prefer skips XtTrader and imports CSV only",
    )
    return parser.parse_args()


def should_import_gui_export(args, direct_success):
    # type: (argparse.Namespace, bool) -> bool
    if not args.gui_export_dir:
        return False
    export_dir = Path(args.gui_export_dir)
    if not export_dir.exists() or not export_dir.is_dir():
        return False
    if args.gui_export_mode == "always":
        return True
    if args.gui_export_mode == "prefer":
        return True
    return not direct_success


def run_gui_export_import(args, env, log_dir, status_file):
    # type: (argparse.Namespace, dict, Path, Path) -> None
    command = [
        str(args.qmt_python),
        "activity_import.py",
        "--input-dir",
        str(args.gui_export_dir),
        "--output",
        str(args.output),
        "--status-file",
        str(status_file),
    ]
    out_path = log_dir / "activity-sidecar-gui-import.out.log"
    err_path = log_dir / "activity-sidecar-gui-import.err.log"
    with out_path.open("ab", buffering=0) as out, err_path.open("ab", buffering=0) as err:
        try:
            run_hidden_child(
                command,
                cwd=str(PROJECT_DIR),
                env=env,
                stdout=out,
                stderr=err,
                timeout=20,
            )
        except subprocess.TimeoutExpired as exc:
            write_activity_refresh_status(
                "timeout",
                "QMT GUI activity CSV import timed out after 20 seconds.",
                details={
                    "refresh_mode": "qmt_gui_csv_export_import",
                    "error_type": exc.__class__.__name__,
                    "gui_export_dir": str(args.gui_export_dir),
                },
                path=status_file,
            )
        except Exception as exc:
            write_activity_refresh_status(
                "failed",
                str(exc),
                details={
                    "refresh_mode": "qmt_gui_csv_export_import",
                    "error_type": exc.__class__.__name__,
                    "gui_export_dir": str(args.gui_export_dir),
                },
                path=status_file,
            )


if __name__ == "__main__":
    raise SystemExit(main())
