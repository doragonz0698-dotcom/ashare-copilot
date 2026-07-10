# Product Roadmap

Last updated: 2026-07-02 (Mainland China time / Beijing time)

AShare Copilot is moving from a quote monitor into a local A-share research and watchlist copilot. The product remains a decision-support tool: it can read market data, help organize observations, and prepare analysis, but it does not execute trades.

## Target End State

1. Read broad historical A-share information and analyze the market universe.
2. One hour before each A-share open, prepare a pre-market brief covering global cues, US market moves, sectors, and company-specific news.
3. Produce a daily stock-analysis candidate list with reasons, then let the user decide whether to add names to the watchlist.
4. Provide interactive watchlist editing directly in the frontend.
5. Monitor the watchlist in real time through local QMT quote data.
6. Let the user interactively set same-day planned buy and sell observation prices.
7. Scan holdings when read-only account access becomes available, then combine holdings, watchlist, and research signals for position and candidate suggestions.

## Phase Plan

### Phase 1: Visual Quote Copilot

Status: in progress.

- QMT quote snapshots and live subscription path.
- Local web dashboard.
- Frontend watchlist editing.
- User-entered cost, stop-loss, target, planned buy, planned sell, position, and notes.
- Local event reminders and SQLite event logging.

### Phase 2: Research Data Layer

Status: in progress.

- Local stock universe table.
- Historical daily bars and derived metrics.
- Sector and industry mapping.
- Data freshness checks.
- Deterministic ranking features before any AI summary.

Current evidence: QMT sync wrote the `沪深A股` universe, sampled/smoke runs validated daily bars and candidate scoring, and the real full-market long-history sync reached `5207/5207`, with 13,112,484 daily bars and `long_history_coverage_pct=96.08`. All-synced candidate refresh currently scans 5199 stocks with enough bars and stores 30 latest candidates with differentiated quality scores.

### Phase 3: Daily Premarket Brief

Status: in progress.

- Scheduled run before A-share open.
- External research/news collection with source links.
- US market, ADR, commodity, FX, sector, and company-event summary.
- Output saved as a local dated report and shown in the dashboard.

Current evidence: local premarket brief generation exists and renders in the dashboard. Public RSS/news-search collection now writes external-notes YAML, applies Beijing-time freshness filtering, normalized-title dedupe, stricter company-title relevance, sector alias relevance, and obvious-noise filtering, and can be included through `daily_premarket_pipeline.ps1 -CollectExternalNews`. The Windows task `AShareCopilotPremarket` is registered for Beijing `08:30`; after the Beijing after-close cutoff, dashboard readiness targets the next trading date and waits for the next target-date refresh instead of treating the same-morning brief as next-open ready.

### Phase 4: Candidate Selection Workflow

Status: in progress.

- Daily candidate list with reason codes and risk flags.
- Frontend accept/reject actions.
- Accepted candidates flow into `watchlist.yaml`.
- Rejected candidates remain in a review log to avoid repeated low-quality suggestions.

Current evidence: the dashboard now exposes persistent candidate accept/reject actions. Accepted candidates write local `watchlist.yaml`; rejected candidates are stored in `candidate_reviews`. Review-history display and cross-run suppression still need refinement.

### Phase 5: Holdings-Aware Advice

Blocked by QMT read-only account-query access.

- Needs broker/QMT MiniQMT account-query or minibroker support.
- Must remain read-only and user-confirmed.
- No password storage and no trade execution path.

## Safety Boundary

- No automatic trade execution.
- No broker password, trade password, fund password, token, or credential storage.
- AI is for event or report summaries only, not per-tick calls.
- Buy/sell fields in the dashboard are user-entered observation prices, not executable instructions.
