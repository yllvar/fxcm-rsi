# v6.7 — Current State & Known Issues

## File: `live_trading_production.py` (1,275 lines)
## Railway: forex-paper-trading (deploy: 9542c368)

---

## Current Progress (2026-05-08 Fri)

| Phase | Status | Notes |
|-------|--------|-------|
| Phase 1 — Code Cleanup | ✅ Complete | All doc fixes, dead code removal, duplicate import |
| Phase 2 — Functional Fixes | ✅ Complete | Correlation filter + bar dedup timing deployed |
| Phase 3 — Live Validation | 🔄 In progress | ~10h window before weekend close (Fri 5pm EST) |
| Phase 4 — Decision Point | ⏳ Pending | After Phase 3 completes |

**Baseline (2026-05-08 11:51 UTC):** Balance=$43,764.97, Equity=$43,731.22, Float=-$33.75, 3 open positions

**RSI Threshold Analysis (8 months H1 data, 6,200+ bars per pair):**
| Option | Config | Combined WR |
|--------|--------|-------------|
| Current | MR 40/60, BO 40/60 | 56.23% |
| **B** | **MR 65/35, BO 40/60** | **57.31% ✅** |
| A | Unified 65/35 | 55.26% |
| C | Unified 50/50 | 55.40% |
**Winner: Option B** — MR tightened to 65/35 (stronger mean reversion), BO kept at 40/60 (momentum following). BO paths have 71-87% WR when they fire.

---

## 1. Current Signal Logic

### Constants

| Constant | Value | Purpose | Status |
|----------|-------|---------|--------|
| TP_PIPS | 20 | Fixed take profit | ✅ |
| MIN_SL_PIPS | 25 | Fixed stop loss (ATR-based rejected by data) | ✅ |
| SIGNAL_TIMEFRAME | 'H1' | Signal data timeframe (restored from m15 bug) | ✅ |
| COOLDOWN_MINUTES | 30 | Cooldown between signals on same pair | ✅ |
| CHECK_INTERVAL | 10 | Main loop cycle (seconds) | ✅ |
| MEAN_REVERSION_THRESHOLD | 35.0 | Max distance from swing for signal | ✅ |
| MAX_OPEN_POSITIONS | 3 | Global position limit | ✅ |
| ATR_SL_MULTIPLIER | 1.5 | **Dead — not used for SL (SL is fixed at 25)** — kept for test imports | ❌ |
| MAX_ERROR_RETRIES | 5 | Consecutive errors before shutdown | ✅ |

### Signal Paths (all in `get_adaptive_signal()`)

| Priority | Path | Entry | RSI Gate | Trend Gate | Distance Gate |
|----------|------|-------|----------|------------|---------------|
| 1 | MR SHORT at swing_high | MARKET at bid | RSI > 65 | NOT uptrend | ≤ 35p |
| 2 | BO SHORT below swing_low | MARKET at bid | RSI < 60 | NOT uptrend | ≤ 35p |
| 3 | MR LONG at swing_low | MARKET at ask | RSI < 35 | NOT downtrend | ≤ 35p |
| 4 | BO LONG above swing_high | MARKET at ask | RSI > 40 | NOT downtrend | ≤ 35p |

### Pre-signal Filters (before path selection)

| Filter | Condition | Effect |
|--------|-----------|--------|
| P1 | Distance < 2p from nearest swing | Blocks signal |
| Spread | Spread > 6 pips | Blocks signal |
| DI invalid | NaN or 0 | Blocks signal |
| RSI NaN | RSI unavailable | Blocks signal |
| No swings | No swing points found | Blocks signal |

### Post-signal Guards (in `check_signals()`)

| Guard | Condition | Effect |
|-------|-----------|--------|
| Position limit | Global positions ≥ 3 | Skip all pairs |
| Per-pair position | Position exists for this pair | Skip this pair |
| Cooldown | < 30 min since last signal on this pair | Skip this pair |
| Bar dedup | Already processed this H1 bar | Skip this pair |
| Correlation filter | Another pair already traded this cycle | Skip this pair |

---

## 2. Known Code Issues

### A. Documentation / Comments — RESOLVED in Phase 1

| Location | Issue | Fix |
|----------|-------|-----|
| Line 3 | "v6.6 - LIMIT entries" → "v6.7 - MARKET entries" | ✅ Fixed |
| Line 62 | "Reverted signal direction" → "RSI gates restored" | ✅ Fixed |
| Line 411 | "Get m15 data" → "Get H1 data" | ✅ Fixed |
| Lines 477, 482 | Log "< 5p" → "< 2p" | ✅ Fixed |
| Lines 524-526 | "MR-ONLY SIGNAL LOGIC" → "All 4 signal paths" | ✅ Fixed |
| Lines 652, 671 | "ATR-based SL" → "Fixed SL" | ✅ Fixed |

### B. Dead Code — mostly resolved

| Location | Code | Status |
|----------|------|--------|
| Line 62 | `ATR_SL_MULTIPLIER = 1.5` | ⚠️ Kept — logs/imports reference it |
| Line 107-110 | `self.pullback_tracking = {}` | ✅ Removed |
| Line 494-495 | `get_recent_swing()` results | ✅ Still used for P1 distance + guard |
| Line 877-878 | SL migration comment (25 != 25 never triggers) | ⚠️ Harmless, cosmetic |
| Line 9, 29 | Duplicate `import sys` | ✅ Removed |

