# ForexConnectAPI Market Data Fetching Guide

## Overview

This document explains how to fetch market data (both historical and real-time) using the ForexConnectAPI Python SDK. The guide covers the core concepts, API methods, and implementation patterns for retrieving EUR/USD and other instrument data from FXCM.

## Table of Contents

1. [Core Concepts](#core-concepts)
2. [Historical Price Data](#historical-price-data)
3. [Real-time Price Updates](#real-time-price-updates)
4. [API Reference](#api-reference)
5. [Implementation Examples](#implementation-examples)
6. [Error Handling](#error-handling)
7. [Best Practices](#best-practices)

---

## Core Concepts

### Connection Setup

All market data operations require an authenticated connection to FXCM servers:

```python
from forexconnect import ForexConnect, fxcorepy

with ForexConnect() as fx:
    fx.login(
        username="D103537483",
        password="gUy7p",
        url="www.fxcorporate.com/Hosts.jsp",
        connection="Demo",
        session_id=None,
        pin=None,
        session_status_callback=session_status_changed
    )
```

### Session Management

- **Login**: Establishes connection to FXCM trading servers
- **Session Status**: Monitors connection state (connected, disconnected, reconnecting)
- **Logout**: Gracefully closes the connection

### Instrument Identification

Instruments are identified by their symbol string (e.g., "EUR/USD", "GBP/USD"). The API uses an `Offer` object that contains:
- `offer_id`: Unique identifier for the instrument
- `instrument`: Symbol name (e.g., "EUR/USD")
- `bid`: Current bid price
- `ask`: Current ask price
- `pip_size`: Minimum price movement

---

## Historical Price Data

### Overview

Historical price data is retrieved using the `get_history()` method. This method fetches OHLCV (Open, High, Low, Close, Volume) data for a specified instrument and timeframe.

### API Method

```python
history = fx.get_history(
    instrument="EUR/USD",
    timeframe="H1",
    date_from=datetime.datetime(2026, 1, 1),
    date_to=datetime.datetime(2026, 1, 15),
    quotes_count=100
)
```

### Parameters

| Parameter | Type | Description | Example |
|-----------|------|-------------|---------|
| `instrument` | str | Trading instrument symbol | "EUR/USD" |
| `timeframe` | str | Time interval for bars | "M1", "H1", "D1" |
| `date_from` | datetime | Start date for history | `datetime(2026, 1, 1)` |
| `date_to` | datetime | End date for history | `datetime(2026, 1, 15)` |
| `quotes_count` | int | Maximum number of bars to return | 100 |

### Supported Timeframes

- **M1**: 1 minute bars
- **M5**: 5 minute bars
- **M15**: 15 minute bars
- **M30**: 30 minute bars
- **H1**: 1 hour bars
- **H4**: 4 hour bars
- **D1**: Daily bars
- **W1**: Weekly bars
- **MN1**: Monthly bars
- **TICK**: Tick data (bid/ask)

### Data Structure

The returned data is a structured NumPy array with the following fields:

#### For OHLCV Data (M1, H1, D1, etc.):
```
Date, BidOpen, BidHigh, BidLow, BidClose, AskOpen, AskHigh, AskLow, AskClose, Volume
```

#### For Tick Data (TICK):
```
Date, Bid, Ask
```

### Example: Fetching Historical EUR/USD Data

```python
import datetime
from forexconnect import ForexConnect, fxcorepy

def get_eur_usd_history():
    with ForexConnect() as fx:
        try:
            # Login to FXCM
            fx.login(
                username="D103537483",
                password="gUy7p",
                url="www.fxcorporate.com/Hosts.jsp",
                connection="Demo"
            )

            # Define time range
            date_from = datetime.datetime(2026, 1, 1)
            date_to = datetime.datetime(2026, 1, 15)

            # Fetch historical data
            history = fx.get_history(
                instrument="EUR/USD",
                timeframe="H1",
                date_from=date_from,
                date_to=date_to,
                quotes_count=100
            )

            # Process and display data
            print("Date, BidOpen, BidHigh, BidLow, BidClose, Volume")
            for row in history:
                print(f"{row['Date']}, {row['BidOpen']:.5f}, {row['BidHigh']:.5f}, "
                      f"{row['BidLow']:.5f}, {row['BidClose']:.5f}, {row['Volume']}")

        except Exception as e:
            print(f"Error: {e}")
        finally:
            fx.logout()

if __name__ == "__main__":
    get_eur_usd_history()
```

### Timeframe Parsing

ForexConnectAPI provides a utility method to parse timeframe strings:

```python
# Parse timeframe to get unit and size
current_unit, current_size = ForexConnect.parse_timeframe("H1")

# Check if it's tick data
if current_unit == fxcorepy.O2GTimeFrameUnit.TICK:
    # Handle tick data
    print("Date, Bid, Ask")
    for row in history:
        print(f"{row['Date']}, {row['Bid']:.5f}, {row['Ask']:.5f}")
else:
    # Handle OHLCV data
    print("Date, BidOpen, BidHigh, BidLow, BidClose, Volume")
    for row in history:
        print(f"{row['Date']}, {row['BidOpen']:.5f}, {row['BidHigh']:.5f}, "
              f"{row['BidLow']:.5f}, {row['BidClose']:.5f}, {row['Volume']}")
```

---

## Real-time Price Updates

### Overview

Real-time price updates are achieved by subscribing to the OFFERS table. This table contains live pricing information for all available instruments. When you subscribe to updates, you receive callbacks whenever prices change.

### API Architecture

1. **Get OFFERS Table**: Retrieve the table containing instrument data
2. **Subscribe to Updates**: Register a callback function for price changes
3. **Handle Updates**: Process price updates in the callback

### Key Methods

| Method | Description |
|--------|-------------|
| `fx.get_table(ForexConnect.OFFERS)` | Get the OFFERS table object |
| `Common.subscribe_table_updates()` | Subscribe to table updates with callbacks |
| `listener.unsubscribe()` | Unsubscribe from updates when done |

### Callback Function Structure

The callback function receives three parameters:
1. `table_listener`: The table listener object
2. `row_id`: Identifier of the changed row
3. `row`: The updated row data

### Example: Subscribing to EUR/USD Real-time Updates

```python
from forexconnect import ForexConnect, fxcorepy, Common

class PriceListener:
    def __init__(self, instrument="EUR/USD"):
        self.instrument = instrument

    def on_price_update(self, table_listener, row_id, row):
        """Callback function for price updates"""
        # Check if the update is for EUR/USD
        if row.table_type == fxcorepy.O2GTableType.OFFERS and row.instrument == self.instrument:
            bid = getattr(row, 'bid', None)
            ask = getattr(row, 'ask', None)
            time_str = getattr(row, 'time', '')

            if bid is not None and ask is not None:
                print(f"EUR/USD - Bid: {bid:.5f}, Ask: {ask:.5f}, Time: {time_str}")

def subscribe_to_realtime_prices():
    with ForexConnect() as fx:
        try:
            # Login to FXCM
            fx.login(
                username="D103537483",
                password="gUy7p",
                url="www.fxcorporate.com/Hosts.jsp",
                connection="Demo"
            )

            # Get OFFERS table
            offers_table = fx.get_table(ForexConnect.OFFERS)

            # Create price listener
            listener = PriceListener("EUR/USD")

            # Subscribe to table updates
            offers_listener = Common.subscribe_table_updates(
                offers_table,
                on_change_callback=listener.on_price_update
            )

            print("Subscribed to EUR/USD real-time updates. Press Ctrl+C to stop.")
            print("Time, Bid, Ask")

            # Keep the script running to receive updates
            try:
                import time
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\nStopping...")

        except Exception as e:
            print(f"Error: {e}")
        finally:
            # Unsubscribe and logout
            if 'offers_listener' in locals():
                offers_listener.unsubscribe()
            fx.logout()

if __name__ == "__main__":
    subscribe_to_realtime_prices()
```

### Real-time Data Flow

```
FXCM Server → OFFERS Table → Table Listener → Callback Function → Display/Process
```

### Available Row Attributes

When a price update occurs, the `row` object contains:

| Attribute | Type | Description |
|-----------|------|-------------|
| `instrument` | str | Instrument symbol (e.g., "EUR/USD") |
| `bid` | float | Current bid price |
| `ask` | float | Current ask price |
| `high` | float | Daily high price |
| `low` | float | Daily low price |
| `time` | str | Timestamp of the update |
| `volume` | int | Trading volume |
| `table_type` | int | Table type identifier |

---

## API Reference

### ForexConnect Methods

#### `login()`
Establishes connection to FXCM servers.

```python
fx.login(
    username="D103537483",
    password="gUy7p",
    url="www.fxcorporate.com/Hosts.jsp",
    connection="Demo",
    session_id=None,
    pin=None,
    session_status_callback=None
)
```

#### `get_history()`
Retrieves historical price data.

```python
history = fx.get_history(
    instrument="EUR/USD",
    timeframe="H1",
    date_from=datetime.datetime(2026, 1, 1),
    date_to=datetime.datetime(2026, 1, 15),
    quotes_count=100
)
```

#### `get_table()`
Retrieves a trading table (OFFERS, ORDERS, TRADES, etc.).

```python
offers_table = fx.get_table(ForexConnect.OFFERS)
orders_table = fx.get_table(ForexConnect.ORDERS)
trades_table = fx.get_table(ForexConnect.TRADES)
```

#### `logout()`
Closes the connection to FXCM servers.

```python
fx.logout()
```

### Common Module Methods

#### `subscribe_table_updates()`
Subscribes to table updates with callback functions.

```python
listener = Common.subscribe_table_updates(
    table,
    on_add_callback=None,
    on_change_callback=None,
    on_delete_callback=None
)
```

#### `get_offer()`
Gets offer information for a specific instrument.

```python
offer = Common.get_offer(fx, "EUR/USD")
if offer:
    print(f"Instrument: {offer.instrument}")
    print(f"Bid: {offer.bid}")
    print(f"Ask: {offer.ask}")
```

#### `get_account()`
Gets account information.

```python
account = Common.get_account(fx, "account_id")
if account:
    print(f"Account ID: {account.account_id}")
    print(f"Balance: {account.balance}")
```

### ForexConnect Constants

#### Table Types
- `ForexConnect.OFFERS`: Instrument pricing table
- `ForexConnect.ORDERS`: Orders table
- `ForexConnect.TRADES`: Open positions table
- `ForexConnect.ACCOUNTS`: Account information table

#### Timeframe Units
- `fxcorepy.O2GTimeFrameUnit.TICK`: Tick data
- `fxcorepy.O2GTimeFrameUnit.MIN`: Minute data
- `fxcorepy.O2GTimeFrameUnit.HOUR`: Hour data
- `fxcorepy.O2GTimeFrameUnit.DAY`: Daily data

---

## Implementation Examples

### Example 1: Fetch Historical Data with Error Handling

```python
import datetime
from forexconnect import ForexConnect, fxcorepy

def get_historical_data_with_error_handling():
    with ForexConnect() as fx:
        try:
            # Login
            fx.login(
                username="D103537483",
                password="gUy7p",
                url="www.fxcorporate.com/Hosts.jsp",
                connection="Demo"
            )

            # Get offer to verify instrument exists
            from forexconnect import Common
            offer = Common.get_offer(fx, "EUR/USD")
            if not offer:
                raise Exception("EUR/USD instrument not found")

            # Fetch history
            date_from = datetime.datetime(2026, 1, 10)
            date_to = datetime.datetime(2026, 1, 15)
            history = fx.get_history(
                instrument="EUR/USD",
                timeframe="H1",
                date_from=date_from,
                date_to=date_to
            )

            # Process data
            if len(history) > 0:
                print(f"Retrieved {len(history)} bars")
                for i, row in enumerate(history[:5]):  # Show first 5 bars
                    print(f"Bar {i+1}: {row['Date']} - Open: {row['BidOpen']:.5f}, "
                          f"High: {row['BidHigh']:.5f}, Low: {row['BidLow']:.5f}, "
                          f"Close: {row['BidClose']:.5f}")
            else:
                print("No data found for the specified date range")

        except Exception as e:
            print(f"Error occurred: {e}")
        finally:
            try:
                fx.logout()
            except:
                pass

if __name__ == "__main__":
    get_historical_data_with_error_handling()
```

### Example 2: Real-time Subscription with Reconnection

```python
import time
from forexconnect import ForexConnect, fxcorepy, Common

class RealTimePriceTracker:
    def __init__(self, instrument="EUR/USD"):
        self.instrument = instrument
        self.last_bid = None
        self.last_ask = None
        self.update_count = 0

    def on_price_update(self, table_listener, row_id, row):
        """Handle price updates"""
        if row.table_type == fxcorepy.O2GTableType.OFFERS and row.instrument == self.instrument:
            bid = getattr(row, 'bid', None)
            ask = getattr(row, 'ask', None)

            if bid is not None and ask is not None:
                self.update_count += 1

                # Only print if price changed significantly
                if (self.last_bid is None or abs(bid - self.last_bid) > 0.0001 or
                    self.last_ask is None or abs(ask - self.last_ask) > 0.0001):
                    print(f"[{self.update_count}] {self.instrument} - "
                          f"Bid: {bid:.5f}, Ask: {ask:.5f}")
                    self.last_bid = bid
                    self.last_ask = ask

def main():
    tracker = RealTimePriceTracker("EUR/USD")
    offers_listener = None

    with ForexConnect() as fx:
        try:
            # Login
            fx.login(
                username="D103537483",
                password="gUy7p",
                url="www.fxcorporate.com/Hosts.jsp",
                connection="Demo"
            )

            # Get offers table and subscribe
            offers_table = fx.get_table(ForexConnect.OFFERS)
            offers_listener = Common.subscribe_table_updates(
                offers_table,
                on_change_callback=tracker.on_price_update
            )

            print(f"Subscribed to {tracker.instrument} real-time updates")
            print("Press Ctrl+C to stop\n")

            # Keep receiving updates
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\nStopping subscription...")

        except Exception as e:
            print(f"Error: {e}")
        finally:
            if offers_listener:
                offers_listener.unsubscribe()
            try:
                fx.logout()
            except:
                pass

if __name__ == "__main__":
    main()
```

---

## Error Handling

### Common Errors and Solutions

| Error | Cause | Solution |
|-------|-------|----------|
| Login failed | Invalid credentials or connection issue | Check username, password, and URL |
| Instrument not found | Invalid symbol or not available | Verify instrument name in AvailableSymbols.md |
| Connection timeout | Network issues or server problems | Check internet connection, retry login |
| No data returned | Invalid date range or timeframe | Verify date range and instrument availability |

### Robust Error Handling Pattern

```python
def safe_market_data_operation():
    with ForexConnect() as fx:
        try:
            # Login with timeout
            fx.login(
                username="D103537483",
                password="gUy7p",
                url="www.fxcorporate.com/Hosts.jsp",
                connection="Demo"
            )

            # Verify connection
            if not fx.session or not fx.session.session_status == fxcorepy.AO2GSessionStatus.O2GSessionStatus.CONNECTED:
                raise Exception("Failed to establish connection")

            # Perform operations
            # ...

        except Exception as e:
            print(f"Operation failed: {e}")
            # Log error details
        finally:
            # Always attempt logout
            try:
                fx.logout()
            except Exception as logout_error:
                print(f"Logout error: {logout_error}")
```

---

## Best Practices

### 1. Connection Management
- Always use context managers (`with ForexConnect() as fx:`)
- Handle reconnection logic for long-running subscriptions
- Clean up resources in `finally` blocks

### 2. Data Processing
- Validate instrument existence before fetching data
- Check for empty data sets
- Handle timezone conversions properly

### 3. Real-time Subscriptions
- Unsubscribe when done to free resources
- Handle reconnections gracefully
- Implement rate limiting if needed

### 4. Performance Optimization
- Use appropriate timeframes for your use case
- Limit date ranges for historical data
- Cache offer information to avoid repeated lookups

### 5. Security
- Never hardcode credentials in production code
- Use environment variables or secure credential storage
- Rotate credentials periodically

---

## Troubleshooting

### Common Issues

1. **Login Failures**
   - Verify credentials are correct
   - Check URL format: `www.fxcorporate.com/Hosts.jsp`
   - Ensure connection type is "Demo" or "Real"

2. **No Historical Data**
   - Verify instrument is available (check AvailableSymbols.md)
   - Check date range is valid
   - Ensure timeframe is supported

3. **Real-time Updates Not Working**
   - Verify subscription was successful
   - Check instrument symbol matches exactly
   - Ensure callback function is properly defined

4. **Performance Issues**
   - Use appropriate timeframes for your needs
   - Limit date ranges for historical queries
   - Consider using table manager vs non-table manager approach

### Debugging Tips

```python
# Enable verbose logging
import logging
logging.basicConfig(level=logging.DEBUG)

# Check session status
print(f"Session status: {fx.session.session_status}")

# Verify offer information
from forexconnect import Common
offer = Common.get_offer(fx, "EUR/USD")
if offer:
    print(f"Offer ID: {offer.offer_id}")
    print(f"Instrument: {offer.instrument}")
    print(f"Bid: {offer.bid}")
    print(f"Ask: {offer.ask}")
```

---

## Additional Resources

- [ForexConnectAPI Documentation](http://www.fxcodebase.com/wiki/index.php/Category:ForexConnect)
- [FXCM API Wiki](https://apiwiki.fxcorporate.com/)
- [Available Symbols List](AvailableSymbols.md)
- [Example Scripts in Repository](./)

## Support

For technical support:
- Email: api@fxcm.com
- Documentation: https://apiwiki.fxcorporate.com/api/

---

*Document Version: 1.0*
*Last Updated: 2026-01-15*
*Compatible with ForexConnectAPI 1.6.x*
