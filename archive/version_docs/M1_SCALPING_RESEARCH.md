# M1 Scalping Strategy - Research Documentation

## Date: April 9, 2026

## Objective
Test whether M1 scalping can outperform the current H4 RSI strategy through higher trade frequency and better win rates.

---

## Test Configuration

- **Data**: M1 (1-minute) historical data
- **Period**: 2024-2026 (2.5 years)
- **Pairs**: EURJPY, GBPJPY, AUDJPY, USDCAD, USDCHF
- **Entry Signal**: RSI extreme crosses
- **Exit**: Fixed TP/SL at specified bars

---

## Results Summary

| Config | Trades (2.5yr) | Win Rate | Avg Pips | Trades/Month | Monthly Pips |
|--------|-----------------|----------|----------|--------------|--------------|
| RSI 25/75 + 5/5 @ H1 | 16,720 | 64.7% | 1.47 | 557 | **820** |
| RSI 25/75 + 3/3 @ M30 | 17,297 | 66.9% | 1.01 | 577 | 584 |
| RSI 25/75 + 10/10 @ H1 | 10,896 | 56.8% | 1.35 | 363 | 491 |
| RSI 20/80 + 5/5 @ H1 | 9,289 | 65.5% | 1.55 | 310 | 478 |
| RSI 15/85 + 5/5 @ H1 | 4,434 | 67.3% | 1.73 | 148 | 255 |
| RSI 10/90 + 5/5 @ H1 | 1,701 | 68.8% | 1.88 | 57 | 106 |

---

## Key Findings

### 1. Best Config: RSI 25/75 + 5/5 TP/SL
- **820 pips/month** potential
- High trade volume (557/month)
- 64.7% win rate

### 2. Trade-off: Win Rate vs Volume
- Tighter RSI (10/90) = 68.8% WR but only 57 trades/month
- Looser RSI (25/75) = 64.7% WR but 557 trades/month
- **More trades = more pips** despite lower WR

### 3. Symmetric TP/SL Works Best
- 5/5 outperforms 10/10 despite same ratio
- 3/3 has highest WR (66.9%) but lowest avg pips

### 4. Scalping vs H4 Production

| Metric | H4 Production | M1 Scalping (5/5) |
|--------|---------------|-------------------|
| Trades/month | ~33 | ~557 |
| Win rate | 47% | 65% |
| Avg pips/trade | +8.95 | +1.47 |
| Monthly pips | ~100 | ~820 |

**M1 shows 8x more monthly pips potential**

---

## Risks & Challenges

### 1. Execution Costs
- 557 trades/month × 5 pairs = ~2,785 trades total
- Spread costs compound quickly
- Requires low-latency execution

### 2. Spread Sensitivity
- 5 pip stop is tight
- Only works on pairs with <3 pip spread

### 3. Mental Load
- Requires constant monitoring
- Decision fatigue from high trade volume

### 4. Slippage
- At M1, slippage can easily eat 1-2 pips
- Real-world performance may be 30-50% lower than backtest

---

## Recommendations

### For Live Trading (Current H4 System)
- **Keep existing RSI 25/75 + D1 trend + 30/10 TP/SL**
- Working well, proven stability

### For Scalping (Experimental)
- Best candidate: RSI 15/85 + 5/5 (148 trades/mo, 67% WR)
- Lower risk than 25/75 (fewer trades)
- Needs dedicated infrastructure

### Not Recommended
- RSI 25/75 + 5/5 despite highest pips - too many trades
- 3/3 scalping - good WR but low avg pips

---

## Next Steps

1. ✅ Test script created: `scalping_test.py`
2. ⏳ Test with live trading pairs (EURJPY, GBPJPY, AUDJPY, USDCAD, USDCHF)
3. ⏳ Test different exit timeframes (M15 vs M30 vs H1)
4. ⏳ Add D1 trend filter to scalping (may improve WR)
5. ⏳ Simulate realistic execution (spread + slippage)

---

## Live Trading Pairs Test Results (April 9, 2026)

Tested with: EURJPY, GBPJPY, AUDJPY, USDCHF (USDCAD M1 data unavailable)

| Config | Trades | WR% | Avg Pips | TPM | Monthly Pips |
|--------|--------|-----|----------|-----|--------------|
| **RSI 25/75 5/5** | 13,811 | 66.5% | 1.65 | 460 | **761** |
| RSI 25/75 3/3 | 14,168 | 68.7% | 1.12 | 472 | 530 |
| RSI 25/75 10/10 | 9,695 | 57.4% | 1.48 | 323 | 477 |
| RSI 20/80 5/5 | 7,645 | 67.1% | 1.71 | 255 | 436 |
| RSI 15/85 5/5 | 3,628 | 69.3% | 1.93 | 121 | 234 |
| RSI 10/90 5/5 | 1,386 | 70.6% | 2.06 | 46 | 95 |

