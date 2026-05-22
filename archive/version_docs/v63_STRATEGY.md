# v6.3 Live Trading Strategy — MR + Breakout

**Status:** DEPLOYED & RUNNING  
**Deployment:** Railway `ce69d656`  
**Test Suite:** `tests/test_v62.py` — 63 tests, all passing  
**Version:** v6.3 (May 5, 2026)

---

## 1. Strategy Logic

### Four Entry Paths (Priority: Closest Distance Wins)

| # | Signal | Entry Level | Condition | WR (16yr) | Type |
|---|--------|-------------|-----------|-----------|------|
| 1 | MR SHORT | swing_high (above price) | dist ≤ 35pips, NOT in uptrend | ~86% | Counter-trend pullback |
| 2 | Breakout SHORT | swing_low (below price) | price < swing_low, dist ≤ 35, NOT in uptrend | 88.5% | Trend-following momentum |
| 3 | MR LONG | swing_low (below price) | dist ≤ 35pips, NOT in downtrend | 78.1% | Counter-trend pullback |
| 4 | Breakout LONG | swing_high (above price) | price > swing_high, dist ≤ 35, NOT in downtrend | 91.2% | Trend-following momentum |

All four checks run every cycle. Whichever level is closest to current price wins.

### Trend Filter

```
Six-bar check (24h):
  - If last 6 Highs are rising → UPTREND → SHORT entries blocked
  - If last 6 Lows are falling → DOWNTREND → LONG entries blocked
  - If neither → flat market → all 4 directions compete
```

The trend filter uses price action only (no DI, no ADX). It compares the latest completed H4 bar's High/Low to 6 bars ago (24 hours).

### Entry Mechanism

LIMIT order at the swing level. Not market.

| Direction | Entry Price | Order Type | Fills when |
|-----------|------------|------------|------------|
| **LONG** | Swing_low (MR) / Swing_high (Breakout) | LIMIT BUY | Price drops/rises to level |
| **SHORT** | Swing_high (MR) / Swing_low (Breakout) | LIMIT SELL | Price rises/drops to level |

### Exit Mechanism

| Exit | Value | Condition |
|------|-------|-----------|
| Take Profit | 20 pips fixed | Price reaches entry ± 20 pips |
| Stop Loss | max(ATR_H1 × 1.5, 25) pips | Price reaches entry ∓ SL distance |
| Trailing Stop | Activate at +15, stop at +5 | Profit reaches +15 → SL moves to +5 |

---

## 2. Justification — Why This Strategy Exists

### Historical Context

**April 27 - May 5, 2026:** Multiple strategy versions were tested (v5.8 through v6.2). Each version added or removed features based on incomplete analysis. The codebase grew to 1,890 lines with 14 dead methods and contradictory signal logic.

**Key failure of May 5:** The system opened 6 SHORT trades during a market-wide uptrend (EUR/JPY +85p, GBP/JPY +130p, AUD/JPY +86p in 24h). All 6 SHORTs lost money. The system had no mechanism to detect it was trading against the trend.

### Investigation Results (16 years of data, 3 pairs)

| Component | WR | Verdict |
|-----------|-----|---------|
| Breakout at swing level (expect continuation) | **0.0-0.4%** | ❌ Useless |
| DI filter (+DI > -DI branching) | **0% difference** | ❌ Useless |
| RSI filter for mean-reversion | **+3-13%** | ✅ Helps but traded off for simplicity |
| Counter-trend (5 pip tight) | **69.5%** | ⚠️ Works but worse than MR |
| **MR only (35 pip, no RSI)** | **79.6%** | ✅ Works |
| **Breakout above swing_high (momentum)** | **91.2%** | ✅ Best |
| **Breakout below swing_low (momentum)** | **88.5%** | ✅ Best |
| **MR + Breakout combined** | **82-85%** | ✅ Best coverage |

### What Was Removed

| Removed | Reason |
|---------|--------|
| Breakout (old — entry AT swing level) | 0.0-0.4% WR |
| Counter-trend (5 pip + RSI) | 69.5% WR vs 79.6% MR |
| DI filter (+DI > -DI branching) | 0% effect on WR |
| 14 dead methods (~426 lines) | Never called |
| Pullback tracking | Never used |
| Fibonacci/Volume/D1/H4 trend methods | Never called |

---

## 3. Aspiration

### What This Strategy Attempts To Do

1. **Catch both pullback AND momentum entries.** MR enters when price returns to a swing level (reversal). Breakout enters when price breaks through a swing level (continuation). Two ways to profit, not one.

2. **Trade WITH the trend, not against it.** The 6-bar trend filter prevents shorting in uptrends and longing in downtrends. This was the single biggest cause of losses in prior versions.

3. **Minimize false signals.** Strict 3-bar swing detection (IsSwingHigh/IsSwingLow from `calculate_swing_points`) filters out noise peaks. Only significant support/resistance levels are used.

4. **Simple, testable, maintainable.** 1,471 lines of code (down from 1,890). 63 tests. One signal logic section (40 lines). No dead code.

### What It Does NOT Do

- Does NOT predict market direction
- Does NOT guarantee profitability
- Does NOT work in all market conditions (flat, low-volume, or extreme volatility)
- Does NOT prevent losses — it only stacks probability

---

## 4. Goal

**Short-term:** Prevent trading against the trend. The May 5 losses (-$722+, 6 SHORTs in uptrend) should not recur.

**Medium-term:** Maintain 82-85% WR across all market conditions (per 16-year data).

**Long-term:** Run the strategy for one full week without code changes. Evaluate based on real P&L, not backtest results.

### Success Metrics

| Metric | Target | Source |
|--------|--------|--------|
| Win rate (real trading) | TBD — let it run | Railway + FXCM |
| Profit factor | TBD — let it run | Railway + FXCM |
| Max consecutive losses | TBD — let it run | Railway + FXCM |
| Code changes per week | 0 (zero) | Git commits |

---

## 5. Issues — Known Limitations

| Issue | Impact | Why It Exists |
|-------|--------|---------------|
| 6-bar trend window is fixed at 24h | If trend reverses less than 24h ago, filter still sees old trend | Simple heuristic. Longer windows are slower, shorter windows are noisier. |
| 4-hour cooldown blocks same-pair entries | After a position closes, 4h wait before new signal on same pair | Prevents immediate re-entry after loss. |
| Max 3 global positions | Limits total exposure | Hard-coded risk control. |
| LIMIT entries may not fill if price doesn't reach level | Missed trades in fast-moving markets | LIMIT orders get better price; MARKET orders get filled worse. Trade-off. |
| MR and Breakout on opposite sides can conflict | Both directions detected simultaneously — closest wins | Both are valid entries at different levels. Letting price decide is the fairest arbiter. |

### Past Issues Resolved

| Issue | Resolution | Version |
|-------|-----------|---------|
| Orders not placing (`LIMIT` vs `LIMIT_ENTRY`) | Changed order type to `LIMIT_ENTRY` | v6.0 |
| Counter-trend underperforms MR | Removed counter-trend entirely | v6.2 |
| Dead code bloated file | Removed 14 dead methods (-426 lines) | v6.2 |
| Cooldown expires while position open | Reset `last_signal_time` on position close | v6.2 |
| Simple peaks catch noise levels | get_nearest_swing uses strict 3-bar swings | v6.1 |
| No protection against repeated same-direction losses | Cooldown reset after close prevents immediate re-entry | v6.2 |
| Trend filter too slow | 6-bar price action, not DI | v6.1 |

---

## 6. Mitigation — Risk Controls

| Control | Limit | Behavior |
|---------|-------|----------|
| Global max positions | **3** | Skips all signal checks if 3+ positions exist |
| Per-pair cooldown | **4 hours** | After position closes, same pair waits 4h |
| Per-pair position limit | **1** | Skips if position already exists for this instrument |
| Spread check | **>6 pips** | Skips signal on wide spreads |
| Weekend filter | **Saturday closed** | No trading Saturday |

---

## 7. Signal Flow (Per Cycle)

```
check_signals()
  → max positions check (3) → BLOCK if at limit
  → for each pair:
      → position exists? → SKIP (already trading this pair)
      → get_adaptive_signal():
          → load H4 + H1 data
          → calculate ADX, RSI, ATR, swing points
          → get_nearest_swing(): nearest_high, nearest_low
          → 6-bar trend filter: recent_uptrend? recent_downtrend?
          → CHECK 1: MR SHORT at nearest_high (if not uptrend)
          → CHECK 2: Breakout SHORT at nearest_low (if price < low, not uptrend)
          → CHECK 3: MR LONG at nearest_low (if not downtrend)
          → CHECK 4: Breakout LONG at nearest_high (if price > high, not downtrend)
          → return (signal, entry_level, level_type)
      → cooldown check (4h since last order)
      → place_order():
          → LIMIT order at swing level
          → TP = entry ± 20, SL = entry ∓ ATR-based
          → set last_signal_time
```

---

## 8. Verification

### Railway Logs
```
HYBRID APPROACH v6.3 - MR + Breakout
VERSION: v6.3 - MR + Breakout
EUR/JPY: [SIGNAL] Breakout LONG at 184.57400 (7.9pips)
```

### Running Tests
```bash
python -m pytest tests/test_v62.py -v
# Expected: 63 passed, 0 failed
```

### Compile Check
```bash
python -m py_compile live_trading_production.py
```

---

## 9. Data Sources

| Data | Timeframe | Source |
|------|-----------|--------|
| Swing points | H4 (240 min) | `calculate_swing_points(lookback=3)` |
| Trend filter | H4, last 6 bars (24h) | Price action High/Low comparison |
| ATR for SL | H1 (60 min) | `calculate_atr(period=14)` |
| Entry price | Live bid | FXCM ForexConnect |

---

## 10. Quick Reference

| Command | Purpose |
|---------|---------|
| `railway up --detach` | Deploy |
| `railway logs \| grep "v6.3"` | Verify version |
| `railway logs \| grep "SIGNAL"` | Check signals |
| `railway logs \| grep -i error` | Check errors |
| `python -m pytest tests/test_v62.py -v` | Run 63 tests |
