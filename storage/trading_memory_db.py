import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple, Union


SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_at TEXT NOT NULL,
    trading_date TEXT NOT NULL,
    account_label TEXT,
    source TEXT NOT NULL,
    total_asset REAL,
    cash REAL,
    market_value REAL,
    invested_pct REAL,
    notes TEXT,
    raw_data_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS position_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_snapshot_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    position REAL,
    available_position REAL,
    frozen_position REAL,
    cost_price REAL,
    latest_price REAL,
    market_value REAL,
    unrealized_pnl REAL,
    unrealized_pnl_pct REAL,
    source TEXT,
    notes TEXT,
    raw_data_json TEXT,
    FOREIGN KEY (portfolio_snapshot_id)
        REFERENCES portfolio_snapshots(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS advice_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    trading_date TEXT NOT NULL,
    source TEXT NOT NULL,
    author TEXT NOT NULL,
    advice_type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    rationale TEXT,
    risk_notes TEXT,
    portfolio_state_json TEXT,
    market_context_json TEXT,
    action_plan_json TEXT,
    tags_json TEXT,
    related_snapshot_id INTEGER,
    next_review_at TEXT,
    FOREIGN KEY (related_snapshot_id)
        REFERENCES portfolio_snapshots(id)
        ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS decision_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    trading_date TEXT NOT NULL,
    plan_date TEXT NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    scenario TEXT NOT NULL,
    trigger_condition TEXT,
    planned_manual_action TEXT NOT NULL,
    code TEXT,
    name TEXT,
    price_area TEXT,
    share_hint TEXT,
    risk_line TEXT,
    invalidation TEXT,
    notes TEXT,
    related_advice_id INTEGER,
    FOREIGN KEY (related_advice_id)
        REFERENCES advice_journal(id)
        ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS outcome_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    review_date TEXT NOT NULL,
    trading_date TEXT NOT NULL,
    related_advice_id INTEGER,
    related_plan_id INTEGER,
    outcome TEXT NOT NULL,
    pnl_amount REAL,
    pnl_pct REAL,
    execution_quality TEXT,
    lessons TEXT,
    raw_data_json TEXT,
    FOREIGN KEY (related_advice_id)
        REFERENCES advice_journal(id)
        ON DELETE SET NULL,
    FOREIGN KEY (related_plan_id)
        REFERENCES decision_plans(id)
        ON DELETE SET NULL
);
"""


def init_trading_memory_db(db_path):
    # type: (Union[str, Path]) -> None
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_portfolio_snapshots_date "
            "ON portfolio_snapshots(trading_date DESC, id DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_position_snapshots_code "
            "ON position_snapshots(code, portfolio_snapshot_id DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_advice_journal_date "
            "ON advice_journal(trading_date DESC, id DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_decision_plans_date "
            "ON decision_plans(plan_date DESC, id DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_outcome_reviews_date "
            "ON outcome_reviews(review_date DESC, id DESC)"
        )


def insert_portfolio_snapshot(db_path, snapshot, positions):
    # type: (Union[str, Path], Dict[str, Any], Iterable[Dict[str, Any]]) -> int
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.execute(
            """
            INSERT INTO portfolio_snapshots (
                snapshot_at, trading_date, account_label, source, total_asset, cash,
                market_value, invested_pct, notes, raw_data_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot["snapshot_at"],
                snapshot["trading_date"],
                snapshot.get("account_label") or "",
                snapshot.get("source") or "manual",
                _optional_float(snapshot.get("total_asset")),
                _optional_float(snapshot.get("cash")),
                _optional_float(snapshot.get("market_value")),
                _optional_float(snapshot.get("invested_pct")),
                snapshot.get("notes") or "",
                _json_dumps(snapshot.get("raw_data") or {}),
                snapshot["created_at"],
            ),
        )
        snapshot_id = int(cursor.lastrowid)
        for item in positions:
            conn.execute(
                """
                INSERT INTO position_snapshots (
                    portfolio_snapshot_id, code, name, position, available_position,
                    frozen_position, cost_price, latest_price, market_value,
                    unrealized_pnl, unrealized_pnl_pct, source, notes, raw_data_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    item["code"],
                    item.get("name") or "",
                    _optional_float(item.get("position")),
                    _optional_float(item.get("available_position")),
                    _optional_float(item.get("frozen_position")),
                    _optional_float(item.get("cost_price")),
                    _optional_float(item.get("latest_price")),
                    _optional_float(item.get("market_value")),
                    _optional_float(item.get("unrealized_pnl")),
                    _optional_float(item.get("unrealized_pnl_pct")),
                    item.get("source") or snapshot.get("source") or "manual",
                    item.get("notes") or "",
                    _json_dumps(item.get("raw_data") or {}),
                ),
            )
    return snapshot_id


def insert_advice_record(db_path, advice):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.execute(
            """
            INSERT INTO advice_journal (
                created_at, trading_date, source, author, advice_type, title,
                summary, rationale, risk_notes, portfolio_state_json,
                market_context_json, action_plan_json, tags_json,
                related_snapshot_id, next_review_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                advice["created_at"],
                advice["trading_date"],
                advice.get("source") or "manual",
                advice.get("author") or "codex",
                advice.get("advice_type") or "portfolio",
                advice["title"],
                advice["summary"],
                advice.get("rationale") or "",
                advice.get("risk_notes") or "",
                _json_dumps(advice.get("portfolio_state") or {}),
                _json_dumps(advice.get("market_context") or {}),
                _json_dumps(advice.get("action_plan") or {}),
                _json_dumps(advice.get("tags") or []),
                _optional_int(advice.get("related_snapshot_id")),
                advice.get("next_review_at") or "",
            ),
        )
        return int(cursor.lastrowid)


