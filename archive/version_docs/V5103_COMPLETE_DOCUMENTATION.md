# v5.10.3→v5.10.4 Documentation (DEPRECATED)

**WARNING: Version Number Conflict**
- This document describes OLD v5.10.3/v5.10.4 (market hours fix, May 2-3)
- CURRENT version is v5.10.5 (nearest swing fix, May 4)
- The old v5.10.3 had different numbering than current v5.10.3
- See V510_DOCUMENTATION.md for current v5.10.5 docs

**Status:** DEPRECATED - Historical reference only
**IMPORTANT**: This version is DEPRECATED. See [V5104_COMPLETE_DOCUMENTATION.md](./V5104_COMPLETE_DOCUMENTATION.md)

**LIVE TRADING - Hybrid Approach with Market Hours**
**Last Updated:** 2026-05-03
**Status:** DEPRECATED - Replaced by v5.10.4
**Railway Deployment:** `7b69540d`
**Version:** v5.10.4 - Market hours FIXED
**IMPORTANT**: Use V5104 documentation instead!

## ⚠️ DEPRECATION NOTICE

This document covers v5.10.3/v5.10.4. The key fix was:

| Version | MARKET_OPEN_HOUR | Opens at (MYT) |
|---------|-----------------|----------------|
| v5.10.3 (BUGGY) | 22 | Tue 06:00 |
| v5.10.4 (FIXED) | 21 | Mon 05:00 |

**v5.10.4 is now running on Railway!**

Please see [V5104_COMPLETE_DOCUMENTATION.md](./V5104_COMPLETE_DOCUMENTATION.md) for complete docs.

## ⚠️ CRITICAL UPDATE v5.10.4 (May 3, 2026)
### Bug Fix: Market Hours Were WRONG

| Issue | v5.10.3 (BUGGY) | v5.10.4 (FIXED) |
|-------|-----------------|----------------|
| `MARKET_OPEN_HOUR` | 22 (Mon 22:00 UTC) | 21 (Sun 21:00 UTC) |
| Opens at | Tue 06:00 MYT | **Mon 05:00 MYT** |
| Status | 22 hours LATE | ✅ Matches FXCM |

**Why this matters:**
- FXCM opens Sunday 21:00 UTC (when Tokyo session opens)
- v5.10.3 was opening MONDAY 22:00 UTC = 22 hours LATE!
- v5.10.4 now matches actual FXCM hours

---

