# ForexConnect Forex Trading Bot

**Version 6.13** — Automated FXCM paper trading bot using a hybrid mean-reversion + breakout strategy on JPY crosses.

## Quick Start

```bash
pip install -r requirements.txt
python live_trading_production.py
```

Requires FXCM demo credentials in `.env` or environment variables (see `.env.example`).

## Architecture

### Single Deployment File

All trading logic lives in one file: **`live_trading_production.py`** (~1,400 lines). This is the single source of truth deployed to Railway.

### Signal Logic (4 Paths, Priority Order)

| Priority | Signal | Entry | Condition |
|----------|--------|-------|-----------|
| 1 | **MR SHORT** at swing_high | MARKET | RSI > 65, not in uptrend |
| 2 | **BO SHORT** below swing_low | LIMIT | RSI > 40, breakdown confirmed (≥ breakout_conf), not in uptrend |
| 3 | **MR LONG** at swing_low | MARKET | RSI < 35, not in downtrend |
| 4 | **BO LONG** above swing_high | LIMIT | RSI < 60, breakout confirmed (≥ breakout_conf), not in downtrend |

**Hybrid approach:** Mean-reversion (MR) goes AGAINST the nearest swing level. Breakout (BO) goes WITH price beyond the most recent swing level.

### Guards & Filters

- **P1 filter:** Skips BO signals within 2 pips of the nearest swing (prevents ghost breakouts at incomplete bars)
- **H1 trend filter:** 8-bar DI+/DI- check blocks counter-trend signals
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

### Spread Buffer for LIMIT Entries (v6.10)

LIMIT entries are shifted toward the fill direction by half the current spread:
- BO LONG (Buy LIMIT): `entry = swing_high + spread * 0.5`
- BO SHORT (Sell LIMIT): `entry = swing_low - spread * 0.5`
- Floor: 0.5 pips minimum buffer
- Prevents missed fills when Ask/Bid spread blocks entry at exact swing level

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
| MEAN_REVERSION_THRESHOLD | 35 | Max distance for MR entry (pips) |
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

245 tests covering: swing detection, trend filter, 4 signal paths, P1 filter, priority routing, position management, risk controls (cooldown, max positions, spread), bar dedup, edge cases, negative tests, LIMIT lifecycle.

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

- `docs/entry_level_analysis_findings.md` — One-page findings: LIMIT entry works (63-69% WR), H4 DI filter was the only problem
- `docs/v613_REMOVE_DI_FILTER.md` — v6.13 change: H4 DI filter removed from BO paths
- `docs/v612_BO_MIDBAR_SIGNAL.md` — v6.12: mid-bar signal change
- `docs/v611_DI_DIRECTIONAL_BIAS.md` — v6.11 DI bias (SUPERSEDED — removed in v6.13)
- `docs/v610_LIMIT_SPREAD_BUFFER.md` — v6.10 spread buffer
- `docs/v70_ENTRY_DISTANCE_ANALYSIS.md` — Entry method & distance analysis
- `docs/v71_M15_SWING_OPTIMIZATION.md` — M15 swing vs H1 comparison
- `archive/version_docs/CHANGELOG.md` — Full version history (v2.0 → v6.13)
- `archive/version_docs/AGENTS.md` — AI agent guidelines for this repo
- `archive/version_docs/INDEX.md` — Full documentation index (historical)
- `tests/README.md` — Test suite documentation
- `data/README.md` — Historical data documentation

## Version History (Recent)

| Version | Date | Key Change |
|---------|------|------------|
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
