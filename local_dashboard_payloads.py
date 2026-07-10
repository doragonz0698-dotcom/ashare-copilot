from typing import Any, Dict


def build_direct_dashboard_state(mode="direct"):
    # type: (str) -> Any
    """Build a dashboard state object without starting the HTTP server or QMT provider."""
    import dashboard

    stocks = dashboard.load_watchlist(dashboard.DEFAULT_WATCHLIST)
    state = dashboard.DashboardState(
        stocks=stocks,
        mode=mode,
        db_path=dashboard.DEFAULT_DB,
        watchlist_path=dashboard.DEFAULT_WATCHLIST,
        risk_profile_path=dashboard.DEFAULT_RISK_PROFILE,
        trading_memory_db_path=dashboard.DEFAULT_TRADING_MEMORY_DB,
        premarket_news_config_path=dashboard.DEFAULT_PREMARKET_NEWS_CONFIG,
        external_notes_path=dashboard.DEFAULT_EXTERNAL_NOTES,
        research_notes_path=dashboard.DEFAULT_RESEARCH_NOTES,
        pipeline_log_dir=dashboard.DEFAULT_PIPELINE_LOG_DIR,
        premarket_report_dir=dashboard.DEFAULT_PREMARKET_REPORT_DIR,
        holdings_snapshot_path=dashboard.DEFAULT_HOLDINGS_SNAPSHOT,
        trading_calendar_path=dashboard.DEFAULT_TRADING_CALENDAR,
        schedule_task_name=dashboard.DEFAULT_SCHEDULE_TASK_NAME,
        schedule_china_time=dashboard.DEFAULT_SCHEDULE_CHINA_TIME,
        live_holdings_enabled=False,
    )
    state.set_status("direct", "本地直构建：未启动网页服务、未连接 QMT 行情订阅、未调用 AI")
    return state


def build_direct_dashboard_payloads():
    # type: () -> Dict[str, Any]
    """Return the same core payload family that decision reports read from HTTP."""
    import dashboard
    from ai.readiness import build_ai_readiness_status

    state = build_direct_dashboard_state()
    return {
        "state": state.snapshot(),
        "daily_plan": dashboard.build_daily_holding_plan_cached(state),
        "analysis_context": dashboard.build_analysis_context(state),
        "external_notes": dashboard.build_external_notes_status(state.external_notes_path, state.research_notes_path),
        "premarket": dashboard.build_premarket_readiness_cached(state),
        "trading_memory": dashboard.build_trading_memory_status(state),
        "holdings": dashboard.build_holdings_status_cached(state),
        "ai_readiness": build_ai_readiness_status(),
        "source": {
            "type": "direct_local_payloads",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "calls_ai": False,
            "broker_action": False,
        },
    }


def build_direct_goal_payloads(deep_research=False):
    # type: (bool) -> Dict[str, Any]
    """Return the goal-audit payload family without requiring the HTTP dashboard."""
    import dashboard
    from research_coverage import build_research_coverage

    state = build_direct_dashboard_state()
    payloads = {
        "goal": dashboard.build_goal_progress(state),
        "state": state.snapshot(),
        "holdings": dashboard.build_holdings_status_cached(state),
        "premarket": dashboard.build_goal_premarket_readiness(state),
        "source": {
            "type": "direct_local_goal_payloads",
            "read_only": True,
            "starts_http_server": False,
            "starts_qmt_provider": False,
            "calls_ai": False,
            "broker_action": False,
        },
    }
    if deep_research:
        payloads["research_coverage"] = build_research_coverage(state.db_path)
    return payloads


def build_direct_daily_plan():
    # type: () -> Dict[str, Any]
    return build_direct_dashboard_payloads().get("daily_plan") or {}
