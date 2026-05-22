# v6.9 Double LIMIT Fix Specification

## What This Does

Prevent duplicate pending LIMIT orders for the same instrument by fixing a silent-failure bug in `_cancel_stale_limit` and adding a safety-net reconciliation pass inside `place_order`. No strategy logic changes — signal generation, TP/SL, cooldown, bar dedup, correlation filter all stay untouched.

## Root Cause

`_cancel_stale_limit()` (v6.8, lines 745–768) has a `try/except/finally` that deletes the `pending_limits` tracking entry unconditionally — even when the DELETE_ORDER API call fails:

```python
try:
    orders = self.fx.get_table(ForexConnect.ORDERS)
    # ... attempt DELETE_ORDER ...
except Exception:
    pass                          # ← swallows all errors silently
finally:
    del self.pending_limits[instrument]  # ← removes tracking regardless
```

**Failure modes that trigger this:**

1. **Network hiccup** — `get_table(ORDERS)` or `send_request` raises
2. **Order table empty** — `orders.size == 0`, loop never fires
3. **Column mismatch** — `get_cell(0)` may not refer to order ID
4. **Order already filled** — falls out of loop, no DELETE_ORDER sent

In every case, `finally` nukes the tracking entry, leaving an orphaned LIMIT at FXCM. On the next H1 bar a new signal can fire, creating a new LIMIT alongside the orphan → **two pending LIMITs for the same instrument.**

---

## Scope

**File:** `live_trading_production.py` — no other files.
**Test file:** `tests/test_v69_double_limit_fix.py` — new.
**Version:** `"6.8"` → `"6.9"`.

**Total change:** ~40 new lines, 15 changed lines. No new imports, no new config constants.

---

## Changes

### 1. `_cancel_stale_limit()` — Fix tracking cleanup

**Replace lines 745–768.**

Current behavior: `finally` always deletes tracking, even if cancel failed.

New behavior: only delete tracking when cancel is confirmed. If cancel fails, keep the entry so the next cycle retries.

```python
def _cancel_stale_limit(self, instrument):
    """Cancel unfilled LIMIT from previous H1 bar. Keep tracking if cancel fails."""
    if instrument not in self.pending_limits:
        return
    order_id, bar_key = self.pending_limits[instrument]
    current_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    if bar_key == current_key:
        return
    try:
        orders = self.fx.get_table(ForexConnect.ORDERS)
        found = False
        for i in range(orders.size):
            o = orders.get_row(i)
            if str(o.get_cell(0)) == str(order_id):
                found = True
                request = self.fx.create_order_request(
                    command=fxcorepy.Constants.Commands.DELETE_ORDER,
                    ORDER_ID=order_id,
                )
                response = self.fx.send_request(request)
                if response:
                    logger.info(f"{instrument}: Canceled stale LIMIT {order_id} (bar {bar_key})")
                    del self.pending_limits[instrument]
                else:
                    logger.warning(f"{instrument}: DELETE_ORDER returned no response for {order_id} — keeping tracking")
                break
        if not found:
            # Order already gone (filled or cancelled externally). Clean up tracking.
            del self.pending_limits[instrument]
    except Exception as e:
        logger.warning(f"{instrument}: Failed to cancel stale LIMIT {order_id}: {e} — keeping tracking for retry")
```

**Key differences from v6.8:**

| Aspect | v6.8 (buggy) | v6.9 (fixed) |
|--------|-------------|-------------|
| Exception handling | `except Exception: pass` | `except Exception: log warning, keep tracking |
| Cancel response check | Ignored | Checked — only delete on success |
| Order not found in table | Falls through, `finally` deletes | Explicit `not found` branch deletes |
| Network failure | Tracking lost → orphan LIMIT | Tracking preserved → retry next cycle |

---

### 2. `place_order()` — Safety-net reconciliation for LIMIT branch

**Insert at the top of the `use_limit` path (after `if use_limit:`, before building the order request).**

Before creating a new LIMIT order, query FXCM's ORDERS table and cancel any existing LIMIT orders for this instrument — regardless of whether `pending_limits` knows about them. This is the belt-and-suspenders guard against orphans.

```python
            # Safety-net: cancel any existing LIMIT orders for this instrument
            # at FXCM before placing a new one (prevents orphan pileup)
            try:
                orders = self.fx.get_table(ForexConnect.ORDERS)
                cancelled_orphans = 0
                for j in range(orders.size):
                    o = orders.get_row(j)
                    if str(o.instrument) == instrument:
                        orphan_id = str(o.get_cell(0))
                        cancel_req = self.fx.create_order_request(
                            command=fxcorepy.Constants.Commands.DELETE_ORDER,
                            ORDER_ID=orphan_id,
                        )
                        cancel_resp = self.fx.send_request(cancel_req)
                        if cancel_resp:
                            cancelled_orphans += 1
                if cancelled_orphans > 0:
                    logger.warning(f"[SAFETY] Cancelled {cancelled_orphans} existing LIMIT(s) for {instrument} before placing new order")
            except Exception as e:
                logger.warning(f"[SAFETY] Ordinal cleanup failed for {instrument}: {e} — proceeding anyway")
