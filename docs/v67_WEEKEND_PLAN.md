# v6.7 — Weekend Plan & Sunday Resume

## File: `live_trading_production.py`
## Railway: forex-paper-trading

---

## 1. Market Schedule

| Event | Time (EST) | Time (UTC) |
|-------|-----------|------------|
| Fri close | 5:00 PM EST | 21:00 UTC |
| Sun open | 5:00 PM EST | 21:00 UTC |

Positions remain open over the weekend (FX spot). Swap/rollover may apply.

---

## 2. Current State (Fri 2026-05-08 ~14:25 UTC)

**System deployed:** RSI threshold tuning + bugfixes (deploy `92c2c367`)

| Instrument | Direction | Entry | P/L | TP (20p) | SL (25p) | Notes |
|-----------|-----------|-------|-----|----------|----------|-------|
| GBP/JPY | SHORT | 213.295 | ~+2p | 213.095 | 213.545 | Legacy v6.6 |
| EUR/JPY | SHORT | 184.369 | ~-5p | 184.169 | 184.619 | **First v6.7 MARKET entry** |
| AUD/JPY | SHORT | 113.385 | ~-8p | 113.185 | 113.635 | Legacy v6.6, 10x size |

**Balance:** $43,764.97 | **Equity:** ~$43,703

---

## 3. Sunday Resume Checklist

### Before starting (5:00 PM EST)

- [ ] Check Railway status: `railway status`
- [ ] Check system logs for crash over weekend: `railway logs --tail 50`
- [ ] Verify FXCM session reconnected: grep for "Connected to FXCM"
- [ ] Run state check: `railway run python3 check_state.py`
- [ ] Note any gap open on the 3 positions (prices may jump at open)

### After resume — Phase 3 Live Validation

Let the system run. The 3 existing positions will trigger events:
1. TP/SL hits (20p TP / 25p SL)
2. After a position closes → new MARKET_OPEN order may fire at next H1 bar close
3. Correlation filter should block 2nd/3rd JPY pair in same cycle
4. RSI gates should block invalid signals (now logged as `[RSI GATE]`)

### Quick monitoring command

```bash
railway logs --tail 200 | grep -E "\[RSI GATE\]|Order FAILED|Order placed!|P1 filtered|Bar already|Cooldown active|correlation filter|TP HIT|SL HIT|Trailing|PERIODIC REPORT"
```

---

## 4. Phase 3 Validation Checks

| # | Check | What to Grep For | Expected |
|---|-------|------------------|----------|
| 3.1 | Order failures | `Order FAILED` | 0 occurrences |
| 3.2 | Order fills | `Order placed!` | ≥1 occurrence when positions close |
| 3.3 | RSI gates | `[RSI GATE]` | Shows blocked signals (RSI ≤40 or ≥60) |
| 3.4 | P1 filter | `P1 filtered` | Shows blocks for <2p from swing |
| 3.5 | Bar dedup | `Bar already processed` | ≤1 signal per H1 bar per pair |
| 3.6 | Cooldown | `Cooldown active` | Stops after 30 min |
| 3.7 | Correlation filter | `correlation filter active` | Blocks 2nd/3rd JPY in same cycle |
| 3.8 | TP/SL hits | `TP HIT` / `SL HIT` | Verify against entry price |
| 3.9 | PnL | `PERIODIC REPORT` | Track balance change over time |

---

## 5. Known Bug — Trailing Stop

The trailing SL check is nested inside `elif pnl_pips >= TRAIL_ACTIVATE_PIPS` (line 946). Once price retraces below +15p profit, the trailing SL check is **unreachable**. The trailing stop can activate but can never trigger a close after retracement. Needs structural refactor.

## 6. Expected Weekend Gap Behavior

- AUD/JPY SHORT is closest to SL (~-8p of 25p). If gaps against at open, may hit SL.
- EUR/JPY SHORT at ~-5p — moderate gap risk both directions.
- GBP/JPY SHORT near breakeven — likely survives gap.
- If all 3 survive, the first H1 bar close after open (minute >= 50) may trigger new signals after positions close.

---

## 7. Phase 4 Decision Points (after validation)

Answer these after 24-48h of validation data:

| Question | How to Decide |
|----------|--------------|
| WR > 55%? | Count TP hits vs SL hits |
| PnL positive? | Check balance change over test period |
| Any new bugs? | Review log for unexpected errors |
| Reverse signal direction? | If WR < 50%, consider flipping |
| Tighten RSI thresholds? | If many borderline entries hit SL |
| Restore LIMIT entries? | If MARKET entry PnL is worse than expected |
| Adjust cooldown? | If too many or too few signals |
