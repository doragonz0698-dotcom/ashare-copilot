# Decisions

## 2026-12-26 · Use Baostock in a separate Linux SQLite DB

Use `baostock_sync.py` (unadjusted daily bars, `adjustflag=3`, volume converted to hands, true China Mon-Fri dates) writing to `ashare_baostock.sqlite3` instead of appending into legacy `ashare_copilot.sqlite3`. Legacy QMT bars had a -1 day LA-timezone date offset; keeping databases separate preserves the historical archive untouched and prevents mixed-offset bars. Automated weekday post-close sync (`ashare-daily-sync.timer`, Mon-Fri 18:30 Asia/Shanghai) is strictly read-only market data ingestion with no broker, account, or AI execution.

## 2026-12-26 · Retire DFZQ QMT

punctum runs native offline research and simulation. Preserve old adapters and account evidence as historical material only. Never restore automatic premarket work or invoke PowerShell from Linux. Keep all non-trading and evidence constraints.

Last updated: 2026-08-28 (Mainland China time / Beijing time)

## Durable Decisions

### Daily Premarket Scheduler Is Opt-In While Disabled

Decision: The Windows Scheduled Task `AShareCopilotPremarket` must remain disabled until the user explicitly asks to restore automatic daily premarket runs.

Rationale: The user asked to cancel automatic cmd launch. Keeping the task disabled prevents unattended cmd/PowerShell windows and prevents the premarket pipeline from running on a schedule when the operator expects manual control.

Update: At Beijing `2026-08-28 08:34`, `AShareCopilotPremarket` was disabled and verified with `Get-ScheduledTask` as `State=Disabled`. This scheduling change did not run the pipeline, call AI, query QMT accounts/orders/trades, handle credentials, or create any broker action.

### Report Library Logic Is A Separate Read-Only Module

Decision: Report-library scanning, document-kind classification, account-review summary extraction, safe report path validation, and report preview truncation belong in `dashboard_report_library.py`, not inline in `dashboard.py`.

Rationale: `dashboard.py` is already too large and mixes live QMT state, web routing, plan generation, postmarket jobs, caches, and report indexing. The report library is a pure local `reports/` read surface with no QMT/AI/trading side effects, so it can be isolated safely and tested independently. Keeping this boundary prevents future report-filter fixes from further bloating the dashboard controller.

Update: At Beijing `2026-07-11 03:23`, `/api/report-library` and `/api/report-document` were kept on the same response contract while delegating to `dashboard_report_library.py`. Direct module smoke testing and Python compile passed, and the trading-wrapper safety scan found no blocked trading function names.

### Current Reminder Default Is Selected Alerts, Held Risk Is Separate

Decision: The dashboard's current reminder surface must default to selected/recommended holding-plan alerts only. Real held-position risk alerts remain available, but they must be accessed through a separate `持仓风控` view or a separated grouped view, and must not be presented as selected recommendations.

Rationale: The user uses the selected holding plan as the current operation surface. Showing a held-only stock beside selected recommendations makes it look like the system is recommending another buy or expanding the plan. Held-only alerts are still useful for profit-taking, downside, and cost/risk monitoring, but their meaning is different and must stay visually separate.

Update: At Beijing `2026-07-10 09:59`, the dashboard asset version became `20260710-event-split-current`, and the frontend event-filter migration became `20260710-event-split-recommended-default` so old mixed browser state resets to the selected-alert default. The backend event archive remains intact for reports and postmarket review.

### Activity Failure Default Target Is Today, Not A Stale Evidence Report Date

Decision: When `activity_failure_report.py` runs without an explicit `--date`, its diagnostic target date must be the current China date from `china_today()`. Older evidence-report dates may be preserved as reference fields, but they must not decide whether the current activity snapshot is current-day evidence.

Rationale: A stale activity evidence report can carry an older trading date, such as `2026-07-06`. If the failure diagnostic uses that date as the default target, the old snapshot can be incorrectly labeled `current_day_snapshot_available` on a later date. That blurs historical activity archives into current-day order/trade evidence.

Update: At Beijing `2026-07-10 09:45`, `activity_failure_report.py` began writing `target_date_source=china_today` and `activity_evidence_report_trading_date`. The regenerated report correctly classifies the `2026-07-06` snapshot as `snapshot_date_mismatch` for target `2026-07-10`.

### Postmarket Status Must Show Current Official Plan Separately From Old Drafts

Decision: The postmarket review status endpoint may keep the previous completed trading day as its default review target before today's close, but it must also expose the latest frozen official holding-plan target through `current_official_plan_postmarket` when that date differs.

Rationale: A protected non-official draft from a previous trading day can be validly blocked from rerun, but that blocker must not make today's official plan look like it has no postmarket window or no review state. The user needs to see both: the old draft is preserved and blocked, while today's formal learning is simply not due until the postmarket window.

Update: At Beijing `2026-07-10 09:29`, `/api/local-jobs/postmarket-review` still reports the default `2026-07-09` draft as blocked, and now also reports `current_official_plan_postmarket.target_postmarket_date=2026-07-10` with `postmarket_learning_due_status=not_due_before_postmarket_window`. The frontend renders that note in the same postmarket status line. This is status-only and does not call AI, query QMT accounts, or create trading activity evidence.

### Intraday Live Plan Status Is Separate From The Official Frozen Plan

Decision: The dashboard live holding-plan table must keep separate fields for the official frozen plan and the intraday comparison table. The frozen plan can be available and AI reviewed, while the live table remains non-official and only used for quote-trigger comparison, reminders, and later review.

Rationale: The user needs one trusted official morning artifact and one live operating surface. If the live table overwrites the official status, the page can incorrectly say the plan is pending even when the frozen plan is already AI reviewed. If the live table is marked official, a changing intraday recomputation can look like the formal plan.

Update: At Beijing `2026-07-10 09:14`, `/api/daily-plan` now reports `live_plan_*` fields alongside `official_plan_*` fields. Current expected status is `ai_status=ok`, `decision_status=intraday_draft_with_official_frozen_plan`, `official_plan_available=true`, `official_plan_ai_status=ok`, and `official_plan=false`. `holding_plan_snapshot.py` now syncs snapshot summary status from the top-level AI/decision fields so future frozen-plan files do not keep stale pending summary fields.

### Dashboard QMT Subscription Uses A Local Keepalive In Web Mode

Decision: The web dashboard QMT provider should subscribe without calling `xtdata.run()` from the dashboard background process, and the normal launcher should prefer QMT `pythonw.exe` when available.

Rationale: The dashboard is a long-running local web process, not a one-shot probe. Relying on a console-bound process or `xtdata.run()` in that context made startup fragile and could surface unwanted console windows. A local keepalive loop is enough for the dashboard subscription while preserving the existing no-trading boundary.

Update: At Beijing `2026-07-10 09:14`, `dashboard.py` creates `QmtXtDataProvider(..., use_xtdata_run=False)` and `open_dashboard.ps1` prefers `D:\DFZQxtqmt_client_real_win64\bin.x64\pythonw.exe` when it exists. `qmt_probe.py` and standalone provider use cases can still rely on their own probe/run behavior.

### Official Postmarket Learning Requires A Gate Beyond AI OK

Decision: `ai_review.status=ok` is not enough to make a postmarket review an official learning sample. The package must pass a separate official-review gate that checks the due window, target-date premarket plan, scenario review targets, AI quality status, and whether the AI text itself rejects formal learning.

Rationale: A model response can be syntactically valid while saying the evidence is low-confidence or unsuitable for formal learning. If the system writes that sample into memory only because the API call succeeded, it teaches the future ranking loop from a sample the reviewer explicitly rejected.

Update: At Beijing `2026-07-10 08:20`, `postmarket_review.py` added `build_official_postmarket_review_gate()` and downgraded the existing `2026-07-09` report to a draft. The gate failed because the target-date premarket plan and scenario review targets were missing, and the AI summary explicitly said the review should not be a formal learning sample. `dashboard.py` now treats reports with a failed gate as non-official even when `ai_status=ok`.

Update: At Beijing `2026-07-10 08:38`, the dashboard also blocks ordinary reruns for an existing non-official postmarket draft whose hard official-gate failures require new inputs. `/api/local-jobs/postmarket-review` now returns `rerun_blocked=true`, `can_run_ai_review=false`, and `can_write_memory=false` for the current `2026-07-09` draft, and the POST start path rejects the same case with HTTP 400 before any job starts. This prevents repeated AI calls from being mistaken for a way to make an evidence-deficient draft official.

### Current Reminder Default Is Core Recommendation Only

Decision: The current reminder panel must default to core recommendation reminders only. Real held-only positions can still appear as held-risk alerts, but only after the user deliberately views held-risk or mixed scope, and the labels must say they are not today's recommendations.

Rationale: The user uses the page for live operating decisions. A held-only cost/risk alert can look like a buy recommendation if it is shown in the same first view. The system must keep safety/risk monitoring for actual holdings while preventing the recommendation surface from expanding into every held or watched name.

Update: At Beijing `2026-07-10 08:25`, `web/app.js` bumped the event-filter migration to `20260710-event-scope-strict-default`, changed the mixed filter label to `推荐+持仓风控`, and badges held-only rows as `真实持仓风控（非推荐）`. `web/index.html` serves the strict asset version `20260710-event-scope-strict`.

### Completion Audit Summary Is A View, Not New Evidence

Decision: `run_goal_completion_audit.ps1 --direct --summary` is the operator-facing way to read remaining goal-completion gaps. It must summarize unresolved warning/missing checks from the same read-only audit output; it must not create new evidence, hide blockers, call AI, query broker accounts, or imply that warning items are completed.

Rationale: The full completion-audit JSON/matrix is useful for proof, but too large for quick operational status. The user needs to see whether the system is usable and exactly which items still block "complete" without scrolling through thousands of lines.

Update: At Beijing `2026-07-10 06:51`, `goal_completion_audit.py` added `--summary`. Verified direct summary output is `ready 11 / warning 3 / missing 0`, with open keys `current_activity_evidence`, `historical_activity_coverage`, and `postmarket_review_memory`. The summary uses the same read-only evidence as the full audit and preserves the safety disclaimer.

Update: At Beijing `2026-07-10 07:00`, the same summary became visible on the dashboard goal page through `/api/goal-completion-summary`. The web card is cached and assembled from current dashboard read-only payloads; it does not start a broker probe, create activity evidence, call AI, or trigger trades. Verified web output matches the CLI summary: `overall=warning`, `ready=11`, `open=3`, with open keys `current_activity_evidence`, `historical_activity_coverage`, and `postmarket_review_memory`.

Update: At Beijing `2026-07-10 07:18`, the summary began exposing blocker attribution rather than just generic warning text. Each unresolved check now carries `blocker_type`, `blocker_label`, `blocker_owner`, `can_code_complete_now`, and `blocking_reason`. The current three blockers are explicitly classified as QMT/broker read-only activity channel, historical activity archive-window accumulation, and the Beijing `15:30` postmarket learning time gate; all three have `can_code_complete_now=false`, preserving the rule that code must not fabricate missing evidence or time-window completion.

Update: At Beijing `2026-07-10 07:26`, the summary began exposing base-loop usability separately from full objective completion. The current state is `overall=warning`, `ready=11`, `open=3`, `base_loop_usable=true`, `open_code_completable_count=0`, and `open_external_or_timing_count=3`. The dashboard must phrase this as `基础闭环可用` while still preserving the warning state, because external QMT/broker activity evidence, historical activity samples, and the postmarket learning window remain uncompleted. This prevents a yellow total-completion card from being misread as "the dashboard cannot be used today" while also preventing a usable base loop from being misreported as full completion.

Update: At Beijing `2026-07-10 10:09`, the web summary refresh was throttled. `dashboard.py` uses `GOAL_COMPLETION_SUMMARY_CACHE_SECONDS = 300`, and `web/app.js` refreshes the card every `300000` ms. This keeps the deep read-only audit available without making the dashboard re-run it every minute. The result values and open checks are unchanged; cache throttling is not evidence completion.

Update: At Beijing `2026-07-10 10:23`, live reminder inserts and read-only status-poll updates were changed to preserve the `goal_completion_summary` cache. Manual actions that change plan/account state still clear caches. This prevents active market reminders from making the heavy completion-audit view recalculate repeatedly, without hiding or completing the remaining open checks.

### Failed Activity Connect Probe Is A Service Gap, Not No-Activity Evidence

Decision: A failed connect-only XtTrader activity preflight must be treated as an account-activity service/login/permission gap. It must not be interpreted as no orders, no trades, no cancels, no failed entrusts, or complete sellable-share evidence. After a fresh failed connect-only probe, the next action should shift to QMT/broker support or login-mode/service checks rather than repeatedly running long activity probes.

Rationale: The local interface can expose current-day read methods while the running QMT account-activity service is still unavailable. In that state, quote monitoring and holdings/cash analysis can remain usable, but enhanced委托/成交 calibration is blocked. Repeating long probes adds noise and can make stale diagnostics look like current evidence.

Update: At Beijing `2026-07-10 05:24`, the interface report showed current-day `query_stock_orders` and `query_stock_trades` but no local historical backfill method. A connect-only preflight tried both `userdata_mini` and `userdata`; all `4` attempts returned `connect_result=-1`. `activity-recovery-plan-latest.yaml` now reports `blocked_by_account_activity_service`, and `decision_chain_audit.py` now points to support/login-mode checks after a fresh failed preflight instead of recommending another immediate probe.

Update: At Beijing `2026-07-10 05:51`, `goal_completion_audit.py` next actions were aligned with this boundary. The current-day activity warning now tells the user to keep using labeled `inferred_activity` for the base loop and wait for QMT/broker read-only activity channel recovery before calibration. The historical activity warning says the `1/20` archive window can only be filled with real read-only archives or verified backfill; it must not be completed by synthetic status files or code inference.

Update: At Beijing `2026-07-10 07:33`, the copy-ready QMT support request was refreshed from the latest activity recovery plan, latest connect-only probe, and latest interface-capability report. `qmt_support_request.py` now prefers those fresh diagnostics over stale embedded failure data, so the support request shows `blocked_by_account_activity_service`, `connection_probe_attempt_count=4`, `current_day_snapshot_available=False`, and historical archive progress `1/20`. This keeps the external escalation material current while preserving the boundary that a support request is not activity evidence and does not ask for trading execution permission.

Update: At Beijing `2026-07-10 07:42`, the support request became a first-class report-library document kind. The dashboard now labels it `QMT支持请求`, sorts the Markdown ahead of YAML, and exposes a dedicated `QMT支持请求` filter. The copy message was also regenerated with normal Chinese text so it can be sent directly to the business manager/QMT support. This improves operator usability but does not change the evidence boundary: the support request is still not order/trade evidence and does not authorize or implement trading actions.

### Same-Day Postmarket Learning Is Due Only After 15:30

Decision: A target-date postmarket learning sample is not due on the same Beijing trading date until `15:30`. Before that window, generated postmarket files for the target date are local draft/preflight packages only; they are not overdue official learning samples and must not be written into formal learning memory.

Rationale: The project can pre-build package structure before the close, but official learning requires the completed session, postmarket review timing, AI success, evidence gates, and memory-write guards. Treating `target_date == china_today()` as due all day confuses a valid pre-window draft with a missing official review.

Update: At Beijing `2026-07-10 08:02`, the dashboard local postmarket-review job status began exposing this timing rule directly. `/api/local-jobs/postmarket-review` now returns `postmarket_due`, `postmarket_learning_due_status`, `postmarket_learning_ready_after`, `can_run_ai_review`, `can_write_memory`, existing report paths, `official_review`, and `ai_status`. Dashboard-triggered runs with `write_memory=true` are rejected when the target is not due, before any job starts. The frontend renders the due state and disables the button when `can_run_ai_review=false`. This is a status/protection layer only; it does not run AI automatically, create learning memory, query QMT activity, or change the full completion audit state.

Update: At Beijing `2026-07-10 05:15`, `decision_chain_audit.py` and `dashboard.py` were aligned on this rule. `decision_chain_audit.py` now returns `postmarket_due=false` for same-day target packages before `15:30`, and `/api/goal-progress` shows `postmarket_learning = warning / 未到盘后` for target `2026-07-10` instead of describing the pre-window AI-skipped draft as a missing learning sample.

### Premarket Frozen Plan Readiness Is Separate From Calibration Warnings

Decision: `premarket_freeze_and_brief` should prove the target-date frozen plan, AI gate, and scenario contract. Broader premarket warnings from external notes or read-only order/trade calibration must remain visible, but they must not make the frozen plan itself look incomplete.

Rationale: The user needs to know whether today's official premarket plan can be used. If external/news freshness or QMT activity calibration warnings are projected onto the frozen-plan item, the dashboard falsely suggests the plan/brief failed even when the plan, AI review, and scenario contracts are ready. Activity evidence already has separate current/historical warning cards and must stay there.

Update: At Beijing `2026-07-10 05:45`, `goal_completion_audit.py` stopped downgrading `premarket_freeze_and_brief` from ready to warning solely because `goal:premarket` is yellow. `/api/premarket-readiness` now labels this state `正式盘前计划可用，校准待复核`, and direct completion audit now reports `premarket_freeze_and_brief=ready`, total `ready=11`, `warning=3`, `missing=0`.

### Incomplete Activity Archives Are Calibration Gaps, Not Base Postmarket Blockers

Decision: The base postmarket package may be ready when the historical activity archive window is incomplete, provided the package visibly carries the activity-history gap, the not-no-activity policy, inferred-activity labels, and the historical activity source contract.

Rationale: The project has a two-layer activity design. The base loop uses the frozen plan, intraday triggers, and postmarket holdings/cash/available/cost changes to form explicitly labeled `推断` activity. Read-only委托/成交 snapshots and historical archives are stronger calibration evidence when available, but missing or incomplete archives must not block盘前计划、盘中触发记录、盘后复盘包, or learning-readiness structure. They also must not be interpreted as no orders, no trades, no cancels, or no action.

Update: At Beijing `2026-07-10 03:26`, `postmarket_review.py` was changed to embed the latest historical activity contract report into target-date postmarket drafts. `reports/postmarket/2026-07-10.json` now aligns the local activity-history window with the latest archive index: local days `1`, required days `20`, contract days `1`, index days `1`, and `contract_matches_local_window=true`. Direct audit now reports `postmarket_official_learning_contract=ready` while `historical_activity_coverage` and `postmarket_learning_readiness` remain warnings.

Update: At Beijing `2026-07-10 03:32`, `postmarket_learning_readiness.py` was aligned with the same source rule. Readiness now summarizes the archive window from the latest historical activity contract report, so `postmarket-learning-readiness-latest.yaml` no longer reports a stale `contract_matches_local_window=false` after the postmarket package is fixed. The warning remains because the learning window is not due and the archive policy is still only `1/20`.

Update: At Beijing `2026-07-10 03:35`, `preopen_control_report.py` was rerun for `2026-07-10` so the opening handoff and dashboard preopen API carry the same current archive window. The handoff now says historical activity sample pool `1/20` with `10` codes, `10` orders, and `22` trades. This keeps the preopen report as a current control surface without treating historical archives as complete evidence.

### Postmarket Reports Use Latest Completed Trading Day

Decision: Postmarket account reports and postmarket review jobs default to the latest completed trading day, not the newest frozen holding-plan artifact.

Rationale: A frozen holding plan can be stale while the account has a newer completed trading session. Using the stale plan as the date anchor can write a new close report under the wrong date. The frozen plan date remains useful evidence context, but report dating must follow market-session completion.

Update: At Beijing `2026-07-10 01:36`, `dashboard.py` added a latest-completed-trading-day helper. At Beijing 2026-07-10 before the market open, the postmarket target resolves to `2026-07-09` with source `previous_completed_trading_day`, while latest frozen holding-plan date `2026-07-08` remains context only. The generated account report was written to `reports/postmarket/2026-07-09.account-review.md/.json`, and its postmarket snapshot/advice were preserved as trading-memory snapshot `#4` and advice `#13`.

Update: At Beijing `2026-07-10`, trading-memory archive status adopted the same target-date rule. The dashboard now exposes `archive_target_date` and `target_snapshot_archived`, uses the target date in the archive command and archive action, and no longer treats `latest_snapshot_today=false` after midnight as proof that the previous trading day snapshot is missing. Verified state: `archive_target_date=2026-07-09`, `target_snapshot_archived=true`, and dashboard status `review_due` rather than `can_archive`.

### Report Library Is For Reports, Not Internal Locks

Decision: The dashboard report document library should surface human-review documents first and should not list internal daily point-lock files.

Rationale: Same-day point locks under `reports/daily_plan_levels` are audit artifacts for the selected holding-plan engine. They are not portfolio reports or postmarket reviews; showing them above the actual reports makes the document library feel broken.

Update: At Beijing `2026-07-10 01:36`, `/api/report-library` filters out `reports/daily_plan_levels`. The files remain on disk for debugging and audit, but the dashboard library now starts with the 2026-07-09 account-review Markdown and JSON.

Update: At Beijing `2026-07-10 04:18`, `/api/report-library` began assigning `document_kind`, `document_kind_label`, and `sort_priority` to report files. `account_review` documents now sort before postmarket reviews, holding plans, premarket briefs, preopen controls, and diagnostics; the frontend also has a dedicated `收盘报告` filter. This keeps the first screen focused on durable user reports such as `postmarket/2026-07-09.account-review.md`, while readiness and diagnostic files remain available but lower priority.

Update: At Beijing `2026-07-10 04:25`, `/api/report-library` added `latest_account_review`, a read-only summary extracted from the newest local `.account-review.json` report. The dashboard renders it as a top card with total asset, position ratio, floating P/L, today-bought mark-to-market estimate, order/trade counts, net buy amount, tomorrow actions, and data-basis warnings. This summary is a convenience view over an existing document, not a fresh account read, not an AI review, and not broker-confirmed realized P/L.

Update: At Beijing `2026-07-10 10:34`, report-library filters began matching `document_kind` in addition to legacy directory categories. The visible filters are now aligned with how reports are sorted: `活动/诊断` includes activity evidence and activity diagnostics, `目标/依据` includes objective/cross-evidence decision reports, and `盘后复盘` includes postmarket review/readiness while `收盘报告` remains the account-review filter. This is a navigation/display rule only; it does not create new evidence or change report content.

### Official Plan Supersedes Local Fixed-Reference Manifest

Decision: A target-date official current-account plan supersedes the local fixed-reference manifest; the fixed-reference manifest is only a requirement for fallback local-reference days.

Rationale: The fixed-reference manifest exists to freeze a local AI-reviewed reference when the official account plan is not yet ready. Once target-date official artifacts exist, have AI `ok`, pass holdings-quality/schema gates, and have a matching premarket brief, an older `fixed-reference-manifest-latest.json` must not downgrade readiness or drag the dashboard back to fallback semantics.

Update: At Beijing `2026-07-10 02:28`, `decision_chain_audit.py` marks `preopen_fixed_reference_manifest` ready with `manifest_not_required_when_official_ready=True` when `preopen-control-latest.json` says the official target artifacts are ready. `preopen_control_report.py` also ignores latest fixed-reference manifests whose `trading_date` does not match the control target date.

