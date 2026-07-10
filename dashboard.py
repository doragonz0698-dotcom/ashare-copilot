import argparse
import copy
import csv
import io
import json
import mimetypes
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingMixIn
from typing import Any, Dict, List, Tuple, Union
from urllib.parse import parse_qs, urlparse

import yaml

import activity_refresh_status as activity_status
from ai.readiness import build_ai_readiness_status
from analysis.event_engine import EventEngine
from analysis.decision_evidence import (
    ADAPTIVE_REVIEW_VERSION,
    DEFAULT_DECISION_BASIS_WEIGHTS,
    REQUIRED_CROSS_CHECKS,
    activity_context_is_fresh,
    activity_matches_for_code,
    activity_plan_finding,
    activity_plan_status,
    activity_summary_for_code,
    activity_summary_lines,
    build_decision_evidence,
)
from analysis.position_advisor import build_position_advice, load_risk_profile, normalize_profile
from analysis.research_notes import load_research_notes, merge_research_notes
from analysis.decision_basis_contract import build_decision_basis_contract
from analysis.decision_basis_chain import DECISION_BASIS_CHAIN_VERSION, build_decision_basis_chain
from ai.openai_analyzer import REVIEW_PROTOCOL_VERSION
from analysis.review_contract import build_ai_review_contract, MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
from analysis.scenario_outcome_contract import (
    SCENARIO_OUTCOME_BRANCH_VERSION,
    build_scenario_outcome_branches,
)
from analysis.holding_snapshot_quality import build_holdings_snapshot_context, holdings_snapshot_context_ok
from analysis.signals import is_valid_price
from decision_chain_audit import build_output as build_decision_chain_audit_output
from holdings_import import build_snapshot_from_rows, parse_holdings_table_text
from monitor import load_watchlist
from premarket_news import (
    build_queries as build_premarket_news_queries,
    config_metadata as premarket_news_config_metadata,
    load_news_config as load_premarket_news_source_config,
)
from providers.mock_provider import MockProvider, apply_mock_thresholds
from providers.qmt_readonly_activity_provider import build_activity_code_summary, write_activity_snapshot
from providers.qmt_readonly_holdings_provider import QmtReadonlyHoldingsProvider
from providers.qmt_xtdata_provider import QmtXtDataProvider
from research_coverage import build_research_coverage, load_research_targets
from storage.db import clear_events, init_db, insert_event, list_recent_events
from storage.research_db import (
    fetch_recent_bars,
    get_daily_bar_date_range,
    get_latest_premarket_brief,
    get_research_status,
    list_candidate_reviews,
    list_latest_candidates,
    list_recent_analysis_runs,
    upsert_candidate_review,
)
from storage.trading_memory_db import (
    build_snapshot_from_holdings_snapshot,
    get_latest_valid_portfolio_snapshot,
    get_trading_memory_counts,
    insert_advice_record,
    insert_outcome_review,
    insert_portfolio_snapshot,
    list_recent_advice,
    list_recent_decision_plans,
    list_recent_outcome_reviews,
    list_recent_portfolio_snapshots,
)
from time_utils import CHINA_TZ, CHINA_TIME_LABEL, CHINA_TIME_ZONE, china_iso_from_timestamp, china_now_iso, china_today
from trading_calendar import check_trading_day


PROJECT_DIR = Path(__file__).resolve().parent
WEB_DIR = PROJECT_DIR / "web"
DEFAULT_WATCHLIST = PROJECT_DIR / "watchlist.yaml"
DEFAULT_DB = PROJECT_DIR / "ashare_copilot.sqlite3"
DEFAULT_RISK_PROFILE = PROJECT_DIR / "risk_profile.yaml"
DEFAULT_TRADING_MEMORY_DB = PROJECT_DIR / "trading_memory.sqlite3"
DEFAULT_PREMARKET_NEWS_CONFIG = PROJECT_DIR / "premarket_news_config.yaml"
DEFAULT_EXTERNAL_NOTES = PROJECT_DIR / "reports" / "external_notes" / "external-notes-latest.yaml"
DEFAULT_RESEARCH_NOTES = PROJECT_DIR / "research_notes.yaml"
DEFAULT_PIPELINE_LOG_DIR = PROJECT_DIR / "logs" / "premarket"
DEFAULT_RESEARCH_LOG_DIR = PROJECT_DIR / "logs" / "research"
DEFAULT_POSTMARKET_LOG_DIR = PROJECT_DIR / "logs" / "postmarket"
DEFAULT_PREOPEN_LOG_DIR = PROJECT_DIR / "logs" / "preopen"
DEFAULT_PREMARKET_REPORT_DIR = PROJECT_DIR / "reports" / "premarket"
DEFAULT_POSTMARKET_REPORT_DIR = PROJECT_DIR / "reports" / "postmarket"
DEFAULT_HOLDING_PLAN_REPORT_DIR = PROJECT_DIR / "reports" / "holding_plan"
DEFAULT_DAILY_PLAN_LEVEL_DIR = PROJECT_DIR / "reports" / "daily_plan_levels"
DEFAULT_PREOPEN_CONTROL_DIR = PROJECT_DIR / "reports" / "preopen"
DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT = PROJECT_DIR / "reports" / "objective_evidence" / "cross-evidence-blockers-latest.yaml"
DEFAULT_ACTIVITY_ARCHIVE_DIR = PROJECT_DIR / "reports" / "activity"
DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT = PROJECT_DIR / "reports" / "activity_evidence" / "activity-archive-index-latest.yaml"
DEFAULT_ACTIVITY_FAILURE_REPORT = PROJECT_DIR / "reports" / "activity_failure" / "activity-failure-latest.yaml"
DEFAULT_REPORT_LIBRARY_ROOT = PROJECT_DIR / "reports"
DEFAULT_HOLDINGS_SNAPSHOT = PROJECT_DIR / "holdings_snapshot.yaml"
DEFAULT_TRADING_ACTIVITY_SNAPSHOT = PROJECT_DIR / "trading_activity_snapshot.yaml"
DEFAULT_ACTIVITY_REFRESH_STATUS = PROJECT_DIR / "trading_activity_refresh_status.yaml"
DEFAULT_QMT_RUNTIME_REPORT = PROJECT_DIR / "reports" / "qmt_runtime" / "qmt-runtime-latest.yaml"
DEFAULT_TRADING_CALENDAR = PROJECT_DIR / "trading_calendar.yaml"
DEFAULT_QMT_USERDATA = Path(r"D:\DFZQxtqmt_client_real_win64\userdata_mini")
DEFAULT_SCHEDULE_TASK_NAME = "AShareCopilotPremarket"
DEFAULT_SCHEDULE_CHINA_TIME = "08:30"
COMMAND_DAILY_PIPELINE = ".\\daily_premarket_pipeline.ps1 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata"
COMMAND_DAILY_PIPELINE_DRY_RUN = ".\\daily_premarket_pipeline.ps1 -Official -DryRun -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata"
COMMAND_CANDIDATE_REFRESH = ".\\run_candidate_refresh.ps1 --days 120 --top 30 --min-bars 30"
COMMAND_PREMARKET_BRIEF = ".\\run_premarket_brief.ps1 --write-markdown --ai --require-ai"
COMMAND_HOLDING_PLAN_SNAPSHOT = ".\\run_holding_plan_snapshot.ps1 -AI -RequireAI"
COMMAND_EXTERNAL_NOTES = ".\\run_premarket_news.ps1 --output .\\reports\\external_notes\\today.yaml"
LOCAL_JOB_PREMARKET = "premarket_pipeline"
LOCAL_JOB_PREOPEN_OFFICIAL = "preopen_official_refresh"
LOCAL_JOB_RESEARCH_EXPAND = "research_expand_history"
LOCAL_JOB_POSTMARKET_REVIEW = "postmarket_review"
REPORT_LIBRARY_EXTENSIONS = (".md", ".json", ".yaml", ".yml", ".jsonl")
REPORT_LIBRARY_INTERNAL_DIRS = ("daily_plan_levels",)
REPORT_LIBRARY_MAX_ITEMS = 360
REPORT_LIBRARY_KIND_PRIORITY = {
    "account_review": 1000,
    "postmarket_review": 900,
    "official_holding_plan": 850,
    "premarket_brief": 800,
    "preopen_control": 760,
    "decision_basis_report": 720,
    "activity_evidence_report": 680,
    "qmt_support_request": 660,
    "research_notes_report": 640,
    "holding_plan_archive": 560,
    "activity_diagnostic": 420,
    "postmarket_readiness": 400,
    "generation_ledger": 300,
    "other_report": 100,
}
PREMARKET_NEXT_DAY_CUTOFF_HOUR = 15
PREMARKET_NEXT_DAY_CUTOFF_MINUTE = 30
POSTMARKET_REVIEW_CUTOFF_HOUR = 15
POSTMARKET_REVIEW_CUTOFF_MINUTE = 0
POSTMARKET_LEARNING_READY_HOUR = 15
POSTMARKET_LEARNING_READY_MINUTE = 30
DASHBOARD_FAST_CACHE_SECONDS = 30
DASHBOARD_HEAVY_CACHE_SECONDS = 120
GOAL_COMPLETION_SUMMARY_CACHE_SECONDS = 300
LIVE_STATUS_CACHE_PRESERVE_KEYS = {"goal_completion_summary"}
SCHEDULE_CACHE_SECONDS = 60
SCHEDULE_QUERY_TIMEOUT_SECONDS = 2
HOLDING_PLAN_CORE_LIMIT = 8
HOLDING_PLAN_MAX_ITEMS = 15
HOLDING_PLAN_EXCLUDED_PREVIEW_LIMIT = 12
HOLDING_PLAN_HOLDING_REVIEW_SCORE = 900.0
HOLDING_PLAN_CANDIDATE_CORE_BASE_SCORE = 1000.0
HOLDING_PLAN_HELD_CANDIDATE_BONUS = 250.0
HELD_ONLY_SUPPRESSED_EVENT_TYPES = {"planned_buy"}
ACTIVITY_REFRESH_TIMEOUT_SECONDS = 20
HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS = 20
POINT_EVIDENCE_ADJUSTMENT_VERSION = "2026-07-05-point-evidence-applied-v1"
POINT_BASIS_VERSION = "2026-07-05-point-basis-v2-evidence-applied"
DAILY_PLAN_LEVEL_LOCK_VERSION = "2026-07-09-daily-plan-level-lock-v1"
SCENARIO_CONTRACT_VERSION = "2026-07-05-scenario-learning-outcome-v2"
TASK_SCHEDULER_TIME_FORMATS = (
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %I:%M:%S %p",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %I:%M:%S %p",
)


EDITABLE_NUMERIC_FIELDS = (
    "cost_price",
    "stop_loss",
    "target_price",
    "planned_buy_price",
    "planned_sell_price",
    "position",
)

EXTERNAL_NOTE_SECTIONS = (
    ("us_market", "美股/全球"),
    ("sectors", "行业"),
    ("companies", "公司"),
    ("risks", "风险"),
)

PREMARKET_NEWS_CONFIG_FIELDS = (
    "market_queries",
    "extra_market_queries",
    "risk_queries",
    "extra_risk_queries",
    "sector_terms",
    "extra_sector_terms",
    "company_terms",
    "extra_company_terms",
    "source_allowlist",
    "source_blocklist",
    "title_allowlist",
    "title_blocklist",
)

HOLDINGS_IMPORT_TEMPLATE_TEXT = """证券代码,证券名称,股份余额,可卖数量,成本均价,参考市值,冻结股数,最新价
300059.SZ,东方财富,1000,1000,21.00,21450.00,0,21.45
002384.SZ,东山精密,500,500,25.20,12950.00,0,25.90
600338.SH,西藏珠峰,800,800,12.80,10000.00,0,12.50
"""

HOLDINGS_IMPORT_TEMPLATE_FIELDS = (
    {
        "field": "证券代码",
        "required": True,
        "description": "A 股代码，支持 300059.SZ / 600000.SH，也支持 6 位代码自动补后缀。",
        "aliases": ["code", "stock_code", "symbol", "security_code", "股票代码", "代码"],
    },
    {
        "field": "证券名称",
        "required": False,
        "description": "股票名称，用于页面显示和摘要复制。",
        "aliases": ["name", "stock_name", "security_name", "股票名称", "名称"],
    },
    {
        "field": "股份余额",
        "required": True,
        "description": "当前总持仓股数；0 股会被忽略。",
        "aliases": ["position", "volume", "shares", "持仓数量", "当前持仓", "证券数量", "总持仓"],
    },
    {
        "field": "可卖数量",
        "required": False,
        "description": "可用/可卖股数；不填时按持仓减冻结估算。",
        "aliases": ["available_position", "available", "sellable", "可用数量", "可用股份", "可用余额"],
    },
    {
        "field": "成本均价",
        "required": False,
        "description": "持仓成本价；用于仓位、风险线和复核分析。",
        "aliases": ["cost_price", "cost", "avg_cost", "成本价", "成本", "参考成本价"],
    },
    {
        "field": "参考市值",
        "required": False,
        "description": "行市值；不填但有最新价时，系统会用最新价乘持仓数估算。",
        "aliases": ["market_value", "value", "市值", "持仓市值", "证券市值", "最新市值"],
    },
    {
        "field": "冻结股数",
        "required": False,
        "description": "冻结/不可用股数；没有冻结可填 0。",
        "aliases": ["frozen_position", "frozen", "frozen_volume", "冻结", "冻结数量", "不可用数量"],
    },
    {
        "field": "最新价",
        "required": False,
        "description": "可选；当参考市值缺失时用于估算行市值。",
        "aliases": ["price", "latest_price", "last_price", "现价", "当前价", "参考价"],
    },
)

HOLDINGS_IMPORT_TEMPLATE_NOTES = (
    "模板只用于整理本地持仓快照，不读取 QMT 账户，也不会生成任何交易指令。",
    "可以直接从券商持仓页复制表格，也可以导出 CSV/TXT 后在页面读取。",
    "建议先点“预览”，确认代码、数量、成本和市值无误后，再导入今日快照。",
    "不要在快照标签里填写完整资金账号、密码、交易密码或资金密码。",
)


class DashboardState(object):
    def __init__(
        self,
        stocks,
        mode,
        db_path,
        watchlist_path,
        risk_profile_path,
        trading_memory_db_path,
        premarket_news_config_path,
        external_notes_path,
        research_notes_path,
        pipeline_log_dir,
        premarket_report_dir,
        holdings_snapshot_path,
        trading_calendar_path,
        schedule_task_name,
        schedule_china_time,
        live_holdings_enabled=False,
        holdings_refresh_interval=30,
        live_activity_enabled=False,
        activity_refresh_interval=120,
        holdings_userdata=DEFAULT_QMT_USERDATA,
        holdings_account_index=1,
        holdings_account_type="STOCK",
    ):
        # type: (List[Dict[str, Any]], str, Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], Union[str, Path], str, str, bool, int, Any, int, str) -> None
        self.lock = threading.RLock()
        self.stocks = stocks
        self.mode = mode
        self.db_path = str(db_path)
        self.watchlist_path = str(watchlist_path)
        self.risk_profile_path = str(risk_profile_path)
        self.trading_memory_db_path = str(trading_memory_db_path)
        self.premarket_news_config_path = str(premarket_news_config_path)
        self.external_notes_path = str(external_notes_path)
        self.research_notes_path = str(research_notes_path)
        self.pipeline_log_dir = str(pipeline_log_dir)
        self.premarket_report_dir = str(premarket_report_dir)
        self.holdings_snapshot_path = str(holdings_snapshot_path)
        self.trading_calendar_path = str(trading_calendar_path)
        self.schedule_task_name = str(schedule_task_name or DEFAULT_SCHEDULE_TASK_NAME)
        self.schedule_china_time = str(schedule_china_time or DEFAULT_SCHEDULE_CHINA_TIME)
        self.live_holdings_enabled = bool(live_holdings_enabled)
        self.holdings_refresh_interval = max(10, int(holdings_refresh_interval or 30))
        self.live_activity_enabled = bool(live_activity_enabled) and self.live_holdings_enabled
        self.activity_refresh_interval = max(60, int(activity_refresh_interval or 120))
        self.holdings_userdata = str(holdings_userdata or DEFAULT_QMT_USERDATA)
        self.holdings_account_index = int(holdings_account_index or 1)
        self.holdings_account_type = str(holdings_account_type or "STOCK").upper()
        self.started_at = china_now_iso()
        self.status = "starting"
        self.status_message = "行情引擎正在启动"
        self.quotes = {}  # type: Dict[str, Dict[str, Any]]
        self.events = []  # type: List[Dict[str, Any]]
        self.tick_count = 0
        self.local_jobs = {}  # type: Dict[str, Dict[str, Any]]
        self.payload_cache = {}  # type: Dict[str, Dict[str, Any]]
        self.latest_event_scope = {}  # type: Dict[str, Any]
        self.holdings_provider_lock = threading.RLock()
        self.activity_refresh_lock = threading.RLock()
        self.holdings_provider = None
        self.holdings_live_status = {
            "enabled": self.live_holdings_enabled,
            "status": "disabled" if not self.live_holdings_enabled else "starting",
            "label": "未开启实时持仓" if not self.live_holdings_enabled else "实时持仓启动中",
            "message": "启动看板时添加 --live-holdings 可开启只读轮询刷新。" if not self.live_holdings_enabled else "",
            "interval_seconds": self.holdings_refresh_interval,
            "last_refresh_at": "",
            "last_error_at": "",
            "last_error": "",
            "refresh_count": 0,
            "account_id_masked": "",
            "position_count": 0,
        }
        if bool(live_activity_enabled) and not self.live_holdings_enabled:
            activity_status = "warning"
            activity_label = "activity polling needs live holdings"
            activity_message = "Start the dashboard with --live-holdings before enabling --live-activity."
        elif self.live_activity_enabled:
            activity_status = "starting"
            activity_label = "read-only activity polling starting"
            activity_message = ""
        else:
            activity_status = "disabled"
            activity_label = "read-only activity polling disabled"
            activity_message = "Start the dashboard with --live-activity to poll read-only order/trade evidence."
        self.activity_live_status = {
            "enabled": self.live_activity_enabled,
            "status": activity_status,
            "label": activity_label,
            "message": activity_message,
            "interval_seconds": self.activity_refresh_interval,
            "last_refresh_at": "",
            "last_error_at": "",
            "last_error": "",
            "refresh_count": 0,
            "order_count": 0,
            "trade_count": 0,
            "code_count": 0,
        }

    def set_status(self, status, message):
        # type: (str, str) -> None
        with self.lock:
            self.status = status
            self.status_message = message

    def update_quote(self, stock, tick):
        # type: (Dict[str, Any], Dict[str, Any]) -> None
        code = str(stock.get("code", tick.get("code", ""))).strip().upper()
        price = tick.get("latest_price")
        if not code or not is_valid_price(price):
            return

        now_text = china_now_iso()
        with self.lock:
            previous = self.quotes.get(code, {})
            previous_close = tick.get("previous_close")
            if not is_valid_price(previous_close):
                previous_close = previous.get("previous_close")
            day_change = None
            if is_valid_price(previous_close):
                previous_close = float(previous_close)
                if previous_close > 0:
                    day_change = (float(price) - previous_close) / previous_close * 100

            previous_price = previous.get("latest_price")
            change = None
            if is_valid_price(previous_price):
                previous_price = float(previous_price)
                if previous_price > 0:
                    change = (float(price) - previous_price) / previous_price * 100

            self.quotes[code] = {
                "code": code,
                "name": stock_display_name(stock, code),
                "latest_price": round(float(price), 4),
                "updated_at": str(tick.get("timestamp") or now_text),
                "received_at": now_text,
                "source": str(tick.get("source") or self.mode),
                "change_from_last_pct": None if change is None else round(change, 3),
                "day_change_pct": None if day_change is None else round(day_change, 3),
                "previous_close": previous_close,
                "open": tick.get("open") if tick.get("open") is not None else previous.get("open"),
                "high": tick.get("high") if tick.get("high") is not None else previous.get("high"),
                "low": tick.get("low") if tick.get("low") is not None else previous.get("low"),
                "volume": tick.get("volume") if tick.get("volume") is not None else previous.get("volume"),
                "amount": tick.get("amount") if tick.get("amount") is not None else previous.get("amount"),
                "cost_price": stock.get("cost_price", 0),
                "stop_loss": stock.get("stop_loss", 0),
                "target_price": stock.get("target_price", 0),
                "position": stock.get("position", 0),
                "notes": stock.get("notes", ""),
            }
            self.tick_count += 1
            self.status = "running"
            self.status_message = "行情监控运行中"

    def add_events(self, events):
        # type: (List[Dict[str, Any]]) -> None
        if not events:
            return
        with self.lock:
            for event in events:
                self.events.insert(0, event)
            self.events = self.events[:50]
            self.payload_cache = dict(
                (key, value)
                for key, value in self.payload_cache.items()
                if key in LIVE_STATUS_CACHE_PRESERVE_KEYS
            )

    def clear_events(self):
        # type: () -> None
        with self.lock:
            self.events = []
            self.payload_cache = {}

    def snapshot(self):
        # type: () -> Dict[str, Any]
        with self.lock:
            stocks = []
            for stock in self.stocks:
                code = str(stock.get("code", "")).strip().upper()
                quote = self.quotes.get(code)
                item = dict(stock)
                item["quote"] = quote
                stocks.append(item)

            recent_events = list(self.events)
            if not recent_events:
                try:
                    recent_events = list_recent_events(self.db_path, limit=20)
                except Exception:
                    recent_events = []
            if self.mode != "mock":
                recent_events = [event for event in recent_events if not event_looks_like_mock(event)]

            status = self.status
            status_message = self.status_message
            if (
                status == "error"
                and self.mode == "qmt"
                and self.quotes
                and ("Errno 22" in status_message or "Invalid argument" in status_message)
            ):
                status = "running"
                status_message = "已加载 QMT 快照，等待实时 tick；后台行情循环已降级"

            return {
                "app": "AShare Copilot",
                "mode": self.mode,
                "status": status,
                "status_message": status_message,
                "started_at": self.started_at,
                "server_time": china_now_iso(),
                "time_zone": CHINA_TIME_ZONE,
                "time_zone_label": CHINA_TIME_LABEL,
                "tick_count": self.tick_count,
                "stocks": stocks,
                "events": recent_events[:50],
            }

    def get_stock(self, code):
        # type: (str) -> Union[Dict[str, Any], None]
        normalized = normalize_code(code)
        with self.lock:
            for stock in self.stocks:
                if normalize_code(stock.get("code")) == normalized:
                    return dict(stock)
        return None

    def replace_stocks(self, stocks):
        # type: (List[Dict[str, Any]]) -> None
        valid_codes = set(normalize_code(stock.get("code")) for stock in stocks)
        with self.lock:
            self.stocks = stocks
            self.quotes = dict(
                (code, quote)
                for code, quote in self.quotes.items()
                if normalize_code(code) in valid_codes
            )
            self.status = "running"
            self.status_message = "观察池设置已保存"
            self.payload_cache = {}

    def stocks_copy(self):
        # type: () -> List[Dict[str, Any]]
        with self.lock:
            return [dict(stock) for stock in self.stocks]

    def quote_for(self, code):
        # type: (str) -> Dict[str, Any]
        normalized = normalize_code(code)
        with self.lock:
            return dict(self.quotes.get(normalized, {}))

    def get_local_job(self, name):
        # type: (str) -> Dict[str, Any]
        with self.lock:
            return dict(self.local_jobs.get(name, {}))

    def set_local_job(self, name, job):
        # type: (str, Dict[str, Any]) -> None
        with self.lock:
            self.local_jobs[name] = dict(job)
            self.payload_cache = {}

    def update_local_job(self, name, updates):
        # type: (str, Dict[str, Any]) -> Dict[str, Any]
        with self.lock:
            job = dict(self.local_jobs.get(name, {}))
            job.update(updates)
            self.local_jobs[name] = job
            self.payload_cache = {}
            return dict(job)

    def update_holdings_live_status(self, updates):
        # type: (Dict[str, Any]) -> Dict[str, Any]
        with self.lock:
            status = dict(self.holdings_live_status)
            status.update(updates)
            status["enabled"] = self.live_holdings_enabled
            status["interval_seconds"] = self.holdings_refresh_interval
            self.holdings_live_status = status
            self.payload_cache = dict(
                (key, value)
                for key, value in self.payload_cache.items()
                if key in LIVE_STATUS_CACHE_PRESERVE_KEYS
            )
            return dict(status)

    def holdings_live_status_copy(self):
        # type: () -> Dict[str, Any]
        with self.lock:
            return dict(self.holdings_live_status)

    def update_activity_live_status(self, updates):
        # type: (Dict[str, Any]) -> Dict[str, Any]
        with self.lock:
            status = dict(self.activity_live_status)
            status.update(updates)
            status["enabled"] = self.live_activity_enabled
            status["interval_seconds"] = self.activity_refresh_interval
            self.activity_live_status = status
            self.payload_cache = dict(
                (key, value)
                for key, value in self.payload_cache.items()
                if key in LIVE_STATUS_CACHE_PRESERVE_KEYS
            )
            return dict(status)

    def activity_live_status_copy(self):
        # type: () -> Dict[str, Any]
        with self.lock:
            return dict(self.activity_live_status)

    def set_holdings_provider(self, provider):
        # type: (Any) -> None
        with self.holdings_provider_lock:
            self.holdings_provider = provider

    def refresh_activity_from_holdings_provider(self):
        # type: () -> Dict[str, Any]
        with self.holdings_provider_lock:
            provider = self.holdings_provider
        if provider is None:
            raise RuntimeError("live holdings provider is not connected; start dashboard with --live-holdings first")
        read_activity = getattr(provider, "read_activity_snapshot", None)
        if not callable(read_activity):
            raise RuntimeError("live holdings provider cannot read activity snapshots")
        return read_activity()

    def clear_payload_cache(self, preserve_keys=None):
        # type: (Any) -> None
        with self.lock:
            if preserve_keys:
                keep = set(str(key) for key in preserve_keys)
                self.payload_cache = dict(
                    (key, value)
                    for key, value in self.payload_cache.items()
                    if key in keep
                )
            else:
                self.payload_cache = {}

    def get_cached_payload(self, key, ttl_seconds, builder):
        # type: (str, float, Any) -> Dict[str, Any]
        now = time.time()
        with self.lock:
            cached = self.payload_cache.get(key)
            if cached and now - float(cached.get("created_at") or 0.0) <= float(ttl_seconds):
                return copy.deepcopy(cached.get("payload") or {})

        payload = builder()
        if not isinstance(payload, dict):
            payload = {}
        with self.lock:
            self.payload_cache[key] = {
                "created_at": time.time(),
                "payload": copy.deepcopy(payload),
            }
        return copy.deepcopy(payload)

    def get_existing_cached_payload(self, key):
        # type: (str) -> Dict[str, Any]
        with self.lock:
            cached = self.payload_cache.get(key) or {}
            payload = cached.get("payload") or {}
        if not isinstance(payload, dict):
            return {}
        return copy.deepcopy(payload)

    def remember_daily_plan_event_scope(self, daily_plan):
        # type: (Dict[str, Any]) -> None
        code_scope = daily_plan_event_scope_details(daily_plan)
        codes = sorted(code_scope.keys())
        if not codes:
            return
        summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
        code_counts = summarize_code_scope_counts(code_scope)
        with self.lock:
            self.latest_event_scope = {
                "mode": "recommended_or_held_plan",
                "source": "latest_successful_daily_plan",
                "generated_at": daily_plan.get("generated_at") or china_now_iso(),
                "code_count": len(codes),
                "codes": codes,
                "code_scope": code_scope,
                "recommended_count": int(summary.get("recommended_holding_count") or summary.get("core_included_count") or 0),
                "recommended_code_count": code_counts.get("recommended", 0),
                "held_code_count": code_counts.get("held", 0),
                "held_only_code_count": code_counts.get("held_only", 0),
            }

    def latest_event_scope_copy(self):
        # type: () -> Dict[str, Any]
        with self.lock:
            return copy.deepcopy(self.latest_event_scope)


def cached_dashboard_payload(state, key, ttl_seconds, builder):
    # type: (DashboardState, str, float, Any) -> Dict[str, Any]
    return state.get_cached_payload(key, ttl_seconds, builder)


def build_research_run_status_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "research_run_status",
        DASHBOARD_HEAVY_CACHE_SECONDS,
        lambda: build_research_run_status(state),
    )


def candidate_payload_for_dashboard_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "candidate_payload",
        DASHBOARD_HEAVY_CACHE_SECONDS,
        lambda: candidate_payload_for_dashboard(state),
    )


def build_holdings_status_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "holdings_status",
        DASHBOARD_FAST_CACHE_SECONDS,
        lambda: build_holdings_status_with_live(state),
    )


def build_holdings_status_with_live(state):
    # type: (DashboardState) -> Dict[str, Any]
    status = build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    enrich_holdings_status_with_memory_reference(status, state.trading_memory_db_path)
    status["live_refresh"] = state.holdings_live_status_copy()
    status["activity_live_refresh"] = state.activity_live_status_copy()
    if status.get("live_refresh", {}).get("enabled"):
        status["probe_note"] = "已开启 QMT 只读持仓轮询；页面会随轮询写入的本地快照刷新。"
    return status


def build_daily_holding_plan_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    payload = cached_dashboard_payload(
        state,
        "daily_holding_plan",
        DASHBOARD_FAST_CACHE_SECONDS,
        lambda: build_daily_holding_plan(state),
    )
    state.remember_daily_plan_event_scope(payload)
    return payload


def build_portfolio_recommendations_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "portfolio_recommendations",
        DASHBOARD_FAST_CACHE_SECONDS,
        lambda: build_portfolio_recommendations(state),
    )


def build_schedule_status_cached(state, pipeline_status=None):
    # type: (DashboardState, Any) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "schedule_status",
        SCHEDULE_CACHE_SECONDS,
        lambda: build_schedule_status(state.schedule_task_name, state.schedule_china_time, pipeline_status),
    )


def build_premarket_readiness_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "premarket_readiness",
        DASHBOARD_FAST_CACHE_SECONDS,
        lambda: build_premarket_readiness(state),
    )


def build_goal_progress_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "goal_progress",
        DASHBOARD_FAST_CACHE_SECONDS,
        lambda: build_goal_progress(state),
    )


def build_goal_completion_summary_cached(state):
    # type: (DashboardState) -> Dict[str, Any]
    return cached_dashboard_payload(
        state,
        "goal_completion_summary",
        GOAL_COMPLETION_SUMMARY_CACHE_SECONDS,
        lambda: build_goal_completion_summary(state),
    )


def build_goal_completion_summary(state):
    # type: (DashboardState) -> Dict[str, Any]
    from goal_completion_audit import build_completion_output, build_summary_output

    decision_payloads = {
        "state": state.snapshot(),
        "daily_plan": build_daily_holding_plan_cached(state),
        "analysis_context": build_analysis_context(state),
        "external_notes": build_external_notes_status(state.external_notes_path, state.research_notes_path),
        "premarket": build_premarket_readiness_cached(state),
        "trading_memory": build_trading_memory_status(state),
        "holdings": build_holdings_status_cached(state),
        "ai_readiness": build_ai_readiness_status(),
        "source": {
            "type": "dashboard_goal_completion_summary_payloads",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "calls_ai": False,
            "broker_action": False,
        },
    }
    goal_payloads = {
        "goal": build_goal_progress_cached(state),
        "state": state.snapshot(),
        "holdings": build_holdings_status_cached(state),
        "premarket": build_goal_premarket_readiness(state),
        "source": {
            "type": "dashboard_goal_completion_summary_goal_payloads",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "calls_ai": False,
            "broker_action": False,
        },
    }
    completion = build_completion_output({
        "decision_payloads": decision_payloads,
        "goal_payloads": goal_payloads,
        "source": {
            "type": "http_dashboard_goal_completion_summary",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "queries_broker_account": False,
            "calls_ai": False,
            "broker_action": False,
        },
    })
    summary = build_summary_output(completion)
    summary["dashboard_note"] = "网页摘要只复用当前本地只读审计证据；不创建委托/成交证据，不调用 AI，不触发交易。"
    return summary


def build_decision_chain_audit_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    payloads = {
        "state": state.snapshot(),
        "daily_plan": build_daily_holding_plan_cached(state),
        "analysis_context": build_analysis_context(state),
        "external_notes": build_external_notes_status(state.external_notes_path, state.research_notes_path),
        "premarket": build_premarket_readiness_cached(state),
        "trading_memory": build_trading_memory_status(state),
        "holdings": build_holdings_status_cached(state),
    }
    return build_decision_chain_audit_output(payloads)


def build_state_payload_for_dashboard(state):
    # type: (DashboardState) -> Dict[str, Any]
    payload = state.snapshot()
    raw_events = list(payload.get("events") or [])
    daily_plan = state.get_existing_cached_payload("daily_holding_plan")
    if daily_plan:
        scope_details = daily_plan_event_scope_details(daily_plan)
        scope_codes = sorted(scope_details.keys())
        summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
        visible_events, hidden_count = filter_events_for_event_scope(raw_events, scope_details)
        visible_events = annotate_events_with_scope(visible_events, scope_details)
        event_counts = summarize_event_scope_counts(visible_events)
        code_counts = summarize_code_scope_counts(scope_details)
        payload["events"] = visible_events
        payload["event_scope"] = {
            "mode": "recommended_or_held_plan",
            "ready": bool(scope_codes),
            "source": "cached_daily_plan",
            "scope_generated_at": daily_plan.get("generated_at") or "",
            "code_count": len(scope_codes),
            "codes": scope_codes,
            "code_scope": scope_details,
            "recommended_count": int(summary.get("recommended_holding_count") or summary.get("core_included_count") or 0),
            "recommended_code_count": code_counts.get("recommended", 0),
            "held_code_count": code_counts.get("held", 0),
            "held_only_code_count": code_counts.get("held_only", 0),
            "raw_event_count": len(raw_events),
            "visible_event_count": len(visible_events),
            "recommended_related_event_count": event_counts.get("recommended", 0),
            "held_risk_event_count": event_counts.get("held", 0),
            "other_current_event_count": event_counts.get("other", 0),
            "hidden_observation_event_count": hidden_count,
            "policy": "当前提醒面板只显示精选推荐相关事件和真实已持仓风控事件；真实持仓不等于今日推荐买入，观察池/扩展非持仓/历史事件只保留在归档和复盘上下文。",
        }
    elif state.latest_event_scope_copy():
        event_scope = state.latest_event_scope_copy()
        scope_details = event_scope.get("code_scope") if isinstance(event_scope.get("code_scope"), dict) else {}
        scope_codes = set(normalize_code(code) for code in event_scope.get("codes") or [])
        visible_events, hidden_count = filter_events_for_event_scope(
            raw_events,
            scope_details,
            fallback_codes=scope_codes,
        )
        visible_events = annotate_events_with_scope(visible_events, scope_details)
        event_counts = summarize_event_scope_counts(visible_events)
        code_counts = summarize_code_scope_counts(scope_details)
        payload["events"] = visible_events
        payload["event_scope"] = {
            "mode": "recommended_or_held_plan",
            "ready": bool(scope_codes),
            "source": event_scope.get("source") or "latest_successful_daily_plan",
            "scope_generated_at": event_scope.get("generated_at") or "",
            "code_count": len(scope_codes),
            "codes": sorted(scope_codes),
            "code_scope": scope_details,
            "recommended_count": int(event_scope.get("recommended_count") or code_counts.get("recommended", 0)),
            "recommended_code_count": code_counts.get("recommended", 0),
            "held_code_count": code_counts.get("held", 0),
            "held_only_code_count": code_counts.get("held_only", 0),
            "raw_event_count": len(raw_events),
            "visible_event_count": len(visible_events),
            "recommended_related_event_count": event_counts.get("recommended", 0),
            "held_risk_event_count": event_counts.get("held", 0),
            "other_current_event_count": event_counts.get("other", 0),
            "hidden_observation_event_count": hidden_count,
            "policy": "当前提醒面板只显示最近一次成功计划中的精选推荐相关事件和真实已持仓风控事件；后台状态缓存刷新不会放出观察池/历史提醒。",
        }
    else:
        payload["events"] = []
        payload["event_scope"] = {
            "mode": "selected_holding_plan_pending",
            "ready": False,
            "raw_event_count": len(raw_events),
            "visible_event_count": 0,
            "recommended_related_event_count": 0,
            "held_risk_event_count": 0,
            "other_current_event_count": 0,
            "hidden_observation_event_count": len(raw_events),
            "policy": "精选推荐和真实持仓范围暂不可用，事件仍来自原始本地归档，当前面板先不展示。",
        }
    return payload


class DashboardHTTPServer(ThreadingMixIn, HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    # type: () -> int
    configure_output_encoding()
    args = parse_args()

    try:
        stocks = load_watchlist(args.watchlist)
    except Exception as exc:
        print("读取 watchlist 失败：{}".format(exc))
        return 2

    if args.mock:
        stocks = apply_mock_thresholds(stocks)
        provider = MockProvider(
            interval_seconds=args.interval,
            max_ticks=args.mock_ticks if args.mock_ticks > 0 else None,
        )
        mode = "mock"
    else:
        try:
            provider = QmtXtDataProvider(qmt_port=args.qmt_port, run_seconds=0, use_xtdata_run=False)
        except RuntimeError as exc:
            print("QMT 行情引擎启动失败：{}".format(exc))
            print("请先确认 QMT/MiniQMT 已打开，且 QMT 官方 Python 环境可导入 xtquant。")
            return 3
        stocks, names_changed = enrich_watchlist_names(provider, stocks)
        if names_changed:
            try:
                save_watchlist(args.watchlist, stocks)
            except Exception as exc:
                print("证券名称已补齐，但写回 watchlist 失败：{}".format(exc))
        mode = "qmt"

    init_db(args.db)
    state = DashboardState(
        stocks=stocks,
        mode=mode,
        db_path=args.db,
        watchlist_path=args.watchlist,
        risk_profile_path=args.risk_profile,
        trading_memory_db_path=args.trading_memory_db,
        premarket_news_config_path=args.premarket_news_config,
        external_notes_path=args.external_notes,
        research_notes_path=args.research_notes,
        pipeline_log_dir=args.pipeline_log_dir,
        premarket_report_dir=args.premarket_report_dir,
        holdings_snapshot_path=args.holdings_snapshot,
        trading_calendar_path=args.trading_calendar,
        schedule_task_name=args.schedule_task_name,
        schedule_china_time=args.schedule_china_time,
        live_holdings_enabled=args.live_holdings and not args.mock,
        holdings_refresh_interval=args.holdings_refresh_interval,
        live_activity_enabled=args.live_activity and not args.mock,
        activity_refresh_interval=args.activity_refresh_interval,
        holdings_userdata=args.holdings_userdata,
        holdings_account_index=args.holdings_account_index,
        holdings_account_type=args.holdings_account_type,
    )
    engine = EventEngine(cooldown_seconds=args.cooldown)
    codes = [stock["code"] for stock in stocks]

    handler_class = make_handler(state, provider, engine, args.db)
    server = DashboardHTTPServer((args.host, args.port), handler_class)
    url = "http://{}:{}/".format(args.host, args.port)
    print("AShare Copilot 本地看板已启动：{}".format(url))
    print("关闭方式：回到这个窗口按 Ctrl+C。第一阶段只读行情，不下单。")

    start_provider_thread(provider, codes, engine, state, args.db)
    start_holdings_refresh_thread(state)
    start_activity_refresh_thread(state)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止本地看板。")
        return 0
    finally:
        server.server_close()

    return 0


def start_provider_thread(provider, codes, engine, state, db_path):
    # type: (Any, List[str], EventEngine, DashboardState, Union[str, Path]) -> None
    def on_tick(code, tick):
        # type: (str, Dict[str, Any]) -> None
        normalized_code = str(code).strip().upper()
        stock = state.get_stock(normalized_code)
        if not stock:
            return

        state.update_quote(stock, tick)
        events = engine.process_tick(stock, tick)
        stored_events = []  # type: List[Dict[str, Any]]
        for event in events:
            try:
                event["id"] = insert_event(db_path, event)
            except Exception as exc:
                event["storage_error"] = str(exc)
            stored_events.append(event)
        state.add_events(stored_events)

    def run_provider():
        # type: () -> None
        retry_count = 0
        while True:
            try:
                state.set_status("connecting", "正在连接行情源")
                seed_snapshots(provider, codes, engine, state, db_path)
                state.set_status("running", "已连接行情源，已启动订阅，等待实时 tick")
                provider.subscribe(codes, on_tick)
                state.set_status("stopped", "行情源已停止")
                return
            except Exception as exc:
                retry_count += 1
                if state.mode == "qmt" and state_has_quotes(state):
                    state.set_status(
                        "running",
                        "已加载 QMT 快照，后台行情循环将第 {} 次重连：{}".format(retry_count, exc),
                    )
                    time.sleep(min(30, 5 + retry_count * 5))
                    continue
                state.set_status("error", str(exc))
                return

    thread = threading.Thread(target=run_provider)
    thread.daemon = True
    thread.start()


def state_has_quotes(state):
    # type: (DashboardState) -> bool
    with state.lock:
        return bool(state.quotes)


def event_looks_like_mock(event):
    # type: (Dict[str, Any]) -> bool
    raw = event.get("raw_data")
    if isinstance(raw, dict) and "base_price" in raw and "sequence" in raw:
        return True

    raw_json = event.get("raw_data_json")
    if isinstance(raw_json, str) and '"base_price"' in raw_json and '"sequence"' in raw_json:
        return True

    return False


def start_holdings_refresh_thread(state):
    # type: (DashboardState) -> None
    if not state.live_holdings_enabled:
        return

    def run_refresh():
        # type: () -> None
        refresh_provider = QmtReadonlyHoldingsProvider(
            userdata=state.holdings_userdata,
            account_index=state.holdings_account_index,
            account_type=state.holdings_account_type,
        )
        state.set_holdings_provider(refresh_provider)
        state.update_holdings_live_status(
            {
                "status": "connecting",
                "label": "实时持仓连接中",
                "message": "正在通过本地 QMT 只读账户查询刷新持仓快照。",
            }
        )
        try:
            while True:
                try:
                    with state.holdings_provider_lock:
                        snapshot = refresh_provider.refresh_to_file(state.holdings_snapshot_path)
                    state.update_holdings_live_status(
                        {
                            "status": "running",
                            "label": "实时持仓运行中",
                            "message": "已按只读轮询刷新本地持仓快照。",
                            "last_refresh_at": china_now_iso(),
                            "last_error": "",
                            "last_error_at": "",
                            "refresh_count": int(state.holdings_live_status_copy().get("refresh_count") or 0) + 1,
                            "account_id_masked": snapshot.get("account_id_masked") or "",
                            "position_count": len(snapshot.get("positions") or []),
                        }
                    )
                except Exception as exc:
                    state.update_holdings_live_status(
                        {
                            "status": "warning",
                            "label": "实时持仓需复核",
                            "message": "只读持仓刷新失败；将继续按间隔重试。",
                            "last_error": str(exc),
                            "last_error_at": china_now_iso(),
                        }
                    )
                    try:
                        with state.holdings_provider_lock:
                            refresh_provider.stop()
                    except Exception:
                        pass
                time.sleep(max(10, int(state.holdings_refresh_interval or 30)))
        finally:
            try:
                with state.holdings_provider_lock:
                    refresh_provider.stop()
            finally:
                state.set_holdings_provider(None)

    thread = threading.Thread(target=run_refresh)
    thread.daemon = True
    thread.start()


def start_activity_refresh_thread(state):
    # type: (DashboardState) -> None
    if not state.live_activity_enabled:
        return

    def run_refresh():
        # type: () -> None
        state.update_activity_live_status(
            {
                "status": "starting",
                "label": "read-only activity polling starting",
                "message": "Waiting for the read-only QMT account session used by live holdings.",
            }
        )
        while True:
            acquired = state.activity_refresh_lock.acquire(False)
            if not acquired:
                state.update_activity_live_status(
                    {
                        "status": "running",
                        "label": "read-only activity refresh already running",
                        "message": "A manual or automatic activity refresh is already in progress.",
                    }
                )
            else:
                try:
                    timeout_seconds = ACTIVITY_REFRESH_TIMEOUT_SECONDS
                    write_activity_refresh_status(
                        "running",
                        "Automatic read-only QMT activity evidence refresh started.",
                        details={
                            "auto_poll": True,
                            "timeout_seconds": timeout_seconds,
                            "refresh_mode": "dashboard_live_activity_polling",
                        },
                    )
                    snapshot = read_activity_snapshot_with_timeout(state, timeout_seconds)
                    write_activity_snapshot(DEFAULT_TRADING_ACTIVITY_SNAPSHOT, snapshot)
                    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
                    order_count = int(normalize_number_or_zero(summary.get("order_count")))
                    trade_count = int(normalize_number_or_zero(summary.get("trade_count")))
                    code_count = int(normalize_number_or_zero(summary.get("code_count")))
                    write_activity_refresh_status(
                        "success",
                        "Automatic read-only QMT activity evidence refreshed.",
                        details={
                            "auto_poll": True,
                            "order_count": order_count,
                            "trade_count": trade_count,
                            "code_count": code_count,
                            "source": snapshot.get("source") or "",
                            "refresh_mode": "dashboard_live_activity_polling",
                        },
                        export_path=str(DEFAULT_TRADING_ACTIVITY_SNAPSHOT),
                    )
                    state.update_activity_live_status(
                        {
                            "status": "running",
                            "label": "read-only activity polling running",
                            "message": "Latest order/trade evidence snapshot was refreshed read-only.",
                            "last_refresh_at": china_now_iso(),
                            "last_error": "",
                            "last_error_at": "",
                            "refresh_count": int(state.activity_live_status_copy().get("refresh_count") or 0) + 1,
                            "order_count": order_count,
                            "trade_count": trade_count,
                            "code_count": code_count,
                        }
                    )
                except Exception as exc:
                    write_activity_refresh_status(
                        "failed",
                        str(exc),
                        details={
                            "auto_poll": True,
                            "error_type": exc.__class__.__name__,
                            "refresh_mode": "dashboard_live_activity_polling",
                        },
                    )
                    state.update_activity_live_status(
                        {
                            "status": "warning",
                            "label": "read-only activity polling needs review",
                            "message": "Order/trade evidence refresh failed; polling will retry.",
                            "last_error": str(exc),
                            "last_error_at": china_now_iso(),
                        }
                    )
                finally:
                    state.clear_payload_cache(preserve_keys=LIVE_STATUS_CACHE_PRESERVE_KEYS)
                    try:
                        state.activity_refresh_lock.release()
                    except Exception:
                        pass
            time.sleep(max(60, int(state.activity_refresh_interval or 120)))

    thread = threading.Thread(target=run_refresh)
    thread.daemon = True
    thread.start()


def seed_snapshots(provider, codes, engine, state, db_path):
    # type: (Any, List[str], EventEngine, DashboardState, Union[str, Path]) -> None
    fetch = getattr(provider, "fetch_snapshots", None)
    if not callable(fetch):
        return

    try:
        snapshots = fetch(codes)
    except Exception as exc:
        state.set_status("connecting", "快照读取失败，等待实时行情：{}".format(exc))
        return

    if not snapshots:
        return

    for code, tick in snapshots.items():
        stock = state.get_stock(str(code).strip().upper())
        if not stock:
            continue
        state.update_quote(stock, tick)
        events = engine.process_tick(stock, tick)
        stored_events = []  # type: List[Dict[str, Any]]
        for event in events:
            try:
                event["id"] = insert_event(db_path, event)
            except Exception as exc:
                event["storage_error"] = str(exc)
            stored_events.append(event)
        state.add_events(stored_events)

    state.set_status("running", "已加载 QMT 快照，等待实时 tick")


def make_handler(state, provider, engine, db_path):
    # type: (DashboardState, Any, EventEngine, Union[str, Path]) -> Any
    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            # type: () -> None
            parsed = urlparse(self.path)
            path = parsed.path
            if path in ("", "/"):
                self.serve_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
                return
            if path == "/api/health":
                self.serve_json({
                    "ok": True,
                    "mode": state.mode,
                    "status": state.status,
                    "status_message": state.status_message,
                    "started_at": state.started_at,
                    "server_time": china_now_iso(),
                    "tick_count": state.tick_count,
                })
                return
            if path == "/api/state":
                self.serve_json(build_state_payload_for_dashboard(state))
                return
            if path == "/api/watchlist":
                self.serve_json({"stocks": state.snapshot()["stocks"]})
                return
            if path == "/api/candidates":
                self.serve_json(candidate_payload_for_dashboard_cached(state))
                return
            if path == "/api/candidate-reviews":
                self.serve_json({"reviews": list_candidate_reviews(state.db_path, limit=50)})
                return
            if path == "/api/research-status":
                self.serve_json(get_research_status(state.db_path))
                return
            if path == "/api/research-run-status":
                self.serve_json(build_research_run_status_cached(state))
                return
            if path == "/api/research-coverage":
                self.serve_json(build_research_coverage(state.db_path))
                return
            if path == "/api/premarket-readiness":
                self.serve_json(build_premarket_readiness_cached(state))
                return
            if path == "/api/preopen-control":
                self.serve_json(build_preopen_control_payload(state))
                return
            if path == "/api/local-jobs/preopen-official":
                self.serve_json(build_preopen_official_job_status(state))
                return
            if path == "/api/local-jobs/premarket":
                self.serve_json(build_premarket_job_status(state))
                return
            if path == "/api/local-jobs/research-expand":
                self.serve_json(build_research_expand_job_status(state))
                return
            if path == "/api/local-jobs/postmarket-review":
                self.serve_json(build_postmarket_review_job_status(state))
                return
            if path == "/api/report-library":
                self.serve_json(build_report_library_payload(state))
                return
            if path == "/api/report-document":
                params = parse_qs(parsed.query or "")
                relative_path = (params.get("path") or [""])[0]
                try:
                    self.serve_json(build_report_document_payload(relative_path))
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                return
            if path == "/api/goal-progress":
                self.serve_json(build_goal_progress_cached(state))
                return
            if path == "/api/goal-completion-summary":
                self.serve_json(build_goal_completion_summary_cached(state))
                return
            if path == "/api/decision-chain-audit":
                self.serve_json(build_decision_chain_audit_payload(state))
                return
            if path == "/api/ai-readiness":
                self.serve_json(build_ai_readiness_status())
                return
            if path == "/api/today-actions":
                self.serve_json(build_today_actions(state))
                return
            if path == "/api/analysis-context":
                self.serve_json(build_analysis_context(state))
                return
            if path == "/api/trading-memory-status":
                self.serve_json(build_trading_memory_status(state))
                return
            if path == "/api/trading-calendar-status":
                self.serve_json(build_trading_calendar_status(state))
                return
            if path == "/api/schedule-status":
                pipeline_status = build_research_run_status_cached(state).get("pipeline")
                self.serve_json(build_schedule_status_cached(state, pipeline_status))
                return
            if path == "/api/risk-profile":
                self.serve_json(build_risk_profile_payload(state))
                return
            if path == "/api/premarket-news-config":
                self.serve_json(build_premarket_news_config_payload(state))
                return
            if path == "/api/premarket-news-query-preview":
                self.serve_json(build_premarket_news_query_preview(state))
                return
            if path == "/api/position-advice":
                self.serve_json(build_dashboard_position_advice(state))
                return
            if path == "/api/portfolio-recommendations":
                self.serve_json(build_portfolio_recommendations_cached(state))
                return
            if path == "/api/daily-plan":
                self.serve_json(build_daily_holding_plan_cached(state))
                return
            if path == "/api/holdings-status":
                self.serve_json(build_holdings_status_cached(state))
                return
            if path == "/api/holdings-import/template":
                self.serve_json(build_holdings_import_template())
                return
            if path == "/api/premarket-brief":
                self.serve_json(build_premarket_brief_payload(state))
                return
            if path == "/api/external-notes-status":
                self.serve_json(build_external_notes_status(state.external_notes_path, state.research_notes_path))
                return
            if path.startswith("/static/"):
                requested = path.replace("/static/", "", 1)
                static_path = (WEB_DIR / requested).resolve()
                if not str(static_path).startswith(str(WEB_DIR.resolve())):
                    self.send_error(403)
                    return
                self.serve_file(static_path)
                return
            self.send_error(404)

        def do_POST(self):
            # type: () -> None
            parsed = urlparse(self.path)
            if parsed.path == "/api/events/clear":
                try:
                    deleted = clear_events(db_path)
                    state.clear_events()
                    self.serve_json({"ok": True, "deleted": deleted, "events": []})
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/candidates/review":
                try:
                    payload = self.read_json_body()
                    result = handle_candidate_review(payload, state, provider, engine, db_path)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/holdings-import":
                try:
                    payload = self.read_json_body()
                    result = handle_holdings_import(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/holdings-import/preview":
                try:
                    payload = self.read_json_body()
                    result = handle_holdings_import_preview(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/risk-profile":
                try:
                    payload = self.read_json_body()
                    result = handle_risk_profile_update(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/premarket-news-config":
                try:
                    payload = self.read_json_body()
                    result = handle_premarket_news_config_update(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/local-jobs/premarket":
                try:
                    payload = self.read_json_body()
                    result = handle_premarket_job_run(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/local-jobs/preopen-official":
                try:
                    payload = self.read_json_body()
                    result = handle_preopen_official_job_run(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/local-jobs/research-expand":
                try:
                    payload = self.read_json_body()
                    result = handle_research_expand_job_run(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/local-jobs/postmarket-review":
                try:
                    payload = self.read_json_body()
                    result = handle_postmarket_review_job_run(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/postmarket-account-report":
                try:
                    payload = self.read_json_body()
                    result = handle_postmarket_account_report(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/activity-refresh":
                try:
                    payload = self.read_json_body()
                    result = handle_activity_refresh(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/trading-memory/archive-holdings":
                try:
                    result = handle_trading_memory_archive_holdings(state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/trading-memory/record-portfolio-review":
                try:
                    result = handle_trading_memory_record_portfolio_review(state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/trading-memory/record-outcome-review":
                try:
                    payload = self.read_json_body()
                    result = handle_trading_memory_record_outcome_review(payload, state)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path == "/api/portfolio/watchlist-add":
                try:
                    payload = self.read_json_body()
                    result = handle_portfolio_watchlist_add(payload, state, provider, engine, db_path)
                    self.serve_json(result)
                except ValueError as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
                except Exception as exc:
                    self.serve_json({"ok": False, "error": str(exc)}, status_code=500)
                return

            if parsed.path != "/api/watchlist":
                self.send_error(404)
                return

            try:
                payload = self.read_json_body()
                stocks = normalize_watchlist_payload(payload)
                previous_stocks = state.stocks_copy()
                stocks, _ = enrich_watchlist_names(provider, stocks)
                save_watchlist(state.watchlist_path, stocks)
                state.replace_stocks(stocks)
                refresh_watchlist_runtime(provider, previous_stocks, stocks, engine, state, db_path)
                self.serve_json({"ok": True, "stocks": state.snapshot()["stocks"]})
            except ValueError as exc:
                self.serve_json({"ok": False, "error": str(exc)}, status_code=400)
            except Exception as exc:
                self.serve_json({"ok": False, "error": str(exc)}, status_code=500)

        def log_message(self, format, *args):
            # type: (str, Any) -> None
            return

        def read_json_body(self):
            # type: () -> Dict[str, Any]
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                raise ValueError("请求内容为空")
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                raise ValueError("请求 JSON 格式无效")
            if not isinstance(payload, dict):
                raise ValueError("请求内容必须是对象")
            return payload

        def serve_json(self, payload, status_code=200):
            # type: (Dict[str, Any], int) -> None
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def serve_file(self, path, content_type=None):
            # type: (Path, Any) -> None
            if not path.exists() or not path.is_file():
                self.send_error(404)
                return
            if content_type is None:
                content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in (
                "application/javascript",
                "application/json",
            ):
                content_type = "{}; charset=utf-8".format(content_type)
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return DashboardHandler


def refresh_snapshots_async(provider, codes, engine, state, db_path):
    # type: (Any, List[str], EventEngine, DashboardState, Union[str, Path]) -> None
    thread = threading.Thread(target=lambda: seed_snapshots(provider, codes, engine, state, db_path))
    thread.daemon = True
    thread.start()


def refresh_watchlist_runtime(provider, previous_stocks, stocks, engine, state, db_path):
    # type: (Any, List[Dict[str, Any]], List[Dict[str, Any]], EventEngine, DashboardState, Union[str, Path]) -> None
    codes = [stock["code"] for stock in stocks]
    refresh_snapshots_async(provider, codes, engine, state, db_path)
    subscribe_added_codes_async(
        provider,
        diff_stock_codes(previous_stocks, stocks),
        engine,
        state,
        db_path,
    )


def enrich_watchlist_names(provider, stocks):
    # type: (Any, List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]
    fetch_names = getattr(provider, "fetch_instrument_names", None)
    if not callable(fetch_names):
        return stocks, False

    codes = []
    seen = set()
    for stock in stocks:
        code = normalize_code(stock.get("code"))
        if not code or code in seen or not stock_name_needs_resolution(stock):
            continue
        seen.add(code)
        codes.append(code)

    if not codes:
        return stocks, False

    try:
        names = fetch_names(codes) or {}
    except Exception as exc:
        print("读取 QMT 证券名称失败：{}".format(exc))
        return stocks, False

    if not names:
        return stocks, False

    changed = False
    result = []
    resolved = []
    for stock in stocks:
        item = dict(stock)
        code = normalize_code(item.get("code"))
        name = str(names.get(code) or "").strip()
        if name and stock_name_needs_resolution(item):
            item["name"] = name
            changed = True
            resolved.append("{} {}".format(code, name))
        result.append(item)

    if resolved:
        print("已从 QMT 补齐证券名称：{}".format("，".join(resolved[:8])))
    return result, changed


def stock_name_needs_resolution(stock):
    # type: (Dict[str, Any]) -> bool
    return name_looks_like_code(str(stock.get("name") or ""), normalize_code(stock.get("code")))


def stock_display_name(stock, code):
    # type: (Dict[str, Any], str) -> str
    name = str(stock.get("name") or "").strip()
    if name and not name_looks_like_code(name, code):
        return name
    return normalize_code(code) or name


def name_looks_like_code(name, code=""):
    # type: (str, str) -> bool
    text = str(name or "").strip().upper()
    code_text = normalize_code(code)
    if not text:
        return True
    if code_text and normalize_code(text) == code_text:
        return True
    return len(text) == 6 and text.isdigit()


def diff_stock_codes(previous_stocks, stocks):
    # type: (List[Dict[str, Any]], List[Dict[str, Any]]) -> List[str]
    previous_codes = set(normalize_code(stock.get("code")) for stock in previous_stocks)
    result = []
    seen = set()
    for stock in stocks:
        code = normalize_code(stock.get("code"))
        if not code or code in previous_codes or code in seen:
            continue
        seen.add(code)
        result.append(code)
    return result


def subscribe_added_codes_async(provider, codes, engine, state, db_path):
    # type: (Any, List[str], EventEngine, DashboardState, Union[str, Path]) -> None
    codes = [normalize_code(code) for code in codes if normalize_code(code)]
    if not codes:
        return

    add_subscriptions = getattr(provider, "add_subscriptions", None)
    if not callable(add_subscriptions):
        state.set_status("running", "观察池已保存；当前行情源不支持运行时追加订阅，重启看板后生效")
        return

    def on_tick(code, tick):
        # type: (str, Dict[str, Any]) -> None
        process_market_tick(code, tick, engine, state, db_path)

    def run():
        # type: () -> None
        try:
            result = add_subscriptions(codes, on_tick)
            added = sorted((result.get("added") or {}).keys())
            failed = result.get("failed") or {}
            if added:
                state.set_status("running", "已追加实时订阅：{}".format(", ".join(added[:6])))
            elif failed:
                state.set_status("running", "新增观察池股票已保存，但实时订阅失败：{}".format("; ".join(sorted(failed.keys()))))
        except Exception as exc:
            state.set_status("running", "新增观察池股票已保存，但实时订阅失败：{}".format(exc))

    thread = threading.Thread(target=run)
    thread.daemon = True
    thread.start()


def process_market_tick(code, tick, engine, state, db_path):
    # type: (str, Dict[str, Any], EventEngine, DashboardState, Union[str, Path]) -> None
    normalized_code = str(code).strip().upper()
    stock = state.get_stock(normalized_code)
    if not stock:
        return

    state.update_quote(stock, tick)
    events = engine.process_tick(stock, tick)
    stored_events = []  # type: List[Dict[str, Any]]
    for event in events:
        try:
            event["id"] = insert_event(db_path, event)
        except Exception as exc:
            event["storage_error"] = str(exc)
        stored_events.append(event)
    state.add_events(stored_events)


def list_candidates_for_dashboard(state, include_restricted=False):
    # type: (DashboardState, bool) -> List[Dict[str, Any]]
    candidates = list_latest_candidates(state.db_path, limit=30)
    watch_codes = set(normalize_code(stock.get("code")) for stock in state.stocks_copy())
    profile = load_risk_profile(state.risk_profile_path)
    visible = []
    for item in candidates:
        code = normalize_code(item.get("code"))
        item["reason_tags"] = build_candidate_reason_tags(item)
        item["in_watchlist"] = code in watch_codes
        item["market_access"] = market_access_for_code(code, profile, 0)
        if item["in_watchlist"] and not item.get("decision"):
            item["decision"] = {
                "decision": "accepted",
                "notes": "already_in_watchlist",
                "decided_at": "",
            }
        if include_restricted or not (item.get("market_access") or {}).get("restricted"):
            visible.append(item)
    return visible


def build_candidate_reason_tags(item):
    # type: (Dict[str, Any]) -> List[Dict[str, str]]
    reasons = item.get("reasons") or []
    if not isinstance(reasons, list):
        reasons = []
    text = "；".join(str(reason) for reason in reasons)
    tags = []  # type: List[Dict[str, str]]

    def add(key, label):
        # type: (str, str) -> None
        if not any(tag.get("key") == key for tag in tags):
            tags.append({"key": key, "label": label})

    if "均线" in text or "趋势" in text:
        add("trend", "趋势")
    if "强势" in text or normalize_number_or_zero(item.get("pct_20d")) >= 8:
        add("strength", "强势")
    if "成交额" in text or "流动性" in text:
        add("liquidity", "量能")
    if "波动可控" in text:
        add("volatility", "低波动")
    if "风险" in text or "波动偏大" in text or "趋势偏弱" in text:
        add("risk", "风险")
    if "过热" in text:
        add("heat", "热度")

    return tags


def candidate_payload_for_dashboard(state):
    # type: (DashboardState) -> Dict[str, Any]
    raw_candidates = list_candidates_for_dashboard(state, include_restricted=True)
    candidates = [item for item in raw_candidates if not (item.get("market_access") or {}).get("restricted")]
    profile = load_risk_profile(state.risk_profile_path)
    filtered_count = len(raw_candidates) - len(candidates)
    return {
        "candidates": candidates,
        "metadata": build_candidate_metadata(state, candidates, filtered_count, profile),
    }


def build_candidate_metadata(state, candidates, filtered_count=0, profile=None):
    # type: (DashboardState, List[Dict[str, Any]], int, Any) -> Dict[str, Any]
    runs = list_recent_analysis_runs(state.db_path, limit=1)
    latest_run = runs[0] if runs else {}
    run_id = int((candidates[0].get("run_id") if candidates else latest_run.get("id")) or 0)
    run_matches = int(latest_run.get("id") or 0) == run_id if latest_run else False

    generated_at = ""
    if run_matches:
        generated_at = str(latest_run.get("candidates_created_at") or "").strip()
    if not generated_at and candidates:
        generated_at = str(candidates[0].get("created_at") or "").strip()

    today = china_now_iso()[:10]
    generated_date = date_prefix_from_text(generated_at)
    if not generated_at:
        freshness_status = "unknown"
        freshness_label = "无候选生成时间"
    elif generated_date == today:
        freshness_status = "fresh"
        freshness_label = "今日候选"
    else:
        freshness_status = "stale"
        freshness_label = "候选可能过期"

    pending_count = 0
    accepted_count = 0
    rejected_count = 0
    in_watchlist_count = 0
    for item in candidates:
        decision = item.get("decision") or {}
        decision_value = str(decision.get("decision") or "").lower()
        if item.get("in_watchlist"):
            in_watchlist_count += 1
            accepted_count += 1
        elif decision_value == "accepted":
            accepted_count += 1
        elif decision_value == "rejected":
            rejected_count += 1
        else:
            pending_count += 1

    total_candidates = int((latest_run.get("candidate_count") if run_matches else 0) or len(candidates))
    return {
        "run_id": run_id,
        "run_at": latest_run.get("run_at") if run_matches else "",
        "generated_at": generated_at,
        "generated_date": generated_date,
        "freshness_status": freshness_status,
        "freshness_label": freshness_label,
        "time_zone_label": CHINA_TIME_LABEL,
        "universe": latest_run.get("universe") if run_matches else "",
        "stock_count": latest_run.get("stock_count") if run_matches else 0,
        "bars_count": latest_run.get("bars_count") if run_matches else 0,
        "candidate_count": total_candidates,
        "visible_candidates": len(candidates),
        "pending_count": pending_count,
        "accepted_count": accepted_count,
        "rejected_count": rejected_count,
        "in_watchlist_count": in_watchlist_count,
        "holding_plan_core_limit": HOLDING_PLAN_CORE_LIMIT,
        "holding_plan_max_items": HOLDING_PLAN_MAX_ITEMS,
        "holding_plan_policy": "最新候选会自动参与今日持仓计划排序；跟踪样本只是本地记录。推荐持仓是每日小组合，最多 8 行；持仓计划总复核最多 15 行。",
        "market_access": market_access_filter_summary(profile or {}, filtered_count),
    }


def date_prefix_from_text(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = "".join(ch for ch in text[:8] if ch.isdigit())
    if len(digits) == 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return ""


def date_prefix_anywhere(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    direct = date_prefix_from_text(text)
    if direct:
        return direct
    for index in range(0, max(0, len(text) - 9)):
        chunk = text[index:index + 10]
        if len(chunk) == 10 and chunk[4] == "-" and chunk[7] == "-":
            year, month, day = chunk[:4], chunk[5:7], chunk[8:10]
            if year.isdigit() and month.isdigit() and day.isdigit():
                return chunk
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 8:
        return "{}-{}-{}".format(digits[:4], digits[4:6], digits[6:8])
    return ""


def activity_archive_date_from_snapshot(snapshot, path=None):
    # type: (Any, Any) -> str
    if not isinstance(snapshot, dict):
        snapshot = {}
    candidates = []
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(snapshot.get(key))
    metadata = snapshot.get("metadata") if isinstance(snapshot.get("metadata"), dict) else {}
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(metadata.get(key))
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    for key in ("snapshot_date", "trading_date", "date", "timestamp", "generated_at", "created_at"):
        candidates.append(summary.get(key))
    if path:
        candidates.append(Path(path).stem)
    for value in candidates:
        date_text = date_prefix_anywhere(value)
        if date_text:
            return date_text
    return ""


def collect_activity_archive_dates(directory, current_path=None):
    # type: (Path, Any) -> List[str]
    target_dir = Path(directory)
    if not target_dir.exists() or not target_dir.is_dir():
        return []
    current = str(Path(current_path).resolve()).lower() if current_path else ""
    dates = set()
    for path in target_dir.glob("*.yaml"):
        if not path.is_file():
            continue
        if current and str(path.resolve()).lower() == current:
            continue
        try:
            with path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except Exception:
            data = {}
        date_text = activity_archive_date_from_snapshot(data if isinstance(data, dict) else {}, path)
        if date_text:
            dates.add(date_text)
    return sorted(dates)


def calendar_status_for_date(state, date_text):
    # type: (DashboardState, str) -> Dict[str, Any]
    try:
        return check_trading_day(date_text, Path(state.trading_calendar_path))
    except Exception as exc:
        return {
            "date": date_text,
            "is_trading_day": False,
            "status": "calendar_error",
            "reason_code": "calendar_error",
            "reason": str(exc),
            "calendar_path": str(state.trading_calendar_path),
            "time_zone": CHINA_TIME_ZONE,
            "time_zone_label": CHINA_TIME_LABEL,
            "generated_at": china_now_iso(),
        }


def next_trading_calendar_status(state, start_date):
    # type: (DashboardState, str) -> Dict[str, Any]
    try:
        base = datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        base = datetime.now(CHINA_TZ)
    fallback = None
    for offset in range(1, 31):
        date_text = (base + timedelta(days=offset)).strftime("%Y-%m-%d")
        status = calendar_status_for_date(state, date_text)
        fallback = status
        if status.get("is_trading_day"):
            return status
    if fallback:
        return fallback
    return calendar_status_for_date(state, start_date)


def previous_trading_calendar_status(state, start_date):
    # type: (DashboardState, str) -> Dict[str, Any]
    try:
        base = datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        base = datetime.now(CHINA_TZ)
    fallback = None
    for offset in range(0, 31):
        date_text = (base - timedelta(days=offset)).strftime("%Y-%m-%d")
        status = calendar_status_for_date(state, date_text)
        fallback = status
        if status.get("is_trading_day"):
            return status
    if fallback:
        return fallback
    return calendar_status_for_date(state, start_date)


def latest_completed_trading_calendar_status(state, now=None):
    # type: (DashboardState, Any) -> Dict[str, Any]
    now = now or datetime.now(CHINA_TZ)
    today = now.strftime("%Y-%m-%d")
    today_status = calendar_status_for_date(state, today)
    cutoff_minutes = POSTMARKET_REVIEW_CUTOFF_HOUR * 60 + POSTMARKET_REVIEW_CUTOFF_MINUTE
    now_minutes = now.hour * 60 + now.minute
    after_close = now_minutes >= cutoff_minutes
    if bool(today_status.get("is_trading_day")) and after_close:
        result = dict(today_status)
        result["postmarket_target_source"] = "current_trading_day_after_close"
        result["postmarket_after_close"] = True
        return result
    previous_start = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    result = dict(previous_trading_calendar_status(state, previous_start))
    result["postmarket_target_source"] = "previous_completed_trading_day"
    result["postmarket_after_close"] = bool(after_close)
    return result


def postmarket_learning_due_for_date(target_date, now=None):
    # type: (str, Any) -> bool
    if not target_date:
        return False
    now = now or datetime.now(CHINA_TZ)
    today = now.strftime("%Y-%m-%d")
    if target_date < today:
        return True
    if target_date > today:
        return False
    cutoff_minutes = POSTMARKET_LEARNING_READY_HOUR * 60 + POSTMARKET_LEARNING_READY_MINUTE
    now_minutes = now.hour * 60 + now.minute
    return now_minutes >= cutoff_minutes


def postmarket_learning_due_status(target_date, now=None):
    # type: (str, Any) -> str
    if not target_date:
        return "no_target"
    now = now or datetime.now(CHINA_TZ)
    today = now.strftime("%Y-%m-%d")
    if target_date > today:
        return "not_due_future_trading_date"
    if target_date == today and not postmarket_learning_due_for_date(target_date, now):
        return "not_due_before_postmarket_window"
    return "due"


def trading_memory_archive_target_date(state):
    # type: (DashboardState) -> str
    target = latest_completed_trading_calendar_status(state)
    return str(target.get("date") or china_now_iso()[:10])


def build_premarket_target_context(state, current_calendar=None):
    # type: (DashboardState, Dict[str, Any]) -> Dict[str, Any]
    now = datetime.now(CHINA_TZ)
    today = now.strftime("%Y-%m-%d")
    current_calendar = current_calendar or calendar_status_for_date(state, today)
    cutoff_minutes = PREMARKET_NEXT_DAY_CUTOFF_HOUR * 60 + PREMARKET_NEXT_DAY_CUTOFF_MINUTE
    now_minutes = now.hour * 60 + now.minute
    after_cutoff = now_minutes >= cutoff_minutes
    use_next_trading_day = after_cutoff or not bool(current_calendar.get("is_trading_day"))
    if use_next_trading_day:
        target_calendar = next_trading_calendar_status(state, today)
        phase = "next_trading_day"
    else:
        target_calendar = current_calendar
        phase = "current_trading_day"
    target_date = str(target_calendar.get("date") or today)
    return {
        "current_china_date": today,
        "target_premarket_date": target_date,
        "after_market_cutoff": after_cutoff,
        "cutoff_time": "{:02d}:{:02d}".format(
            PREMARKET_NEXT_DAY_CUTOFF_HOUR,
            PREMARKET_NEXT_DAY_CUTOFF_MINUTE,
        ),
        "phase": phase,
        "is_target_today": target_date == today,
        "current_calendar": current_calendar,
        "target_calendar": target_calendar,
    }


def build_frozen_holding_plan_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    target_context = build_premarket_target_context(state)
    target_date = str(target_context.get("target_premarket_date") or china_now_iso()[:10])
    plan_path = DEFAULT_HOLDING_PLAN_REPORT_DIR / "{}.json".format(target_date)
    draft_plan_path = DEFAULT_HOLDING_PLAN_REPORT_DIR / "{}.draft.json".format(target_date)
    latest = latest_holding_plan_snapshot_metadata(DEFAULT_HOLDING_PLAN_REPORT_DIR)
    blocker_report = load_cross_evidence_blocker_report(DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT)
    blocker_by_code = cross_evidence_blocker_rows_by_code(blocker_report)
    base = {
        "target_date": target_date,
        "phase": target_context.get("phase") or "",
        "time_zone_label": CHINA_TIME_LABEL,
        "path": str(plan_path),
        "available": False,
        "official_manual_reference": False,
        "ai_status": "missing",
        "decision_status": "missing",
        "label": "尚未生成盘前冻结计划",
        "message": "当前实时持仓计划只是本地多因素草稿；正式人工参考应来自盘前冻结并 AI 复核通过的快照。",
        "latest_available_date": latest.get("trading_date") or "",
        "latest_available_path": latest.get("path") or "",
        "holdings_snapshot_context": {},
        "holding_snapshot_quality_package_current": False,
        "holding_snapshot_available": False,
        "holding_snapshot_valid": False,
        "holding_snapshot_quality": "",
        "holding_snapshot_status": "",
        "holding_snapshot_message": "",
        "preview_items": [],
    }
    if not plan_path.exists() or not plan_path.is_file():
        return base
    try:
        snapshot = json.loads(plan_path.read_text(encoding="utf-8"))
    except Exception as exc:
        base.update(
            {
                "available": False,
                "decision_status": "read_error",
                "label": "盘前冻结计划读取失败",
                "message": "已找到快照文件，但读取失败：{}".format(exc),
            }
        )
        return base
    selected_plan_path = plan_path
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    items = snapshot.get("items") if isinstance(snapshot.get("items"), list) else []
    ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
    ai_quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    ai_quality_checks = ai_quality_gate.get("checks") if isinstance(ai_quality_gate.get("checks"), dict) else {}
    ai_quality_current = ai_review_quality_gate_is_current(ai_review)
    holdings_snapshot_context = build_holdings_snapshot_context(summary, snapshot.get("holdings_snapshot_context"))
    holdings_quality_current = holdings_snapshot_context_ok(holdings_snapshot_context)
    holdings_quality_usable = bool(holdings_snapshot_context.get("available"))
    official = bool(snapshot.get("official_manual_reference"))
    official_current = official and ai_quality_current and holdings_quality_current and holdings_quality_usable
    local_reference_fallback = False
    if not official_current and draft_plan_path.exists() and draft_plan_path.is_file():
        try:
            draft_snapshot = json.loads(draft_plan_path.read_text(encoding="utf-8"))
        except Exception:
            draft_snapshot = {}
        draft_ai_review = draft_snapshot.get("ai_review") if isinstance(draft_snapshot.get("ai_review"), dict) else {}
        draft_is_local_reference = bool(
            draft_snapshot.get("local_reference_only")
            or draft_snapshot.get("ai_reviewed_local_reference")
            or draft_snapshot.get("decision_status") == "ai_reviewed_local_reference"
        )
        if draft_is_local_reference and draft_ai_review.get("status") == "ok":
            snapshot = draft_snapshot
            selected_plan_path = draft_plan_path
            local_reference_fallback = True
            summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
            items = snapshot.get("items") if isinstance(snapshot.get("items"), list) else []
            ai_review = snapshot.get("ai_review") if isinstance(snapshot.get("ai_review"), dict) else {}
            ai_quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
            ai_quality_checks = ai_quality_gate.get("checks") if isinstance(ai_quality_gate.get("checks"), dict) else {}
            ai_quality_current = ai_review_quality_gate_is_current(ai_review)
            holdings_snapshot_context = build_holdings_snapshot_context(summary, snapshot.get("holdings_snapshot_context"))
            holdings_quality_current = holdings_snapshot_context_ok(holdings_snapshot_context)
            holdings_quality_usable = bool(holdings_snapshot_context.get("available"))
            official = bool(snapshot.get("official_manual_reference"))
            official_current = False
    status_label = snapshot.get("decision_status_label") or snapshot.get("decision_status") or ""
    if official and not holdings_quality_current:
        label = "冻结计划已过期：缺持仓快照质量包"
        message = "该计划曾经 AI 复核，但缺少最新持仓快照质量包（{}）；不能作为当日持仓/现金/可卖约束依据。".format(
            holdings_snapshot_context.get("quality") or "--"
        )
    elif official and not holdings_quality_usable:
        label = "冻结计划已过期：持仓快照不可用"
        message = "该计划曾经 AI 复核，但持仓快照质量={}、valid={}；现金、可卖数量、成本变化和推断活动只能算证据缺口。".format(
            holdings_snapshot_context.get("quality") or "--",
            holdings_snapshot_context.get("valid"),
        )
    elif official:
        label = "正式盘前计划已冻结"
        message = "该计划已通过 AI 复核，可作为当天人工参考；实时行情只用于观察触发和盘后复盘。"
    else:
        label = "盘前计划已冻结但未正式"
        message = snapshot.get("official_reference_policy") or "快照存在，但未通过 AI 复核；只能作为本地草稿和证据包。"
    if local_reference_fallback:
        label = "AI本地固定参考已生成（非正式）"
        message = "该计划来自 .draft AI 本地参考，可用于今日开盘前基础闭环；同日持仓/现金/可卖质量通过前，不能当正式账户计划。"
    preview_items = []
    for item in items[:8]:
        if not isinstance(item, dict):
            continue
        compact_item = compact_frozen_holding_plan_item(item)
        blocker = compact_cross_evidence_blocker_row(blocker_by_code.get(normalize_code(item.get("code"))))
        if blocker:
            compact_item["cross_evidence_blocker"] = blocker
        preview_items.append(compact_item)

    return {
        "target_date": target_date,
        "phase": target_context.get("phase") or "",
        "time_zone_label": CHINA_TIME_LABEL,
        "path": str(selected_plan_path),
        "official_path": str(plan_path),
        "local_reference_path": str(draft_plan_path),
        "available": True,
        "official_manual_reference": official_current,
        "fixed_reference_available": bool(official_current or local_reference_fallback),
        "fixed_reference_mode": "official" if official_current else ("local_reference" if local_reference_fallback else "unusable"),
        "local_reference_fallback": local_reference_fallback,
        "raw_official_manual_reference": official,
        "raw_ai_official_manual_reference": official and ai_quality_current,
        "ai_status": ai_review.get("status") or "unknown",
        "ai_quality_gate_current": ai_quality_current,
        "holdings_snapshot_context": holdings_snapshot_context,
        "holding_snapshot_quality_package_current": holdings_quality_current,
        "holding_snapshot_available": holdings_quality_usable,
        "holding_snapshot_valid": bool(holdings_snapshot_context.get("valid")),
        "holding_snapshot_quality": holdings_snapshot_context.get("quality") or "",
        "holding_snapshot_status": holdings_snapshot_context.get("status") or "",
        "holding_snapshot_message": holdings_snapshot_context.get("message") or "",
        "holding_snapshot_missing_quality_contract": bool(holdings_snapshot_context.get("missing_quality_contract")),
        "holding_snapshot_invalid_empty_snapshot": bool(holdings_snapshot_context.get("invalid_empty_snapshot")),
        "ai_quality_gate_specific_extra_context": bool(
            ((ai_review.get("quality_gate") or {}).get("checks") or {}).get("specific_extra_context_check_named")
        ),
        "ai_quality_gate_matched_extra_context_checks": (ai_review.get("quality_gate") or {}).get("matched_extra_context_checks") or [],
        "ai_quality_gate_extra_context_check_count": ai_review_extra_context_check_count(ai_review),
        "ai_quality_gate_extra_context_check_min_required": ai_review_extra_context_check_min_required(ai_review),
        "ai_quality_gate_review_protocol_version": ai_quality_gate.get("protocol_version") or ai_review.get("review_protocol_version") or "",
        "ai_quality_gate_structured_context_expansion": bool(
            ai_quality_checks.get("structured_context_expansion_min_met")
            and ai_quality_checks.get("structured_context_expansion_fields_present")
        ),
        "ai_quality_gate_structured_context_expansion_count": ai_review_structured_context_expansion_count(ai_review),
        "ai_quality_gate_structured_context_expansion_min_required": ai_review_structured_context_expansion_min_required(ai_review),
        "decision_status": snapshot.get("decision_status") or "",
        "decision_status_label": status_label,
        "label": label,
        "message": message,
        "generated_at": snapshot.get("generated_at") or "",
        "source_generated_at": snapshot.get("source_generated_at") or "",
        "premarket_report_available": bool(snapshot.get("premarket_report_available")),
        "premarket_report_path": snapshot.get("premarket_report_path") or "",
        "item_count": len(items),
        "core_count": len([item for item in items if isinstance(item, dict) and item.get("plan_core")]),
        "scenario_count": sum(frozen_item_scenario_count(item) for item in items if isinstance(item, dict)),
        "activity_snapshot_available": bool(summary.get("activity_snapshot_available")),
        "activity_snapshot_code_count": summary.get("activity_snapshot_code_count") or 0,
        "activity_archive_snapshot_count": summary.get("activity_archive_snapshot_count") or 0,
        "activity_evidence_status": summary.get("activity_evidence_status") or summary.get("activity_evidence", {}).get("status") if isinstance(summary.get("activity_evidence"), dict) else summary.get("activity_evidence_status") or "",
        "activity_evidence_label": summary.get("activity_evidence_label") or "",
        "activity_evidence_message": summary.get("activity_evidence_message") or "",
        "activity_snapshot_date": summary.get("activity_snapshot_date") or "",
        "activity_latest_archive_date": summary.get("activity_latest_archive_date") or "",
        "objective_evidence_contract": snapshot.get("objective_evidence_contract") if isinstance(snapshot.get("objective_evidence_contract"), dict) else {},
        "preview_items": preview_items,
        "cross_evidence_blocker_report_available": bool(blocker_report.get("available")),
        "cross_evidence_blocker_rows_with_unresolved": int(normalize_number_or_zero((blocker_report.get("summary") or {}).get("rows_with_unresolved"))) if isinstance(blocker_report.get("summary"), dict) else 0,
        "cross_evidence_blocker_activity_rows": int(normalize_number_or_zero((blocker_report.get("summary") or {}).get("activity_blocker_rows"))) if isinstance(blocker_report.get("summary"), dict) else 0,
        "cross_evidence_blocker_learning_rows": int(normalize_number_or_zero((blocker_report.get("summary") or {}).get("learning_blocker_rows"))) if isinstance(blocker_report.get("summary"), dict) else 0,
        "official_reference_policy": snapshot.get("official_reference_policy") or "",
        "latest_available_date": latest.get("trading_date") or target_date,
        "latest_available_path": latest.get("path") or str(plan_path),
    }


def ai_review_quality_gate_is_current(ai_review):
    # type: (Any) -> bool
    if not isinstance(ai_review, dict):
        return False
    if str(ai_review.get("status") or "") != "ok":
        return False
    gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    checks = gate.get("checks") if isinstance(gate.get("checks"), dict) else {}
    protocol_version = gate.get("protocol_version") or ai_review.get("review_protocol_version")
    min_required = ai_review_extra_context_check_min_required(ai_review)
    matched_count = ai_review_extra_context_check_count(ai_review)
    min_met = checks.get("specific_extra_context_check_min_met")
    if min_met is None:
        min_met = matched_count >= min_required
    structured_min_required = ai_review_structured_context_expansion_min_required(ai_review)
    structured_count = ai_review_structured_context_expansion_count(ai_review)
    structured_min_met = checks.get("structured_context_expansion_min_met")
    if structured_min_met is None:
        structured_min_met = structured_count >= structured_min_required
    return bool(
        gate.get("passed") is True
        and protocol_version == REVIEW_PROTOCOL_VERSION
        and checks.get("specific_extra_context_check_named") is True
        and min_met is True
        and structured_min_met is True
        and checks.get("structured_context_expansion_fields_present") is True
    )


def ai_review_extra_context_check_count(ai_review):
    # type: (Any) -> int
    if not isinstance(ai_review, dict):
        return 0
    gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    value = gate.get("extra_context_check_count")
    try:
        return int(float(value))
    except (TypeError, ValueError):
        pass
    matched = gate.get("matched_extra_context_checks") if isinstance(gate.get("matched_extra_context_checks"), list) else []
    return len(matched)


def ai_review_extra_context_check_min_required(ai_review):
    # type: (Any) -> int
    if not isinstance(ai_review, dict):
        return MIN_EXTRA_CONTEXT_CHECK_CATEGORIES
    gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    value = gate.get("extra_context_check_min_required")
    try:
        return max(MIN_EXTRA_CONTEXT_CHECK_CATEGORIES, int(float(value)))
    except (TypeError, ValueError):
        return MIN_EXTRA_CONTEXT_CHECK_CATEGORIES


def ai_review_structured_context_expansion_count(ai_review):
    # type: (Any) -> int
    if not isinstance(ai_review, dict):
        return 0
    gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    value = gate.get("structured_context_expansion_count")
    try:
        return int(float(value))
    except (TypeError, ValueError):
        pass
    items = gate.get("structured_context_expansion_items") if isinstance(gate.get("structured_context_expansion_items"), list) else []
    return len(items)


def ai_review_structured_context_expansion_min_required(ai_review):
    # type: (Any) -> int
    if not isinstance(ai_review, dict):
        return 2
    gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    value = gate.get("structured_context_expansion_min_required")
    try:
        return max(2, int(float(value)))
    except (TypeError, ValueError):
        return 2


def compact_frozen_holding_plan_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
    evidence = item.get("decision_evidence") if isinstance(item.get("decision_evidence"), dict) else {}
    return {
        "code": item.get("code") or "",
        "name": item.get("name") or item.get("code") or "",
        "plan_rank": item.get("plan_rank"),
        "plan_core": bool(item.get("plan_core")),
        "plan_source_label": item.get("plan_source_label") or "",
        "plan_reason": item.get("plan_reason") or "",
        "primary_action": scenario.get("primary_action") or "",
        "scenario_count": len(scenario.get("scenarios") or []),
        "buy_price": item.get("planned_buy_price"),
        "buy_shares": item.get("buy_shares"),
        "buy_value": item.get("planned_buy_value"),
        "profit_price": item.get("planned_sell_price"),
        "profit_shares": item.get("sell_shares"),
        "risk_price": item.get("planned_risk_price"),
        "risk_shares": item.get("risk_shares"),
        "position": item.get("position"),
        "available_position": item.get("available_position"),
        "sellable_position": item.get("sellable_position"),
        "evidence_score": evidence.get("score"),
        "evidence_confidence": evidence.get("confidence") or "",
        "cross_evidence_summary": evidence.get("cross_evidence_summary") or "",
        "evidence_priority_status": item.get("evidence_priority_status") or "",
    }


def frozen_item_scenario_count(item):
    # type: (Dict[str, Any]) -> int
    scenario = item.get("scenario_plan") if isinstance(item.get("scenario_plan"), dict) else {}
    scenarios = scenario.get("scenarios") if isinstance(scenario.get("scenarios"), list) else []
    return len(scenarios)


def latest_holding_plan_snapshot_metadata(directory):
    # type: (Path) -> Dict[str, Any]
    if not directory.exists() or not directory.is_dir():
        return {}
    candidates = sorted(directory.glob("*.json"), key=lambda item: item.name, reverse=True)
    for path in candidates:
        stem = path.stem
        if len(stem) == 10 and stem[4] == "-" and stem[7] == "-":
            return {"trading_date": stem, "path": str(path)}
    return {}


def latest_holding_plan_snapshot_metadata_on_or_before(directory, max_date):
    # type: (Path, str) -> Dict[str, Any]
    if not directory.exists() or not directory.is_dir():
        return {}
    max_date = str(max_date or "")
    candidates = sorted(directory.glob("*.json"), key=lambda item: item.name, reverse=True)
    for path in candidates:
        stem = path.stem
        if len(stem) == 10 and stem[4] == "-" and stem[7] == "-" and (not max_date or stem <= max_date):
            return {"trading_date": stem, "path": str(path)}
    return {}


def build_postmarket_target_context(state, payload=None):
    # type: (DashboardState, Any) -> Dict[str, Any]
    payload = payload if isinstance(payload, dict) else {}
    requested = date_prefix_from_text(payload.get("trading_date") or payload.get("date"))
    today = china_now_iso()[:10]
    latest = latest_holding_plan_snapshot_metadata_on_or_before(DEFAULT_HOLDING_PLAN_REPORT_DIR, today)
    completed = latest_completed_trading_calendar_status(state)
    if requested:
        trading_date = requested
        source = "payload"
    else:
        trading_date = str(completed.get("date") or latest.get("trading_date") or today)
        source = str(completed.get("postmarket_target_source") or "latest_completed_trading_day")
    learning_due = postmarket_learning_due_for_date(trading_date)
    return {
        "current_china_date": today,
        "target_postmarket_date": trading_date,
        "source": source,
        "latest_frozen_holding_plan_date": latest.get("trading_date") or "",
        "latest_frozen_holding_plan_path": latest.get("path") or "",
        "target_calendar": calendar_status_for_date(state, trading_date),
        "latest_completed_trading_day": completed.get("date") or "",
        "postmarket_after_close": bool(completed.get("postmarket_after_close")),
        "postmarket_learning_due": bool(learning_due),
        "postmarket_learning_due_status": postmarket_learning_due_status(trading_date),
        "postmarket_learning_ready_after": "{:02d}:{:02d}".format(POSTMARKET_LEARNING_READY_HOUR, POSTMARKET_LEARNING_READY_MINUTE),
        "time_zone_label": CHINA_TIME_LABEL,
    }


def build_latest_official_plan_postmarket_context(state):
    # type: (DashboardState) -> Dict[str, Any]
    today = china_now_iso()[:10]
    latest = latest_holding_plan_snapshot_metadata_on_or_before(DEFAULT_HOLDING_PLAN_REPORT_DIR, today)
    latest_date = str(latest.get("trading_date") or "")
    if not latest_date:
        return {}
    target = build_postmarket_target_context(state, {"trading_date": latest_date})
    target["source"] = "latest_frozen_holding_plan"
    target["source_label"] = "当前正式计划目标日"
    report_status = load_postmarket_review_report_status(target)
    blocker = postmarket_review_report_rerun_blocker(report_status)
    return {
        "target_postmarket_date": latest_date,
        "postmarket_target": target,
        "postmarket_learning_due": bool(target.get("postmarket_learning_due")),
        "postmarket_learning_due_status": str(target.get("postmarket_learning_due_status") or ""),
        "postmarket_learning_ready_after": str(target.get("postmarket_learning_ready_after") or ""),
        "report_status": report_status,
        "existing_report": bool(report_status.get("exists")),
        "existing_official_review": bool(report_status.get("official_review")),
        "ai_status": str(report_status.get("ai_status") or "missing"),
        "rerun_blocked": bool(blocker.get("blocked")),
        "rerun_blocking_reason": str(blocker.get("reason") or ""),
        "message": build_latest_official_plan_postmarket_message(latest_date, target, report_status, blocker),
        "time_zone_label": CHINA_TIME_LABEL,
    }


def build_latest_official_plan_postmarket_message(target_date, target, report_status, blocker):
    # type: (str, Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> str
    ready_after = str(target.get("postmarket_learning_ready_after") or "{:02d}:{:02d}".format(POSTMARKET_LEARNING_READY_HOUR, POSTMARKET_LEARNING_READY_MINUTE))
    due_status = str(target.get("postmarket_learning_due_status") or "")
    if bool(report_status.get("official_review")):
        return "当前正式计划目标日 {} 已有正式盘后学习样本。".format(target_date)
    if not bool(target.get("postmarket_learning_due")):
        return "当前正式计划目标日 {} 尚未到盘后学习窗口；{} {} 后才能写正式学习记忆。".format(target_date, ready_after, CHINA_TIME_LABEL)
    if bool(blocker.get("blocked")):
        return str(blocker.get("message") or "当前正式计划目标日已有非正式草稿阻断，需要补齐证据后再复核。")
    if bool(report_status.get("exists")):
        return "当前正式计划目标日 {} 已有盘后草稿，AI={}，尚未成为正式学习样本。".format(target_date, report_status.get("ai_status") or "missing")
    if due_status == "due":
        return "当前正式计划目标日 {} 已到盘后学习窗口，可按严格 AI/写记忆流程生成正式复盘。".format(target_date)
    return "当前正式计划目标日 {} 盘后学习状态：{}。".format(target_date, due_status or "--")


def build_premarket_brief_payload(state, target_date=""):
    # type: (DashboardState, str) -> Dict[str, Any]
    today = china_now_iso()[:10]
    target_date = target_date or today
    brief = get_latest_premarket_brief(state.db_path, target_date) or {}
    brief_date = date_prefix_from_text(brief.get("brief_date"))
    generated_date = date_prefix_from_text(brief.get("generated_at"))

    if not brief.get("id"):
        freshness_status = "unknown"
        freshness_label = "暂无盘前简报"
    elif brief_date == target_date or generated_date == target_date:
        freshness_status = "fresh"
        freshness_label = "今日盘前"
    else:
        freshness_status = "stale"
        freshness_label = "盘前可能过期"

    brief["freshness_status"] = freshness_status
    brief["freshness_label"] = freshness_label
    brief["time_zone_label"] = CHINA_TIME_LABEL
    brief["generated_date"] = generated_date
    brief["current_china_date"] = today
    brief["target_premarket_date"] = target_date
    ai_review = brief.get("ai_review") if isinstance(brief.get("ai_review"), dict) else {}
    ai_quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    ai_quality_checks = ai_quality_gate.get("checks") if isinstance(ai_quality_gate.get("checks"), dict) else {}
    brief["ai_status"] = ai_review.get("status") or "missing"
    raw_official = bool(brief.get("official_brief"))
    quality_current = ai_review_quality_gate_is_current(ai_review)
    brief["raw_official_brief"] = raw_official
    brief["official_brief"] = raw_official and quality_current
    brief["ai_quality_gate_current"] = quality_current
    brief["ai_quality_gate_specific_extra_context"] = bool(
        ((ai_review.get("quality_gate") or {}).get("checks") or {}).get("specific_extra_context_check_named")
    )
    brief["ai_quality_gate_matched_extra_context_checks"] = (ai_review.get("quality_gate") or {}).get("matched_extra_context_checks") or []
    brief["ai_quality_gate_extra_context_check_count"] = ai_review_extra_context_check_count(ai_review)
    brief["ai_quality_gate_extra_context_check_min_required"] = ai_review_extra_context_check_min_required(ai_review)
    brief["ai_quality_gate_review_protocol_version"] = ai_quality_gate.get("protocol_version") or ai_review.get("review_protocol_version") or ""
    brief["ai_quality_gate_structured_context_expansion"] = bool(
        ai_quality_checks.get("structured_context_expansion_min_met")
        and ai_quality_checks.get("structured_context_expansion_fields_present")
    )
    brief["ai_quality_gate_structured_context_expansion_count"] = ai_review_structured_context_expansion_count(ai_review)
    brief["ai_quality_gate_structured_context_expansion_min_required"] = ai_review_structured_context_expansion_min_required(ai_review)
    return brief


def build_preopen_control_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    target_context = build_premarket_target_context(state)
    today = str(target_context.get("current_china_date") or china_now_iso()[:10])
    target_date = str(target_context.get("target_premarket_date") or today)
    preferred_path = DEFAULT_PREOPEN_CONTROL_DIR / "{}-control.json".format(target_date)
    latest_path = DEFAULT_PREOPEN_CONTROL_DIR / "preopen-control-latest.json"
    path = preferred_path if preferred_path.exists() else latest_path
    base = {
        "ok": False,
        "available": False,
        "generated_at": china_now_iso(),
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "target_premarket_date": target_date,
        "current_china_date": today,
        "path": str(preferred_path),
        "latest_path": str(latest_path),
        "overall_status": "missing",
        "overall_label": "预开盘控制未生成",
        "summary": {
            "mode": "not_ready",
            "headline": "预开盘控制报告还没有生成。",
            "manual_reference_available": False,
            "official_account_plan_available": False,
            "blocking_gaps": ["preopen_control_report_missing"],
            "preopen_commands": [
                ".\\run_preopen_control_report.ps1 -Date {}".format(target_date),
            ],
        },
        "cards": [],
        "file": file_info(path, include_tail=False),
        "read_only": True,
        "safety": {
            "calls_ai": False,
            "queries_broker_account": False,
            "broker_action": False,
        },
    }
    if not path.exists() or not path.is_file():
        return base
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        base.update({
            "ok": False,
            "available": False,
            "overall_label": "预开盘控制读取失败",
            "error": str(exc),
        })
        return base
    if not isinstance(data, dict):
        return base
    data = copy.deepcopy(data)
    data["ok"] = True
    data["available"] = True
    data["source_path"] = str(path)
    data["target_premarket_date"] = data.get("trading_date") or target_date
    data["current_china_date"] = today
    data["file"] = file_info(path, include_tail=False)
    data["latest_file"] = file_info(latest_path, include_tail=False)
    data["read_only"] = True
    data.setdefault("safety", {})
    data["safety"].update({
        "calls_ai": False,
        "queries_broker_account": False,
        "broker_action": False,
    })
    return data


def build_premarket_readiness(state):
    # type: (DashboardState) -> Dict[str, Any]
    current_calendar = build_trading_calendar_status(state)
    target_context = build_premarket_target_context(state, current_calendar)
    today = str(target_context.get("current_china_date") or china_now_iso()[:10])
    target_date = str(target_context.get("target_premarket_date") or today)
    target_calendar = target_context.get("target_calendar") or current_calendar
    candidates = candidate_payload_for_dashboard_cached(state)
    candidate_meta = candidates.get("metadata") or {}
    brief = build_premarket_brief_payload(state, target_date)
    frozen_plan = build_frozen_holding_plan_status(state)
    external = build_external_notes_status(state.external_notes_path, state.research_notes_path)
    activity_context = load_decision_activity_context(DEFAULT_TRADING_ACTIVITY_SNAPSHOT)
    research_status = build_goal_research_run_status(state)
    schedule = build_schedule_status_cached(state, research_status.get("pipeline"))

    checks = [
        build_trading_day_readiness_check(target_calendar),
        build_candidate_readiness_check(candidate_meta, target_date),
        build_brief_readiness_check(brief),
        build_holding_plan_readiness_check(frozen_plan),
        build_external_notes_readiness_check(external, target_date),
        build_activity_evidence_readiness_check(activity_context, target_date),
        build_research_readiness_check(research_status, target_date),
        build_schedule_readiness_check(schedule),
    ]

    blocking = [check for check in checks if check.get("critical") and check.get("status") == "missing"]
    warnings = [check for check in checks if check.get("status") != "ready"]
    if blocking:
        overall_status = "missing"
        blocking_keys = set(str(check.get("key") or "") for check in blocking)
        brief_ai_status = str(brief.get("ai_status") or "missing")
        frozen_ai_status = str(frozen_plan.get("ai_status") or "missing")
        frozen_quality = str(frozen_plan.get("holding_snapshot_quality") or "").strip()
        frozen_quality_current = bool(frozen_plan.get("holding_snapshot_quality_package_current"))
        frozen_holding_usable = bool(frozen_plan.get("holding_snapshot_available"))
        frozen_quality_issue = ""
        if frozen_ai_status == "ok" and not frozen_quality_current:
            frozen_quality_issue = "AI 已 ok，但冻结计划缺少持仓快照质量包，属于旧 schema。"
        elif frozen_ai_status == "ok" and not frozen_holding_usable:
            frozen_quality_issue = "AI 已 ok，但持仓快照质量 {} 不可用。".format(frozen_quality or "--")
        if "frozen_holding_plan" in blocking_keys and "brief" in blocking_keys:
            overall_label = "AI盘前门槛缺口"
            message = "盘前简报 AI={}，冻结持仓计划 AI={}；不能把本地草稿当作正式盘前计划。".format(
                brief_ai_status,
                frozen_ai_status,
            )
        elif "frozen_holding_plan" in blocking_keys:
            if frozen_quality_issue:
                overall_label = "冻结计划质量缺口"
                message = "{} 持仓建议仍是本地草稿，需刷新有效持仓快照并重生成正式计划。".format(frozen_quality_issue)
            else:
                overall_label = "AI冻结缺口"
                message = "目标日冻结持仓计划尚未通过 AI 复核（AI={}）；持仓建议仍是本地草稿。".format(frozen_ai_status)
        elif "brief" in blocking_keys:
            overall_label = "AI简报缺口"
            message = "盘前简报缺失或尚未通过 AI 复核（AI={}）；正式盘前信息不可用。".format(brief_ai_status)
        else:
            overall_label = "盘前准备有缺口"
            message = "候选清单、盘前简报或研究数据还没有准备完整。"
    elif warnings:
        overall_status = "warning"
        overall_label, message = summarize_premarket_warning(checks, target_date, today)
    else:
        overall_status = "ready"
        overall_label = "盘前准备就绪"
        message = "今日候选、盘前简报、外部线索、研究数据和定时状态都已准备。"

    return {
        "generated_at": china_now_iso(),
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "current_china_date": today,
        "target_premarket_date": target_date,
        "premarket_target": target_context,
        "overall_status": overall_status,
        "overall_label": overall_label,
        "message": message,
        "trading_calendar": target_calendar,
        "current_trading_calendar": current_calendar,
        "manual_job": build_premarket_job_status(state),
        "brief": brief,
        "schedule": schedule,
        "activity_evidence": activity_context.get("activity_evidence") or {},
        "frozen_holding_plan": frozen_plan,
        "checks": checks,
    }


def summarize_premarket_warning(checks, target_date, today):
    # type: (List[Dict[str, Any]], str, str) -> Tuple[str, str]
    if target_date != today:
        return (
            "等待下一交易日盘前",
            "当前北京时间已进入盘后口径，目标盘前日期为 {}；等待 08:30 自动任务刷新候选、外部线索和简报。".format(target_date),
        )
    warning_checks = [check for check in checks if check.get("status") != "ready"]
    warning_keys = set(str(check.get("key") or "") for check in warning_checks)
    warning_labels = [str(check.get("label") or check.get("key") or "") for check in warning_checks]
    warning_text = "、".join(label for label in warning_labels if label) or "非关键项"
    if warning_keys and warning_keys.issubset({"external_notes", "activity_evidence"}):
        return (
            "正式盘前计划可用，校准待复核",
            "候选、AI 简报、冻结持仓计划、研究数据和定时任务已准备；仍需复核：{}。其中委托/成交证据是增强校准缺口，不代表没有操作。".format(warning_text),
        )
    return (
        "盘前准备基本可用",
        "核心数据可用，但仍需复核：{}。".format(warning_text),
    )


def build_premarket_job_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    job = state.get_local_job(LOCAL_JOB_PREMARKET)
    if not job:
        job = {
            "status": "idle",
            "label": "未手动运行",
            "message": "可以从页面手动触发一次只读盘前刷新。",
        }
    else:
        log_path = job.get("log_path")
        if log_path:
            job["log"] = file_info(Path(str(log_path)), include_tail=True)
    job["generated_at"] = china_now_iso()
    job["time_zone"] = CHINA_TIME_ZONE
    job["time_zone_label"] = CHINA_TIME_LABEL
    job["read_only"] = True
    job["activity_evidence_note"] = "Optional read-only order/trade activity evidence is refreshed only when collect_activity and confirm_read_account are both true; it writes local evidence files only and cannot trade."
    job["safety_note"] = "刷新本地研究、候选、外部线索、盘前简报和冻结持仓计划；正式盘前流程要求 AI 复核盘前简报与冻结持仓计划两个压缩证据包。AI 仍受环境变量开关控制，不查询账户密码，不交易。"
    return job


def build_preopen_official_job_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    job = state.get_local_job(LOCAL_JOB_PREOPEN_OFFICIAL)
    if not job:
        job = {
            "status": "idle",
            "label": "未手动运行",
            "message": "可以从预开盘控制面板手动触发只读持仓刷新，或在持仓质量通过后刷新正式盘前计划。",
        }
    else:
        log_path = job.get("log_path")
        if log_path:
            job["log"] = file_info(Path(str(log_path)), include_tail=True)

    target_context = build_premarket_target_context(state)
    target_date = str(target_context.get("target_premarket_date") or china_now_iso()[:10])
    control = build_preopen_control_payload(state)
    summary = control.get("summary") if isinstance(control, dict) else {}
    if not isinstance(summary, dict):
        summary = {}
    matrix = summary.get("objective_requirement_matrix")
    if not isinstance(matrix, list) and isinstance(control, dict):
        matrix = control.get("objective_requirement_matrix")
    if not isinstance(matrix, list):
        matrix = []
    actionable_blockers = []  # type: List[Dict[str, Any]]
    for item in matrix:
        if not isinstance(item, dict) or not item.get("blocks_preopen_official"):
            continue
        key = str(item.get("key") or "")
        action = ""
        if key == "current_holdings_cash_sellable":
            action = "refresh_holdings"
        elif key == "preopen_ai_fixed_plan":
            action = "refresh_official_plan"
        actionable_blockers.append({
            "key": key,
            "requirement": item.get("requirement") or "",
            "status": item.get("status") or "missing",
            "evidence": item.get("evidence") or "",
            "next_action": item.get("next_action") or "",
            "dashboard_action": action,
        })
    action_order = {"refresh_holdings": 0, "refresh_official_plan": 1}
    actionable_blockers.sort(key=lambda item: action_order.get(str(item.get("dashboard_action") or ""), 9))

    job["generated_at"] = china_now_iso()
    job["time_zone"] = CHINA_TIME_ZONE
    job["time_zone_label"] = CHINA_TIME_LABEL
    job["target_premarket_date"] = str(control.get("target_premarket_date") or target_date) if isinstance(control, dict) else target_date
    job["read_only"] = True
    job["control_summary"] = {
        "available": bool(control.get("available")) if isinstance(control, dict) else False,
        "mode": summary.get("mode") or "not_ready",
        "official_account_plan_available": bool(summary.get("official_account_plan_available")),
        "manual_reference_available": bool(summary.get("manual_reference_available")),
        "overall_status": control.get("overall_status") if isinstance(control, dict) else "missing",
        "objective_requirement_count": len(matrix),
        "blocks_preopen_official": len([item for item in matrix if isinstance(item, dict) and item.get("blocks_preopen_official")]),
        "blocks_full_goal": len([item for item in matrix if isinstance(item, dict) and item.get("blocks_full_goal")]),
    }
    job["actionable_blockers"] = actionable_blockers
    job["safety_note"] = "该入口只调用受保护的 run_preopen_official_refresh.ps1。只读持仓刷新必须显式确认账户读取；正式计划刷新也会先检查持仓/现金/可用数量质量，未通过时停在 OpenAI 和正式覆盖之前；不读取密码，不下单，不撤单。"
    return job


def handle_preopen_official_job_run(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm")):
        raise ValueError("需要确认后才能运行预开盘正式刷新入口。")

    current = state.get_local_job(LOCAL_JOB_PREOPEN_OFFICIAL)
    if current.get("status") == "running":
        return {
            "ok": True,
            "already_running": True,
            "job": build_preopen_official_job_status(state),
        }

    refresh_holdings = bool(payload.get("refresh_holdings", True))
    confirm_read_account = bool(payload.get("confirm_read_account", False))
    official_refresh = bool(payload.get("official_refresh", False))
    confirm_official_refresh = bool(payload.get("confirm_official_refresh", False))
    if refresh_holdings and not confirm_read_account:
        raise ValueError("只读刷新持仓需要 confirm_read_account=true。")
    if official_refresh and not confirm_official_refresh:
        raise ValueError("刷新正式盘前计划需要 confirm_official_refresh=true。")

    target_context = build_premarket_target_context(state)
    trading_date = str(payload.get("trading_date") or target_context.get("target_premarket_date") or "").strip()
    command = build_preopen_official_job_command(
        state=state,
        trading_date=trading_date,
        refresh_holdings=refresh_holdings,
        confirm_read_account=confirm_read_account,
        official_refresh=official_refresh,
        confirm_official_refresh=confirm_official_refresh,
    )
    log_path = build_preopen_official_job_log_path(official_refresh)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    job = {
        "status": "running",
        "label": "正在刷新正式计划" if official_refresh else "正在只读刷新持仓",
        "message": "预开盘正式刷新入口已启动；请等待日志和控制面板更新。",
        "started_at": china_now_iso(),
        "finished_at": "",
        "return_code": None,
        "refresh_holdings": refresh_holdings,
        "confirm_read_account": confirm_read_account,
        "official_refresh": official_refresh,
        "confirm_official_refresh": confirm_official_refresh,
        "trading_date": trading_date,
        "target_premarket_date": trading_date,
        "premarket_target": target_context,
        "command": display_premarket_job_command(command),
        "log_path": str(log_path),
    }
    state.set_local_job(LOCAL_JOB_PREOPEN_OFFICIAL, job)

    try:
        with log_path.open("ab") as log_file:
            header = "\n=== AShare Copilot preopen official refresh started {} ===\n{}\n".format(
                china_now_iso(),
                display_premarket_job_command(command),
            )
            log_file.write(header.encode("utf-8", errors="replace"))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
    except Exception as exc:
        state.update_local_job(
            LOCAL_JOB_PREOPEN_OFFICIAL,
            {
                "status": "failed",
                "label": "启动失败",
                "message": "预开盘正式刷新入口启动失败：{}".format(exc),
                "finished_at": china_now_iso(),
                "return_code": -1,
            },
        )
        raise ValueError("预开盘正式刷新入口启动失败：{}".format(exc))

    def wait_for_job():
        # type: () -> None
        return_code = process.wait()
        finished_at = china_now_iso()
        if return_code == 0:
            status = "finished"
            label = "正式计划已刷新" if official_refresh else "持仓刷新已完成"
            message = "预开盘控制报告已更新；请复核正式计划状态。" if official_refresh else "只读持仓刷新和预开盘控制检查已完成。"
        elif return_code == 3:
            status = "warning"
            label = "持仓质量未通过"
            message = "脚本已在 OpenAI 调用和正式计划覆盖之前停止；请复核当前持仓/现金/可用数量快照。"
        else:
            status = "failed"
            label = "需要复核"
            message = "预开盘正式刷新入口结束，但返回码为 {}；请查看日志。".format(return_code)
        state.update_local_job(
            LOCAL_JOB_PREOPEN_OFFICIAL,
            {
                "status": status,
                "label": label,
                "message": message,
                "finished_at": finished_at,
                "return_code": return_code,
            },
        )
        try:
            with log_path.open("ab") as log_file:
                footer = "\n=== AShare Copilot preopen official refresh finished {} return_code={} ===\n".format(
                    finished_at,
                    return_code,
                )
                log_file.write(footer.encode("utf-8", errors="replace"))
        except Exception:
            pass

    waiter = threading.Thread(target=wait_for_job)
    waiter.daemon = True
    waiter.start()

    return {
        "ok": True,
        "started": True,
        "job": build_preopen_official_job_status(state),
    }


def build_preopen_official_job_command(state, trading_date="", refresh_holdings=True, confirm_read_account=False, official_refresh=False, confirm_official_refresh=False):
    # type: (DashboardState, str, bool, bool, bool, bool) -> List[str]
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PROJECT_DIR / "run_preopen_official_refresh.ps1"),
        "-OutputDir",
        str(DEFAULT_PREOPEN_CONTROL_DIR),
    ]
    if trading_date:
        command.extend(["-Date", str(trading_date)])
    if refresh_holdings:
        if not confirm_read_account:
            raise ValueError("RefreshHoldings requires confirm_read_account.")
        command.append("-RefreshHoldings")
        command.append("-ConfirmReadAccount")
        command.extend(["-Userdata", str(state.holdings_userdata or DEFAULT_QMT_USERDATA)])
        command.extend(["-AccountIndex", str(state.holdings_account_index or 1)])
        command.extend(["-HoldingsSnapshot", str(state.holdings_snapshot_path or DEFAULT_HOLDINGS_SNAPSHOT)])
    if official_refresh:
        if not confirm_official_refresh:
            raise ValueError("Official refresh requires confirm_official_refresh.")
        command.append("-ConfirmOfficialRefresh")
    return command


def build_preopen_official_job_log_path(official_refresh=False):
    # type: (bool) -> Path
    stamp = china_now_iso().replace("-", "").replace(":", "").replace("+", "-").replace("T", "-")
    prefix = "dashboard-preopen-official" if official_refresh else "dashboard-preopen-holdings"
    return DEFAULT_PREOPEN_LOG_DIR / "{}-{}.log".format(prefix, stamp)


def handle_premarket_job_run(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm")):
        raise ValueError("需要确认后才能运行本地盘前刷新。")

    current = state.get_local_job(LOCAL_JOB_PREMARKET)
    if current.get("status") == "running":
        return {
            "ok": True,
            "already_running": True,
            "job": build_premarket_job_status(state),
        }

    dry_run = bool(payload.get("dry_run"))
    collect_external_news = bool(payload.get("collect_external_news", True))
    collect_activity = bool(payload.get("collect_activity", False))
    confirm_read_account = bool(payload.get("confirm_read_account", False))
    archive_activity = bool(payload.get("archive_activity", False))
    if collect_activity and not confirm_read_account:
        raise ValueError("刷新只读委托/成交证据需要 confirm_read_account=true。")
    require_ai_premarket_brief = bool(payload.get("require_ai_premarket_brief", True))
    require_ai_holding_plan = bool(payload.get("require_ai_holding_plan", True))
    force_run_on_non_trading_day = bool(payload.get("force_run_on_non_trading_day"))

    target_context = build_premarket_target_context(state)
    trading_date = str(payload.get("trading_date") or target_context.get("target_premarket_date") or "").strip()

    command = build_premarket_job_command(
        dry_run=dry_run,
        collect_external_news=collect_external_news,
        collect_activity=collect_activity,
        confirm_read_account=confirm_read_account,
        archive_activity=archive_activity,
        require_ai_premarket_brief=require_ai_premarket_brief,
        require_ai_holding_plan=require_ai_holding_plan,
        force_run_on_non_trading_day=force_run_on_non_trading_day,
        trading_date=trading_date,
    )
    log_path = build_premarket_job_log_path(state, dry_run)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    job = {
        "status": "running",
        "label": "正在运行",
        "message": "本地只读盘前刷新已启动。",
        "started_at": china_now_iso(),
        "finished_at": "",
        "return_code": None,
        "dry_run": dry_run,
        "collect_external_news": collect_external_news,
        "collect_activity": collect_activity,
        "confirm_read_account": confirm_read_account,
        "archive_activity": archive_activity,
        "require_ai_premarket_brief": require_ai_premarket_brief,
        "require_ai_holding_plan": require_ai_holding_plan,
        "force_run_on_non_trading_day": force_run_on_non_trading_day,
        "trading_date": trading_date,
        "target_premarket_date": trading_date,
        "premarket_target": target_context,
        "command": display_premarket_job_command(command),
        "log_path": str(log_path),
    }
    state.set_local_job(LOCAL_JOB_PREMARKET, job)

    try:
        with log_path.open("ab") as log_file:
            header = "\n=== AShare Copilot dashboard premarket job started {} ===\n{}\n".format(
                china_now_iso(),
                display_premarket_job_command(command),
            )
            log_file.write(header.encode("utf-8", errors="replace"))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
    except Exception as exc:
        state.update_local_job(
            LOCAL_JOB_PREMARKET,
            {
                "status": "failed",
                "label": "启动失败",
                "message": "本地盘前刷新启动失败：{}".format(exc),
                "finished_at": china_now_iso(),
                "return_code": -1,
            },
        )
        raise ValueError("本地盘前刷新启动失败：{}".format(exc))

    def wait_for_job():
        # type: () -> None
        return_code = process.wait()
        finished_at = china_now_iso()
        if return_code == 0:
            status = "finished"
            label = "已完成"
            message = "本地盘前刷新已完成，可以刷新候选、盘前简报和研究状态。"
        else:
            status = "failed"
            label = "需复核"
            message = "本地盘前刷新结束，但返回码为 {}；请查看日志。".format(return_code)
        state.update_local_job(
            LOCAL_JOB_PREMARKET,
            {
                "status": status,
                "label": label,
                "message": message,
                "finished_at": finished_at,
                "return_code": return_code,
            },
        )
        try:
            with log_path.open("ab") as log_file:
                footer = "\n=== AShare Copilot dashboard premarket job finished {} return_code={} ===\n".format(
                    finished_at,
                    return_code,
                )
                log_file.write(footer.encode("utf-8", errors="replace"))
        except Exception:
            pass

    waiter = threading.Thread(target=wait_for_job)
    waiter.daemon = True
    waiter.start()

    return {
        "ok": True,
        "started": True,
        "job": build_premarket_job_status(state),
    }


def build_premarket_job_command(dry_run=False, collect_external_news=True, collect_activity=False, confirm_read_account=False, archive_activity=False, require_ai_premarket_brief=True, require_ai_holding_plan=True, force_run_on_non_trading_day=False, trading_date=""):
    # type: (bool, bool, bool, bool, bool, bool, bool, bool, str) -> List[str]
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PROJECT_DIR / "daily_premarket_pipeline.ps1"),
        "-Limit",
        "0",
        "-Days",
        "120",
        "-BatchSize",
        "200",
        "-Top",
        "30",
    ]
    if trading_date:
        command.extend(["-TradingDate", str(trading_date)])
    if collect_external_news:
        command.append("-CollectExternalNews")
        command.extend(["-NewsTimeout", "8"])
    if collect_activity:
        if not confirm_read_account:
            raise ValueError("CollectActivity requires confirm_read_account.")
        command.append("-CollectActivity")
        command.append("-ConfirmReadAccount")
        if archive_activity:
            command.append("-ArchiveActivity")
        command.append("-AutoUserdata")
    if require_ai_premarket_brief and require_ai_holding_plan:
        command.append("-Official")
    elif require_ai_premarket_brief:
        command.append("-AIPremarketBrief")
        command.append("-RequireAIPremarketBrief")
    if require_ai_holding_plan and not (require_ai_premarket_brief and require_ai_holding_plan):
        command.append("-AIHoldingPlan")
        command.append("-RequireAIHoldingPlan")
    if dry_run:
        command.append("-DryRun")
    if force_run_on_non_trading_day:
        command.append("-ForceRunOnNonTradingDay")
    return command


def display_premarket_job_command(command):
    # type: (List[str]) -> str
    parts = []
    for part in command:
        text = str(part)
        if " " in text:
            parts.append('"{}"'.format(text))
        else:
            parts.append(text)
    return " ".join(parts)


def build_premarket_job_log_path(state, dry_run=False):
    # type: (DashboardState, bool) -> Path
    stamp = china_now_iso().replace("-", "").replace(":", "").replace("+", "-").replace("T", "-")
    prefix = "dashboard-premarket-dryrun" if dry_run else "dashboard-premarket"
    return Path(state.pipeline_log_dir) / "{}-{}.log".format(prefix, stamp)


def build_research_expand_job_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    job = state.get_local_job(LOCAL_JOB_RESEARCH_EXPAND)
    if not job:
        job = {
            "status": "idle",
            "label": "未手动运行",
            "message": "可以从页面手动试运行或启动长期历史扩展。",
        }
    else:
        log_path = job.get("log_path")
        if log_path:
            job["log"] = file_info(Path(str(log_path)), include_tail=True)
    job["generated_at"] = china_now_iso()
    job["time_zone"] = CHINA_TIME_ZONE
    job["time_zone_label"] = CHINA_TIME_LABEL
    job["read_only"] = True
    job["safety_note"] = "只读取 QMT 历史行情并写入本地研究库；不查询账户，不调用 AI，不交易。"
    job["coverage"] = build_research_coverage(state.db_path)
    return job


class ActivityRefreshTimeout(RuntimeError):
    pass


def read_activity_snapshot_with_timeout(state, timeout_seconds):
    # type: (DashboardState, int) -> Dict[str, Any]
    result = {}  # type: Dict[str, Any]

    def worker():
        # type: () -> None
        try:
            result["snapshot"] = state.refresh_activity_from_holdings_provider()
        except Exception as exc:
            result["error"] = exc

    thread = threading.Thread(target=worker)
    thread.daemon = True
    thread.start()
    thread.join(max(1, int(timeout_seconds or ACTIVITY_REFRESH_TIMEOUT_SECONDS)))
    if thread.is_alive():
        raise ActivityRefreshTimeout(
            "Read-only QMT activity refresh timed out after {} seconds; no activity snapshot was written.".format(
                max(1, int(timeout_seconds or ACTIVITY_REFRESH_TIMEOUT_SECONDS))
            )
        )
    if "error" in result:
        raise result["error"]
    snapshot = result.get("snapshot")
    if not isinstance(snapshot, dict):
        raise RuntimeError("Read-only QMT activity refresh returned an invalid snapshot.")
    return snapshot


def handle_activity_refresh(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm_read_account")):
        raise ValueError("刷新只读委托/成交证据需要 confirm_read_account=true。")
    if not state.live_holdings_enabled:
        write_activity_refresh_status(
            "failed",
            "Dashboard live holdings is not enabled; activity refresh cannot reuse a read-only QMT account session.",
            details={"reason": "live_holdings_disabled"},
        )
        state.clear_payload_cache()
        raise ValueError("需要用 --live-holdings 启动看板，才能复用同一个只读 QMT 账户会话刷新活动证据。")

    if not state.activity_refresh_lock.acquire(False):
        status_payload = write_activity_refresh_status(
            "running",
            "A read-only QMT activity refresh is already running; wait for it to finish or time out before retrying.",
            details={"reason": "already_running"},
        )
        state.clear_payload_cache()
        return {
            "ok": False,
            "status": "running",
            "error": status_payload.get("message"),
            "refresh_status": status_payload,
            "read_only": True,
            "safety_note": "只读刷新本地委托/成交活动证据；不下单、不撤单、不读取密码、不创建券商指令。",
        }

    timeout_seconds = ACTIVITY_REFRESH_TIMEOUT_SECONDS
    write_activity_refresh_status(
        "running",
        "Read-only QMT activity evidence refresh started.",
        details={
            "archive_requested": bool(payload.get("archive")),
            "timeout_seconds": timeout_seconds,
            "refresh_mode": "dashboard_live_holdings_session",
        },
    )
    state.clear_payload_cache()
    try:
        snapshot = read_activity_snapshot_with_timeout(state, timeout_seconds)
        write_activity_snapshot(DEFAULT_TRADING_ACTIVITY_SNAPSHOT, snapshot)
        archive_path = ""
        if bool(payload.get("archive")):
            archive_path = str(archive_activity_snapshot_from_dashboard(DEFAULT_ACTIVITY_ARCHIVE_DIR, snapshot))
    except ActivityRefreshTimeout as exc:
        status_payload = write_activity_refresh_status(
            "timeout",
            str(exc),
            details={
                "error_type": exc.__class__.__name__,
                "archive_requested": bool(payload.get("archive")),
                "timeout_seconds": timeout_seconds,
                "refresh_mode": "dashboard_live_holdings_session",
            },
        )
        state.clear_payload_cache()
        return {
            "ok": False,
            "status": "timeout",
            "error": str(exc),
            "refresh_status": status_payload,
            "read_only": True,
            "safety_note": "只读刷新本地委托/成交活动证据；不下单、不撤单、不读取密码、不创建券商指令。",
        }
    except Exception as exc:
        write_activity_refresh_status(
            "failed",
            str(exc),
            details={
                "error_type": exc.__class__.__name__,
                "archive_requested": bool(payload.get("archive")),
            },
        )
        state.clear_payload_cache()
        raise
    finally:
        try:
            state.activity_refresh_lock.release()
        except Exception:
            pass
    state.clear_payload_cache()
    summary = snapshot.get("summary") if isinstance(snapshot.get("summary"), dict) else {}
    write_activity_refresh_status(
        "success",
        "Read-only QMT activity evidence refreshed.",
        details={
            "order_count": int(normalize_number_or_zero(summary.get("order_count"))),
            "trade_count": int(normalize_number_or_zero(summary.get("trade_count"))),
            "code_count": int(normalize_number_or_zero(summary.get("code_count"))),
            "source": snapshot.get("source") or "",
            "refresh_mode": snapshot.get("refresh_mode") or "",
        },
        export_path=str(DEFAULT_TRADING_ACTIVITY_SNAPSHOT),
        archive_path=archive_path,
    )
    return {
        "ok": True,
        "read_only": True,
        "export_path": str(DEFAULT_TRADING_ACTIVITY_SNAPSHOT),
        "archive_path": archive_path,
        "snapshot": {
            "timestamp": snapshot.get("timestamp") or "",
            "account_id_masked": snapshot.get("account_id_masked") or "",
            "source": snapshot.get("source") or "",
            "refresh_mode": snapshot.get("refresh_mode") or "",
            "summary": summary,
        },
        "safety_note": "只读刷新本地委托/成交活动证据；不下单、不撤单、不读取密码、不创建券商指令。",
    }


def write_activity_refresh_status(status, message="", details=None, export_path="", archive_path=""):
    # type: (str, str, Any, str, str) -> Dict[str, Any]
    return activity_status.write_activity_refresh_status(
        status,
        message,
        details,
        export_path,
        archive_path,
        DEFAULT_ACTIVITY_REFRESH_STATUS,
    )


def load_activity_refresh_status(path=DEFAULT_ACTIVITY_REFRESH_STATUS):
    # type: (Any) -> Dict[str, Any]
    return activity_status.load_activity_refresh_status(path)


def load_activity_failure_diagnostic(path=DEFAULT_ACTIVITY_FAILURE_REPORT):
    # type: (Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {
            "available": False,
            "path": str(target),
        }
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        return {
            "available": False,
            "path": str(target),
            "error": str(exc),
        }
    if not isinstance(data, dict):
        data = {}
    data = dict(data)
    data["available"] = True
    data["path"] = str(target)
    return data


def compact_activity_broker_support_request(request):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(request, dict) or not request:
        return {}
    questions = request.get("questions") if isinstance(request.get("questions"), list) else []
    not_requested = request.get("not_requested") if isinstance(request.get("not_requested"), list) else []
    current_observation = request.get("current_observation") if isinstance(request.get("current_observation"), dict) else {}
    requested_capability = str(request.get("requested_capability") or "").strip()
    purpose = str(request.get("purpose") or "").strip()
    safe_note = str(request.get("safe_note") or "").strip()
    copy_message_zh = str(request.get("copy_message_zh") or "").strip()
    if not (requested_capability or questions or not_requested or current_observation):
        return {}
    compact_observation = {}
    for key, value in current_observation.items():
        compact_value = compact_activity_observation_value(value)
        if compact_value is not None or value is None:
            compact_observation[str(key)] = compact_value
    return {
        "available": True,
        "purpose": purpose[:260],
        "requested_capability": requested_capability[:320],
        "not_requested": [str(item or "")[:80] for item in not_requested[:10] if str(item or "").strip()],
        "questions": [str(item or "")[:260] for item in questions[:8] if str(item or "").strip()],
        "current_observation": compact_observation,
        "safe_note": safe_note[:260],
        "copy_message_zh": copy_message_zh[:4000],
    }


def compact_activity_observation_value(value):
    # type: (Any) -> Any
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        compact = []
        for item in value[:8]:
            if isinstance(item, (str, int, float, bool)) or item is None:
                compact.append(item)
            elif isinstance(item, dict):
                label = str(item.get("userdata_label") or item.get("status") or item.get("message") or "")
                if label:
                    compact.append(label[:160])
        return compact
    return None


def compact_activity_connection_attempt_results(probe):
    # type: (Any) -> List[str]
    if not isinstance(probe, dict):
        return []
    attempts = probe.get("attempts") if isinstance(probe.get("attempts"), list) else []
    results = []
    for item in attempts[:6]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("userdata_label") or "")
        userdata = str(item.get("userdata") or "")
        if not label and userdata:
            label = Path(userdata).name
        status = str(item.get("status") or "--")
        connect_result = item.get("connect_result")
        if connect_result is None or str(connect_result) == "":
            results.append("{}:{}".format(label or "--", status))
        else:
            results.append("{}:{} result={}".format(label or "--", status, connect_result))
    return results


def sanitize_activity_refresh_details(details):
    # type: (Any) -> Dict[str, Any]
    return activity_status.sanitize_activity_refresh_details(details)


def archive_activity_snapshot_from_dashboard(directory, snapshot):
    # type: (Path, Dict[str, Any]) -> Path
    timestamp = str(snapshot.get("timestamp") or "").replace(":", "").replace("-", "").replace(" ", "-")
    if not timestamp:
        timestamp = "activity"
    target = directory / "{}.yaml".format(timestamp)
    write_activity_snapshot(target, snapshot)
    return target


def handle_research_expand_job_run(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm")):
        raise ValueError("需要确认后才能运行本地历史扩展任务。")

    current = state.get_local_job(LOCAL_JOB_RESEARCH_EXPAND)
    if current.get("status") == "running":
        return {
            "ok": True,
            "already_running": True,
            "job": build_research_expand_job_status(state),
        }

    dry_run = bool(payload.get("dry_run"))
    command = build_research_expand_job_command(dry_run=dry_run)
    log_path = build_research_expand_job_log_path(dry_run)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    job = {
        "status": "running",
        "label": "正在运行",
        "message": "本地历史扩展任务已启动。",
        "started_at": china_now_iso(),
        "finished_at": "",
        "return_code": None,
        "dry_run": dry_run,
        "command": display_premarket_job_command(command),
        "log_path": str(log_path),
        "target": research_expand_target(),
    }
    state.set_local_job(LOCAL_JOB_RESEARCH_EXPAND, job)

    try:
        with log_path.open("ab") as log_file:
            header = "\n=== AShare Copilot dashboard research expansion started {} ===\n{}\n".format(
                china_now_iso(),
                display_premarket_job_command(command),
            )
            log_file.write(header.encode("utf-8", errors="replace"))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
    except Exception as exc:
        state.update_local_job(
            LOCAL_JOB_RESEARCH_EXPAND,
            {
                "status": "failed",
                "label": "启动失败",
                "message": "本地历史扩展启动失败：{}".format(exc),
                "finished_at": china_now_iso(),
                "return_code": -1,
            },
        )
        raise ValueError("本地历史扩展启动失败：{}".format(exc))

    def wait_for_job():
        # type: () -> None
        return_code = process.wait()
        finished_at = china_now_iso()
        if return_code == 0:
            status = "finished"
            label = "已完成"
            if dry_run:
                message = "历史扩展试运行已完成；未读取 QMT 历史行情，也未写入本地研究库。"
            else:
                message = "历史扩展已完成，可以刷新研究状态和长期覆盖率。"
        else:
            status = "failed"
            label = "需复核"
            message = "历史扩展结束，但返回码为 {}；请查看日志。".format(return_code)
        state.update_local_job(
            LOCAL_JOB_RESEARCH_EXPAND,
            {
                "status": status,
                "label": label,
                "message": message,
                "finished_at": finished_at,
                "return_code": return_code,
            },
        )
        try:
            with log_path.open("ab") as log_file:
                footer = "\n=== AShare Copilot dashboard research expansion finished {} return_code={} ===\n".format(
                    finished_at,
                    return_code,
                )
                log_file.write(footer.encode("utf-8", errors="replace"))
        except Exception:
            pass

    waiter = threading.Thread(target=wait_for_job)
    waiter.daemon = True
    waiter.start()

    return {
        "ok": True,
        "started": True,
        "job": build_research_expand_job_status(state),
    }


def research_expand_target():
    # type: () -> Dict[str, Any]
    config = load_research_targets()
    history = config.get("history") or {}
    return {
        "sector": str(history.get("sector") or "沪深A股"),
        "target_start": str(history.get("target_start") or "20100101"),
        "days": int(history.get("expansion_days") or 5000),
        "batch_size": int(history.get("batch_size") or 200),
    }


def build_research_expand_job_command(dry_run=False):
    # type: (bool) -> List[str]
    target = research_expand_target()
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PROJECT_DIR / "run_research_expand_history.ps1"),
        "-TargetStart",
        str(target.get("target_start") or "20100101"),
        "-Days",
        str(target.get("days") or 5000),
        "-BatchSize",
        str(target.get("batch_size") or 200),
    ]
    sector = str(target.get("sector") or "").strip()
    if sector and sector != "沪深A股":
        command.extend(["-Sector", sector])
    if dry_run:
        command.append("-DryRun")
    return command


def build_research_expand_job_log_path(dry_run=False):
    # type: (bool) -> Path
    stamp = china_now_iso().replace("-", "").replace(":", "").replace("+", "-").replace("T", "-")
    prefix = "dashboard-research-expand-dryrun" if dry_run else "dashboard-research-expand"
    return DEFAULT_RESEARCH_LOG_DIR / "{}-{}.log".format(prefix, stamp)


def build_postmarket_review_job_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    target = build_postmarket_target_context(state)
    target_date = str(target.get("target_postmarket_date") or china_now_iso()[:10])
    latest_official_context = build_latest_official_plan_postmarket_context(state)
    learning_due = bool(target.get("postmarket_learning_due"))
    due_status = str(target.get("postmarket_learning_due_status") or postmarket_learning_due_status(target_date))
    ready_after = str(target.get("postmarket_learning_ready_after") or "{:02d}:{:02d}".format(POSTMARKET_LEARNING_READY_HOUR, POSTMARKET_LEARNING_READY_MINUTE))
    report_status = load_postmarket_review_report_status(target)
    report_rerun_blocker = postmarket_review_report_rerun_blocker(report_status)
    job = state.get_local_job(LOCAL_JOB_POSTMARKET_REVIEW)
    if not job:
        if bool(report_status.get("official_review")):
            label = "已有正式复盘"
            message = "目标日 {} 已有 AI 通过的正式盘后复盘；可在报告文档库查看。".format(target_date)
        elif not learning_due:
            label = "未到学习窗口"
            message = "目标日 {} 尚未到盘后学习窗口；{} {} 后才允许写正式学习记忆。".format(target_date, ready_after, CHINA_TIME_LABEL)
        elif bool(report_rerun_blocker.get("blocked")):
            label = "草稿不可重跑"
            message = str(report_rerun_blocker.get("message") or "已有非正式复盘草稿，需要先补齐目标日盘前计划/情景证据。")
        elif bool(report_status.get("exists")):
            label = "已有草稿"
            message = "目标日 {} 已有盘后复盘报告，但 AI={}，不能作为正式学习样本。".format(target_date, report_status.get("ai_status") or "missing")
        else:
            label = "可运行"
            message = "可以生成 AI 复核的盘后复盘；成功后写入正式学习记忆。"
        job = {
            "status": "idle",
            "label": label,
            "message": message,
            "target_postmarket_date": target_date,
            "postmarket_target": target,
        }
    else:
        log_path = job.get("log_path")
        if log_path:
            job["log"] = file_info(Path(str(log_path)), include_tail=True)
    json_report = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date)
    md_report = DEFAULT_POSTMARKET_REPORT_DIR / "{}.md".format(target_date)
    job["generated_at"] = china_now_iso()
    job["time_zone"] = CHINA_TIME_ZONE
    job["time_zone_label"] = CHINA_TIME_LABEL
    job["read_only"] = True
    job["target_postmarket_date"] = job.get("target_postmarket_date") or target_date
    job["postmarket_target"] = job.get("postmarket_target") or target
    job["json_report"] = file_info(json_report, include_tail=False)
    job["markdown_report"] = file_info(md_report, include_tail=False)
    job["existing_report"] = bool(job["json_report"])
    job["existing_markdown"] = bool(job["markdown_report"])
    job["latest_report_path"] = report_relative_path(json_report)
    job["latest_markdown_path"] = report_relative_path(md_report)
    job["postmarket_due"] = learning_due
    job["postmarket_learning_due"] = learning_due
    job["due_status"] = due_status
    job["postmarket_learning_due_status"] = due_status
    job["postmarket_learning_ready_after"] = ready_after
    can_start_review = bool(learning_due and job.get("status") != "running" and not report_rerun_blocker.get("blocked"))
    job["can_run"] = can_start_review
    job["can_run_ai_review"] = can_start_review
    job["can_write_memory"] = bool(learning_due and not report_rerun_blocker.get("blocked"))
    job["rerun_blocked"] = bool(report_rerun_blocker.get("blocked"))
    job["rerun_blocking_reason"] = str(report_rerun_blocker.get("reason") or "")
    job["rerun_blocking_message"] = str(report_rerun_blocker.get("message") or "")
    job["report_status"] = report_status
    job["current_official_plan_postmarket"] = latest_official_context
    job["current_official_plan_target_differs"] = bool(
        latest_official_context
        and latest_official_context.get("target_postmarket_date")
        and latest_official_context.get("target_postmarket_date") != target_date
    )
    job["official_review"] = bool(report_status.get("official_review"))
    job["ai_status"] = str(report_status.get("ai_status") or "missing")
    job["report_timing_status"] = str(report_status.get("timing_status") or "")
    job["memory_write_allowed"] = bool(report_status.get("memory_write_allowed"))
    if job.get("status") == "finished" and job["existing_report"] and not job["official_review"]:
        job["label"] = "已完成但未入库"
        job["message"] = "盘后复盘报告已生成，但正式学习门槛未通过；该报告只作为草稿/人工审稿材料，不影响后续排序。"
    job["safety_note"] = "固定运行盘后复盘脚本，读取本地盘前计划、提醒事件、持仓快照和只读委托/成交活动；AI 成功后才写学习记忆，不交易。"
    return job


def report_relative_path(path):
    # type: (Path) -> str
    try:
        return path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT).as_posix()
    except Exception:
        return path.name


def postmarket_review_report_rerun_blocker(report_status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(report_status, dict) or not report_status.get("exists"):
        return {"blocked": False}
    if bool(report_status.get("official_review")):
        return {
            "blocked": True,
            "reason": "official_review_exists",
            "message": "Target date {} already has an official postmarket review; rerun is not needed.".format(report_status.get("target_date") or "--"),
        }
    failures = set(str(item or "") for item in (report_status.get("official_review_gate_failures") or []))
    hard_failures = {
        "missing_target_date_premarket_plan",
        "missing_scenario_review_targets",
        "ai_rejected_formal_learning",
    }
    matched = sorted(failures.intersection(hard_failures))
    if not matched:
        return {"blocked": False}
    return {
        "blocked": True,
        "reason": "official_gate_failed_requires_new_inputs",
        "failures": matched,
        "message": (
            "Target date {} already has a non-official postmarket draft, and the official learning gate failed because: {}. "
            "Do not rerun AI until the missing target-date plan/scenario evidence is fixed."
        ).format(report_status.get("target_date") or "--", ",".join(matched)),
    }


def handle_postmarket_review_job_run(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm")):
        raise ValueError("需要确认后才能运行盘后 AI 复盘。")
    collect_activity = bool(payload.get("collect_activity", True))
    confirm_read_account = bool(payload.get("confirm_read_account", False))
    if collect_activity and not confirm_read_account:
        raise ValueError("盘后复盘刷新只读委托/成交证据需要 confirm_read_account=true。")

    current = state.get_local_job(LOCAL_JOB_POSTMARKET_REVIEW)
    if current.get("status") == "running":
        return {
            "ok": True,
            "already_running": True,
            "job": build_postmarket_review_job_status(state),
        }

    target_context = build_postmarket_target_context(state, payload)
    trading_date = str(target_context.get("target_postmarket_date") or china_now_iso()[:10])
    write_memory = bool(payload.get("write_memory", True))
    if write_memory and not bool(target_context.get("postmarket_learning_due")):
        raise ValueError(
            "目标日 {} 尚未到盘后学习窗口；{} {} 后才允许写正式学习记忆。".format(
                trading_date,
                target_context.get("postmarket_learning_ready_after") or "{:02d}:{:02d}".format(POSTMARKET_LEARNING_READY_HOUR, POSTMARKET_LEARNING_READY_MINUTE),
                CHINA_TIME_LABEL,
            )
        )
    report_status = load_postmarket_review_report_status(target_context)
    report_rerun_blocker = postmarket_review_report_rerun_blocker(report_status)
    if report_rerun_blocker.get("blocked"):
        raise ValueError(str(report_rerun_blocker.get("message") or "Existing postmarket report is not eligible for rerun."))
    command = build_postmarket_review_job_command(
        trading_date=trading_date,
        collect_activity=collect_activity,
        confirm_read_account=confirm_read_account,
        archive_activity=bool(payload.get("archive_activity", True)),
        write_memory=write_memory,
    )
    log_path = build_postmarket_review_job_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    job = {
        "status": "running",
        "label": "正在运行",
        "message": "盘后 AI 复盘已启动；若 AI 未配置，会保留草稿但不写正式学习记忆。",
        "started_at": china_now_iso(),
        "finished_at": "",
        "return_code": None,
        "target_postmarket_date": trading_date,
        "postmarket_target": target_context,
        "collect_activity": collect_activity,
        "confirm_read_account": confirm_read_account,
        "archive_activity": bool(payload.get("archive_activity", True)),
        "write_memory": write_memory,
        "require_ai": True,
        "command": display_premarket_job_command(command),
        "log_path": str(log_path),
    }
    state.set_local_job(LOCAL_JOB_POSTMARKET_REVIEW, job)

    try:
        with log_path.open("ab") as log_file:
            header = "\n=== AShare Copilot dashboard postmarket review started {} ===\n{}\n".format(
                china_now_iso(),
                display_premarket_job_command(command),
            )
            log_file.write(header.encode("utf-8", errors="replace"))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(PROJECT_DIR),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
    except Exception as exc:
        state.update_local_job(
            LOCAL_JOB_POSTMARKET_REVIEW,
            {
                "status": "failed",
                "label": "启动失败",
                "message": "盘后复盘启动失败：{}".format(exc),
                "finished_at": china_now_iso(),
                "return_code": -1,
            },
        )
        raise ValueError("盘后复盘启动失败：{}".format(exc))

    def wait_for_job():
        # type: () -> None
        return_code = process.wait()
        finished_at = china_now_iso()
        if return_code == 0:
            status = "finished"
            label = "已完成"
            message = "盘后 AI 复盘已完成，并已按严格门槛写入学习记忆。"
        else:
            status = "failed"
            label = "需复核"
            message = "盘后复盘结束，但返回码为 {}；可能是 AI 未配置、冻结计划缺失或活动证据读取失败，请查看日志。".format(return_code)
        state.update_local_job(
            LOCAL_JOB_POSTMARKET_REVIEW,
            {
                "status": status,
                "label": label,
                "message": message,
                "finished_at": finished_at,
                "return_code": return_code,
            },
        )
        state.clear_payload_cache()
        try:
            with log_path.open("ab") as log_file:
                footer = "\n=== AShare Copilot dashboard postmarket review finished {} return_code={} ===\n".format(
                    finished_at,
                    return_code,
                )
                log_file.write(footer.encode("utf-8", errors="replace"))
        except Exception:
            pass

    waiter = threading.Thread(target=wait_for_job)
    waiter.daemon = True
    waiter.start()

    return {
        "ok": True,
        "started": True,
        "job": build_postmarket_review_job_status(state),
    }


def build_postmarket_review_job_command(trading_date, collect_activity=True, confirm_read_account=True, archive_activity=True, write_memory=True):
    # type: (str, bool, bool, bool, bool) -> List[str]
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PROJECT_DIR / "run_postmarket_review.ps1"),
        "-Date",
        str(trading_date or china_now_iso()[:10]),
        "-OutputDir",
        str(DEFAULT_POSTMARKET_REPORT_DIR),
    ]
    if collect_activity:
        if not confirm_read_account:
            raise ValueError("CollectActivity requires confirm_read_account.")
        command.append("-CollectActivity")
        command.append("-ConfirmReadAccount")
        if archive_activity:
            command.append("-ArchiveActivity")
        command.append("-AutoUserdata")
    if write_memory:
        command.append("-WriteMemory")
    else:
        command.append("-AI")
        command.append("-RequireAI")
    return command


def build_postmarket_review_job_log_path():
    # type: () -> Path
    stamp = china_now_iso().replace("-", "").replace(":", "").replace("+", "-").replace("T", "-")
    return DEFAULT_POSTMARKET_LOG_DIR / "dashboard-postmarket-{}.log".format(stamp)


def report_library_category_for_path(path):
    # type: (Path) -> Dict[str, str]
    try:
        relative = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT)
        first = relative.parts[0] if relative.parts else ""
    except Exception:
        first = ""
    mapping = {
        "postmarket": ("postmarket", "盘后复盘"),
        "holding_plan": ("holding_plan", "持仓计划"),
        "premarket": ("premarket", "盘前简报"),
        "preopen": ("preopen", "预开盘控制"),
        "activity": ("activity", "活动证据"),
        "activity_evidence": ("activity_evidence", "活动证据"),
        "activity_failure": ("activity_failure", "活动诊断"),
        "decision_basis": ("decision_basis", "决策依据"),
        "objective_evidence": ("objective_evidence", "目标/互证"),
        "external_notes": ("external_notes", "外部线索"),
        "learning_loop": ("learning_loop", "学习回路"),
    }
    key, label = mapping.get(first, ("other", "其他报告"))
    return {"key": key, "label": label}


def report_library_date_from_name(path):
    # type: (Path) -> str
    text = path.name
    for token in text.replace("_", "-").split("-"):
        pass
    found = date_prefix_from_text(text)
    if found:
        return found
    parent = path.parent.name
    return date_prefix_from_text(parent) or ""


def report_library_title_for_path(path):
    # type: (Path) -> str
    category = report_library_category_for_path(path)
    report_date = report_library_date_from_name(path)
    stem = path.stem
    if category["key"] == "postmarket":
        if "account-review" in stem:
            base = "收盘账户报告"
        elif "learning-readiness" in stem:
            base = "盘后学习就绪"
        else:
            base = "AI盘后复盘"
    elif category["key"] == "holding_plan":
        if "generation-ledger" in path.name:
            base = "持仓计划生成账本"
        elif "draft" in stem:
            base = "持仓计划草稿"
        else:
            base = "正式持仓计划"
    elif category["key"] == "premarket":
        if "decision-basis" in stem:
            base = "盘前决策依据"
        elif "draft" in stem:
            base = "盘前简报草稿"
        else:
            base = "盘前简报"
    elif category["key"] == "preopen":
        base = "预开盘控制"
    elif category["key"] in ("activity", "activity_evidence"):
        base = "委托/成交证据"
    elif category["key"] == "activity_failure":
        if "qmt-support-request" in stem:
            base = "QMT只读支持请求"
        else:
            base = "活动读取诊断"
    elif category["key"] == "decision_basis":
        base = "决策依据报告"
    elif category["key"] == "objective_evidence":
        base = "目标/互证报告"
    elif category["key"] == "external_notes":
        base = "外部线索"
    elif category["key"] == "learning_loop":
        base = "学习回路报告"
    else:
        base = category["label"]
    if report_date:
        return "{} {}".format(base, report_date)
    return "{} · {}".format(base, path.name)


def report_library_document_kind_for_path(path):
    # type: (Path) -> str
    category = report_library_category_for_path(path)
    stem = path.stem
    name = path.name
    relative_parts = ()
    try:
        relative_parts = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT).parts
    except Exception:
        relative_parts = ()
    if category["key"] == "postmarket":
        if "account-review" in stem:
            return "account_review"
        if "learning-readiness" in stem:
            return "postmarket_readiness"
        return "postmarket_review"
    if category["key"] == "holding_plan":
        if "generation-ledger" in name:
            return "generation_ledger"
        if len(relative_parts) > 1 and relative_parts[1] == "archive":
            return "holding_plan_archive"
        return "official_holding_plan"
    if category["key"] == "premarket":
        if "decision-basis" in stem:
            return "decision_basis_report"
        return "premarket_brief"
    if category["key"] == "preopen":
        return "preopen_control"
    if category["key"] in ("activity", "activity_evidence"):
        return "activity_evidence_report"
    if category["key"] == "activity_failure":
        if "qmt-support-request" in stem:
            return "qmt_support_request"
        return "activity_diagnostic"
    if category["key"] in ("decision_basis", "objective_evidence", "learning_loop"):
        return "decision_basis_report"
    if category["key"] == "external_notes":
        return "research_notes_report"
    return "other_report"


def report_library_document_kind_label(kind):
    # type: (str) -> str
    labels = {
        "account_review": "收盘账户报告",
        "postmarket_review": "盘后复盘",
        "postmarket_readiness": "盘后就绪诊断",
        "official_holding_plan": "正式持仓计划",
        "holding_plan_archive": "持仓计划归档",
        "generation_ledger": "生成账本",
        "premarket_brief": "盘前简报",
        "preopen_control": "预开盘控制",
        "decision_basis_report": "决策依据",
        "activity_evidence_report": "活动证据",
        "qmt_support_request": "QMT支持请求",
        "activity_diagnostic": "活动诊断",
        "research_notes_report": "研究线索",
        "other_report": "其他报告",
    }
    return labels.get(kind or "", "其他报告")


def report_library_sort_key(item):
    # type: (Dict[str, Any]) -> Tuple[int, str, str]
    kind = str(item.get("document_kind") or "other_report")
    priority = int(item.get("sort_priority") or REPORT_LIBRARY_KIND_PRIORITY.get(kind, 0))
    return (
        priority,
        str(item.get("updated_at") or ""),
        str(item.get("relative_path") or ""),
    )


def report_library_path_from_relative(relative_path):
    # type: (Any) -> Path
    raw = str(relative_path or "").strip().replace("\\", "/")
    root = DEFAULT_REPORT_LIBRARY_ROOT.resolve()
    candidate = (DEFAULT_REPORT_LIBRARY_ROOT / raw).resolve()
    candidate.relative_to(root)
    return candidate


def build_latest_account_review_summary(items):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    json_item = None
    for item in items:
        if item.get("document_kind") == "account_review" and item.get("suffix") == ".json":
            json_item = item
            break
    if not json_item:
        return {}
    try:
        json_path = report_library_path_from_relative(json_item.get("relative_path"))
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "relative_path": json_item.get("relative_path"),
            "title": json_item.get("title"),
        }
    if not isinstance(data, dict):
        return {
            "available": False,
            "error": "account review json is not an object",
            "relative_path": json_item.get("relative_path"),
            "title": json_item.get("title"),
        }
    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    activity = data.get("activity") if isinstance(data.get("activity"), dict) else {}
    actions = data.get("tomorrow_actions") if isinstance(data.get("tomorrow_actions"), list) else []
    gaps = data.get("data_gaps") if isinstance(data.get("data_gaps"), list) else []
    markdown_path = str(json_item.get("relative_path") or "").replace(".json", ".md")
    markdown_abs = DEFAULT_REPORT_LIBRARY_ROOT / markdown_path
    return {
        "available": True,
        "title": json_item.get("title") or report_library_title_for_path(json_path),
        "relative_path": json_item.get("relative_path"),
        "markdown_path": markdown_path if markdown_abs.exists() else "",
        "json_path": json_item.get("relative_path"),
        "trading_date": data.get("trading_date") or json_item.get("report_date") or "",
        "generated_at": data.get("generated_at") or json_item.get("updated_at") or "",
        "time_zone_label": data.get("time_zone_label") or CHINA_TIME_LABEL,
        "read_only": bool(data.get("read_only", True)),
        "broker_action": bool(data.get("broker_action", False)),
        "calls_ai": bool(data.get("calls_ai", False)),
        "asset": {
            "total_asset": asset.get("total_asset"),
            "cash": asset.get("cash"),
            "market_value": asset.get("market_value"),
            "invested_pct": asset.get("invested_pct"),
            "position_count": asset.get("position_count"),
            "timestamp": asset.get("timestamp") or "",
            "source": asset.get("source") or "",
        },
        "pnl": {
            "label": summary.get("reported_pnl_label") or "当前持仓浮盈亏",
            "reported_pnl": summary.get("reported_pnl"),
            "floating_pnl_pct": summary.get("floating_pnl_pct"),
            "intraday_buy_mtm_available": bool(summary.get("intraday_buy_mtm_available")),
            "intraday_buy_mtm_pnl_estimate": summary.get("intraday_buy_mtm_pnl_estimate"),
            "winner_count": summary.get("winner_count"),
            "loser_count": summary.get("loser_count"),
            "basis": summary.get("asset_change_basis") or "",
            "note": summary.get("reported_pnl_note") or "",
            "intraday_buy_note": summary.get("intraday_buy_mtm_note") or "",
        },
        "activity": {
            "available": bool(activity.get("available")),
            "timestamp": activity.get("timestamp") or "",
            "snapshot_date": activity.get("snapshot_date") or "",
            "report_trading_date": activity.get("report_trading_date") or data.get("trading_date") or "",
            "matches_report_date": bool(activity.get("matches_report_date")),
            "usable_for_report_date": bool(activity.get("usable_for_report_date")),
            "status": activity.get("status") or "",
            "status_label": activity.get("status_label") or "",
            "date_mismatch_message": activity.get("date_mismatch_message") or "",
            "source": activity.get("source") or "",
            "order_count": activity.get("order_count"),
            "trade_count": activity.get("trade_count"),
            "buy_amount": activity.get("buy_amount"),
            "sell_amount": activity.get("sell_amount"),
            "net_buy_amount": activity.get("net_buy_amount"),
            "raw_buy_amount": activity.get("raw_buy_amount"),
            "raw_sell_amount": activity.get("raw_sell_amount"),
            "raw_net_buy_amount": activity.get("raw_net_buy_amount"),
            "realized_pnl_available": bool(activity.get("realized_pnl_available")),
            "realized_pnl_note": activity.get("realized_pnl_note") or "",
        },
        "tomorrow_actions": actions[:5],
        "tomorrow_action_count": len(actions),
        "data_gaps": gaps[:3],
        "data_gap_count": len(gaps),
        "safety_note": data.get("safety_note") or "本报告是本地只读复盘文档，不是券商逐笔已实现盈亏账单。",
    }


def report_library_file_item(path):
    # type: (Path) -> Dict[str, Any]
    stat = path.stat()
    try:
        relative = path.relative_to(DEFAULT_REPORT_LIBRARY_ROOT).as_posix()
    except Exception:
        relative = path.name
    category = report_library_category_for_path(path)
    document_kind = report_library_document_kind_for_path(path)
    priority = int(REPORT_LIBRARY_KIND_PRIORITY.get(document_kind, REPORT_LIBRARY_KIND_PRIORITY["other_report"]))
    if document_kind == "qmt_support_request" and path.suffix.lower() == ".md":
        priority += 1
    return {
        "title": report_library_title_for_path(path),
        "relative_path": relative,
        "name": path.name,
        "category": category["key"],
        "category_label": category["label"],
        "document_kind": document_kind,
        "document_kind_label": report_library_document_kind_label(document_kind),
        "sort_priority": priority,
        "primary_report": priority >= REPORT_LIBRARY_KIND_PRIORITY["preopen_control"],
        "report_date": report_library_date_from_name(path),
        "suffix": path.suffix.lower(),
        "updated_at": china_iso_from_timestamp(stat.st_mtime),
        "size_bytes": stat.st_size,
        "can_preview": path.suffix.lower() in REPORT_LIBRARY_EXTENSIONS,
    }


def build_report_library_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    root = DEFAULT_REPORT_LIBRARY_ROOT
    items = []
    if root.exists() and root.is_dir():
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                relative = path.relative_to(root)
                if relative.parts and relative.parts[0] in REPORT_LIBRARY_INTERNAL_DIRS:
                    continue
            except Exception:
                pass
            suffix = path.suffix.lower()
            if suffix not in REPORT_LIBRARY_EXTENSIONS:
                continue
            if path.name.startswith("dashboard-server."):
                continue
            try:
                items.append(report_library_file_item(path))
            except Exception:
                continue
    items.sort(key=report_library_sort_key, reverse=True)
    items = items[:REPORT_LIBRARY_MAX_ITEMS]
    counts = {}
    kind_counts = {}
    primary_count = 0
    for item in items:
        key = item.get("category") or "other"
        counts[key] = int(counts.get(key) or 0) + 1
        kind = item.get("document_kind") or "other_report"
        kind_counts[kind] = int(kind_counts.get(kind) or 0) + 1
        if item.get("primary_report"):
            primary_count += 1
    latest_account_review = build_latest_account_review_summary(items)
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "root": str(root),
        "items": items,
        "counts": counts,
        "kind_counts": kind_counts,
        "primary_report_count": primary_count,
        "latest_account_review": latest_account_review,
        "item_count": len(items),
        "safety_note": "报告库只列出本地 reports 目录里的 Markdown/JSON/YAML 文档；不会查询账户、不会调用 AI、不会交易。",
    }


def safe_report_document_path(relative_path):
    # type: (Any) -> Path
    raw = str(relative_path or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("报告路径为空。")
    try:
        candidate = report_library_path_from_relative(raw)
    except Exception:
        raise ValueError("报告路径越界。")
    if not candidate.exists() or not candidate.is_file():
        raise ValueError("报告文件不存在。")
    if candidate.suffix.lower() not in REPORT_LIBRARY_EXTENSIONS:
        raise ValueError("该文件类型不支持预览。")
    return candidate


def build_report_document_payload(relative_path):
    # type: (Any) -> Dict[str, Any]
    path = safe_report_document_path(relative_path)
    text = path.read_text(encoding="utf-8", errors="replace")
    max_chars = 180000
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars] + "\n\n[内容过长，已在网页预览中截断；完整文件仍保留在本地 reports 目录。]"
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "file": report_library_file_item(path),
        "content": text,
        "truncated": truncated,
    }


def handle_postmarket_account_report(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    if not bool(payload.get("confirm")):
        raise ValueError("需要确认后才能生成收盘账户报告。")
    target = build_postmarket_target_context(state, payload)
    trading_date = str(target.get("target_postmarket_date") or china_now_iso()[:10])
    report = build_postmarket_account_report(state, trading_date)
    DEFAULT_POSTMARKET_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.account-review.json".format(trading_date)
    md_path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.account-review.md".format(trading_date)
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md_path.write_text(render_postmarket_account_report_markdown(report), encoding="utf-8")
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "json_report": file_info(json_path, include_tail=False),
        "markdown_report": file_info(md_path, include_tail=False),
        "report": report,
        "library": build_report_library_payload(state),
    }


def load_local_yaml_dict(path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def load_local_json_dict(path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def build_postmarket_account_report(state, trading_date):
    # type: (DashboardState, str) -> Dict[str, Any]
    holdings = load_local_yaml_dict(state.holdings_snapshot_path)
    activity = load_local_yaml_dict(DEFAULT_TRADING_ACTIVITY_SNAPSHOT)
    daily_plan = {}
    try:
        daily_plan = build_daily_holding_plan_cached(state)
    except Exception:
        daily_plan = {}
    plan_items = daily_plan.get("items") if isinstance(daily_plan.get("items"), list) else []
    name_by_code = build_report_name_map(state, holdings, plan_items)
    positions = build_account_report_positions(holdings, name_by_code)
    asset = build_account_report_asset(holdings, positions)
    activity_summary = build_account_report_activity_summary(activity, trading_date)
    previous_snapshot = account_report_previous_snapshot(state, trading_date)
    account_summary = summarize_account_report(asset, positions, previous_snapshot)
    apply_intraday_buy_mtm_estimate(account_summary, positions, activity_summary)
    tomorrow_actions = build_account_report_tomorrow_actions(positions, daily_plan, asset, activity_summary)
    gaps = build_account_report_gaps(holdings, activity_summary, previous_snapshot)
    return {
        "version": "2026-07-06-postmarket-account-report-v1",
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "trading_date": trading_date,
        "read_only": True,
        "broker_action": False,
        "calls_ai": False,
        "report_type": "postmarket_account_review",
        "source_files": {
            "holdings_snapshot": str(state.holdings_snapshot_path),
            "trading_activity_snapshot": str(DEFAULT_TRADING_ACTIVITY_SNAPSHOT),
            "daily_plan": "in_memory_dashboard_daily_plan",
        },
        "asset": asset,
        "summary": account_summary,
        "positions": positions,
        "activity": activity_summary,
        "tomorrow_actions": tomorrow_actions,
        "data_gaps": gaps,
        "safety_note": "本报告是本地只读复盘文档。盈亏默认来自持仓快照的成本/市值估算和本地活动快照摘要，不是券商逐笔已实现盈亏账单；不会下单、撤单或读取密码。",
    }


def build_report_name_map(state, holdings, plan_items):
    # type: (DashboardState, Dict[str, Any], List[Dict[str, Any]]) -> Dict[str, str]
    result = {}
    for stock in state.stocks_copy():
        if not isinstance(stock, dict):
            continue
        code = normalize_code(stock.get("code"))
        name = str(stock.get("name") or "").strip()
        if code and name and name != code:
            result[code] = name
    for item in plan_items:
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        name = str(item.get("name") or "").strip()
        if code and name and name != code:
            result[code] = name
    for item in holdings.get("positions") if isinstance(holdings.get("positions"), list) else []:
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        name = str(item.get("name") or item.get("stock_name") or "").strip()
        if code and name and name != code:
            result[code] = name
    return result


def build_account_report_positions(holdings, name_by_code):
    # type: (Dict[str, Any], Dict[str, str]) -> List[Dict[str, Any]]
    rows = []
    for item in holdings.get("positions") if isinstance(holdings.get("positions"), list) else []:
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code"))
        if not code:
            continue
        position = int(normalize_number_or_zero(item.get("position")))
        available = int(normalize_number_or_zero(item.get("available_position")))
        frozen = int(normalize_number_or_zero(item.get("frozen_position")))
        if frozen <= 0 and position > available:
            frozen = position - available
        cost_price = normalize_number_or_zero(item.get("cost_price"))
        market_value = normalize_number_or_zero(item.get("market_value"))
        latest_price = normalize_number_or_zero(item.get("latest_price"))
        if latest_price <= 0 and position > 0 and market_value > 0:
            latest_price = market_value / position
        cost_value = cost_price * position if cost_price > 0 and position > 0 else 0
        floating_pnl = market_value - cost_value if cost_value > 0 else 0
        floating_pnl_pct = floating_pnl / cost_value * 100.0 if cost_value > 0 else 0
        rows.append({
            "code": code,
            "name": name_by_code.get(code) or code,
            "position": position,
            "available_position": available,
            "frozen_position": frozen,
            "cost_price": round(cost_price, 4),
            "latest_price": round(latest_price, 4),
            "market_value": round(market_value, 2),
            "cost_value": round(cost_value, 2),
            "floating_pnl": round(floating_pnl, 2),
            "floating_pnl_pct": round(floating_pnl_pct, 2),
            "source": item.get("source") or holdings.get("source") or "",
        })
    rows.sort(key=lambda item: abs(normalize_number_or_zero(item.get("market_value"))), reverse=True)
    return rows


def build_account_report_asset(holdings, positions):
    # type: (Dict[str, Any], List[Dict[str, Any]]) -> Dict[str, Any]
    asset = holdings.get("asset") if isinstance(holdings.get("asset"), dict) else {}
    market_value = normalize_number_or_zero(asset.get("market_value"))
    if market_value <= 0:
        market_value = sum(normalize_number_or_zero(item.get("market_value")) for item in positions)
    cash = normalize_number_or_zero(asset.get("cash"))
    total_asset = normalize_number_or_zero(asset.get("total_asset"))
    if total_asset <= 0:
        total_asset = cash + market_value
    invested_pct = market_value / total_asset * 100.0 if total_asset > 0 else 0
    return {
        "timestamp": holdings.get("timestamp") or "",
        "account_id_masked": holdings.get("account_id_masked") or "",
        "source": holdings.get("source") or "",
        "cash": round(cash, 2),
        "market_value": round(market_value, 2),
        "total_asset": round(total_asset, 2),
        "invested_pct": round(invested_pct, 2),
        "position_count": len(positions),
    }


def text_indicates_buy(text):
    # type: (Any) -> bool
    value = str(text or "").lower()
    return "买" in value or "ä¹°" in value or "buy" in value


def text_indicates_sell(text):
    # type: (Any) -> bool
    value = str(text or "").lower()
    return "卖" in value or "å–" in value or "sell" in value


def build_account_report_activity_summary(activity, trading_date):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    orders = activity.get("orders") if isinstance(activity.get("orders"), list) else []
    trades = activity.get("trades") if isinstance(activity.get("trades"), list) else []
    snapshot_date = (
        date_prefix_from_text(activity.get("snapshot_date"))
        or date_prefix_from_text(activity.get("trading_date"))
        or date_prefix_from_text(activity.get("date"))
        or date_prefix_from_text(activity.get("timestamp"))
        or date_prefix_from_text(activity.get("generated_at"))
        or date_prefix_from_text(activity.get("created_at"))
    )
    matches_report_date = bool(activity and snapshot_date and str(snapshot_date) == str(trading_date or ""))
    status = "date_matched_snapshot" if matches_report_date else ("stale_snapshot" if activity else "missing")
    status_label = "目标日活动快照" if matches_report_date else ("非目标日活动快照" if activity else "活动快照缺失")
    date_mismatch_message = ""
    if activity and not matches_report_date:
        date_mismatch_message = (
            "活动快照日期为 {}，报告交易日为 {}；该快照只能作为历史诊断，不能证明报告日委托、成交、撤单、未成或无操作。"
        ).format(snapshot_date or "未知", trading_date or "未知")
    buy_amount = 0.0
    sell_amount = 0.0
    buy_volume = 0
    sell_volume = 0
    by_code = {}
    for trade in trades:
        if not isinstance(trade, dict):
            continue
        code = normalize_code(trade.get("code"))
        direction = trade.get("direction") or ""
        amount = normalize_number_or_zero(trade.get("amount"))
        volume = int(normalize_number_or_zero(trade.get("volume")))
        if text_indicates_buy(direction):
            buy_amount += amount
            buy_volume += volume
        elif text_indicates_sell(direction):
            sell_amount += amount
            sell_volume += volume
        if code:
            row = by_code.setdefault(code, {"code": code, "trade_count": 0, "buy_volume": 0, "sell_volume": 0, "buy_amount": 0.0, "sell_amount": 0.0})
            row["trade_count"] += 1
            if text_indicates_buy(direction):
                row["buy_volume"] += volume
                row["buy_amount"] += amount
            elif text_indicates_sell(direction):
                row["sell_volume"] += volume
                row["sell_amount"] += amount
    for row in by_code.values():
        row["buy_amount"] = round(row["buy_amount"], 2)
        row["sell_amount"] = round(row["sell_amount"], 2)
    effective_buy_amount = round(buy_amount, 2) if matches_report_date else None
    effective_sell_amount = round(sell_amount, 2) if matches_report_date else None
    effective_net_buy_amount = round(buy_amount - sell_amount, 2) if matches_report_date else None
    return {
        "available": bool(activity),
        "timestamp": activity.get("timestamp") or "",
        "snapshot_date": snapshot_date or "",
        "report_trading_date": trading_date or "",
        "matches_report_date": matches_report_date,
        "usable_for_report_date": matches_report_date,
        "status": status,
        "status_label": status_label,
        "date_mismatch_message": date_mismatch_message,
        "source": activity.get("source") or "",
        "order_count": len(orders),
        "trade_count": len(trades),
        "buy_amount": effective_buy_amount,
        "sell_amount": effective_sell_amount,
        "net_buy_amount": effective_net_buy_amount,
        "raw_buy_amount": round(buy_amount, 2),
        "raw_sell_amount": round(sell_amount, 2),
        "raw_net_buy_amount": round(buy_amount - sell_amount, 2),
        "buy_volume": buy_volume,
        "sell_volume": sell_volume,
        "by_code": sorted(by_code.values(), key=lambda item: abs(normalize_number_or_zero(item.get("buy_amount")) - normalize_number_or_zero(item.get("sell_amount"))), reverse=True),
        "realized_pnl_available": False,
        "realized_pnl_note": (
            "目标日活动快照含委托/成交方向、数量和金额，但没有券商逐笔已实现盈亏字段；本报告不伪装计算真实已实现盈亏。"
            if matches_report_date
            else "当前活动快照不是报告交易日快照；本报告不把它当作今日委托/成交或真实已实现盈亏依据。"
        ),
    }


def account_report_previous_snapshot(state, trading_date):
    # type: (DashboardState, str) -> Dict[str, Any]
    try:
        snapshots = list_recent_portfolio_snapshots(state.trading_memory_db_path, limit=30)
    except Exception:
        return {}
    for snapshot in snapshots:
        if str(snapshot.get("trading_date") or "") < str(trading_date or ""):
            return snapshot
    return {}


def summarize_account_report(asset, positions, previous_snapshot):
    # type: (Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    total_cost_value = sum(normalize_number_or_zero(item.get("cost_value")) for item in positions)
    floating_pnl = sum(normalize_number_or_zero(item.get("floating_pnl")) for item in positions)
    floating_pnl_pct = floating_pnl / total_cost_value * 100.0 if total_cost_value > 0 else 0
    previous_total_asset = normalize_number_or_zero(previous_snapshot.get("total_asset")) if previous_snapshot else 0
    asset_change = normalize_number_or_zero(asset.get("total_asset")) - previous_total_asset if previous_total_asset > 0 else None
    asset_change_pct = asset_change / previous_total_asset * 100.0 if asset_change is not None and previous_total_asset > 0 else None
    winners = [item for item in positions if normalize_number_or_zero(item.get("floating_pnl")) > 0]
    losers = [item for item in positions if normalize_number_or_zero(item.get("floating_pnl")) < 0]
    return {
        "total_cost_value": round(total_cost_value, 2),
        "floating_pnl": round(floating_pnl, 2),
        "floating_pnl_pct": round(floating_pnl_pct, 2),
        "winner_count": len(winners),
        "loser_count": len(losers),
        "previous_snapshot": previous_snapshot,
        "asset_change_from_previous_snapshot": round(asset_change, 2) if asset_change is not None else None,
        "asset_change_pct_from_previous_snapshot": round(asset_change_pct, 2) if asset_change_pct is not None else None,
        "asset_change_basis": "previous_trading_memory_snapshot_not_daily_pnl" if previous_total_asset > 0 else "missing_previous_snapshot",
        "reported_pnl_label": "当前持仓浮盈亏",
        "reported_pnl": round(floating_pnl, 2),
        "reported_pnl_note": "该数值来自当前持仓成本/市值快照，是当前账面浮盈亏；不是券商逐笔已实现盈亏，也不是严格日内总盈亏。",
    }


def apply_intraday_buy_mtm_estimate(summary, positions, activity_summary):
    # type: (Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]) -> None
    if not bool(activity_summary.get("matches_report_date")):
        summary["intraday_buy_mtm_available"] = False
        summary["intraday_buy_mtm_pnl_estimate"] = None
        summary["intraday_buy_mtm_rows"] = []
        summary["intraday_buy_mtm_note"] = (
            "未计算：委托/成交快照日期 {} 与报告交易日 {} 不一致；旧活动快照只能作历史诊断，不能作为今日买入盯市依据。"
        ).format(activity_summary.get("snapshot_date") or "未知", activity_summary.get("report_trading_date") or "未知")
        return
    position_by_code = {}
    for item in positions:
        position_by_code[normalize_code(item.get("code"))] = item
    rows = []
    total = 0.0
    for activity_row in activity_summary.get("by_code") if isinstance(activity_summary.get("by_code"), list) else []:
        code = normalize_code(activity_row.get("code"))
        if not code:
            continue
        buy_volume = int(normalize_number_or_zero(activity_row.get("buy_volume")))
        buy_amount = normalize_number_or_zero(activity_row.get("buy_amount"))
        if buy_volume <= 0 or buy_amount <= 0:
            continue
        position = position_by_code.get(code) or {}
        latest_price = normalize_number_or_zero(position.get("latest_price"))
        current_position = int(normalize_number_or_zero(position.get("position")))
        if latest_price <= 0 or current_position <= 0:
            continue
        covered_volume = min(buy_volume, current_position)
        avg_buy_price = buy_amount / buy_volume if buy_volume > 0 else 0
        estimate = (latest_price - avg_buy_price) * covered_volume
        total += estimate
        rows.append({
            "code": code,
            "name": position.get("name") or code,
            "buy_volume": buy_volume,
            "covered_volume": covered_volume,
            "avg_buy_price": round(avg_buy_price, 4),
            "latest_price": round(latest_price, 4),
            "estimated_mtm_pnl": round(estimate, 2),
        })
    summary["intraday_buy_mtm_available"] = True
    summary["intraday_buy_mtm_pnl_estimate"] = round(total, 2)
    summary["intraday_buy_mtm_rows"] = rows
    summary["intraday_buy_mtm_note"] = (
        "仅覆盖目标日活动快照里的买入成交，并按当前持仓价格做盯市估算；"
        "不包含卖出实现盈亏、手续费税费、未能匹配的历史持仓日内涨跌。"
    )


def build_account_report_tomorrow_actions(positions, daily_plan, asset, activity_summary):
    # type: (List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[Dict[str, Any]]
    plan_items = daily_plan.get("items") if isinstance(daily_plan.get("items"), list) else []
    plan_by_code = {}
    for item in plan_items:
        if isinstance(item, dict):
            code = normalize_code(item.get("code"))
            if code:
                plan_by_code[code] = item
    actions = []
    invested_pct = normalize_number_or_zero(asset.get("invested_pct"))
    if invested_pct >= 85:
        actions.append({
            "priority": "high",
            "scope": "portfolio",
            "title": "仓位偏高，明日先做减法复核",
            "detail": "当前持仓市值约占总资产 {}%，优先复核扩展/弱证据/浮亏/T+1解冻后的可减仓位，暂停把观察池继续扩成持仓。".format(round(invested_pct, 2)),
        })
    locked = [item for item in positions if int(normalize_number_or_zero(item.get("frozen_position"))) > 0]
    if locked:
        actions.append({
            "priority": "high",
            "scope": "portfolio",
            "title": "今日买入或不可卖仓位明日解冻后再处理",
            "detail": "当前有 {} 个标的存在不可卖数量；今天不能把这些数量当作可减仓，明日开盘后按真实可用数量复核。".format(len(locked)),
        })
    losers = sorted(positions, key=lambda item: normalize_number_or_zero(item.get("floating_pnl")))
    for item in losers[:6]:
        pnl = normalize_number_or_zero(item.get("floating_pnl"))
        if pnl >= 0:
            continue
        code = item.get("code")
        plan = plan_by_code.get(code) or {}
        plan_core = bool(plan.get("plan_core"))
        sellable = int(normalize_number_or_zero(item.get("available_position")))
        title = "复核下行风险" if plan_core else "优先减仓/退出复核"
        if sellable <= 0:
            title = "等待T+1可卖后复核"
        actions.append({
            "priority": "high" if not plan_core or sellable <= 0 else "medium",
            "scope": "position",
            "code": code,
            "name": item.get("name") or code,
            "title": title,
            "detail": "{} 浮亏约 {} 元，持仓 {} 股，可用 {} 股；明日只按可用数量处理，先对照精选计划的下行风控/减仓线和证据卡。".format(
                item.get("name") or code,
                round(pnl, 2),
                int(normalize_number_or_zero(item.get("position"))),
                sellable,
            ),
        })
    winners = sorted(positions, key=lambda item: normalize_number_or_zero(item.get("floating_pnl")), reverse=True)
    for item in winners[:4]:
        pnl = normalize_number_or_zero(item.get("floating_pnl"))
        if pnl <= 0:
            continue
        sellable = int(normalize_number_or_zero(item.get("available_position")))
        if sellable <= 0:
            continue
        code = item.get("code")
        actions.append({
            "priority": "medium",
            "scope": "position",
            "code": code,
            "name": item.get("name") or code,
            "title": "上行兑现/T 复核",
            "detail": "{} 浮盈约 {} 元，可用 {} 股；明日若继续冲高，按精选计划上行处理线复核是否兑现一部分。".format(
                item.get("name") or code,
                round(pnl, 2),
                sellable,
            ),
        })
    if activity_summary.get("trade_count") and activity_summary.get("matches_report_date"):
        actions.append({
            "priority": "medium",
            "scope": "activity",
            "title": "用今日成交快照校准计划命中率",
            "detail": "目标日活动快照包含 {} 笔成交，净买入金额约 {}；盘后复盘应对照哪些成交来自计划、哪些是人工临时判断。".format(
                int(activity_summary.get("trade_count") or 0),
                round(normalize_number_or_zero(activity_summary.get("net_buy_amount")), 2),
            ),
        })
    elif activity_summary.get("trade_count"):
        actions.append({
            "priority": "high",
            "scope": "activity",
            "title": "委托/成交快照非目标日，今日操作只能标注为推断",
            "detail": "{} 旧快照含 {} 笔成交，但不匹配报告交易日 {}；盘后复盘不能把这些成交当作报告日真实活动。".format(
                activity_summary.get("snapshot_date") or "未知日期",
                int(activity_summary.get("trade_count") or 0),
                activity_summary.get("report_trading_date") or "未知日期",
            ),
        })
    if not actions:
        actions.append({
            "priority": "medium",
            "scope": "portfolio",
            "title": "明日继续以精选持仓计划为唯一操作面",
            "detail": "当前报告没有发现可直接归类的高优先级调整项；明日仍先看精选持仓计划，不从观察池直接扩仓。",
        })
    return actions[:12]


def build_account_report_gaps(holdings, activity_summary, previous_snapshot):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> List[str]
    gaps = []
    if not holdings:
        gaps.append("缺少 holdings_snapshot.yaml，无法生成真实持仓/现金快照。")
    if not previous_snapshot:
        gaps.append("缺少上一交易日归档组合快照，无法精确计算今日总资产涨跌；请收盘后把每日快照持续归档。")
    else:
        gaps.append("上一归档快照日期为 {}，与当前报告只构成跨快照资产差额；中间包含买卖和现金变化，不能当作严格今日盈亏。".format(previous_snapshot.get("trading_date") or "--"))
    if not activity_summary.get("available"):
        gaps.append("缺少 trading_activity_snapshot.yaml，只能从持仓变化做推断，不能校准委托/成交。")
    elif not activity_summary.get("matches_report_date"):
        gaps.append(activity_summary.get("date_mismatch_message") or "活动快照日期与报告交易日不一致，只能作为历史诊断，不能作为今日委托/成交证据。")
    else:
        gaps.append("目标日活动快照不含券商逐笔已实现盈亏字段；本报告只计算成交金额和持仓浮盈亏，不伪装真实已实现盈亏。")
    return gaps


def render_postmarket_account_report_markdown(report):
    # type: (Dict[str, Any]) -> str
    asset = report.get("asset") or {}
    summary = report.get("summary") or {}
    activity = report.get("activity") or {}
    lines = []
    lines.append("# 收盘账户复盘报告 {}".format(report.get("trading_date") or ""))
    lines.append("")
    lines.append("- 生成时间：中国大陆时间/北京时间 {}".format(report.get("generated_at") or ""))
    lines.append("- 安全边界：只读本地快照和本地报告，不下单、不撤单、不读取密码、不调用 AI。")
    lines.append("- 口径说明：盈亏为持仓成本/市值快照估算；不是券商逐笔已实现盈亏账单。")
    lines.append("")
    lines.append("## 今日盈亏快照")
    lines.append("")
    lines.append("- 总资产：{} 元".format(format_report_number(asset.get("total_asset"))))
    lines.append("- 现金：{} 元".format(format_report_number(asset.get("cash"))))
    lines.append("- 持仓市值：{} 元，占比 {}%".format(format_report_number(asset.get("market_value")), format_report_number(asset.get("invested_pct"))))
    lines.append("- 持仓成本估算：{} 元".format(format_report_number(summary.get("total_cost_value"))))
    lines.append("- 当前持仓浮盈亏：{} 元，{}%".format(format_report_number(summary.get("floating_pnl")), format_report_number(summary.get("floating_pnl_pct"))))
    intraday_text = (
        "{} 元".format(format_report_number(summary.get("intraday_buy_mtm_pnl_estimate")))
        if summary.get("intraday_buy_mtm_available")
        else "未计算"
    )
    lines.append("- 今日买入仓位盯市估算：{}".format(intraday_text))
    lines.append("- 盯市估算说明：{}".format(summary.get("intraday_buy_mtm_note") or "仅为局部估算。"))
    if summary.get("asset_change_from_previous_snapshot") is None:
        lines.append("- 跨快照资产差额：缺少上一交易日可比快照，暂不计算。")
    else:
        lines.append("- 跨快照资产差额：{} 元，{}%（对比上一归档快照；不等于今日盈亏）".format(
            format_report_number(summary.get("asset_change_from_previous_snapshot")),
            format_report_number(summary.get("asset_change_pct_from_previous_snapshot")),
        ))
    lines.append("- 逐笔已实现盈亏：缺少券商 realized P/L 字段，未计算。")
    lines.append("")
    lines.append("## 委托/成交快照")
    lines.append("")
    lines.append("- 活动来源：{}".format(activity.get("source") or "缺失"))
    lines.append("- 活动日期：{}；报告交易日：{}；状态：{}".format(
        activity.get("snapshot_date") or "未知",
        activity.get("report_trading_date") or report.get("trading_date") or "未知",
        activity.get("status_label") or "--",
    ))
    lines.append("- {}委托：{} 笔；成交：{} 笔".format(
        "" if activity.get("matches_report_date") else "历史快照",
        int(activity.get("order_count") or 0),
        int(activity.get("trade_count") or 0),
    ))
    if activity.get("matches_report_date"):
        lines.append("- 买入金额：{} 元；卖出金额：{} 元；净买入：{} 元".format(
            format_report_number(activity.get("buy_amount")),
            format_report_number(activity.get("sell_amount")),
            format_report_number(activity.get("net_buy_amount")),
        ))
    elif activity.get("available"):
        lines.append("- 历史快照买入金额：{} 元；卖出金额：{} 元；净买入：{} 元（非报告交易日，不作为今日成交依据）".format(
            format_report_number(activity.get("raw_buy_amount")),
            format_report_number(activity.get("raw_sell_amount")),
            format_report_number(activity.get("raw_net_buy_amount")),
        ))
        if activity.get("date_mismatch_message"):
            lines.append("- 日期提示：{}".format(activity.get("date_mismatch_message")))
    lines.append("- {}".format(activity.get("realized_pnl_note") or "活动快照仅作过程证据。"))
    lines.append("")
    lines.append("## 持仓盈亏贡献")
    lines.append("")
    lines.append("| 代码 | 名称 | 持仓 | 可用 | 成本 | 最新/收盘 | 市值 | 浮盈亏 | 浮盈亏% |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for item in report.get("positions") or []:
        lines.append("| {code} | {name} | {position} | {available} | {cost} | {latest} | {market} | {pnl} | {pnl_pct}% |".format(
            code=item.get("code") or "",
            name=item.get("name") or "",
            position=int(item.get("position") or 0),
            available=int(item.get("available_position") or 0),
            cost=format_report_number(item.get("cost_price")),
            latest=format_report_number(item.get("latest_price")),
            market=format_report_number(item.get("market_value")),
            pnl=format_report_number(item.get("floating_pnl")),
            pnl_pct=format_report_number(item.get("floating_pnl_pct")),
        ))
    lines.append("")
    lines.append("## 明日调整清单")
    lines.append("")
    for idx, action in enumerate(report.get("tomorrow_actions") or [], 1):
        prefix = "高" if action.get("priority") == "high" else "中"
        code_part = " {} {}".format(action.get("code"), action.get("name")) if action.get("code") else ""
        lines.append("{}. [{}]{}：{}".format(idx, prefix, code_part, action.get("title") or "复核"))
        lines.append("   - {}".format(action.get("detail") or ""))
    lines.append("")
    lines.append("## 数据缺口")
    lines.append("")
    for gap in report.get("data_gaps") or []:
        lines.append("- {}".format(gap))
    lines.append("")
    lines.append("## 本地学习边界")
    lines.append("")
    lines.append("- 本报告可以作为人工复盘文档和后续对照素材。")
    lines.append("- 只有 AI 正式盘后复盘通过质量门并写入 trading_memory.sqlite3 后，才允许影响后续排序权重。")
    lines.append("- 任何缺少委托/成交证据的结论都必须写成“推断”，不能写成真实成交记录。")
    lines.append("")
    return "\n".join(lines)


def format_report_number(value):
    # type: (Any) -> str
    number = normalize_number_or_zero(value)
    return "{:.2f}".format(number)


def build_trading_calendar_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    try:
        return check_trading_day("", Path(state.trading_calendar_path))
    except Exception as exc:
        return {
            "date": china_now_iso()[:10],
            "is_trading_day": False,
            "status": "calendar_error",
            "reason_code": "calendar_error",
            "reason": str(exc),
            "calendar_path": str(state.trading_calendar_path),
            "time_zone": CHINA_TIME_ZONE,
            "time_zone_label": CHINA_TIME_LABEL,
            "generated_at": china_now_iso(),
        }


def build_today_actions(state):
    # type: (DashboardState) -> Dict[str, Any]
    snapshot = state.snapshot()
    stocks = snapshot.get("stocks") or []
    snapshot_events = snapshot.get("events") or []
    quoted_count = 0
    source_counts = {}  # type: Dict[str, int]
    for stock in stocks:
        quote = stock.get("quote") if isinstance(stock.get("quote"), dict) else {}
        if is_valid_price(quote.get("latest_price")):
            quoted_count += 1
            source = str(quote.get("source") or "unknown")
            source_counts[source] = source_counts.get(source, 0) + 1

    readiness = build_premarket_readiness_cached(state)
    candidate_payload = candidate_payload_for_dashboard_cached(state)
    candidates = candidate_payload.get("candidates") or []
    candidate_meta = candidate_payload.get("metadata") or {}
    holdings = build_holdings_status_cached(state)
    daily_plan = build_daily_holding_plan_cached(state)
    snapshot_events, hidden_event_count = filter_events_for_daily_plan(snapshot_events, daily_plan)
    event_count = len(snapshot_events)
    portfolio = build_portfolio_recommendations_cached(state)
    trading_memory = build_trading_memory_status(state)
    actions = []  # type: List[Dict[str, Any]]

    if event_count > 0:
        event_sample = sample_event_names(snapshot_events)
        actions.append(
            build_today_action(
                "events",
                "查看推荐/持仓提醒",
                "warning",
                "当前推荐相关和真实持仓风控范围内有 {} 条本地提醒；已隐藏观察池/扩展/历史 {} 条，先确认是否影响今日持仓复核。".format(event_count, hidden_event_count),
                "eventsList",
                "查看提醒",
                "high",
                [
                    today_fact("事件数", event_count),
                    today_fact("已隐藏观察池/历史", hidden_event_count),
                    today_fact("最近", event_sample or "--"),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "events",
                "推荐/持仓提醒",
                "ready",
                "当前推荐相关和真实持仓风控范围内没有未处理提醒；观察池/扩展/历史提醒仍只保留在归档和复盘上下文。",
                "eventsList",
                "查看事件",
                "low",
                [
                    today_fact("事件数", 0),
                    today_fact("已隐藏观察池/历史", hidden_event_count),
                    today_fact("记录", "已清空/暂无"),
                ],
            )
        )

    holdings_freshness = str(holdings.get("freshness_status") or "")
    if not holdings.get("available"):
        actions.append(
            build_today_action(
                "holdings",
                "补充持仓快照",
                "warning",
                holdings.get("diagnostic_message") or "暂未读取到本地持仓快照；组合复核只能按观察池里的手填仓位估算。",
                "holdingsStatus",
                "去导入持仓",
                "high",
                [
                    today_fact("状态", holdings.get("freshness_label") or holdings.get("status") or "missing_snapshot"),
                    today_fact("路径", Path(str(holdings.get("path") or "")).name or "--"),
                    today_fact("替代", "CSV 粘贴导入"),
                ],
            )
        )
    elif holdings_freshness != "fresh":
        actions.append(
            build_today_action(
                "holdings",
                "更新持仓快照",
                "warning",
                holdings.get("diagnostic_message") or "当前持仓快照不是今天，建议更新后再做仓位判断。",
                "holdingsStatus",
                "去更新持仓",
                "high",
                [
                    today_fact("快照", holdings.get("freshness_label") or "--"),
                    today_fact("日期", holdings.get("snapshot_date") or "--"),
                    today_fact("持仓", int(holdings.get("position_count") or 0)),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "holdings",
                "持仓快照",
                "ready",
                holdings.get("diagnostic_message") or "已读取本地持仓快照：{} 只持仓，{} 只未匹配观察池。".format(int(holdings.get("position_count") or 0), int(holdings.get("unmatched_count") or 0)),
                "holdingsStatus",
                "查看持仓",
                "medium",
                [
                    today_fact("快照", holdings.get("freshness_label") or "今日持仓"),
                    today_fact("持仓", int(holdings.get("position_count") or 0)),
                    today_fact("匹配观察池", int(holdings.get("watchlist_match_count") or 0)),
                    today_fact("未匹配", int(holdings.get("unmatched_count") or 0)),
                ],
            )
        )

    pending_candidates = int(candidate_meta.get("pending_count") or 0)
    pending_candidate_names = sample_candidate_names(candidates, 3)
    if pending_candidates > 0:
        actions.append(
            build_today_action(
                "candidates",
                "处理候选样本",
                "warning",
                "今日候选里还有 {} 只未跟踪；候选本身会参加持仓计划排序，跟踪样本只用于本地记录，不会直接增加推荐仓位。".format(pending_candidates),
                "candidatesBody",
                "看样本池",
                "high",
                [
                    today_fact("待处理", pending_candidates),
                    today_fact("候选总数", int(candidate_meta.get("candidate_count") or 0)),
                    today_fact("样例", pending_candidate_names or "--"),
                ],
            )
        )
    elif int(candidate_meta.get("candidate_count") or 0) > 0:
        actions.append(
            build_today_action(
                "candidates",
                "候选样本池",
                "ready",
                "候选清单已生成，当前没有未跟踪项。",
                "candidatesBody",
                "查看样本池",
                "medium",
                [
                    today_fact("候选总数", int(candidate_meta.get("candidate_count") or 0)),
                    today_fact("已跟踪", int(candidate_meta.get("accepted_count") or 0)),
                    today_fact("已隐藏", int(candidate_meta.get("rejected_count") or 0)),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "candidates",
                "生成候选清单",
                "missing",
                "当前没有可用候选清单；先在盘前准备状态里查看刷新提示。",
                "premarketReadiness",
                "看盘前状态",
                "high",
                [
                    today_fact("候选总数", 0),
                    today_fact("刷新", "看盘前准备"),
                ],
            )
        )

    plan_summary = daily_plan.get("summary") or {}
    suggested_buy = int(plan_summary.get("suggested_buy") or 0)
    suggested_sell = int(plan_summary.get("suggested_sell") or 0)
    suggested_risk = int(plan_summary.get("suggested_risk") or 0)
    configured_buy = int(plan_summary.get("configured_buy") or 0)
    configured_sell = int(plan_summary.get("configured_sell") or 0)
    configured_risk = int(plan_summary.get("configured_risk") or 0)
    near_buy = int(plan_summary.get("near_or_reached_buy") or 0)
    near_sell = int(plan_summary.get("near_or_reached_sell") or 0)
    near_risk = int(plan_summary.get("near_or_reached_risk") or 0)
    plan_included = int(plan_summary.get("included_count") or len(daily_plan.get("items") or []))
    plan_source_total = int(plan_summary.get("source_total") or plan_included)
    plan_core_target = int(plan_summary.get("core_target") or HOLDING_PLAN_CORE_LIMIT)
    plan_max_items = int(plan_summary.get("max_items") or HOLDING_PLAN_MAX_ITEMS)
    plan_overflow = int(plan_summary.get("overflow_count") or 0)
    memory_summary = trading_memory.get("summary") if isinstance(trading_memory.get("summary"), dict) else {}
    today_plan_count = int(memory_summary.get("today_plan_count") or 0)
    suggested_plan_names = sample_daily_plan_suggestions(daily_plan.get("items") or [], 3)
    if near_buy > 0 or near_sell > 0 or near_risk > 0:
        actions.append(
            build_today_action(
                "daily_plan_hits",
                "持仓计划已接近",
                "warning",
                "有 {} 条买入观察、{} 条止盈观察、{} 条风控观察已接近或触达。".format(near_buy, near_sell, near_risk),
                "dailyPlanBody",
                "看持仓计划",
                "high",
                [
                    today_fact("席位/样本", "{} / {}".format(plan_included, plan_source_total)),
                    today_fact("核心/总上限", "{} / {}".format(plan_core_target, plan_max_items)),
                    today_fact("买入近/到", near_buy),
                    today_fact("止盈近/到", near_sell),
                    today_fact("风控近/到", near_risk),
                    today_fact("已配置", "{} / {} / {}".format(configured_buy, configured_sell, configured_risk)),
                ],
            )
        )
    elif (suggested_buy > configured_buy or suggested_sell > configured_sell or suggested_risk > configured_risk) and today_plan_count > 0:
        actions.append(
            build_today_action(
                "daily_plan",
                "持仓动作对照已提供",
                "ready",
                "系统已给出盘中对照：新增买入 {} 条、上行处理 {} 条、下行风控 {} 条；其中 {} 条已归档为今日计划。这里只做复核和触发对照，不生成交易指令。".format(
                    suggested_buy,
                    suggested_sell,
                    suggested_risk,
                    today_plan_count,
                ),
                "dailyPlanBody",
                "查看计划",
                "medium",
                [
                    today_fact("入选/来源", "{} / {}".format(plan_included, plan_source_total)),
                    today_fact("推荐持仓/复核上限", "{} / {}".format(plan_core_target, plan_max_items)),
                    today_fact("自动剔除", plan_overflow),
                    today_fact("扫描买/上行/下行", "{} / {} / {}".format(suggested_buy, suggested_sell, suggested_risk)),
                    today_fact("今日计划", today_plan_count),
                    today_fact("已存买/上行/下行", "{} / {} / {}".format(configured_buy, configured_sell, configured_risk)),
                    today_fact("样例", suggested_plan_names or "--"),
                ],
            )
        )
    elif suggested_buy > configured_buy or suggested_sell > configured_sell or suggested_risk > configured_risk:
        actions.append(
            build_today_action(
                "daily_plan",
                "复核今日持仓动作",
                "warning",
                "系统已给出盘中对照：新增买入 {} 条、上行处理 {} 条、下行风控 {} 条；先复核推荐持仓和真实持仓风险，不需要把它当成手动价格线编辑任务。".format(suggested_buy, suggested_sell, suggested_risk),
                "dailyPlanBody",
                "看持仓计划",
                "high",
                [
                    today_fact("入选/来源", "{} / {}".format(plan_included, plan_source_total)),
                    today_fact("推荐持仓/复核上限", "{} / {}".format(plan_core_target, plan_max_items)),
                    today_fact("自动剔除", plan_overflow),
                    today_fact("扫描买/上行/下行", "{} / {} / {}".format(suggested_buy, suggested_sell, suggested_risk)),
                    today_fact("已存买/上行/下行", "{} / {} / {}".format(configured_buy, configured_sell, configured_risk)),
                    today_fact("样例", suggested_plan_names or "--"),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "daily_plan",
                "今日持仓计划",
                "ready",
                "当前持仓计划没有需要立即处理的扫描建议或触发项。",
                "dailyPlanBody",
                "查看计划",
                "medium",
                [
                    today_fact("入选/来源", "{} / {}".format(plan_included, plan_source_total)),
                    today_fact("推荐持仓/复核上限", "{} / {}".format(plan_core_target, plan_max_items)),
                    today_fact("已存买/上行/下行", "{} / {} / {}".format(configured_buy, configured_sell, configured_risk)),
                    today_fact("近/到", "{} / {} / {}".format(near_buy, near_sell, near_risk)),
                ],
            )
        )

    readiness_status = str(readiness.get("overall_status") or "missing")
    readiness_checks = readiness.get("checks") or []
    readiness_attention = len([check for check in readiness_checks if check.get("status") != "ready"])
    premarket_facts = [
        today_fact("检查项", len(readiness_checks)),
        today_fact("需复核", readiness_attention),
        today_fact("交易日", (readiness.get("trading_calendar") or {}).get("date") or "--"),
    ]
    premarket_schedule = readiness.get("schedule") if isinstance(readiness.get("schedule"), dict) else {}
    premarket_schedule_health = premarket_schedule.get("health") if isinstance(premarket_schedule.get("health"), dict) else {}
    premarket_countdown = str(premarket_schedule_health.get("countdown_label") or "")
    if premarket_countdown:
        premarket_facts.append(today_fact("等待", premarket_countdown))
    if readiness_status == "ready":
        actions.append(
            build_today_action(
                "premarket",
                "盘前准备",
                "ready",
                readiness.get("message") or "盘前准备状态已就绪。",
                "premarketReadiness",
                "查看盘前",
                "medium",
                premarket_facts,
            )
        )
    else:
        actions.append(
            build_today_action(
                "premarket",
                "检查盘前准备",
                readiness_status,
                readiness.get("message") or "盘前准备还有项目需要复核。",
                "premarketReadiness",
                "看盘前状态",
                "high",
                premarket_facts,
            )
        )

    stock_count = len(stocks)
    source_summary = quote_source_summary(source_counts)
    if stock_count > 0 and quoted_count >= stock_count:
        actions.append(
            build_today_action(
                "quotes",
                "实时监控观察池",
                "ready",
                "观察池 {} 只，当前 {} 只有 QMT 快照或实时报价。".format(stock_count, quoted_count),
                "quotesBody",
                "看观察池",
                "medium",
                [
                    today_fact("报价覆盖", "{}/{}".format(quoted_count, stock_count)),
                    today_fact("来源", source_summary or "--"),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "quotes",
                "等待行情覆盖",
                "warning",
                "观察池 {} 只，当前 {} 只有报价；盘中请保持 QMT 和 miniquote 可用。".format(stock_count, quoted_count),
                "quotesBody",
                "看行情",
                "medium",
                [
                    today_fact("报价覆盖", "{}/{}".format(quoted_count, stock_count)),
                    today_fact("来源", source_summary or "--"),
                ],
            )
        )

    portfolio_summary = portfolio.get("summary") or {}
    high_portfolio = int(portfolio_summary.get("high") or 0)
    medium_portfolio = int(portfolio_summary.get("medium") or 0)
    risk_flags = portfolio_summary.get("risk_flags") or []
    risk_sample = "；".join(str(flag) for flag in risk_flags[:2])
    portfolio_review_memory = trading_memory_portfolio_review_status(trading_memory)
    portfolio_review_saved_today = bool(portfolio_review_memory.get("saved_today"))
    if high_portfolio > 0 or risk_flags:
        actions.append(
            build_today_action(
                "portfolio",
                "复核组合风险",
                "warning",
                "{} 条高优先级组合复核；{} 条风险提示。".format(high_portfolio, len(risk_flags)),
                "portfolioBody",
                "看组合",
                "high",
                [
                    today_fact("高/中优先", "{} / {}".format(high_portfolio, medium_portfolio)),
                    today_fact("待选候选", int(portfolio_summary.get("pending_candidates") or 0)),
                    today_fact("提示", risk_sample or "--"),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "portfolio",
                "组合复核",
                "ready",
                "当前没有高优先级组合风险提示。",
                "portfolioBody",
                "查看组合",
                "low",
                [
                    today_fact("高/中优先", "{} / {}".format(high_portfolio, medium_portfolio)),
                    today_fact("待选候选", int(portfolio_summary.get("pending_candidates") or 0)),
                ],
            )
        )

    if portfolio_review_saved_today:
        actions.append(
            build_today_action(
                "portfolio_review_memory",
                "组合复核已保存",
                "ready",
                "今天已经把当前组合复核保存到决策记忆，后续复盘和分析会带上这条记录。",
                "recordPortfolioReviewBtn",
                "查看保存入口",
                "low",
                [
                    today_fact("今日保存", int(portfolio_review_memory.get("count") or 1)),
                    today_fact("记忆匹配", int(portfolio_summary.get("memory_signal_count") or 0)),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "portfolio_review_memory",
                "保存组合复核",
                "warning",
                "组合复核已经生成；复核后点一次保存，系统会把今天的重点、风险和下一步观察写入本地决策记忆。",
                "recordPortfolioReviewBtn",
                "去保存复核",
                "medium",
                [
                    today_fact("高/中优先", "{} / {}".format(high_portfolio, medium_portfolio)),
                    today_fact("待选候选", int(portfolio_summary.get("pending_candidates") or 0)),
                    today_fact("今日保存", 0),
                ],
            )
        )

    memory_summary = trading_memory.get("summary") or {}
    memory_status = str(trading_memory.get("status") or "missing_db")
    if memory_status in ("missing_db", "missing_snapshot", "can_archive", "review_due", "read_error"):
        memory_card_status = "warning" if memory_status != "read_error" else "missing"
        actions.append(
            build_today_action(
                "trading_memory",
                "更新决策记忆",
                memory_card_status,
                trading_memory.get("message") or "决策记忆需要复核。",
                "tradingMemoryStatus",
                "看决策记忆",
                "medium",
                [
                    today_fact("建议/快照", "{}/{}".format(int(memory_summary.get("advice_count") or 0), int(memory_summary.get("snapshot_count") or 0))),
                    today_fact("今日计划", int(memory_summary.get("today_plan_count") or 0)),
                    today_fact("待复盘", int(memory_summary.get("due_review_count") or 0)),
                ],
            )
        )
    else:
        actions.append(
            build_today_action(
                "trading_memory",
                "决策记忆",
                "ready",
                trading_memory.get("message") or "决策记忆当前可用。",
                "tradingMemoryStatus",
                "查看记忆",
                "low",
                [
                    today_fact("建议/快照", "{}/{}".format(int(memory_summary.get("advice_count") or 0), int(memory_summary.get("snapshot_count") or 0))),
                    today_fact("计划/复盘", "{}/{}".format(int(memory_summary.get("plan_count") or 0), int(memory_summary.get("review_count") or 0))),
                ],
            )
        )

    actions = sorted(actions, key=today_action_sort_key)
    attention_count = len([item for item in actions if item.get("status") in ("warning", "missing")])
    if attention_count > 0:
        overall_status = "warning"
        overall_label = "今天还有 {} 项需要处理".format(attention_count)
        message = "按优先级从左到右处理即可；所有操作都是本地观察和配置，不会下单。"
    else:
        overall_status = "ready"
        overall_label = "今日看板状态顺畅"
        message = "盘前、观察池、持仓计划和组合复核当前没有明显待办。"

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall_status": overall_status,
        "overall_label": overall_label,
        "message": message,
        "attention_count": attention_count,
        "actions": actions,
        "disclaimer": "今日待办只汇总本地状态并定位页面区域，不执行命令、不读取交易密码、不生成交易指令。",
    }


def build_analysis_context(state):
    # type: (DashboardState) -> Dict[str, Any]
    snapshot = state.snapshot()
    stocks = snapshot.get("stocks") or []
    candidate_payload = candidate_payload_for_dashboard_cached(state)
    candidates = candidate_payload.get("candidates") or []
    candidate_meta = candidate_payload.get("metadata") or {}
    readiness = build_premarket_readiness_cached(state)
    brief = build_premarket_brief_payload(state)
    external = build_external_notes_status(state.external_notes_path, state.research_notes_path)
    holdings = build_holdings_status_cached(state)
    portfolio = build_portfolio_recommendations_cached(state)
    daily_plan = build_daily_holding_plan_cached(state)
    trading_memory = build_trading_memory_status(state)
    recent_events = snapshot.get("events") or []
    recent_events, hidden_recent_event_count = filter_events_for_daily_plan(recent_events, daily_plan)

    quoted_count = 0
    source_counts = {}  # type: Dict[str, int]
    watchlist_rows = []
    for stock in stocks:
        quote = stock.get("quote") if isinstance(stock.get("quote"), dict) else {}
        price = normalize_number_or_zero(quote.get("latest_price"))
        source = str(quote.get("source") or "waiting")
        if is_valid_price(price):
            quoted_count += 1
            source_counts[source] = source_counts.get(source, 0) + 1
        watchlist_rows.append(
            {
                "code": normalize_code(stock.get("code")),
                "name": stock.get("name") or stock.get("code") or "",
                "latest_price": price,
                "day_change_pct": quote.get("day_change_pct"),
                "source": source,
                "updated_at": quote.get("received_at") or quote.get("updated_at") or "",
                "cost_price": stock.get("cost_price"),
                "stop_loss": stock.get("stop_loss"),
                "target_price": stock.get("target_price"),
                "planned_buy_price": stock.get("planned_buy_price"),
                "planned_sell_price": stock.get("planned_sell_price"),
                "position": stock.get("position"),
                "notes": stock.get("notes") or "",
            }
        )

    portfolio_items = portfolio.get("items") or []
    focus_items = [
        compact_portfolio_item(item)
        for item in portfolio_items
        if item.get("priority") in ("high", "medium")
    ][:12]
    if not focus_items:
        focus_items = [compact_portfolio_item(item) for item in portfolio_items[:8]]

    pending_candidates = []
    for item in candidates:
        decision = item.get("decision") or {}
        decision_value = str(decision.get("decision") or "").lower()
        if item.get("in_watchlist") or decision_value in ("accepted", "rejected"):
            continue
        pending_candidates.append(compact_candidate_item(item))
        if len(pending_candidates) >= 10:
            break

    daily_items = []
    for item in (daily_plan.get("items") or []):
        daily_items.append(
            {
                "code": item.get("code"),
                "name": item.get("name"),
                "plan_rank": item.get("plan_rank"),
                "plan_core": item.get("plan_core"),
                "plan_source_label": item.get("plan_source_label"),
                "plan_reason": item.get("plan_reason"),
                "buy_allocation_eligible": item.get("buy_allocation_eligible"),
                "candidate_score": item.get("candidate_score"),
                "latest_price": item.get("latest_price"),
                "position": item.get("position"),
                "available_position": item.get("available_position"),
                "available_position_known": item.get("available_position_known"),
                "stop_loss": item.get("stop_loss"),
                "planned_buy_price": item.get("planned_buy_price"),
                "planned_sell_price": item.get("planned_sell_price"),
                "buy_status": (item.get("buy_plan") or {}).get("status"),
                "sell_status": (item.get("sell_plan") or {}).get("status"),
                "risk_status": (item.get("risk_plan") or {}).get("status"),
                "draft_buy": (item.get("suggestion") or {}).get("planned_buy_price"),
                "draft_buy_shares": (item.get("suggestion") or {}).get("buy_shares"),
                "draft_buy_value": (item.get("suggestion") or {}).get("planned_buy_value"),
                "draft_sell": (item.get("suggestion") or {}).get("planned_sell_price"),
                "draft_sell_shares": (item.get("suggestion") or {}).get("sell_shares"),
                "draft_sell_value": (item.get("suggestion") or {}).get("planned_sell_value"),
                "draft_risk": (item.get("suggestion") or {}).get("planned_risk_price"),
                "draft_risk_shares": (item.get("suggestion") or {}).get("risk_shares"),
                "draft_risk_value": (item.get("suggestion") or {}).get("planned_risk_value"),
                "draft_sell_available_position": (item.get("suggestion") or {}).get("available_position"),
                "draft_sell_available_position_known": (item.get("suggestion") or {}).get("available_position_known"),
                "preselection_evidence_score": item.get("preselection_evidence_score"),
                "preselection_rank_adjustment": item.get("preselection_rank_adjustment"),
                "preselection_evidence_confidence": item.get("preselection_evidence_confidence"),
                "preselection_conflict_count": item.get("preselection_conflict_count"),
                "preselection_needs_review_count": item.get("preselection_needs_review_count"),
                "preselection_missing_count": item.get("preselection_missing_count"),
                "preselection_adaptive_review_count": item.get("preselection_adaptive_review_count"),
                "preselection_adaptive_review_summary": item.get("preselection_adaptive_review_summary") or "",
                "adaptive_review_summary": item.get("adaptive_review_summary") or "",
                "adaptive_review_queue": (item.get("adaptive_review_queue") or [])[:3] if isinstance(item.get("adaptive_review_queue"), list) else [],
                "cross_evidence_blocker": item.get("cross_evidence_blocker") if isinstance(item.get("cross_evidence_blocker"), dict) else {},
                "activity_review": compact_daily_plan_activity_review_for_context(item.get("activity_review")),
                "position_reference": (item.get("position_advice") or {}).get("position_reference"),
                "notes": item.get("notes") or "",
            }
        )
    daily_recommended_items = [item for item in daily_items if item.get("plan_core")]
    daily_extended_review_items = [item for item in daily_items if not item.get("plan_core")]

    asset = holdings.get("asset") if isinstance(holdings.get("asset"), dict) else {}
    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "runtime": {
            "mode": snapshot.get("mode"),
            "status": snapshot.get("status"),
            "status_message": snapshot.get("status_message"),
            "server_time": snapshot.get("server_time"),
            "tick_count": snapshot.get("tick_count"),
            "stock_count": len(stocks),
            "quoted_count": quoted_count,
            "source_counts": source_counts,
        },
        "holdings": {
            "status": holdings.get("status"),
            "available": holdings.get("available"),
            "timestamp": holdings.get("timestamp"),
            "freshness_status": holdings.get("freshness_status"),
            "freshness_label": holdings.get("freshness_label"),
            "diagnostic_label": holdings.get("diagnostic_label"),
            "diagnostic_message": holdings.get("diagnostic_message"),
            "position_count": holdings.get("position_count"),
            "watchlist_match_count": holdings.get("watchlist_match_count"),
            "unmatched_count": holdings.get("unmatched_count"),
            "asset": {
                "market_value": asset.get("market_value"),
                "cash": asset.get("cash"),
                "total_asset": asset.get("total_asset"),
            },
        },
        "portfolio": {
            "summary": portfolio.get("summary") or {},
            "focus_items": focus_items,
            "disclaimer": portfolio.get("disclaimer"),
        },
        "daily_plan": {
            "summary": daily_plan.get("summary") or {},
            "items": daily_items,
            "recommended_items": daily_recommended_items,
            "extended_review_items": daily_extended_review_items,
            "boundary_note": "推荐持仓是每日小组合席位，不等同于观察池或 15 行总复核清单；扩展仅复核只作止盈/风控/证据复核。",
            "disclaimer": daily_plan.get("disclaimer"),
        },
        "trading_memory": {
            "status": trading_memory.get("status"),
            "label": trading_memory.get("label"),
            "summary": trading_memory.get("summary") or {},
            "latest_snapshot": (trading_memory.get("snapshots") or [{}])[0],
            "recent_advice": (trading_memory.get("advice") or [])[:5],
            "today_plans": [
                item
                for item in (trading_memory.get("plans") or [])
                if date_prefix_from_text(item.get("plan_date")) == china_now_iso()[:10]
            ][:5],
        },
        "candidates": {
            "metadata": candidate_meta,
            "pending_top": pending_candidates,
        },
        "premarket": {
            "readiness": {
                "overall_status": readiness.get("overall_status"),
                "overall_label": readiness.get("overall_label"),
                "message": readiness.get("message"),
            },
            "brief": {
                "id": brief.get("id"),
                "freshness_status": brief.get("freshness_status"),
                "freshness_label": brief.get("freshness_label"),
                "generated_at": brief.get("generated_at"),
                "summary": brief.get("summary") or "",
            },
            "external_notes": {
                "available": external.get("available"),
                "generated_at": external.get("generated_at"),
                "total_count": external.get("total_count"),
                "sections": external.get("sections") or {},
            },
        },
        "watchlist": watchlist_rows,
        "recent_events": recent_events[:8],
        "hidden_observation_event_count": hidden_recent_event_count,
        "disclaimer": "本分析上下文包只读读取本地行情、观察池、持仓快照、候选和盘前简报摘要，不读取账户密码，不产生交易指令。",
    }


def build_trading_memory_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    path = Path(state.trading_memory_db_path)
    today = china_now_iso()[:10]
    archive_target_date = trading_memory_archive_target_date(state)
    holdings = build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    enrich_holdings_status_with_memory_reference(holdings, state.trading_memory_db_path)
    commands = {
        "init": ".\\run_trading_memory.ps1 init",
        "archive_holdings": ".\\run_trading_memory.ps1 import-holdings-snapshot --input .\\holdings_snapshot.yaml --trading-date {}".format(archive_target_date),
        "record_advice": ".\\run_trading_memory.ps1 record-advice --title \"...\" --summary \"...\" --action-plan \"...\"",
    }
    base = {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "path": str(path),
        "exists": path.exists(),
        "available": False,
        "status": "missing_db",
        "label": "交易记忆未初始化",
        "message": "尚未发现 trading_memory.sqlite3；初始化后可展示最近建议、组合快照、计划和复盘。",
        "commands": commands,
        "summary": {
            "advice_count": 0,
            "snapshot_count": 0,
            "plan_count": 0,
            "review_count": 0,
            "due_review_count": 0,
            "today_plan_count": 0,
            "today_portfolio_review_count": 0,
            "reviewed_advice_count": 0,
            "archive_target_date": archive_target_date,
            "latest_snapshot_today": False,
            "target_snapshot_archived": False,
            "local_holdings_available": bool(holdings.get("available")),
        },
        "holdings_status": {
            "available": bool(holdings.get("available")),
            "status": holdings.get("status"),
            "timestamp": holdings.get("timestamp"),
            "position_count": holdings.get("position_count"),
            "market_value": (holdings.get("asset") or {}).get("market_value")
            if isinstance(holdings.get("asset"), dict)
            else None,
        },
        "advice": [],
        "snapshots": [],
        "plans": [],
        "reviews": [],
        "disclaimer": "决策记忆看板只读取本地交易记忆数据库和本地持仓快照状态，不读取券商账户，不调用 AI，不执行命令，也不生成交易指令。",
    }
    if not path.exists() or not path.is_file():
        return base

    try:
        advice = list_recent_advice(path, limit=20)
        snapshots = list_recent_portfolio_snapshots(path, limit=20)
        plans = list_recent_decision_plans(path, limit=50)
        reviews = list_recent_outcome_reviews(path, limit=20)
        memory_counts = get_trading_memory_counts(path, today)
    except Exception as exc:
        base.update(
            {
                "status": "read_error",
                "label": "交易记忆读取失败",
                "message": "交易记忆数据库读取失败：{}".format(exc),
            }
        )
        return base

    latest_snapshot = snapshots[0] if snapshots else {}
    latest_snapshot_today = date_prefix_from_text(latest_snapshot.get("trading_date")) == today if latest_snapshot else False
    latest_snapshot_today = bool(memory_counts.get("snapshot_count")) and latest_snapshot_today
    target_snapshot_archived = any(
        date_prefix_from_text(snapshot.get("trading_date")) == archive_target_date
        for snapshot in snapshots
        if isinstance(snapshot, dict)
    )
    today_plans = [item for item in plans if date_prefix_from_text(item.get("plan_date")) == today]
    today_portfolio_reviews = [item for item in advice if is_today_portfolio_review_advice(item, today)]
    reviewed_advice_ids = set()
    for review in reviews:
        review_advice_id = safe_int(review.get("related_advice_id"))
        if review_advice_id > 0:
            reviewed_advice_ids.add(review_advice_id)
    due_advice = [
        item
        for item in advice
        if memory_date_is_due(item.get("next_review_at"), today)
        and safe_int(item.get("id")) not in reviewed_advice_ids
    ]
    enriched_advice = []
    for item in advice:
        enriched = dict(item)
        advice_id = safe_int(enriched.get("id"))
        enriched["review_due"] = memory_date_is_due(enriched.get("next_review_at"), today)
        enriched["reviewed"] = advice_id in reviewed_advice_ids
        enriched_advice.append(enriched)
    local_holdings_available = bool(holdings.get("available"))

    if not snapshots and not local_holdings_available:
        status = "missing_snapshot"
        label = "缺少持仓快照"
        message = "还没有组合记忆快照，也没有可归档的本地持仓快照。先导入 holdings_snapshot.yaml 后再归档到交易记忆。"
    elif local_holdings_available and not target_snapshot_archived:
        status = "can_archive"
        label = "可归档{}持仓".format(archive_target_date)
        message = "本地持仓快照可用，但交易记忆里还没有 {} 的组合快照。".format(archive_target_date)
    elif due_advice or today_plans:
        status = "review_due"
        label = "有待复盘事项"
        message = "存在到期建议或今日计划，建议盘后记录执行结果和经验。"
    else:
        status = "ready"
        label = "决策记忆可用"
        message = "最近建议、组合快照、计划和复盘记录可在页面查看。"

    base.update(
        {
            "available": True,
            "status": status,
            "label": label,
            "message": message,
            "summary": {
                "advice_count": int(memory_counts.get("advice_count") or len(advice)),
                "snapshot_count": int(memory_counts.get("snapshot_count") or len(snapshots)),
                "plan_count": int(memory_counts.get("plan_count") or len(plans)),
                "review_count": int(memory_counts.get("review_count") or len(reviews)),
                "due_review_count": int(memory_counts.get("due_review_count") or len(due_advice)),
                "today_plan_count": int(memory_counts.get("today_plan_count") or len(today_plans)),
                "today_portfolio_review_count": int(memory_counts.get("today_portfolio_review_count") or len(today_portfolio_reviews)),
                "reviewed_advice_count": int(memory_counts.get("reviewed_advice_count") or len(reviewed_advice_ids)),
                "archive_target_date": archive_target_date,
                "latest_snapshot_today": latest_snapshot_today,
                "target_snapshot_archived": target_snapshot_archived,
                "local_holdings_available": local_holdings_available,
            },
            "advice": enriched_advice,
            "snapshots": snapshots,
            "plans": plans,
            "reviews": reviews[:6],
        }
    )
    return base


def trading_memory_portfolio_review_status(trading_memory):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    today = china_now_iso()[:10]
    summary = trading_memory.get("summary") if isinstance(trading_memory.get("summary"), dict) else {}
    advice = trading_memory.get("advice") if isinstance(trading_memory.get("advice"), list) else []
    matches = [item for item in advice if is_today_portfolio_review_advice(item, today)]
    summary_count = int(summary.get("today_portfolio_review_count") or 0)
    count = max(len(matches), summary_count)
    return {
        "saved_today": count > 0,
        "count": count,
        "latest": matches[0] if matches else {},
    }


def is_today_portfolio_review_advice(item, today):
    # type: (Dict[str, Any], str) -> bool
    if date_prefix_from_text(item.get("trading_date")) != today:
        return False
    source = str(item.get("source") or "")
    advice_type = str(item.get("advice_type") or "")
    tags = item.get("tags") if isinstance(item.get("tags"), list) else []
    return (
        source == "dashboard_portfolio_review"
        or advice_type == "portfolio_review"
        or "portfolio_review" in tags
    )


def memory_date_is_due(value, today):
    # type: (Any, str) -> bool
    prefix = date_prefix_from_text(value)
    return bool(prefix and prefix <= today)


def safe_int(value, default=0):
    # type: (Any, int) -> int
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def compact_portfolio_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "priority": item.get("priority"),
        "category": item.get("category"),
        "code": item.get("code"),
        "name": item.get("name"),
        "action": item.get("action"),
        "price": item.get("price"),
        "position_reference": item.get("position_reference"),
        "score": item.get("score"),
        "reason": item.get("reason"),
        "memory_signal_text": item.get("memory_signal_text"),
        "memory_signal_count": item.get("memory_signal_count"),
        "next_step": item.get("next_step"),
    }


def compact_candidate_item(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    reasons = item.get("reasons") or []
    if not isinstance(reasons, list):
        reasons = []
    return {
        "code": normalize_code(item.get("code")),
        "name": item.get("name") or item.get("code") or "",
        "score": item.get("score"),
        "close": item.get("close"),
        "pct_5d": item.get("pct_5d"),
        "pct_20d": item.get("pct_20d"),
        "pct_60d": item.get("pct_60d"),
        "volatility_20d": item.get("volatility_20d"),
        "reasons": reasons[:4],
        "reason_tags": item.get("reason_tags") or [],
    }


def build_today_action(key, title, status, detail, target_id, button_label, priority, facts=None):
    # type: (str, str, str, str, str, str, str, Any) -> Dict[str, Any]
    return {
        "key": key,
        "title": title,
        "status": status,
        "status_label": today_action_status_label(status),
        "detail": detail,
        "target_id": target_id,
        "button_label": button_label,
        "priority": priority,
        "facts": facts or [],
    }


def today_fact(label, value):
    # type: (str, Any) -> Dict[str, str]
    return {"label": str(label), "value": str(value)}


def progress_fact(label, value):
    # type: (str, Any) -> Dict[str, str]
    return {"label": str(label), "value": str(value)}


def build_progress_item(key, title, status, status_label, detail, target_id, button_label, facts=None):
    # type: (str, str, str, str, str, str, str, Any) -> Dict[str, Any]
    return {
        "key": key,
        "title": title,
        "status": status,
        "status_label": status_label or goal_progress_status_label(status),
        "detail": detail,
        "target_id": target_id,
        "button_label": button_label,
        "facts": facts or [],
    }


def goal_progress_status_label(status):
    # type: (str) -> str
    labels = {
        "ready": "已就绪",
        "warning": "需补充",
        "missing": "缺资料",
    }
    return labels.get(status, status or "--")


def quote_coverage_from_snapshot(snapshot):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    stocks = snapshot.get("stocks") or []
    quoted_count = 0
    source_counts = {}  # type: Dict[str, int]
    for stock in stocks:
        quote = stock.get("quote") if isinstance(stock.get("quote"), dict) else {}
        if is_valid_price(quote.get("latest_price")):
            quoted_count += 1
            source = str(quote.get("source") or "unknown")
            source_counts[source] = source_counts.get(source, 0) + 1
    return {
        "stock_count": len(stocks),
        "quoted_count": quoted_count,
        "source_counts": source_counts,
    }


def build_goal_research_run_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    try:
        recent_runs = list_recent_analysis_runs(state.db_path, limit=1)
    except Exception:
        recent_runs = []
    latest_run = recent_runs[0] if recent_runs else {}
    progress = latest_research_progress_light(state.db_path)
    stock_count = int(latest_run.get("stock_count") or progress.get("total_count") or stock_universe_count_light(state.db_path))
    bars_count = int(latest_run.get("bars_count") or 0)
    completed = bool(progress.get("completed"))
    total = int(progress.get("total_count") or 0)
    next_offset = int(progress.get("next_offset") or 0)
    coverage = {}
    if stock_count >= 5000 and bars_count >= 10000000:
        coverage = {
            "status": "ready",
            "label": "长期覆盖达标",
            "message": "目标进度使用轻量研究快照：最近分析 run 显示全市场长期历史数据已达到阶段覆盖目标。",
            "long_history_coverage_pct": "达标",
            "completion_target_pct": 95,
        }
    elif stock_count >= 5000 and bars_count > 0:
        coverage = {
            "status": "warning",
            "label": "阶段可用",
            "message": "目标进度使用轻量研究快照：已有全市场研究数据，但完整覆盖率请看研究运行状态面板。",
            "long_history_coverage_pct": "--",
            "completion_target_pct": 95,
        }
    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "research": {
            "stock_count": stock_count,
            "daily_bars_count": bars_count,
            "latest_run": latest_run,
            "candidate_count": int(latest_run.get("candidate_count") or 0),
            "latest_progress": progress,
        },
        "recent_runs": recent_runs,
        "daily_bar_range": {
            "first_trade_date": "--",
            "latest_trade_date": "--",
            "trade_date_count": 0,
        },
        "coverage": coverage,
        "pipeline": build_pipeline_status(
            state.pipeline_log_dir,
            state.premarket_report_dir,
            state.external_notes_path,
        ),
        "lightweight": True,
    }


def latest_research_progress_light(db_path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    try:
        with sqlite3.connect(str(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT job_key, sector, days, start_time, end_time, limit_count,
                       total_count, next_offset, batch_size, completed, updated_at, notes
                FROM research_sync_progress
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ).fetchone()
        return dict(row) if row else {}
    except Exception:
        return {}


def stock_universe_count_light(db_path):
    # type: (Union[str, Path]) -> int
    try:
        with sqlite3.connect(str(db_path)) as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM stock_universe").fetchone()
        return int(row[0] if row else 0)
    except Exception:
        return 0


def build_goal_premarket_readiness(state):
    # type: (DashboardState) -> Dict[str, Any]
    current_calendar = build_trading_calendar_status(state)
    target_context = build_premarket_target_context(state, current_calendar)
    today = str(target_context.get("current_china_date") or china_now_iso()[:10])
    target_date = str(target_context.get("target_premarket_date") or today)
    target_calendar = target_context.get("target_calendar") or current_calendar
    candidates = candidate_payload_for_dashboard_cached(state)
    candidate_meta = candidates.get("metadata") or {}
    brief = build_premarket_brief_payload(state, target_date)
    frozen_plan = build_frozen_holding_plan_status(state)
    external = build_external_notes_status(state.external_notes_path, state.research_notes_path)
    activity_context = load_decision_activity_context(DEFAULT_TRADING_ACTIVITY_SNAPSHOT)
    research_status = build_goal_research_run_status(state)
    schedule = build_schedule_status_cached(state, research_status.get("pipeline"))
    checks = [
        build_trading_day_readiness_check(target_calendar),
        build_candidate_readiness_check(candidate_meta, target_date),
        build_brief_readiness_check(brief),
        build_holding_plan_readiness_check(frozen_plan),
        build_external_notes_readiness_check(external, target_date),
        build_activity_evidence_readiness_check(activity_context, target_date),
        build_research_readiness_check(research_status, target_date),
        build_schedule_readiness_check(schedule),
    ]
    blocking = [check for check in checks if check.get("critical") and check.get("status") == "missing"]
    warnings = [check for check in checks if check.get("status") != "ready"]
    if blocking:
        overall_status = "missing"
        blocking_keys = set(str(check.get("key") or "") for check in blocking)
        brief_ai_status = str(brief.get("ai_status") or "missing")
        frozen_ai_status = str(frozen_plan.get("ai_status") or "missing")
        frozen_quality = str(frozen_plan.get("holding_snapshot_quality") or "").strip()
        frozen_quality_current = bool(frozen_plan.get("holding_snapshot_quality_package_current"))
        frozen_holding_usable = bool(frozen_plan.get("holding_snapshot_available"))
        frozen_quality_issue = ""
        if frozen_ai_status == "ok" and not frozen_quality_current:
            frozen_quality_issue = "AI 已 ok，但冻结计划缺少持仓快照质量包，属于旧 schema。"
        elif frozen_ai_status == "ok" and not frozen_holding_usable:
            frozen_quality_issue = "AI 已 ok，但持仓快照质量 {} 不可用。".format(frozen_quality or "--")
        if "frozen_holding_plan" in blocking_keys and "brief" in blocking_keys:
            overall_label = "AI盘前门槛缺口"
            message = "盘前简报 AI={}，冻结持仓计划 AI={}；不能把本地草稿当作正式盘前计划。".format(
                brief_ai_status,
                frozen_ai_status,
            )
        elif "frozen_holding_plan" in blocking_keys:
            if frozen_quality_issue:
                overall_label = "冻结计划质量缺口"
                message = "{} 持仓建议仍是本地草稿，需刷新有效持仓快照并重生成正式计划。".format(frozen_quality_issue)
            else:
                overall_label = "AI冻结缺口"
                message = "目标日冻结持仓计划尚未通过 AI 复核（AI={}）；持仓建议仍是本地草稿。".format(frozen_ai_status)
        elif "brief" in blocking_keys:
            overall_label = "AI简报缺口"
            message = "盘前简报缺失或尚未通过 AI 复核（AI={}）；正式盘前信息不可用。".format(brief_ai_status)
        else:
            overall_label = "盘前准备有缺口"
            message = "候选清单、盘前简报或研究数据还没有准备完整。"
    elif warnings:
        overall_status = "warning"
        overall_label, message = summarize_premarket_warning(checks, target_date, today)
    else:
        overall_status = "ready"
        overall_label = "盘前准备就绪"
        message = "今日候选、盘前简报、外部线索、研究数据和定时状态都已准备。"
    return {
        "generated_at": china_now_iso(),
        "time_zone": CHINA_TIME_ZONE,
        "time_zone_label": CHINA_TIME_LABEL,
        "current_china_date": today,
        "target_premarket_date": target_date,
        "premarket_target": target_context,
        "overall_status": overall_status,
        "overall_label": overall_label,
        "message": message,
        "trading_calendar": target_calendar,
        "current_trading_calendar": current_calendar,
        "manual_job": build_premarket_job_status(state),
        "brief": brief,
        "schedule": schedule,
        "activity_evidence": activity_context.get("activity_evidence") or {},
        "frozen_holding_plan": frozen_plan,
        "checks": checks,
        "lightweight": True,
    }


def build_goal_progress(state):
    # type: (DashboardState) -> Dict[str, Any]
    snapshot = state.snapshot()
    stocks = snapshot.get("stocks") or []
    quote_coverage = quote_coverage_from_snapshot(snapshot)
    research_run = build_goal_research_run_status(state)
    research = research_run.get("research") or {}
    daily_range = research_run.get("daily_bar_range") or {}
    progress = research.get("latest_progress") or {}
    coverage = research_run.get("coverage") or {}
    premarket = build_goal_premarket_readiness(state)
    candidate_payload = candidate_payload_for_dashboard_cached(state)
    candidate_meta = candidate_payload.get("metadata") or {}
    daily_plan = build_daily_holding_plan_cached(state)
    holdings = build_holdings_status_cached(state)
    portfolio_summary = build_goal_portfolio_summary(stocks, holdings, candidate_meta)
    trading_memory = build_trading_memory_status(state)
    memory_summary = trading_memory.get("summary") if isinstance(trading_memory.get("summary"), dict) else {}
    postmarket_target = build_postmarket_target_context(
        state,
        {"trading_date": premarket.get("target_premarket_date") or ""},
    )
    postmarket_report = load_postmarket_review_report_status(postmarket_target)

    items = [
        build_goal_history_item(research, daily_range, progress, coverage),
        build_goal_premarket_item(premarket),
        build_goal_candidates_item(candidate_meta),
        build_goal_watchlist_item(stocks),
        build_goal_realtime_item(snapshot, quote_coverage),
        build_goal_holding_plan_item(daily_plan, memory_summary),
        build_goal_holdings_item(holdings, portfolio_summary),
        build_goal_decision_basis_item(daily_plan),
        build_goal_activity_evidence_item(daily_plan, premarket),
        build_goal_postmarket_learning_item(daily_plan, trading_memory, postmarket_target, postmarket_report),
    ]

    missing_count = len([item for item in items if item.get("status") == "missing"])
    warning_count = len([item for item in items if item.get("status") == "warning"])
    ready_count = len([item for item in items if item.get("status") == "ready"])

    progress_overall = summarize_goal_progress_overall(items, ready_count, warning_count, missing_count)

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "overall_status": progress_overall.get("overall_status"),
        "overall_label": progress_overall.get("overall_label"),
        "message": progress_overall.get("message"),
        "operational_status": progress_overall.get("operational_status"),
        "ready_count": ready_count,
        "warning_count": warning_count,
        "missing_count": missing_count,
        "items": items,
        "disclaimer": "目标进度只读取本地项目状态和行情/研究/快照结果；不查询交易密码、不调用 AI、不生成交易指令。",
    }


def summarize_goal_progress_overall(items, ready_count, warning_count, missing_count):
    # type: (List[Dict[str, Any]], int, int, int) -> Dict[str, Any]
    by_key = {}
    for item in items or []:
        if isinstance(item, dict):
            by_key[str(item.get("key") or "")] = item
    warning_keys = [str(item.get("key") or "") for item in items or [] if item.get("status") == "warning"]
    missing_keys = [str(item.get("key") or "") for item in items or [] if item.get("status") == "missing"]

    def item_ready(key):
        item = by_key.get(key) or {}
        return item.get("status") == "ready"

    def item_usable_warning(key):
        item = by_key.get(key) or {}
        if item.get("status") == "ready":
            return True
        if item.get("status") != "warning":
            return False
        text = "{} {}".format(item.get("status_label") or "", item.get("detail") or "")
        return "可用" in text or "未到盘后" in text

    premarket_usable = item_usable_warning("premarket")
    base_loop_usable = bool(
        missing_count == 0
        and item_ready("history")
        and item_ready("candidates")
        and item_ready("watchlist")
        and item_ready("realtime")
        and item_ready("holding_plan")
        and item_ready("holdings")
        and premarket_usable
    )
    waiting_for_postmarket_window = bool(
        (by_key.get("postmarket_learning") or {}).get("status") == "warning"
        and "未到盘后" in "{} {}".format(
            (by_key.get("postmarket_learning") or {}).get("status_label") or "",
            (by_key.get("postmarket_learning") or {}).get("detail") or "",
        )
    )
    waiting_for_qmt_activity_service = bool("activity_evidence" in warning_keys or "activity_evidence" in missing_keys)

    if missing_count:
        overall_status = "warning"
        overall_label = "还有 {} 项缺关键资料".format(missing_count)
        message = "先处理缺资料项；当前面板只汇总本地状态，不会下单、不会读取交易密码。"
    elif warning_count and base_loop_usable:
        overall_status = "warning"
        overall_label = "基础闭环可用，校准/盘后待完成"
        message = "行情、持仓、精选持仓计划和正式盘前计划可用；黄色项主要是外部/委托成交校准、历史活动样本或 15:30 后盘后学习，不代表今天不能看盘。"
    elif warning_count:
        overall_status = "warning"
        overall_label = "{} 项可用但需要复核".format(warning_count)
        message = "当前没有硬缺口，但部分证据或时间窗口仍需复核；卡片里会说明哪些是数据权限/时点问题。"
    else:
        overall_status = "ready"
        overall_label = "{} 项目标当前均已就绪".format(len(items or []))
        message = "历史、盘前、候选、观察池、行情、持仓计划、持仓组合、多证据互证、委托/成交证据和盘后学习流程都已有可用状态。"

    return {
        "overall_status": overall_status,
        "overall_label": overall_label,
        "message": message,
        "operational_status": {
            "base_loop_usable": base_loop_usable,
            "premarket_usable": premarket_usable,
            "warning_keys": warning_keys,
            "missing_keys": missing_keys,
            "waiting_for_postmarket_window": waiting_for_postmarket_window,
            "waiting_for_qmt_activity_service": waiting_for_qmt_activity_service,
            "ready_count": ready_count,
            "warning_count": warning_count,
            "missing_count": missing_count,
        },
    }


def build_goal_history_item(research, daily_range, progress, coverage=None):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Any) -> Dict[str, Any]
    coverage = coverage if isinstance(coverage, dict) else {}
    stock_count = int(research.get("stock_count") or 0)
    bars_count = int(research.get("daily_bars_count") or 0)
    trade_date_count = int(daily_range.get("trade_date_count") or 0)
    first_date = str(daily_range.get("first_trade_date") or "--")
    latest_date = str(daily_range.get("latest_trade_date") or "--")
    total = int(progress.get("total_count") or 0)
    next_offset = int(progress.get("next_offset") or 0)
    completed = bool(progress.get("completed"))
    coverage_status = str(coverage.get("status") or "")
    coverage_label = str(coverage.get("label") or "")
    if coverage_status == "ready":
        status = "ready"
        status_label = coverage_label or "长期覆盖达标"
        detail = coverage.get("message") or "长期历史覆盖已达到当前本地目标。"
    elif stock_count >= 5000 and bars_count > 0:
        status = "warning"
        status_label = coverage_label or "阶段可用"
        detail = coverage.get("message") or "已覆盖全市场候选扫描所需的阶段数据，但当前主要是近期窗口，后续仍可扩展多年历史。"
    elif stock_count > 0 and bars_count > 0:
        status = "warning"
        status_label = "部分可用"
        detail = "研究库已有数据，但覆盖范围还需要继续同步。"
    else:
        status = "missing"
        status_label = "待同步"
        detail = "还没有可用的本地历史研究数据，先运行盘前流水线或研究同步。"
    progress_text = "{}/{}".format(next_offset, total) if total else "--"
    if completed and total:
        progress_text = "{}/{} 完成".format(total, total)
    return build_progress_item(
        "history",
        "1. 历史全市场研究",
        status,
        status_label,
        detail,
        "researchRunStatus",
        "看研究状态",
        [
            progress_fact("股票数", stock_count),
            progress_fact("日线数", bars_count),
            progress_fact("交易日", trade_date_count),
            progress_fact("区间", "{} 至 {}".format(first_date, latest_date)),
            progress_fact("同步", progress_text),
            progress_fact("长期覆盖", "{}% / 目标 {}%".format(coverage.get("long_history_coverage_pct", "--"), coverage.get("completion_target_pct", "--"))),
        ],
    )


def build_goal_premarket_item(premarket):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    checks = premarket.get("checks") or []
    attention = len([check for check in checks if check.get("status") != "ready"])
    status = str(premarket.get("overall_status") or "missing")
    if status not in ("ready", "warning", "missing"):
        status = "warning"
    facts = [
        progress_fact("检查项", len(checks)),
        progress_fact("需复核", attention),
        progress_fact("日期", (premarket.get("trading_calendar") or {}).get("date") or "--"),
    ]
    brief = premarket.get("brief") if isinstance(premarket.get("brief"), dict) else {}
    brief_check = next((check for check in checks if str(check.get("key") or "") == "brief"), {})
    brief_ai = str(brief.get("ai_status") or "missing")
    brief_id = brief.get("id")
    brief_official = bool(brief.get("official_brief"))
    if status != "ready" or brief_id or brief_ai != "missing":
        facts.append(progress_fact("简报AI", "ok" if brief_official and brief_ai == "ok" else brief_ai))
    frozen_plan = premarket.get("frozen_holding_plan") if isinstance(premarket.get("frozen_holding_plan"), dict) else {}
    frozen_check = next((check for check in checks if str(check.get("key") or "") == "frozen_holding_plan"), {})
    frozen_ai = str(frozen_plan.get("ai_status") or "missing")
    frozen_quality = str(frozen_plan.get("holding_snapshot_quality") or "").strip()
    frozen_quality_current = bool(frozen_plan.get("holding_snapshot_quality_package_current"))
    frozen_holding_usable = bool(frozen_plan.get("holding_snapshot_available"))
    frozen_target = str(frozen_plan.get("target_date") or "").strip()
    frozen_ok = bool(frozen_target and frozen_ai == "ok" and frozen_quality_current and frozen_holding_usable)
    if frozen_target or frozen_ai != "missing":
        facts.append(progress_fact("冻结AI", frozen_ai))
        facts.append(progress_fact("冻结日", frozen_target or "--"))
        facts.append(progress_fact("持仓质量", frozen_quality or "--"))
    label = premarket.get("overall_label") or ""
    detail = premarket.get("message") or "盘前准备状态暂不可用。"
    critical_attention = [
        check for check in checks
        if check.get("status") != "ready" and bool(check.get("critical"))
    ]
    if status == "warning" and not critical_attention and (
        "正式盘前计划可用" in label
        or (brief_official and brief_ai == "ok" and frozen_ok)
    ):
        status = "ready"
        label = "正式计划可用"
        detail = "{} 校准/外部线索警示保留在盘前准备和活动证据卡片中，不重复当成盘前硬缺口。".format(detail)
    if status == "missing":
        brief_missing = isinstance(brief_check, dict) and brief_check.get("status") == "missing"
        frozen_missing = isinstance(frozen_check, dict) and frozen_check.get("status") == "missing"
        if brief_missing and frozen_missing:
            label = "AI盘前门槛缺口"
            detail = "盘前简报 AI={}，冻结持仓计划 AI={}；盘前报告和持仓建议仍按草稿处理。".format(brief_ai, frozen_ai)
        elif frozen_missing:
            if frozen_ai == "ok" and not frozen_quality_current:
                label = "冻结计划质量缺口"
                detail = "正式冻结持仓计划 AI 已 ok，但缺少持仓快照质量包，属于旧 schema；盘前报告和持仓建议仍按草稿处理。"
            elif frozen_ai == "ok" and not frozen_holding_usable:
                label = "冻结计划质量缺口"
                detail = "正式冻结持仓计划 AI 已 ok，但持仓快照质量 {} 不可用；盘前报告和持仓建议仍按草稿处理。".format(frozen_quality or "--")
            else:
                label = "AI冻结缺口" if label == "盘前准备有缺口" else label
                detail = "正式冻结持仓计划未通过 AI 复核（AI={}）；盘前报告和持仓建议仍按草稿处理。".format(frozen_ai)
        elif brief_missing:
            label = "AI简报缺口" if label == "盘前准备有缺口" else label
            detail = "盘前简报未通过 AI 复核（AI={}）；正式盘前报告仍不可用。".format(brief_ai)
    schedule = premarket.get("schedule") if isinstance(premarket.get("schedule"), dict) else {}
    schedule_task = schedule.get("task") if isinstance(schedule.get("task"), dict) else {}
    schedule_health = schedule.get("health") if isinstance(schedule.get("health"), dict) else {}
    countdown = str(schedule_health.get("countdown_label") or "")
    next_run = str(schedule_task.get("next_run_time_china") or "")
    if countdown:
        facts.append(progress_fact("等待", countdown))
    elif next_run:
        facts.append(progress_fact("下次时间", next_run))
    return build_progress_item(
        "premarket",
        "2. 每日盘前信息",
        status,
        label,
        detail,
        "premarketReadiness",
        "看盘前状态",
        facts,
    )


def build_goal_candidates_item(candidate_meta):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    candidate_count = int(candidate_meta.get("candidate_count") or 0)
    pending_count = int(candidate_meta.get("pending_count") or 0)
    freshness = str(candidate_meta.get("freshness_status") or "unknown")
    if candidate_count <= 0:
        status = "missing"
        status_label = "待生成"
        detail = "还没有可用候选清单，先运行盘前刷新或候选刷新。"
    elif freshness == "fresh":
        status = "ready"
        status_label = "今日候选"
        detail = "今日候选已生成，会自动参加持仓计划排序；候选面板里的跟踪只是写入本地观察池。"
    else:
        status = "warning"
        status_label = candidate_meta.get("freshness_label") or "需刷新"
        detail = "候选清单可用，但时间可能不是今天，盘前可以刷新一次。"
    return build_progress_item(
        "candidates",
        "3. 自动分析候选",
        status,
        status_label,
        detail,
        "candidatesBody",
        "看候选",
        [
            progress_fact("候选", candidate_count),
            progress_fact("未跟踪", pending_count),
            progress_fact("已跟踪", int(candidate_meta.get("accepted_count") or 0)),
            progress_fact("生成", candidate_meta.get("generated_at") or "--"),
        ],
    )


def build_goal_watchlist_item(stocks):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    stock_count = len(stocks)
    if stock_count > 0:
        status = "ready"
        status_label = "可编辑"
        detail = "本地观察池已加载，前端可直接改代码、成本、止损、目标、观察价、仓位和备注。"
    else:
        status = "missing"
        status_label = "空观察池"
        detail = "还没有本地观察池，先在观察池设置里添加股票。"
    return build_progress_item(
        "watchlist",
        "4. 交互式观察池",
        status,
        status_label,
        detail,
        "editorBody",
        "编辑观察池",
        [
            progress_fact("观察池", stock_count),
            progress_fact("存储", Path(str(DEFAULT_WATCHLIST)).name),
        ],
    )


def qmt_runtime_quote_diagnostic_summary(path=DEFAULT_QMT_RUNTIME_REPORT):
    # type: (Path) -> Dict[str, Any]
    try:
        with Path(path).open("r", encoding="utf-8") as file:
            report = yaml.safe_load(file) or {}
    except Exception:
        return {}
    if not isinstance(report, dict):
        return {}
    quote = report.get("quote_runtime") if isinstance(report.get("quote_runtime"), dict) else {}
    safety = report.get("safety_boundary") if isinstance(report.get("safety_boundary"), dict) else {}
    safety_ready = (
        safety.get("read_only") is True
        and safety.get("does_not_query_accounts") is True
        and safety.get("does_not_read_orders") is True
        and safety.get("does_not_read_trades") is True
        and safety.get("does_not_create_orders") is True
        and safety.get("does_not_cancel_orders") is True
    )
    quote_status = str(quote.get("status") or "")
    quote_ready = bool(safety_ready and quote_status in ("ready", "warning"))
    return {
        "ready": quote_ready,
        "status": quote_status,
        "label": quote.get("label") or "",
        "generated_at": report.get("generated_at") or "",
        "snapshot_ok": bool(quote.get("snapshot_ok")),
        "subscribe_ok": bool(quote.get("subscribe_ok")),
        "quote_service_online": bool(quote.get("quote_service_online")),
        "path": str(path),
    }


def build_goal_realtime_item(snapshot, quote_coverage):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    stock_count = int(quote_coverage.get("stock_count") or 0)
    quoted_count = int(quote_coverage.get("quoted_count") or 0)
    source_counts = quote_coverage.get("source_counts") or {}
    source_summary = quote_source_summary(source_counts)
    runtime_diag = qmt_runtime_quote_diagnostic_summary() if str(snapshot.get("mode") or "") == "direct" else {}
    if stock_count > 0 and quoted_count >= stock_count:
        status = "ready"
        status_label = "已接入"
        detail = "观察池标的当前都有 QMT 快照或实时报价；盘中会继续等待实时 tick。"
    elif quoted_count > 0:
        status = "warning"
        status_label = "部分报价"
        detail = "部分观察池标的有报价，盘中请保持 QMT 与 miniquote 可用。"
    elif runtime_diag.get("ready"):
        status = "ready"
        status_label = "诊断可用"
        detail = "本地 direct 审计不会启动行情订阅；已有只读 QMT runtime 诊断证明行情路径可用，实时 tick 以运行中的网页看板为准。"
    else:
        status = "missing"
        status_label = "等待报价"
        detail = "当前没有可用报价；如果是收盘后，请确认 QMT 快照服务仍可用。"
    facts = [
        progress_fact("覆盖", "{}/{}".format(quoted_count, stock_count)),
        progress_fact("来源", source_summary or "--"),
        progress_fact("模式", snapshot.get("mode") or "--"),
        progress_fact("tick", snapshot.get("tick_count") or 0),
    ]
    if runtime_diag:
        facts.extend([
            progress_fact("诊断", runtime_diag.get("status") or "--"),
            progress_fact("快照/订阅", "{}/{}".format(
                "ok" if runtime_diag.get("snapshot_ok") else "--",
                "ok" if runtime_diag.get("subscribe_ok") else "--",
            )),
            progress_fact("诊断时间", runtime_diag.get("generated_at") or "--"),
        ])
    return build_progress_item(
        "realtime",
        "5. 实时监控观察池",
        status,
        status_label,
        detail,
        "quotesBody",
        "看行情",
        facts,
    )


def build_goal_holding_plan_item(daily_plan, memory_summary=None):
    # type: (Dict[str, Any], Any) -> Dict[str, Any]
    memory_summary = memory_summary if isinstance(memory_summary, dict) else {}
    summary = daily_plan.get("summary") or {}
    configured_buy = int(summary.get("configured_buy") or 0)
    configured_sell = int(summary.get("configured_sell") or 0)
    configured_risk = int(summary.get("configured_risk") or 0)
    suggested_buy = int(summary.get("suggested_buy") or 0)
    suggested_sell = int(summary.get("suggested_sell") or 0)
    suggested_risk = int(summary.get("suggested_risk") or 0)
    today_plan_count = int(memory_summary.get("today_plan_count") or 0)
    row_count = len(daily_plan.get("items") or [])
    plan_included = int(summary.get("included_count") or row_count)
    plan_source_total = int(summary.get("source_total") or plan_included)
    plan_core_target = int(summary.get("core_target") or HOLDING_PLAN_CORE_LIMIT)
    plan_max_items = int(summary.get("max_items") or HOLDING_PLAN_MAX_ITEMS)
    plan_overflow = int(summary.get("overflow_count") or 0)
    frozen_plan = summary.get("official_frozen_plan") if isinstance(summary.get("official_frozen_plan"), dict) else {}
    frozen_available = bool(frozen_plan.get("available"))
    frozen_official = bool(frozen_plan.get("official_manual_reference"))
    frozen_ai_status = str(frozen_plan.get("ai_status") or "missing")
    frozen_quality = str(frozen_plan.get("holding_snapshot_quality") or "").strip()
    frozen_quality_current = bool(frozen_plan.get("holding_snapshot_quality_package_current"))
    frozen_holding_usable = bool(frozen_plan.get("holding_snapshot_available"))
    frozen_target = str(frozen_plan.get("target_date") or "").strip()
    frozen_ok = bool(frozen_available and frozen_official and frozen_ai_status == "ok")
    local_line_count = configured_buy + configured_sell + configured_risk
    local_suggestion_count = suggested_buy + suggested_sell + suggested_risk
    if frozen_ok:
        status = "ready"
        status_label = "AI已冻结"
        detail = "目标日 {} 的冻结持仓计划已通过 AI 复核；盘中实时表只作为触发对照、持仓动作复核和本地观察配置入口。".format(frozen_target or "--")
    elif row_count > 0:
        status = "warning"
        status_label = "本地草稿"
        if local_line_count > 0:
            local_hint = "已有本地观察配置"
        elif local_suggestion_count > 0 and today_plan_count > 0:
            local_hint = "已有本地扫描建议和本地计划归档"
        elif local_suggestion_count > 0:
            local_hint = "已有本地扫描建议"
        else:
            local_hint = "持仓计划面板可用"
        detail = "{}，但目标日 {} 的正式冻结持仓计划尚未通过 AI 复核（AI={}）；不能把本地草稿当正式持仓建议。".format(
            local_hint,
            frozen_target or "--",
            frozen_ai_status,
        )
        if frozen_available and frozen_ai_status == "ok" and not frozen_quality_current:
            detail = "{} 冻结计划缺少持仓快照质量包，属于旧 schema。".format(detail)
        elif frozen_available and frozen_ai_status == "ok" and not frozen_holding_usable:
            detail = "{} 冻结计划持仓快照不可用。".format(detail)
    else:
        status = "missing"
        status_label = "无计划"
        detail = "需要先有持仓、观察池或研究候选，并在盘前冻结且通过 AI 复核后，才能形成正式持仓建议。"
    return build_progress_item(
        "holding_plan",
        "6. 持仓计划建议",
        status,
        status_label,
        detail,
        "dailyPlanBody",
        "看持仓计划",
        [
            progress_fact("入选/来源", "{}/{}".format(plan_included, plan_source_total)),
            progress_fact("推荐持仓/复核上限", "{}/{}".format(plan_core_target, plan_max_items)),
            progress_fact("自动剔除", plan_overflow),
            progress_fact("正式AI", "ok" if frozen_ok else frozen_ai_status),
            progress_fact("持仓质量", frozen_quality or "--"),
            progress_fact("冻结日", frozen_target or "--"),
            progress_fact("已存买/上行/下行", "{}/{}/{}".format(configured_buy, configured_sell, configured_risk)),
            progress_fact("扫描买/上行/下行", "{}/{}/{}".format(suggested_buy, suggested_sell, suggested_risk)),
            progress_fact("今日计划", today_plan_count),
            progress_fact("近/到", "{}/{}/{}".format(int(summary.get("near_or_reached_buy") or 0), int(summary.get("near_or_reached_sell") or 0), int(summary.get("near_or_reached_risk") or 0))),
        ],
    )


def build_goal_holdings_item(holdings, portfolio_summary):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    available = bool(holdings.get("available"))
    freshness = str(holdings.get("freshness_status") or "")
    snapshot_quality = str(holdings.get("snapshot_quality") or "")
    row_count = int(portfolio_summary.get("total") or portfolio_summary.get("row_count") or 0)
    focus_count = int(portfolio_summary.get("high") or 0) + int(portfolio_summary.get("medium") or 0)
    if available and freshness == "fresh":
        status = "ready"
        status_label = "基于快照"
        detail = holdings.get("diagnostic_message") or "组合复核已读取本地持仓快照，会结合持仓、观察池、候选和风险参数给出复核清单。"
    elif available:
        status = "warning"
        status_label = holdings.get("freshness_label") or "需更新快照"
        detail = holdings.get("diagnostic_message") or "组合复核能读取本地持仓快照，但快照不是今天，建议更新后再做仓位判断。"
    elif snapshot_quality == "invalid_or_empty":
        status = "missing"
        status_label = "持仓快照无效"
        detail = holdings.get("message") or "本地持仓快照为空或全 0，不能作为真实持仓/现金依据；请刷新 QMT 只读持仓。"
    elif row_count > 0:
        status = "warning"
        status_label = "需导入持仓"
        detail = holdings.get("diagnostic_message") or "组合复核可按观察池和候选估算，但还不是你的真实持仓分析；请导入持仓快照。"
    else:
        status = "missing"
        status_label = "待生成"
        detail = "还没有可用组合复核；先补充观察池、报价或持仓快照。"
    return build_progress_item(
        "holdings",
        "7. 持仓与仓位推荐",
        status,
        status_label,
        detail,
        "holdingsStatus",
        "看持仓",
        [
            progress_fact("快照", holdings.get("freshness_label") or holdings.get("status") or "--"),
            progress_fact("持仓", int(holdings.get("position_count") or 0)),
            progress_fact("未匹配", int(holdings.get("unmatched_count") or 0)),
            progress_fact("建议行", row_count),
            progress_fact("重点", focus_count),
        ],
    )


def build_goal_decision_basis_item(daily_plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    row_count = len(daily_plan.get("items") or [])
    basis_weights = summary.get("decision_basis_weights") if isinstance(summary.get("decision_basis_weights"), list) else []
    cross_checks = summary.get("decision_cross_check_requirements") if isinstance(summary.get("decision_cross_check_requirements"), list) else []
    contract = summary.get("decision_basis_contract") if isinstance(summary.get("decision_basis_contract"), dict) else {}
    contract_status = str(contract.get("status") or "")
    violation_count = int(normalize_number_or_zero(contract.get("violation_count")))
    evidence_rank_applied = bool(summary.get("evidence_ranking_applied"))
    evidence_rank_adjustment_count = int(normalize_number_or_zero(summary.get("evidence_rank_adjustment_count")))
    evidence_rank_conflict_count = int(normalize_number_or_zero(summary.get("evidence_rank_conflict_count")))
    evidence_rank_missing_count = int(normalize_number_or_zero(summary.get("evidence_rank_missing_count")))
    adaptive_review_total = int(normalize_number_or_zero(summary.get("adaptive_review_total")))
    market_available = bool(summary.get("market_benchmark_available"))
    market_sample_count = int(normalize_number_or_zero(summary.get("market_benchmark_sample_code_count")))
    research_notes_available = bool(summary.get("research_notes_available"))
    company_count = int(normalize_number_or_zero(summary.get("research_notes_company_count")))
    sector_count = int(normalize_number_or_zero(summary.get("research_notes_sector_count")))
    macro_count = int(normalize_number_or_zero(summary.get("research_notes_macro_count")))
    risk_count = int(normalize_number_or_zero(summary.get("research_notes_risk_count")))
    research_note_total = int(normalize_number_or_zero(summary.get("research_notes_item_count")))
    activity_status = str(summary.get("activity_evidence_status") or "")
    activity_current = activity_status == "current_day_snapshot"
    official_memory_count = int(normalize_number_or_zero(summary.get("memory_official_review_count")))
    ai_context_required = bool(
        (contract.get("ai_policy") if isinstance(contract.get("ai_policy"), dict) else {}).get("must_add_context_specific_cross_check")
        or (summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}).get("context_expansion_rule")
    )
    hard_missing = []
    soft_gaps = []
    if row_count <= 0:
        hard_missing.append("持仓计划行")
    if len(basis_weights) < 6:
        hard_missing.append("证据优先级家族")
    if len(cross_checks) < 6:
        hard_missing.append("固定交叉验证矩阵")
    if contract_status == "violation" or violation_count > 0:
        hard_missing.append("依据契约违规")
    if not evidence_rank_applied:
        soft_gaps.append("证据预审排序未运行")
    if not market_available:
        soft_gaps.append("行业/大盘宽基对照缺失")
    if not research_notes_available or research_note_total <= 0:
        soft_gaps.append("公司/行业/宏观/风险线索缺失")
    if not activity_current:
        soft_gaps.append("今日委托/成交证据缺失")
    if official_memory_count <= 0:
        soft_gaps.append("正式盘后学习样本为 0")
    if not ai_context_required:
        soft_gaps.append("AI 举一反三规则未确认")
    non_activity_soft_gaps = [
        gap for gap in soft_gaps
        if gap != "今日委托/成交证据缺失"
    ]

    if hard_missing:
        status = "missing"
        status_label = "依据不完整"
        detail = "多证据互证缺关键结构：{}；不能把持仓计划解释成完整选股依据。".format("、".join(hard_missing[:4]))
    elif soft_gaps and not non_activity_soft_gaps:
        status = "ready"
        status_label = "框架可用"
        detail = "多证据互证框架已运行；今日委托/成交证据缺口由独立活动证据卡片处理，不在这里重复降级。"
    elif soft_gaps:
        status = "warning"
        status_label = "有证据缺口"
        detail = "依据框架已在运行，但仍有缺口：{}；盘前 AI 复核必须把这些缺口作为低置信度或待补项。".format("、".join(soft_gaps[:4]))
    else:
        status = "ready"
        status_label = "互证齐全"
        detail = "持仓/现金、历史盘面、行业大盘、国际新闻、公司事件、委托成交和复盘学习都已进入互证框架；仍需盘前 AI 复核后才可正式使用。"

    return build_progress_item(
        "decision_basis",
        "8. 多证据互证依据",
        status,
        status_label,
        detail,
        "dailyPlanBody",
        "看依据",
        [
            progress_fact("证据家族", len(basis_weights)),
            progress_fact("交叉验证", len(cross_checks)),
            progress_fact("契约", contract_status or "--"),
            progress_fact("预审修正", evidence_rank_adjustment_count),
            progress_fact("冲突/待补", "{}/{}".format(evidence_rank_conflict_count, evidence_rank_missing_count)),
            progress_fact("自适应复核", adaptive_review_total),
            progress_fact("行业大盘", "{} / {}".format("有" if market_available else "缺", market_sample_count)),
            progress_fact("公司/行业/宏观/风险", "{}/{}/{}/{}".format(company_count, sector_count, macro_count, risk_count)),
            progress_fact("委托成交", activity_status or "--"),
            progress_fact("正式复盘样本", official_memory_count),
            progress_fact("AI举一反三", "需要" if ai_context_required else "未确认"),
        ],
    )


def build_goal_activity_evidence_item(daily_plan, premarket=None):
    # type: (Dict[str, Any], Any) -> Dict[str, Any]
    summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    premarket = premarket if isinstance(premarket, dict) else {}
    premarket_activity = (
        premarket.get("activity_evidence")
        if isinstance(premarket.get("activity_evidence"), dict)
        else {}
    )
    status_key = str(summary.get("activity_evidence_status") or premarket_activity.get("status") or "missing")
    archive_count = int(normalize_number_or_zero(summary.get("activity_archive_snapshot_count")))
    archive_day_count = int(normalize_number_or_zero(summary.get("activity_distinct_archive_days")))
    archive_day_required = int(normalize_number_or_zero(summary.get("activity_min_distinct_archive_days_required")))
    if archive_day_required <= 0:
        archive_day_required = HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    historical_code_count = int(normalize_number_or_zero(summary.get("activity_historical_code_count")))
    snapshot_code_count = int(normalize_number_or_zero(summary.get("activity_snapshot_code_count")))
    evidence_code_count = int(normalize_number_or_zero(summary.get("activity_evidence_code_count")))
    order_count = int(normalize_number_or_zero(summary.get("activity_snapshot_order_count")))
    trade_count = int(normalize_number_or_zero(summary.get("activity_snapshot_trade_count")))
    snapshot_file_available = bool(
        summary.get("activity_current_snapshot_available")
        or summary.get("activity_snapshot_available")
        or premarket_activity.get("current_snapshot_available")
    )
    target_snapshot_available = bool(
        summary.get("activity_target_snapshot_available")
        or summary.get("activity_snapshot_matches_target")
        or status_key == "current_day_snapshot"
    )
    snapshot_date = str(
        summary.get("activity_snapshot_date")
        or premarket_activity.get("current_snapshot_date")
        or "--"
    )
    latest_archive_date = str(
        summary.get("activity_latest_archive_date")
        or premarket_activity.get("latest_archive_date")
        or "--"
    )
    label = str(
        summary.get("activity_evidence_label")
        or premarket_activity.get("label")
        or status_key
        or "委托/成交证据"
    )
    refresh_status = str(summary.get("activity_refresh_status") or premarket_activity.get("last_refresh_status") or "--")
    refresh_time = str(summary.get("activity_refresh_timestamp") or premarket_activity.get("last_refresh_timestamp") or "")
    refresh_message = str(summary.get("activity_refresh_message") or premarket_activity.get("last_refresh_message") or "")
    failure_status = str(summary.get("activity_failure_status") or premarket_activity.get("activity_failure_status") or "--")
    interface_orders_scope = str(summary.get("activity_interface_orders_scope") or premarket_activity.get("activity_interface_orders_scope") or "--")
    interface_trades_scope = str(summary.get("activity_interface_trades_scope") or premarket_activity.get("activity_interface_trades_scope") or "--")
    broker_historical_backfill = bool(
        summary.get("activity_interface_broker_historical_backfill_available")
        or premarket_activity.get("activity_interface_broker_historical_backfill_available")
    )

    if status_key == "current_day_snapshot" and target_snapshot_available:
        status = "ready"
        status_label = "今日快照"
        detail = "已读取今日只读委托/成交活动，可用于持仓计划、可卖数量和当日成交状态的交叉验证；它不包含任何交易执行能力。"
    elif archive_count > 0 or historical_code_count > 0 or status_key in ("historical_archive_only", "stale_current_snapshot", "current_snapshot_unknown_date"):
        status = "warning"
        status_label = "历史/过期"
        detail = "只有历史归档、过期快照或日期不明快照；可做复盘背景，不能确认今日可卖数量、未成/撤单或当日成交。"
    else:
        status = "missing"
        status_label = "证据缺口"
        detail = "没有当前日只读委托/成交快照；不能把缺失当成无委托、无成交或全部持仓可卖。"

    if refresh_status in ("failed", "timeout", "running"):
        refresh_note = refresh_message or "最近一次只读活动刷新没有形成可用快照"
        if len(refresh_note) > 120:
            refresh_note = "{}...".format(refresh_note[:117])
        detail = "{} 最近刷新状态：{}{}。".format(
            detail,
            refresh_status,
            "，{}".format(refresh_note) if refresh_note else "",
        )

    return build_progress_item(
        "activity_evidence",
        "9. 委托/成交证据",
        status,
        status_label,
        detail,
        "dailyPlanBody",
        "看证据缺口",
        [
            progress_fact("状态", label),
            progress_fact("快照文件", "有" if snapshot_file_available else "无"),
            progress_fact("目标日快照", "有效" if target_snapshot_available else "无"),
            progress_fact("快照日期", snapshot_date),
            progress_fact("快照代码", snapshot_code_count),
            progress_fact("证据代码", evidence_code_count),
            progress_fact("委托/成交", "{}/{}".format(order_count, trade_count)),
            progress_fact("历史归档", archive_count),
            progress_fact("历史代码", historical_code_count),
            progress_fact("最近刷新", "{}{}".format(refresh_status, " @ {}".format(refresh_time) if refresh_time else "")),
            progress_fact("诊断", failure_status),
            progress_fact("接口范围", "{}/{}".format(interface_orders_scope, interface_trades_scope)),
            progress_fact("历史回填", "可用" if broker_historical_backfill else "未验证"),
        ],
    )


def load_postmarket_review_report_status(postmarket_target):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    target = postmarket_target if isinstance(postmarket_target, dict) else {}
    target_date = str(target.get("target_postmarket_date") or china_now_iso()[:10])
    path = DEFAULT_POSTMARKET_REPORT_DIR / "{}.json".format(target_date)
    info = file_info(path, include_tail=False)
    result = {
        "target_date": target_date,
        "path": str(path),
        "exists": bool(info),
        "file": info or {},
        "read_error": "",
        "generated_at": "",
        "trading_date": "",
        "official_review": False,
        "ai_status": "missing",
        "timing_status": "",
        "memory_write_allowed": False,
        "target_count": 0,
        "evidence_priority_count": 0,
        "evidence_priority_ready_count": 0,
    }
    if not info:
        return result
    try:
        with path.open("r", encoding="utf-8") as file:
            raw = json.load(file)
    except Exception as exc:
        result["read_error"] = str(exc)
        return result
    if not isinstance(raw, dict):
        result["read_error"] = "postmarket report is not a JSON object"
        return result
    ai_review = raw.get("ai_review") if isinstance(raw.get("ai_review"), dict) else {}
    timing = raw.get("postmarket_review_timing") if isinstance(raw.get("postmarket_review_timing"), dict) else {}
    official_gate = raw.get("official_review_gate") if isinstance(raw.get("official_review_gate"), dict) else {}
    targets = raw.get("scenario_review_targets") if isinstance(raw.get("scenario_review_targets"), list) else []
    evidence_statuses = []
    for item in targets:
        if not isinstance(item, dict):
            continue
        evidence_status = item.get("evidence_priority_status")
        if isinstance(evidence_status, dict):
            evidence_statuses.append(evidence_status)
    result.update(
        {
            "generated_at": raw.get("generated_at") or "",
            "trading_date": raw.get("trading_date") or target_date,
            "official_review": (
                bool(raw.get("official_review"))
                and str(ai_review.get("status") or "") == "ok"
                and (not official_gate or bool(official_gate.get("passed")))
            ),
            "official_review_gate_passed": bool(official_gate.get("passed")) if official_gate else bool(raw.get("official_review")),
            "official_review_gate_failures": official_gate.get("failures") if isinstance(official_gate.get("failures"), list) else [],
            "ai_status": str(ai_review.get("status") or "missing"),
            "timing_status": str(timing.get("status") or ""),
            "memory_write_allowed": bool(timing.get("memory_write_allowed")),
            "target_count": len(targets),
            "evidence_priority_count": len(evidence_statuses),
            "evidence_priority_ready_count": len(
                [
                    item
                    for item in evidence_statuses
                    if str(item.get("status") or "") in ("ready", "ok")
                ]
            ),
        }
    )
    return result


def build_goal_postmarket_learning_item(daily_plan, trading_memory, postmarket_target, postmarket_report):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    plan_summary = daily_plan.get("summary") if isinstance(daily_plan.get("summary"), dict) else {}
    memory_summary = trading_memory.get("summary") if isinstance(trading_memory.get("summary"), dict) else {}
    target = postmarket_target if isinstance(postmarket_target, dict) else {}
    report = postmarket_report if isinstance(postmarket_report, dict) else {}
    target_date = str(report.get("target_date") or target.get("target_postmarket_date") or china_now_iso()[:10])
    today = china_now_iso()[:10]
    target_future = bool(target_date and target_date > today)
    due_status = str(target.get("postmarket_learning_due_status") or "")
    target_due = bool(target.get("postmarket_learning_due"))
    ready_after = str(target.get("postmarket_learning_ready_after") or "15:30")
    report_exists = bool(report.get("exists"))
    read_error = str(report.get("read_error") or "")
    ai_status = str(report.get("ai_status") or "missing")
    timing_status = str(report.get("timing_status") or "")
    official_current = bool(report.get("official_review"))
    official_memory_count = int(plan_summary.get("memory_official_review_count") or 0)
    memory_review_count = int(memory_summary.get("review_count") or 0)
    due_review_count = int(memory_summary.get("due_review_count") or 0)
    rank_adjustment_count = int(plan_summary.get("memory_rank_adjustment_count") or 0)

    if official_current:
        status = "ready"
        status_label = "AI已入库"
        detail = "目标日 {} 的盘后复盘已通过 AI 复核，可作为正式学习样本影响后续排序权重。".format(target_date or "--")
    elif target_future or not target_due:
        status = "warning"
        status_label = "未到盘后"
        detail = "目标日 {} 尚未进入盘后复盘窗口；收盘后需要 AI 复核通过，才允许写入正式学习样本。".format(target_date or "--")
    elif read_error:
        status = "warning"
        status_label = "报告读取异常"
        detail = "目标日 {} 的盘后复盘报告存在，但读取失败：{}。".format(target_date or "--", read_error)
    elif report_exists:
        status = "warning"
        status_label = "草稿未入库"
        detail = "目标日 {} 已有盘后复盘报告，但 AI={}，不能作为正式学习样本调整后续推荐权重。".format(target_date or "--", ai_status)
    elif memory_review_count > 0:
        status = "warning"
        status_label = "仅有历史复盘"
        detail = "交易记忆中已有历史复盘，但目标日 {} 尚未形成 AI 通过的正式盘后学习样本。".format(target_date or "--")
    else:
        status = "missing"
        status_label = "待盘后复盘"
        detail = "目标日 {} 尚无 AI 复核通过的盘后复盘；草稿、提醒和手动备注不会改变下一轮推荐权重。".format(target_date or "--")

    return build_progress_item(
        "postmarket_learning",
        "10. 盘后复盘学习",
        status,
        status_label,
        detail,
        "postmarketReviewJobStatus",
        "看盘后复盘",
        [
            progress_fact("目标日", target_date or "--"),
            progress_fact("报告AI", ai_status),
            progress_fact("正式样本", "是" if official_current else "否"),
            progress_fact("复盘目标", int(report.get("target_count") or 0)),
            progress_fact("证据优先级", "{}/{}".format(int(report.get("evidence_priority_ready_count") or 0), int(report.get("evidence_priority_count") or 0))),
            progress_fact("历史正式样本", official_memory_count),
            progress_fact("记忆复盘", memory_review_count),
            progress_fact("待复核", due_review_count),
            progress_fact("权重调整", rank_adjustment_count),
        ],
    )


def build_goal_portfolio_summary(stocks, holdings, candidate_meta):
    # type: (List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    stock_count = len(stocks or [])
    pending_candidates = int(candidate_meta.get("pending_count") or 0)
    unmatched_count = int(holdings.get("unmatched_count") or 0)
    position_count = int(holdings.get("position_count") or 0)
    available = bool(holdings.get("available"))
    total = stock_count + pending_candidates + unmatched_count
    if available and position_count > 0:
        total = max(total, position_count + pending_candidates)
    return {
        "total": total,
        "row_count": total,
        "high": unmatched_count if available else 0,
        "medium": pending_candidates,
        "pending_candidates": pending_candidates,
        "unmatched_count": unmatched_count,
    }


def sample_event_names(events, limit=3):
    # type: (List[Dict[str, Any]], int) -> str
    names = []
    for event in events[: int(limit)]:
        code = normalize_code(event.get("code"))
        event_type = str(event.get("event_type") or "事件")
        if code:
            names.append("{} {}".format(code, event_type))
        else:
            names.append(event_type)
    return "、".join(names)


def filter_events_for_daily_plan(events, daily_plan):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]
    return filter_events_for_event_scope(events, daily_plan_event_scope_details(daily_plan))


def filter_events_for_codes(events, codes):
    # type: (List[Dict[str, Any]], Any) -> Tuple[List[Dict[str, Any]], int]
    normalized_codes = set(normalize_code(code) for code in (codes or []))
    normalized_codes = set(code for code in normalized_codes if code)
    source_events = list(events or [])
    if not normalized_codes:
        return source_events, 0
    visible = [
        event for event in source_events
        if normalize_code(event.get("code")) in normalized_codes
    ]
    return visible, max(0, len(source_events) - len(visible))


def filter_events_for_event_scope(events, scope_details, fallback_codes=None):
    # type: (List[Dict[str, Any]], Dict[str, Any], Any) -> Tuple[List[Dict[str, Any]], int]
    details = scope_details if isinstance(scope_details, dict) else {}
    normalized_codes = set(normalize_code(code) for code in details.keys())
    if not normalized_codes and fallback_codes:
        normalized_codes = set(normalize_code(code) for code in (fallback_codes or []))
    normalized_codes = set(code for code in normalized_codes if code)
    source_events = list(events or [])
    if not normalized_codes:
        return source_events, 0
    visible = []
    for event in source_events:
        code = normalize_code(event.get("code")) if isinstance(event, dict) else ""
        if code not in normalized_codes:
            continue
        detail = details.get(code) if isinstance(details.get(code), dict) else {}
        if event_suppressed_for_scope(event, detail):
            continue
        visible.append(event)
    return visible, max(0, len(source_events) - len(visible))


def event_suppressed_for_scope(event, detail):
    # type: (Dict[str, Any], Dict[str, Any]) -> bool
    event_type = str((event or {}).get("event_type") or "").strip()
    if event_type not in HELD_ONLY_SUPPRESSED_EVENT_TYPES:
        return False
    reason = str((detail or {}).get("reason") or (event or {}).get("event_scope_reason") or "")
    label = str((detail or {}).get("label") or (event or {}).get("event_scope_label") or "")
    return event_scope_category_from_reason(reason, label) == "held"


def event_scope_category_from_reason(reason, label=""):
    # type: (str, str) -> str
    reason = str(reason or "")
    label = str(label or "")
    if reason in ("recommended", "recommended_holding") or label in ("推荐", "推荐+持仓"):
        return "recommended"
    if reason == "held" or label == "真实持仓":
        return "held"
    return "other"


def summarize_event_scope_counts(events):
    # type: (List[Dict[str, Any]]) -> Dict[str, int]
    counts = {"recommended": 0, "held": 0, "other": 0}
    for event in events or []:
        if not isinstance(event, dict):
            continue
        category = event_scope_category_from_reason(
            event.get("event_scope_reason"),
            event.get("event_scope_label"),
        )
        counts[category] = counts.get(category, 0) + 1
    return counts


def summarize_code_scope_counts(scope_details):
    # type: (Dict[str, Any]) -> Dict[str, int]
    counts = {"recommended": 0, "held": 0, "held_only": 0, "other": 0}
    if not isinstance(scope_details, dict):
        return counts
    for detail in scope_details.values():
        if not isinstance(detail, dict):
            continue
        category = event_scope_category_from_reason(detail.get("reason"), detail.get("label"))
        counts[category] = counts.get(category, 0) + 1
        if str(detail.get("reason") or "") in ("held", "recommended_holding"):
            counts["held"] = counts.get("held", 0) + (0 if category == "held" else 1)
        if str(detail.get("reason") or "") == "held":
            counts["held_only"] = counts.get("held_only", 0) + 1
    return counts


def daily_plan_item_in_event_scope(item):
    # type: (Dict[str, Any]) -> bool
    return bool(daily_plan_item_event_scope_reason(item))


def daily_plan_item_event_scope_reason(item):
    # type: (Dict[str, Any]) -> Dict[str, str]
    if not isinstance(item, dict):
        return {}
    is_recommended = bool(item.get("plan_core") or item.get("_plan_core"))
    holding_fields = (
        "position",
        "available_position",
        "sellable_position",
        "current_shares",
        "shares",
        "volume",
        "holding_shares",
    )
    is_holding = bool(item.get("_plan_is_holding")) or any(
        normalize_number_or_zero(item.get(field)) > 0 for field in holding_fields
    )
    if is_recommended and is_holding:
        return {"reason": "recommended_holding", "label": "推荐+持仓"}
    if is_recommended:
        return {"reason": "recommended", "label": "推荐"}
    if is_holding:
        return {"reason": "held", "label": "真实持仓"}
    return {}


def daily_plan_event_scope_details(daily_plan):
    # type: (Dict[str, Any]) -> Dict[str, Dict[str, str]]
    items = daily_plan.get("items") if isinstance(daily_plan, dict) else []
    details = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        reason = daily_plan_item_event_scope_reason(item)
        if not reason:
            continue
        code = normalize_code(item.get("code"))
        if not code:
            continue
        details[code] = {
            "reason": reason.get("reason") or "",
            "label": reason.get("label") or "",
            "name": str(item.get("name") or code),
        }
    return details


def current_daily_plan_codes(daily_plan):
    # type: (Dict[str, Any]) -> set
    return set(daily_plan_event_scope_details(daily_plan).keys())


def annotate_events_with_scope(events, scope_details):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> List[Dict[str, Any]]
    annotated = []
    for event in events or []:
        row = dict(event)
        detail = scope_details.get(normalize_code(row.get("code"))) if isinstance(scope_details, dict) else {}
        if isinstance(detail, dict):
            row["event_scope_reason"] = detail.get("reason") or ""
            row["event_scope_label"] = detail.get("label") or ""
        annotated.append(row)
    return annotated


def sample_candidate_names(candidates, limit=3):
    # type: (List[Dict[str, Any]], int) -> str
    names = []
    for candidate in candidates:
        decision = candidate.get("decision") if isinstance(candidate.get("decision"), dict) else {}
        decision_value = str(decision.get("decision") or "").lower()
        if candidate.get("in_watchlist") or decision_value in ("accepted", "rejected"):
            continue
        names.append(short_code_name(candidate))
        if len(names) >= int(limit):
            break
    return "、".join(name for name in names if name)


def sample_daily_plan_suggestions(items, limit=3):
    # type: (List[Dict[str, Any]], int) -> str
    names = []
    for item in items:
        suggestion = item.get("suggestion") if isinstance(item.get("suggestion"), dict) else {}
        has_buy = normalize_number_or_zero(suggestion.get("planned_buy_price")) > 0
        has_sell = (
            normalize_number_or_zero(suggestion.get("planned_sell_price")) > 0
            and normalize_number_or_zero(suggestion.get("sell_shares")) > 0
        )
        has_risk = (
            normalize_number_or_zero(suggestion.get("planned_risk_price")) > 0
            and normalize_number_or_zero(suggestion.get("risk_shares")) > 0
        )
        if not has_buy and not has_sell and not has_risk:
            continue
        names.append(short_code_name(item))
        if len(names) >= int(limit):
            break
    return "、".join(name for name in names if name)


def short_code_name(item):
    # type: (Dict[str, Any]) -> str
    code = normalize_code(item.get("code"))
    name = str(item.get("name") or "").strip()
    if name and not name_looks_like_code(name, code):
        return "{} {}".format(code, name)
    return code or name


def quote_source_summary(source_counts):
    # type: (Dict[str, int]) -> str
    labels = {
        "qmt_xtdata": "QMT实时",
        "qmt_full_tick": "QMT快照",
        "mock": "模拟",
        "unknown": "未知",
    }
    parts = []
    for source, count in sorted(source_counts.items()):
        parts.append("{} {}".format(labels.get(source, source), count))
    return "、".join(parts)


def today_action_status_label(status):
    # type: (str) -> str
    labels = {
        "ready": "已就绪",
        "warning": "需处理",
        "missing": "缺资料",
    }
    return labels.get(status, status or "--")


def today_action_sort_key(item):
    # type: (Dict[str, Any]) -> Tuple[int, int, str]
    priority_rank = {"high": 0, "medium": 1, "low": 2}.get(str(item.get("priority")), 3)
    status_rank = {"missing": 0, "warning": 1, "ready": 2}.get(str(item.get("status")), 3)
    return (priority_rank, status_rank, str(item.get("key") or ""))


def build_trading_day_readiness_check(calendar_status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if calendar_status.get("is_trading_day"):
        status = "ready"
        action = ""
    else:
        status = "warning"
        action = "每日盘前流水线会跳过非交易日；需要测试时可用强制运行参数。"
    detail = "{}，{}。".format(
        calendar_status.get("date") or "--",
        trading_calendar_reason_label(calendar_status),
    )
    return build_readiness_check(
        "trading_day",
        "交易日",
        status,
        detail,
        str(calendar_status.get("generated_at") or ""),
        False,
        action,
    )


def trading_calendar_reason_label(calendar_status):
    # type: (Dict[str, Any]) -> str
    code = str(calendar_status.get("reason_code") or "")
    labels = {
        "weekday": "默认周一至周五按 A 股交易日处理",
        "weekend": "周六/周日默认休市",
        "configured_closed": calendar_status.get("reason") or "已在交易日历中配置为休市",
        "configured_open": calendar_status.get("reason") or "已在交易日历中配置为开市",
        "weekday_closed_by_default": "交易日历配置为工作日默认休市",
        "calendar_error": "交易日历读取异常：{}".format(calendar_status.get("reason") or "--"),
    }
    return str(labels.get(code) or calendar_status.get("reason") or calendar_status.get("status") or "--")


def build_readiness_check(key, label, status, detail, updated_at="", critical=True, action="", command=""):
    # type: (str, str, str, str, str, bool, str, str) -> Dict[str, Any]
    return {
        "key": key,
        "label": label,
        "status": status,
        "status_label": readiness_status_label(status),
        "detail": detail,
        "updated_at": updated_at,
        "critical": critical,
        "action": action,
        "command": command,
    }


def readiness_status_label(status):
    # type: (str) -> str
    labels = {
        "ready": "已准备",
        "warning": "需复核",
        "missing": "未准备",
    }
    return labels.get(status, status or "--")


def build_candidate_readiness_check(metadata, target_date=""):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    generated_at = str(metadata.get("generated_at") or "").strip()
    target_date = target_date or china_now_iso()[:10]
    generated_date = date_prefix_from_text(generated_at)
    count = int(metadata.get("candidate_count") or metadata.get("visible_candidates") or 0)
    pending = int(metadata.get("pending_count") or 0)
    freshness = str(metadata.get("freshness_status") or "unknown")
    if generated_date == target_date and count > 0:
        status = "ready"
    elif not generated_at or count <= 0:
        status = "missing"
    else:
        status = "warning"
    if generated_date and generated_date != target_date:
        metadata["freshness_label"] = "目标日期 {} 待刷新".format(target_date)
    detail = "{}，{} 只候选，{} 只未跟踪。".format(
        metadata.get("freshness_label") or "候选状态未知",
        count,
        pending,
    )
    action = (
        "候选已可用；需要手动刷新时可重新跑候选刷新。"
        if status == "ready"
        else "候选清单缺失或可能过期；可先刷新候选。"
    )
    return build_readiness_check(
        "candidates",
        "候选清单",
        status,
        detail,
        generated_at,
        True,
        action,
        COMMAND_CANDIDATE_REFRESH,
    )


def build_brief_readiness_check(brief):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    generated_at = str(brief.get("generated_at") or "").strip()
    freshness = str(brief.get("freshness_status") or "unknown")
    official_brief = bool(brief.get("official_brief"))
    if freshness == "fresh" and brief.get("id") and official_brief:
        status = "ready"
    elif not brief.get("id") or not official_brief or freshness != "fresh":
        status = "missing"
    else:
        status = "warning"
    detail = "{}，日期 {}，{}。".format(
        brief.get("freshness_label") or "盘前简报状态未知",
        brief.get("brief_date") or "--",
        brief.get("brief_status_label") or "等待 AI 复核",
    )
    action = (
        "盘前简报已通过 AI 复核；需要重建时可重新生成正式简报。"
        if status == "ready"
        else "盘前简报缺失、可能过期或尚未通过 AI 复核；可重新生成并要求 AI 复核。"
    )
    return build_readiness_check(
        "brief",
        "盘前简报",
        status,
        detail,
        generated_at,
        True,
        action,
        COMMAND_PREMARKET_BRIEF,
    )


def build_holding_plan_readiness_check(frozen_plan):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    available = bool(frozen_plan.get("available"))
    official = bool(frozen_plan.get("official_manual_reference"))
    ai_status = str(frozen_plan.get("ai_status") or "missing")
    holdings_context = frozen_plan.get("holdings_snapshot_context") if isinstance(frozen_plan.get("holdings_snapshot_context"), dict) else {}
    holding_quality = str(frozen_plan.get("holding_snapshot_quality") or holdings_context.get("quality") or "").strip()
    holding_usable = bool(frozen_plan.get("holding_snapshot_available") or holdings_context.get("available"))
    holding_quality_current = bool(frozen_plan.get("holding_snapshot_quality_package_current"))
    generated_at = str(frozen_plan.get("generated_at") or frozen_plan.get("source_generated_at") or "").strip()
    if available and official and ai_status == "ok":
        status = "ready"
    else:
        status = "missing"
    detail = "目标日期 {}，{}，AI {}，推荐 {} / 总复核 {}，情景 {}。{}".format(
        frozen_plan.get("target_date") or "--",
        frozen_plan.get("label") or "尚未生成盘前冻结计划",
        ai_status,
        int(frozen_plan.get("core_count") or 0),
        int(frozen_plan.get("item_count") or 0),
        int(frozen_plan.get("scenario_count") or 0),
        frozen_plan.get("message") or "",
    )
    detail = "{} 持仓质量 {}/usable={}/schema={}。".format(
        detail,
        holding_quality or "--",
        holding_usable,
        holding_quality_current,
    )
    action = (
        "冻结持仓计划已通过 AI 复核；盘中实时表只作为对照和触发器。"
        if status == "ready"
        else "正式持仓计划缺失或未通过 AI 复核；运行正式盘前流水线，生成目标日冻结持仓计划并要求 AI 复核。"
    )
    if status != "ready" and available and ai_status == "ok" and not holding_quality_current:
        action = "该 AI-ok 冻结计划缺少持仓快照质量包，属于旧 schema；需先刷新有效持仓快照，再通过正式盘前 compact-package AI 流程重生成。"
    elif status != "ready" and available and ai_status == "ok" and not holding_usable:
        action = "该 AI-ok 冻结计划的持仓快照不可用；需先获得有效持仓/现金/可卖数量，再重生成正式计划。"
    return build_readiness_check(
        "frozen_holding_plan",
        "冻结持仓计划",
        status,
        detail,
        generated_at,
        True,
        action,
        COMMAND_HOLDING_PLAN_SNAPSHOT,
    )


def build_external_notes_readiness_check(external, today):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    generated_at = str(external.get("generated_at") or "").strip()
    generated_date = date_prefix_from_text(generated_at)
    available = bool(external.get("available"))
    if available and generated_date == today:
        status = "ready"
    elif available:
        status = "warning"
    else:
        status = "warning"
    detail = "{}，共 {} 条线索。".format(
        "今日外部线索" if generated_date == today else "外部线索可能不是今日",
        int(external.get("total_count") or 0),
    )
    action = (
        "外部线索已可用；需要刷新美股/行业/公司/风险线索时可重新采集。"
        if status == "ready"
        else "外部线索缺失或可能过期；可运行盘前新闻采集脚本后再生成简报。"
    )
    return build_readiness_check(
        "external_notes",
        "外部线索",
        status,
        detail,
        generated_at,
        False,
        action,
        COMMAND_EXTERNAL_NOTES,
    )


def build_activity_evidence_readiness_check(activity_context, target_date):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    evidence = activity_context.get("activity_evidence") if isinstance(activity_context.get("activity_evidence"), dict) else {}
    status_key = str(activity_context.get("evidence_status") or evidence.get("status") or "missing")
    snapshot_date = str(activity_context.get("current_snapshot_date") or evidence.get("current_snapshot_date") or "")
    timestamp = str(activity_context.get("timestamp") or evidence.get("current_snapshot_timestamp") or "")
    summary = activity_context.get("summary") if isinstance(activity_context.get("summary"), dict) else {}
    order_count = int(normalize_number_or_zero(summary.get("order_count")))
    trade_count = int(normalize_number_or_zero(summary.get("trade_count")))
    archive_count = int(normalize_number_or_zero(summary.get("archive_snapshot_count") or activity_context.get("archive_snapshot_count")))
    historical_code_count = int(normalize_number_or_zero(summary.get("historical_code_count") or activity_context.get("historical_code_count")))
    refresh_status = activity_context.get("activity_refresh_status") if isinstance(activity_context.get("activity_refresh_status"), dict) else {}
    refresh_status_key = str(refresh_status.get("status") or "")
    refresh_timestamp = str(refresh_status.get("timestamp") or "")
    refresh_message = str(refresh_status.get("message") or "")

    if status_key == "current_day_snapshot" and (not target_date or snapshot_date == target_date):
        status = "ready"
    else:
        status = "warning"

    label = activity_context.get("evidence_status_label") or evidence.get("label") or "委托/成交证据待刷新"
    message = activity_context.get("evidence_status_message") or evidence.get("message") or "尚未读取今日只读委托/成交活动。"
    if target_date and snapshot_date and snapshot_date != target_date:
        status = "warning"
        message = "{} 目标盘前日期 {}，当前活动快照日期 {}。".format(message, target_date, snapshot_date)
    if refresh_status_key == "failed":
        message = "{} 最近一次刷新失败：{}{}。".format(
            message,
            refresh_message or "未返回错误摘要",
            "（{}）".format(refresh_timestamp) if refresh_timestamp else "",
        )
    elif status_key == "missing" and refresh_status_key == "never":
        message = "{} 尚未记录过活动刷新尝试。".format(message)
    detail = "{}；委托 {}，成交 {}，历史归档 {}，历史代码 {}。".format(
        label,
        order_count,
        trade_count,
        archive_count,
        historical_code_count,
    )
    action = (
        "委托/成交证据已匹配目标盘前日期；AI 复核仍需检查它是否支持当前持仓计划。"
        if status == "ready"
        else "委托/成交证据缺失、过期或只来自历史归档；运行正式盘前流水线并显式确认只读账户活动刷新。"
    )
    return build_readiness_check(
        "activity_evidence",
        "委托/成交证据",
        status,
        "{} {}".format(detail, message),
        timestamp,
        False,
        action,
        COMMAND_DAILY_PIPELINE,
    )


def build_research_readiness_check(research_status, today):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    research = research_status.get("research") or {}
    latest_run = research.get("latest_run") or {}
    run_at = str(latest_run.get("run_at") or "").strip()
    run_date = date_prefix_from_text(run_at)
    stock_count = int(research.get("stock_count") or 0)
    bars_count = int(research.get("daily_bars_count") or 0)
    if stock_count > 0 and bars_count > 0 and latest_run.get("id") and run_date == today:
        status = "ready"
    elif stock_count > 0 and bars_count > 0:
        status = "warning"
    else:
        status = "missing"
    detail = "股票池 {} 只，日线 {} 条，最近分析 {}。".format(
        stock_count,
        bars_count,
        "#{}".format(latest_run.get("id")) if latest_run.get("id") else "--",
    )
    action = (
        "研究数据已可用；需要完整刷新盘前数据时可运行每日盘前流水线。"
        if status == "ready"
        else "研究数据缺失或可能过期；可运行每日盘前流水线刷新研究、候选、外部线索和简报。"
    )
    return build_readiness_check(
        "research",
        "研究数据",
        status,
        detail,
        run_at,
        True,
        action,
        COMMAND_DAILY_PIPELINE,
    )


def build_schedule_readiness_check(schedule):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if schedule.get("registered"):
        status = "ready"
    elif schedule.get("status") == "query_error":
        status = "warning"
    else:
        status = "warning"
    detail = "目标 {}，任务 {}。".format(
        schedule.get("target_china_time") or "--",
        readiness_status_label("ready") if schedule.get("registered") else schedule_status_text_for_backend(schedule.get("status")),
    )
    health = schedule.get("health") if isinstance(schedule.get("health"), dict) else {}
    countdown = str(health.get("countdown_label") or "")
    if countdown:
        detail = "{} {}".format(detail, countdown)
    if schedule.get("registered"):
        action = "盘前定时已注册；需要核对命令时可先运行预览命令。"
        command = str(schedule.get("preview_command") or COMMAND_DAILY_PIPELINE_DRY_RUN)
    else:
        action = "盘前定时未注册；需要时可手动运行注册脚本，网页不会自动注册。"
        command = str(schedule.get("apply_command") or "")
    return build_readiness_check(
        "schedule",
        "盘前定时",
        status,
        detail,
        str(schedule.get("generated_at") or ""),
        False,
        action,
        command,
    )


def schedule_status_text_for_backend(status):
    # type: (Any) -> str
    labels = {
        "registered": "已注册",
        "not_registered": "未注册",
        "query_error": "查询异常",
    }
    return labels.get(str(status or ""), str(status or "--"))


def build_risk_profile_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    profile = load_risk_profile(state.risk_profile_path)
    holdings_status = build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    effective_profile = build_effective_advice_profile(profile, holdings_status)
    return {
        "profile": profile,
        "effective_profile": effective_profile,
        "holdings_snapshot": {
            "status": holdings_status.get("status"),
            "available": holdings_status.get("available"),
            "timestamp": holdings_status.get("timestamp"),
            "asset": holdings_status.get("asset") or {},
        },
        "path": state.risk_profile_path,
        "market_access": market_access_filter_summary(profile, 0),
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "disclaimer": "风险参数只用于本地仓位预算和组合复核；资金来自 QMT 只读持仓快照，不在页面手填，也不生成交易指令。",
    }


def handle_risk_profile_update(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    source = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    if not isinstance(source, dict):
        raise ValueError("风险参数格式无效")

    previous = load_risk_profile(state.risk_profile_path)
    profile = {
        "capital": previous.get("capital"),
        "risk_per_trade_pct": parse_positive_profile_number(source.get("risk_per_trade_pct"), "单笔风险比例", 100.0),
        "max_single_position_pct": parse_positive_profile_number(source.get("max_single_position_pct"), "单票上限比例", 100.0),
        "default_stop_loss_pct": parse_positive_profile_number(source.get("default_stop_loss_pct"), "默认止损比例", 100.0),
        "round_lot": parse_positive_profile_int(source.get("round_lot"), "整手股数"),
        "restricted_boards": previous.get("restricted_boards") or [],
        "notes": str(source.get("notes") or "").strip()[:500],
    }
    normalized = normalize_profile(profile)
    output_path = Path(state.risk_profile_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(normalized, file, allow_unicode=True, sort_keys=False)

    state.clear_payload_cache()
    result = build_risk_profile_payload(state)
    result.update({"ok": True, "message": "风险参数已保存"})
    return result


def build_premarket_news_config_payload(state):
    # type: (DashboardState) -> Dict[str, Any]
    config, loaded, error = load_premarket_news_config(state.premarket_news_config_path)
    return {
        "config": config,
        "path": state.premarket_news_config_path,
        "loaded": loaded,
        "error": error,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "dry_run_command": ".\\run_premarket_news.ps1 --dry-run",
        "disclaimer": "盘前新闻配置只用于公开标题搜索和本地过滤，不读取账户，不保存密钥，不调用 AI，也不生成交易指令。",
    }


def build_premarket_news_query_preview(state):
    # type: (DashboardState) -> Dict[str, Any]
    stocks = state.stocks_copy()
    candidates = list_latest_candidates(state.db_path, limit=8)
    config = load_premarket_news_source_config(state.premarket_news_config_path)
    queries = build_premarket_news_queries(stocks, candidates, config)
    sections = []
    total_count = 0
    for key, label in EXTERNAL_NOTE_SECTIONS:
        values = queries.get(key) or []
        if not isinstance(values, list):
            values = []
        clean_values = [str(value) for value in values if str(value or "").strip()]
        total_count += len(clean_values)
        sections.append(
            {
                "key": key,
                "label": label,
                "count": len(clean_values),
                "queries": clean_values,
            }
        )

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "total_count": total_count,
        "sections": sections,
        "config": premarket_news_config_metadata(config),
        "source_counts": {
            "watchlist": len(stocks),
            "latest_candidates": len(candidates),
        },
        "dry_run_command": ".\\run_premarket_news.ps1 --dry-run",
        "disclaimer": "搜索词预览只根据本地观察池、候选池和盘前新闻配置生成，不联网、不调用 AI、不读取账户、不生成交易指令。",
    }


def load_premarket_news_config(path):
    # type: (Union[str, Path]) -> Tuple[Dict[str, List[str]], bool, str]
    target = Path(path)
    base = empty_premarket_news_config()
    if not target.exists() or not target.is_file():
        return base, False, ""
    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        return base, False, str(exc)
    if not isinstance(data, dict):
        return base, False, "配置根节点必须是 mapping"
    for field in PREMARKET_NEWS_CONFIG_FIELDS:
        base[field] = sanitize_config_list(data.get(field), field)
    return base, True, ""


def empty_premarket_news_config():
    # type: () -> Dict[str, List[str]]
    return dict((field, []) for field in PREMARKET_NEWS_CONFIG_FIELDS)


def handle_premarket_news_config_update(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    source = payload.get("config") if isinstance(payload.get("config"), dict) else payload
    if not isinstance(source, dict):
        raise ValueError("盘前新闻配置格式无效")

    config = empty_premarket_news_config()
    for field in PREMARKET_NEWS_CONFIG_FIELDS:
        config[field] = sanitize_config_list(source.get(field), field)

    output_path = Path(state.premarket_news_config_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(config, file, allow_unicode=True, sort_keys=False, default_flow_style=False)

    state.clear_payload_cache()
    result = build_premarket_news_config_payload(state)
    result.update({"ok": True, "message": "盘前新闻配置已保存"})
    return result


def sanitize_config_list(value, field):
    # type: (Any, str) -> List[str]
    if value is None:
        raw_items = []
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = str(value).splitlines()

    items = []
    for raw in raw_items:
        text = " ".join(str(raw or "").strip().split())
        if not text:
            continue
        if len(text) > 160:
            raise ValueError("{} 单条内容不能超过 160 个字符".format(field))
        if text not in items:
            items.append(text)
        if len(items) > 80:
            raise ValueError("{} 最多保留 80 条".format(field))
    return items


def parse_positive_profile_number(value, label, max_value=None):
    # type: (Any, str, Any) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("{}必须是大于 0 的数字".format(label))
    if not number == number or number <= 0:
        raise ValueError("{}必须是大于 0 的数字".format(label))
    if max_value is not None and number > float(max_value):
        raise ValueError("{}不能超过 {}%".format(label, max_value))
    return number


def parse_positive_profile_int(value, label):
    # type: (Any, str) -> int
    number = parse_positive_profile_number(value, label)
    return max(1, int(round(number)))


def build_effective_advice_profile(profile, holdings_status):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    effective = dict(profile)
    asset = holdings_status.get("asset") if isinstance(holdings_status.get("asset"), dict) else {}
    holdings_available = bool(holdings_status.get("available"))
    cash = normalize_number_or_zero(asset.get("cash")) if holdings_available else 0.0
    market_value = normalize_number_or_zero(asset.get("market_value")) if holdings_available else 0.0
    total_asset = normalize_number_or_zero(asset.get("total_asset")) if holdings_available else 0.0
    if total_asset <= 0 and (market_value > 0 or cash > 0):
        total_asset = market_value + cash

    if holdings_available and total_asset > 0:
        effective["capital"] = total_asset
        effective["capital_source"] = "holdings_snapshot"
    else:
        effective["capital_source"] = "risk_profile"

    effective["available_cash"] = cash if holdings_available else None
    effective["market_value"] = market_value if holdings_available else None
    effective["holdings_available"] = holdings_available
    return effective


def build_dashboard_position_advice(state, holdings_status_override=None):
    # type: (DashboardState, Any) -> Dict[str, Any]
    configured_profile = load_risk_profile(state.risk_profile_path)
    holdings_status = holdings_status_override or build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    profile = build_effective_advice_profile(configured_profile, holdings_status)
    available_cash = profile.get("available_cash")
    holdings_by_code = {}
    for holding_item in holdings_status.get("positions", []):
        holdings_by_code[normalize_code(holding_item.get("code"))] = holding_item
    holdings_snapshot_available = bool(holdings_status.get("available"))

    rows = []
    for stock in state.stocks_copy():
        code = normalize_code(stock.get("code"))
        source_stock = dict(stock)
        holding = holdings_by_code.get(code)
        if holding:
            source_stock["position"] = int(normalize_number_or_zero(holding.get("position")))
            holding_cost = normalize_number_or_zero(holding.get("cost_price"))
            if holding_cost > 0:
                source_stock["cost_price"] = holding_cost
        access = market_access_for_code(code, profile, source_stock.get("position"))
        if access.get("restricted") and int(access.get("current_shares") or 0) <= 0:
            continue
        quote = state.quote_for(code)
        price = quote.get("latest_price")
        item = {
            "code": code,
            "name": stock_display_name(stock, code),
            "quote": quote,
            "has_quote": bool(is_valid_price(price)),
            "holding_source": "snapshot" if holding else "watchlist",
            "holding": holding or {},
            "market_access": access,
        }
        if is_valid_price(price):
            advice = build_position_advice(source_stock, float(price), profile, available_cash=available_cash)
            advice = suppress_buy_side_for_restricted_access(advice, access)
            raw_additional_shares = int(normalize_number_or_zero(advice.get("additional_shares")))
            advice["raw_additional_shares"] = raw_additional_shares
            advice["additional_shares"] = 0
            advice["allocated_additional_shares"] = 0
            advice["sample_pool_buy_sizing_visible"] = False
            advice["recommendation_scope"] = "observation_pool_risk_budget_only"
            advice["recommendation_boundary"] = "观察池风险测算不生成推荐买入股数；买入价格、股数和金额只在今日持仓计划的推荐持仓行生成。"
            advice["position_reference"] = build_sample_pool_position_reference_text(
                current_shares=int(normalize_number_or_zero(advice.get("current_shares"))),
                total_share_cap=int(normalize_number_or_zero(advice.get("total_share_cap"))),
            )
            item.update(advice)
            item["message"] = build_observation_pool_position_message(advice)
        else:
            item["message"] = "等待 QMT 快照或实时行情"
        rows.append(item)

    return {
        "profile": profile,
        "configured_profile": configured_profile,
        "risk_profile_path": state.risk_profile_path,
        "generated_at": china_now_iso(),
        "holdings_snapshot": {
            "status": holdings_status.get("status"),
            "available": holdings_status.get("available"),
            "timestamp": holdings_status.get("timestamp"),
            "snapshot_quality": holdings_status.get("snapshot_quality"),
            "snapshot_valid": holdings_status.get("snapshot_valid"),
            "positive_position_count": holdings_status.get("positive_position_count"),
            "positive_asset": holdings_status.get("positive_asset"),
        },
        "items": rows,
        "recommendation_scope": "observation_pool_risk_budget_only",
        "sample_pool_buy_sizing_visible": False,
        "holding_plan_buy_sizing_only": True,
        "display_policy": "观察池风险测算只显示风险预算、上限和当前仓位；推荐买入股数只在今日持仓计划的推荐持仓行生成。",
        "disclaimer": "本面板只做本地风险预算和观察区间测算，不是推荐持仓清单，不生成推荐买入股数，也不代表交易指令。",
    }


def build_portfolio_recommendations(state, holdings_status_override=None):
    # type: (DashboardState, Any) -> Dict[str, Any]
    holdings_status = holdings_status_override or build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    advice_data = build_dashboard_position_advice(state, holdings_status)
    profile = advice_data.get("profile") or load_risk_profile(state.risk_profile_path)
    raw_candidates = list_candidates_for_dashboard(state, include_restricted=True)
    candidates = [item for item in raw_candidates if not (item.get("market_access") or {}).get("restricted")]
    restricted_candidate_count = len(raw_candidates) - len(candidates)
    trading_memory = build_trading_memory_status(state)
    memory_index = build_portfolio_memory_index(trading_memory)

    rows = []  # type: List[Dict[str, Any]]
    for item in advice_data.get("items", []):
        rows.append(build_watchlist_recommendation(item))

    holding_codes = set()
    for holding in holdings_status.get("positions", []):
        holding_code = normalize_code(holding.get("code"))
        if holding_code:
            holding_codes.add(holding_code)

    pending_candidates = 0
    for candidate in candidates:
        candidate_code = normalize_code(candidate.get("code"))
        decision = candidate.get("decision") or {}
        decision_value = str(decision.get("decision") or "").lower()
        if candidate.get("in_watchlist") or decision_value in ("accepted", "rejected"):
            continue
        if candidate_code in holding_codes:
            continue
        pending_candidates += 1
        rows.append(build_candidate_recommendation(candidate, profile))

    unmatched = holdings_status.get("unmatched_positions", [])
    for holding in unmatched[:10]:
        rows.append(build_unmatched_holding_recommendation(holding))

    apply_portfolio_memory_signals(rows, memory_index)
    rows = sorted(rows, key=portfolio_recommendation_sort_key)
    high_count = sum(1 for row in rows if row.get("priority") == "high")
    medium_count = sum(1 for row in rows if row.get("priority") == "medium")
    summary = build_portfolio_summary(
        rows=rows,
        advice_data=advice_data,
        holdings_status=holdings_status,
        pending_candidates=pending_candidates,
        unmatched=unmatched,
        high_count=high_count,
        medium_count=medium_count,
        memory_index=memory_index,
    )
    summary["market_access"] = market_access_filter_summary(profile, restricted_candidate_count)

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "holdings_snapshot": {
            "status": holdings_status.get("status"),
            "available": holdings_status.get("available"),
            "timestamp": holdings_status.get("timestamp"),
        },
        "summary": summary,
        "trading_memory": compact_portfolio_memory_status(trading_memory, memory_index),
        "items": rows,
        "disclaimer": "组合复核只做本地样本复核清单，不代表交易指令；候选跟踪不等于推荐持仓。",
    }


def build_portfolio_summary(rows, advice_data, holdings_status, pending_candidates, unmatched, high_count, medium_count, memory_index=None):
    # type: (List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], int, List[Dict[str, Any]], int, int, Any) -> Dict[str, Any]
    profile = advice_data.get("profile") or {}
    asset = holdings_status.get("asset") if isinstance(holdings_status.get("asset"), dict) else {}
    memory_index = memory_index or {}
    memory_summary = memory_index.get("summary") if isinstance(memory_index.get("summary"), dict) else {}
    market_value = normalize_number_or_zero(asset.get("market_value"))
    cash = normalize_number_or_zero(asset.get("cash"))
    total_asset = normalize_number_or_zero(asset.get("total_asset"))

    if market_value <= 0:
        market_value = sum(normalize_number_or_zero(item.get("current_value")) for item in advice_data.get("items", []))
    if total_asset <= 0:
        total_asset = market_value + cash
    if total_asset <= 0:
        total_asset = normalize_number_or_zero(profile.get("capital"))

    invested_pct = market_value / total_asset * 100.0 if total_asset > 0 else 0.0
    cash_pct = cash / total_asset * 100.0 if total_asset > 0 else 0.0
    max_single_pct = normalize_number_or_zero(profile.get("max_single_position_pct"))

    over_cap = []
    near_cap = []
    for item in advice_data.get("items", []):
        current_value = normalize_number_or_zero(item.get("current_value"))
        holding = item.get("holding") if isinstance(item.get("holding"), dict) else {}
        if current_value <= 0:
            current_value = normalize_number_or_zero(holding.get("market_value"))
        position_pct = current_value / total_asset * 100.0 if total_asset > 0 and current_value > 0 else 0.0
        if max_single_pct > 0 and position_pct > max_single_pct:
            over_cap.append(
                {
                    "code": normalize_code(item.get("code")),
                    "name": item.get("name") or normalize_code(item.get("code")),
                    "position_pct": round(position_pct, 2),
                }
            )
        elif max_single_pct > 0 and position_pct >= max_single_pct * 0.8:
            near_cap.append(
                {
                    "code": normalize_code(item.get("code")),
                    "name": item.get("name") or normalize_code(item.get("code")),
                    "position_pct": round(position_pct, 2),
                }
            )

    risk_flags = []
    if not holdings_status.get("available"):
        risk_flags.append("暂无真实持仓快照，组合暴露按观察池手填估算。")
    if unmatched:
        risk_flags.append("有 {} 只持仓未在本地观察池。".format(len(unmatched)))
    if over_cap:
        risk_flags.append("{} 只持仓超过单票上限，需要优先复核。".format(len(over_cap)))
    elif near_cap:
        risk_flags.append("{} 只持仓接近单票上限。".format(len(near_cap)))

    if int(memory_summary.get("today_plan_count") or 0) > 0 or int(memory_summary.get("due_advice_count") or 0) > 0:
        risk_flags.append(
            "决策记忆有 {} 条今日计划、{} 条到期建议需要一并复核。".format(
                int(memory_summary.get("today_plan_count") or 0),
                int(memory_summary.get("due_advice_count") or 0),
            )
        )

    return {
        "total": len(rows),
        "high": high_count,
        "medium": medium_count,
        "watchlist": len(advice_data.get("items", [])),
        "pending_candidates": pending_candidates,
        "unmatched_holdings": len(unmatched),
        "snapshot_available": bool(holdings_status.get("available")),
        "market_value": round(market_value, 2),
        "cash": round(cash, 2),
        "total_asset": round(total_asset, 2),
        "invested_pct": round(invested_pct, 2),
        "cash_pct": round(cash_pct, 2),
        "max_single_position_pct": round(max_single_pct, 2),
        "over_cap_count": len(over_cap),
        "near_cap_count": len(near_cap),
        "over_cap_positions": over_cap[:10],
        "near_cap_positions": near_cap[:10],
        "memory_status": memory_summary.get("status") or "unknown",
        "memory_signal_count": int(memory_summary.get("row_signal_count") or 0),
        "memory_matched_codes": int(memory_summary.get("matched_code_count") or 0),
        "memory_general_count": int(memory_summary.get("general_count") or 0),
        "memory_today_plan_count": int(memory_summary.get("today_plan_count") or 0),
        "memory_due_advice_count": int(memory_summary.get("due_advice_count") or 0),
        "memory_review_alert_count": int(memory_summary.get("review_alert_count") or 0),
        "memory_review_watch_count": int(memory_summary.get("review_watch_count") or 0),
        "portfolio_review_buy_allocation": False,
        "sample_pool_buy_sizing_hidden": True,
        "sample_pool_policy": "样本池复核只展示观察、持仓关系和证据线索，不分配新增买入股数或金额；买入价格、股数和金额只在今日持仓计划的推荐持仓行生成。",
        "risk_flags": risk_flags,
    }


def build_portfolio_memory_index(trading_memory):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    today = china_now_iso()[:10]
    index = {
        "by_code": {},
        "general": [],
        "summary": {
            "status": trading_memory.get("status") or "unknown",
            "available": bool(trading_memory.get("available")),
            "row_signal_count": 0,
            "matched_code_count": 0,
            "general_count": 0,
            "today_plan_count": 0,
            "due_advice_count": 0,
            "review_count": 0,
            "review_alert_count": 0,
            "review_watch_count": 0,
        },
    }
    if not trading_memory.get("available"):
        return index

    for plan in trading_memory.get("plans") or []:
        code = normalize_code(plan.get("code"))
        is_today = date_prefix_from_text(plan.get("plan_date")) == today
        if is_today:
            index["summary"]["today_plan_count"] += 1
        signal = {
            "kind": "today_plan" if is_today else "plan",
            "label": "今日计划" if is_today else "计划",
            "title": plan.get("title") or plan.get("scenario") or "决策计划",
            "detail": compact_memory_detail(
                plan.get("trigger_condition"),
                plan.get("price_area"),
                plan.get("share_hint"),
                plan.get("risk_line"),
                plan.get("planned_manual_action"),
            ),
            "date": plan.get("plan_date") or plan.get("trading_date"),
            "priority": "high" if is_today else "medium",
        }
        add_portfolio_memory_signal(index, code, signal)

    for advice in trading_memory.get("advice") or []:
        if advice.get("reviewed"):
            continue
        if "review_due" in advice:
            due = bool(advice.get("review_due"))
        else:
            due = memory_date_is_due(advice.get("next_review_at"), today)
        if due:
            index["summary"]["due_advice_count"] += 1
        signal = {
            "kind": "due_advice" if due else "advice",
            "label": "到期建议" if due else "近期建议",
            "title": advice.get("title") or "本地建议",
            "detail": compact_memory_detail(advice.get("summary"), advice.get("risk_notes")),
            "date": advice.get("next_review_at") or advice.get("trading_date"),
            "priority": "high" if due else "low",
        }
        codes = extract_codes_from_memory_item(advice)
        if codes:
            for code in codes:
                add_portfolio_memory_signal(index, code, signal)
        else:
            add_portfolio_memory_signal(index, "", signal)

    for review in trading_memory.get("reviews") or []:
        index["summary"]["review_count"] += 1
        review_meta = classify_outcome_review_signal(review)
        if review_meta.get("kind") == "review_warning":
            index["summary"]["review_alert_count"] += 1
        elif review_meta.get("kind") == "review_watch":
            index["summary"]["review_watch_count"] += 1
        signal = {
            "kind": review_meta.get("kind"),
            "label": review_meta.get("label"),
            "title": review.get("plan_title") or review.get("advice_title") or "结果复盘",
            "detail": compact_memory_detail(review.get("outcome"), review.get("execution_quality"), review.get("lessons")),
            "date": review.get("review_date") or review.get("trading_date"),
            "priority": review_meta.get("priority"),
        }
        if review.get("plan_code"):
            codes = [normalize_code(review.get("plan_code"))]
        else:
            codes = extract_codes_from_memory_item(review)
        codes = [code for code in codes if code]
        if codes:
            for code in codes:
                add_portfolio_memory_signal(index, code, signal)
        else:
            add_portfolio_memory_signal(index, "", signal)

    index["summary"]["matched_code_count"] = len(index["by_code"])
    index["summary"]["general_count"] = len(index["general"])
    index["summary"]["row_signal_count"] = sum(len(items) for items in index["by_code"].values())
    return index


def classify_outcome_review_signal(review):
    # type: (Dict[str, Any]) -> Dict[str, str]
    text = " ".join(
        str(review.get(key) or "")
        for key in ("outcome", "lessons", "execution_quality")
    ).lower()
    warning_terms = (
        "失效",
        "无效",
        "暂不",
        "不执行",
        "取消",
        "失败",
        "错误",
        "风险",
        "止损",
        "破位",
        "回避",
        "放弃",
        "fail",
        "failed",
        "failure",
        "invalid",
        "risk",
        "stop loss",
        "breakdown",
    )
    watch_terms = (
        "继续观察",
        "观察",
        "跟踪",
        "等待",
        "待定",
        "未执行",
        "未操作",
        "watch",
        "wait",
        "pending",
        "not executed",
    )
    done_terms = (
        "已执行",
        "执行",
        "完成",
        "兑现",
        "达成",
        "有效",
        "符合",
        "success",
        "successful",
        "effective",
        "completed",
    )
    if any(term in text for term in warning_terms):
        return {"kind": "review_warning", "label": "复盘警示", "priority": "high"}
    if any(term in text for term in watch_terms):
        return {"kind": "review_watch", "label": "继续观察", "priority": "medium"}
    if any(term in text for term in done_terms):
        return {"kind": "review_done", "label": "已复盘", "priority": "low"}
    return {"kind": "review", "label": "复盘", "priority": "low"}


def add_portfolio_memory_signal(index, code, signal):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> None
    code = normalize_code(code)
    if code:
        index.setdefault("by_code", {}).setdefault(code, []).append(signal)
    else:
        index.setdefault("general", []).append(signal)


def apply_portfolio_memory_signals(rows, memory_index):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> None
    by_code = memory_index.get("by_code") if isinstance(memory_index.get("by_code"), dict) else {}
    for row in rows:
        code = normalize_code(row.get("code"))
        signals = list(by_code.get(code) or [])
        if not signals:
            continue
        signals = sorted(signals, key=portfolio_memory_signal_sort_key)
        row["memory_signals"] = signals[:4]
        row["memory_signal_count"] = len(signals)
        row["memory_signal_text"] = build_portfolio_memory_signal_text(signals)
        row["memory_reason"] = build_portfolio_memory_signal_text(signals[:2])
        if any(signal.get("priority") == "high" for signal in signals):
            row["priority"] = "high"
        elif any(signal.get("priority") == "medium" for signal in signals) and row.get("priority") == "low":
            row["priority"] = "medium"
        if row.get("next_step"):
            row["next_step"] = "{}；同时复核本地决策记忆。".format(str(row.get("next_step")).rstrip("。；"))
        else:
            row["next_step"] = "复核本地决策记忆后再决定是否继续观察。"


def portfolio_memory_signal_sort_key(signal):
    # type: (Dict[str, Any]) -> Tuple[int, str]
    priority_rank = {"high": 0, "medium": 1, "low": 2}.get(str(signal.get("priority") or ""), 3)
    date_text = str(signal.get("date") or "")
    return (priority_rank, date_text)


def build_portfolio_memory_signal_text(signals):
    # type: (List[Dict[str, Any]]) -> str
    parts = []
    for signal in signals[:3]:
        label = str(signal.get("label") or "记忆")
        title = str(signal.get("title") or "").strip()
        if title:
            parts.append("{}：{}".format(label, title))
        else:
            parts.append(label)
    if len(signals) > 3:
        parts.append("另 {} 条".format(len(signals) - 3))
    return "；".join(parts)


def compact_memory_detail(*values):
    # type: (*Any) -> str
    parts = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            parts.append(text)
    return "；".join(parts)[:240]


def extract_codes_from_memory_item(item):
    # type: (Dict[str, Any]) -> List[str]
    fields = []
    if isinstance(item, dict):
        for key in (
            "code",
            "plan_code",
            "title",
            "summary",
            "rationale",
            "risk_notes",
            "advice_title",
            "advice_summary",
            "advice_risk_notes",
            "notes",
            "outcome",
            "lessons",
            "trigger_condition",
            "planned_manual_action",
        ):
            value = item.get(key)
            if isinstance(value, list):
                fields.extend(str(part) for part in value)
            elif value is not None:
                fields.append(str(value))
        tags = item.get("tags")
        if isinstance(tags, list):
            fields.extend(str(tag) for tag in tags)
        advice_tags = item.get("advice_tags")
        if isinstance(advice_tags, list):
            fields.extend(str(tag) for tag in advice_tags)
        raw_data = item.get("raw_data")
        if isinstance(raw_data, dict):
            fields.extend(flatten_memory_text(raw_data))
    text = " ".join(fields).upper()
    codes = []
    for suffix in (".SZ", ".SH"):
        start = 0
        while True:
            pos = text.find(suffix, start)
            if pos < 0:
                break
            code_start = pos - 6
            code_end = pos + len(suffix)
            if code_start >= 0 and text[code_start:pos].isdigit():
                code = normalize_code(text[code_start:code_end])
                if code and code not in codes:
                    codes.append(code)
            start = pos + len(suffix)
    direct_code = normalize_code(item.get("code")) if isinstance(item, dict) else ""
    if direct_code and direct_code not in codes:
        codes.insert(0, direct_code)
    return codes


def flatten_memory_text(value):
    # type: (Any) -> List[str]
    parts = []
    if isinstance(value, dict):
        for item in value.values():
            parts.extend(flatten_memory_text(item))
    elif isinstance(value, list):
        for item in value:
            parts.extend(flatten_memory_text(item))
    elif value is not None:
        parts.append(str(value))
    return parts


def compact_portfolio_memory_status(trading_memory, memory_index):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    summary = memory_index.get("summary") if isinstance(memory_index.get("summary"), dict) else {}
    return {
        "status": trading_memory.get("status"),
        "label": trading_memory.get("label"),
        "available": bool(trading_memory.get("available")),
        "summary": summary,
        "general": (memory_index.get("general") or [])[:5],
        "disclaimer": "组合复核里的记忆信号只读取本地交易记忆库，不查询账户、不调用 AI、不执行命令、不交易。",
    }


def build_watchlist_recommendation(item):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(item.get("code"))
    name = item.get("name") or code
    price = normalize_number_or_zero(item.get("price") or (item.get("quote") or {}).get("latest_price"))
    holding = item.get("holding") if isinstance(item.get("holding"), dict) else {}
    current_shares = int(normalize_number_or_zero(item.get("current_shares")))
    if current_shares <= 0 and holding:
        current_shares = int(normalize_number_or_zero(holding.get("position")))
    additional_shares = int(normalize_number_or_zero(
        item.get("raw_additional_shares")
        if item.get("raw_additional_shares") is not None
        else item.get("additional_shares")
    ))
    total_share_cap = int(normalize_number_or_zero(item.get("total_share_cap")))
    position_pct = normalize_number_or_zero(item.get("position_pct"))
    cap_pct = normalize_number_or_zero(item.get("cap_pct"))
    price_zone = str(item.get("price_zone") or "--")
    risk_note = str(item.get("risk_note") or "")
    cash_note = str(item.get("cash_note") or "")
    rr = item.get("reward_to_risk")
    source = "持仓快照" if item.get("holding_source") == "snapshot" else "观察池手填"

    priority = "low"
    action = "观察"
    next_step = "维护成本、止损、目标和计划观察价。"
    reasons = []

    if not item.get("has_quote"):
        priority = "medium"
        action = "等待报价"
        reasons.append("等待 QMT 快照或实时行情。")
    elif current_shares > 0:
        if total_share_cap > 0 and current_shares > total_share_cap:
            priority = "high"
            action = "仓位上限复核"
            reasons.append("当前 {} 股，风险预算上限 {} 股。".format(current_shares, total_share_cap))
            next_step = "复核单票占比、风险线和是否需要降低集中度。"
        elif price_zone == "防守区" or risk_note:
            priority = "high"
            action = "防守复核"
            reasons.append(risk_note or "价格已到/低于本地风险线。")
            next_step = "复核止损/风控线、持仓占比和止盈观察价。"
        elif price_zone == "目标附近":
            priority = "high"
            action = "目标复核"
            reasons.append("价格已接近目标区。")
            next_step = "复核目标价、止盈观察价和是否继续持有观察。"
        elif additional_shares <= 0:
            priority = "medium"
            action = "持仓观察"
            reasons.append(cash_note or "按当前风险预算暂无可用余量。")
            next_step = "等待新信号或调整风险参数前保持观察。"
        else:
            priority = "medium"
            action = "持仓样本复核"
            reasons.append(
                "{}；样本池不分配新增买入股数，是否需要补仓只在今日持仓计划的推荐持仓行复核。".format(
                    cash_note or "风险预算测算显示仍有余量"
                )
            )
            next_step = "去今日持仓计划的推荐持仓视图检查是否进入小组合；未入选时只保留为样本和风险复核。"
    else:
        if additional_shares > 0:
            priority = "low"
            action = "样本观察"
            reasons.append(
                "{}；样本池不生成买入股数，最新候选会自动竞争今日持仓计划推荐席位。".format(
                    cash_note or "风险预算测算存在余量"
                )
            )
            next_step = "保留为观察样本；只有进入今日持仓计划推荐持仓后才生成买入价格、股数和金额。"
        else:
            priority = "low"
            action = "仅观察"
            reasons.append(cash_note or "当前无仓位或风险预算不足。")

    if rr is not None:
        try:
            rr_float = float(rr)
            if rr_float >= 1.5:
                reasons.append("粗略盈亏比 {:.2f}。".format(rr_float))
        except (TypeError, ValueError):
            pass

    return {
        "category": "watchlist",
        "priority": priority,
        "code": code,
        "name": name,
        "action": action,
        "price": price,
        "position": current_shares,
        "current_shares": current_shares,
        "additional_shares": 0,
        "raw_additional_shares": additional_shares,
        "total_share_cap": total_share_cap,
        "reference_shares": 0,
        "reference_value": 0,
        "sample_pool_hides_buy_sizing": True,
        "recommendation_scope": "daily_holding_plan_recommended_only",
        "position_reference": build_sample_pool_position_reference_text(
            current_shares=current_shares,
            total_share_cap=total_share_cap,
        ),
        "position_pct": position_pct,
        "cap_pct": cap_pct,
        "score": None,
        "source": source,
        "reason": " ".join(reason for reason in reasons if reason),
        "next_step": next_step,
    }


def build_candidate_recommendation(candidate, profile):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(candidate.get("code"))
    score = normalize_number_or_zero(candidate.get("score"))
    reasons = candidate.get("reasons") or []
    if not isinstance(reasons, list):
        reasons = []
    priority = "medium" if score >= 95 else "low"
    price = normalize_number_or_zero(candidate.get("close"))
    reference_shares = 0
    reference_value = 0.0
    position_reference = "样本池候选；股数只在持仓计划推荐持仓行生成" if price > 0 else "等待价格；暂不生成股数"
    next_step = "可跟踪样本或隐藏；最新候选会自动参加每日持仓计划排序，跟踪记录不会直接改变推荐持仓。"

    return {
        "category": "candidate",
        "priority": priority,
        "code": code,
        "name": candidate.get("name") or code,
        "run_id": int(candidate.get("run_id") or 0),
        "portfolio_action": "accept_candidate",
        "action": "样本跟踪",
        "price": price,
        "position": 0,
        "current_shares": 0,
        "additional_shares": reference_shares,
        "total_share_cap": reference_shares,
        "reference_shares": reference_shares,
        "reference_value": round(reference_value, 2),
        "position_reference": position_reference,
        "score": score,
        "source": "最新全市场分析",
        "reason": "；".join(str(reason) for reason in reasons[:3]),
        "next_step": next_step,
    }


def build_unmatched_holding_recommendation(holding):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(holding.get("code"))
    position = int(normalize_number_or_zero(holding.get("position")))
    market_value = normalize_number_or_zero(holding.get("market_value"))
    price = market_value / position if position > 0 and market_value > 0 else 0
    return {
        "category": "holding",
        "priority": "medium",
        "code": code,
        "name": holding.get("name") or code,
        "portfolio_action": "add_holding_to_watchlist",
        "action": "补入观察池复核",
        "price": price,
        "position": position,
        "current_shares": position,
        "additional_shares": 0,
        "total_share_cap": 0,
        "reference_shares": 0,
        "reference_value": round(market_value, 2),
        "position_reference": "{} 股 / 市值约 {:.0f}".format(position, market_value) if position > 0 else "等待持仓数量",
        "cost_price": normalize_number_or_zero(holding.get("cost_price")),
        "score": None,
        "source": "持仓快照",
        "reason": "持仓快照中存在，但不在当前本地观察池。",
        "next_step": "进入持仓计划复核是否进入推荐持仓/扩展仅复核；补入只作为本地观察池记录。",
    }


def build_position_reference_text(current_shares, additional_shares, total_share_cap, price):
    # type: (int, int, int, float) -> str
    current_shares = int(normalize_number_or_zero(current_shares))
    additional_shares = int(normalize_number_or_zero(additional_shares))
    total_share_cap = int(normalize_number_or_zero(total_share_cap))
    price = normalize_number_or_zero(price)
    if current_shares > 0:
        if additional_shares > 0:
            return "现 {} 股 / 新增买入观察 +{} 股".format(current_shares, additional_shares)
        if total_share_cap > 0:
            return "现 {} 股 / 上限 {} 股".format(current_shares, total_share_cap)
        return "现 {} 股".format(current_shares)
    if additional_shares > 0:
        value_text = " / 约 {:.0f}".format(additional_shares * price) if price > 0 else ""
        return "新增买入观察 {} 股{}".format(additional_shares, value_text)
    return "暂无仓位参考"


def build_sample_pool_position_reference_text(current_shares, total_share_cap):
    # type: (int, int) -> str
    current_shares = int(normalize_number_or_zero(current_shares))
    total_share_cap = int(normalize_number_or_zero(total_share_cap))
    if current_shares > 0:
        if total_share_cap > 0:
            return "现 {} 股 / 上限 {} 股；买入股数只看持仓计划推荐持仓".format(current_shares, total_share_cap)
        return "现 {} 股；买入股数只看持仓计划推荐持仓".format(current_shares)
    return "观察池样本；股数只在持仓计划推荐持仓行生成"


def build_suppressed_daily_plan_position_reference_text(current_shares, total_share_cap):
    # type: (int, int) -> str
    current_shares = int(normalize_number_or_zero(current_shares))
    total_share_cap = int(normalize_number_or_zero(total_share_cap))
    if current_shares > 0:
        if total_share_cap > 0:
            return "现 {} 股 / 风险上限 {} 股；本行不分配买入股数".format(current_shares, total_share_cap)
        return "现 {} 股；本行不分配买入股数".format(current_shares)
    return "非推荐持仓行；本行不分配买入股数"


def portfolio_recommendation_sort_key(item):
    # type: (Dict[str, Any]) -> Tuple[int, int, str]
    priority_rank = {"high": 0, "medium": 1, "low": 2}.get(str(item.get("priority")), 3)
    category_rank = {"holding": 0, "watchlist": 1, "candidate": 2}.get(str(item.get("category")), 3)
    return (priority_rank, category_rank, normalize_code(item.get("code")))


def has_configured_observation_line(stock):
    # type: (Dict[str, Any]) -> bool
    fields = ("cost_price", "stop_loss", "target_price", "planned_buy_price", "planned_sell_price", "position")
    return any(normalize_number_or_zero(stock.get(field)) > 0 for field in fields)


def meaningful_display_name(name, code):
    # type: (Any, str) -> bool
    text = str(name or "").strip()
    normalized_code = str(code or "").strip().upper()
    return bool(text) and text.upper() != normalized_code


def build_holding_plan_memory_adjustments(memory_context):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    result = {
        "by_code": {},
        "summary": {
            "available": bool(memory_context.get("available")) if isinstance(memory_context, dict) else False,
            "review_count": 0,
            "eligible_official_review_count": 0,
            "skipped_draft_review_count": 0,
            "structured_signal_count": 0,
            "text_fallback_count": 0,
            "adjustment_count": 0,
            "positive_count": 0,
            "negative_count": 0,
        },
    }
    if not isinstance(memory_context, dict) or not memory_context.get("available"):
        return result

    for review in memory_context.get("reviews") or []:
        if not isinstance(review, dict):
            continue
        result["summary"]["review_count"] += 1
        if not is_official_learning_review(review):
            result["summary"]["skipped_draft_review_count"] = int(
                result["summary"].get("skipped_draft_review_count") or 0
            ) + 1
            continue
        result["summary"]["eligible_official_review_count"] = int(
            result["summary"].get("eligible_official_review_count") or 0
        ) + 1
        structured_signals = extract_structured_learning_rank_signals(review)
        if structured_signals:
            result["summary"]["structured_signal_count"] = int(
                result["summary"].get("structured_signal_count") or 0
            ) + len(structured_signals)
            for signal in structured_signals:
                add_holding_plan_memory_adjustment(result, signal.get("code"), signal)
            continue
        result["summary"]["text_fallback_count"] = int(result["summary"].get("text_fallback_count") or 0) + 1
        meta = classify_outcome_review_signal(review)
        adjustment = holding_plan_memory_adjustment_for_review(meta)
        if adjustment == 0:
            continue
        signal = {
            "kind": meta.get("kind"),
            "label": meta.get("label") or "复盘",
            "title": review.get("plan_title") or review.get("advice_title") or "结果复盘",
            "detail": compact_memory_detail(review.get("outcome"), review.get("execution_quality"), review.get("lessons")),
            "date": review.get("review_date") or review.get("trading_date"),
            "adjustment": adjustment,
        }
        if review.get("plan_code"):
            codes = [normalize_code(review.get("plan_code"))]
        else:
            codes = extract_explicit_review_codes_for_rank(review)
        for code in [item for item in codes if item]:
            add_holding_plan_memory_adjustment(result, code, signal)
    return result


def is_official_learning_review(review):
    # type: (Dict[str, Any]) -> bool
    raw = review.get("raw_data") if isinstance(review.get("raw_data"), dict) else {}
    ai_review = raw.get("ai_review") if isinstance(raw.get("ai_review"), dict) else {}
    return bool(raw.get("official_review")) and str(ai_review.get("status") or "") == "ok"


def extract_structured_learning_rank_signals(review):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    raw = review.get("raw_data") if isinstance(review.get("raw_data"), dict) else {}
    sources = [raw]
    ai_review = raw.get("ai_review") if isinstance(raw.get("ai_review"), dict) else {}
    sources.append(ai_review)
    quality_gate = ai_review.get("quality_gate") if isinstance(ai_review.get("quality_gate"), dict) else {}
    sources.append(quality_gate)
    result = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("learning_rank_signals", "learning_rank_signal_updates", "rank_learning_signals"):
            values = source.get(key) if isinstance(source.get(key), list) else []
            for value in values:
                signal = normalize_learning_rank_signal(value, review)
                if signal:
                    result.append(signal)
    return result


def normalize_learning_rank_signal(value, review):
    # type: (Any, Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(value, dict):
        return {}
    code = normalize_code(value.get("code") or value.get("stock_code") or value.get("symbol"))
    if not code:
        code = normalize_code(review.get("plan_code") or review.get("code"))
    if not code:
        return {}
    direction = str(value.get("direction") or value.get("rank_direction") or "").strip().lower()
    raw_adjustment = normalize_number_or_zero(
        value.get("magnitude")
        if value.get("magnitude") is not None
        else value.get("adjustment")
        if value.get("adjustment") is not None
        else value.get("rank_adjustment")
    )
    if raw_adjustment == 0:
        raw_adjustment = default_learning_rank_adjustment(direction)
    adjustment = max(-90.0, min(45.0, raw_adjustment))
    if adjustment == 0:
        return {}
    if adjustment < 0:
        kind = "review_warning" if adjustment <= -30 else "review_watch"
        label = "structured reduce_priority" if adjustment <= -30 else "structured watch_only"
    else:
        kind = "review_done"
        label = "structured raise_priority"
    reason = (
        value.get("reason")
        or value.get("rationale")
        or value.get("verification")
        or value.get("scenario_result")
        or "structured learning rank signal"
    )
    return {
        "code": code,
        "kind": kind,
        "label": value.get("label") or label,
        "title": value.get("title") or review.get("plan_title") or review.get("advice_title") or "structured postmarket learning",
        "detail": compact_memory_detail(
            reason,
            value.get("evidence_family"),
            value.get("scenario_key"),
            value.get("scenario_result"),
            value.get("confidence"),
        ),
        "date": review.get("review_date") or review.get("trading_date"),
        "adjustment": adjustment,
        "direction": direction,
        "structured": True,
    }


def default_learning_rank_adjustment(direction):
    # type: (str) -> float
    if direction == "raise_priority":
        return 25.0
    if direction == "reduce_priority":
        return -65.0
    if direction == "watch_only":
        return -15.0
    return 0.0


def holding_plan_memory_adjustment_for_review(meta):
    # type: (Dict[str, Any]) -> float
    kind = str(meta.get("kind") or "")
    if kind == "review_warning":
        return -65.0
    if kind == "review_watch":
        return -15.0
    if kind == "review_done":
        return 25.0
    return 0.0


def add_holding_plan_memory_adjustment(index, code, signal):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> None
    code = normalize_code(code)
    if not code:
        return
    bucket = index.setdefault("by_code", {}).setdefault(
        code,
        {
            "code": code,
            "adjustment": 0.0,
            "signals": [],
        },
    )
    adjustment = normalize_number_or_zero(signal.get("adjustment"))
    bucket["adjustment"] += adjustment
    bucket["signals"].append(signal)
    summary = index.setdefault("summary", {})
    summary["adjustment_count"] = int(summary.get("adjustment_count") or 0) + 1
    if adjustment > 0:
        summary["positive_count"] = int(summary.get("positive_count") or 0) + 1
    elif adjustment < 0:
        summary["negative_count"] = int(summary.get("negative_count") or 0) + 1


def apply_holding_plan_memory_adjustments(plan_by_code, memory_adjustments):
    # type: (Dict[str, Dict[str, Any]], Dict[str, Any]) -> Dict[str, Any]
    by_code = memory_adjustments.get("by_code") if isinstance(memory_adjustments.get("by_code"), dict) else {}
    applied = 0
    positive = 0
    negative = 0
    for code, adjustment_info in by_code.items():
        stock = plan_by_code.get(normalize_code(code))
        if not stock or not isinstance(adjustment_info, dict):
            continue
        raw_adjustment = normalize_number_or_zero(adjustment_info.get("adjustment"))
        adjustment = max(-90.0, min(45.0, raw_adjustment))
        if adjustment == 0:
            continue
        stock["_memory_rank_adjustment"] = adjustment
        stock["_memory_rank_signals"] = adjustment_info.get("signals") if isinstance(adjustment_info.get("signals"), list) else []
        stock["_memory_rank_reason"] = build_holding_plan_memory_adjustment_reason(stock["_memory_rank_signals"], adjustment)
        stock["_plan_rank_score"] = normalize_number_or_zero(stock.get("_plan_rank_score")) + adjustment
        if stock["_memory_rank_reason"] and stock["_memory_rank_reason"] not in str(stock.get("_plan_reason") or ""):
            stock["_plan_reason"] = "{}；{}".format(str(stock.get("_plan_reason") or "").strip("；"), stock["_memory_rank_reason"]).strip("；")
        applied += 1
        if adjustment > 0:
            positive += 1
        elif adjustment < 0:
            negative += 1
    return {
        "applied_count": applied,
        "positive_applied_count": positive,
        "negative_applied_count": negative,
    }


def build_holding_plan_memory_adjustment_reason(signals, adjustment):
    # type: (List[Dict[str, Any]], float) -> str
    label_text = "；".join(str(item.get("label") or "复盘") for item in signals[:3] if isinstance(item, dict))
    if not label_text:
        label_text = "历史复盘"
    return "复盘样本排序修正 {:+.0f}：{}".format(adjustment, label_text)


def extract_explicit_review_codes_for_rank(review):
    # type: (Dict[str, Any]) -> List[str]
    fields = []
    for key in (
        "code",
        "plan_code",
        "title",
        "outcome",
        "lessons",
        "execution_quality",
        "advice_title",
        "advice_summary",
        "advice_risk_notes",
    ):
        value = review.get(key)
        if value is not None:
            fields.append(str(value))
    tags = review.get("advice_tags")
    if isinstance(tags, list):
        fields.extend(str(tag) for tag in tags)
    return extract_codes_from_text(" ".join(fields))


def extract_codes_from_text(text):
    # type: (str) -> List[str]
    upper = str(text or "").upper()
    codes = []
    for suffix in (".SZ", ".SH"):
        start = 0
        while True:
            pos = upper.find(suffix, start)
            if pos < 0:
                break
            code_start = pos - 6
            code_end = pos + len(suffix)
            if code_start >= 0 and upper[code_start:pos].isdigit():
                code = normalize_code(upper[code_start:code_end])
                if code and code not in codes:
                    codes.append(code)
            start = pos + len(suffix)
    return codes


def candidate_to_holding_plan_stock(candidate):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(candidate.get("code"))
    reasons = candidate.get("reasons") if isinstance(candidate.get("reasons"), list) else []
    return {
        "code": code,
        "name": candidate.get("name") or code,
        "cost_price": 0,
        "stop_loss": 0,
        "target_price": 0,
        "planned_buy_price": 0,
        "planned_sell_price": 0,
        "position": 0,
        "close": normalize_number_or_zero(candidate.get("close")),
        "notes": "研究候选 {}".format("；".join(str(reason) for reason in reasons[:2])),
    }


def merge_holding_plan_stock(plan_by_code, code, stock, source, rank_score, reason):
    # type: (Dict[str, Dict[str, Any]], str, Dict[str, Any], str, float, str) -> Dict[str, Any]
    existing = plan_by_code.get(code)
    if existing:
        merged = dict(existing)
        for key, value in stock.items():
            if key in ("code", "_plan_source", "_plan_rank_score", "_plan_reason"):
                continue
            if key == "name":
                if meaningful_display_name(value, code):
                    merged[key] = value
                continue
            if value not in (None, "", 0):
                merged[key] = value
        source_set = set(str(merged.get("_plan_source") or "").split("+"))
        source_set.add(source)
        merged["_plan_source"] = "+".join(sorted(item for item in source_set if item))
        merged["_plan_rank_score"] = max(normalize_number_or_zero(merged.get("_plan_rank_score")), rank_score)
        if reason and reason not in str(merged.get("_plan_reason") or ""):
            merged["_plan_reason"] = "{}；{}".format(str(merged.get("_plan_reason") or "").strip("；"), reason).strip("；")
        plan_by_code[code] = merged
        return merged
    item = dict(stock)
    item["_plan_source"] = source
    item["_plan_rank_score"] = rank_score
    item["_plan_reason"] = reason
    plan_by_code[code] = item
    return item


def build_holding_plan_source_pool(stocks, holdings_status, raw_candidates, profile, memory_context=None, evidence_context=None, quote_by_code=None):
    # type: (List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], Any, Any, Any) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]
    plan_by_code = {}  # type: Dict[str, Dict[str, Any]]
    watchlist_count = 0
    candidate_pool_count = 0
    candidate_added_count = 0
    restricted_excluded = 0
    holdings_snapshot_available = bool(holdings_status.get("available"))

    for stock in stocks:
        code = normalize_code(stock.get("code"))
        if not code:
            continue
        watchlist_count += 1
        score = 120.0 if has_configured_observation_line(stock) else 5.0
        merge_holding_plan_stock(plan_by_code, code, dict(stock), "watchlist", score, "本地观察池；不因自选身份自动进入持仓计划")

    holding_codes = set()
    for holding in holdings_status.get("positions", []):
        code = normalize_code(holding.get("code"))
        if not code:
            continue
        holding_codes.add(code)
        holding_position = int(normalize_number_or_zero(holding.get("position")))
        holding_market_value = normalize_number_or_zero(holding.get("market_value"))
        holding_latest_price = normalize_number_or_zero(holding.get("latest_price"))
        if holding_latest_price <= 0 and holding_position > 0 and holding_market_value > 0:
            holding_latest_price = holding_market_value / holding_position
        holding_stock = {
            "code": code,
            "name": holding.get("name") or code,
            "cost_price": normalize_number_or_zero(holding.get("cost_price")),
            "stop_loss": 0,
            "target_price": 0,
            "planned_buy_price": 0,
            "planned_sell_price": 0,
            "position": holding_position,
            "available_position": int(normalize_number_or_zero(holding.get("available_position"))),
            "latest_price": holding_latest_price,
            "latest_price_source": "holding_snapshot_price",
            "latest_price_source_label": "holding snapshot price",
            "market_value": holding_market_value,
            "notes": "当前持仓",
        }
        merge_holding_plan_stock(plan_by_code, code, holding_stock, "holding", 10000.0, "当前真实持仓")

    for candidate in raw_candidates:
        code = normalize_code(candidate.get("code"))
        if not code:
            continue
        decision = candidate.get("decision") if isinstance(candidate.get("decision"), dict) else {}
        decision_value = str(decision.get("decision") or "").lower()
        if decision_value == "rejected":
            continue
        candidate_pool_count += 1
        holding_position = 1 if code in holding_codes else 0
        access = market_access_for_code(code, profile, holding_position)
        if access.get("restricted") and code not in holding_codes:
            restricted_excluded += 1
            continue
        score = normalize_number_or_zero(candidate.get("score"))
        candidate_stock = candidate_to_holding_plan_stock(candidate)
        item = merge_holding_plan_stock(
            plan_by_code,
            code,
            candidate_stock,
            "candidate",
            1000.0 + score,
            "最新全市场研究候选，评分 {:.1f}".format(score),
        )
        item["_candidate_score"] = score
        item["_candidate_run_id"] = int(candidate.get("run_id") or 0)
        item["_candidate_reasons"] = candidate.get("reasons") if isinstance(candidate.get("reasons"), list) else []
        candidate_added_count += 1

    memory_adjustments = build_holding_plan_memory_adjustments(memory_context if isinstance(memory_context, dict) else {})
    memory_apply_summary = apply_holding_plan_memory_adjustments(plan_by_code, memory_adjustments)

    pool = []
    observation_only = []
    for item in plan_by_code.values():
        code = normalize_code(item.get("code"))
        source_parts = set(str(item.get("_plan_source") or "").split("+"))
        is_holding = "holding" in source_parts or (
            not holdings_snapshot_available and int(normalize_number_or_zero(item.get("position"))) > 0
        )
        is_candidate = normalize_number_or_zero(item.get("_candidate_score")) > 0
        item["_plan_is_holding"] = bool(is_holding)
        if not (is_holding or is_candidate):
            if "watchlist" in source_parts or has_configured_observation_line(item):
                item["_plan_observation_only"] = True
                item["_plan_selected"] = False
                item["_plan_core"] = False
                item["_why_excluded"] = "仅保留在本地观察池；没有真实持仓或当日研究候选信号，不占用今日持仓计划名额。"
                observation_only.append(item)
            continue
        access = market_access_for_code(code, profile, item.get("position"))
        if access.get("restricted") and int(access.get("current_shares") or 0) <= 0:
            restricted_excluded += 1
            continue
        item["_market_access"] = access
        pool.append(item)

    evidence_rank_summary = apply_holding_plan_preselection_evidence(
        pool,
        evidence_context=evidence_context,
        quote_by_code=quote_by_code,
        profile=profile,
    )

    for item in pool:
        item["_plan_core_score"] = holding_plan_core_score(item)

    ranked_pool = sorted(pool, key=holding_plan_core_sort_key)
    source_count = len(ranked_pool)
    source_total = source_count + len(observation_only)

    recommendation_candidates = [
        item for item in ranked_pool
        if holding_plan_recommendation_eligible(item)
    ]
    holding_review_candidates = [
        item for item in ranked_pool
        if item.get("_plan_is_holding")
    ]
    holding_review_codes = set(normalize_code(item.get("code")) for item in holding_review_candidates)
    core_candidates = []
    core_codes_for_capacity = set()
    for item in recommendation_candidates:
        if len(core_candidates) >= HOLDING_PLAN_CORE_LIMIT:
            break
        code = normalize_code(item.get("code"))
        if not code:
            continue
        trial_core_codes = set(core_codes_for_capacity)
        trial_core_codes.add(code)
        required_holding_codes = holding_review_codes - trial_core_codes
        if len(trial_core_codes) + len(required_holding_codes) > HOLDING_PLAN_MAX_ITEMS:
            continue
        core_candidates.append(item)
        core_codes_for_capacity.add(code)
    core_codes = set(normalize_code(item.get("code")) for item in core_candidates)

    selected_codes = set()
    selected = []
    for item in sorted(core_candidates, key=holding_plan_display_sort_key):
        code = normalize_code(item.get("code"))
        if not code or code in selected_codes:
            continue
        item["_plan_core"] = True
        item["_plan_buy_allocation_eligible"] = True
        selected_codes.add(code)
        selected.append(item)

    extended_holding_candidates = [
        item
        for item in ranked_pool
        if normalize_code(item.get("code")) not in selected_codes and item.get("_plan_is_holding")
    ]
    extended_other_candidates = [
        item
        for item in ranked_pool
        if normalize_code(item.get("code")) not in selected_codes and not item.get("_plan_is_holding")
    ]
    extended_candidates = (
        sorted(extended_holding_candidates, key=holding_plan_extended_sort_key)
        + sorted(extended_other_candidates, key=holding_plan_extended_sort_key)
    )
    for item in extended_candidates:
        if len(selected) >= HOLDING_PLAN_MAX_ITEMS:
            break
        code = normalize_code(item.get("code"))
        if not code or code in selected_codes:
            continue
        item["_plan_core"] = False
        item["_plan_buy_allocation_eligible"] = False
        selected_codes.add(code)
        selected.append(item)

    selected = sorted(selected, key=holding_plan_display_sort_key)
    for index, item in enumerate(selected, start=1):
        item["_plan_rank"] = index
        item["_plan_selected"] = True

    excluded = []
    for item in ranked_pool:
        code = normalize_code(item.get("code"))
        if code in selected_codes:
            continue
        item["_plan_selected"] = False
        item["_plan_core"] = False
        item["_plan_buy_allocation_eligible"] = False
        excluded.append(item)
    for index, item in enumerate(excluded, start=len(selected) + 1):
        item["_plan_rank"] = index
    for index, item in enumerate(observation_only, start=len(selected) + len(excluded) + 1):
        item["_plan_rank"] = index
    excluded_preview_items = excluded + observation_only

    meta = {
        "plan_kind": "holding_plan",
        "core_target": HOLDING_PLAN_CORE_LIMIT,
        "max_items": HOLDING_PLAN_MAX_ITEMS,
        "source_total": source_total,
        "planning_pool_count": source_count,
        "recommendation_candidate_count": len(recommendation_candidates),
        "included_count": len(selected),
        "core_included_count": len([item for item in selected if item.get("_plan_core")]),
        "extended_included_count": len([item for item in selected if not item.get("_plan_core")]),
        "recommended_holding_count": len([item for item in selected if item.get("_plan_core")]),
        "recommended_holding_ideal_max": HOLDING_PLAN_CORE_LIMIT,
        "recommended_holding_hard_limit": HOLDING_PLAN_CORE_LIMIT,
        "review_hard_limit": HOLDING_PLAN_MAX_ITEMS,
        "portfolio_selection_model": "ranked_sample_pool_with_daily_subtraction",
        "core_candidate_supported_count": len([
            item for item in selected
            if item.get("_plan_core") and normalize_number_or_zero(item.get("_candidate_score")) > 0
        ]),
        "holding_review_prioritized": True,
        "holding_review_candidate_count": len(holding_review_candidates),
        "holding_review_included_count": len([
            item for item in selected
            if item.get("_plan_is_holding")
        ]),
        "recommended_holding_capacity_after_holdings": len(core_candidates),
        "core_holding_only_count": len([
            item for item in selected
            if item.get("_plan_core") and normalize_number_or_zero(item.get("_candidate_score")) <= 0
        ]),
        "review_row_count": len(selected),
        "overflow_count": max(0, source_total - len(selected)),
        "excluded_preview": [compact_holding_plan_excluded_item(item) for item in excluded_preview_items[:HOLDING_PLAN_EXCLUDED_PREVIEW_LIMIT]],
        "watchlist_pool_count": watchlist_count,
        "watchlist_observation_only_count": len(observation_only),
        "candidate_pool_count": candidate_pool_count,
        "candidate_added_count": candidate_added_count,
        "holding_count": len(holding_codes),
        "restricted_excluded": restricted_excluded,
        "automatic_subtraction_evidence_gap_count": len([
            item for item in excluded_preview_items
            if build_holding_plan_subtraction_evidence_gaps(item)
        ]),
        "automatic_subtraction_conflict_count": sum(
            int(normalize_number_or_zero(item.get("_preselection_conflict_count")))
            for item in excluded_preview_items
        ),
        "automatic_subtraction_adaptive_review_count": sum(
            int(normalize_number_or_zero(item.get("_preselection_adaptive_review_count")))
            for item in excluded_preview_items
        ),
        "memory_review_count": int((memory_adjustments.get("summary") or {}).get("review_count") or 0),
        "memory_official_review_count": int((memory_adjustments.get("summary") or {}).get("eligible_official_review_count") or 0),
        "memory_draft_review_skipped_count": int((memory_adjustments.get("summary") or {}).get("skipped_draft_review_count") or 0),
        "memory_rank_adjustment_count": int(memory_apply_summary.get("applied_count") or 0),
        "memory_rank_positive_count": int(memory_apply_summary.get("positive_applied_count") or 0),
        "memory_rank_negative_count": int(memory_apply_summary.get("negative_applied_count") or 0),
        "memory_rank_policy": "只有 AI 复核通过的正式盘后复盘样本才能改变排序权重；手动备注和未复核草稿只作上下文。负面复盘降优先级，正面复盘小幅加分；不覆盖真实持仓、风控、可用资金和交易权限约束。",
        "evidence_ranking_applied": bool(evidence_rank_summary.get("evaluated_count")),
        "evidence_rank_adjustment_count": int(evidence_rank_summary.get("adjusted_count") or 0),
        "evidence_rank_positive_count": int(evidence_rank_summary.get("positive_adjusted_count") or 0),
        "evidence_rank_negative_count": int(evidence_rank_summary.get("negative_adjusted_count") or 0),
        "evidence_rank_conflict_count": int(evidence_rank_summary.get("conflict_count") or 0),
        "evidence_rank_missing_count": int(evidence_rank_summary.get("missing_count") or 0),
        "evidence_rank_policy": "推荐持仓入选前会先生成本地多因子证据预审：历史日线/候选强度、公司/行业/新闻线索、持仓现金约束、只读活动和复盘记忆都会参与排序修正。互证支持提高优先级，冲突、缺口和低置信度降低优先级；观察池身份本身不加推荐分。",
        "seat_policy": "推荐持仓采用每日小组合席位制：推荐持仓硬上限 8 行，理想工作量控制在 8 行以内；持仓计划总复核清单硬上限 15 行。真实持仓优先保留在总复核里，剩余席位再给每日推荐候选；观察池、候选和真实持仓共同形成样本池，但只有证据排序靠前且具备当日研究候选信号的标的才进入推荐持仓。",
        "sample_pool_policy": "观察池只是样本池/跟踪清单；跟踪候选、补入持仓或保存观察配置都不会直接增加推荐仓位席位。",
        "daily_rebalance_policy": "每次刷新都会重新排序并做减法：低排名样本留在观察/研究池，下一次盘前或手动刷新再重新竞争推荐持仓席位。",
        "recommendation_update_policy": "推荐持仓每天从全样本池重新选择最优标的；自选观察数量增加只扩大样本，不扩大推荐组合。",
        "selection_policy": "本地观察池只是样本池；最新研究候选会自动参与每日排序，不需要先跟踪到观察池。今日持仓计划优先保留真实持仓做止盈/风控复核，再从全样本池里挑出有当日研究候选信号且未被交易权限屏蔽的最优标的进入推荐持仓，推荐持仓控制在 8 行以内；剩余名额再补少量扩展候选，总复核清单最多 15 行。",
        "core_selection_policy": "推荐持仓必须有当日研究候选信号；真实持仓会保留止盈和风控复核，但不会仅因已经持有或在观察池里就自动占用推荐持仓或推荐买入资金。",
        "subtraction_policy": "纯观察池样本不会自动占用持仓计划名额；低排名来源会被每日自动减法剔除并保留在观察/研究池，下一次刷新重新竞争推荐持仓和扩展仅复核位置。",
        "buy_allocation_policy": "买入价格、买入股数和买入金额只给推荐持仓标的；扩展仅复核、纯持仓风险行、交易权限屏蔽行只生成止盈/风控观察。",
    }
    return selected, meta


def compact_holding_plan_excluded_item(stock):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(stock.get("code"))
    return {
        "code": code,
        "name": stock.get("name") or code,
        "plan_rank": int(normalize_number_or_zero(stock.get("_plan_rank"))),
        "plan_source": stock.get("_plan_source") or "watchlist",
        "plan_source_label": holding_plan_source_label(stock.get("_plan_source")),
        "plan_reason": stock.get("_plan_reason") or "",
        "memory_rank_adjustment": normalize_number_or_zero(stock.get("_memory_rank_adjustment")),
        "memory_rank_reason": stock.get("_memory_rank_reason") or "",
        "memory_rank_signal_count": len(stock.get("_memory_rank_signals") or []) if isinstance(stock.get("_memory_rank_signals"), list) else 0,
        "preselection_evidence_score": normalize_number_or_zero(stock.get("_preselection_evidence_score")),
        "preselection_rank_adjustment": normalize_number_or_zero(stock.get("_preselection_rank_adjustment")),
        "preselection_evidence_confidence": stock.get("_preselection_evidence_confidence") or "",
        "preselection_conflict_count": int(normalize_number_or_zero(stock.get("_preselection_conflict_count"))),
        "preselection_missing_count": int(normalize_number_or_zero(stock.get("_preselection_missing_count"))),
        "preselection_adaptive_review_count": int(normalize_number_or_zero(stock.get("_preselection_adaptive_review_count"))),
        "preselection_adaptive_review_summary": stock.get("_preselection_adaptive_review_summary") or "",
        "preselection_evidence_summary": stock.get("_preselection_evidence_summary") or "",
        "candidate_score": normalize_number_or_zero(stock.get("_candidate_score")),
        "plan_core_score": normalize_number_or_zero(stock.get("_plan_core_score")),
        "position": int(normalize_number_or_zero(stock.get("position"))),
        "subtraction_reason": build_holding_plan_subtraction_reason(stock),
        "subtraction_evidence_gaps": build_holding_plan_subtraction_evidence_gaps(stock),
        "subtraction_next_action": build_holding_plan_subtraction_next_action(stock),
        "why_excluded": stock.get("_why_excluded") or "排名超过今日持仓计划上限；保留在观察/研究池，下一次刷新重新排序。",
    }


def build_holding_plan_subtraction_reason(stock):
    # type: (Dict[str, Any]) -> str
    access = stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else {}
    if access.get("restricted"):
        return access.get("reason") or "本地交易权限屏蔽，不进入新增买入推荐。"
    if stock.get("_plan_observation_only"):
        return stock.get("_why_excluded") or "仅作为观察池样本保留，缺少真实持仓或当日研究候选信号。"
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    if candidate_score <= 0 and not stock.get("_plan_is_holding"):
        return "缺少当日研究候选信号，不能竞争推荐持仓席位。"
    conflict_count = int(normalize_number_or_zero(stock.get("_preselection_conflict_count")))
    missing_count = int(normalize_number_or_zero(stock.get("_preselection_missing_count")))
    if conflict_count > 0:
        return "证据预审存在 {} 项互证冲突，先留在观察/研究池。".format(conflict_count)
    if missing_count > 0:
        return "证据预审仍有 {} 项缺口，排名低于今日持仓计划席位。".format(missing_count)
    if normalize_number_or_zero(stock.get("_memory_rank_adjustment")) < 0:
        return "历史复盘对该标的降权，暂不进入今日推荐持仓。"
    return stock.get("_why_excluded") or "综合排序低于今日 8 个以内推荐席位或 15 行复核上限，下一次刷新重新竞争。"


def build_holding_plan_subtraction_evidence_gaps(stock):
    # type: (Dict[str, Any]) -> List[str]
    gaps = []  # type: List[str]
    access = stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else {}
    if access.get("restricted"):
        gaps.append("本地交易权限屏蔽")
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    if candidate_score <= 0:
        if stock.get("_plan_is_holding"):
            gaps.append("缺少当日研究候选信号，保留持仓风控复核")
        else:
            gaps.append("缺少当日研究候选信号")
    conflict_count = int(normalize_number_or_zero(stock.get("_preselection_conflict_count")))
    missing_count = int(normalize_number_or_zero(stock.get("_preselection_missing_count")))
    adaptive_count = int(normalize_number_or_zero(stock.get("_preselection_adaptive_review_count")))
    if conflict_count > 0:
        gaps.append("互证冲突{}项".format(conflict_count))
    if missing_count > 0:
        gaps.append("证据缺口{}项".format(missing_count))
    if adaptive_count > 0:
        gaps.append("自适应追问{}项".format(adaptive_count))
    if normalize_number_or_zero(stock.get("_memory_rank_adjustment")) < 0:
        gaps.append("复盘降权{}".format(format_signed_number(stock.get("_memory_rank_adjustment"))))
    summary = str(stock.get("_preselection_adaptive_review_summary") or "").strip()
    if summary:
        gaps.append(summary[:80])
    if not gaps:
        gaps.append("综合排序低于今日持仓席位")
    return unique_texts(gaps)[:6]


def build_holding_plan_subtraction_next_action(stock):
    # type: (Dict[str, Any]) -> str
    access = stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else {}
    if access.get("restricted"):
        return "保留历史研究和行情观察；非持仓标的不进入新增买入推荐。"
    if stock.get("_plan_observation_only"):
        return "继续留在观察池；等待下一轮候选刷新，或补齐公司/行业/新闻证据后再竞争。"
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    if candidate_score <= 0:
        return "先补齐当日研究候选信号；没有候选信号时不分配推荐买入席位。"
    conflict_count = int(normalize_number_or_zero(stock.get("_preselection_conflict_count")))
    missing_count = int(normalize_number_or_zero(stock.get("_preselection_missing_count")))
    adaptive_count = int(normalize_number_or_zero(stock.get("_preselection_adaptive_review_count")))
    if conflict_count > 0 or missing_count > 0 or adaptive_count > 0:
        return "优先补齐减法依据里的证据缺口；盘前 AI 复核后再决定是否进入小持仓计划。"
    if normalize_number_or_zero(stock.get("_memory_rank_adjustment")) < 0:
        return "先复核过往失败或风险样本，确认降权原因解除后再提高优先级。"
    return "不手动扩容推荐持仓；下一次盘前或手动刷新重新排序。"


def unique_texts(values):
    # type: (List[Any]) -> List[str]
    result = []
    seen = set()
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def format_signed_number(value):
    # type: (Any) -> str
    number = normalize_number_or_zero(value)
    if number > 0:
        return "+{:.0f}".format(number)
    if number < 0:
        return "{:.0f}".format(number)
    return "0"


def build_holding_recommendation_contract(summary, rows):
    # type: (Dict[str, Any], List[Dict[str, Any]]) -> Dict[str, Any]
    recommended_count = int(normalize_number_or_zero(summary.get("recommended_holding_count") or summary.get("core_included_count")))
    recommended_limit = int(normalize_number_or_zero(summary.get("recommended_holding_limit") or summary.get("core_target") or HOLDING_PLAN_CORE_LIMIT))
    recommended_hard_limit = int(normalize_number_or_zero(summary.get("recommended_holding_hard_limit") or recommended_limit or HOLDING_PLAN_CORE_LIMIT))
    review_count = int(normalize_number_or_zero(summary.get("included_count") or summary.get("review_row_count") or len(rows)))
    review_hard_limit = int(normalize_number_or_zero(summary.get("review_hard_limit") or summary.get("max_items") or HOLDING_PLAN_MAX_ITEMS))
    source_total = int(normalize_number_or_zero(summary.get("source_total") or review_count))
    overflow_count = int(normalize_number_or_zero(summary.get("overflow_count")))
    observation_only_count = int(normalize_number_or_zero(summary.get("watchlist_observation_only_count")))
    non_core_buy_rows = []
    core_without_candidate_signal = []
    restricted_core_rows = []
    oversized_sell_rows = []
    oversized_risk_rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = normalize_code(row.get("code"))
        suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
        buy_shares = int(normalize_number_or_zero(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares")))
        sell_shares = int(normalize_number_or_zero(suggestion.get("sell_shares")))
        risk_shares = int(normalize_number_or_zero(suggestion.get("risk_shares")))
        sellable_shares = int(normalize_number_or_zero(row.get("sellable_position")))
        if not row.get("plan_core") and buy_shares > 0:
            non_core_buy_rows.append(code)
        if row.get("plan_core") and normalize_number_or_zero(row.get("candidate_score")) <= 0:
            core_without_candidate_signal.append(code)
        access = row.get("market_access") if isinstance(row.get("market_access"), dict) else {}
        if row.get("plan_core") and access.get("restricted"):
            restricted_core_rows.append(code)
        if sell_shares > sellable_shares:
            oversized_sell_rows.append(code)
        if risk_shares > sellable_shares:
            oversized_risk_rows.append(code)
    violations = []
    if bool(summary.get("observation_pool_is_recommendation_source")):
        violations.append("observation_pool_promotes_recommendation")
    if recommended_count > recommended_limit or recommended_count > recommended_hard_limit:
        violations.append("recommended_holding_limit_exceeded")
    if review_count > review_hard_limit:
        violations.append("review_hard_limit_exceeded")
    if not bool(summary.get("buy_allocation_core_only")):
        violations.append("buy_allocation_not_core_only")
    if not bool(summary.get("buy_allocation_requires_candidate_signal")):
        violations.append("buy_allocation_missing_candidate_signal_gate")
    if not bool(summary.get("recommended_from_candidate_signal_only")):
        violations.append("recommended_not_candidate_signal_only")
    if non_core_buy_rows:
        violations.append("non_core_buy_allocation")
    if core_without_candidate_signal:
        violations.append("core_without_candidate_signal")
    if restricted_core_rows:
        violations.append("restricted_core_recommendation")
    if oversized_sell_rows:
        violations.append("sell_shares_exceed_sellable_position")
    if oversized_risk_rows:
        violations.append("risk_shares_exceed_sellable_position")
    return {
        "version": "2026-07-04-holding-recommendation-contract-v2",
        "status": "ready" if not violations else "violation",
        "portfolio_language": "holding_plan",
        "sample_pool_role": "observation_only",
        "self_select_impact": "expands_sample_pool_only",
        "candidate_tracking_impact": "local_tracking_only",
        "recommended_group_role": "buy_allocation_surface",
        "sample_pool_buy_allocation_allowed": False,
        "sample_pool_buy_sizing_visible": False,
        "recommendation_count_independent_from_watchlist_count": True,
        "recommended_holding_ideal_max": HOLDING_PLAN_CORE_LIMIT,
        "recommended_holding_hard_limit": recommended_hard_limit,
        "review_hard_limit": review_hard_limit,
        "recommended_holding_count": recommended_count,
        "review_row_count": review_count,
        "source_total": source_total,
        "automatic_subtraction_count": overflow_count,
        "watchlist_observation_only_count": observation_only_count,
        "daily_update_mode": "rerank_and_subtract_each_refresh",
        "selection_sources": [
            "current_holdings_for_review",
            "latest_research_candidates_for_recommendation",
            "watchlist_observation_pool_for_sample_context",
        ],
        "hard_rules": {
            "observation_pool_is_recommendation_source": False,
            "recommended_from_candidate_signal_only": True,
            "buy_allocation_core_only": True,
            "buy_allocation_requires_candidate_signal": True,
            "extended_rows_receive_buy_allocation": False,
            "sample_pool_rows_receive_buy_sizing": False,
            "watchlist_count_changes_recommended_count": False,
            "restricted_non_holdings_can_be_recommended": False,
        },
        "non_core_buy_rows": [code for code in non_core_buy_rows if code],
        "core_without_candidate_signal": [code for code in core_without_candidate_signal if code],
        "restricted_core_rows": [code for code in restricted_core_rows if code],
        "oversized_sell_rows": [code for code in oversized_sell_rows if code],
        "oversized_risk_rows": [code for code in oversized_risk_rows if code],
        "violation_count": len(violations),
        "violations": violations,
        "summary": "自选/观察池只扩大样本量；推荐持仓是每日重新排序后的少数席位，推荐买入股数只允许出现在推荐持仓且有当日研究候选信号的行。",
    }


def apply_live_plan_official_status_summary(summary, frozen_plan):
    # type: (Dict[str, Any], Dict[str, Any]) -> None
    """Separate the intraday comparison draft from the frozen official plan."""
    frozen_plan = frozen_plan if isinstance(frozen_plan, dict) else {}
    frozen_available = bool(frozen_plan.get("available"))
    frozen_official = bool(frozen_plan.get("official_manual_reference"))
    frozen_ai_status = str(frozen_plan.get("ai_status") or "missing")
    frozen_decision_status = str(frozen_plan.get("decision_status") or "")
    frozen_decision_label = str(frozen_plan.get("decision_status_label") or frozen_plan.get("label") or "")
    frozen_ready = bool(frozen_available and frozen_official and frozen_ai_status == "ok")

    summary["ai_required_for_final_plan"] = True
    summary["live_plan_ai_status"] = "intraday_comparison_only"
    summary["live_plan_decision_status"] = "intraday_draft_for_triggers"
    summary["live_plan_decision_status_label"] = "盘中实时表只做触发对照，不覆盖盘前正式计划"
    summary["official_plan_available"] = frozen_ready
    summary["official_plan_ai_status"] = frozen_ai_status
    summary["official_plan_decision_status"] = frozen_decision_status
    summary["official_plan_decision_status_label"] = frozen_decision_label
    summary["official_plan_target_date"] = frozen_plan.get("target_date") or ""
    summary["official_plan_path"] = frozen_plan.get("path") or frozen_plan.get("official_path") or ""
    summary["official_plan_generated_at"] = frozen_plan.get("generated_at") or frozen_plan.get("source_generated_at") or ""
    summary["official_plan"] = False
    summary["official_plan_policy"] = (
        "今日持仓计划实时页只显示盘中触发对照草稿；当天正式人工参考来自盘前冻结且 AI 复核通过的持仓计划。"
    )
    if frozen_ready:
        summary["ai_status"] = "ok"
        summary["decision_status"] = "intraday_draft_with_official_frozen_plan"
        summary["decision_status_label"] = "正式盘前计划已 AI 复核；实时表仅做盘中触发对照"
    else:
        summary["ai_status"] = "pending_premarket_snapshot"
        summary["decision_status"] = "local_draft_pending_ai"
        summary["decision_status_label"] = "本地草稿，等待盘前冻结和 AI 复核"


def build_formal_decision_workflow_contract(summary):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    """Expose the draft/official/learning boundary as machine-checkable data."""
    review_contract = summary.get("decision_review_contract") if isinstance(summary.get("decision_review_contract"), dict) else {}
    review_gate = review_contract.get("official_gate") if isinstance(review_contract.get("official_gate"), dict) else {}
    holding_contract = summary.get("holding_recommendation_contract") if isinstance(summary.get("holding_recommendation_contract"), dict) else {}
    frozen = summary.get("official_frozen_plan") if isinstance(summary.get("official_frozen_plan"), dict) else {}
    command = str(summary.get("ai_gate_command") or "")
    interface_orders_scope = str(summary.get("activity_interface_orders_scope") or "current_day")
    interface_trades_scope = str(summary.get("activity_interface_trades_scope") or "current_day")
    historical_methods = summary.get("activity_interface_historical_order_trade_methods")
    if not isinstance(historical_methods, list):
        historical_methods = []
    broker_historical_backfill_available = True if summary.get("activity_interface_broker_historical_backfill_available") is True else False
    violations = []
    if not bool(summary.get("ai_required_for_final_plan")):
        violations.append("final_plan_ai_not_required")
    if bool(summary.get("official_plan")):
        violations.append("live_plan_marked_official")
    if "-Official" not in command:
        violations.append("official_pipeline_command_missing_official_flag")
    if review_gate.get("premarket_plan_requires_ai") is not True:
        violations.append("premarket_plan_ai_gate_missing")
    if review_gate.get("premarket_brief_requires_ai") is not True:
        violations.append("premarket_brief_ai_gate_missing")
    if review_gate.get("postmarket_learning_requires_ai") is not True:
        violations.append("postmarket_learning_ai_gate_missing")
    if review_gate.get("draft_is_not_official") is not True:
        violations.append("draft_official_boundary_missing")
    if holding_contract.get("status") not in ("ready", None):
        violations.append("holding_recommendation_contract_not_ready")

    return {
        "version": "2026-07-04-formal-decision-workflow-v1",
        "status": "ready" if not violations else "violation",
        "live_daily_plan_role": "draft_and_intraday_comparison_only",
        "official_premarket_plan_source": "ai_reviewed_frozen_holding_plan",
        "official_premarket_brief_source": "ai_reviewed_final_premarket_brief",
        "postmarket_learning_source": "ai_reviewed_postmarket_review_only",
        "premarket_freeze_required": True,
        "premarket_plan_requires_ai": True,
        "premarket_brief_requires_ai": True,
        "postmarket_learning_requires_ai": True,
        "intraday_live_recompute_can_change_official_plan": False,
        "context_expansion_required": True,
        "activity_evidence_scope": "read_only_current_day_orders_trades_plus_local_archives",
        "activity_readiness_gate": "enabled_before_long_probe_for_premarket_and_postmarket_collect_activity",
        "activity_readiness_command": ".\\run_activity_readiness.ps1",
        "qmt_activity_query_scope": "orders={}; trades={}".format(interface_orders_scope or "--", interface_trades_scope or "--"),
        "historical_activity_requires_local_archives": True,
        "historical_order_trade_methods": historical_methods,
        "broker_historical_backfill_available": broker_historical_backfill_available,
        "activity_interface_summary": summary.get("activity_interface_summary") or "",
        "draft_outputs_can_update_ranking": False,
        "official_learning_updates_ranking": True,
        "official_pipeline_command": command,
        "postmarket_learning_command": ".\\run_postmarket_review.ps1 -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata -WriteMemory",
        "activity_refresh_command": ".\\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -AutoUserdata",
        "current_state": {
            "decision_status": summary.get("decision_status") or "",
            "official_plan": bool(summary.get("official_plan")),
            "frozen_available": bool(frozen.get("available")),
            "frozen_official": bool(frozen.get("official_manual_reference")),
            "frozen_ai_status": frozen.get("ai_status") or "",
            "activity_evidence_status": summary.get("activity_evidence_status") or "",
            "activity_snapshot_code_count": int(normalize_number_or_zero(summary.get("activity_snapshot_code_count"))),
            "activity_historical_code_count": int(normalize_number_or_zero(summary.get("activity_historical_code_count"))),
            "activity_distinct_archive_days": int(normalize_number_or_zero(summary.get("activity_distinct_archive_days"))),
            "activity_min_distinct_archive_days_required": int(normalize_number_or_zero(summary.get("activity_min_distinct_archive_days_required"))),
            "activity_archive_policy_ready": bool(summary.get("activity_archive_policy_ready")),
            "activity_interface_orders_scope": interface_orders_scope,
            "activity_interface_trades_scope": interface_trades_scope,
            "activity_failure_status": summary.get("activity_failure_status") or "",
            "official_postmarket_review_count": int(normalize_number_or_zero(summary.get("memory_official_review_count"))),
        },
        "hard_rules": {
            "live_daily_plan_is_not_official": True,
            "official_reference_requires_frozen_plan_ai_ok": True,
            "premarket_brief_requires_ai_ok": True,
            "postmarket_memory_write_requires_ai_ok": True,
            "ai_must_add_context_specific_cross_check": True,
            "activity_read_requires_explicit_confirmation": True,
            "activity_long_probe_uses_readiness_gate": True,
            "activity_missing_remains_evidence_gap": True,
            "historical_activity_is_local_archive_only": True,
            "draft_reviews_do_not_change_future_ranking": True,
            "no_broker_execution_or_instruction": True,
        },
        "violations": violations,
        "violation_count": len(violations),
        "summary": (
            "Live daily plan is only a draft/comparison surface. The formal morning reference requires "
            "a frozen holding plan and final premarket brief with AI review OK. Postmarket learning can "
            "affect future ranking only after AI-reviewed memory write. QMT activity evidence is read-only "
            "current-day order/trade data plus local archives; missing activity remains an evidence gap."
        ),
    }


def apply_holding_plan_preselection_evidence(pool, evidence_context=None, quote_by_code=None, profile=None):
    # type: (List[Dict[str, Any]], Any, Any, Any) -> Dict[str, Any]
    context = evidence_context if isinstance(evidence_context, dict) else {}
    quote_map = quote_by_code if isinstance(quote_by_code, dict) else {}
    profile = profile if isinstance(profile, dict) else {}
    external_notes = context.get("external_notes") if isinstance(context.get("external_notes"), dict) else {}
    memory_context = context.get("memory_context") if isinstance(context.get("memory_context"), dict) else {}
    activity_context = context.get("activity_context") if isinstance(context.get("activity_context"), dict) else {}
    research_context = context.get("research_context") if isinstance(context.get("research_context"), dict) else {}
    summary = {
        "evaluated_count": 0,
        "adjusted_count": 0,
        "positive_adjusted_count": 0,
        "negative_adjusted_count": 0,
        "conflict_count": 0,
        "missing_count": 0,
    }
    for item in pool:
        try:
            row = build_holding_plan_preselection_row(item, quote_map, profile)
            evidence = build_decision_evidence(
                row,
                external_notes=external_notes,
                memory_context=memory_context,
                activity_context=activity_context,
                research_context=research_context,
            )
            compact = compact_holding_plan_preselection_evidence(evidence)
            adjustment = calculate_holding_plan_evidence_rank_adjustment(compact)
            item["_preselection_evidence_score"] = compact.get("score")
            item["_preselection_evidence_confidence"] = compact.get("confidence") or ""
            item["_preselection_supported_count"] = compact.get("supported_count")
            item["_preselection_conflict_count"] = compact.get("conflict_count")
            item["_preselection_needs_review_count"] = compact.get("needs_review_count")
            item["_preselection_missing_count"] = compact.get("missing_count")
            item["_preselection_missing_input_count"] = compact.get("missing_input_count")
            item["_preselection_missing_cross_count"] = compact.get("missing_cross_count")
            item["_preselection_adaptive_review_count"] = compact.get("adaptive_review_count")
            item["_preselection_adaptive_review_summary"] = compact.get("adaptive_review_summary") or ""
            item["_preselection_evidence_summary"] = compact.get("summary") or ""
            item["_preselection_rank_adjustment"] = adjustment
            if adjustment != 0:
                item["_plan_rank_score"] = normalize_number_or_zero(item.get("_plan_rank_score")) + adjustment
                reason = build_preselection_rank_reason(compact, adjustment)
                if reason and reason not in str(item.get("_plan_reason") or ""):
                    item["_plan_reason"] = "{}；{}".format(str(item.get("_plan_reason") or "").strip("；"), reason).strip("；")
            summary["evaluated_count"] += 1
            if adjustment != 0:
                summary["adjusted_count"] += 1
            if adjustment > 0:
                summary["positive_adjusted_count"] += 1
            elif adjustment < 0:
                summary["negative_adjusted_count"] += 1
            summary["conflict_count"] += int(normalize_number_or_zero(compact.get("conflict_count")))
            summary["missing_count"] += int(normalize_number_or_zero(compact.get("missing_count")))
        except Exception as exc:
            item["_preselection_evidence_error"] = str(exc)
            item["_preselection_rank_adjustment"] = 0.0
    return summary


def build_holding_plan_preselection_row(stock, quote_by_code, profile):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(stock.get("code"))
    quote = quote_by_code.get(code) if isinstance(quote_by_code, dict) else {}
    quote = quote if isinstance(quote, dict) else {}
    price = normalize_number_or_zero(quote.get("latest_price"))
    if price <= 0:
        price = normalize_number_or_zero(stock.get("close"))
    if price <= 0:
        price = normalize_number_or_zero(stock.get("latest_price"))
    if price <= 0:
        price = normalize_number_or_zero(stock.get("cost_price"))
    position = int(normalize_number_or_zero(stock.get("position")))
    available_position = int(normalize_number_or_zero(stock.get("available_position")))
    sellable = min(position, available_position) if available_position > 0 else 0
    available_cash = normalize_number_or_zero(profile.get("available_cash"))
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    return {
        "code": code,
        "name": stock.get("name") or code,
        "latest_price": price,
        "position": position,
        "available_position": available_position,
        "cost_price": normalize_number_or_zero(stock.get("cost_price")),
        "candidate_score": candidate_score,
        "candidate_reasons": stock.get("_candidate_reasons") if isinstance(stock.get("_candidate_reasons"), list) else [],
        "plan_reason": stock.get("_plan_reason") or "",
        "market_access": stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else {},
        "memory_rank_adjustment": normalize_number_or_zero(stock.get("_memory_rank_adjustment")),
        "memory_rank_reason": stock.get("_memory_rank_reason") or "",
        "notes": stock.get("notes") or "",
        "plan_core": False,
        "plan_actionable": bool(candidate_score > 0 or position > 0),
        "position_advice": {
            "available_cash": available_cash,
            "current_shares": position,
            "available_position": available_position,
        },
        "suggestion": {
            "available_cash": available_cash,
            "buy_shares": 0,
            "sell_shares": sellable,
            "risk_shares": sellable,
        },
    }


def compact_holding_plan_preselection_evidence(evidence):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    status_counts = {}
    for item in checks:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "missing")
        status_counts[status] = int(status_counts.get(status) or 0) + 1
    missing_inputs = evidence.get("missing_inputs") if isinstance(evidence.get("missing_inputs"), list) else []
    missing_cross = evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else []
    return {
        "score": normalize_number_or_zero(evidence.get("score")),
        "confidence": evidence.get("confidence") or "low",
        "supported_count": int(status_counts.get("supported") or 0),
        "conflict_count": int(status_counts.get("conflict") or 0),
        "needs_review_count": int(status_counts.get("needs_ai_review") or 0),
        "missing_count": int(status_counts.get("missing") or 0),
        "missing_input_count": len(missing_inputs),
        "missing_cross_count": len(missing_cross),
        "adaptive_review_count": len(evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []),
        "adaptive_review_summary": evidence.get("adaptive_review_summary") or "",
        "summary": evidence.get("rationale_summary") or evidence.get("cross_evidence_summary") or "",
    }


def calculate_holding_plan_evidence_rank_adjustment(compact):
    # type: (Dict[str, Any]) -> float
    score = normalize_number_or_zero(compact.get("score"))
    adjustment = (score - 55.0) * 2.5
    adjustment += min(45.0, int(normalize_number_or_zero(compact.get("supported_count"))) * 8.0)
    adjustment -= int(normalize_number_or_zero(compact.get("conflict_count"))) * 70.0
    adjustment -= int(normalize_number_or_zero(compact.get("needs_review_count"))) * 12.0
    adjustment -= min(45.0, int(normalize_number_or_zero(compact.get("missing_cross_count"))) * 7.0)
    adjustment -= min(35.0, int(normalize_number_or_zero(compact.get("missing_input_count"))) * 3.0)
    adjustment -= min(35.0, int(normalize_number_or_zero(compact.get("adaptive_review_count"))) * 4.0)
    confidence = str(compact.get("confidence") or "").lower()
    if confidence == "high":
        adjustment += 25.0
    elif confidence == "low":
        adjustment -= 25.0
    if abs(adjustment) < 1.0:
        return 0.0
    return round(max(-220.0, min(180.0, adjustment)), 1)


def build_preselection_rank_reason(compact, adjustment):
    # type: (Dict[str, Any], float) -> str
    direction = "加权" if adjustment > 0 else "降权"
    return "证据预审{} {:+.1f}：依据分 {:.1f}，互证支持 {}，冲突 {}，待补/待审 {}，自适应复核 {}，置信度 {}".format(
        direction,
        adjustment,
        normalize_number_or_zero(compact.get("score")),
        int(normalize_number_or_zero(compact.get("supported_count"))),
        int(normalize_number_or_zero(compact.get("conflict_count"))),
        int(normalize_number_or_zero(compact.get("missing_count"))) + int(normalize_number_or_zero(compact.get("needs_review_count"))),
        int(normalize_number_or_zero(compact.get("adaptive_review_count"))),
        compact.get("confidence") or "low",
    )


def holding_plan_source_sort_key(stock):
    # type: (Dict[str, Any]) -> Tuple[int, float, str]
    source = str(stock.get("_plan_source") or "")
    is_holding = bool(stock.get("_plan_is_holding")) or "holding" in source.split("+")
    is_candidate = normalize_number_or_zero(stock.get("_candidate_score")) > 0
    if is_holding:
        group = 0
    elif is_candidate:
        group = 1
    elif has_configured_observation_line(stock):
        group = 2
    else:
        group = 3
    score = normalize_number_or_zero(stock.get("_plan_rank_score"))
    return (group, -score, normalize_code(stock.get("code")))


def holding_plan_core_score(stock):
    # type: (Dict[str, Any]) -> float
    source = str(stock.get("_plan_source") or "")
    source_parts = set(source.split("+"))
    is_holding = bool(stock.get("_plan_is_holding")) or "holding" in source_parts
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    memory_adjustment = normalize_number_or_zero(stock.get("_memory_rank_adjustment"))
    evidence_adjustment = normalize_number_or_zero(stock.get("_preselection_rank_adjustment"))
    score = memory_adjustment + evidence_adjustment
    if candidate_score > 0:
        score += HOLDING_PLAN_CANDIDATE_CORE_BASE_SCORE + candidate_score
    if is_holding:
        score += HOLDING_PLAN_HOLDING_REVIEW_SCORE
        holding_value = int(normalize_number_or_zero(stock.get("position"))) * normalize_number_or_zero(stock.get("cost_price"))
        if holding_value > 0:
            score += min(80.0, holding_value / 1000.0)
    if is_holding and candidate_score > 0:
        score += HOLDING_PLAN_HELD_CANDIDATE_BONUS
    return score


def holding_plan_recommendation_eligible(stock):
    # type: (Dict[str, Any]) -> bool
    if normalize_number_or_zero(stock.get("_candidate_score")) <= 0:
        return False
    access = stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else {}
    if access.get("restricted"):
        return False
    return True


def holding_plan_core_sort_key(stock):
    # type: (Dict[str, Any]) -> Tuple[float, str]
    return (-normalize_number_or_zero(stock.get("_plan_core_score")), normalize_code(stock.get("code")))


def holding_plan_extended_sort_key(stock):
    # type: (Dict[str, Any]) -> Tuple[int, float, str]
    source = str(stock.get("_plan_source") or "")
    source_parts = set(source.split("+"))
    is_holding = bool(stock.get("_plan_is_holding")) or "holding" in source_parts
    candidate_score = normalize_number_or_zero(stock.get("_candidate_score"))
    if is_holding:
        group = 0
    elif candidate_score > 0:
        group = 1
    else:
        group = 2
    return (group, -normalize_number_or_zero(stock.get("_plan_core_score")), normalize_code(stock.get("code")))


def holding_plan_display_sort_key(stock):
    # type: (Dict[str, Any]) -> Tuple[int, float, Tuple[int, float, str]]
    if stock.get("_plan_core"):
        return (0, -normalize_number_or_zero(stock.get("_plan_core_score")), holding_plan_source_sort_key(stock))
    return (1, -normalize_number_or_zero(stock.get("_plan_core_score")), holding_plan_source_sort_key(stock))


def holding_plan_source_label(source):
    # type: (Any) -> str
    source_text = str(source or "")
    if "holding" in source_text:
        return "当前持仓"
    if "candidate" in source_text and "watchlist" in source_text:
        return "研究候选/已跟踪"
    if "candidate" in source_text:
        return "研究候选"
    return "观察池"


def load_decision_external_notes(path, research_notes_path=None):
    # type: (Union[str, Path], Any) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        data = {}
    else:
        try:
            with target.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
    if research_notes_path:
        data = merge_research_notes(data, load_research_notes(research_notes_path))
    return data


def load_activity_archive_index(path=DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {
            "available": False,
            "path": str(target),
            "coverage": {},
            "policy": {},
            "date_rows": [],
            "code_rows": [],
        }
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {
            "available": False,
            "path": str(target),
            "error": str(exc),
            "coverage": {},
            "policy": {},
            "date_rows": [],
            "code_rows": [],
        }
    if not isinstance(data, dict):
        data = {}
    coverage = data.get("coverage") if isinstance(data.get("coverage"), dict) else {}
    policy = data.get("policy") if isinstance(data.get("policy"), dict) else {}
    date_rows = data.get("date_rows") if isinstance(data.get("date_rows"), list) else []
    code_rows = data.get("code_rows") if isinstance(data.get("code_rows"), list) else []
    data = dict(data)
    data["available"] = True
    data["path"] = str(target)
    data["coverage"] = coverage
    data["policy"] = policy
    data["date_rows"] = date_rows
    data["code_rows"] = code_rows
    return data


def load_cross_evidence_blocker_report(path=DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {
            "available": False,
            "path": str(target),
            "summary": {},
            "rows": [],
        }
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {
            "available": False,
            "path": str(target),
            "error": str(exc),
            "summary": {},
            "rows": [],
        }
    if not isinstance(data, dict):
        data = {}
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    data = dict(data)
    data["available"] = True
    data["path"] = str(target)
    data["summary"] = summary
    data["rows"] = rows
    return data


def cross_evidence_blocker_rows_by_code(report):
    # type: (Any) -> Dict[str, Dict[str, Any]]
    report = report if isinstance(report, dict) else {}
    result = {}
    for row in report.get("rows") if isinstance(report.get("rows"), list) else []:
        if not isinstance(row, dict):
            continue
        code = normalize_code(row.get("code"))
        if code:
            result[code] = row
    return result


def compact_cross_evidence_blocker_row(row):
    # type: (Any) -> Dict[str, Any]
    if not isinstance(row, dict):
        return {}
    pairs = []
    for item in row.get("unresolved_pairs") if isinstance(row.get("unresolved_pairs"), list) else []:
        if not isinstance(item, dict):
            continue
        pairs.append({
            "priority": item.get("priority"),
            "key": item.get("key") or "",
            "status": item.get("status") or "",
            "comparison_type": item.get("comparison_type") or "",
            "finding": item.get("finding") or "",
            "decision_effect": item.get("decision_effect") or "",
            "missing_policy": item.get("missing_policy") or "",
            "postmarket_review_focus": item.get("postmarket_review_focus") or "",
        })
    count = int(normalize_number_or_zero(row.get("unresolved_pair_count") or len(pairs)))
    if count <= 0 and not pairs:
        return {}
    actions = row.get("next_actions") if isinstance(row.get("next_actions"), list) else []
    labels = []
    for pair in pairs[:3]:
        labels.append("{}:{}".format(pair.get("key") or "unknown", pair.get("status") or "missing"))
    return {
        "available": True,
        "unresolved_pair_count": count,
        "unresolved_pairs": pairs[:6],
        "next_actions": [str(item) for item in actions[:4] if item],
        "summary": "互证阻断{}项{}".format(count, "；{}".format(" / ".join(labels)) if labels else ""),
    }


def apply_cross_evidence_blocker_report_to_summary(summary, report):
    # type: (Dict[str, Any], Any) -> None
    if not isinstance(summary, dict):
        return
    report = report if isinstance(report, dict) else {}
    report_summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    summary["cross_evidence_blocker_report_available"] = bool(report.get("available"))
    summary["cross_evidence_blocker_report_path"] = str(report.get("path") or DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT)
    summary["cross_evidence_blocker_report_version"] = str(report.get("version") or "")
    summary["cross_evidence_blocker_generated_at"] = str(report.get("generated_at") or "")
    summary["cross_evidence_blocker_target_date"] = str(report.get("target_date") or "")
    summary["cross_evidence_blocker_rows_with_unresolved"] = int(normalize_number_or_zero(report_summary.get("rows_with_unresolved")))
    summary["cross_evidence_blocker_missing_pair_count"] = int(normalize_number_or_zero(report_summary.get("missing_pair_count")))
    summary["cross_evidence_blocker_needs_review_pair_count"] = int(normalize_number_or_zero(report_summary.get("needs_ai_review_pair_count")))
    summary["cross_evidence_blocker_activity_rows"] = int(normalize_number_or_zero(report_summary.get("activity_blocker_rows")))
    summary["cross_evidence_blocker_learning_rows"] = int(normalize_number_or_zero(report_summary.get("learning_blocker_rows")))
    summary["cross_evidence_blocker_policy"] = (
        "互证阻断报告只解释哪些行还卡在活动证据、公司事件、行业对照或复盘记忆等缺口上；"
        "它不改变推荐、点位、股数，也不能替代真实 QMT 活动证据或正式盘后学习。"
    )


def apply_activity_archive_index_to_summary(summary, archive_index):
    # type: (Dict[str, Any], Any) -> None
    if not isinstance(summary, dict):
        return
    archive_index = archive_index if isinstance(archive_index, dict) else {}
    coverage = archive_index.get("coverage") if isinstance(archive_index.get("coverage"), dict) else {}
    policy = archive_index.get("policy") if isinstance(archive_index.get("policy"), dict) else {}
    summary["activity_archive_index_available"] = bool(archive_index.get("available"))
    summary["activity_archive_index_path"] = str(archive_index.get("path") or DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT)
    summary["activity_archive_index_generated_at"] = str(archive_index.get("generated_at") or "")
    summary["activity_archive_index_archive_count"] = int(normalize_number_or_zero(coverage.get("archive_count")))
    summary["activity_archive_index_distinct_days"] = int(normalize_number_or_zero(coverage.get("distinct_archive_days")))
    summary["activity_archive_index_required_days"] = int(
        normalize_number_or_zero(coverage.get("min_distinct_archive_days_required"))
        or HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    )
    summary["activity_archive_index_code_count"] = int(normalize_number_or_zero(coverage.get("code_count")))
    summary["activity_archive_index_order_count"] = int(normalize_number_or_zero(coverage.get("order_count")))
    summary["activity_archive_index_trade_count"] = int(normalize_number_or_zero(coverage.get("trade_count")))
    summary["activity_archive_index_policy_ready"] = bool(coverage.get("archive_policy_ready"))
    sample = coverage.get("archive_day_sample") if isinstance(coverage.get("archive_day_sample"), list) else []
    summary["activity_archive_index_day_sample"] = sample
    summary["activity_archive_index_empty_is_not_no_activity"] = bool(policy.get("empty_index_is_not_no_activity", True))
    summary["activity_archive_index_missing_is_evidence_gap"] = bool(policy.get("missing_archives_are_evidence_gap", True))


def load_decision_activity_context(path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    target = Path(path)
    refresh_status = load_activity_refresh_status(DEFAULT_ACTIVITY_REFRESH_STATUS)
    failure_diagnostic = load_activity_failure_diagnostic(DEFAULT_ACTIVITY_FAILURE_REPORT)
    archive_index = load_activity_archive_index(DEFAULT_ACTIVITY_ARCHIVE_INDEX_REPORT)
    archived_snapshots = load_activity_archive_snapshots(DEFAULT_ACTIVITY_ARCHIVE_DIR, target, limit=30)
    archive_dates = collect_activity_archive_dates(DEFAULT_ACTIVITY_ARCHIVE_DIR, target)
    if not target.exists() or not target.is_file():
        if not archived_snapshots:
            return attach_activity_evidence_status({
                "available": False,
                "orders": [],
                "trades": [],
                "activities": [],
                "summary_by_code": {},
                "archive_dates": archive_dates,
                "archive_distinct_date_count": len(archive_dates),
                "activity_archive_index": archive_index,
                "refresh_status": refresh_status,
                "activity_failure_diagnostic": failure_diagnostic,
            })
        data = {}
    else:
        try:
            with target.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except Exception as exc:
            if not archived_snapshots:
                return attach_activity_evidence_status({
                    "available": False,
                    "error": str(exc),
                    "orders": [],
                    "trades": [],
                    "activities": [],
                    "summary_by_code": {},
                    "archive_dates": archive_dates,
                    "archive_distinct_date_count": len(archive_dates),
                    "activity_archive_index": archive_index,
                    "refresh_status": refresh_status,
                    "activity_failure_diagnostic": failure_diagnostic,
                })
            data = {}
    if not isinstance(data, dict):
        data = {}
    orders = data.get("orders") if isinstance(data.get("orders"), list) else []
    trades = data.get("trades") if isinstance(data.get("trades"), list) else []
    summary_by_code = data.get("summary_by_code") if isinstance(data.get("summary_by_code"), dict) else {}
    if not summary_by_code and (orders or trades):
        summary_by_code = build_activity_code_summary(orders, trades)
    historical_summary_by_code = {}
    archive_timestamps = []
    for snapshot in archived_snapshots:
        timestamp = snapshot.get("timestamp") or snapshot.get("generated_at") or ""
        if timestamp:
            archive_timestamps.append(timestamp)
        archived_orders = snapshot.get("orders") if isinstance(snapshot.get("orders"), list) else []
        archived_trades = snapshot.get("trades") if isinstance(snapshot.get("trades"), list) else []
        archived_summary = snapshot.get("summary_by_code") if isinstance(snapshot.get("summary_by_code"), dict) else {}
        if not archived_summary and (archived_orders or archived_trades):
            archived_summary = build_activity_code_summary(archived_orders, archived_trades)
        merge_activity_summary_by_code(historical_summary_by_code, archived_summary, timestamp)
    if historical_summary_by_code:
        summary_by_code = copy.deepcopy(summary_by_code)
        merge_activity_summary_by_code(summary_by_code, historical_summary_by_code, "historical")
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    if not summary:
        summary = {
            "order_count": len(orders),
            "trade_count": len(trades),
            "code_count": len(summary_by_code),
            "active_or_unfilled_order_count": sum(
                int((item or {}).get("active_or_unfilled_order_count") or 0)
                for item in summary_by_code.values()
                if isinstance(item, dict)
            ),
            "failed_or_cancelled_order_count": sum(
                int((item or {}).get("failed_order_count") or 0) + int((item or {}).get("cancelled_order_count") or 0)
                for item in summary_by_code.values()
                if isinstance(item, dict)
            ),
        }
    else:
        summary = dict(summary)
    summary["archive_snapshot_count"] = len(archived_snapshots)
    summary["historical_code_count"] = len(historical_summary_by_code)
    summary["historical_timestamps"] = archive_timestamps[:10]
    summary["historical_distinct_archive_dates"] = archive_dates
    summary["historical_distinct_archive_days"] = len(archive_dates)
    summary["historical_archive_day_sample"] = archive_dates[-5:]
    summary["historical_activity_min_distinct_archive_days"] = HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    summary["historical_archive_policy_ready"] = len(archive_dates) >= HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    apply_activity_archive_index_to_summary(summary, archive_index)
    current_snapshot_available = bool(
        data.get("timestamp")
        or data.get("generated_at")
        or orders
        or trades
        or (data.get("summary_by_code") if isinstance(data.get("summary_by_code"), dict) else {})
    )
    return attach_activity_evidence_status({
        "available": True,
        "timestamp": data.get("timestamp") or data.get("generated_at") or "",
        "current_snapshot_available": current_snapshot_available,
        "current_snapshot_path": str(target) if current_snapshot_available else "",
        "orders": orders,
        "trades": trades,
        "activities": data.get("activities") if isinstance(data.get("activities"), list) else [],
        "summary": summary,
        "summary_by_code": summary_by_code,
        "historical_summary_by_code": historical_summary_by_code,
        "archive_snapshot_count": len(archived_snapshots),
        "archive_dates": archive_dates,
        "archive_distinct_date_count": len(archive_dates),
        "archive_dir": str(DEFAULT_ACTIVITY_ARCHIVE_DIR),
        "activity_archive_index": archive_index,
        "refresh_status": refresh_status,
        "activity_failure_diagnostic": failure_diagnostic,
    })


def attach_activity_evidence_status(context):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(context, dict):
        context = {}
    summary = context.get("summary") if isinstance(context.get("summary"), dict) else {}
    summary = dict(summary)
    archive_index = context.get("activity_archive_index") if isinstance(context.get("activity_archive_index"), dict) else {}
    if archive_index:
        apply_activity_archive_index_to_summary(summary, archive_index)
    current_timestamp = str(context.get("timestamp") or "")
    current_date = date_prefix_from_text(current_timestamp)
    today = china_now_iso()[:10]
    archive_timestamps = summary.get("historical_timestamps") if isinstance(summary.get("historical_timestamps"), list) else []
    latest_archive_timestamp = str(archive_timestamps[0] or "") if archive_timestamps else ""
    latest_archive_date = date_prefix_from_text(latest_archive_timestamp)
    current_snapshot_available = bool(context.get("current_snapshot_available"))
    current_snapshot_matches_today = bool(current_snapshot_available and current_date == today)
    archive_snapshot_count = int(normalize_number_or_zero(context.get("archive_snapshot_count") or summary.get("archive_snapshot_count")))
    archive_dates = context.get("archive_dates") if isinstance(context.get("archive_dates"), list) else summary.get("historical_distinct_archive_dates")
    if not isinstance(archive_dates, list):
        archive_dates = []
    archive_dates = sorted({str(item) for item in archive_dates if date_prefix_anywhere(item)})
    archive_day_count = len(archive_dates)
    archive_policy_ready = archive_day_count >= HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    summary_by_code = context.get("summary_by_code") if isinstance(context.get("summary_by_code"), dict) else {}
    historical_code_count = int(normalize_number_or_zero(summary.get("historical_code_count")))
    refresh_status = context.get("refresh_status") if isinstance(context.get("refresh_status"), dict) else load_activity_refresh_status(DEFAULT_ACTIVITY_REFRESH_STATUS)
    refresh_status_key = str(refresh_status.get("status") or "never")
    refresh_timestamp = str(refresh_status.get("timestamp") or "")
    refresh_message = str(refresh_status.get("message") or "")
    failure_diagnostic = context.get("activity_failure_diagnostic") if isinstance(context.get("activity_failure_diagnostic"), dict) else {}
    failure_classification = failure_diagnostic.get("classification") if isinstance(failure_diagnostic.get("classification"), dict) else {}
    interface_capability = failure_diagnostic.get("xttrader_interface_capability") if isinstance(failure_diagnostic.get("xttrader_interface_capability"), dict) else {}
    history_policy = failure_diagnostic.get("history_policy") if isinstance(failure_diagnostic.get("history_policy"), dict) else {}
    activity_readiness_gate = failure_diagnostic.get("activity_readiness_gate") if isinstance(failure_diagnostic.get("activity_readiness_gate"), dict) else {}
    broker_support_request = compact_activity_broker_support_request(
        failure_diagnostic.get("broker_support_request")
    )
    if not broker_support_request:
        broker_support_request = compact_activity_broker_support_request(
            activity_readiness_gate.get("broker_support_request")
        )
    activity_connection_probe = (
        failure_diagnostic.get("activity_connection_probe")
        if isinstance(failure_diagnostic.get("activity_connection_probe"), dict)
        else {}
    )
    broker_support_observation = (
        broker_support_request.get("current_observation")
        if broker_support_request and isinstance(broker_support_request.get("current_observation"), dict)
        else {}
    )
    connection_probe_status = (
        activity_connection_probe.get("status")
        or broker_support_observation.get("connection_probe_status")
        or ""
    )
    connection_probe_ok = activity_connection_probe.get("connection_ok")
    if connection_probe_ok is None:
        connection_probe_ok = broker_support_observation.get("connection_probe_ok")
    connection_probe_attempt_count = activity_connection_probe.get("attempt_count")
    if connection_probe_attempt_count is None:
        connection_probe_attempt_count = broker_support_observation.get("connection_probe_attempt_count") or 0
    connection_probe_attempt_results = compact_activity_connection_attempt_results(activity_connection_probe)
    if not connection_probe_attempt_results:
        raw_results = broker_support_observation.get("connection_probe_connect_results")
        if isinstance(raw_results, list):
            connection_probe_attempt_results = [str(item) for item in raw_results[:6] if str(item).strip()]
    connection_probe_not_activity_evidence = False
    connection_safety = (
        activity_connection_probe.get("safety_boundary")
        if isinstance(activity_connection_probe.get("safety_boundary"), dict)
        else {}
    )
    if connection_safety:
        connection_probe_not_activity_evidence = bool(connection_safety.get("connection_probe_is_not_activity_evidence"))
    elif "connection_probe_not_activity_evidence" in broker_support_observation:
        connection_probe_not_activity_evidence = bool(broker_support_observation.get("connection_probe_not_activity_evidence"))
    historical_methods = interface_capability.get("historical_order_trade_methods")
    if not isinstance(historical_methods, list):
        historical_methods = []
    broker_historical_value = interface_capability.get("broker_historical_backfill_available")
    if broker_historical_value is None:
        broker_historical_value = history_policy.get("broker_historical_backfill_available")
    broker_historical_backfill_available = True if broker_historical_value is True else False
    interface_orders_scope = str(interface_capability.get("orders_scope") or "")
    interface_trades_scope = str(interface_capability.get("trades_scope") or "")
    interface_summary = str(
        interface_capability.get("summary")
        or history_policy.get("qmt_official_methods_seen")
        or ""
    )
    if not interface_summary and (interface_orders_scope or interface_trades_scope or historical_methods):
        interface_summary = (
            "QMT xttrader read scope: orders={}, trades={}, historical_method_candidates={}."
        ).format(
            interface_orders_scope or "--",
            interface_trades_scope or "--",
            len(historical_methods),
        )
    failure_status = str(failure_classification.get("status") or "")
    failure_message = str(failure_classification.get("message") or "")

    if current_snapshot_available and current_date == today:
        status = "current_day_snapshot"
        quality = "fresh"
        label = "委托/成交证据已读取今日快照"
        message = "已读取今日只读委托/成交活动；它会和当前持仓计划、价格点位及盘后复盘一起交叉验证。"
    elif current_snapshot_available:
        status = "stale_current_snapshot"
        quality = "stale"
        label = "委托/成交快照可能过期"
        message = "存在只读委托/成交快照，但日期不是今天；可作为历史线索，不能当成今日活动确认。"
    elif archive_snapshot_count > 0:
        status = "historical_archive_only"
        quality = "historical_only"
        label = "仅有历史委托/成交归档"
        message = "没有今日活动快照；系统只使用历史归档样本做复盘背景，今日委托状态仍是证据缺口。"
    else:
        status = "missing"
        quality = "missing"
        label = "委托/成交证据缺失"
        message = "尚未读取只读委托/成交活动；相关交叉验证必须标记为缺失，不能当成支持依据。"

    if current_snapshot_available and not current_date:
        status = "current_snapshot_unknown_date"
        quality = "unknown_date"
        label = "委托/成交快照日期未知"
        message = "存在只读委托/成交快照，但无法识别日期；只能作为待审证据，不能当成今日活动确认。"

    refresh_note = ""
    if status != "current_day_snapshot" and refresh_status_key == "failed":
        refresh_note = " 最近一次只读活动刷新失败：{}{}。".format(
            refresh_message or "未返回错误摘要",
            "（{}）".format(refresh_timestamp) if refresh_timestamp else "",
        )
    elif status != "current_day_snapshot" and refresh_status_key == "timeout":
        refresh_note = " 最近一次只读活动刷新超时：{}{}。".format(
            refresh_message or "QMT 活动查询未在限定时间内返回",
            "（{}）".format(refresh_timestamp) if refresh_timestamp else "",
        )
    elif status != "current_day_snapshot" and refresh_status_key == "running":
        refresh_note = " 最近一次只读活动刷新仍在进行或未完成：{}{}。".format(
            refresh_message or "等待 QMT 活动查询返回",
            "（{}）".format(refresh_timestamp) if refresh_timestamp else "",
        )
    elif status == "missing" and refresh_status_key == "never":
        refresh_note = " 尚未记录过活动刷新尝试。"
    elif status != "current_day_snapshot" and refresh_status_key == "success":
        refresh_note = " 最近一次活动刷新记录为成功，但当前仍未形成可用的今日快照，请复核刷新日期和归档。"
    if refresh_note:
        message = "{}{}".format(message, refresh_note)

    status_payload = {
        "status": status,
        "quality": quality,
        "label": label,
        "message": message,
        "current_snapshot_available": current_snapshot_available,
        "current_snapshot_matches_today": current_snapshot_matches_today,
        "current_snapshot_timestamp": current_timestamp,
        "current_snapshot_date": current_date,
        "latest_archive_timestamp": latest_archive_timestamp,
        "latest_archive_date": latest_archive_date,
        "archive_snapshot_count": archive_snapshot_count,
        "distinct_archive_days": archive_day_count,
        "min_distinct_archive_days_required": HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS,
        "archive_policy_ready": archive_policy_ready,
        "archive_day_sample": archive_dates[-5:],
        "historical_code_count": historical_code_count,
        "summary_code_count": len(summary_by_code),
        "today": today,
        "last_refresh_status": refresh_status_key,
        "last_refresh_timestamp": refresh_timestamp,
        "last_refresh_message": refresh_message,
        "activity_failure_status": failure_status,
        "activity_failure_message": failure_message,
        "activity_interface_orders_scope": interface_orders_scope,
        "activity_interface_trades_scope": interface_trades_scope,
        "activity_interface_historical_order_trade_methods": historical_methods,
        "activity_interface_broker_historical_backfill_available": broker_historical_backfill_available,
        "activity_interface_summary": interface_summary,
        "activity_broker_support_request": broker_support_request,
        "activity_connection_probe_status": connection_probe_status,
        "activity_connection_probe_ok": bool(connection_probe_ok),
        "activity_connection_probe_attempt_count": int(normalize_number_or_zero(connection_probe_attempt_count)),
        "activity_connection_probe_connect_results": connection_probe_attempt_results,
        "activity_connection_probe_not_activity_evidence": connection_probe_not_activity_evidence,
    }
    context["activity_evidence"] = status_payload
    context["activity_refresh_status"] = refresh_status
    context["activity_failure_diagnostic"] = failure_diagnostic
    context["activity_interface_capability"] = interface_capability
    context["activity_failure_status"] = failure_status
    context["activity_failure_message"] = failure_message
    context["activity_interface_orders_scope"] = interface_orders_scope
    context["activity_interface_trades_scope"] = interface_trades_scope
    context["activity_interface_historical_order_trade_methods"] = historical_methods
    context["activity_interface_broker_historical_backfill_available"] = broker_historical_backfill_available
    context["activity_interface_summary"] = interface_summary
    context["activity_broker_support_request"] = broker_support_request
    context["activity_connection_probe_status"] = connection_probe_status
    context["activity_connection_probe_ok"] = bool(connection_probe_ok)
    context["activity_connection_probe_attempt_count"] = int(normalize_number_or_zero(connection_probe_attempt_count))
    context["activity_connection_probe_connect_results"] = connection_probe_attempt_results
    context["activity_connection_probe_not_activity_evidence"] = connection_probe_not_activity_evidence
    context["activity_broker_support_requested_capability"] = broker_support_request.get("requested_capability") if broker_support_request else ""
    context["activity_broker_support_first_question"] = (
        (broker_support_request.get("questions") or [""])[0]
        if broker_support_request and isinstance(broker_support_request.get("questions"), list)
        else ""
    )
    context["evidence_status"] = status
    context["evidence_quality"] = quality
    context["evidence_status_label"] = label
    context["evidence_status_message"] = message
    context["current_snapshot_date"] = current_date
    context["latest_archive_timestamp"] = latest_archive_timestamp
    context["latest_archive_date"] = latest_archive_date
    context["archive_dates"] = archive_dates
    context["archive_distinct_date_count"] = archive_day_count
    context["archive_policy_ready"] = archive_policy_ready
    context["archive_day_sample"] = archive_dates[-5:]
    summary["evidence_status"] = status
    summary["evidence_quality"] = quality
    summary["evidence_status_label"] = label
    summary["evidence_status_message"] = message
    summary["current_snapshot_available"] = current_snapshot_available
    summary["current_snapshot_matches_today"] = current_snapshot_matches_today
    summary["current_snapshot_date"] = current_date
    summary["latest_archive_timestamp"] = latest_archive_timestamp
    summary["latest_archive_date"] = latest_archive_date
    summary["archive_snapshot_count"] = archive_snapshot_count
    summary["distinct_archive_days"] = archive_day_count
    summary["min_distinct_archive_days_required"] = HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    summary["archive_policy_ready"] = archive_policy_ready
    summary["archive_day_sample"] = archive_dates[-5:]
    summary["historical_distinct_archive_dates"] = archive_dates
    summary["historical_distinct_archive_days"] = archive_day_count
    summary["historical_code_count"] = historical_code_count
    summary["last_refresh_status"] = refresh_status_key
    summary["last_refresh_timestamp"] = refresh_timestamp
    summary["last_refresh_message"] = refresh_message
    summary["activity_failure_status"] = failure_status
    summary["activity_failure_message"] = failure_message
    summary["activity_interface_orders_scope"] = interface_orders_scope
    summary["activity_interface_trades_scope"] = interface_trades_scope
    summary["activity_interface_historical_order_trade_methods"] = historical_methods
    summary["activity_interface_broker_historical_backfill_available"] = broker_historical_backfill_available
    summary["activity_interface_summary"] = interface_summary
    summary["activity_broker_support_request"] = broker_support_request
    summary["activity_connection_probe_status"] = connection_probe_status
    summary["activity_connection_probe_ok"] = bool(connection_probe_ok)
    summary["activity_connection_probe_attempt_count"] = int(normalize_number_or_zero(connection_probe_attempt_count))
    summary["activity_connection_probe_connect_results"] = connection_probe_attempt_results
    summary["activity_connection_probe_not_activity_evidence"] = connection_probe_not_activity_evidence
    summary["activity_broker_support_requested_capability"] = broker_support_request.get("requested_capability") if broker_support_request else ""
    summary["activity_broker_support_first_question"] = (
        (broker_support_request.get("questions") or [""])[0]
        if broker_support_request and isinstance(broker_support_request.get("questions"), list)
        else ""
    )
    context["summary"] = summary
    context["archive_snapshot_count"] = archive_snapshot_count
    context["archive_distinct_date_count"] = archive_day_count
    context["historical_code_count"] = historical_code_count
    return context


def load_activity_archive_snapshots(directory, current_path, limit=30):
    # type: (Path, Path, int) -> List[Dict[str, Any]]
    target_dir = Path(directory)
    if not target_dir.exists() or not target_dir.is_dir():
        return []
    current = str(Path(current_path).resolve()).lower() if current_path else ""
    candidates = sorted(
        [path for path in target_dir.glob("*.yaml") if path.is_file()],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    snapshots = []
    for path in candidates:
        if current and str(path.resolve()).lower() == current:
            continue
        try:
            with path.open("r", encoding="utf-8") as file:
                data = yaml.safe_load(file) or {}
        except Exception:
            continue
        if isinstance(data, dict):
            data = dict(data)
            data["_archive_path"] = str(path)
            snapshots.append(data)
        if len(snapshots) >= limit:
            break
    return snapshots


def merge_activity_summary_by_code(target, source, timestamp=""):
    # type: (Dict[str, Any], Dict[str, Any], str) -> None
    if not isinstance(source, dict):
        return
    count_fields = (
        "order_count",
        "trade_count",
        "active_or_unfilled_order_count",
        "partial_order_count",
        "cancelled_order_count",
        "failed_order_count",
        "trade_volume_total",
    )
    for key, item in source.items():
        if not isinstance(item, dict):
            continue
        code = normalize_code(item.get("code") or key)
        if not code:
            continue
        bucket = target.setdefault(code, {
            "code": code,
            "name": item.get("name") or "",
            "notes": [],
            "manual_review_flags": [],
            "raw_status_counts": {},
            "raw_direction_counts": {},
            "activity_timestamps": [],
            "historical_snapshot_count": 0,
        })
        if item.get("name") and not bucket.get("name"):
            bucket["name"] = item.get("name")
        bucket.setdefault("notes", [])
        bucket.setdefault("manual_review_flags", [])
        bucket.setdefault("raw_status_counts", {})
        bucket.setdefault("raw_direction_counts", {})
        bucket.setdefault("activity_timestamps", [])
        for field in count_fields:
            bucket[field] = int(normalize_number_or_zero(bucket.get(field))) + int(normalize_number_or_zero(item.get(field)))
        if normalize_number_or_zero(item.get("average_trade_price")) > 0:
            bucket["latest_average_trade_price"] = normalize_number_or_zero(item.get("average_trade_price"))
        merge_count_dict(bucket.setdefault("raw_status_counts", {}), item.get("raw_status_counts"))
        merge_count_dict(bucket.setdefault("raw_direction_counts", {}), item.get("raw_direction_counts"))
        for flag in item.get("manual_review_flags") or []:
            if flag not in bucket["manual_review_flags"]:
                bucket["manual_review_flags"].append(flag)
        note_prefix = "{}: ".format(timestamp) if timestamp and timestamp != "historical" else ""
        for note in item.get("notes") or []:
            text = "{}{}".format(note_prefix, str(note))
            if text not in bucket["notes"]:
                bucket["notes"].append(text)
        if timestamp and timestamp not in bucket["activity_timestamps"]:
            bucket["activity_timestamps"].append(timestamp)
        bucket["historical_snapshot_count"] = int(normalize_number_or_zero(bucket.get("historical_snapshot_count"))) + int(normalize_number_or_zero(item.get("historical_snapshot_count") or 1))
        if item.get("latest_order") and not bucket.get("latest_order"):
            bucket["latest_order"] = item.get("latest_order")
        if item.get("latest_trade") and not bucket.get("latest_trade"):
            bucket["latest_trade"] = item.get("latest_trade")
        bucket["notes"] = bucket["notes"][:8]
        bucket["manual_review_flags"] = bucket["manual_review_flags"][:8]
        bucket["activity_timestamps"] = bucket["activity_timestamps"][:8]


def merge_count_dict(target, source):
    # type: (Dict[str, Any], Any) -> None
    if not isinstance(source, dict):
        return
    for key, value in source.items():
        target[key] = int(normalize_number_or_zero(target.get(key))) + int(normalize_number_or_zero(value))


def build_decision_memory_context(db_path):
    # type: (Union[str, Path]) -> Dict[str, Any]
    try:
        return {
            "available": True,
            "advice": list_recent_advice(db_path, limit=40),
            "plans": list_recent_decision_plans(db_path, limit=60),
            "reviews": list_recent_outcome_reviews(db_path, limit=40),
        }
    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
            "advice": [],
            "plans": [],
            "reviews": [],
        }


def build_decision_research_context(db_path, codes):
    # type: (Union[str, Path], List[str]) -> Dict[str, Any]
    normalized = []
    seen = set()
    for code in codes:
        value = normalize_code(code)
        if value and value not in seen:
            seen.add(value)
            normalized.append(value)
    if not normalized:
        return {"available": False, "stocks": {}}
    try:
        bars_by_code = fetch_recent_bars(db_path, normalized, limit=120)
        market_benchmark = fetch_market_benchmark_from_daily_bars(db_path, limit=61)
    except Exception as exc:
        return {"available": False, "error": str(exc), "stocks": {}}
    stocks = {}
    for code in normalized:
        summary = summarize_research_bars(bars_by_code.get(code) or [])
        summary["market_relative"] = build_market_relative_summary(summary, market_benchmark)
        stocks[code] = summary
    return {
        "available": True,
        "lookback_bars": 120,
        "market_benchmark": market_benchmark,
        "stocks": stocks,
    }


def fetch_market_benchmark_from_daily_bars(db_path, limit=61):
    # type: (Union[str, Path], int) -> Dict[str, Any]
    try:
        with sqlite3.connect(str(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            date_rows = conn.execute(
                """
                SELECT DISTINCT trade_date
                FROM daily_bars
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                (int(limit or 61),),
            ).fetchall()
            dates = [str(row["trade_date"]) for row in date_rows]
            if len(dates) < 21:
                return {"available": False, "reason": "本地日线交易日不足以计算市场基准"}
            placeholders = ",".join(["?"] * len(dates))
            rows = conn.execute(
                """
                SELECT code, trade_date, close
                FROM daily_bars
                WHERE trade_date IN ({})
                ORDER BY code, trade_date
                """.format(placeholders),
                dates,
            ).fetchall()
    except Exception as exc:
        return {"available": False, "error": str(exc)}

    closes_by_code = {}  # type: Dict[str, List[float]]
    for row in rows:
        close = normalize_number_or_zero(row["close"])
        if close <= 0:
            continue
        code = normalize_code(row["code"])
        closes_by_code.setdefault(code, []).append(close)

    pct5_values = []
    pct20_values = []
    pct60_values = []
    for closes in closes_by_code.values():
        pct5 = percent_change_from_bars(closes, 5)
        pct20 = percent_change_from_bars(closes, 20)
        pct60 = percent_change_from_bars(closes, 60)
        if pct5 is not None:
            pct5_values.append(pct5)
        if pct20 is not None:
            pct20_values.append(pct20)
        if pct60 is not None:
            pct60_values.append(pct60)

    latest_date = max(dates) if dates else ""
    median20 = median_number(pct20_values)
    return {
        "available": bool(pct20_values),
        "source": "local_daily_bars_market_sample",
        "latest_trade_date": latest_date,
        "sample_code_count": len(closes_by_code),
        "pct_5d_median": round(median_number(pct5_values), 3) if pct5_values else None,
        "pct_20d_median": round(median20, 3) if pct20_values else None,
        "pct_60d_median": round(median_number(pct60_values), 3) if pct60_values else None,
        "pct_20d_positive_ratio": round(
            len([value for value in pct20_values if value > 0]) / float(len(pct20_values)) * 100.0,
            2,
        ) if pct20_values else None,
    }


def build_market_relative_summary(stock_summary, market_benchmark):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if not isinstance(stock_summary, dict) or not stock_summary.get("available"):
        return {"available": False, "reason": "缺少个股日线摘要"}
    if not isinstance(market_benchmark, dict) or not market_benchmark.get("available"):
        return {"available": False, "reason": "缺少本地全市场样本基准"}
    result = {
        "available": True,
        "benchmark_source": market_benchmark.get("source") or "",
        "benchmark_latest_trade_date": market_benchmark.get("latest_trade_date") or "",
        "benchmark_sample_code_count": market_benchmark.get("sample_code_count") or 0,
    }
    for key in ("pct_5d", "pct_20d", "pct_60d"):
        benchmark_key = "{}_median".format(key)
        stock_value = optional_market_number(stock_summary.get(key))
        benchmark_value = optional_market_number(market_benchmark.get(benchmark_key))
        if stock_value is not None and benchmark_value is not None:
            result["{}_relative_to_market".format(key)] = round(stock_value - benchmark_value, 3)
            result["{}_market_median".format(key)] = round(benchmark_value, 3)
    relative20 = optional_market_number(result.get("pct_20d_relative_to_market"))
    if relative20 is None:
        result["relative_label"] = "unknown"
    elif relative20 >= 5:
        result["relative_label"] = "outperform"
    elif relative20 <= -5:
        result["relative_label"] = "underperform"
    else:
        result["relative_label"] = "near_market"
    return result


def median_number(values):
    # type: (List[float]) -> float
    clean = sorted([float(value) for value in values if value is not None])
    if not clean:
        return 0.0
    middle = len(clean) // 2
    if len(clean) % 2:
        return clean[middle]
    return (clean[middle - 1] + clean[middle]) / 2.0


def optional_market_number(value):
    # type: (Any) -> Any
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summarize_research_bars(bars):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    clean = [row for row in bars if normalize_number_or_zero(row.get("close")) > 0]
    if not clean:
        return {"available": False, "bar_count": 0}
    closes = [normalize_number_or_zero(row.get("close")) for row in clean]
    amounts = [normalize_number_or_zero(row.get("amount")) for row in clean]
    last_close = closes[-1]
    high_20 = max(closes[-20:]) if len(closes) >= 20 else max(closes)
    low_20 = min(closes[-20:]) if len(closes) >= 20 else min(closes)
    high_60 = max(closes[-60:]) if len(closes) >= 60 else max(closes)
    low_60 = min(closes[-60:]) if len(closes) >= 60 else min(closes)
    ma20 = average_number(closes[-20:]) if len(closes) >= 20 else 0.0
    ma60 = average_number(closes[-60:]) if len(closes) >= 60 else 0.0
    pct_5d = percent_change_from_bars(closes, 5)
    pct_20d = percent_change_from_bars(closes, 20)
    pct_60d = percent_change_from_bars(closes, 60)
    pct_120d = percent_change_from_bars(closes, 120)
    amount20 = average_number(amounts[-20:]) if len(amounts) >= 20 else average_number(amounts)
    distance_high_20 = pct_from_price(last_close, high_20)
    distance_low_20 = pct_from_price(last_close, low_20)
    drawdown_60 = pct_from_price(last_close, high_60)
    trend_label = "neutral"
    if ma20 > 0 and ma60 > 0 and last_close > ma20 and ma20 >= ma60:
        trend_label = "uptrend"
    elif ma20 > 0 and last_close < ma20 and (ma60 <= 0 or ma20 < ma60):
        trend_label = "downtrend"
    elif ma20 > 0 and last_close >= ma20:
        trend_label = "reclaiming"
    return {
        "available": True,
        "bar_count": len(clean),
        "first_trade_date": clean[0].get("trade_date"),
        "latest_trade_date": clean[-1].get("trade_date"),
        "last_close": round(last_close, 4),
        "pct_5d": round(pct_5d, 3) if pct_5d is not None else None,
        "pct_20d": round(pct_20d, 3) if pct_20d is not None else None,
        "pct_60d": round(pct_60d, 3) if pct_60d is not None else None,
        "pct_120d": round(pct_120d, 3) if pct_120d is not None else None,
        "ma20": round(ma20, 4) if ma20 else None,
        "ma60": round(ma60, 4) if ma60 else None,
        "high_20": round(high_20, 4),
        "low_20": round(low_20, 4),
        "high_60": round(high_60, 4),
        "low_60": round(low_60, 4),
        "distance_from_20d_high_pct": round(distance_high_20, 3) if distance_high_20 is not None else None,
        "distance_from_20d_low_pct": round(distance_low_20, 3) if distance_low_20 is not None else None,
        "drawdown_from_60d_high_pct": round(drawdown_60, 3) if drawdown_60 is not None else None,
        "amount20": round(amount20, 2) if amount20 else None,
        "trend_label": trend_label,
    }


def average_number(values):
    # type: (List[float]) -> float
    clean = [normalize_number_or_zero(value) for value in values]
    clean = [value for value in clean if value >= 0]
    return sum(clean) / len(clean) if clean else 0.0


def percent_change_from_bars(values, periods):
    # type: (List[float], int) -> Any
    if len(values) <= periods:
        return None
    base = normalize_number_or_zero(values[-periods - 1])
    last = normalize_number_or_zero(values[-1])
    if base <= 0 or last <= 0:
        return None
    return (last - base) / base * 100.0


def pct_from_price(price, reference):
    # type: (float, float) -> Any
    price = normalize_number_or_zero(price)
    reference = normalize_number_or_zero(reference)
    if price <= 0 or reference <= 0:
        return None
    return (price - reference) / reference * 100.0


def fetch_latest_daily_close_map(db_path, codes):
    # type: (Union[str, Path], Iterable[str]) -> Dict[str, Dict[str, Any]]
    normalized_codes = []
    seen = set()
    for code in codes:
        normalized = normalize_code(code)
        if normalized and normalized not in seen:
            seen.add(normalized)
            normalized_codes.append(normalized)
    if not normalized_codes:
        return {}
    try:
        bars_by_code = fetch_recent_bars(db_path, normalized_codes, limit=1)
    except Exception:
        return {}
    result = {}
    for code, rows in bars_by_code.items():
        if not rows:
            continue
        row = rows[-1]
        close = normalize_number_or_zero(row.get("close"))
        if close <= 0:
            continue
        result[normalize_code(code)] = {
            "close": close,
            "trade_date": row.get("trade_date") or "",
            "source": "local_daily_bars_close",
        }
    return result


def daily_plan_quote_with_price_fallback(code, stock, quote, daily_close_by_code):
    # type: (str, Dict[str, Any], Dict[str, Any], Dict[str, Dict[str, Any]]) -> Dict[str, Any]
    normalized = normalize_code(code)
    result = dict(quote) if isinstance(quote, dict) else {}
    if normalize_number_or_zero(result.get("latest_price")) > 0:
        result.setdefault("price_source", result.get("source") or "qmt_quote")
        result.setdefault("price_source_label", "QMT realtime/snapshot")
        return result

    stock_close = normalize_number_or_zero((stock or {}).get("close"))
    if stock_close > 0:
        result.update(
            {
                "latest_price": stock_close,
                "price_fallback": True,
                "price_source": "candidate_close",
                "price_source_label": "candidate close",
                "source": result.get("source") or "candidate_close",
            }
        )
        return result

    daily_close = (daily_close_by_code or {}).get(normalized) or {}
    close = normalize_number_or_zero(daily_close.get("close"))
    if close > 0:
        result.update(
            {
                "latest_price": close,
                "close": close,
                "price_fallback": True,
                "price_source": "local_daily_bars_close",
                "price_source_label": "local daily close",
                "price_trade_date": daily_close.get("trade_date") or "",
                "latest_trade_date": daily_close.get("trade_date") or "",
                "source": result.get("source") or "local_daily_bars_close",
            }
        )
        return result

    stock_latest = normalize_number_or_zero((stock or {}).get("latest_price"))
    if stock_latest > 0:
        stock_price_source = str((stock or {}).get("latest_price_source") or "stock_latest_price")
        stock_price_label = str((stock or {}).get("latest_price_source_label") or "local latest")
        result.update(
            {
                "latest_price": stock_latest,
                "price_fallback": True,
                "price_source": stock_price_source,
                "price_source_label": stock_price_label,
                "source": result.get("source") or stock_price_source,
            }
        )
        return result

    return result


def daily_plan_manual_line_stale_reason(field, value, price, cost_price):
    # type: (str, float, float, float) -> str
    if value <= 0 or price <= 0:
        return ""
    high_anchor = max(price, cost_price if cost_price > 0 else price)
    low_anchor = min(price, cost_price if cost_price > 0 else price)
    if field == "stop_loss":
        if value > price * 1.08:
            return "above_current_price"
        if value < low_anchor * 0.55:
            return "far_below_reference"
        return ""
    if field == "planned_buy_price":
        if value > high_anchor * 1.25:
            return "far_above_reference"
        if value < low_anchor * 0.55:
            return "far_below_reference"
        return ""
    if field in ("planned_sell_price", "target_price"):
        if value > high_anchor * 1.50:
            return "far_above_reference"
        if value < low_anchor * 0.55:
            return "far_below_reference"
        return ""
    return ""


def sanitize_daily_plan_manual_lines(stock, price):
    # type: (Dict[str, Any], float) -> Dict[str, Any]
    result = dict(stock or {})
    cost_price = normalize_number_or_zero(result.get("cost_price"))
    line_specs = (
        ("stop_loss", "下行风控线"),
        ("planned_buy_price", "买入观察线"),
        ("planned_sell_price", "上行卖出线"),
        ("target_price", "目标价"),
    )
    stale_lines = []
    for field, label in line_specs:
        value = normalize_number_or_zero(result.get(field))
        reason = daily_plan_manual_line_stale_reason(field, value, price, cost_price)
        if not reason:
            continue
        result[field] = 0
        stale_lines.append({
            "field": field,
            "label": label,
            "value": value,
            "reason": reason,
        })
    if stale_lines:
        labels = "、".join(item["label"] for item in stale_lines)
        result["_stale_manual_lines"] = stale_lines
        result["_stale_manual_line_reason"] = (
            "已忽略与QMT现价/持仓成本明显偏离的旧线：{}；今日计划改用当前快照重新生成上行/下行处理。".format(labels)
        )
    return result


def daily_plan_level_lock_path(target_date):
    # type: (str) -> Path
    date_text = str(target_date or china_today()).strip() or china_today()
    return DEFAULT_DAILY_PLAN_LEVEL_DIR / "{}.json".format(date_text)


def load_daily_plan_level_lock(target_date):
    # type: (str) -> Dict[str, Any]
    path = daily_plan_level_lock_path(target_date)
    if not path.exists():
        return {
            "version": DAILY_PLAN_LEVEL_LOCK_VERSION,
            "trading_date": target_date,
            "created_at": china_now_iso(),
            "updated_at": "",
            "policy": "当日精选持仓计划点位锁定：盘中行情只触发对照，不让买入/上行/下行线随 tick 浮动。",
            "items": {},
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("version", DAILY_PLAN_LEVEL_LOCK_VERSION)
    data.setdefault("trading_date", target_date)
    data.setdefault("created_at", china_now_iso())
    data.setdefault("policy", "当日精选持仓计划点位锁定：盘中行情只触发对照，不让买入/上行/下行线随 tick 浮动。")
    data.setdefault("items", {})
    if not isinstance(data.get("items"), dict):
        data["items"] = {}
    return data


def write_daily_plan_level_lock(target_date, store):
    # type: (str, Dict[str, Any]) -> None
    path = daily_plan_level_lock_path(target_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    store["updated_at"] = china_now_iso()
    path.write_text(json.dumps(store, ensure_ascii=False, indent=2, sort_keys=True, default=str), encoding="utf-8")


def daily_plan_side_price_fields(side):
    # type: (str) -> Tuple[str, str]
    if side == "buy":
        return "planned_buy_price", "planned_buy_price"
    if side == "sell":
        return "planned_sell_price", "planned_sell_price"
    return "planned_risk_price", "stop_loss"


def daily_plan_side_applicable(row, side):
    # type: (Dict[str, Any], str) -> bool
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    position = int(normalize_number_or_zero(row.get("position")))
    if side == "buy":
        market_access = row.get("market_access") if isinstance(row.get("market_access"), dict) else {}
        if market_access.get("restricted"):
            return False
        return bool(row.get("plan_core")) and row.get("buy_allocation_eligible") is not False and suggestion.get("buy_allocation_eligible") is not False
    return position > 0


def daily_plan_source_level_for_side(row, side):
    # type: (Dict[str, Any], str) -> Tuple[float, str, str]
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    suggestion_field, manual_field = daily_plan_side_price_fields(side)
    manual_price = normalize_number_or_zero(row.get(manual_field))
    generated_price = normalize_number_or_zero(suggestion.get(suggestion_field))
    if manual_price > 0:
        if side == "buy":
            return manual_price, "watchlist_manual_buy_line", "使用观察池已恢复的买入观察线锁定今日点位。"
        if side == "sell":
            return manual_price, "watchlist_manual_sell_line", "使用观察池已恢复的上行卖出线锁定今日点位。"
        return manual_price, "watchlist_manual_risk_line", "使用观察池已恢复的止损/下行风控线锁定今日点位。"
    if generated_price > 0:
        return generated_price, "first_generated_after_evidence", "使用今日首次生成并完成证据调节后的点位锁定。"
    return 0.0, "", ""


def daily_plan_level_changed_ratio(a, b):
    # type: (float, float) -> float
    base = max(abs(a), abs(b), 0.000001)
    return abs(a - b) / base


def apply_daily_plan_level_locks(rows, target_date=None):
    # type: (List[Dict[str, Any]], Any) -> Dict[str, Any]
    date_text = str(target_date or china_today())
    store = load_daily_plan_level_lock(date_text)
    items = store.get("items")
    if not isinstance(items, dict):
        items = {}
        store["items"] = items
    changed = False
    locked_count = 0
    created_count = 0
    manual_refresh_count = 0
    source_counts = {}  # type: Dict[str, int]
    sides = ("buy", "sell", "risk")

    for row in rows:
        code = normalize_code(row.get("code"))
        if not code:
            continue
        code_item = items.get(code)
        if not isinstance(code_item, dict):
            code_item = {"code": code, "created_at": china_now_iso(), "levels": {}}
            items[code] = code_item
            changed = True
        code_item["name"] = row.get("name") or code
        levels = code_item.get("levels")
        if not isinstance(levels, dict):
            levels = {}
            code_item["levels"] = levels
            changed = True

        row_lock = {
            "version": DAILY_PLAN_LEVEL_LOCK_VERSION,
            "trading_date": date_text,
            "policy": "盘中只用锁定点位做触发对照；行情变化不自动改线。",
            "levels": {},
        }
        suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
        for side in sides:
            if not daily_plan_side_applicable(row, side):
                continue
            suggestion_field, _manual_field = daily_plan_side_price_fields(side)
            source_price, source, reason = daily_plan_source_level_for_side(row, side)
            if source_price <= 0:
                continue
            locked = levels.get(side)
            if not isinstance(locked, dict):
                locked = {}
            locked_price = normalize_number_or_zero(locked.get("price"))
            manual_source = source.startswith("watchlist_manual")
            should_replace_with_manual = (
                manual_source
                and locked_price > 0
                and daily_plan_level_changed_ratio(source_price, locked_price) > 0.001
            )
            if locked_price <= 0 or should_replace_with_manual:
                locked = {
                    "side": side,
                    "price": round_observation_price(source_price),
                    "source": source,
                    "reason": reason,
                    "locked_at": china_now_iso(),
                    "manual_refresh": bool(should_replace_with_manual),
                    "broker_instruction": False,
                }
                levels[side] = locked
                changed = True
                if should_replace_with_manual:
                    manual_refresh_count += 1
                else:
                    created_count += 1
                locked_price = normalize_number_or_zero(locked.get("price"))
            if locked_price > 0:
                suggestion[suggestion_field] = locked_price
                locked_count += 1
                source_key = str(locked.get("source") or "unknown")
                source_counts[source_key] = source_counts.get(source_key, 0) + 1
                row_lock["levels"][side] = dict(locked)
        if row_lock["levels"]:
            row["daily_plan_level_lock"] = row_lock
        row["suggestion"] = suggestion

    if changed:
        write_daily_plan_level_lock(date_text, store)
    return {
        "daily_plan_level_lock_version": DAILY_PLAN_LEVEL_LOCK_VERSION,
        "daily_plan_level_lock_date": date_text,
        "daily_plan_level_lock_path": str(daily_plan_level_lock_path(date_text)),
        "daily_plan_level_locked_count": locked_count,
        "daily_plan_level_created_count": created_count,
        "daily_plan_level_manual_refresh_count": manual_refresh_count,
        "daily_plan_level_source_counts": source_counts,
        "daily_plan_level_lock_policy": "精选持仓计划的买入/上行/下行线按交易日锁定；盘中实时价只用于触发状态，不再滚动改线。",
    }


def refresh_daily_plan_trigger_status(row):
    # type: (Dict[str, Any]) -> None
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    price = normalize_number_or_zero(row.get("latest_price"))
    position = int(normalize_number_or_zero(row.get("position")))
    cost_price = normalize_number_or_zero((row.get("quote") or {}).get("cost_price")) if isinstance(row.get("quote"), dict) else 0.0
    buy_plan = build_plan_side("buy", price, normalize_number_or_zero(suggestion.get("planned_buy_price")))
    sell_plan = build_plan_side("sell", price, normalize_number_or_zero(suggestion.get("planned_sell_price")))
    risk_plan = build_plan_side("risk", price, normalize_number_or_zero(suggestion.get("planned_risk_price")))
    row["buy_plan"] = annotate_plan_side_with_position("buy", buy_plan, position, cost_price)
    row["sell_plan"] = annotate_plan_side_with_position("sell", sell_plan, position, cost_price)
    row["risk_plan"] = annotate_plan_side_with_position("risk", risk_plan, position, cost_price)
    access = row.get("market_access") if isinstance(row.get("market_access"), dict) else {}
    if access.get("restricted"):
        row["buy_plan"].update({"status": "restricted", "label": "权限屏蔽", "message": access.get("reason") or "当前交易权限不支持新增买入。"})


def price_action_line(side, trigger_price, latest_price, shares, state, message, action):
    # type: (str, float, float, int, str, str, str) -> Dict[str, Any]
    distance_pct = None
    if latest_price > 0 and trigger_price > 0:
        distance_pct = round((trigger_price - latest_price) / latest_price * 100.0, 2)
    return {
        "side": side,
        "trigger_price": round_observation_price(trigger_price),
        "latest_price": latest_price,
        "shares": int(normalize_number_or_zero(shares)),
        "state": state,
        "distance_pct": distance_pct,
        "message": message,
        "action": action,
        "broker_instruction": False,
    }


def attach_daily_plan_price_action_logic(row):
    # type: (Dict[str, Any]) -> None
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    latest = normalize_number_or_zero(row.get("latest_price"))
    position = int(normalize_number_or_zero(row.get("position")))
    sellable = int(normalize_number_or_zero(row.get("sellable_position") or row.get("available_position")))
    buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
    buy_shares = int(normalize_number_or_zero(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares") or suggestion.get("additional_shares")))
    sell_price = normalize_number_or_zero(suggestion.get("planned_sell_price"))
    sell_shares = int(normalize_number_or_zero(suggestion.get("sell_shares")))
    risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price"))
    risk_shares = int(normalize_number_or_zero(suggestion.get("risk_shares")))
    lines = []
    summary_parts = []

    if position > 0:
        if sell_price > 0:
            triggered = latest > 0 and latest >= sell_price
            shares = sell_shares if sell_shares > 0 else sellable
            lines.append(price_action_line(
                "upside",
                sell_price,
                latest,
                shares,
                "triggered" if triggered else "waiting",
                (
                    "已到/越过上行线：只做止盈、做T或减仓复核，按今日可卖数量封顶，人工确认。"
                    if triggered
                    else "涨到上行线：复核止盈、做T或减仓；未到线前不因为上涨自动追买。"
                ),
                "上行处理",
            ))
            summary_parts.append("涨到 {:.3f} 复核止盈/做T/减仓".format(sell_price))
        if risk_price > 0:
            triggered = latest > 0 and latest <= risk_price
            shares = risk_shares if risk_shares > 0 else sellable
            lines.append(price_action_line(
                "downside",
                risk_price,
                latest,
                shares,
                "triggered" if triggered else "waiting",
                (
                    "已到/跌破下行线：优先做风险复核或减仓，按今日可卖数量封顶，人工确认。"
                    if triggered
                    else "跌到下行线：优先风险复核或减仓；未破线前按持仓观察。"
                ),
                "下行风控",
            ))
            summary_parts.append("跌到 {:.3f} 复核风险/减仓".format(risk_price))
        if not lines:
            summary_parts.append("持仓但缺少上行/下行锁定线，只能人工复核")
        elif latest > 0 and (not sell_price or latest < sell_price) and (not risk_price or latest > risk_price):
            summary_parts.append("当前在上下行线之间：持仓观察，不新增动作")
    else:
        if row.get("plan_core") and buy_price > 0:
            triggered = latest > 0 and latest <= buy_price
            lines.append(price_action_line(
                "buy",
                buy_price,
                latest,
                buy_shares,
                "triggered" if triggered else "waiting",
                (
                    "已到/低于买入观察线：只进入人工买入复核；现金/持仓质量不确认时不分配真实股数。"
                    if triggered
                    else "回落到买入观察线才复核；未到线前不追高。"
                ),
                "买入观察",
            ))
            summary_parts.append("回落到 {:.3f} 才复核买入观察".format(buy_price))
        else:
            summary_parts.append("非推荐持仓或无买入锁定线：只观察，不分配买入")

    lock = row.get("daily_plan_level_lock") if isinstance(row.get("daily_plan_level_lock"), dict) else {}
    row["price_action_logic"] = {
        "version": "2026-07-09-price-action-logic-v1",
        "latest_price": latest,
        "position": position,
        "sellable_position": sellable,
        "locked": bool(lock.get("levels")),
        "lock_date": lock.get("trading_date") or "",
        "summary": "；".join(summary_parts),
        "lines": lines,
        "manual_only": True,
        "broker_instruction": False,
    }


def build_daily_plan_input_recovery_status(holdings_status, external_notes):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    reference = (
        holdings_status.get("latest_valid_reference_snapshot")
        if isinstance(holdings_status.get("latest_valid_reference_snapshot"), dict)
        else {}
    )
    research_notes = external_notes.get("research_notes") if isinstance(external_notes.get("research_notes"), dict) else {}
    external_counts = external_notes.get("counts") if isinstance(external_notes.get("counts"), dict) else {}
    return {
        "current_holding_snapshot_valid": bool(holdings_status.get("available")),
        "current_holding_snapshot_status": holdings_status.get("status") or "",
        "holding_reference_available": bool(holdings_status.get("latest_valid_reference_snapshot_available")),
        "holding_reference_snapshot_id": reference.get("id"),
        "holding_reference_snapshot_date": reference.get("snapshot_date") or "",
        "holding_reference_snapshot_at": reference.get("snapshot_at") or "",
        "holding_reference_cash": reference.get("cash"),
        "holding_reference_total_asset": reference.get("total_asset"),
        "holding_reference_usable_for_constraints": False,
        "holding_reference_message": (
            "已有最近有效持仓/现金参考，但今日 QMT 只读快照未确认；可作复核背景，不能替代今日可卖数量、可用资金和成本约束。"
            if holdings_status.get("latest_valid_reference_snapshot_available") and not holdings_status.get("available")
            else ""
        ),
        "external_notes_available": bool(external_notes.get("available") or external_counts),
        "research_notes_available": bool(research_notes.get("available")),
        "external_input_status": "restored_reference" if (external_notes.get("available") or research_notes.get("available")) else "missing",
    }


def build_daily_holding_plan(state):
    # type: (DashboardState) -> Dict[str, Any]
    rows = []
    configured_profile = load_risk_profile(state.risk_profile_path)
    watchlist_stocks = state.stocks_copy()
    holdings_status = build_holdings_status(state.holdings_snapshot_path, watchlist_stocks)
    enrich_holdings_status_with_memory_reference(holdings_status, state.trading_memory_db_path)
    profile = build_effective_advice_profile(configured_profile, holdings_status)
    available_cash = profile.get("available_cash")
    raw_candidates = list_candidates_for_dashboard(state, include_restricted=True)
    evidence_memory_context = build_decision_memory_context(state.trading_memory_db_path)
    evidence_external_notes = load_decision_external_notes(state.external_notes_path, state.research_notes_path)
    evidence_activity_context = load_decision_activity_context(DEFAULT_TRADING_ACTIVITY_SNAPSHOT)
    input_recovery_status = build_daily_plan_input_recovery_status(holdings_status, evidence_external_notes)
    cross_evidence_blocker_report = load_cross_evidence_blocker_report(DEFAULT_CROSS_EVIDENCE_BLOCKER_REPORT)
    cross_evidence_blocker_by_code = cross_evidence_blocker_rows_by_code(cross_evidence_blocker_report)
    evidence_codes = []
    seen_evidence_codes = set()
    for source_items in (watchlist_stocks, holdings_status.get("positions", []), raw_candidates):
        for source_item in source_items:
            code = normalize_code(source_item.get("code")) if isinstance(source_item, dict) else ""
            if code and code not in seen_evidence_codes:
                seen_evidence_codes.add(code)
                evidence_codes.append(code)
    daily_close_by_code = fetch_latest_daily_close_map(state.db_path, evidence_codes)
    evidence_research_context = build_decision_research_context(
        state.db_path,
        evidence_codes,
    )
    evidence_quote_by_code = {}
    for code in evidence_codes:
        evidence_quote_by_code[code] = daily_plan_quote_with_price_fallback(
            code,
            {},
            state.quote_for(code),
            daily_close_by_code,
        )
    holding_plan_evidence_context = {
        "memory_context": evidence_memory_context,
        "external_notes": evidence_external_notes,
        "activity_context": evidence_activity_context,
        "research_context": evidence_research_context,
    }
    stocks, plan_meta = build_holding_plan_source_pool(
        watchlist_stocks,
        holdings_status,
        raw_candidates,
        profile,
        evidence_memory_context,
        evidence_context=holding_plan_evidence_context,
        quote_by_code=evidence_quote_by_code,
    )
    holdings_by_code = {}
    for holding_item in holdings_status.get("positions", []):
        holdings_by_code[normalize_code(holding_item.get("code"))] = holding_item
    holdings_snapshot_available = bool(holdings_status.get("available"))
    summary = {
        "configured_buy": 0,
        "configured_sell": 0,
        "configured_risk": 0,
        "near_or_reached_buy": 0,
        "near_or_reached_sell": 0,
        "near_or_reached_risk": 0,
        "suggested_buy": 0,
        "suggested_sell": 0,
        "suggested_risk": 0,
    }
    restricted_excluded = int(plan_meta.get("restricted_excluded") or 0)
    for stock in stocks:
        code = normalize_code(stock.get("code"))
        quote = daily_plan_quote_with_price_fallback(
            code,
            stock,
            state.quote_for(code),
            daily_close_by_code,
        )
        price = normalize_number_or_zero(quote.get("latest_price"))
        if price <= 0:
            price = normalize_number_or_zero(stock.get("close"))
        holding = holdings_by_code.get(code)
        source_stock = dict(stock)
        available_position_known = holding is not None
        available_position = 0
        if holding:
            source_stock["position"] = int(normalize_number_or_zero(holding.get("position")))
            available_position = int(normalize_number_or_zero(holding.get("available_position")))
            source_stock["available_position"] = available_position
            holding_market_value = normalize_number_or_zero(holding.get("market_value"))
            holding_latest_price = normalize_number_or_zero(holding.get("latest_price"))
            if holding_latest_price <= 0 and source_stock["position"] > 0 and holding_market_value > 0:
                holding_latest_price = holding_market_value / source_stock["position"]
            if holding_latest_price > 0:
                source_stock["latest_price"] = holding_latest_price
                source_stock["latest_price_source"] = "holding_snapshot_price"
                source_stock["latest_price_source_label"] = "holding snapshot price"
            if holding_market_value > 0:
                source_stock["market_value"] = holding_market_value
            holding_cost = normalize_number_or_zero(holding.get("cost_price"))
            if holding_cost > 0:
                source_stock["cost_price"] = holding_cost
        elif holdings_snapshot_available:
            source_stock["position"] = 0
            source_stock["cost_price"] = 0
        if price <= 0:
            quote = daily_plan_quote_with_price_fallback(
                code,
                source_stock,
                quote,
                daily_close_by_code,
            )
            price = normalize_number_or_zero(quote.get("latest_price"))
        source_stock = sanitize_daily_plan_manual_lines(source_stock, price)
        planned_buy = normalize_number_or_zero(source_stock.get("planned_buy_price"))
        planned_sell = normalize_number_or_zero(source_stock.get("planned_sell_price"))
        stop_loss = normalize_number_or_zero(source_stock.get("stop_loss"))
        quote["cost_price"] = normalize_number_or_zero(source_stock.get("cost_price"))
        quote["stop_loss"] = stop_loss
        quote["target_price"] = normalize_number_or_zero(source_stock.get("target_price"))
        quote["planned_buy_price"] = planned_buy
        quote["planned_sell_price"] = planned_sell
        quote["position"] = int(normalize_number_or_zero(source_stock.get("position")))
        access = stock.get("_market_access") if isinstance(stock.get("_market_access"), dict) else market_access_for_code(code, profile, source_stock.get("position"))
        if access.get("restricted") and int(access.get("current_shares") or 0) <= 0:
            continue
        if access.get("restricted"):
            planned_buy = 0

        suggestion = build_daily_plan_suggestion(source_stock, price, profile, available_cash=None)
        buy_plan = build_plan_side("buy", price, planned_buy)
        sell_plan = build_plan_side("sell", price, planned_sell)
        risk_plan = build_plan_side("risk", price, stop_loss)
        position_advice = build_daily_plan_position_context(source_stock, price, profile, holding, available_cash=None)
        position_advice["market_access"] = access
        if access.get("restricted"):
            suggestion["planned_buy_price"] = 0
            suggestion["additional_shares"] = 0
            suggestion["allocated_additional_shares"] = 0
            suggestion["planned_buy_value"] = 0
            suggestion["raw_planned_buy_value"] = 0
            suggestion["buy_reason"] = access.get("reason") or "当前交易权限不支持新增买入。"
            suggestion["message"] = "仅保留持仓/卖出复核；不生成买入扫描建议。"
            position_advice["additional_shares"] = 0
            position_advice["cash_note"] = access.get("reason") or ""
            position_advice["message"] = access.get("reason") or position_advice.get("message")
            position_advice["position_reference"] = build_position_reference_text(
                current_shares=int(normalize_number_or_zero(position_advice.get("current_shares"))),
                additional_shares=0,
                total_share_cap=int(normalize_number_or_zero(position_advice.get("total_share_cap"))),
                price=price,
            )
        position = int(normalize_number_or_zero(position_advice.get("current_shares") or source_stock.get("position")))
        sellable_position = daily_plan_sellable_position(
            position,
            available_position,
            available_position_known,
        )
        locked_position = max(0, position - sellable_position) if available_position_known else 0
        cost_price = normalize_number_or_zero(source_stock.get("cost_price"))
        buy_plan = annotate_plan_side_with_position("buy", buy_plan, position, cost_price)
        sell_plan = annotate_plan_side_with_position("sell", sell_plan, position, cost_price)
        risk_plan = annotate_plan_side_with_position("risk", risk_plan, position, cost_price)
        if access.get("restricted"):
            buy_plan.update({"status": "restricted", "label": "权限屏蔽", "message": access.get("reason") or "当前交易权限不支持新增买入。"})

        buy_allocation_eligible = bool(stock.get("_plan_buy_allocation_eligible"))
        suggestion["buy_allocation_eligible"] = buy_allocation_eligible
        if planned_buy > 0:
            summary["configured_buy"] += 1
        if planned_sell > 0:
            summary["configured_sell"] += 1
        if stop_loss > 0:
            summary["configured_risk"] += 1
        if buy_plan["status"] in ("near", "reached"):
            summary["near_or_reached_buy"] += 1
        if sell_plan["status"] in ("near", "reached"):
            summary["near_or_reached_sell"] += 1
        if risk_plan["status"] in ("near", "reached"):
            summary["near_or_reached_risk"] += 1
        plan_actionable = bool(stock.get("_plan_core")) or position > 0
        row = {
            "code": code,
            "name": stock.get("name") or code,
            "latest_price": price,
            "price_source": quote.get("price_source") or quote.get("source") or "",
            "price_source_label": quote.get("price_source_label") or "",
            "price_trade_date": quote.get("price_trade_date") or quote.get("latest_trade_date") or "",
            "price_fallback": bool(quote.get("price_fallback")),
            "quote": quote,
            "position": position,
            "available_position": available_position,
            "available_position_known": available_position_known,
            "sellable_position": sellable_position,
            "locked_position": locked_position,
            "stop_loss": stop_loss,
            "planned_buy_price": planned_buy,
            "planned_sell_price": planned_sell,
            "buy_plan": buy_plan,
            "sell_plan": sell_plan,
            "risk_plan": risk_plan,
            "position_advice": position_advice,
            "suggestion": suggestion,
            "market_access": access,
            "plan_rank": int(normalize_number_or_zero(stock.get("_plan_rank"))),
            "plan_core": bool(stock.get("_plan_core")),
            "plan_core_score": normalize_number_or_zero(stock.get("_plan_core_score")),
            "plan_source": stock.get("_plan_source") or "watchlist",
            "plan_source_label": holding_plan_source_label(stock.get("_plan_source")),
            "plan_reason": stock.get("_plan_reason") or "",
            "memory_rank_adjustment": normalize_number_or_zero(stock.get("_memory_rank_adjustment")),
            "memory_rank_reason": stock.get("_memory_rank_reason") or "",
            "memory_rank_signal_count": len(stock.get("_memory_rank_signals") or []) if isinstance(stock.get("_memory_rank_signals"), list) else 0,
            "memory_rank_signals": (stock.get("_memory_rank_signals") or [])[:3] if isinstance(stock.get("_memory_rank_signals"), list) else [],
            "preselection_evidence_score": normalize_number_or_zero(stock.get("_preselection_evidence_score")),
            "preselection_rank_adjustment": normalize_number_or_zero(stock.get("_preselection_rank_adjustment")),
            "preselection_evidence_confidence": stock.get("_preselection_evidence_confidence") or "",
            "preselection_supported_count": int(normalize_number_or_zero(stock.get("_preselection_supported_count"))),
            "preselection_conflict_count": int(normalize_number_or_zero(stock.get("_preselection_conflict_count"))),
            "preselection_needs_review_count": int(normalize_number_or_zero(stock.get("_preselection_needs_review_count"))),
            "preselection_missing_count": int(normalize_number_or_zero(stock.get("_preselection_missing_count"))),
            "preselection_missing_input_count": int(normalize_number_or_zero(stock.get("_preselection_missing_input_count"))),
            "preselection_missing_cross_count": int(normalize_number_or_zero(stock.get("_preselection_missing_cross_count"))),
            "preselection_adaptive_review_count": int(normalize_number_or_zero(stock.get("_preselection_adaptive_review_count"))),
            "preselection_adaptive_review_summary": stock.get("_preselection_adaptive_review_summary") or "",
            "preselection_evidence_summary": stock.get("_preselection_evidence_summary") or "",
            "candidate_score": normalize_number_or_zero(stock.get("_candidate_score")),
            "candidate_reasons": stock.get("_candidate_reasons") if isinstance(stock.get("_candidate_reasons"), list) else [],
            "buy_allocation_eligible": buy_allocation_eligible,
            "plan_actionable": plan_actionable,
            "notes": stock.get("notes", ""),
            "stale_manual_lines": source_stock.get("_stale_manual_lines") or [],
            "stale_manual_line_reason": source_stock.get("_stale_manual_line_reason") or "",
            "input_recovery_status": dict(input_recovery_status),
        }
        cross_blocker = compact_cross_evidence_blocker_row(cross_evidence_blocker_by_code.get(code))
        if cross_blocker:
            row["cross_evidence_blocker"] = cross_blocker
        if not row.get("buy_allocation_eligible"):
            if row.get("plan_core"):
                suppress_reason = "该行进入推荐持仓复核，但缺少当日研究候选信号支持；只保留止盈/风控观察，不分配新增买入资金。"
            else:
                suppress_reason = "扩展仅复核行不参与今日买入资金分配；如下一轮排序进入推荐持仓且有研究候选信号支持，再生成买入观察股数。"
            suppress_daily_plan_buy_suggestion(row, suppress_reason)
        row["decision_evidence"] = build_decision_evidence(
            row,
            external_notes=evidence_external_notes,
            memory_context=evidence_memory_context,
            activity_context=evidence_activity_context,
            research_context=evidence_research_context,
        )
        adaptive_queue = row["decision_evidence"].get("adaptive_review_queue") if isinstance(row["decision_evidence"], dict) else []
        row["adaptive_review_queue"] = adaptive_queue if isinstance(adaptive_queue, list) else []
        row["adaptive_review_summary"] = row["decision_evidence"].get("adaptive_review_summary") if isinstance(row["decision_evidence"], dict) else ""
        row["activity_review"] = build_daily_plan_activity_review(row, evidence_activity_context)
        apply_daily_plan_evidence_adjustment(row, profile)
        rows.append(row)

    level_lock_summary = apply_daily_plan_level_locks(rows, china_today())
    apply_daily_plan_cash_allocation(rows, profile, available_cash)
    apply_daily_plan_current_constraint_guard(rows, holdings_status)
    for row in rows:
        enrich_daily_plan_trade_sizes(row)
        refresh_daily_plan_trigger_status(row)
        refresh_daily_plan_row_evidence(
            row,
            evidence_external_notes,
            evidence_memory_context,
            evidence_activity_context,
            evidence_research_context,
        )
        attach_daily_plan_point_basis(row)
        row["decision_basis_chain"] = build_decision_basis_chain(row)
        row["scenario_plan"] = build_daily_plan_scenario_plan(row)
        attach_daily_plan_price_action_logic(row)
    summary = summarize_daily_holding_plan(rows, profile, holdings_status)
    summary.update(level_lock_summary)
    summary["restricted_excluded"] = restricted_excluded
    summary["market_access"] = market_access_filter_summary(profile, restricted_excluded)
    summary.update(plan_meta)
    summary["included_count"] = len(rows)
    summary["price_fallback_count"] = len([row for row in rows if row.get("price_fallback")])
    summary["daily_close_price_count"] = len([
        row for row in rows if row.get("price_source") == "local_daily_bars_close"
    ])
    summary["buy_allocation_core_only"] = True
    summary["buy_allocation_requires_candidate_signal"] = True
    summary["recommended_from_candidate_signal_only"] = True
    summary["recommended_holding_limit"] = HOLDING_PLAN_CORE_LIMIT
    summary["recommended_holding_count"] = len([row for row in rows if row.get("plan_core")])
    summary["extended_review_count"] = len([row for row in rows if not row.get("plan_core")])
    apply_cross_evidence_blocker_report_to_summary(summary, cross_evidence_blocker_report)
    summary["sellable_quantity_policy"] = "上行卖出和下行风控股数只按 QMT 只读持仓快照里的可卖数量计算；可卖未知或为 0 时只显示价格线，不填卖出股数。"
    summary["sellable_position_mismatch_count"] = len([
        row for row in rows
        if row.get("available_position_known")
        and int(normalize_number_or_zero(row.get("position"))) > int(normalize_number_or_zero(row.get("sellable_position")))
    ])
    summary["default_display_scope"] = "recommended_holdings"
    summary["observation_pool_is_recommendation_source"] = False
    summary["decision_basis_version"] = "2026-07-03-holding-plan-v4-evidence-ranked"
    summary["decision_basis_weights"] = DEFAULT_DECISION_BASIS_WEIGHTS
    summary["decision_cross_check_requirements"] = REQUIRED_CROSS_CHECKS
    summary["adaptive_review_version"] = ADAPTIVE_REVIEW_VERSION
    summary["adaptive_review_total"] = sum(len(row.get("adaptive_review_queue") or []) for row in rows)
    summary["decision_basis_chain_version"] = DECISION_BASIS_CHAIN_VERSION
    summary["decision_basis_chain_row_count"] = len([
        row for row in rows
        if isinstance(row.get("decision_basis_chain"), dict)
        and row["decision_basis_chain"].get("version") == DECISION_BASIS_CHAIN_VERSION
    ])
    summary["adaptive_review_policy"] = (
        "固定互证矩阵之外，每行还会生成自适应复核队列：根据冲突、缺口、价格异动无解释、强于/弱于市场、公司/宏观/委托/复盘样本缺口等情况，"
        "主动提示 AI 和人工继续追问，避免只按用户列举的固定项或只按盘面公式判断。"
    )
    point_adjustment_summary = summarize_point_evidence_adjustments(rows)
    summary["point_basis_version"] = POINT_BASIS_VERSION
    summary["point_basis_policy"] = (
        "买入、止盈、风控点位只是人工观察线，不只按现价或现金生成。每行点位都会携带多因素依据卡："
        "先看推荐席位/持仓现金风险约束，再看历史盘面、行业/大盘、国际/新闻、公司业绩事件、"
        "历史决策和只读委托/成交活动的互证、冲突和缺口；正式使用前必须经过盘前冻结和 AI 复核。"
    )
    summary["point_evidence_adjustment_version"] = POINT_EVIDENCE_ADJUSTMENT_VERSION
    summary["point_evidence_adjustment_policy"] = (
        "Evidence adjustment is applied to draft scan levels and share counts before the official frozen plan: "
        "lower confidence, conflicts, company/news/sector gaps, and missing read-only activity evidence reduce "
        "new buy size, require a deeper buy observation level, and tighten holding-side profit/risk observation lines. "
        "It remains a manual reference and never creates broker instructions."
    )
    summary.update(point_adjustment_summary)
    scenario_summary = summarize_daily_plan_scenarios(rows)
    summary.update(scenario_summary)
    summary["scenario_plan_policy"] = (
        "盘前情景只用于人工复核和盘后学习：买入/补仓、止盈/做T、下行风控、等待都必须在盘后对照价格路径、"
        "持仓/可卖/现金变化、只读委托成交证据、行业大盘、新闻/公司事件和正式复盘记忆。缺少委托成交证据时只能写推断，不能伪装成真实成交。"
    )
    summary["decision_basis_policy"] = (
        "持仓计划不是只看盘面或现价，也不是观察池有多少就推荐多少。入选推荐持仓前先做本地证据预审，"
        "再用持仓、现金、可卖数量、风险预算做约束；"
        "再用本地历史日线/全市场候选强度筛出样本；随后用行业/大盘、国际/新闻风险、"
        "公司业绩公告事件、历史决策和只读委托/成交活动相互对照并修正排序。缺失或冲突的依据必须保留给 AI 复核，"
        "不能当成已确认信号。"
    )
    frozen_plan_status = build_frozen_holding_plan_status(state)
    summary["official_frozen_plan"] = frozen_plan_status
    apply_live_plan_official_status_summary(summary, frozen_plan_status)
    summary["ai_gate_command"] = COMMAND_DAILY_PIPELINE
    current_activity_snapshot_available = bool(evidence_activity_context.get("current_snapshot_available"))
    current_activity_snapshot_matches_today = bool(evidence_activity_context.get("current_snapshot_matches_today"))
    summary["activity_snapshot_available"] = current_activity_snapshot_available
    summary["activity_snapshot_timestamp"] = evidence_activity_context.get("timestamp") or ""
    summary["activity_current_snapshot_available"] = current_activity_snapshot_available
    summary["activity_target_snapshot_available"] = current_activity_snapshot_matches_today
    summary["activity_snapshot_matches_target"] = current_activity_snapshot_matches_today
    summary["activity_snapshot_date"] = evidence_activity_context.get("current_snapshot_date") or date_prefix_from_text(evidence_activity_context.get("timestamp"))
    summary["activity_latest_archive_timestamp"] = evidence_activity_context.get("latest_archive_timestamp") or ""
    summary["activity_latest_archive_date"] = evidence_activity_context.get("latest_archive_date") or ""
    summary["activity_evidence"] = evidence_activity_context.get("activity_evidence") or {}
    summary["activity_evidence_status"] = evidence_activity_context.get("evidence_status") or ""
    summary["activity_evidence_quality"] = evidence_activity_context.get("evidence_quality") or ""
    summary["activity_evidence_label"] = evidence_activity_context.get("evidence_status_label") or ""
    summary["activity_evidence_message"] = evidence_activity_context.get("evidence_status_message") or ""
    activity_refresh_status = evidence_activity_context.get("activity_refresh_status") if isinstance(evidence_activity_context.get("activity_refresh_status"), dict) else {}
    summary["activity_refresh_status_available"] = bool(activity_refresh_status.get("available"))
    summary["activity_refresh_status"] = activity_refresh_status.get("status") or ""
    summary["activity_refresh_timestamp"] = activity_refresh_status.get("timestamp") or ""
    summary["activity_refresh_message"] = activity_refresh_status.get("message") or ""
    summary["activity_refresh_details"] = activity_refresh_status.get("details") if isinstance(activity_refresh_status.get("details"), dict) else {}
    summary["activity_failure_status"] = evidence_activity_context.get("activity_failure_status") or ""
    summary["activity_failure_message"] = evidence_activity_context.get("activity_failure_message") or ""
    summary["activity_interface_orders_scope"] = evidence_activity_context.get("activity_interface_orders_scope") or ""
    summary["activity_interface_trades_scope"] = evidence_activity_context.get("activity_interface_trades_scope") or ""
    activity_interface_methods = evidence_activity_context.get("activity_interface_historical_order_trade_methods")
    summary["activity_interface_historical_order_trade_methods"] = (
        activity_interface_methods if isinstance(activity_interface_methods, list) else []
    )
    summary["activity_interface_broker_historical_backfill_available"] = (
        True if evidence_activity_context.get("activity_interface_broker_historical_backfill_available") is True else False
    )
    summary["activity_interface_summary"] = evidence_activity_context.get("activity_interface_summary") or ""
    broker_support_request = evidence_activity_context.get("activity_broker_support_request")
    if not isinstance(broker_support_request, dict):
        broker_support_request = {}
    summary["activity_broker_support_request"] = broker_support_request
    summary["activity_broker_support_requested_capability"] = broker_support_request.get("requested_capability") if broker_support_request else ""
    summary["activity_broker_support_first_question"] = (
        (broker_support_request.get("questions") or [""])[0]
        if broker_support_request and isinstance(broker_support_request.get("questions"), list)
        else ""
    )
    summary["activity_connection_probe_status"] = evidence_activity_context.get("activity_connection_probe_status") or ""
    summary["activity_connection_probe_ok"] = bool(evidence_activity_context.get("activity_connection_probe_ok"))
    summary["activity_connection_probe_attempt_count"] = int(normalize_number_or_zero(evidence_activity_context.get("activity_connection_probe_attempt_count")))
    activity_connection_results = evidence_activity_context.get("activity_connection_probe_connect_results")
    summary["activity_connection_probe_connect_results"] = (
        activity_connection_results if isinstance(activity_connection_results, list) else []
    )
    summary["activity_connection_probe_not_activity_evidence"] = bool(evidence_activity_context.get("activity_connection_probe_not_activity_evidence"))
    activity_summary_by_code = evidence_activity_context.get("summary_by_code")
    activity_summary = evidence_activity_context.get("summary")
    summary["activity_evidence_code_count"] = len(activity_summary_by_code) if isinstance(activity_summary_by_code, dict) else 0
    summary["activity_snapshot_code_count"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("code_count")))
        if current_activity_snapshot_available and isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_snapshot_order_count"] = (activity_summary or {}).get("order_count") if isinstance(activity_summary, dict) else 0
    summary["activity_snapshot_trade_count"] = (activity_summary or {}).get("trade_count") if isinstance(activity_summary, dict) else 0
    summary["activity_archive_snapshot_count"] = (activity_summary or {}).get("archive_snapshot_count") if isinstance(activity_summary, dict) else 0
    summary["activity_distinct_archive_days"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("distinct_archive_days")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_min_distinct_archive_days_required"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("min_distinct_archive_days_required")))
        if isinstance(activity_summary, dict)
        else HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    )
    if summary["activity_min_distinct_archive_days_required"] <= 0:
        summary["activity_min_distinct_archive_days_required"] = HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    summary["activity_archive_policy_ready"] = bool((activity_summary or {}).get("archive_policy_ready")) if isinstance(activity_summary, dict) else False
    activity_archive_day_sample = (activity_summary or {}).get("archive_day_sample") if isinstance(activity_summary, dict) else []
    summary["activity_archive_day_sample"] = activity_archive_day_sample if isinstance(activity_archive_day_sample, list) else []
    summary["activity_historical_code_count"] = (activity_summary or {}).get("historical_code_count") if isinstance(activity_summary, dict) else 0
    summary["activity_archive_index_available"] = bool((activity_summary or {}).get("activity_archive_index_available")) if isinstance(activity_summary, dict) else False
    summary["activity_archive_index_path"] = (activity_summary or {}).get("activity_archive_index_path") if isinstance(activity_summary, dict) else ""
    summary["activity_archive_index_generated_at"] = (activity_summary or {}).get("activity_archive_index_generated_at") if isinstance(activity_summary, dict) else ""
    summary["activity_archive_index_archive_count"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_archive_count")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_archive_index_distinct_days"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_distinct_days")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_archive_index_required_days"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_required_days")))
        if isinstance(activity_summary, dict)
        else HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    )
    if summary["activity_archive_index_required_days"] <= 0:
        summary["activity_archive_index_required_days"] = HISTORICAL_ACTIVITY_MIN_DISTINCT_ARCHIVE_DAYS
    summary["activity_archive_index_code_count"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_code_count")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_archive_index_order_count"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_order_count")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_archive_index_trade_count"] = (
        int(normalize_number_or_zero((activity_summary or {}).get("activity_archive_index_trade_count")))
        if isinstance(activity_summary, dict)
        else 0
    )
    summary["activity_archive_index_policy_ready"] = bool((activity_summary or {}).get("activity_archive_index_policy_ready")) if isinstance(activity_summary, dict) else False
    activity_archive_index_day_sample = (activity_summary or {}).get("activity_archive_index_day_sample") if isinstance(activity_summary, dict) else []
    summary["activity_archive_index_day_sample"] = activity_archive_index_day_sample if isinstance(activity_archive_index_day_sample, list) else []
    summary["activity_archive_index_empty_is_not_no_activity"] = bool((activity_summary or {}).get("activity_archive_index_empty_is_not_no_activity", True)) if isinstance(activity_summary, dict) else True
    summary["activity_archive_index_missing_is_evidence_gap"] = bool((activity_summary or {}).get("activity_archive_index_missing_is_evidence_gap", True)) if isinstance(activity_summary, dict) else True
    market_benchmark = evidence_research_context.get("market_benchmark") if isinstance(evidence_research_context.get("market_benchmark"), dict) else {}
    summary["market_benchmark_available"] = bool(market_benchmark.get("available"))
    summary["market_benchmark_source"] = market_benchmark.get("source") or ""
    summary["market_benchmark_latest_trade_date"] = market_benchmark.get("latest_trade_date") or ""
    summary["market_benchmark_sample_code_count"] = int(normalize_number_or_zero(market_benchmark.get("sample_code_count")))
    summary["market_benchmark_pct_5d_median"] = market_benchmark.get("pct_5d_median")
    summary["market_benchmark_pct_20d_median"] = market_benchmark.get("pct_20d_median")
    summary["market_benchmark_pct_60d_median"] = market_benchmark.get("pct_60d_median")
    summary["market_benchmark_pct_20d_positive_ratio"] = market_benchmark.get("pct_20d_positive_ratio")
    summary["market_benchmark_policy"] = "本地宽基市场样本来自 daily_bars 全市场日线，用中位涨跌幅对照个股相对强弱；它用于防止只按自选池判断推荐席位，但不能替代行业细分、公司事件、新闻风险和只读委托/成交证据。"
    research_notes = evidence_external_notes.get("research_notes") if isinstance(evidence_external_notes.get("research_notes"), dict) else {}
    research_note_counts = research_notes.get("counts") if isinstance(research_notes.get("counts"), dict) else {}
    research_note_metadata = research_notes.get("metadata") if isinstance(research_notes.get("metadata"), dict) else {}
    summary["research_notes_available"] = bool(research_notes.get("available"))
    summary["research_notes_source_path"] = research_notes.get("source_path") or str(state.research_notes_path)
    summary["research_notes_review_status"] = research_note_metadata.get("review_status") or ""
    summary["research_notes_not_final_truth"] = bool(research_note_metadata.get("not_final_truth"))
    summary["research_notes_ai_review_status"] = research_note_metadata.get("ai_review_status") or ""
    summary["research_notes_ai_reviewed_at"] = research_note_metadata.get("ai_reviewed_at") or ""
    summary["research_notes_ai_review_report"] = research_note_metadata.get("ai_review_report") or ""
    summary["research_notes_item_count"] = int(research_note_counts.get("items") or 0)
    summary["research_notes_company_count"] = int(research_note_counts.get("company") or 0)
    summary["research_notes_sector_count"] = int(research_note_counts.get("sector") or 0)
    summary["research_notes_macro_count"] = int(research_note_counts.get("macro") or 0)
    summary["research_notes_risk_count"] = int(research_note_counts.get("risk") or 0)
    summary["input_recovery_status"] = input_recovery_status
    summary["holding_recommendation_contract"] = build_holding_recommendation_contract(summary, rows)
    summary["decision_review_contract"] = build_ai_review_contract("daily_holding_plan", summary)
    summary["ai_readiness"] = build_ai_readiness_status()
    summary["formal_workflow_contract"] = build_formal_decision_workflow_contract(summary)
    summary["decision_basis_contract"] = build_decision_basis_contract(summary)

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "holdings_snapshot": {
            "status": holdings_status.get("status"),
            "available": holdings_status.get("available"),
            "timestamp": holdings_status.get("timestamp"),
        },
        "items": rows,
        "recommended_items": [row for row in rows if row.get("plan_core")],
        "extended_review_items": [row for row in rows if not row.get("plan_core")],
        "summary": summary,
        "disclaimer": "持仓计划只做本地组合复核、盘中触发对照和观察配置，不代表交易指令。",
    }


def summarize_daily_holding_plan(rows, profile, holdings_status):
    # type: (List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    summary = {
        "configured_buy": 0,
        "configured_sell": 0,
        "configured_risk": 0,
        "near_or_reached_buy": 0,
        "near_or_reached_sell": 0,
        "near_or_reached_risk": 0,
        "suggested_buy": 0,
        "suggested_sell": 0,
        "suggested_sell_price_only": 0,
        "suggested_risk": 0,
        "suggested_risk_price_only": 0,
        "suggested_buy_shares": 0,
        "suggested_sell_shares": 0,
        "suggested_risk_shares": 0,
        "raw_suggested_buy_value": 0.0,
        "suggested_buy_value": 0.0,
        "suggested_sell_value": 0.0,
        "suggested_risk_value": 0.0,
        "available_cash": normalize_number_or_zero(profile.get("available_cash")),
        "total_asset": normalize_number_or_zero(profile.get("capital")),
        "cash_allocation_limited": False,
        "buy_value_pct_of_total_asset": 0.0,
    }
    for row in rows:
        buy_plan = row.get("buy_plan") or {}
        sell_plan = row.get("sell_plan") or {}
        risk_plan = row.get("risk_plan") or {}
        suggestion = row.get("suggestion") or {}
        if normalize_number_or_zero(row.get("planned_buy_price")) > 0:
            summary["configured_buy"] += 1
        if normalize_number_or_zero(row.get("planned_sell_price")) > 0:
            summary["configured_sell"] += 1
        if normalize_number_or_zero(row.get("stop_loss")) > 0:
            summary["configured_risk"] += 1
        if buy_plan.get("status") in ("near", "reached"):
            summary["near_or_reached_buy"] += 1
        if sell_plan.get("status") in ("near", "reached"):
            summary["near_or_reached_sell"] += 1
        if risk_plan.get("status") in ("near", "reached"):
            summary["near_or_reached_risk"] += 1
        if normalize_number_or_zero(suggestion.get("planned_buy_price")) > 0:
            summary["suggested_buy"] += 1
        sell_price = normalize_number_or_zero(suggestion.get("planned_sell_price"))
        sell_shares = int(normalize_number_or_zero(suggestion.get("sell_shares")))
        if sell_price > 0 and sell_shares > 0:
            summary["suggested_sell"] += 1
        elif sell_price > 0:
            summary["suggested_sell_price_only"] += 1
        risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price"))
        risk_shares = int(normalize_number_or_zero(suggestion.get("risk_shares")))
        if risk_price > 0 and risk_shares > 0:
            summary["suggested_risk"] += 1
        elif risk_price > 0:
            summary["suggested_risk_price_only"] += 1
        summary["suggested_buy_shares"] += int(normalize_number_or_zero(suggestion.get("buy_shares")))
        summary["suggested_sell_shares"] += sell_shares
        summary["suggested_risk_shares"] += risk_shares
        summary["raw_suggested_buy_value"] += normalize_number_or_zero(suggestion.get("raw_planned_buy_value"))
        summary["suggested_buy_value"] += normalize_number_or_zero(suggestion.get("planned_buy_value"))
        summary["suggested_sell_value"] += normalize_number_or_zero(suggestion.get("planned_sell_value"))
        summary["suggested_risk_value"] += normalize_number_or_zero(suggestion.get("planned_risk_value"))
        if suggestion.get("cash_allocation_limited"):
            summary["cash_allocation_limited"] = True

    if summary["total_asset"] > 0:
        summary["buy_value_pct_of_total_asset"] = round(summary["suggested_buy_value"] / summary["total_asset"] * 100.0, 2)
    summary["raw_suggested_buy_value"] = round(summary["raw_suggested_buy_value"], 2)
    summary["suggested_buy_value"] = round(summary["suggested_buy_value"], 2)
    summary["suggested_sell_value"] = round(summary["suggested_sell_value"], 2)
    summary["suggested_risk_value"] = round(summary["suggested_risk_value"], 2)
    summary["holding_snapshot_available"] = bool(holdings_status.get("available"))
    summary["holding_snapshot_quality"] = holdings_status.get("snapshot_quality") or ""
    summary["holding_snapshot_valid"] = bool(holdings_status.get("snapshot_valid"))
    summary["holding_snapshot_status"] = holdings_status.get("status") or ""
    summary["holding_snapshot_message"] = holdings_status.get("message") or ""
    reference = (
        holdings_status.get("latest_valid_reference_snapshot")
        if isinstance(holdings_status.get("latest_valid_reference_snapshot"), dict)
        else {}
    )
    summary["holding_reference_snapshot_available"] = bool(holdings_status.get("latest_valid_reference_snapshot_available"))
    summary["holding_reference_snapshot_id"] = reference.get("id")
    summary["holding_reference_snapshot_date"] = reference.get("snapshot_date") or ""
    summary["holding_reference_snapshot_at"] = reference.get("snapshot_at") or ""
    summary["holding_reference_snapshot_age_days"] = reference.get("age_days")
    summary["holding_reference_snapshot_position_count"] = reference.get("position_count")
    summary["holding_reference_snapshot_cash"] = reference.get("cash")
    summary["holding_reference_snapshot_total_asset"] = reference.get("total_asset")
    summary["holding_reference_snapshot_market_value"] = reference.get("market_value")
    summary["holding_reference_snapshot_policy"] = reference.get("policy") or ""
    summary["holding_reference_snapshot_usable_for_constraints"] = False
    return summary


def suppress_daily_plan_buy_suggestion(row, reason):
    # type: (Dict[str, Any], str) -> None
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    suggestion["buy_allocation_eligible"] = False
    suggestion["planned_buy_price"] = 0
    suggestion["additional_shares"] = 0
    suggestion["allocated_additional_shares"] = 0
    suggestion["buy_shares"] = 0
    suggestion["planned_buy_value"] = 0.0
    suggestion["raw_planned_buy_value"] = 0.0
    suggestion["raw_additional_shares"] = 0
    suggestion["cash_allocation_limited"] = False
    suggestion["buy_reason"] = reason
    suggestion["message"] = reason
    row["suggestion"] = suggestion

    advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
    if advice:
        current_shares = int(normalize_number_or_zero(advice.get("current_shares") or row.get("position")))
        total_share_cap = int(normalize_number_or_zero(advice.get("total_share_cap")))
        advice["additional_shares"] = 0
        advice["allocated_additional_shares"] = 0
        advice["cash_allocation_limited"] = False
        advice["message"] = reason
        advice["position_reference"] = build_suppressed_daily_plan_position_reference_text(
            current_shares=current_shares,
            total_share_cap=total_share_cap,
        )
        row["position_advice"] = advice


def set_daily_plan_available_cash(row, available_cash_value):
    # type: (Dict[str, Any], float) -> None
    if not isinstance(row, dict):
        return
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
    suggestion["available_cash"] = available_cash_value
    advice["available_cash"] = available_cash_value


def apply_daily_plan_cash_allocation(rows, profile, available_cash):
    # type: (List[Dict[str, Any]], Dict[str, Any], Any) -> None
    if available_cash is None:
        for row in rows:
            finalize_daily_plan_buy_value(row, False)
        return

    available_cash_value = normalize_number_or_zero(available_cash)
    if available_cash_value <= 0:
        available_cash_value = 0.0
    for row in rows:
        set_daily_plan_available_cash(row, available_cash_value)

    candidates = []
    total_desired = 0.0
    for row in rows:
        if row.get("buy_allocation_eligible") is False:
            finalize_daily_plan_buy_value(row, False)
            continue
        suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
        buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
        shares = int(normalize_number_or_zero(suggestion.get("additional_shares")))
        if buy_price <= 0 or shares <= 0:
            finalize_daily_plan_buy_value(row, False)
            continue
        desired_value = round(buy_price * shares, 2)
        suggestion["raw_additional_shares"] = shares
        suggestion["raw_planned_buy_value"] = desired_value
        candidates.append((row, buy_price, shares, desired_value))
        total_desired += desired_value

    if not candidates:
        return

    limited = total_desired > available_cash_value and available_cash_value >= 0
    ratio = 1.0
    if limited:
        ratio = available_cash_value / total_desired if total_desired > 0 else 0.0

    lot = int(normalize_number_or_zero(profile.get("round_lot")) or 100)
    for row, buy_price, shares, desired_value in candidates:
        suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
        allocated = shares
        if limited:
            allocated = round_down_plan_shares(float(shares) * ratio, lot)
        suggestion["cash_allocation_limited"] = bool(limited and allocated < shares)
        suggestion["cash_allocation_ratio"] = round(ratio, 4)
        suggestion["available_cash"] = available_cash_value
        suggestion["additional_shares"] = allocated
        suggestion["allocated_additional_shares"] = allocated
        suggestion["planned_buy_value"] = round(buy_price * allocated, 2) if allocated > 0 else 0.0
        if allocated <= 0:
            suggestion["planned_buy_price"] = 0
            suggestion["buy_reason"] = "组合级现金分配后不足一手，暂不填买入观察价。"
        elif limited:
            suggestion["buy_reason"] = "{} 全表扫描买入按真实可用资金比例缩减：{} 股 -> {} 股。".format(
                suggestion.get("buy_reason") or "",
                shares,
                allocated,
            ).strip()
        apply_allocated_buy_to_position_advice(row, allocated, limited)


def finalize_daily_plan_buy_value(row, limited):
    # type: (Dict[str, Any], bool) -> None
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
    shares = int(normalize_number_or_zero(suggestion.get("additional_shares")))
    value = round(buy_price * shares, 2) if buy_price > 0 and shares > 0 else 0.0
    suggestion["raw_additional_shares"] = shares
    suggestion["raw_planned_buy_value"] = value
    suggestion["allocated_additional_shares"] = shares
    suggestion["planned_buy_value"] = value
    suggestion["cash_allocation_limited"] = bool(limited)


def apply_daily_plan_current_constraint_guard(rows, holdings_status):
    # type: (List[Dict[str, Any]], Dict[str, Any]) -> None
    if holdings_status.get("available"):
        return
    message = "今日 QMT 持仓/现金快照未确认；买入只保留价格观察，不给股数/金额，避免把历史参考当成今日可用资金。"
    for row in rows:
        suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
        buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
        if buy_price <= 0:
            continue
        original_shares = int(normalize_number_or_zero(
            suggestion.get("buy_shares")
            or suggestion.get("allocated_additional_shares")
            or suggestion.get("additional_shares")
        ))
        original_value = normalize_number_or_zero(suggestion.get("planned_buy_value") or suggestion.get("raw_planned_buy_value"))
        if original_shares > 0:
            suggestion["reference_buy_shares_before_constraint"] = original_shares
        if original_value > 0:
            suggestion["reference_buy_value_before_constraint"] = round(original_value, 2)
        suggestion["additional_shares"] = 0
        suggestion["allocated_additional_shares"] = 0
        suggestion["buy_shares"] = 0
        suggestion["planned_buy_value"] = 0.0
        suggestion["raw_planned_buy_value"] = 0.0
        suggestion["cash_allocation_limited"] = False
        suggestion["buy_reason"] = append_reason(suggestion.get("buy_reason"), message)
        suggestion["constraint_quality_guard"] = {
            "version": "2026-07-09-current-constraint-guard-v1",
            "applied": True,
            "reason": message,
            "preserves_price_only": True,
            "broker_instruction": False,
        }
        row["suggestion"] = suggestion
        advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
        if advice:
            advice["additional_shares"] = 0
            advice["allocated_additional_shares"] = 0
            advice["cash_limited"] = True
            advice["cash_note"] = message
            advice["message"] = message
            advice["position_reference"] = "价格观察；今日持仓/现金快照未确认，不给股数。"
            row["position_advice"] = advice


def daily_plan_activity_context_is_current(activity_context):
    # type: (Any) -> bool
    context = activity_context if isinstance(activity_context, dict) else {}
    status = str(context.get("evidence_status") or "").strip()
    quality = str(context.get("evidence_quality") or "").strip()
    evidence = context.get("activity_evidence") if isinstance(context.get("activity_evidence"), dict) else {}
    if status == "current_day_snapshot" or quality == "fresh":
        return True
    if evidence.get("status") == "current_day_snapshot" or evidence.get("quality") == "fresh":
        return True
    snapshot_date = (
        str(context.get("current_snapshot_date") or "")
        or date_prefix_from_text(context.get("timestamp"))
        or date_prefix_from_text(context.get("generated_at"))
    )
    return bool(context.get("current_snapshot_available") and snapshot_date == china_now_iso()[:10])


def daily_plan_action_waits_for_activity_snapshot(text):
    # type: (Any) -> bool
    raw = str(text or "")
    lowered = raw.lower()
    return bool(
        "read-only qmt activity" in lowered
        or "activity snapshot" in lowered
        or "activity archive" in lowered
        or ("委托" in raw and "成交" in raw and "快照" in raw)
    )


def normalize_daily_plan_current_activity_blocker(row, activity_context):
    # type: (Dict[str, Any], Any) -> None
    if not isinstance(row, dict) or not daily_plan_activity_context_is_current(activity_context):
        return
    blocker = row.get("cross_evidence_blocker") if isinstance(row.get("cross_evidence_blocker"), dict) else {}
    if not blocker:
        return
    activity_keys = {"activity_vs_position_plan", "historical_activity_vs_price_points"}
    pairs = blocker.get("unresolved_pairs") if isinstance(blocker.get("unresolved_pairs"), list) else []
    kept_pairs = [
        item for item in pairs
        if not isinstance(item, dict) or str(item.get("key") or "") not in activity_keys
    ]
    actions = blocker.get("next_actions") if isinstance(blocker.get("next_actions"), list) else []
    kept_actions = [str(item) for item in actions if not daily_plan_action_waits_for_activity_snapshot(item)]
    if len(kept_pairs) == len(pairs) and len(kept_actions) == len(actions):
        return
    if not kept_pairs:
        row.pop("cross_evidence_blocker", None)
        return
    count = len(kept_pairs)
    blocker["unresolved_pairs"] = kept_pairs
    blocker["unresolved_pair_count"] = count
    blocker["next_actions"] = kept_actions
    labels = []
    for pair in kept_pairs[:3]:
        if isinstance(pair, dict):
            labels.append("{}:{}".format(pair.get("key") or "unknown", pair.get("status") or "missing"))
    blocker["summary"] = "互证阻断{}项{}".format(count, "；{}".format(" / ".join(labels)) if labels else "")
    row["cross_evidence_blocker"] = blocker


def refresh_daily_plan_row_evidence(row, evidence_external_notes, evidence_memory_context, evidence_activity_context, evidence_research_context):
    # type: (Dict[str, Any], Any, Any, Any, Any) -> None
    row["decision_evidence"] = build_decision_evidence(
        row,
        external_notes=evidence_external_notes,
        memory_context=evidence_memory_context,
        activity_context=evidence_activity_context,
        research_context=evidence_research_context,
    )
    normalize_daily_plan_current_activity_blocker(row, evidence_activity_context)
    adaptive_queue = row["decision_evidence"].get("adaptive_review_queue") if isinstance(row["decision_evidence"], dict) else []
    row["adaptive_review_queue"] = adaptive_queue if isinstance(adaptive_queue, list) else []
    row["adaptive_review_summary"] = row["decision_evidence"].get("adaptive_review_summary") if isinstance(row["decision_evidence"], dict) else ""
    row["activity_review"] = build_daily_plan_activity_review(row, evidence_activity_context)


def daily_plan_sellable_position(position, available_position, available_position_known):
    # type: (Any, Any, Any) -> int
    if not available_position_known:
        return 0
    current_shares = int(normalize_number_or_zero(position))
    raw_available = int(normalize_number_or_zero(available_position))
    if current_shares <= 0 or raw_available <= 0:
        return 0
    return min(current_shares, raw_available)


def enrich_daily_plan_trade_sizes(row):
    # type: (Dict[str, Any]) -> None
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    current_shares = int(normalize_number_or_zero(row.get("position")))
    buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
    buy_shares = int(
        normalize_number_or_zero(
            suggestion.get("allocated_additional_shares")
            if suggestion.get("allocated_additional_shares") is not None
            else suggestion.get("additional_shares")
        )
    )
    if buy_price <= 0 or buy_shares <= 0:
        buy_shares = 0
    suggestion["buy_shares"] = buy_shares
    suggestion["planned_buy_value"] = round(buy_price * buy_shares, 2) if buy_price > 0 and buy_shares > 0 else 0.0

    sell_price = normalize_number_or_zero(suggestion.get("planned_sell_price"))
    available_known = bool(row.get("available_position_known"))
    raw_available = int(normalize_number_or_zero(row.get("available_position"))) if available_known else 0
    sellable_shares = daily_plan_sellable_position(current_shares, raw_available, available_known)
    row["sellable_position"] = sellable_shares
    row["locked_position"] = max(0, current_shares - sellable_shares) if available_known else 0
    sell_shares = sellable_shares if sell_price > 0 else 0
    suggestion["available_position_known"] = available_known
    suggestion["available_position"] = raw_available if available_known else None
    suggestion["sellable_shares"] = sellable_shares
    if sell_price > 0:
        sell_reason = str(suggestion.get("sell_reason") or "").strip()
        suffix = ""
        if not available_known:
            suffix = "未读取到可卖数量，止盈观察不填股数。"
        elif raw_available <= 0:
            suffix = "当前可卖数量为 0，止盈观察不填股数。"
        elif sell_shares < current_shares:
            suffix = "止盈观察股数按可卖数量 {} 股，不按总持仓 {} 股。".format(sell_shares, current_shares)
        if suffix:
            suggestion["sell_reason"] = "{} {}".format(sell_reason, suffix).strip()
    suggestion["sell_shares"] = sell_shares
    suggestion["planned_sell_value"] = round(sell_price * sell_shares, 2) if sell_price > 0 and sell_shares > 0 else 0.0

    risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price"))
    risk_shares = sellable_shares if risk_price > 0 else 0
    if risk_price > 0:
        risk_reason = str(suggestion.get("risk_reason") or "").strip()
        suffix = ""
        if not available_known:
            suffix = "未读取到可卖数量，风控观察不填股数。"
        elif raw_available <= 0:
            suffix = "当前可卖数量为 0，风控观察不填股数。"
        elif risk_shares < current_shares:
            suffix = "风控观察股数按可卖数量 {} 股，不按总持仓 {} 股。".format(risk_shares, current_shares)
        if suffix:
            suggestion["risk_reason"] = "{} {}".format(risk_reason, suffix).strip()
    suggestion["risk_shares"] = risk_shares
    suggestion["planned_risk_value"] = round(risk_price * risk_shares, 2) if risk_price > 0 and risk_shares > 0 else 0.0


def attach_daily_plan_point_basis(row):
    # type: (Dict[str, Any]) -> None
    point_basis = build_daily_plan_point_basis(row)
    row["point_basis"] = point_basis
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    suggestion["point_basis"] = {
        "version": point_basis.get("version"),
        "summary": point_basis.get("summary"),
        "activity_status": point_basis.get("activity_status"),
        "evidence_point_adjustment": point_basis.get("evidence_point_adjustment"),
        "ai_required": True,
    }
    apply_point_basis_reason(suggestion, "buy", point_basis)
    apply_point_basis_reason(suggestion, "sell", point_basis)
    apply_point_basis_reason(suggestion, "risk", point_basis)
    row["suggestion"] = suggestion


def build_daily_plan_scenario_plan(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    point_basis = row.get("point_basis") if isinstance(row.get("point_basis"), dict) else {}
    evidence = row.get("decision_evidence") if isinstance(row.get("decision_evidence"), dict) else {}
    missing_cross = evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else []
    position = int(normalize_number_or_zero(row.get("position")))
    buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price") or row.get("planned_buy_price"))
    sell_price = normalize_number_or_zero(suggestion.get("planned_sell_price") or row.get("planned_sell_price"))
    risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price") or row.get("stop_loss"))
    buy_shares = int(normalize_number_or_zero(
        suggestion.get("buy_shares")
        or suggestion.get("allocated_additional_shares")
        or suggestion.get("additional_shares")
    ))
    sell_shares = int(normalize_number_or_zero(suggestion.get("sell_shares")))
    risk_shares = int(normalize_number_or_zero(suggestion.get("risk_shares")))
    scenarios = []
    primary_action = "wait_and_review"

    if buy_price > 0 and bool(row.get("plan_core")):
        primary_action = "core_buy_observation" if buy_shares > 0 else primary_action
        scenarios.append(build_daily_plan_scenario(
            row,
            "buy",
            "pullback_buy_or_replenish",
            "回落买入/补仓观察",
            "buy_or_replenish",
            buy_price,
            buy_shares,
            "价格接近或低于买入观察价 {:.3f}；参考股数 {}，实际只能人工复核。".format(buy_price, buy_shares),
            "只做人工复核：确认是否允许小额新买/补仓观察；不自动执行。",
            "触发后价格重新站回观察价上方，且行业/新闻/公司事件未推翻盘前依据。",
            "触发后继续跌破风控线，或量价/行业/新闻证据恶化。",
        ))

    if position > 0 and sell_price > 0:
        if primary_action == "wait_and_review":
            primary_action = "position_profit_take_or_t"
        scenarios.append(build_daily_plan_scenario(
            row,
            "sell",
            "strength_profit_take_or_t",
            "上冲止盈/做T观察",
            "profit_take_or_t",
            sell_price,
            sell_shares,
            "价格接近或突破上行卖出观察价 {:.3f}；今日可卖参考 {}。".format(sell_price, sell_shares),
            "只做人工复核：确认是否对今日可卖部分做止盈/降仓/做T观察；不自动执行。",
            "触发后冲高回落，止盈/做T观察保护收益或改善仓位弹性。",
            "触发后继续趋势上行且明显跑输持有方案，复核是否过早处理。",
        ))

    if position > 0 and risk_price > 0:
        if primary_action == "wait_and_review":
            primary_action = "risk_control_watch"
        scenarios.append(build_daily_plan_scenario(
            row,
            "risk",
            "risk_break",
            "跌破风控观察",
            "risk_control",
            risk_price,
            risk_shares,
            "价格跌破或连续弱于下行风控观察价 {:.3f}；今日可卖参考 {}。".format(risk_price, risk_shares),
            "只做人工复核：先确认行业/新闻/业绩是否出现负反馈，再判断是否需要风险降档观察。",
            "风控观察后继续下行或负面证据被确认，说明风险线有效。",
            "快速收复风控价且负面证据未确认，记录为假跌破并复核风控敏感度。",
        ))

    if not scenarios:
        scenarios.append(build_daily_plan_scenario(
            row,
            "wait",
            "no_action_wait",
            "无触发等待",
            "wait",
            0.0,
            0,
            "价格未触及买入、上行卖出或下行风控观察线。",
            "只观察；等待盘面、行业、新闻或公司事件给出更清晰证据。",
            "等待避免了低质量动作，纪律有效。",
            "等待错过高质量机会，复核候选筛选和买入观察价是否过窄。",
        ))

    return {
        "scenario_contract_version": SCENARIO_CONTRACT_VERSION,
        "manual_only": True,
        "broker_action_allowed": False,
        "code": row.get("code") or "",
        "name": row.get("name") or row.get("code") or "",
        "primary_action": primary_action,
        "scenario_count": len(scenarios),
        "postmarket_review_required": True,
        "official_learning_requires_ai": True,
        "scenario_review_policy": (
            "盘前情景只用于人工复核和盘后学习；缺少同日或日期匹配的只读委托/成交证据时，"
            "相关操作只能标注为推断或未验证。"
        ),
        "levels": {
            "latest_price": normalize_number_or_zero(row.get("latest_price")) or None,
            "buy_observation_price": buy_price or None,
            "profit_take_price": sell_price or None,
            "risk_price": risk_price or None,
            "reference_buy_shares": buy_shares,
            "sellable_profit_take_shares": sell_shares,
            "sellable_risk_shares": risk_shares,
        },
        "scenarios": scenarios,
        "missing_cross_checks": [str(item) for item in missing_cross[:6]],
        "ai_questions": [
            "今天更适合补仓、做T/止盈、风险降档，还是等待？",
            "触发价是否被历史盘面、行业/大盘、国际/新闻、公司事件、活动证据和复盘记忆共同支持？",
            "盘后应把成功、失败、部分成功或未验证结果如何写回学习样本？",
        ],
    }


def build_daily_plan_scenario(row, side, key, label, action_type, level, shares, trigger, manual_action, success_review, failure_review):
    # type: (Dict[str, Any], str, str, str, str, float, int, str, str, str, str) -> Dict[str, Any]
    side_basis = scenario_side_basis(row, side)
    return {
        "key": key,
        "label": label,
        "action_type": action_type,
        "level": level or None,
        "shares": int(normalize_number_or_zero(shares)),
        "trigger": trigger,
        "manual_review_action": manual_action,
        "success_review": success_review,
        "failure_review": failure_review,
        "manual_only": True,
        "broker_action_allowed": False,
        "prerequisites": scenario_prerequisites(row, side, side_basis),
        "invalid_if": scenario_invalid_if(row, side, side_basis),
        "postmarket_evidence_checks": scenario_postmarket_checks(side, side_basis),
        "point_basis_ref": scenario_point_basis_ref(row, side, side_basis),
        "outcome_branch_version": SCENARIO_OUTCOME_BRANCH_VERSION,
        "outcome_branches": build_scenario_outcome_branches(action_type),
        "review_outcome_template": {
            "triggered": None,
            "trigger_time": "",
            "intraday_price_path": "",
            "activity_evidence_status": "",
            "sector_market_confirmation": "",
            "news_company_confirmation": "",
            "outcome_branch": "",
            "outcome": "",
            "lesson": "",
            "next_weight_adjustment": "",
        },
        "learning_rule": "盘后只能由 AI 复盘通过的正式样本影响下一次排名权重；本情景不是交易指令。",
    }


def scenario_side_basis(row, side):
    # type: (Dict[str, Any], str) -> Dict[str, Any]
    point_basis = row.get("point_basis") if isinstance(row.get("point_basis"), dict) else {}
    return point_basis.get(side) if isinstance(point_basis.get(side), dict) else {}


def scenario_prerequisites(row, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> List[str]
    values = list(side_basis.get("prerequisites") if isinstance(side_basis.get("prerequisites"), list) else [])
    if side == "buy":
        values.extend([
            "仍属于推荐持仓席位，且买入分配未被权限、现金或证据缺口屏蔽。",
            "买入价和参考股数必须经历史盘面、行业/大盘、新闻/国际、公司事件和活动证据交叉复核。",
        ])
    elif side == "sell":
        values.extend([
            "必须有真实持仓和今日可卖数量；T+1/冻结数量不能计入可观察卖出股数。",
            "止盈/做T需要同时复核趋势强度、行业同步性和是否过早处理。",
        ])
    elif side == "risk":
        values.extend([
            "必须有真实持仓；风险观察先区分技术假跌破与证据恶化。",
            "下行风控需要同时复核成本、波动、行业/新闻/公司负反馈。",
        ])
    else:
        values.extend([
            "未触及观察线或证据不足时保持等待，不因观察池存在而扩大仓位。",
            "新证据只能作为人工复核输入，不能自动执行。",
        ])
    values.append("关键证据缺口必须保留给 AI/人工复核，不能被本地公式自动视为通过。")
    return unique_texts(values)[:8]


def scenario_invalid_if(row, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> List[str]
    values = list(side_basis.get("invalid_if") if isinstance(side_basis.get("invalid_if"), list) else [])
    if side == "buy":
        values.extend([
            "触发买入观察后继续跌破风控价且不能快速收复。",
            "行业/大盘、新闻或公司事件与买入理由相反。",
        ])
    elif side == "sell":
        values.extend([
            "突破后趋势和行业/公司证据继续增强，原止盈距离明显过窄。",
            "今日可卖数量不足或与计划不匹配。",
        ])
    elif side == "risk":
        values.extend([
            "跌破后快速收复且负面证据未确认。",
            "风险触发只来自默认比例，缺少行业/新闻/公司负反馈互证。",
        ])
    else:
        values.extend([
            "盘中出现强互证机会但等待规则没有识别原因。",
            "等待导致错过高质量样本且盘后复盘无法解释。",
        ])
    values.extend([
        "只读委托/成交或持仓快照与计划数量冲突。",
        "盘后 AI 学习样本显示同类情景连续失败且尚未重新校准。",
    ])
    return unique_texts(values)[:8]


def scenario_postmarket_checks(side, side_basis):
    # type: (str, Dict[str, Any]) -> List[str]
    focus = side_basis.get("postmarket_review_focus_items") if isinstance(side_basis.get("postmarket_review_focus_items"), list) else []
    values = list(focus)
    values.extend([
        "是否实际触发观察价、触发时间和触发后高低点。",
        "收盘价相对买入/止盈/风控线的位置。",
        "成交量、分时强弱和行业/大盘同步性。",
        "国际信息、新闻和公司事件是否验证或推翻盘前依据。",
        "只读委托/成交快照或同日归档是否支持当天操作过程；缺失时必须标记为证据缺口。",
        "真实持仓、今日可卖数量、可用资金是否与计划股数匹配。",
    ])
    if side == "buy":
        values.append("触发后是否重新站回买入观察价，或跌破风控形成买点失败。")
    elif side == "sell":
        values.append("触发后是否冲高回落并保护收益，或明显跑输继续持有方案。")
    elif side == "risk":
        values.append("跌破后是否继续下行或快速收复形成假跌破。")
    else:
        values.append("等待是否避免低质量动作，或错过高质量机会。")
    return unique_texts(values)[:10]


def scenario_point_basis_ref(row, side, side_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> Dict[str, Any]
    point_basis = row.get("point_basis") if isinstance(row.get("point_basis"), dict) else {}
    return {
        "side": side,
        "basis_label": side_basis.get("label") or "",
        "basis_status": side_basis.get("status") or "",
        "basis_level": side_basis.get("level"),
        "basis_shares": int(normalize_number_or_zero(side_basis.get("shares"))),
        "basis_reason": compact_point_basis_text(side_basis.get("local_formula_reason"), 120),
        "point_basis_summary": compact_point_basis_text(point_basis.get("summary"), 160),
        "activity_status": point_basis.get("activity_status") or "",
        "evidence_confidence": point_basis.get("evidence_confidence") or "",
        "evidence_point_adjustment": compact_point_evidence_adjustment(point_basis.get("evidence_point_adjustment")),
        "supported_checks": [str(item) for item in (point_basis.get("supported_checks") if isinstance(point_basis.get("supported_checks"), list) else [])[:3]],
        "risk_flags": [str(item) for item in (point_basis.get("risk_flags") if isinstance(point_basis.get("risk_flags"), list) else [])[:4]],
        "missing_cross_checks": [str(item) for item in (point_basis.get("missing_cross_checks") if isinstance(point_basis.get("missing_cross_checks"), list) else [])[:4]],
        "postmarket_review_focus_items": scenario_postmarket_checks(side, side_basis)[:3],
    }


def summarize_daily_plan_scenarios(rows):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    counts = {
        "scenario_plan_row_count": 0,
        "scenario_plan_total_count": 0,
        "scenario_buy_or_replenish_count": 0,
        "scenario_profit_take_or_t_count": 0,
        "scenario_risk_control_count": 0,
        "scenario_wait_count": 0,
        "scenario_contract_version": SCENARIO_CONTRACT_VERSION,
        "scenario_outcome_branch_version": SCENARIO_OUTCOME_BRANCH_VERSION,
    }
    for row in rows:
        plan = row.get("scenario_plan") if isinstance(row.get("scenario_plan"), dict) else {}
        scenarios = plan.get("scenarios") if isinstance(plan.get("scenarios"), list) else []
        if scenarios:
            counts["scenario_plan_row_count"] += 1
        counts["scenario_plan_total_count"] += len(scenarios)
        for scenario in scenarios:
            action = str((scenario or {}).get("action_type") or "wait")
            if action == "buy_or_replenish":
                counts["scenario_buy_or_replenish_count"] += 1
            elif action == "profit_take_or_t":
                counts["scenario_profit_take_or_t_count"] += 1
            elif action == "risk_control":
                counts["scenario_risk_control_count"] += 1
            else:
                counts["scenario_wait_count"] += 1
    return counts


def build_daily_plan_activity_review(row, activity_context):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    context = activity_context if isinstance(activity_context, dict) else {}
    code = normalize_code(row.get("code"))
    name = str(row.get("name") or code)
    matches = activity_matches_for_code(code, name, context)
    summary = activity_summary_for_code(code, context)
    status = activity_plan_status(matches, row, context)
    finding = activity_plan_finding(matches, row, context)
    fresh = activity_context_is_fresh(context)
    label = str(context.get("evidence_status_label") or context.get("evidence_status") or "委托/成交证据缺失").strip()
    message = str(context.get("evidence_status_message") or "").strip()
    snapshot_date = str(context.get("current_snapshot_date") or date_prefix_from_text(context.get("timestamp")) or "")
    impact = daily_plan_activity_decision_impact(status, matches, row, context)
    summary_lines = activity_summary_lines(summary) if summary else []
    return {
        "version": "2026-07-04-activity-review-v1",
        "status": status,
        "label": label,
        "message": message,
        "finding": finding,
        "decision_impact": impact,
        "matched": bool(matches),
        "fresh": bool(fresh),
        "context_available": bool(context.get("available")),
        "current_snapshot_available": bool(context.get("current_snapshot_available")),
        "snapshot_date": snapshot_date,
        "latest_archive_date": context.get("latest_archive_date") or "",
        "matches": [str(item) for item in matches[:4]],
        "summary_lines": [str(item) for item in summary_lines[:4]],
        "order_count": int(normalize_number_or_zero(summary.get("order_count"))) if summary else 0,
        "trade_count": int(normalize_number_or_zero(summary.get("trade_count"))) if summary else 0,
        "active_or_unfilled_order_count": int(normalize_number_or_zero(summary.get("active_or_unfilled_order_count"))) if summary else 0,
        "partial_order_count": int(normalize_number_or_zero(summary.get("partial_order_count"))) if summary else 0,
        "cancelled_order_count": int(normalize_number_or_zero(summary.get("cancelled_order_count"))) if summary else 0,
        "failed_order_count": int(normalize_number_or_zero(summary.get("failed_order_count"))) if summary else 0,
        "trade_volume_total": normalize_number_or_zero(summary.get("trade_volume_total")) if summary else 0,
        "latest_average_trade_price": normalize_number_or_zero(summary.get("latest_average_trade_price") or summary.get("average_trade_price")) if summary else 0,
        "historical_snapshot_count": int(normalize_number_or_zero(summary.get("historical_snapshot_count"))) if summary else 0,
        "manual_review_flags": summary.get("manual_review_flags") if summary and isinstance(summary.get("manual_review_flags"), list) else [],
        "ai_required": True,
        "manual_only": True,
    }


def daily_plan_activity_decision_impact(status, matches, row, activity_context):
    # type: (str, List[str], Dict[str, Any], Dict[str, Any]) -> str
    position = int(normalize_number_or_zero(row.get("position")))
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    buy_shares = int(normalize_number_or_zero(suggestion.get("buy_shares") or suggestion.get("allocated_additional_shares")))
    sell_shares = int(normalize_number_or_zero(suggestion.get("sell_shares")))
    risk_shares = int(normalize_number_or_zero(suggestion.get("risk_shares")))
    planned_quantity = buy_shares + sell_shares + risk_shares
    if status == "supported":
        return "今日只读委托/成交命中该标的；可作为当前持仓、买入、止盈或风控数量的交叉验证，但仍需盘前 AI 复核。"
    if status == "conflict":
        return "委托/成交活动与当前计划存在冲突；该行应降级为人工/AI 复核，不应直接采用点位或股数。"
    if status == "needs_ai_review":
        if matches:
            return "命中该标的委托/成交活动，但不是今日强证据或计划数量仍需解释；必须交给盘前 AI/人工复核。"
        if planned_quantity > 0 or position > 0:
            return "当前有持仓或计划数量，但缺少该标的今日委托/成交匹配；只能作为价格/仓位草案，不能当成执行过程已确认。"
        return "存在活动上下文但当前行没有明确仓位动作；保留为观察背景。"
    if activity_context.get("available"):
        return "已读取活动快照但未命中该标的；历史委托/成交不能支持该行当前计划。"
    return "缺少历史委托、委托状态和成交记录快照；该行的买入/止盈/风控依据必须标记为证据缺口。"


def compact_daily_plan_activity_review_for_context(activity_review):
    # type: (Any) -> Dict[str, Any]
    data = activity_review if isinstance(activity_review, dict) else {}
    return {
        "status": data.get("status") or "",
        "label": data.get("label") or "",
        "finding": data.get("finding") or "",
        "decision_impact": data.get("decision_impact") or "",
        "matched": bool(data.get("matched")),
        "fresh": bool(data.get("fresh")),
        "order_count": int(normalize_number_or_zero(data.get("order_count"))),
        "trade_count": int(normalize_number_or_zero(data.get("trade_count"))),
        "active_or_unfilled_order_count": int(normalize_number_or_zero(data.get("active_or_unfilled_order_count"))),
        "cancelled_order_count": int(normalize_number_or_zero(data.get("cancelled_order_count"))),
        "failed_order_count": int(normalize_number_or_zero(data.get("failed_order_count"))),
        "historical_snapshot_count": int(normalize_number_or_zero(data.get("historical_snapshot_count"))),
        "matches": [str(item) for item in (data.get("matches") or [])[:2]] if isinstance(data.get("matches"), list) else [],
    }


def build_daily_plan_point_basis(row):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    evidence = row.get("decision_evidence") if isinstance(row.get("decision_evidence"), dict) else {}
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    status_counts = count_cross_evidence_statuses(checks)
    missing_cross = evidence.get("missing_cross_checks") if isinstance(evidence.get("missing_cross_checks"), list) else []
    missing_inputs = evidence.get("missing_inputs") if isinstance(evidence.get("missing_inputs"), list) else []
    adaptive_queue = evidence.get("adaptive_review_queue") if isinstance(evidence.get("adaptive_review_queue"), list) else []
    activity_status = "委托/成交已进入依据" if evidence.get("activity_context_available") else "委托/成交证据缺口"
    summary = (
        "点位依据 {score:.1f}/{confidence}；互证 {supported}，冲突 {conflict}，待审 {review}，缺失 {missing}；{activity}。"
    ).format(
        score=normalize_number_or_zero(evidence.get("score")),
        confidence=evidence.get("confidence") or "low",
        supported=int(status_counts.get("supported") or 0),
        conflict=int(status_counts.get("conflict") or 0),
        review=int(status_counts.get("needs_ai_review") or 0),
        missing=int(status_counts.get("missing") or 0),
        activity=activity_status,
    )
    priority_model = compact_point_basis_priority_model(evidence.get("priority_model"))
    shared = {
        "version": POINT_BASIS_VERSION,
        "summary": summary,
        "policy": "点位只是人工观察线；正式盘前计划必须由冻结持仓计划和 AI 复核确认，不是交易指令。",
        "evidence_score": normalize_number_or_zero(evidence.get("score")),
        "evidence_confidence": evidence.get("confidence") or "low",
        "evidence_point_adjustment": compact_point_evidence_adjustment(
            suggestion.get("evidence_point_adjustment") if isinstance(suggestion.get("evidence_point_adjustment"), dict) else {}
        ),
        "priority_model": priority_model,
        "cross_status_counts": status_counts,
        "supported_checks": compact_cross_evidence_for_point_basis(checks, ("supported",), 3),
        "risk_flags": compact_cross_evidence_for_point_basis(checks, ("conflict", "needs_ai_review", "missing"), 5),
        "missing_cross_checks": [str(item) for item in missing_cross[:6]],
        "missing_inputs": [str(item) for item in missing_inputs[:6]],
        "adaptive_review_version": evidence.get("adaptive_review_version") or "",
        "adaptive_review_summary": evidence.get("adaptive_review_summary") or "",
        "adaptive_review_queue": compact_adaptive_review_queue_for_point_basis(adaptive_queue, 5),
        "activity_status": activity_status,
        "ai_review_questions": (evidence.get("ai_review_questions") or [])[:6],
        "extra_context_check_required": True,
        "manual_only": True,
    }
    shared["buy"] = build_point_basis_side(
        "buy",
        row,
        suggestion,
        normalize_number_or_zero(suggestion.get("planned_buy_price")),
        int(normalize_number_or_zero(suggestion.get("buy_shares"))),
        suggestion.get("buy_reason") or "",
    )
    shared["sell"] = build_point_basis_side(
        "sell",
        row,
        suggestion,
        normalize_number_or_zero(suggestion.get("planned_sell_price")),
        int(normalize_number_or_zero(suggestion.get("sell_shares"))),
        suggestion.get("sell_reason") or "",
    )
    shared["risk"] = build_point_basis_side(
        "risk",
        row,
        suggestion,
        normalize_number_or_zero(suggestion.get("planned_risk_price")),
        int(normalize_number_or_zero(suggestion.get("risk_shares"))),
        suggestion.get("risk_reason") or "",
    )
    return shared


def build_point_basis_side(side, row, suggestion, level, shares, local_reason):
    # type: (str, Dict[str, Any], Dict[str, Any], float, int, str) -> Dict[str, Any]
    labels = {
        "buy": "买入观察",
        "sell": "止盈/做T观察",
        "risk": "风控/止损观察",
    }
    if side == "buy":
        active = level > 0 and shares > 0 and bool(row.get("plan_core")) and bool(row.get("buy_allocation_eligible"))
        prerequisites = [
            "推荐持仓席位",
            "当日研究候选信号",
            "真实可用资金/风险预算",
            "历史盘面与行业/新闻/公司事件互证",
        ]
    elif side == "sell":
        active = level > 0 and shares > 0 and int(normalize_number_or_zero(row.get("position"))) > 0
        prerequisites = [
            "真实持仓",
            "可卖数量",
            "目标价/成本与当前价格位置",
            "行业/新闻/公司事件未推翻止盈逻辑",
        ]
    else:
        active = level > 0 and shares > 0 and int(normalize_number_or_zero(row.get("position"))) > 0
        prerequisites = [
            "真实持仓",
            "可卖数量",
            "成本/止损/波动风险",
            "行业/新闻/公司事件是否出现负反馈",
        ]
    if not active and level > 0:
        status = "price_only_review"
    elif active:
        status = "active_review"
    else:
        status = "not_applicable"
    return {
        "label": labels.get(side, side),
        "status": status,
        "level": level or None,
        "shares": shares,
        "local_formula_reason": str(local_reason or ""),
        "prerequisites": prerequisites,
        "must_cross_check": [
            "历史盘面",
            "行业/大盘",
            "国际/新闻",
            "公司业绩/公告",
            "历史决策/委托成交",
        ],
        "invalid_if": point_basis_invalid_conditions(side),
        "postmarket_review_focus": point_basis_postmarket_focus(side),
        "postmarket_review_focus_items": point_basis_postmarket_focus_items(side),
        "manual_only": True,
        "ai_required": True,
    }


def point_basis_invalid_conditions(side):
    # type: (str) -> List[str]
    if side == "buy":
        return [
            "跌破风控价后不能快速收复",
            "行业/大盘同步走弱且公司或新闻证据不能解释",
            "委托/成交活动显示执行过程异常或证据缺失未被复核",
        ]
    if side == "sell":
        return [
            "突破后继续放量上行且行业/公司证据继续增强",
            "可卖数量为 0 或委托状态显示不可执行",
            "止盈理由只来自价格公式而缺少互证",
        ]
    return [
        "跌破后快速收复且负面证据未确认",
        "风险价只来自默认比例而缺少行业/新闻/公司负反馈",
        "可卖数量或委托状态证据缺失",
    ]


def point_basis_postmarket_focus(side):
    # type: (str) -> str
    if side == "buy":
        return "复盘买点触发后是否收复、是否继续跌破风控、是否被行业/新闻/公司证据验证。"
    if side == "sell":
        return "复盘止盈/做T触发后是否保护收益、是否过早处理、是否需要调整止盈距离。"
    return "复盘风控触发后是否避免继续下行、是否是假跌破、是否需要调整风控敏感度。"


def point_basis_postmarket_focus_items(side):
    # type: (str) -> List[str]
    if side == "buy":
        return [
            "Did the buy observation level trigger and recover?",
            "Did the price later break or respect the risk line?",
            "Did sector, news, company-event, and activity evidence validate the buy setup?",
        ]
    if side == "sell":
        return [
            "Did the profit-taking or T observation protect gains?",
            "Was the sell observation early, late, or properly paced?",
            "Did sector, news, company-event, and activity evidence support changing the profit distance?",
        ]
    return [
        "Did the risk line avoid further downside or mark a false break?",
        "Was the risk trigger explained by sector, news, company-event, or activity evidence?",
        "Should the next plan tighten or loosen risk sensitivity?",
    ]


def count_cross_evidence_statuses(checks):
    # type: (List[Dict[str, Any]]) -> Dict[str, int]
    result = {"supported": 0, "conflict": 0, "needs_ai_review": 0, "missing": 0}
    for item in checks or []:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "missing")
        result[status] = int(result.get(status) or 0) + 1
    return result


def compact_cross_evidence_for_point_basis(checks, statuses, limit):
    # type: (List[Dict[str, Any]], Tuple[str, ...], int) -> List[str]
    result = []
    status_set = set(statuses or [])
    for item in checks or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("status") or "missing") not in status_set:
            continue
        label = str(item.get("label") or item.get("key") or "交叉验证")
        finding = str(item.get("finding") or "")
        result.append("{}：{}".format(label, compact_point_basis_text(finding, 80) if finding else item.get("status")))
        if len(result) >= limit:
            break
    return result


def compact_adaptive_review_queue_for_point_basis(queue, limit):
    # type: (Any, int) -> List[Dict[str, Any]]
    result = []
    values = queue if isinstance(queue, list) else []
    for item in values:
        if not isinstance(item, dict):
            continue
        result.append({
            "key": item.get("key") or "",
            "priority": item.get("priority") or 0,
            "category": item.get("category") or "",
            "title": compact_point_basis_text(item.get("title"), 40),
            "why": compact_point_basis_text(item.get("why"), 80),
            "ai_question": compact_point_basis_text(item.get("ai_question"), 80),
        })
        if len(result) >= limit:
            break
    return result


def compact_point_evidence_adjustment(adjustment):
    # type: (Any) -> Dict[str, Any]
    adjustment = adjustment if isinstance(adjustment, dict) else {}
    return {
        "version": adjustment.get("version") or POINT_EVIDENCE_ADJUSTMENT_VERSION,
        "applied": bool(adjustment.get("applied")),
        "applied_actions": [
            str(item)
            for item in (adjustment.get("applied_actions") if isinstance(adjustment.get("applied_actions"), list) else [])[:6]
        ],
        "evidence_score": normalize_number_or_zero(adjustment.get("evidence_score")),
        "evidence_confidence": adjustment.get("evidence_confidence") or "",
        "buy_size_multiplier": normalize_number_or_zero(adjustment.get("buy_size_multiplier")),
        "buy_extra_pullback_pct": normalize_number_or_zero(adjustment.get("buy_extra_pullback_pct")),
        "sell_cap_above_price_pct": normalize_number_or_zero(adjustment.get("sell_cap_above_price_pct")),
        "risk_tighten_below_price_pct": normalize_number_or_zero(adjustment.get("risk_tighten_below_price_pct")),
        "evidence_gaps": [
            str(item)
            for item in (adjustment.get("evidence_gaps") if isinstance(adjustment.get("evidence_gaps"), list) else [])[:6]
        ],
        "reason_summary": compact_point_basis_text(adjustment.get("reason_summary"), 160),
        "manual_only": True,
        "broker_instruction": False,
    }


def compact_point_basis_text(value, limit):
    # type: (Any, int) -> str
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def compact_point_basis_priority_model(priority_model):
    # type: (Any) -> List[Dict[str, Any]]
    result = []
    values = priority_model if isinstance(priority_model, list) else []
    for index, item in enumerate(values[:6]):
        if not isinstance(item, dict):
            continue
        result.append({
            "priority": item.get("priority") or index + 1,
            "key": item.get("key") or "",
            "label": item.get("label") or "",
            "weight": item.get("weight") or 0,
            "role": item.get("role") or "",
        })
    return result


def apply_point_basis_reason(suggestion, side, point_basis):
    # type: (Dict[str, Any], str, Dict[str, Any]) -> None
    side_basis = point_basis.get(side) if isinstance(point_basis.get(side), dict) else {}
    reason_key = "{}_reason".format(side if side != "sell" else "sell")
    if side == "risk":
        reason_key = "risk_reason"
    reason = str(suggestion.get(reason_key) or "").strip()
    if not reason:
        return
    addition = "多因素点位依据：{}；{}；AI 复核前只作人工观察。".format(
        point_basis.get("summary") or "待复核",
        side_basis.get("status") or "not_applicable",
    )
    if addition not in reason:
        suggestion[reason_key] = "{} {}".format(reason, addition).strip()


def apply_allocated_buy_to_position_advice(row, allocated, limited):
    # type: (Dict[str, Any], int, bool) -> None
    advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
    if not advice:
        return
    raw_additional = int(normalize_number_or_zero(advice.get("additional_shares")))
    advice["raw_additional_shares"] = raw_additional
    advice["additional_shares"] = int(allocated)
    advice["cash_allocation_limited"] = bool(limited and int(allocated) < raw_additional)
    advice["position_reference"] = build_position_reference_text(
        current_shares=int(normalize_number_or_zero(advice.get("current_shares"))),
        additional_shares=int(allocated),
        total_share_cap=int(normalize_number_or_zero(advice.get("total_share_cap"))),
        price=normalize_number_or_zero(row.get("latest_price")),
    )
    if advice["cash_allocation_limited"]:
        advice["message"] = "{}；全表持仓计划已按真实可用资金缩减。".format(str(advice.get("message") or "").rstrip("。；"))


def round_down_plan_shares(shares, lot):
    # type: (float, int) -> int
    lot = max(1, int(lot or 100))
    if shares <= 0:
        return 0
    return int(int(shares) // lot * lot)


def annotate_plan_side_with_position(side, plan, position, cost_price):
    # type: (str, Dict[str, Any], int, float) -> Dict[str, Any]
    result = dict(plan)
    position = int(normalize_number_or_zero(position))
    cost_price = normalize_number_or_zero(cost_price)
    holding_text = "{} 股".format(position) if position > 0 else "无持仓"
    if cost_price > 0 and position > 0:
        holding_text = "{}，成本 {:.3f}".format(holding_text, cost_price)

    if side == "buy":
        if result.get("status") == "unset" and position > 0:
            result.update({"status": "holding", "label": "持仓中", "message": "已扫描到{}；买入观察仅用于补仓。".format(holding_text)})
        elif position > 0:
            result["message"] = "{}；已扫描到{}。".format(result.get("message") or "", holding_text)
        return result

    if side == "risk":
        if position <= 0:
            if result.get("status") == "unset":
                result.update({"status": "no_position", "label": "无持仓", "message": "未扫描到持仓，暂不需要风控线。"})
            else:
                result.update({"status": "no_position", "label": "无持仓", "message": "未扫描到持仓；风控线仅作风险跟踪。"})
            return result
        if result.get("status") == "unset":
            result.update({"status": "holding", "label": "待设风控", "message": "已扫描到{}，建议补充下行风控线。".format(holding_text)})
        else:
            result["message"] = "{}；已扫描到{}。".format(result.get("message") or "", holding_text)
        return result

    if position <= 0:
        if result.get("status") == "unset":
            result.update({"status": "no_position", "label": "无持仓", "message": "未扫描到持仓，暂不需要止盈观察。"})
        else:
            result.update({"status": "no_position", "label": "无持仓", "message": "未扫描到持仓；止盈观察仅作目标跟踪。"})
        return result

    if result.get("status") == "unset":
        result.update({"status": "holding", "label": "待设止盈", "message": "已扫描到{}，建议补充止盈/目标观察价。".format(holding_text)})
    else:
        result["message"] = "{}；已扫描到{}。".format(result.get("message") or "", holding_text)
    return result


def build_daily_plan_position_context(stock, price, profile, holding=None, available_cash=None):
    # type: (Dict[str, Any], float, Dict[str, Any], Any, Any) -> Dict[str, Any]
    holding_source = "snapshot" if holding else "watchlist"
    available_position_known = holding is not None
    available_position = int(normalize_number_or_zero(holding.get("available_position"))) if holding else 0
    if not is_valid_price(price):
        sellable_position = daily_plan_sellable_position(
            stock.get("position"),
            available_position,
            available_position_known,
        )
        return {
            "available": False,
            "holding_source": holding_source,
            "current_shares": int(normalize_number_or_zero(stock.get("position"))),
            "available_position": available_position,
            "available_position_known": available_position_known,
            "sellable_position": sellable_position,
            "locked_position": max(0, int(normalize_number_or_zero(stock.get("position"))) - sellable_position) if available_position_known else 0,
            "message": "等待 QMT 快照或实时行情后再计算仓位参考。",
            "position_reference": "等待报价",
        }

    advice = build_position_advice(stock, float(price), profile, available_cash=available_cash)
    current_shares = int(normalize_number_or_zero(advice.get("current_shares")))
    additional_shares = int(normalize_number_or_zero(advice.get("additional_shares")))
    total_share_cap = int(normalize_number_or_zero(advice.get("total_share_cap")))
    price_value = normalize_number_or_zero(advice.get("price"))
    sellable_position = daily_plan_sellable_position(
        current_shares,
        available_position,
        available_position_known,
    )
    return {
        "available": True,
        "holding_source": holding_source,
        "price_zone": advice.get("price_zone"),
        "stop_price": advice.get("stop_price"),
        "stop_source": advice.get("stop_source"),
        "target_price": advice.get("target_price"),
        "current_shares": current_shares,
        "available_position": sellable_position if available_position_known else available_position,
        "available_position_known": available_position_known,
        "sellable_position": sellable_position,
        "locked_position": max(0, current_shares - sellable_position) if available_position_known else 0,
        "current_value": advice.get("current_value"),
        "additional_shares": additional_shares,
        "total_share_cap": total_share_cap,
        "position_pct": advice.get("position_pct"),
        "cap_pct": advice.get("cap_pct"),
        "risk_budget": advice.get("risk_budget"),
        "max_position_value": advice.get("max_position_value"),
        "available_cash": advice.get("available_cash"),
        "shares_by_cash": advice.get("shares_by_cash"),
        "cash_limited": advice.get("cash_limited"),
        "cash_note": advice.get("cash_note"),
        "reward_to_risk": advice.get("reward_to_risk"),
        "risk_note": advice.get("risk_note"),
        "message": build_position_message(advice),
        "position_reference": build_position_reference_text(
            current_shares=current_shares,
            additional_shares=additional_shares,
            total_share_cap=total_share_cap,
            price=price_value,
        ),
    }


def build_daily_plan_suggestion(stock, price, profile, available_cash=None):
    # type: (Dict[str, Any], float, Dict[str, Any], Any) -> Dict[str, Any]
    if price <= 0:
        return {
            "status": "wait_quote",
            "planned_buy_price": 0,
            "planned_sell_price": 0,
            "planned_risk_price": 0,
            "message": "等待 QMT 快照或实时行情后再生成扫描建议。",
            "buy_reason": "",
            "sell_reason": "",
            "risk_reason": "",
            "additional_shares": 0,
            "available_cash": available_cash,
        }

    cost_price = normalize_number_or_zero(stock.get("cost_price"))
    stop_loss = normalize_number_or_zero(stock.get("stop_loss"))
    target_price = normalize_number_or_zero(stock.get("target_price"))
    position = int(normalize_number_or_zero(stock.get("position")))
    default_stop_pct = normalize_number_or_zero(profile.get("default_stop_loss_pct")) or 5.0
    stop_price = stop_loss if stop_loss > 0 else price * (1.0 - default_stop_pct / 100.0)
    advice = build_position_advice(stock, float(price), profile, available_cash=available_cash)
    additional_shares = int(normalize_number_or_zero(advice.get("additional_shares")))

    buy_price = 0.0
    buy_reason = ""
    if additional_shares <= 0:
        buy_reason = advice.get("cash_note") or advice.get("risk_note") or "按真实持仓、可用资金和风险预算，暂不新增买入观察。"
    elif stop_price > 0 and price <= stop_price:
        buy_reason = "当前价已到/低于风险线，扫描建议不新增买入。"
    else:
        pullback_price = price * 0.99
        if cost_price > 0:
            pullback_price = min(pullback_price, cost_price * 1.005)
            buy_reason = "按当前价回落约 1% 并参考成本线生成。"
        else:
            buy_reason = "按当前价回落约 1% 生成，需人工复核。"
        if stop_price > 0:
            pullback_price = max(pullback_price, stop_price * 1.01)
        if pullback_price > 0 and pullback_price < price * 1.001:
            buy_price = round_observation_price(pullback_price)

    sell_price = 0.0
    sell_reason = ""
    if target_price > 0:
        sell_price = round_observation_price(max(target_price, price * 1.003))
        sell_reason = "优先使用目标价作为止盈/目标观察。"
    elif position > 0 and cost_price > 0:
        sell_price = round_observation_price(max(price * 1.02, cost_price * 1.03))
        sell_reason = "无目标价时，按持仓成本和当前价生成保护性止盈观察建议。"
    elif position > 0:
        sell_price = round_observation_price(price * 1.02)
        sell_reason = "有持仓但缺少目标/成本，按当前价上方约 2% 生成止盈观察建议。"
    else:
        sell_reason = "当前无持仓且未设置目标价，暂不生成止盈观察建议。"

    risk_price = 0.0
    risk_reason = ""
    if position > 0:
        if stop_loss > 0:
            risk_price = round_observation_price(stop_loss)
            risk_reason = "使用已保存止损线作为下行风控观察。"
        else:
            risk_price = round_observation_price(stop_price)
            risk_reason = "未设置止损线时，按当前价下方默认止损比例生成风控观察。"
    else:
        risk_reason = "当前无持仓，暂不生成风控观察。"

    return {
        "status": "draft",
        "planned_buy_price": buy_price,
        "planned_sell_price": sell_price,
        "planned_risk_price": risk_price,
        "message": "本地扫描建议，只作盘中触发对照和人工复核。",
        "buy_reason": buy_reason,
        "sell_reason": sell_reason,
        "risk_reason": risk_reason,
        "additional_shares": additional_shares,
        "available_cash": advice.get("available_cash"),
    }


def apply_daily_plan_evidence_adjustment(row, profile):
    # type: (Dict[str, Any], Dict[str, Any]) -> None
    """Apply evidence quality to draft manual observation levels.

    This changes only local manual-reference scan fields. It does not create,
    stage, or imply broker execution.
    """
    evidence = row.get("decision_evidence") if isinstance(row.get("decision_evidence"), dict) else {}
    suggestion = row.get("suggestion") if isinstance(row.get("suggestion"), dict) else {}
    if not evidence or not suggestion:
        return

    adjustment = build_point_evidence_adjustment(row, evidence, profile)
    suggestion["evidence_point_adjustment"] = adjustment
    row["evidence_point_adjustment"] = adjustment

    if not adjustment.get("applies"):
        row["suggestion"] = suggestion
        return

    original_buy_shares = int(normalize_number_or_zero(suggestion.get("additional_shares")))
    original_buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
    original_sell_price = normalize_number_or_zero(suggestion.get("planned_sell_price"))
    original_risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price"))
    current_price = normalize_number_or_zero(row.get("latest_price"))
    position = int(normalize_number_or_zero(row.get("position")))
    lot = int(normalize_number_or_zero(profile.get("round_lot")) or 100)
    applied = []

    multiplier = normalize_number_or_zero(adjustment.get("buy_size_multiplier"))
    if original_buy_shares > 0:
        adjusted_shares = round_down_plan_shares(float(original_buy_shares) * multiplier, lot)
        if multiplier <= 0 or adjusted_shares <= 0:
            suggestion["additional_shares"] = 0
            suggestion["allocated_additional_shares"] = 0
            suggestion["planned_buy_price"] = 0
            suggestion["planned_buy_value"] = 0
            suggestion["buy_reason"] = append_reason(
                suggestion.get("buy_reason"),
                "证据约束后新增买入不足一手或需要等待，买入观察线暂不填。{}".format(adjustment.get("reason_summary") or ""),
            )
            applied.append("buy_suppressed_by_evidence")
        elif adjusted_shares < original_buy_shares:
            suggestion["additional_shares"] = adjusted_shares
            suggestion["allocated_additional_shares"] = adjusted_shares
            suggestion["buy_reason"] = append_reason(
                suggestion.get("buy_reason"),
                "证据约束把新增买入参考从 {} 股降为 {} 股。{}".format(
                    original_buy_shares,
                    adjusted_shares,
                    adjustment.get("reason_summary") or "",
                ),
            )
            applied.append("buy_size_reduced_by_evidence")

    current_buy_price = normalize_number_or_zero(suggestion.get("planned_buy_price"))
    buy_pullback_pct = normalize_number_or_zero(adjustment.get("buy_extra_pullback_pct"))
    if current_buy_price > 0 and current_price > 0 and buy_pullback_pct > 0:
        evidence_price = round_observation_price(current_price * (1.0 - buy_pullback_pct / 100.0))
        risk_floor = normalize_number_or_zero(suggestion.get("planned_risk_price"))
        if risk_floor > 0 and evidence_price <= risk_floor * 1.01:
            suggestion["planned_buy_price"] = 0
            suggestion["additional_shares"] = 0
            suggestion["allocated_additional_shares"] = 0
            suggestion["planned_buy_value"] = 0
            suggestion["buy_reason"] = append_reason(
                suggestion.get("buy_reason"),
                "证据要求更深买点但会贴近/跌破风控线，买入观察改为等待 AI/人工复核。",
            )
            applied.append("buy_level_suppressed_near_risk")
        elif evidence_price > 0 and evidence_price < current_buy_price:
            suggestion["planned_buy_price"] = evidence_price
            suggestion["buy_reason"] = append_reason(
                suggestion.get("buy_reason"),
                "证据置信度要求额外回落 {:.1f}% 后再观察，买入线 {:.3f} -> {:.3f}。".format(
                    buy_pullback_pct,
                    current_buy_price,
                    evidence_price,
                ),
            )
            applied.append("buy_level_deeper_by_evidence")

    if position > 0 and current_price > 0:
        sell_cap_pct = normalize_number_or_zero(adjustment.get("sell_cap_above_price_pct"))
        if original_sell_price > 0 and sell_cap_pct > 0:
            capped_sell = round_observation_price(current_price * (1.0 + sell_cap_pct / 100.0))
            minimum_sell = round_observation_price(current_price * 1.003)
            if capped_sell < minimum_sell:
                capped_sell = minimum_sell
            if capped_sell > 0 and capped_sell < original_sell_price:
                suggestion["planned_sell_price"] = capped_sell
                suggestion["sell_reason"] = append_reason(
                    suggestion.get("sell_reason"),
                    "证据置信度不足或存在缺口，止盈/做T观察线收近到 {:.3f}。".format(capped_sell),
                )
                applied.append("sell_level_tightened_by_evidence")

        risk_tighten_pct = normalize_number_or_zero(adjustment.get("risk_tighten_below_price_pct"))
        current_risk_price = normalize_number_or_zero(suggestion.get("planned_risk_price"))
        if current_risk_price > 0 and risk_tighten_pct > 0:
            tightened_risk = round_observation_price(current_price * (1.0 - risk_tighten_pct / 100.0))
            if tightened_risk > current_risk_price and tightened_risk < current_price:
                suggestion["planned_risk_price"] = tightened_risk
                suggestion["risk_reason"] = append_reason(
                    suggestion.get("risk_reason"),
                    "证据冲突/缺口使下行风控观察线收紧到 {:.3f}。".format(tightened_risk),
                )
                applied.append("risk_level_tightened_by_evidence")

    adjustment["applied_actions"] = applied
    adjustment["applied"] = bool(applied)
    row["evidence_point_adjustment"] = adjustment
    suggestion["evidence_point_adjustment"] = adjustment
    row["suggestion"] = suggestion

    advice = row.get("position_advice") if isinstance(row.get("position_advice"), dict) else {}
    if advice and original_buy_shares > 0:
        adjusted = int(normalize_number_or_zero(suggestion.get("additional_shares")))
        advice["evidence_adjusted_additional_shares"] = adjusted
        advice["evidence_point_adjustment"] = {
            "version": adjustment.get("version"),
            "buy_size_multiplier": adjustment.get("buy_size_multiplier"),
            "reason_summary": adjustment.get("reason_summary"),
        }
        advice["additional_shares"] = adjusted
        advice["position_reference"] = build_position_reference_text(
            current_shares=int(normalize_number_or_zero(advice.get("current_shares") or row.get("position"))),
            additional_shares=adjusted,
            total_share_cap=int(normalize_number_or_zero(advice.get("total_share_cap"))),
            price=normalize_number_or_zero(row.get("latest_price")),
        )
        row["position_advice"] = advice


def build_point_evidence_adjustment(row, evidence, profile):
    # type: (Dict[str, Any], Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    checks = evidence.get("cross_evidence_checks") if isinstance(evidence.get("cross_evidence_checks"), list) else []
    counts = count_cross_evidence_statuses(checks)
    score = normalize_number_or_zero(evidence.get("score"))
    confidence = str(evidence.get("confidence") or "low").lower()
    factor_map = {}
    factor_values = evidence.get("factors") if isinstance(evidence.get("factors"), list) else []
    for factor_item in factor_values:
        if isinstance(factor_item, dict) and factor_item.get("key"):
            factor_map[str(factor_item.get("key"))] = factor_item

    gaps = []
    if factor_has_gap(factor_map, "company_fundamentals_events"):
        gaps.append("company_event_gap")
    if factor_has_gap(factor_map, "global_macro_and_news"):
        gaps.append("macro_news_gap")
    if factor_has_gap(factor_map, "sector_market_structure"):
        gaps.append("sector_market_gap")
    if factor_has_gap(factor_map, "trading_memory_and_activity") or not evidence.get("activity_context_available"):
        gaps.append("activity_memory_gap")

    conflict = int(normalize_number_or_zero(counts.get("conflict")))
    review = int(normalize_number_or_zero(counts.get("needs_ai_review")))
    missing = int(normalize_number_or_zero(counts.get("missing")))
    multiplier = 1.0
    if confidence == "medium":
        multiplier = min(multiplier, 0.78)
    elif confidence != "high":
        multiplier = min(multiplier, 0.55)
    if score < 45:
        multiplier = min(multiplier, 0.40)
    elif score < 60:
        multiplier = min(multiplier, 0.70)
    multiplier -= min(0.36, conflict * 0.14)
    multiplier -= min(0.22, review * 0.04)
    multiplier -= min(0.18, missing * 0.03)
    if "activity_memory_gap" in gaps:
        multiplier = min(multiplier, 0.75)
    if "company_event_gap" in gaps:
        multiplier = min(multiplier, 0.82)
    if conflict >= 2 or (confidence == "low" and review + missing >= 4):
        multiplier = min(multiplier, 0.35)
    multiplier = max(0.0, min(1.0, multiplier))

    buy_extra = 0.0
    if confidence == "medium":
        buy_extra += 0.4
    elif confidence != "high":
        buy_extra += 0.9
    buy_extra += min(1.2, conflict * 0.45)
    buy_extra += min(0.8, review * 0.12 + missing * 0.08)
    if "company_event_gap" in gaps:
        buy_extra += 0.25
    if "macro_news_gap" in gaps:
        buy_extra += 0.20
    if "activity_memory_gap" in gaps:
        buy_extra += 0.25
    buy_extra = round(min(3.5, buy_extra), 2)

    sell_cap = 0.0
    risk_tighten = 0.0
    if confidence != "high" or conflict > 0 or "company_event_gap" in gaps or "macro_news_gap" in gaps:
        sell_cap = 1.2 if confidence == "low" or conflict > 0 else 1.8
        risk_tighten = 2.0 if confidence == "low" or conflict > 0 else 3.0

    reason_bits = []
    if confidence != "high":
        reason_bits.append("confidence={}".format(confidence))
    if conflict:
        reason_bits.append("conflict={}".format(conflict))
    if review or missing:
        reason_bits.append("pending={}".format(review + missing))
    if gaps:
        reason_bits.append("gaps={}".format(",".join(gaps[:4])))
    if not reason_bits:
        reason_bits.append("evidence_supported")

    return {
        "version": POINT_EVIDENCE_ADJUSTMENT_VERSION,
        "applies": True,
        "applied": False,
        "applied_actions": [],
        "evidence_score": round(score, 1),
        "evidence_confidence": confidence,
        "cross_status_counts": counts,
        "evidence_gaps": gaps,
        "buy_size_multiplier": round(multiplier, 3),
        "buy_extra_pullback_pct": buy_extra,
        "sell_cap_above_price_pct": sell_cap,
        "risk_tighten_below_price_pct": risk_tighten,
        "reason_summary": "; ".join(reason_bits),
        "manual_only": True,
        "broker_instruction": False,
    }


def factor_has_gap(factor_map, key):
    # type: (Dict[str, Any], str) -> bool
    factor_item = factor_map.get(key) if isinstance(factor_map, dict) else {}
    if not isinstance(factor_item, dict):
        return True
    missing = factor_item.get("missing_inputs") if isinstance(factor_item.get("missing_inputs"), list) else []
    evidence_items = factor_item.get("evidence") if isinstance(factor_item.get("evidence"), list) else []
    score = normalize_number_or_zero(factor_item.get("score"))
    return bool(missing) or not evidence_items or score < 45


def summarize_point_evidence_adjustments(rows):
    # type: (List[Dict[str, Any]]) -> Dict[str, Any]
    adjusted = 0
    buy_reduced = 0
    buy_suppressed = 0
    buy_deeper = 0
    sell_tightened = 0
    risk_tightened = 0
    gap_rows = 0
    for row in rows:
        adjustment = row.get("evidence_point_adjustment") if isinstance(row.get("evidence_point_adjustment"), dict) else {}
        actions = adjustment.get("applied_actions") if isinstance(adjustment.get("applied_actions"), list) else []
        if actions:
            adjusted += 1
        if adjustment.get("evidence_gaps"):
            gap_rows += 1
        if "buy_size_reduced_by_evidence" in actions:
            buy_reduced += 1
        if "buy_suppressed_by_evidence" in actions or "buy_level_suppressed_near_risk" in actions:
            buy_suppressed += 1
        if "buy_level_deeper_by_evidence" in actions:
            buy_deeper += 1
        if "sell_level_tightened_by_evidence" in actions:
            sell_tightened += 1
        if "risk_level_tightened_by_evidence" in actions:
            risk_tightened += 1
    return {
        "point_evidence_adjusted_row_count": adjusted,
        "point_evidence_gap_row_count": gap_rows,
        "point_evidence_buy_size_reduced_count": buy_reduced,
        "point_evidence_buy_suppressed_count": buy_suppressed,
        "point_evidence_buy_deeper_count": buy_deeper,
        "point_evidence_sell_tightened_count": sell_tightened,
        "point_evidence_risk_tightened_count": risk_tightened,
    }


def append_reason(existing, addition):
    # type: (Any, Any) -> str
    existing_text = str(existing or "").strip()
    addition_text = str(addition or "").strip()
    if not addition_text:
        return existing_text
    if addition_text in existing_text:
        return existing_text
    if not existing_text:
        return addition_text
    return "{} {}".format(existing_text, addition_text)


def round_observation_price(value):
    # type: (float) -> float
    if value <= 0:
        return 0.0
    return round(float(value), 3)


def build_plan_side(side, price, planned_price):
    # type: (str, float, float) -> Dict[str, Any]
    if planned_price <= 0:
        if side == "risk":
            return {
                "status": "unset",
                "label": "未设置",
                "distance_pct": None,
                "message": "未设置风控线",
            }
        return {
            "status": "unset",
            "label": "未设置",
            "distance_pct": None,
            "message": "未设置观察价",
        }
    if price <= 0:
        return {
            "status": "wait_quote",
            "label": "等待报价",
            "distance_pct": None,
            "message": "等待 QMT 快照或实时行情",
        }

    if side == "buy":
        distance_pct = (price - planned_price) / planned_price * 100
        if price <= planned_price:
            return {
                "status": "reached",
                "label": "已到买入观察",
                "distance_pct": round(distance_pct, 3),
                "message": "当前价已到/低于计划买入观察价",
            }
        if distance_pct <= 1.0:
            return {
                "status": "near",
                "label": "接近买入观察",
                "distance_pct": round(distance_pct, 3),
                "message": "距离计划买入观察价小于 1%",
            }
        return {
            "status": "waiting",
            "label": "等待回落",
            "distance_pct": round(distance_pct, 3),
            "message": "当前价高于计划买入观察价",
        }

    if side == "risk":
        distance_pct = (price - planned_price) / planned_price * 100
        if price <= planned_price:
            return {
                "status": "reached",
                "label": "已到风控线",
                "distance_pct": round(distance_pct, 3),
                "message": "当前价已到/低于下行风控线",
            }
        if distance_pct <= 1.0:
            return {
                "status": "near",
                "label": "接近风控线",
                "distance_pct": round(distance_pct, 3),
                "message": "距离下行风控线小于 1%",
            }
        return {
            "status": "waiting",
            "label": "风控未触发",
            "distance_pct": round(distance_pct, 3),
            "message": "当前价高于下行风控线",
        }

    distance_pct = (planned_price - price) / planned_price * 100
    if price >= planned_price:
        return {
            "status": "reached",
            "label": "已到止盈观察",
            "distance_pct": round(distance_pct, 3),
            "message": "当前价已到/高于止盈观察价",
        }
    if distance_pct <= 1.0:
        return {
            "status": "near",
            "label": "接近止盈观察",
            "distance_pct": round(distance_pct, 3),
            "message": "距离止盈观察价小于 1%",
        }
    return {
        "status": "waiting",
        "label": "等待上行",
        "distance_pct": round(distance_pct, 3),
        "message": "当前价低于止盈观察价",
    }


def build_external_notes_status(path, research_notes_path=None):
    # type: (Union[str, Path], Any) -> Dict[str, Any]
    target = Path(path)
    research_notes = load_research_notes(research_notes_path) if research_notes_path else {}
    if not target.exists() or not target.is_file():
        if research_notes.get("available"):
            data = merge_research_notes({}, research_notes)
            sections = []
            total_count = 0
            for key, label in EXTERNAL_NOTE_SECTIONS:
                values = data.get(key) or []
                if not isinstance(values, list):
                    values = []
                total_count += len(values)
                sections.append({
                    "key": key,
                    "label": label,
                    "count": len(values),
                    "sample": external_note_sample(values),
                    "items": external_note_items(values, limit=5),
                })
            return {
                "available": True,
                "path": str(target),
                "generated_at": (research_notes.get("metadata") or {}).get("generated_at"),
                "source": "local_research_notes",
                "sections": sections,
                "total_count": total_count,
                "research_notes": research_notes,
                "time_zone_label": CHINA_TIME_LABEL,
            }
        return {
            "available": False,
            "path": str(target),
            "message": "暂无外部新闻线索，请先运行盘前新闻采集。",
            "time_zone_label": CHINA_TIME_LABEL,
            "sections": [],
        }

    try:
        with target.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        return {
            "available": False,
            "path": str(target),
            "message": "外部新闻线索读取失败：{}".format(exc),
            "time_zone_label": CHINA_TIME_LABEL,
            "sections": [],
        }

    if not isinstance(data, dict):
        return {
            "available": False,
            "path": str(target),
            "message": "外部新闻线索格式无效。",
            "time_zone_label": CHINA_TIME_LABEL,
            "sections": [],
        }

    data = merge_research_notes(data, research_notes)
    metadata = data.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}

    sections = []  # type: List[Dict[str, Any]]
    total_count = 0
    for key, label in EXTERNAL_NOTE_SECTIONS:
        values = data.get(key) or []
        if not isinstance(values, list):
            values = []
        count = len(values)
        total_count += count
        sections.append(
            {
                "key": key,
                "label": label,
                "count": count,
                "sample": external_note_sample(values),
                "items": external_note_items(values, limit=5),
            }
        )

    filters = metadata.get("filters") or {}
    if not isinstance(filters, dict):
        filters = {}

    return {
        "available": True,
        "path": str(target),
        "generated_at": metadata.get("generated_at"),
        "source": metadata.get("source") or "local_file",
        "query_count": metadata.get("query_count"),
        "max_age_days": metadata.get("max_age_days"),
        "dry_run": bool(metadata.get("dry_run")),
        "offline_sample": bool(metadata.get("offline_sample")),
        "filters": filters,
        "config": metadata.get("config") if isinstance(metadata.get("config"), dict) else {},
        "sections": sections,
        "total_count": total_count,
        "research_notes": research_notes,
        "time_zone_label": CHINA_TIME_LABEL,
    }


def external_note_sample(values):
    # type: (List[Any]) -> str
    for value in values:
        text = " ".join(str(value or "").split())
        if not text:
            continue
        return text.split("|", 1)[0].strip()[:80]
    return ""


def external_note_items(values, limit=5):
    # type: (List[Any], int) -> List[Dict[str, str]]
    items = []  # type: List[Dict[str, str]]
    for value in values:
        item = parse_external_note_item(value)
        if not item.get("title"):
            continue
        items.append(item)
        if len(items) >= int(limit):
            break
    return items


def parse_external_note_item(value):
    # type: (Any) -> Dict[str, str]
    text = " ".join(str(value or "").split())
    if not text:
        return {"title": "", "source": "", "published_at": "", "url": ""}
    parts = [part.strip() for part in text.split(" | ")]
    if len(parts) >= 4:
        return {
            "title": parts[0],
            "source": parts[1],
            "published_at": parts[2],
            "url": " | ".join(parts[3:]).strip(),
        }
    if len(parts) == 3:
        return {"title": parts[0], "source": parts[1], "published_at": parts[2], "url": ""}
    if len(parts) == 2:
        return {"title": parts[0], "source": parts[1], "published_at": "", "url": ""}
    return {"title": text, "source": "", "published_at": "", "url": ""}


def build_holdings_import_template():
    # type: () -> Dict[str, Any]
    required = [item for item in HOLDINGS_IMPORT_TEMPLATE_FIELDS if item.get("required")]
    optional = [item for item in HOLDINGS_IMPORT_TEMPLATE_FIELDS if not item.get("required")]
    aliases = {}
    for item in HOLDINGS_IMPORT_TEMPLATE_FIELDS:
        aliases[item["field"]] = item.get("aliases") or []
    return {
        "ok": True,
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "template_text": HOLDINGS_IMPORT_TEMPLATE_TEXT.strip() + "\n",
        "required_fields": required,
        "optional_fields": optional,
        "accepted_headers": aliases,
        "notes": list(HOLDINGS_IMPORT_TEMPLATE_NOTES),
        "safety": "本模板只帮助整理本地持仓快照；不会查询券商账户、不会读取密码、不会下单或撤单。",
    }


def build_holdings_status(snapshot_path, watchlist_stocks=None):
    # type: (Union[str, Path], Any) -> Dict[str, Any]
    path = Path(snapshot_path)
    watch_codes = set()
    watch_names = {}
    watchlist_known = watchlist_stocks is not None
    for stock in watchlist_stocks or []:
        code = normalize_code(stock.get("code"))
        if not code:
            continue
        watch_codes.add(code)
        name = stock_display_name(stock, code)
        if name and not name_looks_like_code(name, code):
            watch_names[code] = name

    base = {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "path": str(path),
        "probe_command": ".\\run_positions_probe.ps1 --confirm-read-account --list-accounts --export",
        "manual_import_command": ".\\run_holdings_import.ps1 --input .\\holdings_import.csv",
        "probe_status": "not_checked",
        "probe_note": "如需直接检测 QMT 只读持仓，运行 .\\run_positions_probe.ps1 --confirm-read-account --list-accounts --export。",
        "manual_fallback": "日常流程使用 QMT 只读持仓刷新；CSV 导入仅作为维护 fallback。",
        "positions": [],
        "unmatched_positions": [],
        "position_count": 0,
        "watchlist_match_count": 0,
        "unmatched_count": 0,
        "asset": {},
    }

    if not path.exists() or not path.is_file():
        base.update(
            {
                "available": False,
                "status": "missing_snapshot",
                "message": "暂无本地持仓快照。",
            }
        )
        enrich_holdings_status(base, watchlist_known)
        return base

    try:
        with path.open("r", encoding="utf-8") as file:
            data = yaml.safe_load(file) or {}
    except Exception as exc:
        base.update(
            {
                "available": False,
                "status": "read_error",
                "message": "持仓快照读取失败：{}".format(exc),
            }
        )
        enrich_holdings_status(base, watchlist_known)
        return base

    if not isinstance(data, dict):
        base.update(
            {
                "available": False,
                "status": "invalid_snapshot",
                "message": "持仓快照格式无效。",
            }
        )
        enrich_holdings_status(base, watchlist_known)
        return base

    base.update(summarize_holdings_snapshot(data, watch_codes, watchlist_known, "已读取本地持仓快照。", watch_names))
    if base.get("available"):
        base["probe_status"] = "snapshot_available"
        base["probe_note"] = "本地已有可用持仓快照；更新持仓时再运行只读探针或使用本地 CSV 导入。"
    else:
        base["probe_status"] = base.get("status") or "invalid_snapshot"
        base["probe_note"] = base.get("message") or "本地持仓快照不可用；请刷新 QMT 只读持仓或重新导入有效快照。"
    enrich_holdings_status(base, watchlist_known)
    return base


def summarize_holdings_snapshot(data, watch_codes, watchlist_known, message, watch_names=None):
    # type: (Dict[str, Any], Set[str], bool, str, Any) -> Dict[str, Any]
    positions = []
    unmatched = []
    watch_names = watch_names or {}
    raw_positions = data.get("positions") or []
    if not isinstance(raw_positions, list):
        raw_positions = []

    for raw in raw_positions:
        if not isinstance(raw, dict):
            continue
        code = normalize_code(raw.get("code"))
        if not code:
            continue
        raw_name = str(raw.get("name") or raw.get("stock_name") or "").strip()
        if name_looks_like_code(raw_name, code):
            raw_name = ""
        item = {
            "code": code,
            "name": raw_name or str(watch_names.get(code) or ""),
            "position": int(normalize_number_or_zero(raw.get("position"))),
            "available_position": int(normalize_number_or_zero(raw.get("available_position"))),
            "cost_price": normalize_number_or_zero(raw.get("cost_price")),
            "market_value": normalize_number_or_zero(raw.get("market_value")),
            "frozen_position": int(normalize_number_or_zero(raw.get("frozen_position"))),
            "in_watchlist": code in watch_codes,
        }
        positions.append(item)
        if watchlist_known and code not in watch_codes:
            unmatched.append(item)

    asset = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    total_market_value = sum(float(item.get("market_value") or 0) for item in positions)
    raw_cash = normalize_number_or_zero(asset.get("cash"))
    raw_market_value = normalize_number_or_zero(asset.get("market_value"))
    raw_total_asset = normalize_number_or_zero(asset.get("total_asset"))
    market_value = raw_market_value or round(total_market_value, 2)
    total_asset = raw_total_asset
    total_asset_derived_from_positions = False
    if total_asset <= 0 and (market_value > 0 or raw_cash > 0):
        total_asset = round(market_value + raw_cash, 2)
        total_asset_derived_from_positions = raw_total_asset <= 0 and market_value > 0
    market_value_derived_from_positions = raw_market_value <= 0 and total_market_value > 0
    positive_position_count = len([item for item in positions if int(normalize_number_or_zero(item.get("position"))) > 0])
    positive_asset = raw_cash > 0 or market_value > 0 or total_asset > 0
    snapshot_valid = positive_position_count > 0 or positive_asset
    snapshot_quality = "valid" if snapshot_valid else "invalid_or_empty"
    output_message = message
    if not snapshot_valid:
        output_message = "本地持仓快照存在，但没有正数现金、总资产、市值或持仓行；这通常是 QMT 只读刷新返回空结果，不能作为真实持仓/现金依据。"
    return {
        "available": snapshot_valid,
        "status": "snapshot_available" if snapshot_valid else "invalid_empty_snapshot",
        "message": output_message,
        "snapshot_quality": snapshot_quality,
        "snapshot_valid": snapshot_valid,
        "positive_position_count": positive_position_count,
        "positive_asset": positive_asset,
        "timestamp": data.get("timestamp"),
        "account_id_masked": data.get("account_id_masked") or "",
        "account_type": data.get("account_type") or "",
        "asset": {
            "cash": raw_cash,
            "market_value": market_value,
            "total_asset": total_asset,
            "raw_market_value": raw_market_value,
            "raw_total_asset": raw_total_asset,
            "market_value_derived_from_positions": market_value_derived_from_positions,
            "total_asset_derived_from_positions": total_asset_derived_from_positions,
            "position_market_value_sum": round(total_market_value, 2),
        },
        "position_count": len(positions),
        "watchlist_match_count": len([item for item in positions if item.get("in_watchlist")]),
        "unmatched_count": len(unmatched),
        "positions": positions,
        "unmatched_positions": unmatched,
    }


def enrich_holdings_status(status, watchlist_known):
    # type: (Dict[str, Any], bool) -> None
    today = china_now_iso()[:10]
    snapshot_date = date_prefix_from_text(status.get("timestamp"))
    available = bool(status.get("available"))
    positions = status.get("positions") if isinstance(status.get("positions"), list) else []
    unmatched_count = int(status.get("unmatched_count") or 0)
    asset = status.get("asset") if isinstance(status.get("asset"), dict) else {}
    market_value = normalize_number_or_zero(asset.get("market_value"))
    market_value_derived = bool(asset.get("market_value_derived_from_positions"))
    total_asset_derived = bool(asset.get("total_asset_derived_from_positions"))
    position_count = int(status.get("position_count") or 0)
    missing_cost_count = len([item for item in positions if normalize_number_or_zero(item.get("cost_price")) <= 0])
    missing_value_count = len(
        [
            item
            for item in positions
            if int(normalize_number_or_zero(item.get("position"))) > 0
            and normalize_number_or_zero(item.get("market_value")) <= 0
        ]
    )
    available_over_position_count = len(
        [
            item
            for item in positions
            if int(normalize_number_or_zero(item.get("available_position"))) > int(normalize_number_or_zero(item.get("position")))
        ]
    )
    frozen_over_position_count = len(
        [
            item
            for item in positions
            if int(normalize_number_or_zero(item.get("frozen_position"))) > int(normalize_number_or_zero(item.get("position")))
        ]
    )
    total_asset = normalize_number_or_zero(asset.get("total_asset"))
    total_asset_below_market = total_asset > 0 and market_value > total_asset + 0.01

    if not available:
        freshness_status = "missing"
        freshness_label = "等待 QMT 只读持仓刷新"
        diagnostic_status = "missing"
        diagnostic_label = "缺少实时持仓快照"
        diagnostic_message = "组合复核暂时只能基于观察池和候选估算；请保持 QMT 已登录并用一键看板启动只读持仓刷新。"
    elif snapshot_date == today:
        freshness_status = "fresh"
        freshness_label = "今日持仓快照"
        diagnostic_status = "ready"
        diagnostic_label = "可用于仓位分析"
        diagnostic_message = "本地持仓快照是今天的，可用于组合复核、风险上限和决策记忆归档。"
    else:
        freshness_status = "stale"
        freshness_label = "持仓快照等待刷新"
        diagnostic_status = "warning"
        diagnostic_label = "快照不是今天"
        diagnostic_message = "持仓快照日期为 {}，建议重新启动一键看板并等待 QMT 只读持仓刷新。".format(snapshot_date or "未知")

    checks = []
    checks.append(
        holdings_quality_check(
            "snapshot",
            "今日快照",
            "ready" if freshness_status == "fresh" else ("warning" if available else "missing"),
            freshness_label,
        )
    )
    checks.append(
        holdings_quality_check(
            "positions",
            "持仓明细",
            "ready" if position_count > 0 else "missing",
            "{} 条持仓".format(position_count) if position_count > 0 else "暂无可用持仓行",
        )
    )
    checks.append(
        holdings_quality_check(
            "market_value",
            "市值字段",
            "ready" if market_value > 0 else ("warning" if position_count > 0 else "missing"),
            "市值 {}".format(round(market_value, 2)) if market_value > 0 else "缺少市值时仓位比例只能粗略估算",
        )
    )
    if watchlist_known:
        checks.append(
            holdings_quality_check(
                "watchlist_match",
                "观察池匹配",
                "ready" if unmatched_count == 0 and position_count > 0 else ("warning" if unmatched_count > 0 else "missing"),
                "{} 只未匹配".format(unmatched_count) if unmatched_count > 0 else "持仓已进入本地观察池",
            )
        )
    if missing_cost_count > 0:
        checks.append(
            holdings_quality_check(
                "cost_price",
                "成本字段",
                "warning",
                "{} 只持仓缺少成本价".format(missing_cost_count),
            )
        )
    if missing_value_count > 0:
        checks.append(
            holdings_quality_check(
                "row_market_value",
                "行市值",
                "warning",
                "{} 只持仓缺少行市值".format(missing_value_count),
            )
        )
    if available_over_position_count > 0:
        checks.append(
            holdings_quality_check(
                "available_position",
                "可卖数量",
                "warning",
                "{} 只持仓的可卖数量大于总持仓".format(available_over_position_count),
            )
        )
    if frozen_over_position_count > 0:
        checks.append(
            holdings_quality_check(
                "frozen_position",
                "冻结数量",
                "warning",
                "{} 只持仓的冻结数量大于总持仓".format(frozen_over_position_count),
            )
        )
    if total_asset_below_market:
        checks.append(
            holdings_quality_check(
                "asset_total",
                "总资产",
                "warning",
                "总资产小于持仓市值，请复核现金/总资产字段",
            )
        )
    if market_value_derived or total_asset_derived:
        checks.append(
            holdings_quality_check(
                "asset_derived_from_positions",
                "资产字段修正",
                "warning",
                "QMT 顶层资产字段为 0，已用持仓明细市值求和作为保守估算",
            )
        )

    next_steps = []
    if not available or freshness_status == "stale":
        next_steps.extend(
            [
                holdings_next_step("确认 QMT 已登录", "保持东方证券迅投 QMT 客户端打开并已登录。", "holdingsStatus"),
                holdings_next_step("重新启动一键看板", "运行 .\\open_dashboard.ps1；一键看板默认开启 QMT 只读持仓刷新。", "holdingsStatus"),
                holdings_next_step("查看实时状态", "刷新页面后检查“实时持仓”状态、持仓数量和现金字段。", "holdingsStatus"),
            ]
        )
    elif unmatched_count > 0:
        next_steps.append(
            holdings_next_step("补入未匹配持仓", "在持仓明细或组合复核里点“补入”，把真实持仓跟踪到本地观察池。", "holdingsStatus")
        )
    else:
        next_steps.append(
            holdings_next_step("查看组合复核", "切到组合复核的“重点”筛选，复核仓位上限、候选和风险提示。", "portfolioBody")
        )
    if available and freshness_status == "fresh":
        next_steps.append(
            holdings_next_step("归档到决策记忆", "在决策记忆里点“归档快照”，为后续复盘保留今天的组合状态。", "archiveTradingMemoryBtn")
        )

    status.update(
        {
            "current_china_date": today,
            "snapshot_date": snapshot_date,
            "freshness_status": freshness_status,
            "freshness_label": freshness_label,
            "diagnostic_status": diagnostic_status,
            "diagnostic_label": diagnostic_label,
            "diagnostic_message": diagnostic_message,
            "quality_checks": checks,
            "next_steps": next_steps,
            "missing_cost_count": missing_cost_count,
            "missing_market_value_count": missing_value_count,
            "available_over_position_count": available_over_position_count,
            "frozen_over_position_count": frozen_over_position_count,
            "total_asset_below_market": total_asset_below_market,
            "market_value_derived_from_positions": market_value_derived,
            "total_asset_derived_from_positions": total_asset_derived,
        }
    )


def enrich_holdings_status_with_memory_reference(status, db_path):
    # type: (Dict[str, Any], Any) -> None
    status["latest_valid_reference_snapshot_available"] = False
    status["latest_valid_reference_snapshot_policy"] = (
        "No archived reference snapshot was attached. Current holdings availability is unchanged."
    )
    try:
        snapshot = get_latest_valid_portfolio_snapshot(db_path, min_positions=1)
    except Exception as exc:
        status["latest_valid_reference_snapshot_error"] = str(exc)
        status["latest_valid_reference_snapshot_policy"] = (
            "Trading-memory snapshot lookup failed; current holdings availability is unchanged."
        )
        return
    if not isinstance(snapshot, dict) or not snapshot:
        return

    positions = snapshot.get("positions") if isinstance(snapshot.get("positions"), list) else []
    compact_positions = []
    for item in positions[:20]:
        if not isinstance(item, dict):
            continue
        compact_positions.append(
            {
                "code": normalize_code(item.get("code")),
                "name": str(item.get("name") or ""),
                "position": int(normalize_number_or_zero(item.get("position"))),
                "available_position": int(normalize_number_or_zero(item.get("available_position"))),
                "cost_price": normalize_number_or_zero(item.get("cost_price")),
                "latest_price": normalize_number_or_zero(item.get("latest_price")),
                "market_value": normalize_number_or_zero(item.get("market_value")),
            }
        )

    snapshot_date = date_prefix_from_text(snapshot.get("trading_date") or snapshot.get("snapshot_at"))
    today = china_now_iso()[:10]
    age_days = date_age_days(snapshot_date, today)
    reference = {
        "id": snapshot.get("id"),
        "snapshot_at": snapshot.get("snapshot_at") or "",
        "trading_date": snapshot.get("trading_date") or "",
        "snapshot_date": snapshot_date or "",
        "age_days": age_days,
        "source": snapshot.get("source") or "",
        "account_label": snapshot.get("account_label") or "",
        "cash": normalize_number_or_zero(snapshot.get("cash")),
        "market_value": normalize_number_or_zero(snapshot.get("market_value")),
        "total_asset": normalize_number_or_zero(snapshot.get("total_asset")),
        "invested_pct": normalize_number_or_zero(snapshot.get("invested_pct")),
        "position_count": int(normalize_number_or_zero(snapshot.get("position_count") or len(positions))),
        "positions": compact_positions,
        "positions_truncated": len(positions) > len(compact_positions),
        "reference_only": True,
        "current_account_truth": False,
        "usable_for_current_constraints": False,
        "policy": (
            "Archived trading-memory snapshot is stale reference context only. "
            "It must not replace today's QMT holdings/cash/sellable-share snapshot."
        ),
    }
    status["latest_valid_reference_snapshot"] = reference
    status["latest_valid_reference_snapshot_available"] = True
    status["latest_valid_reference_snapshot_id"] = reference.get("id")
    status["latest_valid_reference_snapshot_date"] = reference.get("snapshot_date")
    status["latest_valid_reference_snapshot_age_days"] = reference.get("age_days")
    status["latest_valid_reference_snapshot_position_count"] = reference.get("position_count")
    status["latest_valid_reference_snapshot_cash"] = reference.get("cash")
    status["latest_valid_reference_snapshot_total_asset"] = reference.get("total_asset")
    status["latest_valid_reference_snapshot_usable_for_constraints"] = False
    status["latest_valid_reference_snapshot_policy"] = reference.get("policy")
    if not bool(status.get("available")):
        status["reference_snapshot_message"] = (
            "Current holdings snapshot is unavailable or invalid; latest archived valid snapshot "
            "is shown as stale manual context only."
        )


def date_age_days(start_date, end_date):
    # type: (Any, Any) -> Any
    try:
        if not start_date or not end_date:
            return None
        start = datetime.strptime(str(start_date)[:10], "%Y-%m-%d")
        end = datetime.strptime(str(end_date)[:10], "%Y-%m-%d")
        return int((end - start).days)
    except Exception:
        return None


def holdings_quality_check(key, label, status, message):
    # type: (str, str, str, str) -> Dict[str, Any]
    return {"key": key, "label": label, "status": status, "message": message}


def holdings_next_step(label, detail, target=""):
    # type: (str, str, str) -> Dict[str, Any]
    return {"label": label, "detail": detail, "target": target}


def build_holdings_import_snapshot(payload):
    # type: (Dict[str, Any]) -> Tuple[List[Dict[str, str]], Dict[str, Any]]
    csv_text = str(payload.get("csv_text") or "").strip()
    if not csv_text:
        raise ValueError("请先粘贴持仓 CSV/表格内容")

    rows = parse_holdings_csv_text(csv_text, str(payload.get("delimiter") or "").strip())
    snapshot = build_snapshot_from_rows(
        rows=rows,
        cash=normalize_number_or_zero(payload.get("cash")),
        total_asset=normalize_number_or_zero(payload.get("total_asset")),
        account_label=str(payload.get("account_label") or "dashboard_paste").strip() or "dashboard_paste",
        account_type=str(payload.get("account_type") or "STOCK").strip() or "STOCK",
        input_path=Path("dashboard_paste.csv"),
    )
    return rows, snapshot


def build_holdings_import_summary(rows, status):
    # type: (List[Dict[str, str]], Dict[str, Any]) -> Dict[str, Any]
    position_count = int(status.get("position_count") or 0)
    input_rows = len(rows)
    asset = status.get("asset") if isinstance(status.get("asset"), dict) else {}
    readiness = status.get("import_readiness") if isinstance(status.get("import_readiness"), dict) else build_holdings_import_readiness(status)
    return {
        "input_rows": input_rows,
        "position_count": position_count,
        "ignored_rows": max(0, input_rows - position_count),
        "watchlist_match_count": int(status.get("watchlist_match_count") or 0),
        "unmatched_count": int(status.get("unmatched_count") or 0),
        "market_value": normalize_number_or_zero(asset.get("market_value")),
        "cash": normalize_number_or_zero(asset.get("cash")),
        "total_asset": normalize_number_or_zero(asset.get("total_asset")),
        "timestamp": status.get("timestamp") or "",
        "time_zone_label": CHINA_TIME_LABEL,
        "quality_status": readiness.get("status"),
        "quality_label": readiness.get("label"),
        "quality_message": readiness.get("message"),
        "warning_count": int(readiness.get("warning_count") or 0),
        "missing_count": int(readiness.get("missing_count") or 0),
        "portfolio_ready": bool(readiness.get("usable_for_portfolio")),
    }


def enrich_holdings_import_preview(preview):
    # type: (Dict[str, Any]) -> None
    enrich_holdings_status(preview, True)
    readiness = build_holdings_import_readiness(preview)
    preview.update(
        {
            "freshness_status": "preview",
            "freshness_label": "导入预览",
            "diagnostic_status": readiness.get("status"),
            "diagnostic_label": readiness.get("label"),
            "diagnostic_message": readiness.get("message"),
            "import_readiness": readiness,
            "next_steps": build_holdings_import_preview_steps(readiness, int(preview.get("unmatched_count") or 0)),
        }
    )


def build_holdings_import_readiness(status):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    checks = status.get("quality_checks") if isinstance(status.get("quality_checks"), list) else []
    warning_checks = [check for check in checks if check.get("status") == "warning"]
    missing_checks = [check for check in checks if check.get("status") == "missing"]
    position_count = int(status.get("position_count") or 0)
    asset = status.get("asset") if isinstance(status.get("asset"), dict) else {}
    market_value = normalize_number_or_zero(asset.get("market_value"))
    issue_labels = [str(check.get("label") or check.get("key") or "") for check in warning_checks + missing_checks]
    issue_labels = [label for label in issue_labels if label]

    if position_count <= 0:
        status_value = "missing"
        label = "缺少有效持仓"
        message = "没有解析出有效持仓行；组合复核仍无法读取真实仓位。"
    elif warning_checks or missing_checks:
        status_value = "warning"
        label = "可预览但需复核"
        message = "已解析持仓，但导入前建议复核：{}。".format("、".join(issue_labels[:4]) or "字段质量")
    else:
        status_value = "ready"
        label = "可用于组合复核"
        message = "预览字段较完整；确认无误后导入今日快照即可用于组合复核和仓位复核。"

    return {
        "status": status_value,
        "label": label,
        "message": message,
        "warning_count": len(warning_checks),
        "missing_count": len(missing_checks),
        "issues": warning_checks + missing_checks,
        "can_import": position_count > 0,
        "usable_for_portfolio": position_count > 0 and market_value > 0,
    }


def build_holdings_import_preview_steps(readiness, unmatched_count):
    # type: (Dict[str, Any], int) -> List[Dict[str, Any]]
    steps = []
    if readiness.get("status") in ("warning", "missing"):
        steps.append(
            holdings_next_step(
                "复核预览警告",
                "先检查缺失字段、数量、成本、市值和代码后缀，再决定是否导入。",
                "holdingsCsvText",
            )
        )
    if readiness.get("can_import"):
        steps.append(
            holdings_next_step(
                "导入今日快照",
                "确认预览无误后点“导入快照”，系统才会写入本地 holdings_snapshot.yaml。",
                "importHoldingsBtn",
            )
        )
    if unmatched_count > 0:
        steps.append(
            holdings_next_step(
                "导入后补入观察",
                "导入后把未匹配持仓补入本地观察池，组合复核才能持续跟踪。",
                "holdingsStatus",
            )
        )
    if not steps:
        steps.append(
            holdings_next_step(
                "等待有效持仓",
                "重新粘贴或读取包含代码和持仓数量的券商持仓表。",
                "holdingsCsvText",
            )
        )
    return steps


def build_holdings_preview_portfolio_context(portfolio):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    summary = portfolio.get("summary") if isinstance(portfolio.get("summary"), dict) else {}
    rows = portfolio.get("items") if isinstance(portfolio.get("items"), list) else []
    focus_rows = [
        row
        for row in rows
        if row.get("priority") in ("high", "medium") or row.get("category") in ("holding", "watchlist")
    ][:8]
    compact_rows = []
    for row in focus_rows:
        compact_rows.append(
            {
                "code": normalize_code(row.get("code")),
                "name": row.get("name") or normalize_code(row.get("code")),
                "category": row.get("category") or "",
                "priority": row.get("priority") or "",
                "action": row.get("action") or "",
                "price": normalize_number_or_zero(row.get("price")),
                "position_reference": row.get("position_reference") or "",
                "reason": row.get("reason") or row.get("memory_reason") or "",
                "next_step": row.get("next_step") or "",
            }
        )
    return {
        "generated_at": portfolio.get("generated_at") or china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "summary": {
            "total": int(summary.get("total") or 0),
            "high": int(summary.get("high") or 0),
            "medium": int(summary.get("medium") or 0),
            "pending_candidates": int(summary.get("pending_candidates") or 0),
            "unmatched_holdings": int(summary.get("unmatched_holdings") or 0),
            "market_value": normalize_number_or_zero(summary.get("market_value")),
            "cash": normalize_number_or_zero(summary.get("cash")),
            "total_asset": normalize_number_or_zero(summary.get("total_asset")),
            "invested_pct": normalize_number_or_zero(summary.get("invested_pct")),
            "cash_pct": normalize_number_or_zero(summary.get("cash_pct")),
            "over_cap_count": int(summary.get("over_cap_count") or 0),
            "near_cap_count": int(summary.get("near_cap_count") or 0),
            "risk_flags": summary.get("risk_flags") if isinstance(summary.get("risk_flags"), list) else [],
        },
        "items": compact_rows,
        "disclaimer": "预览组合复核只使用本次粘贴/读取的临时持仓和本地行情/候选/风险参数；不写入快照，不查询账户，不交易。",
    }


def handle_holdings_import_preview(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    rows, snapshot = build_holdings_import_snapshot(payload)
    watch_codes = set(normalize_code(stock.get("code")) for stock in state.stocks_copy())
    preview = {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "path": state.holdings_snapshot_path,
        "probe_status": "preview_only",
        "positions": [],
        "unmatched_positions": [],
        "asset": {},
    }
    preview.update(summarize_holdings_snapshot(snapshot, watch_codes, True, "预览已生成，尚未写入本地持仓快照。"))
    enrich_holdings_import_preview(preview)
    summary = build_holdings_import_summary(rows, preview)
    portfolio_preview = build_holdings_preview_portfolio_context(build_portfolio_recommendations(state, preview))
    return {
        "ok": True,
        "message": "持仓预览已生成",
        "summary": summary,
        "preview": preview,
        "import_readiness": preview.get("import_readiness"),
        "portfolio_preview": portfolio_preview,
    }


def handle_holdings_import(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    rows, snapshot = build_holdings_import_snapshot(payload)

    output_path = Path(state.holdings_snapshot_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(snapshot, file, allow_unicode=True, sort_keys=False)

    state.clear_payload_cache()
    status = build_holdings_status(output_path, state.stocks_copy())
    position_count = int(status.get("position_count") or 0)
    summary = build_holdings_import_summary(rows, status)
    return {
        "ok": True,
        "message": "持仓快照已导入",
        "position_count": position_count,
        "watchlist_match_count": summary["watchlist_match_count"],
        "summary": summary,
        "holdings_status": status,
    }


def handle_trading_memory_archive_holdings(state):
    # type: (DashboardState) -> Dict[str, Any]
    before = build_trading_memory_status(state)
    before_summary = before.get("summary") if isinstance(before.get("summary"), dict) else {}
    archive_target_date = str(before_summary.get("archive_target_date") or trading_memory_archive_target_date(state))
    if before_summary.get("target_snapshot_archived"):
        return {
            "ok": True,
            "skipped": True,
            "status": "already_archived",
            "message": "{} 持仓快照已经归档到决策记忆。".format(archive_target_date),
            "trading_memory": before,
            "portfolio": build_portfolio_recommendations(state),
        }

    input_path = Path(state.holdings_snapshot_path)
    holdings_status = build_holdings_status(input_path, state.stocks_copy())
    if not holdings_status.get("available"):
        raise ValueError("请先在持仓区域导入 holdings_snapshot.yaml，再归档到决策记忆。")

    with input_path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError("本地持仓快照格式不正确，无法归档。")

    now = china_now_iso()
    snapshot, positions = build_snapshot_from_holdings_snapshot(
        data=data,
        created_at=now,
        trading_date=archive_target_date,
        source="dashboard_holdings_snapshot",
        notes="Archived from dashboard with explicit user confirmation.",
    )
    snapshot_id = insert_portfolio_snapshot(state.trading_memory_db_path, snapshot, positions)
    state.clear_payload_cache()
    memory_status = build_trading_memory_status(state)
    return {
        "ok": True,
        "skipped": False,
        "status": "archived",
        "message": "{} 持仓快照已归档到决策记忆。".format(archive_target_date),
        "snapshot_id": snapshot_id,
        "position_count": len(positions),
        "trading_memory": memory_status,
        "portfolio": build_portfolio_recommendations(state),
    }


def handle_trading_memory_record_portfolio_review(state):
    # type: (DashboardState) -> Dict[str, Any]
    portfolio = build_portfolio_recommendations(state)
    items = portfolio.get("items") if isinstance(portfolio.get("items"), list) else []
    if not items:
        raise ValueError("当前没有可保存的组合复核。")

    summary = portfolio.get("summary") if isinstance(portfolio.get("summary"), dict) else {}
    focus_items = [compact_portfolio_item(item) for item in items if item.get("priority") in ("high", "medium")]
    if not focus_items:
        focus_items = [compact_portfolio_item(item) for item in items[:8]]
    focus_items = focus_items[:16]
    focus_codes = []
    for item in focus_items:
        code = normalize_code(item.get("code"))
        if code and code not in focus_codes:
            focus_codes.append(code)

    now = china_now_iso()
    today = now[:10]
    next_review_at = (datetime.now(CHINA_TZ) + timedelta(days=1)).date().isoformat()
    risk_flags = summary.get("risk_flags") if isinstance(summary.get("risk_flags"), list) else []
    summary_text = build_portfolio_review_summary_text(summary)
    risk_text = "；".join(str(flag) for flag in risk_flags[:8] if flag) or "暂无额外风险提示；按本地规则继续人工复核。"
    latest_snapshot = latest_trading_memory_snapshot_for_review(state)
    related_snapshot_id = latest_snapshot.get("id") if latest_snapshot else ""
    advice = {
        "created_at": now,
        "trading_date": today,
        "source": "dashboard_portfolio_review",
        "author": "ashare_copilot",
        "advice_type": "portfolio_review",
        "title": "组合复核 {}".format(now[:16].replace("T", " ")),
        "summary": summary_text,
        "rationale": "来自本地组合复核面板：观察池/候选/持仓快照/风险参数/决策记忆的只读综合复核。",
        "risk_notes": risk_text,
        "portfolio_state": {
            "generated_at": portfolio.get("generated_at"),
            "summary": summary,
            "holdings_snapshot": portfolio.get("holdings_snapshot") or {},
            "trading_memory": portfolio.get("trading_memory") or {},
            "focus_items": focus_items,
        },
        "market_context": {
            "dashboard_mode": state.mode,
            "time_zone_label": CHINA_TIME_LABEL,
            "watchlist_count": len(state.stocks_copy()),
        },
        "action_plan": {
            "manual_only": True,
            "note": "仅作为本地复核记录，不代表交易指令。",
            "focus_items": [
                {
                    "code": item.get("code"),
                    "name": item.get("name"),
                    "action": item.get("action"),
                    "position_reference": item.get("position_reference"),
                    "next_step": item.get("next_step"),
                }
                for item in focus_items
            ],
        },
        "tags": ["dashboard", "portfolio_review", today] + focus_codes[:12],
        "related_snapshot_id": related_snapshot_id,
        "next_review_at": next_review_at,
    }
    advice_id = insert_advice_record(state.trading_memory_db_path, advice)
    state.clear_payload_cache()
    memory_status = build_trading_memory_status(state)
    return {
        "ok": True,
        "status": "recorded",
        "message": "组合复核已保存到决策记忆。",
        "advice_id": advice_id,
        "next_review_at": next_review_at,
        "trading_memory": memory_status,
        "portfolio": build_portfolio_recommendations(state),
    }


def handle_trading_memory_record_outcome_review(payload, state):
    # type: (Dict[str, Any], DashboardState) -> Dict[str, Any]
    path = Path(state.trading_memory_db_path)
    if not path.exists() or not path.is_file():
        raise ValueError("决策记忆数据库不存在；请先保存一条组合复核或初始化交易记忆。")

    advice_id = safe_int(payload.get("related_advice_id"))
    if advice_id <= 0:
        raise ValueError("缺少要复盘的建议记录。")

    outcome = str(payload.get("outcome") or "").strip()
    execution_quality = str(payload.get("execution_quality") or "").strip() or "手动复盘"
    lessons = str(payload.get("lessons") or "").strip()
    if not outcome:
        raise ValueError("请填写复盘结论。")
    if len(outcome) > 600:
        raise ValueError("复盘结论太长，请控制在 600 字以内。")
    if len(lessons) > 1200:
        raise ValueError("复盘补充太长，请控制在 1200 字以内。")

    advice = find_recent_advice_by_id(path, advice_id)
    if not advice:
        raise ValueError("没有找到这条建议记录，可能已不在最近记录列表中。")

    today = china_now_iso()[:10]
    existing_reviews = list_recent_outcome_reviews(path, limit=50)
    for review in existing_reviews:
        if safe_int(review.get("related_advice_id")) == advice_id and date_prefix_from_text(review.get("review_date")) == today:
            memory_status = build_trading_memory_status(state)
            return {
                "ok": True,
                "status": "already_reviewed",
                "message": "这条建议今天已经记录过复盘。",
                "review_id": review.get("id"),
                "trading_memory": memory_status,
                "portfolio": build_portfolio_recommendations(state),
            }

    now = china_now_iso()
    trading_date = date_prefix_from_text(advice.get("trading_date")) or today
    review = {
        "created_at": now,
        "review_date": today,
        "trading_date": trading_date,
        "related_advice_id": advice_id,
        "related_plan_id": None,
        "outcome": outcome,
        "pnl_amount": None,
        "pnl_pct": None,
        "execution_quality": execution_quality,
        "lessons": lessons,
        "raw_data": {
            "source": "dashboard_outcome_review",
            "manual_only": True,
            "advice_title": advice.get("title") or "",
            "advice_type": advice.get("advice_type") or "",
            "time_zone_label": CHINA_TIME_LABEL,
        },
    }
    review_id = insert_outcome_review(path, review)
    state.clear_payload_cache()
    memory_status = build_trading_memory_status(state)
    return {
        "ok": True,
        "status": "recorded",
        "message": "复盘已写入本地决策记忆。",
        "review_id": review_id,
        "trading_memory": memory_status,
        "portfolio": build_portfolio_recommendations(state),
    }


def find_recent_advice_by_id(path, advice_id):
    # type: (Path, int) -> Dict[str, Any]
    for item in list_recent_advice(path, limit=50):
        if safe_int(item.get("id")) == int(advice_id):
            return item
    return {}


def build_portfolio_review_summary_text(summary):
    # type: (Dict[str, Any]) -> str
    return (
        "高优先 {} 条，中优先 {} 条，候选待复核 {} 条，未匹配持仓 {} 条，"
        "仓位 {:.2f}%，现金 {:.2f}%，记忆匹配 {} 只/{} 条。"
    ).format(
        int(summary.get("high") or 0),
        int(summary.get("medium") or 0),
        int(summary.get("pending_candidates") or 0),
        int(summary.get("unmatched_holdings") or 0),
        normalize_number_or_zero(summary.get("invested_pct")),
        normalize_number_or_zero(summary.get("cash_pct")),
        int(summary.get("memory_matched_codes") or 0),
        int(summary.get("memory_signal_count") or 0),
    )


def latest_trading_memory_snapshot_for_review(state):
    # type: (DashboardState) -> Dict[str, Any]
    memory = build_trading_memory_status(state)
    snapshots = memory.get("snapshots") if isinstance(memory.get("snapshots"), list) else []
    if not snapshots:
        return {}
    today = china_now_iso()[:10]
    for snapshot in snapshots:
        if date_prefix_from_text(snapshot.get("trading_date")) == today:
            return snapshot
    return snapshots[0]


def parse_holdings_csv_text(text, delimiter=""):
    # type: (str, str) -> List[Dict[str, str]]
    return parse_holdings_table_text(text, delimiter)


def normalize_number_or_zero(value):
    # type: (Any) -> float
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not number == number:
        return 0.0
    return round(number, 4)


def build_research_run_status(state):
    # type: (DashboardState) -> Dict[str, Any]
    research = get_research_status(state.db_path)
    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "research": research,
        "recent_runs": list_recent_analysis_runs(state.db_path, limit=5),
        "daily_bar_range": get_daily_bar_date_range(state.db_path),
        "coverage": build_research_coverage(state.db_path),
        "history_job": build_research_expand_job_status(state),
        "pipeline": build_pipeline_status(
            state.pipeline_log_dir,
            state.premarket_report_dir,
            state.external_notes_path,
        ),
    }


def build_schedule_status(task_name, china_time, pipeline_status=None):
    # type: (str, str, Any) -> Dict[str, Any]
    query = query_scheduled_task(task_name)
    status = "registered" if query.get("exists") else "not_registered"
    if query.get("query_error"):
        status = "query_error"
    pipeline = pipeline_status if isinstance(pipeline_status, dict) else {}

    return {
        "generated_at": china_now_iso(),
        "time_zone_label": CHINA_TIME_LABEL,
        "task_name": task_name,
        "target_china_time": china_time,
        "status": status,
        "registered": bool(query.get("exists")),
        "task": query,
        "health": build_schedule_health(status, query, pipeline),
        "preview_command": ".\\register_premarket_task.ps1 -AtChinaTime {} -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata".format(china_time),
        "apply_command": ".\\register_premarket_task.ps1 -AtChinaTime {} -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata -Apply".format(china_time),
        "note": "只读查询 Windows 计划任务；网页不会注册、修改或执行任务。",
    }


def build_schedule_health(status, task, pipeline):
    # type: (str, Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    result_label = schedule_last_result_label(task.get("last_result"))
    latest_log = pipeline.get("latest_log") if isinstance(pipeline.get("latest_log"), dict) else None
    latest_report = pipeline.get("latest_report") if isinstance(pipeline.get("latest_report"), dict) else None
    pipeline_status = str(pipeline.get("status") or "unknown")
    next_run = task.get("next_run_time_china") or ""
    last_run = task.get("last_run_time_china") or ""
    seconds_until_next_run = schedule_seconds_until(next_run)
    countdown_label = schedule_countdown_label(seconds_until_next_run)

    if status == "query_error":
        health_status = "warning"
        title = "定时查询异常"
        message = str(task.get("message") or "无法确认 Windows 计划任务状态。")
    elif status != "registered":
        health_status = "missing"
        title = "未注册自动盘前"
        message = "每日自动盘前流水线不会自动运行；需要手动预览并注册任务。"
    elif result_label == "尚未运行" and not last_run:
        health_status = "waiting"
        title = "等待首次自动运行"
        if countdown_label:
            message = "任务已注册，下一次自动运行时间为 {}（{}）；{}。".format(next_run or "--", CHINA_TIME_LABEL, countdown_label)
        else:
            message = "任务已注册，下一次自动运行时间为 {}（{}）。".format(next_run or "--", CHINA_TIME_LABEL)
    elif result_label == "正在运行" or pipeline_status == "running_or_incomplete":
        health_status = "running"
        title = "自动任务可能正在运行"
        message = "最近流水线日志仍像是在运行或尚未完整结束。"
    elif result_label == "成功" and pipeline_status == "finished":
        health_status = "ready"
        title = "最近自动盘前正常"
        message = "Windows 任务成功，最近流水线日志已结束。"
    elif pipeline_status == "needs_review" or result_label.startswith("需复核"):
        health_status = "warning"
        title = "自动盘前需复核"
        message = "Windows 结果或流水线日志提示异常，请查看最近日志。"
    elif latest_log:
        health_status = "warning"
        title = "有流水线日志，等待下次自动验证"
        message = "任务已注册，但尚未看到一次可确认的自动成功结果。"
    else:
        health_status = "warning"
        title = "等待流水线日志"
        message = "任务已注册，但还没有可读取的盘前流水线日志。"

    return {
        "status": health_status,
        "title": title,
        "message": message,
        "result_label": result_label,
        "pipeline_status": pipeline_status,
        "next_run_time_china": next_run,
        "last_run_time_china": last_run,
        "seconds_until_next_run": seconds_until_next_run,
        "countdown_label": countdown_label,
        "latest_log": compact_file_info(latest_log),
        "latest_report": compact_file_info(latest_report),
    }


def schedule_seconds_until(value):
    # type: (Any) -> Union[int, None]
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    if text.endswith("+08:00"):
        text = text[:-6]
    text = text.replace("T", " ")
    text = text[:19]
    try:
        target = datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=CHINA_TZ)
    except Exception:
        return None
    seconds = int((target - datetime.now(CHINA_TZ)).total_seconds())
    return seconds


def schedule_countdown_label(seconds):
    # type: (Union[int, None]) -> str
    if seconds is None:
        return ""
    if seconds <= 0:
        return "已到或已过计划运行时间，请查看任务结果和流水线日志"
    minutes = int((seconds + 59) / 60)
    if minutes < 60:
        return "距离下次自动盘前约 {} 分钟".format(minutes)
    hours = int(minutes / 60)
    remaining_minutes = minutes % 60
    if remaining_minutes:
        return "距离下次自动盘前约 {} 小时 {} 分钟".format(hours, remaining_minutes)
    return "距离下次自动盘前约 {} 小时".format(hours)


def compact_file_info(info):
    # type: (Any) -> Union[Dict[str, Any], None]
    if not isinstance(info, dict):
        return None
    return {
        "name": info.get("name") or "",
        "updated_at": info.get("updated_at") or "",
        "size_bytes": info.get("size_bytes") or 0,
        "path": info.get("path") or "",
    }


def schedule_last_result_label(value):
    # type: (Any) -> str
    text = str(value or "").strip()
    if not text or text == "--" or text.upper() == "N/A":
        return "--"
    lowered = text.lower()
    if lowered in ("0", "0x0"):
        return "成功"
    if lowered in ("267011", "0x41303"):
        return "尚未运行"
    if lowered in ("267009", "0x41301"):
        return "正在运行"
    if lowered in ("267010", "0x41302"):
        return "已禁用"
    return "需复核 {}".format(text)


def task_scheduler_time_to_china_iso(value):
    # type: (Any) -> Union[str, None]
    text = str(value or "").strip()
    if not text or text == "--" or text.upper() in ("N/A", "NONE", "NEVER"):
        return None
    if "11/30/1999" in text or "1899" in text or "1601" in text:
        return None
    normalized = " ".join(text.replace("上午", "AM").replace("下午", "PM").split())
    for fmt in TASK_SCHEDULER_TIME_FORMATS:
        try:
            local_dt = datetime.strptime(normalized, fmt)
            timestamp = time.mktime(local_dt.timetuple())
            return datetime.fromtimestamp(timestamp, CHINA_TZ).isoformat(timespec="seconds")
        except Exception:
            continue
    return None


def query_scheduled_task(task_name):
    # type: (str) -> Dict[str, Any]
    command = ["schtasks.exe", "/Query", "/TN", str(task_name), "/FO", "CSV", "/V"]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout, stderr = process.communicate(timeout=SCHEDULE_QUERY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            process.communicate()
        except Exception:
            pass
        return {
            "exists": False,
            "query_error": True,
            "message": "计划任务查询超时，请稍后重试或在 Windows 任务计划程序中手动检查。",
            "command": " ".join(command),
        }
    except Exception as exc:
        return {
            "exists": False,
            "query_error": True,
            "message": "计划任务查询失败：{}".format(exc),
            "command": " ".join(command),
        }

    output = decode_command_output(stdout)
    error = decode_command_output(stderr)
    if process.returncode != 0:
        message = (error or output or "任务未注册").strip()
        lowered = message.lower()
        if "cannot find" in lowered or "找不到" in message or "不存在" in message:
            message = "任务未注册。"
        return {
            "exists": False,
            "query_error": False,
            "return_code": process.returncode,
            "message": message,
            "command": " ".join(command),
        }

    rows = parse_csv_output(output)
    if not rows:
        return {
            "exists": False,
            "query_error": True,
            "message": "计划任务查询返回为空。",
            "command": " ".join(command),
            "raw_output": output,
        }

    row = rows[0]
    list_fields = query_scheduled_task_list_fields(task_name)
    # schtasks CSV output does not reliably escape quotes inside Task To Run.
    # Prefer LIST output for the command so paths with spaces stay quoted.
    task_to_run = pick_task_field(list_fields, ("Task To Run",)) or pick_task_field(row, ("Task To Run",))
    if task_to_run:
        row["Task To Run"] = task_to_run
    next_run_time = pick_task_field(row, ("Next Run Time", "下次运行时间"))
    last_run_time = pick_task_field(row, ("Last Run Time", "上次运行时间"))
    return {
        "exists": True,
        "query_error": False,
        "task_name": pick_task_field(row, ("TaskName", "任务名", "任务名称")),
        "status": pick_task_field(row, ("Status", "状态")),
        "next_run_time": next_run_time,
        "next_run_time_china": task_scheduler_time_to_china_iso(next_run_time),
        "last_run_time": last_run_time,
        "last_run_time_china": task_scheduler_time_to_china_iso(last_run_time),
        "last_result": pick_task_field(row, ("Last Result", "上次结果")),
        "task_to_run": pick_task_field(row, ("Task To Run", "要运行的任务", "执行的任务")),
        "schedule_type": pick_task_field(row, ("Schedule Type", "计划类型")),
        "start_time": pick_task_field(row, ("Start Time", "开始时间")),
        "start_date": pick_task_field(row, ("Start Date", "开始日期")),
        "raw_fields": row,
        "command": " ".join(command),
    }


def query_scheduled_task_list_fields(task_name):
    # type: (str) -> Dict[str, str]
    command = ["schtasks.exe", "/Query", "/TN", str(task_name), "/FO", "LIST", "/V"]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout, stderr = process.communicate(timeout=SCHEDULE_QUERY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            process.communicate()
        except Exception:
            pass
        return {}
    except Exception:
        return {}
    if process.returncode != 0:
        return {}
    return parse_list_output(decode_command_output(stdout))


def decode_command_output(data):
    # type: (bytes) -> str
    for encoding in ("utf-8-sig", "mbcs", "gbk", "utf-16"):
        try:
            return data.decode(encoding).strip()
        except Exception:
            continue
    return data.decode("utf-8", errors="replace").strip()


def parse_csv_output(text):
    # type: (str) -> List[Dict[str, Any]]
    if not text:
        return []
    try:
        reader = csv.DictReader(io.StringIO(text))
        return [dict(row) for row in reader]
    except Exception:
        return []


def parse_list_output(text):
    # type: (str) -> Dict[str, str]
    fields = {}  # type: Dict[str, str]
    for line in str(text or "").splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if key:
            fields[key] = value.strip()
    return fields


def pick_task_field(row, names):
    # type: (Dict[str, Any], Any) -> str
    normalized = {}
    for key, value in row.items():
        normalized[str(key or "").strip().lower()] = str(value or "").strip()
    for name in names:
        value = normalized.get(str(name).strip().lower())
        if value:
            return value
    return ""


def build_pipeline_status(log_dir, report_dir, external_notes_path):
    # type: (Union[str, Path], Union[str, Path], Union[str, Path]) -> Dict[str, Any]
    latest_log = latest_file_info(log_dir, "*.log", include_tail=True)
    latest_report = latest_file_info(report_dir, "*.md", include_tail=False)
    latest_notes = file_info(Path(external_notes_path), include_tail=False)
    status = "unknown"
    if latest_log:
        tail_text = "\n".join(latest_log.get("tail", [])).lower()
        if "failed with exit code" in tail_text or "exception" in tail_text or "error" in tail_text:
            status = "needs_review"
        elif "finished" in tail_text or "transcript stopped" in tail_text:
            status = "finished"
        else:
            status = "running_or_incomplete"

    return {
        "status": status,
        "log_dir": str(log_dir),
        "latest_log": latest_log,
        "latest_report": latest_report,
        "latest_external_notes": latest_notes,
    }


def latest_file_info(directory, pattern, include_tail=False):
    # type: (Union[str, Path], str, bool) -> Union[Dict[str, Any], None]
    target = Path(directory)
    if not target.exists() or not target.is_dir():
        return None
    files = [path for path in target.glob(pattern) if path.is_file()]
    if not files:
        return None
    latest = max(files, key=lambda path: path.stat().st_mtime)
    return file_info(latest, include_tail=include_tail)


def file_info(path, include_tail=False):
    # type: (Path, bool) -> Union[Dict[str, Any], None]
    if not path.exists() or not path.is_file():
        return None
    stat = path.stat()
    info = {
        "name": path.name,
        "path": str(path),
        "updated_at": china_iso_from_timestamp(stat.st_mtime),
        "size_bytes": stat.st_size,
    }
    if include_tail:
        info["tail"] = read_tail_lines(path, limit=12)
    return info


def read_tail_lines(path, limit=12):
    # type: (Path, int) -> List[str]
    try:
        with path.open("r", encoding="utf-8", errors="replace") as file:
            lines = file.readlines()
    except Exception as exc:
        return ["读取日志失败：{}".format(exc)]
    cleaned = []
    for line in lines:
        text = " ".join(line.strip().lstrip("\ufeff").split())
        if not text or transcript_noise_line(text):
            continue
        cleaned.append(text)
    return cleaned[-int(limit):]


def transcript_noise_line(text):
    # type: (str) -> bool
    lowered = text.lower()
    return (
        text.startswith("[Y] Yes ")
        or text.startswith("****************")
        or lowered.startswith("windows powershell transcript")
        or lowered.startswith("psedition:")
        or lowered.startswith("start time:")
        or lowered.startswith("end time:")
        or lowered.startswith("username:")
        or lowered.startswith("runas user:")
        or lowered.startswith("configuration name:")
        or lowered.startswith("machine:")
        or lowered.startswith("host application:")
        or lowered.startswith("process id:")
        or lowered.startswith("psversion:")
        or lowered.startswith("pseversion:")
        or lowered.startswith("pscompatibleversions:")
        or lowered.startswith("buildversion:")
        or lowered.startswith("clrversion:")
        or lowered.startswith("wsmanstackversion:")
        or lowered.startswith("psremotingprotocolversion:")
        or lowered.startswith("serializationversion:")
    )


def build_position_message(advice):
    # type: (Dict[str, Any]) -> str
    if advice.get("risk_note"):
        return advice["risk_note"]
    add_shares = int(advice.get("additional_shares") or 0)
    if add_shares <= 0:
        if advice.get("cash_note"):
            return advice["cash_note"]
        return "按当前风险参数暂无可用余量"
    if advice.get("cash_note"):
        return "{}；{}".format("按真实可用资金仍有 {} 股理论余量（非推荐股数）".format(add_shares), advice["cash_note"])
    return "按风险预算仍有 {} 股理论余量（非推荐股数）".format(add_shares)


def build_observation_pool_position_message(advice):
    # type: (Dict[str, Any]) -> str
    notes = []
    if advice.get("risk_note"):
        notes.append(str(advice.get("risk_note")))
    cash_note = str(advice.get("cash_note") or "").strip()
    if cash_note:
        if "不足一手" in cash_note:
            notes.append("可用资金不足一手。")
        elif "限制" in cash_note:
            notes.append("可用资金约束已生效。")
        else:
            notes.append(cash_note)
    notes.append("观察池只做风险测算；推荐买入股数只看今日持仓计划的推荐持仓。")
    return " ".join(item for item in notes if item)


def handle_candidate_review(payload, state, provider, engine, db_path):
    # type: (Dict[str, Any], DashboardState, Any, EventEngine, Union[str, Path]) -> Dict[str, Any]
    action = str(payload.get("action") or "").strip().lower()
    if action not in ("accept", "reject"):
        raise ValueError("action 必须是 accept 或 reject")

    code = normalize_code(payload.get("code"))
    if not code:
        raise ValueError("缺少候选股票代码")

    profile = load_risk_profile(state.risk_profile_path)
    access = market_access_for_code(code, profile, 0)
    if action == "accept" and access.get("restricted"):
        raise ValueError("{} 当前被本地交易权限屏蔽，暂不加入可操作观察池。历史研究结果仍会保留。".format(code))

    candidate = find_candidate_for_review(state.db_path, code, payload.get("run_id"))
    if not candidate:
        candidate = {
            "run_id": int(payload.get("run_id") or 0),
            "code": code,
            "name": str(payload.get("name") or code).strip(),
        }
    run_id = int(candidate.get("run_id") or payload.get("run_id") or 0)
    if run_id <= 0:
        raise ValueError("缺少候选 run_id，请刷新候选列表后重试")

    notes = str(payload.get("notes") or "").strip()
    decision = "accepted" if action == "accept" else "rejected"
    added = False

    if action == "accept":
        stocks = state.stocks_copy()
        if not any(normalize_code(stock.get("code")) == code for stock in stocks):
            previous_stocks = list(stocks)
            stocks.append(candidate_to_watchlist_stock(candidate))
            stocks, _ = enrich_watchlist_names(provider, stocks)
            save_watchlist(state.watchlist_path, stocks)
            state.replace_stocks(stocks)
            refresh_watchlist_runtime(provider, previous_stocks, stocks, engine, state, db_path)
            added = True

    review_id = upsert_candidate_review(
        db_path,
        {
            "run_id": run_id,
            "code": code,
            "name": candidate.get("name") or code,
            "decision": decision,
            "decided_at": china_now_iso(),
            "notes": notes,
            "candidate_snapshot": candidate,
        },
    )

    state.clear_payload_cache()
    candidate_payload = candidate_payload_for_dashboard(state)
    daily_plan_hint = build_candidate_daily_plan_hint(state, code) if action == "accept" else {}
    return {
        "ok": True,
        "review_id": review_id,
        "decision": decision,
        "added_to_watchlist": added,
        "candidate": candidate,
        "daily_plan_hint": daily_plan_hint,
        "stocks": state.snapshot()["stocks"],
        "candidates": candidate_payload["candidates"],
        "metadata": candidate_payload["metadata"],
    }


def handle_portfolio_watchlist_add(payload, state, provider, engine, db_path):
    # type: (Dict[str, Any], DashboardState, Any, EventEngine, Union[str, Path]) -> Dict[str, Any]
    code = normalize_code(payload.get("code"))
    if not code:
        raise ValueError("缺少股票代码")

    stocks = state.stocks_copy()
    if any(normalize_code(stock.get("code")) == code for stock in stocks):
        return {
            "ok": True,
            "added_to_watchlist": False,
            "message": "{} 已在本地观察池。".format(code),
            "stocks": state.snapshot()["stocks"],
            "portfolio": build_portfolio_recommendations(state),
        }

    holding = find_holding_for_watchlist_add(state, code)
    if not holding:
        raise ValueError("没有在当前持仓快照中找到 {}，请刷新持仓状态后重试".format(code))

    previous_stocks = list(stocks)
    stock = holding_to_watchlist_stock(holding, payload)
    stocks.append(stock)
    stocks, _ = enrich_watchlist_names(provider, stocks)
    stock = next((item for item in stocks if normalize_code(item.get("code")) == code), stock)
    save_watchlist(state.watchlist_path, stocks)
    state.replace_stocks(stocks)
    refresh_watchlist_runtime(provider, previous_stocks, stocks, engine, state, db_path)

    return {
        "ok": True,
        "added_to_watchlist": True,
            "message": "{} 已加入本地观察池。".format(code),
        "stock": stock,
        "stocks": state.snapshot()["stocks"],
        "portfolio": build_portfolio_recommendations(state),
    }


def find_holding_for_watchlist_add(state, code):
    # type: (DashboardState, str) -> Union[Dict[str, Any], None]
    normalized = normalize_code(code)
    holdings_status = build_holdings_status(state.holdings_snapshot_path, state.stocks_copy())
    for holding in holdings_status.get("positions", []):
        if normalize_code(holding.get("code")) == normalized:
            return holding
    return None


def holding_to_watchlist_stock(holding, payload):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    code = normalize_code(holding.get("code") or payload.get("code"))
    return {
        "code": code,
        "name": str(payload.get("name") or holding.get("name") or code).strip(),
        "cost_price": normalize_number_or_zero(holding.get("cost_price")),
        "stop_loss": 0,
        "target_price": 0,
        "planned_buy_price": 0,
        "planned_sell_price": 0,
        "position": int(normalize_number_or_zero(holding.get("position"))),
        "notes": "持仓补入观察",
    }


def find_candidate_for_review(db_path, code, run_id):
    # type: (Union[str, Path], str, Any) -> Union[Dict[str, Any], None]
    normalized = normalize_code(code)
    target_run_id = int(run_id or 0)
    for item in list_latest_candidates(db_path, limit=100):
        if normalize_code(item.get("code")) != normalized:
            continue
        if target_run_id and int(item.get("run_id") or 0) != target_run_id:
            continue
        return item
    return None


def candidate_to_watchlist_stock(candidate):
    # type: (Dict[str, Any]) -> Dict[str, Any]
    return {
        "code": normalize_code(candidate.get("code")),
        "name": str(candidate.get("name") or candidate.get("code") or "").strip(),
        "cost_price": 0,
        "stop_loss": 0,
        "target_price": 0,
        "planned_buy_price": 0,
        "planned_sell_price": 0,
        "position": 0,
        "notes": "候选样本跟踪",
    }


def build_candidate_daily_plan_hint(state, code):
    # type: (DashboardState, str) -> Dict[str, Any]
    normalized = normalize_code(code)
    stock = state.get_stock(normalized)
    if not stock:
        return {
            "code": normalized,
            "status": "missing",
            "has_draft": False,
            "message": "已记录候选决定，但暂未在本地观察池中找到该股票。",
        }

    quote = state.quote_for(normalized)
    price = normalize_number_or_zero(quote.get("latest_price"))
    if price > 0:
        message = "已跟踪为本地样本。候选本身已参与每日排序；跟踪记录只用于本地记录，不会直接改变推荐持仓。只有进入今日持仓计划推荐持仓行时，才生成买入价格和股数。"
        status = "observation_pool"
    else:
        message = "已跟踪为本地样本。等待 QMT 快照或实时行情后参加每日排序；跟踪记录本身不等于推荐持仓。"
        status = "wait_quote"

    return {
        "code": normalized,
        "status": status,
        "has_draft": False,
        "latest_price": price,
        "planned_buy_price": 0,
        "planned_sell_price": 0,
        "message": message,
        "suggestion": {},
    }


def normalize_watchlist_payload(payload):
    # type: (Dict[str, Any]) -> List[Dict[str, Any]]
    values = payload.get("stocks")
    if not isinstance(values, list):
        raise ValueError("stocks 必须是列表")

    stocks = []  # type: List[Dict[str, Any]]
    seen = set()
    for index, item in enumerate(values):
        if not isinstance(item, dict):
            raise ValueError("第 {} 行不是有效股票对象".format(index + 1))
        stock = normalize_stock(item, index + 1)
        code = stock["code"]
        if code in seen:
            raise ValueError("重复股票代码：{}".format(code))
        seen.add(code)
        stocks.append(stock)

    if not stocks:
        raise ValueError("至少保留一只观察池股票")
    return stocks


def normalize_stock(item, row_number):
    # type: (Dict[str, Any], int) -> Dict[str, Any]
    code = normalize_code(item.get("code"))
    if not code:
        raise ValueError("第 {} 行缺少股票代码".format(row_number))
    if "." not in code or len(code.split(".")[0]) != 6:
        raise ValueError("股票代码格式应类似 300059.SZ 或 600000.SH：{}".format(code))

    stock = {
        "code": code,
        "name": str(item.get("name") or code).strip(),
        "cost_price": 0,
        "stop_loss": 0,
        "target_price": 0,
        "planned_buy_price": 0,
        "planned_sell_price": 0,
        "position": 0,
        "notes": str(item.get("notes") or "").strip(),
    }

    for field in EDITABLE_NUMERIC_FIELDS:
        stock[field] = normalize_number(item.get(field), field, row_number)

    return stock


def normalize_code(value):
    # type: (Any) -> str
    code = str(value or "").strip().upper()
    if not code:
        return ""
    if "." not in code and len(code) == 6:
        if code.startswith(("5", "6", "9")):
            return code + ".SH"
        return code + ".SZ"
    return code


def stock_board_for_code(code):
    # type: (Any) -> str
    normalized = normalize_code(code)
    symbol = normalized.split(".")[0]
    if normalized.endswith(".SZ") and symbol.startswith("30"):
        return "创业板"
    if normalized.endswith(".SH") and symbol.startswith("688"):
        return "科创板"
    if normalized.endswith(".BJ"):
        return "北交所"
    return "主板/ETF"


def restricted_boards_from_profile(profile):
    # type: (Dict[str, Any]) -> List[str]
    raw = (profile or {}).get("restricted_boards")
    if isinstance(raw, (list, tuple, set)):
        values = raw
    elif raw:
        values = [raw]
    else:
        values = []
    result = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def market_access_for_code(code, profile, current_shares=0):
    # type: (Any, Dict[str, Any], Any) -> Dict[str, Any]
    board = stock_board_for_code(code)
    restricted_boards = restricted_boards_from_profile(profile)
    restricted = board in restricted_boards
    shares = int(normalize_number_or_zero(current_shares))
    reason = ""
    if restricted:
        reason = "{}暂未开通，屏蔽新增买入型建议。".format(board)
        if shares > 0:
            reason = "{}暂未开通，保留已有持仓/卖出复核，不给新增买入建议。".format(board)
    return {
        "board": board,
        "restricted": restricted,
        "restricted_boards": restricted_boards,
        "current_shares": shares,
        "can_buy": not restricted,
        "can_show": (not restricted) or shares > 0,
        "reason": reason,
    }


def market_access_filter_summary(profile, filtered_count=0):
    # type: (Dict[str, Any], int) -> Dict[str, Any]
    boards = restricted_boards_from_profile(profile)
    return {
        "restricted_boards": boards,
        "filtered_count": int(filtered_count or 0),
        "message": "已按当前交易权限屏蔽：{}".format("、".join(boards)) if boards else "",
    }


def suppress_buy_side_for_restricted_access(advice, access):
    # type: (Dict[str, Any], Dict[str, Any]) -> Dict[str, Any]
    if not access.get("restricted"):
        advice["market_access"] = access
        return advice
    blocked = dict(advice)
    blocked["market_access"] = access
    blocked["additional_shares"] = 0
    blocked["shares_by_cash"] = 0
    blocked["cash_limited"] = True
    blocked["cash_note"] = access.get("reason") or "当前交易权限不支持新增买入。"
    return blocked


def normalize_number(value, field, row_number):
    # type: (Any, str, int) -> Union[int, float]
    if value is None or value == "":
        return 0
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("第 {} 行 {} 必须是数字".format(row_number, field))
    if number < 0:
        raise ValueError("第 {} 行 {} 不能为负数".format(row_number, field))
    if field == "position":
        return int(number)
    return round(number, 4)


def save_watchlist(path, stocks):
    # type: (Union[str, Path], List[Dict[str, Any]]) -> None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {"stocks": stocks}
    with target.open("w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, allow_unicode=True, sort_keys=False, default_flow_style=False)


def parse_args():
    # type: () -> argparse.Namespace
    parser = argparse.ArgumentParser(description="AShare Copilot 本地网页看板")
    parser.add_argument("--mock", action="store_true", help="使用本地模拟行情")
    parser.add_argument("--host", default="127.0.0.1", help="本地看板监听地址")
    parser.add_argument("--port", type=int, default=8765, help="本地看板端口")
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST), help="watchlist.yaml 路径")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 事件数据库路径")
    parser.add_argument("--risk-profile", default=str(DEFAULT_RISK_PROFILE), help="risk_profile.yaml 路径")
    parser.add_argument("--trading-memory-db", default=str(DEFAULT_TRADING_MEMORY_DB), help="交易记忆 SQLite 路径")
    parser.add_argument("--premarket-news-config", default=str(DEFAULT_PREMARKET_NEWS_CONFIG), help="盘前新闻配置 YAML 路径")
    parser.add_argument("--external-notes", default=str(DEFAULT_EXTERNAL_NOTES), help="最新外部新闻线索 YAML 路径")
    parser.add_argument("--pipeline-log-dir", default=str(DEFAULT_PIPELINE_LOG_DIR), help="每日盘前流水线日志目录")
    parser.add_argument("--premarket-report-dir", default=str(DEFAULT_PREMARKET_REPORT_DIR), help="盘前 Markdown 报告目录")
    parser.add_argument("--holdings-snapshot", default=str(DEFAULT_HOLDINGS_SNAPSHOT), help="只读持仓快照 YAML 路径")
    parser.add_argument("--trading-calendar", default=str(DEFAULT_TRADING_CALENDAR), help="A 股交易日历 YAML 路径")
    parser.add_argument("--schedule-task-name", default=DEFAULT_SCHEDULE_TASK_NAME, help="每日盘前 Windows 计划任务名称")
    parser.add_argument("--schedule-china-time", default=DEFAULT_SCHEDULE_CHINA_TIME, help="计划任务目标北京时间，格式 HH:mm")
    parser.add_argument("--cooldown", type=int, default=60, help="同类提醒冷却秒数")
    parser.add_argument("--interval", type=float, default=1.2, help="mock 行情刷新间隔秒数")
    parser.add_argument("--mock-ticks", type=int, default=0, help="mock 行情轮数，0 表示持续运行")
    parser.add_argument("--qmt-port", type=int, default=0, help="QMT xtdata 行情端口，通常可留空")
    parser.add_argument("--live-holdings", action="store_true", help="QMT read-only holdings polling")
    parser.add_argument("--holdings-refresh-interval", type=int, default=30, help="Holdings polling interval seconds, minimum 10")
    parser.add_argument("--live-activity", action="store_true", help="Opt-in read-only QMT order/trade activity polling; requires --live-holdings")
    parser.add_argument("--activity-refresh-interval", type=int, default=120, help="Read-only activity polling interval seconds, minimum 60")
    parser.add_argument("--holdings-userdata", default=str(DEFAULT_QMT_USERDATA), help="MiniQMT userdata path")
    parser.add_argument("--holdings-account-index", type=int, default=1, help="QMT account index for read-only holdings")
    parser.add_argument("--holdings-account-type", default="STOCK", help="QMT account type for read-only holdings")
    parser.add_argument("--research-notes", default=str(DEFAULT_RESEARCH_NOTES), help="structured local research notes YAML path")
    return parser.parse_args()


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
                setattr(
                    sys,
                    name,
                    io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", line_buffering=True),
                )
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
