# Future Plans - FXCM Prime Brokerage Pivot

**Last Updated:** April 9, 2026  
**Status:** Waiting for Prime Brokerage Approval

---

## Current Situation

### Limitation
- **Cannot apply for FXCM Prime Brokerage yet**
- Using existing demo account via ForexConnect API
- Platform: Railway (24/7 deployment)

### Current Live Strategy (Version 2.3)

| Component | Details |
|-----------|---------|
| **Strategy** | RSI reversal (25/75 thresholds) |
| **Timeframe** | H4 entry, D1 trend filter |
| **Pairs** | EUR/JPY, GBP/JPY, AUD/JPY, NZD/USD, USD/CHF |
| **Win Rate** | 47.4% (backtest over 16 years) |
| **Avg Pips/Trade** | +8.95 |
| **TP/SL** | 30/10 pips (3:1 ratio) |
| **Position Sizing** | 10% Kelly |
| **Status** | ✅ Live on Railway |

---

## What Prime Brokerage Enables

### 1. Spread Improvements

| Aspect | Current (Retail) | Prime Brokerage |
|--------|------------------|-----------------|
| **EUR/USD Spread** | 1.5-2.0 pips | 0.0-0.5 pips |
| **GBP/USD Spread** | 1.8-2.5 pips | 0.3-0.8 pips |
| **JPY Pairs** | 2.0-3.0 pips | 0.5-1.0 pips |
| **Exotics** | 5-10 pips | 2-4 pips |

**Impact:** Saving 1-2 pips per trade = +10-20% improvement in net pips

### 2. Execution Quality

| Aspect | Current | Prime Brokerage |
|--------|---------|-----------------|
| **Latency** | 50-100ms | 10-20ms |
| **Slippage** | Occasional | Minimal |
| **Fill Rate** | ~95% | ~99% |
| **API Limits** | Throttled | Higher limits |

### 3. Available Instruments

| Aspect | Current | Prime Brokerage |
|--------|---------|-----------------|
| **Major Pairs** | 5 | 20+ |
| **Minors** | Limited | Full access |
| **Exotics** | Few | 50+ |
| **Metals** | Gold only | All precious metals |
| **Crypto** | None | Crypto pairs |

### 4. Leverage & Capital

| Aspect | Current | Prime Brokerage |
|--------|---------|-----------------|
| **Max Leverage** | 30:1 | 100:1+ |
| **Minimum Trade** | 0.01 lots | 0.001 lots |
| **Account Types** | Standard only | ECN, STP, DMA |

---

## Pivot Plan (When Prime Brokerage Available)

### Phase 1: Migration (Week 1-2)
1. Migrate from ForexConnect to direct FIX API
2. Update authentication (API keys vs session tokens)
3. Replicate current strategy on new infrastructure
4. Test with demo account first

### Phase 2: Optimization (Week 3-4)
1. Implement tighter spreads into backtesting
2. Test SL=5 pips (previously too tight with retail spreads)
3. Expand to additional pairs (currently restricted)
4. Optimize position sizing for lower spread environment

### Phase 3: Scaling (Month 2+)
1. Increase position sizes (lower spread = better risk/reward)
2. Add more pairs to diversification
3. Consider semi-autonomous execution
4. Monitor execution quality metrics

---

## Strategy Adaptations for Prime Brokerage

### Expected Improvements

| Metric | Current | Projected Prime |
|--------|---------|-----------------|
| **Win Rate** | 47.4% | 48-50% |
| **Avg Pips** | +8.95 | +10-12 |
| **Trades/Month** | 15-50 | 20-70 |
| **Total Monthly Pips** | 30-100 | 50-150 |

### Parameter Changes to Test

| Parameter | Current | Prime Test |
|-----------|---------|------------|
| SL | 10 pips | 5-8 pips |
| TP | 30 pips | 20-25 pips |
| RSI | 25/75 | 20/80 |
| Kelly % | 10% | 15-20% |

### Rationale
- Tighter spreads allow tighter stops
- Better fill quality means fewer slippage losses
- Lower transaction costs = better risk/reward ratios

---

## Documentation Reference

| Document | Purpose |
|----------|---------|
| `CURRENT_STATUS.md` | Current live strategy details |
| `CHANGELOG.md` | Version history |
| `STRATEGY_DOCUMENTATION.md` | Complete strategy docs |
| `live_trading_production.py` | Production code |

---

## Next Steps

1. **Monitor:** Check Railway logs for signals
2. **Document:** Maintain current strategy performance
3. **Research:** Continue FXCM Prime Brokerage requirements
4. **Ready:** Prepare migration plan when approval received

---

**Note:** Current strategy is profitable and running. Prime Brokerage is an enhancement, not a requirement. The current RSI reversal strategy works with retail spreads and will continue to perform. Prime Brokerage provides additional capacity and efficiency.

---

*Last Updated: April 9, 2026*