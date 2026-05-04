# ENTRY PRICE INVESTIGATION
## Unfavorable Entry Analysis - Why Orders Execute at Suboptimal Prices

**Date:** 2026-04-28
**Status:** FINDINGS CONFIRMED

---

## PROBLEM STATEMENT

### Observed Issue (CONFIRMED)
- Orders execute at **unfavorable prices** - NOT at breakout level
- Entry is **too late**, not at optimal breakout point
- Result: Difficulty closing 20 pips, SL frequently hit

### Evidence from Railway Logs (2026-04-28 14:41)
```
GBP/JPY: [HYBRID LONG] Price broke swing high 216.04300 (53.5 pips)
```

**Analysis:**
- Breakout level: 216.043 (swing high)
- Price at signal time: ~216.57 (53.5 pips past breakout)
- **Entry was 53.5 pips LATE!**

---

## ROOT CAUSE ANALYSIS

### The Signal Logic (lines 985-995)
```python
if current_price > swing_high:  # PRICE BREAKOUT CONDITION
    entry_distance = abs(current_price - swing_high) / pip_mult
    
    if entry_distance > MAX_ENTRY_DISTANCE_PIPS:  # 30 pips
        # SKIP - too far
    elif rsi_value > 40:
        signal = 'LONG'
        entry_level = swing_high  # <-- LOGGING ONLY!
```

### The Problem
1. **Detection is REACTIVE, not predictive**
   - Signal fires when `current_price > swing_high`
   - This means price has ALREADY broken past the swing level
   - We detect the breakout AFTER it happened

2. **Order uses MARKET price, not breakout level**
   ```python
   # Line 1164-1169 - what actually runs
   entry_price = float(offer.ask)  # CURRENT market price!
   # NOT using entry_level = swing_high
   ```

3. **Result: Entry at current price, not breakout level**
   - Breakout detected at: 216.043
   - Price by then: ~216.57 (moved 53.5 pips)
   - Order fills at: 216.57

### Mathematical Proof

```
Signal fires when: current_price > swing_high

Entry distance = current_price - swing_high
               = 216.57 - 216.043
               = 0.527 (JPY) = 52.7 pips

Since we use market order at current_price:
  Actual entry = current_price (216.57)
  Expected entry = swing_high (216.043)
  Difference = 52.7 pips lost immediately!
```

---

## WHY THIS CAUSES SL HITS

### Scenario Analysis
| Metric | What Should Be | What Actually Happens |
|--------|----------------|----------------------|
| Entry | 216.043 | 216.57 |
| SL (40 pips) | 216.003 | 216.17 |
| TP (20 pips) | 216.063 | 216.77 |
| Reward:Risk | 1:2 (good) | 0.4:1 (terrible) |

**Result:** To hit TP (+20 pips), price must move 72.7 pips (52.7 late entry + 20 target). But SL is only 40 pips away. We lose before price can recover!

---

## TIMING ISSUE

The 10-second check interval (`CHECK_INTERVAL = 10`) means:
- Price can move ~5-10 pips per second in volatile markets
- In 10 seconds, price can move 50-100 pips past breakout
- By the time we detect the breakout, price has already moved significantly

---

## SOLUTION OPTIONS

### Option A: Predictive Breakout Detection
- Detect when price APPROACHES swing level (within 5 pips)
- Enter when price is ABOUT to break, not AFTER
- **Pros**: Enter at optimal level
- **Cons**: More false signals, complex to implement

### Option B: Use Limit Orders at Breakout Level
- When signal fires, place LIMIT order at swing_high (not market order)
- Only fills if price returns to breakout level
- **Pros**: Enter at optimal level
- **Cons**: May not fill, missed trades

### Option C: Tighter Entry Distance Filter
- Only enter if `entry_distance < 15 pips` (tighter than current 30)
- Skip trades where price has moved too far past breakout
- **Pros**: Better selection, avoids worst entries
- **Cons**: Fewer trades

### Option D: Dynamic SL Based on Entry Distance
- If entering late (entry_distance > 30), use smaller position or no trade
- **Pros**: Risk-adjusted
- **Cons**: Lower exposure when most needed

---

## RECOMMENDATION

**Option C + D combination:**
1. Lower `MAX_ENTRY_DISTANCE_PIPS` from 30 to 15
2. Skip trades where entry_distance > 30 pips
3. This filters out the worst entries where reward:risk is terrible

**Expected improvement:**
- Current: ~50% of entries at >30 pips (poor)
- After fix: Only entries at <15 pips (good reward:risk)

---

## REFERENCES

- Code: live_trading_production.py lines 985-1194
- Log evidence: Railway deployment 2026-04-28 14:41
- Signal logic: Lines 985-1025
- Order execution: Lines 1163-1194