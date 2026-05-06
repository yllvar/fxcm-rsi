# v6.5 Code Review & Rewrite Plan
## File: `live_trading_production.py` — Total: 1,420 lines, ~40 functions

---

## Section A: Preamble (lines 1-216)

### A1. Docstring / Changelog (lines 1-71)
- **Issue:** Bloated. Accumulated version history from v5.0 through v6.5 (10+ versions).
- **Fix:** Replace with single brief header. Archive changelog to separate file.

### A2. Imports (lines 73-87)
- **Issue:** None
- **Fix:** Keep as-is

### A3. Economic Data Module (lines 89-99)
- **Issue:** Dead code. `ECONOMIC_DATA_ENABLED = False` hardcoded. Import of `economic_event_alerts` and `rate_differential_analysis` always fails. The try/except catches silently.
- **Fix:** Delete entirely

### A4. Logging Setup (lines 101-112)
- **Issue:** None
- **Fix:** Keep as-is

### A5. Constants: `PAIRS_CONFIG` (lines 114-135)
- **Issue:** Contains entries for `NZD/USD` and `USD/CHF` which are NOT in the `PAIRS` list. These are dead config.
- **Fix:** Remove NZD/USD and USD/CHF entries

### A6. Constants: Strategy Constants (lines 137-155)
- **Issues:**
  - `RSI_OVERSOLD = 30` (line 138): Defined but never used. All RSI checks use hardcoded `40` / `60` in `get_adaptive_signal`
  - `RSI_OVERBOUGHT = 70` (line 139): Same — never used
  - `SMA_PERIOD = 20` (line 140): Defined but `calculate_sma` is never called
  - `SL_PIPS = 25` (line 142): Marked `DEPRECATED` but remains in code
  - `SCALE_OUT_PIPS = 20` (line 147): Never referenced in code
  - `TRAIL_PIPS = 10` (line 148): Never referenced in code
  - `COMPOUND_PCT = 10` (line 151): Kelly criterion parameter — never used in any position sizing logic
- **Fix:** Remove unused constants. Keep only: `RSI_PERIOD`, `TP_PIPS`, `MIN_SL_PIPS`, `VERSION`, `ATR_PERIOD`, `ATR_SL_MULTIPLIER`, `TRAIL_ACTIVATE_PIPS`, `TRAIL_STOP_PIPS`, `SIGNAL_TIMEFRAME`, `SIGNAL_DAYS`, `COOLDOWN_MINUTES`, `CHECK_INTERVAL`

### A7. Constants: v3.5 Thresholds (lines 157-165)
- **Issues:**
  - Comments reference "April 10, 2026" — very old
  - `LEVEL_DISTANCE_PIPS = 25` (line 165): Never referenced in code
  - `ADX_RANGE = 25` (line 164): Used ONLY for regime classification logging, not for signal decisions
- **Fix:** Remove `LEVEL_DISTANCE_PIPS`. Keep `ADX_STRONG_TREND`, `ADX_RANGE` but move ADX_RANGE usage note to inline comment

### A8. Constants: Session Filter (lines 167-186)
- **Issues:**
  - `SESSION_FILTER_ENABLED = False` hardcoded — entire block is dead code
  - `TOKYO_SESSION_START`, `TOKYO_SESSION_END`, `LONDON_SESSION_START`, `LONDON_SESSION_END`, `NY_SESSION_START`, `NY_SESSION_END` — only used by `_get_current_session` which is never called
  - `PAIR_SESSION_MAP` — never used
- **Fix:** Delete entire block (20 lines)

### A9. Constants: Entry Distance & Pullback (lines 188-208)
- **Issues:**
  - `MAX_ENTRY_DISTANCE_PIPS = 15` (line 195): **Never referenced anywhere in code**
  - `MEAN_REVERSION_THRESHOLD = 35.0` (line 196): Used in `get_adaptive_signal` — KEEP
  - `PULLBACK_MIN_DISTANCE = 5` (line 200): Never referenced
  - `PULLBACK_RETURN_PIPS = 10` (line 201): Never referenced
  - `PULLBACK_LOOKBACK = 20` (line 202): Never referenced
  - `VOLUME_LOOKBACK = 20` (line 205): Never referenced
  - `VOLUME_MULTIPLIER = 1.5` (line 206): Never referenced
  - `SPREAD_MULTIPLIER = 2.0` (line 207): Never referenced
  - `OBV_DIVERGENCE_LOOKBACK = 10` (line 208): Never referenced
- **Fix:** Keep only `MEAN_REVERSION_THRESHOLD`. Delete all others.

### A10. Credentials (lines 210-213)
- **Issue:** None
- **Fix:** Keep as-is

### A11. `PAIRS` + `MAX_OPEN_POSITIONS` (lines 215-216)
- **Issue:** None
- **Fix:** Keep as-is

---

## Section B: `class RSILiveTrader` (lines 219-1416)

