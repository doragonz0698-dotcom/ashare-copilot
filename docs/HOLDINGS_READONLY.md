# Read-Only Holdings Probe

Last updated: 2026-07-03 (Mainland China time / Beijing time)

AShare Copilot has a separate read-only holdings probe:

```powershell
.\run_positions_probe.ps1 --confirm-read-account --list-accounts --export
```

This probe is intentionally separate from `monitor.py`.

## Boundary

- It reads account list, asset summary, and stock positions only.
- It masks the account id in console output and export files.
- It does not store full account ids.
- It does not place, prepare, or cancel trades.
- It does not read broker passwords or trading passwords.

## Observed Local Result

On 2026-07-01, the probe was tried with both:

- `D:\DFZQxtqmt_client_real_win64\userdata_mini`
- `D:\DFZQxtqmt_client_real_win64\userdata`

Both returned QMT account-query connection code `-1`.

Process inspection showed:

- `miniquote.exe` was running.
- `XtMiniQmt.exe` was running.
- `XtItClient.exe` was running.
- `minibroker.exe` was not running.

Interpretation at that time: the quote service can be up while the broker/account query service is unavailable. Automatic holdings detection may require the right QMT login context, independent-trading/account-query availability, or a broker-side permission/service to be available.

On 2026-07-03 at Beijing `09:24`, after the user adjusted the QMT login/context, the same isolated read-only probe was retried:

```powershell
.\run_positions_probe.ps1 --confirm-read-account --list-accounts --export
```

It succeeded. The probe listed one masked stock account `****1169`, read 9 positions, and exported today's `holdings_snapshot.yaml`. The snapshot reports cash `514136.23`, holding market value `128527.50`, and total asset `644874.73`.

On 2026-07-03 at Beijing `09:53`, after the user asked whether the login mode such as independent trading affected holdings visibility, the current QMT session was checked again with the same read-only command. It succeeded again, listed the same masked account `****1169`, read 9 positions, and refreshed `holdings_snapshot.yaml`. The updated snapshot reports cash `502332.31`, holding market value `140980.50`, and total asset `643322.81`.

## Safe Fallback

The read-only QMT probe is the preferred path while it works. If it later regresses to account-query code `-1`, there are two safe local fallbacks.

### Manual watchlist fields

Use `watchlist.yaml` fields:

- `position`
- `cost_price`
- `stop_loss`
- `target_price`

Then run:

```powershell
.\run_monitor_qmt.ps1 --advice
```

### Manual CSV snapshot import

If the broker client can export or display holdings, the dashboard holdings-status panel can now import pasted CSV/TSV/table text directly. Click `填模板` to fill a safe template, or `复制模板` to copy the template without changing the text box. The template is served by the read-only `/api/holdings-import/template` endpoint and lists required fields, optional fields, common broker column aliases, and safety notes. Replace the template with exported holdings content or copied broker table rows, optionally fill cash, total asset, and a local snapshot label, then click `预览` to inspect parsed positions before writing anything. The preview shows row-count, effective positions, watchlist matches, unmatched holdings, market value, quality checks, an import-readiness label such as `可用于组合建议` or `可预览但需复核`, and a temporary portfolio review with summary flags plus compact focus rows. This temporary portfolio review uses only the current paste/import text plus local quotes, candidates, risk settings, and read-only trading memory; it does not write `holdings_snapshot.yaml`. After preview, the dashboard `复制分析包` action also includes the latest temporary holdings preview and portfolio review in the copied handoff text, so the user can ask for analysis before importing. Click `导入快照` only after the preview looks right. The dashboard then writes local `holdings_snapshot.yaml`, shows row-count / effective-position / watchlist-match / unmatched / ignored-row feedback, and refreshes holdings status, position advice, and portfolio recommendations.

The command-line fallback remains available. Copy the needed local columns into a CSV shaped like `holdings_import.example.csv`, then run:

```powershell
.\run_holdings_import.ps1 --print-template
.\run_holdings_import.ps1 --write-template .\holdings_import.csv
.\run_holdings_import.ps1 --input .\holdings_import.csv
```

`--print-template` prints the supported local CSV shape in the terminal. `--write-template` writes a starter CSV file that can be filled from the broker holdings page before import.

Optional asset inputs:

```powershell
.\run_holdings_import.ps1 --input .\holdings_import.csv --cash 12000 --total-asset 56000 --account-label manual
```

Supported CSV column names include English and common Chinese labels:

- code / 证券代码 / 股票代码 / 代码
- name / 证券名称 / 股票名称 / 名称
- position / 持仓数量 / 当前持仓 / 证券数量 / 股份余额 / 股票余额 / 总持仓
- available_position / 可用数量 / 可用股份 / 可用余额 / 可卖数量 / 可卖股数
- cost_price / 成本价 / 成本 / 买入均价 / 成本均价 / 摊薄成本价 / 参考成本价
- market_value / 市值 / 持仓市值 / 证券市值 / 参考市值 / 最新市值
- frozen_position / 冻结数量 / 冻结股份 / 冻结股数 / 不可用数量

The importer also accepts tab-separated table pastes, space-separated table pastes, and simple no-header positional rows in the order `code/name/position/available/cost/market value/frozen` or `name/code/position/available/cost/market value/frozen`.

The import writes the same `holdings_snapshot.yaml` shape as the QMT read-only probe. It does not read QMT accounts, does not store a full account id, and does not perform any trading action.

## Dashboard Status

The dashboard now has a read-only holdings status panel backed by `/api/holdings-status`.

- Current verified dashboard status on Beijing `2026-07-03 09:53`: `今日持仓快照`, `可用于仓位分析`, 9 positions, 9 watchlist matches, 0 unmatched rows.
- If `holdings_snapshot.yaml` exists, the panel shows timestamp, masked account id, asset summary, position count, and watchlist matches.
- If the snapshot exists, dashboard position advice uses snapshot `position` and `cost_price` before manual watchlist values.
- If the snapshot contains a holding that is not yet in `watchlist.yaml`, the portfolio-recommendations panel can show it as an unmatched local holding and provide a `补入` action that writes only to the local watchlist.
- If the snapshot exists, the holdings-status panel also shows a local holdings detail table with code, name, total shares, available shares, frozen shares, cost, market value, and watchlist match state. Unmatched rows are highlighted and can be supplemented into local observation with `补入`.
- If the snapshot does not exist, the panel shows the probe command plus the manual CSV import command and falls back to manual watchlist position/cost values.
- `GET /api/holdings-import/template` is read-only. It returns template text and column guidance only; it does not read QMT accounts, inspect local files, write `holdings_snapshot.yaml`, call AI, execute commands, or trade.
- `holdings_snapshot*.yaml` is ignored by `.gitignore` to reduce the risk of committing local holdings data.
- Common local real-holdings CSV filenames such as `holdings_import.csv`, `holdings_import.local.csv`, `holdings_export*.csv`, and `broker_holdings*.csv` are also ignored.
