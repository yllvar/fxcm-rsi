# Live Trading System - Current Status

**Last Updated:** April 11, 2026, 14:30 UTC  
**Version:** 3.5.2 (Spread Protection Fix)  
**Status:** ✅ DEPLOYED AND RUNNING

---

## Quick Summary

**What:** Adaptive regime-based forex trading strategy optimized for high volatility  
**Where:** Railway cloud platform (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY, USD/CHF  
**Logic:** ADX regime (v3.5) → Spread Check → Bar Close Confirmation → Trailing Stop

---

## v3.5.2 Key Changes (April 11, 2026)

### Spread Protection
- Added spread check - skip orders when spread > 15 pips
- Added SL buffer (1.5x) to ensure validation passes
- Proper SHORT direction: SL = entry + pips (not minus)
- Added spread warning for >10 pips

### Previous v3.5.1 Changes (April 11, 2026)
- Added `check_connection()` - validates connection before each loop
- Added `reconnect()` - auto-reconnects when session is lost
- Added retry logic on login failure (exponential backoff 5 retries)
- Added keep-alive ping every 10 iterations (~50 min)

### Previous v3.5 Changes (April 10, 2026)
- ADX_STRONG_TREND: 25 → 40 (high volatility mode)
- ADX_RANGE: 20 → 25
- Position size: 1K → 100K units
- Max positions: 3
- Trailing stop: Full close at +15 pips (demo account fix)

---

## System Health

| Component | Status | Notes |
|-----------|--------|-------|
| **Railway** | ✅ Deployed | v3.5.2 running |
| **FXCM Connection** | ✅ Working | Auto-reconnect enabled |
| **Adaptive Strategy** | ✅ Ready | ADX 40/25 regime |
| **Position Size** | ✅ 100K units | Working |
| **Max Positions** | ✅ 3 limit | Working |
| **Spread Protection** | ✅ Active | Skip >15 pips |

---

## Live Trading Parameters (v3.5.2)

```python
ADX_STRONG_TREND = 40   # Trend following when ADX > 40
ADX_RANGE = 25          # RSI reversal when ADX < 25
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30            # Take profit
SL_PIPS = 10            # Stop loss
TRAIL_ACTIVATE_PIPS = 15 # Activate trailing at +15 pips
MAX_SPREAD_TO_TRADE = 15  # Skip if spread > 15 pips
POSITION_SIZE = 100000   # 100K units per trade
MAX_OPEN_POSITIONS = 3   # Global position limit
```

---

## Current Status (Weekend)

| Metric | Value |
|--------|-------|
| **Balance** | $50,180.83 |
| **Net Profit** | +$180.83 (+0.36%) |
| **Open Positions** | 1 (AUD/JPY LONG) |
| **Spreads** | High (~18 pips - market close) |

---

## Strategy Pipeline (v3.5.2)

```
1. CHECK CONNECTION
   └── Validate FXCM session is active
   └── Auto-reconnect if needed

2. DETECT REGIME (ADX)
   ├── ADX > 40 → TREND MODE
   ├── ADX < 25 → RANGE MODE
   └── ADX 25-40 → NO TRADE (transition)

3. SPREAD CHECK
   ├── Spread > 15 pips → SKIP ORDER
   └── Spread ≤ 15 pips → CONTINUE

4. DETERMINE TREND (H4 SMA)
   ├── Price > SMA → UP TREND
   └── Price < SMA → DOWN TREND

5. FIND LEVELS (Fibonacci)
   ├── Support for UP trend
   └── Resistance for DOWN trend
   └── Max distance: 25 pips

6. BAR CLOSE CONFIRMATION
   └── Entry uses PREVIOUS candle close, not live price

7. EXECUTE TRADE
   ├── LONG: UP trend + near support
   └── SHORT: DOWN trend + near resistance

8. RISK MANAGEMENT
   ├── TP: +30 pips
   ├── SL: -10 pips
   └── Trailing: Full close at +15 pips
```

---

## Live Performance (April 11, 2026)

| Trade | Entry | Current P/L | Status |
|-------|-------|--------------|--------|
| AUD/JPY LONG | 112.634 | -9.4 pips | Running |

---

## Code Location

- **Production:** `/deploy_live/live_trading_production.py`
- **Local:** `/live_trading_production.py`
- **Railway:** Railway project "forex-paper-trading"

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| 3.5.2 | Apr 11, 2026 | Spread protection, SL validation fix |
| 3.5.1 | Apr 11, 2026 | Auto-reconnect, login retry |
| 3.5.0 | Apr 10, 2026 | ADX 40/25, 100K size |
| 3.4 | Apr 10, 2026 | Bar Close + Trailing Stop |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | Added S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime strategy |

---

## Notes

- The system uses FXCM Demo account
- Data source: FXCM historical data (16+ years available)
- Trailing stop activates at +15 pips profit (full close)
- Bar close confirmation filters false breakouts
- High-spread protection (>15 pips = skip order)
- Auto-reconnect handles FXCM connection issues