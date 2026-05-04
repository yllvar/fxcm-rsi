# Strategy Documentation

## Current Strategy: Hybrid Approach v5.10.5 (Nearest Swing Fix)

This document outlines the current live trading strategy and its evolution.

---

## Strategy Overview

**Name:** Hybrid Approach Strategy  
**Version:** 5.10.5 (Nearest Swing Fix)  
**Platform:** Railway (24/7 automated trading)  
**Broker:** FXCM Demo Account

---

## Core Logic

### 1. Connection Check
- Validates FXCM session before each loop
- Auto-reconnects if session is lost
- Keep-alive ping every 10 iterations

### 2. Hybrid Signal Generation (v5.0)
- **Price action as trigger** - Swing high/low breakouts
- **RSI as confirmation** - RSI > 40 (LONG) or RSI < 60 (SHORT)
- **DI as trend filter** - DI+ > DI- (LONG) or DI- > DI+ (SHORT)

### 3. Entry Distance Filter (v5.1)
- Skip trades if entry > 30 pips from swing point
- Based on backtest: entries <= 30 pips have 75-85% WR

### 4. Spread Check
- Skip orders when spread > 15 pips
- Warning when spread > 10 pips

### 5. Proper Trailing Stop (v5.3)
- At +15 pips: move SL to +5 pips (don't close)
- If price reaches +20 pips: TP HIT
- If price reverses to +5 pips: TRAILING SL HIT
- If price never reaches +15 pips: SL HIT at -20 pips

---

## Parameters (v5.3)

```python
# Hybrid Approach (v5.0)
RSI_LONG_CONFIRM = 40      # RSI > 40 for LONG confirmation
RSI_SHORT_CONFIRM = 60     # RSI < 60 for SHORT confirmation
SWING_LOOKBACK = 3         # Bars to look for swing points

# Entry Distance Filter (v5.1)
MAX_ENTRY_DISTANCE_PIPS = 30  # Maximum distance from swing point

# Trailing Stop (v5.3)
TRAIL_ACTIVATE_PIPS = 15   # Activate trailing at +15 pips
TRAIL_STOP_PIPS = 5        # Move SL to +5 pips when trailing

# Risk Management
TP_PIPS = 20               # Take profit
SL_PIPS = 20               # Stop loss
POSITION_SIZE = 100000     # 100K units
MAX_OPEN_POSITIONS = 3     # Max 3 positions

# Session Filter (DISABLED in v5.0)
SESSION_FILTER_ENABLED = False  # Trade all sessions

# Regime Detection (for logging only)
ADX_STRONG_TREND = 40
ADX_RANGE = 25
```

---

## ⚠️ Key Discoveries

### 1. RSI is Lagging (v5.0)

**RSI is a lagging indicator by design:**
- Derived from price, not direct
- Smoothed (14-period moving average)
- RSI extremes (30/70) produced ZERO trades in backtest
- RSI mid-range (40-60) has higher win rate (75-85%)

**Solution:** Use RSI as confirmation, not trigger.

### 2. Entry Distance Matters (v5.1)

**Swing point detection issue:**
- Swing points require 3 bars on each side to confirm
- In strong trends, no new swing points are confirmed
- Old swing points become stale (44 bars = 7.3 days old)
- Entry signals trigger when price is 50-70 pips above swing point

**Solution:** Skip trades if entry distance > 30 pips from swing point.

### 3. Trailing Stop Was Not Trailing (v5.3)

**Previous behavior:**
- At +15 pips: CLOSE position immediately
- Trades never reached TP at +20 pips
- Result: +15 pips max, missed potential +20 pips

**Solution:** At +15 pips, move SL to +5 pips (don't close).

---

## Risk Management

| Component | Value |
|-----------|-------|
| Take Profit | +20 pips |
| Stop Loss | -20 pips |
| Trailing Activation | +15 pips |
| Trailing SL Level | +5 pips |
| Max Positions | 3 |
| Entry Distance Limit | 30 pips |

---

## Trading Pairs

| Pair | Strategy | Backtest Win% | Backtest Pips |
|------|----------|---------------|---------------|
| EUR/JPY | Hybrid | 76.5% | +1720 (combined) |
| GBP/JPY | Hybrid | 76.5% | +1720 (combined) |
| AUD/JPY | Hybrid | 76.5% | +1720 (combined) |

---

## Performance (Backtest: 90 days)

**Hybrid Approach Comparison:**
| Approach | Trades | Win Rate | Total Pips |
|----------|--------|----------|------------|
| RSI 30/70 (old) | 0 | N/A | N/A |
| Professional RSI | 160 | 76.2% | +1680 |
| **Hybrid (v5.0)** | **162** | **76.5%** | **+1720** |

---

## Version History

| Version | Date | Key Changes |
|---------|------|-------------|
| **5.3** | **Apr 17, 2026** | **Proper Trailing Stop** |
| | | - At +15 pips: move SL to +5 pips (don't close) |
| | | - Allows trades to reach TP at +20 pips |
| | | - Worst case after trailing: +5 pips |
| **5.1** | Apr 16, 2026 | Entry Distance Filter |
| | | - Skip trades if entry > 30 pips from swing point |
| | | - Based on backtest: entries <= 30 pips have 75-85% WR |
| **5.0** | Apr 16, 2026 | Hybrid Approach |
| | | - Price action as trigger |
| | | - RSI as confirmation (40/60) |
| | | - DI as trend filter |
| | | - Session filter DISABLED |
| **4.1** | Apr 15, 2026 | Session Filter - Tokyo Session Only |
| **4.0** | Apr 14, 2026 | Level Hunter - remove trend filter |
| 3.5.2 | Apr 11, 2026 | Spread protection, SL fix |
| 3.5.1 | Apr 11, 2026 | Auto-reconnect, retry |
| 3.5.0 | Apr 10, 2026 | ADX 40/25, 100K |
| 3.4 | Apr 10, 2026 | Bar Close, Trailing |
| 3.3 | Apr 10, 2026 | Removed SMA pullback |
| 3.2 | Apr 10, 2026 | Removed NZD/USD |
| 3.1 | Apr 9, 2026 | S/R + Fibonacci |
| 3.0 | Apr 9, 2026 | Adaptive regime |