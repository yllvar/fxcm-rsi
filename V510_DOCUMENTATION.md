# v5.9 — Live Trading Strategy

**Status:** DEPLOYED & RUNNING  
**Railway Deployment:** latest at `0b952a30`

---

## Strategy Overview

Three signal types, checked in priority order:

| Priority | Signal | Threshold | RSI Required | Entry Level |
|----------|--------|-----------|-------------|-------------|
| 1 | **Breakout** | ≤ 15 pips past swing level | 40 (LONG) / 60 (SHORT) | Swing high/low |
| 2 | **Counter-trend** | ≤ 5 pips from swing level | 40 (LONG) / 60 (SHORT) | Swing high/low |
| 3 | **Mean-reversion** | ≤ 35 pips from swing level | **None** | Swing high/low |

**Key rule:** All three run in both uptrend (+DI > -DI) and downtrend (-DI > +DI). Breakout and counter-trend use RSI confirmation. Mean-reversion does not.

---

## Signal Logic in Detail

### Uptrend (+DI > -DI)

```
Check 1: BREAKOUT LONG
  Condition: current_price > swing_high
             AND entry_distance ≤ 15 pips
             AND RSI > 40
  Entry at: swing_high
  Type: SWING_HIGH_BREAK

Check 2: COUNTER-TREND SHORT (rejection at resistance)
  Condition: abs(price - swing_high) ≤ 5 pips
             AND RSI < 60
  Entry at: swing_high
  Type: SWING_HIGH_REJECTION

Check 3: MEAN-REVERSION LONG (support bounce)
  Condition: abs(price - swing_low) ≤ 35 pips
             (no RSI required)
  Entry at: swing_low
  Type: SWING_LOW_BOUNCE

Check 4: MEAN-REVERSION SHORT (resistance rejection)
  Condition: abs(price - swing_high) ≤ 35 pips
             (no RSI required)
  Entry at: swing_high
  Type: SWING_HIGH_REJECTION
```

### Downtrend (-DI > +DI)

```
Check 1: BREAKOUT SHORT
  Condition: current_price < swing_low
             AND entry_distance ≤ 15 pips
             AND RSI < 60
  Entry at: swing_low
  Type: SWING_LOW_BREAK

Check 2: COUNTER-TREND LONG (support bounce)
  Condition: abs(price - swing_low) ≤ 5 pips
             AND RSI > 40
  Entry at: swing_low
  Type: SWING_LOW_BOUNCE

Check 3: MEAN-REVERSION SHORT (resistance rejection)
  Condition: abs(price - swing_high) ≤ 35 pips
             (no RSI required)
  Entry at: swing_high
  Type: SWING_HIGH_REJECTION

Check 4: MEAN-REVERSION LONG (support bounce)
  Condition: abs(price - swing_low) ≤ 35 pips
             (no RSI required)
  Entry at: swing_low
  Type: SWING_LOW_BOUNCE
```

---

## Entry and Exit

### Entry Type

LIMIT order at the swing level. Not market order.

- LONG: LIMIT BUY at swing_low (price must drop to level)
- SHORT: LIMIT SELL at swing_high (price must rise to level)

### Take Profit

Fixed 20 pips from entry.

- LONG TP: entry_price + (20 × pip_mult)
- SHORT TP: entry_price - (20 × pip_mult)

### Stop Loss

Dynamic, based on H1 ATR.

```
sl_pips = max(ATR_H1 × 1.5, 25)
```

- LONG SL: entry_price - (sl_pips × pip_mult)
- SHORT SL: entry_price + (sl_pips × pip_mult)

### Trailing Stop

Activates when profit reaches +15 pips. Moves SL to +5 pips.

- Trail activates: profit ≥ +15 pips → SL moves to +5 pips from entry
- Trail stops: price reverses and hits trail SL at +5 pips

---

## Parameters (all fixed)

| Parameter | Value | Used In |
|-----------|-------|---------|
| TP_PIPS | 20 | Take profit distance |
| MIN_SL_PIPS | 25 | Minimum stop loss |
| ATR_SL_MULTIPLIER | 1.5 | SL = ATR × multiplier |
| TRAIL_ACTIVATE_PIPS | 15 | Trailing activates at +15 |
| TRAIL_STOP_PIPS | 5 | Trail stops at +5 |
| MAX_ENTRY_DISTANCE_PIPS | 15 | Breakout max distance |
| COUNTER_TREND_DISTANCE_PIPS | 5.0 | Counter-trend max distance |
| MEAN_REVERSION_THRESHOLD | 35.0 | Mean-reversion max distance |

No parameter changes between deployments. All constants are at module level in `live_trading_production.py`.

---

## Indicators

### Swing Points (H4)

3-bar lookback. A swing high requires 3 bars higher on each side. Same for swing low.

```python
for j in range(1, 4):
    if df['High'].iloc[i] <= df['High'].iloc[i-j]:
        # not a swing high
```

### RSI (H1, 14-period)

Standard Wilder RSI. Used for breakout and counter-trend only.

### ADX / DI (H4, 14-period)

Determines trend direction (+DI vs -DI) for signal branching.

### ATR (H1, 14-period)

Used for dynamic stop loss calculation.

---

## Order Flow (per pair per 10-second cycle)

```
check_signals()
  → get_open_positions(instrument)
    → if position exists → SKIP
  → get_adaptive_signal(instrument)
    → load H4 + H1 data
    → calculate indicators
    → detect swing points
    → run signal checks in priority order
    → return (signal, entry_level, sl_pips)
  → if signal is None → SKIP
  → if cooldown active (< 4 hours) → SKIP
  → place_order(instrument, direction, entry_level, sl_pips)
    → create LIMIT order at swing level
    → set TP at entry ± 20 pips
    → set SL at entry ± sl_pips
    → update last_signal_time
```

---

## Risk Controls

| Control | Limit | Behavior |
|---------|-------|----------|
| Max open positions | 3 globally | Skips signal check if 3+ |
| Duplicate pair | 1 per pair | Skips if position exists |
| Cooldown | 4 hours | Skips if traded within 4h |
| Spread check | > 6 pips | Skips signal |

---

## Log Verification

### Startup Banner
```
HYBRID APPROACH v5.9 - Counter-trend + Mean-reversion Signals
VERSION: v5.9 - Breakout + Counter-trend + Mean-reversion
```

### Signal Logs
```
EUR/JPY: [HYBRID v5.9] get_adaptive_signal called
EUR/JPY: [MEAN-REV CHECK] dist_to_high=25.4pips, threshold=35.0
EUR/JPY: [MEAN-REVERSION SHORT] Price near swing_high 184.39400 (25.4 pips)
```

---

## Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | Single trading script (~1700 lines) |
| `tests/test_v59.py` | 57 tests — all must pass before deploy |
| `backtest_honest_v59.py` | Standalone backtest (not for validation) |
| `Dockerfile` | Railway deployment |
| `data/` | Historical H4/H1 CSV data (2010-2026) |

---

## Deployment Checklist

1. `python -m py_compile live_trading_production.py` → syntax OK
2. `python -m pytest tests/test_v59.py -v` → 57 passed
3. `git add ... && git commit -m "..."` → versioned
4. `railway up --detach` → deploy
5. Verify logs: `railway logs | grep "HYBRID v5.9"` → running
6. Verify mean-reversion: `railway logs | grep "MEAN-REV"` → signals
