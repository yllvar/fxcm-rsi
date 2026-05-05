# Quick Reference — v5.9

**One page. All you need to know.**

## Signals (priority order)

| # | Signal | Distance | RSI | Entry |
|---|--------|----------|-----|-------|
| 1 | Breakout | ≤ 15 pips past swing | 40/60 | Swing level |
| 2 | Counter-trend | ≤ 5 pips from swing | 40/60 | Swing level |
| 3 | Mean-reversion | ≤ 35 pips from swing | None | Swing level |

All three run in BOTH uptrend and downtrend.

## Exit

| Exit | Value |
|------|-------|
| TP | 20 pips fixed |
| SL | max(ATR×1.5, 25) pips |
| Trail activate | +15 pips |
| Trail stop | +5 pips |

## Entry type

LIMIT order at swing level (not market). Fills when price reaches the level.

## Parameters

| Parameter | Value |
|-----------|-------|
| TP | 20 |
| SL min | 25 |
| ATR mult | 1.5 |
| Trail activate | +15 |
| Trail stop | +5 |
| Breakout max dist | 15 |
| Counter-trend max | 5 |
| Mean-reversion max | 35 |
| Cooldown | 4 hours |
| Max positions | 3 |

## Data

| Timeframe | Used For |
|-----------|----------|
| H4 (240 min) | Swing points, ADX, DI |
| H1 (60 min) | RSI, ATR |

## Indicators

- ADX(14) on H4 — trend strength (logging only)
- DI+(14) / DI-(14) on H4 — trend direction for signal branching
- RSI(14) on H1 — breakout/counter-trend confirmation
- ATR(14) on H1 — stop loss calculation
- Swing points: 3-bar lookback on H4

## Railway

```
# Deploy
railway up --detach

# Check version
railway logs | grep "HYBRID v5.9"

# Check signals
railway logs | grep "MEAN-REV"

# Check errors
railway logs | grep -i error
```

## Local Testing

```
python -m pytest tests/test_v59.py -v    # 57 tests
python -m py_compile live_trading_production.py  # syntax
```
