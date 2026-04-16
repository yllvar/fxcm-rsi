# FRED Economic Data Integration

## Overview

This integration provides access to Federal Reserve Economic Data (FRED) for forex trading analysis. It includes:

1. **Economic Event Alerts** - Monitor key economic releases
2. **Rate Differential Analysis** - Compare interest rates across countries

## Setup

### Environment Variable

```bash
FRED_API_KEY=ceab2eb18c10c50893f0e2375df996c8
```

Set in Railway:
```bash
railway variables --set "FRED_API_KEY=ceab2eb18c10c50893f0e2375df996c8" --service forex-paper-trading
```

## Modules

### 1. Economic Event Alerts (`economic_event_alerts.py`)

Monitors key economic data releases and sends alerts.

**Monitored Indicators:**
- 🔴 US GDP (Quarterly)
- 🔴 US CPI/Inflation (Monthly)
- 🔴 US Unemployment Rate (Monthly)
- 🔴 Federal Funds Rate (Monthly)
- 🟡 US Consumer Sentiment (Monthly)
- 🟡 US Industrial Production (Monthly)
- 🟡 US Housing Starts (Monthly)
- 🟡 US Retail Sales (Monthly)
- 🔴 US Yield Curve (Daily)
- 🔴 USD/JPY Exchange Rate (Daily)

**Usage:**
```python
from economic_event_alerts import EconomicEventAlert

alert_system = EconomicEventAlert()

# Check for new releases
alerts = alert_system.check_for_updates()

# Get recent releases (last 7 days)
recent = alert_system.get_recent_releases(7)

# Get upcoming releases
upcoming = alert_system.get_upcoming_releases()

# Format alert for display
for alert in alerts:
    print(alert_system.format_alert(alert))
```

**Alert Format:**
```
🔴 ECONOMIC DATA RELEASE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 US Yield Curve (10Y-2Y)
📅 Date: 2026-04-15
💰 Value: 0.53
📈 Change: +0.03 (+6.00%)
📝 Yield curve spread - recession indicator
⚠️ SIGNIFICANT CHANGE DETECTED
```

### 2. Rate Differential Analysis (`rate_differential_analysis.py`)

Compares US interest rates with other countries to identify carry trade opportunities.

**Currency Pairs Analyzed:**
- USD/JPY (US vs Japan)
- EUR/USD (US vs Eurozone)
- GBP/USD (US vs UK)
- AUD/USD (US vs Australia)
- USD/CAD (US vs Canada)
- USD/CHF (US vs Switzerland)

**Usage:**
```python
from rate_differential_analysis import RateDifferentialAnalysis

analysis = RateDifferentialAnalysis()

# Get rate differential for a pair
diff = analysis.get_rate_differential('USD/JPY')

# Get all differentials
all_diffs = analysis.get_all_differentials()

# Analyze carry trade opportunities
carry = analysis.analyze_carry_trade()

# Get yield curve analysis
yield_curve = analysis.get_yield_curve_analysis()
```

**Rate Differential Report:**
```
📈 USD/JPY RATE DIFFERENTIAL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🇺🇸 US 10Y Yield: 4.25%
🌍 Japan 10Y Yield: 2.35%
📊 Differential: +1.90% (MODERATE)
📅 Date: 2026-03-01
📈 30d Avg Diff: 2.98%
📉 30d Change: -1.94%

💡 Interpretation:
• US rates 1.90% higher than Japan
• Favors USD strength vs Japan currency
• Carry trade: Long USD/Short Japan currency
```

**Carry Trade Analysis:**
```
💰 CARRY TRADE ANALYSIS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🟢 USD/CHF: +3.85% 💪 (STRONG)
   Direction: LONG USD
   Annual Carry: ~3.85%

🟢 USD/JPY: +1.90% 👍 (MODERATE)
   Direction: LONG USD
   Annual Carry: ~1.90%

🔴 GBP/USD: -0.45% ✋ (WEAK)
   Direction: SHORT USD
   Annual Carry: ~-0.45%
```

## Current Market Data (April 2026)

### Interest Rates

| Country | 10Y Yield | vs US |
|---------|-----------|-------|
| US | 4.25% | - |
| Japan | 2.35% | -1.90% |
| Eurozone | 3.22% | -1.03% |
| UK | 4.70% | +0.45% |
| Australia | 4.90% | +0.65% |
| Canada | 3.44% | -0.81% |
| Switzerland | 0.40% | -3.85% |

### Carry Trade Opportunities

| Pair | Differential | Strength | Direction |
|------|--------------|----------|-----------|
| USD/CHF | +3.85% | STRONG | Long USD |
| USD/JPY | +1.90% | MODERATE | Long USD |
| EUR/USD | +1.03% | MODERATE | Long USD |
| USD/CAD | +0.81% | WEAK | Long USD |
| AUD/USD | -0.65% | WEAK | Short USD |
| GBP/USD | -0.45% | WEAK | Short USD |

### Yield Curve Status

- 2Y Rate: 3.71%
- 10Y Rate: 4.25%
- Spread: +0.54%
- Status: **NORMAL** (healthy economy)

## Integration with Trading Strategy

### Current Implementation

The economic data modules are **standalone** and do not affect trading decisions. They provide:

1. **Awareness** - Know when key economic data is released
2. **Context** - Understand rate differentials driving currency movements
3. **Carry Trade** - Identify opportunities for carry trade strategies

### Future Integration Options

If you want to integrate economic data into the trading strategy, consider:

1. **Session Filter Enhancement**
   - Avoid trading during major economic releases
   - Add "blackout periods" around FOMC, NFP, CPI releases

2. **Trend Filter**
   - Use rate differentials to confirm trend direction
   - Only trade in direction of carry trade

3. **Risk Management**
   - Reduce position size during high-impact releases
   - Widen stops during volatile periods

## API Reference

### FRED API Endpoints Used

- `/series/observations` - Get time series data
- `/series` - Get series metadata
- `/series/search` - Search for series

### Rate Limits

- FRED API has no hard rate limits
- Caching implemented (1 hour) to reduce API calls
- Recommended: Don't poll more than once per hour

## Files

- `test_fred_api.py` - Test FRED API connection
- `fred_economic_data.py` - Core FRED data provider
- `economic_event_alerts.py` - Economic event alert system
- `rate_differential_analysis.py` - Rate differential analysis

## References

- FRED API Documentation: https://fred.stlouisfed.org/docs/api/fred/
- FRED Series Search: https://fred.stlouisfed.org/
- FXCM Market Data: https://www.fxcm.com/markets/research/economic-calendar/
