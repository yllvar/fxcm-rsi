# v6.8 LIMIT Entry Specification

## What This Does

Switch breakout (BO) signal entries from MARKET to LIMIT at the swing level, with 1-bar GTC timeout. Mean-reversion (MR) signals remain unchanged.

## Scope

**File:** `live_trading_production.py` — no other files.

**Total change:** ~35 new lines, 8 changed lines. No new imports, no new config constants, no new files.

---

## Changes

### 1. `__init__` — Add pending_limits tracking

**Location:** After line 114 (`self._signal_fired_this_cycle`).

```python
self.pending_limits = {}  # {instrument: (order_id, bar_key)}
```

One entry per instrument max. `bar_key` matches the format used by `_processed_bar` for dedup.

---

### 2. `place_order()` — Add LIMIT branch

#### 2a. Signature (line 635)

From:
```python
def place_order(self, instrument, direction, sl_pips=None, level_type=None):
```

To:
```python
def place_order(self, instrument, direction, sl_pips=None, level_type=None, entry_level=None):
```

#### 2b. Entry price logic (replace lines 661–671)

**Current (lines 661–671):**
```python
# Option B: MARKET entry at current price after H1 bar close
if direction == 'LONG':
    entry_price = offer.ask  # Market buy at ask
    sl_price = entry_price - (sl_pips * pip_mult)
    tp_price = entry_price + (TP_PIPS * pip_mult)
    buy_sell = fxcorepy.Constants.BUY
else:
    entry_price = offer.bid  # Market sell at bid
    sl_price = entry_price + (sl_pips * pip_mult)
    tp_price = entry_price - (TP_PIPS * pip_mult)
    buy_sell = fxcorepy.Constants.SELL
```

**Replace with:**
```python
# BO → LIMIT at swing level, MR → MARKET at current price
is_bo = level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK')
use_limit = is_bo and entry_level is not None

if use_limit:
    entry_price = entry_level
    order_type = fxcorepy.Constants.Orders.LIMIT_ENTRY
    label = "LIMIT"
else:
    entry_price = offer.ask if direction == 'LONG' else offer.bid
    order_type = fxcorepy.Constants.Orders.MARKET_OPEN
    label = "MARKET"

if direction == 'LONG':
    sl_price = entry_price - (sl_pips * pip_mult)
    tp_price = entry_price + (TP_PIPS * pip_mult)
    buy_sell = fxcorepy.Constants.BUY
else:
    sl_price = entry_price + (sl_pips * pip_mult)
    tp_price = entry_price - (TP_PIPS * pip_mult)
    buy_sell = fxcorepy.Constants.SELL
```

#### 2c. Log label (line 674)

From:
```python
logger.info(f"MARKET ORDER: {instrument} {direction}")
```

To:
```python
logger.info(f"{label} ORDER: {instrument} {direction}")
```

#### 2d. Order type (line 683)

From:
```python
order_type=fxcorepy.Constants.Orders.MARKET_OPEN,
```

To:
```python
order_type=order_type,
```

#### 2e. Track after successful placement (after line 715, before `return`)

Insert inside the `if response:` block:
```python
if use_limit:
    bar_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    self.pending_limits[instrument] = (response.order_id, bar_key)
```

---

### 3. `check_signals()` — Pass `entry_level` to `place_order()`

**Line 812:**

From:
```python
order_id = self.place_order(instrument, signal, sl_pips=sl_pips, level_type=level_type)
```

To:
```python
order_id = self.place_order(instrument, signal, sl_pips=sl_pips, level_type=level_type, entry_level=entry_level)
```

---

### 4. New method — `_cancel_stale_limit()`

**Location:** Between `place_order()` and `check_signals()` (after line 728, before line 730).

```python
def _cancel_stale_limit(self, instrument):
    """Cancel unfilled LIMIT from previous H1 bar."""
    if instrument not in self.pending_limits:
        return
    order_id, bar_key = self.pending_limits[instrument]
    current_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
    if bar_key == current_key:
        return  # same H1 bar, still fresh
    try:
        orders = self.fx.get_table(ForexConnect.ORDERS)
        for i in range(orders.size):
            o = orders.get_row(i)
            if str(o.get_cell(0)) == str(order_id):
                request = self.fx.create_order_request(
                    command=fxcorepy.Constants.Commands.DELETE_ORDER,
                    ORDER_ID=order_id,
                )
                self.fx.send_request(request)
                logger.info(f"{instrument}: Canceled stale LIMIT {order_id} (bar {bar_key})")
                break
    except Exception:
        pass  # order already filled or connection issue — clean up tracking either way
    finally:
        del self.pending_limits[instrument]
```

**Notes:**
- If LIMIT already filled → disappears from ORDERS table → loop finds no match → `del` in `finally` cleans up tracking → done.
- If DELETE_ORDER fails (connection issue) → `except` catches → `finally` still cleans up tracking → safe.

---

### 5. Call stale cancel in signal loop

**Location:** Inside `check_signals()`, after spread logging (line 754), before correlation filter check (line 757).

Insert after line 754:
```python
self._cancel_stale_limit(instrument)
```

---

## What Does NOT Change

| Component | Stays as-is |
|-----------|-------------|
| MR signal entry (SWING_HIGH_REJECTION, SWING_LOW_BOUNCE) | MARKET_OPEN at current bid/ask |
| `get_adaptive_signal()` | Returns same values, including `entry_level` |
| TP/SL distance (20p TP, 25p SL) | Calculated from `entry_price` (same formula) |
| Bar dedup (`_processed_bar`) | Unchanged |
| Cooldown (30 min per pair) | Unchanged |
| Correlation filter | Unchanged |
| `manage_positions()` | Unchanged |
| Position sizing (100K) | Unchanged |
| Config constants | Unchanged |

---

## Behavior Summary

| Signal | `level_type` | Order Type | Entry Price | Timeout |
|--------|-------------|------------|-------------|---------|
| MR SHORT | SWING_HIGH_REJECTION | MARKET | offer.bid | N/A |
| BO SHORT | SWING_LOW_BREAK | LIMIT | nearest_low | 1 H1 bar |
| MR LONG | SWING_LOW_BOUNCE | MARKET | offer.ask | N/A |
| BO LONG | SWING_HIGH_BREAK | LIMIT | nearest_high | 1 H1 bar |

---

## Validation Criteria

1. **MR signals still fill immediately** — verify log shows `MARKET ORDER` for MR
2. **BO signals show `LIMIT ORDER`** in log with correct `entry_level` 
3. **Stale LIMITs cancel** — if price doesn't retest before next bar, `_cancel_stale_limit` fires DELETE_ORDER
4. **Filled LIMITs no-op** — `_cancel_stale_limit` skips silently when order is gone from ORDERS
5. **No new errors in `check_signals` main loop** — correlation filter, bar dedup, cooldown all unaffected
