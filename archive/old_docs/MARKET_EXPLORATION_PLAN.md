# FXCM Market Exploration Plan

## Goal
Systematically explore FXCM markets to find legitimate trading edges.

## Phase 1: Understand FXCM Offerings

### 1.1 Available Instruments
- [ ] List all tradeable pairs
- [ ] List available timeframes (M1, M5, M15, M30, H1, H4, D1, W1)
- [ ] Check liquidity and spreads for each pair
- [ ] Identify most liquid pairs (lowest spreads)
- [ ] Check trading hours for each market

### 1.2 Market Data Available
- [ ] Price history (OHLCV)
- [ ] Volume data
- [ ] Bid/Ask spreads
- [ ] News and events
- [ ] Economic calendar

### 1.3 Trading Costs
- [ ] Spread for each pair
- [ ] Commission structure
- [ ] Overnight/swap rates
- [ ] Margin requirements
- [ ] Leverage limits

## Phase 2: Research What Works in FX

### 2.1 Academic Research
- [ ] Review academic papers on FX
- [ ] What strategies have been proven?
- [ ] What has failed in FX markets?

### 2.2 Known Profitable Strategies
- [ ] Carry trade (interest rate differential)
- [ ] Momentum (long-term trends)
- [ ] Mean reversion (short-term overreactions)
- [ ] Pairs trading (correlations)
- [ ] News/event trading
- [ ] Order flow / market microstructure

### 2.3 Market Inefficiencies
- [ ] Weekend gaps
- [ ] Session transitions (Tokyo → London → NY)
- [ ] News releases (NFP, CPI, etc.)
- [ ] Central bank interventions
- [ ] Liquidity events

## Phase 3: Data Collection & Analysis

### 3.1 Download Comprehensive Data
- [ ] All major pairs (EURUSD, GBPUSD, USDJPY, etc.)
- [ ] Multiple timeframes (M1 to W1)
- [ ] Long history (as much as FXCM provides)
- [ ] Include spreads/bid-ask

### 3.2 Market Microstructure Analysis
- [ ] Volume profiles
- [ ] Volatility patterns (by hour, day of week)
- [ ] Spread analysis (when is spread lowest?)
- [ ] Liquidity analysis (when is market most liquid?)

### 3.3 Pattern Recognition
- [ ] Trend vs range markets (identify regime)
- [ ] Support/resistance levels
- [ ] Periods of high/low volatility
- [ ] Correlations between pairs

## Phase 4: Systematic Strategy Testing

### 4.1 Strategies to Test (with solid reasons)

**Carry Trade**
- Why: Interest rate differentials provide real edge
- Test: Long high-yield, short low-yield currencies
- Requires: Interest rate data, swap rates

**Momentum (Long-term)**
- Why: FX trends persist for months
- Test: Buy strongest, sell weakest over 3-6 months
- Validation: Multiple asset classes show momentum effect

**Mean Reversion (Short-term)**
- Why: Prices overreact in short term
- Test: Fade large moves (buy dips, sell spikes)
- Timeframe: M15, M30, H1

**Pairs Trading**
- Why: Correlated pairs diverge and converge
- Test: Long one, short another when correlation breaks
- Requires: Correlation analysis

**Session Timing**
- Why: Liquidity is not constant
- Test: Trade only during high liquidity sessions
- Focus: London-NY overlap (most liquid)

**News Trading**
- Why: Events create predictable volatility
- Test: Trade around NFP, CPI, central bank decisions
- Requires: Economic calendar

### 4.2 Validation Framework

**For each strategy:**
1. Hypothesis: Why should this work?
2. Data: What data is needed?
3. Logic: Clear entry/exit rules
4. Costs: Include realistic spreads
5. Random Baseline: Compare to random entry
6. Statistics: Require p < 0.05
7. Multiple Windows: Test on 5+ periods
8. Out-of-Sample: Lock away test data

## Phase 5: Implementation

### 5.1 Paper Trading Framework
- [ ] Build automated paper trading system
- [ ] Track all trades in database
- [ ] Calculate real-time statistics
- [ ] Compare to theoretical backtest

### 5.2 Go-Live Criteria
- [ ] Strategy beats random baseline (p < 0.05)
- [ ] Positive expectancy after costs
- [ ] Tested on multiple time windows
- [ ] Paper traded for 30+ days
- [ ] Real performance matches backtest

## Execution Order

### Week 1: Market Understanding
1. List all FXCM instruments
2. Download spreads and costs data
3. Analyze liquidity by time of day
4. Document market hours

### Week 2: Research
1. Read academic papers on FX
2. List proven strategies
3. Understand why they work
4. Identify data requirements

### Week 3: Data Collection
1. Download historical data for all majors
2. Download multiple timeframes
3. Calculate spreads/volatility
4. Identify patterns

### Week 4: Start Testing
1. Test one strategy at a time
2. Use proper validation (compare to random)
3. Document all results (success and failure)
4. Only proceed if p < 0.05

## Key Principles

1. **Understand before testing** - Don't test random ideas
2. **Have a hypothesis** - Why should this work?
3. **Compare to random** - Every strategy must beat random
4. **Statistical rigor** - Require p < 0.05
5. **Document everything** - Successes and failures
6. **No hype** - Only claim what's proven
7. **Costs always** - Include all costs
8. **Skepticism first** - Assume failure until proven otherwise

## Questions to Answer

1. What are the most liquid pairs?
2. What are the lowest spread pairs?
3. When is liquidity highest (by timezone)?
4. What strategies have academic support?
5. What data does FXCM provide beyond price?
6. What are the overnight/swap costs?
7. What events create predictable volatility?
8. What correlations exist between pairs?

