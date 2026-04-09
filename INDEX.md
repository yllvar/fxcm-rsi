# Live Trading Documentation Index

## Quick Start

1. **Run Tests**: `python -m pytest tests/test_live_trading.py -v`
2. **Verify Live**: `python tests/verify_live_trading.py`
3. **Check Railway**: `railway logs --tail`

## Documentation Files

### Core Documentation

| File | Description |
|------|-------------|
| [STRATEGY_DOCUMENTATION.md](STRATEGY_DOCUMENTATION.md) | **Complete strategy documentation** - Everything we learned |
| [HALF_KELLY_IMPLEMENTATION.md](HALF_KELLY_IMPLEMENTATION.md) | **Half Kelly compounding** - Position sizing, projections, deployment |
| [VERIFIED_RESULTS.md](VERIFIED_RESULTS.md) | Railway verification results |
| [QUICK_REFERENCE.md](QUICK_REFERENCE.md) | One-page cheat sheet |

### Test Suite

| File | Description |
|------|-------------|
| [tests/test_live_trading.py](tests/test_live_trading.py) | 25 unit tests |
| [tests/verify_live_trading.py](tests/verify_live_trading.py) | Live verification script |
| [tests/README.md](tests/README.md) | Test documentation |

### Deployment

| File | Description |
|------|-------------|
| [RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md) | Railway deployment guide |
| `deploy_live/` | Deployment files (Dockerfile, wheel, etc.) |

### Implementation

| File | Description |
|------|-------------|
| [live_trading_production.py](live_trading_production.py) | Main live trading script |
| [live_trading.py](live_trading.py) | Local testing script |
| [test_connection.py](test_connection.py) | FXCM connection test |

## Key Discoveries

### 1. Exit Method Determines Win Rate

**Most Important Finding:**

| Exit Method | Win Rate | Expectancy |
|-------------|----------|------------|
| Bar close | ~56% | ~0 (unprofitable) |
| **Fixed TP/SL** | **~77%** | **+4 pips** |

The question changes from "Does price close in my favor?" to "Does price hit 10 pips before hitting 10 pips against me?"

### 2. Use Completed Bar, Not Current Bar

```python
# CORRECT - Use completed bar
rsi = df['RSI'].iloc[-2]

# WRONG - Using current incomplete bar
rsi = df['RSI'].iloc[-1]  # Changes every tick!
```

### 3. D1 Trend Requires ALL 3 Bars

```python
# CORRECT - All 3 must agree
if all(recent['Close'] > recent['SMA']):
    trend = 'UP'
elif all(recent['Close'] < recent['SMA']):
    trend = 'DOWN'
else:
    trend = 'NEUTRAL'

# WRONG - Majority vote
if sum(recent['Close'] > recent['SMA']) >= 2:  # NO!
```

## Strategy Rules Summary

### Entry

| Signal | RSI | Trend | Action |
|--------|-----|-------|--------|
| LONG | < 30 | UP | Buy at ask |
| SHORT | > 70 | DOWN | Sell at bid |

### Exit

| Direction | TP | SL |
|-----------|----|----|
| LONG | +10 pips | -10 pips |
| SHORT | -10 pips | +10 pips |

## Validated Performance

| Metric | Value |
|--------|-------|
| Win Rate | 77% |
| Expectancy | +4 pips/trade |
| Trades/Year | ~158 |
| Avg Bars to TP | 1.1 |
| Position Sizing | Half Kelly (27%) |
| Capital Cap | $100 (stress test) |
| Expected Monthly Return | +145% |
| Bust Risk | < 0.1%/month |

## Running Live Trading

### Local

```bash
python live_trading_production.py
```

### Railway

```bash
cd /tmp/live_trading_deploy
railway up
railway logs --tail
```

### Monitor Performance

```bash
python enhanced_monitor.py
```

### Environment Variables

```
FXCM_USER_ID=<your_user_id>
FXCM_PASSWORD=<your_password>
FXCM_URL=www.fxcorporate.com/Hosts.jsp
FXCM_CONNECTION=Demo
```

## Troubleshooting

### No signals?

1. Check RSI is actually < 30 or > 70
2. Check D1 trend matches (UP for LONG, DOWN for SHORT)
3. Verify using completed bar (iloc[-2])

### Wrong RSI?

1. Ensure using completed bar, not current
2. Check RSI calculation uses SMA method
3. Verify enough data (minimum 15 bars)

### Platform issues?

1. Check forexconnect wheel for correct platform (Linux Python 3.7)
2. Verify FXCM credentials
3. Check account has sufficient balance

## Files Summary

```
ForexConnectAPI-master/
├── STRATEGY_DOCUMENTATION.md       ← Complete strategy documentation
├── HALF_KELLY_IMPLEMENTATION.md    ← Half Kelly compounding docs (NEW)
├── VERIFIED_RESULTS.md             ← Verification results
├── QUICK_REFERENCE.md              ← One-page summary
├── RAILWAY_DEPLOYMENT.md           ← Deployment guide
├── live_trading_production.py      ← Main script (Half Kelly + reconnect)
├── enhanced_monitor.py             ← Live performance monitor
├── live_trading.py                 ← Local testing
├── test_connection.py              ← Connection test
└── tests/
    ├── test_live_trading.py        ← 25 unit tests
    ├── verify_live_trading.py      ← Live verification
    └── README.md                   ← Test docs

deploy_live/
├── Dockerfile                      ← Python 3.7 + forexconnect
├── requirements.txt                ← Dependencies
├── forexconnect-*.whl             ← Linux wheel
├── railway.json                   ← Railway config
└── live_trading_production.py     ← Deployment script (Half Kelly)
```

---

*Last updated: 2026-04-04*

## Changelog

### 2026-04-04 - Half Kelly Implementation
- Changed `COMPOUND_PCT` from 1.0 to 0.27 (Half Kelly)
- Added `CAPITAL_CAP = $100` for stress testing
- Implemented dynamic position sizing based on Kelly formula
- Added auto-reconnection logic for FXCM session drops
- Deployed to Railway with Half Kelly active
- Created `HALF_KELLY_IMPLEMENTATION.md` documentation
- Updated INDEX.md with new documentation and metrics

### Previous
- Initial strategy validation (77% win rate)
- Railway deployment setup
- Risk management features (spread check, drawdown protection)
- Test suite (25 unit tests)