# ForexConnect Trading Bot — Complete Strategy Documentation

**Version:** 6.19 (May 27, 2026)  
**File:** `live_trading_production.py` (~1,372 lines, single deployment file)  
**Platform:** Railway cloud (24/7 headless), FXCM Demo  
**Pairs:** EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY  
**Strategy:** Breakout-only with LIMIT entry + M5 entry level refinement (v6.19: v6.17 baseline reverted after fill rate investigation)

---

## 1. Strategy Identity

A single-file Python bot that trades four JPY pairs (EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY) on H1 data using two breakout-only signal paths. Both paths enter via LIMIT order at swing levels. All trades use fixed 20-pip SL and TP (1:1 R:R). The bot runs 24/7 on Railway with Docker.

The strategy was built iteratively over two months through data-driven backtesting, live paper trading, and systematic hypothesis testing. MR signal paths (mean-reversion at swing levels via MARKET order) were proven to have 0% WR against strong DI trends and were **removed in v6.16**. The current version (v6.19) uses pure breakout with LIMIT entry, reverted to v6.17 baseline parameters (the "Medium Upgrade" v6.18 was found to reduce fill rate from 48.5% to 32.5%), with M5 swing level refinement for 0.4-2.2p tighter entries.

---

## 1b. FXCM ForexConnect API Connection

The bot communicates with FXCM via the `forexconnect` Python SDK, which wraps the FXCM Trading API (based on the `fxcorepy` C++ library). All interaction is through a **single persistent connection** — no pooling, no reconnection logic. If the connection fails, the process terminates and Docker restarts it.

### Library

```python
from forexconnect import ForexConnect, fxcorepy
```

- **Python version requirement:** 3.7 (the `forexconnect` wheel is not available for newer Python)
- **Installation:** `pip install forexconnect` (included in `Dockerfile` and `requirements.txt`)

### Connection Flow

```
START
│
├── Login via ForexConnect() + login()
├── Fetch ACCOUNTS table → get account_id, balance, equity
└── Run 3 sanity checks:
    ├── [1] All 3 pairs fetch valid offers
    ├── [2] Signal function executes without error
    └── [3] Log all configuration values
```

### `connect()` — Lines 166–186

```python
self.fx = ForexConnect()
self.fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
```

**Parameters (from environment variables):**

| Variable | Default | Purpose |
|----------|---------|---------|
| `FXCM_USER_ID` | `D103537483` | Demo account number |
| `FXCM_PASSWORD` | (set in Railway .env) | Account password |
| `FXCM_URL` | `www.fxcorporate.com/Hosts.jsp` | FXCM host discovery endpoint |
| `FXCM_CONNECTION` | `Demo` | Connection type (`Demo` or `Real`) |

**On success:** Fetches the first row from the ACCOUNTS table — this gives `account_id`, `balance`, `equity`. Logs all three.

**On failure:** Logs the error, returns `False`. The main loop (`run()`) checks `connect()` return value and exits immediately if it's `False`.

### `disconnect()` — Lines 188–196

```python
self.fx.logout()          # Graceful API logout
self.fx = None            # Release reference
```

Runs in the `finally` block of `run()` (line 1392), so it executes on both normal shutdown and error exit. If the process is killed (SIGKILL, Railway force-stop), this doesn't run — the safety-net order cleanup in `place_order()` handles orphans on next startup.

### FXCM API Tables Used

| Table | Access Pattern | Used For |
|-------|---------------|----------|
| **OFFERS** | `get_table(ForexConnect.OFFERS)` → iterate rows by `instrument` | Live bid/ask prices, spread calculation |
| **ACCOUNTS** | `get_table(ForexConnect.ACCOUNTS)` → first row | Account ID, balance, equity (read-only) |
| **TRADES** | `get_table(ForexConnect.TRADES)` → iterate rows | Open positions (TP/SL check, close) |
| **ORDERS** | `get_table(ForexConnect.ORDERS)` → iterate rows | Pending LIMIT orders (stale cleanup, safety cancel) |

### `get_offer()` — Lines 198–216

Fetches the current **OFFERS** table from FXCM and finds the row matching the requested instrument.

```python
offers_table = self.fx.get_table(ForexConnect.OFFERS)
for i in range(offers_table.size):
    offer = offers_table.get_row(i)
    if offer.instrument == instrument:
        return offer
```

**Returned offer object has:**
- `offer.instrument` — pair name (e.g. "EUR/JPY")
- `offer.bid` — current bid price (float)
- `offer.ask` — current ask price (float)
- `offer.offer_id` — numeric ID used in order creation

**Retry logic:** 2 attempts with 1-second delay between them. If both fail, returns `None`.

Called: on every signal check cycle (to compute spread and entry price), on every order placement, on every position close.

### `get_historical_data()` — Lines 218–248

Fetches OHLCV bars via the FXCM history API and converts them to a Pandas DataFrame.

```python
history = self.fx.get_history(
    instrument=instrument,
    timeframe=timeframe,    # e.g., 'H1', 'D1'
    date_from=date_from,    # datetime (5 days ago for H1)
    date_to=date_to         # datetime (now)
)
```

**Column renaming** (FXCM returns `BidOpen`/`BidHigh`/`BidLow`/`BidClose`):

| FXCM Column | Renamed To |
|-------------|-----------|
| `BidOpen` | `Open` |
| `BidHigh` | `High` |
| `BidLow` | `Low` |
| `BidClose` | `Close` |

