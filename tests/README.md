# Live Trading Test Suite

## Test Files

### 1. `tests/test_live_trading.py`
Unit tests for the live trading algorithm.

```bash
python -m pytest tests/test_live_trading.py -v
```

**Covers:**
- RSI calculation (oversold, overbought, neutral)
- Trend detection (UP, DOWN, NEUTRAL)
- Signal logic (LONG/SHORT conditions)
- Order execution (pip calculations)
- Data integrity (completed bar usage)
- Edge cases (NaN handling, cooldown)

### 2. `tests/verify_live_trading.py`
Live verification against real FXCM data.

```bash
python tests/verify_live_trading.py
```

**Verifies:**
- RSI calculation matches Railway
- D1 trend detection matches Railway
- Signal logic is correct
- Uses COMPLETED bar (not current bar)

## Test Results

```
25 tests passed ✓

TestRSICalculation:
  ✓ test_rsi_oversold
  ✓ test_rsi_overbought
  ✓ test_rsi_neutral
  ✓ test_rsi_known_values

TestTrendDetection:
  ✓ test_uptrend_detection
  ✓ test_downtrend_detection
  ✓ test_neutral_trend_mixed
  ✓ test_trend_requires_all_three

TestSignalLogic:
  ✓ test_long_signal_valid
  ✓ test_long_signal_invalid_trend
  ✓ test_short_signal_valid
  ✓ test_short_signal_invalid_trend
  ✓ test_no_signal_rsi_neutral
  ✓ test_boundary_values

TestOrderExecution:
  ✓ test_pip_calculation_jpy
  ✓ test_pip_calculation_non_jpy
  ✓ test_entry_price

TestDataIntegrity:
  ✓ test_completed_bar_usage
  ✓ test_minimum_data_requirements
  ✓ test_data_sorting

TestEdgeCases:
  ✓ test_no_position_no_trade
  ✓ test_cooldown_prevents_duplicate_trades
  ✓ test_rsi_extreme_values
  ✓ test_nan_handling

TestIntegration:
  ✓ test_full_signal_flow
```

## Verification Against Railway

| Check | Local | Railway | Match |
|-------|-------|---------|-------|
| GBP/USD RSI | 35.80 | 35.80 | ✓ |
| GBP/USD D1 Trend | DOWN | DOWN | ✓ |
| USD/JPY RSI | 80.23 | 80.23 | ✓ |
| USD/JPY D1 Trend | NEUTRAL | NEUTRAL | ✓ |
| Signal Decision | No signal | No signal | ✓ |

## Critical Logic Verified

### 1. RSI Uses Completed Bar
```python
# CORRECT: Use completed bar (iloc[-2])
previous = df.iloc[-2]
rsi_value = previous['RSI']

# WRONG: Using current bar (iloc[-1])
# This would give different RSI and potentially wrong signals
```

### 2. D1 Trend Requires ALL 3 Bars
```python
# CORRECT: All 3 must be on same side
if all(recent['Close'] > recent['SMA']):
    return 'UP'
elif all(recent['Close'] < recent['SMA']):
    return 'DOWN'
else:
    return 'NEUTRAL'

# WRONG: Using average or majority
# This would give wrong trend signals
```

### 3. Signal Requires Both Conditions
```python
# LONG: RSI < 30 AND D1 = UP
if rsi < 30 and trend == 'UP':
    return 'LONG'

# SHORT: RSI > 70 AND D1 = DOWN
if rsi > 70 and trend == 'DOWN':
    return 'SHORT'
```

## Running Tests

```bash
# Unit tests
python -m pytest tests/test_live_trading.py -v

# Live verification
python tests/verify_live_trading.py

# Both
python -m pytest tests/test_live_trading.py -v && python tests/verify_live_trading.py
```

## What We're Testing For

1. **RSI Calculation**
   - Oversold detection (< 30)
   - Overbought detection (> 70)
   - Neutral zone (30-70)
   - Boundary values (exactly 30, exactly 70)

2. **Trend Detection**
   - UP: All 3 D1 bars > SMA(20)
   - DOWN: All 3 D1 bars < SMA(20)
   - NEUTRAL: Mixed

3. **Signal Logic**
   - LONG requires: RSI < 30 AND D1 UP
   - SHORT requires: RSI > 70 AND D1 DOWN
   - Skip if trend doesn't match

4. **Order Execution**
   - TP/SL: 10 pips from entry
   - JPY pairs: pip = 0.01
   - Non-JPY pairs: pip = 0.0001

5. **Data Integrity**
   - Use completed H4 bar
   - Minimum bars for RSI (15)
   - Minimum bars for SMA (20)
   - Data sorted by time

6. **Edge Cases**
   - No duplicate trades (4-hour cooldown)
   - Position exists check
   - NaN handling
   - Extreme RSI values (0, 100)