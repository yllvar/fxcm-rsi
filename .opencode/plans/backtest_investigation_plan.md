# Comprehensive Backtest Investigation Plan

**Date:** April 16, 2026
**Version:** v4.1 (Session Filter)
**Status:** PLAN - Ready for Implementation

---

## Executive Summary

**Problem:** Current live trading shows 25% win rate (1 TP, 3 SL) due to:
1. RSI neutral signals (40-60) being taken without filtering
2. DI trend direction not verified against actual DI values
3. Entry distance too wide (25 pips from levels)
4. No price action confirmation (bounce from level)

**Solution:** Run comprehensive backtest investigations to verify findings and optimize parameters.

---

## Part 1: Code Analysis - Where the Issues Are

### Issue 1: RSI Neutral Signals Being Taken

**Location:** `live_trading_production.py` lines 869-897

**Current Code:**
```python
# TREND MODE (PROVEN: +940 pips)
# Buy dips in uptrend, sell rallies in downtrend
if regime == 'TREND':
    if trend_direction == 'UP' and near_support:
        signal = 'LONG'
        entry_level = near_support
        level_type = 'S/R'
        logger.info(f"{instrument}: TREND mode - Buy dip at support {near_support:.5f}")
        
    elif trend_direction == 'DOWN' and near_resistance:
        signal = 'SHORT'
        entry_level = near_resistance
        level_type = 'S/R'
        logger.info(f"{instrument}: TREND mode - Sell rally at resistance {near_resistance:.5f}")

# RANGE MODE: Mean reversion (NO trend filter - proven to be too restrictive)
elif regime == 'RANGE':
    if rsi_value > RSI_OVERBOUGHT and near_resistance:
        signal = 'SHORT'
        entry_level = near_resistance
        level_type = 'S/R'
        logger.info(f"{instrument}: RANGE mode - SHORT at resistance (RSI={rsi_value:.1f})")
            
    elif rsi_value < RSI_OVERSOLD and near_support:
        signal = 'LONG'
        entry_level = near_support
        level_type = 'S/R'
        logger.info(f"{instrument}: RANGE mode - LONG at support (RSI={rsi_value:.1f})")
```

**Problem:**
- TREND mode takes signals WITHOUT checking RSI value
- RANGE mode only checks RSI > 70 or RSI < 30
- No filter for RSI 40-60 (neutral zone)

**Impact:**
- TREND mode signals with RSI 40-60 have low win rate (~25%)
- No momentum confirmation for TREND mode entries

**Fix Required:**
- Add RSI filter for TREND mode: Only take signals when RSI < 40 (for LONG) or RSI > 60 (for SHORT)
- Or require RSI extreme (< 30 or > 70) for all signals

---

### Issue 2: DI Trend Direction Not Verified

**Location:** `live_trading_production.py` lines 788-802

**Current Code:**
```python
plus_di = h4_previous['PLUS_DI'] if 'PLUS_DI' in h4_previous and not pd.isna(h4_previous['PLUS_DI']) else 0
minus_di = h4_previous['MINUS_DI'] if 'MINUS_DI' in h4_previous and not pd.isna(h4_previous['MINUS_DI']) else 0

# DEBUG: Log final DI values used
logger.info(f"{instrument}: [DI DEBUG] Final +DI={plus_di:.2f}, -DI={minus_di:.2f}")

# WARNING: Check if DI values are invalid (NaN or both 0)
if plus_di == 0 and minus_di == 0:
    logger.warning(f"{instrument}: [DI WARNING] Both DI values are 0 - trend direction unreliable!")
elif raw_plus_di is None or raw_minus_di is None:
    logger.warning(f"{instrument}: [DI WARNING] DI values not found in H4 data - check calculate_adx!")

# Determine trend direction from DI
trend_direction = 'UP' if plus_di > minus_di else 'DOWN'
logger.info(f"{instrument}: [DI DEBUG] Trend direction: {trend_direction} (+DI {'>' if plus_di > minus_di else '<='} -DI)")
```

**Problem:**
- DI values default to 0 if NaN (line 788-789)
- When both DI values are 0, trend_direction defaults to 'DOWN' (because 0 > 0 is False)
- No verification that DI values are valid before using them
- No minimum DI difference threshold (e.g., +DI must be > 5 points higher than -DI for UP trend)

**Impact:**
- False trend direction signals when DI values are invalid
- Trading against true trend direction

