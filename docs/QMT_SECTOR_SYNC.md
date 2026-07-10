# QMT Sector Sync

Last updated: 2026-07-02 (Mainland China time / Beijing time)

AShare Copilot can sync local watchlist codes into an `xtdata`/MiniQMT custom sector through the official `xtquant.xtdata` sector API.

Important distinction: this is not the same as the main QMT client's built-in left-tree `我的自选` UI list. User verification on 2026-07-01 showed that symbols written by `xtdata.add_sector()` are readable by the API and stored under `userdata_mini`, but they do not populate the visible main-client `我的自选` table.

Default target sector:

- `AShare Copilot`

Default source:

- `watchlist.yaml`

## Commands

Preview only:

```powershell
.\run_qmt_sector_sync.ps1
```

Apply to QMT:

```powershell
.\run_qmt_sector_sync.ps1 --apply
```

Sync extra codes:

```powershell
.\run_qmt_sector_sync.ps1 --codes 600000.SH 000001.SZ --apply
```

Use another sector name:

```powershell
.\run_qmt_sector_sync.ps1 --sector-name "我的自选" --apply
```

## Boundary

- Uses `xtdata.add_sector()` only.
- Does not read broker accounts.
- Does not place or cancel orders.
- Does not use QMT file-order, batch-order, or pre-order features.
- Merges existing sector codes with local watchlist codes to avoid removing existing API-side custom-sector stocks.

## 2026-07-01 Result

An initial sync to QMT `我的自选` could be read back by `get_stock_list_in_sector()`, but the name did not appear in `get_sector_list()` and was not visible in the user's QMT UI.

The custom sector target was changed to `AShare Copilot`. Readback confirmed `AShare Copilot` appears in `get_sector_list()` with:

- `300059.SZ`
- `002384.SZ`
- `600338.SH`

Follow-up user UI check: the main QMT left-tree `我的自选` panel still showed no rows. Treat `qmt_sector_sync.py` as API-side sector sync only, not UI self-selected sync.
