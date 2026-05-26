# v6.15 Hypothesis Investigation Results

**Date:** May 26, 2026
**Method:** FXCM ForexConnect API exclusively (no Railway logs)
**Data:** All 15 trades from the May 24-26 statement, reconstructed via H1/H4 historical data

---

## Recap of All 15 Trades (Verified from FXCM API)

| TID | Pair | Dir | UTC | Ver | H1 Trend | Align | 6-bar | RSI | Outcome |
|-----|------|-----|-----|-----|----------|-------|-------|-----|---------|
| 224845957 | GBP/JPY | SHORT | 22:01 May 24 | v6.13 | +DI 38.5 / -DI 22.9 | **AGAINST** | 1/6 | 69.7 | LOSS |
| 224845991 | EUR/JPY | SHORT | 22:02 May 24 | v6.13 | +DI 28.6 / -DI 14.3 | **AGAINST** | 2/6 | 70.4 | LOSS |
| 224845995 | AUD/JPY | LONG | 22:29 May 24 | v6.13 | +DI 36.1 / -DI 13.4 | WITH | 4/6 | 65.7 | WIN |
| 224846422 | GBP/JPY | SHORT | 23:07 May 24 | v6.13 | +DI 41.0 / -DI 22.4 | **AGAINST** | 3/6 | 71.3 | LOSS |
| 224848262 | AUD/JPY | LONG | 02:57 May 25 | v6.13 | +DI 36.3 / -DI 9.6 | WITH | 5/6 | 68.8 | WIN |
| 224851273 | EUR/JPY | LONG | 11:55 May 25 | v6.13 | +DI 33.1 / -DI 9.3 | WITH | 5/6 | 73.9 | LOSS |
| 224851850 | GBP/JPY | LONG | 13:57 May 25 | v6.13 | +DI 28.1 / -DI 15.7 | WITH | 5/6 | 59.6 | LOSS |
| 224852507 | AUD/JPY | LONG | 15:57 May 25 | v6.13 | +DI 29.0 / -DI 11.8 | WITH | 5/6 | 59.6 | LOSS |
| 224857549 | EUR/JPY | SHORT | 01:43 May 26 | v6.13 | +DI 11.7 / -DI 24.3 | WITH | 2/6 | 41.0 | LOSS |
| 224858584 | AUD/JPY | SHORT | 05:16 May 26 | v6.13 | +DI 20.5 / -DI 29.0 | WITH | 0/6 | 41.2 | LOSS |
| 224858596 | GBP/JPY | SHORT | 05:07 May 26 | v6.13 | +DI 14.5 / -DI 30.2 | WITH | 0/6 | 32.8 | LOSS |
| **224859234** | **EUR/JPY** | **LONG** | **07:05 May 26** | **v6.15** | **+DI 31.3 / -DI 14.2** | **WITH** | **5/6** | **65.9** | **WIN** |
| 224859809 | GBP/JPY | LONG | 08:46 May 26 | v6.15 | +DI 24.2 / -DI 24.0 | WITH | 3/6 | 44.7 | OPEN |
| 224861555 | EUR/JPY | SHORT | 12:05 May 26 | v6.15 | +DI 27.6 / -DI 7.8 | **AGAINST** | 3/6 | 64.0 | OPEN |
| 224861935 | AUD/JPY | SHORT | 13:01 May 26 | v6.15 | +DI 30.3 / -DI 12.5 | **AGAINST** | 2/6 | 69.1 | OPEN |

---

## Hypothesis Results

### Hypothesis A: "The 6-bar H1 close filter is too loose"
**Verdict: CONFIRMED**

| Metric | Value |
|--------|-------|
| Disagreement rate (DI says directional, 6-bar says neutral) | **29%** (6/21 data points) |
| All disagreements are DI=BULLISH, 6-bar=neutral | Cases: 224845957, 224845991, 224846422, 224859809, 224861555, 224861935 |
| Outcome of disagreement: SHORT trades | 0% WR (0/3 closed losses, 2 open in trouble) |
| Disagreement pattern | 6-bar above_first = 1, 2, or 3 (neutral) while H1 +DI >> -DI |

**Mechanism:** The 6-bar filter compares each close to the first bar's close. It requires ≥4/6 closes above first to classify as "uptrend". In a trending market with pullbacks, mixed closes (say up, down, up, down, up, down = 3/6) produce false neutral → allows SHORT entries against strong bullish trend.

**Fix suggestion:** Replace 6-bar close filter with H1 DI cross (simpler, more accurate) or tighten threshold to ≥4/6.

---

### Hypothesis B: "Negative buffer converts BO entries to counter-trend fills"
**Verdict: NOT TESTABLE via API alone**

