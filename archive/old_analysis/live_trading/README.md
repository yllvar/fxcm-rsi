# Live Trading System

## Optimized Statistical Arbitrage Strategy (EUR/USD vs GBP/USD)

### Quick Start

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure settings**:
   - Edit `config/settings.yaml` with your preferences
   - Add API credentials to `config/secrets.yaml` (create if needed)

3. **Run paper trading**:
   ```bash
   python main.py --mode paper
   ```

4. **Run live trading** (after paper testing):
   ```bash
   python main.py --mode live
   ```

### Strategy Overview

This system implements an optimized statistical arbitrage (pairs trading) strategy for EUR/USD and GBP/USD. The strategy:

- Monitors the spread between EUR/USD and GBP/USD returns
- Enters trades when the spread deviates significantly from its mean (z-score > 2.2)
- Exits trades when the spread reverts (z-score < 0.4) or hits stop loss (z-score > 3.0)
- Only trades when correlation between pairs is high (> 0.65)

### Performance Targets

| the -**|:

 (| the:

 slightly:

* ( to the* ch** back ( before we I back:

 back ( I I I** I### and| implementation:

* ( Let  Performance**:

 ( ( I I the performance performanceI and** The to Paper ( ( (The history with in but is the optimization* back: in the your have**0 and50 back daily in in3 back**The04** optimization-5- in164 (3.01 baseline)

### Directory Structure

```
live_trading/
├── config/
│   ├── settings.yaml      # Main configuration
│   └── secrets.yaml       # API credentials (gitignored)
├── src/
│   ├── data/              # Market data handling
│   ├── strategy/          # Strategy logic
│   ├── execution/         # Order management
│   ├── risk/              # Risk management
│   └── monitoring/        # Alerts and reports
├── logs/                  # Log files
├── data/                  # Trading data
├── main.py                # Main entry point
└── requirements.txt       # Dependencies
```

### Configuration

Edit `config/settings.yaml` to customize:

- **Trading pairs**: EUR/USD, GBP/USD (recommended)
- **Timeframe**: H1 (optimized for hourly)
- **Position sizing**: 10% of capital per trade
- **Risk limits**: 3% daily loss, 10% max drawdown

### Risk Management

The system includes comprehensive risk management:

- **Position sizing**: Based on volatility and risk limits
- **Daily/weekly loss limits**: Stops trading when limits hit
- **Drawdown protection**: Reduces size or stops trading
- **Correlation check**: Only trades when correlation is high

### Monitoring

- **Real-time logging**: All trades and system events
- **Daily reports**: Performance summaries
- **Alerts**: Optional Telegram notifications

### Testing

1. **Paper trading**: Run for 2+ weeks before live
2. **Compare with backtest**: Results should match within 10%
3. **Monitor execution**: Check slippage and fill rates

### Deployment Checklist

- [ ] Run paper trading for 2+ weeks
- [ ] Verify system stability
- [ ] Check alert system
- [ ] Review risk limits
- [ ] Start with 1% position size
- [ ] Scale up gradually

### Support

For issues or questions, check:
- `logs/` directory for error logs
- Backtest results in `statistical_arbitrage_results.json`

---

**Disclaimer**: Trading involves significant risk. Past performance does not guarantee future results. Only trade with capital you can afford to lose.