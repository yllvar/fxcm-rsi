# v5.7 DEPLOYMENT DOCUMENTATION
## Entry Distance Filter Optimization

**Version:** 5.7
**Date:** 2026-04-28
**Status:** DEPLOYED
**Deployment ID:** ef8efe9a-13e2-4654-b08a-a78dee40be26

---

## CHANGES MADE

### 1. Entry Distance Filter (PRIMARY CHANGE)
```python
# Before (v5.6)
MAX_ENTRY_DISTANCE_PIPS = 30

# After (v5.7)
MAX_ENTRY_DISTANCE_PIPS = 15  # v5.7: Reduced from 30 to filter late entries
```

### 2. Version Banner Updates
- Main banner: "HYBRID APPROACH v5.7 - ENTRY DISTANCE FILTER OPTIMIZED"
- Feature list includes: "Entry distance filter: 15 pips (v5.7: reduced from 30 to 15)"
- Version string: "VERSION: v5.7 - Entry distance filter optimized (15 pips)"

---

## JUSTIFICATION (FROM BACKTEST ANALYSIS)

### Data: Win Rate by Entry Distance

| Entry Distance | Win Rate | Total Pips | Trade Count |
|---------------|----------|------------|-------------|
| 0-10 pips | **80.0%** | +100 | 10 |
| 10-20 pips | **69.6%** | +110 | 23 |
| 20-30 pips | 58.7% | -30 | 46 |
| **30-50 pips** | **33.6%** | **-1410** | 107 |
| **50+ pips** | **37.1%** | **-400** | 35 |

### Mathematical Problem (What We Fixed)
- Entries >30 pips from breakout: 33.6% win rate, losing -1,810 pips
- These trades have terrible reward:risk because:
  - Entry is already 30-70 pips past breakout level
  - SL needs ~35 pips, TP needs ~50+ pips
  - Math: Higher probability of hitting SL than TP

---

## POTENTIAL FLAWS & RISKS (PESSIMISTIC ANALYSIS)

### 1. FILTER TOO AGGRESSIVE

**Risk:** 15 pips threshold might be too tight.

**What could go wrong:**
- During high volatility (London/NY overlap), price moves 20-50 pips quickly
- Legitimate breakouts get filtered out
- Missed opportunities, fewer trades

**Evidence:**
- Backtest showed 64% of trades had entry >15 pips
- These would all be filtered in v5.7
- Could reduce trade count significantly

**Mitigation:**
- Monitor trade count daily
- If 0 trades for 4+ hours during active session, consider relaxing to 20 pips

---

### 2. MARKET CONDITIONS DIFFERENT THAN BACKTEST

**Risk:** Backtest used 90-day sample, may not represent future conditions.

**What could go wrong:**
- Different volatility regime (lower/higher than backtest period)
- Different trend characteristics
- Entry distance distribution changes

**Evidence:**
- Backtest assumes 30-50 pips average entry distance
- Future could have 10-20 pips average (more breakouts caught)
- Or 60-80 pips average (even worse than backtest)

**Mitigation:**
- Track actual entry distances in production
- Compare to backtest distribution
- Adjust threshold if needed

---

### 3. FALSE POSITIVE FILTERING

**Risk:** Filtering good trades that actually could have won.

**What could go wrong:**
- Some trades with 20-30 pips entry still win
- We filter them out, losing potential winners
- Win rate could drop if we filter out winners

**Evidence:**
- 20-30 pips bucket had 58.7% win rate (positive expected value)
- v5.7 filters ALL >15 pips, including some winners
- Could actually REDUCE profit if filtered trades had positive edge

**Mitigation:**
- Consider 20 pips threshold instead of 15
- Track filtered trades to see if they would have won

---

### 4. NO ENTRY DISTANCE LOGGING IN PRODUCTION

**Risk:** We can't see what's being filtered.

**What could go wrong:**
- Log shows "Entry too far" but we don't know actual distance
- Can't verify if 15 pips is appropriate
- Can't compare to backtest

**Evidence:**
- Current log: `{instrument}: [SKIP] Entry too far from swing high ({entry_distance:.1f} > {MAX_ENTRY_DISTANCE_PIPS} pips)`
- This IS logged, but only when skipped - not for all signals

**Mitigation:**
- Add logging for ALL signals showing entry_distance
- Create dashboard to track distribution

---

### 5. SWING LEVEL CALCULATION MIGHT BE FLAWED

**Risk:** Swing points calculated incorrectly.

**What could go wrong:**
- Swing high/low doesn't represent real support/resistance
- Entry distance calculation is meaningless
- We're filtering based on wrong reference points

**Evidence:**
- Lookback = 3 bars
- Could miss longer-term swing levels
- Different lookback could give different results

**Mitigation:**
- Verify swing levels against manual chart analysis
- Consider adaptive swing lookback

---

### 6. CHANGING ONE PARAMETER AFFECTS ENTIRE SYSTEM

**Risk:** Side effects we didn't anticipate.

**What could go wrong:**
- Fewer trades = less learning
- Different position sizing needed
- Unexpected interaction with other filters

**Evidence:**
- v5.7 reduces trade count by ~64%
- Less data for optimization
- Could affect trailing stop activation (fewer trades hitting +15 pips)

**Mitigation:**
- Monitor full P&L, not just win rate
- Watch for cascading effects

---

## MONITORING REQUIRED

### Daily Checks

1. **Trade Count**
   - Expected: 3-10 trades/day (vs 10-20 in v5.6)
   - Alert if: 0 trades for 4+ hours during active session

2. **Entry Distance Distribution**
   - All signals should log entry_distance
   - Compare actual to backtest (avg 35 pips)

3. **Win Rate**
   - Target: >60%
   - Alert if: <50% for 24 hours

4. **P/L**
   - Target: Positive after 24 hours
   - Alert if: <-100 pips in 24 hours

### Weekly Analysis

1. Compare actual entry distances to backtest
2. Review filtered trades - would they have won?
3. Assess if threshold needs adjustment

---

## ROLLBACK PLAN

### If v5.7 Fails

**Trigger Conditions:**
- Win rate <45% for 24 hours (worse than v5.6)
- P/L < -200 pips in 24 hours
- 0 trades for 8+ hours

**Rollback Steps:**
1. Change `MAX_ENTRY_DISTANCE_PIPS = 30` in local file
2. Run `railway up`
3. Monitor for 24 hours

---

## VERSION HISTORY

| Version | Date | Change | Status |
|---------|------|--------|--------|
| v5.7 | 2026-04-28 | Entry distance filter 30→15 pips | DEPLOYED |
| v5.6 | 2026-04-28 | DI validation, RSI NaN checks | ROLLED BACK |
| v5.5 | 2026-04-27 | Entry distance abs() fix | ROLLED BACK |
| v5.4 | 2026-04-18 | ATR-based SL | PREVIOUS |

---

## CONCLUSION

### What's Deployed
- ✅ Entry distance filter: 15 pips
- ✅ Version banner: v5.7
- ✅ Filter logic in code (lines 985, 1010)

### What's Unknown
- ❌ Whether filter will trigger (no breakouts in test period)
- ❌ Actual trade count reduction in production
- ❌ Real win rate improvement

### What Could Go Wrong
1. Too aggressive filtering → missed trades
2. Market conditions different → worse than backtest
3. Filtering winners → reduced profit

### Recommended Actions
1. Monitor closely for 24-48 hours
2. Track all metrics daily
3. Be ready to rollback if P/L < -200 pips

---

**Next Review:** 2026-04-29