# Railway Deployment - Live Trading

## Overview

This replaces the paper trading system with live FXCM trading.

### Strategy: RSI Multi-Timeframe
- **Pairs**: GBP/USD, USD/JPY
- **Timeframe**: H4 entry with D1 trend confirmation
- **Entry**: RSI < 30 (LONG) or RSI > 70 (SHORT) with trend alignment
- **Exit**: 10 pip TP / 10 pip SL (hard stops)
- **Win Rate**: ~77% (validated on out-of-sample data)

## Files Changed

| File | Change |
|------|--------|
| `live_trading_production.py` | NEW - Railway-ready live trading script |
| `railway.toml` | UPDATED - Points to live_trading_production.py |
| `statistical_arbitrage/railway.json` | UPDATED - Points to live_trading_production.py |

## Deployment

### 1. Set Environment Variables (Railway Dashboard)

```
FXCM_USER_ID=D103537483
FXCM_PASSWORD=gUy7p
FXCM_URL=www.fxcorporate.com/Hosts.jsp
FXCM_CONNECTION=Demo
```

### 2. Deploy

```bash
railway up
```

### 3. Monitor

```bash
railway logs
```

## Output Files

| File | Description |
|------|-------------|
| `logs/live_trading.log` | Main log file |
| `results/trade_YYYYMMDD.jsonl` | Daily trade records |
| `results/status_YYYYMMDD_HHMM.json` | Hourly status reports |
| `results/final_report.json` | Final report on shutdown |

## Current Status

**As of 2026-04-04:**
- GBP/USD: RSI=35.80, D1=DOWN → No signal
- USD/JPY: RSI=80.23, D1=NEUTRAL → No signal (need DOWN trend for SHORT)

The script is running and monitoring for signals.

## Strategy Rules

### LONG Signal
1. RSI(14) < 30 on H4 (completed bar)
2. D1 trend = UP (price > SMA20)
3. Enter at next bar open

### SHORT Signal
1. RSI(14) > 70 on H4 (completed bar)
2. D1 trend = DOWN (price < SMA20)
3. Enter at next bar open

### Exit
- Take Profit: 10 pips
- Stop Loss: 10 pips
- No holding to bar close

### Risk Management
- Cooldown: 4 hours between trades on same pair
- Position size: Minimum lot size (varies by pair)
- Leverage: Adjusted by account

## Expected Performance

Based on validated backtest (50/50 train/test split):

| Metric | GBP/USD | USD/JPY |
|--------|---------|---------|
| Win Rate | 77.3% | 77.1% |
| Expectancy | +3.97 pips | +4.12 pips |
| Trades/Year | ~75 | ~83 |
| Avg Bars to TP | 1.1 | 1.0 |

## Manual Testing

```bash
# Test connection
python test_connection.py

# Run live trading locally
python live_trading_production.py

# Run simplified version
python live_trading.py
```