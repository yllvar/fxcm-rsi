# Strategy Investigation — What Works and What Doesn't

**Date:** May 5, 2026  
**Data:** 16 years of H4 data (2010-2026) for EUR/JPY, GBP/JPY, AUD/JPY  
**Method:** Test each strategy assumption independently. No optimization. No overfitting.  
**Result:** See below.

---

## Assumption 1: Breakout at swing level → price continues +20 pips

**Test:** Enter at swing_high/swing_low. TP=20 pips in breakout direction. SL=25 pips against breakout direction. Does TP hit before SL within 24 hours?

| Pair | Short WR | Long WR | Verdict |
|------|----------|---------|---------|
| EUR/JPY | 0.2% | 0.2% | ❌ FAILS |
| GBP/JPY | 0.0% | 0.0% | ❌ FAILS |
| AUD/JPY | 0.2% | 0.4% | ❌ FAILS |

**Breakouts from swing levels have a 0.0-0.4% success rate.** Entering at a swing level and expecting continuation is a losing trade. Swing highs/lows are where price reverses, not where it accelerates.

**Impact:** The breakout component of the strategy contributes nothing.

---

## Assumption 2: Swing bounce → price reverses +20 pips

**Test:** Enter at swing_high/swing_low. TP=20 in reversal direction. SL=25 against reversal. Does TP hit before SL within 24 hours?

### Threshold: 5 pips from swing level

| Pair | Long WR | Short WR |
|------|---------|----------|
| EUR/JPY | 88.7% | 86.3% |
| GBP/JPY | 92.9% | 92.2% |
| AUD/JPY | 87.5% | 84.2% |

### Threshold: 15 pips from swing level

| Pair | Long WR | Short WR |
|------|---------|----------|
| EUR/JPY | 90.2% | 89.2% |
| GBP/JPY | 94.1% | 92.6% |
| AUD/JPY | 89.2% | 86.1% |

### Threshold: 35 pips from swing level

| Pair | Long WR | Short WR |
|------|---------|----------|
| EUR/JPY | 90.7% | 88.7% |
| GBP/JPY | 93.7% | 91.8% |
| AUD/JPY | 89.8% | 86.2% |

**Swing bounce at ANY threshold (5, 15, 35 pips) works with 84-94% WR.** The threshold doesn't significantly change the win rate. A wider threshold (35 pips) catches more trades without sacrificing accuracy.

**Impact:** The swing bounce (counter-trend / mean-reversion) is the ONLY component that works. This should be the core of the strategy.

---

## Assumption 3: RSI filter improves entry accuracy

**Test:** Swing bounce with RSI confirmation vs. without. RSI > 40 for LONG, RSI < 60 for SHORT.

| Pair | Direction | With RSI WR | Without RSI WR | Improvement |
|------|-----------|-------------|----------------|-------------|
| EUR/JPY | LONG | 94.7% | 86.9% | **+7.8%** |
| EUR/JPY | SHORT | 89.2% | 83.5% | **+5.8%** |
| GBP/JPY | LONG | 95.5% | 92.5% | **+3.1%** |
| GBP/JPY | SHORT | 92.0% | 85.3% | **+6.8%** |
| AUD/JPY | LONG | 93.7% | 84.2% | **+9.5%** |
| AUD/JPY | SHORT | 90.2% | 77.4% | **+12.9%** |

**RSI filter improves WR by +3 to +13%.** It's a meaningful filter. But it also reduces trade frequency (fewer setups pass the RSI check).

---

## Assumption 4: DI Filter improves breakout accuracy

**Test:** Breakout WITH DI alignment vs. WITHOUT.

| Pair | Direction | DI Match WR | DI Not WR | Difference |
|------|-----------|-------------|-----------|------------|
| EUR/JPY | LONG | 0.2% | 0.3% | -0.1% |
| EUR/JPY | SHORT | 0.1% | 0.3% | -0.2% |
| GBP/JPY | LONG | 0.0% | 0.1% | -0.1% |
| GBP/JPY | SHORT | 0.0% | 0.0% | 0.0% |
| AUD/JPY | LONG | 0.4% | 0.3% | +0.1% |
| AUD/JPY | SHORT | 0.2% | 0.4% | -0.2% |

**DI filter has no effect.** Breakout WR is ~0% regardless of DI alignment. The DI filter adds complexity without benefit.

---

## Signal Frequency

### How many valid setups per day? (35 pip threshold, no RSI filter)

| Pair | LONG signals/day | SHORT signals/day | Total |
|------|-----------------|------------------|-------|
| EUR/JPY | 2.2 | 2.5 | 4.7 |
| GBP/JPY | 1.8 | 2.1 | 3.9 |
| AUD/JPY | 2.5 | 2.9 | 5.4 |
| **Combined** | **6.5** | **7.5** | **~14/day** |

With a position limit of 3 simultaneous, the system averages ~5 trades per day across all pairs.

### How often does each threshold fire? (single pair)

| Threshold | Signals per day | Time between signals |
|-----------|---------------|---------------------|
| 5 pips | 0.3-0.5 | 50-94 hours |
| 15 pips | 0.8-1.4 | 17-30 hours |
| 35 pips | 1.8-2.9 | 8-13 hours |

---

## Summary

| Component | Works? | WR | Notes |
|-----------|--------|-----|-------|
| **Swing bounce (mean-reversion)** | ✅ YES | 84-94% | Core strategy — keep |
| **RSI filter** | ✅ YES | +3-13% | Helpful — keep |
| **Breakout** | ❌ NO | 0.0-0.4% | Useless — remove |
| **DI filter** | ❌ NO | 0% difference | Useless — remove |

**The current strategy's only real edge is swing bounce (counter-trend and mean-reversion at swing levels) with TP=20, SL=25, and optional RSI filtering.** The breakout and DI components add nothing.

---

## Files Referenced

- `investigate_assumptions.py` — Script used for this analysis (16 years, 3 pairs, 4 assumptions)
- `live_trading_production.py` — Current live trading code
- `data/` — Historical CSV data