**Fix Required:**
- Add DI verification: Only use trend direction if both DI values are valid (not NaN, not 0)
- Add minimum DI difference: Only signal UP if +DI > -DI + 5 (or similar threshold)
- Skip signals when DI values are unreliable

---

### Issue 3: Entry Distance Too Wide

**Location:** `live_trading_production.py` line 123

**Current Code:**
```python
LEVEL_DISTANCE_PIPS = 25  # Max distance to level
```

**Problem:**
- 25 pips is too wide for JPY pairs
- Entries can be 16-25 pips away from actual support/resistance
- Price may not respect levels that far away

**Impact:**
- Lower probability of level holding
- Higher chance of SL being hit before TP

**Fix Required:**
- Test different distances: 5, 10, 15, 20, 25 pips
- Find optimal distance for each pair
- Consider different distances for TREND vs RANGE mode

---

### Issue 4: No Price Action Confirmation

**Location:** `live_trading_production.py` lines 869-897

**Current Code:**
```python
if regime == 'TREND':
    if trend_direction == 'UP' and near_support:
        signal = 'LONG'
        # No check for price bounce from support
```

**Problem:**
- No verification that price actually touched and bounced from level
- Entering on false breakouts or before level is tested

**Impact:**
- Lower win rate
- More false signals

**Fix Required:**
- Check if price touched level in last 3-5 bars
- Check if price bounced from level (closed above support for LONG)
- Only signal after bounce confirmation

---

## Part 2: Backtest Investigation Plan

### Phase 1: Backtest RSI Neutral vs Extreme

**Hypothesis:** RSI extreme signals (< 30 or > 70) have higher win rate than RSI neutral signals (40-60).

**Method:**
1. Backtest past 90 days of data
2. For each signal generated, record:
   - RSI value at entry
   - Signal outcome (TP/SL)
   - Pips gained/lost
3. Separate trades by RSI category:
   - RSI < 30 (oversold)
   - RSI 30-40 (near oversold)
   - RSI 40-60 (neutral)
   - RSI 60-70 (near overbought)
   - RSI > 70 (overbought)
4. Calculate for each category:
   - Win rate
   - Average pips per trade
   - Total pips
   - Number of trades

**Expected Outcome:**
- If RSI 40-60 has < 40% win rate → filter RSI neutral signals
- If RSI extreme has > 60% win rate → require RSI extreme for all signals

**Success Criteria:**
- Clear evidence of RSI impact on win rate
- Data-driven decision on RSI filtering

---

### Phase 2: Backtest DI vs Trend Direction

**Hypothesis:** DI values reveal true trend direction; system's trend direction may be wrong when DI values are invalid or close.

**Method:**
1. Backtest past 90 days of data
2. For each TREND mode signal, record:
   - +DI value
   - -DI value
   - System's trend direction (UP/DOWN)
   - Actual price movement after signal
   - Signal outcome (TP/SL)
3. Categorize by DI match:
   - **Match:** +DI > -DI and system says UP, or +DI < -DI and system says DOWN
   - **Mismatch:** +DI > -DI but system says DOWN, or +DI < -DI but system says UP
   - **Invalid:** Both DI values are 0 or NaN
4. Calculate for each category:
   - Win rate
   - Average pips per trade
   - Total pips

**Expected Outcome:**
- If DI mismatch causes losses → add DI verification
- If DI match improves win rate → require DI match for signals

**Success Criteria:**
- Clear evidence of DI impact on win rate
- Data-driven decision on DI verification

---

### Phase 3: Backtest Entry Distance

**Hypothesis:** Entries closer to support/resistance levels have higher win rate.

**Method:**
1. Backtest past 90 days of data
2. For each signal, record:
   - Distance from level (in pips)
   - Signal outcome (TP/SL)
   - Pips gained/lost
3. Separate trades by distance:
   - 0-5 pips from level
   - 5-10 pips from level
   - 10-15 pips from level
   - 15-20 pips from level
   - 20-25 pips from level
4. Calculate for each distance:
   - Win rate
   - Average pips per trade
   - Total pips
   - Number of trades

**Expected Outcome:**
- If closer entries have higher win rate → tighten LEVEL_DISTANCE_PIPS
- If distance doesn't matter → keep current setting

**Success Criteria:**
- Clear evidence of distance impact on win rate
- Optimal distance identified

