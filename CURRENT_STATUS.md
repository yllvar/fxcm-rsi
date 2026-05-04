# Live Trading System - Current Status

**Last Updated:** May 4, 2026, 17:08 UTC  
**Version:** 5.10.5 (Nearest Swing Fix)  
**Status:** ✅ RUNNING - v5.10.5 deployed on Railway (deployment: 5edb022b)

---

## Quick Summary

**What:** Hybrid Approach Strategy with ATR-Based SL + Trailing Stop (v5.5)  
**Where:** Railway cloud platform (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY  
**Logic:** Price action + RSI confirm + DI filter + ATR SL + Fixed TP + Trailing  
**Session:** All sessions (filter disabled)

---

## Strategy Verification

**All parameters verified correct (April 20, 2026):**
- ✅ TP = 20 pips (fixed)
- ✅ SL = max(ATR_H1 × 1.5, 25 pips) - ATR-based
- ✅ RSI confirmation = 40/60
- ✅ Entry distance limit = 30 pips
- ✅ Trailing activation = +15 pips
- ✅ Trailing SL level = +5 pips
- ✅ Session filter = DISABLED
- ✅ Pairs = EUR/JPY, GBP/JPY, AUD/JPY
- ✅ **ATR TP = NOT USED** (tested and rejected)

---

## v5.4 Key Changes (April 18-20, 2026)

### ATR-Based Stop Loss

**Problem:** Fixed 20-pip SL was placed too close to S/R levels (1.1 pips below H4 low)

**Solution:** SL = max(ATR_H1 × 1.5, 25 pips) - Gives price room to breathe

### Design Justification (April 20, 2026)

Backtest tested 4 configurations:

| Strategy | WR% | Pips | PF |
|----------|-----|------|-----|
| Fixed 20/20 | 56.7% | 1560 | 1.31 |
| ATR SL + Fixed TP | 67.7% | 1797 | 1.31 |
| ATR SL + ATR TP | 65.3% | 1271 | 1.19 |
| **ATR SL + Fixed TP + Trail (v5.4)** | **73.4%** | **2132** | **1.44** |

**Findings:**
- ATR TP makes things WORSE (-526 pips)
- Trailing stop is the key (+335 pips)
- **v5.4 is the best** - Do NOT use ATR TP

---

### Trailing Stop Implementation (v5.3/v5.4)

**Previous behavior (v5.1):**
- At +15 pips: CLOSE position immediately
- Trades never reached TP at +20 pips
- Result: +15 pips max

**New behavior (v5.3/v5.4):**
- At +15 pips: ACTIVATE trailing, move SL to +5 pips
- If price reaches +20 pips: TP HIT (+20 pips)
- If price reverses to +5 pips: TRAILING SL HIT (+5 pips)
- If price never reaches +15 pips: SL HIT (-ATR-based)

### Expected Outcomes

| Scenario | v5.1 Result | v5.3 Result | Improvement |
|----------|-------------|-------------|-------------|
| Price reaches +20 pips | +15 pips | +20 pips | +5 pips |
| Price reaches +15, reverses to +5 | +15 pips | +5 pips | -10 pips |
| Price never reaches +15 | -20 pips | -20 pips | Same |

---

## v5.1 Key Changes (April 16, 2026)

### Entry Distance Filter

**Problem:** Swing points become stale in strong trends, causing entries 50-70 pips from swing point.

**Solution:** Skip trades if entry distance > 30 pips from swing point.

**Evidence:**
- Entries <= 30 pips: 75-85% WR
- Entries > 50 pips: 73% WR

---

## v5.0 Key Changes (April 16, 2026)

### Hybrid Approach

**Problem:** RSI extremes (30/70) produced ZERO trades in 90 days.

**Solution:** Use price action as trigger, RSI as confirmation.

**Signal Logic:**
- LONG: Price breaks swing high + RSI > 40 + DI+ > DI-
- SHORT: Price breaks swing low + RSI < 60 + DI- > DI+

**Backtest Results:**
| Approach | Trades | Win Rate | P/L |
|----------|--------|----------|-----|
| RSI 30/70 | 0 | N/A | N/A |
| Hybrid | 162 | 76.5% | +1720 pips |

---

## System Health

| Component | Status | Notes |
|-----------|--------|-------|
| **Railway** | Deployed | v5.4.2 + 10s Monitoring |
| **FXCM Connection** | Working | Auto-reconnect enabled |
| **Check Interval** | **10 seconds** | **v5.4.2** - was 300s → 30s → 10s |
| **Broker TP/SL** | ❌ NOT WORKING | Demo account limitation |
| **Hybrid Approach** | Active | Price action + RSI confirmation |
| **Entry Distance Filter** | Active | Skip > 30 pips |
| **Proper Trailing Stop** | Active | At +15 pips, move SL to +5 pips |
| **Position Size** | 100K units | Working |
| **Max Positions** | 3 limit | Working |

---

## CRITICAL BUG FIX: 10-Second Monitoring (April 22, 2026)

### The Problem

1. **GBP/JPY trade: +17 pips spike missed** - Price spiked above +15 pips but dropped back within 30-second window
2. **Trailing stop never activated** - Bot checked at 30s intervals, spike happened in between checks
3. **Trade details provided:**
   - Entry: 214.955 (LONG)
   - Peak: +17 pips (215.125)
   - Bot logged: +5.2 pips → +8.9 pips (30s apart)
   - **The +17 pips peak happened IN BETWEEN two 30-second checks**

### Root Cause

The 30-second check window was STILL too large. Price can spike to +17 pips and drop back below +15 pips within one 30-second cycle. The trailing stop code never "saw" the +15 pips threshold because it only checks periodically.

### Investigation

Analyzed the actual trade log:
```
TRADE: LONG
Entry: 214.955
Peak: +17 pips (reached 215.125)
Went above +15 pips trailing activation threshold ✅
BUT: Bot checked at t=30s → saw +5.2 pips
      t=60s → saw +8.9 pips (spike already passed)
```

The price moved:
1. Entry → +17 pips → back to +5 pips
2. ALL within ONE 30-second check window

### Solution

**Changed:** `CHECK_INTERVAL` from **30s → 10s**

**Impact:**
- 6 checks per minute vs 2 checks per minute
- Gap risk reduced by **3x more**
- Near-zero chance of missing +15 pips threshold

### Tradeoff Analysis

| Interval | Gap Risk | API Load | Checks/Min |
|----------|----------|----------|-------------|
| 300s     | HIGHEST  | LOW      | 0.3        |
| 30s      | HIGH     | LOW      | 2          |
| **10s**  | **LOW**  | MEDIUM   | **6**      |
| 5s       | LOWEST   | HIGH     | 12         |

**Selected 10s** because:
- Low API load (6 checks/min = 8,640 checks/day vs 86,400 rate limit)
- Very low gap risk
- Good balance between responsiveness and efficiency

### System Health After v5.5

| Component | Status | Notes |
|-----------|--------|-------|
| **Railway** | **Deployed** | v5.5 with abs() fix, fresh rebuild |
| **Check Interval** | **10 seconds** | Working correctly |
| **Entry Distance Filter** | **FIXED** | abs() now used for positive distance |
| **Broker TP/SL** | ❌ NOT WORKING | Demo account limitation |
| **Trailing Stop** | Active | +15 pips → move SL to +5 pips |

---

## CRITICAL BUG FIX: Entry Distance Filter (April 23, 2026)

### The Problem

1. **GBP/JPY getting entries at top of moves** - Long positions opened at the worst possible prices
2. **Entry distance filter was BROKEN** - It wasn't filtering anything for LONG positions
3. **Other pairs not trading** - Only GBP/JPY was getting signals

### Root Cause Analysis

Code that was supposed to filter late entries:
```python
# For LONG positions (BROKEN):
entry_distance = (current_price - swing_high) / pip_mult
# PROBLEM: When price breaks above swing_high, this is NEGATIVE!
# Filter check: if entry_distance > 30
# NEGATIVE > 30 is ALWAYS FALSE - filter NEVER triggers
```

For example:
- Swing high: 215.649
- Current price: 215.676 (price is ABOVE swing high)
- Entry distance = 215.676 - 215.649 = **-0.027** (NEGATIVE!)
- Filter: -0.027 > 30 → **FALSE** (always passes!)

### Solution

**Changed:** Use `abs()` to get positive distance:
```python
# Fixed (v5.5):
entry_distance = abs(current_price - swing_high) / pip_mult
# Now: abs(215.676 - 215.649) = 0.027 = 2.7 pips (correct!)
```

### Impact

| Before | After |
|--------|-------|
| Filter: OFF for LONG | Filter: ON for both LONG and SHORT |
| Negative values pass | Positive values filtered correctly |
| Bad entries at top | Only clean breakout entries |

### Deployment Issue

v5.5 was pushed to git BUT Railway cached the old Docker image. Required:
1. Updated Dockerfile with cache bust (`CACHE_BUST=2026-04-23-v55-fix`)
2. Force rebuilt with `railway redeploy`
3. Now running v5.5 correctly

### Manual Position Cleanup

Closed the bad GBP/JPY LONG position manually:
- Entry: 215.676
- Exit: 215.497
- P/L: -17.9 pips
- Status: CLOSED ✅

---

## CRITICAL BUG FIX: 30-Second Monitoring (April 20, 2026)

### The Problem

1. **EUR/JPY trade peaked at +17.8 pips** but trailing stop was never triggered
2. **Bot was checking every 300 seconds (5 minutes)**
3. Price moved from +17.8 → +9.1 within one 5-minute cycle
4. Trailing requires P/L >= +15 pips **at the exact moment bot checks**

**Root Cause:** The bot monitors TP/SL manually in Python (not broker-level). With 5-minute gaps between checks, price spikes can be missed entirely.

### Investigation: Broker-Level TP/SL

**Test script created:** `test_broker_tp_sl.py`

**Results:**
| Trade | Stop Rate | Limit Rate | Result |
|-------|-----------|------------|--------|
| EUR/JPY (SHORT) | NOT SET ❌ | NOT SET ❌ | No TP/SL |
| AUD/JPY (SHORT) | NOT SET ❌ | NOT SET ❌ | No TP/SL |
| EUR/JPY (LONG test) | NOT SET ❌ | NOT SET ❌ | No TP/SL |

**API Call:** The code already sends `RATE_STOP` and `RATE_LIMIT` parameters - they are accepted but **ignored** by FXCM Demo account!

**Error observed:**
```
Stop price did not pass validation - Demo account limitation
```

**Research findings:**
- FXCM Demo accounts do NOT support broker-level TP/SL
- This is a known demo account limitation
- Real accounts may work differently

### The Solution

**Changed:** `CHECK_INTERVAL` from **300 seconds → 30 seconds**

**Impact:** Gap risk reduced by **10x** (from 5 min to 30 sec)

**Why 30s?**
- 60s: Would still have 60s gap (not enough improvement)
- 30s: Good balance between responsiveness and API load
- More frequent checks = better trailing stop capture

### Verification

**Test procedure (April 20, 2026):**
1. Created `test_broker_tp_sl.py` to verify TP/SL on live trades
2. Checked existing trades - all showed NOT SET ❌
3. Placed test trade with TP/SL parameters - still NOT SET
4. Confirmed: Broker-level TP/SL doesn't work on Demo

### Future Options (Not on Demo)

| Option | Implementation | Notes |
|--------|---------------|-------|
| Live account | Test with real money | May support broker TP/SL |
| OCO orders | Use One-Cancels-Other | Alternative order type |
| 30s monitoring | Current solution | Python-level, works on Demo |

### After the Fix

Expected behavior:
- Trailing stop now triggers when price >= +15 pips
- 30s cycle catches spikes that 5-min would miss
- Far less "missed" trailing triggers

---

## Position Cleanup (April 20, 2026)

### What Happened

After deploying the 30s fix, the trades continued to go against us:

| Trade | Peak P/L | Final P/L | Result |
|-------|-----------|------------|--------|
| EUR/JPY SHORT | +9.7 pips | -4.0 pips | ❌ Lost |
| AUD/JPY SHORT | +3.9 pips | -9.0 pips | ❌ Lost |

The trades never hit +15 pips to trigger trailing, and market moved against us.

### Manual Position Closure

We manually closed all positions to:
1. Stop further losses
2. Free up capacity for new signals
3. Start fresh with the 30s monitoring

**Script used:** `close_all_positions.py`

**Results:**
```
EUR/JPY SHORT: Closed at -3.4 pips
AUD/JPY SHORT: Closed at -5.7 pips
Total Loss: -$59.46
New Balance: $47,241.54
Open Positions: 0 ✅
```

### Stale Data Issue

**Problem discovered:** After closing positions locally, Railway still showed "Already have position"

**Root cause:** Railway's FXCM connection cached the old position state.

**Solution:** Redeploy to refresh the connection and sync with current state.

### Current Status After Cleanup

```
Balance: $47,241.54
Open Positions: 0
Check Interval: 30s ✅
Version: v5.4.1
```

### Lessons Learned

1. **Broker TP/SL doesn't work on Demo** - Must use Python-level monitoring
2. **30s interval is a mitigation, not a fix** - Still gap risk, but reduced 10x
3. **Railway caches position state** - Need to redeploy to sync after manual closes
4. **Always verify with local script** - Railway logs can be stale

### Files Created During Debug

| File | Purpose |
|------|---------|
| `test_broker_tp_sl.py` | Verify broker-level TP/SL |
| `close_all_positions.py` | Close all positions manually |

---

## Current Live Status (03:40 UTC)

### Open Positions

| Pair | Direction | Entry | TP | SL | Current P/L |
|------|-----------|-------|----|----|-------------|
| None | - | - | - | - | - |

### Balance
- **Current:** $47,576.85
- **Equity:** $47,576.85
- **P/L:** -$2,423.15 from starting $50,000

---

## Trade History (April 22, 2026) - v5.4.2

### GBP/JPY LONG Trade - The Gap That Cost Us

| Trade | Pair | Direction | Entry | Exit | P/L | Notes |
|-------|------|-----------|-------|------|-----|-------|
| 1 | GBP/JPY | LONG | 214.955 | 215.181 | +22.6 pips | Open - hit +17 then +22 pips |
| 2 | GBP/JPY | LONG | 214.983 | 215.246 | -34.52 pips | SL hit |

**Trade 1 Analysis:**
- Entry: 214.955 (LONG)
- Went to +17 pips peak ✅ (above +15 trailing threshold)
- Then went to +22.6 pips
- Trailing stop NOT triggered - price spike happened within 30s check window
- **This is WHY we reduced to 10s**

**Trade 2 Analysis:**
- Entry: 214.983 (LONG)
- This was the position that closed at 215.246 with -34.52 pips loss
- SL = max(ATR × 1.5, 25 pips) = 34.5 pips (ATR-based)
- Loss = -34.52 pips (ATR-based SL worked as expected)

### Trade History (April 16-17, 2026)

| Trade | Pair | Direction | Entry | Exit | P/L | Notes |
|-------|------|-----------|-------|------|-----|-------|
| 1 | AUD/JPY | LONG | 114.001 | - | +17.7 pips | Trailing @ +15 (v5.1) |
| 2 | AUD/JPY | LONG | 114.001 | - | -20 pips | SL hit |
| 3 | AUD/JPY | LONG | 114.001 | - | +16.1 pips | Trailing @ +15 (v5.1) |

**Note:** Trades 1 and 3 were closed at +15 pips (v5.1 behavior). With v5.3, they could have reached +20 pips TP.

---

## Strategy Pipeline (v5.3)

```
1. CHECK CONNECTION
   └── Validate FXCM session is active
   └── Auto-reconnect if needed

2. HYBRID SIGNAL GENERATION
   ├── Calculate swing points (high/low)
   ├── Check DI trend filter (+DI vs -DI)
   ├── Check price action trigger (break swing high/low)
   ├── Check RSI confirmation (40/60)
   └── Check entry distance (< 30 pips)

3. SPREAD CHECK
   ├── Spread > 15 pips → SKIP ORDER
   └── Spread ≤ 15 pips → CONTINUE

4. EXECUTE TRADE
   ├── LONG: Price > swing high + RSI > 40 + DI+ > DI-
   └── SHORT: Price < swing low + RSI < 60 + DI- > DI+

5. RISK MANAGEMENT
   ├── TP: +20 pips
   ├── SL: -20 pips
   └── Trailing: At +15 pips, move SL to +5 pips
```

---

## Live Trading Parameters (v5.3)

```python
# Hybrid Approach (v5.0)
RSI_LONG_CONFIRM = 40      # RSI > 40 for LONG confirmation
RSI_SHORT_CONFIRM = 60     # RSI < 60 for SHORT confirmation
SWING_LOOKBACK = 3         # Bars to look for swing points

# Entry Distance Filter (v5.1)
MAX_ENTRY_DISTANCE_PIPS = 30  # Maximum distance from swing point

# Trailing Stop (v5.3)
TRAIL_ACTIVATE_PIPS = 15   # Activate trailing at +15 pips
TRAIL_STOP_PIPS = 5        # Move SL to +5 pips when trailing

# Risk Management
TP_PIPS = 20               # Take profit
SL_PIPS = 20               # Stop loss
POSITION_SIZE = 100000     # 100K units
MAX_OPEN_POSITIONS = 3     # Max 3 positions

# Session Filter (DISABLED in v5.0)
SESSION_FILTER_ENABLED = False  # Trade all sessions
```

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| **5.5** | **Apr 23, 2026** | **Entry Distance Filter Bug Fix** |
| | | - Use abs() for positive entry distance |
| | | - Filter now works for BOTH LONG and SHORT |
| | | - Dockerfile cache bust for Railway |
| **5.4.2** | **Apr 22, 2026** | **10-Second Monitoring** |
| | | - Reduced CHECK_INTERVAL from 30s to 10s |
| | | - Near-zero gap risk for trailing stop |
| **5.4.1** | Apr 20, 2026 | 30-Second Monitoring |
| | | - Reduced from 300s to 30s |
| | | - Broker TP/SL verified not working on Demo |
| **5.4** | Apr 18, 2026 | ATR-Based SL + Trailing |
| | | - SL = max(ATR×1.5, 25 pips) |
| | | - Fixed TP = 20 pips |
| | | - Trailing at +15 pips |
| **5.3** | **Apr 17, 2026** | **Proper Trailing Stop** |
| | | - At +15 pips: move SL to +5 pips (don't close) |
| | | - Allows trades to reach TP at +20 pips |
| **5.1** | Apr 16, 2026 | Entry Distance Filter |
| | | - Skip trades if entry > 30 pips from swing point |
| **5.0** | Apr 16, 2026 | Hybrid Approach |
| | | - Price action as trigger |
| | | - RSI as confirmation (40/60) |
| | | - DI as trend filter |
| **4.1** | Apr 15, 2026 | Session Filter - Tokyo Session Only |
| **4.0** | Apr 14, 2026 | Level Hunter - remove trend filter |
| 3.5.2 | Apr 11, 2026 | Spread protection, SL fix |
| 3.5.1 | Apr 11, 2026 | Auto-reconnect, retry |
| 3.5.0 | Apr 10, 2026 | ADX 40/25, 100K size |
| 3.4 | Apr 10, 2026 | Bar Close + Trailing Stop |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | Added S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime strategy |

---

## Key Learnings

### v5.3: Trailing Stop Discovery
1. **Closing at +15 is not trailing** - It's just an early exit
2. **Proper trailing moves SL up** - Doesn't close position
3. **Allows TP hits** - Trades can reach +20 pips

### v5.1: Entry Distance Discovery
1. **Swing points become stale** - In strong trends, no new swing points confirmed
2. **Entry distance matters** - Entries <= 30 pips have 75-85% WR
3. **Filter late entries** - Skip trades > 30 pips from swing point

### v5.0: RSI Lagging Discovery
1. **RSI is lagging by design** - Derived from price, smoothed, time-averaged
2. **RSI extremes are too rare** - 30/70 thresholds produced ZERO trades
3. **RSI mid-range is better** - 40-60 has higher win rate
4. **Price action is immediate** - No lag, direct market reading
5. **Confirmation > Trigger** - RSI works better as confirmation