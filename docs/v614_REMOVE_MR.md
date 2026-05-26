# v6.14: Remove Mean Reversion Signals

**Status:** Planning — NOT implemented.  
**Target:** v6.14 — pure breakout (BO) strategy.  
**Prepared:** May 26, 2026  

---

## 1. Motivation

On May 24-25, 2026 (first 24h of a new trading week), 3 closed MR MARKET trades resulted in 0 wins (0% WR). While N=3 is too small to be conclusive, LIMIT (BO) entries maintained their expected 67% WR over the same period. The MR signals add complexity without proven resilience.

Removing MR simplifies the strategy to pure breakout signals only, eliminates the need for MARKET-order execution, and leaves a single entry method (LIMIT) with a single signal path per direction.

---

## 2. Current Architecture

### 2a. Signal Flow

```
get_adaptive_signal() → level_type string → place_order()
                                                 │
                    ┌────────────────────────────┤
                    │                            │
            is_bo=True (BO)               is_bo=False (MR)
                    │                            │
              LIMIT entry                   MARKET entry
         (line 714-723)                  (line 724-727)
```

### 2b. The Four `level_type` Values

| `level_type` | Signal | Entry | Entry Method |
|---|---|---|---|
| `'SWING_HIGH_REJECTION'` | MR SHORT | At swing_high when price below it | **MARKET** |
| `'SWING_LOW_BOUNCE'` | MR LONG | At swing_low when price above it | **MARKET** |
| `'SWING_LOW_BREAK'` | BO SHORT | Below swing_low (breakout) | LIMIT |
| `'SWING_HIGH_BREAK'` | BO LONG | Above swing_high (breakout) | LIMIT |

### 2c. The Key Differentiator

```python
# Line 711
is_bo = level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')
use_limit = is_bo and entry_level is not None
```

MR level types (`'SWING_HIGH_REJECTION'`, `'SWING_LOW_BOUNCE'`) produce `is_bo = False`, routing to the MARKET branch (lines 724-727). This line needs **zero changes** — after MR detection is removed, those two `level_type` values will never be generated.

---

## 3. Changes in `live_trading_production.py`

### 3a. Constant Rename (Line 78)

```python
# BEFORE (line 78):
MEAN_REVERSION_THRESHOLD = 35.0  # Mean-reversion within 35 pips of swing level

# AFTER:
MAX_BO_DISTANCE_PIPS = 35.0  # Max distance from swing level for BO signals
```

**Why rename, not delete:** This constant is also used as the distance cap for BO signals on lines 575 and 606. If removed, BO entries would fire at any distance from the swing level (potentially 100+ pips away). Renaming reflects its actual role.

### 3b. Module Docstring (Lines 1-9)

```python
# BEFORE:
"""
LIVE TRADING - Hybrid Approach v6.9 (For Railway)
Mean reversion + breakout signals on H1 data.
BO: LIMIT entries at swing level. MR: MARKET entries.
"""

# AFTER:
"""
LIVE TRADING - Breakout Strategy v6.14 (For Railway)
Breakout-only signals on H1 data.
BO: LIMIT entries at swing level.
"""
```

### 3c. Class Docstring (Line 91)

```python
# BEFORE:
class RSILiveTrader:
    """
    Hybrid MR + BO strategy on H1 data
    """

# AFTER:
class RSILiveTrader:
    """
    Breakout-only strategy on H1 data
    """
```

### 3d. Startup Log Lines (Lines 121, 155, 157)

```python
# BEFORE (line 121):
logger.info(f"HYBRID APPROACH v{VERSION} - MR + Breakout")

# AFTER (line 121):
logger.info(f"BO STRATEGY v{VERSION} - Breakout Only")
```

```python
# BEFORE (line 155):
logger.info(f"  - Order type: BO=LIMIT, MR=MARKET")

# AFTER (line 155):
logger.info(f"  - Order type: BO=LIMIT only")
```

```python
# BEFORE (line 157):
logger.info(f"VERSION: v{VERSION} - MR + Breakout")

# AFTER (line 157):
logger.info(f"VERSION: v{VERSION} - Breakout Only")
```

### 3e. Signal Detection Docstring (Lines 377-391)

