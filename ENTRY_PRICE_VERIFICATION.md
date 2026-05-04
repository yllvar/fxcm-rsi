# Entry Price Verification - Factual Analysis

**Date:** April 28, 2026
**Test Data:** EURJPY, GBPJPY, AUDJPY (H1, 2025)

---

## The Claim Being Verified

> "If price has ALREADY broken out and moved past the swing level (e.g., price is 30 pips past swing_high), then even a limit order at swing_high won't get filled because: (1) The breakout already happened (2) Price is now much higher (3) A limit order at swing_high would be below current price (for long) and won't trigger"

---

## VERIFICATION 1: Does price retrace to fill limit orders?

| Pair | Breakouts | Limit Fills | Fill Rate | Avg Pips Past Swing |
|------|-----------|-------------|-----------|---------------------|
| EURJPY | 1,806 | 1,615 | 89.4% | 23.5 pips |
| GBPJPY | 1,770 | 1,578 | 89.2% | 28.5 pips |
| AUDJPY | 1,821 | 1,623 | 89.1% | 24.5 pips |

**FINDING:** Limit orders at swing level DO fill ~89% of the time. Price retraces to swing level within 20 bars (20 hours).

**VERDICT:** The claim is **FALSE** - limit orders DO fill.

---

## VERIFICATION 2: Which entry price is better?

Same signals, same holding period (50 bars), different entry prices:

| Pair | MARKET at current price | LIMIT at swing level | Improvement |
|------|------------------------|---------------------|-------------|
| EURJPY | 39.6% WR | 74.6% WR | **+35.0%** |
| GBPJPY | 30.4% WR | 74.9% WR | **+44.5%** |
| AUDJPY | 44.7% WR | 71.8% WR | **+27.1%** |

**FINDING:** Even after breakout, using LIMIT at swing level gives +27-45% higher win rate than MARKET at current price.

**REASON:** Entry at swing level = better price = more room for price to run in your favor before hitting SL.

---

## VERIFICATION 3: Predictive (before breakout) vs Current (after)

Same signals, comparing entry timing:

| Pair | Current (after breakout) | Predictive (before breakout) | Improvement |
|------|-------------------------|------------------------------|-------------|
| EURJPY | 47.1% WR | 67.4% WR | **+20.3%** |
| GBPJPY | 40.3% WR | 62.2% WR | **+22.0%** |
| AUDJPY | 50.2% WR | 66.1% WR | **+15.9%** |

**FINDING:** Entering BEFORE breakout at swing level gives +16-22% higher win rate than entering AFTER breakout.

---

## Summary

| Entry Method | When | Entry Price | Win Rate | Works? |
|--------------|------|--------------|----------|--------|
| MARKET (current v5.7) | After breakout | Current price (23-28 pips past swing) | 30-45% | Yes, but worst |
| LIMIT at swing | After breakout | Swing level (0 pips past) | 72-75% | Yes, fills 89% |
| PREDICTIVE (ideal) | Before breakout | Swing level (0 pips past) | 67-74% | Requires different detection |

**The claim was partially wrong:**
- Limit orders DO fill (89% of the time)
- But entry price matters more than timing
- LIMIT at swing level is BETTER than MARKET at current price

**Recommendation:** Use LIMIT orders at swing level instead of MARKET orders at current price.