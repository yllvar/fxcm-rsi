# ForexConnect Forex Trading Bot

**Version 6.19** — Automated FXCM paper trading bot on 4 JPY pairs (EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY). Pure breakout with LIMIT entry and M5 entry level refinement. Back to v6.17 baseline parameters after investigation revealed fill rate collapse in v6.18 Medium Upgrade.

**Portfolio backtest (4yr, H1):** 53.3% WR, 48.5% fill rate, 5299 wins/4yr, 1.33 EV/trade. M5 entry refinement adds 0.4-2.2p tighter entries.

## Quick Start

```bash
pip install -r requirements.txt
python live_trading_production.py
```

Requires FXCM demo credentials in `.env` or environment variables (see `.env.example`).

## Architecture

### Single Deployment File

All trading logic lives in one file: **`live_trading_production.py`** (~1,370 lines). This is the single source of truth deployed to Railway.

### Signal Logic (2 Breakout-Only Paths)

| Signal | Entry | Condition |
|--------|-------|-----------|
| **BO SHORT** below swing_low | LIMIT | RSI < 60, breakdown confirmed (≥ conf), not in uptrend |
| **BO LONG** above swing_high | LIMIT | RSI > 40, breakout confirmed (≥ conf), not in downtrend |

**Breakout-only approach:** Both signals enter WITH price beyond the most recent swing level via LIMIT order. MR paths were **removed in v6.16** — proven 0% WR against trend.

**v6.19 Revert + M5 Entry Refinement:** The Medium Upgrade was found to reduce fill rate from 48.5% to 32.5% (conf+buf interaction created an 8p entry gap). Reverted to v6.17 baseline parameters for 48.5% fill rate. Added M5 swing refinement: when a signal fires on H1, the bot checks M5 data for a more precise swing level within 5 pips, tightening entry by 0.4-2.2p.

### Guards & Filters

- **P1 filter:** Skips BO signals within 2 pips of the nearest swing
- **H1 trend filter:** 6-bar close-vs-first (≥4/6 closes above first = uptrend, ≤2/6 = downtrend)
- **Bar dedup:** One signal per H1 bar per instrument
- **Level exhaustion:** BO level marked exhausted for 4h after LIMIT placement
- **Correlation filter:** One trade per cycle across all 4 correlated JPY pairs
- **Max positions:** 4 total, 1 per pair
- **Spread check:** > 6.0 pips → skip (3x max_spread)

### Position Management

- **Fixed SL:** 20 pips
- **Fixed TP:** 20 pips (1:1 R:R)
- **No trailing stop** (removed in v6.9.5)
- Positions closed manually in `manage_positions()` when P/L reaches ±SL/TP

### Per-Pair Parameters (v6.18)

| Pair | breakout_conf_pips | buffer_pips |
|------|:------------------:|:-----------:|
| EUR/JPY | 1.5p | -1.0p |
| GBP/JPY | 1.5p | -1.0p |
| AUD/JPY | 5.0p | +3.0p |
| USD/JPY | 7.0p | -1.0p |

**Buffer meaning:** Negative buffer = entry inside the range (below swing_high for longs, above swing_low for shorts). Positive buffer = entry outside the level (above swing_high for longs, below swing_low for shorts).

## Key Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | **Single deployment file** — all trading logic |
| `backtest/engine/` | Event-driven backtest engine (data_loader, signal_adapter, order_simulator, portfolio, metrics) |
| `backtest/optimization/` | Grid search + random search for parameter optimization |
| `backtest/analysis/` | Portfolio comparison + walk-forward validation |
| `backtest/visualization/` | Chart generation (equity curves, parameter surfaces, radar) |
| `tests/` | Unit test suite (245 tests) |
| `scripts/` | Analysis scripts (entry levels, breakout distance, diagnostics) |
| `docs/COMPLETE_STRATEGY_DOCUMENTATION.md` | Comprehensive strategy & API documentation (90 pages) |
| `docs/v618_MEDIUM_UPGRADE.md` | v6.18 change documentation (grid search, walk-forward) |
| `data/` | Historical FX data (4 pairs, 100K H1 rows each) |
| `results/` | Backtest and analysis JSON results |