### B1. `__init__` (lines 224-312)
- **Total lines:** 89
- **Current state:**
  - Stores: `fx`, `account`, `last_signal_time`, `is_running`, `start_time`, `last_report_time`
  - Stats: `total_checks`, `total_signals`, `total_trades`, `trade_history`
  - **Unused tracking vars:**
    - `pullback_tracking` (line 241): Initialized but no code writes to or reads from it
    - `trailing_activated` (line 245): Used in `manage_positions` lines 1115-1128 — KEEP
    - `trailing_sl_level` (line 246): Used in `manage_positions` — KEEP
    - `position_sl_pips` (line 249): Used throughout — KEEP but needs per-trade_id fix
  - **Dead code:**
    - `economic_alert_system` (line 252): Always None
    - `rate_analysis` (line 253): Always None
    - 8 lines setup for economic data (lines 257-265): Never executes
  - **Git fingerprint block (lines 274-311):** 38 lines of logging that runs `git rev-parse`, `git status`, `hashlib.md5` on every startup. High overhead for cosmetic logging.
- **Fix:** Remove pullback_tracking, economic_alert_system initialization, rate_analysis initialization, economic data setup block. Strip git fingerprint to essential (commit hash only, no MD5, no git status).

### B2. `_signal_handler` (lines 314-317)
- **Issue:** None
- **Fix:** Keep as-is

### B3. `connect` (lines 319-339)
- **Issue:** None
- **Fix:** Keep as-is

### B4. `disconnect` (lines 341-349)
- **Issue:** None
- **Fix:** Keep as-is

### B5. `_get_current_session` (lines 351-360)
- **Issue:** **Never called.** Session filter is disabled (`SESSION_FILTER_ENABLED = False`), so this function is never invoked.
- **Fix:** Delete entirely

### B6. `get_offer` (lines 362-373)
- **Issue:** None
- **Fix:** Keep as-is

### B7. `get_historical_data` (lines 375-405)
- **Issue:** None
- **Fix:** Keep as-is

### B8. `calculate_rsi` (lines 407-413)
- **Issue:** None
- **Fix:** Keep as-is

### B9. `calculate_sma` (lines 415-418)
- **Issue:** **Never called.** No code in the file calls this function.
- **Fix:** Delete entirely

### B10. `calculate_adx` (lines 420-464)
- **Issue:** Heavy debug logging (lines 439-441, 458-462). `logger.debug` for ATR value plus `logger.info` for DI values every call. On H1 at 10s intervals, this is 360 log lines per hour per pair.
- **Fix:** Remove debug logging. Keep only essential info logs.

### B11. `calculate_swing_points` (lines 466-506)
- **Total lines:** 41
- **Issues:**
  - **LOOK-AHEAD BIAS (CRITICAL BUG):** Line 487 and 498 check `df['High'].iloc[i+j]` where j goes 1 to lookback. This looks `lookback` bars INTO THE FUTURE. The system can't know bar `i+3` when bar `i` just closed. On H1 with lookback=3, this means a swing is only confirmed 45 minutes AFTER it occurred.
  - `df = df.copy()` at line 475 creates unnecessary copy for what should be an in-place operation
  - For loop with nested for loop (13 iterations × 3 inner = 39 checks per bar)
- **Fix:** Change to neighbor comparison (bar `i` vs `i-1` and `i+1`). Remove the `lookback` parameter. The current `lookback=3` effectively means "a swing is confirmed when bars on both sides are lower/higher" but using 3 bars each side introduces the 45-min delay.

### B12. `get_recent_swing` (lines 508-523)
- **Issue:** At line 521, uses `last_swing['High']` for swing_type='high' but the DataFrame column for swing highs is `SwingHigh` (capital S, H). It should use `last_swing['SwingHigh']`. Same for low using `SwingLow`. 
- **Proof of bug:** `calculate_swing_points` sets `df['SwingHigh']` (capital S, capital H) and `df['SwingLow']` at lines 492-493 and 502-503. But `get_recent_swing` at line 521 reads `last_swing['High']` (capital H only). The column name mismatch means it reads the raw candle High, not the filtered SwingHigh. This is functionally OK because the filter `df['IsSwingHigh'] == True` only selects rows marked as swing highs, and on those rows `SwingHigh == High` anyway. But it's semantically incorrect.
- **Fix:** Change `last_swing['High']` to `last_swing['SwingHigh']` and `last_swing['Low']` to `last_swing['SwingLow']` for correctness.

### B13. `get_nearest_swing` (lines 525-545)
- **Issue:** Same column name issue as B12. Uses `swings['SwingHigh']` correctly at line 536 — OK. Same for low.
- **Fix:** Keep as-is

### B14. `calculate_atr` (lines 547-560)
- **Issue:** None
- **Fix:** Keep as-is