The returned DataFrame has a `datetime` index (converted from FXCM's `Date` column), sorted ascending. If the history is empty or None, returns None.

**Called:** once per pair per signal check cycle (every 10 seconds). H1 data with `SIGNAL_DAYS=5` → fetches ~120 bars.

### `get_open_positions()` — Lines 625–646

Reads the FXCM **TRADES** table to find currently open positions.

```python
trades_table = self.fx.get_table(ForexConnect.TRADES)
for i in range(trades_table.size):
    trade = trades_table.get_row(i)
    # trade.instrument, trade.buy_sell, trade.amount, trade.open_rate, trade.trade_id
```

**Direction detection:**
```python
direction = 'LONG' if trade.buy_sell == 'B' else 'SHORT'
```
FXCM uses `buy_sell = 'B'` for LONG and `'S'` for SHORT (not positive/negative amounts — common pitfall).

Returns a list of dicts: `[{trade_id, instrument, amount, open_rate, direction, status}]`. Filters by instrument if specified.

### `place_order()` — Lines 648–803

The most complex interaction with the FXCM API. Performs three sequential operations:

**Step 1: Safety-net cleanup.** Before placing ANY new order, scan the FXCM **ORDERS** table for existing orders on the same instrument and cancel all of them. This prevents orphan LIMITs from accumulating due to crashes:

```python
cancel_req = self.fx.create_order_request(
    command=fxcorepy.Constants.Commands.DELETE_ORDER,
    order_type=fxcorepy.Constants.Orders.LIMIT,
    OFFER_ID=offer_id, ACCOUNT_ID=account_id,
    ORDER_ID=order_id, AMOUNT=amount, BUY_SELL=buy_sell, RATE=rate,
)
cancel_resp = self.fx.send_request(cancel_req)
```

This runs even if no new signal is being placed (during stale LIMIT cleanup), making it a three-layer defense:
- **Layer 1:** Check `pending_limits` dict before firing signals
- **Layer 2:** Cancel stale (>2h) pending LIMITs every cycle
- **Layer 3:** Cancel ALL existing orders for instrument before placing new (last resort)

**Step 2: Calculate entry price** (see [Section 4 — Entry Pricing](#4-entry-pricing)).

**Step 3: Create and send the order:**

```python
request = self.fx.create_order_request(
    command=fxcorepy.Constants.Commands.OPEN,
    order_type=fxcorepy.Constants.Orders.LIMIT,  # or MARKET for MR
    OFFER_ID=offer_id, ACCOUNT_ID=account_id,
    AMOUNT=amount, BUY_SELL=buy_sell,
    RATE=entry_price,
    STOP_RANGE=sl_price,   # SL (ignored by Demo)
    RATE_LIMIT=tp_price,   # TP (ignored by Demo)
)
response = self.fx.send_request(request)
```

**Known Demo limitation:** The `STOP_RANGE` (SL) and `RATE_LIMIT` (TP) parameters are accepted by the API but silently ignored on Demo accounts. All trades show "Stop Rate: NOT SET" and "Limit Rate: NOT SET." The Python-level TP/SL checking in `manage_positions()` handles this.

**On success:** Stores the trade in `trade_history`, logs entry details, records `pending_limits` if LIMIT order.

**On failure:** Logs error, returns `None`.

### `close_position()` — Lines 1104–1182

Uses `TRUE_MARKET_CLOSE` order type to close a position:

```python
request = self.fx.create_order_request(
    order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
    OFFER_ID=offer_id, ACCOUNT_ID=account_id,
    BUY_SELL=buy_sell,       # Opposite of position direction
    AMOUNT=amount,           # Full position size
    TRADE_ID=trade_id,
)
response = self.fx.send_request(request)
```

After sending the close order, waits 1 second and verifies by re-reading the TRADES table. If the trade is no longer present, logs "Close confirmed." Otherwise logs "Close pending."

Resets the per-pair cooldown timer (`last_signal_time[instrument] = datetime.now()`) so new signals on that pair wait `COOLDOWN_MINUTES` (30) after the close.

### `_cancel_stale_limit()` — Lines 805–850

Checks if a pending LIMIT order is older than 2 hours and cancels it:

```python
if (datetime.now() - placed_time).total_seconds() < 7200:
    return  # Still fresh, keep it

# Read ORDERS table, find matching order_id
# Build DELETE_ORDER request
# Send and verify
```

Called every signal check cycle for each pair that has a tracked pending LIMIT.

### Connection Strategy Summary

| Aspect | Behavior |
|--------|----------|
| **Connection type** | Single persistent TCP connection via FXCM API |
| **Reconnection** | None — if connection fails with errors >= 5, process exits |
| **Restart mechanism** | Docker/Railway auto-restart (`ON_FAILURE`, 10 retries) |
| **Orphan cleanup** | 3-layer defense: tracking dict, stale timer, pre-place safety cancel |
| **Shutdown** | `finally` block: `_final_report()` + `disconnect()` |
| **API used per cycle** | 3-5 offers (get_offer), 1-3 history calls (get_historical_data), 1-3 TRADES reads, occasional ORDERS reads |

## 2. The Two Breakout-Only Signal Paths

All signals are evaluated in `get_adaptive_signal()`. Both paths are independent (different directions cannot conflict), so no priority override logic is needed. MR signal paths were **removed in v6.16** (proven 0% WR against H1 DI trend).

| # | Path | Type | Entry | Trend Gate | RSI Gate | Distance Gate | What It Captures |
|---|------|------|-------|------------|----------|---------------|------------------|
| 1 | **BO SHORT** below swing_low | Breakout | LIMIT | Not uptrend | RSI < 60 | ≥ breakout_conf, ≤ 35p from swing_low | Momentum breakdown below support |
| 2 | **BO LONG** above swing_high | Breakout | LIMIT | Not downtrend | RSI > 40 | ≥ breakout_conf, ≤ 35p from swing_high | Momentum breakout above resistance |

### Path 1 — BO SHORT (Breakout)

```
Trigger: Price broke ≥5.0p (EUR/GBP), ≥7.0p (AUD/USD) below nearest swing_low
RSI:    < 60 (not oversold — room to fall further)
Trend:  NOT in H1 uptrend
Entry:  LIMIT at swing_low − buffer_pips (buf=-3.0p → entry above swing for shorts)
Logic:  Support broke, momentum is down, RSI isn't exhausted → enter on retracement
```

BO paths use LIMIT entry to enter ON the swing level after a pullback, not chase price. The LIMIT only fills if price retraces back to the broken level — a natural quality filter that selects for genuine retests over runaway momentum.

### Path 2 — BO LONG (Breakout)

```
Trigger: Price broke ≥5.0p (EUR/GBP), ≥7.0p (AUD/USD) above nearest swing_high
RSI:    > 40 (not overbought)
Trend:  NOT in H1 downtrend
Entry:  LIMIT at swing_high + buffer_pips (buf=-3.0p → entry below swing for longs)
Logic:  Resistance broke, momentum is up, RSI isn't exhausted → enter on pullback
```

### Removed: Mean Reversion Paths (v6.16)

MR SHORT (Path 1) and MR LONG (Path 3) were removed after investigation confirmed **0% WR** (0 wins, 3 losses, 1 open underwater). The common failure mode:
1. H1 DI shows strong bullish trend (+DI 2-3x -DI)
2. 6-bar filter classifies as neutral (2-3/6 above first close) — fails to identify uptrend
3. MR_SHORT fires at swing_high with RSI > 65
4. MARKET order fills at current bid (no LIMIT pullback)
5. Immediate entry against strong trend → SL hit

See `docs/v615_INVESTIGATION_RESULTS.md` and `docs/v616_REMOVE_MR_SIGNALS.md` for full analysis.

---

## 3. Swing Detection

### Algorithm

Simple local peak/trough detection on H1 data:

```python
# For each bar i (1 to len-1):
SwingHigh[i] = High[i] > High[i-1] AND High[i] > High[i+1]
SwingLow[i]  = Low[i]  < Low[i-1]  AND Low[i]  < Low[i+1]
```

- Lookback: **1 bar on each side** (extremely responsive, no smoothing)
- Source: H1 OHLC data (5 days fetched per cycle)
- Output: Boolean columns `IsSwingHigh`/`IsSwingLow` with price values

### Nearest Swing (Used by Both BO Signal Paths)

```python
get_nearest_swing(swing_type, current_price, lookback=20)
```

- Searches backward up to **20 bars** (~20 hours on H1) for the closest swing level to current price
- Returns `(swing_price, index)` or `(None, None)` if no swing found
- **Used by all 4 signal paths** — not `get_recent_swing()`

This is an intentional design choice. Using the nearest swing (rather than the most recent) allows signals to fire against older but more relevant support/resistance. For example, if price broke a recent swing_high and is now approaching an older, stronger swing_high, the bot catches that signal instead of waiting for a new swing to form.

### Why Not Most Recent

The `get_recent_swing()` function exists but is only used for logging. The nearest approach was adopted after the v5.10.5 fix (May 4), when analysis showed AUD/JPY had an older swing_high at 113.205 (28 pips away) that was being ignored in favor of a more recent swing at 114.432 (150+ pips away). The nearest approach recovered these missed signals.

---

## 4. Entry Pricing

### BO → LIMIT Entry (Profit Engine)

```
spread        = offer.ask - offer.bid               # Current spread in price units
buffer        = max(pip_mult × 0.5, spread × 0.5)   # Floor at 0.5 pips

Buy LIMIT:    entry_price = swing_high + buffer      # Raise entry slightly
Sell LIMIT:   entry_price = swing_low  − buffer      # Lower entry slightly
```

**Concrete Example (JPY pair, pip_mult = 0.01):**

```
Swing_high = 213.491, spread = 0.029 (2.9 pips)
buffer     = max(0.005, 0.0145) = 0.0145 (~1.45 pips)
Buy LIMIT  = 213.491 + 0.0145 = 213.506
Sell LIMIT = 213.491 − 0.0145 = 213.477
```

**Why half-spread (not full, not zero):**

| Buffer | Problem |
|--------|---------|
| None (0p) | Ask stays above swing_high for Buy LIMIT — order never fills despite Bid touching level |
| Full spread (1.0x) | Neutralizes spread entirely but degrades entry by 2-3 pips — trades that would win at 0 buffer now lose |
| **Half spread (0.5x)** | **Absorbs 50% of spread effect — empirically the best balance** |

The half-spread buffer was introduced in v6.10 after a real missed fill: a GBP/JPY Buy LIMIT at 213.491 never filled despite the Bid touching the swing level, because the Ask stayed 2.9 pips above it.

**Fill mechanics (from simulation code):**

```
Buy LIMIT fills when:  market Bid ≤ swing_high + buffer − spread
                    =  swing_high − (spread − buffer)

Sell LIMIT fills when: market Bid ≥ swing_low − buffer
```

### MR → MARKET Entry (Removed in v6.16)

MR paths used MARKET entry and were **removed in v6.16** after investigation confirmed 0% WR against strong H1 DI trends. Now all entries are LIMIT at swing level. The historical MR entry behavior (kept for reference):

```
MR LONG:  entry_price = offer.ask   (buy at Ask)
MR SHORT: entry_price = offer.bid   (sell at Bid)
```

For the removal rationale, see `docs/v616_REMOVE_MR_SIGNALS.md`.

### SL/TP Pricing

```
LONG:  sl_price = entry_price − 20 × pip_mult    # 20 pips below entry
       tp_price = entry_price + 20 × pip_mult    # 20 pips above entry

SHORT: sl_price = entry_price + 20 × pip_mult    # 20 pips above entry
       tp_price = entry_price − 20 × pip_mult    # 20 pips below entry
```

---

## 5. All Guards & Filters

Every signal must pass every applicable gate. One failure = skip.

| # | Guard | Threshold | Scope | Applies To | Purpose |
|---|-------|-----------|-------|------------|---------|
| 1 | **P1 Filter** | < 2 pips from nearest swing | Per-pair, per-cycle | All signals | Blocks ghost breakouts at incomplete bars |
| 2 | **Spread Check** | > 6.0 pips (max_spread × 2) | Per-pair | All signals | Skips when liquidity is too low |
| 3 | **Trend Filter** | ≥4/6 closes trending up = uptrend; ≤2/6 = downtrend | H1, 6-bar close comparison | BO: blocks counter-trend | Prevents trading against established H1 direction |
| 4 | **RSI Gates** | BO SHORT < 60, BO LONG > 40 | Per-pair | Each path individually | Ensures entry with momentum confirmation |
| 5 | **Breakout Confirmation** | EUR/JPY ≥ 5.0p, GBP/JPY ≥ 5.0p, AUD/JPY ≥ 7.0p, USD/JPY ≥ 7.0p | Per-pair | BO signals only | Filters weak breakouts that don't clear the swing level decisively |
| 6 | **Entry Distance** | ≤ 35 pips from swing level | Per-pair | BO signals only | Prevents entries at stale swing levels that are too far from price |
| 7 | **Cooldown** | 30 minutes since last trade | Per-pair | All signals | Prevents over-trading after a loss or rapid-fire entries |
| 8 | **Bar Dedup** | One signal per H1 bar (`YYYY-MM-DD HH:00`) | Per-pair | All signals | Prevents refire on the same bar after LIMIT gets cancelled |
| 9 | **Level Exhaustion** | 4 hours, ±1.5p tolerance | Per-pair, per-level | BO signals only | Prevents re-entering the same broken level after a failed BO |
| 10 | **Correlation Filter** | 1 trade per 10s cycle across all pairs | Global | All signals | Prevents correlated JPY pairs from opening simultaneously |
| 11 | **Max Positions** | 4 total, 1 per pair | Global | All signals | Risk limit — never exceed 4 concurrent trades |
| 12 | **Pending LIMIT Guard** | < 2 hours old | Per-pair | BO signals only | Prevents duplicate LIMITs for same instrument while one is active |
| 13 | **DI Validity** | DI+ / DI- must not be NaN/zero | Per-pair | Regime logging | Ensures trend data is available for regime classification |

### Guard Details

**P1 Filter (Danger Zone):** If distance from current price to ANY swing level (high or low) is < 2 pips, block all signals. These "ghost breakout" signals have the lowest win rate historically — price is too close to the level to distinguish a real breakout from noise.

**Trend Filter (6-Bar Close):** Compares each of the last 6 H1 closes to the first bar's close. If ≥4 of 6 are above, it's an uptrend (block SHORT). If ≤2 of 6 are above (= ≥4 below), it's a downtrend (block LONG). Exactly 3 = neutral (both directions allowed). This is more responsive than a moving average and avoids the lag inherent in MA-based filters.

**Breakout Confirmation:** Optimized via grid search over 4 years of H1 data (2019-2026):

| Pair | Previous | New | Improvement |
|------|----------|-----|-------------|
| EUR/JPY | 1.5p | **5.0p** | +10.3pp WR (55.5% → 65.8%) |
| GBP/JPY | 1.5p | **5.0p** | +2.6pp WR (61.2% → 63.8%) |
| AUD/JPY | 5.0p | **7.0p** | +10.8pp WR (54.6% → 65.4%) |
| USD/JPY | 7.0p | **7.0p** | Unchanged (H1 5yr analysis) |

**Buffer Pips:** Each pair uses its v6.17 baseline buffer. The v6.18 "Medium Upgrade" (buf=-3.0 for all pairs) was found to halve the fill rate because conf+buf created an 8-pip entry gap. Fills require the LIMIT price (swing ± buf) to be touched by the market. With conf=5.0+buf=-3.0, a BO SHORT needs 5p breakdown + 8p retracement to fill = 13p round trip for a 20p strategy. Reverting to v6.17 baseline gives a 2.5-4.0p gap, restoring fill rates from 32.5% to 48.5%.

**M5 Entry Level Refinement (v6.19):** When an H1 signal fires, the bot fetches 3 hours of M5 data and scans for M5 swing levels within 5 pips of the H1 swing level. If found, the M5 swing level replaces the H1 swing for LIMIT placement. M5 swings are 0.4-2.2 pips closer to the market (inside the H1 bar's range), giving tighter entries and higher fill probability. This runs only when a signal fires (not every cycle), so it adds minimal API overhead.

**Level Exhaustion:** After a BO LIMIT is placed at a specific swing level, that level is "exhausted" for 4 hours. This prevents re-entering the same broken level after a failed BO — if the breakout was real, price shouldn't come back to that level within 4 hours.

---

## 6. Risk Management

### Position Sizing

A fixed **100,000 units** (1 standard lot) per trade. No Kelly, no variable sizing, no compounding. This is deliberately simple — the strategy's edge comes from signal selection, not position management.

### SL and TP

Both fixed at **20 pips** (1:1 risk/reward). Managed manually in Python (not broker-side OCO orders):

```python
# Every 10 seconds, for each open position:
pnl_pips = (current_rate − entry_rate) ÷ pip_mult × direction

if pnl_pips >= 20:     → close (take profit)
if pnl_pips <= −20:    → close (stop loss)
```

**Why not broker-side TP/SL:** FXCM Demo accounts ignore `RATE_STOP` and `RATE_LIMIT` order parameters. All trades show "Stop Rate: NOT SET" and "Limit Rate: NOT SET." The Python-level management is a workaround for this Demo limitation.

### No Trailing Stop

Trailing stop was tested (v6.9.3) and removed (v6.9.5). At 1:1 R:R, trailing conflicts with the take-profit target. If price reaches +15p, activating a trailing stop at +5p guarantees a smaller win (5-15p) at the cost of sacrificing the full 20p TP. Backtest showed trailing improved win rate but reduced total pips.

### No ATR-Based SL

ATR-based SL was tested in v5.4 and rejected in v6.0. ATR-based SL has a profit factor of 0.97 vs 2.75 for fixed 20p SL in the current strategy configuration. The fixed SL performs better because the strategy's edge is strongest when SL is precisely at the 20p level — making it wider (ATR-based) lets losing trades run further without increasing winners proportionally.

### Max Positions

- **Global:** 4 concurrent positions max
- **Per-pair:** 1 position max
- **Correlation:** 1 trade per check cycle across all pairs

---

## 7. The Main Loop

```
START
│
├── 1. CONNECT TO FXCM
│   ├── login(user_id, password, url, connection)
│   └── sanity checks:
│       ├── [CHECK 1] All 4 pairs fetch offers
│       ├── [CHECK 2] Test signal on EUR/JPY
│       └── [CHECK 3] Log all config values
│
├── 2. INITIALIZE STATE
│   ├── Populate last_signal_time from pending orders
│   └── Pre-populate position_sl_pips from open trades
│
└── 3. MAIN LOOP (every 10 seconds)
    │
    ├── check_signals()
    │   ├── Max positions check (4 max)
    │   ├── Cancel stale LIMITs (> 2h)
    │   ├── For each pair in PAIRS:
    │   │   ├── Correlation filter (1 trade/cycle)
    │   │   ├── Already have position? → skip
    │   │   ├── Pending LIMIT active? → skip
    │   │   ├── Fetch H1 data (5 days)
    │   │   ├── Calculate RSI, ADX, DI, ATR
    │   │   ├── Calculate swing points
    │   │   ├── Evaluate 4 signal paths in priority order
    │   │   ├── Cooldown check (30 min)
    │   │   ├── Level exhaustion check (4h, BO only)
    │   │   ├── Bar dedup check (H1 timestamp)
    │   │   └── Place order (if signal)
    │   └── Return results
    │
    ├── manage_positions()
    │   ├── Iterate open positions from TRADES table
    │   ├── Calculate P/L for each
    │   ├── Close if TP (+20) or SL (−20) hit
    │   └── Log current state
    │
    └── Every 3600s: _periodic_report()
```

**Error handling:** On any exception, increment `error_count`, sleep 60s. If `error_count >= 5` (MAX_ERROR_RETRIES), shut down the process. Railway's Docker auto-restart (`restartPolicyType = "ON_FAILURE"`, max 10 retries) brings it back.

**Stale LIMIT cleanup:** Every cycle, before signal evaluation, check each instrument's pending LIMITs. If any is older than 2 hours, cancel it. This prevents orphan orders from previous crashes or stale entries on expired swing levels.

---

## 8. Deployment

### Dockerfile

```dockerfile
FROM python:3.7-slim          # Required by forexconnect library
WORKDIR /app
RUN apt-get update && apt-get install -y build-essential
COPY requirements.txt .
RUN pip install pandas numpy requests forexconnect
COPY live_trading_production.py .
RUN mkdir -p logs results
CMD ["python", "live_trading_production.py"]
```

Python 3.7-slim is mandatory — the `forexconnect` SDK is not compatible with newer Python versions.

### railway.toml

```toml
[build]
builder = "dockerfile"

[deploy]
startCommand = "python live_trading_production.py"
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 10
```

### Environment Variables

```
FXCM_USER_ID=D103537483
FXCM_PASSWORD=<redacted>
FXCM_URL=www.fxcorporate.com/Hosts.jsp
FXCM_CONNECTION=Demo
```

Set via Railway dashboard (not in code). No `.env` file in deployment.

### Version Tracking

Each startup prints an immutable deployment fingerprint:

```
VERSION: v6.19 - v6.17 baseline + M5 entry refinement
GIT_COMMIT: <sha>
GIT_STATUS: CLEAN
MD5: <first_8_chars>
DEPLOY_UTC: 2026-05-27 18:00:00
```

This makes it impossible to confuse which version is running — critical for debugging on a remote server where you can't inspect the filesystem.

---

## 9. What We Learned (The Entry Analysis Journey)

This section documents the multi-week analysis that validated the strategy and led to v6.16. Every claim is backed by scripts in the `scripts/` directory and results in `results/entry_analysis/`.

### Phase 1: Realizing the Problem Wasn't Where We Thought

We started investigating because the strategy's win rate was ~40% — below the 60%+ we expected from backtests. The initial hypothesis was that the entry method (MARKET) was too aggressive, entering at poor prices.

We ran a comprehensive entry analysis (Phase A/B/D) using MARKET entry over 30 days. Results were sobering:

| Metric | EUR/JPY | GBP/JPY | AUD/JPY |
|--------|---------|---------|---------|
| WR at offset 0 | 15.4% | 28.6% | 29.2% |
| EV at offset 0 | +3.5p | +5.8p | +3.8p |

The WR was terrible (15-29%), but EV was positive due to timeout P&L. This told us the strategy direction was correct but entry was wrong.

### Phase 2: The LIMIT Revelation

Then we realized: **production already uses LIMIT entry for BO signals**. We had been analyzing the wrong entry method. The retest window sweep (Phase C) discovered that the "5-bar best" was a false signal — all windows had >99% retest detection.

We built `reanalyze_with_limit.py` to simulate EXACTLY what production does: LIMIT entry at swing level + half-spread buffer + 2.5 pip spread accounting + 60 days of data.

### Phase 3: Baseline Confirmed

**H1 + LIMIT = 63-69% WR. The strategy already worked.**

| Pair | WR | EV per Trade |
|------|-----|--------------|
| EUR/JPY | **66.2%** | **+4.3 pips** |
| GBP/JPY | **63.5%** | **+4.0 pips** |
| AUD/JPY | **69.2%** | **+6.5 pips** |

The gap between MARKET (15-28% WR) and LIMIT (63-69% WR) is the single most important finding. LIMIT entry is the reason the strategy works — it only fills when price retraces to the swing level, naturally filtering out fakeouts and runaway momentum.

### Phase 4: Finding the Real Problem

We tested M15 swings against H1:

| Pair | H1 WR | M15 WR |
|------|-------|--------|
| EUR/JPY | **66.2%** | 55.6% |
| GBP/JPY | **63.5%** | 58.6% |
| AUD/JPY | **69.2%** | 49.2% |

H1 was decisively better. No timeframe change needed.

Then we tested the only active filter that had been added without data: the H4 DI directional bias (v6.11). The V7.2 simulation proved:

- Without DI gate: **42.1% WR**
- With DI gate: **32.9% WR**

The filter was **actively harmful** — dropping WR by 9.2 percentage points. It was blocking correct-direction trades as often as wrong-direction ones.

### The Core Insight

> The strategy was already profitable. We just needed to stop breaking it.

The H4 DI filter was the only code change made. Every other hypothesis (M15 swings, ATR volatility, retest depth) was tested and rejected — the evidence showed they didn't improve on the baseline.

---

## 10. Design Decisions & Justification

| Decision | Evidence | Outcome |
|----------|----------|---------|
| **H1 swings (not M15 or H4)** | 60-day LIMIT sim: H1 63-69% WR vs M15 49-59% | Kept H1 throughout |
| **LIMIT entry for BO** | MARKET gives 15-28% WR; LIMIT gives 63-69% WR | Core of the strategy |
| **MARKET entry for MR** | MR-LIMIT lost −1,520p vs MR-MARKET −465p (v7.0 analysis) | MR stays MARKET |
| **Half-spread buffer** | Real GBP/JPY missed fill at 213.491; full spread degrades entry too much | v6.10 addition |
| **No H4 DI filter** | V7.2: WR drops 42%→33% with gate | Removed v6.13 |
| **Mid-bar firing** | Intra-bar pullbacks to swing levels missed when waiting for minute ≥ 50 | v6.12 change |
| **AUD/JPY breakout 5.0p** | 539-signal opt: 2-5p zone loses −$160 consistently | Per-pair config |
| **Nearest swing (not most recent)** | v5.10.5 fix: older swing at 113.205 (28p away) was being ignored | Nearest adopted |
| **6-bar close trend filter** | More responsive than 8-bar DI+/DI-; proved effective in backtests | Current design |
| **Fixed 20/20 SL/TP** | ATR-based SL: PF 0.97 vs fixed SL PF 2.75 | Fixed stays |
| **No trailing stop** | Contradicts 1:1 R:R at 20p TP; improved WR but reduced total pips | Removed v6.9.5 |
| **100K units fixed** | No evidence variable sizing adds value for this strategy | Kept simple |
| **Single-file deployment** | Easier to deploy, debug, and version on Railway | Kept throughout |

---

## 11. Rejected Alternatives

| Alternative | Reason Tested | Result | Decision |
|-------------|--------------|--------|----------|
| M15 swings | More signals, faster response | 49-59% WR vs H1's 63-69% | Rejected — H1 is better |
| ATR volatility filter | Higher vol = better entries | Marginal EV gain (+0.4 to +1.7p) on top of LIMIT | Rejected — not worth complexity |
| Retest depth filter | Deeper retests = higher WR | +5-10% WR at ~50% frequency cost | Rejected — frequency loss too high |
| H4 DI filter (v6.11) | Block BO against H4 momentum | WR drops from 42% to 33% | Rejected — actively harmful |
| Trailing stop (v6.9.3) | Lock in profits, let winners run | Contradicts 20p TP at 1:1 R:R | Removed v6.9.5 |
| MR-LIMIT entry | Same logic as BO-LIMIT | −1,520p vs MR-MARKET's −465p | Rejected — LIMIT selects for failed reversals |
| ATR-based SL | Adapt to volatility | PF 0.97 vs fixed SL PF 2.75 | Rejected — fixed 20p works better |
| Market hours filter | Skip low-volatility sessions | Skipping 62.5% of trading time is not wise | Removed in v5.0 |
| DXY alignment filter | Macro confirmation | Reduced trades without improving WR | Rejected |
| OCO orders | Broker-managed SL/TP | FXCM Demo ignores RATE_STOP/RATE_LIMIT | Not possible on Demo |

---

## 12. Parameter Quick Reference

### Strategy Constants

| Constant | Value | Location (line) |
|----------|-------|-----------------|
| `RSI_PERIOD` | 14 | 69 |
| `TP_PIPS` | 20 | 72 |
| `MIN_SL_PIPS` | 20 | 75 |
| `MEAN_REVERSION_THRESHOLD` | 35.0 | 78 |
| `BREAKOUT_CONFIRMATION_PIPS` | 1.5 | 81 |
| `LEVEL_COOLDOWN_HOURS` | 4 | 82 |
| `COOLDOWN_MINUTES` | 30 | 83 |
| `CHECK_INTERVAL` | 10 | 87 |
| `SIGNAL_TIMEFRAME` | H1 | 84 |
| `SIGNAL_DAYS` | 5 | 85 |
| `MAX_OPEN_POSITIONS` | 4 | 86 |
| `POSITION_SIZE` | 100,000 | 88 |
| `MAX_ERROR_RETRIES` | 5 | 90 |
| `ADX_STRONG_TREND` | 40 | 91 |
| `ADX_RANGE` | 25 | 92 |

### Per-Pair Configuration (PAIRS_CONFIG)

| Pair | pip_mult | max_spread | breakout_conf_pips | buffer_pips |
|------|----------|------------|-------------------|-------------|
| EUR/JPY | 0.01 | 3.0 | 1.5 | -1.0 |
| GBP/JPY | 0.01 | 3.0 | 1.5 | -1.0 |
| AUD/JPY | 0.01 | 3.0 | 5.0 | +3.0 |
| USD/JPY | 0.01 | 3.0 | 7.0 | -1.0 |

### Guard Thresholds

| Guard | Value | Notes |
|-------|-------|-------|
| P1 filter (danger zone) | < 2 pips from swing | Blocks ghost breakouts |
| Spread check | > 6.0 pips | max_spread × 2 |
| Trend filter bars | 6 H1 closes | ≥4 = uptrend, ≤2 = downtrend |
| RSI — BO SHORT | < 60 | Not oversold |
| RSI — BO LONG | > 40 | Not overbought |
| Breakout conf — EUR/JPY | ≥ 1.5 pips | Baseline (v6.17) — 51% fill rate |
| Breakout conf — GBP/JPY | ≥ 1.5 pips | Baseline (v6.17) — 54% fill rate |
| Breakout conf — AUD/JPY | ≥ 5.0 pips | Baseline (v6.17) — 48% fill rate |
| Breakout conf — USD/JPY | ≥ 7.0 pips | H1 analysis (5yr) — 31% fill rate |
| Buffer — EUR/JPY | -1.0 pips | Baseline (v6.17) |
| Buffer — GBP/JPY | -1.0 pips | Baseline (v6.17) |
| Buffer — AUD/JPY | +3.0 pips | Baseline (v6.17) — higher fill rate |
| Buffer — USD/JPY | -1.0 pips | Baseline (v6.17) |
| Entry distance | ≤ 35 pips | From swing level |
| Cooldown | 30 minutes | Per-pair |
| Level exhaustion | 4 hours | ±1.5p tolerance |
| Pending LIMIT guard | < 2 hours old | Cancel if older |
| Max positions | 4 global, 1 per pair | |
| Bar dedup | 1 per H1 bar | `{instrument}_{YYYY-MM-DD HH:00}` |

---

## 13. Operations & Monitoring

### Normal Operation

The bot runs silently, logging every 10 seconds:

```
CHECKING SIGNALS: 2026-05-24 14:15:14
--- Checking EUR/JPY ---
EUR/JPY: Bid=184.690 Ask=184.760 Spread=7.0p
EUR/JPY: [ATR] ATR_H1=12.7p — SL fixed at 20p
EUR/JPY: [DI] +DI=21.15, -DI=15.31
EUR/JPY: ADX=22.2 Regime=WIDE_SPREAD, RSI=48.48
EUR/JPY: Spread too wide, waiting
--- Checking GBP/JPY ---
GBP/JPY: Bid=213.707 Ask=213.922 Spread=21.5p
GBP/JPY: [DI] +DI=27.80, -DI=10.42
GBP/JPY: P1 filtered - distance 1.7p < 2p from high
GBP/JPY: ADX=0.0 Regime=UNKNOWN, RSI=N/A
GBP/JPY: Transition zone, waiting
--- Checking AUD/JPY ---
AUD/JPY: Bid=113.399 Ask=113.550 Spread=15.1p
AUD/JPY: [DI] +DI=22.72, -DI=25.48
AUD/JPY: P1 filtered - distance 0.3p < 2p from low
AUD/JPY: ADX=0.0 Regime=UNKNOWN, RSI=N/A
AUD/JPY: Transition zone, waiting
Sleeping for 10 seconds...
```

### When a Trade Opens

```
ORDER PLACED: EUR/JPY BO_SHORT Sell LIMIT Entry=184.560 SL=184.760 TP=184.360
```

### When a Trade Closes

```
CLOSED: EUR/JPY Profit=+$20.00 (+20.0 pips) Reason=TP
```

### What to Monitor

| Metric | Healthy Range | Action If Outside |
|--------|--------------|-------------------|
| WR per pair | 55-70% | Investigate if < 50% after 100 trades |
| Trades/day | 8-15 total | Below 5/day may indicate stale market or config issue |
| Spread profile | < 6.0 pips most cycles | Persistent wide spreads = session or liquidity issue |
| Error rate | 0-1/day | > 5/day → Railway auto-restart should handle |

### Railway Commands

```bash
railway logs          # View recent deployment logs
railway logs --build  # View build logs
railway up            # Deploy from local directory
railway status        # Check all services
```

---

## 14. Backtest Framework (v6.18)

The `backtest/` directory was built in v6.18 for systematic parameter optimization and validation. It is entirely separate from the live bot — no changes to `live_trading_production.py` were required to add it.

### Architecture

```
backtest/
├── engine/
│   ├── data_loader.py          # CSV loading, H1 OHLC enrichment (RSI, ATR, ADX, DI, swings)
│   ├── signal_adapter.py       # Mirrors live bot's get_adaptive_signal() exactly
│   ├── order_simulator.py      # Event-driven LIMIT fill model (spread-aware)
│   ├── portfolio.py            # Correlation filter, max positions, level exhaustion, cooldowns
│   ├── metrics.py              # WR, PF, EV, Sharpe, Sortino, Calmar, maxDD
│   └── backtest_runner.py      # Preset configs, per-pair/portfolio runs
├── optimization/
│   ├── grid_search.py          # Brute-force conf×buf sweeps with caching
│   └── random_search.py        # Full parameter space exploration
├── visualization/
│   └── charts.py               # Equity curves, comparison bars, radar, parameter surfaces
└── analysis/
    ├── portfolio_comparison.py  # Multi-config portfolio ranking
    └── walk_forward.py          # Rolling window stability validation
```

### Key Design Decisions

1. **Event-driven on H1 bars (not tick-perfect):** Processes each H1 bar sequentially with the state of knowledge at that time. Overnight gaps handled by checking the proportion of the next bar that exceeded SL/TP before the open gap took price past it (partial fill penalties).

2. **Signal logic duplicated (not imported):** `signal_adapter.py` independently implements `get_adaptive_signal()` to match the live bot's behavior exactly. This prevents backtest changes from accidentally breaking the live bot.

3. **Cached enrichment:** Grid search computes RSI/ATR/ADX/DI/swings once per pair per date range (30s total for 4yr). All parameter sweeps reuse this enriched data — full grid (3yr, 4 pairs, 35 combos × 4 pairs) completes in ~7 min.

4. **Spread realism:** Order fill uses a configurable spread (default 2.0 pips). LIMITs fill when Bid crosses the swing level adjusted for spread × buffer — same logic as the FXCM API.

### What It Found

**Grid Search (3yr H1, 4 pairs):**
- Every pair benefits from **wider breakout_conf** (EUR/JPY 1.5→5.0: +10pp WR, GBP/JPY 1.5→5.0: +3pp, AUD/JPY 5.0→7.0: +11pp, USD/JPY 7.0→10.0: +20pp)
- Every pair benefits from **negative buffer** (buf=-3.0p best across all pairs; AUD/JPY +3.0→-3.0: +17pp WR)
- Optimal EUR/GBP share conf=5.0p (same volatility profile); AUD/USD share conf=7.0p

**Portfolio Comparison (4yr, 5 configs):**
1. **Medium Upgrade** → 67.0% WR, 2.03 PF, 2.3% max DD **(Chosen)**
2. Aggressive → 69.4% WR, 2.27 PF, 2.0% max DD (but fewer trades, lower Sharpe)
3. Conservative → 62.6% WR, 1.67 PF, 3.5% max DD
4. Buffer Fix → 60.5% WR, 1.53 PF, 4.3% max DD
5. v6.17 Current → 59.4% WR, 1.46 PF, 3.6% max DD

**Walk-Forward (8 windows × 4 pairs × 3 configs = 96 runs):**
- Medium Upgrade: **97%** stability (31/32 pair-windows stable)
- OOS WR exceeds IS WR in most windows (anti-overfitting)
- Every window's OOS WR > 50%

### Running Backtest Commands

```bash
python backtest/engine/backtest_runner.py          # Portfolio comparison
python backtest/optimization/grid_search.py        # Grid search per pair
python backtest/optimization/random_search.py      # Random parameter search
python backtest/analysis/walk_forward.py           # Walk-forward validation
python backtest/analysis/portfolio_comparison.py   # Config ranking
```

---

## 15. File Map

| File | Purpose |
|------|---------|
| `live_trading_production.py` | The entire trading bot (~1,402 lines) |
| `Dockerfile` | Container build (Python 3.7-slim) |
| `railway.toml` | Railway deploy config |
| `requirements.txt` | Python dependencies |
| `docs/COMPLETE_STRATEGY_DOCUMENTATION.md` | **This document** |
| `docs/entry_level_analysis_findings.md` | One-page findings summary |
| `docs/v613_REMOVE_DI_FILTER.md` | v6.13 change documentation |
| `docs/v615_ENTRY_OFFSET_OPTIMIZATION.md` | v6.15 per-pair offset optimization |
| `docs/v615_HYPOTHESIS_CODEX.md` | v6.15 hypothesis codex (guided v6.16) |
| `docs/v615_INVESTIGATION_RESULTS.md` | v6.15 5-hypothesis investigation |
| `docs/v616_REMOVE_MR_SIGNALS.md` | v6.16 MR removal implementation plan |
| `docs/v612_BO_MIDBAR_SIGNAL.md` | v6.12 change documentation |
| `docs/v610_LIMIT_SPREAD_BUFFER.md` | v6.10 change documentation |
| `backtest/engine/` | Backtest engine: data_loader, signal_adapter, order_simulator, portfolio, metrics, backtest_runner |
| `backtest/optimization/` | Grid search + random search parameter optimization |
| `backtest/visualization/` | Chart generation: equity curves, comparison bars, radar, parameter surfaces |
| `backtest/analysis/` | Portfolio comparison + walk-forward validation |
| `scripts/reanalyze_with_limit.py` | LIMIT entry simulation (60 days) |
| `scripts/analyze_entry_levels.py` | Phase A/B/D analysis |
| `scripts/investigate_retest_window.py` | Retest window × depth sweep |
| `scripts/optimize_breakout_distance.py` | Per-pair breakout threshold opt |
| `tests/` | Unit test suite |
| `archive/version_docs/` | Historical version documentation |
| `results/` | Backtest and analysis JSON results |
| `.env.example` | Template for credentials |

---

*End of document. For questions or contributions, refer to the signal priority order in `get_adaptive_signal()` starting at line 376 of `live_trading_production.py`.*
