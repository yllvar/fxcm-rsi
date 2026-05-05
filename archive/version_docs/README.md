# ForexConnectAPI - Live Trading System

## Overview

This repository contains an automated forex trading system using FXCM's ForexConnectAPI.

**Current Version:** v5.10.5 (Nearest Swing Fix - Mean-reversion uses closest swing)  
**Status:** Live on Railway (24/7)

---

## Quick Start

### Run Live Trading
```bash
cd deploy_live
python live_trading_production.py
```

### Run Backtest
```bash
python backtest_v34_full.py --start 2024-01-01 --end 2025-01-01
```

---

## Strategy Features (v5.10.5)

- **Adaptive Regime Detection** - Uses ADX to detect trend vs range markets
- **High Volatility Mode** - ADX 40/25 thresholds
- **Fibonacci Levels** - Entry confirmation at key retracement levels
- **Bar Close Confirmation** - Uses previous candle close, filters false breakouts
- **Trailing Stop** - Protects profits, full close at +15 pips
- **Auto-Reconnect** - Handles FXCM connection drops
- **Spread Protection** - Skips orders when spread > 15 pips

---

## Trading Pairs

- EUR/JPY
- GBP/JPY
- AUD/JPY
- USD/CHF

---

## Live Performance

- **Balance:** +$180.83 (from $50,000 start)
- **Win Rate (Backtest):** 44.6% over 5 years
- **Total Pips (Backtest):** +73,885

---

## Documentation

- [CURRENT_STATUS.md](./CURRENT_STATUS.md) - Live system status
- [CHANGELOG.md](./CHANGELOG.md) - Version history
- [STRATEGY_DOCUMENTATION.md](./STRATEGY_DOCUMENTATION.md) - Strategy details
- [BACKTEST_LIVE_DISCREPANCY.md](./BACKTEST_LIVE_DISCREPANCY.md) - Backtest vs live analysis

---

## Key Files

| File | Description |
|------|-------------|
| `live_trading_production.py` | Main trading script (v5.10.5) |
| `deploy_live/` | Railway deployment folder |
| `backtest_v34_full.py` | Full backtest script |
| `test_high_volatility.py` | Strategy parameter testing |

---

## Parameters (v5.10.5)

```python
ADX_STRONG_TREND = 40          # Trend threshold
ADX_RANGE = 25               # Range threshold  
LEVEL_DISTANCE_PIPS = 25      # Max distance to level
TP_PIPS = 30                # Take profit
SL_PIPS = 10                # Stop loss
TRAIL_ACTIVATE_PIPS = 15      # Trailing trigger
MAX_SPREAD_TO_TRADE = 15     # Skip high spread
POSITION_SIZE = 100000      # 100K units
MAX_OPEN_POSITIONS = 3        # Max 3 positions
```

---

## Deployment

### Railway
```bash
railway up --detach
```

### Check Logs
```bash
railway logs --tail 30
```

---

## Known Issues Resolved

- ✅ Connection drops (auto-reconnect in v3.5.1)
- ✅ Login failures (retry logic in v3.5.1)
- ✅ SL validation error (spread check in v5.10.5)
- ✅ High spread orders (skip in v5.10.5)