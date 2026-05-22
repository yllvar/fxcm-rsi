# Trend Reversal Early Exit — v7.0 Spec

## Problem

When a position is open (e.g. LONG) and the trend reverses to produce an opposing signal (SHORT), the position is now fighting the new trend. It will eventually hit SL with a guaranteed loss. There is no mechanism to exit early while still profitable.

`check_signals()` currently skips signal evaluation entirely when a position exists on that instrument (line 835), so the flip is never detected.

## Requirements

| # | Requirement | Detail |
|---|-------------|--------|
| R1 | Detect flip | Run `get_adaptive_signal()` even when a position exists, solely for flip detection |
| R2 | Exit early | If the new signal opposes the position direction, close the position |
| R3 | Only in profit | Only close if P&L ≥ 3 pips (above breakeven + buffer). If below threshold, let SL handle it |
| R4 | Do not open new trade | The opposing signal is used for exit only — do not open a new position in the opposite direction after closing |
| R5 | Avoid oscillation | After a flip-exit, enforce the existing 30-minute cooldown so the bot does not immediately re-enter |

## Proposed Logic

```
check_signals():
    for instrument in PAIRS:
        positions = get_open_positions(instrument)

        if position exists:
            # Run signal evaluation ANYWAY (for flip detection only)
            signal, rsi, regime, adx, entry_level, level_type, sl_pips = get_adaptive_signal(instrument)

            if signal and signal opposes position.direction:
                pnl_pips = calculate_current_pnl(position)
                if pnl_pips >= 3:
                    log("[FLIP_DETECTED] Trend reversal detected — " +
                        f"would close {position.direction} at +{pnl_pips}p")
                    EARLY_CLOSE_ENABLED = False  # dry-run mode
                    # Actual close_position() call gated behind EARLY_CLOSE_ENABLED
                else:
                    log("[FLIP_HOLD] Signal flipped but P&L {pnl_pips:.1f}p < 3, letting SL manage")

            continue  # Skip new entry (already have / just hypothetically closed position)

        # ... existing new-signal logic
```

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| P&L ≥ 3 pips | Avoid closing at trivial profit (+0.5 pips) that could be noise; ensures the move has meaningful extension |
| Dry-run mode | Log `[FLIP_DETECTED]` for observation period — no real closes until flip behavior is validated |
| No immediate re-entry | Closing and opening opposite position would be a separate strategy (reversal trading). Exit first, let next cycle decide naturally after cooldown |
| Log prefix `[FLIP_DETECTED]` / `[FLIP_HOLD]` | Easily grep-able in Railway logs to monitor frequency and behaviour |
| Use existing COOLDOWN_MINUTES (30) | No reason to invent a separate timer; after a flip-exit the pair acts as if it just closed a trade |

## Dry-Run Flag

```python
# Set to True to enable actual early-close execution
# Set to False for observation/dry-run mode — only logs are emitted
EARLY_CLOSE_ENABLED = False
```

## Files Affected

- `live_trading_production.py` — `check_signals()` method (around line 797-900)
- Version bump: `6.9` → `7.0` (prep only, gate behind dry-run flag)
- New tests: `tests/test_v70_trend_flip_exit.py`

## Open Questions (Resolved)

- **Minimum profit threshold?** ≥ 3 pips.
- **Cooldown after flip?** Use existing 30-minute COOLDOWN_MINUTES.
- **Dry run first?** Yes — `EARLY_CLOSE_ENABLED = False`, log-only.
