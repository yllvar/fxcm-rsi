# Live Trading System — Current Status

**Last Updated:** May 21, 2026, 17:30 UTC  
**Version:** 6.9.3 (Server-Side Trailing via EDIT_ORDER)  
**Status:** ✅ RUNNING — v6.9.3 deployed on Railway

---

## Quick Summary

**Strategy:** Hybrid Approach + Breakout/Counter-trend/Mean-reversion  
**Platform:** Railway cloud (24/7)  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY  
**SL:** ATR-based (min 25 pips)  
**TP:** Fixed 20 pips  
**Trailing:** Server-side via EDIT_ORDER on `stop_order_id` (v6.9.3)

---

## v6.9.3 — Server-Side Trailing Stop (May 21, 2026)

**The big change:** Replaced the fake Python-level manual trailing (which **never fired** in any deployment) with a real server-side trailing that modifies the actual STOP order on FXCM via `EDIT_ORDER`.

### How it works

1. When a trade reaches +15 pips (`TRAIL_ACTIVATE_PIPS`)
2. Read `stop_order_id` from TRADES table column [25]
3. Send `EDIT_ORDER` with param `RATE` to move the stop
4. Server handles the rest — SL is now on FXCM's side

### Key discovery

`EDIT_ORDER` on a STOP order requires `RATE` parameter (not `RATE_STOP`, not `RATE_MIN`). Confirmed 4/4 successful validations.

### Problem solved

| Issue | Before (v6.9.2) | After (v6.9.3) |
|-------|-----------------|----------------|
| Trailing method | Python variable + `close_position()` | Server-side SL via `EDIT_ORDER` |
| Survives crash? | ❌ Python state lost on restart | ✅ SL on FXCM server |
| Ever fired? | ❌ **Zero** times across all deployments | ⏳ Waiting for next +15p trade |
| State tracking | `trailing_sl_level` dict | None needed — server stores it |

---

## Strategy Pipeline (v6.9.3)

```
1. CHECK CONNECTION
   └── Validate FXCM session active
   └── Auto-reconnect if needed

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
   ├── BO: LIMIT entry at swing level
   ├── CT: MARKET entry immediately
   └── MR: MARKET entry immediately

5. RISK MANAGEMENT
   ├── TP: +20 pips (fixed, server-side)
   ├── SL: max(ATR×1.5, 25 pips) (server-side)
   └── Trailing: At +15p, EDIT_ORDER moves SL to +5p (server-side)
```

---

## Current Parameters

```python
# v6.9.3
VERSION = "6.9.3"
CHECK_INTERVAL = 10  # seconds

# Risk
TP_PIPS = 20
MIN_SL_PIPS = 25
ATR_PERIOD = 14
ATR_SL_MULTIPLIER = 1.5
POSITION_SIZE = 100000
MAX_OPEN_POSITIONS = 3

# Trailing (v6.9.3 — server-side)
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5

# Signals
RSI_LONG_CONFIRM = 40
RSI_SHORT_CONFIRM = 60
MAX_ENTRY_DISTANCE_PIPS = 30
SWING_LOOKBACK = 3

# LIMIT lifecycle (v6.9.2)
LIMIT_VALIDITY_HOURS = 2
```

---

## Key Files

| File | Purpose |
|------|---------|
| `live_trading_production.py` | Production bot (deployed) |
| `Dockerfile` | Railway container config |
| `railway.toml` | Railway project config |
| `docs/v69_3_SERVER_SIDE_TRAILING.md` | Trailing stop documentation |
| `docs/v69_2_LIMIT_LIFECYCLE_FIX.md` | LIMIT lifecycle documentation |
| `tests/test_trailing_edit_order.py` | EDIT_ORDER validation test |
| `tests/test_trailing_live_verify.py` | End-to-end trailing verification |

---

## Version History (Recent)

| Version | Date | Key Change |
|---------|------|------------|
| **6.9.3** | **May 21** | **Server-side trailing via EDIT_ORDER on stop_order_id** |
| 6.9.2 | May 20 | LIMIT lifecycle: 2h validity, no replacement loop |
| 6.9.1 | May 20 | Double LIMIT fix v2: flag-based prevention |
| 6.9 | May 19 | Double LIMIT fix v1 |
| 5.10.5 | May 4 | Nearest swing fix (mean-reversion uses closest level) |
| 5.10.4 | May 3 | Market hours fix (Sun 21:00 UTC) |
| 5.10.2 | May 1 | KeyError fix, sanity checks |
| 5.10.1 | May 1 | Crash recovery H4→H1→Proxy |
| 5.10 | Apr 30 | Mean-reversion (35 pips, no RSI) |
| 5.9 | Apr 29 | Counter-trend signals |
| 5.8 | Apr 29 | LIMIT orders at swing level |
| 5.7 | Apr 23 | Entry distance filter (15 pips) |
| 5.5 | Apr 23 | Entry distance filter bug fix (abs) |
| 5.4.2 | Apr 22 | 10-second monitoring |
| 5.4 | Apr 18 | ATR-based SL |
| 5.3 | Apr 17 | Trailing stop (OLD — Python-level, replaced in 6.9.3) |
| 5.0 | Apr 16 | Hybrid approach |

---

## Deployment Info

```
URL:   https://forex-paper-trading-production.up.railway.app
Env:   Demo
User:  D103537483
Build: railway up (direct upload)
```
