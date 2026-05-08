# v6.8 Test Plan: H1 Strategy vs 15m Swing-Break Strategy
## Goal: Determine which strategy reliably captures 20-pip moves

---

## 1. Current State (v6.7 — H1)

| Parameter | Value |
|-----------|-------|
| Timeframe | H1 |
| Swing detection | Neighbor comparison on H1 |
| Signal | MR/BO at swing level → REVERSED |
| Trend filter | H4 6-bar close comparison |
| RSI gates | SHORT >40, LONG <60 |
| P1 filter | Skip distance <5p from swing |
| TP/SL | Fixed 20/25 |
| Cooldown | 30 min |
| Position limit | 3 global |
| Signal reversal | ON (enters opposite of detected) |

### Known issues
- Position-counting bug: SL/TP orders counted toward MAX_OPEN_POSITIONS (currently blocks all new entry)
- H1 swings are slow → may miss fast 20-pip moves on 15m
- Complex logic (trend filter, RSI, reversal) may cancel out valid signals

---

## 2. Proposal: Simple 15m Swing-Break Strategy

### Core Logic

```
For each M15 bar:
  1. Find the nearest swing high and swing low (neighbor comparison on 15m data)
  2. Check if price is within 15p of either swing level
  3. Check candle close confirmation:
     - LONG: price dipped below swing_low, M15 candle CLOSED above swing_low
     - SHORT: price spiked above swing_high, M15 candle CLOSED below swing_high
  4. If confirmed → enter opposite of the swing test:
     - Swing_low tested → LONG (expect bounce)
     - Swing_high tested → SHORT (expect rejection)
  5. SL = 25p, TP = 20p
```

### No trend filter, no RSI, no P1 filter, no reversal

| Parameter | Value |
|-----------|-------|
| Timeframe | M15 |
| Swing detection | Neighbor comparison on M15 (same `calculate_swing_points`) |
| Signal | Candle close rejection at swing level |
| Trend filter | NONE |
| RSI gates | NONE |
| P1 filter | NONE |
| Entry threshold | Within 15p of swing level |
| TP/SL | Fixed 20/25 |
| Cooldown | 30 min |
| Position limit | 3 global |
| Signal reversal | OFF |

---

## 3. Test Design

### 3a. Common Setup (both strategies)

- Data: M15 (30 days) for EUR/JPY, GBP/JPY, AUD/JPY
- SL = 25 pips fixed
- TP = 20 pips fixed
- Cooldown = 30 minutes between signals on same pair
- Global position limit = 3
- Fill simulation: LIMIT_ENTRY at swing level, check subsequent bars for fill + TP/SL
- Spread cost: 1.5 pips per trade

### 3b. v6.7 H1 Strategy Test

Reuse the existing `backtest_v67.py` pattern:
- Fetch H1 data for signals
- Apply trend filter, RSI gates, P1 filter, reversal
- Same SL/TP/cooldown/position limits

### 3c. Simple 15m Swing-Break Strategy Test

New test script:
- Fetch M15 data
- Compute swings on M15 (neighbor comparison)
- For each M15 bar:
  - Find nearest swing high/low
  - Check if current candle's high/low touches the swing level
  - Check if candle close is on the opposite side (rejection)
  - If confirmed → enter
- Apply cooldown, position limit, SL/TP

### 3d. Metrics

| Metric | How it's calculated |
|--------|---------------------|
| Total trades | Count of all fills |
| Win rate | TP hits / total trades |
| Net PnL (pips) | Sum of (TP - spread) for wins, (-SL - spread) for losses |
| Profit factor | Gross wins / gross losses |
| Max consecutive losses | Longest losing streak |
| Avg win / avg loss | Average gain/loss per winning/losing trade |
| Capture rate | Trades that hit TP / total 20p+ moves available |

---

## 4. What Each Test Answers

| Test | Question |
|------|----------|
| v6.7 H1 (with reversal) | Does reversing the signal fix the live losses? |
| Simple 15m Swing-Break | Can a simpler strategy outperform complex logic? |
| H1 vs 15m comparison | Which timeframe produces better signal quality? |
| With/without reversal | Is reversal a genuine fix or just compensating for broken logic? |

---

## 5. Variables to Test Within Simple 15m Strategy

| Variable | Values |
|----------|--------|
| Entry threshold | 15p, 25p, 35p |
| Confirmation required | Touch only, Touch + close, Touch + 2 closes |
| Swing age | Any swing, swings > 3 bars old only |
| Cooldown | 0, 15, 30 min |
| SL/TP | 20/25, 15/20, 25/30 |

---

## 6. Execution Plan

| Step | Action | Output |
|------|--------|--------|
| 1 | Fix position-counting bug in v6.7 (skip SL/TP orders in get_open_positions) | System can trade again |
| 2 | Run v6.7 H1 backtest (30 days, 3 pairs) | Baseline results |
| 3 | Build simple M15 swing-break backtest | New strategy results |
| 4 | Compare both strategies head-to-head | Decision data |
| 5 | Report results | Recommendation |

---

## 7. Expected Outcome

If the simple 15m swing-break outperforms v6.7 H1 (with or without reversal), it suggests the complex logic (trend filter, RSI, P1, 35p threshold) is adding noise, not signal.

If v6.7 H1 with reversal outperforms simple 15m, then the reversal was the correct fix and the original signal logic was inverted.

If neither works — the approach of entering at swing levels may not have an edge on these pairs with any configuration.