## Table of Contents
1. [Architecture Overview](#1-architecture-overview)
2. [Signal Detection System](#2-signal-detection-system)
3. [Crash Recovery System](#3-crash-recovery-system)
4. [Risk Management](#4-risk-management)
5. [Market Hours Protection](#5-market-hours-protection)
6. [Code Structure](#6-code-structure)
7. [Configuration Parameters](#7-configuration-parameters)
8. [Troubleshooting Guide](#8-troubleshooting-guide)
9. [Deployment](#9-deployment)

---

## 1. Architecture Overview

### Main Trading Flow
```
run() [entry point]
    ↓
is_market_open() [v5.10.3 - check if market is open]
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

### Key Files
| File | Purpose |
|------|---------|
| `live_trading_production.py` | Main trading bot |
| `test_stress_trading.py` | Stress tests |
| `test_v5103_comprehensive.py` | Comprehensive tests |
| `V510_DOCUMENTATION.md` | Quick reference |

---

## 2. Signal Detection System

### Signal Hierarchy
The system checks signals in this order (first valid signal wins):

```
1. BREAKOUT LONG: price > swing_high, RSI > 40, +DI > -DI
2. BREAKOUT SHORT: price < swing_low, RSI < 60, -DI > +DI
3. COUNTER-TREND SHORT: within 5 pips of swing_high, RSI < 60
4. COUNTER-TREND LONG: within 5 pips of swing_low, RSI > 40
5. MEAN-REVERSION LONG: within 35 pips (normal) or 50 pips (crash) of swing_low
6. MEAN-REVERSION SHORT: within 35 pips (normal) or 50 pips (crash) of swing_high
```

### Signal Conditions

#### Breakout LONG (lines 1074-1089)
```python
# Prerequisites
if current_price > swing_high:
    if entry_distance <= MAX_ENTRY_DISTANCE_PIPS (15 pips):
        if rsi_value > RSI_LONG_CONFIRM (40):
            if plus_di > minus_di (uptrend):
                signal = 'LONG'
```

#### Breakout SHORT (lines 1117-1132)
```python
if current_price < swing_low:
    if entry_distance <= MAX_ENTRY_DISTANCE_PIPS (15 pips):
        if rsi_value < RSI_SHORT_CONFIRM (60):
            if minus_di > plus_di (downtrend):
                signal = 'SHORT'
```

#### Counter-Trend SHORT (lines 1092-1101)
```python
# Target: resistance rejection in uptrend
distance_to_swing_high = abs(current_price - swing_high) / pip_mult
if distance_to_swing_high <= COUNTER_TREND_DISTANCE_PIPS (5 pips):
    if rsi_value < RSI_SHORT_CONFIRM (60):
        signal = 'SHORT'
```

#### Counter-Trend LONG (lines 1136-1145)
```python
# Target: support bounce in downtrend
distance_to_swing_low = abs(current_price - swing_low) / pip_mult
if distance_to_swing_low <= COUNTER_TREND_DISTANCE_PIPS (5 pips):
    if rsi_value > RSI_LONG_CONFIRM (40):
        signal = 'LONG'
```

#### Mean-Reversion LONG (lines 1102-1114)
```python
# Target: support bounce without RSI requirement
distance_to_swing_low = abs(current_price - swing_low) / pip_mult
threshold = 50.0 if crash_mode else MEAN_REVERSION_THRESHOLD (35)
if distance_to_swing_low <= threshold:
    if plus_di > minus_di:  # Trend validation only
        signal = 'LONG'
```

#### Mean-Reversion SHORT (lines 1146-1156)
```python
distance_to_swing_high = abs(current_price - swing_high) / pip_mult
threshold = 50.0 if crash_mode else MEAN_REVERSION_THRESHOLD (35)
if distance_to_swing_high <= threshold:
    if minus_di > plus_di:
        signal = 'SHORT'
```

---

## 3. Crash Recovery System

### Purpose
When price moves >200 pips from H4 swing levels (market crash/recovery), the system falls back to more responsive levels.

### Cascade Logic (lines 1012-1052)

```
H4 swing levels (>200 pips from current price)
    ↓
H1 swing levels (more recent, responsive to crashes)
    ↓
H1 also stale (>200 pips from current price)
    ↓
PROXY levels = current price ± 50 pips
```

### Code Flow
```python
crash_threshold = 200  # pips
dist_to_high = abs(current_price - swing_high) / pip_mult

if dist_to_high > crash_threshold:
    # Try H1 swing levels
    h1_high, _ = get_recent_swing(df_h1, 'high')
    h1_dist = abs(current_price - h1_high) / pip_mult
    
    if h1_dist > crash_threshold:
        # Use proxy levels (current ± 50 pips)
        swing_high = current_price + (50 * pip_mult)
        swing_low = current_price - (50 * pip_mult)
        proxy_swing = True
    else:
        swing_high, swing_low = h1_high, h1_low
        use_h1_swing = True
else:
    # Use normal H4 swing levels
    swing_high, swing_low = h4_high, h4_low
```

### Key Points
- Uses H1 (1-hour) data which is more responsive than H4
- Proxy levels are only used when both H4 and H1 levels are stale
- Crash mode relaxes signal thresholds (50 pips instead of 35 pips)
- Logs indicate which level type is being used

---

## 4. Risk Management

### Position Sizing
- **Amount**: 100,000 units per trade
- **Max Positions**: 3 concurrent

### Stop Loss (ATR-Based) (lines 941-951)
```python
h1_atr = df_h1['ATR'].iloc[-1]  # Get H1 ATR
atr_sl_pips = (h1_atr / pip_mult) * ATR_SL_MULTIPLIER (1.5)
sl_pips = max(atr_sl_pips, MIN_SL_PIPS (25))
```

| ATR (pips) | Calculated SL | Actual SL |
|------------|---------------|-----------|
| 10 | 15 | 25 (min) |
| 20 | 30 | 30 |
| 40 | 60 | 60 |
| 60 | 90 | 90 |

### Take Profit
- **Fixed TP**: 20 pips
- **Trailing Stop**: Activates at +15 pips profit, moves SL to +5 pips

### Trailing Logic (lines 1270-1300)
```python
if profit >= TRAIL_ACTIVATE_PIPS (15):
    trailing_active = True
    # Move SL to profit - TRAIL_STOP_PIPS (5) = +5 pips from entry

if trailing_active:
    if profit >= TP_PIPS (20):
        close_position()  # Full close at TP
    elif profit >= TRAIL_ACTIVATE_PIPS (15):
        new_sl = entry_price + (5 * pip_mult)  # Lock +5 pips
```

### Order Type
- **LIMIT order** at swing level (entry_price = swing_high/low)
- Not MARKET order - better pricing

---

## 5. Market Hours Protection (v5.10.3)

### Purpose
Prevents weekend crashes when FXCM servers are closed.

### is_market_open() Function (lines 375-396)

```python
def is_market_open(self):
    current_utc = datetime.utcnow()
    day_of_week = current_utc.weekday()  # 0=Mon, 5=Sat, 6=Sun
    current_hour = current_utc.hour
    
    # Weekend = closed (Sat=5, Sun=6)
    if day_of_week >= 5:
        logger.info("Market closed (weekend)")
        return False
    
    # Friday after 9 PM = closed
    if day_of_week == 4 and current_hour >= MARKET_CLOSE_HOUR (21):
        logger.info("Market closed (Friday evening)")
        return False
    
    # Monday before 10 AM = closed
    if day_of_week == 0 and current_hour < MARKET_OPEN_HOUR (22):
        logger.info("Market closed (Monday morning)")
        return False
    
    return True
```

### Where Implemented
1. **run() - line ~1817**: Check BEFORE connecting to FXCM
2. **check_signals() - line ~1403**: Check before each signal cycle

### Market Hours (UTC) - v5.10.4 FIXED
| Day | Open | Close | Notes |
|-----|------|-------|-------|
| Sunday | 21:00 | 21:00 | Opens with Tokyo session |
| Monday | 00:00 | 21:00 | Full week |
| Tuesday | 00:00 | 21:00 | |
| Wednesday | 00:00 | 21:00 | |
| Thursday | 00:00 | 21:00 | |
| Friday | 00:00 | 21:00 | Closes end of day |
| Saturday | CLOSED | CLOSED | |

### Time Conversion (MYT - GMT+8)
| UTC | MYT | Status |
|-----|-----|--------|
| Sun 21:00 | Mon 05:00 | **OPENS** |
| Fri 21:00 | Sat 05:00 | CLOSES |

---

## 6. Code Structure

### Main Class: Forexconnectclient

| Method | Line | Purpose |
|--------|------|---------|
| `run()` | ~1812 | Main trading loop entry |
| `is_market_open()` | 375 | Check market hours |
| `check_signals()` | 1399 | Main signal checking |
| `get_adaptive_signal()` | 918 | Generate signals |
| `place_order()` | ~1299 | Execute trades |
| `manage_positions()` | ~1250 | Trailing/SL management |
| `calculate_rsi()` | ~480 | RSI calculation |
| `calculate_atr()` | 544 | ATR calculation |
| `calculate_swing_points()` | ~490 | Find swing highs/lows |
| `get_recent_swing()` | 527 | Get latest swing level |

### Data Flow

```
H4 data (10 days)
    ↓ calculate_rsi() → RSI
    ↓ calculate_adx() → ADX, +DI, -DI
    ↓ calculate_swing_points() → SwingHigh, SwingLow

H1 data (5 days)
    ↓ calculate_rsi() → RSI
    ↓ calculate_atr() → ATR
    ↓ calculate_swing_points() → SwingHigh, SwingLow
```

---

## 7. Configuration Parameters

### Signal Thresholds (lines 158-214)
| Parameter | Value | Description |
|-----------|-------|-------------|
| RSI_PERIOD | 14 | RSI calculation period |
| RSI_LONG_CONFIRM | 40 | LONG RSI threshold |
| RSI_SHORT_CONFIRM | 60 | SHORT RSI threshold |
| COUNTER_TREND_DISTANCE_PIPS | 5.0 | Max distance for counter-trend |
| MEAN_REVERSION_THRESHOLD | 35.0 | Max distance for mean-reversion (normal) |
| MEAN_REVERSION_THRESHOLD | 50.0 | Max distance for mean-reversion (crash) |
| MAX_ENTRY_DISTANCE_PIPS | 15 | Max distance for breakout |
| CRASH_THRESHOLD | 200 | Distance to trigger crash recovery |

### Risk Parameters
| Parameter | Value | Description |
|-----------|-------|-------------|
| TP_PIPS | 20 | Take profit target |
| MIN_SL_PIPS | 25 | Minimum stop loss |
| ATR_SL_MULTIPLIER | 1.5 | ATR multiplier for SL |
| TRAIL_ACTIVATE_PIPS | 15 | Profit to activate trailing |
| TRAIL_STOP_PIPS | 5 | Trailing stop level |
| MAX_OPEN_POSITIONS | 3 | Maximum concurrent positions |
| POSITION_SIZE | 100000 | Units per trade |

### Market Hours (v5.10.3)
| Parameter | Value | Description |
|-----------|-------|-------------|
| MARKET_OPEN_HOUR | 21 | Sunday 21:00 UTC (opens with Tokyo) |
| MARKET_CLOSE_HOUR | 21 | Friday 21:00 UTC |
| TRADING_DAYS | [0,1,2,3,4] | Mon-Fri |

---

## 8. Troubleshooting Guide

### Common Issues

#### Issue: "Market closed" but it's Monday
**Cause**: Local timezone confusion
**Fix**: All times in code are UTC. Check `datetime.utcnow()`

#### Issue: No signals generated
**Check**:
1. Is price within signal thresholds?
2. Is RSI in correct range (40-60)?
3. Is trend direction correct (+DI > -DI for LONG)?
4. Check logs for `[MEAN-REV CHECK]` or `[COUNTER_CHECK]`

#### Issue: Position not opening
**Check**:
1. `railway logs | grep "order"` for order placement
2. Check "Demoaccounts often have trading disabled" warning
3. Verify account has trading permissions

#### Issue: Crash recovery triggering too often
**Check**: CRASH_THRESHOLD = 200 pips
- If market is volatile, consider increasing to 250

#### Issue: SL too tight/loose
**Check**:
- MIN_SL_PIPS = 25 (minimum floor)
- ATR_SL_MULTIPLIER = 1.5
- If ATR is small, SL = 25 (floor)
- If ATR is large, SL = ATR × 1.5

### Log Messages Reference

| Log Message | Meaning |
|--------------|---------|
| `[MEAN-REV CHECK]` | Checking mean-reversion signal |
| `[COUNTER_CHECK]` | Checking counter-trend signal |
| `[CRASH MODE]` | Using crash recovery fallback |
| `[SIGNAL] SHORT/ Lóng` | Signal generated |
| `Cooldown active` | Waiting 4 hours between same pair |
| `Max positions reached` | At 3 positions, skipping |
| `[ATR SL]` | Stop loss calculation |
| `Transition zone, waiting` | ADX < 25 or no clear signal |

### Debug Commands

```bash
# Check Railway logs
railway logs -s "forex-paper-trading" -e production -n 100

# Check specific pair signals
railway logs | grep "EUR/JPY"

# Check for errors
railway logs | grep ERROR

# Check deployment
railway deployment list
```

---

## 9. Deployment

### Railway Configuration
| Item | Value |
|------|-------|
| Service | forex-paper-trading |
| Environment | production |
| Deployment ID | See `railway deployment list` |

### Deployment Commands
```bash
# Deploy to Railway
railway up --service forex-paper-trading --environment production

# Check deployment status
railway logs -s "forex-paper-trading" -e production -n 50
```

### Version Strings
- Header: `LIVE TRADING - Hybrid Approach v5.10.3`
- Version log: `VERSION: v5.10.3 - MARKET HOURS CHECK`

---

## Appendix: Signal Detection Matrix

| Signal Type | Price | RSI (+DI/-DI) | Distance | Threshold |
|-------------|-------|---------------|----------|------------|
| Breakout LONG | > swing_high | >40, +DI>-DI | <15 pips | MAX_ENTRY_DISTANCE |
| Breakout SHORT | < swing_low | <60, -DI>+DI | <15 pips | MAX_ENTRY_DISTANCE |
| Counter SHORT | near swing_high | <60 | ≤5 pips | COUNTER_TREND |
| Counter LONG | near swing_low | >40 | ≤5 pips | COUNTER_TREND |
| Mean-Rev LONG | near swing_low | ignored | ≤35/50 pips | MEAN_REVERSION |
| Mean-Rev SHORT | near swing_high | ignored | ≤35/50 pips | MEAN_REVERSION |

---

**Document Version:** 1.0 | **Last Updated:** 2026-05-02 | **Status:** PRODUCTION