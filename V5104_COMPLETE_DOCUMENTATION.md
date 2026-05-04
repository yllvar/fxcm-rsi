# v5.10.4 Comprehensive Documentation (FINAL, HISTORICAL)

**WARNING: VERSION NUMBER CONFLICT**
- This document describes old v5.10.3/v5.10.4 (market hours fix, May 2-3)
- CURRENT version is v5.10.5 (nearest swing fix, May 4)
- See V510_DOCUMENTATION.md for current v5.10.5 docs

**Status:** HISTORICAL - Market hours fix docs (deprecated)
**LIVE TRADING - Hybrid Approach with FIXED Market Hours**
**Last Updated:** 2026-05-03
**Status:** DEPLOYED & ACTIVE
**Railway Deployment:** `7b69540d`
**Version:** v5.10.4

---

## Table of Contents
1. [CRITICAL UPDATE](#1-critical-update-v5104)
2. [Architecture Overview](#2-architecture-overview)
3. [Signal Detection System](#3-signal-detection-system)
4. [Crash Recovery System](#4-crash-recovery-system)
5. [Risk Management](#5-risk-management)
6. [Market Hours Protection](#6-market-hours-protection)
7. [Code Structure](#7-code-structure)
8. [Configuration Parameters](#8-configuration-parameters)
9. [Troubleshooting Guide](#9-troubleshooting-guide)
10. [Deployment](#10-deployment)

---

## 1. CRITICAL UPDATE v5.10.4 (May 3, 2026)

### Bug Fix: Market Hours Were WRONG!

| Issue | v5.10.3 (BUGGY) | v5.10.4 (FIXED) |
|-------|-----------------|----------------|
| `MARKET_OPEN_HOUR` | 22 (Mon 22:00 UTC) | 21 (Sun 21:00 UTC) |
| `MARKET_CLOSE_HOUR` | 21 | 21 |
| Opens at | Tue 06:00 MYT | **Mon 05:00 MYT** |
| Status | 22 hours LATE | ✅ Matches FXCM |

**Why this matters:**
- FXCM opens Sunday 21:00 UTC (when Tokyo session opens)
- v5.10.3 was opening MONDAY 22:00 UTC = 22 hours LATE!
- v5.10.4 now matches actual FXCM hours

### Railroad Deployment History
| Date | Version | Deployment ID | Notes |
|------|---------|---------------|-------|
| 2026-05-02 | v5.10.3 | c201239f | BUGGY - wrong hours |
| 2026-05-03 | v5.10.4 | 7b69540d | ✅ FIXED |

---

## 2. Architecture Overview

### Main Trading Flow
```
run() [entry point]
    ↓
connect() [connect to FXCM]
    ↓
check_signals() [main signal checking loop]
    ├→ get_adaptive_signal() [for each pair]
    │   ├→ get_historical_data() [H4 and H1]
    │   ├→ calculate indicators [RSI, ADX, ATR]
    │   ├→ detect swing points
    │   ├→ crash recovery [H4→H1→Proxy]
    │   └→ generate signal [LONG/SHORT/NONE]
    │
    ├→ place_order() [if signal and position available]
    │   └→ LIMIT order at swing level
    │
    └→ manage_positions()
        ├→ trailing stop [activate at +15, stop at +5]
        ├→ scale-out at TP [+20 pips]
        └→ close at SL [ATR-based]
```

### Key Code Locations
| Function | Line | Purpose |
|----------|------|---------|
| `check_signals()` | 1256 | Main signal loop |
| `get_adaptive_signal()` | 946 | Signal generation |
| `manage_positions()` | 1512 | Position management |
| `is_market_open()` | 1259 | Market hours check |

---

## 3. Signal Detection System

### Signal Types (Priority Order)
1. **Breakout**: Price breaks swing high/low + RSI confirmation
2. **Counter-trend**: Price within 5 pips of swing level + RSI reversal
3. **Mean-reversion**: Price within 35 pips of swing level

### Indicators Used
- **RSI (14)**: >40 for LONG, <60 for SHORT
- **ADX (14)**: Trend strength
- **DI+/DI-**: Trend direction
- **ATR (14)**: Stop loss calculation

### Signal Logic
```
LONG: price > swing_high AND RSI > 40 AND DI+ > DI-
SHORT: price < swing_low AND RSI < 60 AND DI- > DI+
```

---

## 4. Crash Recovery System

### Cascade: H4 → H1 → Proxy

| Timeframe | Condition | Fallback |
|----------|------------|----------|
| H4 | Available | Use H4 |
| H1 | H4 fails | Use H1 |
| Proxy | Both fail | Use last close |

### Implementation
```python
# Line 946-1010 in live_trading_production.py
try:
    df = get_historical_data(pair, 'H4')
except:
    try:
        df = get_historical_data(pair, 'H1')
    except:
        df = use_proxy_data(pair)
```

---

## 5. Risk Management

### Position Sizing
- **Default**: 100K units (1 mini lot)
- **Max open**: 3 positions

### Stop Loss (ATR-based)
```python
# Line 247-253
ATR_SL = ATR * 1.5
SL_PIPS = max(ATR_SL, 25)  # Minimum 25 pips
```

### Take Profit
- **Fixed TP**: 20 pips
- **Trailing**: Activate at +15, stop at +5

---

## 6. Market Hours Protection

### v5.10.4 FIXED Logic
```python
# check_signals() - Line 1259-1274
current_utc = datetime.utcnow()
day_of_week = current_utc.weekday()
current_hour = current_utc.hour

# Saturday = always closed
if day_of_week == 5:
    return []

# Sunday before 21:00 = closed
if day_of_week == 6 and current_hour < MARKET_OPEN_HOUR:
    return []

# Friday after 21:00 = closed
if day_of_week == 4 and current_hour >= MARKET_CLOSE_HOUR:
    return []
```

### Market Hours (UTC) - v5.10.4
| Day | Open | Close | Notes |
|-----|------|-------|-------|
| Sunday | 21:00 | 21:00 | Opens with Tokyo |
| Monday | 00:00 | 21:00 | Full week |
| Tuesday | 00:00 | 21:00 | |
| Wednesday | 00:00 | 21:00 | |
| Thursday | 00:00 | 21:00 | |
| Friday | 00:00 | 21:00 | |
| Saturday | CLOSED | CLOSED | |

### Time Conversion (MYT - GMT+8)
| UTC | MYT | Status |
|-----|-----|--------|
| Sun 21:00 | Mon 05:00 | **OPENS** ✅ |
| Fri 21:00 | Sat 05:00 | CLOSES |

---

## 7. Code Structure

### Main Classes
| Class | Purpose |
|-------|---------|
| `RSILiveTrader` | Main trading engine |

### Configuration (Line 165-190)
```python
# v5.10.4: Market hours FIXED
MARKET_OPEN_HOUR = 21  # Opens Sunday 21:00 UTC
MARKET_CLOSE_HOUR = 21  # Closes Friday 21:00 UTC

# Signal thresholds
RSI_LONG_CONFIRM = 40
RSI_SHORT_CONFIRM = 60
MAX_ENTRY_DISTANCE_PIPS = 15
COUNTER_TREND_DISTANCE_PIPS = 5.0
MEAN_REVERSION_THRESHOLD = 35.0

# Risk management
ATR_PERIOD = 14
ATR_SL_MULTIPLIER = 1.5
MIN_SL_PIPS = 25
TP_PIPS = 20
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5
```

---

## 8. Configuration Parameters

### Signal Thresholds
| Parameter | Value | Notes |
|-----------|-------|-------|
| RSI_PERIOD | 14 | RSI calculation period |
| RSI_LONG_CONFIRM | 40 | LONG confirmation |
| RSI_SHORT_CONFIRM | 60 | SHORT confirmation |
| MAX_ENTRY_DISTANCE_PIPS | 15 | Max entry distance |
| COUNTER_TREND_DISTANCE_PIPS | 5.0 | Counter-trend threshold |
| MEAN_REVERSION_THRESHOLD | 35.0 | Mean-reversion threshold |

### Risk Management
| Parameter | Value | Notes |
|-----------|-------|-------|
| ATR_PERIOD | 14 | ATR calculation |
| ATR_SL_MULTIPLIER | 1.5 | SL = ATR × 1.5 |
| MIN_SL_PIPS | 25 | Minimum stop loss |
| TP_PIPS | 20 | Take profit |
| TRAIL_ACTIVATE_PIPS | 15 | Trailing activation |
| TRAIL_STOP_PIPS | 5 | Trailing stop |
| MAX_OPEN_POSITIONS | 3 | Max positions |

### Market Hours (v5.10.4 FIXED)
| Parameter | Value | Notes |
|-----------|-------|-------|
| MARKET_OPEN_HOUR | 21 | Sunday 21:00 UTC |
| MARKET_CLOSE_HOUR | 21 | Friday 21:00 UTC |

---

## 9. Troubleshooting Guide

### Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| AttributeError: get_table | FXCM server closed | Check market hours |
| NaN in RSI/ADX | Insufficient data | Add data validation |
| Position limit reached | Max 3 positions | Wait for close |

### Debugging
```bash
# Check Railway logs
railway logs --tail 50

# Check market hours
python3 -c "
import datetime
now = datetime.datetime.utcnow()
print(f'UTC: {now}')
print(f'Day: {now.weekday()}, Hour: {now.hour}')
"
```

---

## 10. Deployment

### Railway Commands
```bash
# Deploy
railway up

# Check status
railway status

# Check logs
railway logs --tail 30
```

### Version Check
```bash
railway logs | grep -E "VERSION|v5.10"
```

Expected output:
```
HYBRID APPROACH v5.10.4 - FIXED MARKET HOURS
VERSION: v5.10.4 - FIXED: Market hours (Sun 21:00 UTC opens)
```

---

## Quick Reference

### For Immediate Reference
- **Version**: v5.10.4
- **Deploy ID**: 7b69540d
- **Opens**: Sunday 21:00 UTC (Mon 05:00 MYT)
- **Closes**: Friday 21:00 UTC (Sat 05:00 MYT)

### Important Lines
| Function | Line |
|----------|------|
| check_signals() | 1256 |
| is_market_open() | 1259 |
| get_adaptive_signal() | 946 |
| manage_positions() | 1512 |