# Live Trading System - Current Status

**Last Updated:** April 10, 2026, 12:00 UTC  
**Version:** 3.5 (High Volatility ADX Thresholds)  
**Status:** ✅ READY FOR DEPLOYMENT

---

## Quick Summary

**What:** Adaptive regime-based forex trading strategy optimized for high volatility  
**Where:** Railway cloud platform (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY, USD/CHF (Removed NZD/USD)  
**Logic:** ADX regime (v3.5) → Bar Close Confirmation → Trailing Stop

---

## v3.5 Key Changes (April 10, 2026)

### ADX Threshold Adjustment for High Volatility
- **ADX_STRONG_TREND**: 25 → **40** (more selective trend entries)
- **ADX_RANGE**: 20 → **25** (more range mode opportunities)

**Rationale:** Current market has ADX 50-80 (vs historical 25-35). Old thresholds were too aggressive. New thresholds:
- TREND mode: Only trade when ADX >= 40 (very strong trend)
- RANGE mode: Trade when ADX <= 25 (calm market for RSI reversal)
- No trades in 25-40 zone (transition - high volatility)

### Previous Changes (v3.4)
- Bar Close Confirmation - entry uses previous H4 candle close
- Trailing Stop - close 50% at +15 pips

---

## System Health

| Component | Status | Notes |
|-----------|--------|-------|
| **Railway** | ✅ Running | Need redeploy for v3.5 |
| **FXCM Connection** | ✅ Connected | Demo account |
| **Adaptive Strategy** | ✅ Ready | ADX-based regime detection v3.5 |
| **S/R Detection** | ✅ Working | Swing highs/lows |
| **Fibonacci** | ✅ Working | 5 retracement levels |
| **Bar Close Confirmation** | ✅ Active | v3.4 feature |
| **Trailing Stop** | ✅ Active | v3.4 feature |

---

## Live Trading Parameters (v3.5)

```python
ADX_STRONG_TREND = 40   # Trend following when ADX > 40 (was 25)
ADX_RANGE = 25          # RSI reversal when ADX < 25 (was 20)
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30            # Take profit
SL_PIPS = 10            # Stop loss
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing at +15 pips
```

---

## Strategy Pipeline (v3.4)

```
1. DETECT REGIME (ADX)
   ├── ADX > 25 → TREND MODE
   ├── ADX < 20 → RANGE MODE
   └── ADX 20-25 → NO TRADE (transition)

2. DETERMINE TREND (H4 SMA)
   ├── Price > SMA → UP TREND
   └── Price < SMA → DOWN TREND

3. FIND LEVELS (Fibonacci)
   ├── Support for UP trend
   └── Resistance for DOWN trend
   └── Max distance: 25 pips

4. BAR CLOSE CONFIRMATION (v3.4)
   └── Entry uses PREVIOUS candle close, not live price

5. EXECUTE TRADE
   ├── LONG: UP trend + near support
   └── SHORT: DOWN trend + near resistance

6. RISK MANAGEMENT
   ├── TP: +30 pips
   ├── SL: -10 pips
   └── Trailing: Close 50% at +15 pips
```

---

## Backtest Results (5 Years: 2020-2025)

| Metric | EUR/JPY |
|--------|---------|
| Trades | 1,429 |
| Win Rate | 34.3% |
| Total Pips | +5,310 |
| Avg Pips/Trade | +3.72 |

---

## Live Performance (April 10, 2026)

| Trade | Entry | Current P/L | Status |
|-------|-------|--------------|--------|
| EUR/JPY LONG | 186.010 | +9.4 pips | Running |
| USD/CHF SHORT | 0.79055 | -1.8 pips | Running |
| AUD/JPY LONG | 112.528 | -0.5 pips | Running |

---

## Code Location

- **Production:** `/deploy_live/live_trading_production.py`
- **Local:** `/live_trading_production.py`
- **Railway:** Railway project "forex-paper-trading"

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| 3.4 | Apr 10, 2026 | Bar Close + Trailing Stop |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | Added S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime strategy |

---

## Notes

- The system uses FXCM Demo account
- Data source: FXCM historical data (16+ years available)
- Trailing stop activates at +15 pips profit
- Bar close confirmation filters false breakouts
