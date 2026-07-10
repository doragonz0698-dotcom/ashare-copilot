import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Union


SQLITE_IN_CLAUSE_CHUNK = 800


SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_universe (
    code TEXT PRIMARY KEY,
    name TEXT,
    market TEXT,
    sector TEXT,
    source TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_bars (
    code TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume REAL,
    amount REAL,
    source TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (code, trade_date)
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    universe TEXT NOT NULL,
    stock_count INTEGER NOT NULL,
    bars_count INTEGER NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS candidate_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    score REAL NOT NULL,
    close REAL,
    pct_5d REAL,
    pct_20d REAL,
    pct_60d REAL,
    volatility_20d REAL,
    reasons_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS candidate_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    decision TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    notes TEXT,
    candidate_snapshot_json TEXT,
    UNIQUE(run_id, code)
);

CREATE TABLE IF NOT EXISTS research_sync_progress (
    job_key TEXT PRIMARY KEY,
    sector TEXT NOT NULL,
    days INTEGER NOT NULL,
    start_time TEXT,
    end_time TEXT,
    limit_count INTEGER NOT NULL,
    total_count INTEGER NOT NULL,
    next_offset INTEGER NOT NULL,
    batch_size INTEGER NOT NULL,
    completed INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS premarket_briefs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brief_date TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    sections_json TEXT NOT NULL,
    markdown TEXT NOT NULL,
    source_status_json TEXT,
    objective_evidence_contract_json TEXT,
    historical_activity_contract_report_json TEXT,
    cross_evidence_review_queue_json TEXT,
    ai_context_expansion_json TEXT,
    ai_review_json TEXT,
    brief_status TEXT,
    brief_status_label TEXT,
    official_brief INTEGER NOT NULL DEFAULT 0,
    ai_required_for_official_brief INTEGER NOT NULL DEFAULT 1,
    official_brief_policy TEXT
);
"""


def init_research_db(db_path):
    # type: (Union[str, Path]) -> None
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(SCHEMA)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_daily_bars_code_date ON daily_bars(code, trade_date)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_candidate_scores_run ON candidate_scores(run_id, score DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_candidate_scores_code ON candidate_scores(code)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_candidate_reviews_code ON candidate_reviews(code, decided_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_candidate_reviews_run ON candidate_reviews(run_id, decision)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_research_sync_updated ON research_sync_progress(updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_premarket_briefs_date ON premarket_briefs(brief_date DESC, id DESC)")
        ensure_table_columns(conn, "premarket_briefs", {
            "ai_review_json": "TEXT",
            "source_status_json": "TEXT",
            "objective_evidence_contract_json": "TEXT",
            "historical_activity_contract_report_json": "TEXT",
            "cross_evidence_review_queue_json": "TEXT",
            "ai_context_expansion_json": "TEXT",
            "brief_status": "TEXT",
            "brief_status_label": "TEXT",
            "official_brief": "INTEGER NOT NULL DEFAULT 0",
            "ai_required_for_official_brief": "INTEGER NOT NULL DEFAULT 1",
            "official_brief_policy": "TEXT",
        })


def ensure_table_columns(conn, table_name, columns):
    # type: (sqlite3.Connection, str, Dict[str, str]) -> None
    existing = set()
    for row in conn.execute("PRAGMA table_info({})".format(table_name)).fetchall():
        existing.add(str(row[1]))
    for name, definition in columns.items():
        if name not in existing:
            conn.execute("ALTER TABLE {} ADD COLUMN {} {}".format(table_name, name, definition))


def upsert_stock_universe(db_path, rows):
    # type: (Union[str, Path], Iterable[Dict[str, Any]]) -> int
    init_research_db(db_path)
    count = 0
    with sqlite3.connect(str(db_path)) as conn:
        for row in rows:
            code = row["code"]
            name = row.get("name") or code
            existing = conn.execute(
                "SELECT name FROM stock_universe WHERE code = ?",
                (code,),
            ).fetchone()
            if existing and not meaningful_stock_name(name, code):
                old_name = existing[0]
                if meaningful_stock_name(old_name, code):
                    name = old_name
            conn.execute(
                """
                INSERT OR REPLACE INTO stock_universe (
                    code, name, market, sector, source, is_active, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    name,
                    row.get("market") or "",
                    row.get("sector") or "",
                    row.get("source") or "",
                    int(row.get("is_active", 1)),
                    row["updated_at"],
                ),
            )
            count += 1
    return count


