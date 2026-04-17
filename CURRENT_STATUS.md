# Live Trading System - Current Status

**Last Updated:** April 17, 2026, 03:40 UTC  
**Version:** 5.3 (Proper Trailing Stop)  
**Status:** ✅ RUNNING - Hybrid approach with proper trailing stop

---

## Quick Summary

**What:** Hybrid Approach Strategy with Proper Trailing Stop (v5.3)  
**Where:** Railway cloud platform (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY  
**Logic:** Price action trigger + RSI confirmation + DI trend filter + Entry distance filter + Proper trailing stop  
**Session:** All sessions (filter disabled)

---

## Strategy Verification

**All parameters verified correct (April 17, 2026):**
- ✅ TP/SL = 20/20 (1:1 RR)
- ✅ RSI confirmation = 40/60 (not 30/70)
- ✅ Entry distance limit = 30 pips
- ✅ Trailing activation = +15 pips
- ✅ Trailing SL level = +5 pips
- ✅ Session filter = DISABLED
- ✅ Pairs = EUR/JPY, GBP/JPY, AUD/JPY

---

## v5.3 Key Changes (April 17, 2026)

### Proper Trailing Stop Implementation

**Previous behavior (v5.1):**
- At +15 pips: CLOSE position immediately
- Trades never reached TP at +20 pips
- Result: +15 pips max

**New behavior (v5.3):**
- At +15 pips: ACTIVATE trailing, move SL to +5 pips
- If price reaches +20 pips: TP HIT (+20 pips)
- If price reverses to +5 pips: TRAILING SL HIT (+5 pips)
- If price never reaches +15 pips: SL HIT (-20 pips)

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
| **Railway** | Deployed | v5.3 Proper Trailing Stop |
| **FXCM Connection** | Working | Auto-reconnect enabled |
| **Hybrid Approach** | Active | Price action + RSI confirmation |
| **Entry Distance Filter** | Active | Skip > 30 pips |
| **Proper Trailing Stop** | Active | At +15 pips, move SL to +5 pips |
| **Position Size** | 100K units | Working |
| **Max Positions** | 3 limit | Working |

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

## Trade History (April 16-17, 2026)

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