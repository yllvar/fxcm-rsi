# Compounding Logic Investigation

## Date: April 14, 2026

## Objective
Test whether streak-based position sizing (compounding) improves returns over fixed lot sizing.

---

## Investigation Summary

### Initial Misunderstanding
The original compounding test had **inverted logic**:
- `LOSS_MULTIPLIER = 1.2` was **increasing** lot after losses (WRONG)
- This caused lot to hit max cap (150K) and stay there
- Result: Baseline outperformed by 58.6%

### Correct Compounding Logic
**Core concept:** Increase exposure after wins, decrease after losses

| Condition | Action | Formula |
|-----------|--------|---------|
| WIN streak | Increase lot | `prev_lot × 1.5` |
| LOSS streak | Decrease lot | `prev_lot ÷ 1.5` |
| Reset | After 2 opposite trades | Return to `BASE_LOT` |

**Parameters:**
```
WIN_MULTIPLIER = 1.5    # Grow by 1.5x each consecutive win
LOSS_DIVISOR = 1.5      # Shrink by 67% each consecutive loss
WIN_CAP = 3             # Max multiplier: 1.5³ = 3.375x (cap at 3)
MIN_LOT = 50,000       # Minimum lot after losses
MAX_LOT = 150,000      # Maximum lot cap
BASE_LOT = 100,000     # Starting/base lot
STREAK_RESET = 2       # Reset after 2 opposite results
```

**Lot progression examples:**
```
Start: 100K
After 1 WIN:  100K × 1.5 = 150K
After 2 WIN:  150K × 1.5 = 225K → cap at 150K

After 1 LOSS: 100K ÷ 1.5 = 67K → round to 70K
After 2 LOSS: 70K ÷ 1.5 = 47K → cap at 50K minimum
```

---

## Test Results

### With Dynamic SL (ATR × 1.5)
| Metric | Baseline | Compounding |
|--------|----------|-------------|
| Return | +73.4% | +58.9% |
| Win Rate | 41.3% | 60.3% |
| Max DD | 19.3% | 17.8% |

**Problem:** Dynamic SL widened stop loss (15-50 pips vs fixed 10), reducing total pips captured.

### With Fixed SL (10 pips) ✅ CORRECT TEST
| Metric | Baseline | Compounding |
|--------|----------|-------------|
| Return | +73.4% | +82.5% |
| Win Rate | 41.3% | 41.3% |
| Max DD | 19.3% | 19.9% |
| End Balance | $52,020 | $54,824 |

**Winner:** Compounding by +9.1%

### Per-Pair Breakdown (Fixed SL)

| Pair | Baseline | Compounding | Improvement |
|------|----------|-------------|-------------|
| EUR/JPY | +23.8% | +24.8% | +1.0% |
| GBP/JPY | +22.7% | +23.3% | +0.6% |
| AUD/JPY | +20.8% | +22.6% | +1.8% |
| USD/CHF | +6.2% | +11.9% | **+5.7%** |
| **TOTAL** | +73.4% | +82.5% | **+9.1%** |

---

## Key Findings

1. **Win rate unchanged** (41.3% both) — compounding doesn't affect trade outcomes, only position sizing
2. **Higher returns** with same win rate — compounding grows wins more than losses
3. **Biggest gain in USD/CHF** (+5.7%) — likely due to lower pip value per trade
4. **Dynamic SL hurts** — wider stops reduce total pip capture
5. **Drawdown slightly higher** (+0.6%) but acceptable

---

## Concerns & Gaps Identified

### 1. Test vs Live Equity Mismatch
- Backtest uses starting balance: $49,000
- Current live balance: ~$49,000
- Should verify compounding scales correctly at different balance levels

### 2. Same Starting Balance Assumption
- Both baseline and compounding start at $49,000
- In live trading, compounding would have accumulated differently
- Need to test with actual equity progression

### 3. Lot Rounding Effect
- `round(lot / 10000) * 10000` may introduce small discrepancies
- Need to verify lot sizes match expected progression

### 4. Per-Pair vs Combined Analysis
- Individual pairs show consistent improvement
- Need to verify combined portfolio effect

### 5. Risk Management
- With compounding, consecutive wins could expose larger capital
- Need to verify max exposure is acceptable

---

## Test Planning

### Phase 1: Verify Logic ✅ COMPLETED
- [x] Fixed inverted compounding logic
- [x] Verified win rate stays same (41.3%)
- [x] Verified returns improve (+9.1%)

### Phase 2: Validate Lot Progression
- [ ] Add detailed lot tracking per trade
- [ ] Verify lot reaches expected values at win/loss streaks
- [ ] Check minimum (50K) and maximum (150K) caps work

### Phase 3: Live Simulation
- [ ] Run backtest using actual equity progression
- [ ] Compare with forward testing on demo account
- [ ] Monitor live trades for 24-48 hours

### Phase 4: Production Deployment
- [ ] Implement in `live_trading_production.py`
- [ ] Add lot size logging
- [ ] Deploy to Railway
- [ ] Monitor performance

---

## Recommended Next Steps

1. **Add detailed lot tracking** to verify compounding logic in live trading
2. **Run extended backtest** (Jan 2024 - Mar 2026) for more confidence
3. **Test with variable lot sizes** (50K, 70K, 100K, 120K, 150K)
4. **Monitor live** for 24 hours before committing to production
5. **Consider hybrid approach:** Fixed lot for Level Hunter pairs, compounding for USD/CHF

---

## Files

- `test_compounding.py` — Backtest script with compounding logic
- `backtest_compounding.json` — Full test results

---

## Conclusion

**Compounding with fixed SL shows +9.1% improvement over baseline.**

With same win rate (41.3%), the improvement comes from:
- Larger wins during winning streaks
- Smaller losses during losing streaks
- Net effect: +9.1% additional return

**Recommendation:** Proceed with Phase 2 validation, then deploy to production.