def update_stock_names(db_path, rows):
    # type: (Union[str, Path], Iterable[Dict[str, Any]]) -> int
    init_research_db(db_path)
    count = 0
    with sqlite3.connect(str(db_path)) as conn:
        for row in rows:
            code = row["code"]
            name = row.get("name") or ""
            if not meaningful_stock_name(name, code):
                continue
            existing = conn.execute(
                "SELECT code FROM stock_universe WHERE code = ?",
                (code,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE stock_universe
                    SET name = ?, updated_at = ?
                    WHERE code = ?
                    """,
                    (name, row["updated_at"], code),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO stock_universe (
                        code, name, market, sector, source, is_active, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        code,
                        name,
                        row.get("market") or "",
                        row.get("sector") or "",
                        row.get("source") or "",
                        int(row.get("is_active", 1)),
                        row["updated_at"],
                    ),
                )
            count += 1
    return count


def upsert_daily_bars(db_path, rows):
    # type: (Union[str, Path], Iterable[Dict[str, Any]]) -> int
    init_research_db(db_path)
    count = 0
    with sqlite3.connect(str(db_path)) as conn:
        for row in rows:
            conn.execute(
                """
                INSERT OR REPLACE INTO daily_bars (
                    code, trade_date, open, high, low, close, volume, amount, source, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["code"],
                    row["trade_date"],
                    row.get("open"),
                    row.get("high"),
                    row.get("low"),
                    row.get("close"),
                    row.get("volume"),
                    row.get("amount"),
                    row.get("source") or "",
                    row["updated_at"],
                ),
            )
            count += 1
    return count


def create_analysis_run(db_path, run):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO analysis_runs (run_at, universe, stock_count, bars_count, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                run["run_at"],
                run["universe"],
                int(run.get("stock_count", 0)),
                int(run.get("bars_count", 0)),
                run.get("notes") or "",
            ),
        )
        return int(cursor.lastrowid)


def insert_candidate_scores(db_path, run_id, rows, created_at):
    # type: (Union[str, Path], int, Iterable[Dict[str, Any]], str) -> int
    init_research_db(db_path)
    count = 0
    with sqlite3.connect(str(db_path)) as conn:
        for row in rows:
            conn.execute(
                """
                INSERT INTO candidate_scores (
                    run_id, code, name, score, close, pct_5d, pct_20d, pct_60d,
                    volatility_20d, reasons_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    row["code"],
                    row.get("name") or row["code"],
                    float(row.get("score", 0)),
                    row.get("close"),
                    row.get("pct_5d"),
                    row.get("pct_20d"),
                    row.get("pct_60d"),
                    row.get("volatility_20d"),
                    json.dumps(row.get("reasons", []), ensure_ascii=False),
                    created_at,
                ),
            )
            count += 1
    return count


def fetch_recent_bars(db_path, codes, limit=120):
    # type: (Union[str, Path], Iterable[str], int) -> Dict[str, List[Dict[str, Any]]]
    init_research_db(db_path)
    result = {}  # type: Dict[str, List[Dict[str, Any]]]
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        for code in codes:
            rows = conn.execute(
                """
                SELECT code, trade_date, open, high, low, close, volume, amount
                FROM daily_bars
                WHERE code = ?
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                (code, limit),
            ).fetchall()
            result[code] = [dict(row) for row in reversed(rows)]
    return result


