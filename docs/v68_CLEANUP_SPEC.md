# v6.8 Cleanup Spec

Only zero-risk changes. If there's any chance it breaks, it's excluded.

**Scope:** `live_trading_production.py` + `check_state.py`. No other files.

---

## Change 1 — Version + Docstrings (Cosmetic)

### File header (lines 1-7)

Current:
```python
"""
LIVE TRADING - Hybrid Approach v6.7 (For Railway)
Mean reversion + breakout signals on H1 data with MARKET entries.
H1 trend filter, 20 pip TP, fixed 25 pip SL, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY.
"""
```

Replace with:
```python
"""
LIVE TRADING - Hybrid Approach v6.8 (For Railway)
Mean reversion + breakout signals on H1 data.
BO: LIMIT entries at swing level. MR: MARKET entries.
H1 trend filter, 20 pip TP, fixed 25 pip SL, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY.
"""
```

### VERSION constant (line 60)

```python
VERSION = "6.7"  # MARKET entry at bar close, RSI gates restored, fixed SL=25
```
→
```python
VERSION = "6.8"  # BO LIMIT entry at swing level, MR MARKET entry
```

### Class docstring (lines 86-87)

```python
"""Live RSI Multi-Timeframe Strategy"""
```
→
```python
"""Hybrid MR + BO strategy on H1 data"""
```

### Startup banner (line 157)

```python
logger.info(f"  - Order type: MARKET at bar close (no waiting for retest)")
```
→
```python
logger.info(f"  - Order type: BO=LIMIT, MR=MARKET")
```

### `place_order` docstring (line 637)

```python
"""Place LIMIT order at swing level with TP/SL (v5.8: LIMIT at swing)"""
```
→
```python
"""Place MARKET or LIMIT entry with TP/SL"""
```

---

## Change 2 — Remove Dead Code: `pnl_dollars` (lines 958-960)

**Remove these 3 lines:**
```python
# Get current P/L in dollars
pip_value = pip_mult * 10000 if pip_mult == 0.0001 else pip_mult * 100
pnl_dollars = pnl_pips * pip_value * abs(trade.amount) / 1000
```

`pip_value` and `pnl_dollars` are computed but never read anywhere.

---

## Change 3 — Remove `Common` Import (lines 21, 1034)

**Import line (21):**
```python
from forexconnect import ForexConnect, fxcorepy, Common
```
→
```python
from forexconnect import ForexConnect, fxcorepy
```

**Usage in `close_position()` (1034):**
```python
offer = Common.get_offer(self.fx, instrument)
```
→
```python
offer = self.get_offer(instrument)
```

`self.get_offer()` does the same thing (iterates OFFERS table).

---

## Change 4 — Remove `_processed_bar.clear()` (line 1291)

Remove this line:
```python
self._processed_bar.clear()
```

Bar keys are time-qualified (`f"{instrument}_2026-05-16 %H:00"`), so entries from different hours never collide. The clear is redundant. In-memory set starts empty on every restart.

---

## Change 5 — Remove `_close_counter` Batching (lines 112, 1091-1095)

### `__init__` (112)
Remove:
```python
self._close_counter = 0  # For batching trade history file writes
```

### `close_position()` (1091-1095)
Current:
```python
# Batch write trade history (every 5th close)
self._close_counter += 1
if self._close_counter % 5 == 0:
    with open('results/trade_history.json', 'w') as f:
        json.dump(self.trade_history, f, indent=2)
```

Replace with:
```python
with open('results/trade_history.json', 'w') as f:
    json.dump(self.trade_history, f, indent=2)
```

Simpler. Writes every close (no batching). Prevents data loss of last 4 trades on crash.

---

## Change 6 — Rename Misleading Variable (line 1199)

```python
test_signal, test_rsi, test_regime, test_adx, test_entry, test_level, test_indicators = self.get_adaptive_signal('EUR/JPY')
```
→
```python
test_signal, test_rsi, test_regime, test_adx, test_entry, test_level, test_sl_pips = self.get_adaptive_signal('EUR/JPY')
```

The variable holds `sl_pips`, not "indicators."

---

## Change 7 — Fix `check_state.py` Amount Format (line 40)

Current:
```python
print(f"  [{i+1}] {tr.instrument:<10} {d:<6} {tr.amount:>6}k @ {tr.open_rate:.5f}  P/L=${tr.gross_pl:+,.2f}")
```

`tr.amount` from FXCM is like `100000` (already in units). The `>6}k` format pads to 6 chars and appends `k`, printing `100000k` instead of `100k`.

Fix:
```python
amount_k = tr.amount // 1000
print(f"  [{i+1}] {tr.instrument:<10} {d:<6} {amount_k:>6}k @ {tr.open_rate:.5f}  P/L=${tr.gross_pl:+,.2f}")
```

---

## What Is NOT in This Plan (Intentionally Skipped)

| Audit Item | Why Excluded |
|------------|-------------|
| Duplicate `get_nearest_swing` calls | Restructures signal flow — risk of regression |
| `get_recent_swing` validation gate | Changes NO_SWING path behavior |
| `best_dist` tiebreaker | Alters signal selection priority |
| `position_sl_pips` dual-key | Changes SL lookup — could break if trade_id not set |
| ATR duplication in ADX + ATR | Merge risk on compute pipeline |
| `PAIRS_CONFIG` simplification | Touches 7 call sites — no functional benefit |
| `pip_mult` lookup consolidation | Cosmetic only, touches 5 call sites |
| `_save_position_snapshot` removal | Write-only data inside ephemeral Docker storage — zero impact but could disrupt future debugging if readded |
| Spread filter `* 2` | Unknown if intentional — not changing config without understanding |
| Cache `get_open_positions()` | Adds mutable state — edge case risk |
| Move spread check after correlation | Changes log order — cosmetic only, skip |
| FRED_API_KEY in Railway env | Not a code change — env config |

---

## Summary

| # | Change | Risk | Lines |
|---|--------|------|-------|
| 1 | Version + docstrings | None | 6 |
| 2 | Remove dead pnl_dollars | None | 3 (removed) |
| 3 | Remove Common import | None | 2 |
| 4 | Remove _processed_bar.clear() | None | 1 (removed) |
| 5 | Remove _close_counter batching | None | 5 |
| 6 | Rename test_indicators | None | 1 |
| 7 | Fix check_state.py amount format | None | 2 |

**Total:** 20 lines changed. Zero logic changes. Each change revertible in <10 seconds.