### Superseded Holdings Retry Is Historical, Not A Current Blocker

Decision: A read-only holdings retry failure becomes historical diagnostic context when the target-date official account plan and current holdings/cash quality are ready, when a newer successful holdings refresh exists, or when the retry date does not match the control report target date.

Rationale: Retry logs are useful audit evidence, but an old exhausted retry can mislead the user if it is displayed as the latest current blocker after the system has recovered. Current operation must be governed by target-date readiness and current successful refresh evidence; stale failures should remain visible only as history.

Update: At Beijing `2026-07-10 03:55`, `preopen_control_report.py` began marking such retry records as `superseded=true`, `current_relevance=historical_diagnostic_only`, `display_as_current=false`, and `blocks_current_plan=false`. `decision_chain_audit.py` now exposes these fields in the preopen opening-handoff evidence. The current 2026-07-10 report keeps the 2026-07-06 exhausted retry visible but labels it historical and superseded by current holdings/cash ready, official account plan ready, a newer successful holdings refresh, and date mismatch.

### Activity Snapshot Availability Is Not Target-Day Evidence

Decision: Activity evidence must distinguish a snapshot file existing from a target-day-valid委托/成交 snapshot. Only the target-day validity field can support current-day activity claims.

Rationale: A stale GUI export or read-only activity snapshot can be useful history, but it must not be read as today's orders, trades, cancellations, unfilled orders, no-action evidence, or sellable-share proof. The project already treats missing activity as a gap; the UI and audits must not reintroduce ambiguity by saying `current snapshot true` when the snapshot date is old.

Update: At Beijing `2026-07-10 04:04`, `dashboard.py` added `activity_target_snapshot_available` and `activity_snapshot_matches_target`, while preserving `activity_snapshot_available` as file-exists semantics. `decision_chain_audit.py` now reports `快照文件`, `目标日快照`, and `快照日期`; the dashboard goal activity card uses the same wording. Current proof is `activity_snapshot_available=true`, `activity_target_snapshot_available=false`, `activity_snapshot_matches_target=false`, and `activity_snapshot_date=2026-07-06`.

Update: At Beijing `2026-07-10 04:39`, the account-review report path adopted the same target-date rule. `build_account_report_activity_summary()` now sets `buy_amount`, `sell_amount`, `net_buy_amount`, and today-bought mark-to-market P/L to `null`/unavailable when the activity snapshot date differs from the report trading date, while preserving old values only as `raw_*` diagnostics. The report-library summary card uses the same status so a stale `2026-07-06` activity export cannot be displayed as `2026-07-09` net buy or today-bought P/L.

### Current Alert Panel Is Scoped To Recommended Or Held Names

Update: At Beijing `2026-07-10 07:52`, the user-facing reminder surface was renamed again for clarity. `推荐/持仓提醒` was still easy to misread as "everything visible is a recommendation"; the dashboard now labels the entry and panel `核心推荐/持仓风控`, labels the default filter `核心推荐`, labels the held-only filter `持仓风控`, and renders card badges as `核心推荐`, `核心推荐+持仓`, or `真实持仓风控`. This is display-only and preserves the same `recommended_or_held_plan` scope: core recommended rows are today's action candidates, while non-core actual holdings remain visible only for risk/cost monitoring.

Update: At Beijing `2026-07-10 07:08`, the held-only branch was tightened by event meaning, not just by code. A non-core real holding can stay visible for cost/downside/risk monitoring, but held-only `planned_buy` events are suppressed from `/api/state.events` and from the frontend fallback filter because they look like add/buy recommendations. Verified after restart: visible reminders dropped from `10` to `9`; recommendation-related reminders stayed `7`; real-held risk reminders became `2`; hidden observation/extension/history reminders became `23`; the previous `000776.SZ planned_buy` held-only row is no longer visible.

Update: At Beijing `2026-07-10 06:44`, the default visual filter was tightened to recommendation-related reminders. `web/app.js` now starts with `eventFilter=recommended`, performs a one-time localStorage migration from old implicit `all` defaults through `eventFilterDefaultVersion=20260710-recommended-default`, and labels the summary `当前筛选: 推荐相关（真实持仓风控需手动切换）`. `web/index.html` makes `推荐相关` the first active filter, renames `当前可见` to `全部当前`, and bumps the served app asset to `20260710-recommended-event-default`. This keeps real-held risk reminders available without making them look like new recommended buys on first open.

Update: At Beijing `2026-07-10 06:05`, the scope is now counted and displayed by meaning, not just filtered by code. `/api/state.event_scope` exposes `recommended_related_event_count`, `held_risk_event_count`, `other_current_event_count`, `recommended_code_count`, `held_code_count`, and `held_only_code_count`; the frontend summary line shows `推荐相关 X · 真实持仓风控 Y`. This makes held-only rows explicitly risk/cost monitoring, not new recommended buys.

Decision: The dashboard `提醒事件` panel is a current-operation surface and must only show events for core recommended rows or actual held/sellable positions.

Rationale: The local event archive can keep full watchlist / observation-pool history for research and postmarket review, but showing those rows as live reminders makes stale observation alerts look like current portfolio work. The broader 15-row selected plan is a review set, not all of it is a current operation set. The user should not have to manually distinguish first-phase watchlist alerts or extension-review names from today's recommended/held holdings.

Update: At Beijing `2026-07-10`, this boundary was tightened from all 15 selected-plan rows to `recommended_or_held_plan`. `dashboard.py` now includes a row in the event scope only when it is `plan_core` or has actual position/sellable/current shares. `web/app.js` applies the same fallback filter and labels the panel `推荐/已持仓`. Verified after restart: raw reminders `32`, visible reminders `10`, hidden observation/extension/history reminders `22`, and no visible event code outside core-recommended plus actual-held scope. Non-core real holdings can still appear for cost/downside/risk monitoring.

Update: At Beijing `2026-07-10 02:58`, this boundary was made resilient to background cache clears. Live holdings/status refresh can clear the normal cached daily-plan payload, so `dashboard.py` now remembers the latest successful daily-plan event scope outside `payload_cache`. `/api/state` falls back to that scope and keeps filtering to recommended-or-held codes instead of returning pending or broad observation-pool reminders. Verified after one holdings-poll/cache-clear wait: `source=latest_successful_daily_plan`, scope `13`, visible reminders `10`, hidden reminders `22`, and no visible out-of-scope event codes.

Update: At Beijing `2026-07-10 03:50`, visible reminder events gained explicit scope labels. `/api/state.event_scope` now carries `code_scope`, visible events carry `event_scope_label` / `event_scope_reason`, and the dashboard cards render `推荐`, `推荐+持仓`, or `真实持仓`. This keeps the broader risk-monitoring rule transparent: non-core real holdings can still appear, but observation-only names must remain hidden.

Update: At Beijing `2026-07-10`, the frontend made the same boundary visually explicit. `提醒事件` now has filters for `当前可见`, `推荐相关`, and `真实持仓风控`, and the default list groups visible events into recommendation-related reminders versus real-held-position risk reminders. This is a display-only interpretation layer over the existing `recommended_or_held_plan` scope; it does not delete archive events, broaden recommendations, query QMT accounts/activity, or create broker actions.

Update: At Beijing `2026-07-10 05:38`, the user-facing entry and panel title were renamed from `提醒事件` to `推荐/持仓提醒`, and `/api/state.event_scope` now reports `source=cached_daily_plan`, `scope_generated_at`, and `recommended_count` on the main cached-plan path. This keeps the visible surface aligned with the decision: it is not the full event archive, and it is not limited to the 8 core recommendations because non-core real holdings still need risk/cost reminders.

Update: At Beijing `2026-07-09`, this boundary moved down one layer. `/api/state` now returns selected-plan-scoped `events` plus `event_scope` metadata, instead of forcing every frontend consumer to remember to filter the raw event stream. The frontend still keeps its own fallback filter and displays hidden observation/history counts. The raw SQLite archive remains broad for research and postmarket review; this is API/display scoping only and does not delete events or create broker actions.

Update: At Beijing `2026-07-09 11:58`, `/api/state` stopped building the daily plan inline. It uses the cached selected plan when available; before the plan is cached, it hides raw events instead of falling back to broad observation-pool events. `open_dashboard.ps1` now checks `/api/health` for startup readiness so the launcher does not use a heavy state/planning request as a health check. Verified QMT-mode state: 15 selected-plan rows, 9 visible selected-plan reminders, 26 hidden observation/history reminders, and no visible out-of-plan event codes.

Update: At Beijing `2026-07-06 16:08`, `web/app.js` now waits for `精选持仓计划`, filters visible events to current plan codes, and shows how many observation/history events were hidden. `web/index.html` adds an event-scope label, `web/styles.css` styles the scope and symbol line, and `dashboard.py` applies the same selected-plan filter to `今日待办` and analysis-context recent events. The event archive remains full-fidelity; this is display and context scoping only, not deletion or broker action.

### Reports And Reviews Must Be Document-First

Decision: All generated reports, postmarket reviews, and account review outputs must be preserved as local documents and surfaced through a dashboard document library.

Rationale: A review that only appears as a temporary page state cannot support learning, accountability, or next-day adjustment. The source of truth should be local files under `reports/`, with the dashboard acting as a viewer and generator. Account review reports must state their data basis: current holding floating P/L, today-bought mark-to-market estimate, activity snapshot summary, and missing realized-P/L basis must remain separate instead of being collapsed into a single misleading daily profit/loss number.

Update: At Beijing `2026-07-10 02:16`, the latest completed trading day account review was regenerated as `reports/postmarket/2026-07-09.account-review.md/.json` and exposed in `/api/report-library`. It reports current holding floating P/L `-7788.30`, today-bought mark-to-market estimate `-5161.00`, `10` orders, `22` trades, and a tomorrow adjustment checklist. The same report keeps strict realized P/L as a data gap because the activity snapshot does not include broker-confirmed realized-P/L fields.

Update: At Beijing `2026-07-06 15:58`, `dashboard.py` added read-only report library APIs and a read-only postmarket account report generator. `web/index.html`, `web/app.js`, and `web/styles.css` added the `报告文档库` left-rail view, report filters, document list, preview, and `生成收盘报告` action. The first account report was generated as `reports/postmarket/2026-07-06.account-review.md` and `.json`, with current holding floating P/L `-2035.30` and today-bought mark-to-market estimate `-503.00`. This is reporting and local learning evidence only: no broker execution, account credential handling, order placement, cancellation, or OpenAI call was added.

### Selected Holding Plan Is Advice And Evidence, Not A Line Editor

Decision: `精选持仓计划` must be a compact recommendation-and-evidence workbench, not an editable reminder-line table.

Rationale: The user's objective is not to manually set buy/sell/risk lines and then operate from scratch. The product must use holdings, available shares, cash, quotes, candidate breadth, and evidence scoring to present a small portfolio decision surface. The row-level evidence card is the valuable part; manual controls that ask the user to `套用` or `保存` lines create noise and make the system feel like an extra spreadsheet. Recommendation rows must distinguish held vs unheld names, show `上行处理` and `下行减仓` for existing positions, and make non-core rows review/trim context rather than additional buy prompts.

Update: At Beijing `2026-07-09 11:40`, selected-plan point levels became trading-date locked. `dashboard.py` writes `reports/daily_plan_levels/YYYY-MM-DD.json`, row payloads include `daily_plan_level_lock`, and the frontend shows a lock line in `系统建议`. Live quotes may change trigger state but must not recompute buy/upside/downside levels during the same date. The same update adds structured `price_action_logic`: non-held recommended rows say when to review buy observation; held rows say exactly what to do if price rises to the upside line, falls to the downside line, or remains between them. This is a manual advisory and trigger-comparison contract only; it does not create orders or broker instructions.

Update: At Beijing `2026-07-09 11:40`, input-quality wording was corrected. A latest-valid holdings/cash reference is no longer rendered as complete absence, but it also cannot satisfy today's cash/sellable constraints. If today's QMT holdings snapshot is invalid or empty, buy rows keep price-only observation and zero buy shares/value. Evidence text distinguishes `今日约束未确认（已有最近有效参考）` from true missing data and distinguishes restored global external/research inputs from per-stock industry/company mapping gaps.

Update: At Beijing `2026-07-06 14:10`, `web/index.html`, `web/app.js`, and `web/styles.css` changed `精选持仓计划` from a 13-column line-setting table to a 4-column view: `标的`, `持仓状态`, `系统建议`, and `依据/缺口/结论`. Visible bulk line-setting controls and dead line-input/save code paths were removed. Copy outputs now say `系统建议` / `建议点位`. This remains advisory and read-only: no broker action, order, cancel, order/trade query, credential path, or OpenAI call was added.

Update: At Beijing `2026-07-06 14:34`, the selected-plan evidence chain was corrected so row evidence is rebuilt after cash allocation and sellable-size enrichment. Current-day read-only委托/成交 snapshots now serve as intraday cross-check and post-close review/calibration evidence; if a row has no same-day activity match, that is review context rather than an automatic blocker. False missing gaps for current cash or current-day activity snapshots are suppressed in the card and copied text. Verification showed `/api/daily-plan` with `15` rows, cash `93835.34`, activity `current_day_snapshot`, `10` orders, `22` trades, and no false cash/activity gap rows. This did not add broker actions, orders, cancels, credential handling, or OpenAI calls.

Update: At Beijing `2026-07-06 15:02`, selected-plan price handling was corrected so current QMT quote, current holding cost, and today's sellable quantity take precedence over stale watchlist observation lines. Manual stop/buy/sell/target lines that are obviously stale relative to the current snapshot are ignored for the day's recommendation, returned as `stale_manual_lines`, and shown only as a compact diagnostic. Frontend refresh now preserves the last good plan while a new refresh is pending or fails. Verification for `515880.SH 通信ETF国泰` showed latest `0.757`, cost `0.8051`, sellable `61200`, stale lines `1.525/1.589/1.658` ignored, upside `0.771`, and downside `0.734 / 61200`. This remains advisory and read-only: no broker actions, orders, cancels, credential handling, or OpenAI calls were added.

### Frozen Plan Preview Must Show Buy Boundaries And Trim Rules Together

Decision: Any frozen/core holding-plan preview must show that it is not a one-click buy-all list, and must display the trim/reduction path in the same surface as the buy observation lines.

Rationale: A recommendation surface that lists only `buy price / shares / value` can push the user into over-diversifying without seeing the intended small-seat portfolio boundary. The product must not rely on later explanations to correct that. The visible contract is: recommended holdings target `<=8`, total review `<=15`, extended review rows are candidates/observation only, buy quantities are observation upper bounds, and if real holdings exceed roughly `8-10` names the next action is to stop new buys and trim after T+1 sellability by extended-review, weak evidence, overweight, or broken-risk-line priority.

Update: At Beijing `2026-07-06 13:33`, `web/app.js` and `web/styles.css` were updated so the frozen preview title says it is not a one-click buy-all list, action text says `买入观察线 / 上限`, downside exits say `下行风控/减仓线`, the card includes a visible operation-boundary box, and copied daily-plan/analysis-context text carries the same trim rule. This remains display/advisory only: no broker action, order, cancel, order/trade query, or credential path was added.

### Desktop Launcher Owns Stale Dashboard Recovery

Decision: The normal desktop launcher should restart a stale local dashboard process and start the replacement with live read-only holdings enabled.

Rationale: The user-facing failure mode can be confusing: QMT quotes and stored holdings still look alive, but a dashboard process started before `--live-holdings` is enabled cannot reuse the read-only account session for activity refresh, and `/api/daily-plan` can become unavailable. A double-click app entrypoint should recover that state instead of silently reconnecting to the stale process. The safe recovery is narrow: stop only the process owning the dashboard port when it looks like this project's `dashboard.py` under the configured QMT Python path, then start a fresh hidden dashboard with `-LiveHoldings`.

Update: At Beijing `2026-07-06 13:07`, `open_dashboard.ps1` gained `-ForceRestart`, `launcher/AShareCopilotLauncher.cs` was changed to call `open_dashboard.ps1 -Browser msedge.exe -ForceRestart -LiveHoldings`, and `AShare Copilot.exe` was rebuilt. Verification showed the desktop-launched dashboard at `http://127.0.0.1:8765/`, QMT mode `running`, live holdings enabled with a valid `10`-position snapshot, and `/api/daily-plan` returning `15` rows with `8` core recommended seats. This remains read-only: no orders, cancels, broker actions, order/trade query, password handling, or OpenAI call is introduced.

### Local App Packaging Uses A Thin Launcher

Decision: The first Windows app package is a thin local launcher exe, not a portable bundled installer.

Rationale: A full portable bundle would either duplicate QMT's Python/runtime assumptions or hide the fact that the user still needs the local QMT client open and logged in. The safer first package is `AShare Copilot.exe`: it lives in the project folder, finds `open_dashboard.ps1`, starts the dashboard with hidden PowerShell, and opens Edge. This gives the user a normal double-click entrypoint without copying QMT binaries, storing credentials, adding broker-control paths, or changing the read-only dashboard workflow.

Update: At Beijing `2026-07-06 12:42`, `launcher/AShareCopilotLauncher.cs` and `build_launcher.ps1` were added, and `AShare Copilot.exe` was built in the project root.

### Left Navigation Owns Every Sub-Board

Decision: Every major dashboard sub-board should have a dedicated left-rail navigation item, grouped by workflow area.

Rationale: Broad buckets made the product feel unfinished and forced the user to hunt inside long pages. The left rail is now the primary information architecture: Workflow, Account/Plan, Research/Sample, and Monitor/Memory groups route to individual panels such as pre-open control, goal progress, holdings, selected holding plan, sample review, candidate pool, research run, premarket brief, quote monitor, event list, and decision memory. The `all` view remains for full inspection only.

Update: At Beijing `2026-07-06 12:42`, `web/index.html`, `web/app.js`, and `web/styles.css` were updated with grouped navigation, per-panel view routes, and category accent styling.

Update: At Beijing `2026-07-06 15:38`, `盘后复盘` was added as its own left-rail route and mapped to the existing postmarket review/memory panel. The panel title is now `盘后复盘与决策记忆`. This preserves the rule that every major sub-board must be reachable directly; postmarket review must not be hidden only under `决策记忆`.

### Holding Plan Generation Must Leave An Archive And Ledger

Decision: Every formal or draft holding-plan generation must leave a local immutable artifact copy and a machine-readable generation ledger row.

Rationale: A plan that overwrites the current JSON/Markdown without a durable record cannot support later review or self-learning. The safe design is file-level evidence, not broker control: copy generated JSON/Markdown into `reports/holding_plan/archive/<trading-date>/<run-id>.json|md`, append `reports/holding_plan/generation-ledger.jsonl`, and record hashes, AI status/model, row counts, quality status, source snapshot metadata, and no-trading safety flags. If a target file is overwritten, the previous target is backed up under the same archive date before replacement.

Update: At Beijing `2026-07-06 12:16`, this rule was implemented in `holding_plan_snapshot.py` and verified with a temporary direct generation. The existing official `2026-07-06` AI-reviewed manual plan was backfilled as run `2026-07-06-10-20-00-08-00-ai-reviewed-manual-plan-backfill`. The ledger is evidence memory only: it does not call AI by itself, query QMT, submit orders, cancel orders, stage orders, or write trading-memory records.

### Dashboard Helper Avoids Codex Chrome Native Host Popups

Decision: The project dashboard helper should open the local dashboard with Edge by default instead of the Windows default browser.

Rationale: The remaining visible `cmd.exe` popup after sidecar fixes was traced to the Codex Chrome plugin native host, not to AShare Copilot. Using the default browser can route the dashboard URL through a Chrome profile with the Codex extension enabled and spawn the native host. Opening Edge avoids that plugin path while leaving the dashboard server and QMT quote process unchanged.

Update: At Beijing `2026-07-06 12:16`, `open_dashboard.ps1` gained a `-Browser` parameter defaulting to `msedge.exe`. If Edge is unavailable it falls back to the Windows default browser and prints a warning.

### QMT GUI Export Is A Read-Only Activity Evidence Fallback

Decision: QMT client GUI data-export CSV files for `委托` and `成交` may be imported as same-day activity evidence when the direct XtTrader order/trade polling channel times out.

Rationale: The user verified in the QMT client that the strategy-trade data-export window can select holdings, orders, and trades. This is a different channel from the Python `XtQuantTrader.query_stock_orders` / `query_stock_trades` path: direct API polling may time out while GUI export still works. The safe local design is to let QMT write CSV files and let AShare Copilot parse them into the existing `trading_activity_snapshot.yaml` contract with `source=qmt_gui_csv_export`. The importer reads only local files, records sanitized file metadata, marks `queries_qmt_api=false`, and cannot submit orders, cancel orders, stage orders, call AI, read credentials, or create broker actions.

Update: At Beijing `2026-07-06 11:29`, real QMT GUI export files were imported successfully with `10` orders, `22` trades, and `10` codes. File names that contained account-like digits were masked in snapshot/status/archive metadata before the evidence was kept.

### Live Account Polling Runs Outside The Dashboard Process

Decision: Read-only holdings polling and read-only order/trade activity polling should run as standalone sidecars during live sessions instead of being embedded in the dashboard web process.

Rationale: During the live QMT session, the quote dashboard stayed healthy while account/activity reads could be slow or time out. Decoupling the polling loops keeps `http://127.0.0.1:8765/` responsive and lets holdings and activity evidence fail independently. The current live sidecars are `holdings_poll_sidecar.py` for `holdings_snapshot.yaml` and `activity_poll_sidecar.py` for `trading_activity_refresh_status.yaml` / `trading_activity_snapshot.yaml`. Both are read-only: no AI calls, no broker actions, no orders, no cancels, and no credentials.

Update: At Beijing `2026-07-06 11:39`, `activity_poll_sidecar.py` was changed so its child activity probe and GUI CSV import subprocesses use Windows no-window creation flags. Sidecar polling should not create visible one-second console popups; use the maintained sidecar path instead of ad-hoc visible `cmd` launchers.

Update: At Beijing `2026-07-06 11:48`, the same no-window child process rule was applied to `holdings_poll_sidecar.py`. The old standalone holdings sidecar process was stopped so its in-memory pre-fix code could no longer flash child consoles. During live sessions, prefer dashboard-native `--live-holdings` for future automatic refresh rather than ad-hoc shell launchers that spawn per-refresh child consoles.

### Activity Polling Is Explicit Opt-In Enhanced Evidence

Decision: Automatic read-only QMT order/trade activity polling may exist, but it must remain an explicit opt-in (`--live-activity`) and must not be enabled by default with the base holdings loop.

Rationale: The user wants to know whether委托/成交 can be refreshed automatically after the read-only holdings path proved usable. This is useful for enhanced calibration and postmarket inference checks, but it is more sensitive than holdings/cash/sellable quantity. The safe design is to reuse the existing read-only holdings account session, poll only `query_stock_orders` and `query_stock_trades`, write `trading_activity_snapshot.yaml` plus refresh status, and expose the polling state in the dashboard. The feature must not archive every poll by default, call AI, submit/cancel orders, create broker instructions, or convert missing/empty activity evidence into a claim that no orders or trades occurred.