### Key Finding
Using actual live trading pairs gives **higher WR and avg pips** than random pair selection.

---

## Additional Tests (April 9, 2026)

### Exit Timeframe Comparison (RSI 25/75 + 5/5)

| Exit | WR% | Avg Pips | TPM | Monthly Pips |
|------|-----|----------|-----|--------------|
| M15 (15 bars) | 57.4% | 0.74 | 304 | 224 |
| M30 (30 bars) | 61.7% | 1.17 | 397 | 464 |
| **H1 (60 bars)** | **66.5%** | **1.65** | **460** | **761** |

**Conclusion**: Longer exit = higher win rate and more pips

### D1 Trend Filter Impact (RSI 25/75 + 5/5 @ H1)

| Filter | Trades | WR% | Avg Pips | TPM | Monthly Pips |
|--------|--------|-----|----------|-----|--------------|
| No filter | 13,811 | 66.5% | 1.65 | 460 | 761 |
| With D1 | 6,433 | 69.2% | 1.92 | 214 | 411 |

**Conclusion**: D1 filter improves quality but halves trade count

### DXY Filter Impact (RSI 25/75 + 5/5 @ H1)

| Filter | Trades | WR% | Avg Pips | TPM | Monthly Pips |
|--------|--------|-----|----------|-----|--------------|
| No filter | 13,811 | 66.5% | 1.65 | 460 | 761 |
| With DXY | 6,816 | 67.3% | 1.73 | 227 | 392 |

**Conclusion**: DXY filter similar to D1 - improves quality but halves volume

---

## Realistic Execution Analysis (CRITICAL)

### Spread Impact Model

| Spread | Est WR% | Avg Pips | Monthly Pips | Viability |
|--------|---------|----------|--------------|-----------|
| 0.0 pip | 66.5% | +1.65 | 759 | ✅ VIABLE |
| 0.5 pip | 64.5% | +0.95 | 437 | ✅ VIABLE |
| 1.0 pip | 62.5% | +0.25 | 115 | ✅ VIABLE |
| 1.5 pip | 60.5% | -0.45 | -207 | ❌ NOT VIABLE |
| 2.0 pip | 58.5% | -1.15 | -529 | ❌ NOT VIABLE |

### Pair-Specific Analysis

| Pair | Spread | Monthly Pips | Verdict |
|------|--------|--------------|---------|
| USDCHF | 1.5 pip | ~200 | ⚠️ Marginal |
| EURJPY | 2.0 pip | ~0 | ❌ Not viable |
| GBPJPY | 2.5 pip | -200 | ❌ Not viable |
| AUDJPY | 2.5 pip | -200 | ❌ Not viable |

### Key Insight

**Scalping is NOT viable with typical retail spreads (2+ pips)**
- Backtest: 761 pips/month (theoretical)
- Realistic: -100 to +200 pips/month
- Spread eats all profit and more

**Only viable if**:
1. Access to institutional spreads (<1 pip)
2. Or use larger TP/SL (10/10 instead of 5/5) to absorb spread cost
3. Or use longer timeframe (scalping on M15/M30 not M1)

---

## Larger TP/SL Test (10/10 vs 5/5) - April 9, 2026

### Backtest Results

| Config | Trades | WR% | Avg Pips | Monthly Pips |
|--------|--------|-----|----------|--------------|
| 5/5 | 13,811 | 66.5% | 1.65 | 761 |
| 10/10 | 9,695 | 57.4% | 1.48 | 477 |
| 15/10 | 8,022 | 42.6% | 0.64 | 172 |

### Spread Impact Comparison (Realistic)

| Pair | Spread | 5/5 Pips/Mo | 10/10 Pips/Mo |
|------|--------|-------------|---------------|
| USDCHF | 1.5 pip | -207 | -394 |
| EURJPY | 2.0 pip | -529 | -685 |
| GBPJPY | 2.5 pip | -851 | -975 |
| AUDJPY | 2.5 pip | -851 | -975 |

### Conclusion

**Neither 5/5 nor 10/10 scalping is viable with typical retail spreads**

Both configs lose money with 2+ pip spreads. The larger TP/SL (10/10) actually performs WORSE because:
- Lower win rate (57% vs 66%)
- Wider TP target is harder to achieve with spread
- Still loses both ways due to spread cost

**Only <1 pip spread would make scalping viable** - which requires institutional execution.

---

## Files

- `scalping_test.py` - Main test script
- `results/scalping_comparison_20260409.json` - Raw results
- `logs/scalping_test.log` - Test logs

---

*This is experimental research. Not financial advice.*