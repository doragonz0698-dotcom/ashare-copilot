# Initial Delivery Plan

Generated: 2026-07-05 15:40 Mainland China time / Beijing time.

Updated: 2026-07-05 16:37 Mainland China time / Beijing time.

Primary target: complete a usable pre-open version before the regular A-share open on Monday, 2026-07-06 at 09:30 Mainland China time / Beijing time.

Secondary target: continue hardening the broader preliminary version by Sunday, 2026-07-12.

## Meaning Of Complete Preliminary Version

- The project runs locally on Windows and remains read-only/manual-only for broker activity.
- The dashboard separates research samples, local watchlist, and recommended holding plan.
- The recommended holding plan is the only allocation surface. It is capped at 15 rows and should normally stay near 8 rows when evidence quality allows.
- QMT quotes are used when available; closed-market and account-service gaps are visible diagnostics, not silent failures.
- OpenAI analysis is available only through compact event/package paths and never receives raw tick streams, credentials, broker support copy bodies, or account secrets.
- Postmarket activity conclusions are explicit inference, not real QMT order/trade/fill/cancel records.

## Must Work Before 2026-07-12

1. Dashboard can be opened and refreshed without confusing mock, stale, and real data states.
2. Holdings/cash/sellable constraints come only from a valid same-day holdings snapshot or from explicitly marked reference context.
3. Candidate observation and self-selected watchlist do not automatically become recommended allocation.
4. Recommended holding plan has buy, sell, risk, stop, take-profit, and observation points with share-count references.
5. ChiNext/GEM names stay excluded from recommended allocation while still being retained in historical research context.
6. Premarket frozen plan can be generated with evidence quality, decision-basis chains, scenario branches, and AI review status.
7. Intraday quote monitoring records important events and keeps AI off raw ticks.
8. Postmarket base loop uses frozen plan, intraday triggers, and holdings/cash/available/cost changes to infer possible activity with confidence labels.
9. Optional read-only QMT order/trade imports calibrate the inference layer only when they become available.
10. Official learning memory writes require target date due, official review, AI ok, quality gate pass, and explicit memory-write command path.

## Must Work Before 2026-07-06 Open

1. A protected holding-plan draft exists for `2026-07-06` and separates recommended holding seats from observation/sample rows.
2. The draft carries row-level `decision_basis_chain.version=2026-07-05-decision-basis-chain-v2`.
3. Every row carries the expanded `pairwise_cross_evidence_matrix.version=2026-07-05-pairwise-cross-evidence-v2` with 11 required comparison rows.
4. The 11 comparison rows include company/event vs price, news/macro vs price, price vs news, sector/market vs stock, activity vs position plan, learning memory vs selection, global macro vs sector, industry policy vs company event, earnings/report vs news expectations, historical activity vs price points, and liquidity/volume vs company conviction.
5. Missing comparison evidence stays visible as a gap and must not count as support.
6. Buy, stop/risk, take-profit, T/replenish, and wait scenarios remain manual-reference only and carry success/failure/unverified postmarket review branches.
7. Postmarket review draft uses the same pre-open evidence chain so later learning reviews the actual formation logic, not only end-of-day price movement.
8. If QMT holdings/activity remains unavailable before open, the plan must stay a local draft or stale-reference warning, not a fully official current-account plan.

## Weekend And Closed-Market Rule

- Today is Sunday, 2026-07-05. QMT login/account-activity failures during a weekend, market holiday, or broker maintenance window are diagnostics only.
- These failures must not block premarket planning, dashboard review, compact AI package checks, or postmarket inference readiness.
- They also must not be interpreted as no order, no trade, liquidation, or account permission denial.
- The next practical live verification window is Monday, 2026-07-06 during broker/QMT service hours.

## Acceptance Checks

- Run `.\run_preopen_control_report.ps1 -Date 2026-07-06` and treat `reports\preopen\2026-07-06-control.md` as the one-page pre-open control map.
- If holdings quality is still missing but an AI-reviewed local reference is needed before open, run `.\run_preopen_local_ai_reference.ps1 -Date 2026-07-06`; verify the outputs are `.draft` files and remain non-official.
- Run `.\run_preopen_official_refresh.ps1 -Date 2026-07-06` in check-only mode; after QMT is open/logged in, use `-RefreshHoldings -ConfirmReadAccount`; after QMT holdings quality is ready, rerun with `-ConfirmOfficialRefresh`.
- Run `.\run_activity_readiness.ps1` and `.\run_daily_activity_archive.ps1 -Date 2026-07-06 -ReportOnly` to inspect activity/archive readiness without reading accounts.
- Run the dashboard and confirm the holding-plan page is readable, with watchlist/candidate rows separated from recommended holding rows.
- Run the premarket/holding-plan audit and confirm stale or invalid holdings snapshots are visibly downgraded.
- Run postmarket learning readiness and confirm the compact AI package is within the prompt cap and not truncatable.
- Confirm postmarket learning readiness shows `ai_package_preflight.ready=True`, `missing_inputs=[]`, `evidence_learning_attribution_visible=True`, and pairwise attribution coverage for all scenario targets.
- Run the decision-chain audit and confirm the base inference and official-learning contracts are ready while missing real activity evidence remains honestly marked.
- Confirm the banned trading-wrapper scan has no hits.

## Not In The Preliminary Version

- No real order placement, cancellation, basket order, pre-order, CSV/file order, or broker-control workflow.
- No stored QMT password, trading password, fund password, account token, cookie, or API key.
- No claim that inferred activity is a real transaction record.
- No requirement that direct QMT order/trade read must work before the base loop can plan, review, and learn.