### C. Functional Gaps — correlation filter + bar dedup fixed

| Gap | Impact | Status |
|-----|--------|--------|
| No correlation filter | All 3 JPY pairs enter simultaneously | ✅ Fixed — `_signal_fired_this_cycle` |
| Bar dedup at random time | Signal not tied to H1 close | ✅ Fixed — `minute >= 50` check |
| MARKET entry worse than LIMIT | Entry 5-20p worse | ⚠️ Accepted tradeoff (Option B) |
| BO LONG RSI >40 doesn't block overbought | RSI=77 still passes | ⚠️ Known, matches original v6.6 behavior |
| Close resets cooldown | Prevents new signal for 30 min | ⚠️ Acceptable (per-pair position check already exists) |
| **NO_SWING return missing sl_pips** | `get_adaptive_signal()` returns 6 values instead of 7 → crash on caller | ✅ **Fixed** — added `sl_pips` to return |
| **Trailing SL unreachable after retracement** | Trailing SL check is inside `pnl_pips >= TRAIL_ACTIVATE_PIPS` block → once price drops below +15p, trailing SL can never trigger | ❌ **Structural bug** — needs refactor |

---

## 3. Pending Test Items

| # | Test | What to Verify | Priority | Status |
|---|------|----------------|----------|--------|
| 1 | RSI gates block bad entries | Weak-RSI signals blocked (<35 LONG, >65 SHORT for MR; <60 SHORT, >40 LONG for BO) | HIGH | ✅ Option B deployed — MR 65/35, BO 40/60 |
| 2 | P1 filter blocks <2p signals | Logs show "P1 filtered" near swing | HIGH | ⏳ |
| 3 | Bar dedup fires once per H1 bar | "Bar already processed" after first signal | HIGH | ⏳ |
| 4 | Cooldown works at 30 min | "Cooldown active" stops after 30 min | MEDIUM | ⏳ |
| 5 | MARKET_OPEN orders fill | "Order placed!" — no "Order FAILED" | HIGH | ⏳ |
| 6 | 3 pair simultaneous entry | JPY pairs enter together on bar boundary | MEDIUM | ⏳ (correlation filter should block) |
| 7 | Close position verification | "Close confirmed" vs "Close pending" | LOW | ⏳ |
| 8 | TP=20 hit before SL=25 | Which hits first for opened positions | MEDIUM | ⏳ |
| 9 | H1 trend filter correctly gates | SHORT blocked in UP trend, LONG in DOWN | MEDIUM | ⏳ |
| 10 | Trailing stop activates at +15p | Position reaches +15p profit | LOW | ⏳ |

**Weekend note:** Market closes Fri ~5pm EST. Only ~10-12h of validation available this week. Resume Sunday 5pm EST.

---

## 4. Recent Changes (commit history)

| Commit | Description |
|--------|-------------|
| `9542c368` | (deployed) H1 trend filter changed from sequential up-count to close-vs-first (catches trending that 3-of-6 misses). Tested +4.4pp WR on 8 months data. |
| `92c2c367` | NO_SWING return bugfix (missing sl_pips); test gap coverage (34 new tests → 208 total) |
| `ca074ab0` | RSI threshold tuning — MR 65/35, BO 40/60 (Option B) — RSI gate logging added |
| `82e50c7` | Phase 1 cleanup + Phase 2 fixes (correlation filter, bar dedup timing) |
| `15e340f` | Restore RSI gates (LONG>40, SHORT<60) |
| `7e9be67` | Fix — remove TIF.GTC from MARKET_OPEN |
| `23716ef` | Test coverage — cooldown, P1, bar dedup, MARKET_OPEN |
| `36f4bcd` | 4 surgical fixes — bar cleanup, unused param, SL persistence, P1→2p |
| `f431bf5` | Remove ORDERS scan — MARKET_OPEN fills instantly |
| `6b9dfe8` | Replace H4 trend filter with H1 close-based (6x H1 bars) |
| `0067662` | Option B — MARKET entry at H1 bar close, bar dedup |

---

## 5. Test Coverage Audit (2026-05-08)

**New file:** `tests/test_v67_gap_coverage.py` (34 tests) — targets previously uncovered paths.

| Module | Coverage | Tests |
|--------|----------|-------|
| RSI gates (real get_adaptive_signal) | MR SHORT >65, MR LONG <35 verified | 2 |
| Place order prices | Entry bid/ask, TP/SL calc, 100K, MARKET_OPEN type, custom SL | 8 |
| Correlation filter | First pair fires, second blocked, flag resets | 2 |
| Bar dedup timing | Minute <50 blocked, >=50 allowed, bar_key dedup, new hour | 4 |
| check_signals guards | Position limit, per-pair, cooldown, failed-order flag | 4 |
| manage_positions | TP/SL trigger, trailing activate, trailing logged, state cleanup | 10 |
| P1 filter | No-crash verification (far from swing, at swing) | 2 |
| RSI gate log messages | [RSI GATE] log fires on block | 2 |

**Previously tested:** standalone unit tests in test_v63.py (86 tests), test_v62.py (63 tests), test_live_trading.py (25 tests — different strategy)

**Total: 208 tests all passing.**
