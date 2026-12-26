# QMT Reference Notes

Retired 2026-12-26. Historical reference only. Do not start the Windows client or schedule probes.

Last updated: 2026-07-04 (Mainland China time / Beijing time)

Source PDF:

- `C:\Users\dorag\Downloads\用户手册【交易端】- 迅投QMT极速策略交易系统.pdf`
- Page count observed by `pdfplumber`: 400
- PDF metadata title was blank; author metadata was `xxxiu`; creation/modification metadata date was 2022-12-12.

## How This Manual Should Be Used

Use this document as terminal-operations context only. It helps explain QMT UI areas, market-data source settings, Python strategy areas, message settings, and diagnostics panels.

Do not use it as permission to add trading execution features. The project remains quote-only in phase 1.

## Relevant Manual Locations

- Pages 2-16: high-level terminal modules, market board, model editor, and references to Python/VBA model development.
- Page 8 / PDF page 11 extraction: the trading navigation lists account queries, current-day orders, current-day trades, current-day positions, fund flow, and history-data query areas. This is QMT client UI context only; it does not prove a Python historical order/trade backfill API for this repo.
- Page 18: model settings include "enable local Python" for running QMT model-editor or strategy-trading code in a local Python environment.
- Pages 250-253: simplified trading mode and strategy-trading areas, including file order and CSV/pre-order features. These are explicitly outside AShare Copilot phase 1.
- Page 268: Python strategy management in the QMT trading terminal. This is terminal-side strategy-trading context, not a requirement for this repo.
- Page 313: model settings mention Python library download/path selection for QMT Python model features.
- Pages 275-276: notebook/API context and data-management note before market-data usage. Useful reminder that QMT-side data/source setup can matter.
- Page 309: quote settings mention full-push market-data storage and K-line subscription behavior.
- Page 382: performance monitor includes market-data monitoring, quote source, full-push status, and subscribed-code counts.
- Page 391: help menu can open function help, Python development manual, and VBA development manual.

## Practical Notes For This Project