### B15. `get_adaptive_signal` — THE CORE (lines 562-773)
- **Total lines:** 212
- **Issues:**
  - **Redundant DI + trend filter (6 H4 bars):** Lines 702-715 compute a price-action trend filter (6 H4 bars) that duplicates the DI-based direction filter (lines 633-634). Both determine trend direction but use different methods. This creates confusion: the DI filter sets `trend_direction` (logged but NOT used for signal decisions), while the 6-H4-bar filter sets `recent_uptrend` / `recent_downtrend` (actually used to block signals). The DI filter (lines 633-634) is logged but never referenced again.
  - **Dead code comment block:** Lines 690-692 contain a comment "MR-ONLY SIGNAL LOGIC" that refers to a removed strategy. The current code checks ALL 4 signal paths (MR SHORT, BO SHORT, MR LONG, BO LONG), but the comment says "No DI filter, no breakout, no counter-trend." This is misleading.
  - **Look-ahead bias in swing detection (inherited from B11):** `get_recent_swing` and `get_nearest_swing` both use `calculate_swing_points` which has look-ahead bias. This means the swing levels used for signals may not have been detectable at the time.
  - **H1 vs H4 mismatch:** Lines 694-695 call `get_nearest_swing(df_signal, ...)` on H1 data. But `get_recent_swing` at lines 659-660 also uses H1 data. This is consistent now, but the `df_signal` swings are calculated fresh each call (10-second intervals) on the same data, which is wasteful.
  - **Repeated DataFrame operations:** Every call recalculates `calculate_rsi`, `calculate_atr`, `calculate_swing_points` on the full history. This happens every 10 seconds per pair. For H1 with 48 bars/day × 2 days = 96 bars, this is fast. But combined with H4 calculation, it's still redundant.
  - **Unused regime classification:** Lines 677-684 compute `regime` from ADX, but regime is ONLY used for logging at lines 949-956. No signal decision depends on regime.
- **Fix:** Remove redundant DI filter code (lines 633-634, 636, 652-656). Remove unused regime computation (lines 677-684 can be inlined as a log string). Keep the 6-H4-bar trend filter. Move RSI/ADX/DI constant references to use the named constants. Relocate or cache data fetching (optimization for later pass).

