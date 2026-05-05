# Live Trading System - Technical Documentation

**Version:** 2.2 (Dynamic Direction)  
**Last Updated:** April 7, 2026  
**File:** `live_trading_production.py`  
**Platform:** Railway (Python 3.7, 24/7)

---

## System Overview

A rule-based multi-instrument trading system that identifies reversal opportunities using RSI extremes, DXY alignment, and candlestick patterns. Uses weighted feature scoring (NOT machine learning) to filter signals.

**Core Edge:** RSI extremes predict reversals, but the edge only materializes when you survive the initial adverse move. The system achieves this through ATR-based scale-in entries and weighted rule-based filtering.

---

## Architecture

```
FXCM API (prices, orders) ──┐
                               ├──→ Signal Generation ──→ Weighted Score ──→ Entry
Yahoo Finance (DXY data)   ──┘                              │
                                                            ▼
                                                     Exit Management
                                                     (Scale@30/Trail@10)
```

### Signal Filtering (NOT Machine Learning)

**What it is:**
- Hand-coded IF-THEN rules based on Random Forest feature importances
- 19 weighted features contributing to score (threshold: 35/100)
- No sklearn, no model file, no training at runtime

**What it is NOT:**
- NOT a trained machine learning model
- NOT adaptive (rules are static)
- NOT using predicted probabilities

### Data Flow (Every 5 Minutes)

1. Check all 4 pairs — USD/JPY, EUR/JPY, AUD/USD, USD/CAD
2. Fetch H4 data (30 days) → Calculate RSI(14) and ATR(14)
3. Fetch DXY data (60 days, cached 1 hour) → Calculate SMA(10)
4. Signal check — RSI extreme + DXY alignment
5. If signal fires → Fetch H1 data (7 days) → Detect candlestick patterns
6. Calculate weighted score (19 features, threshold ≥ 35)
7. If score passes → Place market order with 10-pip SL
8. Manage open positions — Scale out 50% at +30 pips, trail remaining

---

## Signal Generation

### Entry Conditions (ALL must be true)

| Condition | LONG | SHORT |
|-----------|------|-------|
| RSI(14) H4 | < 30 | > 70 |
| DXY alignment | ≥ SMA(10) | ≤ SMA(10) |
| H1 candlestick pattern | Bullish pattern detected | Bearish pattern detected |
| ML score | ≥ 35 | ≥ 35 |
| Spread | Within pair-specific limit | Within pair-specific limit |
| No existing position | Yes | Yes |
| Daily trade limits | Not exceeded | Not exceeded |

### Pair Configuration

| Pair | Direction | Max Spread | Pip Mult |
|------|-----------|------------|----------|
| USD/JPY | BOTH (LONG & SHORT) | 2.5 | 0.01 |
| EUR/JPY | BOTH (LONG & SHORT) | 3.0 | 0.01 |
| AUD/USD | BOTH (LONG & SHORT) | 2.5 | 0.0001 |
| USD/CAD | BOTH (LONG & SHORT) | 2.5 | 0.0001 |

**Version 2.2 Update:** All pairs now trade BOTH directions dynamically.
- LONG when RSI < 30 + DXY above SMA
- SHORT when RSI > 70 + DXY below SMA

**Backtest Results (2 years):**
- Dynamic: 3,401 trades, 50% win rate, +1,418 pips
- Hardcoded (old): 1,558 trades, 50% win rate, +226 pips
- Improvement: +118% more trades, +527% more profit

### Candlestick Patterns

**Bullish (LONG):** hammer, bullish_engulfing, pin_bar_bull, doji_reversal, morning_star, harami_bull

**Bearish (SHORT):** inverted_hammer, bearish_engulfing, pin_bar_bear, evening_star

**Universal:** outside_bar

---

## Weighted Signal Scoring (NOT Machine Learning)

### Important Clarification

**This is NOT a machine learning model.**

The scoring system uses hand-coded IF-THEN rules based on Random Forest feature importances:
- No sklearn library
- No model file (.pkl/.joblib)
- No training at runtime
- No adaptation over time

### 19 Weighted Features

| Feature | Weight | Description |
|---------|--------|-------------|
| wick_ratio | 12.9% | Wick/body ratio (rejection strength) |
| rsi_x_vol | 7.3% | RSI × volume ratio |
| body_ratio | 6.7% | Candle body/range size |
| vol_x_pattern | 6.6% | Volume × pattern count |
| dxy_vs_sma | 6.3% | DXY distance from 10-day SMA (%) |
| atr_percentile | 6.0% | Current ATR vs historical percentile |
| h1_volume_ratio | 5.4% | H1 volume / 20-bar average |
| has_engulfing | 5.1% | Bullish or bearish engulfing |
| rsi_slope_5 | 4.6% | RSI change over 5 H4 bars |
| has_doji | 4.6% | Doji reversal detected |
| rsi_extreme | 4.1% | How far RSI is from threshold |
| atr_x_consec | 3.7% | ATR percentile × consecutive bars |
| consec_bars | 1.5% | Consecutive same-direction bars |
| has_morning/evening_star | 1.2% | Star pattern detected |
| pattern_count | 1.2% | Number of patterns detected |
| has_outside_bar | 1.0% | Outside bar detected |
| is_long | 1.8% | Direction bias (SHORT slightly better) |

### Score Calculation

```python
# Example of hand-coded IF-THEN rules:
score = 0
if wick_ratio > 3:
    score += 12.9  # Maximum weight for wick_ratio
elif wick_ratio > 2:
    score += 10
elif wick_ratio > 1:
    score += 6

# ... more IF-THEN rules for other features ...

# Threshold check:
if score >= 35:  # Hard-coded threshold
    allow_trade()
```

### Score Threshold

- **Threshold:** 35 (max achievable ~49)
- **Rationale:** Lowered from 55 after discovering max score was 48.7
- **Determination:** Based on backtesting results

---

## Position Sizing

```python
risk_amount = current_balance * 0.10  # 10% Kelly

if pair ends with 'JPY':
    pip_value_per_lot = 10.0 / current_rate
elif pair starts with 'USD':
    pip_value_per_lot = 0.10 / current_rate
else:
    pip_value_per_lot = 0.10

mini_lots = risk_amount / (SL_PIPS * pip_value_per_lot)
units = max(base_unit_size, int(mini_lots * 1000))
```

### Example (USD/JPY at 159.50, $100 balance)

| Step | Value |
|------|-------|
| Risk | $10.00 |
| Pip value | $0.0627/pip |
| Mini lots | 15.95 |
| Units | 15,950 |

---

## Exit Management

1. **Entry:** Market order with 10-pip SL attached via broker
2. **Scale out:** At +30 pips → close 50%, set trailing stop at +20 pips
3. **Trailing stop:** Updated every 5 min, moves only in favorable direction (10 pips behind)
4. **Timeout:** 20 H4 bars without TP/SL → close at market

---

## Risk Management

| Layer | Threshold | Action |
|-------|-----------|--------|
| Per-trade SL | 10 pips | Broker stops out |
| Daily loss | 20% of daily start | Stop trading for the day |
| Max daily trades | 10 total, 3 per pair | Skip remaining signals |
| Portfolio DD | 50% from peak | **HARD STOP** — system shuts down |

---

## Known Issues & Fixes

| Issue | Fix | Date |
|-------|-----|------|
| ML threshold 55 unreachable | Lowered to 35 | Apr 6 |
| No bearish patterns | Added 4 bearish patterns | Apr 6 |
| H1 window used incomplete bar | Use `df.index[-2]` | Apr 6 |
| Wick ratio only bullish | Added upper_wick calc | Apr 6 |

---

## Backtest Results

| Metric | Value |
|--------|-------|
| Data | Apr 2010 - Apr 2026, FXCM |
| Total trades | 3,245 |
| Win rate | 53.2% |
| Avg P/L | +10.17 pips |
| Walk-forward | 13/13 profitable |

### Caveats

- Backtest: zero slippage, fixed spreads
- Live: 0.5-2 pips slippage, variable spreads
- Expected live win rate: 48-52%
- If live drops below 45%, review needed

---

## Configuration

```python
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
DXY_SMA_PERIOD = 10
TP_PIPS = 30
SL_PIPS = 10
CHECK_INTERVAL = 300  # 5 min
COMPOUND_PCT = 0.10   # 10% Kelly
ML_SCORE_THRESHOLD = 35
MAX_DAILY_LOSS_PERCENT = 20
MAX_PORTFOLIO_DRAWDOWN_PERCENT = 50
```

### Environment Variables

```
FXCM_USER_ID, FXCM_PASSWORD, FXCM_URL, FXCM_CONNECTION
```

---

## Debugging

```bash
railway logs --tail 50
railway logs --tail 200 | grep "SIGNAL:"
railway logs --tail 200 | grep "Order placed"
```

| Symptom | Check |
|---------|-------|
| No signals | RSI not extreme, DXY not aligned |
| No pattern | H1 bars don't match criteria |
| Spread too wide | Current spread > pair limit |
| System stopped | Portfolio DD hit 50% |

---

## Changelog

### Version 2.2 (April 7, 2026) - Dynamic Direction Trading
**Critical update:** Switched from hardcoded directions to dynamic trading.

**What Changed:**
- **Before:** USD/JPY & EUR/JPY (LONG only), AUD/USD & USD/CAD (SHORT only)
- **After:** ALL pairs trade BOTH directions (RSI-based)

**Why:**
- Backtest showed hardcoded approach missing +1,192 pips over 2 years
- Same win rate (50%), but 118% more trading opportunities
- April 5-6 missed ~82 pips due to hardcoded restriction on USD/JPY

**Impact:**
- Expected: 2x more trades, same win rate, ~6x more profit
- No backward compatibility - dynamic is now permanent

### Version 2.1 (April 6, 2026) - Pattern Detection Fix
**Critical bug fix:** Fixed column naming in candlestick pattern detection.
- Pattern detection function was using lowercase 'open', 'high', 'low', 'close'
- FXCM returns 'BidOpen', 'BidHigh', 'BidLow', 'BidClose'
- Fix: Added column name detection to handle both cases

### Version 2.0 (April 6, 2026) - Initial Production Release
- Rule-based weighted scoring (NOT machine learning)
- RSI(14) extremes on H4 + DXY SMA(10) alignment
- Candlestick pattern detection on H1
- ATR scale-in entries (3 tranches)
- Scale-out exits (50% at TP, trail remaining)
- 10% Kelly position sizing

---

*Version 2.2 — April 7, 2026*
