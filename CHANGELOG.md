# Changelog

All notable changes to the live trading system will be documented in this file.

## [2.3.0] - 2026-04-09

### Changed - CRITICAL
- **RSI Thresholds:** Changed from RSI 30/70 to RSI 25/75
  - **Before:** RSI_OVERSOLD=30, RSI_OVERBOUGHT=70
  - **After:** RSI_OVERSOLD=25, RSI_OVERBOUGHT=75
  - **Impact:** Higher win rate (47.4% vs 44.8%), higher avg pips (+8.95 vs +7.91)

### Fixed - CRITICAL
- **D1 Trend Backtest Bug:** Previous backtest produced only 16-100 trades over 16 years
  - **Problem:** D1 trend was checked at signal time, but when RSI crosses oversold, price is already at local low (in downtrend)
  - **Solution:** Check D1 trend 10 bars BEFORE signal (not at signal time)
  - **Result:** Backtest now produces 822 trades (statistically significant)

### Parameter Optimization Results (16 years: 2010-2026)

| Config | Trades | WR% | Avg Pips | Total Pips |
|--------|--------|-----|----------|------------|
| Baseline (RSI 30/70, SL=10) | 822 | 44.8% | +7.91 | +6500 |
| **RSI 25/75 (tighter extremes)** | 532 | **47.4%** | **+8.95** | +4760 |
| RSI 35/65 (looser extremes) | 1153 | 42.0% | +6.79 | +7830 |
| D1 MA(10) lookback | 749 | 45.1% | +8.05 | +6030 |
| D1 MA(30) lookback | 841 | 43.4% | +7.36 | +6190 |
| D1 bars_ago 5 (faster) | 336 | 39.6% | +5.83 | +1960 |
| D1 bars_ago 15 (slower) | 836 | 44.1% | +7.66 | +6400 |
| SL=15 (wider stop) | 822 | 47.0% | +6.13 | +5040 |
| DXY Filter + SL=15 | 409 | 46.7% | +6.01 | +2460 |

### Key Findings
- **Baseline is best** for total pips (+6500) due to 3:1 reward ratio
- **RSI 25/75** has highest avg pips (+8.95) and best win rate (47.4%)
- **D1 bars_ago=10** is optimal - faster (5) loses, slower (15) slightly worse
- **DXY filter reduces too many trades** - not recommended
- **SL=10 outperforms SL=15** due to 3:1 vs 2:1 reward ratio

### Production Pairs Updated
- **Before:** USD/JPY, EUR/JPY, AUD/USD, USD/CAD
- **After:** EUR/JPY, GBP/JPY, AUD/JPY, NZD/USD, USD/CHF
- **Note:** Demo account compatible pairs only

### Documentation Updated
- `STRATEGY_DOCUMENTATION.md` - Added April 9, 2026 section
- `CURRENT_STATUS.md` - Updated to version 2.3
- `AGENTS.md` - Added linting/testing commands

---

## [2.2.0] - 2026-04-07

### Changed - CRITICAL
- **Dynamic Direction Trading**: Switched from hardcoded directions to dynamic
  - **Before:** USD/JPY & EUR/JPY (LONG only), AUD/USD & USD/CAD (SHORT only)
  - **After:** ALL pairs trade BOTH directions (RSI-based)
- **Impact:** +118% more trades, +527% more profit (backtested 2 years)

### Fixed
- **Pattern Detection Bug:** Fixed column naming inconsistency
  - Pattern detection was using lowercase 'open', 'high', 'low', 'close'
  - FXCM returns 'BidOpen', 'BidHigh', 'BidLow', 'BidClose'
  - Added column name detection to handle both cases
  - Result: Pattern detection now works correctly, signals can fire

### Added
- Created `compare_hardcoded_vs_dynamic.py` - Backtest comparison tool
- Created `analyze_missed_opportunities.py` - Analyze missed trades
- Created `analyze_actual_performance.py` - Check actual price movements
- Created `monitor_signals.py` - Real-time signal monitoringwith alerts
- Created `compounding_simulation.py` - Calculate 90-day compounding growth
- Created `DYNAMIC_DIRECTION_DEPLOYMENT.md` - Deployment summary

### Removed
- Hardcoded `signal_type` restrictions in PAIRS_CONFIG
- Replaced with `signal_type: 'both'` for all pairs

### Evidence
- April 5-6 data: USD/JPY SHORT signals (blocked) were profitable
- Same signals on USD/CAD SHORT (allowed) were profitable
- Backtest: Dynamic approach captured +1,192 more pips over 2 years
- Missed Opportunity: ~82 pips in 48 hours due to hardcoding

---

## [2.1.0] - 2026-04-06

### Fixed - CRITICAL
- **Pattern Detection Column Names:** Pattern detection function was using lowercase column names, but FXCM returns uppercase with 'Bid' prefix. Fixed by adding column name detection.
- **entry_price Undefined:** Variable was used before being defined. Fixed by moving direction/entry_price calculation before pip value calculation.
- **Volume Column:** Used 'volume' but FXCM returns 'Volume'. Fixed with column detection.

### Added
- Pattern detection logging for each H1 bar
- Comprehensive test suite (`stress_test.py`)
- Bug status clarification document

### Changed
- Renamed misleading "ML" references to "Rule-Based" for honesty
- Updated documentation to clarify: NOT machine learning, just weighted rules

---

## [2.0.0] - 2026-04-06

### Added
- Initial production release
- Rule-based weighted scoring (NOT machine learning)
- RSI(14) extremes on H4
- DXY SMA(10) alignment
- Candlestick pattern detection on H1
- ATR scale-in entries (3 tranches)
- Scale-out exits (50% at TP, trail remaining)
- 10% Kelly position sizing
- Railway deployment configuration

### Configuration
- RSI_OVERSOLD = 30
- RSI_OVERBOUGHT = 70
- DXY_SMA_PERIOD = 10
- TP_PIPS = 30
- SL_PIPS = 10
- CHECK_INTERVAL = 300 (5 minutes)
- COMPOUND_PCT = 0.10 (10% Kelly)
- ML_SCORE_THRESHOLD = 35

---

## Version History

### Version 2.2 (Current) - Dynamic Direction Trading
- All pairs trade both directions
- Pattern detection fixed
- Documentation comprehensive

### Version 2.1 - Pattern Detection Fix
- Fixed critical pattern detection bug
- Clarified ML vs Rule-Based naming
- Added test coverage

### Version 2.0 - Initial Release
- Production-ready live trading system
- Deployed to Railway
- 4 pairs, RSI + DXY + Patterns

---

## Upcoming

### Version 2.3 (Planned)
- Real-time performance monitoring dashboard
- Slack/Discord notifications on signals and trades
- Historical trade log export
- Monthly performance reports

### Version 3.0 (Future)
- Multi-timeframe confirmation (D1 + H4 + H1)
- Additional pairs based on performance
- Volatility regime detection
- News event filtering

---

## Performance Tracking

### Backtest Results (2 Years)
|Version | Trades | Win Rate | Profit |
|--------|--------|----------|--------|
| 2.0 (hardcoded) | 1,558 | 50.1% | +226 pips |
| 2.2 (dynamic) | 3,401 | 50.0% | +1,418 pips |

### Live Results (To be added)
- Track daily/weekly performance
- Compare to backtest expectations
- Adjust strategy if needed

---

**Last Updated:** April 7, 2026
**Current Version:** 2.2.0