## Backtest Framework (v6.18)

The `backtest/` directory is a standalone event-driven backtesting system built for parameter optimization:

```bash
python backtest/engine/backtest_runner.py          # Portfolio comparison (5 configs)
python backtest/optimization/grid_search.py        # Grid search per pair
python backtest/analysis/walk_forward.py           # Walk-forward validation
python backtest/analysis/portfolio_comparison.py   # Config ranking
python backtest/visualization/charts.py            # Chart generation
```

**Key findings:**
- Grid search over 3yr H1 data (35 conf×buf combos × 4 pairs): every pair benefits from wider conf and negative buffer
- Portfolio comparison (4yr, 5 configs): Medium Upgrade ranked #1 on risk-adjusted returns
- Walk-forward (8 windows × 4 pairs × 3 configs): **97% stability** — OOS WR exceeds IS WR in most windows

## Testing

```bash
python -m pytest tests/ -v
```

245 tests covering: swing detection, trend filter, 2 BO signal paths, P1 filter, position management, risk controls (cooldown, max positions, spread), bar dedup, edge cases, negative tests, LIMIT lifecycle.

## Deployment

Deployed to Railway from `yllvar/fxcm-rsi`. Push to `main` or `railway up` from local:

```bash
railway up
railway status
railway logs
```

## Documentation

- `docs/COMPLETE_STRATEGY_DOCUMENTATION.md` — Comprehensive strategy, API, and backtest docs
- `docs/v618_MEDIUM_UPGRADE.md` — v6.18 Medium Upgrade change rationale
- `docs/v616_REMOVE_MR_SIGNALS.md` — MR signal removal (0% WR against trend)
- `docs/v615_INVESTIGATION_RESULTS.md` — 5-hypothesis investigation
- `docs/v615_ENTRY_OFFSET_OPTIMIZATION.md` — Per-pair entry offset optimization
- `docs/v613_REMOVE_DI_FILTER.md` — H4 DI filter removal (proven harmful)
- `docs/v612_BO_MIDBAR_SIGNAL.md` — Mid-bar firing change
- `docs/v610_LIMIT_SPREAD_BUFFER.md` — Spread-aware LIMIT buffer
- `archive/version_docs/` — Full version history and interim docs

## Version History (Recent)

| Version | Date | Key Change |
|---------|------|------------|
| **6.19** | **May 27** | **Revert to v6.17 baseline + M5 entry refinement. Medium Upgrade found to cut fill rate 48.5→32.5%. Added M5 swing level refinement (0.4-2.2p tighter entries). 4yr backtest: 5299 wins, 53.3% WR.** |
| **6.18** | **May 27** | Medium Upgrade: grid-optimized params (conf=5.0/7.0, buf=-3.0 all). Found to reduce fill rate — superceded by v6.19. |
| **6.17** | May 26 | Add USD/JPY as 4th instrument (conf=7.0p, buf=-1.0p). MAX_OPEN_POSITIONS 3→4. |
| **6.16** | May 26 | Remove MR signal paths (0% WR against trend). Pure BO with LIMIT. |
| **6.15** | May 26 | Per-pair entry offset (EUR -1.0, GBP -1.0, AUD +3.0) |
| **6.13** | May 24 | Remove H4 DI filter (proven to drop WR) |
| **6.12** | May 23 | Remove minute-50 gate — BO fires mid-bar |
| **6.10** | May 22 | Spread-aware LIMIT buffer (half-spread) |
| **6.9.6** | May 22 | Per-pair breakout_conf |
| **6.9.5** | May 21 | Remove trailing stop, SL 25→20 |
| **6.8.0** | May 20 | LIMIT entry for breakout signals |