- If live ticks do not arrive, first check QMT client login, visible quote refresh, quote source, and the performance monitor's market-data subscription information.
- If `xtquant` import fails, use the QMT official Python package/environment rather than installing an arbitrary third-party package.
- Text extraction of this trading-terminal manual did not find `MiniQMT`, `miniqmt`, or `miniquote`.
- The observed need for `miniquote.exe` on local port `58610` comes from local runtime testing of `xtquant.xtdata`, not from an explicit statement in this manual.
- A MiniQMT UI login permission prompt is broker-side product/access control. For phase 1, the project only needs the local quote service path to be alive; it does not require storing credentials or using trading functions.
- `.\run_qmt_diagnostics.ps1` is the current local first-check command for quote connectivity. On Beijing date `2026-07-03 09:24`, it observed `XtMiniQmt.exe` and `miniquote.exe`, open port `58610`, successful `xtdata` import, successful `get_full_tick` snapshot for `300059.SZ` through `58610`, and a successful one-second subscription callback. The separate read-only holdings probe also succeeded after the user's QMT login/context changed, so quote monitoring and holdings snapshots can both be available without enabling any trading action in this project.
- Local source inspection of `D:\DFZQxtqmt_client_real_win64\bin.x64\Lib\site-packages\xtquant\xttrader.py` found `query_stock_orders(account, cancelable_only=False)` documented as returning current-day orders and `query_stock_trades(account)` documented as returning current-day trades. AShare Copilot should treat these as current-day read-only activity sources; longer activity history must come from daily archived snapshots unless a separate broker-supported historical activity query is later verified.
- The QMT client `策略交易 -> 数据导出` window can expose GUI CSV export buttons for `持仓`, `委托`, and `成交`. This is a separate read-only file-export route from the Python XtTrader query channel: a direct `query_stock_orders` / `query_stock_trades` timeout does not prove GUI export is unavailable. AShare Copilot can import fresh GUI-exported `委托` / `成交` files through `run_activity_import.ps1`, storing them as `source=qmt_gui_csv_export` activity evidence.
- As of Beijing `2026-07-04 10:38`, `activity_failure_report.py` records the local interface check in `xttrader_interface_capability`: `orders_scope=current_day`, `trades_scope=current_day`, `historical_order_trade_methods=[]`, and `broker_historical_backfill_available=false`. This check imports `XtQuantTrader` and inspects method names/docstrings only; it does not create a trader session, query accounts, read positions, read orders/trades, or send broker commands.
- As of Beijing `2026-07-04 08:29`, `.\run_qmt_diagnostics.ps1 --skip-xtdata` also performs a no-account-read `xttrader` capability check. It detected `XtMiniQmt.exe`, `miniquote.exe`, and open `58610`, but no `minibroker.exe`; it found read-only account/activity query methods and did not discover a historical order/trade query method. This diagnostic does not connect to QMT accounts or read holdings/orders/trades; it only explains why quote service and account/activity service can have different availability.
- On Beijing `2026-07-04 04:57:31`, the dashboard live-session read-only activity refresh timed out after `20` seconds and wrote `trading_activity_refresh_status.yaml` with status `timeout`, but no `trading_activity_snapshot.yaml`. This confirms the status channel works, but it does not prove order/trade activity access; holding-plan and AI-review evidence must keep 委托/成交 as missing until a current-day snapshot or archived sample is actually written.
- The QMT trading terminal has many trading-related features; AShare Copilot must ignore them for phase 1.
- On Beijing `2026-07-04 11:50`, a confirmed standalone activity probe with `-AutoUserdata` tried both `D:\DFZQxtqmt_client_real_win64\userdata_mini` and `D:\DFZQxtqmt_client_real_win64\userdata`. Both returned QMT connect `-1`, no snapshot or archive was written, and the official AI packages were refreshed with that diagnostic. This suggests the activity gap is not only a wrong userdata directory; it is still a failed read-only activity-channel attempt, not no-activity evidence.
- On Beijing `2026-07-04 13:50`, the no-account diagnostics confirmed the local broker/account component files are present: `minibroker.exe`, `BrokerProxy.exe`, `BrokerService.dll`, `TradeClient.dll`, and `TradeClient_mini.dll`. However, `minibroker.exe` was not running and full-client port `58600` was closed, so the current activity gap points to QMT login context, account-service startup, or broker-side permission rather than a missing installation file. This remains diagnostic only and does not prove no orders/trades.
- On Beijing `2026-07-04 14:07`, `.\run_activity_readiness.ps1` reported `not_ready_to_retry_activity_probe` with quote runtime alive, broker/account component files present, `minibroker.exe` not running, and port `58600` closed. Premarket/postmarket activity collection now runs this readiness gate before long read-only order/trade probes and skips the long probe while not ready.
- On Beijing `2026-07-04 14:23`, the official `2026-07-06` frozen holding plan and premarket report were regenerated so the activity readiness gate travels inside the formal AI package. This remains diagnostic only; it does not prove order/trade activity.
- On Beijing `2026-07-04 14:48`, the activity readiness/failure/evidence reports and official AI packages gained a Broker/QMT support request. If contacting QMT support or the business manager, ask for read-only current-day entrust/order-status/trade query capability through local QMT/XtQuant account activity services; explicitly state that order placement, cancellation, basket/pre-order/CSV/file orders, password storage, and automated broker login are not requested.
- On Beijing `2026-07-10 07:33`, `reports/activity_failure/qmt-support-request-latest.md` was refreshed from the latest recovery/connection/interface diagnostics. It is the current copy-ready support material: recovery status `blocked_by_account_activity_service`, connection probe `4` failed connect-only attempts at `2026-07-10T05:22:33+08:00`, no current-day activity snapshot, and historical activity archive window `1/20`. This request remains read-only support material only; it is not activity evidence and does not request trading execution permission.
- Future investigation should prefer official Python API docs for `xtquant.xtdata` callback signatures and field names.
