import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Union


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    event_type TEXT NOT NULL,
    price REAL NOT NULL,
    message TEXT NOT NULL,
    raw_data_json TEXT
);
"""


def init_db(db_path):
    # type: (Union[str, Path]) -> None
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.execute(SCHEMA)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp DESC)"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_code ON events(code)")


def insert_event(db_path, event):
    # type: (Union[str, Path], Dict[str, Any]) -> int
    init_db(db_path)
    raw_json = json.dumps(
        event.get("raw_data", {}),
        ensure_ascii=False,
        default=_json_default,
    )
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO events (
                timestamp, code, name, event_type, price, message, raw_data_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["timestamp"],
                event["code"],
                event["name"],
                event["event_type"],
                float(event["price"]),
                event["message"],
                raw_json,
            ),
        )
        return int(cursor.lastrowid)


def list_recent_events(db_path, limit=20):
    # type: (Union[str, Path], int) -> List[Dict[str, Any]]
    init_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, timestamp, code, name, event_type, price, message, raw_data_json
            FROM events
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def clear_events(db_path):
    # type: (Union[str, Path]) -> int
    init_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.execute("DELETE FROM events")
        return int(cursor.rowcount)


def _json_default(value):
    # type: (Any) -> Any
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except Exception:
            pass
    return str(value)