### QMT Dashboard Startup Should Poll Holdings By Default

Decision: Normal QMT dashboard startup should enable `--live-holdings` by default, with an explicit opt-out for maintenance or mock runs.

Rationale: The read-only holdings path proved usable during the live session, and the user's workflow needs current cash, positions, and sellable quantities without repeatedly pressing the manual refresh button. The polling thread only reads holdings/asset/positions and writes the local snapshot; it does not query orders/trades, call AI, create broker actions, order, cancel, or store credentials. Existing running dashboards remain unchanged until restart, so live market interruption is still a user-controlled operational step.

### Holdings Readiness Is Separate From Activity Readiness

Decision: Treat a successful read-only holdings/asset/position refresh as valid current account basis even if the separate activity/order-trade probe is unavailable.

Rationale: At Beijing `2026-07-06 10:08`, the dashboard `只读刷新持仓` path refreshed `holdings_snapshot.yaml` with `8` positions, cash `473843.04`, market value `170684.00`, and total asset `644527.04`, while later activity connection probing could still return `connect_unavailable`. The project must distinguish these layers: holdings/cash/sellable quantity can support the formal account-plan gate, while orders/trades/activity snapshots remain enhanced calibration evidence only. Neither path may create broker actions, orders, cancels, or trading instructions.

### XtTrader Connect Failure Is Diagnosed Before Subscribe Or Query Layers

Decision: Treat a nonzero `XtQuantTrader.connect()` result as a lower-level account-query-channel failure, not as a holdings/query/parser issue.

Rationale: The official ThinkTrader/XtQuant `xttrader` flow creates the API instance with a `userdata_mini` path, starts the API environment, connects to MiniQMT, and only then subscribes accounts or runs asset/position/order/trade queries. The current local failure returns `-1` at `connect()` for both `userdata_mini` and `userdata`, so changing subscribe/query order cannot fix the present blocker. It should be escalated as QMT login mode, permission, or local account-service exposure while keeping the project read-only.

Update: At Beijing `2026-07-06 09:45`, `positions_probe.py` and `providers/qmt_readonly_holdings_provider.py` were also corrected to write `cost_price` from `avg_price` when available and fall back to `open_price` for older QMT Python objects. This improves local analysis only and does not read orders/trades or create any broker action.

### Guarded Holdings Retry Is Separate From Official Refresh

Decision: A before-open retry loop may repeatedly run the read-only holdings/cash/sellable refresh, but it must not run the official AI refresh or overwrite official artifacts by itself.

Rationale: The user needs something practical before the `2026-07-06 09:30` Beijing open if QMT account-service access becomes available only after login, restart, or closer to market open. Retrying the read-only account-quality step is useful, but merging that retry with official AI refresh would make failures and successful account reads harder to audit. The safe split is: retry holdings first; only after holdings quality is ready, run the official refresh explicitly.

Update: At Beijing `2026-07-05 21:17`, `run_preopen_holdings_retry.ps1` was added. It requires `-ConfirmReadAccount`, writes `reports/preopen/holdings-retry-latest.json`, and records `read_only=True`, `queries_orders_or_trades=False`, `calls_ai=False`, `broker_action=False`, and `official_refresh_performed=False`. `preopen_control_report.py`, the dashboard, and `decision_chain_audit.py` now surface and audit the retry status.

### Premarket Decision-Basis Addendum Completes Visibility, Not Official Readiness

Decision: When the main target-date premarket report is stale but the AI-reviewed local reference has valid row-level decision-basis chains, generate a separate `reports/premarket/YYYY-MM-DD.decision-basis.md` addendum and expose it through the pre-open control report/dashboard.

Rationale: The user needs a before-open surface that explains why rows and point levels exist. A separate addendum avoids overwriting or mislabeling the official current-account premarket report while still making the local reference usable for manual review. The addendum is explanation-only: `manual_only=True`, `broker_instruction=False`, no QMT write, no account query, no order, no cancel, and no official-plan upgrade.

Update: At Beijing `2026-07-05 20:20`, the `2026-07-06` addendum has `15/15` valid decision-basis chains and is exposed as `summary.local_reference_files.premarket_decision_basis_addendum`. `decision_chain_audit.py` now accepts this addendum as the visible premarket report package for `formal_decision_basis_chain_package` while the broader goal continues to keep current holdings/cash/sellable quality, official refresh, activity calibration, and post-close learning as separate gates.

### Opening Handoff Is An Operating Card, Not A New Plan

Decision: `opening_handoff` should be the first-read pre-open operating card, but it must not create a new recommendation layer or make a local reference official.

Rationale: The user needs a simple place to know what to do before the open, while the system must preserve the distinction between usable local reference, official current-account plan, activity calibration, and postmarket learning. A handoff card reduces cognitive load without hiding missing evidence or changing the underlying plan.

Update: At Beijing `2026-07-05 19:36`, `preopen_control_report.py` writes `summary.opening_handoff`, the dashboard renders it via `renderPreopenOpeningHandoff()`, and current proof is `status=warning`, `manual_local_reference=ready`, `official_account_plan=missing`, `activity_calibration=warning`, `postmarket_learning=ready`, `manual_only=True`, and `broker_action=False`.

Update: At Beijing `2026-07-05 19:40`, `decision_chain_audit.py` added `preopen_opening_handoff_contract`, and `goal_completion_audit.py` now uses it as proof for `today_open_base_loop`. The contract fails if the handoff loses its gates, hides required activity inference, permits broker action, or marks a non-official local reference as an official account plan.

Update: At Beijing `2026-07-05 20:01`, the handoff added the fifth gate `historical_activity_sample_pool` plus `historical_activity_sample`. This shows local read-only activity archive coverage such as `0/20` distinct days in the first screen. The audit now fails if the gate disappears, if missing archives stop being labelled "not no-activity proof", or if an incomplete archive window is marked ready. This remains enhanced calibration context only and does not block the base loop.

### Recommended-Seat Boundary Is Separate From Official Account Readiness

Decision: `selected_holding_plan_boundary` should prove that the recommended holding-plan seats are capped and separated from the observation/sample pool; it should not be dragged down by whether the current target-date plan is official.

Rationale: The user objected that watchlist size and recommended position size were being mixed together. That product boundary is different from the account-quality gate. The system can prove that recommendations are capped, subtractive, and not a mirror of the watchlist even while the formal current-account plan remains blocked by holdings/cash/sellable quality.

Update: At Beijing `2026-07-05 19:28`, `goal_completion_audit.py` now judges `selected_holding_plan_boundary` from `recommendation_boundary` and `holding_recommendation_contract`, with `goal:holding_plan` kept as background evidence. Current proof: `selected_holding_plan_boundary=ready`, total audit counts `ready=6 / warning=2 / missing=6`, while formal AI artifacts and premarket freeze/brief remain missing.

### Multi-Evidence Readiness Is Separate From Activity And Learning Completion

Decision: `multi_evidence_basis` should prove the multi-evidence structure and row-level review coverage, while current QMT activity evidence and postmarket learning samples remain separate objective gates.

Rationale: The user needs the system to be more than a price scanner before the open, and that structural requirement can be satisfied even when read-only activity evidence or post-close learning is not yet available. Mixing those gaps into the multi-evidence status made the evidence structure look incomplete even after the actual 11-check row package was ready. The gaps must stay visible, but in their own cards.

Update: At Beijing `2026-07-05 19:22`, `decision_chain_audit.py` now checks row evidence against the actual 11 fixed checks and reports unresolved counts separately; `goal_completion_audit.py` no longer lets the background `goal:decision_basis` activity/learning warning drag `multi_evidence_basis` down. Current proof: `cross_evidence=ready`, `multi_evidence_basis=ready`, total audit counts `ready=5 / warning=3 / missing=6`, with formal account plan, holdings/cash/sellable quality, activity evidence, and postmarket learning still incomplete.

### Row-Level Cross Evidence Must Be Fully Materialized

Decision: The 11-part pairwise evidence model must be generated as actual row-level `cross_evidence_checks`, not only backfilled as a matrix/default audit surface.

Rationale: The user wants the system advantage to come from broad sample/evidence reasoning, not from a normal price scanner. If the extra five checks exist only in summaries, AI and postmarket review can still miss the concrete row-level questions for macro, policy, earnings, historical activity, and liquidity/fundamental confirmation.

Update: At Beijing `2026-07-05 19:14`, `analysis/decision_evidence.py` now produces all 11 row-level checks inside `build_cross_evidence_checks()`. `analysis/decision_basis_contract.py` advanced to `2026-07-05-decision-basis-cadence-v4` and requires all 11 fixed checks plus the AI active-context expansion row. Direct proof shows local sample `required=11`, `checks=11`, `matrix=11`; decision-chain audit reports the basis contract, decision-basis chain, formal pairwise package, and point basis all ready. This remains manual-review evidence context only and does not create broker actions or official account readiness.

### Holding-Plan Panel Shows Fixed Local Reference Without Making It Official

Decision: When the effective official account plan is unavailable, the holding-plan panel may show an AI-reviewed `.draft` local reference as the fixed pre-open reference, but it must label it as non-official and keep formal account-plan gates missing.

Rationale: The user needs a stable plan before the open, not a live table that keeps changing with quotes. At the same time, the system must not pretend a local reference is the formal current-account plan when same-day holdings/cash/sellable quality has not passed.

Update: At Beijing `2026-07-05 19:01`, `dashboard.py` added `fixed_reference_available`, `fixed_reference_mode`, `local_reference_fallback`, `official_path`, and `local_reference_path`. `web/app.js` now renders preview rows for both official and local-reference modes, adds a non-official warning for local references, and labels copied context accordingly. Current proof uses `reports/holding_plan/2026-07-06.draft.json` as `fixed_reference_mode=local_reference`, with AI `ok`, `8` preview rows, `7` core rows, and `23` scenarios. Formal-account checks still remain missing until holdings/cash/sellable quality passes.

### Today-Open Delivery Status Separates Usable Base Loop From Official Account Plan

Update: At Beijing `2026-07-05 18:45`, this same separation was promoted into the formal completion audit as `today_open_base_loop` and into the objective evidence matrix as the same row. The row may be `ready` even while the total objective is `missing`, because it proves only open-before base-loop usability, not formal current-account readiness. Evidence must continue to state `official_account_plan=False` and `activity_must_be_inference_until_calibrated=True` until stronger account/activity evidence exists.

Decision: The pre-open control report and dashboard must show a direct today-open delivery gate that separates the base manual loop from the formal current-account plan and enhanced activity calibration.

Rationale: The user needs to know whether the project is usable before the imminent A-share open, not only whether the full long-term objective is green. A single `warning` or `missing` audit status is too coarse because the base loop can be operational while same-day holdings/cash/sellable quality and QMT activity calibration remain real gaps.

Update: At Beijing `2026-07-05 18:34`, `preopen_control_report.py` added `summary.today_open_delivery_status` with `base_loop`, `official_account_plan`, `activity_calibration`, and `postmarket_package`. `web/app.js` renders it as `今日开盘前可用性`, and `web/styles.css` adds `preopen-delivery-*` styles. Current expected state for `2026-07-06` is `base_loop=ready`, `official_account_plan=missing`, `activity_calibration=warning`, and `postmarket_package=ready`. The gate is display/status only and does not weaken the holdings-quality, activity-evidence, no-trading, or AI safety boundaries.

### Frozen Local References Must Preserve Full Scenario Branches

Decision: When the live daily-plan payload already carries a structured multi-branch `scenario_plan`, frozen holding-plan snapshots must preserve it instead of rebuilding a smaller fallback scenario plan.

Rationale: The user needs a fixed pre-open package that matches the dashboard's operational branches. If the dashboard shows buy/replenish, profit-taking/T, and downside-risk branches but the AI-reviewed frozen reference only keeps one main scenario per row, then the pre-open report and postmarket learning package lose the exact process the user is supposed to review.

Update: At Beijing `2026-07-05 18:25`, `holding_plan_snapshot.py` was changed to keep the source `scenario_plan` when present. The `2026-07-06` local AI reference was regenerated and now has `15` rows and `23` scenarios. The postmarket compact AI package initially exceeded the cap after this expansion, so `analysis/evidence_learning_attribution.py` now uses array-coded compact evidence statuses under global option lists. Refreshed readiness shows `102416 / 120000`, `23/23` evidence-learning targets, family rows, pairwise rows, scenario focus targets, and outcome branches.

### Pre-Open Scenario Branches Must Be Visible In The Holding Plan

Decision: The selected holding-plan dashboard must show per-row pre-open scenario branches before the user acts on buy, profit-taking/T, downside-risk, or wait logic.

Rationale: The user needs a small recommended holding plan, not an ever-growing watchlist. For each recommended row, the working surface must show what the system would watch if price reaches a buy/replenish line, profit-taking/T line, or downside-risk line, and how postmarket review should classify the outcome. Hiding this only in backend packages makes the table look like static target prices and share counts.

Update: At Beijing `2026-07-05 18:10`, `dashboard.py` attaches `scenario_plan` to every `/api/daily-plan` row after point and decision-basis enrichment, and `web/app.js` renders `盘前情景/操作分支` plus row-level `情景分支` summaries. Current proof is `15` rows, `23` scenario branches, `7` buy/replenish, `8` profit-taking/T, and `8` downside-risk branches. The branch policy is manual-only, `broker_action_allowed=false`, and missing activity evidence remains an evidence gap rather than proof of no action.

### Evidence Adjustments Must Be Visible Where Point Lines Are Reviewed

Decision: If multi-evidence quality changes local buy prices, buy shares, take-profit/T lines, or downside-risk lines, the selected holding-plan panel must show that adjustment at both the portfolio overview level and the row level.

Rationale: The user needs to know whether the system only explains a precomputed price line or actually applies evidence conflicts and gaps to the working plan. Showing only point-basis text is not enough: the UI must say when evidence compressed buy size, required a deeper buy level, tightened take-profit/T, or tightened risk.

Update: At Beijing `2026-07-05 17:50`, `web/app.js` added `renderPointEvidenceAdjustmentOverview()` and row-level `点位调节` summaries inside `plan-evidence-card`; `web/styles.css` added `point-adjustment-*` styles. The backend adjustment path already existed and direct audit reports `point_evidence_adjustment` ready with `15/15` coverage. This remains a manual-reference/audit surface and does not create broker instructions, orders, cancels, account reads, OpenAI calls, or official artifacts.

### Holding-Plan Entry Must Show Evidence Priority And Pairwise Coverage

Decision: The selected holding-plan panel must expose a first-screen evidence-priority overview and pairwise-coverage overview before the user reviews individual buy, take-profit, risk, and share-count rows.

Rationale: The user explicitly rejected a normal price-action scanner. The working surface must answer what evidence families drive selection and point levels, which families are hard gates, how missing evidence is handled, and whether the required pairwise comparisons are present. Row-level cards are necessary but not sufficient because the user also needs a portfolio-level explanation of the basis hierarchy before acting.

Update: At Beijing `2026-07-05 17:45`, `web/app.js` added `renderDecisionBasisPriorityMap()` and `renderPairwiseCrossEvidenceOverview()` under `renderDailyPlanGovernance()`, and now passes all current daily-plan rows into that governance renderer. The overview aggregates six evidence families and the row-level 11-part pairwise matrix across the current plan. `web/styles.css` added responsive overview styles. This is display/audit only and does not change ranking, point levels, share counts, QMT state, AI calls, account reads, official artifacts, or broker actions.

### Dashboard Official Refresh Requires Explicit Confirmation

Decision: The dashboard may expose a pre-open official-refresh job, but it must be a fixed guarded action and not an arbitrary command runner or background account reader.

Rationale: The user needs a visible non-technical way to refresh same-day holdings/cash/sellable quality before the `2026-07-06 09:30` open. At the same time, account reads and official AI artifact refreshes must remain explicit and auditable. The dashboard should therefore provide two buttons: `只读刷新持仓` for the account-read step and `刷新正式计划` for the full guarded path, while normal page load and polling remain display-only.

Update: At Beijing `2026-07-05 17:27`, `dashboard.py` added fixed `GET/POST /api/local-jobs/preopen-official` handlers. The POST handler requires `confirm=true`; holdings refresh requires `confirm_read_account=true`; official refresh requires `confirm_official_refresh=true`; the constructed command can only call `run_preopen_official_refresh.ps1`. `web/index.html` and `web/app.js` added the two buttons, status row, polling, and post-job dashboard refresh. A guard test without `confirm_read_account=true` returned HTTP 400, and no account read, OpenAI call, official overwrite, or broker action was performed.

### Full Objective Status Uses A Requirement Matrix

Decision: The pre-open control report and dashboard must expose a requirement matrix that separates `blocks_preopen_official` from `blocks_full_goal`.

Rationale: The project can be useful before the open while still not satisfying the full objective. A local AI-reviewed reference, QMT quote readiness, and visible evidence cards are not the same as a formal current-account plan, historical activity calibration, or postmarket AI learning memory. The matrix prevents a single good status from hiding missing gates.

Update: At Beijing `2026-07-05 17:15`, `preopen_control_report.py` added `objective_requirement_matrix` and the dashboard pre-open panel renders it. Current proof for `2026-07-06`: 8 requirements, 2 ready, 4 warning, 2 missing, 2 official-plan blockers, and 6 full-goal blockers. Historical entrust/activity remains a full-goal calibration gap but not a pre-open blocker.

### Holding-Plan Rows Must Show Evidence Where The User Acts

Decision: The daily holding-plan table must show a compact row-level evidence card inside the `依据/互证/缺口` column, not only rely on Markdown reports or copy output to prove the decision chain.

Rationale: The user reviews prices, buy/sell/risk lines, and share counts inside the dashboard. If the multi-evidence chain is only in separate audit files, the working surface looks like a price-and-position table and hides the reason a row was selected or constrained. The row itself must expose pairwise evidence counts, six-family priority status, point-chain summaries, unresolved gaps, AI follow-up prompts, and the full decision-basis chain on demand.

Update: At Beijing `2026-07-05 17:03`, `web/app.js` added `renderDailyPlanEvidenceCard()` and related compact evidence helpers, plus labels for all 11 pairwise comparisons. `web/styles.css` widened the daily-plan evidence column and styles the new `plan-evidence-card`. This UI remains read-only/manual-reference only and does not change ranking, prices, share counts, official status, QMT state, account reads, AI calls, or broker actions.

### Pre-Open Control Summary Is The Dashboard Handoff

Decision: The dashboard should expose the generated pre-open control summary through a read-only visual panel, but the panel must only read existing control JSON and must not regenerate audits, call OpenAI, query accounts, or mutate official artifacts.

Rationale: Before the open, the user needs a single visible place to see whether the day is in official-plan mode, AI-reviewed local-reference mode, or not-ready mode. Recomputing heavy audits or reading QMT accounts during normal browser polling would blur the safety boundary and make the page unpredictable. The correct split is: scripts generate the control report; the dashboard displays its stored summary.

Update: At Beijing `2026-07-05 16:49`, `dashboard.py` added `/api/preopen-control`, and the overview page added `预开盘控制`. The panel shows mode, headline, deadline, manual/official availability, local-reference row counts, blocking gaps, key files, and copyable commands from `reports/preopen/2026-07-06-control.json`.

### Pre-Open Target Is 2026-07-06 09:30 Beijing Time

Decision: The immediate work target is the A-share open on `2026-07-06 09:30` Beijing time. Before that open, the project may deliver an AI-reviewed local reference plan, a local premarket reference brief, a refreshed pre-open control report, and complete postmarket learning package preflight, but it must not claim a formal current-account plan until same-day holdings/cash/sellable quality is usable.

Rationale: The user clarified that the deadline is "today before open", not a later Sunday milestone. The usable pre-open answer must therefore distinguish between what can be done without QMT account-service recovery and what cannot. Local AI reference artifacts are helpful for manual review; official current-account artifacts remain blocked by the holdings quality gate.

Update: At Beijing `2026-07-05 16:37`, the local reference path and postmarket learning compact package were verified for `2026-07-06`: attribution targets `15/15`, pairwise rows `15/15`, compact package size `92581 / 120000`, and direct audit `postmarket_official_learning_contract=ready`. The broad audit still remains `missing` because current holdings/cash/sellable data is not valid.

### AI-Reviewed Local References Are Not Official Account Plans

Decision: The project may generate AI-reviewed local reference drafts before current holdings/cash/sellable quality is usable, but those drafts must stay non-official with `official_manual_reference=False` / `official_brief=False`.

Rationale: The user explicitly needs AI to review premarket reports and holding plans, not just local deterministic output. At the same time, an AI `ok` result must not launder stale or invalid account constraints into an official current-account plan. The safe middle layer is an AI-reviewed local reference: useful for manual review before open, visibly non-official, and still blocked from replacing canonical official artifacts until the guarded official refresh passes holdings quality.

Update: At Beijing `2026-07-05 16:30`, `run_preopen_local_ai_reference.ps1` was added and run for `2026-07-06`. It generated `reports/holding_plan/2026-07-06.draft.json` with `decision_status=ai_reviewed_local_reference`, AI `ok`, v2 chains `15/15`, and `official_manual_reference=False`, plus `reports/premarket/2026-07-06.draft.md` with AI `ok` and non-official wording. The old canonical official holding plan was not overwritten.

### Pre-Open Control Report Is The Single Status Map

Decision: The immediate pre-open workflow should start from `run_preopen_control_report.ps1 -Date 2026-07-06`, which writes `reports/preopen/2026-07-06-control.md/.json` and `reports/preopen/preopen-control-latest.md/.json`.

Rationale: The project now has many proof surfaces. Before open, the user needs one readable control page that separates a schema-ready local reference from a true official current-account plan. The report must preserve missing gates rather than masking them: current holdings/cash/sellable quality, official v2 AI artifacts, formal premarket freeze, postmarket learning, and inferred-activity boundaries stay explicit.

Update: At Beijing `2026-07-05 15:59`, the report generated successfully with `overall=warning`, `official_account_plan=missing`, `schema_ready_local_reference=warning`, and `quote_status=ready`. It is read-only and does not call AI, open `.env`, query broker accounts, start QMT providers, write QMT state, or create broker actions.

Update: At Beijing `2026-07-05 16:17`, the report gained a dedicated `Activity and historical entrust evidence` card. The card separates non-blocking base-loop inference readiness from direct QMT activity/archive evidence: current and historical activity closure are `warning`, while direct activity and direct historical coverage are still `missing`. The report now lists report-only archive/readiness commands and confirmed read-only archive commands without treating missing activity as no activity.

### Activity Evidence Is Enhanced Calibration, Not A Premarket Blocker

Decision: Current-day QMT entrust/trade snapshots and historical activity archives must be surfaced in pre-open status, but their absence must not block the base premarket plan, intraday trigger log, postmarket inferred-activity loop, or AI-ready review package.