```python
# BEFORE:
        """
        Get signal based on HYBRID APPROACH (v6.7)
        
        4 signal paths, checked in priority order:
        1. MR SHORT at swing_high — RSI > 65
        2. BO SHORT below swing_low — RSI < 60
        3. MR LONG at swing_low — RSI < 35
        4. BO LONG above swing_high — RSI > 40
        
        Trend filter: 6 H1 bars, close-vs-first (≥4 above = uptrend, ≤2 above = downtrend)
        Entry: MARKET at bid (SHORT) or ask (LONG)
        TP: 20 pips, SL: 25 pips fixed
        
        Returns: (signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips)
        """

# AFTER:
        """
        Get breakout signal (v6.14)
        
        2 signal paths, checked in priority order:
        1. BO SHORT below swing_low — RSI < 60
        2. BO LONG above swing_high — RSI > 40
        
        Trend filter: 6 H1 bars, close-vs-first (≥4 above = uptrend, ≤2 above = downtrend)
        Entry: LIMIT at swing level + half-spread buffer
        TP: 20 pips, SL: 20 pips fixed
        
        Returns: (signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips)
        """
```

### 3f. Delete MR SHORT Detection Block (Lines 557-567)

Delete these 11 lines entirely:

```python
        # MR SHORT at nearest swing_high (skip if in uptrend)
        if nearest_high is not None and not recent_uptrend:
            dist_to_high = abs(current_price - nearest_high) / pip_mult
            if dist_to_high <= MEAN_REVERSION_THRESHOLD:
                if rsi_value > 65:
                    signal = 'SHORT'
                    entry_level = nearest_high
                    level_type = 'SWING_HIGH_REJECTION'
                    best_dist = dist_to_high
                else:
                    logger.info(f"{instrument}: [RSI GATE] MR SHORT blocked - RSI {rsi_value:.1f} <= 65")
```

### 3g. Delete MR LONG Detection Block (Lines 586-598)

Delete these 13 lines entirely:

```python
        # MR LONG at nearest swing_low (skip if in downtrend)
        if nearest_low is not None and not recent_downtrend:
            dist_to_low = abs(current_price - nearest_low) / pip_mult
            if dist_to_low <= MEAN_REVERSION_THRESHOLD:
                if rsi_value < 35:
                    is_better = signal is None or dist_to_low < best_dist
                    if is_better:
                        signal = 'LONG'
                        entry_level = nearest_low
                        level_type = 'SWING_LOW_BOUNCE'
                        best_dist = dist_to_low
                else:
                    logger.info(f"{instrument}: [RSI GATE] MR LONG blocked - RSI {rsi_value:.1f} >= 35")
```

### 3h. Update Comment and Delete MARKET Entry Path (Lines 710-727)

```python
# BEFORE (lines 710-727):
            # BO → LIMIT at swing level, MR → MARKET at current price
            is_bo = level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')
            use_limit = is_bo and entry_level is not None

            if use_limit:
                spread = offer.ask - offer.bid
                buffer = max(pip_mult * 0.5, spread * 0.5)
                if direction == 'LONG':
                    entry_price = entry_level + buffer
                else:
                    entry_price = entry_level - buffer
                order_type = fxcorepy.Constants.Orders.LIMIT_ENTRY
                label = "LIMIT"
                logger.info(f"  Spread buffer: +{buffer / pip_mult:.1f}p (spread={spread / pip_mult:.1f}p, half={spread * 0.5 / pip_mult:.1f}p)")
            else:
                entry_price = offer.ask if direction == 'LONG' else offer.bid
                order_type = fxcorepy.Constants.Orders.MARKET_OPEN
                label = "MARKET"

# AFTER (lines 710-722):
            # BO → LIMIT at swing level
            is_bo = level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')
            use_limit = is_bo and entry_level is not None

            if use_limit:
                spread = offer.ask - offer.bid
                buffer = max(pip_mult * 0.5, spread * 0.5)
                if direction == 'LONG':
                    entry_price = entry_level + buffer
                else:
                    entry_price = entry_level - buffer
                order_type = fxcorepy.Constants.Orders.LIMIT_ENTRY
                label = "LIMIT"
                logger.info(f"  Spread buffer: +{buffer / pip_mult:.1f}p (spread={spread / pip_mult:.1f}p, half={spread * 0.5 / pip_mult:.1f}p)")
```

**Note:** The `is_bo` and `use_limit` variables remain. `is_bo` is still used later at line 780 for `pending_limits` tracking. The `else` branch (lines 724-727) is deleted.

### 3i. Update Startup Config Log (Line 1298)

```python
# BEFORE (line 1298):
logger.info(f"  MEAN_REVERSION_THRESHOLD: {MEAN_REVERSION_THRESHOLD}")

# AFTER (line 1298):
logger.info(f"  MAX_BO_DISTANCE_PIPS: {MAX_BO_DISTANCE_PIPS}")
```

### 3j. Rename All References (BO Distance Caps Only)

Two lines use the constant as a BO distance cap — these need the renamed variable:

