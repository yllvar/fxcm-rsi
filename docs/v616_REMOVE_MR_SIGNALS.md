# v6.16: Remove Mean Reversion Signal Paths

**Status:** Implemented and Deployed May 26, 2026
**Version:** v6.16
**Change:** Remove MR_SHORT (Path 1) and MR_LONG (Path 3) — keep only breakout signals

---

## 1. Motivation

Investigation of all 15 trades (May 24-26, 2026) via FXCM API reconstructed each trade's signal path:

### MR_SHORT Performance: 0% WR (0 Wins, 3 Losses, 1 Open)

| TID | Pair | RSI | H1 +DI | H1 -DI | Alignment | Outcome |
|-----|------|-----|--------|--------|-----------|---------|
| 224845957 | GBP/JPY | 69.7 | 38.5 | 22.9 | AGAINST | LOSS |
| 224845991 | EUR/JPY | 70.4 | 28.6 | 14.3 | AGAINST | LOSS |
| 224846422 | GBP/JPY | 71.3 | 41.0 | 22.4 | AGAINST | LOSS |
| 224861935 | AUD/JPY | 69.1 | 30.3 | 12.5 | AGAINST | OPEN (-8.7p) |

**Common pattern:**
1. H1 DI shows strong bullish trend (+DI 2-3x -DI)
2. 6-bar H1 filter says neutral (2-3/6 above first close) — does NOT classify as uptrend
3. MR_SHORT fires at swing_high with RSI > 65
4. **MARKET order** fills at current bid (no LIMIT delay)
5. Immediate entry against trend → SL hit

**Root cause:** MR_SHORT uses MARKET order — fills at the worst moment (top of swing, into strong trend). RSI > 65 in a strong trend is a sign of trend strength, not reversal.

### MR_LONG Performance: Never Fired
No trade in the 15-trade sample had RSI < 35 (the MR_LONG condition). This path is effectively dead code.

### BO Signal Performance: 1 WIN, 0 Losses (v6.15 only)

| TID | Pair | Signal | Entry | Alignment | Outcome |
|-----|------|--------|-------|-----------|---------|
| 224859234 | EUR/JPY | BO_LONG | LIMIT at swing - 1p | WITH | WIN (+$126.88) |

BO signals use **LIMIT orders** — the fill requires price to pull back to the swing level. This provides natural trend alignment: a BO LONG only fills if price pulls back below the breakout, selecting for continuation entries.

---

## 2. What Changes

### In `get_adaptive_signal()` (Lines 379-626)

**Remove:** Lines 560-571 (MR SHORT path)
```python
# MR SHORT at nearest swing_high (skip if in uptrend)
if nearest_high is not None and not recent_uptrend:
    ...
```

**Remove:** Lines 589-601 (MR LONG path)
```python
# MR LONG at nearest swing_low (skip if in downtrend)
if nearest_low is not None and not recent_downtrend:
    ...
```

**Keep:** Lines 572-587 (BO SHORT path) — unchanged
**Keep:** Lines 603-618 (BO LONG path) — unchanged

**Simplify `is_better` logic:** With only BO paths remaining, there are only 2 signal paths (different directions). They cannot conflict with each other because:
- BO_SHORT checks `current_price < nearest_low`
- BO_LONG checks `current_price > nearest_high`
- Both conditions cannot be true simultaneously

So `is_better` and `best_dist` are no longer needed. Remove:
- Line 558: `best_dist = 999`
- Lines 580, 594, 611: `is_better = signal is None or dist < best_dist`
- Line 585, 599, 616: `best_dist = dist`

### Update docstring (Lines 380-393)

Old:
```
4 signal paths, checked in priority order:
1. MR SHORT at swing_high — RSI > 65
2. BO SHORT below swing_low — RSI < 60
3. MR LONG at swing_low — RSI < 35
4. BO LONG above swing_high — RSI > 40

Trend filter: 6 H1 bars, close-vs-first (...
Entry: MARKET at bid (SHORT) or ask (LONG)
```

New:
```
2 BO signal paths:
1. BO SHORT below swing_low — RSI < 60
2. BO LONG above swing_high — RSI > 40

Trend filter: 6 H1 bars, close-vs-first (...
Entry: LIMIT at swing level (all signals)
```

### In `place_order()` (Lines 713-734)

Old:
```python
# BO → LIMIT at swing level, MR → MARKET at current price
is_bo = level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')
use_limit = is_bo and entry_level is not None
```

New:
```python
# All entries are LIMIT at swing level (MR paths removed in v6.16)
use_limit = entry_level is not None
```

