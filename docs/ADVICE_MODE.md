# Local Advice Mode

Last updated: 2026-07-03 (Mainland China time / Beijing time)

AShare Copilot can show local quote, price-zone, and risk-budget position advice when `monitor.py` is started with `--advice`, and in the dashboard `仓位建议` panel.

This is a decision-support layer only. It does not place orders, prepare orders, cancel orders, read broker passwords, read trading passwords, or call AI on every tick.

## Inputs

- `watchlist.yaml`
  - `cost_price`: your observed cost or reference price.
  - `stop_loss`: your manually chosen risk line.
  - `target_price`: your manually chosen target or resistance observation line.
  - `position`: current share count, entered manually.
- `risk_profile.yaml`
  - `capital`: local planning capital used for sizing math.
  - `risk_per_trade_pct`: maximum planned loss per symbol if the risk line is hit.
  - `max_single_position_pct`: maximum portfolio share allowed for one stock.
  - `default_stop_loss_pct`: fallback risk line if `watchlist.yaml` has no stop loss.
  - `round_lot`: A-share lot rounding, normally `100`.

The dashboard `仓位建议` panel can edit these local risk assumptions directly. Saving the form writes only `risk_profile.yaml` and refreshes position advice plus portfolio recommendations.

The dashboard `组合复核` panel uses the same risk assumptions for review context. Candidate `加入观察` and holdings `补入` actions write only to local `watchlist.yaml`; candidate rows do not show buy-share recommendations there, and these actions do not write QMT self-select groups or create trade instructions.

The dashboard `今日持仓计划` panel also uses the same risk assumptions to generate local observation-price drafts for the capped daily holding plan. These drafts are not saved until the user applies/saves them, and saved values remain local reminder lines only.

## Output

For each valid quote, the monitor can print:

- latest price
- price zone, such as defensive zone, below cost, target area, or observation zone
- risk line used by the sizing calculation
- total position cap in shares and percent
- current manually entered position
- additional share capacity under the local risk budget
- rough reward/risk ratio when both target and risk line are available

## Commands

Mock test:

```powershell
.\run_monitor_qmt.ps1 --mock --advice --mock-ticks 3 --interval 0.01
```

Live QMT quote mode:

```powershell
.\run_monitor_qmt.ps1 --advice
```

Short live-link test:

```powershell
.\run_monitor_qmt.ps1 --advice --seconds 30
```

Dashboard:

```text
http://127.0.0.1:8765/
```

The dashboard API endpoint is:

```text
GET /api/position-advice
```

Risk-profile endpoints:

```text
GET /api/risk-profile
POST /api/risk-profile
```

## Safety Boundary

The advice mode is only arithmetic based on user-supplied risk assumptions and the latest quote. It is not a trading system and is not connected to any order API. The dashboard version uses the manually entered `position` field from `watchlist.yaml` or a local holdings snapshot if one has already been exported/imported; it does not log in to the broker or read trading credentials.
