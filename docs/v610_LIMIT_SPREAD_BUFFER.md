# v6.10 — Spread-Aware LIMIT Entry Buffer

## Problem

LIMIT entries for breakout signals are placed at the exact swing level. When price pulls back to retest the level, the order often doesn't fill because the **Ask** (not Bid) must reach the limit price for Buy LIMITs. With 2.5-3.0 pip spreads, the Ask stays 2-3 pips above the swing level even when the Bid touches it.

**Real example (GBP/JPY order #542964285):**
- Swing_high = 213.491, Buy LIMIT placed at 213.491
- Bid pulled back close to 213.491 but Ask at ~213.520 never reached 213.491
- Order remained working while profitable trade direction continued without fill

## Current Behavior

```
place_order() → line 707: entry_price = entry_level
```

SL/TP are calculated from entry_price. No spread awareness.

## Solution: Spread Buffer

Shift the LIMIT entry level toward the fill direction by half the spread. This absorbs the spread's blocking effect without degrading entry quality more than necessary.

### Formula

```python
spread = offer.ask - offer.bid                    # Price units (e.g., 0.030)
buffer = max(pip_mult * 0.5, spread * 0.5)       # At least 0.5p

if direction == 'LONG':
    entry_price = entry_level + buffer            # Buy LIMIT: raise entry (less pullback needed)
else:
    entry_price = entry_level - buffer            # Sell LIMIT: lower entry (less bounce needed)
```

### Effect on Entry

For this trade (swing_high=213.491, spread=2.9p):

| | Current | Buffered |
|--|---------|----------|
| Entry level | 213.491 | 213.506 |
| Ask trigger | Ask ≤ 213.491 | Ask ≤ 213.506 |
| Bid needed | Bid ≤ 213.462 | Bid ≤ 213.477 |
| Improvement | — | **-1.5p easier** |

### Why half-spread

- **Full spread (1.0×):** Neutralizes spread completely. Bid must reach swing level. Works but degrades entry by 2-3p.
- **Half spread (0.5×):** Absorbs 50% of spread effect. Good balance between fill rate and entry quality.
- **Floor at 0.5p:** Prevents pointless micro-buffering on tight spreads.

### SL/TP behavior

SL and TP are calculated from `entry_price`, so they automatically shift with the buffer. Risk/reward ratio stays identical — only the absolute entry level changes.

## Code Changes

**Single file:** `live_trading_production.py`

### Change 1 of 1 — `place_order()` (line 707)

```python
# Before:
entry_price = entry_level

# After:
spread = offer.ask - offer.bid
buffer = max(pip_mult * 0.5, spread * 0.5)
if direction == 'LONG':
    entry_price = entry_level + buffer
else:
    entry_price = entry_level - buffer
```

The `offer` variable is already available (fetched at line 643 via `self.get_offer(instrument)`). No new function parameters or API calls needed.

### What this does NOT touch

No changes to:
- PAIRS_CONFIG
- get_adaptive_signal() signal logic
- P1 filter, trend filter, RSI gates
- Exhaustion guard (uses original entry_level, not buffered price)
- SL/TP calculation (derived from entry_price)
- Any test files

## Verification

1. **Unit tests:** `python -m pytest tests/ -v` — all 245 should pass (existing tests don't assert exact entry_price)
2. **Manual check:** Railway startup logs — verify LIMIT orders show buffered entry in the log line
3. **Live:** Monitor GBP/JPY and other BO LIMIT orders to confirm higher fill rate

## VERSION

`"6.10"` — Spread-aware LIMIT entry buffer
