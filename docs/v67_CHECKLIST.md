# v6.7 — Implementation & Testing Checklist

## File: `live_trading_production.py`
## Railway: forex-paper-trading

---

## Phase 1: Code Cleanup (documentation fixes, no logic change)

| Step | Action | Location | Done? |
|------|--------|----------|-------|
| 1.1 | Fix docstring: "v6.6" → "v6.7", "LIMIT" → "MARKET" | Line 3 | ☐ |
| 1.2 | Fix VERSION comment | Line 62 | ☐ |
| 1.3 | Fix "m15" → "H1" in comment | Line 411 | ☐ |
| 1.4 | Fix P1 log: "< 5p" → "< 2p" | Lines 477, 482 | ☐ |
| 1.5 | Fix comment "MR-ONLY SIGNAL LOGIC" | Lines 524-526 | ☐ |
| 1.6 | Fix SL log: "ATR-based" → "fixed" | Lines 652, 671 | ☐ |
| 1.7 | Remove duplicate `import sys` | Line 29 | ☐ |
| 1.8 | Remove unused `self.pullback_tracking` | Line 107-110 | ☐ |
| 1.9 | Run tests: `python -m pytest tests/test_v63.py --tb=short` | — | ☐ |
| 1.10 | Deploy after cleanup | — | ☐ |

---

## Phase 2: Functional Fixes

| Step | Action | Location | Code Change | Done? |
|------|--------|----------|-------------|-------|
| 2.1 | Add correlation filter — skip other pairs after first order in same cycle | `check_signals()` after line 790 | ~5 lines | ☐ |
| 2.2 | Fix bar dedup to fire near H1 close (minute >= 50) not at random time | Line 779 | Change `:00` to check minute | ☐ |
| 2.3 | Run tests after each change | — | — | ☐ |
| 2.4 | Deploy after all functional fixes | — | — | ☐ |

---

## Phase 3: Live Validation (run 24-48 hours)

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
python -m pytest tests/test_v63.py -v --tb=short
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
