# v5.10.5 Documentation
**LIVE TRADING - Hybrid Approach v5.10.5 (Nearest Swing Fix)**
**Last Updated:** 2026-05-04
**Status:** DEPLOYED & ACTIVE
**Railway Deployment:** `5edb022b-55f7-409e-b30b-9cb68557267e`
---
## 1. Executive Summary
v5.10.5 is a production-ready live trading strategy combining price action, RSI confirmation, DI trend filtering, crash recovery, and mean-reversion signals that now use the NEAREST swing level (not just the most recent).
### Key Features:
- **Nearest Swing Fix:** Mean-reversion checks ALL swing levels, picks closest to price
- **Crash Recovery:** Automatic fallback from H4 to H1 to Proxy
- **Mean-Reversion:** Trades at support/resistance without RSI (nearest swing)
- **Counter-Trend:** Reversal trades within 5 pips of most recent swing level
- **Breakout:** Price breaks most recent swing level + RSI 40/60 + DI crossover
- **ATR-Based Stop Loss:** Dynamic SL (1.5x ATR, min 25 pips)
---
## 2. Problem Statement (v5.10.5 Fix)
### Problem: Mean-reversion Only Checked Most Recent Swing
The system used `get_recent_swing()` which returns only the LAST swing level. If an older swing level was closer to current price, it was completely ignored.

**Example (May 4, 2026):**
| Pair | Price | Recent swing_high | Dist | Nearest swing_high | Dist | Result |
|------|-------|------------------|------|-------------------|------|--------|
| AUD/JPY | 112.92 | 114.432 (Apr 30) | 151 pips | **113.205 (May 1)** | **28 pips** | **MISSED** |

**Fix:** Added `get_nearest_swing()` method with simple peak detection (lookback=1) that finds the CLOSEST swing level regardless of recency.
---
## 3. Signal Hierarchy (Priority Order)
### Signal Priority
1. **Breakout** → Most recent swing level + RSI 40/60 + DI crossover
2. **Counter-trend** → Within 5 pips of most recent swing level + RSI 40/60
3. **Mean-reversion** → Within 35 pips of NEAREST swing level (no RSI required)

### Swing Detection Methods
| Signal Type | Swing Source | Detection Method | Purpose |
|------------|-------------|-----------------|---------|
| Breakout | `get_recent_swing()` | 3-bar peak (strict) | Clear structural break |
| Counter-trend | `get_recent_swing()` | 3-bar peak (strict) | Tight 5-pip entry |
| Mean-reversion | `get_nearest_swing()` | 1-bar peak (simple) | Catch ANY nearby level |

### Signal Flow Diagram
```
check_signals() → get_adaptive_signal() for each pair
    ↓
1. Get H4 & H1 data
2. Calculate RSI, ADX, DI, ATR
3. Detect swing points:
   - get_recent_swing() → recent_high, recent_low (for breakout, counter-trend)
   - get_nearest_swing() → nearest_high, nearest_low (for mean-reversion)
4. Check signals in priority order → return signal or NONE
```
---
## 4. Implementation Details
### New Method: get_nearest_swing() (added after line 547)
```python
def get_nearest_swing(self, df, swing_type='high', current_price=None, lookback=20):
    """Get the NEAREST swing high/low to current price.
    Uses simple peak detection (lookback=1) to find ALL nearby levels."""
    recent = df.tail(lookback)
    for i in range(1, len(recent) - 1):
        # Check if this bar is a local high/low (1 bar each side)
        if swing_type == 'high':
            is_peak = recent['High'].iloc[i] > recent['High'].iloc[i-1] and \
                      recent['High'].iloc[i] >= recent['High'].iloc[i+1]
        # Return the closest one
```

### Modified Signal Sections
- **Mean-reversion LONG** (line ~1140): Uses `nearest_swing_low` instead of `swing_low`
- **Mean-reversion SHORT** (line ~1182): Uses `nearest_swing_high` instead of `swing_high`
- **Logging:** Added `[NEAREST]` log to show when nearest differs from recent

### Critical Fix (Line 938)
```python
df_h1 = self.calculate_swing_points(df_h1, lookback=3)  # ADDED v5.10.2
```

### ATR-Based SL
```python
sl_pips = max(atr * 1.5, 25)
```
---
## 5. Configuration Parameters
| Parameter | Value | Description |
|-----------|-------|-------------|
| MEAN_REVERSION_THRESHOLD | 35.0 | Max distance for mean-reversion |
| COUNTER_TREND_DISTANCE_PIPS | 5.0 | Max distance for counter-trend |
| MAX_ENTRY_DISTANCE_PIPS | 15 | Max distance for breakout |
| TP_PIPS | 20 | Fixed take profit |
| MIN_SL_PIPS | 25 | Minimum stop loss |
| ATR_SL_MULTIPLIER | 1.5 | SL = ATR × multiplier |
| TRAIL_ACTIVATE_PIPS | 15 | Activate trailing at +15 pips |
| TRAIL_STOP_PIPS | 5 | Move SL to +5 pips when trailing |
---
## 6. Verification Logs
Startup verification:
```
HYBRID APPROACH v5.10.5 - Counter-trend + Mean-reversion Signals
VERSION: v5.10.5 - Counter-trend + Mean-reversion + Crash Recovery + Nearest Swing
File MD5: 4501a782
```

Signal verification (check Railway logs):
```
EUR/JPY: [NEAREST] Mean-reversion will target nearest swing_high 184.27300 instead of recent 184.57400
EUR/JPY: [MEAN-REVERSION SHORT] Price near swing_high 184.27300 (29.9 pips), no RSI required
AUD/JPY: [NEAREST] Mean-reversion will target nearest swing_high 113.20500 instead of recent 114.43200
AUD/JPY: [MEAN-REVERSION SHORT] Price near swing_high 113.20500 (26.1 pips), no RSI required
```
---
## 7. Backtest Results (90 days, 3 pairs)
| Version | Trades | Win Rate | Pips |
|---------|--------|---------|------|
| **v5.10.2** | **472** | **65.0%** | **+3,360** |
| v5.9 | 392 | 49.7% | +420 |

### By Signal Type: Mean-REV 75% WR, Breakout 70% WR, Counter 55% WR
---
## 8. Change Log
| Date | Version | Change |
|------|---------|--------|
| 2026-05-04 | v5.10.5 | NEAREST SWING FIX - mean-reversion uses closest swing |
| 2026-05-01 | v5.10.2 | Fixed KeyError crash |
| 2026-04-30 | v5.10.1 | Crash recovery |
| 2026-04-30 | v5.10 | Mean-reversion |
| 2026-04-29 | v5.9 | Counter-trend signals |
| 2026-04-29 | v5.8 | LIMIT orders at swing level |
---
## 9. Known Limitations
| Issue | Workaround |
|-------|------------|
| Proxy levels artificial | Monitor |
| Crash thresholds relaxed | Intentional |
| Mean-reversion only checks 20 bars | Additional lookback may help |
---
## 10. Quick Reference
| Signal | Threshold | RSI | Swing Source |
|--------|-----------|-----|-------------|
| Breakout | 15 pips | 40/60 | Most recent |
| Counter-trend | 5 pips | 40/60 | Most recent |
| Mean-reversion | 35 pips | NOT required | Nearest |
- TP 20, SL max(ATR×1.5, 25) | Trail +15/+5 | Crash H4>200→H1→Proxy
---
**Version 2.0 | PRODUCTION | v5.10.5 | Railway 5edb022b**
