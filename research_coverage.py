from pathlib import Path
from typing import Any, Dict, Union

import yaml

from storage.research_db import get_daily_bar_coverage
from time_utils import CHINA_TIME_LABEL, china_now_iso


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = PROJECT_DIR / "research_targets.yaml"

DEFAULT_HISTORY_TARGET = {
    "label": "A-share long-history target",
    "sector": "沪深A股",
    "target_start": "20100101",
    "target_end": "",
    "expansion_days": 5000,
    "batch_size": 200,
    "min_bars_per_stock": 600,
    "completion_coverage_pct": 95,
    "notes": "",
}


def load_research_targets(path=DEFAULT_CONFIG):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    config = {"history": dict(DEFAULT_HISTORY_TARGET)}
    if not target.exists() or not target.is_file():
        config["path"] = str(target)
        config["loaded"] = False
        return config
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        config["path"] = str(target)
        config["loaded"] = False
        config["error"] = str(exc)
        return config
    if isinstance(data, dict) and isinstance(data.get("history"), dict):
        history = dict(DEFAULT_HISTORY_TARGET)
        history.update(sanitize_history_target(data.get("history") or {}))
        config["history"] = history
    config["path"] = str(target)
    config["loaded"] = True
    return config


def sanitize_history_target(source):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    result = {}
    for key in ("label", "sector", "target_start", "target_end", "notes"):
        if key in source:
            result[key] = str(source.get(key) or "").strip()
    for key in ("expansion_days", "batch_size", "min_bars_per_stock"):
        if key in source:
            result[key] = max(0, int(float(source.get(key) or 0)))
    if "completion_coverage_pct" in source:
        value = float(source.get("completion_coverage_pct") or 0)
        result["completion_coverage_pct"] = min(100.0, max(0.0, value))
    return result


def build_research_coverage(db_path, config_path=DEFAULT_CONFIG):
    # type: (Union[str, Path], Union[str, Path]) -> Dict[str, Any]
    config = load_research_targets(config_path)
    target = config.get("history") or dict(DEFAULT_HISTORY_TARGET)
    target_start = normalize_date_text(target.get("target_start")) or str(DEFAULT_HISTORY_TARGET["target_start"])
    min_bars = int(target.get("min_bars_per_stock") or 0)
    stats = get_daily_bar_coverage(db_path, target_start=target_start, min_bars=min_bars)
    stock_count = int(stats.get("stock_count") or 0)
    codes_with_bars = int(stats.get("codes_with_bars") or 0)
    codes_with_min_bars = int(stats.get("codes_with_min_bars") or 0)
    stock_coverage_pct = pct(codes_with_bars, stock_count)
    long_history_coverage_pct = pct(codes_with_min_bars, stock_count)
    completion_target_pct = float(target.get("completion_coverage_pct") or 0)
    expansion_command = build_history_expansion_command(target)

    if stock_count <= 0 or codes_with_bars <= 0:
        status = "missing"
        label = "待同步"
        message = "还没有可用于历史覆盖评估的股票池和日线数据。"
    elif long_history_coverage_pct >= completion_target_pct:
        status = "ready"
        label = "长期覆盖达标"
        message = "当前长期历史覆盖已达到本地目标阈值。"
    else:
        status = "warning"
        label = "需要扩展历史"
        message = "当前近期窗口可用于日常候选，但长期历史覆盖尚未达到目标。"

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "status": status,
        "label": label,
        "message": message,
        "config": target,
        "config_path": str(config.get("path") or config_path),
        "config_loaded": bool(config.get("loaded")),
        "config_error": config.get("error") or "",
        "stats": stats,
        "stock_coverage_pct": round(stock_coverage_pct, 2),
        "long_history_coverage_pct": round(long_history_coverage_pct, 2),
        "completion_target_pct": round(completion_target_pct, 2),
        "expansion_command": expansion_command,
        "disclaimer": "历史覆盖评估只读取本地 SQLite 和配置文件；扩展命令需要人工运行，不会由状态接口自动执行。",
    }


def build_history_expansion_command(target):
    # type: (Dict[str, Any]) -> str
    sector = str(target.get("sector") or DEFAULT_HISTORY_TARGET["sector"]).strip()
    start = normalize_date_text(target.get("target_start")) or str(DEFAULT_HISTORY_TARGET["target_start"])
    days = int(target.get("expansion_days") or DEFAULT_HISTORY_TARGET["expansion_days"])
    batch_size = int(target.get("batch_size") or DEFAULT_HISTORY_TARGET["batch_size"])
    command = '.\\run_research_expand_history.ps1 -TargetStart {} -Days {} -BatchSize {}'.format(
        start,
        days,
        batch_size,
    )
    if sector and sector != DEFAULT_HISTORY_TARGET["sector"]:
        command = '.\\run_research_expand_history.ps1 -Sector "{}" -TargetStart {} -Days {} -BatchSize {}'.format(
            sector.replace('"', ''),
            start,
            days,
            batch_size,
        )
    return command


def normalize_date_text(value):
    # type: (Any) -> str
    text = "".join(ch for ch in str(value or "").strip() if ch.isdigit())
    if len(text) >= 8:
        return text[:8]
    return ""


def pct(value, total):
    # type: (int, int) -> float
    if int(total or 0) <= 0:
        return 0.0
    return float(value or 0) / float(total) * 100.0