### B16. `get_open_positions` (lines 775-795)
- **BUG (CRITICAL):** Reads `ForexConnect.TRADES` table only. LIMIT_ENTRY orders sit in `ForexConnect.ORDERS` table and are invisible. This is the root cause of the duplicate order bug (see Section C #1).
  - Line 778: `trades_table = self.fx.get_table(ForexConnect.TRADES)` — does NOT check ORDERS
  - Line 782: `if instrument is None or trade.instrument == instrument` — OK
  - Line 784: Direction mapping assumes 'B' = LONG, 'S' = SHORT. This is FXCM-specific, no issue.
- **Fix:** Also check `ForexConnect.ORDERS` table for pending entries on the same instrument. Return count that includes both TRADES + ORDERS.

### B17. `place_order` (lines 797-895)
- **Total lines:** 99
- **Issues:**
  - **BUG: Always LIMIT_ENTRY (line 849):** `order_type=fxcorepy.Constants.Orders.LIMIT_ENTRY` hardcoded. No support for STOP_ENTRY or MARKET orders.
  - **Redundant base_unit_size fetch (lines 812-814):** `base_unit_size` is fetched from trading_settings but never used. The position is hard-coded to 100,000 units at line 817.
  - No pending-order deduplication: see B16 / C1.
  - Multiple exceptions: `get_offer` called at line 800, `get_table(ACCOUNTS)` at line 805 — both are also called in `check_signals` before this method. Redundant fetches.
- **Fix:** Remove `base_unit_size` fetch. Add order type parameter (LIMIT / STOP / MARKET). Keep entry at swing level as default.

### B18. `check_signals` (lines 897-1002)
- **Total lines:** 106
- **Issues:**
  - **BUG: Global position limit at line 902-905** — `get_open_positions()` returns all TRADES only, not ORDERS. So pending LIMIT orders don't count toward `MAX_OPEN_POSITIONS = 3`. This allows more entries than the limit.
  - **Dead session filter code:** Lines 922-930 are wrapped in `if SESSION_FILTER_ENABLED:` which is False. 9 lines of dead code execute every cycle but accomplish nothing.
  - **Redundant security check:** Lines 970-973 check `if signal is None` again, but `get_adaptive_signal` already returns None as a failure case, and line 948 already handles the signal-is-None case with a `continue`. Lines 970-973 are dead code.
  - **Redundant offer fetch:** Line 932 calls `self.get_offer(instrument)`, then line 645 of `get_adaptive_signal` calls it AGAIN. Double API call.
  - **`d1_trend` reference (line 972):** Variable `d1_trend` is referenced at line 972 but never defined in the scope. This would raise a `NameError` if line 970-973 ever executed (but it's dead code, so it never runs). Nevertheless, this is a latent bug.
  - **Redundant logging:** Lines 975-981 duplicate information already logged in `get_adaptive_signal` and `place_order`.
- **Fix:** Remove session filter block. Remove dead code at lines 970-973. Pass `offer` from `check_signals` to `get_adaptive_signal` to avoid double fetch. Fix `d1_trend` reference. Add pending order count to position limit.

### B19. `_save_trade` (lines 1004-1021)
- **Issue:** None
- **Fix:** Keep as-is

### B20. `_save_position_snapshot` (lines 1023-1035)
- **Issue:** None
- **Fix:** Keep as-is

### B21. `manage_positions` (lines 1037-1137)
- **Total lines:** 101
- **Issues:**
  - **BUG: Per-instrument SL tracking (lines 1063-1064, 1106, 1112, 1129):** `self.position_sl_pips` is keyed by `instrument` (e.g., `'EUR/JPY'`). When multiple positions exist on the same instrument (as proven with 3 EUR/JPY SHORTs), they ALL share the same `position_sl_pips['EUR/JPY']` value. When one position closes, `pop(instrument)` removes the SL tracking for ALL positions. And the P/L log prints 3 identical lines per cycle because all 3 trades in the TRADES table have the same entry price.
  - **Redundant pip_value calculation (line 1080):** Recomputes pip_value on every iteration. Could be precomputed per instrument.
  - **offer fetch loop (lines 1066-1071):** O(n) linear scan through offers table for each trade. If 4 trades + 3 pairs, this is 12 iterations per cycle. Minor inefficiency.
  - **Trailing stop bug risk (line 1124):** The trailing SL condition uses `current_rate <= self.trailing_sl_level.get(instrument, 0) if direction > 0 else current_rate >= self.trailing_sl_level.get(instrument, float('inf'))`. If `self.trailing_sl_level[instrument]` was already set in a PREVIOUS position but not cleared, the `get(..., float('inf'))` fallback for SHORT means the condition `current_rate >= float('inf')` is NEVER True. This is fine but fragile.
- **Fix:** Key `position_sl_pips` and `trailing_activated` / `trailing_sl_level` by `trade_id` (string) instead of `instrument`. Precompute pip_value per instrument outside the trade loop. Simplify trailing SL condition.

### B22. `close_position` (lines 1139-1205)
- **Total lines:** 67
- **Issues:**
  - **BUG: Cooldown reset (line 1199):** `self.last_signal_time[instrument] = datetime.now()` resets cooldown for the PAIR, not the specific trade. When one of 3 EUR/JPY positions closes, it resets cooldown for ALL future EUR/JPY signals, even though the other 2 positions are still open. But `check_signals` at line 937 checks for existing positions first, so an open position on the same pair would block anyway. So the bug is currently masked.
  - **Redundant file writes (lines 1194-1196):** Writes full trade history to disk on EVERY close. For a high-frequency system, this is many disk I/O operations. Should buffer writes.
- **Fix:** Change cooldown reset to be per-trade or remove the redundant `last_signal_time` update when other positions still exist for the same pair. Buffer trade_history writes (batch every N closes or every X seconds).

### B23. `_periodic_report` (lines 1207-1237)
- **Issue:** None
- **Fix:** Keep as-is

### B24. `_check_economic_alerts` (lines 1239-1277)
- **Issue:** **Dead code.** `ECONOMIC_DATA_ENABLED = False`, `self.economic_alert_system` is always None, `self.rate_analysis` is always None. The method is called at line 1391 inside `if self.economic_alert_system:` which is always False. The entire method never executes.
- **Fix:** Delete entirely (39 lines)

### B25. `_final_report` (lines 1279-1308)
- **Issue:** None
- **Fix:** Keep as-is

### B26. `run` (lines 1310-1410)
- **Total lines:** 101
- **Issues:**
  - **Startup sanity checks (lines 1318-1363):**
    - Check 1 (line 1326-1332): Verifies offers for all pairs — useful
    - Check 2 (lines 1335-1344): Runs test signal — useful
    - Check 3 (lines 1347-1361): Logs config — useful. But also logs `MAX_ENTRY_DISTANCE_PIPS` which is an unused constant
  - **Cooldown clear (line 1366):** `self.last_signal_time = {}` — this clears cooldown on EVERY RESTART. If the system restarts, any pending LIMIT orders from the previous run will fill, and the system will fire new signals immediately because cooldown was reset. This is Bug C5.
  - **Economic data dead code (lines 1390-1393):** Calls `_check_economic_alerts` which never executes
  - **`time.sleep(60)` at line 1406:** Error recovery sleep of 60 seconds. No maximum retry count — infinite error loop possible.
- **Fix:** Remove economic data call. Remove `MAX_ENTRY_DISTANCE_PIPS` from config log. Add comment about cooldown clear intentional. Add max retry to error recovery.

### B27. `main()` (lines 1413-1416)
- **Current state:** 4-line function that creates `RSILiveTrader()` and calls `trader.run()`
- **Issue:** None
- **Fix:** Keep as-is

### B28. `if __name__ == "__main__":` (lines 1419-1420)
- **Current state:** Standard Python guard, calls `main()`
- **Issue:** None
- **Fix:** Keep as-is

---

## Section C: Bugs — Confirmed & Measured

### C1: No Pending Order Dedup
- **Severity:** CRITICAL
- **Code location:** `get_open_positions()` lines 775-795 + `check_signals()` lines 937-941
- **Proof:** TRADES table has 3 identical EUR/JPY SHORT at 183.553 (verified via Railway `railway run`). Each was placed by separate signal cycle because `get_open_positions()` only checks TRADES, not ORDERS.
- **Impact:** Multiple positions at same level. System opens more trades than intended.
- **Fix:** Add `ForexConnect.ORDERS` check to `get_open_positions()`. Count pending orders toward `MAX_OPEN_POSITIONS`.

### C2: `calculate_swing_points` Look-Ahead Bias
- **Severity:** HIGH
- **Code location:** `calculate_swing_points()` lines 483-504
- **Proof:** Line 487: `df['High'].iloc[i+j]` — checks `lookback` bars AHEAD. On H1 with lookback=3, each swing is only confirmed 45 minutes after it forms.
- **Impact:** Signal detection is delayed by 45 minutes. System reacts to old swings.
- **Fix:** Change to neighbor comparison: swing high = `High[i] > High[i-1] and High[i] > High[i+1]`. Only 1 bar ahead instead of 3.

### C3: Per-Instrument SL Tracking
- **Severity:** HIGH
- **Code location:** `manage_positions()` lines 1064, 1106, 1112, 1129
- **Proof:** `self.position_sl_pips` keyed by instrument (`'EUR/JPY'`). With 3 EUR/JPY positions, all share the same SL value. When one closes (`pop(instrument)`), tracking is lost for all.
- **Impact:** SL management corrupt when multiple positions on same pair. Can't tell which trade the SL belongs to.
- **Fix:** Key by `trade.trade_id` (string) instead of instrument.

### C4: Redundant Swing Detection on Every Call
- **Severity:** MEDIUM
- **Code location:** `get_adaptive_signal()` lines 591-597
- **Proof:** Every 10-second cycle, `get_adaptive_signal` fetches H1 data and recalculates RSI, ATR, and swing points from scratch. The data hasn't changed (H1 updates every 15 minutes).
- **Impact:** Unnecessary CPU and API calls. Not critical but wasteful.
- **Fix:** Cache the H1 data and only recalculate when new bars arrive (optimization pass).

### C5: Deployment Restart Clears Cooldown
- **Severity:** MEDIUM
- **Code location:** `run()` line 1366
- **Proof:** `self.last_signal_time = {}` on every startup. Any pending LIMIT orders from previous run are invisible (C1). New process fires signals immediately.
- **Impact:** After deploy, system aggressively opens orders until cooldown kicks in again.
- **Fix:** Read existing pending orders at startup and set initial cooldown from their creation time.

### C6: 11 Orphaned Orders in ORDERS Table
- **Severity:** MEDIUM
- **Code location:** No cleanup mechanism exists
- **Proof:** `ORDERS table size: 11` from Railway output. Previous deployments left pending LIMIT/STOP orders that never executed.
- **Impact:** Clutters order book. Unfilled orders from old swing levels may fill later at unfavorable prices.
- **Fix:** Add startup cleanup: cancel all pending orders for monitored pairs.

### C7: `RSI_OVERSOLD` / `RSI_OVERBOUGHT` Unused
- **Severity:** LOW
- **Fix:** Remove

### C8: `MAX_ENTRY_DISTANCE_PIPS` Unused
- **Severity:** LOW
- **Fix:** Remove

### C9: Session Filter Dead Code
- **Severity:** LOW
- **Fix:** Delete 44 lines

### C10: Economic Data Dead Code
- **Severity:** LOW
- **Fix:** Delete 60+ lines

---

## Section D: Unused / Dead Code Inventory

| # | Code Block | Lines | Proof of Dead |
|---|-----------|-------|---------------|
| D1 | Session filter constants | 167-186 | `SESSION_FILTER_ENABLED = False` |
| D2 | `_get_current_session` | 351-360 | Never called |
| D3 | Session filter in check_signals | 922-930 | `if SESSION_FILTER_ENABLED:` always False |
| D4 | Economic data imports | 89-99 | `ECONOMIC_DATA_ENABLED = False` |
| D5 | Economic data init | 251-265 | Always None |
| D6 | `_check_economic_alerts` | 1239-1277 | `if self.economic_alert_system:` always False |
| D7 | Economic call in run | 1390-1393 | Same guard |
| D8 | `calculate_sma` | 415-418 | Never called anywhere |
| D9 | `PULLBACK_*` constants | 200-202 | Never referenced |
| D10 | `VOLUME_*` / `OBV_*` constants | 204-208 | Never referenced |
| D11 | `LEVEL_DISTANCE_PIPS` | 165 | Never referenced |
| D12 | `MAX_ENTRY_DISTANCE_PIPS` | 195 | Never referenced |
| D13 | `RSI_OVERSOLD` / `RSI_OVERBOUGHT` | 138-139 | Never referenced |
| D14 | `SMA_PERIOD` | 140 | Only used by dead `calculate_sma` |
| D15 | `SCALE_OUT_PIPS` | 147 | Never referenced |
| D16 | `TRAIL_PIPS` | 148 | Never referenced |
| D17 | `COMPOUND_PCT` | 151 | Never referenced |
| D18 | `SL_PIPS` (deprecated) | 142 | Never referenced (MIN_SL_PIPS used instead) |
| D19 | NZD/USD, USD/CHF in PAIRS_CONFIG | 127-135 | Not in PAIRS list |
| D20 | `PAIR_SESSION_MAP` | 178-186 | Never used |
| D21 | Redundant signal check in check_signals | 970-973 | Never reached (already handled at 948-958) |
| D22 | `d1_trend` reference in check_signals | 972 | Variable never defined (latent NameError) |
| D23 | Regime classification computation | 677-684 | Only used for log messages at 949-956 |
| D24 | DI filter in get_adaptive_signal | 633-634 | Trend direction logged but never used for decisions |
| D25 | `base_unit_size` fetch in place_order | 812-814 | Never used |

---

## Section E: Implementation Plan — Execution Order

### Phase 1: Safety Net (do first, test after each step)

| Step | Action | Files | Risk |
|------|--------|-------|------|
| 1.1 | Add ORDERS check to `get_open_positions()` | live_trading_production.py | HIGH — changes position counting logic |
| 1.2 | Change `position_sl_pips` key from `instrument` to `trade_id` | live_trading_production.py | HIGH — affects manage_positions, close_position |
| 1.3 | Cancel orphaned orders at startup | live_trading_production.py | MEDIUM — deletes pending orders automatically |
| 1.4 | Run all 71 tests to verify no regression | tests/test_v63.py | — |

### Phase 2: Dead Code Removal

| Step | Action | Lines Removed |
|------|--------|---------------|
| 2.1 | Delete session filter (constants + method + check_signals block) | ~44 |
| 2.2 | Delete economic data (import + init + method + run call) | ~60 |
| 2.3 | Delete `calculate_sma` | ~4 |
| 2.4 | Delete unused constants (PULLBACK, VOLUME, OBV, LEVEL_DISTANCE, MAX_ENTRY_DISTANCE, RSI_OVERSOLD/OVERBOUGHT, SMA_PERIOD, SCALE_OUT, TRAIL_PIPS, COMPOUND_PCT, SL_PIPS, NZD/USD config) | ~30 |
| 2.5 | Delete redundant check_signals dead code (lines 970-973, session filter block) | ~8 |
| 2.6 | Delete regime classification (keep computation inline for log) | ~7 |
| 2.7 | Delete redundant DI filter logging in get_adaptive_signal | ~5 |
| 2.8 | Run all 71 tests | — |

### Phase 3: Core Bug Fixes

| Step | Action | Lines Changed |
|------|--------|---------------|
| 3.1 | Fix `calculate_swing_points` look-ahead bias (neighbor comparison) | ~15 |
| 3.2 | Fix `get_recent_swing` column names (`High` → `SwingHigh`) | ~2 |
| 3.3 | Fix `d1_trend` NameError (remove dead code) | ~1 |
| 3.4 | Reduce debug logging in `calculate_adx` | ~10 |
| 3.5 | Pass `offer` from `check_signals` to `get_adaptive_signal` to avoid double fetch | ~4 |
| 3.6 | Run all 71 tests | — |

### Phase 4: Cooldown & Startup Fixes

| Step | Action | Lines Changed |
|------|--------|---------------|
| 4.1 | Don't clear `last_signal_time` at startup — OR check ORDERS table for pending | ~3 |
| 4.2 | Add max retry count to error recovery in run() | ~3 |
| 4.3 | Remove redundant file writes in `close_position` (buffer trade history) | ~5 |
| 4.4 | Run all 71 tests | — |

### Phase 5: Logging & Error Catching Overhaul

#### Why This Is Needed

The current system has no way to diagnose issues without reading verbose Railway logs. Specific gaps:

| Gap | Example | Consequence |
|-----|---------|-------------|
| No per-trade-id in logs | `EUR/JPY: P/L = -10.3 pips` — doesn't say WHICH of 3 positions | Can't track individual trade lifecycle |
| No decision logging | Log shows RSI, ADX, swing distance but not WHICH signal path won or why others were rejected | Can't debug why a signal fired |
| Silent error swallowing | `except: pass` at line 346 in disconnect() | Any disconnect error is invisible |
| No retry on API calls | `get_offer()` returns None → just skips signal for one cycle | Temporary API glitch causes missed trades |
| No DataFrame bounds check | Multiple `iloc[-1]` calls without checking df length | Crashes if data is empty |
| Infinite error loop | `run()` has `while True` → sleep(60) → retry | System hangs in broken state |
| No trade context on close | `close_position()` logs PnL but not WHY it was opened (signal type, RSI at entry, entry level) | Can't analyze win/loss reasons from logs |

#### Logging Improvements

| Step | Location | Current | Fix |
|------|----------|---------|-----|
| 5.1 | `manage_positions()` (line 1101-1134) | Logs `P/L = {pnl_pips} pips (entry {rate}, current {rate}, SL={sl} pips)` | Add `trade_id`, signal type, and entry timestamp to every P/L log line. Format: `EUR/JPY [TID:12345] SHORT entry=183.553 SL=32.1 P/L=-10.3p (signal=MR_SHORT, age=2.1h)` |
| 5.2 | `get_adaptive_signal()` (lines 719-765) | Logs each signal path check independently | Log ONE consolidated decision line: `EUR/JPY SIGNAL=SHORT path=MR_SHORT rsi=45.2 swing_dist=12.3p trend=DOWN reason="MR SHORT at swing_high, RSI>40"`. This makes it clear which path won and WHY. |
| 5.3 | `check_signals()` (lines 975-981) | Duplicate logging of signal info already in get_adaptive_signal | Remove duplicate. Keep execution log line only. |
| 5.4 | `run()` startup (lines 1318-1363) | Logs static config every startup | Add diagnostic: log count of existing TRADES + ORDERS + orphaned orders at startup |
| 5.5 | Log levels | All INFO | Console handler → WARNING. File handler → INFO. Reduces Railway log spam by 90%. |

#### Error Catching Improvements

| Step | Location | Current | Fix |
|------|----------|---------|-----|
| 5.6 | `disconnect()` (line 346) | `except: pass` — silences ALL errors | `except Exception as e: logger.warning(f"Disconnect error: {e}")` |
| 5.7 | `get_offer()` (line 371) | `except Exception as e: logger.error(...)` No retry | Add 1 retry with 1-second delay before returning None |
| 5.8 | `place_order()` (line 887) | `except Exception as e:` — logs error but not full context | Log full signal context: instrument, direction, entry_level, sl_pips, current price, spread, RSI, trend |
| 5.9 | `manage_positions()` (line 1037) | All trades in a single try block | Add per-trade try/except with continue so one failing trade doesn't crash the entire loop |
| 5.10 | `get_adaptive_signal()` (lines 638-639) | `df_signal.iloc[-1]` without length check | Add `if len(df_signal) == 0: return None` before any df_signal access |
| 5.11 | `run()` error recovery (line 1402-1406) | Infinite retry loop | Add `MAX_RETRIES = 5` counter. After 5 consecutive errors, shutdown instead of infinite loop |
| 5.12 | `close_position()` (line 1139) | No verification that close succeeded | After send_request, verify trade is removed from TRADES table. Retry if still present. |

#### Log Format Standard

All NEW log lines must follow:
```
{INSTRUMENT} [TID:{trade_id}] {EVENT} {key=value ...}
```

Example:
```
EUR/JPY [TID:12345] FILL entry=183.553 sl=32.1 tp=20.0 signal=MR_SHORT rsi=45.2 trend=SWING_HIGH_REJECTION
EUR/JPY [TID:12345] PNL pips=-10.3 price=183.656 age=2.1h sl=32.1
EUR/JPY [TID:12345] CLOSE pnl=-10.3 reason=unfilled
```

| Step | Action | Lines Changed |
|------|--------|---------------|
| 5.1 | Add trade_id to P/L logs in manage_positions | ~10 |
| 5.2 | Consolidate signal decision into one log line | ~5 |
| 5.3 | Remove duplicate execution logging | ~5 |
| 5.4 | Add startup diagnostic (count TRADES + ORDERS) | ~5 |
| 5.5 | Set console=WARNING, file=INFO | ~4 |
| 5.6 | Fix bare except in disconnect | ~2 |
| 5.7 | Add retry to get_offer | ~4 |
| 5.8 | Add full signal context to order failure log | ~4 |
| 5.9 | Add per-trade try/except in manage_positions | ~6 |
| 5.10 | Add DataFrame length checks before iloc | ~10 |
| 5.11 | Add MAX_RETRIES to error recovery | ~5 |
| 5.12 | Add close verification in close_position | ~8 |
| 5.13 | Run all 71 tests | — |

### Phase 6: Final Cleanup

| Step | Action | Lines Changed |
|------|--------|---------------|
| 6.1 | Remove redundant `base_unit_size` fetch in `place_order` | ~3 |
| 6.2 | Simplify docstring header (archive old changelog) | ~70 |
| 6.3 | Clean up log messages for consistency | ~20 |
| 6.4 | Run all 71 tests | — |
| 6.5 | Deploy v6.6 | — |

### Estimated Final Size

- Current: ~1,420 lines
- Dead code removal: ~220 lines
- Bug fix additions: ~50 lines
- Logging/error additions: ~60 lines
- **Estimated final: ~1,310 lines**

---

## Section F: Test File — `tests/test_v63.py` (869 lines)

### F1. Test Structure
| Group | Tests | Status |
|-------|-------|--------|
| TestPath1_MR_SHORT | 5 | OK |
| TestPath2_Breakout_SHORT | 5 | OK |
| TestPath3_MR_LONG | 5 | OK |
| TestPath4_Breakout_LONG | 5 | OK |
| TestSignalGates | 14 | OK — tests trend filter, RSI gates, threshold |
| TestNegative | 6 | OK — handles edge cases (NaN, empty, identical prices) |
| TestSwingDetection | 7 | OK |
| TestVersionAndConstants | 9 | OK |
| TestFullPipeline | 4 | OK |

### F2. Needed Updates After Rewrite
- Mock functions (`mock_historical`) must continue to handle both `'H4'` and `'H1'` timeframes — already updated in v6.5
- If `RSILiveTrader` class changes (e.g., removed methods), tests that call those methods will fail
- If constants are removed, `TestVersionAndConstants::test_all_constants_defined` may fail
- **Action:** After each Phase, run all 71 tests before proceeding

---

## Section G: Revision Confirmation

### G1. Coverage Checklist
| User Requested Item | Documented? | Location |
|---------------------|-------------|----------|
| 1. Header/docstring (lines 1-71) | ✅ | A1 |
| 2. Imports (lines 73-87) | ✅ | A2 |
| 3. Economic data module (lines 89-99) | ✅ | A3 |
| 4. Logging setup (lines 101-112) | ✅ | A4 |
| 5. Constants (lines 114-216) | ✅ | A5-A11 (7 sub-sections) |
| 6. Class RSILiveTrader (lines 219-1416) | ✅ | B1-B28 (28 sub-sections) |
| 7. `main()` (lines 1413-1416) | ✅ | B27 |
| 8. `if __name__ == "__main__":` (lines 1419-1420) | ✅ | B28 |

### G2. Bug Coverage Checklist
| Bug ID | Severity | Documented? |
|--------|----------|-------------|
| C1: No pending order dedup | CRITICAL | ✅ |
| C2: Swing points look-ahead bias | HIGH | ✅ |
| C3: Per-instrument SL tracking | HIGH | ✅ |
| C4: Redundant swing detection | MEDIUM | ✅ |
| C5: Deployment restart clears cooldown | MEDIUM | ✅ |
| C6: Orphaned orders | MEDIUM | ✅ |
| C7-C10: Unused constants/code | LOW | ✅ |

### G3. Dead Code Coverage Checklist
| D# | Dead Item | Documented? |
|----|-----------|-------------|
| D1-D25 | All identified dead code | ✅ |

### G4. Implementation Plan Coverage — Final Status

| Phase | Steps | Status | Notes |
|-------|-------|--------|-------|
| Phase 1: Safety Net | 4 steps | ✅ COMPLETE | ORDERS dedup, trade_id SL keys, orphan cleanup attempted (blocked by API) |
| Phase 2: Dead Code Removal | 8 steps | ✅ COMPLETE | 170 lines removed |
| Phase 3: Core Bug Fixes | 6 steps | ✅ COMPLETE | Swing bias fixed, column names, debug logs removed, offer passthrough |
| Phase 4: Cooldown & Startup | 4 steps | ✅ COMPLETE | Cooldown persists on restart, MAX_RETRIES=5, buffered writes |
| Phase 5: Logging & Error Catching | 13 steps | ✅ COMPLETE | trade_id in logs, retry on get_offer, per-trade try/except, close verification |
| Phase 6: Final Cleanup | 5 steps | ✅ COMPLETE | base_unit_size removed, header simplified, v6.6 deployed |

**Note:** Step 1.3 (orphan cleanup) — `DELETE_ORDER` API always returns False on this FXCM version. Could not cancel orphaned orders programmatically.

**Note:** Step 5.5 (console=WARNING) — Reverted to INFO because empty Railway logs made debugging impossible. Cycle-level logs remain INFO.

### G5. Verification Checklist — Actual v6.6 State
| Check | Status | Notes |
|-------|--------|-------|
| Run 71 tests after each Phase | ✅ | All 71 pass on v6.6 |
| VERSION string = v6.6 | ✅ | Confirmed in Railway logs |
| ORDERS check at startup | ✅ | Reads via get_cell(index) + offer_map |
| Orphaned orders cleanup | ❌ SKIPPED | DELETE_ORDER API unsupported |
| trade_id in ALL position logs | ✅ | `[TID:{trade_id}]` in every P/L, TP, SL, trailing log |
| COOLDOWN_MINUTES = 30 | ✅ | Confirmed in config log |
| Console log level = INFO | ✅ | Reverted from WARNING for visibility |
| File log level = INFO | ✅ | |
| MAX_RETRIES = 5 on error loop | ✅ | Implemented with error_count reset on success |
| Close verification after close_position | ✅ | Checks TRADES table after close |

---

**Revision History:**
- v1 (initial): Full code review with all sections A-F, bugs C1-C10, dead code D1-D25
- v1.1: Added B27 (main), B28 (if __name__), Section F (tests), Section G (revision confirmation)
- v1.2: Added Phase 5 (Logging & Error Catching Overhaul) with 13 specific steps, renumbered Phase 5→6
- **v1.3 (final):** All phases completed. Updated G4 with final status notes and G5 with actual v6.6 verification state. Documented known API limitations (DELETE_ORDER unsupported, console=INFO reverted).