def insert_decision_plan(db_path, plan):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.execute(
            """
            INSERT INTO decision_plans (
                created_at, trading_date, plan_date, source, title, scenario,
                trigger_condition, planned_manual_action, code, name, price_area,
                share_hint, risk_line, invalidation, notes, related_advice_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan["created_at"],
                plan["trading_date"],
                plan["plan_date"],
                plan.get("source") or "manual",
                plan["title"],
                plan["scenario"],
                plan.get("trigger_condition") or "",
                plan["planned_manual_action"],
                plan.get("code") or "",
                plan.get("name") or "",
                plan.get("price_area") or "",
                plan.get("share_hint") or "",
                plan.get("risk_line") or "",
                plan.get("invalidation") or "",
                plan.get("notes") or "",
                _optional_int(plan.get("related_advice_id")),
            ),
        )
        return int(cursor.lastrowid)


def insert_outcome_review(db_path, review):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.execute(
            """
            INSERT INTO outcome_reviews (
                created_at, review_date, trading_date, related_advice_id,
                related_plan_id, outcome, pnl_amount, pnl_pct,
                execution_quality, lessons, raw_data_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review["created_at"],
                review["review_date"],
                review["trading_date"],
                _optional_int(review.get("related_advice_id")),
                _optional_int(review.get("related_plan_id")),
                review["outcome"],
                _optional_float(review.get("pnl_amount")),
                _optional_float(review.get("pnl_pct")),
                review.get("execution_quality") or "",
                review.get("lessons") or "",
                _json_dumps(review.get("raw_data") or {}),
            ),
        )
        return int(cursor.lastrowid)


def list_recent_advice(db_path, limit=20):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, created_at, trading_date, source, author, advice_type,
                   title, summary, rationale, risk_notes, related_snapshot_id,
                   next_review_at, tags_json
            FROM advice_journal
            ORDER BY trading_date DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["tags"] = _json_loads(item.pop("tags_json", "") or "[]", [])
        result.append(item)
    return result


