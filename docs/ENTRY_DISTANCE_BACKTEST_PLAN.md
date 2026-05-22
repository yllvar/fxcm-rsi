# Entry Distance Backtest Plan

## Problem
Current `MEAN_REVERSION_THRESHOLD = 35.0` is inherited from v5.10 without any data-driven validation against H1 JPY-pair strategy. Two observable issues:

1. **BO LIMIT orders** (at swing level) — when swing is 25-35 pips from current price, the LIMIT often never fills because price doesn't reach the level within the H1 bar. Order sits pending → `_cancel_stale_limit` cancels it → wasted signal cycle.

2. **MR MARKET orders** (at current price) — when price is very close to swing (< 5 pips past P1 filter), the entry opens at the extreme of the move and frequently hits TP. But when it's far from swing (~15-25 pips), the SL-protected loser zone.

## Key Questions
- What is the optimal distance threshold? 15? 20? 25? 35?
- Should BO (LIMIT) and MR (MARKET) have different thresholds?
- Where does the P1 filter (< 2 pips) sit on the win-rate curve?
- What is the trade-off: wider threshold = more signals but lower fill rate vs narrower = fewer signals but higher fill rate?

## Scope
- All 3 JPY pairs: EUR/JPY, GBP/JPY, AUD/JPY
- H1 data (SIGNAL_TIMEFRAME), 90 days
- Signal logic: exact v6.9.1 `get_adaptive_signal()` model
- 4 signal paths: MR SHORT, BO SHORT, MR LONG, BO LONG

## Entry Model
| Signal Type | Entry | Fill Condition |
|-------------|-------|----------------|
| MR SHORT (swing_high rejection) | MARKET at bid | Immediate — always fills |
| MR LONG (swing_low bounce) | MARKET at ask | Immediate — always fills |
| BO SHORT (below swing_low) | LIMIT at swing_low | Fills only if ASK ≤ swing_low within N forward bars (LIMIT validity window) |
| BO LONG (above swing_high) | LIMIT at swing_high | Fills only if BID ≥ swing_high within N forward bars |

## Distance Buckets
| Bucket | Label | Current Action |
|--------|-------|----------------|
| 0-2 pips | Danger zone | P1: BLOCKED |
| 2-5 pips | Very close | Allowed |
| 5-10 pips | Close | Allowed |
| 10-15 pips | Moderate | Allowed |
| 15-20 pips | Medium-far | Allowed |
| 20-25 pips | Far | Allowed |
| 25-30 pips | Very far | Allowed (approaching limit) |
| 30-35 pips | Threshold edge | Allowed (at limit) |

## Metrics (per bucket)
| Metric | Why |
|--------|-----|
| Signal count | How many signals fire at this distance |
| Fill rate | Of BO signals, what % does the LIMIT actually fill? |
| Win rate | Of filled trades, what % hit TP vs SL? |
| Avg pips | Average profit/loss per filled trade |
| Total pips | Sum of all pips in bucket |
| Signal efficiency | (Signal count × Fill rate × Win rate) / total |
| MR/BO split | Separate metrics for each path type |

## Implementation
New standalone script: `archive/backtest_entry_distance_v69.py`
Runs with: `python archive/backtest_entry_distance_v69.py --pairs EUR/JPY,GBP/JPY,AUD/JPY --days 90`