- **Line 575** (`dist_to_low_break <= MEAN_REVERSION_THRESHOLD`) → `dist_to_low_break <= MAX_BO_DISTANCE_PIPS`
- **Line 606** (`dist_to_high_break <= MEAN_REVERSION_THRESHOLD`) → `dist_to_high_break <= MAX_BO_DISTANCE_PIPS`

---

## 4. Changes in Test Files

### 4a. `tests/test_v63.py`

| Lines | Change |
|-------|--------|
| 16-17 | Remove `MEAN_REVERSION_THRESHOLD` from import (only needed if constant removed — if renamed, update import) |
| 106-151 | Delete `class TestPath1_MR_SHORT` (4 tests) |
| 192-226 | Delete `class TestPath3_MR_LONG` (4 tests) |
| 564-570 | Update boundary tests to use new constant name |
| 720-727 | Update constant validation test |

### 4b. `tests/test_v62.py`

| Lines | Change |
|-------|--------|
| 17 | Update import of renamed constant |
| 88-89 | Update constant validation |
| 223-237 | Update within/outside threshold tests |
| 239-269 | Delete MR SHORT/LONG signal firing tests |

### 4c. `tests/test_v67_gap_coverage.py`

| Lines | Change |
|-------|--------|
| 17 | Update import |
| 123 | Change `assert ltype in ('SWING_HIGH_REJECTION', 'SWING_LOW_BREAK')` → `assert ltype in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')` |
| 132 | Change `assert ltype in ('SWING_LOW_BOUNCE', 'SWING_HIGH_BREAK')` → `assert ltype in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')` |
| 219 | Update default mock from `'SWING_HIGH_REJECTION'` to `'SWING_HIGH_BREAK'` |
| 262, 334, 350, 364 | Update mock return values |

### 4d. `tests/test_v69_double_limit_fix.py`

| Lines | Change |
|-------|--------|
| 17 | Update import |
| 234 | Update MARKET order test → LIMIT order test |

### 4e. `tests/test_v691_double_limit_fix_v2.py`

| Lines | Change |
|-------|--------|
| 17 | Update import |
| 252 | Update MARKET order test |

### 4f. `tests/test_v692_limit_lifecycle.py`

| Lines | Change |
|-------|--------|
| 200 | Change `level_type='SWING_HIGH_REJECTION'` to `level_type='SWING_HIGH_BREAK'` |

---

## 5. What Stays (No Changes Needed)

| Feature | Lines | Why |
|---------|-------|-----|
| P1 filter | 476-486 | Shared guard (distance-to-nearest-swing < 2p) |
| Trend filter | 538-553 | Shared guard for both MR and BO |
| BO SHORT detection | 569-584 | Stays as-is |
| BO LONG detection | 600-615 | Stays as-is |
| BO level exhaustion | 932-946 | BO-only guard, already excluded MR |
| `pending_limits` tracking | 780-788 | Only fires when `use_limit` is True |
| Orphan LIMIT cleanup | 674-708 | Safety-net for all order types |
| SL/TP calculation | 729-736 | Identical for all signals |
| Cooldown tracking | — | Global per-instrument, not signal-specific |

---

## 6. Deployment Steps

```
1. git checkout -b feature/remove-mr
2. Apply all changes from Section 3 (production code)
3. Run existing BO-only tests:
   python -m pytest tests/test_v69_double_limit_fix.py -v
   python -m pytest tests/test_v691_double_limit_fix_v2.py -v
   python -m pytest tests/test_v692_limit_lifecycle.py -v
4. Update/delete MR test classes (Section 4)
5. Run full test suite:
   python -m pytest tests/ -v
6. git commit -m "v6.14 Remove Mean Reversion signals"
7. Deploy to Railway
8. Verify:
   - Startup log shows "BO STRATEGY v6.14"
   - No MARKET orders appear in trade log
   - LIMIT entries only (all signal paths)
   - WR monitoring continues
```

---

## 7. Side Effects Assessment

| Effect | Impact | Mitigation |
|--------|--------|------------|
| Fewer total signals | ~50% reduction (MR was ~half of signals) | Expected — focus on quality over quantity |
| Fewer trades/week | MR was ~6 trades/day across 3 pairs | BO-only is ~3-6/day; within profitable range |
| No MARKET entry exposure | Eliminates slip on entry | Positive — LIMIT fills at known price |
| `MAX_BO_DISTANCE_PIPS` still caps BO at 35p | BO won't fire beyond 35p from swing | Same behavior as before, no change |
| Remaining signal detection simpler | 2 paths instead of 4 | Easier to debug and maintain |

---

## 8. Rollback

If WR drops below 50% over 2+ weeks:

```
1. git revert HEAD
2. Deploy to Railway
3. Monitor for 1 week
```

---

*This document is a planning reference. No code changes have been implemented yet. Current production version: v6.13.*
