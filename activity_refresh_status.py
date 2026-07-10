from pathlib import Path
from typing import Any, Dict

import yaml

from time_utils import CHINA_TIME_LABEL, CHINA_TIME_ZONE, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_ACTIVITY_REFRESH_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
SAFETY_NOTE = (
    "Read-only local activity refresh status; no passwords, full account ids, "
    "order instructions, or broker commands."
)
SENSITIVE_DETAIL_TOKENS = ("password", "token", "cookie", "secret", "account_id")


def write_activity_refresh_status(
    status,
    message="",
    details=None,
    export_path="",
    archive_path="",
    path=DEFAULT_ACTIVITY_REFRESH_STATUS,
):
    # type: (str, str, Any, str, str, Any) -> Dict[str, Any]
    payload = {
        "status": str(status or "unknown"),
        "timestamp": china_now_iso(),
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "message": str(message or "")[:600],
        "read_only": True,
        "snapshot_path": str(export_path or ""),
        "archive_path": str(archive_path or ""),
        "details": sanitize_activity_refresh_details(details),
        "safety_note": SAFETY_NOTE,
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_suffix(target.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(payload, file, allow_unicode=True, sort_keys=False)
    temp_path.replace(target)
    return payload


def load_activity_refresh_status(path=DEFAULT_ACTIVITY_REFRESH_STATUS):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    base = {
        "available": False,
        "status": "never",
        "timestamp": "",
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "message": "No read-only activity refresh attempt has been recorded yet.",
        "read_only": True,
        "snapshot_path": "",
        "archive_path": "",
        "details": {},
    }
    if not target.exists() or not target.is_file():
        return base
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        base["status"] = "unreadable"
        base["message"] = str(exc)
        return base
    if not isinstance(data, dict):
        base["status"] = "invalid"
        base["message"] = "Activity refresh status file is not a mapping."
        return base
    result = dict(base)
    result.update(data)
    result["available"] = True
    result["details"] = sanitize_activity_refresh_details(result.get("details"))
    return result


def sanitize_activity_refresh_details(details):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(details, dict):
        return {}
    allowed = {}
    for key, value in details.items():
        key_text = str(key or "")
        if not key_text:
            continue
        if is_sensitive_detail_key(key_text):
            continue
        allowed[key_text] = sanitize_activity_refresh_value(value, depth=0)
    return allowed


def sanitize_activity_refresh_value(value, depth=0):
    # type: (Any, int) -> Any
    if depth > 3:
        return str(value)[:300]
    if isinstance(value, str):
        return value[:600]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        sanitized = {}
        for index, (key, nested_value) in enumerate(value.items()):
            if index >= 30:
                sanitized["__truncated__"] = True
                break
            key_text = str(key or "")
            if not key_text or is_sensitive_detail_key(key_text):
                continue
            sanitized[key_text] = sanitize_activity_refresh_value(nested_value, depth + 1)
        return sanitized
    if isinstance(value, (list, tuple)):
        items = []
        for index, item in enumerate(value):
            if index >= 20:
                items.append({"__truncated__": True})
                break
            items.append(sanitize_activity_refresh_value(item, depth + 1))
        return items
    return str(value)[:300]


def is_sensitive_detail_key(key_text):
    # type: (str) -> bool
    lower_key = str(key_text or "").lower()
    return any(token in lower_key for token in SENSITIVE_DETAIL_TOKENS)
