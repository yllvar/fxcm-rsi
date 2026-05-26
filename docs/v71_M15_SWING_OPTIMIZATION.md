# v7.1 — M15 Swing Optimization for 20p Targets

> **⚠️ SUPERSEDED — This plan was based on MARKET entry analysis (28-37% WR).**
>
> The LIMIT entry analysis (v6.13) proved H1 + LIMIT gives **63-69% WR** — the
> strategy works as-is. M15 swings were tested and produce *lower* WR (49-59%)
> than H1. See [`entry_level_analysis_findings.md`](entry_level_analysis_findings.md)
> for the final conclusions.
>
> This document is kept for historical reference.

## Problem

The current H1 swing strategy has a ~28-37% WR with SL 20/TP 20. 
The MAE analysis shows winners and losers separate cleanly at ~15p adverse movement, but the strategy can't distinguish them before entry.

Meanwhile, 20p moves occur 3-6x/day per pair that are being missed because H1 swing levels are too slow/wide.
Lower timeframe swings (M15, M5) detect more of these opportunities at their start.

## Goal

Find the combination of swing timeframe and entry method that achieves >50% WR 
with SL 20/TP 20 on JPY pairs. If WR cannot reach 50%, find the best trade-off.

## Three Implementation Tracks

Each track is tested independently using the V2 M1 walk-forward simulator.
All tracks use the existing signal pipeline (RSI gates, P1 filter, trend filter, DI filter) unchanged.

---

### Track 1: Lowest Effective Swing Timeframe

**What changes**: The swing level source.
**What stays**: All filters (RSI, P1, trend, DI), SL 20/TP 20, LIMIT entry with spread buffer.

**Timeframes to test**:
- H1  (baseline — current)
- M15 (primary candidate)
- M5  (upper bound — likely too noisy)
- M1  (noise reference — results may be interesting but unlikely to be viable)

**Implementation in SimV2**:
- M15 OHLC: resample M1 to 15-minute bars (same method as `resample_m5`)
- M15 swings: run `swing_points` on M15 bars
- Breakout detection: same `check_bo` logic but using M15 swing levels

**Metrics**:
- Signals/day
- Fill rate (what % of LIMITs fill)
- WR (win rate)
- Avg pips per trade
- MAE profile (winners vs losers)

**Decision rule**: If M15 achieves WR >= 45%, it replaces H1 as the swing timeframe. 
If M5 achieves WR >= 48%, it replaces M15. If no timeframe achieves >40%, investigate Tracks 2 and 3.

---

### Track 2: Dynamic SL Scaling

**What changes**: SL (and TP) becomes a multiple of the current swing range instead of fixed 20p.
**What stays**: Swing timeframe (use winner from Track 1), all filters, LIMIT entry.

**Swing range**: `nearest_swing_high - nearest_swing_low` at the time of the signal.

**SL formula**: `SL = max(MIN_SL, round(N × swing_range / pip_mult))`  
**TP formula**: `TP = SL` (maintain 1:1 R:R)

Where:
- `MIN_SL = 10` (hard floor — no smaller than 10p)
- `N` = multiplier from sweep

**Multiplier sweep**: N = {1.0, 1.5, 2.0, 2.5, 3.0, 4.0}

Example on M15 where swing_range = 5p:
- N=1.0: SL=10, TP=10
- N=2.0: SL=10 (capped at MIN), TP=10
- N=3.0: SL=15, TP=15
- N=4.0: SL=20, TP=20

**Metrics**:
- WR by SL value bucket
- Win/loss by N
- MAE as % of SL (to verify the 15p separation boundary is still meaningful)

**Decision rule**: Find N where WR * TP_win > SL_loss * loss_rate at breakeven. 
If no N achieves breakeven or better, this track fails and we keep fixed 20p.

---

### Track 3: H1 Swing Context Gate

**What changes**: M15 swing signals are blocked or allowed based on H1 swing trajectory.
**What stays**: Swing timeframe from Track 1, SL from Track 2 (or 20p default), all filters.

**H1 swing trajectory**: At the time of the M15 signal, compute the angle of consecutive H1 swing points:

```
h1_high_angle = last 3 H1 swing_highs → linear slope
h1_low_angle  = last 3 H1 swing_lows  → linear slope
```

**Gate logic**:

| M15 Breakout | H1 Swing Trajectory | Gate Outcome |
|---|---|---|
| M15 breaks below swing_low | H1 swing_lows trending down (negative slope) | ALLOW |
| M15 breaks below swing_low | H1 swing_lows trending up (positive slope) | BLOCK |
| M15 breaks above swing_high | H1 swing_highs trending up (positive slope) | ALLOW |
| M15 breaks above swing_high | H1 swing_highs trending down (negative slope) | BLOCK |

**Slope calculation**: Linear regression on the price of the most recent 3 swing points of the same type, using bar index as x-axis. If < 3 swing points available, default to ALLOW.

**Metrics**:
- How many signals are blocked vs allowed
- WR of allowed signals vs Track 1 baseline
- WR of blocked signals (would they have won? Wasted signals avoided?)

**Decision rule**: If allowed-signal WR improves by >= 5 percentage points vs Track 1 baseline with no more than 40% of signals blocked, add this gate to the signal pipeline.

---

## Implementation Order

1. Add M15 resampling + swing points to SimV2 `__init__`
2. Add M15 scenario to the SCENARIOS list
3. Add dynamic SL logic to the signal and position tracking
4. Add H1 swing trajectory to H1 indicator pre-computation
5. Add H1 context gate to `check_bo`
6. Run all 3 tracks in sequence, outputting full results per track

## Non-Goals (to avoid over-engineering)

- No new indicators (M15 uses the same swing_point algorithm as H1)
- No machine learning or optimization loops — simple parameter sweeps only
- No extra data fetching (M1 data is the source for all resampling)
- No changes to existing H1 logic (Tracks 1-3 are additive, not replacement)
- No changes to position sizing (100K units fixed)
- No changes to risk management (SL/TP only)

## Success Criteria

The implementation is successful if any combination from Tracks 1-3 achieves:

```
WR >= 50% on a 30-day M1 walk-forward
     AND
Net positive pips after all trades
     AND
The improvement is not from reducing trade volume below 50 signals
```

If no combination achieves this, the best-performing configuration is documented 
with its WR, pips, trade count, and the reason it failed to reach 50%.
