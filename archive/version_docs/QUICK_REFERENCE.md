# Quick Reference - RSI Multi-Timeframe Strategy

## Strategy at a Glance

```
Entry:  RSI(14) < 30 on COMPLETED H4 bar + D1 trend UP   → LONG
        RSI(14) > 70 on COMPLETED H4 bar + D1 trend DOWN → SHORT

Exit:   10 pip TP / 10 pip SL (fixed, not bar close)
```

## Timeframes

| Timeframe | Purpose |
|-----------|---------|
| H4 | Entry timing, RSI calculation |
| D1 | Trend confirmation |

## Parameters

| Parameter | Value |
|-----------|-------|
| RSI Period | 14 |
| Oversold | < 30 |
| Overbought | > 70 |
| D1 SMA | 20 |
| TP | 10 pips |
| SL | 10 pips |
| Cooldown | 4 hours per pair |

## Signal Criteria

### LONG Signal (Both Required)

1. ✓ RSI(14) < 30 on **completed** H4 bar
2. ✓ D1 trend = UP (all 3 last D1 bars above SMA(20))

### SHORT Signal (Both Required)

1. ✓ RSI(14) > 70 on **completed** H4 bar
2. ✓ D1 trend = DOWN (all 3 last D1 bars below SMA(20))

## Critical Don'ts

| Don't | Why |
|-------|-----|
| Don't use current bar RSI | Changes every tick, unreliable |
| Don't use "majority" trend | Must be ALL 3 bars same side |
| Don't hold to bar close | Win rate drops from 77% to 56% |
| Don't trade without trend confirmation | Win rate without trend: ~50% |
| Don't trade same pair within 4 hours | Overtrading, reduced edge |

## D1 Trend Decision Tree

```
Last 3 D1 bars vs SMA(20):

All 3 > SMA → UP trend    → Can take LONG (if RSI < 30)
All 3 < SMA → DOWN trend  → Can take SHORT (if RSI > 70)
Mixed       → NEUTRAL     → NO TRADING (wait for clear trend)
```

## RSI Decision Tree

```
H4 RSI(14) on completed bar:

RSI < 30 → Oversold   → LONG candidate (check D1 trend)
RSI > 70 → Overbought → SHORT candidate (check D1 trend)
30-70    → Neutral    → NO TRADING (wait for extreme)
```

## Order Execution

```
LONG:
  Entry: Ask price (buy)
  TP: Entry + 10 pips
  SL: Entry - 10 pips

SHORT:
  Entry: Bid price (sell)
  TP: Entry - 10 pips
  SL: Entry + 10 pips

JPY pairs:  pip = 0.01
Other pairs: pip = 0.0001
```

## Current Status Check

```bash
# Check Railway logs
railway logs --tail

# Run tests
python -m pytest tests/test_live_trading.py -v

# Verify locally
python tests/verify_live_trading.py
```

## Quick Debugging

**Issue: No signals triggering**

Check:
1. Is RSI really < 30 or > 70?
2. Is D1 trend UP (for LONG) or DOWN (for SHORT)?
3. Are you checking completed bar, not current?

**Issue: Wrong RSI value**

Solution: Use iloc[-2] for completed bar, not iloc[-1]

```python
# CORRECT
completed_bar = df.iloc[-2]
rsi = completed_bar['RSI']

# WRONG
current_bar = df.iloc[-1]
rsi = current_bar['RSI']
```

**Issue: Wrong D1 trend**

Solution: All 3 bars must be on same side

```python
# CORRECT
if all(recent['Close'] > recent['SMA']):
    trend = 'UP'
elif all(recent['Close'] < recent['SMA']):
    trend = 'DOWN'
else:
    trend = 'NEUTRAL'

# WRONG
if sum(recent['Close'] > recent['SMA']) >= 2:  # 2 out of 3
    trend = 'UP'  # This is wrong!
```

## Validated Performance

| Metric | Value |
|--------|-------|
| Win Rate | 77% |
| Expectancy | +4 pips/trade |
| Avg Trades/Month | ~13 (both pairs) |
| Avg Bars to TP | 1.1 |
| Spread Cost | ~1.5 pips (already factored) |

## Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | Main script |
| `tests/test_live_trading.py` | Unit tests |
| `tests/verify_live_trading.py` | Live verification |
| `STRATEGY_DOCUMENTATION.md` | Full documentation |

---

*Print this page for quick reference during trading*