Rationale: The user needs a usable plan before the market opens even if QMT account-activity access is unavailable during a weekend, maintenance window, or broker service gap. The system must therefore proceed with explicit inference labels while keeping direct activity evidence visible as a gap. This avoids both failure modes: pretending inferred activity is a true transaction record, or making the whole workflow unusable until a nonessential calibration channel works.

Update: At Beijing `2026-07-05 16:17`, `preopen_control_report.py` began reporting `activity_history_status`, current/direct activity statuses, historical/direct historical statuses, recovery status, archive-plan status, and the flag `must_label_activity_as_inference_until_direct_activity_ready`.

### Official Pre-Open Refresh Must Be Guarded By Holdings Quality

Decision: `run_preopen_official_refresh.ps1` is the intended one-command official refresh path after QMT holdings quality is ready, but it must block before any AI call or official overwrite when current holdings/cash/sellable quality is not `ready`.

Rationale: A fresh official AI-reviewed plan is useful only if it is based on current account constraints. Running AI on a stale or invalid holdings basis would make the plan look more official while remaining untrustworthy. The wrapper therefore checks the pre-open control report first, runs check-only by default, and requires `-ConfirmOfficialRefresh` plus ready holdings/cash before regenerating official artifacts.

Update: At Beijing `2026-07-05 16:05`, check-only mode reported `holdings_cash=missing`; confirmed mode stopped before AI and left the old official and protected draft artifact timestamps unchanged.

Update: At Beijing `2026-07-05 16:12`, the wrapper gained an optional `-RefreshHoldings` stage. That stage requires `-ConfirmReadAccount` and runs the existing read-only masked holdings probe before the control-report quality check. The combined live path is allowed only as `-RefreshHoldings -ConfirmReadAccount -ConfirmOfficialRefresh`, and still stops before AI if holdings quality remains missing.

Update: At Beijing `2026-07-05 20:33`, failed `-RefreshHoldings -ConfirmReadAccount` attempts now write `reports/preopen/holdings-refresh-latest.json` and still refresh the pre-open control report before exiting non-zero. The status is visible as `summary.latest_holdings_refresh_attempt` and must show whether the attempt was read-only, whether it queried orders/trades, whether it called AI, whether it created broker action, and whether it blocks official account-plan refresh. A failed holdings attempt blocks official refresh but does not block the base manual loop.

### Pre-Open Version Requires Expanded Pairwise Evidence

Decision: The immediate usable version target is before the regular A-share open on Monday `2026-07-06 09:30` Beijing time. A row is not sufficiently explained by price action, latest price, or buy distance alone: the row-level decision chain must carry `decision_basis_chain.version=2026-07-05-decision-basis-chain-v2` and `pairwise_cross_evidence_matrix.version=2026-07-05-pairwise-cross-evidence-v2`.

Rationale: The user's requested advantage over ordinary quant scripts is adaptive multi-evidence judgment. The fixed minimum now covers 11 pairwise comparisons, including company/event vs price, news/macro vs price, price vs news, sector/market vs stock, read-only activity vs position plan, official learning memory vs selection, global macro vs sector, industry policy vs company event, earnings/report vs news expectations, historical activity vs current price points, and liquidity/volume vs company conviction. Missing evidence is a visible gap, not support.

Update: At Beijing `2026-07-05 15:50`, protected `2026-07-06.draft` holding-plan and postmarket packages carry the v2 chain. The old official target-date frozen plan remains stale under this contract and must not be treated as the current complete pre-open answer until the controlled official AI workflow is intentionally rerun with usable holdings quality.

### Initial Delivery Target Uses A Non-Blocking Weekend Rule

Decision: The preliminary version target is Sunday `2026-07-12`. QMT login/account-activity failures observed on Sunday `2026-07-05` are treated as closed-market, broker-maintenance, or account-service diagnostics until rechecked during broker/QMT service hours on Monday `2026-07-06`.

Rationale: The project can make meaningful progress on the local dashboard, premarket plan, compact AI package, intraday event logging, postmarket inference, and audit contracts without direct QMT order/trade reads. A weekend failure must not be used as proof of no orders, no trades, liquidation, or permanent permission denial.

Update: At Beijing `2026-07-05 15:40`, `docs/INITIAL_DELIVERY_PLAN.md` was added to define the preliminary-version boundary: read-only/manual-only workflow, separated research/watchlist/recommended allocation surfaces, capped recommended holding plan, real QMT quotes when available, compact AI only, and postmarket activity labeled as inference rather than real QMT transaction records.

### Postmarket Base Loop Uses Explicit Inference, Not QMT Trade Records

Decision: QMT order/trade direct reads must not block the base postmarket loop. The base loop may infer possible buy, sell, replenish, reduce, T, no-action, or unknown states from the frozen premarket plan, intraday trigger evidence, and postmarket holdings/cash/available/cost changes, but every row must explicitly say `推断`, set `actual_trade_record=False`, and remain separate from real QMT order/trade/fill/cancel records.

Rationale: The project needs premarket plans, postmarket review, and learning readiness to keep working even when QMT account-activity access is unavailable. Future read-only order/trade imports are valuable as enhanced calibration, but they must not be a hard blocker and must not turn missing activity into no-activity proof.

Update: At Beijing `2026-07-05 15:16`, `analysis/inference_learning_bridge.py` added `2026-07-05-inference-learning-bridge-v1`. `postmarket_review.py` now connects each inferred row back to the exact premarket scenario, decision-basis chain, evidence attribution, intraday trigger result, and activity gap; `postmarket_learning_readiness.py` and `decision_chain_audit.py` require that bridge in AI package preflight and the official postmarket learning contract. The compact postmarket AI package cap was raised to `120000`, still without raw ticks, credentials, full support-copy bodies, broker actions, or QMT writes.

Update: At Beijing `2026-07-05 15:33`, `ai/openai_analyzer.py` added `dump_package_for_prompt()` and the official AI prompt path switched to compact JSON serialization. `postmarket_learning_readiness.py` and `decision_chain_audit.py` now require the postmarket compact package to fit the real prompt cap before official AI review can be considered ready. Current proof is `112416 / 120000`, `within_cap=True`, and `would_be_truncated=False`.

### Decision Basis Chain Is A Backend Contract

Decision: The row-level decision-basis chain must be produced by the backend and preserved in formal review packages as `decision_basis_chain.version=2026-07-05-decision-basis-chain-v1`. Frontend rendering may display or copy it, but the source of truth is the backend row/package field.

Rationale: The user's core requirement is that stock selection, holding-plan seats, buy points, profit points, and risk points cannot be justified only by current price or chart movement. The chain must carry preselection evidence, six priority families, pairwise cross-evidence, buy/sell/risk point sides, blockers, missing inputs, and adaptive AI-review questions into the same package that AI and postmarket review consume.

Update: At Beijing `2026-07-05 14:22`, `analysis/decision_basis_chain.py` was added and wired through `dashboard.py`, `holding_plan_snapshot.py`, `premarket_brief.py`, `postmarket_review.py`, and `decision_chain_audit.py`. The chain is manual-only, not a broker instruction, and must not change ranking, prices, share counts, official status, or any QMT/broker state by itself.

Update: At Beijing `2026-07-05 14:36`, `premarket_brief.py` and `postmarket_review.py` began rendering stable `Decision basis chain` lines in generated Markdown. This makes the same backend chain visible to human review in premarket and postmarket reports, while preserving the rule that schema-ready drafts do not replace official AI-reviewed artifacts and the chain remains explanation-only.

### Candidate Tracking Is A Sample Entry, Not A Holding Recommendation

Decision: Candidate rows and `跟踪样本` actions only add a stock to the observation/sample pool. They must not create recommended holding seats, buy sizes, buy points, take-profit points, or risk-control points by themselves. The holding-plan row's `决策依据链` is the user-facing explanation surface for why a row is or is not in the recommended plan.

Rationale: The user's core objection is that self-select/watchlist size and recommendation size must not collapse into the same thing. A large sample pool is useful because it expands search breadth, but the daily holding plan must still use a small-seat model and multi-evidence cross-checks. Showing the decision-basis chain makes it clear whether a point is supported by holdings/cash constraints, historical price action, sector/market context, global/news risk, company events, read-only activity, and official learning memory, rather than only by current price.

Update: At Beijing `2026-07-05 14:06`, the dashboard candidate table gained an explicit sample-entry note, and holding-plan rows/copy outputs gained `决策依据链` summaries combining preselection, six evidence families, pairwise cross-evidence, point-basis sides, blockers, missing inputs, and adaptive AI-review questions.

### Formal Premarket Artifacts Must Carry Holdings Snapshot Quality

Decision: Official frozen holding plans and final premarket briefs must carry `holdings_snapshot_context.version=2026-07-05-holdings-snapshot-quality-v1` before they can satisfy formal artifact gates. AI `ok` alone is not sufficient after this schema change.

Rationale: Position sizing, sellable-share checks, cost-change review, and inferred postmarket activity all depend on whether the holdings snapshot is valid. If the canonical official artifact lacks the quality contract, it must be treated as stale (`schema_missing`) even if it was previously AI-reviewed. A non-official `.draft` may prove the new schema and mark `invalid_or_empty`, but it must not replace the canonical official plan unless the controlled official workflow and AI review are intentionally run.

Update: At Beijing `2026-07-05 13:58`, dashboard/readiness effective-official status was aligned with this rule. `raw_official_manual_reference=True` is now preserved only as history, while `official_manual_reference=True` requires raw official status, AI `ok`, a current holdings-snapshot quality package, and usable holdings/cash/sellable context. Old AI-ok plans missing the quality package surface as `冻结计划质量缺口`.

### Empty Holdings Snapshots Are Invalid Diagnostics

Decision: A local `holdings_snapshot.yaml` is usable for holdings/cash constraints only when it contains positive cash, total asset, market value, or positive position rows. A file that exists but has all-zero assets and no positions must be marked `invalid_empty_snapshot` / `invalid_or_empty`, with `available=False`.

Rationale: QMT read-only refresh can return an empty/all-zero result when the account-holdings channel is not actually usable. Treating that as a valid account state would corrupt cash sizing, sellable-share checks, postmarket activity inference, and AI review packages. Empty/all-zero snapshots are diagnostics only; they are not proof of no holdings, no cash, liquidation, or sellable quantity.

### Archived Holdings Snapshots Are Reference Only

Decision: The latest valid archived portfolio snapshot in `trading_memory.sqlite3` may be surfaced as `Latest valid holdings reference`, but it must always remain `reference_only=True`, `current_account_truth=False`, and `usable_for_current_constraints=False`.

Rationale: A recent valid archive is useful context when QMT returns an invalid/empty current snapshot, because it shows the latest known portfolio shape. But it is stale by definition and cannot prove today's cash, sellable shares, position size, cost changes, or whether an order/trade occurred. Current plans and postmarket inference must keep today's holdings/cash constraints missing until a fresh valid QMT holdings snapshot is available.

Update: At Beijing `2026-07-05 14:47`, `storage/trading_memory_db.py`, `dashboard.py`, `analysis/holding_snapshot_quality.py`, `holding_plan_snapshot.py`, `premarket_brief.py`, and `decision_chain_audit.py` were aligned with this rule. The audit now reports the archived reference snapshot while still keeping `holdings_context=missing` when the current snapshot is `invalid_or_empty`.

### Support QMT Bundled Python 3.6

Decision: Keep the runtime code compatible with QMT bundled Python 3.6.8 for the direct QMT quote path.

Rationale: The downloaded official QMT Python library provides a working `xtquant` package inside `D:\DFZQxtqmt_client_real_win64\bin.x64`, and the most reliable first live test is to run with that interpreter.

### Keep Third-Party Dependencies Local To The Project

Decision: Install QMT Python-only helper dependencies into `.deps/qmt36` via `install_qmt_deps.ps1`, not into the QMT installation directory.

Rationale: This keeps the broker/QMT installation cleaner while allowing `monitor.py` to use `yaml`, `rich`, and `dotenv`.

### Phase 1 Is Quote Monitoring Only

Decision: Keep the first phase limited to real-time quote monitoring, local signal rules, console alerts, and SQLite event records.

Rationale: The user explicitly wants a local watch assistant, not automatic trading.

### No Trading Function Stubs With Real Names

Decision: Do not add functions named like real QMT trading APIs or wrappers, including `order_stock`, `cancel_order_stock`, `place_order`, or `passorder`.

Rationale: Avoid accidental use, confusing affordances, or future copy-paste paths into real execution.

### QMT Client Login Is Manual

Decision: Python code assumes the user manually opens and logs in to QMT before running live quote scripts.

Rationale: This keeps credentials out of the repo and avoids broker-login automation.

### OpenAI Key Stays In Local Env Only

Decision: Store the user's OpenAI API key only in the ignored local `.env` file or process environment. `.env.example`, README, docs, dashboards, and logs may show variable names and booleans, but never the key value.

Rationale: The project needs AI-reviewed compact evidence packages for official premarket/postmarket workflows, but secrets must stay out of source control, QMT configuration, screenshots, and chat. Readiness and smoke checks must report only sanitized status.

Update: `edit_openai_settings.cmd` is a visible convenience entrypoint for opening the same ignored `.env` file through `open_env.ps1`. It is not a second secret file and must not copy, print, or expose the key value.

### OpenAI Calls Are Allowed Through Safe Project Paths

Decision: The user has given standing permission to call the OpenAI API for this project through the safe project paths: fake-package smoke tests, official compact-package premarket reviews, official compact-package frozen holding-plan reviews, and official compact-package postmarket reviews. Do not reopen `.env`, display/copy API keys, send raw tick streams, send credentials, send full account identifiers, or create broker/trading actions. Announce the exact AI action and artifact target before running it, but a separate `.env` editor popup or per-call permission prompt is not required for normal safe project AI calls.

Rationale: The user clarified at Beijing `2026-07-04 19:17` that API use is allowed; the pain point was repeated config/editor popups, not the API itself. The safety boundary remains compact evidence packages, sanitized readiness, no secret exposure, no raw tick streams, and no trading execution.

Update: At Beijing `2026-07-04 20:28`, the official `2026-07-06` frozen holding plan and premarket brief were refreshed through the real OpenAI compact-package gates without opening `.env`; both returned `ai_review.status=ok` and passed the local quality gate.

Update: At Beijing `2026-07-04 21:27`, the user reconfirmed that OpenAI API calls are allowed and that the unwanted behavior is repeated `.env` editor popups. The explicit fake-package smoke test returned `status=ok` and `quality_gate_passed=true` without opening `.env`, printing secrets, reading QMT account activity, sending raw ticks, or creating broker actions. Future safe project AI calls should proceed through compact-package commands after announcing the exact action and artifact target.

Update: At Beijing `2026-07-05 02:05`, the official `2026-07-06` frozen holding plan and premarket brief were regenerated through safe compact-package OpenAI review after the structured-context gate was added. The frozen plan passed with protocol `2026-07-05-structured-context-expansion-v2`, `extra_context_check_count=9`, and `structured_context_expansion_count=6`. This confirms real OpenAI calls are allowed through controlled project paths, but `.env` still must not be opened, printed, copied, or treated as a permission step.

Update: At Beijing `2026-07-05 02:39`, the official `2026-07-06` frozen holding plan and premarket brief were regenerated again through safe OpenAI compact-package paths so the AI-reviewed formal package carries the latest connect-only activity-preflight diagnostic. This was a permitted API call path; `.env` was not opened or printed, and no raw tick stream, credential, full account id, or broker/trading action was sent.

Update: At Beijing `2026-07-05 03:07`, the compact fake-package smoke test was rerun with the user's standing permission and returned `status=ok`, `quality_gate_passed=true`, and protocol `2026-07-05-structured-context-expansion-v2`. This reconfirms that normal safe project AI calls do not require opening `.env` as a permission step; still announce the target artifact, keep secrets hidden, and keep all real AI calls inside compact official workflows.

Update: At Beijing `2026-07-05 03:20`, the user explicitly clarified again that OpenAI API calls are allowed and that the unwanted behavior is using `.env` editors/documents as permission prompts. `run_ai_readiness.ps1` reported `status=ready`, `can_request_ai=true`, and `api_key_value_returned=false`; `run_ai_smoke_test.ps1 -ConfirmAICall` reported `status=ok` and `quality_gate_passed=true`. Future safe compact-package OpenAI calls may proceed after announcing the artifact target, without opening `.env`, while still preserving the no-secret, no-raw-tick, no-full-account-id, and no-trading-action boundaries.

Update: At Beijing `2026-07-05 03:36`, the user clarified the same rule once more: permission to call OpenAI is granted for controlled project paths, and `.env` should not be opened as an authorization ritual. The project reverified `run_ai_readiness.ps1` and `run_ai_smoke_test.ps1 -ConfirmAICall` without exposing secrets. Future normal safe calls should use compact official or smoke packages only, announce the artifact target, and never send raw ticks, credentials, full account ids, or broker instructions.

Update: At Beijing `2026-07-05 04:17`, `run_research_source_review.ps1 -AI -RequireAI -UpdateResearchNotes` became another allowed compact-package AI path. It reviews structured RSS-derived research context and updates only `research_notes.yaml` metadata after the quality gate passes. It must not send QMT account data, raw tick streams, credentials, full account ids, or broker instructions.

Update: At Beijing `2026-07-05 05:10`, the target-date premarket brief was regenerated through the safe compact-package OpenAI path after one timeout and a network-approved retry. The run completed with `AI=ok` without opening, printing, copying, or modifying `.env`. This confirms the standing rule: controlled compact-package AI calls are allowed for official artifacts after announcing the target, while editor/config popups are not a permission ritual and secrets/raw ticks/full account ids/broker instructions remain outside the AI payload.

Update: At Beijing `2026-07-05 05:50`, the user reaffirmed that OpenAI API calls are allowed and that repeated `.env` opening is the unwanted behavior. The project reran the explicit fake-package smoke path without opening, printing, copying, or modifying `.env`; the network-approved retry returned `status=ok` and `quality_gate_passed=True`. Continue to use controlled compact-package paths for smoke, official frozen-plan review, premarket brief review, and postmarket review, and do not use `.env` editor/document popups as permission prompts.

Update: At Beijing `2026-07-05 07:49`, the project used the standing safe-AI permission to run a compact smoke test and regenerate the official `2026-07-06` frozen holding plan plus premarket brief after adding `historical_activity_contract_report` to formal packages. The calls stayed inside controlled compact-package paths; `.env` was not opened or printed, and no raw ticks, credentials, full account ids, QMT account activity, or broker instructions were sent.

Update: At Beijing `2026-07-05 08:25`, the user reaffirmed that OpenAI API calls are allowed through controlled project paths, and the unwanted behavior is repeated `.env` opening or using config files as a permission ritual. Future safe AI calls should announce the artifact target and proceed through sanitized scripts only; do not open, print, copy, or display `.env` contents.

Update: At Beijing `2026-07-05 09:02`, the user clarified the same operational rule again: OpenAI API calls are allowed for controlled project paths, but `.env` or config editors must not be used as a permission ritual. This work refreshed only no-AI/read-only diagnostics and did not open `.env`; future OpenAI calls should continue to be announced by artifact target and keep raw ticks, credentials, full account ids, and broker instructions out of the payload.

Update: At Beijing `2026-07-05 10:53`, the official `2026-07-06` frozen holding plan and premarket brief were regenerated through the safe OpenAI compact-package paths after structured point-basis postmarket focus became a formal package requirement. `.env` was not opened, printed, copied, or modified, and no raw ticks, credentials, full account ids, QMT account activity, or broker/trading actions were sent.

Update: At Beijing `2026-07-05 11:37`, the official `2026-07-06` frozen holding plan and premarket brief were regenerated through safe OpenAI compact-package paths after scenario outcome branches became a formal package requirement. `.env` was not opened, printed, copied, or modified, and no raw ticks, credentials, full account ids, QMT account activity, broker instructions, or trading actions were sent.

### Official Postmarket Memory Requires AI-Ok Review

Decision: Official postmarket learning memory may only be written by the strict postmarket review path after the target session is due, with `-AI -RequireAI -WriteMemory`, an AI `ok` review, and the local quality gate passing. Local drafts, skipped/failed AI reviews, readiness reports, wrapper audits, and activity-gap diagnostics cannot write official learning memory or affect future ranking as real samples.

Rationale: The user wants learning-ranked future recommendations, but only from reviewed outcomes, not from drafts or missing-data assumptions. This keeps postmarket learning useful while preserving the no-secret, no-raw-tick, no-account-control, and no-trading-execution boundary.

Update: At Beijing `2026-07-05 08:25`, `postmarket_learning_readiness.py` gained explicit official run-policy fields, `decision_chain_audit.py` gained `postmarket_official_learning_contract`, and `goal_completion_audit.py` now includes that contract under `postmarket_review_memory`. The new contract is a governance proof only; the real objective remains incomplete until a target-date official AI postmarket review is written to trading memory.

Update: At Beijing `2026-07-05 09:02`, the total completion audit was tightened for clarity rather than relaxed. `learning_affects_future_ranking` must show the local learning mechanism probe separately from the real official sample gate: `learning_loop_probe=ready` proves the mechanism in a temporary database, while `postmarket_learning=missing` remains missing until an official AI-ok postmarket review writes memory and later recommendations visibly apply `memory_rank_adjustment`.

Update: At Beijing `2026-07-05 10:06`, `postmarket_official_learning_contract` now also requires the `ai_package_preflight` from `postmarket_learning_readiness`. Official postmarket learning governance must prove the future compact AI package is complete, has no missing required inputs, keeps the Broker/QMT support-copy body out of AI input, preserves only safe support-copy markers, and carries scenario plus learning-rank targets before the contract can be ready.

Update: At Beijing `2026-07-05 10:14`, `goal_completion_audit.py` began surfacing those same AI package preflight fields directly inside the broad `postmarket_review_memory` completion row. This makes total-goal evidence easier to inspect, but it does not change the rule: only a due-date official AI-ok postmarket review may write learning memory or affect future ranking.

Update: At Beijing `2026-07-05 11:03`, the AI package preflight became stricter: `postmarket_learning_readiness.py` must prove every compact `scenario_review_target` carries `point_basis_ref.postmarket_review_focus_items`, and `decision_chain_audit.py` requires `ai_package_scenario_focus_targets` to match all scenario targets for both readiness and the official learning contract. This is a structural package gate only; it does not call OpenAI or write learning memory by itself.

Update: At Beijing `2026-07-05 11:37`, official postmarket learning governance also requires each compact scenario target to carry outcome branches for `success`, `partial_success`, `failure`, and `unverified`. `postmarket_learning_readiness` and `postmarket_official_learning_contract` must show `ai_package_outcome_branch_targets=23/23` before the package is treated as complete. This is still a preflight/review gate only; it does not write learning memory until the due-date official AI-ok postmarket review runs.

Update: At Beijing `2026-07-05 11:58`, official postmarket learning governance also requires intraday price-trigger evidence in the compact AI package. `postmarket_learning_readiness` and `postmarket_official_learning_contract` must show `ai_package_intraday_trigger_visible=True` and `ai_package_intraday_trigger_targets=23/23`. This is a process-review gate only: it lets AI compare morning levels with target-date price action, but price triggers are not order/trade activity evidence and cannot prove execution or no execution.

