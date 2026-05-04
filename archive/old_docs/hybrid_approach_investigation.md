# Hybrid Approach Investigation - Available Data Sources

## The Problem
Technical analysis alone (RSI, S/R, candlesticks) gives us 27-33% win rate with thin edge (+3 to +6 pips/trade). We need to find what additional data sources could improve this.

## Available Sentiment/Macro Data Sources

### 1. COT (Commitment of Traders) Report
- **What**: Weekly report from CFTC showing positions of commercial traders, large speculators, small speculators
- **Frequency**: Weekly (Friday, 3:30 PM ET)
- **Free**: Yes (CFTC.gov)
- **Lag**: 3 days (data is from Tuesday, released Friday)
- **API**: Available via CFTC API
- **Use**: See if big players are net long or net short USD/JPY
- **Limitation**: Too slow for H4 trading, better for swing/position trading

### 2. Retail Sentiment (Contrarian Indicator)
- **Sources**: IG Client Sentiment, Myfxbook Sentiment, FXSSI, FOREX.com
- **What**: % of retail traders long vs short
- **Theory**: If 70%+ retail is long, price tends to go down (retail is wrong)
- **Free**: Yes (displayed on websites, no API)
- **Limitation**: No free API, would need scraping

### 3. Economic Calendar / News Events
- **Sources**: ForexFactory, DailyFX, Investing.com
- **What**: High-impact news events (NFP, CPI, rate decisions)
- **Free**: Yes
- **API**: Some free APIs available
- **Use**: Avoid trading during high-impact events, or trade the volatility

### 4. Interest Rate Differentials
- **What**: Difference between Fed rate and BoJ rate
- **Free**: Yes (central bank websites)
- **Use**: Drives long-term trend direction
- **Limitation**: Changes rarely, not useful for daily trading

### 5. VIX / Risk Sentiment
- **What**: Market fear gauge, correlates with JPY strength
- **Free**: Yes (Yahoo Finance API)
- **Use**: High VIX = JPY strengthens (safe haven), Low VIX = JPY weakens
- **API**: yfinance is free and easy

### 6. DXY (US Dollar Index)
- **What**: Dollar strength against basket of currencies
- **Free**: Yes
- **Use**: Confirms USD direction for USD/JPY trades
- **API**: yfinance

## What's Actually Feasible

### Option A: VIX + DXY Filter (Easiest, Free)
- Add VIX and DXY as filters to existing signals
- If VIX > 20 and we're SHORT USD/JPY → stronger signal
- If DXY is trending up and we're LONG USD/JPY → stronger signal
- Data: Free via yfinance
- Complexity: Low

### Option B: Economic Calendar Filter
- Skip trades 1 hour before/after high-impact news
- Avoid getting stopped out by news volatility
- Data: Free (ForexFactory scraping or calendar API)
- Complexity: Medium

### Option C: Retail Sentiment (Contrarian)
- Scrape IG/Myfxbook sentiment data
- If 70%+ retail is long USD/JPY → look for SHORT signals
- Data: Free but needs scraping
- Complexity: Medium-High

### Option D: COT Report Filter
- Use weekly COT data to filter trade direction
- If large speculators are net short USD/JPY → only take SHORT signals
- Data: Free (CFTC API)
- Complexity: Medium, but data is weekly (too slow for H4)

## Recommendation

**Start with Option A (VIX + DXY)** because:
1. Free, easy to implement
2. Real-time data (no lag)
3. JPY is a safe-haven currency - VIX directly affects it
4. DXY confirms USD direction
5. Can be tested immediately with our existing data

**Then add Option B (Economic Calendar)** to avoid news-related losses.

## What Won't Work
- Deep learning on historical prices (academic papers show 52-58% accuracy)
- More complex technical indicators (we've tested them all)
- COT data for H4 trading (too slow)

## The Hard Truth
Even with sentiment + macro filters, getting to 55%+ win rate on a mean-reversion strategy is extremely difficult. The fundamental issue is:
- **RSI extremes = catching falling knives**
- Price momentum works against you at entry
- 55%+ win rates typically come from **trend-following**, not reversal

**Maybe the real question is: should we switch to a trend-following strategy instead of trying to fix a reversal strategy?**