```

**Note:** This runs for every LIMIT order placement. In normal operation `cancelled_orphans` is 0 — only fires when prior tracking was lost.

**Insert at the end of the `use_limit` block, after successful placement:**

Also clean up `pending_limits` after safety-net cancellation to avoid stale entries:
```python
                # Overwrite any leftover tracking — safety net already cleared FXCM side
                self.pending_limits[instrument] = (response.order_id, bar_key)
```
(This is already present as lines 726–728 — unchanged.)

---

### 3. Version bump

**Line 61:**
```python
VERSION = "6.8"  # BO LIMIT entry at swing level, MR MARKET entry
```
→
```python
VERSION = "6.9"  # Fix: orphan LIMIT cleanup, double-order prevention
```

---

## What Does NOT Change

| Component | Stays as-is |
|-----------|-------------|
| Signal generation (`get_adaptive_signal`) | Unchanged |
| MARKET order path (MR signals) | Unchanged — safety net only fires in `use_limit = True` branch |
| TP/SL distance (20p TP, 25p SL) | Unchanged |
| Bar dedup (`_processed_bar`) | Unchanged |
| Cooldown (30 min per pair) | Unchanged |
| Correlation filter | Unchanged |
| `manage_positions()` | Unchanged |
| Position sizing (100K) | Unchanged |
| Config constants | Unchanged |

---

## Test Plan — `tests/test_v69_double_limit_fix.py`

New file, following existing patterns (`MagicMock`, `base_trader()`, `sys.path.insert`, class-per-module).

### Module 1: `_cancel_stale_limit` core behaviour

| # | Test | What It Verifies |
|---|------|------------------|
| 1 | `test_cancel_stale_success_removes_tracking` | DELETE_ORDER succeeds → `pending_limits` entry deleted |
| 2 | `test_cancel_stale_failure_keeps_tracking` | DELETE_ORDER raises or returns None → `pending_limits` entry preserved |
| 3 | `test_cancel_stale_order_not_found_removes_tracking` | ORDERS table empty (order already filled) → `pending_limits` entry deleted |
| 4 | `test_cancel_stale_same_bar_skips` | `bar_key == current_key` → returns without any API call |
| 5 | `test_cancel_stale_no_pending_returns` | `instrument not in pending_limits` → returns immediately |

### Module 2: Safety-net in `place_order`

| # | Test | What It Verifies |
|---|------|------------------|
| 6 | `test_safety_net_cancels_orphan_before_new_limit` | ORDERS table has 1 untracked LIMIT → safety net cancels it, then places 1 new LIMIT |
| 7 | `test_safety_net_cancels_multiple_orphans` | ORDERS table has 2 untracked LIMITs → both cancelled, 1 new LIMIT placed |
| 8 | `test_safety_net_noop_when_clean` | ORDERS table empty → safety net does nothing, 1 new LIMIT placed normally |
| 9 | `test_safety_net_skipped_for_market_orders` | MR signal (not BO) → `use_limit = False` → safety net does not run |

### Module 3: End-to-end lost-tracking recovery

| # | Test | What It Verifies |
|---|------|------------------|
| 10 | `test_retry_after_failed_cancel` | Cycle 1: cancel fails (tracking kept). Cycle 2: retry succeeds → old LIMIT gone, new LIMIT placed. No double order. |
| 11 | `test_safety_net_catches_orphan_from_previous_run` | Simulate restart: `pending_limits` empty but ORDERS table has a LIMIT → `place_order` safety net cancels it before placing new one |

---

## Validation Criteria

1. **No ERROR or WARN level logs for `[SAFETY]` in normal operation** — safety net should fire only when prior failure already occurred
2. **`_cancel_stale_limit` failure keeps tracking** — confirmed via unit test #2
3. **Double LIMITs never observed on AUD/JPY or any pair** — confirmed via unit tests #6–7
4. **Existing 208 tests still pass** — `python -m pytest tests/ -v --tb=short`
5. **Deploy survives restart** — running deployment `b7424234` replaced cleanly with new image
6. **Railway logs show no new errors** after 24h runtime

---

## Rollback

If deployed code shows unexpected behaviour:
1. Revert to previous deployment: `railway redeploy --deployment b7424234`
2. Revert version: `"6.8"` (the v6.8 image digest is `sha256:fafc02cffdf2686f0ec8331c12c6579cd729b9a1178212ea6df027ce8ac8ae50`)