Update: At Beijing `2026-07-05 12:12`, official postmarket learning governance also requires `evidence_learning_attribution.version=2026-07-05-evidence-learning-attribution-v1`. The compact AI package must show `ai_package_evidence_learning_attribution_visible=True`, attribution targets matching all scenario targets, family-status rows for all targets, and pairwise-matrix rows for all targets before the official learning contract is ready. This forces AI to attribute each outcome across position/cash/risk, historical price action, sector/market, macro/news, company events, activity/memory, and pairwise comparisons before learning memory may affect future ranking. The attribution package remains review structure only; it is not QMT activity evidence, not an OpenAI call by itself, not memory, and not a broker action.

### Postmarket Activity Closure Has Base And Enhanced Layers

Decision: Do not treat QMT order/trade direct read as a blocker for the base postmarket loop. The base loop must infer possible buy, sell, replenish, reduce, T, no-action, or unknown states from the frozen premarket plan, intraday price-trigger records, and postmarket holdings/cash/available/cost changes. Every inferred row must explicitly say `推断`, set `actual_trade_record=False`, and state that it is not a QMT entrust/trade/fill/cancel record.

Rationale: The user needs premarket planning, postmarket review, and learning memory to keep working even when the QMT account-activity service is unavailable. Direct read-only activity remains valuable, but only as enhanced calibration evidence after it becomes available.

Update: At Beijing `2026-07-05 12:54`, `analysis/inferred_activity.py` introduced version `2026-07-05-two-layer-inferred-activity-v1`. `postmarket_review.py` now carries `inferred_activity` into JSON, Markdown, and compact AI input. `postmarket_learning_readiness.py` requires it in `ai_package_preflight` while setting `direct_activity_not_required_for_base_loop=True` and `direct_activity_only_enhances_calibration=True`. `decision_chain_audit.py` adds `inferred_activity_package` and requires the official postmarket learning contract to see it. `goal_completion_audit.py` downgrades missing direct current/historical activity into enhanced-calibration warnings when the base inferred-activity package is ready. A bad or empty holdings snapshot must yield low-confidence unknown inference, not a liquidation claim.

### Point Lines Require Structured Evidence And Review Focus

Decision: Buy observation, profit/T observation, and downside-risk point lines must carry structured evidence context, not only local price formulas. Each row's `point_basis` must include all six evidence-priority families, cross-evidence status counts, adaptive review queue metadata, AI review questions, manual-only flags, and side-card prerequisites/invalidation/postmarket review focus.

Rationale: The user explicitly rejected point lines based only on盘面/现价/资金. The assistant should be able to explain what was looked at, what is missing, how evidence families compare, what would invalidate the line, and what the postmarket review should learn from the outcome.

Update: At Beijing `2026-07-05 10:27`, `dashboard.py` began adding structured `postmarket_review_focus_items` to each point-basis side card, `holding_plan_snapshot.py` and `premarket_brief.py` began compacting those items for AI packages, and `decision_chain_audit.py` now requires `priority_model_rows`, `cross_status_rows`, `review_queue_rows`, `ai_question_rows`, and `side_contract_rows` to cover all rows before `point_basis` can be ready. This is still manual-reference governance, not a broker instruction or QMT activity evidence.

Update: At Beijing `2026-07-05 10:53`, formal target-date artifacts must also carry structured point-basis postmarket focus. Scenario `point_basis_ref` now preserves `postmarket_review_focus_items`, including `wait` scenarios through a postmarket-check fallback, and the Markdown reports expose a stable `Postmarket point-basis focus` marker. `formal_evidence_priority_package` is not ready unless the frozen plan, premarket report, and postmarket scenario targets all carry that focus, so stale AI-ok artifacts must be regenerated instead of being treated as current.

Update: At Beijing `2026-07-05 11:16`, AI-added context expansion must also pass an active-scope gate. `analysis/ai_context_expansion.py` now derives five required comparison groups from AI-added context: activity/memory, liquidity/price, sector/index, fundamental/event, and news/macro/policy. `ai_context_expansion_ok()` is not ready unless those groups are covered, and the postmarket AI package preflight plus official learning contract expose `ai_package_active_scope_*` proof. This is still a review-scope gate, not verified evidence or a broker action.

Update: At Beijing `2026-07-05 11:37`, scenario plans now require structured outcome branches in addition to point-basis focus. The branch set helps postmarket review decide whether a planned line worked, partially worked, failed, or remained unverified because activity/evidence was missing. It is not a buy/sell instruction, not an execution path, and not activity evidence.

Update: At Beijing `2026-07-05 11:58`, scenario review now also separates intraday price-trigger evidence from activity-scenario evidence. Exact target-date daily bars and local alert events can show whether a planned level was touched or approached, while read-only QMT order/trade evidence remains the only accepted source for execution claims. Missing target-date market data must stay `market_data_missing`, not `not_triggered`.

### Daily Activity Archives Are The Historical Sample Path

Decision: Historical order/trade behavior samples should accumulate through one successful confirmed read-only QMT activity archive per trading day when the account-activity channel is ready. The normal entrypoint is `run_daily_activity_archive.ps1`: report-only by default, and actual account activity reads only with `-ConfirmReadAccount` after the readiness gate passes.

Rationale: The user needs historical entrust/order-status/trade context to improve premarket decisions and postmarket learning. Since local XtTrader currently exposes only current-day order/trade query methods and no verified historical backfill API, daily read-only archives are the durable way to build history without adding any trading execution path.

Update: At Beijing `2026-07-05 08:35`, `daily_activity_archive_plan.py` and `run_daily_activity_archive.ps1` were added. `decision_chain_audit.py` reports `daily_activity_archive_plan=ready`, and `goal_completion_audit.py` carries it as support for current/historical activity gaps. The plan is not evidence; it only prepares safe daily accumulation once QMT activity readiness becomes ready.

### Cross-Evidence Review Queue Is Tasking, Not Evidence

Decision: Unresolved pairwise cross-evidence blockers should be converted into a prioritized AI/manual review queue, but the queue itself must not count as verified evidence or close the blocker.

Rationale: The user needs the system to use sample size and multiple evidence families without asking one person to manually chase every row equally. A queue makes the next review work explicit while preserving the truth that missing activity, missing company/event confirmation, or missing official learning samples are still gaps.

Update: At Beijing `2026-07-05 08:36`, `cross_evidence_review_queue.py` and `run_cross_evidence_review_queue.ps1` were added. The latest report covers `3` task groups and `15` unresolved rows, `decision_chain_audit.py` reports `cross_evidence_review_queue=ready`, and `goal_completion_audit.py` includes it under `multi_evidence_basis`. This does not call OpenAI, query QMT, read accounts, create activity evidence, write memory, or change recommended holdings.

Update: At Beijing `2026-07-05 08:55`, the queue became a formal AI package field. `analysis/cross_evidence_review_queue.py` loads and compacts the queue, while `holding_plan_snapshot.py`, `premarket_brief.py`, and `postmarket_review.py` carry top-level `cross_evidence_review_queue` in JSON, Markdown, and compact AI inputs. `storage/research_db.py` persists it for premarket briefs, `decision_chain_audit.py` reports `cross_evidence_review_queue_package=ready`, and `goal_completion_audit.py` requires that package under `formal_ai_artifacts`. This proves visibility to AI/manual review only; it still must not count as evidence or close QMT activity, historical archive, or official learning gaps.

### Historical Activity Evidence Comes From Read-Only Archives

Decision: Historical order/trade activity evidence must come from successful read-only QMT activity snapshots archived under `reports/activity/`, indexed by `activity_archive_index.py`, unless the broker/QMT support later verifies an official read-only historical order/trade backfill API. Holdings, available cash, current position, refresh status, support requests, and empty archive indexes cannot substitute for historical委托/成交 evidence.

Rationale: The user's decision workflow needs historical entrust/order-status/trade behavior, but the currently visible local XtTrader methods are current-day query methods. The archive index gives the project a durable evidence ledger once daily read-only snapshots succeed, while preserving the truth that the current state is `0 / 20` distinct archive days.

Update: At Beijing `2026-07-05 01:29`, the archive index became part of the formal objective-evidence contract and AI/review package flow. Frozen holding plans, premarket briefs, postmarket reviews, compact AI inputs, and postmarket readiness should carry the archive-index path and counts so the gap is visible everywhere. This does not change the evidence rule: empty index means missing evidence, not no orders or trades.

Update: At Beijing `2026-07-05 02:18`, a connect-only QMT/XtTrader preflight became part of the activity-readiness diagnostics. It may connect to the local XtTrader session without querying accounts, positions, orders, or trades. A successful connect-only preflight is only a reason to retry the explicit confirmed read-only activity probe; it is not current-day activity evidence and cannot substitute for historical archives. A failed preflight should be included in broker/QMT support material because it shows the activity channel is blocked before account reads begin.

Update: At Beijing `2026-07-05 07:49`, `historical_activity_contract_report` became part of frozen holding plans, premarket briefs, postmarket review packages, and their compact AI inputs. This makes the source rule visible to OpenAI/manual reviewers, but does not relax the rule or close the archive gap: package visibility is not activity evidence, and `0/20` distinct historical archive days remains missing.

Update: At Beijing `2026-07-05 08:05`, formal AI artifact freshness now includes `historical_activity_contract_package`. A premarket brief must persist `historical_activity_contract_report_json`, and the frozen plan, premarket brief, and postmarket draft must expose the contract in formal JSON/Markdown. AI `ok` alone is insufficient if this package field is missing.

Update: At Beijing `2026-07-05 02:39`, the same connect-only preflight summary became part of `activity_failure_report.py`, `activity_evidence_report.py`, frozen holding plans, official premarket briefs, postmarket review packages, and `decision_chain_audit.py`. Formal packages may show `connect_unavailable`, `connection_ok=False`, and `connect_result=-1`, but these fields remain diagnostics only and must not be treated as proof of no orders, no trades, no cancellations, no failed entrusts, or historical behavior.

Update: At Beijing `2026-07-05 03:14`, postmarket readiness gained an explicit `official_run_policy`. After the postmarket due window, the official AI review may run even when read-only QMT activity readiness is still false, as long as the activity gap and historical archive gap are carried into the AI review package. The wrapper should skip the long read-only activity probe when readiness is not ready, rather than timing out repeatedly. Missing activity remains missing evidence and must not be interpreted as no orders, no trades, no cancellations, no failed entrusts, or fully sellable shares.

Update: At Beijing `2026-07-05 03:36`, the actual `run_postmarket_review.ps1` wrapper behavior was verified with `-CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata -ActivityQueryTimeout 60`. The readiness gate reported `not_ready_to_retry_activity_probe`, `minibroker=False`, and `58600=False`; the wrapper skipped the long probe and regenerated the postmarket package with the gap visible. This confirms the policy is implemented in the command path, while the evidence state remains missing until a real read-only activity snapshot or archive exists.

Update: At Beijing `2026-07-05 03:43`, the command-path policy became a direct audit item. `decision_chain_audit.py` now reads `run_postmarket_review.ps1` and verifies `postmarket_wrapper_safety`: memory writes force AI and required AI, activity collection requires explicit read-account confirmation, readiness is checked before the long probe, a not-ready gate skips the long probe, probe attempts are bounded by timeout/status-file arguments, and the wrapper source contains no banned trading-wrapper names. This audit is a safety proof only and cannot substitute for QMT activity evidence.

Update: At Beijing `2026-07-05 03:50`, `goal_completion_audit.py` began requiring `decision:postmarket_wrapper_safety` inside `postmarket_review_memory`. The broad completion gate therefore depends not only on postmarket learning contracts and decision lineage, but also on the official wrapper source boundary for AI write-memory and read-only activity collection. This remains a proof requirement, not QMT activity evidence.

Update: At Beijing `2026-07-05 05:27`, activity evidence recovery became an explicit read-only report. `activity_recovery_plan.py` may consolidate quote runtime, activity readiness, connect-only preflight, failure diagnostics, XtTrader interface scope, archive-index coverage, and support-request questions into `reports/activity_failure/activity-recovery-plan-latest.yaml/.md`. `decision_chain_audit.py` may mark this recovery plan ready when it is present and safe, but `activity_evidence` and `historical_activity_coverage` must remain missing until a real current-day activity snapshot/date-matched archive or enough historical archives/verified broker backfill exists. The recovery plan must never be interpreted as no-order/no-trade proof.

Update: At Beijing `2026-07-05 07:09`, activity parser readiness became a separate offline proof. `activity_parser_probe.py` may verify synthetic Chinese/English order direction, order-status, and current-day/history-scope parsing before QMT activity snapshots are trusted. `activity_recovery_plan.py` may carry this as `parser_layer`, and `decision_chain_audit.py` may expose `activity_parser_probe=ready`. This only proves local parser logic; it does not connect to QMT, read accounts, read orders/trades, verify broker permission, create historical evidence, or prove no orders/trades.

Update: At Beijing `2026-07-05 07:23`, historical activity source governance became a separate contract proof. `analysis/historical_activity_contract.py` defines version `2026-07-05-historical-activity-evidence-contract-v1`, `historical_activity_contract_report.py` writes `reports/activity_evidence/historical-activity-contract-latest.yaml/.md`, `activity_recovery_plan.py` carries this as `historical_contract_layer`, and `decision_chain_audit.py` exposes `historical_activity_contract=ready`. This contract allows only successful daily read-only activity archives or a broker-verified read-only historical backfill API as historical order/trade evidence. It explicitly forbids holdings, cash, current positions, quotes/ticks, refresh status, failure reports, support requests, parser probes, screenshots/manual notes, empty archive indexes, non-date-matched archives, AI text, and generated gap reports as substitutes. A ready contract is source-governance proof only; `historical_activity_coverage` remains missing while the real archive window is `0/20` and no broker backfill is verified.

### Activity Scenario Mapping Requires Same-Day Evidence

Decision: Postmarket review must map each premarket scenario to required read-only order/trade evidence before claiming a scenario was executed, missed, or intentionally left alone. Same-day activity claims require a current-day `trading_activity_snapshot.yaml` or a date-matched read-only archive that covers the code. Missing activity evidence must remain unverified and must not be interpreted as no action, no order, no trade, no cancellation, or fully sellable shares.

Rationale: The user wants postmarket review to compare actual intraday behavior against the premarket formation plan, not merely replay prices. `activity_scenario_contract` gives AI/manual review a concrete bridge from buy/replenish, profit-taking/T, risk-control, and wait scenarios to the exact activity evidence needed, while preserving the no-trading and no-fake-evidence boundary.

Update: At Beijing `2026-07-05 06:29`, the contract gained an actual per-scenario evidence result table. `activity_scenario_evidence` consumes only existing local activity evidence rows and marks each scenario as matched direction, no relevant activity, historical-only, direction mismatch/unknown, or unverified gap. It must remain read-only and may not query QMT, call AI, create orders, cancel orders, or treat missing activity as no action.

### Holdings Asset Totals May Be Conservatively Derived

Decision: If QMT's top-level holdings asset fields are zero but position rows contain valid market values, local analysis may derive `asset.market_value` from summed position-row market values and derive `asset.total_asset` from that market value plus raw cash. The raw QMT fields and derived flags must stay visible.

Rationale: Position sizing and risk caps need a non-zero portfolio denominator, but cash must not be fabricated. A derived total asset is a conservative local analysis repair; it is not broker account-balance proof and must not create buying power when raw cash is zero.

### Objective Evidence Contract Travels With Formal AI Packages

Decision: Keep the current `objective_evidence_contract.version` inside frozen holding-plan, premarket brief, postmarket review, total completion audit, and objective evidence report packages.

Rationale: The user's workflow requires more than price action, latest price, holdings, and cash. Formal review packages must carry the required evidence families, cross-checks, priority order, activity-evidence policy, AI context-expansion rule, postmarket-learning rule, and read-only safety boundary so AI/manual reviewers can see what is available, missing, or stale.

Update: The refreshed `reports/holding_plan/2026-07-06.json` includes the objective evidence contract and passed AI review after the contract was added.

Update: At Beijing `2026-07-04 22:50`, official artifact freshness for this contract became machine-checkable. `storage/research_db.py` persists the premarket brief's `objective_evidence_contract_json`, dashboard premarket readiness exposes the frozen plan contract, `decision_chain_audit.py` checks `objective_evidence_contract_package`, and `goal_completion_audit.py` requires that check under `formal_ai_artifacts`. If the contract gains a hard field such as the 20 distinct archive-day historical activity policy, old AI-ok artifacts must not remain fully trusted until regenerated through the safe compact-package AI path.

Update: The same objective-contract freshness check should cover the target-date postmarket JSON when a draft exists. A future-date postmarket draft may be regenerated without AI or memory write so it carries the current contract, decision lineage, and scenario review targets, but it remains non-official until the target session closes and a strict AI-reviewed postmarket run writes memory successfully.

Update: At Beijing `2026-07-04 23:12`, objective activity policy freshness became value-based, not only rule-based. Formal contracts must carry the actual `historical_activity_distinct_archive_days`, `historical_activity_archive_policy_ready`, and `historical_activity_archive_day_sample` values in addition to the 20 distinct archive-day requirement. This prevents an AI-ok artifact from saying the rule exists while hiding that the current sample window is still `0 / 20`.

Update: Postmarket learning readiness must expose the same historical activity sample-window state before the official postmarket command is run. It should show the local distinct archive-day count, required count, archive-policy readiness, and whether the formal contract matches the local scan. This keeps the postmarket entrypoint from reducing the activity gap to a generic "activity not ready" flag.

Update: The actual postmarket review package and its compact AI input must also carry `activity_history_window`. It is not enough for the readiness report to show `0 / 20`; the official AI postmarket reviewer must receive that gap inside the review package so it cannot infer historical order/trade behavior from holdings, cash, current positions, or a generic missing-activity flag.

Update: The actual postmarket review package and compact AI input must also carry `activity_gap_policy.version=2026-07-05-postmarket-activity-gap-policy-v1`. This policy states that missing activity does not block AI review after the due window, but it must remain visible to AI; missing activity is not no-activity proof; same-day activity claims require a current-day snapshot or date-matched archive; refresh status, connection probes, and failure reports are diagnostics only; and the historical activity archive gap must remain visible. `decision_chain_audit.py` should treat a target-date postmarket draft without this policy as stale.

Update: Row-level evidence priority must be a machine-readable matrix, not only a text summary. Formal frozen plans, premarket briefs, and postmarket review targets must carry `evidence_priority_status.version=2026-07-04-row-evidence-priority-v2` with `expected_proof`, `decision_effect`, `missing_policy`, `current_status`, and `hard_gate` fields for the six evidence families. This makes "what evidence has priority and why" auditable while remaining read-only explanation metadata that cannot change ranking, point levels, share counts, official status, QMT data, or broker actions by itself.

Update: Pairwise cross-evidence comparison is also a formal contract field. Formal frozen plans, premarket briefs, decision lineage, and postmarket review targets must carry `pairwise_cross_evidence_matrix.version=2026-07-04-pairwise-cross-evidence-v1` or its compact AI-safe summary where appropriate. The required pairs are company/event vs price, news/macro vs price, price move vs news, sector/market vs stock, read-only activity vs position plan, and official learning memory vs selection reason. This answers "how evidence is compared against other evidence" and remains read-only explanation metadata; it cannot change ranking, point levels, share counts, official status, QMT data, activity evidence, or broker actions by itself.

Update: Cross-evidence blocker reporting is allowed as a read-only explanation surface. `cross_evidence_blocker_report.py` may summarize unresolved pairwise blockers by row, evidence pair, and plan-line impact, and `decision_chain_audit.py` may surface the report counts inside `cross_evidence`. This report must not turn a warning into ready by itself; missing QMT activity, historical activity, and official learning evidence remain real gaps until their authoritative sources exist.

Update: The holding-plan UI may surface compact cross-evidence blocker summaries from the latest blocker report. `dashboard.py` can attach row-level blocker summaries to frozen-plan previews, live daily-plan rows, and analysis context, and `web/app.js` can render/copy them as `互证阻断`. This is a user-facing review aid only: it must not alter the selected recommendation set, prices, share counts, official AI status, QMT data, memory, or broker behavior.

Update: Formal AI packages must also carry cross-evidence blockers. `analysis/cross_evidence_blockers.py` may load and compact the latest blocker report, and `holding_plan_snapshot.py`, `premarket_brief.py`, and `postmarket_review.py` must attach top-level `cross_evidence_blocker_report` plus row-level `cross_evidence_blocker` summaries to compact AI inputs and Markdown. This gives AI the same unresolved blocker context the UI shows, but it remains read-only context and must not mark missing QMT activity, historical archives, or official learning evidence as complete.

Update: Formal AI packages must also carry the prioritized `cross_evidence_review_queue`. The queue is derived from blockers, daily activity archive planning, and postmarket learning readiness, and exists to tell AI/manual review what to inspect first. It remains read-only tasking metadata, not evidence, not ranking memory, not broker action, and not a substitute for current-day activity snapshots, historical archives, or official postmarket learning.

Update: Point/size evidence adjustment is now a separate required contract field. Formal frozen plans, premarket briefs, postmarket review targets, and direct audits must carry `point_evidence_adjustment.version=2026-07-05-point-evidence-applied-v1`. The adjustment is allowed to affect local manual-reference buy size, buy observation level, profit-taking observation, and downside-risk observation before AI review, based on evidence confidence, conflicts, missing company/news/sector/activity inputs, and read-only activity gaps. It remains manual-only, may not create broker instructions, may not infer missing QMT order/trade evidence, and may not bypass the official AI frozen-plan gate.

Update: Research-source context review is now explicit. `research_notes.yaml` may move from `rss_digest_unverified` to `ai_reviewed_research_source` only through `research_source_review.py` with a passing compact AI review. The metadata must keep `not_final_truth=true`: this clears the source-coverage audit gap for reviewed context, but it does not certify every RSS item as final fact and does not close QMT activity, historical activity, company-report, or postmarket-learning gaps.

### Decision Lineage Travels With Formal Packages

Decision: Keep `decision_lineage.version=2026-07-04-decision-lineage-v1` inside frozen holding plans, premarket briefs, postmarket review packages, and their compact AI packages.

Rationale: The postmarket review must compare intraday results against the actual premarket formation process: small-seat selection boundary, formation inputs, evidence gaps, row-level reasons, scenario triggers, activity evidence status, and the rule that learning memory requires AI approval. This prevents the review from collapsing back into a price-only comparison.

Update: At Beijing `2026-07-04 22:00`, the official `2026-07-06` frozen holding plan and premarket brief were refreshed through the safe OpenAI compact-package path, and the postmarket draft was refreshed without AI because the target session is not due. Direct decision-chain audit reports `decision_lineage_package=ready` while preserving real missing gates for QMT activity evidence, historical activity coverage, and official postmarket learning.

