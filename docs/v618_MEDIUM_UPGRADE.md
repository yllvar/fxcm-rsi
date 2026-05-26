# v6.18 — Medium Upgrade (Grid-Optimized Parameters)

**Date:** May 27, 2026

## What Changed

| Pair | Before (v6.17) | After (v6.18) |
|------|----------------|----------------|
| EUR/JPY | conf=1.5p, buf=-1.0p | conf=**5.0p**, buf=**-3.0p** |
| GBP/JPY | conf=1.5p, buf=-1.0p | conf=**5.0p**, buf=**-3.0p** |
| AUD/JPY | conf=5.0p, buf=+3.0p | conf=**7.0p**, buf=**-3.0p** |
| USD/JPY | conf=7.0p, buf=-1.0p | conf=7.0p, buf=**-3.0p** |
| VERSION | 6.17 | **6.18** |

## Rationale

Systematic backtest optimization over 4 years of H1 data (2019–2026):

1. **Grid search** tested all combinations of conf∈{1.5,3,5,7,10} × buf∈{-3,-1,0,+3} per pair, cached across parameter sweeps (3yr window)
2. **Portfolio comparison** ranked Medium Upgrade #1 of 5 configs on risk-adjusted returns: 67.0% WR, 2.03 PF, 2.3% max DD, Calmar=29.05
3. **Walk-forward validation** across 8 rolling windows (1yr IS / 6mo OOS, 2021–2025):
   - 97% parameter stability (31/32 pair-windows)
   - OOS WR **exceeds** IS WR in most windows (anti-overfitting)
   - Every window's OOS WR > 50%

## Key Changes

### Buffer Reversal (AUD/JPY)
AUD/JPY changed from **buf=+3.0p** to **buf=-3.0p** — the single most impactful change. Positive buffer (entry above swing for shorts / below for longs) was locking in poor entries. The grid search showed negative buffer dominating across all pairs: -3.0p consistently beat 0p and +3.0p.

### Higher Breakout Confirmation
EUR/JPY and GBP/JPY both raised from 1.5p to 5.0p. This filters out marginal breakouts that fail to sustain — the grid showed these two pairs behave similarly (both are high-volatility JPY crosses) and share an optimal conf=5.0p.

## Performance Summary (Portfolio Backtest, 4yr)

| Metric | v6.17 Current | Medium Upgrade | Improvement |
|--------|:------------:|:--------------:|:-----------:|
| Win Rate | 59.4% | **67.0%** | +7.6pp |
| Profit Factor | 1.46 | **2.03** | +0.57 |
| Max DD | 3.6% | **2.3%** | -1.3pp |
| Sharpe | 1.27 | **1.71** | +0.44 |
| Calmar | 16.89 | **29.05** | +12.16 |
| Total Trades | 566 | **658** | +92 |

## Files Modified

- `live_trading_production.py`: PAIRS_CONFIG values + VERSION
- `docs/COMPLETE_STRATEGY_DOCUMENTATION.md`: Updated parameter docs
- `backtest/` (new): Full backtest framework (engine, optimization, visualization, analysis)

## Tests

- Walk-forward: 97% stable across 32 pair-windows
- Grid search: All optimal parameters validated on independent 2-year window
- Portfolio ranking: 5 configs compared, Medium Upgrade #1 on risk-adjusted returns
