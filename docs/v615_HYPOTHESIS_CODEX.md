# v6.15 Hypothesis Codex

**Purpose:** Map what the code actually does, identify gaps between our mental model and runtime reality, and guide surgical investigation.

**State:** v6.15 deployed May 26 06:44 UTC. 0 closed losses, 3 still open (2 against H1 trend).

---

## 1. Signal Architecture (Code Reality vs Mental Model)

### What We Thought
"v6.13 removed the H4 DI filter, so there's no trend protection anymore."

### What the Code Actually Does
There are **2 trend-filtering mechanisms**, not 1:

| Filter | Active? | Scope | Mechanism |
|--------|---------|-------|-----------|
| **H4 DI crossover** | ❌ Dead code | Was meant for BO signals | Variable `h4_di_bullish` computed (line 412) but **never referenced** in any signal path (lines 560-618). It's dead. |
| **6-bar H1 close trend** | ✅ Active | Blocks SHORT in uptrend, LONG in downtrend | 6 H1 bars: if ≥4 closes above first → `recent_uptrend`, blocks SHORT. If ≤2 closes above first → `recent_downtrend`, blocks LONG. |

### Critical Gap
The H1 trend filter (lines 541-556) uses **close-vs-first-bar** logic which is DIFFERENT from DI-based trend detection. A market can have +DI=30 vs -DI=10 (clearly bullish) but the 6-bar filter may NOT classify it as "uptrend" if price action didn't consistently close above the first bar.

**This is hypothesis #1** — the 6-bar filter may be too loose, allowing counter-trend SHORT signals even when H1 DI shows strong bullish bias.

---

## 2. All 4 Signal Paths (Priority Order)

### Path 1: MR SHORT (SWING_HIGH_REJECTION)
| Property | Value |
|----------|-------|
| Direction | SHORT |
| Swing reference | nearest_swing('high') |
| Price condition | Current price within 35p of swing_high |
| RSI gate | > 65 |
| Trend gate | NOT recent_uptrend |
| Entry type | **MARKET** at bid |
| Entry level | N/A (fills at current bid) |

### Path 2: BO SHORT (SWING_LOW_BREAK)
| Property | Value |
|----------|-------|
| Direction | SHORT |
| Swing reference | nearest_swing('low') |
| Price condition | Price below swing_low, distance ≥ breakout_conf (1.5p EUR/GBP, 5.0p AUD) AND ≤ 35p |
| RSI gate | < 60 |
| Trend gate | NOT recent_uptrend |
| Entry type | **LIMIT** at swing_low - buffer |
| Entry price | SHORT = swing_low - buffer_pips |

### Path 3: MR LONG (SWING_LOW_BOUNCE)
| Property | Value |
|----------|-------|
| Direction | LONG |
| Swing reference | nearest_swing('low') |
| Price condition | Current price within 35p of swing_low |
| RSI gate | < 35 |
| Trend gate | NOT recent_downtrend |
| Entry type | **MARKET** at ask |
| Entry level | N/A (fills at current ask) |

### Path 4: BO LONG (SWING_HIGH_BREAK)
| Property | Value |
|----------|-------|
| Direction | LONG |
| Swing reference | nearest_swing('high') |
| Price condition | Price above swing_high, distance ≥ breakout_conf (1.5p EUR/GBP, 5.0p AUD) AND ≤ 35p |
| RSI gate | > 40 |
| Trend gate | NOT recent_downtrend |
| Entry type | **LIMIT** at swing_high + buffer |
| Entry price | LONG = swing_high + buffer_pips |

### Priority Enforcement (lines 560-618)
- Paths are checked **in order** (1→2→3→4)
- Each path can OVERRIDE a previous signal if `is_better` (distance < best_dist)
- **Net effect**: Market-reversal (MR) paths 1 & 3 can override breakout (BO) paths 2 & 4 if they're closer to the swing level

---

## 3. LIMIT Entry Price Calculation (Lines 717-730)

### Formula
```python
buffer = config_buffer * pip_mult           # e.g. -1.0 * 0.01 = -0.01
if direction == 'LONG':
    entry_price = entry_level + buffer      # swing_high + (-0.01) = swing_high - 1p
else:
    entry_price = entry_level - buffer      # swing_low - (-0.01) = swing_low + 1p
```

