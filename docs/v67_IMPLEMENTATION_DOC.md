# v6.7 — Current State & Known Issues

## File: `live_trading_production.py` (1,256 lines)
## Railway: forex-paper-trading (deploy: 97a07ac7)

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
| ATR_SL_MULTIPLIER | 1.5 | **Dead — not used for SL (SL is fixed at 25)** | ❌ |
| MAX_ERROR_RETRIES | 5 | Consecutive errors before shutdown | ✅ |

### Signal Paths (all in `get_adaptive_signal()`)

| Priority | Path | Entry | RSI Gate | Trend Gate | Distance Gate |
|----------|------|-------|----------|------------|---------------|
| 1 | MR SHORT at swing_high | MARKET at bid | RSI > 40 | NOT uptrend | ≤ 35p |
| 2 | BO SHORT below swing_low | MARKET at bid | RSI < 60 | NOT uptrend | ≤ 35p |
| 3 | MR LONG at swing_low | MARKET at ask | RSI < 60 | NOT downtrend | ≤ 35p |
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

---

## 2. Known Code Issues

### A. Documentation / Comments Outdated

| Location | Current | Should Be |
|----------|---------|-----------|
| Line 3 | "v6.6 - LIMIT entries" | "v6.7 - MARKET entries" |
| Line 62 | "Reverted signal direction" | "RSI gates restored" |
| Line 411 | "Get m15 data" | "Get H1 data" |
| Line 477, 482 | Log says "< 5p" | Should say "< 2p" |
| Line 524-526 | "MR-ONLY SIGNAL LOGIC" | "All 4 signal paths" |
| Line 652, 671 | "ATR-based SL" | "Fixed SL" |

### B. Dead Code (not doing anything useful)

| Location | Code | Why Dead |
|----------|------|----------|
| Line 64 | `ATR_SL_MULTIPLIER = 1.5` | SL is fixed at MIN_SL_PIPS, ATR multiplier unused |
| Line 107-110 | `self.pullback_tracking = {}` | Initialized but never read or written |
| Line 494-495 | `get_recent_swing()` → `swing_high/swing_low` | Results stored but only used for logging, not signals |
| Line 877-878 | SL migration code | Never triggers (25 != 25 is always False) |
| Line 9, 29 | `import sys` twice | Second import is redundant |

### C. Functional Gaps

| Gap | Impact | Fix |
|-----|--------|-----|
| No correlation filter | All 3 JPY pairs can enter simultaneously on same H1 bar | Add `_signal_fired_this_cycle` flag |
| Bar dedup uses `:00` minute (hour start) | Signal fires at random cycle within the hour, not at bar close | Change key to check `minute >= 50` |
| Trade enters at current market price (worse than LIMIT at swing) | Entry is 5-20p worse than original LIMIT strategy | Option B tradeoff — accepted |
| BO LONG RSI threshold (RSI > 40) doesn't block overbought entries | RSI=77 still passes for breakouts | Original code had same threshold |
| Close position resets cooldown for the pair | Prevents new signals on that pair for 30 min after closing | Already have per-pair position check |

---

## 3. Pending Test Items

| # | Test | What to Verify | Priority |
|---|------|----------------|----------|
| 1 | RSI gates block bad entries | Run 24h, check that signals with weak RSI (<40 for LONG, >60 for SHORT) are blocked | HIGH |
| 2 | P1 filter blocks <2p signals | Check logs for "P1 filtered" messages when price is near swing | HIGH |
| 3 | Bar dedup fires once per H1 bar | Check every cycle after first signal shows "Bar already processed" | HIGH |
| 4 | Cooldown works at 30 min | Check "Cooldown active" stops after 30 min | MEDIUM |
| 5 | MARKET_OPEN orders fill | Check logs for "Order placed!" — no "Order FAILED" | HIGH |
| 6 | 3 pair simultaneous entry | Check if JPY pairs enter together on bar boundary | MEDIUM |
| 7 | Close position verification | Check "Close confirmed" vs "Close pending" after close | LOW |
| 8 | TP=20 hit before SL=25 | Check which hits first for opened positions | MEDIUM |
| 9 | H1 trend filter correctly gates | Check SHORT blocked in UP trend, LONG blocked in DOWN | MEDIUM |
| 10 | Trailing stop activates at +15p | Only happens if position reaches +15p | LOW |