---

### Phase 4: Backtest Price Action Confirmation

**Hypothesis:** Price bounce from level before entry improves win rate.

**Method:**
1. Backtest past 90 days of data
2. For each signal, check:
   - Did price touch level in last 3-5 bars?
   - Did price bounce from level (close above support for LONG)?
   - Signal outcome (TP/SL)
3. Categorize by price action:
   - **Bounce confirmed:** Price touched and bounced from level
   - **No bounce:** Price near level but no touch/bounce
   - **False breakout:** Price broke through level
4. Calculate for each category:
   - Win rate
   - Average pips per trade
   - Total pips

**Expected Outcome:**
- If bounce confirmation improves win rate → add price action filter
- If bounce doesn't matter → no change needed

**Success Criteria:**
- Clear evidence of price action impact on win rate
- Data-driven decision on price action filter

---

## Part 3: Implementation Plan

### Step 1: Create Backtest Scripts

**Files to create:**
1. `backtest_rsi_filter.py` - Phase 1 investigation
2. `backtest_di_verification.py` - Phase 2 investigation
3. `backtest_entry_distance.py` - Phase 3 investigation
4. `backtest_price_action.py` - Phase 4 investigation

**Timeline:** 1-2 days

---

### Step 2: Run Backtests

**Pairs to test:**
- EUR/JPY
- GBP/JPY
- AUD/JPY

**Time period:**
- Start: 2026-01-01
- End: 2026-04-16 (90 days)

**Timeline:** 1 day

---

### Step 3: Analyze Results

**Analysis tasks:**
1. Compare win rates across RSI categories
2. Compare win rates across DI match categories
3. Compare win rates across distance categories
4. Compare win rates across price action categories

**Output:**
- Summary report with recommendations
- Updated strategy parameters

**Timeline:** 1 day

---

### Step 4: Implement Fixes

**Based on backtest results:**
1. If RSI neutral has low win rate → add RSI filter
2. If DI mismatch causes losses → add DI verification
3. If closer entries have higher win rate → tighten distance
4. If bounce improves win rate → add price action filter

**Timeline:** 1-2 days

---

### Step 5: Deploy and Monitor

**Deployment:**
1. Update live_trading_production.py with fixes
2. Deploy to Railway
3. Monitor for 1-2 days
4. Compare with previous performance

**Timeline:** 2-3 days

---

## Part 4: Expected Outcomes

### If All Hypotheses Are Correct:

**Current Performance:**
- Win rate: 25% (1 TP, 3 SL)
- Total pips: -$45.10

**Expected Performance After Fixes:**
- Win rate: 60-70%
- Total pips: +200-500 pips (over 90 days)

**Key Improvements:**
1. RSI filter: +10-15% win rate
2. DI verification: +5-10% win rate
3. Tighter distance: +5-10% win rate
4. Price action: +5-10% win rate

---

### If Some Hypotheses Are Wrong:

**Fallback Plan:**
- If RSI filter doesn't help → remove it
- If DI verification doesn't help → investigate further
- If distance doesn't matter → keep current setting
- If price action doesn't help → no change

**Key Principle:**
- Only implement fixes that are proven by backtest
- Don't over-engineer
- Keep strategy simple

---

## Part 5: Risk Mitigation

### Risk 1: Backtest Overfitting

**Mitigation:**
- Use out-of-sample data for validation
- Don't optimize too many parameters
- Keep strategy simple

---

### Risk 2: Live Trading Different from Backtest

**Mitigation:**
- Start with small position size
- Monitor closely for first few days
- Be ready to revert changes

---

### Risk 3: Market Conditions Change

**Mitigation:**
- Re-run backtests monthly
- Monitor live performance
- Adjust parameters as needed

---

## Conclusion

**This investigation plan will:**
1. Identify root causes of low win rate
2. Provide data-driven solutions
3. Improve trading performance
4. Reduce risk of future losses

**Next Steps:**
1. Review and approve this plan
2. Create backtest scripts
3. Run investigations
4. Implement fixes
5. Deploy and monitor

**Timeline:** 5-7 days total

---

## References

- **SIGNAL_QUALITY_ANALYSIS.md** - Detailed analysis of today's trades
- **live_trading_production.py** - Current strategy implementation
- **AGENTS.md** - Strategy documentation
- **check_trade_history.py** - Trade history retrieval script