def list_scannable_stocks(db_path, min_bars=30):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                su.code AS code,
                COALESCE(NULLIF(su.name, ''), su.code) AS name,
                COUNT(db.trade_date) AS bar_count
            FROM stock_universe su
            JOIN daily_bars db ON db.code = su.code
            WHERE su.is_active = 1
            GROUP BY su.code
            HAVING COUNT(db.trade_date) >= ?
            ORDER BY su.code
            """,
            (int(min_bars),),
        ).fetchall()
    return [dict(row) for row in rows]


def meaningful_stock_name(name, code):
    # type: (Any, str) -> bool
    text = str(name or "").strip()
    normalized_code = str(code or "").strip().upper()
    return bool(text) and text.upper() != normalized_code


def list_latest_candidates(db_path, limit=30):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        run = conn.execute("SELECT id FROM analysis_runs ORDER BY id DESC LIMIT 1").fetchone()
        if not run:
            return []
        run_id = int(run["id"])
        rows = conn.execute(
            """
            SELECT code, name, score, close, pct_5d, pct_20d, pct_60d,
                   volatility_20d, reasons_json, created_at
            FROM candidate_scores
            WHERE run_id = ?
            ORDER BY score DESC, code
            LIMIT ?
            """,
            (run_id, limit),
        ).fetchall()
        codes = [row["code"] for row in rows]
        decisions = latest_candidate_reviews_for_codes(conn, codes)

    result = []
    for row in rows:
        item = dict(row)
        item["run_id"] = run_id
        try:
            item["reasons"] = json.loads(item.get("reasons_json") or "[]")
        except Exception:
            item["reasons"] = []
        item["decision"] = decisions.get(item["code"])
        result.append(item)
    return result


def list_recent_analysis_runs(db_path, limit=5):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                ar.id,
                ar.run_at,
                ar.universe,
                ar.stock_count,
                ar.bars_count,
                ar.notes,
                (
                    SELECT COUNT(*)
                    FROM candidate_scores cs
                    WHERE cs.run_id = ar.id
                ) AS candidate_count,
                (
                    SELECT MAX(created_at)
                    FROM candidate_scores cs
                    WHERE cs.run_id = ar.id
                ) AS candidates_created_at,
                (
                    SELECT COUNT(*)
                    FROM candidate_reviews cr
                    WHERE cr.run_id = ar.id AND cr.decision = 'accepted'
                ) AS accepted_count,
                (
                    SELECT COUNT(*)
                    FROM candidate_reviews cr
                    WHERE cr.run_id = ar.id AND cr.decision = 'rejected'
                ) AS rejected_count
            FROM analysis_runs ar
            ORDER BY ar.id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_daily_bar_date_range(db_path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT
                MIN(trade_date) AS first_trade_date,
                MAX(trade_date) AS latest_trade_date,
                COUNT(DISTINCT trade_date) AS trade_date_count
            FROM daily_bars
            """
        ).fetchone()
    return dict(row) if row else {}


def get_daily_bar_coverage(db_path, target_start="", min_bars=0):
    # type: (Union[str, Path], str, int) -> Dict[str, Any]
    init_research_db(db_path)
    target = str(target_start or "").strip()
    minimum = max(0, int(min_bars or 0))
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            WITH per_code AS (
                SELECT
                    su.code AS code,
                    MIN(db.trade_date) AS first_trade_date,
                    MAX(db.trade_date) AS latest_trade_date,
                    COUNT(db.trade_date) AS bar_count
                FROM stock_universe su
                LEFT JOIN daily_bars db ON db.code = su.code
                WHERE su.is_active = 1
                GROUP BY su.code
            )
            SELECT
                COUNT(*) AS stock_count,
                COALESCE(SUM(CASE WHEN bar_count > 0 THEN 1 ELSE 0 END), 0) AS codes_with_bars,
                COALESCE(SUM(CASE WHEN bar_count >= ? THEN 1 ELSE 0 END), 0) AS codes_with_min_bars,
                COALESCE(SUM(CASE WHEN ? != '' AND first_trade_date <= ? THEN 1 ELSE 0 END), 0) AS codes_started_by_target,
                MIN(first_trade_date) AS first_trade_date,
                MAX(latest_trade_date) AS latest_trade_date,
                COALESCE(SUM(bar_count), 0) AS daily_bars_count,
                COALESCE(AVG(CASE WHEN bar_count > 0 THEN bar_count ELSE NULL END), 0) AS avg_bars_per_covered_stock,
                COALESCE(MIN(CASE WHEN bar_count > 0 THEN bar_count ELSE NULL END), 0) AS min_bars_per_covered_stock,
                COALESCE(MAX(bar_count), 0) AS max_bars_per_stock
            FROM per_code
            """,
            (minimum, target, target),
        ).fetchone()
        trade_dates = conn.execute("SELECT COUNT(DISTINCT trade_date) AS count FROM daily_bars").fetchone()
    result = dict(row) if row else {}
    result["target_start"] = target
    result["min_bars_per_stock"] = minimum
    result["trade_date_count"] = int(trade_dates["count"] if trade_dates else 0)
    return result


def latest_candidate_reviews_for_codes(conn, codes):
    # type: (sqlite3.Connection, List[str]) -> Dict[str, Dict[str, Any]]
    result = {}  # type: Dict[str, Dict[str, Any]]
    if not codes:
        return result
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        """
        SELECT run_id, code, name, decision, decided_at, notes
        FROM candidate_reviews
        WHERE code IN ({})
        ORDER BY decided_at DESC, id DESC
        """.format(placeholders),
        tuple(codes),
    ).fetchall()
    for row in rows:
        code = row["code"]
        if code not in result:
            result[code] = dict(row)
    return result


def latest_candidate_decisions_for_codes(db_path, codes):
    # type: (Union[str, Path], List[str]) -> Dict[str, Dict[str, Any]]
    init_research_db(db_path)
    normalized = []
    seen = set()
    for code in codes:
        value = str(code or "").strip().upper()
        if not value or value in seen:
            continue
        seen.add(value)
        normalized.append(value)
    if not normalized:
        return {}

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        result = {}  # type: Dict[str, Dict[str, Any]]
        for chunk in chunk_values(normalized, SQLITE_IN_CLAUSE_CHUNK):
            result.update(latest_candidate_reviews_for_codes(conn, chunk))
        return result


def chunk_values(values, size):
    # type: (List[str], int) -> Iterable[List[str]]
    if size <= 0:
        size = SQLITE_IN_CLAUSE_CHUNK
    for index in range(0, len(values), size):
        yield values[index : index + size]


def upsert_candidate_review(db_path, review):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_research_db(db_path)
    snapshot = json.dumps(review.get("candidate_snapshot") or {}, ensure_ascii=False, default=str)
    with sqlite3.connect(str(db_path)) as conn:
        existing = conn.execute(
            "SELECT id FROM candidate_reviews WHERE run_id = ? AND code = ?",
            (int(review["run_id"]), review["code"]),
        ).fetchone()
        values = (
            review.get("name") or review["code"],
            review["decision"],
            review["decided_at"],
            review.get("notes") or "",
            snapshot,
        )
        if existing:
            conn.execute(
                """
                UPDATE candidate_reviews
                SET name = ?, decision = ?, decided_at = ?, notes = ?, candidate_snapshot_json = ?
                WHERE id = ?
                """,
                values + (int(existing[0]),),
            )
            return int(existing[0])
        cursor = conn.execute(
            """
            INSERT INTO candidate_reviews (
                run_id, code, name, decision, decided_at, notes, candidate_snapshot_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(review["run_id"]),
                review["code"],
                review.get("name") or review["code"],
                review["decision"],
                review["decided_at"],
                review.get("notes") or "",
                snapshot,
            ),
        )
        row = conn.execute(
            "SELECT id FROM candidate_reviews WHERE run_id = ? AND code = ?",
            (int(review["run_id"]), review["code"]),
        ).fetchone()
        if cursor.lastrowid:
            return int(cursor.lastrowid)
    return int(row[0]) if row else 0


