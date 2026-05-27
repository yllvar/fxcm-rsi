# v79: M15 Swing Break Filter Investigation

## Problem Statement

On 2026-05-27 14:50-14:55, v6.29 opened 3 correlated JPY SHORT trades (EUR/JPY at 185.474,
GBP/JPY at 214.033, AUD/JPY at 113.677) within 20 seconds. All three entered during a
synchronized JPY selloff (crash candle) that broke every M5 swing simultaneously.
The algorithm treated each broken swing as an independent signal, but all three
were the same market event: a single 14:55 selloff hitting M5 swing levels that
happened to be at the day's low.

**Root cause:** M5 break detection alone cannot distinguish a genuine trend breakout
from crash-spike noise. Both appear as "recently broken swings with volume > 500."

## Investigation Summary

Three approaches were tested to filter out noise breaks:

| Approach | Description | Filter Rate |
|---|---|---|
| **A** | Post-break next-bar close confirmation + LIMIT at swing | -55% |
| **C** | M30 swing break alignment (closed below) | -92% |
| **M15 hybrid** | M15 swing break alignment at various lookbacks | -75-92% |

### Data

- 30 days M5 bars per pair (EUR/JPY, GBP/JPY, AUD/JPY)
- Swing detection: production method (neighbors-only, trailing-edge)
- TP/SL: 20p fixed, MARKET entry at break-bar close
- Volume filter: >500 ticks (same as production)

## Results

### M15 4h Lookback — Winner (consistent across all 3 pairs)

| Metric | AUD/JPY | EUR/JPY | GBP/JPY | **Average** |
|--------|---------|---------|---------|-------------|
| Baseline WR | 51.2% | 40.5% | 49.1% | **46.9%** |
| M15 4h WR | 67.4% | 71.7% | 67.2% | **68.8%** (+21.9pp) |
| PF | 2.1 | 2.5 | 2.1 | **2.2** |
| Trades | 91 | 48 | 60 | **66** |
| Filter rate | -84% | -92% | -91% | **-89%** |

### M15 2h and 3h Lookback

| Filter | Avg WR | Avg Δ | Trades | Filter |
|--------|--------|-------|--------|--------|
| M15 2h broken | 60.5% | +13.6pp | 77 | -87% |
| M15 3h broken | 59.7% | +12.8pp | 75 | -87% |

### M30 Closed Below — Inconsistent Across Pairs

| Pair | WR | WR Δ |
|------|-----|------|
| AUD/JPY | 64.0% | +12.8pp |
| EUR/JPY | 31.9% | **-8.6pp** |
| GBP/JPY | 47.5% | -1.6pp |

M30 alignment does NOT work universally. EUR/JPY gets worse with M30 filter.

### Volume Standalone — Weak

| Filter | Avg WR | Avg Δ |
|--------|--------|-------|
| Vol > 2500 | 49.2% | +2.2pp |
| Vol > 5000 | 57.1% | +10.2pp |

Volume alone provides marginal improvement. High volume trades are noisy.

### Approach A (Post-break Confirmation + LIMIT) — Previous Data

Tested on EUR/JPY only with earlier data. Avg WR improvement: +4.1pp to 45.7%.
All 3 failed trades would have been blocked. Not retested on all 3 pairs.

### Combined Filters — Not Worth It

| Filter | Avg WR | Avg Trades |
|--------|--------|------------|
| M15 4h + vol>1000 | 69.7% | 59 |
| M15 3h + vol>1000 | 63.5% | 65 |

Adding volume to the M15 filter barely changes WR while losing 10-15% of trades.

## Implementation Plan

### Condition to Add (M15 4h Swing Break)

```
Before entering any M5 swing break trade:
  1. Fetch M15 data (resample from M5)
  2. Detect M15 swing lows using 4h lookback (16 M15 bars)
  3. Find the nearest M15 swing low before current time
  4. Check if it has been broken:
     - Any M15 bar with Low < SwingLow since swing formation
     - This is a WICK break (don't require close below)
  5. If NOT broken → block SHORT signal (M15 level hasn't been broken yet)
```

### Why "Wick Break" Not "Close Below"

- M30 requires close below because M30 bars are 30 min — a close-below filters extreme noise
- M15 4h swings form infrequently (~1-2/day). A wick break is sufficient because:
  - The 4h lookback filters to only SIGNIFICANT M15 swings
  - If price has touched below the level, market has already "tested" it
  - WR is 68.8% with wick — no reason to require closer

### What Changes in `get_adaptive_signal()`

```python
# Inside get_adaptive_signal(), after M5 break detection:
# If SHORT signal detected:
df_m15 = get_m15_data(instrument)
m15_swing_low, m15_swing_time = get_nearest_m15_swing_low(df_m15, lookback_bars=16)
if m15_swing_low is not None:
    after_m15 = df_m15.loc[m15_swing_time:]
    m15_broken = after_m15['Low'].min() < m15_swing_low if len(after_m15) > 1 else False
    if not m15_broken:
        # M15 level hasn't been broken yet — block SHORT
        continue  # no signal
```

### Trade Count Impact

- Current v6.29: ~600 signals/month per pair → ~200/month after H4+H1 filters + cooldown
- With M15 4h filter: ~50-90/month per pair → ~20-30/month after filters + cooldown
- Across 3 pairs: ~60-90 trades/month total (1.5-2 per trading day)

This is a premium-signal strategy. Fewer trades, higher WR. Trade management is unchanged.

## Edge Cases

### 1. M15 swing formed but never broken
If the nearest M15 swing has never been broken in the current dataset, price is in
an M15 uptrend. SHORT signals are blocked until M15 confirms a downtrend.

### 2. No M15 swing found
If there's no M15 swing data (first few hours of trading), default to no filter
(allow signal). The first M15 swing typically forms within 2-4 hours of data.

### 3. M15 data unavailable (API failure)
If M15 data cannot be fetched, default to no filter. The H4 DI + H1 trend filters
still provide protection.

### 4. Same-pair correlated entries
M15 filter alone does NOT prevent simultaneous entries across pairs. A JPY-wide
event that breaks M15 levels on all 3 pairs simultaneously would still fire all 3.
The filter ensures the trades are in M15-confirmed trends, but the correlation
risk remains. Consider per-pair or per-asset-class cooldown to mitigate.

## Files Changed

### `live_trading_production.py`

**Addition:**
- `get_m15_data()` — resample M5 to M15, detect swings with 4h lookback
- M15 break check in `get_adaptive_signal()` — block SHORT if M15 swing unbroken
- (LONG side symmetrical when implemented)

**What does NOT change:**
- MARKET entry (no LIMIT/pending reintroduced)
- H4 DI filter
- H1 6-bar trend filter
- H1 RSI gates
- P1 distance filter
- Cooldown
- Bar dedup

## Verification

1. Unit test: M15 4h swing detection on 7 days of EUR/JPY data
2. Forward test: Run on Railway for 7 days, compare signal count vs v6.29
3. Backtest: Run simulation on all 3 pairs with M15 filter active
4. Monitor: Log "[M15 BREAK]" message when filter blocks a signal
