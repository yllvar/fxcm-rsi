# v6.6 Implementation Checklist
## Source: `v65_REWRITE_PLAN.md`
## File: `live_trading_production.py`

---

## Instructions

- Check off each step ONLY after it is implemented AND tested (`pytest tests/test_v63.py`)
- Do NOT skip phases. Phase 1 must be complete before Phase 2.
- Do NOT add features or improvements beyond what the step specifies.
- If a step causes test failures, roll back and fix before proceeding.
- After Phase 6.5 (deploy), verify with `railway logs --tail 100`.

---

## Phase 1: Safety Net — 4 steps

**Goal:** Fix critical bugs that cause duplicate orders and corrupt SL tracking. These changes affect position counting logic and must be done first.

### Step 1.1 — Add ORDERS check to `get_open_positions()`

- [ ] **File:** `live_trading_production.py`, method `get_open_positions()` at line ~775
- [ ] **Change:** After reading `ForexConnect.TRADES`, also read `ForexConnect.ORDERS`. For each pending order in ORDERS where `order.instrument == instrument` (or any instrument if `instrument is None`), add a synthetic entry to the positions list.
- [ ] **Details:**
  ```python
  # After TRADES loop:
  try:
      orders_table = self.fx.get_table(ForexConnect.ORDERS)
      for i in range(orders_table.size):
          order = orders_table.get_row(i)
          if instrument is None or order.instrument == instrument:
              positions.append({
                  'trade_id': order.order_id,
                  'instrument': order.instrument,
                  'amount': order.amount,
                  'open_rate': order.rate,
                  'direction': 'LONG' if order.buy_sell == 'B' else 'SHORT',
                  'is_pending': True  # mark as pending
              })
  except Exception as e:
      logger.error(f"Error checking ORDERS: {e}")
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.
- [ ] **Revert if:** Tests fail. The ORDERS table access might throw if the FXCM session is mocked differently.

### Step 1.2 — Change SL tracking keys from `instrument` to `trade_id`

- [ ] **File:** `live_trading_production.py`
- [ ] **Changes:**
  - [ ] In `manage_positions()` at line ~1064: Change `self.position_sl_pips.get(instrument, MIN_SL_PIPS)` to `self.position_sl_pips.get(trade.trade_id, MIN_SL_PIPS)`
  - [ ] In `manage_positions()` at line ~1106: Change `self.position_sl_pips.pop(instrument, None)` to `self.position_sl_pips.pop(trade.trade_id, None)`
  - [ ] In `manage_positions()` at line ~1112: Same pop change
  - [ ] In `manage_positions()` at line ~1115: Change `self.trailing_activated.get(instrument)` to `self.trailing_activated.get(trade.trade_id)`
  - [ ] In `manage_positions()` at line ~1117: Change `self.trailing_activated[instrument] = True` to `self.trailing_activated[trade.trade_id] = True`
  - [ ] In `manage_positions()` at line ~1120: Change `self.trailing_sl_level[instrument]` to `self.trailing_sl_level[trade.trade_id]`
  - [ ] In `manage_positions()` at line ~1124: Change `self.trailing_sl_level.get(instrument, 0)` to `self.trailing_sl_level.get(trade.trade_id, 0)` and `self.trailing_sl_level.get(instrument, float('inf'))` to `self.trailing_sl_level.get(trade.trade_id, float('inf'))`
  - [ ] In `manage_positions()` at line ~1128: Change `self.trailing_activated[instrument] = False` to `self.trailing_activated[trade.trade_id] = False`
  - [ ] In `manage_positions()` at line ~1129: Change `self.position_sl_pips.pop(instrument, None)` to `self.position_sl_pips.pop(trade.trade_id, None)`
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.
- [ ] **Revert if:** Tests fail. Trade.trade_id might not be available in some mock scenarios.

### Step 1.3 — Cancel orphaned orders at startup

- [ ] **File:** `live_trading_production.py`, in `run()` method, after `self.connect()` succeeds (line ~1317), before sanity checks.
- [ ] **Change:** Add cleanup block:
  ```python
  # Cleanup orphaned pending orders
  try:
      orders_table = self.fx.get_table(ForexConnect.ORDERS)
      orphaned = 0
      for i in range(orders_table.size):
          order = orders_table.get_row(i)
          if order.instrument in PAIRS:
              # Cancel this order
              cancel_request = self.fx.create_order_request(
                  command=fxcorepy.Constants.Commands.CREATE_ORDER,
                  order_type=fxcorepy.Constants.Orders.REMOVE_ORDER,
                  ORDER_ID=order.order_id
              )
              self.fx.send_request(cancel_request)
              orphaned += 1
      if orphaned > 0:
          logger.warning(f"Cleaned up {orphaned} orphaned orders")
  except Exception as e:
      logger.warning(f"Order cleanup skipped: {e}")
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.
- [ ] **Revert if:** Tests fail due to mock not supporting REMOVE_ORDER command.

### Step 1.4 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass. If not, roll back Phase 1.**

---

## Phase 2: Dead Code Removal — 8 steps

**Goal:** Remove code that is never used. No behavioral changes. Only deletions and minor comment update.

### Step 2.1 — Delete session filter

- [ ] **File:** `live_trading_production.py`
- [ ] Delete lines ~167-186: `SESSION_FILTER_ENABLED`, `TOKYO_SESSION_START/END`, `LONDON_SESSION_START/END`, `NY_SESSION_START/END`, `PAIR_SESSION_MAP` constants.
- [ ] Delete method `_get_current_session()` at lines ~351-360.
- [ ] In `check_signals()` at lines ~922-930: Delete the entire `if SESSION_FILTER_ENABLED:` block (9 lines).
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.2 — Delete economic data

- [ ] Delete lines ~89-99: Entire try/except block for `economic_event_alerts` and `rate_differential_analysis` imports.
- [ ] Delete lines ~251-265 in `__init__`: `self.economic_alert_system`, `self.rate_analysis`, `self.last_economic_check`, `self.economic_check_interval`, and the if/else block.
- [ ] Delete method `_check_economic_alerts()` at lines ~1239-1277 entirely.
- [ ] In `run()`, delete lines ~1390-1393: `if self.economic_alert_system ...` block.
- [ ] In `__init__`, delete `self.last_economic_check = datetime.now()` and `self.economic_check_interval = 3600`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.3 — Delete `calculate_sma`

- [ ] Delete method `calculate_sma()` at lines ~415-418 entirely.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.4 — Delete unused constants

- [ ] From lines ~137-155: Delete `RSI_OVERSOLD` (138), `RSI_OVERBOUGHT` (139), `SMA_PERIOD` (140), `SL_PIPS` (142), `SCALE_OUT_PIPS` (147), `TRAIL_PIPS` (148), `COMPOUND_PCT` (151).
- [ ] From lines ~157-165: Delete `LEVEL_DISTANCE_PIPS` (165).
- [ ] From lines ~188-208: Delete `PULLBACK_MIN_DISTANCE` (200), `PULLBACK_RETURN_PIPS` (201), `PULLBACK_LOOKBACK` (202), `VOLUME_LOOKBACK` (205), `VOLUME_MULTIPLIER` (206), `SPREAD_MULTIPLIER` (207), `OBV_DIVERGENCE_LOOKBACK` (208).
- [ ] From `PAIRS_CONFIG`: Delete `NZD/USD` and `USD/CHF` entries (lines ~127-135).
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.
- [ ] **Note:** Keep `MEAN_REVERSION_THRESHOLD` (196), `ADX_STRONG_TREND` (163), `ADX_RANGE` (164).

### Step 2.5 — Delete redundant signal-is-None check

- [ ] In `check_signals()` at lines ~970-973: Delete the entire block:
  ```python
  if signal is None:
      logger.info(f"{instrument}: No valid signal, skipping")
      results.append({...})
      continue
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.6 — Inline regime classification

- [ ] In `get_adaptive_signal()` at lines ~677-684: Replace the if/elif/else block that sets `regime` with an inline string used only in one place. Move the ADX comparison into the log line at line ~946.
- [ ] **Do NOT delete** the ADX comparison. Just don't store it in a variable.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.7 — Delete redundant DI trend direction log

- [ ] In `get_adaptive_signal()` at line ~633-634: Delete `trend_direction = 'UP' if plus_di > minus_di else 'DOWN'` and the logger.info line that logs it.
- [ ] **Note:** The DI values are still logged (line 631). Just remove the redundant "Direction: UP/DOWN" line.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 2.8 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass.**

---

## Phase 3: Core Bug Fixes — 6 steps

**Goal:** Fix actual bugs in signal detection, swing calculation, and API call efficiency.

### Step 3.1 — Fix `calculate_swing_points` look-ahead bias

- [ ] **File:** `live_trading_production.py`, method `calculate_swing_points()` at lines ~466-506.
- [ ] **Change:** Replace the current implementation (which checks `i+j` ahead) with neighbor comparison:
  ```python
  def calculate_swing_points(self, df):
      df = df.copy()
      df['IsSwingHigh'] = False
      df['IsSwingLow'] = False
      df['SwingHigh'] = np.nan
      df['SwingLow'] = np.nan
      
      for i in range(1, len(df) - 1):
          # Swing high: bar i is higher than neighbors
          if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
              df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
              df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
          
          # Swing low: bar i is lower than neighbors
          if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
              df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
              df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
      
      return df
  ```
- [ ] Remove `lookback` parameter and its usage. This means removing lines ~483-504 and replacing with above.
- [ ] **Note:** Update the docstring to remove reference to lookback.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.
- [ ] **If swing detection tests fail:** The tests might have specific expectations about lookback=3 behavior. Adjust the test expectations if needed.

### Step 3.2 — Fix `get_recent_swing` column names

- [ ] In `get_recent_swing()` at line ~521: Change `last_swing['High']` to `last_swing['SwingHigh']`.
- [ ] Also change `last_swing['Low']` to `last_swing['SwingLow']`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 3.3 — Remove dead `d1_trend` reference

- [ ] Already handled by Step 2.5 deletion. Verify the `d1_trend` string does not appear anywhere in the file.
- [ ] Run: `grep -n "d1_trend" live_trading_production.py` — should return nothing.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 3.4 — Reduce debug logging in `calculate_adx`

- [ ] Delete lines ~439-441: The logger.debug for last_atr value.
- [ ] Delete lines ~458-462: The logger.info for last DI values.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 3.5 — Pass `offer` from `check_signals` to `get_adaptive_signal`

- [ ] **File:** `live_trading_production.py`
- [ ] In `check_signals()` at line ~932: Store the offer: `offer = self.get_offer(instrument)`
- [ ] At line ~943: Pass offer: `signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument, offer=offer)`
- [ ] In `get_adaptive_signal()`: Change signature to `def get_adaptive_signal(self, instrument, offer=None):`
- [ ] In `get_adaptive_signal()`: Replace `offer = self.get_offer(instrument)` (line ~645) with the passed offer, falling back to fetching if None:
  ```python
  if offer is None:
      offer = self.get_offer(instrument)
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 3.6 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass.**

---

## Phase 4: Cooldown & Startup Fixes — 4 steps

### Step 4.1 — Keep cooldown on restart

- [ ] In `run()` at line ~1366: Remove or comment out `self.last_signal_time = {}`.
- [ ] Instead, add code BEFORE the main loop that reads ORDERS table and sets `last_signal_time` for any pair that has pending orders:
  ```python
  # If there are pending orders, set cooldown so we don't fire signals for existing orders
  try:
      orders_table = self.fx.get_table(ForexConnect.ORDERS)
      for i in range(orders_table.size):
          order = orders_table.get_row(i)
          if order.instrument in PAIRS:
              self.last_signal_time[order.instrument] = datetime.now()
  except:
      pass
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 4.2 — Add MAX_RETRIES to error recovery

- [ ] In `run()` at lines ~1402-1406: Replace:
  ```python
  except Exception as e:
      logger.error(f"Error in main loop: {e}")
      import traceback
      traceback.print_exc()
      time.sleep(60)
  ```
  With:
  ```python
  except Exception as e:
      self.error_count += 1
      logger.error(f"Error in main loop ({self.error_count}/{MAX_ERROR_RETRIES}): {e}")
      import traceback
      traceback.print_exc()
      if self.error_count >= MAX_ERROR_RETRIES:
          logger.critical(f"Max retries ({MAX_ERROR_RETRIES}) reached, shutting down")
          break
      time.sleep(60)
  ```
- [ ] Add `self.error_count = 0` to `__init__()`.
- [ ] Add `MAX_ERROR_RETRIES = 5` constant.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 4.3 — Buffer trade history writes

- [ ] In `close_position()` at lines ~1194-1196: Remove the file write that happens on EVERY close.
- [ ] In `_periodic_report()`: Add a batch write that saves the entire `self.trade_history` to disk.
- [ ] Alternatively, add a counter: only write to file every 5th close.
  ```python
  self._close_counter += 1
  if self._close_counter % 5 == 0:
      with open('results/trade_history.json', 'w') as f:
          json.dump(self.trade_history, f, indent=2)
  ```
- [ ] Add `self._close_counter = 0` to `__init__()`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 4.4 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass.**

---

## Phase 5: Logging & Error Catching Overhaul — 13 steps

**Goal:** Every log line includes trade_id. Railway log spam reduced 90%. No silent errors. No infinite error loops.

### Step 5.1 — Add trade_id to P/L logs

- [ ] In `manage_positions()` at line ~1101-1134: Add `trade_id` to every `logger.info` call that formats P/L.
- [ ] **Format:** `{instrument}: P/L = {pnl_pips:+.1f} pips (TID:{trade_id} ...)`
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.2 — Consolidate signal decision into one log line

- [ ] In `get_adaptive_signal()` at lines ~719-765: Currently each signal path logs independently.
- [ ] After signal is determined (after line ~765): Add ONE consolidated log line:
  ```python
  if signal:
      logger.info(f"{instrument}: SIGNAL={signal} path={level_type} entry={entry_level:.5f} rsi={rsi_value:.1f} swing_dist={best_dist:.1f}p")
  else:
      logger.info(f"{instrument}: NO SIGNAL reason=levels_too_far_or_trend_blocks rsi={rsi_value:.1f}")
  ```
- [ ] Remove the individual log lines from each signal path block (lines ~727, 740, 752, 765) to avoid duplication.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.3 — Remove duplicate execution logging

- [ ] In `check_signals()` at lines ~975-981: Remove the entire logger block that duplicates `get_adaptive_signal` output.
- [ ] Keep the `EXECUTING TRADE` header and the `order_id` result log.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.4 — Add startup diagnostic

- [ ] In `run()` after connect: Add:
  ```python
  # Diagnostic: count existing positions and orders
  try:
      all_positions = self.get_open_positions()
      orders_table = self.fx.get_table(ForexConnect.ORDERS)
      pending_for_pairs = sum(1 for i in range(orders_table.size) if orders_table.get_row(i).instrument in PAIRS)
      logger.info(f"Startup: {len(all_positions)} open positions, {pending_for_pairs} pending orders for monitored pairs")
  except Exception as e:
      logger.warning(f"Startup diagnostic failed: {e}")
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.5 — Set log levels: console=WARNING, file=INFO

- [ ] Change logging config (lines ~104-112) to:
  ```python
  import sys
  logger_file = logging.FileHandler('logs/live_trading.log')
  logger_file.setLevel(logging.INFO)
  logger_console = logging.StreamHandler(sys.stdout)
  logger_console.setLevel(logging.WARNING)
  
  logging.basicConfig(
      level=logging.INFO,
      format='%(asctime)s - %(levelname)s - %(message)s',
      handlers=[logger_file, logger_console]
  )
  ```
- [ ] **Note:** This means Railway logs (stdout) will only show WARNING+.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.6 — Fix bare except in disconnect

- [ ] In `disconnect()` at line ~346: Change `except:` to `except Exception as e:` and add `logger.warning(f"Disconnect error: {e}")`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.7 — Add retry to get_offer

- [ ] In `get_offer()` at line ~362: Add retry logic:
  ```python
  def get_offer(self, instrument):
      for attempt in range(2):
          try:
              offers_table = self.fx.get_table(ForexConnect.OFFERS)
              for i in range(offers_table.size):
                  offer = offers_table.get_row(i)
                  if offer.instrument == instrument:
                      return offer
              if attempt == 0:
                  time.sleep(1)
          except Exception as e:
              if attempt == 0:
                  logger.warning(f"get_offer retry for {instrument}: {e}")
                  time.sleep(1)
              else:
                  logger.error(f"Error getting offer for {instrument}: {e}")
                  return None
      return None
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.8 — Add signal context to order failure log

- [ ] In `place_order()` at line ~887-894: When order fails, log full diagnostic context:
  ```python
  logger.error(f"Order FAILED: {instrument} {direction} entry={entry_price:.5f} sl={sl_price:.5f} tp={tp_price:.5f} amount={amount} rsi={rsi_value} trend={trend_direction}")
  ```
- [ ] Need to pass `rsi_value` and `trend_direction` as optional parameters to `place_order()`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.9 — Add per-trade try/except in manage_positions

- [ ] In `manage_positions()` at line ~1051: Wrap the trade loop body in try/except:
  ```python
  for i in range(trades.size):
      try:
          trade = trades.get_row(i)
          # ... existing code ...
      except Exception as e:
          logger.error(f"Error managing trade {getattr(trade, 'trade_id', 'unknown')}: {e}")
          continue
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.10 — Add DataFrame length checks before iloc

- [ ] In `get_adaptive_signal()`:
  - [ ] Before `df_signal.iloc[-1]` (line ~638): Add `if len(df_signal) == 0: return None, None, 'UNKNOWN', 0, None, None, sl_pips`
  - [ ] Before `df_h4.iloc[-2]` (line ~612): Add `if len(df_h4) < 2: return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS`
  - [ ] Check all `.iloc[-1]` and `.iloc[-2]` calls across the file for similar guards.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.11 — Add MAX_RETRIES to error recovery

- [ ] Already handled in Step 4.2. Verify `error_count` and `MAX_ERROR_RETRIES` are implemented.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.12 — Add close verification

- [ ] In `close_position()` after `self.fx.send_request(request)` (line ~1177): Add verification loop:
  ```python
  # Verify close by checking TRADES table
  for _ in range(5):
      time.sleep(0.5)
      trades_table = self.fx.get_table(ForexConnect.TRADES)
      still_open = any(trades_table.get_row(j).trade_id == trade_id for j in range(trades_table.size))
      if not still_open:
          logger.info(f"{instrument}: Close verified for trade {trade_id}")
          break
  ```
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 5.13 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass.**

---

## Phase 6: Final Cleanup — 5 steps

### Step 6.1 — Remove unused base_unit_size fetch

- [ ] In `place_order()` at lines ~812-814: Delete `login_rules`, `trading_settings`, `base_unit_size` fetch.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 6.2 — Simplify docstring header

- [ ] Replace lines 1-71 with:
  ```python
  #!/usr/bin/env python3
  """
  LIVE TRADING - Hybrid Approach v6.6 (For Railway)
  Mean reversion + breakout signals on 15m data with LIMIT entries.
  H4 trend filter, 20 pip TP, ATR-based SL, 30-min cooldown.
  """
  ```
- [ ] Archive the old changelog to `archive/changelog_v5-v6.txt`.
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 6.3 — Clean up log messages

- [ ] Scan for any remaining duplicate or redundant log lines.
- [ ] Ensure all log lines use consistent formatting (no mixed `f"..."` vs `%` formatting).
- [ ] Ensure no sensitive data is logged (credentials, passwords).
- [ ] **Test:** Run `pytest tests/test_v63.py -v --tb=short`. All 71 must pass.

### Step 6.4 — Run all 71 tests

- [ ] Run `python -m pytest tests/test_v63.py -v --tb=short`
- [ ] **All 71 must pass.**

### Step 6.5 — Deploy v6.6

- [ ] Update `VERSION = "6.6"` at line ~144.
- [ ] Update `Dockerfile`: `ARG CACHE_BUST=20260506-v6.6`
- [ ] Commit: `git add -A && git commit -m "v6.6: Rewrite - fix 6 bugs, remove dead code, add logging"`
- [ ] Deploy: `railway up --detach`
- [ ] Verify: `railway logs --tail 100` — check for:
  - [ ] `HYBRID APPROACH v6.6`
  - [ ] Startup diagnostic logs (positions + orders count)
  - [ ] No orphaned orders
  - [ ] `trade_id` in P/L logs
  - [ ] Console log shows only WARNING+ level messages

---

## Quick Reference: All Constants to Keep vs Delete

| Constant | Keep? | Reason |
|----------|-------|--------|
| `RSI_PERIOD = 14` | ✅ KEEP | Used in calculate_rsi |
| `RSI_OVERSOLD = 30` | ❌ DELETE | Never used |
| `RSI_OVERBOUGHT = 70` | ❌ DELETE | Never used |
| `SMA_PERIOD = 20` | ❌ DELETE | Only used by deleted calculate_sma |
| `TP_PIPS = 20` | ✅ KEEP | Used in place_order |
| `SL_PIPS = 25` | ❌ DELETE | Deprecated, MIN_SL_PIPS used instead |
| `MIN_SL_PIPS = 25` | ✅ KEEP | Used in signal calculation |
| `VERSION = "6.6"` | ✅ KEEP | Updated to 6.6 |
| `ATR_PERIOD = 14` | ✅ KEEP | Used in calculate_atr |
| `ATR_SL_MULTIPLIER = 1.5` | ✅ KEEP | Used in SL calculation |
| `SCALE_OUT_PIPS = 20` | ❌ DELETE | Never used |
| `TRAIL_PIPS = 10` | ❌ DELETE | Never used |
| `TRAIL_ACTIVATE_PIPS = 15` | ✅ KEEP | Used in trailing logic |
| `TRAIL_STOP_PIPS = 5` | ✅ KEEP | Used in trailing logic |
| `COMPOUND_PCT = 10` | ❌ DELETE | Never used |
| `SIGNAL_TIMEFRAME = 'm15'` | ✅ KEEP | v6.5 addition |
| `SIGNAL_DAYS = 2` | ✅ KEEP | v6.5 addition |
| `COOLDOWN_MINUTES = 30` | ✅ KEEP | v6.5 addition |
| `CHECK_INTERVAL = 10` | ✅ KEEP | Used in main loop |
| `ADX_STRONG_TREND = 40` | ✅ KEEP | Used in regime log |
| `ADX_RANGE = 25` | ✅ KEEP | Used in regime log |
| `LEVEL_DISTANCE_PIPS = 25` | ❌ DELETE | Never used |
| `SESSION_FILTER_ENABLED` | ❌ DELETE | Always False |
| `MEAN_REVERSION_THRESHOLD = 35.0` | ✅ KEEP | Used in signal detection |
| `MAX_ENTRY_DISTANCE_PIPS = 15` | ❌ DELETE | Never used |
| `PULLBACK_MIN_DISTANCE = 5` | ❌ DELETE | Never used |
| `PULLBACK_RETURN_PIPS = 10` | ❌ DELETE | Never used |
| `PULLBACK_LOOKBACK = 20` | ❌ DELETE | Never used |
| `VOLUME_LOOKBACK = 20` | ❌ DELETE | Never used |
| `VOLUME_MULTIPLIER = 1.5` | ❌ DELETE | Never used |
| `SPREAD_MULTIPLIER = 2.0` | ❌ DELETE | Never used |
| `OBV_DIVERGENCE_LOOKBACK = 10` | ❌ DELETE | Never used |
| `MAX_OPEN_POSITIONS = 3` | ✅ KEEP | Used in check_signals |
| `MAX_ERROR_RETRIES = 5` | ✅ NEW | Added in Phase 4 |

---

## Quick Reference: All Methods to Keep vs Delete

| Method | Keep? | Reason |
|--------|-------|--------|
| `__init__` | ✅ KEEP | Remove unused vars, keep KEEP list |
| `_signal_handler` | ✅ KEEP | |
| `connect` | ✅ KEEP | |
| `disconnect` | ✅ KEEP | Fix bare except |
| `_get_current_session` | ❌ DELETE | Never called, session filter disabled |
| `get_offer` | ✅ KEEP | Add retry |
| `get_historical_data` | ✅ KEEP | |
| `calculate_rsi` | ✅ KEEP | |
| `calculate_sma` | ❌ DELETE | Never called |
| `calculate_adx` | ✅ KEEP | Remove debug logging |
| `calculate_swing_points` | ✅ KEEP | Fix look-ahead bias |
| `get_recent_swing` | ✅ KEEP | Fix column names |
| `get_nearest_swing` | ✅ KEEP | |
| `calculate_atr` | ✅ KEEP | |
| `get_adaptive_signal` | ✅ KEEP | Remove redundant DI, consolidate log |
| `get_open_positions` | ✅ KEEP | Add ORDERS check |
| `place_order` | ✅ KEEP | Remove base_unit_size, add signal context |
| `check_signals` | ✅ KEEP | Remove session filter, dead code, duplicate log |
| `_save_trade` | ✅ KEEP | |
| `_save_position_snapshot` | ✅ KEEP | |
| `manage_positions` | ✅ KEEP | Fix SL key, add trade_id, per-trade try |
| `close_position` | ✅ KEEP | Buffer writes, add close verification |
| `_periodic_report` | ✅ KEEP | |
| `_check_economic_alerts` | ❌ DELETE | Dead code |
| `_final_report` | ✅ KEEP | |
| `run` | ✅ KEEP | Add startup diagnostic, MAX_RETRIES |
| `main` | ✅ KEEP | |
