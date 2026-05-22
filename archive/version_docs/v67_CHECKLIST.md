# v6.7 — Implementation & Testing Checklist

## File: `live_trading_production.py`
## Railway: forex-paper-trading

---

## Phase 1: Code Cleanup (documentation fixes, no logic change)

| Step | Action | Location | Done? |
|------|--------|----------|-------|
| 1.1 | Fix docstring: "v6.6" → "v6.7", "LIMIT" → "MARKET" | Line 3 | ✅ |
| 1.2 | Fix VERSION comment | Line 62 | ✅ |
| 1.3 | Fix "m15" → "H1" in comment | Line 411 | ✅ |
| 1.4 | Fix P1 log: "< 5p" → "< 2p" | Lines 477, 482 | ✅ |
| 1.5 | Fix comment "MR-ONLY SIGNAL LOGIC" | Lines 524-526 | ✅ |
| 1.6 | Fix SL log: "ATR-based" → "fixed" | Lines 652, 671 | ✅ |
| 1.7 | Remove duplicate `import sys` | Line 29 | ✅ |
| 1.8 | Remove unused `self.pullback_tracking` | Line 107-110 | ✅ |
| 1.9 | Run tests: `python -m pytest tests/test_v63.py --tb=short` | — | ✅ 86/86 passed |
| 1.10 | Deploy after cleanup | — | ✅ (part of Phase 2 deploy) |

---

## Phase 2: Functional Fixes

| Step | Action | Location | Code Change | Done? |
|------|--------|----------|-------------|-------|
| 2.1 | Add correlation filter — skip other pairs after first order in same cycle | `check_signals()` lines 720, 741-744, 799 | `_signal_fired_this_cycle` flag | ✅ |
| 2.2 | Fix bar dedup to fire near H1 close (minute >= 50) not at random time | Line 779-790 | `minute >= 50` check + bar_key dedup | ✅ |
| 2.3 | Run tests after each change | — | — | ✅ 86/86 passed |
| 2.4 | Deploy after all functional fixes | — | — | ✅ commit 82e50c7 → Railway deploy 63b63455 |

---

## Phase 3: Live Validation

**Weekend constraint:** Today is Fri 2026-05-08. Market closes ~5pm EST (~10-12h from now). Validation window is limited. Resume Sunday 5pm EST if needed.

**Baseline snapshot (2026-05-08 11:51 UTC):**
- Balance: $43,764.97
- Equity: $43,731.22
- Open positions: 3
- **Updated (14:25 UTC):** EUR/JPY switched from LONG to SHORT (first v6.7 MARKET entry)
  - GBP/JPY SHORT @ 213.295 (~breakeven)
  - EUR/JPY SHORT @ 184.369 (~5p loss) — **first v6.7 trade**
  - AUD/JPY SHORT @ 113.385 (~8p loss)

| Check | What to Look For | Pass? |
|------|-------------------|-------|
| 3.1 | No "Order FAILED" errors | ☐ |
| 3.2 | "Order placed!" appears for fills | ☐ |
| 3.3 | RSI gates: signals with weak RSI show as blocked (no `SIGNAL` log) | ☐ |
| 3.4 | P1 filter: logs show "P1 filtered" for signals < 2p from swing | ☐ |
| 3.5 | Bar dedup: only 1 signal per H1 bar per pair | ☐ |
| 3.6 | Cooldown: "Cooldown active" stops after 30 min | ☐ |
| 3.7 | Correlation filter: no 3 simultaneous JPY pair entries | ☐ |
| 3.8 | TP/SL: verify positions close at correct levels | ☐ |
| 3.9 | Balance change: track net P/L over test period | ☐ |

---

## Phase 4: Decision Point (after live validation)

| Question | Answer |
|----------|--------|
| Is WR > 55%? | ☐ |
| Is PnL positive? | ☐ |
| Any new bugs discovered? | ☐ |
| Should signal direction be reversed? | ☐ |
| Should RSI thresholds be tightened? | ☐ |
| Should LIMIT_ENTRY be restored instead of MARKET? | ☐ |
| Should cooldown be adjusted? | ☐ |

---

## How to Run Tests

```bash
cd /Users/apple/ForexConnectAPI-master
python -m pytest tests/test_v63.py tests/test_v67_gap_coverage.py -v --tb=short
# Full suite (208 tests):
python -m pytest tests/ -v --tb=short
```

## How to Deploy

```bash
cd /Users/apple/ForexConnectAPI-master
railway up --detach
```

## How to Check System State

```bash
cd /Users/apple/ForexConnectAPI-master
railway run python3 check_state.py
```

## How to Check Logs

```bash
railway logs --tail 50 | grep -E "Order|P1 filtered|correlation|Bar already|Cooldown|FAILED|placed"
```
