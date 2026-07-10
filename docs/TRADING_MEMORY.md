# Trading Memory

Last updated: 2026-07-10 (Mainland China time / Beijing time)

## Purpose

Trading memory records the user's local decision process, daily portfolio snapshots, scenario plans, and later outcome reviews.

It is not an execution system. It must not submit, stage, cancel, route, or simulate broker orders. It must not store credentials, full account ids, passwords, trading passwords, fund passwords, broker tokens, cookies, or API keys.

Holding-plan generation archives are a separate artifact-memory trail under `reports/holding_plan/archive/` plus `reports/holding_plan/generation-ledger.jsonl`. They preserve the exact plan files and hashes that existed at generation time so later postmarket review can reference what was known before the session. They do not replace `trading_memory.sqlite3`, do not prove any order/trade happened, and do not write official learning samples by themselves.

## Storage Split

- `ashare_copilot.sqlite3`: existing monitoring, research, candidates, events, and premarket data.
- `trading_memory.sqlite3`: trading memory only, including advice, portfolio snapshots, scenario plans, and reviews.

This split lets the main AShare Copilot architecture continue evolving without mixing high-volume market/research rows with higher-value decision records.

## Tables

- `portfolio_snapshots`: one account/portfolio snapshot at a point in time.
- `position_snapshots`: positions belonging to one portfolio snapshot.
- `advice_journal`: concrete advice from Codex/user workflow, including rationale, risk notes, and compact context.
- `decision_plans`: scenario plans for manual review, such as gap-up/gap-down/reclaim/failure plans.
- `outcome_reviews`: later review of whether the decision worked, including PnL and execution quality when available.

## Commands

Initialize or migrate the local trading memory database:

```powershell
.\run_trading_memory.ps1 init
```

Archive the current local holdings snapshot into the trading memory database:

```powershell
.\run_trading_memory.ps1 import-holdings-snapshot --input .\holdings_snapshot.yaml
```

The local dashboard also exposes this as `决策记忆` -> `归档快照` after a local `holdings_snapshot.yaml` has been imported. The dashboard path requires browser confirmation and skips duplicate same-day archives.

The latest valid archived portfolio snapshot may be surfaced in holdings status and formal reports as `Latest valid holdings reference`. This is intentionally stale reference context only: it can help explain the most recent known portfolio shape, but it is not current account truth, not today's cash, not sellable-share proof, and not evidence that an order/trade/cancel/no-action happened. When the current QMT holdings snapshot is invalid or empty, audits must keep current holdings/cash constraints missing even if trading memory has a positive historical snapshot.

Record a concrete advice entry:

```powershell
.\run_trading_memory.ps1 record-advice --title "Portfolio adjustment" --summary "Compact decision summary" --action-plan "Manual next-step plan"
```

The dashboard portfolio panel can also save the current deterministic portfolio review as an advice-memory row through `组合复核` -> `保存复核`. The browser asks for confirmation first and stores a compact summary, focus rows, risk flags, and next-review date.

Record a scenario plan:

```powershell
.\run_trading_memory.ps1 record-plan --title "Next day plan" --scenario "high open" --manual-action "Manual review action"
```

Record an outcome review:

```powershell
.\run_trading_memory.ps1 record-review --outcome "Review summary" --execution-quality "Execution note" --lessons "What changed"
```

Generate a postmarket review package from the frozen premarket holding plan, current holdings snapshot, optional read-only activity snapshot, and recent reminder events:

```powershell
.\run_postmarket_review.ps1 -Date 2026-07-03
```

The postmarket package now has two activity layers. The base layer writes `inferred_activity` from the frozen plan, intraday trigger evidence, postmarket holdings/cash/available-position/cost changes, and local activity diagnostics. These records are allowed to support review and learning readiness only as explicit inference: each row must say `推断`, set `actual_trade_record=false`, and state that it is not a real QMT entrust/trade record. The enhanced layer is a future or optional read-only activity import; when a same-day snapshot or date-matched archive exists, it can calibrate the base inference, but the absence of direct entrust/trade records must not block the base postmarket review package or readiness preflight.