def list_candidate_reviews(db_path, limit=50):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, run_id, code, name, decision, decided_at, notes, candidate_snapshot_json
            FROM candidate_reviews
            ORDER BY decided_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try:
            item["candidate_snapshot"] = json.loads(item.get("candidate_snapshot_json") or "{}")
        except Exception:
            item["candidate_snapshot"] = {}
        result.append(item)
    return result


def get_sync_progress(db_path, job_key):
    # type: (Union[str, Path], str) -> Dict[str, Any]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT job_key, sector, days, start_time, end_time, limit_count,
                   total_count, next_offset, batch_size, completed, updated_at, notes
            FROM research_sync_progress
            WHERE job_key = ?
            """,
            (job_key,),
        ).fetchone()
    return dict(row) if row else {}


def save_sync_progress(db_path, row):
    # type: (Union[str, Path], Dict[str, Any]) -> None
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO research_sync_progress (
                job_key, sector, days, start_time, end_time, limit_count,
                total_count, next_offset, batch_size, completed, updated_at, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["job_key"],
                row["sector"],
                int(row["days"]),
                row.get("start_time") or "",
                row.get("end_time") or "",
                int(row.get("limit_count", 0)),
                int(row.get("total_count", 0)),
                int(row.get("next_offset", 0)),
                int(row.get("batch_size", 0)),
                int(row.get("completed", 0)),
                row["updated_at"],
                row.get("notes") or "",
            ),
        )


def reset_sync_progress(db_path, job_key):
    # type: (Union[str, Path], str) -> None
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("DELETE FROM research_sync_progress WHERE job_key = ?", (job_key,))


def get_research_status(db_path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        stock_count = conn.execute("SELECT COUNT(*) AS count FROM stock_universe").fetchone()["count"]
        bars_count = conn.execute("SELECT COUNT(*) AS count FROM daily_bars").fetchone()["count"]
        run = conn.execute(
            """
            SELECT id, run_at, universe, stock_count, bars_count, notes
            FROM analysis_runs
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
        candidate_count = 0
        if run:
            candidate_count = conn.execute(
                "SELECT COUNT(*) AS count FROM candidate_scores WHERE run_id = ?",
                (run["id"],),
            ).fetchone()["count"]
        progress = conn.execute(
            """
            SELECT job_key, sector, days, start_time, end_time, limit_count,
                   total_count, next_offset, batch_size, completed, updated_at, notes
            FROM research_sync_progress
            ORDER BY updated_at DESC
            LIMIT 1
            """
        ).fetchone()

    return {
        "stock_count": stock_count,
        "daily_bars_count": bars_count,
        "latest_run": dict(run) if run else None,
        "candidate_count": candidate_count,
        "latest_progress": dict(progress) if progress else None,
    }


