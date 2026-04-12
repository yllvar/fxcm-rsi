# Strategy Documentation

## Current Strategy: Adaptive Regime v3.5.2

This document outlines the current live trading strategy and its evolution.

---

## Strategy Overview

**Name:** Adaptive Regime Strategy  
**Version:** 3.5.2 (Spread Protection + Auto-Reconnect)  
**Platform:** Railway (24/7 automated trading)  
**Broker:** FXCM Demo Account

---

## Core Logic

### 1. Connection Check (v3.5.1 NEW)
- Validates FXCM session before each loop
- Auto-reconnects if session is lost
- Keep-alive ping every 10 iterations

### 2. Regime Detection (ADX)
- **TREND Mode:** ADX >= 40 → Follow the trend
- **RANGE Mode:** ADX <= 25 → RSI reversal at extremes
- **Transition:** ADX 25-40 → No trade

### 3. Spread Check (v3.5.2 NEW)
- Skip orders when spread > 15 pips
- Warning when spread > 10 pips
- SL buffer (1.5x) for validation

### 4. Trend Determination (H4 SMA)
- Price above SMA(20) = UP trend
- Price below SMA(20) = DOWN trend

### 5. Level Confirmation (Fibonacci)
- Fibonacci retracement levels: 23.6%, 38.2%, 50%, 61.8%, 78.6%
- Entry requires price within 25 pips of level

### 6. Bar Close Confirmation (v3.4)
- Uses PREVIOUS H4 candle close for entry
- Filters false breakouts that don't close above/below levels

### 7. Trailing Stop (v3.4)
- Activates at +15 pips profit
- Full close (demo account can't do partial)

---

## Parameters (v3.5.2)

```python
ADX_STRONG_TREND = 40          # Trend threshold (was 25 in v3.4)
ADX_RANGE = 25               # Range threshold (was 20 in v3.4)
LEVEL_DISTANCE_PIPS = 25     # Max distance to level
TP_PIPS = 30               # Take profit
SL_PIPS = 10               # Stop loss
TRAIL_ACTIVATE_PIPS = 15    # Trailing trigger
MAX_SPREAD_TO_TRADE = 15    # Skip high spread (NEW)
SL_BUFFER = 1.5            # Extra buffer for SL (NEW)
POSITION_SIZE = 100000      # 100K units (was 1K)
MAX_OPEN_POSITIONS = 3       # Max 3 positions (NEW)
```

---

## Risk Management

| Component | Value |
|-----------|-------|
| Take Profit | +30 pips |
| Stop Loss | -10 pips |
| Trailing Stop | +15 pips (full close) |
| Max Positions | 3 |

---

## Trading Pairs

- EUR/JPY (JPY pairs: pip = 0.01)
- GBP/JPY
- AUD/JPY
- USD/CHF (CHF pairs: pip = 0.0001)

---

## Performance (Backtest: 2020-2025)

| Metric | Value |
|--------|-------|
| Total Trades | 11,200 |
| Win Rate | 44.6% |
| Total Pips | +73,885 |
| Avg Pips/Trade | +6.60 |

---

## Known Issues Resolved

| Issue | Solution | Version |
|-------|----------|---------|
| Connection drops | Auto-reconnect | v3.5.1 |
| Login failures | Retry with backoff | v3.5.1 |
| SL validation | Spread check + buffer | v3.5.2 |
| High spreads | Skip >15 pips | v3.5.2 |

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| 3.5.2 | Apr 11, 2026 | Spread protection, SL fix |
| 3.5.1 | Apr 11, 2026 | Auto-reconnect, retry |
| 3.5.0 | Apr 10, 2026 | ADX 40/25, 100K |
| 3.4 | Apr 10, 2026 | Bar Close, Trailing |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime |