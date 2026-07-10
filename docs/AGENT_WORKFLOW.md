# Agent Workflow

Last updated: 2026-07-02 (Mainland China time / Beijing time)

## Before Work

1. Read `AGENTS.md`.
2. Read `docs/PROJECT_STATE.md`, `docs/NEXT_ACTIONS.md`, `docs/KNOWN_ISSUES.md`, and `docs/DECISIONS.md`.
3. Read `docs/ARCHITECTURE.md` if touching providers, signals, storage, alerts, AI, or CLI flow.
4. Read `docs/QMT_REFERENCE.md` if touching QMT assumptions.
5. Read `docs/TRADING_MEMORY.md` if touching trading memory, decision journaling, portfolio snapshots, or review workflows.

## During Work

- Preserve the quote-only safety boundary.
- Prefer small, testable changes.
- Keep `xtquant` optional and lazily imported.
- Do not install `xtquant` from third-party package sources.
- Do not read or print secrets.
- Keep event AI disabled unless the user explicitly asks for a later-phase design.
- Record concrete portfolio, position, buy/sell timing, risk, or next-day scenario advice in the local trading memory with `trading_memory.py record-advice`.
- Archive a daily local `holdings_snapshot.yaml` into trading memory with `trading_memory.py import-holdings-snapshot` when one is available.

## After Work

1. Run relevant checks:
   - `python -m compileall .`
   - `python monitor.py --mock --mock-ticks 8 --interval 0.01 --cooldown 1`
   - `python qmt_probe.py` only when a real QMT-compatible Python environment is active.
2. Update memory docs for meaningful behavior, architecture, safety, or verification changes.
3. If Project Ops is available, sync this repo into the portfolio dashboard.

## Ready Prompt For Future Work

```text
Please work in D:\Projects\AShare Copilot using its Project Memory System.

Before starting, read AGENTS.md, docs/PROJECT_STATE.md, docs/NEXT_ACTIONS.md, docs/KNOWN_ISSUES.md, and docs/DECISIONS.md. Read docs/ARCHITECTURE.md for provider, signal, storage, alert, AI, or CLI work. Read docs/QMT_REFERENCE.md for QMT manual assumptions.

Preserve the phase-1 quote-only boundary. Do not implement order, cancel, pre-order, CSV/file order, broker login, credential storage, or trading-password handling. Keep AI disabled by default and never call AI per tick.

Use `trading_memory.sqlite3` only for local decision journaling and portfolio snapshots. When giving concrete portfolio, position, buy/sell timing, risk, or next-day scenario advice, record it through `trading_memory.py record-advice`; when a daily `holdings_snapshot.yaml` is available, archive it through `trading_memory.py import-holdings-snapshot`.

After completing the task, run relevant checks, update memory docs, and sync Project Ops if available.
```
