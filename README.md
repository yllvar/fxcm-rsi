# ForexConnect Forex Trading Bot

**Version 6.16** — Automated FXCM paper trading bot using a breakout-only strategy on JPY crosses. MR signal paths removed (0% WR).

## Quick Start

```bash
pip install -r requirements.txt
python live_trading_production.py
```

Requires FXCM demo credentials in `.env` or environment variables (see `.env.example`).

## Architecture

### Single Deployment File

All trading logic lives in one file: **`live_trading_production.py`** (~1,400 lines). This is the single source of truth deployed to Railway.

### Signal Logic (2 Breakout-Only Paths)

| Signal | Entry | Condition |
|--------|-------|-----------|
| **BO SHORT** below swing_low | LIMIT | RSI < 60, breakdown confirmed (≥ breakout_conf), not in uptrend |
| **BO LONG** above swing_high | LIMIT | RSI > 40, breakout confirmed (≥ breakout_conf), not in downtrend |

**Breakout-only approach:** Both signals enter WITH price beyond the most recent swing level via LIMIT order. MR paths (SHORT at swing_high, LONG at swing_low) were **removed in v6.16** — proven 0% WR against trend.

### Guards & Filters

- **P1 filter:** Skips BO signals within 2 pips of the nearest swing (prevents ghost breakouts at incomplete bars)
- **H1 trend filter:** 6-bar close-vs-first (≥4/6 closes above first = uptrend, ≤2/6 = downtrend)
- **Bar dedup:** One signal per H1 bar per instrument
- **Level exhaustion:** BO level marked exhausted for 4h after LIMIT placement (prevents refire)
- **Correlation filter:** One trade per correlated pair group per cycle
- **Max positions:** 3 total, 1 per pair
- **H4 DI filter (REMOVED v6.13):** Previously gated BO direction by H4 DI+ vs DI- (proven to harm WR, removed after 60-day LIMIT entry analysis)

### Position Management

- **Fixed SL:** 20 pips (MIN_SL_PIPS)
- **Fixed TP:** 20 pips (TP_PISTS)
- **No trailing stop** (removed in v6.9.5 — contradictory with 1:1 R:R)
- Positions closed manually in `manage_positions()` when P/L reaches ±SL/TP

### Entry Offset Buffer (v6.15–v6.16)

Each pair has a per-pair `buffer_pips` offset from the swing level (PAIRS_CONFIG):
- **EUR/JPY:** -1.0p (entry 1p inside the range — validated +24% EV)
- **GBP/JPY:** -1.0p (entry 1p inside the range — validated +53% EV)
- **AUD/JPY:** +3.0p (entry 3p outside the level — validated +18% EV)

Examples:
- BO LONG: `entry = swing_high + buffer_pips * pip_mult` (negative buffer → entry below swing)
- BO SHORT: `entry = swing_low - buffer_pips * pip_mult` (negative buffer → entry above swing)

Fallback (if buffer_pips is None): `max(pip_mult * 0.5, spread * 0.5)`

## Current Parameters

| Parameter | Value | Notes |
|-----------|-------|-------|
| MIN_SL_PIPS | 20 | Fixed SL (1:1 with TP) |
| TP_PIPS | 20 | Fixed TP |
| BREAKOUT_CONFIRMATION_PIPS | 1.5 (default) | Per-pair in PAIRS_CONFIG |
| EUR/JPY breakout_conf_pips | 1.5 | Close breakouts net positive |
| GBP/JPY breakout_conf_pips | 1.5 | Close breakouts net positive |
| AUD/JPY breakout_conf_pips | 5.0 | 2-5p zone loses -380p across all runs |
| LEVEL_COOLDOWN_HOURS | 4 | Level exhaustion guard |
| MEAN_REVERSION_THRESHOLD | 35 | Max distance for BO entry from swing (pips) |
| PAIRS | EUR/JPY, GBP/JPY, AUD/JPY | JPY crosses only |
| POSITION_SIZE | 100,000 units | 1 standard lot |

## Pair Configuration

Each pair in `PAIRS_CONFIG` has:
- `pip_mult`: 0.01 (JPY pairs)
- `max_spread`: 3.0 pips (max allowed spread)
- `breakout_conf_pips`: Per-pair minimum breakout distance (EUR/JPY 1.5, GBP/JPY 1.5, AUD/JPY 5.0)

