"""Replay locally stored daily bars and produce an unofficial postmarket draft."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(script, *args):
    subprocess.run([sys.executable, str(ROOT / script), *args], check=True, cwd=ROOT,
                   env={"PATH": os.defpath, "PYTHON_DOTENV_DISABLED": "1", "PYTHONUTF8": "1"})


def default_research_db() -> Path:
    baostock_db = ROOT / "ashare_baostock.sqlite3"
    if baostock_db.is_file() and baostock_db.stat().st_size > 0:
        return baostock_db
    return ROOT / "ashare_copilot.sqlite3"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "local_replay")
    args = parser.parse_args()
    db_path = args.db if args.db is not None else default_research_db()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="ashare-") as work:
        db = Path(work) / "research.sqlite3"
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(db)) as copy:
                src.backup(copy)
                count, latest = copy.execute("SELECT count(*), max(trade_date) FROM daily_bars").fetchone()
                sources = [r[0] for r in copy.execute("SELECT DISTINCT source FROM daily_bars").fetchall()]
                if not latest:
                    sys.exit("No archived bars. No review generated.")
                date = datetime.strptime(str(latest), "%Y%m%d").date().isoformat()
                # Ensure events table exists (new Baostock DB may have no events table yet).
                has_events = copy.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'"
                ).fetchone()
                if has_events:
                    # The legacy review reads the latest events regardless of the chosen date.
                    copy.execute("DELETE FROM events WHERE substr(timestamp, 1, 10) != ?", (date,))
                    copy.commit()
        print(f"Local research db={db_path.name}, sources={sources}, bars={count}, last date={date}", flush=True)
        run("candidate_refresh.py", "--db", db, "--print-top", "0", "--no-qmt-name-refresh")
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT code, score, close FROM candidate_scores "
                                "WHERE run_id=(SELECT max(id) FROM analysis_runs) ORDER BY score DESC, code")
            candidates = [dict(row) for row in rows]
        out = args.output.resolve() / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        out.mkdir(parents=True)
        (out / "candidates.json").write_text(json.dumps(
            {"db": db_path.name, "sources": sources, "latest_bar": date, "candidates": candidates}, indent=2), encoding="utf-8")
        # Do not mix today's account snapshots into a historical/local research draft.
        empty = Path(work) / "absent"
        run("postmarket_review.py", "--date", date, "--event-db", db, "--output-dir", out,
            "--holdings-snapshot", empty, "--activity-snapshot", empty,
            "--activity-archive-dir", empty, "--activity-archive-index", empty,
            "--trading-memory-db", Path(work) / "unused.sqlite3")
        review = json.loads((out / f"{date}.json").read_text(encoding="utf-8"))
        if review.get("official_review") or review["ai_review"]["status"] != "skipped":
            sys.exit("Unexpected review state")
        print(f"Local research complete, AI skipped, unofficial draft, candidates={len(candidates)}, out={out}")


if __name__ == "__main__":
    main()