The `else` branch (MARKET order, lines 731-734) becomes dead code. Keep it as a safety fallback in case `entry_level` is somehow None.

### Update file header (Lines 1-8)

Old:
```python
"""
LIVE TRADING - Breakout Strategy v6.15 (For Railway)
Breakout-only signals on H1 data. LIMIT entries at swing level.
v6.15: Per-pair entry offset (EUR/JPY/GBP/JPY -1p, AUD/JPY +3p).
H1 trend filter, 20 pip TP, fixed 20 pip SL, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY.
"""
```

New:
```python
"""
LIVE TRADING - Breakout Strategy v6.16 (For Railway)
Breakout-only signals on H1 data. LIMIT entries at swing level.
v6.16: Removed MR signal paths (0% WR). BO-only signals.
H1 trend filter, 20 pip TP, fixed 20 pip SL, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY.
"""
```

### Version constant (Line 67)

Old: `VERSION = "6.15"  # Per-pair entry offset optimization`
New: `VERSION = "6.16"  # Removed MR signal paths (0% WR)`

---

## 3. Exact Line Changes Summary

| Lines | Change |
|-------|--------|
| 3-6 | Update file header docstring |
| 67 | `VERSION = "6.16"` |
| 380-393 | Update function docstring |
| **558** | Remove `best_dist = 999` |
| **560-571** | **Remove MR SHORT path (11 lines)** |
| **580** | Remove `is_better = ...` (BO SHORT) |
| **585** | Remove `best_dist = ...` (BO SHORT) |
| **589-601** | **Remove MR LONG path (13 lines)** |
| 594 | Remove `is_better = ...` (MR LONG) — comes with the block |
| 599 | Remove `best_dist = ...` (MR LONG) — comes with the block |
| **611** | Remove `is_better = ...` (BO LONG) |
| **616** | Remove `best_dist = ...` (BO LONG) |
| 620-626 | Logging line unchanged |
| 713-715 | Simplify `is_bo` / `use_limit` logic |
| 731-734 | MARKET fallback becomes dead code (keep as safety) |

Total: **~22 lines removed**, ~5 lines modified.

---

## 4. Trade Frequency Impact

| Metric | v6.15 | v6.16 |
|--------|-------|-------|
| Signal paths | 4 (2 MR + 2 BO) | 2 (both BO) |
| MR_SHORT rate | ~25% of all SHORTs | 0 |
| MR_LONG rate | ~0% (never fires) | 0 |
| BO_SHORT rate | ~40% of signals | ~50% |
| BO_LONG rate | ~35% of signals | ~50% |
| Avg trades/day (est) | ~7 | ~4 |
| WR (expected from backtest) | ~63-69% (LIMIT) | **~63-69%** (same, all LIMIT) |
| WR of removed signals | 0% | eliminated |

**Net effect:** Lower trade frequency, higher per-trade WR. The 3 MR_SHORT closed losses (0% WR) are eliminated. Daily net P&L depends on whether the freed-up capacity (cooldown, position limits) allows more BO signals to fire.

---

## 5. Deployment

```bash
1. git add live_trading_production.py
2. git commit -m "v6.16 Remove MR signal paths (0% WR)"
3. Deploy to Railway
4. Verify startup log: "VERSION=6.16"
5. Verify first signal uses LIMIT entry, not MARKET
6. Monitor first 20 trades
```

## 6. Rollback

If BO-only WR drops below 50% over 20+ trades (unlikely — 60-day backtest shows 63-69%):

```bash
1. git revert v6.16 commit
2. Deploy previous v6.15
3. Monitor
```

Or re-enable MR_SHORT with a DI guard: only allow MR_SHORT if H1 DI is bearish (+DI < -DI).

---

## 7. Open Items

- The `else` branch in `place_order()` (MARKET order, lines 731-734) becomes dead code. Should it be removed or kept as safety? **Keep** — there might be edge cases where `entry_level` is None.
- The `MEAN_REVERSION_THRESHOLD` constant (35 pips, line 76) is still used by BO paths to cap max breakout distance. Rename to `MAX_BREAKOUT_DISTANCE` for clarity? **Not now** — avoid unnecessary changes.
- After removing MR, the 6-bar H1 trend filter only blocks BO signals. Its effectiveness is now more important. Monitor BO WR separately for with-trend vs against-trend.

---

*Investigation data: `results/hypothesis/reconstructed_signals.json`*
*Hypothesis codex: `docs/v615_HYPOTHESIS_CODEX.md`*
*Investigation results: `docs/v615_INVESTIGATION_RESULTS.md`*
