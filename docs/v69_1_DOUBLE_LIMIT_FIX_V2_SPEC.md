# v6.9.1 — Double LIMIT Fix v2

## Problem

Duplicate LIMIT orders still appear at FXCM for the same instrument despite the v6.9 safety-net and `_cancel_stale_limit`. The user manually deleted AUD/JPY duplicate pending orders.

## Root Cause

`_cancel_stale_limit` and the safety-net in `place_order` both use `o.get_cell(0)` to extract the ORDER_ID from the ORDERS table. However, evidence from the working v6.6 code shows:

- `order.get_cell(0)` in the ORDERS table returns **trade_id**, not order_id
- The correct order_id is at the column mapped by `col_names.index('order_id')`
- v6.6 demonstrated the working pattern: map column names → get correct index → use it

This means both cancel mechanisms pass the **wrong ORDER_ID** to `DELETE_ORDER`. FXCM rejects the request, the cancel silently fails, and the old LIMIT is never actually removed. When the next BO signal fires, the safety-net also fails to identify/cancel the correct order, and a new LIMIT is placed alongside the old one → duplicate.

A secondary contributor: `DELETE_ORDER` in v6.9 only passes `ORDER_ID`, whereas v6.6 also passed `OFFER_ID`, `ACCOUNT_ID`, `AMOUNT`, `BUY_SELL`, `RATE`, and `order_type`. If FXCM requires any of these, the cancel fails regardless.

## Fixes

### Fix A — Proper ORDERS column mapping

Both `_cancel_stale_limit` and the `place_order` safety-net must use the column-mapping pattern from v6.6 instead of raw `get_cell(0)`:

```python
# v6.6 proven pattern (do this in both places):
cols = orders.get_row(0).columns
col_names = [cols.get(i).id for i in range(cols.size)]
oid_idx = col_names.index('order_id')
offer_idx = col_names.index('offer_id')
amount_idx = col_names.index('amount')
bs_idx = col_names.index('buy_sell')
rate_idx = col_names.index('rate')

oid = order.get_cell(oid_idx)    # ← correct, not get_cell(0)
ofr_id = order.get_cell(offer_idx)
# etc.
```

### Fix B — Full DELETE_ORDER parameter set

Match the v6.6 proven pattern when sending DELETE_ORDER:

```python
cancel_req = self.fx.create_order_request(
    command=fxcorepy.Constants.Commands.DELETE_ORDER,
    order_type=fxcorepy.Constants.Orders.LIMIT,
    OFFER_ID=ofr_id,
    ACCOUNT_ID=account_id,
    ORDER_ID=oid,
    AMOUNT=amount,
    BUY_SELL=buy_sell,
    RATE=rate,
)
```

### Fix C — Move safety-net outside `if use_limit:`

The orphan cancel loop currently sits inside `if use_limit:`. Move it earlier, before the BO/MR branch, so it runs for ALL order types. This prevents the edge case where an orphaned LIMIT is never caught because the next signal happens to be MR (MARKET).

### Fix D — Log DELETE_ORDER response

Add `logger.info` for the DELETE_ORDER response in both cancel locations. This makes failures visible in Railway logs (currently the only visibility is when the safety-net already detected orphans, which only happens if the cancel worked).

## What is NOT changing (anti-over-engineering)

| Not doing | Why |
|-----------|-----|
| Halting order placement on safety-net failure | Lets the next cycle retry naturally; no trade opportunities missed |
| Building a column-map cache or class-level helper | Column mapping cost is negligible (done at most once per 10s cycle) |
| Adding separate ORDERS table inspection in `get_open_positions` | The v6.6 ORDERS-check was intentionally removed in v6.7; not needed here |

## Files Changed

| File | Change |
|------|--------|
| `live_trading_production.py` | Fix A, B, C, D in `_cancel_stale_limit` and `place_order` |
| `tests/test_v69_1_double_limit_fix_v2.py` | New tests for column mapping + DELETE_ORDER params |
| `docs/v69_1_DOUBLE_LIMIT_FIX_V2_SPEC.md` | This file |

## Version

`VERSION = "6.9.1"` — bugfix release on v6.9
