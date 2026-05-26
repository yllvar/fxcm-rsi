# v6.12 — BO mid-bar signal (remove bar-close delay)

## Problem

The minute ≥ 50 gate prevents BO LIMITs from being placed until the H1 bar is
mostly closed. By then, the intra-bar pullback to the swing level has already
happened and the optimal entry is gone.

## Change

One code change in `live_trading_production.py`.

### Before (lines 952–957)

```python
            # Option B: process signal once per H1 bar — fire near bar close (minute >= 50)
            now_minute = datetime.now().minute
            if now_minute < 50:
                logger.info(f"{instrument}: Bar not closed yet (minute={now_minute}), waiting for H1 close")
                results.append({'instrument': instrument, 'status': 'waiting_bar_close', 'minute': now_minute})
                continue
```

### After

Remove the minute gate entirely. BO signals benefit from mid-bar detection
(intra-bar pullbacks to swing levels). MR signals also benefit — their RSI
value comes from completed bars anyway.

```python
            # Option B: process signal once per H1 bar — fire near bar close (minute >= 50)
```

Delete lines 953–957 (the minute check block). Keep the blank line and let
execution fall through to the bar-key dedup check.

Add a comment at line 952 documenting the intent:

```python
            # Signals fire mid-bar. BO LIMITs capture intra-bar pullbacks.
```

## Safety mechanisms that still apply

| Guard | What it protects | Still works? |
|-------|-----------------|-------------|
| Bar-key dedup | One signal per H1 bar per pair | Yes (`_processed_bar` set) |
| Correlation filter | One trade per 10s cycle | Yes (`_signal_fired_this_cycle`) |
| Cooldown | 30 min between trades on same pair | Yes |
| Level exhaustion | 4h block on same BO level | Yes |
| All indicators | Swing, RSI, ADX, DI from completed bars | Yes — no mid-bar indicators |

## What this does NOT change

- Swing detection (still from completed H1 bars)
- RSI/ADX/DI calculation (still from completed bars)
- Trend filter (still from completed bars)
- SL/TP logic (unchanged)
- DI bias filter (unchanged in v6.12, **removed in v6.13**)
- Spread buffer (unchanged)
- Per-pair breakout_conf (unchanged)

## Verification

- 242 existing tests still pass (no behavior changes to testable logic)
- BO LIMIT fires at minute 1–49 on next breakout that crosses swing level

## Scope

One file changed. ~5 lines removed, 1 comment added. No new constants or
features.
