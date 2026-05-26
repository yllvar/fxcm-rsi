# v6.11 — H4 DI Directional Preference for BO Signals

> **⚠️ REMOVED in v6.13 (May 24, 2026)**
>
> A 60-day LIMIT entry simulation proved the H4 DI filter actively harms win rate
> across all three pairs. See [`docs/entry_level_analysis_findings.md`](entry_level_analysis_findings.md)
> and [`docs/v613_REMOVE_DI_FILTER.md`](v613_REMOVE_DI_FILTER.md) for the full analysis.
>
> This document is kept for historical reference only.

## Problem

Two BO SHORTs fired today and both lost (~16p and ~17p each). Both had the same pattern: H4 DI+ > DI- (bullish bias), but the trend filter (H1 6× consecutive close) was NEUTRAL in both cases. The SHORT signals fired against a weakly bullish higher timeframe without any filter to block them.

| Trade | Entry | H4 DI+ vs DI- | H1 Trend | RSI | Result |
|-------|-------|---------------|----------|-----|--------|
| EUR/JPY SHORT | 184.604 | 18.4 > 15.4 ⬆️ | NEUTRAL | 39.2 | -16p SL |
| AUD/JPY SHORT | 113.398 | 25.1 > 23.8 ⬆️ | NEUTRAL | 48.9 | -17p SL |

## Solution

Add H4 DI+ vs DI- comparison as a **soft directional preference** for BO signals. This is NOT a trend gate (no ADX threshold) — it's a simple check: which side of the market has more momentum on H4?

- **BO SHORT:** blocked when H4 DI+ > DI- (bullish bias on H4 — don't short against it)
- **BO LONG:** blocked when H4 DI- > DI+ (bearish bias on H4 — don't go long against it)

## Code Changes

### 1. `get_adaptive_signal()` — Add DI bias after ADX calculation (line 404)

```python
di_pos = df_h4['DI+'].iloc[-1] if 'DI+' in df_h4.columns else 0
di_neg = df_h4['DI-'].iloc[-1] if 'DI-' in df_h4.columns else 0
di_valid = not (pd.isna(di_pos) or pd.isna(di_neg) or di_pos == 0 or di_neg == 0)
if di_valid:
    h4_di_bullish = di_pos > di_neg
else:
    h4_di_bullish = False
```

### 2. BO SHORT path (line 562)

```python
# Before:
if nearest_low is not None and not recent_uptrend:

# After:
if nearest_low is not None and not recent_uptrend and not h4_di_bullish:
```

Plus an `elif` log: `[DI BIAS] H4 DI+ X.X > DI- X.X — bullish, skipping SHORT`

### 3. BO LONG path (line 600)

```python
# Before:
if nearest_high is not None and not recent_downtrend:

# After:
if nearest_high is not None and not recent_downtrend and h4_di_bullish:
```

Plus an `elif` log: `[DI BIAS] H4 DI- X.X > DI+ X.X — bearish, skipping LONG`

## What it would have changed today

| Trade | H4 DI | Would v6.11 fire? |
|-------|-------|-------------------|
| EUR/JPY SHORT | DI+ 18.4 > DI- 15.4 (bullish) | ❌ Blocked by DI bias |
| AUD/JPY SHORT | DI+ 25.1 > DI- 23.8 (bullish) | ❌ Blocked by DI bias |
| Next correct-direction LONG | DI+ > DI- | ✅ Proceeds |

## Verification

- 245/245 unit tests pass (DI validity check defaults to `h4_di_bullish=False` when DI data is incomplete)
- Railway logs show `[DI BIAS]` messages when signals are skipped
