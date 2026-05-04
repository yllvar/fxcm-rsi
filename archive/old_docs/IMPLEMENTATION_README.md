# EUR/USD Market Data Implementation

This directory contains Python scripts for fetching EUR/USD market data from FXCM using the ForexConnectAPI.

## Scripts

### 1. `get_eur_usd_history.py`
Fetches historical OHLCV (Open, High, Low, Close, Volume) data for EUR/USD.

**Features:**
- Multiple timeframes (M1, M5, M15, M30, H1, H4, D1, W1, MN1, TICK)
- Configurable date range
- Console output or CSV export
- Error handling and validation

### 2. `subscribe_eur_usd_ticks.py`
Subscribes to real-time EUR/USD price updates (bid/ask ticks).

**Features:**
- Real-time price monitoring
- Configurable subscription duration
- Spread calculation
- Verbose mode for all updates

## Installation

### Prerequisites
1. **Python 3.7+** installed
2. **ForexConnectAPI package** installed

### Installing ForexConnectAPI

The ForexConnectAPI package is not available on PyPI. You need to download it from the official source:

**Option 1: Download from FXCM**
1. Visit: http://www.fxcodebase.com/wiki/index.php/Download
2. Download the ForexConnectAPI Python package for your platform
3. Install using pip:
   ```bash
   pip install forexconnect-<version>-<platform>.whl
   ```

**Option 2: Using test PyPI (if available)**
```bash
pip install -i https://test.pypi.org/simple/ forexconnect
```

### Verify Installation
```bash
python -c "from forexconnect import ForexConnect; print('ForexConnectAPI installed successfully')"
```

## Usage

### 1. Fetch Historical Data

**Basic usage:**
```bash
python get_eur_usd_history.py --username D103537483 --password gUy7p
```

**With custom parameters:**
```bash
# Fetch last 30 days of daily data
python get_eur_usd_history.py --username D103537483 --password gUy7p --days 30 --timeframe D1

# Fetch last 7 days of 1-hour data
python get_eur_usd_history.py --username D103537483 --password gUy7p --days 7 --timeframe H1

# Fetch tick data for last day
python get_eur_usd_history.py --username D103537483 --password gUy7p --days 1 --timeframe TICK

# Save to CSV file
python get_eur_usd_history.py --username D103537483 --password gUy7p --days 7 --output eur_usd_data.csv
```

**Command-line options:**
- `--username`: FXCM account username (required)
- `--password`: FXCM account password (required)
- `--url`: FXCM server URL (default: www.fxcorporate.com/Hosts.jsp)
- `--connection`: Demo or Real (default: Demo)
- `--instrument`: Trading instrument (default: EUR/USD)
- `--timeframe`: M1, M5, M15, M30, H1, H4, D1, W1, MN1, TICK (default: H1)
- `--days`: Number of days to fetch (default: 7)
- `--max-bars`: Maximum number of bars (default: 100)
- `--output`: Save data to CSV file

### 2. Subscribe to Real-time Prices

**Basic usage:**
```bash
python subscribe_eur_usd_ticks.py --username D103537483 --password gUy7p
```

**With custom parameters:**
```bash
# Run for 60 seconds only
python subscribe_eur_usd_ticks.py --username D103537483 --password gUy7p --duration 60

# Show all updates (not just price changes)
python subscribe_eur_usd_ticks.py --username D103537483 --password gUy7p --verbose

# Subscribe to different instrument
python subscribe_eur_usd_ticks.py --username D103537483 --password gUy7p --instrument GBP/USD
```

**Command-line options:**
- `--username`: FXCM account username (required)
- `--password`: FXCM account password (required)
- `--url`: FXCM server URL (default: www.fxcorporate.com/Hosts.jsp)
- `--connection`: Demo or Real (default: Demo)
- `--instrument`: Trading instrument to monitor (default: EUR/USD)
- `--duration`: Run duration in seconds (0 for unlimited, Ctrl+C to stop)
- `--verbose`: Show all updates, not just price changes

## Output Examples

### Historical Data Output
```
✓ Connected to FXCM
✓ Instrument verified: EUR/USD
  Current Bid: 1.08952
  Current Ask: 1.08958
✓ Date range: 2026-01-08 to 2026-01-15
✓ Fetching H1 data...
✓ Retrieved 168 bars for EUR/USD
====================================================================================
Date                 | Open       | High       | Low        | Close      | Volume
====================================================================================
2026-01-08 00:00:00  | 1.08952    | 1.09015    | 1.08891    | 1.08985    | 12345
2026-01-08 01:00:00  | 1.08985    | 1.09023    | 1.08934    | 1.09012    | 15678
...
====================================================================================
✓ Disconnected from FXCM
```

### Real-time Price Output
```
✓ Connected to FXCM
✓ Instrument verified: EUR/USD
  Current Bid: 1.08952
  Current Ask: 1.08958
  Spread: 0.00006
✓ Subscribing to EUR/USD real-time updates...
✓ Subscription active
Press Ctrl+C to stop

------------------------------------------------------------
Time                   | Instrument | Bid        | Ask        | Spread
------------------------------------------------------------
2026-01-15 10:30:45    | EUR/USD    | 1.08952    | 1.08958    | 0.00006
2026-01-15 10:30:46    | EUR/USD    | 1.08951    | 1.08957    | 0.00006
2026-01-15 10:30:47    | EUR/USD    | 1.08953    | 1.08959    | 0.00006
...
```

## Troubleshooting

### Issue: "ModuleNotFoundError: No module named 'forexconnect'"
**Solution:** Install the ForexConnectAPI package as described in the Installation section.

### Issue: "Login failed"
**Solution:**
1. Verify your username and password
2. Check the URL format: `www.fxcorporate.com/Hosts.jsp`
3. Ensure you're using the correct connection type (Demo/Real)
4. Verify your account has market data access

### Issue: "Instrument not found"
**Solution:**
1. Check the symbol format (e.g., "EUR/USD" not "EURUSD")
2. Verify the instrument is available in your account
3. Consult `AvailableSymbols.md` for valid symbols

### Issue: "No data returned"
**Solution:**
1. Check market hours (Forex markets are open 24/5)
2. Verify date range is within available history
3. Try a different timeframe

## Data Structure

### Historical Data (OHLCV)
Each row contains:
- `Date`: Timestamp of the bar
- `BidOpen`: Opening bid price
- `BidHigh`: Highest bid price
- `BidLow`: Lowest bid price
- `BidClose`: Closing bid price
- `Volume`: Number of trades

### Historical Data (Tick)
Each row contains:
- `Date`: Timestamp of the tick
- `Bid`: Bid price
- `Ask`: Ask price

### Real-time Data
Each update contains:
- `instrument`: Instrument symbol
- `bid`: Current bid price
- `ask`: Current ask price
- `time`: Update timestamp

## API Reference

For complete API documentation, see:
- `MARKET_DATA_FETCHING.md` - Comprehensive guide
- `EUR_USD_QUICKSTART.md` - Quick start guide
- `DATA_FLOW_DIAGRAM.md` - Data flow diagrams

## Support

- **FXCM API Support**: api@fxcm.com
- **ForexConnectAPI Documentation**: http://www.fxcodebase.com/wiki/index.php/Category:ForexConnect
- **FXCM API Wiki**: https://apiwiki.fxcorporate.com/

## License

Copyright 2026 FXCM ForexConnectAPI Samples
Licensed under the Apache License, Version 2.0.
