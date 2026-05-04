# Trade Analysis & Lessons Learned

**Date:** April 9, 2026  
**Trade:** AUD/JPY SHORT  
**Status:** SL HIT -10 pips  

---

## Trade Summary

| Field | Value |
|-------|-------|
| **Instrument** | AUD/JPY |
| **Direction** | SHORT |
| **Entry Price** | 112.47000 |
| **Stop Loss** | 112.57000 (10 pips) |
| **Take Profit** | 112.17000 (30 pips) |
| **Result** | -10 pips (SL hit) |

---

## Signal Conditions at Entry

| Factor | Value | Assessment |
|--------|-------|------------|
| RSI (H4) | 76.96 | Overbought (>75) |
| D1 Trend | UP | ↗️ Strong uptrend |
| H4 Trend | UP | ↗️ Short-term uptrend |
| S/R Level | 112.78 | 31 pips above entry |

### What Triggered the Trade:
1. RSI crossed 75 (overbought threshold)
2. S/R filter found resistance at 112.78
3. RSI override (75+) bypassed D1 trend filter

---

## What Went Wrong

### 1. Counter-Trend Trade
- **D1 Trend:** UP - Market clearly bullish
- **H4 Trend:** UP - Short-term also bullish
- **Our Action:** SHORT - Fighting the trend
- **Result:** SL hit at -10 pips

### 2. RSI Override Too Aggressive
- **Threshold:** RSI >75 triggers override
- **Problem:** RSI 76.96 is overbought but NOT extreme
- **Should be:** Only RSI >80 should bypass trend filter

### 3. S/R Level Too Distant
- **Distance:** 31 pips from current price
- **Problem:** Too far for reliable reversal
- **Should be:** Within 15-20 pips

### 4. H4 Trend Not Enforced
- **Current:** H4 trend checked but not required
- **Problem:** Trade can execute against H4 trend
- **Should be:** Both D1 AND H4 must align with direction

---

## Key Learnings

### 1. S/R Levels Alone Are Not Enough
- Finding a resistance level doesn't mean to SHORT
- Must have trend alignment (or extreme RSI >80)
- Price at S/R is just a possibility, not certainty

### 2. Trend Alignment is Critical
```
CORRECT ENTRY:
- LONG: RSI < 25 + D1 UP + H4 UP
- SHORT: RSI > 75 + D1 DOWN + H4 DOWN

WRONG ENTRY (this trade):
- LONG: RSI < 25 + D1 UP (but H4 DOWN) ← counter-trend
- SHORT: RSI > 75 + D1 UP (but H4 UP) ← counter-trend
```

### 3. Early Entry Gets Stopped, Reversal Happens Later
- We entered early at RSI 76.96
- Price pushed higher (SL hit at -10 pips)
- After our SL, price reversed DOWN (what we wanted)
- **Solution:** Re-entry after SL - wait for confirmation

---

## Technical Issues Identified

### Issue 1: RSI Override Threshold
```python
# CURRENT (too loose)
rsi_extreme_override = (rsi is not None and (rsi < 20 or rsi > 75))

# PROPOSED (proper)
rsi_extreme_override = (rsi is not None and (rsi < 15 or rsi > 85))
```

### Issue 2: S/R Distance Too Far
```python
# CURRENT (too loose)
max_distance_pips = 40

# PROPOSED (tighter)
max_distance_pips = 20
```

### Issue 3: H4 Trend Not Required
```python
# CURRENT (not required)
if signal == 'SHORT' and d1_trend != 'DOWN' and h4_trend != 'DOWN' and not rsi_extreme_override:

# PROPOSED (required - remove RSI override for trend)
if signal == 'SHORT' and (d1_trend != 'DOWN' or h4_trend != 'DOWN'):
    # Block the trade
```

### Issue 4: No Re-entry After SL
- After SL, market often reverses in intended direction
- Should allow re-entry after cooldown if conditions still met

---

## Recommended Fixes

### Priority 1: Fix Trend Filter Logic
1. Remove RSI >75 override
2. Use only RSI >80 for extreme override
3. Require BOTH D1 AND H4 to align with direction

### Priority 2: Tighten S/R Distance
1. Reduce max distance from 40 to 15-20 pips
2. Only accept levels within 15 pips of current price

### Priority 3: Add Re-entry After SL
1. After SL, allow re-entry if:
   - Same signal conditions still exist
   - Price moved in expected direction (for next signal)
   - Cooldown passed (4 hours)

---

## Performance Impact

### What Was Lost
- This trade: -10 pips
- Potential reversal after SL: ~20-30 pips (missed)

### Root Cause
- Entered against strong uptrend
- System allowed counter-trend trades due to loose filters

### Expected Outcome with Fixes
- Only trade with trend alignment
- Higher win rate (better signal quality)
- Fewer but better trades

---

## Next Steps

1. ✅ Document findings (this file)
2. ⏳ Deploy fixes to Railway
3. 🔄 Monitor for new signals with corrected logic

---

**Note:** Even with SL hit, the reversal did happen after - price dropped from 112.57 (SL) to 112.17 (TP level). This confirms the strategy works but entry timing was wrong. We need to enter AFTER confirmation, not before.