The postmarket package also carries `inference_learning_bridge`. This bridge links each explicit inference back to the exact premarket scenario, decision-basis chain, evidence attribution, intraday trigger status, and activity gap before AI is allowed to form learning signals. It is still not a transaction ledger: `actual_trade_record_count` must stay `0` unless a future same-day/date-matched read-only activity import supplies real calibration evidence.

Request environment-gated AI review and write the compact review into local trading memory:

```powershell
.\run_postmarket_review.ps1 -Date 2026-07-03 -AI -RequireAI -WriteMemory
```

Before a strict AI-reviewed postmarket write, you can check the local AI environment gate without making any AI call:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_ai_readiness.ps1 --strict
```

This only reports sanitized readiness booleans such as `api_key_present`; it never prints `OPENAI_API_KEY`, never calls OpenAI, and never queries broker accounts.

`-WriteMemory` now automatically requires AI review in the PowerShell wrapper, and `postmarket_review.py --write-memory` refuses to write unless the package is official and AI-reviewed. Without successful AI review, a postmarket package can still be generated as a local draft, but it will not become a formal learning sample.

Same-day target-date learning is also timing-gated: before Beijing `15:30`, a target-date postmarket package is `not_due_before_postmarket_window`. It can be inspected as a local draft/preflight package, but it must not be treated as overdue, must not be written to formal learning memory, and must still pass the official AI/evidence gates after the due window before any memory write.

The shared AI analyzer also applies a quality gate before returning `status=ok`. If the external AI call returns generic text that lacks required review sections, cross-evidence, counter-evidence/gaps, an extra context-driven check, manual-only boundaries, or learning-loop discussion, the review status becomes `quality_failed`; such a package must not be written as an official learning-memory sample.

If QMT read-only order/trade activity is available as enhanced calibration context, export it explicitly first:

```powershell
.\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata
```

If the direct XtTrader read-only activity path times out but the QMT client GUI can export `委托` and `成交`, use the GUI export fallback instead:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_activity_import.ps1 -Archive
```

This expects QMT to export fresh CSV files into `.\qmt_exports` unless explicit `-Orders` / `-Trades` paths are supplied. It writes the same `trading_activity_snapshot.yaml` contract with `source=qmt_gui_csv_export` and `queries_qmt_api=false`. It is enhanced calibration evidence only; stale or missing exports must remain an evidence gap, and the postmarket package must still distinguish real imported activity evidence from rows that are only marked `推断`.

If the readiness gate is not ready, generate the copy-ready support request instead of repeatedly running the long probe:

```powershell
.\run_qmt_support_request.ps1
```

This writes `reports/activity_failure/qmt-support-request-latest.md` and `.yaml` from existing diagnostics. It is for asking broker/QMT support about read-only current-day entrust/order-status/trade queries only; it is not activity evidence and does not request trading permission.

The standalone activity probe writes the shared `trading_activity_refresh_status.yaml` status file and defaults to `-QueryTimeout 20`. A failed or timed-out probe is preserved as refresh-attempt status only; it is not activity evidence and does not create a learning sample.

Use `-AutoUserdata` when you want the standalone probe to try both `userdata_mini` and `userdata` in one confirmed read-only run:

```powershell
.\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata
```

Candidate errors are diagnostics only. They can explain why activity evidence is missing, but they must not support a learning-memory write unless a current-day snapshot or date-matched archive exists.

The postmarket wrapper can do this in one read-only flow before review:

```powershell
.\run_postmarket_review.ps1 -Date 2026-07-03 -CollectActivity -ConfirmReadAccount -ArchiveActivity -WriteMemory
```