Update: At Beijing `2026-07-04 22:14`, the broad `goal_completion_audit.py` and objective-evidence contract were updated so `postmarket_review_memory` depends on `decision_lineage_package`. This makes the premarket formation lineage an acceptance-gate requirement for official postmarket learning, not only a report field.

### Goal Progress Must Include Postmarket Learning

Decision: Keep `盘后复盘学习` as a first-class top-level goal-progress card. It is ready only when the target-date postmarket review is official and AI-approved; future target dates should show as not yet postmarket, and draft/skipped/failed AI reports should remain warning or missing.

Rationale: The user's workflow depends on a full premarket-to-postmarket learning loop. Local drafts, reminders, and historical memory rows can support review, but they must not silently become official learning samples or ranking-weight changes.

### Goal Progress Must Include Activity Evidence

Decision: Keep `委托/成交证据` as a first-class top-level goal-progress card. It reads only existing local activity evidence summaries and must show missing current-day order/trade evidence as a hard gap, not as no activity.

Rationale: Position planning needs to distinguish total holdings from sellable holdings and needs evidence for current-day entrust/order-status/trade activity. Surfacing the gap at the top level prevents hidden assumptions such as treating a 13,000-share position as 13,000 shares available to sell.

### AI Smoke Test Is Not A Trading Or Official-Advice Path

Decision: `run_ai_smoke_test.ps1 -ConfirmAICall` may call OpenAI with a fake compact test package to verify model access and the quality gate. It must not read QMT, send raw ticks, send credentials, send full account identifiers, or create broker/trading actions.

Rationale: The user needs a fast way to confirm the API path before official workflows. A passing smoke test proves connectivity and protocol compliance only; the official premarket/postmarket path still requires real compact evidence packages and the same quality gate.

Update: The AI analyzer should normalize known model-specific reasoning-effort compatibility issues before sending a request. For `gpt-5.5`, stale `OPENAI_REASONING_EFFORT=minimal` must be converted to effective `low`, and readiness/audit outputs must show requested versus effective reasoning effort. This prevents a config compatibility error from blocking official AI review while preserving the compact-package and no-secret boundaries.

Update: The AI quality gate must reject generic "extra check" language. Official compact-package reviews must name at least two distinct concrete context-expansion categories, such as liquidity/volume/gap confirmation, valuation/earnings sensitivity, related ETF/index, sector crowding/rotation, policy/FX/commodity sensitivity, or event-realization risk, and tie them to the evidence package. This implements the user's "举一反三" requirement as a machine-checkable gate.

Update: At Beijing `2026-07-04 22:26`, the broad completion audit was tightened so `formal_ai_artifacts` exposes and requires the matched extra-context category lists for both the official premarket brief and frozen holding plan. A numeric category count without `matched_extra_context_checks` is insufficient for the "举一反三" gate.

Update: The decision-chain `ai_gate` must require both formal target-date artifacts, not only the AI environment. A ready OpenAI key and official command permit review, but the gate is not ready unless the matching premarket brief and frozen holding-plan checks are both ready under the current quality gate.

Update: Activity-failure diagnostics should include QMT runtime process/port evidence gathered without any account connection. This helps distinguish "quotes are alive" from "broker/account activity service is available"; a missing `minibroker.exe` or closed full-client port can explain why read-only order/trade snapshots are unavailable, but it must not be treated as no-activity evidence.

Update: Activity-failure diagnostics should also distinguish broker/account component installation from process startup. Checking `minibroker.exe`, `BrokerProxy.exe`, `BrokerService.dll`, `TradeClient.dll`, and `TradeClient_mini.dll` file presence is allowed as local file metadata only. If those files exist but `minibroker.exe` is not running, the next investigation should focus on QMT login context, broker/account service startup, or broker-side account-query permission rather than treating it as a missing installation file. This still cannot count as order/trade evidence.

Update: Formal premarket and postmarket activity collection should run the local `activity_readiness.py` gate before launching a long read-only order/trade probe. If quote runtime is alive but the broker/account activity process is not visible, the workflow should write readiness diagnostics, skip the long probe, and keep activity evidence missing. This avoids repeated timeouts while preserving the gap for AI/manual review.

Update: Formal AI packages should carry the activity readiness gate whenever activity evidence is missing. The readiness gate explains whether a long read-only probe is currently worth retrying, but it remains diagnostic only and cannot count as order/trade evidence.

Update: Activity readiness and failure diagnostics should also carry a Broker/QMT support request when the account-activity channel is missing. The request must ask only for read-only current-day entrust/order-status/trade query capability and must explicitly exclude order placement, cancellation, basket/pre-order/CSV/file orders, password storage, and automated broker login.

Update: Decision-chain audit must also verify the live daily-plan decision-basis support request. While activity evidence is not a `current_day_snapshot`, `decision_basis_contract.historical_activity_policy.broker_support_request` must be present and name the read-only current-day entrust/order-status/trade capability. This support request remains metadata only and cannot close the activity-evidence gap.

Update: Add a standalone QMT activity-interface capability report for the historical activity gap. The report may import the local `XtQuantTrader` class and inspect method names, signatures, docstrings, and masked userdata directory metadata, but it must not instantiate a trader, connect QMT, query accounts, read positions, read orders, read trades, or call AI. Its purpose is to prove whether local read-like current-day or historical order/trade methods are exposed; method introspection remains diagnostics only and cannot become activity evidence.

Update: A copy-ready QMT support request may be generated from existing readiness/failure diagnostics with `run_qmt_support_request.ps1`. It is allowed to summarize local process/port/component observations and the exact read-only current-day entrust/order-status/trade query ask. It must not include account ids, credentials, API keys, order instructions, or requests for trading permissions, and it cannot count as activity evidence.

Update: Decision-chain audit must verify the generated QMT support request artifact directly. `qmt_support_request_artifact` should check the YAML and Markdown, read-only requested capability, excluded trading capabilities, support questions, copy-message presence, runtime observations, and safety flags. Passing this check proves only that the support artifact is present and safely scoped; it must not close the activity-evidence gap.

Update: At Beijing `2026-07-05 12:28`, generated QMT support request artifacts must also be encoding-checked. `qmt_support_request.py` writes `copy_message_encoding_ok` and `copy_message_mojibake_marker_present`, and `decision_chain_audit.py` requires both the YAML copy message and Markdown to be free of common mojibake markers before `qmt_support_request_artifact` is ready. This keeps the copy-ready support text usable for the broker/QMT support conversation while remaining diagnostics only, not activity evidence.

Update: Official premarket Markdown should render the same QMT runtime hint when an activity failure diagnostic is present. This keeps the user-facing report aligned with the compact AI package: quote-runtime health can explain why prices work while order/trade activity evidence remains missing, but it still cannot count as activity evidence.

Update: Decision-chain audit should verify the same visible runtime hint through `activity_evidence_report_package`. If the frozen plan carries `failure_diagnostic.qmt_runtime_status`, the matching premarket Markdown should expose `QMT runtime diagnostic` or the same hint; otherwise the package should degrade to warning even though the diagnostic still remains non-evidence.

Update: Daily holding-plan point basis should be visible next to the relevant action line, not only buried in the notes column. Buy, upper-sell, and lower-risk cells may display local formula reason, prerequisites, required cross-checks, invalidation rules, activity status, and postmarket review focus. This is an explanation surface only; it does not create broker instructions, order templates, or executable trading actions.

Update: Daily holding-plan rows should also expose a compact row-level evidence-priority status derived from `decision_evidence.priority_model`, factor scores, missing inputs, and cross-evidence statuses. The status is a readability and handoff layer; it must not change the recommendation set, point prices, share counts, official-plan status, AI gate, or activity-evidence status by itself.

Update: The same row-level evidence-priority status should travel with formal artifacts, not only the live dashboard. Frozen holding-plan rows, premarket compact rows, decision-basis reports, postmarket `premarket_plan_compact`, postmarket `scenario_review_targets`, and visible postmarket Markdown may carry `evidence_priority_status`. This keeps AI/manual review aligned from premarket formation through postmarket learning, while remaining read-only explanation metadata.

### Operation Scenarios Are Review Contracts

Decision: Intraday operation scenarios in frozen holding plans must be structured review contracts, not only narrative text. Each scenario should carry action type, prerequisites, invalidation rules, postmarket evidence checks, point-basis reference, review outcome template, and an AI-only learning rule.

Rationale: The user wants premarket holding plans to cover buy/replenish, profit-taking/T, risk-control, and wait possibilities with clear success/failure paths. The postmarket AI review must be able to compare actual intraday behavior against the exact premarket assumptions and only then write learning memory. These fields are still manual-review inputs and must not become broker actions or order templates.

Update: `decision_chain_audit.py` must check the official target-date frozen holding plan and premarket Markdown through `scenario_contract_package`. An AI-reviewed file generated before the latest scenario contract schema is stale for this requirement even if its AI status is `ok`.

Update: At Beijing `2026-07-04 22:19`, `goal_completion_audit.py` and the objective-evidence contract were updated so `premarket_freeze_and_brief` depends on `scenario_contract_package`. This makes structured operation scenarios an acceptance-gate requirement for the official morning plan, not only a downstream postmarket review detail.

### Direct Goal Audit Is A Proof Surface

Decision: `goal_audit.py --direct` may build the seven-objective audit from local files and dashboard helper functions when the web dashboard is not open.

Rationale: The user needs a stable way to see whether the broad project goal is actually complete without depending on the browser/server being alive. Direct goal audit must remain read-only: it does not start HTTP, connect QMT providers, launch live-holdings polling, query accounts, call AI, or create broker/trading actions. A strict direct audit should still return non-zero when warning or missing items remain.

### QMT Runtime Quote Diagnostics Are Separate From Activity Evidence

Decision: Use `qmt_runtime_report.py` / `run_qmt_runtime_report.ps1` as the persistent proof surface for current local QMT quote-runtime connectivity. A report can move quote monitoring from missing to warning when miniquote/XtMiniQmt/58610/xtdata/subscription are available but no live tick or snapshot is proven. It cannot mark realtime monitoring fully ready unless a live tick callback or usable snapshot is actually observed, and it cannot count as order/trade activity evidence.

Rationale: The user needs after-hours clarity without false confidence. During closed-market or QMT snapshot gaps, terminal subscription success is useful evidence that the quote path is alive, but it is not the same as live market data. It also says nothing about委托/成交状态, which still requires `trading_activity_snapshot.yaml` or a date-matched archive from the explicit read-only activity path.

Update: At Beijing `2026-07-05 05:50`, `goal_completion_audit.py` was aligned with this rule: when `decision:qmt_runtime_diagnostic` is `ready`, the broad direct `realtime_quote_monitoring` gate may be `ready` because snapshot/subscription evidence proves the local quote path. This still does not close account activity, current-day order/trade, historical archive, or postmarket-learning gates.

### Postmarket Learning Readiness Is Not Learning Completion

Decision: Use `postmarket_learning_readiness.py` / `run_postmarket_learning_readiness.ps1` as a read-only guide for when and how to run the official AI postmarket learning workflow. It may show that timing, official plan, and AI readiness are prepared, and it may surface an activity-evidence gap, but it must not write memory or count as a learning sample.

Rationale: The user needs the postmarket learning loop to be deliberate and AI-reviewed, not a silent local draft. The readiness report prevents premature memory writes before the target session closes, preserves activity gaps, and exposes the exact official command to run only when due. The real completion proof remains `official_review=true`, `ai_review.status=ok`, and successful local memory write.

### Structured Learning Rank Signals Are Preferred Over Text Fallback

Decision: Official AI-ok postmarket reviews may carry structured `learning_rank_signals` governed by `learning_rank_contract.version=2026-07-05-learning-rank-contract-v1`. The dashboard ranking path should prefer those structured signals for later `memory_rank_adjustment`; text success/failure classification remains a fallback only.

Rationale: The user wants the system to learn why a premarket scenario worked or failed, not merely store a narrative note. Structured signals require code, direction, magnitude, reason, evidence family, scenario key/result, confidence, and verification, while preserving the rule that only official AI-ok reviews can affect ranking.

Update: At Beijing `2026-07-05 06:07`, the target-date postmarket draft was regenerated with `23` learning-rank signal targets and zero real signals. `learning_loop_probe` now proves one structured negative signal, one AI-ok text fallback, and ignored draft/AI-failed samples. This is mechanism proof only; no official learning sample exists yet.

### Total Goal Completion Audit Is The Acceptance Gate

Decision: Use `goal_completion_audit.py` / `run_goal_completion_audit.ps1 --direct --json` as the broad acceptance gate for the user's full AShare Copilot objective.

Rationale: Individual surfaces can be green for narrow reasons: official AI artifacts can pass while activity evidence is still missing, or goal-progress can show usable drafts while decision-chain gaps remain. The completion audit consumes both top-level goal progress and decision-chain evidence, then reports selected-plan boundaries, multi-evidence basis, AI artifacts, premarket freeze, quote coverage, holdings/cash constraints, current/historical activity evidence, postmarket learning, learning-rank effects, secret safety, and read-only execution safety in one checklist. It must remain read-only and must not call OpenAI, open `.env`, query broker accounts, start QMT providers, or write QMT state.

### Official Pipeline Must Skip Activity Probe When Readiness Fails

Decision: `daily_premarket_pipeline.ps1 -CollectActivity` must check the activity readiness child-process exit code directly. If readiness is not ready, the formal workflow must skip the long read-only activity probe and preserve activity evidence as missing.

Rationale: The quote runtime can be alive while the broker/account activity service is absent. Running the long probe while readiness is false wastes time and can confuse diagnostics. Skipping the long probe keeps the official AI package honest: the activity gap is visible, but it is not converted into no-activity evidence.

Update: Formal pipeline `.ps1` steps should be invoked through child `powershell.exe -NoProfile -ExecutionPolicy Bypass -File`, matching the printed command. This avoids parameter-binding drift from helper-function scope and keeps generated command text consistent with actual execution.

Update: The dashboard and copied holding-plan text should show the AI-reviewed frozen holding-plan rows directly when they exist. The frozen preview is the locked once-per-morning manual-reference plan; the intraday live daily-plan table remains a comparison, alert-line, and trigger-review surface. Showing locked rows does not create broker-side orders, triggers, QMT self-select writes, or automatic execution.

Update: Once a target-date canonical holding plan is AI-reviewed and marked as the official manual reference, later non-official local draft runs must not overwrite it by default. `holding_plan_snapshot.py` should preserve the canonical `YYYY-MM-DD.json/.md` and write the new local draft to `YYYY-MM-DD.draft.json/.draft.md` unless an explicit maintenance opt-in is supplied. This keeps the once-per-morning reference stable and prevents a diagnostic or non-AI refresh from silently downgrading the official plan.

### Sell-Side Suggestions Use Sellable Shares Only

Decision: Daily holding-plan profit-taking and downside risk-control quantities must use true sellable shares, capped at `min(position, available_position)`. Total position is display context only and must not be treated as immediately available for sell/risk suggestions.

Rationale: A-share holdings can include shares that are not currently sellable. The dashboard may still show price-only review lines when available shares are zero or unknown, but it must not produce misleading sell/risk quantities.

Update: The selected holding-plan API and UI should expose `sellable_position` and `locked_position` explicitly. The frontend should display `今日可卖` separately from `T+1/冻结`, and the holding-recommendation contract should fail if upper sell or lower risk-control quantities exceed sellable shares.

### Selected Holding Plan Is The Recommendation Surface

Decision: Use `精选持仓计划` as the user-facing selected portfolio surface. The local observation pool, sample pool, and candidate tracking can remain broad, but they do not directly resize the recommended group or create buy allocation.

Rationale: The user's advantage is sample size and broad scanning, but the usable output must be a small, subtractive portfolio plan. Recommended holdings should stay within the 8-seat ideal/hard cap and the 15-row total review cap; rows outside that selected set remain research, observation, or held-position risk review context.

Update: Non-recommended/extended rows should explicitly say they do not allocate buy shares. Their position context can show risk upper bounds, sellable shares, upper sell lines, and lower risk lines, but it must not look like a buy recommendation.

### Closed-Market Planning Uses Explicit Price Fallbacks

Decision: When QMT live quote/snapshot is absent, the daily holding plan may use candidate close, local `daily_bars` latest close, or a holdings-snapshot reference price derived from `market_value / position`, and must expose the price source in the API/UI.

Rationale: The user needs usable after-hours planning, but fallback prices must be visible so they are not mistaken for real-time ticks.

### Market Workflow Times Use Beijing Time

Decision: Market-facing dashboard times, premarket brief times, scheduled task target times, and converted next/last run times are displayed primarily as Mainland China time / Beijing time.

Rationale: The project monitors A-shares, and the user prefers to compare all workflow timestamps against the China market clock. Windows local scheduled-task times may still be shown as secondary reference text.

Update: The top-level dashboard "recent update" metric and holdings snapshot freshness checks also use Mainland China time / Beijing time, even if the user's local machine/browser timezone differs.

Update: The user explicitly reconfirmed that recent-update fields should use Mainland China time / Beijing time for A-share work; the user will convert against their own local time if needed.

Update: CLI premarket audit output and frontend clipboard handoffs should place `中国大陆时间/北京时间` directly beside generated/update timestamps, not only in a separate page label, so copied analysis text keeps the A-share market clock clear.

Update: Dashboard schedule health text, the schedule panel's next/last run fields, and CLI premarket schedule summaries should also place `中国大陆时间/北京时间` directly beside converted scheduled-task run times.

Update: The premarket schedule view may show a read-only countdown derived from the converted Beijing-time next-run value. The countdown is only display context and must not trigger, register, or modify scheduled tasks.

Update: `premarket_audit.py --wait` may wait and poll local dashboard APIs for readiness, but it must remain a passive verifier. It must not start the daily pipeline, collect news, query broker accounts, call AI, or create trading instructions.

Update: Frontend "recent" displays adjacent to the top-level market clock, including automatic premarket recent log/report times, research run/progress/log/report times, run-history times, and reminder event times, should also append `中国大陆时间/北京时间` so the A-share market time basis is visible without relying on browser locale assumptions.

### Publish External Notes To Latest Alias

Decision: A successful non-dry-run daily premarket pipeline with `-CollectExternalNews` must copy the generated timestamped external-notes YAML to `reports/external_notes/external-notes-latest.yaml`.

Rationale: The premarket brief consumes the timestamped file, while the dashboard external-notes status panel reads the latest alias. Publishing both keeps the archive and dashboard view consistent after automatic runs.

### Holdings Analysis Uses Local Snapshots

Decision: The normal user-facing dashboard workflow uses QMT read-only live holdings polling in QMT mode, writing the same masked `holdings_snapshot.yaml` snapshot structure for downstream analysis. Manual CSV/table import remains a maintenance fallback, not the primary workflow.

Rationale: The current QMT login can read positions and cash through the local read-only query path, and the user wants position/cash-aware advice without manual imports. Keeping the data flow as a masked local snapshot lets portfolio, holding-plan, and memory modules share one safe format without credentials or execution paths.

Update: `dashboard.py` still requires explicit `--live-holdings` to start account/position polling, but the non-technical one-click opener `.\open_dashboard.ps1` now enables live holdings by default in QMT mode. Use `.\open_dashboard.ps1 -NoLiveHoldings` for pure quote monitoring. The polling path remains account/position read-only, masks the account id, and has no trading methods.

Update: The holdings panel no longer shows manual CSV import as a main-page workflow. Its missing/stale guidance points to QMT login and one-click live-holdings refresh. The existing CSV/table parser and endpoints remain only as a fallback maintenance path.

### Position Advice Uses Real Holdings And Cash When Available

Decision: Portfolio recommendations, candidate reference sizing, and daily holding-plan drafts use QMT tick/snapshot prices plus live holdings snapshot position/cost/available-cash data when available. Additional observation shares are capped by available cash rounded down to the configured lot size.

Rationale: The user wants quote, position, and cash-aware advice without automatic execution. Using the live holdings snapshot as effective capital/cash context prevents advice from showing more additional observation space than the current available funds can support, while remaining local arithmetic only.

Update: Buy-side capacity should be labelled as `新增买入观察空间`, not generic `可观察` or `新增空间`. This wording is intentionally separate from `available_position` / sellable shares, which are used only for profit-taking and downside-risk scan quantities.

### Activity Snapshot File Is Not Target-Day Activity Evidence

Decision: `activity_snapshot_available` means a local read-only order/trade snapshot file exists. `activity_target_snapshot_available` / `activity_snapshot_matches_target` mean the snapshot is valid for the current planning target date. Historical archive coverage still uses separate evidence/archive/history fields such as `activity_evidence_code_count`, `activity_archive_snapshot_count`, and `activity_historical_code_count`.

Rationale: The user needs order/trade history as cross-evidence, but stale files and historical samples cannot be allowed to masquerade as today's entrusted/traded status. This keeps file existence, target-day operation evidence, stale snapshots, and accumulated historical review samples separate in holding plans, premarket packages, postmarket reviews, and AI handoffs.

Update: Decision-chain audit must expose historical activity coverage as its own gate. `historical_activity_coverage` is missing when there are no local activity archives and no verified broker historical backfill API. Holdings, cash, sellable shares, or current position size cannot satisfy the user's historical委托/成交 requirement.

Update: Dashboard activity-refresh attempts should also persist a separate local status file, `trading_activity_refresh_status.yaml`, so failures and never-run states stay visible in `/api/daily-plan` and decision-chain audit output. This status is evidence about the refresh attempt, not proof that today's activity snapshot exists; only a current-day snapshot can support same-day order/trade activity evidence.

Update: Dashboard activity refreshes must be bounded and must persist `running`, `timeout`, `failed`, or `success` status. A timeout, including the verified `2026-07-04T04:57:31+08:00` 20-second QMT read-only activity timeout, is a decision-chain gap and must not be counted as historical委托/成交 evidence. Reports and audits should show the timeout message beside the missing activity evidence so the user knows the channel was attempted but did not produce a snapshot.

Update: Standalone CLI activity probes and formal premarket/postmarket wrappers must use the same refresh-status file and timeout semantics as the dashboard. `run_activity_probe.ps1` exposes `-QueryTimeout` and `-StatusFile`, while `daily_premarket_pipeline.ps1` and `run_postmarket_review.ps1` pass them through. This keeps read-only activity evidence attempts auditable across official workflows without making account reads implicit or adding any execution capability.

Update: `run_activity_probe.ps1 -AutoUserdata` may try both local QMT userdata candidates, `userdata_mini` and `userdata`, after explicit `-ConfirmReadAccount`. The candidate list and per-candidate failures are safe diagnostics only. They must be preserved in `trading_activity_refresh_status.yaml` and downstream reports without exposing credentials, and a failed multi-candidate refresh must still count as missing activity evidence rather than no-activity evidence.

Update: Formal premarket/postmarket entrypoints may pass the same auto-userdata flag through their fixed whitelisted command paths. `daily_premarket_pipeline.ps1`, `run_postmarket_review.ps1`, `register_premarket_task.ps1`, and dashboard-launched fixed jobs can include `-AutoUserdata` only after the existing `-ConfirmReadAccount` guard. This keeps official AI packages aligned with the most complete read-only activity diagnostic path without making account reads implicit or adding broker execution capability.

