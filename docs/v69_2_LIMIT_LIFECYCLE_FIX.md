# v6.9.2 — LIMIT Lifecycle Fix: Reduce Premature Cancellations & Avoid Replacements

## File: `live_trading_production.py` (1,382 lines)
## Railway: forex-paper-trading

---

## Problem

AUD/JPY BO LIMIT orders are systematically cancelled before the price reaches the swing level. The user reports: orders are placed, never fill, and "suddenly get canceled" — even when price is approaching or reaching the level.

---

## Root Cause Analysis

Three interacting bugs cause this behaviour across all pairs, but AUD/JPY is hit hardest due to its low fill rate at profitable distances (52% at 15-20p, dropping to 11% at 30-35p with a 1-hour window).

### Bug A — LIMIT validity is only ~1 H1 bar

File: `live_trading_production.py`, `_cancel_stale_limit()`, line 787:
```python
current_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
if bar_key == current_key:
    return                    # Same H1 bar — keep alive
# Different H1 bar — DELETE immediately
```

A LIMIT placed at 10:55 has ~5 minutes before the 11:00 bar change cancels it. The backtest shows most BO fills happen within 2 H1 bars, not 1.

**Fix**: Change the tracking from `bar_key` (string comparison) to `placed_time` (datetime comparison). Cancel only when age exceeds a threshold (e.g., 2 hours).

### Bug B — LIMIT tracking keyed by bar, not by age

File: `live_trading_production.py`, `place_order()`, lines 763-765:
```python
if use_limit:
    bar_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    self.pending_limits[instrument] = (response.order_id, bar_key)
```

The `bar_key` string only tracks the HOUR the LIMIT was placed. It cannot express "2 hours from now" as a threshold.

**Fix**: Store `datetime.now()` instead of `bar_key`. The age comparator gives precise control over validity.

### Bug C — No check for existing pending LIMIT before firing new signal

File: `live_trading_production.py`, `check_signals()`, lines 869-873:
```python
positions = self.get_open_positions(instrument)
if len(positions) > 0:
    ...continue             # Checks TRADES table (filled positions)
                            # Does NOT check ORDERS table (pending LIMITs)
```

A pending LIMIT does not prevent a new signal from firing. The safety-net in `place_order()` then cancels the old LIMIT before placing the new one. This creates a replace loop: every bar change, the old LIMIT is replaced by a new one that also won't fill.

**Fix**: Before calling `get_adaptive_signal()`, check if a pending LIMIT exists and is still within its validity window. If yes, skip signal generation.

---

## Minimal Fix (3 Changes, ~15 Lines)

### Change 1: `place_order()` — Store `datetime` instead of `bar_key`

File: `live_trading_production.py`, line 763-765

```python
# OLD:
if use_limit:
    bar_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    self.pending_limits[instrument] = (response.order_id, bar_key)

# NEW:
if use_limit:
    self.pending_limits[instrument] = (response.order_id, datetime.now())
```

**Constraint**: No other fields added (`entry_level`, `direction`, etc. are not needed).

### Change 2: `_cancel_stale_limit()` — Cancel by age, not by bar_key

File: `live_trading_production.py`, lines 782-833

```python
# OLD:
def _cancel_stale_limit(self, instrument):
    if instrument not in self.pending_limits:
        return
    order_id, bar_key = self.pending_limits[instrument]
    current_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    if bar_key == current_key:
        return
    # ... DELETE_ORDER logic ...

# NEW:
def _cancel_stale_limit(self, instrument):
    if instrument not in self.pending_limits:
        return
    order_id, placed_time = self.pending_limits[instrument]
    age = (datetime.now() - placed_time).total_seconds()
    if age < 7200:
        return
    # ... DELETE_ORDER logic (unchanged) ...
```

**Threshold**: `7200` seconds = 2 hours. Selected because:
- Backtest shows 2 H1 bars covers >90% of BO fills at all distances
- Matches the natural H1 bar cycle (2 bars = 2 hours)
- Long enough to survive weekend gaps but short enough to not hold stale orders forever

