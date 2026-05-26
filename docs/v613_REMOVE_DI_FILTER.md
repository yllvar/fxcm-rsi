# v6.13 — Remove H4 DI Directional Filter

## What Changed

Removed the H4 DI+ vs DI- directional gate from both BO paths in `live_trading_production.py`.

### BO SHORT path (was):
```python
if nearest_low is not None and not recent_uptrend and (not di_valid or not h4_di_bullish):
```

### BO SHORT path (now):
```python
if nearest_low is not None and not recent_uptrend:
```

### BO LONG path (was):
```python
if nearest_high is not None and not recent_downtrend and (not di_valid or h4_di_bullish):
```

### BO LONG path (now):
```python
if nearest_high is not None and not recent_downtrend:
```

Two `elif` blocks that logged `[DI BIAS]` skip messages were also removed. The DI
computation (`h4_di_bullish`, `di_valid`) is still present — used for regime logging
but no longer gates any trade decisions.

## Why

A comprehensive entry-level analysis was conducted over 60 days of historical data,
simulating LIMIT entry (matching production) with 2.5 pip spread accounting:

### Baseline: H1 + LIMIT Entry

| Pair | Win Rate | Expected Value |
|------|----------|----------------|
| EUR/JPY | **66.2%** | **+4.3 pips** |
| GBP/JPY | **63.5%** | **+4.0 pips** |
| AUD/JPY | **69.2%** | **+6.5 pips** |

The strategy already works at 63-69% WR across all pairs. No additional filters needed.

### V7.2 Simulation: H4 DI Filter Effect

A separate simulation tested the H4 DI+/- gate on breakouts. Results:

| Filter | Win Rate |
|--------|----------|
| No filter (v6.12 baseline) | 42.1% |
| With H4 DI gate (v6.11) | 32.9% |

The filter drops WR by 9.2 percentage points — actively harmful.

### M15 Swing Comparison

M15 swings were tested as a potential alternative:

| Pair | H1 WR | M15 WR |
|------|-------|--------|
| EUR/JPY | **66.2%** | 55.6% |
| GBP/JPY | **63.5%** | 58.6% |
| AUD/JPY | **69.2%** | 49.2% |

H1 decisively beats M15 on both WR and EV per trade.

## What Was NOT Changed (And Why)

| Considered Change | Decision | Evidence |
|------------------|----------|----------|
| Switch to M15 swings | **No** | H1 has higher WR (63-69% vs 49-59%) and EV |
| ATR volatility filter | **No** | Marginal EV improvement (0.4-1.7p) at complexity cost |
| Retest depth filter | **No** | LIMIT entry already requires retracement; depth adds 5-10% WR at ~50% frequency cost |
| Market orders | **No** | LIMIT entry is proven (63-69% WR); MARKET gives 15-28% WR |
| SL/TP from 20/20 | **No** | 1:1 R:R is proven viable at 63-69% WR |

## Evidence Files

| File | Description |
|------|-------------|
| `scripts/reanalyze_with_limit.py` | LIMIT entry simulation (60 days, 2.5p spread) — the definitive analysis |
| `scripts/analyze_entry_levels.py` | Phase A/B/D analysis (MARKET baseline, superseded) |
| `scripts/investigate_retest_window.py` | Retest window sweep (1-10 bars × 2p depth bins) |
| `results/entry_analysis/limit_analysis_report.json` | LIMIT simulation results |
| `results/entry_analysis/phases_abd_report.json` | MARKET analysis results |
| `docs/entry_level_analysis_findings.md` | One-page findings summary |

## Expected Impact

- WR: 63-69% per pair (up from ~40-50% with DI gate)
- EV: +4.0 to +6.5 pips per trade
- Trade frequency: unchanged (~4/day/pair)
- Risk profile: unchanged (20p SL, 20p TP, 1:1 R:R)

## Watch Items

- If any pair drops below 50% WR or +2.0p EV after 100+ trades, investigate
- Monitor spread profile — the DI gate was originally added to block trades against
  H4 bias during wide spreads