Update: `decision_chain_audit.py` must enforce this command alignment. The formal workflow contract is ready only when the official premarket command, strict postmarket command, and standalone activity-refresh command all carry both `-AutoUserdata` and `-ConfirmReadAccount`; stale or partial command wiring is a workflow gap, not a cosmetic display issue.

Update: Postmarket review may fall back from a missing or date-mismatched current `trading_activity_snapshot.yaml` to a date-matched local archive under `reports/activity/`. The selected source must be exposed as `activity_snapshot_source`, and stale current snapshots or unrelated archive dates must remain mismatched/missing evidence instead of being promoted into same-day support.

Update: Formal AI packages should carry an explicit activity coverage report. `activity_evidence_report.py` summarizes each holding-plan row as current-day supported, date-matched archive supported, historical-only, or missing, and `holding_plan_snapshot.py`, `premarket_brief.py`, and `postmarket_review.py` include that compact report in their AI inputs. This report is still a coverage/audit surface only: `timeout`, `failed`, absent files, and `missing_refresh_timeout` rows must remain evidence gaps and must not be interpreted as proof that there were no orders or trades.

Update: Activity refresh failures should have their own diagnostic artifact. `activity_failure_report.py` reads local status/snapshot/archive/coverage files and classifies the gap, for example `refresh_timeout_no_snapshot`. This diagnosis may be carried into coverage reports, audits, and future AI packages to explain why order/trade evidence is missing, but it is still not order/trade evidence and cannot lower the activity gap by itself.

Update: Official AI-reviewed packages may be regenerated with an activity-failure diagnostic even while the true activity evidence gap remains missing. This is allowed and desired: it tells AI and the user why the order/trade evidence is absent, but does not authorize treating timeout/missing as no orders or no trades.

Update: Activity failure diagnostics must also record the local Python interface scope. As of Beijing `2026-07-04 10:38`, `activity_failure_report.py` writes `xttrader_interface_capability` showing current-day `query_stock_orders/query_stock_trades` scope and no discovered historical order/trade method candidate. QMT client UI references to history-data-query areas are not enough to claim Python historical order/trade backfill. Until an official broker-supported method is verified, historical order/trade evidence must be accumulated from successful daily read-only archives.

Update: The live daily holding plan may display the latest local activity-failure interface scope in its summary, decision-basis contract, formal workflow contract, and frontend governance/copy text. This is allowed only as read-only capability metadata. It must not count as order/trade evidence, must not lower activity gap counts, and must not replace a current-day snapshot or date-matched archive.

Update: The live daily holding plan and decision-basis report may also expose the compact Broker/QMT support request derived from the activity failure diagnostic. This is the same read-only current-day entrust/order-status/trade query ask used in formal packages, and it must remain metadata only; it does not prove permission, start services, query accounts, or close the activity evidence gap.

Update: Historical activity coverage now requires a rolling sample window of at least 20 distinct read-only archive dates with historical code coverage, unless a broker-supported historical backfill API is verified. A raw archive count without distinct dates is insufficient, and holdings, cash, sellable shares, current position size, refresh-status files, or support-request artifacts cannot satisfy historical order/trade evidence. With `distinct_archive_days=0`, the gate must remain missing.

### Self-Select Is An Observation Pool, Not The Holding Plan

Decision: Local self-select/watchlist rows are an observation pool. The dashboard's daily holding plan is a separate ranked subset built from current holdings and latest research candidates. The holding plan is capped at 15 review rows, defaults to a recommended-holding view capped at 8 rows, and reports how many source rows were automatically excluded.

Rationale: The user wants to use the project's sample-size advantage without turning every observed stock into a recommended position. A capped, ranked holding plan creates a subtraction mechanism: new self-selected names can improve the research pool, but they do not automatically consume recommended portfolio slots.

Update: The operating model is now explicitly sample breadth plus portfolio restraint. `样本池复核`, `候选样本池`, and `观察池/设置` can grow freely for research and tracking, but visible buy-side sizing belongs only to `精选持仓计划 -> 推荐持仓`; the recommended set should normally stay at 8 or fewer rows and must never exceed the 15-row total review cap.

Update: Buy-side allocation is recommended-holding-only. Extended holding-plan rows remain visible for observation, profit-taking, downside-risk, and rationale review, but they do not receive scanned buy price/share/value recommendations. This prevents a larger self-select pool from automatically diluting the day's recommended buy allocation.

Update: Pure self-select rows are observation-only unless they are also real holdings or current research candidates. They are counted in daily-plan source/subtraction metadata and can appear in excluded preview, but they do not become holding-plan actions solely because the user added them to `watchlist.yaml`.

Update: The `组合复核` surface is a review and observation surface, not the final recommended position list. Candidate rows in that surface must not show buy-share or buy-value recommendations; those are generated only after a row enters the daily holding-plan recommended group.

Update: `样本池复核` must not publish visible buy-share or buy-value sizing for any observation/sample row, including watchlist rows with apparent risk-budget capacity. It may show current holding relation, risk/evidence context, and next review action, but `additional_shares`, `reference_shares`, and `reference_value` should stay zero on that surface. Any hidden raw sizing is diagnostic only; actionable buy price, shares, and value belong only to `精选持仓计划 -> 推荐持仓`.

Update: The holding-plan subtraction mechanism must be visible in the dashboard. The daily holding-plan panel should show an excluded/retained preview such as `今日自动减法` so adding more observation samples does not feel like silent recommendation churn.

Update: Latest research candidates participate in daily holding-plan ranking automatically. Adding a candidate to the local observation pool is optional tracking and must not be treated as a prerequisite for ranking, a portfolio slot, or a recommendation. The only place that may generate buy-side shares/value is the daily holding-plan recommended group.

Update: The 15-row holding-plan review list and the recommended-holding group are separate. The review list may include current holdings for profit-taking and downside-risk review, but recommended buy-allocation slots are chosen by a dedicated score capped at 8 rows. Self-select/watchlist membership, candidate tracking, and saved local observation lines do not add recommendation score by themselves.

Update: The dashboard must default the daily holding-plan table to the recommended-holding view, not the full 15-row review list. `扩展复核` and `全部` remain available for manual review, but copy, bulk apply, and bulk save actions operate on the currently visible view so hidden extended rows are not processed accidentally.

Update: The recommended-holding group must be candidate-signal-only and market-access-aware. Pure holdings, pure observation-pool rows, saved local observation lines, and restricted-board rows may remain in extended review or automatic subtraction, but they must not be used to fill recommended-holding slots just to reach 8 rows. It is acceptable for the recommended group to be smaller than 8 when the current research-candidate pool does not justify more names.

Update: Observation-pool convenience actions should not look like portfolio recommendation decisions. Bulk candidate add can write eligible visible candidates into the local observation pool without a second recommendation-style confirmation, and the UI should not jump/highlight a holding-plan row after observation-pool add, because the daily holding plan already ranks current candidates independently.

Update: When a real holdings snapshot is available, it is the source of truth for current shares. Stale manual `watchlist.yaml` position values must not promote a non-held observation row into the holding plan as if it were a real holding. Manual watchlist positions are only fallback context when no holdings snapshot is available.

Update: Buy-side allocation requires research-candidate support, not just recommended-row membership. The daily holding plan first selects the best rows from the full source pool into the recommended group capped at 8, then fills extended review rows up to the 15-row hard cap. A recommended row that is only a held-position risk/profit-taking review can stay visible for management but must not receive new-buy price/share/value unless it also has an active research-candidate signal.

Update: Candidate and portfolio-review wording must preserve this boundary. Candidate actions should be labelled as `跟踪样本`, and the broad portfolio/sample surface should be labelled as `样本池复核` or equivalent review language, not as the final recommended portfolio. Tracking a sample only records it locally; it must not look like approval for a recommended holding slot.

Update: The recommended-holding group is a daily seat model. The optimal operating set is controlled at 8 or fewer core rows, with a hard 15-row total review cap. The observation pool, candidates, and current holdings form a large sample pool, but each refresh must re-rank and subtract lower-priority names instead of letting the sample count expand the recommended portfolio.

### AI Readiness Is A Local Gate Check

Decision: Expose AI environment readiness through a sanitized local status helper, dashboard API, daily-plan summary, and decision-chain audit check.

Rationale: Official premarket briefs, frozen holding plans, and postmarket learning samples require AI review, but the user needs to see whether the environment is ready before launching the strict workflow. The readiness check must report missing `ASHARE_COPILOT_AI_ENABLED=1` or `OPENAI_API_KEY` clearly, while never printing the key value and never making an OpenAI request.

Update: `ai/readiness.py`, `ai_readiness.py`, `run_ai_readiness.ps1`, `GET /api/ai-readiness`, `/api/daily-plan summary.ai_readiness`, and the decision-chain `ai_readiness` check are status surfaces only. A ready environment permits requesting compact-package AI review; it is not itself an AI-reviewed plan, official premarket brief, or learning sample.

Update: The observation-pool risk-measurement panel is not a recommendation surface. It may show risk budget, position cap, current position, risk line, price zone, and reward/risk context for observed names, but it must not display per-stock additional buy shares or values. Recommendation buy shares and buy value are generated only by `精选持仓计划 -> 推荐持仓`.

Update: The dashboard should use `观察池` for the local watchlist/self-select pool in the main user workflow. The underlying local file can remain `watchlist.yaml`, but the visible product language should keep observation-pool tracking separate from `今日持仓计划 -> 推荐持仓`. Backend naming should also prefer daily holding-plan wording over daily price-plan wording.

Update: Recommended-holding ranking must include evidence preselection before the 8-row group is chosen. Candidate score, holding context, and official review-memory adjustment are no longer enough by themselves; the ranking also uses a bounded preselection adjustment from local historical bars, candidate reasons, research/external notes, read-only activity evidence, holdings/cash context, and cross-evidence status. Observation-pool membership still adds no recommendation score.

Update: The project's sample-size advantage should enter the holding plan as comparative evidence, not as a larger portfolio. A local broad-market benchmark from `daily_bars` may adjust and explain recommendation priority by comparing each stock with wide-market median performance, but it does not expand the 8-seat recommended group, does not make observation-pool membership a recommendation signal, and does not replace sector, company, news, activity, or AI/manual evidence review.

Update: The same daily seat model must survive the formal workflow. Frozen holding-plan snapshots, final premarket briefs, compact AI packages, and postmarket scenario-review targets should carry the recommended-seat cap, 15-row review cap, automatic-subtraction count, sample-pool boundary, and per-row preselection evidence so the official workflow cannot drift back into treating every observed sample as a recommended position.

Update: Premarket readiness must not imply that the intraday `/api/daily-plan` draft is the official plan. A target trading date is formally ready only when the premarket brief is fresh and AI-reviewed, and the matching frozen holding-plan snapshot exists with `ai_review.status=ok` / `official_manual_reference=true`. Missing, stale, or non-AI-reviewed frozen plans are a critical readiness gap, even if the live draft table is populated.

Update: Buy, profit-taking, and risk-control point levels must carry an explicit multi-factor `point_basis`. The local formula reason is only one input. Each point basis should expose evidence priority, cross-evidence support/conflict/missing counts, read-only order/trade evidence status, side-specific invalidation conditions, and postmarket review focus. Frozen holding plans, premarket briefs, and compact AI packages must preserve this point-basis layer so AI can audit the price lines instead of merely seeing the resulting numbers.

Update: Real holdings are prioritized inside the 15-row daily holding-plan review cap before non-held recommendation candidates fill the remaining seats. The recommended group still has an 8-row hard limit and still requires current research-candidate support, but it should shrink below 8 when necessary to keep all current holdings visible for profit-taking and downside-risk review. This prevents a large candidate/sample pool from squeezing existing positions out of the user's daily portfolio workflow.

Update: New goal-progress and morning-workflow code should use `holding_plan` for the daily holding-plan objective. The old `price_plan` key is retained only as a compatibility alias in consumers such as `morning_check.py`; it should not be reintroduced as the primary product identity.

Update: Analysis-context copy, frozen holding-plan packages, premarket briefs, and postmarket reviews must preserve the same separation as the dashboard: `recommended_items` are the small recommended-holding discussion surface, while `extended_review_items` are not recommended positions and should be used only for profit-taking, downside-risk, evidence review, or observation-pool context. Compact packages may include adaptive review questions, but those questions challenge the recommendation; they do not expand the recommended-holding count or create broker actions.

Update: The recommendation-boundary audit must check the contract, not only row counts. A core recommended row must have a current research-candidate signal and must not be blocked by the market-access profile; non-core rows must not receive buy-share allocations; and summary flags must preserve candidate-signal-only buy allocation. The dashboard should expose this boundary as a visible compact contract strip so the user can see that observation-pool size is sample breadth, not portfolio size.

Update: The intended operating model is sample breadth plus portfolio restraint: the observation/candidate pool may grow freely for research, but the daily recommended-holding group should normally stay at 8 or fewer names and never exceed the hard 15-row total review cap. Each refresh re-ranks and subtracts lower-priority names instead of requiring the user to manually prune every tracked sample.

Update: `/api/daily-plan` must publish a structured `holding_recommendation_contract` so the seat model is machine-checkable, not just described in copy. The contract must state that self-select only expands the sample pool, candidate tracking is local tracking only, recommended holdings are the buy-allocation surface, each refresh re-ranks and subtracts, recommended holdings stay within 8 rows, total review stays within 15 rows, and extended rows cannot receive buy-share allocation.

Update: Candidate/sample tracking should not ask a recommendation-style confirmation merely because it may add rows to the local observation pool. If there are unsaved observation-pool edits, the frontend should save those local edits first and then track the sample, rather than forcing the user to decide whether tracking affects recommended holdings.

Update: Automatic subtraction must be explainable, not a hidden sort. Rows shown in `excluded_preview` should carry a subtraction reason, evidence gaps, and a next action so the user can see whether the row needs more research, a fresh candidate signal, activity evidence, AI/manual review, or simply remains outside the small daily seat model. These explanations must not expand the recommended-holding cap by themselves.

### Decision-Chain Audit Is Read-Only

Decision: Use `decision_chain_audit.py` / `run_decision_chain_audit.ps1` as the explicit proof surface for whether the holding-plan workflow is covered end to end.

Rationale: The user needs to know whether the system is still mixing self-select samples with true recommended positions, and whether the recommendation is backed by holdings/cash, historical price action, market/industry context, company/news notes, activity evidence, trading memory, AI gates, and learning loops. A read-only audit makes those gaps visible without adding another recommendation surface or any execution path.

Update: The audit may return `missing` while the dashboard still has useful local draft recommendations. In that state, use the result to decide what evidence to collect next; do not treat a populated live table as an official AI-reviewed daily plan.

Update: The dashboard should show the same audit as a first-class overview panel through `GET /api/decision-chain-audit`. This panel is a visibility and accountability surface only; it must not run pipelines, query credentials, call AI, refresh QMT, alter the observation pool, or create trading instructions.

Update: The audit must check the live `decision_review_contract`, not only the downstream frozen/AI package contract. If `/api/daily-plan` does not expose the contract, or if the contract loses the 8/15 portfolio boundary, six evidence families, seven cross-checks including AI context expansion, activity-refresh metadata, official AI gates, or manual-only safety boundary, the decision chain should show a gap before any live draft is treated as complete.

Update: Decision-chain audit and decision-basis reports may run in direct local mode when the dashboard HTTP process is unavailable. Direct mode should reuse the same dashboard helper functions and local files, but it must not start the QMT quote provider, query broker accounts, call AI, start workflows, write QMT self-select groups, or create trading instructions.

Update: Frozen holding-plan snapshots may also run in direct local mode. `holding_plan_snapshot.py --direct` / `run_holding_plan_snapshot.ps1 -Direct` may build the same premarket snapshot from local dashboard payload helpers without requiring the HTTP dashboard process. This path becomes an official manual reference only when AI review is explicitly requested and the returned review passes the local quality gate; otherwise it remains a local draft. `daily_premarket_pipeline.ps1 -DirectHoldingPlanSnapshot` may use this path inside the official premarket workflow. Direct snapshot mode still must not start QMT quote providers, query broker accounts, read secrets, or create trading instructions.

### AI Review Packages Carry A Shared Contract

Decision: Frozen holding-plan, premarket-brief, and postmarket-review compact AI packages must carry one shared `decision_review_contract`.

Rationale: The user needs AI to challenge the basis and priority of recommendations, not merely summarize local prices, scores, or available cash. A shared contract keeps the AI review focused on the same portfolio boundary, evidence priority model, required cross-checks, context-expansion duty, activity-refresh status, official gates, and safety boundary across premarket and postmarket workflows.

Safety limit: the contract is metadata for review only. It must not create row scores by itself, call AI by default, write QMT self-select groups, query credentials, submit orders, cancel orders, or create broker instructions.

Update: The same shared contract should also be exposed by the live daily holding-plan draft as `summary.decision_review_contract`. This keeps the browser, clipboard handoff, and decision-chain audit aligned with the official AI review standard before a plan is frozen, while still preserving the rule that the live draft is not official until target-date AI review succeeds.

Update: Formal compact AI packages may carry `research_gap_work_queue` so AI can see the recommended-row evidence work queue before judging the plan. The queue is a missing-evidence map, not a supporting-evidence source: it must not increase confidence, reduce gap counts, alter recommended seats, or replace verified research notes, real QMT read-only activity snapshots, or official postmarket learning samples.

### AI-Added Context Becomes A Verification Queue

Decision: Structured context that AI adds during frozen holding-plan, premarket-brief, or postmarket-review analysis must be stored as an `ai_context_expansion` verification queue, not as final truth, activity evidence, learning memory, or broker action.

Rationale: The user wants AI to look beyond the local deterministic scan, but AI-inferred follow-up angles are still hypotheses. They are useful because they show what should be verified next; they are dangerous if the project treats them as proven evidence or turns them into automatic portfolio changes.

Update: `analysis/ai_context_expansion.py` now converts AI structured context-expansion items into queued follow-up checks with category, trigger reason, comparison target, decision effect, verification text, field-completeness status, and explicit policy flags. Frozen holding plans and premarket briefs store their own queue. Postmarket reviews carry the premarket queue forward and may store a separate postmarket queue only after an official AI review. `decision_chain_audit.py` exposes this as `ai_context_expansion_queue_package`, and `goal_completion_audit.py` includes it under formal AI and postmarket review memory gates.

Safety limit: These queues must not improve evidence coverage by themselves, count as QMT activity evidence, write trading memory by themselves, change recommended seats without later verified evidence, call OpenAI on raw tick streams, query credentials, submit orders, cancel orders, or create broker instructions.

### Research Gap Reports Are Not Evidence

Decision: Use `research_gap_report.py` / `run_research_gap_report.ps1` to generate a source-by-source TODO list for missing company, sector, macro/news, risk, activity, memory, and data-quality evidence.

Rationale: The user wants the system to go beyond price and cash scans, but fabricating or placeholder-filling `research_notes.yaml` would be worse than leaving a gap. A generated TODO report makes the missing evidence explicit while preserving the distinction between "needs research" and "verified evidence."

Update: A gap report can feed human or AI research work, but it must not improve evidence coverage by itself, change a recommended-holding slot, add an observation-pool row, write QMT self-select groups, or create any trading action.

Update: The report may also include a per-stock `work_queue` for premarket triage. The queue is still only a missing-evidence organizer: research-note actions need verified sources before they become evidence, QMT activity blockers need a real read-only snapshot/archive, and memory blockers need official AI postmarket review samples.

### Daily Holding Plan Separates Scanned Recommendations From Reminder Lines

Decision: The daily holding-plan table must show scanned buy/profit-taking/downside-risk recommendations directly, including price, shares, and approximate value. Saved reminder lines remain separate local watchlist fields that require explicit user confirmation before being persisted.

Rationale: The user expects the assistant to scan current quotes, holdings, and available cash automatically, while still preserving the safety boundary that no recommendation becomes a broker instruction or order path.

Update: At Beijing `2026-07-10 06:34`, `今日待办` and `run_morning_check.ps1` were aligned with this boundary. They now describe the plan as `复核今日持仓动作`, `推荐/持仓提醒`, `上行处理`, and `下行风控`; they must not instruct the user to manually save reminder lines as the main workflow. Reminder-line storage remains a local optional configuration path, not the primary holding-plan action model.

### Premarket Holding Plan Is Frozen With The Premarket Brief

Decision: The daily premarket pipeline should generate a frozen holding-plan snapshot after the premarket brief for the same target trading date.

Rationale: The user cannot operate against a recommendation that keeps drifting intraday. A frozen premarket artifact gives the day a stable reference for manual review, intraday observation, and postmarket learning. The live dashboard can still update quotes, but the official day plan is the frozen premarket snapshot.

Update: The snapshot step reads only the local dashboard `/api/daily-plan` endpoint and writes local JSON/Markdown. It is non-fatal by default if the dashboard is not running, but `-RequireHoldingPlanSnapshot` can make it mandatory for stricter workflows.

Update: The final premarket brief should be generated after the frozen holding-plan snapshot exists. The daily pipeline may create an earlier local brief draft for context, but the operational final brief must be regenerated with `--holding-plan ... --require-holding-plan` so it contains the capped holding plan, core/extended split, daily price points, scenario map, and evidence gaps.

### Premarket Holding Plan Rows Carry Manual Scenario Plans

Decision: Each frozen premarket holding-plan row should carry a structured, manual-only `scenario_plan` for the day's likely intraday cases: pullback buy/replenish review, strength profit-taking/T review, downside risk-break review, or no-action waiting. Postmarket review should extract these into `scenario_review_targets` so the day's outcome can be judged against the premarket rationale.

Rationale: The user needs the system to help operate a small, capped holding plan instead of a sprawling self-select list. Scenario plans make the plan actionable as a review map while preserving the safety boundary: they are not orders, not broker triggers, and not automatic execution.

### AI Reviews Compact Decision Packages Only

Decision: Premarket brief, premarket holding-plan, and postmarket-review AI analysis is available only through explicit flags and environment-gated configuration. The analyzer receives compact evidence packages, not raw tick streams, credentials, or broker secrets.

Rationale: The user wants AI to be part of the real decision loop, but the project safety boundary still forbids per-tick AI calls, credential handling, and automated trading. Compact package review lets the assistant compare holdings, price action, history, news, activity, and missing evidence while staying auditable and local-first.

Update: Strict AI gates are allowed for premarket briefs and premarket holding-plan snapshots. `run_premarket_brief.ps1 --require-ai`, `run_holding_plan_snapshot.ps1 -RequireAI`, and `daily_premarket_pipeline.ps1 -RequireAIPremarketBrief -RequireAIHoldingPlan` may fail the workflow when AI review is requested but not successfully configured, while still keeping AI environment-gated and limited to compact packages.

Update: `daily_premarket_pipeline.ps1 -Official` is the preferred formal premarket entrypoint. It expands to require a frozen holding-plan snapshot plus AI-reviewed premarket brief and AI-reviewed holding plan. Draft mode remains available for local artifact generation, but formal references should use `-Official` rather than a long manually assembled flag set.