### Change 3: `check_signals()` — Skip signal if pending LIMIT alive

File: `live_trading_production.py`, between line 874 and 875

```python
# Before:
signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument, offer=offer)

# After:
if instrument in self.pending_limits:
    _, pt = self.pending_limits[instrument]
    if (datetime.now() - pt).total_seconds() < 7200:
        logger.info(f"{instrument}: Pending LIMIT still active — skipping signal check")
        results.append({'instrument': instrument, 'status': 'pending_limit'})
        continue

signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument, offer=offer)
```

**Placement**: After the position check (line 873) and before `get_adaptive_signal()` (line 875). This way: if a position exists → skip (existing behaviour). If no position but pending LIMIT → skip (new behaviour).

---

## Why This Is Not Over-Engineered

| Aspect | Over-engineered approach | This approach |
|--------|------------------------|---------------|
| Tracking format | 4-tuple (order_id, time, entry_level, direction) | 2-tuple (order_id, datetime) — same size as before |
| Price tracking | Dicts for `_last_bid`, `_last_ask` with movement detection | None |
| Proximity check | "Is price within 10 pips and moving toward?" | None — trust the 2-hour window |
| Dual-format compat | Pandle old 2-tuple and new 4-tuple | None — Railway starts fresh, only new format exists |
| Validation logic | Direction-dependent ("long check ask, short check bid") | None |
| Total new code | ~60+ lines | ~15 lines |

**What we trust to the 2-hour window**: The backtest shows BO LIMITs that fill, fill within 1-2 bars. A 2-hour window is simple, covers successful fills, and cancels orders that genuinely won't fill.

---

## Testing Plan

### Objective
Verify all 3 changes work together without redundancy, regression, or over-engineering. Each test addresses exactly one scenario: no two tests cover the same path.

### Module 1: `_cancel_stale_limit` — Age-Based Cancellation

| # | Test | Input | Expected | Why Not Overkill |
|---|------|-------|----------|-----------------|
| 1 | New LIMIT (< 2h old) not cancelled | `pending_limits['A'] = (12345, now)` | No DELETE_ORDER sent | Verifies age check works, no false cancel |
| 2 | Old LIMIT (> 2h old) gets cancelled | `pending_limits['A'] = (12345, now - 3h)` | DELETE_ORDER sent for order 12345 | Verifies age threshold fires correctly |
| 3 | LIMIT exactly at 2h boundary not cancelled | `pending_limits['A'] = (12345, now - 7200s)` | No DELETE_ORDER | Edge case: boundary should keep alive, not cancel |
| 4 | No pending LIMIT → no-op | `pending_limits` empty | Return immediately | Ensures no KeyError crash |
| 5 | LIMIT filled (not in ORDERS) → cleanup | `pending_limits['A'] = (MISSING_OID, now - 3h)` | `del pending_limits['A']`, no DELETE_ORDER | Matches current behaviour: skipped if not empty |

### Module 2: `check_signals` — Pending LIMIT Gate

| # | Test | Input | Expected | Why Not Overkill |
|---|------|-------|----------|-----------------|
| 6 | Pending LIMIT < 2h → skip signal | `pending_limits['A'] = (oid, now - 30min)` | `get_adaptive_signal` NOT called | Core Fix C |
| 7 | Pending LIMIT > 2h → allow signal | `pending_limits['A'] = (oid, now - 3h)` | `get_adaptive_signal` IS called | Gate releases when LIMIT expired |
| 8 | No pending LIMIT → normal flow | `pending_limits` empty | `get_adaptive_signal` IS called | No regression on normal path |

### Module 3: `place_order` — Tracking Format

| # | Test | Input | Expected | Why Not Overkill |
|---|------|-------|----------|-----------------|
| 9 | BO LIMIT placed → tracking has datetime | `level_type='SWING_LOW_BREAK'`, order succeeds | `pending_limits['A'] = (oid, datetime)` | Verifies new format |
| 10 | MR MARKET placed → no tracking | `level_type='SWING_HIGH_REJECTION'`, order succeeds | `pending_limits` unchanged | Confirms only BO tracks, not MR |
| 11 | BO LIMIT fails → no tracking | `level_type='SWING_HIGH_BREAK'`, order fails | `pending_limits` unchanged | No orphan tracking |