### Per-Pair Behavior

| Pair | buffer_pips | LONG entry | SHORT entry | Fill incentive |
|------|-------------|------------|-------------|----------------|
| EUR/JPY | -1.0 | swing_high - 1p (inside) | swing_low + 1p (inside) | Aggressive — enters inside the range |
| GBP/JPY | -1.0 | swing_high - 1p (inside) | swing_low + 1p (inside) | Aggressive — enters inside the range |
| AUD/JPY | +3.0 | swing_high + 3p (outside) | swing_low - 3p (outside) | Conservative — requires further breakout |

**Critical insight**: For EUR/JPY and GBP/JPY, the buffer is **negative**, which places the LIMIT entry INSIDE the swing range. Price must PULL BACK to fill. This means:
- BO LONG fills when price recedes from breakout → fills during the pullback
- BO SHORT fills when price bounces from breakdown → fills during the bounce

### What This Means for Trend Alignment
A negative-buffer BO entry ($buffer_pips < 0$) essentially **converts a breakout entry into a fade-the-breakout entry**:
- BO LONG (-1p): Entry at swing_high - 1p = entry below the breakout level. This is actually a SHORT position at the limit price (buying below swing_high).
- BO SHORT (-1p): Entry at swing_low + 1p = entry above the breakdown level. This is actually a LONG position at the limit price (selling above swing_low).

**This is hypothesis #2** — a negative buffer turns BO signals into counter-trend entries. The LIMIT is below swing_high (LONG) or above swing_low (SHORT), meaning the fill only happens when the market reverses against the initial breakout. This inherently selects for entries against the immediate momentum.

---

## 4. Trend Filter Gap Analysis

### 6-bar H1 Trend Filter (line 541-556)
```python
closes = df_signal.tail(trend_bar_count)['Close'].values
first_close = closes[0]
above_first = sum(1 for c in closes[1:] if c > first_close)
recent_uptrend = above_first >= 4      # ≥4/6 closes above first = uptrend → blocks SHORT
recent_downtrend = above_first <= 2    # ≤2/6 closes above first = downtrend → blocks LONG
```

### Mathematical Behavior
- If 3 of 6 closes are above first_close → both `recent_uptrend=False` AND `recent_downtrend=False` → **BOTH directions allowed**
- This creates a neutral band where counter-trend signals can fire

### Comparison with DI-Based Trend
The DI trend (from H4, lines 407-414) is unrelated to the 6-bar H1 filter:
- DI trend looks at directional movement over 14 periods
- 6-bar H1 filter looks at closing price position over 6 bars
- They can disagree: strong DI+ (trended up 14+ bars) can coexist with 3/6 closes above first (neutral)

### Concrete Failure Mode
A market in a strong DI+ uptrend (H1 +DI=30, -DI=10) that had mixed closes (say closes: up, down, down, up, down, up = 3/6 above first) would:
1. Pass the 6-bar filter (not classified as uptrend)
2. Allow SHORT signals (both MR and BO paths)
3. Enter counter-trend → likely SL

**This is what we observe in the AUD/JPY SHORT #224861935** — H1 +DI=29.4 vs -DI=12.7 (strongly bullish) but the 6-bar filter allowed the SHORT.

---

## 5. Observable Facts from Open Trades

### AUD/JPY SHORT #224861935 (Entry: 114.140, UTC: 13:01)
| Fact | Value | Source |
|------|-------|--------|
| Signal type | Unknown (MR or BO?) | Need to check signal logs |
| Swing low | 113.963 (or different) | H1 data, our detection |
| Entry vs swing | +17.7p above swing_low | Calculation |
| H1 DI at entry | +DI=29.4 vs -DI=12.7 (BULLISH) | FXCM API |
| 6-bar trend at entry | NOT uptrend (else SHORT blocked) | Inference — need exact H1 bars |
| Entry vs H1 trend | **AGAINST** | FXCM API |
| Current status | -8.7p, heading toward SL | FXCM API |

### EUR/JPY SHORT #224861555 (Entry: 185.225, UTC: 12:05)
| Fact | Value | Source |
|------|-------|--------|
| H4 DI at entry | +DI 28.5 vs -DI 11.7 (BULLISH) | FXCM API |
| H1 DI at entry | +DI 27.6 vs -DI 7.8 (BULLISH) | FXCM API |
| 6-bar trend at entry | NOT uptrend (else SHORT blocked) | Inference |
| Entry vs H1 + H4 trend | **AGAINST** | FXCM API |
| Current status | +2.1p, recovering | FXCM API |

### GBP/JPY LONG #224859809 (Entry: 214.526, UTC: 08:46)
| Fact | Value | Source |
|------|-------|--------|
| H4 DI at entry | +DI 36.0 vs -DI 9.7 (BULLISH) | FXCM API |
| H1 DI at entry | +DI 24.2 vs -DI 24.0 (barely BULLISH) | FXCM API |
| 6-bar trend at entry | NOT downtrend (else LONG blocked) | Inference |
| Entry vs H1+H4 trend | **WITH** | FXCM API |
| Swing high | 214.536 | H1 data, our detection |
| Entry vs swing | -1.0p (matches GBP/JPY buffer_pips) | ✓ |
| H1 trend since entry | Flipped to bearish (+DI 15.9 vs -DI 18.6) | FXCM API |
| Current status | -9.3p | FXCM API |

---

## 6. Specific Testable Hypotheses

### Hypothesis A: "The 6-bar H1 close filter is too loose"
**Claim:** For all 3 JPY pairs, there exist states where H1 DI is strongly directional (+DI >> -DI) but the 6-bar trend filter classifies as "neutral" (3/6), allowing counter-trend signals.

**Test:** For each pair, sample 100 random H1 bar sets from May 2026. For each, compute:
- DI trend direction (from 14-bar H1 DI)
- 6-bar close trend classification
- Count disagreement rate → if >20%, the filter is too loose.

**Expected:** Disagreement rate is substantial, especially around swing points where price oscillates.

### Hypothesis B: "Negative buffer converts BO entries to counter-trend fills"
**Claim:** For EUR/JPY and GBP/JPY (buffer=-1.0p), BO LONG fills at swing_high - 1p (below the breakout level), which means the fill only happens when the market pulls back — selecting for entries against the immediate momentum.

**Test:** Simulate 60 days of BO signals with buffer=-1.0. Record the direction of the M1 bar preceding each fill. If >60% of fills occur on counter-trend M1 bars, the buffer is selecting counter-trend.

**Expected:** Negative buffer fills predominantly on counter-trend M1 bars.

### Hypothesis C: "AUD/JPY entry #224861935 was a MR SHORT (Path 1), not a BO SHORT (Path 2)"
**Claim:** The AUD/JPY SHORT at 114.140 was a mean-reversion signal at a swing high (Path 1), not a breakdown signal (Path 2). This matters because MR SHORT uses MARKET (fills immediately at bid), not LIMIT.

**Test:** Read Railway logs for 13:01 UTC May 26. Identify the `level_type` logged for this signal. If `SWING_HIGH_REJECTION`, it was MR SHORT. If `SWING_LOW_BREAK`, it was BO SHORT.

**Expected:** If it was BO SHORT with buffer=+3.0, the entry should be at swing_low - 0.03. But entry is 114.140, which is far above a plausible swing_low. This suggests it was MR SHORT (MARKET fill at current bid).

### Hypothesis D: "MR SHORT is the primary source of counter-trend losses"
**Claim:** Path 1 (MR SHORT at swing_high) is the most dangerous because:
1. It uses MARKET order (fills immediately, no pullback filter)
2. RSI > 65 can happen in a strong uptrend (RSI stays > 65 for extended periods)
3. The only trend protection is the 6-bar H1 filter (which may be too loose)

**Test:** From closed trades, for each SHORT signal, identify if it was MR or BO. Compare WR of MR SHORT vs BO SHORT. If MR SHORT has significantly lower WR (<50%), this path is the problem.

**Expected:** MR SHORT WR is significantly below the strategy average.

### Hypothesis E: "The H1 DI filter (rejected) would have blocked the losing trades"
**Claim:** The H4 DI filter removed in v6.13 was tested on breakout-only signals (MAY 2026 backtest). A separate H1 DI filter (not the H4 one, not the 6-bar close one) would have blocked the AUD/JPY and EUR/JPY SHORT entries.

**Test:** Replay the 3 open trades with an H1 DI filter: "if H1 +DI > -DI, block SHORT; if H1 -DI > +DI, block LONG". Check if it blocks the AUD/JPY and EUR/JPY SHORT entries.

**Expected:** Blocks both AUD/JPY SHORT and EUR/JPY SHORT at entry time. Blocks GBP/JPY LONG? No — H1 DI at entry was barely bullish (+DI 24.2 vs -DI 24.0), and 24.2 > 24.0 means bullish, so it would NOT block the LONG.

---

## 7. Investigation Design Principles

### What NOT to Do
- Don't run another 60-day full backtest right now
- Don't change any code
- Don't speculate about market conditions

### What to Do
1. **Read Railway logs** first — identify signal types of ALL 14 trades with their `level_type` field
2. **Reconstruct 6-bar H1 close values** for each trade entry — extract exact H1 closes
3. **Classify each trade** by signal path (MR_SHORT, BO_SHORT, MR_LONG, BO_LONG)
4. **Verify buffer calculation** for each LIMIT entry — does entry_price match swing_level +/- buffer?
5. **Check DI-H1 disagreement** — for each trade, compute DI-based trend at entry and compare with 6-bar filter classification

### Output: Decision Matrix
After investigation, this should answer:
| Question | Answers |
|----------|---------|
| Is the 6-bar H1 filter causing false negatives? | Yes/No + % disagreement rate |
| Is the negative buffer causing counter-trend fills? | Yes/No + % fills with adverse momentum |
| Are MR SHORTs the main source of WR drag? | Yes/No + MR vs BO WR comparison |
| Would H1 DI filter help? | Yes/No + hypothetical WR improvement |

---

## 8. Code Anatomy (Quick Reference)

### File: `live_trading_production.py`

| Lines | Component | Notes |
|-------|-----------|-------|
| 43-62 | PAIRS_CONFIG | All per-pair params including buffer_pips |
| 67 | VERSION | "6.15" |
| 297-323 | `calculate_swing_points()` | Swing detection: bar_i's high > neighbors → swing_high |
| 325-340 | `get_recent_swing()` | Chronologically last swing |
| 342-362 | `get_nearest_swing()` | Spatially closest swing to current price (used in signals) |
| 379-626 | `get_adaptive_signal()` | Full signal detection with 4 paths |
| 407-414 | `h4_di_bullish` computation | **Dead code** — computed but never referenced |
| 443-457 | DI validity checks | NaN/zero guard — kills signal if DI is invalid |
| 517-523 | ADX regime | Logging only |
| 541-556 | 6-bar H1 trend filter | The ONLY active trend filter |
| 560-618 | 4 signal paths | Priority-ordered with is_better override |
| 713-730 | Entry buffer calculation | LIMIT for BO, MARKET for MR |
| 893-900 | Correlation filter | 1 trade per cycle |
| 956-961 | Bar dedup | 1 signal per H1 bar per pair |
| 1254-1399 | Main loop | Every 10s: check → manage → sleep |

### Constants
| Name | Value | Line |
|------|-------|------|
| `CHECK_INTERVAL` | 10 (seconds) | 74 |
| `COOLDOWN_MINUTES` | 30 | 73 |
| `MEAN_REVERSION_THRESHOLD` | 35 (pips) | 76 |
| `BREAKOUT_CONFIRMATION_PIPS` | 3.0 (pips) | 79 — note: **overridden** by per-pair breakout_conf_pips |
| `MAX_OPEN_POSITIONS` | 3 | 88 |
| `MIN_SL_PIPS` | 25 | 80 |
| `ADX_STRONG_TREND` | 40 | 77 |
| `ADX_RANGE` | 25 | 78 |
| `SIGNAL_TIMEFRAME` | 'H1' | 68 |
| `SIGNAL_DAYS` | 10 (days of H1 data for signal calc) | 69 |
| `RSI_PERIOD` | 14 | 70 |
| `ATR_PERIOD` | 14 | 71 |

---

*Created: May 26, 2026. Based on line-by-line code analysis of live_trading_production.py v6.15.*
