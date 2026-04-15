# Strategy Documentation

## Current Strategy: Session Filter v4.1

This document outlines the current live trading strategy and its evolution.

---

## Strategy Overview

**Name:** Session Filter Strategy  
**Version:** 4.1 (Session Filter - Tokyo Session Only)  
**Platform:** Railway (24/7 automated trading)  
**Broker:** FXCM Demo Account

---

## Core Logic

### 1. Connection Check
- Validates FXCM session before each loop
- Auto-reconnects if session is lost
- Keep-alive ping every 10 iterations

### 2. Session Filter (NEW in v4.1)
- **Tokyo Session Only** for JPY pairs (00:00-09:00 UTC)
- **Session Detection:** Based on UTC hour
- **Pair-Session Mapping:** Each pair has allowed sessions
- **Skip Logic:** If pair not in allowed session, skip trading

### 3. Spread Check
- Skip orders when spread > 15 pips
- Warning when spread > 10 pips
- SL buffer (1.5x) for validation

### 4. Level Detection (Level Hunter - v4.0)
- **EUR/JPY, GBP/JPY, AUD/JPY:** NO trend filter
  - At support level → LONG
  - At resistance level → SHORT

### 5. Level Confirmation (Fibonacci)
- Fibonacci retracement levels: 23.6%, 38.2%, 50%, 61.8%, 78.6%
- Entry requires price within 25 pips of level

### 6. Trailing Stop
- Activates at +15 pips profit
- Full close (demo account can't do partial)

---

## Parameters (v4.1)

```python
# Session Filter (v4.1)
SESSION_FILTER_ENABLED = True
TOKYO_SESSION_START = 0    # 00:00 UTC
TOKYO_SESSION_END = 9      # 09:00 UTC
LONDON_SESSION_START = 7  # 07:00 UTC
LONDON_SESSION_END = 16   # 16:00 UTC
NY_SESSION_START = 13     # 13:00 UTC
NY_SESSION_END = 21       # 21:00 UTC

# Pair-Session Mapping
PAIR_SESSION_MAP = {
    'EUR/JPY': ['TOKYO'],
    'GBP/JPY': ['TOKYO'],
    'AUD/JPY': ['TOKYO'],
    'USD/JPY': ['TOKYO'],
    'EUR/USD': ['LONDON', 'NEW_YORK'],
    'GBP/USD': ['LONDON', 'NEW_YORK'],
    'USD/CAD': ['NEW_YORK'],
}

# Level Hunter - Most pairs (no trend filter)
LEVEL_DISTANCE_PIPS = 25     # Max distance to level
TP_PIPS = 20               # Take profit
SL_PIPS = 20               # Stop loss
TRAIL_ACTIVATE_PIPS = 15   # Trailing trigger
MAX_SPREAD_TO_TRADE = 15   # Skip high spread
POSITION_SIZE = 100000      # 100K units
MAX_OPEN_POSITIONS = 3     # Max 3 positions

# Regime Detection
ADX_STRONG_TREND = 40      # Trend threshold
ADX_RANGE = 25             # Range threshold
```

---

## Risk Management

| Component | Value |
|-----------|-------|
| Take Profit | +20 pips |
| Stop Loss | -20 pips |
| Trailing Stop | +15 pips (full close) |
| Max Positions | 3 |
| Session Filter | Tokyo only (00:00-09:00 UTC) |

---

## Trading Pairs

| Pair | Strategy | Session | Backtest Win% | Backtest Pips |
|------|----------|---------|---------------|---------------|
| EUR/JPY | Level Hunter | Tokyo | 77.4% | +580 |
| GBP/JPY | Level Hunter | Tokyo | 87.7% | +1220 |
| AUD/JPY | Level Hunter | Tokyo | 79.5% | +1040 |

---

## Performance (Backtest: 90 days)

**Session Filter Impact:**
| Filter | Trades | Win Rate | Total Pips |
|--------|--------|----------|------------|
| No Filter | 112 | 49.1% | -40 |
| **Tokyo Session Only** | **44** | **52.3%** | **+40** ✅ |
| London-NY Overlap | 24 | 41.7% | -80 ❌ |

**Key Finding:** Tokyo session is optimal for JPY pairs.

---

## Why Session Filter Works

### The Problem with Trading All Sessions
- JPY pairs have different liquidity during different sessions
- London-NY overlap (13:00-21:00 UTC) is unprofitable for JPY pairs
- Tokyo session (00:00-09:00 UTC) has better liquidity for JPY pairs

### The Solution
- **Tokyo Session Only:** Trade JPY pairs only during Asian hours
- **Better Liquidity:** JPY pairs have tighter spreads during Tokyo session
- **Less Competition:** Fewer USD/EUR traders active during Tokyo hours

### Evidence
- Backtest: 90 days, 3 JPY pairs
- Tokyo Session: 44 trades, +40 pips, 52.3% WR
- No Filter: 112 trades, -40 pips, 49.1% WR
- **+80 pips improvement with session filter**

---

## Session Detection Details

### Session Definitions (UTC)
| Session | Start | End | Active Pairs |
|---------|-------|-----|---------------|
| TOKYO | 00:00 | 09:00 | EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY |
| LONDON | 07:00 | 16:00 | EUR/USD, GBP/USD |
| NEW_YORK | 13:00 | 21:00 | EUR/USD, GBP/USD, USD/CAD |
| CLOSED | 21:00 | 00:00 | None |

### Session Overlap Handling
- **Tokyo-London (07:00-09:00):** Tokyo takes precedence
- **London-NY (13:00-16:00):** London takes precedence
- **Implementation:** if-elif-else order determines precedence

---

## Known Issues Resolved

| Issue | Solution | Version |
|-------|----------|---------|
| JPY pairs losing in London-NY overlap | Session filter (Tokyo only) | v4.1 |
| H4 trend giving false signals | Remove trend filter (Level Hunter) | v4.0 |
| Connection drops | Auto-reconnect | v3.5.1 |
| Login failures | Retry with backoff | v3.5.1 |
| SL validation | Spread check + buffer | v3.5.2 |
| High spreads | Skip >15 pips | v3.5.2 |

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| **4.1** | **Apr 15, 2026** | **Session Filter - Tokyo Session Only** |
| | | - Session filter enabled (00:00-09:00 UTC for JPY pairs) |
| | | - Backtest: +40 pips, 52.3% WR (vs -40 pips, 49.1% WR) |
| | | - Unit tests created (test_session_filter.py) |
| **4.0** | Apr 14, 2026 | Level Hunter - remove trend filter |
| 3.5.2 | Apr 11, 2026 | Spread protection, SL fix |
| 3.5.1 | Apr 11, 2026 | Auto-reconnect, retry |
| 3.5.0 | Apr 10, 2026 | ADX 40/25, 100K |
| 3.4 | Apr 10, 2026 | Bar Close, Trailing |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime |