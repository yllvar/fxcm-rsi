# v6.7 System Documentation
## File: `live_trading_production.py` (1,234 lines)
## Railway: forex-paper-trading (production)

---

## 1. What v6.7 Changed

### Timeframe Correction
| Version | Signal Timeframe | Swing Levels | RSI/ATR | Entry |
|---------|-----------------|-------------|---------|-------|
| v6.3 (original) | H1 | H4 | H1 | H1 |
| v6.5 (bug) | **H1** | H4 | H1 | H1 |
| v6.6 (bug) | **H1** | H4 | H1 | H1 |
| **v6.7 (corrected)** | **H1** | H4 | H1 | H1 |

The H1 timeframe was introduced in v6.5 without proper validation. It caused:
- Over-frequent swing detection (swing every 4-5 bars on H1 vs every 12-15 on H1)
- Erratic RSI on 15-minute candles (single candle swings of 30+ points)
- Signal noise from wick whipsaws within the 35-pip threshold
- Reverted back to H1 (original v6.3 design) in v6.7

---

## 1. What v6.6 Changed

### Bugs Fixed
| Bug | Severity | Fix |
|-----|----------|-----|
| Multiple positions on same pair at same level | CRITICAL | `get_open_positions()` now reads ORDERS table via `get_cell(index)` + offer_map. Pending orders count toward `MAX_OPEN_POSITIONS=3`. |
| Per-instrument SL/trailing tracking | HIGH | `position_sl_pips`, `trailing_activated`, `trailing_sl_level` keyed by `trade_id` (string) instead of `instrument` |
| Swing detection look-ahead bias | HIGH | `calculate_swing_points()` uses neighbor comparison (`High[i] > High[i-1] and High[i] > High[i+1]`) instead of 3-bar lookback with future data |
| Deployment restart clears cooldown | MEDIUM | Startup reads ORDERS table, sets `last_signal_time` for pairs with pending orders |
| Infinite error loop on crash | MEDIUM | `MAX_ERROR_RETRIES = 5`, shuts down after 5 consecutive failures |
| Duplicate P/L log lines (3 identical for EUR/JPY) | MEDIUM | `trade_id`-based SL tracking prevents shared state |
| Silent `except:` swallowing errors | MEDIUM | All bare `except:` replaced with `except Exception as e:` with logging |
| `d1_trend` NameError latent bug | LOW | Dead code block deleted |
| ORDERS table `AttributeError` flood | MEDIUM | Changed to `get_cell(index)` + offer_map lookup, logged at DEBUG |

### Dead Code Removed (~170 lines)
- Session filter (disabled, 44 lines)
- Economic data module (disabled, 60 lines)
- `calculate_sma()` (never called)
- 22 unused constants (PULLBACK, VOLUME, OBV, LEVEL_DISTANCE, etc.)
- Redundant signal-is-None check with `d1_trend` NameError
- Redundant DI trend direction log
- Redundant `base_unit_size` fetch in `place_order()`

### Logging & Error Handling Added
- `trade_id` (`[TID:{id}]`) in every position management log
- Console log level: INFO (Railway visible)
- File log level: INFO (permanent storage)
- `get_offer()` now retries once on failure
- `manage_positions()` per-trade try/except with `continue`
- `close_position()` verifies trade removed from TRADES table
- Startup diagnostic logs count of existing positions/orders

---

## 2. Architecture

### Entry Point
```
main()
  └─ RSILiveTrader()
       └─ run()
            ├─ connect()          → FXCM login
            ├─ startup cleanup     → (currently disabled — API limitation)
            ├─ sanity checks       → verify pairs, test signal, log config
            ├─ cooldown init       → set cooldown from ORDERS
            ├─ main loop (every 10s):
            │    ├─ check_signals()
            │    │    ├─ get_open_positions()  → TRADES + ORDERS
            │    │    ├─ get_adaptive_signal()
            │    │    │    ├─ get_historical_data('H4')
            │    │    │    ├─ get_historical_data('H1')
            │    │    │    ├─ calculate_adx(), calculate_rsi(), etc.
            │    │    │    └─ 4 signal paths (MR/BO, LONG/SHORT)
            │    │    ├─ cooldown check
            │    │    └─ place_order() → LIMIT_ENTRY at swing level
            │    ├─ manage_positions()
            │    │    ├─ iterate TRADES table
            │    │    ├─ check TP/SL/trailing
            │    │    └─ close_position() if needed
            │    ├─ periodic report (hourly)
            │    └─ sleep(10)
            └─ disconnect()
```

### Timeframes Used
| Data | Purpose | Bars Fetched |
|------|---------|-------------|
| H4 | Trend filter (6-bar close), ADX/DI | 10 days |
| H1 | Swing detection, RSI(14), ATR(14) | 2 days |

### Trading Pairs
- EUR/JPY (pip_mult=0.01, max_spread=3.0)
- GBP/JPY (pip_mult=0.01, max_spread=3.0)
- AUD/JPY (pip_mult=0.01, max_spread=3.0)

---

## 3. Constants Reference

| Constant | Value | Where Used | Keep/Delete |
|----------|-------|------------|-------------|
| `RSI_PERIOD` | 14 | `calculate_rsi()` | ✅ KEEP |
| `TP_PIPS` | 20 | `place_order()` | ✅ KEEP |
| `MIN_SL_PIPS` | 25 | ATR SL fallback | ✅ KEEP |
| `VERSION` | "6.6" | Logging | ✅ KEEP (update on version change) |
| `ATR_PERIOD` | 14 | `calculate_atr()` | ✅ KEEP |
| `ATR_SL_MULTIPLIER` | 1.5 | SL = ATR × 1.5 | ✅ KEEP |
| `TRAIL_ACTIVATE_PIPS` | 15 | Activate trailing at +15 pips | ✅ KEEP |
| `TRAIL_STOP_PIPS` | 5 | Trailing SL at +5 pips | ✅ KEEP |
| `SIGNAL_TIMEFRAME` | 'H1' | Data timeframe for signals | ✅ KEEP |
| `SIGNAL_DAYS` | 2 | Bars to fetch | ✅ KEEP |
| `COOLDOWN_MINUTES` | 30 | Cooldown between signals | ✅ KEEP |
| `CHECK_INTERVAL` | 10 | Main loop sleep (seconds) | ✅ KEEP |
| `ADX_STRONG_TREND` | 40 | Regime classification | ✅ KEEP |
| `ADX_RANGE` | 25 | Regime classification | ✅ KEEP |
| `MEAN_REVERSION_THRESHOLD` | 35.0 | Max pips from swing for signal | ✅ KEEP |
| `MAX_OPEN_POSITIONS` | 3 | Global position limit | ✅ KEEP |
| `MAX_ERROR_RETRIES` | 5 | Shutdown after 5 consecutive errors | ✅ KEEP (v6.6 new) |

### Credentials (Environment Variables)
| Variable | Default | Purpose |
|----------|---------|---------|
| `FXCM_USER_ID` | D103537483 | FXCM login |
| `FXCM_PASSWORD` | gUy7p | FXCM password |
| `FXCM_URL` | www.fxcorporate.com/Hosts.jsp | FXCM server |
| `FXCM_CONNECTION` | Demo | Account type |

---

## 4. Class RSILiveTrader — Methods

### Constructor & Lifecycle
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `__init__` | 151-216 | 66 | Initialize state, tracking dicts, git fingerprint |
| `_signal_handler` | 218-221 | 4 | `SIGINT`/`SIGTERM` → `self.is_running = False` |
| `connect` | 224-244 | 21 | FXCM login, get account info |
| `disconnect` | 249-257 | 9 | FXCM logout (with error logging) |

### Data Access
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `get_offer` | 260-280 | 21 | Get bid/ask for instrument (1 retry) |
| `get_historical_data` | 283-313 | 31 | Fetch OHLCV from FXCM history |
| `get_open_positions` | 660-719 | 60 | TRADES + ORDERS (via get_cell + offer_map) |

### Indicator Calculations
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `calculate_rsi` | 315-321 | 7 | RSI(14) |
| `calculate_adx` | 323-356 | 34 | ADX, +DI, -DI, ATR (14 period) |
| `calculate_swing_points` | 358-392 | 35 | Swing highs/lows via neighbor comparison |
| `get_recent_swing` | 394-402 | 9 | Most recent swing from column data |
| `get_nearest_swing` | 404-438 | 35 | Nearest swing to current price |
| `calculate_atr` | 440-455 | 16 | ATR(14) |

### Core Strategy
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `get_adaptive_signal` | 457-641 | 185 | Main signal logic (see Signal Flow below) |
| `check_signals` | 645-732 | 88 | Per-pair signal check with position/cooldown guards |
| `place_order` | 734-802 | 69 | LIMIT_ENTRY at swing level with TP/SL |

### Position Management
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `manage_positions` | 806-932 | 127 | Monitor TP/SL/trailing, close if hit |
| `close_position` | 935-1004 | 70 | Market close with verification |
| `_save_trade` | 804-821 | 18 | Save to JSONL + history |
| `_save_position_snapshot` | 823-854 | 32 | Save position snapshot to JSON |

### Reporting
| Method | Lines | Lines | Purpose |
|--------|-------|-------|---------|
| `_periodic_report` | 1006-1036 | 31 | Hourly status report |
| `_final_report` | 1038-1080 | 43 | Shutdown report with full trade history |
| `run` | 1082-1253 | 172 | Main loop: connect → sanity checks → loop → shutdown |

---

## 5. Signal Logic Flow

### `get_adaptive_signal()` — Decision Tree

```
1. Fetch H4 data (10 days)
   └─ calculate ADX(14), +DI, -DI

2. Fetch H1 data (2 days)
   └─ calculate RSI(14), ATR(14), swing points

3. Calculate ATR-based SL
   └─ sl_pips = max(ATR_H1 * 1.5, 25)

4. Get current H1 RSI value
   └─ rsi_value = df_signal['RSI'].iloc[-1]

5. Get current price from offer

6. Check spread (< 2 × max_spread)

7. Get nearest swing high/low from H1 data

8. Determine H4 trend (6-bar close comparison)
   └─ uptrend if 4+ of last 6 closes are higher
   └─ downtrend if 2- of last 6 closes are higher
   └─ SIDE otherwise

9. Signal Priority (first matching path wins):
   
   Path 1: MR SHORT at swing_high
     Condition: nearest_high exists AND NOT uptrend
              AND price is within 35 pips BELOW nearest_high
              AND RSI > 40
     Entry: SELL LIMIT at nearest_high
   
   Path 2: Breakout SHORT below swing_low
     Condition: nearest_low exists AND NOT uptrend
              AND current_price < nearest_low
              AND within 35 pips of nearest_low
     Entry: SELL LIMIT at nearest_low
   
   Path 3: MR LONG at swing_low
     Condition: nearest_low exists AND NOT downtrend
              AND price is within 35 pips ABOVE nearest_low
              AND RSI < 60
     Entry: BUY LIMIT at nearest_low
   
   Path 4: Breakout LONG above swing_high
     Condition: nearest_high exists AND NOT downtrend
              AND current_price > nearest_high
              AND within 35 pips of nearest_high
     Entry: BUY LIMIT at nearest_high

10. Return: (signal, rsi, regime, adx, entry_level, level_type, sl_pips)
```

### `check_signals()` — Guards Before Executing

```
For each instrument in PAIRS:
  1. Get open positions (TRADES + ORDERS)
  2. If pair already has position → skip (Already have position)
  3. If global position count >= MAX_OPEN_POSITIONS → skip
  4. Get signal from get_adaptive_signal()
  5. If no signal → log reason, skip
  6. Check cooldown (last_signal_time + COOLDOWN_MINUTES)
  7. If cooldown active → skip
  8. Execute: place_order()
  9. If order placed → set last_signal_time, increment counters
```

---

## 6. FXCM API Quirks & Workarounds

### TRADES vs ORDERS Table

| Table | Access Method | Has `instrument`? | Key Fields |
|-------|--------------|-------------------|------------|
| TRADES | `trade.instrument`, `trade.buy_sell`, etc. | ✅ Yes | Direct attribute access |
| ORDERS | `order.get_cell(index)` | ❌ No | Use `get_cell()` with column index |
| OFFERS | `offer.instrument`, `offer.offer_id` | ✅ Yes | Direct attribute access |

### Reading ORDERS Table (in `get_open_positions()`)

```python
orders_table = self.fx.get_table(ForexConnect.ORDERS)

# Build offer_id → instrument mapping from OFFERS table
offers_table = self.fx.get_table(ForexConnect.OFFERS)
offer_map = {}
for k in range(offers_table.size):
    off = offers_table.get_row(k)
    offer_map[off.offer_id] = off.instrument

# Read orders using get_cell(column_index)
cols = orders_table.get_row(0).columns
col_names = [cols.get(i).id for i in range(cols.size)]
offer_idx = col_names.index('offer_id')      # usually index 9
buy_sell_idx = col_names.index('buy_sell')    # usually index 11
amount_idx = col_names.index('amount')        # usually index 16
rate_idx = col_names.index('rate')            # usually index 2

for i in range(orders_table.size):
    order = orders_table.get_row(i)
    offer_id = str(order.get_cell(offer_idx))
    instrument = offer_map.get(offer_id)
    if instrument is None:
        continue  # not a monitored pair, skip
```

### Cancelling Pending Orders

The `DELETE_ORDER` command via `create_order_request()` does NOT work with this FXCM wrapper version. Running:
```python
req = fx.create_order_request(
    command=fxcorepy.Constants.Commands.DELETE_ORDER,
    order_type=fxcorepy.Constants.Orders.LIMIT,
    OFFER_ID=offer_id, ACCOUNT_ID=acct_id,
    ORDER_ID=order_id, AMOUNT=amount,
    BUY_SELL=buy_sell, RATE=rate
)
```
Always returns a falsy request object. **Orphaned orders cannot be cancelled via API.** They will eventually expire (TIF=GTC orders in demo accounts may auto-cancel after some time).

### Offer ID → Instrument Mapping (PAIRS)
| Offer ID | Instrument |
|----------|-----------|
| 10 | EUR/JPY |
| 11 | GBP/JPY |
| 17 | AUD/JPY |

---

## 7. Known Issues & Limitations

### Active
| Issue | Impact | Workaround |
|-------|--------|------------|
| 3 EUR/JPY SHORT positions at 183.553 | $389 floating loss (3 × -$129.58) | Wait for TP/SL or manually close |
| 9 orphaned pending orders from v6.3/6.4 | May fill if price hits their levels | Cannot cancel via API |
| `DELETE_ORDER` always returns False | Can't cancel orders programmatically | None |
| Console logs all 10-second cycle messages | High volume on Railway | Reduce `CHECK_INTERVAL` or change cycle logs to DEBUG |

### Resolved
| Issue | Resolution |
|-------|-----------|
| Duplicate orders at same level | ORDERS dedup via get_cell + offer_map |
| 3 identical P/L lines for EUR/JPY | trade_id-based SL tracking |
| Swing detection uses future data | Neighbor comparison |
| Cooldown reset on deploy | ORDERS scan at startup |
| Bare `except:` swallowing errors | All replaced with typed exceptions |
| `d1_trend` NameError | Dead code deleted |
| ORDERS AttributeError flood | get_cell + logger.debug |

---

## 8. Debugging Quick Reference

### Check System State
```bash
# Account balance + open trades + pending orders
railway run python3 -c "
import logging; logging.basicConfig(level=logging.WARNING)
from live_trading_production import RSILiveTrader
from forexconnect import ForexConnect

t = RSILiveTrader(); t.connect()
trades = t.fx.get_table(ForexConnect.TRADES)
orders = t.fx.get_table(ForexConnect.ORDERS)
print(f'Balance: \${t.account.balance:,.2f}')
print(f'Equity: \${t.account.equity:,.2f}')
print(f'Trades: {trades.size} | Orders: {orders.size}')
t.disconnect()
"
```

### View Logs
```bash
# Railway console (shows INFO+ level)
railway logs --tail 200

# File logs (requires Railway volume access)
# Not accessible via CLI — check Railway dashboard
```

### Key Log Patterns
| Log Pattern | Meaning |
|-------------|---------|
| `HYBRID APPROACH v6.6` | System started successfully |
| `[SIGNAL] SHORT SWING_HIGH_REJECTION entry=...` | Signal fired with type and entry level |
| `EXECUTING TRADE: EUR/JPY SHORT` | Signal passed all guards, placing order |
| `Order placed! ID: 5427...` | Order submitted to FXCM |
| `[TID:12345]: P/L = +5.2 pips` | Position update with trade_id |
| `[TID:12345]: TP HIT` | Take profit reached |
| `[TID:12345]: SL HIT` | Stop loss hit |
| `Startup: N open/pending positions` | Position count at startup |
| `Cooldown active, skipping` | Within COOLDOWN_MINUTES window |
| `Already have position` | Position exists for this pair |

### Common Debug Commands
```bash
# Get price for all pairs
railway run python3 -c "
import logging; logging.basicConfig(level=logging.WARNING)
from live_trading_production import RSILiveTrader
t = RSILiveTrader(); t.connect()
for p in ['EUR/JPY','GBP/JPY','AUD/JPY']:
    o = t.get_offer(p)
    if o: print(f'{p}: Bid={o.bid:.5f} Ask={o.ask:.5f}')
t.disconnect()
"

# Test signal function
railway run python3 -c "
import logging; logging.basicConfig(level=logging.WARNING)
from live_trading_production import RSILiveTrader
t = RSILiveTrader(); t.connect()
sig, rsi, regime, adx, entry, ltype, sl = t.get_adaptive_signal('EUR/JPY')
print(f'Signal: {sig} | RSI: {rsi:.1f} | Regime: {regime} | ADX: {adx:.1f}')
print(f'Entry: {entry} | Type: {ltype} | SL: {sl}')
t.disconnect()
"

# Run tests
cd /path/to/repo && python -m pytest tests/test_v63.py -v --tb=short
```

---

## 9. File Structure Summary

```
live_trading_production.py (1,234 lines)
├─ Header + imports         1-86
├─ Logging config           87-100
├─ Constants               102-146
├─ Credentials + PAIRS     148-154
├─ class RSILiveTrader     156-1253
│   ├─ __init__            158-216
│   ├─ _signal_handler     218-221
│   ├─ connect             224-244
│   ├─ disconnect          249-257
│   ├─ get_offer           260-280
│   ├─ get_historical_data 283-313
│   ├─ calculate_rsi       315-321
│   ├─ calculate_adx       323-356
│   ├─ calculate_swing     358-392
│   ├─ get_recent_swing    394-402
│   ├─ get_nearest_swing   404-438
│   ├─ calculate_atr       440-455
│   ├─ get_adaptive_signal 457-641 (THE CORE)
│   ├─ get_open_positions  643-719
│   ├─ place_order         721-802
│   ├─ _save_trade         804-821
│   ├─ _save_position      823-854
│   ├─ manage_positions    856-932
│   ├─ close_position      935-1004
│   ├─ _periodic_report   1006-1036
│   ├─ _final_report      1038-1080
│   └─ run                1082-1253
├─ main()                 1255-1257
└─ if __name__            1259-1260
```

---

## 10. Version History

| Version | Date | Changes |
|---------|------|---------|
| v6.0 | Apr 16 | Hybrid approach: price action + RSI + DI |
| v6.3 | May 5 | MR + Breakout with LIMIT_ENTRY |
| v6.4 | May 6 | STOP_ENTRY for breakouts (reverted) |
| v6.5 | **May 6** | **Introduced H1 timeframe (BUG)** |
| v6.6 | **May 6** | **ORDERS dedup, trade_id SL, swing fix, logging — but kept H1 (BUG)** |
| **v6.7** | **May 6** | **Corrected back to H1 + H4. Removed H1.** |