Update: The live dashboard daily holding plan is a draft surface. The official daily manual-reference plan is the frozen premarket snapshot after successful AI review. If AI is not configured or fails, the deterministic plan remains a local draft/evidence package and must be labeled as such rather than treated as final advice.

Update: The premarket brief follows the same draft/official split. A fresh deterministic brief can be saved locally, but dashboard readiness should keep it in warning state until `official_brief=true` / `ai_review.status=ok`; strict official premarket workflow should fail rather than silently treating an unreviewed brief as final market context.

Update: Postmarket review follows the same distinction. A review package can be generated locally without AI, but only `postmarket_review.py --ai --require-ai` / `run_postmarket_review.ps1 -AI -RequireAI` can mark it as an official learning sample for memory write workflows. This preserves the user's learning-loop goal without allowing silent deterministic summaries to become training evidence.

Update: Dashboard-launched postmarket review must use the same strict path, not a looser UI shortcut. The `决策记忆 -> AI盘后复盘` button may launch only the fixed `run_postmarket_review.ps1` wrapper with explicit confirmation, optional confirmed read-only activity refresh, and `-WriteMemory`; it must still fail rather than write learning memory when AI review is missing, low-quality, or not official.

Update: Postmarket learning memory must also pass a timing gate before AI is called. `postmarket_review.py --write-memory` refuses future trading dates and same-day reviews before the Mainland China postmarket window, writes only a draft artifact with `postmarket_review_timing`, skips the AI call, and returns non-zero. This prevents an unclosed target date from becoming a fake official learning sample.

Update: `learning_loop_probe.py` is the proof surface for the ranking-learning mechanism. It may use only temporary synthetic data to prove that official AI-ok postmarket reviews can alter future `memory_rank_adjustment` while drafts and AI quality failures are ignored. A ready probe is not a real learning sample and must not make `postmarket_learning` ready by itself.

Update: AI review must follow a versioned dynamic cross-evidence protocol, currently `2026-07-05-structured-context-expansion-v2`. The analyzer must inject this protocol into compact packages and require ordered sections for conclusion/confidence, evidence mutual-check matrix, counter-evidence/conflicts/gaps, manual scenario plan, point/position constraints, postmarket learning, missing data, and boundary statement. It is not acceptable for AI to merely restate local scores, ranks, scan prices, or share counts.

Update: The user's listed evidence families are a floor, not a ceiling. AI must review company events vs price, news/risk/global context vs price, price action vs news/industry/company explanations, sector/index vs stock, read-only order/trade activity vs plan quantity/execution process, prior review memory vs current selection reason, and at least two distinct extra context-inferred checks. Those extra checks must now be structured with category, trigger reason, comparison target, decision effect, and later verification; fixed keyword hits alone are insufficient. Missing, stale, date-mismatched, or unmapped evidence must be called a gap, not treated as support.

Update: AI API success is not official review success. The shared analyzer must run a local quality gate over the AI text and return `quality_failed` unless the review contains the required sections, explicit cross-evidence, counter-evidence/gaps, enough evidence families, at least two distinct context-inferred extra checks, at least two structured context-expansion items with all required fields, manual-only boundaries, and learning-loop discussion. Strict premarket and postmarket workflows continue to accept only `ai_review.status == "ok"`.

Update: Compact packages must stay below the analyzer package cap before any official AI review is trusted. If a holding-plan, premarket-brief, or postmarket-review package grows too large, reduce it to row-level review cards and short governance/evidence summaries instead of sending full local artifacts. The full JSON/Markdown files remain local audit records; AI receives only the compressed package needed for research review.

### Decision Evidence Must Preserve Evidence Gaps

Decision: Holding-plan rows must expose a structured evidence package with prioritized factors, local historical price-action context, and a cross-check matrix that marks required comparisons as covered or missing.

Rationale: The user explicitly rejected a plan that only scans current price, position, and cash. The assistant's advantage is comparing many evidence families and also saying which comparisons are missing. A missing company report, news mapping, sector mapping, activity snapshot, or review sample must remain a visible gap for AI/manual review rather than being silently treated as supportive evidence.

Update: Decision evidence must also expose `cross_evidence_checks`, a row-level comparison layer that states whether major evidence families support, conflict, need AI review, or are missing. This is stronger than a factor checklist: company events, news/risk, price action, sector structure, read-only activity, and review memory must be compared against each other so the holding plan can show contradictions instead of hiding them inside a single score.

Update: Structured local research notes enter only through the evidence layer. `research_notes.yaml` can provide company, sector, macro/global, and risk notes for `/api/daily-plan` and `premarket_brief.py`, but those notes are not observation rows, candidate rows, recommended holdings, QMT self-select writes, or trading instructions.

Update: the dashboard and copied holding-plan package must expose the evidence priority model and cross-evidence requirements directly. It is not enough for the backend to compute factor scores; the user must be able to see whether the plan is relying on position/cash/risk, historical price action, sector/market, global/news, company events, or trading-memory/activity evidence, and whether required comparisons are supported, missing, or pending AI review.

Update: the evidence layer must influence recommended-holding selection, not only explain already selected rows. `dashboard.py` now builds compact preselection evidence for the full planning pool and writes `preselection_evidence_score`, `preselection_rank_adjustment`, confidence, conflict count, and missing count into row and summary payloads before sorting. This keeps the recommendation layer small and evidence-aware while preserving the manual/AI review gate.

### Read-Only Activity Evidence Is Code-Summarized And Archived

Decision: QMT order/trade activity may enter holding-plan and postmarket-review evidence only as read-only, compact, per-code summaries after explicit confirmation. The activity probe should support timestamped local archives so repeated daily snapshots can become historical activity samples.

Rationale: The user wants historical委托、委托状态、成交行为 to influence recommendations, but the phase-1 safety boundary forbids any execution path and the observed official local QMT order/trade query methods return current-day activity. Per-code summaries let the system compare activity against current plans without sending raw lists everywhere, while archiving preserves future learning samples without broker-control features or credentials.

Update: Daily-plan evidence loading now merges `reports/activity/*.yaml` archives into per-code historical summaries. The current-day snapshot remains separate, but repeated after-close exports can accumulate order/trade-status context for later cross-evidence and AI review. This is still read-only evidence, not historical order-query capability beyond what QMT exposes locally.

Update: Activity evidence must carry freshness quality. The holding plan and postmarket package should distinguish same-day/current activity, stale current snapshots, historical-archive-only context, unknown-date snapshots, and missing activity. Only date-matched activity should be treated as strong evidence for today's operation process; every other state remains a visible evidence gap for AI/manual review.

Update: Current holdings must not be treated as historical order/trade evidence. A position can support the position/cash/risk factor, but it does not cover `历史委托/成交行为 vs 当前仓位计划`. Fresh current-day activity may support that check; stale or historical-only matched activity remains `needs_ai_review`; missing activity remains a gap.

Update: The formal premarket pipeline may refresh read-only activity evidence only through an explicit flag pair. `daily_premarket_pipeline.ps1 -CollectActivity -ConfirmReadAccount [-ArchiveActivity]` can run the activity probe before freezing the holding plan so that order/trade status is part of the same day's evidence package. This must remain optional and explicit; it does not become a default account read and cannot create any order, cancel, broker-control, or credential path.

Update: Dashboard-launched premarket refreshes and registered scheduled-task previews may carry the same activity-evidence flags, but only as a fixed whitelisted parameter set. The dashboard POST path requires `confirm=true`, and activity evidence additionally requires `collect_activity=true` plus `confirm_read_account=true`; the scheduled-task helper refuses `-CollectActivity` unless `-ConfirmReadAccount` is also supplied. This keeps the formal entrypoints aligned with the evidence goal without opening arbitrary command execution or trading capability.

Update: When a standalone read-only activity probe cannot open a separate QMT account-query session, the dashboard may refresh activity evidence by reusing the already-connected live holdings provider. This path is still explicit and confirmed through `POST /api/activity-refresh`; it writes only `trading_activity_snapshot.yaml` and optional local archives, and it must not add any broker order, cancel, staging, credential, or account-control capability.

### Daily Sell Scans Use Sellable Shares

Decision: Daily holding-plan sell-side scanned share quantities must use the holdings snapshot's `available_position` / sellable quantity, capped by total position, and must not default to total holding quantity.

Rationale: A-share holdings can include shares that are not currently sellable, such as same-day buys or otherwise unavailable quantities. Showing total position as the sell-side scan quantity makes the local plan misleading, even though it still does not trade.

Update: Profit-taking and downside-risk rows may show a price-only review when sellable quantity is unknown or zero, but they must not fill total-position share counts. Buy-side `新增买入观察空间` is a separate cash/risk-budget concept and must not be presented as sellable quantity.

### Daily Holding Plan Separates Profit-Taking From Downside Risk

Decision: Daily holding-plan rows must show profit-taking observation and downside risk/stop-loss observation as separate lanes. The higher line uses the local `planned_sell_price` field as a profit-taking/target reminder, while the lower line uses the local `stop_loss` field as a downside risk reminder.

Rationale: A held stock needs both an upside target/reduction plan and a downside risk line. Calling the higher line generic "sell" made it look like the system only watched rallies and ignored drawdowns. Keeping the two lines separate makes the advice clearer while still preserving the safety boundary: both lines are local reminders only and cannot place trades.

### Market-Access Restrictions Apply Only To Action Surfaces

Decision: The current local profile restricts 创业板 buy-side actions. Restricted-board stocks with no current holding are hidden from candidate action lists, portfolio recommendations, and daily holding plans. Quote monitoring, historical research, research coverage, and stored candidate history remain unfiltered.

Rationale: The user currently cannot buy 创业板 but still wants complete historical research. Keeping the restriction in `risk_profile.yaml` lets the system suppress actionable buy-side prompts without deleting data or changing the research universe.

### Candidate Bulk Add Reuses Local Review Path

Decision: Both one-click visible candidate tracking controls, including the top `样本池复核` candidate view and the lower `候选样本池`, must reuse `/api/candidates/review` for each tracked candidate and must not create a separate QMT self-select, broker, order, or instruction path.

Rationale: The user needs a faster way to add a filtered shortlist into local observation from the screen they are actually reviewing. Reusing the row-level review endpoint preserves duplicate checks, candidate review history, market-access restrictions, name enrichment, and the phase-1 safety boundary.

Update: Candidate bulk tracking must be worded as local sample tracking only. It must not imply that candidates need to be tracked before the holding plan can rank them, because the daily holding plan already considers the latest eligible research candidates.

### Dashboard Tables Prefer Readability Over Sticky Actions

Decision: Wide dashboard tables should stay large, horizontally scrollable, and non-overlapping. Daily holding-plan and candidate action buttons scroll with their rows instead of using sticky right-side columns that can cover middle-column content.

Rationale: The user needs to inspect Chinese names, price levels, position references, and plan notes at a glance. Hiding text behind fixed action columns makes the dashboard look incomplete, while horizontal scrolling is predictable and keeps all row content readable.

### Keep Trading Memory Inside This Repo But In A Separate Database

Decision: Add trading memory inside AShare Copilot for now, but store it in `trading_memory.sqlite3` instead of mixing it into `ashare_copilot.sqlite3`.

Rationale: The user needs every concrete portfolio/position/timing suggestion and daily holdings snapshot preserved while the main project architecture is still evolving. Keeping the module inside the repo avoids premature multi-project overhead, while a separate SQLite file prevents monitoring/research rows from mixing with higher-value decision records.

### Trading Memory Is Journaling Only

Decision: Trading memory records advice, scenario plans, portfolio snapshots, position snapshots, and outcome reviews only. It must not create order-capable paths.

Rationale: The project's current safety boundary remains quote monitoring, research, local advice, and journaling. Decision history is useful for model improvement, but it must not become an execution layer during phase 1.

Update: Dashboard trading-memory summary counts must use database aggregate counts, not the number of rows shown in the recent-record display list. Recent lists may be capped for readability, while counts such as `plan_count` and `today_plan_count` must remain accurate for workflow status and portfolio memory signals.

### Dashboard Trading Memory Is Read-Only First

Decision: The dashboard may display and copy recent trading-memory records, missing-snapshot reminders, and review prompts, but it must not write memory records or run related commands without a future explicit confirmation flow.

Rationale: The user needs a visible place to use decision history during analysis. Keeping the first dashboard version read-only avoids accidental journaling, account queries, command execution, AI calls, or trading instructions.

### Dashboard Snapshot Archival Requires Confirmation

Decision: The dashboard may archive the current local `holdings_snapshot.yaml` into `trading_memory.sqlite3` only after the user clicks `归档快照` and confirms in the browser. It skips duplicate same-day snapshots.

Rationale: The user needs holdings history to support later portfolio recommendations. This is a local journaling write, not a broker-account read or trading action, so it is allowed only behind explicit confirmation and duplicate protection.

### Dashboard Portfolio Reviews Can Be Saved As Advice Memory

Decision: The dashboard may record the current deterministic portfolio-recommendations state into `advice_journal` only after the user clicks `保存复核` and confirms in the browser.

Rationale: The user wants future recommendations to account for prior analysis. Saving the reviewed dashboard state creates durable decision context without querying accounts, calling AI, executing commands, or creating trade instructions.

### Dashboard Outcome Reviews Can Be Saved Manually

Decision: The dashboard may record a manual outcome review for a recent advice row into `outcome_reviews` only after the user types a conclusion and confirms in the browser.

Rationale: The user needs prior advice to become reviewable experience rather than passive notes. Keeping this manual and local preserves the safety boundary: no broker fill inspection, no account query, no AI call, no command execution, and no trading instruction.

### Portfolio Recommendations Can Use Read-Only Memory Signals

Decision: Portfolio recommendations may read local trading memory and attach conservative row-level signals for explicit stock-code matches, while keeping general memory notes at summary level.

Rationale: The user wants recommendations to account for current holdings and prior analysis. Treating memory as read-only review context improves continuity without letting old advice silently become an execution path or overwrite current watchlist, holdings, risk, or candidate data.

### Outcome Reviews Supersede Reviewed Advice

Decision: Once advice has a linked manual outcome review, portfolio recommendations should suppress that old advice as an active recent-advice signal and use the review conclusion instead as read-only context.

Rationale: The user wants recommendations to learn from prior review quality, not keep recycling stale advice. Classifying outcome reviews as `复盘警示`, `继续观察`, or `已复盘` improves manual review priority while preserving the safety boundary: no broker account query, no AI call by default, no order path, and no automatic portfolio change.

### Outcome Reviews Can Boundedly Adjust Holding-Plan Ranking

Decision: Explicit stock-linked or plan-linked outcome reviews may apply a bounded ranking adjustment to matching daily holding-plan rows. Negative/risk reviews can demote a row, completed/successful reviews can modestly promote it, and watch/wait reviews can apply a smaller caution adjustment. The adjustment must be visible in the dashboard row, copy text, decision evidence, and frozen holding-plan snapshots.

Rationale: The user wants the project to use sample size and accumulated review experience, not just self-select rows or current price/cash arithmetic. A bounded visible correction lets yesterday's reviewed mistakes or confirmations influence tomorrow's shortlist while preventing broad postmarket notes from silently overwhelming the ranking model.

Safety limit: only explicit stock-code matches or linked `plan_code` records can change rank. Codes found only inside broad raw review payloads remain evidence context and do not automatically adjust rank. This is still local decision support only and cannot change the watchlist, submit orders, stage orders, or query broker credentials.

Update: only official AI-reviewed postmarket review samples can change holding-plan ranking weights. Manual outcome notes and unreviewed postmarket drafts remain visible memory context, but they are deliberately skipped by the ranking-adjustment loop so casual notes cannot silently promote or demote future recommendations.

### Analysis Context Is Clipboard Handoff Only

Decision: Use the dashboard `复制分析包` action as a read-only clipboard handoff for manual chat analysis, not as an automatic AI or trading workflow.

Rationale: The user needs a practical way to ask for price-position, observation-line, risk-line, candidate, premarket, and position analysis from the same local context shown in the dashboard. Keeping it as a clipboard handoff preserves the safety boundary: no account query, no credential handling, no AI call by default, no command execution, and no trade instruction generation.

### Goal Progress Is A Read-Only Workflow Map

Update: At Beijing `2026-07-10 06:05`, goal-progress overall wording now has an operational summary layer. When the base loop is usable and there are no missing items, remaining warning cards are described as calibration/timing boundaries with `overall_label=基础闭环可用，校准/盘后待完成`; `operational_status.base_loop_usable=true` is exposed for diagnostics. This prevents QMT activity evidence gaps or the pre-15:30 postmarket window from being mistaken for a broken dashboard.

Update: At Beijing `2026-07-10 06:18`, goal-progress status wording was aligned across the web API and direct audit. Premarket, realtime direct diagnostics, and decision-basis can be `ready` when their core proof exists; calibration gaps remain on the dedicated activity-evidence and postmarket-learning cards. Expected state for the base loop is now web/direct goal audit `ready=8`, `warning=2`, `missing=0`, with warnings reserved for read-only activity calibration and postmarket timing/learning.

Decision: Use the dashboard `目标进度` panel to map the seven product objectives to current local state, not to run jobs or mutate data.

Rationale: The user needs a clear non-technical view of what is usable, what is only stage-usable, and what still needs real data such as a holdings snapshot. Keeping it read-only preserves the safety boundary: no account query, no AI call, no command execution, and no trade instruction generation.

Update: The goal-progress endpoint should use lightweight read-only summaries and short in-memory caches for research, premarket, holdings, holding-plan, and portfolio status. It must not cold-scan the full `daily_bars` table or rebuild the full portfolio recommendation table just to render the seven-objective workflow map. Deep historical coverage and full portfolio details stay in their dedicated panels.

Update: `morning_check.py` may aggregate the existing read-only dashboard APIs into one morning CLI summary, including quote coverage, goal progress, today-actions, premarket readiness, schedule countdown, candidates, holding-plan drafts, and holdings freshness. Even with `--wait-premarket`, it remains a passive polling verifier and must not run the pipeline, collect news, query accounts, call AI, or create trading instructions.

Update: The local dashboard HTTP server should be threaded so normal browser polling and CLI audit requests can run concurrently. This is a responsiveness decision only; it does not add account queries, AI calls, command execution, or trading instructions.

Update: The daily observation-price objective may be marked ready when current-day buy/sell observation drafts have been generated and preserved as local decision plans. Applying those drafts as active alert lines remains a separate manual frontend confirmation and is not a product-capability blocker.

Update: The lightweight goal-progress history objective may use operational coverage thresholds, including stock count and daily-bar count, instead of requiring the latest incremental sync progress row to be marked complete. Full evidence remains in `/api/research-coverage` and the deep audit path.

### Premarket News Quality Is Local Configuration

Decision: Use `premarket_news_config.yaml` for premarket public-headline search terms and local source/title filtering.

Rationale: The user needs daily premarket information for US markets, sectors, and companies, but the first safe implementation should remain transparent and controllable. A local config lets the user tune search scope and noise filters without storing secrets, querying accounts, calling AI, or creating trading instructions.

### Dashboard Premarket Refresh Is A Whitelisted Local Job

Decision: The dashboard may start the fixed read-only `daily_premarket_pipeline.ps1` path only after explicit browser confirmation, including a `dry_run` preview mode.

Rationale: The user needs a non-technical way to refresh daily research, candidates, public external notes, and the premarket brief from the page. A whitelist job endpoint improves workflow usability while preserving the safety boundary: no arbitrary command string, no broker account query, no scheduled-task registration from this button, and no trading path. Formal refreshes may request AI review only for compact brief/holding-plan packages and only through the environment gate.

Update: After the Beijing after-close cutoff, dashboard premarket readiness targets the next trading date from `trading_calendar.yaml`; dashboard-launched premarket jobs pass that target as `-TradingDate`, and `daily_premarket_pipeline.ps1` passes it through to `run_premarket_brief.ps1 --date`.

### Premarket Readiness Uses Target Trading Date

Decision: Premarket readiness is evaluated against a target A-share trading date, not blindly against the current calendar date. Before the after-close cutoff on a trading day, the target is today; after the cutoff, and on non-trading days, the target is the next configured trading day.

Rationale: The user needs a dependable "one hour before open" workflow. After the market has closed, the same-morning brief should not be shown as ready for the next open. Rolling the target date keeps the dashboard honest while still preserving the safety boundary: no account query, no AI call by default, no arbitrary command execution, and no trading path.

### Dashboard Long-History Expansion Is A Whitelisted Local Job

Decision: The dashboard may start the fixed `run_research_expand_history.ps1` path only after explicit browser confirmation, including a `DryRun` preview mode.

Rationale: The user needs a non-technical way to move from recent-window research toward longer full-market history. A whitelist job endpoint improves usability while preserving the safety boundary: no arbitrary command string, no broker account query, no AI call, and no trading path. The default command avoids passing the Chinese sector name through the Python-to-PowerShell command line and relies on the script's safe default sector instead.

### Dashboard Names Prefer QMT Read-Only Metadata

Decision: When a watchlist or holdings-derived row has an empty name or a code-like name, the dashboard may resolve the display name from QMT's read-only instrument metadata and write the resolved name to local `watchlist.yaml`.

Rationale: Holdings snapshots can contain positions, costs, and values without stock names, which makes the dashboard harder to read. Resolving names from local QMT quote metadata improves usability while preserving the safety boundary: it reads only instrument metadata, does not query passwords or credentials, and does not add order, cancel, pre-order, CSV order, file-order, or AI paths.

Update: The frontend may keep a session-local known-name cache from already loaded watchlist, holdings, portfolio, daily-plan, and candidate rows. If a later row has a missing or code-like name, the UI can display the cached Chinese name, or `名称待补` when no name is known, instead of repeating the code as the name. This is display-only and does not modify broker/QMT data.

### Dashboard Uses A Wider Readable Layout

Decision: The dashboard should default to a wider, larger-font layout with scrollable wide tables and wrapped long-name/reason cells.

Rationale: The primary workflow is repeated visual review of quotes, holdings, position advice, and daily plans. Readability matters more than forcing every column into a narrow viewport, and the layout change is frontend-only with no data, account, AI, or trading side effect.

Update: The dashboard default visual scale is now body font `17px`, table font `16px`, price font `22px`, wider key tables, stable name-column minimum widths, and a separate candidate-filter toolbar below the candidate title row. Static dashboard assets should be served with UTF-8 charset headers.

### `xtquant` Is Not Installed From Requirements

Decision: `requirements.txt` intentionally excludes `xtquant`.

Rationale: The QMT Python package should come from QMT/迅投 official guidance or the QMT-provided environment, not arbitrary third-party package sources.

### Mock Mode Comes First

Decision: Implement and verify mock mode before live QMT mode.

Rationale: It allows local signal, alert, and storage development outside market hours and without QMT dependencies.

### AI Is Reserved And Disabled

Decision: Keep AI integration as a placeholder only.

Rationale: AI must not be called per tick and should only process compact event summaries after a user-enabled event path is designed.
