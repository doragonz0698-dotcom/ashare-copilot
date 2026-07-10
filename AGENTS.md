# AShare Copilot Agent Notes

This repo is a Windows-local A-share QMT quote monitoring project.

## Safety Boundary

- First phase is quote monitoring only.
- Do not implement real order, cancel, basket order, pre-order, CSV order, file order, or any other trading execution path.
- Do not add functions named like `order_stock`, `cancel_order_stock`, `place_order`, `passorder`, or equivalent trading wrappers.
- Do not read, store, print, or copy QMT passwords, trading passwords, fund passwords, account tokens, cookies, or API keys.
- QMT login is performed manually by the user in the QMT client.
- Python code may connect only to local QMT market data interfaces for this phase.
- AI analysis is disabled by default and may only receive compact event summaries after important events, never raw tick streams.

## Trading Memory Boundary

- Trading memory is local decision journaling only; it is not an execution, staging, order, or account-control system.
- Store trading memory in `trading_memory.sqlite3`, separate from `ashare_copilot.sqlite3`.
- When giving concrete portfolio, position, buy/sell timing, risk, or next-day scenario advice for this project, record a compact entry through `trading_memory.py record-advice`.
- When a local `holdings_snapshot.yaml` is available for the day, archive it through `trading_memory.py import-holdings-snapshot` so daily holdings are preserved in `portfolio_snapshots` and `position_snapshots`.
- Do not store full account ids, passwords, trading passwords, fund passwords, broker tokens, cookies, or API keys in trading memory.

## Canonical Memory

Before meaningful work, read:

- `docs/PROJECT_STATE.md`
- `docs/NEXT_ACTIONS.md`
- `docs/KNOWN_ISSUES.md`
- `docs/DECISIONS.md`
- `docs/ARCHITECTURE.md` when touching architecture, providers, storage, event flow, QMT integration, or AI hooks.
- `docs/QMT_REFERENCE.md` when touching QMT client/manual assumptions.
- `docs/TRADING_MEMORY.md` when touching trading memory, decision journaling, portfolio snapshots, or review workflows.

After meaningful work, update:

- `docs/PROGRESS_LOG.md`
- `docs/PROJECT_STATE.md`
- `docs/NEXT_ACTIONS.md`
- `docs/KNOWN_ISSUES.md`
- `docs/DECISIONS.md` when a durable decision changes.

## Verification Preference

- For local logic: run `python -m compileall .` and `python monitor.py --mock --mock-ticks 8 --interval 0.01 --cooldown 1`.
- For QMT connectivity: user must manually open and log in to QMT, then run `python qmt_probe.py`.
- If the shell's `python` points to the Microsoft Store placeholder, use a real Python 3.10+ environment or the QMT-provided Python environment.