This activity snapshot is read-only context. The wrapper first runs the activity readiness gate; if the gate is not ready, it skips the long bounded probe and preserves missing activity as an explicit review gap. If the gate is ready, it passes the same bounded probe/status-file path before building the review package. It must not become an order, cancel, broker-control, or credential path.
`decision_chain_audit.py` verifies this source-level wrapper boundary through `postmarket_wrapper_safety`, including forced AI for `-WriteMemory`, explicit read-account confirmation, readiness-before-probe behavior, bounded probe arguments, and absence of banned trading-wrapper names.
`goal_completion_audit.py` also requires this `postmarket_wrapper_safety` proof under `postmarket_review_memory`, so the broad completion gate cannot count postmarket learning as complete while ignoring the official wrapper entrypoint boundary.
`-Archive` preserves a timestamped copy under `reports/activity/`; repeated daily archives form the local historical activity sample set used by later review and evidence comparison.
Postmarket review now checks the current activity snapshot date against the review trading date, then may fall back to a same-day archived YAML under `reports/activity/`. The selected source is recorded as `activity_snapshot_source`. A matched current snapshot or matched archive can support same-day operation-process review; stale, mismatched, unknown-date, unrelated archive-date, or missing activity must stay visible as an evidence gap and should not adjust learning weights without AI review.
If the read-only activity query fails or times out, the status file and activity-failure report should be recorded as diagnostics only. They must not be interpreted as no orders/trades and must not support an official learning-memory write.
The activity-failure report can now include QMT runtime process/port status such as `miniquote`, `XtMiniQmt`, `minibroker`, `58610`, and `58600`. This is still no-account diagnostic context only. A state where quote runtime is alive but `minibroker` is missing explains why activity evidence may be unavailable, but it cannot support a postmarket learning-memory write unless a real activity snapshot or date-matched archive exists.

Outcome reviews can also feed the next daily holding-plan ranking when they are explicitly linked to a stock code or `plan_code`, but only if they are official AI-reviewed postmarket learning samples. Manual notes and unreviewed drafts remain context only. The adjustment is bounded and visible as `memory_rank_adjustment` / `memory_rank_reason`; broad postmarket packages and raw snapshot payload codes remain context only. This is still local decision learning, not a broker instruction, watchlist mutation, or execution path.

Frozen holding-plan scenario contracts now carry prerequisites, invalidation rules, postmarket evidence checks, point-basis references, and review outcome templates into the postmarket package. Those fields are review targets only; they can influence future ranking only after the strict AI-reviewed postmarket flow writes an official memory sample.

List recent memory:

```powershell
.\run_trading_memory.ps1 list-advice
.\run_trading_memory.ps1 list-snapshots
```

## Agent Rule

When the user asks for concrete portfolio, position, buy/sell timing, risk, or next-day scenario advice inside this project, record a compact entry with `record-advice`.

When a daily `holdings_snapshot.yaml` exists, archive it with `import-holdings-snapshot`. If no snapshot exists, do not fabricate positions from memory or screenshots; ask for/import a local holdings snapshot first.

## Main Project Status

The main AShare Copilot architecture remains in progress as a quote-monitoring, research, candidate, premarket, holdings-import, and dashboard project. Trading memory is an adjacent local journal module inside the same repo for now.

Do not split trading memory into a separate project until the workflow proves stable enough to justify a shared service or a multi-market architecture.

## Current Verified Local Memory

On Beijing `2026-07-03 10:08`, `GET /api/trading-memory-status` reported the local memory database ready with 7 advice records, 2 portfolio snapshots, 13 decision plans, 0 outcome reviews, `today_plan_count=13`, and `today_portfolio_review_count=1`.

Snapshot `#2` archives the refreshed read-only QMT holdings snapshot from Beijing `2026-07-03 09:53:37`: 9 positions, cash `502332.31`, holding market value `140980.50`, total asset `643322.81`, invested percentage `21.9144`.

Advice `#6` records the current-session holdings-readable portfolio review, links to snapshot `#2`, and preserves the remaining action as manual observation-price review/apply only.

Advice `#7` records that the local daily holding-plan API generated 13 buy observation drafts and 9 sell observation drafts. Those drafts were persisted as 13 `daily_plan_draft` decision-plan rows for manual review only; they are not active local alert lines until the user confirms apply in the frontend.
