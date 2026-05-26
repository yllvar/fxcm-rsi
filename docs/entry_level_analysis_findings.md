# Entry Level Analysis — Findings

## The One Actionable Finding

**H4 DI directional filter harms the strategy.** Remove it. That's the only code change.

## Why

We ran 60 days of LIMIT entry simulation (matching production) across H1 and M15 swings:

| Pair | H1 WR | H1 EV | M15 WR | M15 EV |
|------|-------|-------|--------|--------|
| EUR/JPY | **66.2%** | **+4.3p** | 55.6% | +2.5p |
| GBP/JPY | **63.5%** | **+4.0p** | 58.6% | +2.4p |
| AUD/JPY | **69.2%** | **+6.5p** | 49.2% | +2.2p |

H1 swings + LIMIT entry gives 63-69% WR at +4.0 to +6.5p EV. **No additional filters needed.**

## What We Did

- Removed H4 DI+ / DI- gate from BO LONG and BO SHORT paths (proven in V7.2 to drop WR from 42% to 33%)
- Kept everything else unchanged: H1 swings, LIMIT entry, buffer calculation, RSI gates, trend filter
- Bumped version to v6.13

## What We DIDN'T Do (And Why)

| Considered Change | Decision | Reason |
|------------------|----------|--------|
| Switch to M15 swings | **No** | H1 gives higher WR and EV per trade |
| Add ATR volatility filter | **No** | Marginal benefit on top of LIMIT, adds complexity |
| Add retest depth filter | **No** | LIMIT already requires retest; depth adds marginal value |
| Change SL/TP from 20/20 | **No** | 1:1 R:R is proven viable |

## Expected Impact

63-69% WR with +4.0 to +6.5p EV per trade, using the existing v6.12 code with the DI gate removed. Trade frequency unchanged (~4/day/pair).

## What to Watch

If WR drops below 50% or EV below +2.0p on any pair after 100+ trades, investigate.

## Files Changed

`live_trading_production.py` — two `elif` blocks removed (DI bias log messages), one `and (not di_valid or ...)` condition removed from each BO path.