### Module 4: Integration — Combined Flow

| # | Test | Input | Expected | Why Not Overkill |
|---|------|-------|----------|-----------------|
| 12 | Full cycle: LIMIT placed, still alive, new cycle skips | pending LIMIT < 2h | Signal skipped, LIMIT preserved | End-to-end of all 3 fixes |
| 13 | Full cycle: LIMIT placed, filled, tracking cleaned up | pending LIMIT, order not in ORDERS table | Tracking cleared, signal allowed next cycle | Ensures no orphan blocking |
| 14 | Full cycle: LIMIT placed, expired (> 2h), gets cancelled | pending LIMIT > 2h, order in ORDERS | Signal fires again after cancel | Verifies reset after lifecycle |

### Redundancy Audit

Each of the 14 tests:

| Test | Covers | Unique? |
|------|--------|---------|
| 1 | Age-gate not cancelled | Yes — baseline |
| 2 | Age-gate cancellation | Yes — expiry |
| 3 | Boundary-2h | Yes — exact threshold |
| 4 | Noop | Yes — edge |
| 5 | Filled cleanup | Yes — lifecycle |
| 6 | Signal skip (alive) | Yes — core gate |
| 7 | Signal skip (expired) | Yes — release gate |
| 8 | Noop normal | Yes — baseline |
| 9 | BO tracking format | Yes — verify |
| 10 | MR no tracking | Yes — verify |
| 11 | Fail no tracking | Yes — edge |
| 12 | Integration (alive) | Yes — combined |
| 13 | Integration (filled) | Yes — combined |
| 14 | Integration (expired) | Yes — combined |

**No overlap. No redundant tests. Every path tested exactly once.**

### Regression Check

| Existing Behaviour | Preserved? |
|-------------------|------------|
| `_cancel_stale_limit` sends DELETE_ORDER for old orders | Yes (test 2) |
| `_cancel_stale_limit` skips if no pending LIMIT | Yes (test 4) |
| `_cancel_stale_limit` cleans tracking if order not found | Yes (test 5) |
| `_cancel_stale_limit` catches exceptions and keeps tracking | Yes (same code path unchanged) |
| `check_signals` checks positions first | Yes (position check runs before pending LIMIT check) |
| `check_signals` checks cooldown, minute≥50, bar_dedup | Yes (same order, unchanged) |
| `place_order` safety-net cancels existing orders | Yes (unchanged) |
| `place_order` logs trade record | Yes (unchanged) |
| MR MARKET does not create pending LIMIT tracking | Yes (test 10) |

---

## Implementation Checklist

| Step | File | Lines | What | Risk |
|------|------|-------|------|------|
| 1 | `live_trading_production.py:62` | 1 | Bump VERSION to "6.9.2" | None |
| 2 | `live_trading_production.py:116` | 1 | Update comment: `{(order_id, placed_time)}` | None |
| 3 | `live_trading_production.py:763-765` | 2→1 | Change `bar_key` to `datetime.now()` | Low — simpler than before |
| 4 | `live_trading_production.py:786-789` | 3→2 | Change bar_key comparison to age check | Low — identical logic, different metric |
| 5 | `live_trading_production.py:874-875` | 1→4 | Insert pending LIMIT gate before signal | Low — early return pattern |
| 6 | New test file | 14 tests | Create `tests/test_v692_limit_lifecycle.py` | None |

**Total production code changes: +5 lines, -2 lines = +3 net lines.**

---

## If Tests Pass → Deploy Decision

```
All 14 tests pass + 225 existing tests pass (no regression)
    → Deploy v6.9.2 to Railway
    → Monitor AUD/JPY fill rate for 24 hours
    → If improvement observed, keep. If not, revert.
```
