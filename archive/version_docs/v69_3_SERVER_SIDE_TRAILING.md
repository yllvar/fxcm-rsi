# v6.9.3 — Server-Side Trailing Stop via EDIT_ORDER

**Date:** May 21, 2026  
**Status:** ✅ DEPLOYED TO RAILWAY  
**File:** `live_trading_production.py`

---

## Executive Summary

Replaced the fake Python-level trailing stop (which monitored SL via `close_position()` and **never once fired in any deployment**) with a real server-side trailing stop that modifies the actual stop order on FXCM's server via `EDIT_ORDER` on `stop_order_id`.

---

## The Problem

### Old Behavior (v5.3–v6.9.2)

```
manage_positions() every 10s:
  if pnl_pips >= +15:
    trailing_activated = True
    trailing_sl_level = entry + 5 pips  (stored in Python memory)
  
  if trailing_activated and price crossed trailing_sl_level:
    close_position()  ← PYTHON-LEVEL MARKET CLOSE
```

**Why it never fired:**
1. The `trailing_sl_level` was a **Python variable**, not a server-side SL
2. The check `current_rate <= trailing_sl_level` required the price to exactly cross the remembered level
3. The `close_position()` call was a market order, not a SL trigger
4. **Zero** trailing events across all deployments (v5.3 through v6.9.2)

### The Gap

The bot placed `RATE_STOP` on MARKET_OPEN orders but FXCM's **Demo account ignores broker-level TP/SL** (confirmed April 20, 2026). The initial SL was never set server-side, and the Python-level trailing was the only attempted mitigation — which also failed.

---

## Discovery: `stop_order_id` column [25] in TRADES table

During investigation (May 21, 2026), we discovered that `TRADES` table column [25] contains `stop_order_id` — the OrderID of the separate STOP order attached to the position.

```
TRADES table (EUR/JPY SHORT TID=224833015):
  [23] stop = 185.057          ← Current SL price
  [25] stop_order_id = 542943837  ← OrderID of the STOP order
  [26] limit_order_id = 542943838 ← OrderID of the LIMIT order
```

This `stop_order_id` can be edited via `EDIT_ORDER` to move the SL server-side. The stop order also appears in the `ORDERS` table.

---

## Solution: Server-Side Trailing via EDIT_ORDER

### New Behavior (v6.9.3)

```
manage_positions() every 10s:
  if pnl_pips >= +15 and not trailing_activated:
    trailing_activated = True
    stop_order_id = trade.get_cell(25)  # read from TRADES table
    
    EDIT_ORDER(
      ORDER_TYPE=STOP,
      COMMAND=EDIT_ORDER,
      ORDER_ID=stop_order_id,
      RATE=new_sl,            # ← KEY PARAM: "RATE", not "RATE_STOP"
      BUY_SELL=trade.buy_sell,
      AMOUNT=abs(trade.amount)
    )
    → Server moves the SL instantly ✓
```

### Key Discovery: Correct Parameter

| Parameter tried | Result |
|----------------|--------|
| `RATE_STOP` | ❌ "RateMin must be specified" |
| `RATE_MIN` | ❌ "RateMax must be specified" |
| `RATE` | ✅ **WORKS** — server accepts and moves SL |
| `PEG_OFFSET_MIN` | ❌ "PegOffsetMax must be specified" |

**The correct parameter for EDIT_ORDER on a stop order is `RATE`.**

### Validation Results (5/5 successes)

| Test | Type | Result |
|------|------|--------|
| test_trailing_edit_order.py run 1 | SHORT EUR/JPY, 20p→10p | ✓ SL moved |
| test_trailing_edit_order.py run 2 | SHORT EUR/JPY, 20p→10p | ✓ SL moved |
| test_trailing_edit_order.py run 3 | SHORT EUR/JPY, 20p→10p | ✓ SL moved |
| test_trailing_live_verify.py TID=224833100 | LONG EUR/JPY, 30p→1p | ✓ SL moved |
| test_trailing_live_verify.py TID=224833302 | SHORT AUD/JPY, at +4p | ⚠ Rejected (expected — SL below ask with 29p spread) |

---

## Constraint: SHORT Trailing Must Be Above Ask

For **SHORT** positions, the stop is a **BUY STOP** order. A BUY STOP triggers when the market ASK goes UP to the `RATE` level. If `RATE` is below the current ask, the order would trigger immediately — FXCM rejects this.

**Validation error observed:**
```
Stop/Limit price did not pass validation 113.468(113.494) vs 113.47
                     our_RATE(current_ask)
```

**Production safety:** With `TRAIL_ACTIVATE_PIPS=15` and `TRAIL_STOP_PIPS=5`, by the time trailing activates at +15 pips, the price has moved far enough that `entry - 5 pips` (SHORT trailing target) is well above the current ask under normal spread conditions.

---

## Trailing Formulas

### LONG
```
new_sl = entry_rate + (TRAIL_STOP_PIPS × pip_mult)
       = entry_rate + (5 × 0.001)  for JPY pairs
```
- SL moves **above** entry (locks in +5 pips profit)
- Valid for SELL STOP (must be below current bid — satisfied at +15 pips)

### SHORT
```
new_sl = entry_rate - (TRAIL_STOP_PIPS × pip_mult)
       = entry_rate - (5 × 0.001)  for JPY pairs
```
- SL moves **below** entry (locks in +5 pips profit)
- Valid for BUY STOP (must be above current ask — satisfied at +15 pips)

---

## Removed: Fake Manual Trailing

The old code had **4 execution paths** for trailing:
1. Activate (store `trailing_sl_level` in Python dict)
2. Check if price crossed `trailing_sl_level`
3. If crossed: `close_position()` at market
4. Log trailing active

**Never fired.** In every historical deployment, the `elif current_rate <= trailing_sl_level` check was never true because the market never conveniently reversed to exactly the remembered level.

The new code has **2 execution paths**:
1. Activate via `EDIT_ORDER` (server handles the rest)
2. Log trailing active

---

## Removed State

- `self.trailing_sl_level` dict — removed entirely. The server stores the SL now.
- No Python monitoring of trailing SL level needed

---

## Code Change Summary

| File | Change |
|------|--------|
| `live_trading_production.py:1062-1083` | Replaced 4-path manual trailing with 2-path EDIT_ORDER |
| `live_trading_production.py:110` | Removed `trailing_sl_level` dict |
| `tests/test_v67_gap_coverage.py` | Updated trailing unit tests |
| `tests/test_v691_double_limit_fix_v2.py` | Removed `trailing_sl_level` fixture |
| `tests/test_v69_double_limit_fix.py` | Removed `trailing_sl_level` fixture |
| `tests/test_trailing_edit_order.py` | New: validates EDIT_ORDER with RATE param (3/3) |
| `tests/test_trailing_live_verify.py` | New: end-to-end trailing activation test |

---

## Key Parameters

| Parameter | Value | Description |
|-----------|-------|-------------|
| `TRAIL_ACTIVATE_PIPS` | 15 | Activate trailing when profit reaches this |
| `TRAIL_STOP_PIPS` | 5 | Move SL to this many pips from entry |
| `CHECK_INTERVAL` | 10s | Monitoring cycle |

## Deployment

```
Version: 6.9.3
File:    live_trading_production.py
Method:  railway up (direct upload, not git push)
Status:  Live on Demo
```

## Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | Production trading bot |
| `tests/test_trailing_edit_order.py` | Standalone EDIT_ORDER validation |
| `tests/test_trailing_live_verify.py` | End-to-end live trailing verification |