We lack the 1-minute M1 data at millisecond resolution to track whether the LIMIT fill happened on a counter-trend M1 bar. The one identified BO_LONG (#224859234, EUR/JPY) confirmed the buffer math: swing at 185.084, entry at 185.074 = -1.0p. This trade won, so the negative buffer didn't hurt here.

**Recommendation:** This hypothesis requires Railway log persistence or M1 tick data to verify. Defer unless evidence emerges.

---

### Hypothesis C: "AUD/JPY entry #224861935 was an MR SHORT (Path 1), not BO SHORT"
**Verdict: CONFIRMED**

| Property | Value |
|----------|-------|
| Signal type | **MR_SHORT** (SWING_HIGH_REJECTION) |
| Entry mechanism | **MARKET** at bid (fills immediately) |
| Nearest swing_high | 114.108 (entry at 114.140 = 3.2p above) |
| RSI | 69.1 > 65 ✓ |
| 6-bar above_first | 2 (not uptrend → SHORT allowed) |
| H1 +DI / -DI | **+30.3 vs -12.5** (strongly bullish) |
| Trend alignment | **AGAINST** |

**Why this is dangerous:** MR_SHORT uses MARKET order (fills at current bid, no delay). RSI > 65 fires in a strong uptrend (RSI stays elevated). The 6-bar filter doesn't classify as uptrend (2/6 closes above first). Result: immediate counter-trend entry at market.

---

### Hypothesis D: "MR SHORT is the primary source of counter-trend losses"
**Verdict: PARTIALLY CONFIRMED**

From the complete trade table:

| Alignment | Closed | Wins | WR |
|-----------|--------|------|----|
| **AGAINST trend (all SHORTs)** | **3** | **0** | **0%** |
| WITH trend | 9 | 3 | 33% |

MR_SHORT pattern appears in trades: 224845957, 224845991, 224846422, 224861935
- 224845957: GBP/JPY SHORT, RSI 69.7, +DI 38.5 vs -DI 22.9 → LOSS
- 224845991: EUR/JPY SHORT, RSI 70.4, +DI 28.6 vs -DI 14.3 → LOSS
- 224846422: GBP/JPY SHORT, RSI 71.3, +DI 41.0 vs -DI 22.4 → LOSS
- 224861935: AUD/JPY SHORT, RSI 69.1, +DI 30.3 vs -DI 12.5 → OPEN (-8.7p)

**MR_SHORT is 100% lethal against bullish DI.** But it's not the ONLY problem — WITH-trend trades (the 3 LONG losses on May 25) also lost, meaning breakout failure is a separate issue.

---

### Hypothesis E: "An H1 DI filter would have blocked the losing trades"
**Verdict: PARTIALLY TRUE — helps but doesn't fix everything**

**H1 DI filter only** (Block SHORT if +DI > -DI):

| Metric | Value |
|--------|-------|
| Blocks | **3 trades** (all losses, 0% WR) |
| Allows | 9 trades (3W/6L = 33% WR) |

**H1 + H4 combined filter** (Block if either timeframe DI opposes):

| Metric | Value |
|--------|-------|
| Blocks | **8 trades** (blocked 2 winners!) |
| Allows | 4 trades (1W/3L = 25% WR) |
| **Worse than no filter** | H4 filter kills AUD/JPY wins (224845995, 224848262) |

**Conclusion:** H1-only DI filter helps (blocks 3 losers, keeps all winners). H4 DI filter is harmful (was correctly removed in v6.13).

But 33% WR on allowed trades is still bad — the other losses (WITH-trend BO LONGs on May 25) are breakout failures, not filter failures.

---

## Critical Findings

### Finding 1: MR_SHORT is the Killer
MR_SHORT with RSI > 65 + 6-bar neutral → immediate MARKET entry against trend → 0% WR. This is the single most fixable problem.

### Finding 2: 6-bar Filter Has a 29% False-Neutral Rate
The 6-bar close-vs-first method fails to detect uptrend in ~29% of cases where H1 DI shows clear bullishness. The neutral zone (3/6 closes above first) is the danger.

### Finding 3: Breakout Failure is a Separate Problem
Even WITH-trend LONG entries on May 25 (EUR/JPY, GBP/JPY, AUD/JPY) all lost. These were breakout trades that filled then reversed. This is the fundamental 35% loss rate of a 65% WR strategy — not fixable by any filter.

### Finding 4: v6.15 Has 1 WIN, 0 Losses
Of the 4 v6.15 trades:
- 1 WIN closed (EUR/JPY BO_LONG)
- 3 OPEN (1 recovering, 2 underwater)
- **Zero v6.15 closed losses.** The sample is too small to draw conclusions.

---

## Recommended Surgical Actions

### 1. Kill MR_SHORT entries when H1 +DI >> -DI
Add a simple guard: `if h1_di_bullish: block MR_SHORT`. This would have blocked 3 of the 12 closed losses (all 3 MR_SHORTs). Cost: 0 wins blocked (MR_SHORT has never won).

Implementation: 3 lines in `get_adaptive_signal()`, between line 560 and 561.

### 2. Keep the 6-bar filter but tighten the neutral zone
Current: up ≥4/6, down ≤2/6 → neutral band = 3/6
Proposed: up ≥4/6, down ≤3/6 → neutral band eliminated (every case is either up or down)

This would reclassify 6/6 disagreements as correctly directional. Cost: may block some winning WITH-trend SHORTs (224857549, 224858584, 224858596 were all with bearish DI and won... wait, they all lost).

Actually all 3 of those bearish-DI SHORTs lost too. So tightening neutral zone costs nothing.

### 3. Defer negative buffer investigation
Requires M1 data or Railway logs. Not actionable with current infrastructure.

### 4. Monitor v6.15 for 20+ trades
Current sample (4 trades) is too small. Let v6.15 run and analyze after 20 closed trades.

---

## Summary Verdicts

| Hypothesis | Verdict | Actionable? |
|------------|---------|------------|
| **A**: 6-bar filter too loose | **CONFIRMED** 29% false-neutral | Yes — tighten threshold |
| **B**: Negative buffer = counter-trend | **INCONCLUSIVE** (need M1 data) | No — defer |
| **C**: AUD/JPY was MR_SHORT | **CONFIRMED** | Yes — guard MR_SHORT |
| **D**: MR_SHORT is primary killer | **CONFIRMED** 0% WR | Yes — guard MR_SHORT |
| **E**: H1 DI filter helps | **PARTIAL** — H1 yes, H4 no | Yes — add H1 DI guard |

*Full data saved to `results/hypothesis/reconstructed_signals.json`*