def list_recent_portfolio_snapshots(db_path, limit=10):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                ps.id, ps.snapshot_at, ps.trading_date, ps.account_label,
                ps.source, ps.total_asset, ps.cash, ps.market_value,
                ps.invested_pct, ps.notes, COUNT(pos.id) AS position_count
            FROM portfolio_snapshots ps
            LEFT JOIN position_snapshots pos ON pos.portfolio_snapshot_id = ps.id
            GROUP BY ps.id
            ORDER BY ps.trading_date DESC, ps.id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_latest_valid_portfolio_snapshot(db_path, min_positions=1):
    # type: (Union[str, Path], int) -> Dict[str, Any]
    """Return the latest archived portfolio snapshot that has usable content.

    This is a read-only memory reference. It is not current broker truth and
    should not be used as today's cash/sellable-share constraint.
    """
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                ps.id, ps.snapshot_at, ps.trading_date, ps.account_label,
                ps.source, ps.total_asset, ps.cash, ps.market_value,
                ps.invested_pct, ps.notes, ps.raw_data_json,
                COUNT(pos.id) AS position_count
            FROM portfolio_snapshots ps
            LEFT JOIN position_snapshots pos ON pos.portfolio_snapshot_id = ps.id
            GROUP BY ps.id
            HAVING
                COUNT(pos.id) >= ?
                OR COALESCE(ps.total_asset, 0) > 0
                OR COALESCE(ps.cash, 0) > 0
                OR COALESCE(ps.market_value, 0) > 0
            ORDER BY ps.trading_date DESC, ps.snapshot_at DESC, ps.id DESC
            LIMIT 1
            """,
            (int(min_positions),),
        ).fetchall()
        if not rows:
            return {}
        snapshot = dict(rows[0])
        positions = conn.execute(
            """
            SELECT
                code, name, position, available_position, frozen_position,
                cost_price, latest_price, market_value, unrealized_pnl,
                unrealized_pnl_pct, source, notes, raw_data_json
            FROM position_snapshots
            WHERE portfolio_snapshot_id = ?
            ORDER BY market_value DESC, code ASC
            """,
            (int(snapshot.get("id") or 0),),
        ).fetchall()

    snapshot["raw_data"] = _json_loads(snapshot.pop("raw_data_json", "") or "{}", {})
    result_positions = []
    for row in positions:
        item = dict(row)
        item["raw_data"] = _json_loads(item.pop("raw_data_json", "") or "{}", {})
        result_positions.append(item)
    snapshot["positions"] = result_positions
    snapshot["reference_only"] = True
    snapshot["current_account_truth"] = False
    snapshot["usable_for_current_constraints"] = False
    return snapshot


def list_recent_decision_plans(db_path, limit=20):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, created_at, trading_date, plan_date, source, title,
                   scenario, trigger_condition, planned_manual_action, code,
                   name, price_area, share_hint, risk_line, invalidation,
                   notes, related_advice_id
            FROM decision_plans
            ORDER BY plan_date DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_trading_memory_counts(db_path, today=""):
    # type: (Union[str, Path], str) -> Dict[str, Any]
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        advice_count = _count_table(conn, "advice_journal")
        snapshot_count = _count_table(conn, "portfolio_snapshots")
        plan_count = _count_table(conn, "decision_plans")
        review_count = _count_table(conn, "outcome_reviews")
        today_plan_count = _count_date_prefix(conn, "decision_plans", "plan_date", today)
        reviewed_rows = conn.execute(
            """
            SELECT DISTINCT related_advice_id
            FROM outcome_reviews
            WHERE related_advice_id IS NOT NULL AND related_advice_id > 0
            """
        ).fetchall()
        reviewed_advice_ids = set([int(row["related_advice_id"]) for row in reviewed_rows])
        advice_rows = conn.execute(
            """
            SELECT id, trading_date, source, advice_type, tags_json, next_review_at
            FROM advice_journal
            """
        ).fetchall()

    today_portfolio_review_count = 0
    due_review_count = 0
    for row in advice_rows:
        item = dict(row)
        advice_id = _optional_int(item.get("id"))
        if _date_prefix(item.get("trading_date")) == today and _is_portfolio_review_memory(item):
            today_portfolio_review_count += 1
        if _memory_date_is_due(item.get("next_review_at"), today) and advice_id not in reviewed_advice_ids:
            due_review_count += 1

    return {
        "advice_count": advice_count,
        "snapshot_count": snapshot_count,
        "plan_count": plan_count,
        "review_count": review_count,
        "due_review_count": due_review_count,
        "today_plan_count": today_plan_count,
        "today_portfolio_review_count": today_portfolio_review_count,
        "reviewed_advice_count": len(reviewed_advice_ids),
    }


def list_recent_outcome_reviews(db_path, limit=20):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_trading_memory_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT r.id, r.created_at, r.review_date, r.trading_date,
                   r.related_advice_id, r.related_plan_id, r.outcome,
                   r.pnl_amount, r.pnl_pct, r.execution_quality, r.lessons,
                   r.raw_data_json,
                   dp.code AS plan_code, dp.name AS plan_name,
                   dp.title AS plan_title, aj.title AS advice_title,
                   aj.summary AS advice_summary,
                   aj.risk_notes AS advice_risk_notes,
                   aj.tags_json AS advice_tags_json
            FROM outcome_reviews r
            LEFT JOIN decision_plans dp ON dp.id = r.related_plan_id
            LEFT JOIN advice_journal aj ON aj.id = r.related_advice_id
            ORDER BY r.review_date DESC, r.id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["raw_data"] = _json_loads(item.pop("raw_data_json", "") or "{}", {})
        item["advice_tags"] = _json_loads(item.pop("advice_tags_json", "") or "[]", [])
        result.append(item)
    return result


def build_snapshot_from_holdings_snapshot(data, created_at, trading_date, source, notes=""):
    # type: (Dict[str, Any], str, str, str, str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]
    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    raw_positions = data.get("positions") if isinstance(data.get("positions"), list) else []

    positions = []
    market_value = 0.0
    for raw in raw_positions:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip().upper()
        if not code:
            continue
        position = _number(raw.get("position"))
        cost_price = _number(raw.get("cost_price"))
        item_market_value = _number(raw.get("market_value"))
        latest_price = _number(raw.get("latest_price"))
        if latest_price <= 0 and position > 0 and item_market_value > 0:
            latest_price = item_market_value / position
        if item_market_value <= 0 and latest_price > 0 and position > 0:
            item_market_value = latest_price * position
        cost_value = cost_price * position if cost_price > 0 and position > 0 else 0.0
        unrealized_pnl = item_market_value - cost_value if cost_value > 0 else None
        unrealized_pnl_pct = unrealized_pnl / cost_value * 100.0 if cost_value > 0 else None
        market_value += item_market_value
        positions.append(
            {
                "code": code,
                "name": str(raw.get("name") or raw.get("stock_name") or ""),
                "position": position,
                "available_position": _number(raw.get("available_position")),
                "frozen_position": _number(raw.get("frozen_position")),
                "cost_price": cost_price,
                "latest_price": latest_price,
                "market_value": item_market_value,
                "unrealized_pnl": unrealized_pnl,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "source": source,
                "raw_data": raw,
            }
        )

    cash = _number(asset.get("cash"))
    total_asset = _number(asset.get("total_asset"))
    if market_value <= 0:
        market_value = _number(asset.get("market_value"))
    if total_asset <= 0:
        total_asset = cash + market_value
    invested_pct = market_value / total_asset * 100.0 if total_asset > 0 else 0.0

    snapshot = {
        "snapshot_at": str(data.get("timestamp") or created_at),
        "trading_date": trading_date,
        "account_label": str(data.get("account_id_masked") or ""),
        "source": source,
        "total_asset": round(total_asset, 2),
        "cash": round(cash, 2),
        "market_value": round(market_value, 2),
        "invested_pct": round(invested_pct, 4),
        "notes": notes,
        "raw_data": data,
        "created_at": created_at,
    }
    return snapshot, positions


def _json_dumps(value):
    # type: (Any) -> str
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _json_loads(value, fallback):
    # type: (str, Any) -> Any
    try:
        return json.loads(value)
    except Exception:
        return fallback


def _count_table(conn, table_name):
    # type: (sqlite3.Connection, str) -> int
    row = conn.execute("SELECT COUNT(*) AS count FROM {}".format(table_name)).fetchone()
    return int(row["count"] if row else 0)


def _count_date_prefix(conn, table_name, column_name, today):
    # type: (sqlite3.Connection, str, str, str) -> int
    if not today:
        return 0
    row = conn.execute(
        "SELECT COUNT(*) AS count FROM {} WHERE substr({}, 1, 10) = ?".format(table_name, column_name),
        (today,),
    ).fetchone()
    return int(row["count"] if row else 0)


def _date_prefix(value):
    # type: (Any) -> str
    return str(value or "")[:10]


def _memory_date_is_due(value, today):
    # type: (Any, str) -> bool
    date_text = _date_prefix(value)
    if not date_text or not today:
        return False
    return date_text <= today


def _is_portfolio_review_memory(item):
    # type: (Dict[str, Any]) -> bool
    source = str(item.get("source") or "")
    advice_type = str(item.get("advice_type") or "")
    tags = _json_loads(item.get("tags_json") or "[]", [])
    return (
        source == "dashboard_portfolio_review"
        or advice_type == "portfolio_review"
        or "portfolio_review" in tags
    )


def _optional_float(value):
    # type: (Any) -> Any
    if value is None or value == "":
        return None
    return float(value)


def _optional_int(value):
    # type: (Any) -> Any
    if value is None or value == "":
        return None
    return int(value)


def _number(value):
    # type: (Any) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:
        return 0.0
    return number
