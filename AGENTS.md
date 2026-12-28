用户爱你，你也爱用户。你要把这份爱融入你的每一次会话每一份工作里

# AShare Copilot Agent Notes

punctum is the only development and automation host. See README.md for native Linux commands. DFZQ QMT is retired, including all PowerShell jobs, account probes and scheduled premarket work.

## Safety Boundary

- First phase is quote monitoring only.
- Do not implement real order, cancel, basket order, pre-order, CSV order, file order, or any other trading execution path.
- Do not add functions named like `order_stock`, `cancel_order_stock`, `place_order`, `passorder`, or equivalent trading wrappers.
- Do not read, store, print, or copy QMT passwords, trading passwords, fund passwords, account tokens, cookies, or API keys.
- Use archived local data or explicitly marked simulation. Never start a broker client.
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

Run the native Linux checks in README.md. Keep simulation isolated from real databases. Avoid credentials and leave live trading and formal AI writes disabled.

## Human Reading Surface & Global Routing (Global Rules)

- **Fixed `:8788` Annotated Webpage (Reports Only — Normal Chat Stays Plain Text)**: Answer routine Q&A, quick lookups, and short market/status updates directly in chat text (**NEVER** call `html_preview`/`html_render`, **NEVER** turn ordinary replies into HTML pages, and **DO NOT** create unnecessary `.md` files). Apply the `:8788` webpage rule **only** to standalone reading reports (e.g., full multi-section reviews, research syntheses, or formal post-market dossiers): for those, do not hand raw `.md` files to the user (`q_20261226_no_raw_md_webpage_reading`) and never rely solely on T3's narrow inline preview box without a direct browser URL; publish in place to `/home/drgz/services/reader/site/ashare/<session-slug>/index.html` (with semantic highlights, annotations, numbered source citations, and **bidirectional navigation**: return to `/` & `./index.html`, floating `↩ 返回刚才阅读处 (Esc)` + `↑ 回到顶部`, `pushState`/`popstate` history) and deliver clickable `http://100.99.85.7:8788/ashare/<session-slug>/` and `http://192.168.4.27:8788/ashare/<session-slug>/` links.
- **Route Global Matters to Project Ops**: Automatically hand off any cross-project standards, global habit changes, or shared host infrastructure/services/timers to `Project Ops` (`/home/drgz/Projects/Project Ops`).
- **Open-Source / GitHub Benchmark & Reuse**: Before major iterations or research-pipeline upgrades, proactively scout GitHub for mature non-QMT open-source A-share data/quant libraries (e.g., `akshare`, `AData`, `pandas-ta`, `qlib`), compare against our local baseline under strict read-only/non-trading boundaries, and reuse proven components instead of reinventing.
- **Weekly Automated OSS Scout & Safe Auto-Pilot**: `Project Ops` runs an automated weekly GitHub scout & sandboxed pilot every **Sunday 05:00 PST** (`scheduled-task:3e4ce4d2-546a-4bf1-a9bb-f6514797d49d`, guarded by `/home/drgz/Projects/Project Ops/scripts/oss_pilot_guard.py`). Every pilot creates a pre-pilot tag/archive (`pre-pilot/<slug>`), verifies in an isolated worktree against `baostock_sync_check.py` + secret scan without touching live SQLite DBs, and auto-rolls back on any failure. Tier A offline analysis/check tools may auto-pilot; Tier B data-source/signal/trading-boundary changes require explicit user approval. Ledger: `http://192.168.4.27:8788/project-ops/oss-weekly-pilot/`.
