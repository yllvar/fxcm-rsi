# Live Trading System — Current Status

**Last Updated:** May 24, 2026, 14:15 UTC  
**Version:** 6.13 (Remove H4 DI Filter — Proven to Harm WR)  
**Status:** ✅ RUNNING — v6.13 deployed on Railway

---

## Quick Summary

**Strategy:** Hybrid Approach + Breakout/Counter-trend/Mean-reversion  
**Platform:** Railway cloud (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY  
**SL:** Fixed 20 pips (1:1 with TP, v6.9.5)  
**TP:** Fixed 20 pips  
**Entry (BO):** LIMIT at swing level + half-spread buffer (v6.10)  
**Trailing:** REMOVED (v6.9.5 — contradicted 20p TP)

---

## What's New in v6.13

| Version | Date | Change |
|---------|------|--------|
| **6.13** | **May 24** | **Remove H4 DI filter — 60-day LIMIT entry analysis proved it drops WR from 66% to 33% across all pairs** |

### v6.13 — Remove H4 DI Filter (May 24)

The H4 DI directional bias (v6.11) was removed after comprehensive analysis. A 60-day LIMIT entry simulation (matching production) proved that:

- **H1 swings + LIMIT entry** already gives 63-69% WR at +4.0 to +6.5p EV across EUR/JPY, GBP/JPY, AUD/JPY
- **H4 DI gate drops WR from 42% to 33%** (confirmed in V7.2 simulation with MARKET entry)
- No other filters needed — the strategy already works with production parameters

**Changes made:**
- Removed `and (not di_valid or not h4_di_bullish)` from BO SHORT path
- Removed `and (not di_valid or h4_di_bullish)` from BO LONG path
- Removed two `elif` blocks logging DI bias skips
- DI computation kept (used for regime logging, no longer gates trades)

**Rejected alternatives (all tested via 60-day LIMIT simulation):**
- M15 swings: 49-59% WR (worse than H1's 63-69%)
- ATR volatility filter: marginal EV benefit, added complexity
- Retest depth filter: LIMIT entry already requires retracement — depth adds marginal value

**Evidence: `docs/entry_level_analysis_findings.md`** and all scripts in `scripts/` directory.

---

## Strategy Pipeline (v6.13)

```
1. CHECK CONNECTION
   └── Validate FXCM session active

2. SIGNAL GENERATION (priority order)
   ├── Breakout (most recent swing)
   ├── Counter-trend (most recent swing, 5p)
   └── Mean-reversion (NEAREST swing, 35p, no RSI)

3. SIGNAL GATES
   ├── Position check → skip if open
   ├── Pending LIMIT check → skip if < 2h old
   ├── RSI gate → MR: 35/65, BO/CT: 40/60
   ├── DI trend filter → TREND: <20 di, RANGE: ignore
   └── Entry distance → max 30 pips from swing

4. EXECUTE
   ├── BO: LIMIT at swing level + half-spread buffer (v6.10) — fires mid-bar (v6.12)
   ├── CT: MARKET entry immediately
   └── MR: MARKET entry immediately

5. RISK MANAGEMENT
   ├── TP: +20 pips (fixed, server-side)
   ├── SL: 20 pips (fixed, 1:1 with TP, v6.9.5)
   └── No trailing stop (removed v6.9.5 — contradicted 20p TP)
```

---

## Current Parameters

```python
# v6.13
VERSION = "6.13"  # Remove H4 DI filter
CHECK_INTERVAL = 10  # seconds

# Risk
TP_PIPS = 20          # Fixed TP target
MIN_SL_PIPS = 20      # Fixed SL (matching TP for 1:1, v6.9.5)
ATR_PERIOD = 14
MAX_OPEN_POSITIONS = 3

# Signals
BREAKOUT_CONFIRMATION_PIPS = 1.5  # Per-pair override in PAIRS_CONFIG (AUD/JPY: 5.0)
LEVEL_COOLDOWN_HOURS = 4          # Block re-entry at same BO level
COOLDOWN_MINUTES = 30             # Cooldown between signals on same pair
MEAN_REVERSION_THRESHOLD = 35.0   # Mean-reversion within 35 pips

# Trend / Regime
ADX_STRONG_TREND = 40
ADX_RANGE = 25

# Pairs
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
```

---

## Key Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | Production bot (deployed) |
| `Dockerfile` | Railway container config |
| `railway.toml` | Railway project config |
| `docs/entry_level_analysis_findings.md` | Entry analysis — LIMIT works at 63-69% WR |
| `docs/v613_REMOVE_DI_FILTER.md` | v6.13: H4 DI filter removed |
| `docs/v612_BO_MIDBAR_SIGNAL.md` | Mid-bar signal documentation |
| `docs/v610_LIMIT_SPREAD_BUFFER.md` | Spread buffer documentation |

---

## Version History (Recent)

| Version | Date | Key Change |
|---------|------|------------|
| **6.13** | **May 24** | **Remove H4 DI filter (proven to harm WR)** |
| **6.12** | **May 23** | **Remove minute-50 gate — BO fires mid-bar** |
| 6.11 | May 23 | H4 DI directional bias (REMOVED in 6.13) |
| 6.10 | May 22 | Spread-aware LIMIT entry buffer |
| 6.9.6 | May 22 | Per-pair breakout distance (AUD/JPY 5.0p) |
| 6.9.5 | May 22 | Remove trailing stop, SL 25→20 |
| 6.9.4 | May 22 | Defensive BO distance + level exhaustion guard |
| 6.9.3 | May 21 | Server-side trailing via EDIT_ORDER (REMOVED in 6.9.5) |
| 6.9.2 | May 20 | LIMIT lifecycle: 2h validity |
| 6.9.1 | May 20 | Double LIMIT fix v2 |
| 6.9 | May 19 | Double LIMIT fix v1 |
| 5.10.5 | May 4 | Nearest swing fix |
| 5.10 | Apr 30 | Mean-reversion |
| 5.9 | Apr 29 | Counter-trend signals |
| 5.8 | Apr 29 | LIMIT orders at swing level |
| 5.4 | Apr 18 | ATR-based SL |
| 5.0 | Apr 16 | Hybrid approach |

---

## Deployment Info

```
URL:   https://forex-paper-trading-production.up.railway.app
Env:   Demo
User:  D103537483
Build: railway up (direct upload)
```