## Key Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | **Single deployment file** — all trading logic |
| `tests/` | Unit test suite (245 tests) |
| `scripts/optimize_breakout_distance.py` | Data-driven per-pair threshold optimization |
| `scripts/diagnose_failed_bo_trades.py` | Reconstruct signal conditions at entry time |
| `scripts/check_current_state.py` | Check open positions and account state |
| `.env.example` | Environment variable template |
| `archive/version_docs/` | Historical version documentation (56 files) |
| `results/` | Backtest result JSON files |
| `data/` | Historical FX data (CSV) |

## Testing

```bash
python -m pytest tests/ -v
```

245 tests covering: swing detection, trend filter, 2 BO signal paths, P1 filter, position management, risk controls (cooldown, max positions, spread), bar dedup, edge cases, negative tests, LIMIT lifecycle.

## Deployment

Deployed to Railway via GitHub auto-deploy from `yllvar/fxcm-rsi`. Push to `main` triggers build:

```bash
git push origin main
```

Check status:
```bash
railway status
railway logs <deployment-id>
```

## Documentation Index

- `docs/v615_INVESTIGATION_RESULTS.md` — 5-hypothesis investigation results (all MR data)
- `docs/v615_HYPOTHESIS_CODEX.md` — Code analysis that guided v6.16 MR removal
- `docs/v616_REMOVE_MR_SIGNALS.md` — v6.16 change: MR signal paths removed (0% WR)
- `docs/v615_ENTRY_OFFSET_OPTIMIZATION.md` — v6.15: per-pair entry offset (-1.0p / +3.0p)
- `docs/COMPLETE_STRATEGY_DOCUMENTATION.md` — Comprehensive strategy & API documentation
- `docs/v613_REMOVE_DI_FILTER.md` — v6.13: H4 DI filter removed from BO paths
- `docs/v70_ENTRY_DISTANCE_ANALYSIS.md` — Entry method & distance analysis (historical)
- `docs/v71_M15_SWING_OPTIMIZATION.md` — M15 swing vs H1 comparison
- `docs/live_dynamic_position_sizing_plan.md` — Position sizing plan for live account
- `archive/version_docs/CHANGELOG.md` — Full version history (v2.0 → v6.13)
- `archive/version_docs/AGENTS.md` — AI agent guidelines for this repo
- `archive/version_docs/INDEX.md` — Full documentation index (historical)
- `tests/README.md` — Test suite documentation
- `data/README.md` — Historical data documentation

## Version History (Recent)

| Version | Date | Key Change |
|---------|------|------------|
| **6.16** | **May 26** | **Remove MR signal paths (0% WR against trend). BO-only with LIMIT entry.** |
| **6.15** | **May 26** | **Per-pair entry offset (EUR/JPY -1.0p, GBP/JPY -1.0p, AUD/JPY +3.0p)** |
| **6.14** | **(plan)** | **Remove Mean Reversion signals (planned but superseded by v6.16)** |
| **6.13** | **May 24** | **Remove H4 DI filter (proven to drop WR from 66%→33%, entry analysis)** |
| **6.12** | **May 23** | **Remove minute-50 gate — BO fires mid-bar** |
| 6.11 | May 23 | H4 DI directional bias for BO signals (REMOVED in 6.13) |
| 6.10 | May 22 | Spread-aware LIMIT buffer (half-spread shift toward fill) |
| 6.9.6 | May 22 | Per-pair breakout_conf (EUR 1.5, GBP 1.5, AUD 5.0) |
| 6.9.5 | May 21 | Remove trailing stop, SL 25→20 |
| 6.9.4 | May 21 | Min breakout distance (1.5p) + level exhaustion guard (4h) |
| 6.9.3 | May 21 | Server-side trailing stop via EDIT_ORDER (REMOVED in 6.9.5) |
| 6.9.2 | May 21 | LIMIT lifecycle fix (no premature cancels) |
| 6.9.1 | May 20 | Double LIMIT fix v2 (safety net) |
| 6.9.0 | May 20 | Double LIMIT fix (cancel stale before new) |
| 6.8.0 | May 20 | LIMIT entry for breakout signals |
| 6.7.0 | May 19 | P1 filter, H1 trend, RSI gates |
