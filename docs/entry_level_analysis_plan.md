# Entry Level Analysis Plan

## Goal
Find the optimal entry point relative to swing level that maximizes WR (accuracy) while minimizing entry delay (earliness).

## Core Method
For each breakout event, sweep entry offsets and measure outcome — without treating it as a full backtest.

---

## Open Design Decisions

### 1. Offset Step: 0.5p vs 1.0p

| Option | # Offsets (0-20p) | Pros | Cons |
|--------|-------------------|------|------|
| **0.5p** | 40 | Fine enough to detect a "sweet spot" at e.g. 3.5p | 2x data; any real signal will be visible at 1p resolution |
| **1.0p** | 20 | Half the compute; 1p is the minimum meaningful increment (spread is ~0.5-1p) | Might miss a sweet spot at a half-pip boundary |

**Recommendation:** Start with **1.0p** for speed. If a clear peak appears at an integer offset, no need to refine. If the curve is ambiguous, re-run at 0.5p around the peak.

### 2. Event Window (how long to wait for trade resolution)

The trade resolves when either SL (20p) or TP (20p) is hit. Key question: after how many bars do we declare the trade "open" rather than "missed"?

| Window | Pros | Cons |
|--------|------|------|
| **30 bars** (30 min) | Catches most 20p moves on JPY pairs | Might miss slow breakouts |
| **60 bars** (1 hour) | Safe upper bound for 20p moves | More overlap between events; data-heavy |
| **Unlimited** | No truncation bias | Events overlap endlessly; hard to interpret |

**Constraint:** The maximum reasonable time for a 20p move on JPY M1 is ~45 min (mean reversion dominates beyond that).

**Recommendation:** Use **60 bars (1 hour)**. If a trade hasn't hit SL/TP in 60 minutes, it's not going to — the setup is stale. Log these as "timeout" but exclude from WR calculation (they weren't wrong, just unresolved).

### 3. Multiple Entries Per Event

If offset=2p fills and offset=1p also would have filled (because price passed through both levels), should they count as separate trades?

| Approach | Behavior | Pros | Cons |
|----------|----------|------|------|
| **Standalone (separate)** | Each offset is a separate hypothesis. Offset=1p and offset=2p both enter and both resolve independently. | Gives the true WR at each offset level. Best for finding the optimal offset. | Overcounts trades; creates artificial correlation between adjacent offsets. |
| **Hierarchical (first-fill only)** | The earliest offset that fills takes the trade; later offsets are skipped (they would have entered after the trade was already open). | Realistic — you can't enter twice on the same breakout. | Biased toward earlier offsets; doesn't measure the standalone WR of later offsets. |

**Key insight:** A trader chooses ONE offset as their rule. The question is not "what if we entered at all of them" but "which single offset works best." So the **standalone approach** is correct for finding the optimal offset — we're asking "if my rule was 2p offset, how would I perform?" independently of "if my rule was 1p offset."

BUT: the standalone approach inflates the number of trades per event. If offset=1p through offset=10p all fill (because price moves 20p past the swing level), that's 10 trades from one event. This is fine for computing WR per offset, but we must be clear that **total trade count per offset is not the same as number of events**.

**Recommendation:** Use **standalone (separate entries per offset)**. Each offset is an independent hypothesis. Report both WR and number of qualifying events per offset so the trade-off is visible.

---

## Analysis Phases

### Phase 1 — Event Extraction
- Detect M15 swing levels on M1 data
- Isolate breakout events: M15 bar closes beyond the most recent swing high/low + 0.5p buffer
- For each event, record:
  - `swing_level`: the swing price
  - `breakout_index`: M1 bar index of breakout
  - `direction`: long/short
  - `event_window`: M1 bars [breakout - 15, breakout + 60]
  - `peak/trough` within window: maximum favorable excursion

### Phase 2 — Entry Offset Sweep
- For offsets 0, 1, 2, ..., 20 pips:
  - Entry = swing_level + offset * direction (long: +, short: -)
  - Check: does M1 price reach entry within the event window?
  - If yes: simulate SL=20p, TP=20p from entry, track win/loss + MAE
- Per pair output:
  - `offset`: 0-20
  - `qualifying_events`: # of events where price reached this offset
  - `trades`: # of trades that resolved (hit SL or TP within window)
  - `wins`, `losses`, `wr`, `total_pips`
  - `avg_mae_win`, `avg_mae_loss`

### Phase 3 — Retest Depth Mapping
- Filter events where price retraced to within X pips of swing level after breakout
- Bucket by retest depth: <2p, 2-4p, 4-6p, 6-10p, >10p
- Per bucket: WR, trade count, avg MAE

### Phase 4 — MAE vs Entry Offset
- For each offset, record avg MAE of winners and losers
- Check: does MAE decrease 1:1 with later entry offset?

### Phase 5 — Breakout Momentum Profile
- Align all events at breakout bar
- Average price path: -15 to +60 M1 bars
- Identify avg peak time, avg retest time, avg time to SL/TP

---

## Output Structure

```
results/entry_analysis/
  phase1_events_{pair}.json
  phase2_offset_sweep_{pair}.json
  phase3_retest_depth_{pair}.json
  phase4_mae_profile_{pair}.json
  phase5_momentum_profile_{pair}.json
  charts/
    offset_sweep_{pair}.png
    retest_depth_{pair}.png
    mae_vs_offset_{pair}.png
    momentum_profile_{pair}.png
  combined_report.json
```

## Next Steps After Reading This
1. Review the open decisions and choose options
2. I'll implement `scripts/analyze_entry_levels.py`
3. Run it and review results together