def insert_premarket_brief(db_path, brief):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO premarket_briefs (
                brief_date, generated_at, title, summary, sections_json, markdown,
                source_status_json, objective_evidence_contract_json, historical_activity_contract_report_json, cross_evidence_review_queue_json, ai_context_expansion_json, ai_review_json, brief_status, brief_status_label, official_brief,
                ai_required_for_official_brief, official_brief_policy
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                brief["brief_date"],
                brief["generated_at"],
                brief["title"],
                brief.get("summary") or "",
                json.dumps(brief.get("sections", []), ensure_ascii=False),
                brief["markdown"],
                json.dumps(brief.get("source_status") or {}, ensure_ascii=False),
                json.dumps(brief.get("objective_evidence_contract") or {}, ensure_ascii=False),
                json.dumps(brief.get("historical_activity_contract_report") or {}, ensure_ascii=False),
                json.dumps(brief.get("cross_evidence_review_queue") or {}, ensure_ascii=False),
                json.dumps(brief.get("ai_context_expansion") or {}, ensure_ascii=False),
                json.dumps(brief.get("ai_review") or {}, ensure_ascii=False),
                brief.get("brief_status") or "",
                brief.get("brief_status_label") or "",
                1 if brief.get("official_brief") else 0,
                1 if brief.get("ai_required_for_official_brief", True) else 0,
                brief.get("official_brief_policy") or "",
            ),
        )
        return int(cursor.lastrowid)


def get_latest_premarket_brief(db_path, brief_date=None):
    # type: (Union[str, Path], Any) -> Dict[str, Any]
    init_research_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        if brief_date:
            row = conn.execute(
                """
                SELECT id, brief_date, generated_at, title, summary, sections_json, markdown,
                       source_status_json, objective_evidence_contract_json, historical_activity_contract_report_json, cross_evidence_review_queue_json, ai_context_expansion_json, ai_review_json, brief_status, brief_status_label, official_brief,
                       ai_required_for_official_brief, official_brief_policy
                FROM premarket_briefs
                WHERE brief_date = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (str(brief_date),),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT id, brief_date, generated_at, title, summary, sections_json, markdown,
                       source_status_json, objective_evidence_contract_json, historical_activity_contract_report_json, cross_evidence_review_queue_json, ai_context_expansion_json, ai_review_json, brief_status, brief_status_label, official_brief,
                       ai_required_for_official_brief, official_brief_policy
                FROM premarket_briefs
                ORDER BY brief_date DESC, id DESC
                LIMIT 1
                """
            ).fetchone()
    if not row:
        return {}
    item = dict(row)
    try:
        item["sections"] = json.loads(item.get("sections_json") or "[]")
    except Exception:
        item["sections"] = []
    try:
        item["ai_review"] = json.loads(item.get("ai_review_json") or "{}")
    except Exception:
        item["ai_review"] = {}
    try:
        item["source_status"] = json.loads(item.get("source_status_json") or "{}")
    except Exception:
        item["source_status"] = {}
    try:
        item["objective_evidence_contract"] = json.loads(item.get("objective_evidence_contract_json") or "{}")
    except Exception:
        item["objective_evidence_contract"] = {}
    try:
        item["historical_activity_contract_report"] = json.loads(item.get("historical_activity_contract_report_json") or "{}")
    except Exception:
        item["historical_activity_contract_report"] = {}
    try:
        item["cross_evidence_review_queue"] = json.loads(item.get("cross_evidence_review_queue_json") or "{}")
    except Exception:
        item["cross_evidence_review_queue"] = {}
    try:
        item["ai_context_expansion"] = json.loads(item.get("ai_context_expansion_json") or "{}")
    except Exception:
        item["ai_context_expansion"] = {}
    item["official_brief"] = bool(item.get("official_brief"))
    item["ai_required_for_official_brief"] = bool(item.get("ai_required_for_official_brief", 1))
    if not item.get("brief_status"):
        item["brief_status"] = "local_brief_draft_pending_ai"
    if not item.get("brief_status_label"):
        item["brief_status_label"] = "本地盘前简报草稿，等待 AI 复核"
    if not item.get("official_brief_policy"):
        item["official_brief_policy"] = "盘前简报只有在 AI 复核成功后才标记为正式盘前报告；未复核版本只作为本地草稿。"
    return item
