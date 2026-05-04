# EUR/USD Market Data Quick Start Guide

This guide provides step-by-step instructions for fetching EUR/USD market data using ForexConnectAPI with your demo account (D103537483).

## Prerequisites

1. **Python 3.7+** installed
2. **ForexConnectAPI package** installed:
   ```bash
   pip install forexconnect
   ```
3. **EULA signed** with FXCM (confirmed)
4. **Demo account credentials**:
   - Username: D103537483
   - Password: gUy7p
   - URL: www.fxcorporate.com/Hosts.jsp
   - Connection: Demo

## Quick Start Examples

### 1. Fetch Historical EUR/USD Data

Create a file `get_eur_usd_history.py`:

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
            print("✓ Connected to FXCM")

            # Define time range (last 7 days)
            date_to = datetime.datetime.now()
            date_from = date_to - datetime.timedelta(days=7)

            # Fetch 1-hour historical data
            print("Fetching EUR/USD historical data...")
            history = fx.get_history(
                instrument="EUR/USD",
                timeframe="H1",
                date_from=date_from,
                date_to=date_to
            )

            # Display results
            print(f"\nRetrieved {len(history)} hourly bars:")
            print("-" * 80)
            print("Date              | Open    | High    | Low     | Close   | Volume")
            print("-" * 80)

            for i, row in enumerate(history[:10]):  # Show first 10 bars
                date_str = str(row['Date'])[:19]
                print(f"{date_str} | {row['BidOpen']:7.5f} | {row['BidHigh']:7.5f} | "
                      f"{row['BidLow']:7.5f} | {row['BidClose']:7.5f} | {row['Volume']:6}")

            if len(history) > 10:
                print(f"... and {len(history) - 10} more bars")

        except Exception as e:
            print(f"✗ Error: {e}")
        finally:
            try:
                fx.logout()
                print("✓ Disconnected from FXCM")
            except:
                pass

if __name__ == "__main__":
    get_eur_usd_history()
```

**Run it:**
```bash
python get_eur_usd_history.py
```

**Expected Output:**
```
✓ Connected to FXCM
Fetching EUR/USD historical data...

Retrieved 168 hourly bars:
--------------------------------------------------------------------------------
Date              | Open    | High    | Low     | Close   | Volume
--------------------------------------------------------------------------------
2026-01-08 00:00:00 | 1.08952 | 1.09015 | 1.08891 | 1.08985 |  12345
2026-01-08 01:00:00 | 1.08985 | 1.09023 | 1.08934 | 1.09012 |  15678
...
✓ Disconnected from FXCM
```

### 2. Subscribe to Real-time EUR/USD Prices

Create a file `subscribe_eur_usd_ticks.py`:

```python
import time
from forexconnect import ForexConnect, fxcorepy, Common

class EURUSDPriceListener:
    def __init__(self):
        self.update_count = 0

    def on_price_update(self, table_listener, row_id, row):
        """Callback for price updates"""
        # Check if this is EUR/USD in the OFFERS table
        if (row.table_type == fxcorepy.O2GTableType.OFFERS and 
            row.instrument == "EUR/USD"):
            
            bid = getattr(row, 'bid', None)
            ask = getattr(row, 'ask', None)
            
            if bid is not None and ask is not None:
                self.update_count += 1
                print(f"EUR/USD #{self.update_count}: Bid={bid:.5f}, Ask={ask:.5f}")

def subscribe_to_eur_usd():
    listener = EURUSDPriceListener()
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
            print("✓ Connected to FXCM")
            print("✓ Subscribing to EUR/USD real-time updates")
            print("Press Ctrl+C to stop\n")

            # Get OFFERS table and subscribe
            offers_table = fx.get_table(ForexConnect.OFFERS)
            offers_listener = Common.subscribe_table_updates(
                offers_table,
                on_change_callback=listener.on_price_update
            )

            # Keep receiving updates
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("\n✓ Stopping subscription...")

        except Exception as e:
            print(f"✗ Error: {e}")
        finally:
            if offers_listener:
                offers_listener.unsubscribe()
            try:
                fx.logout()
                print("✓ Disconnected from FXCM")
            except:
                pass

if __name__ == "__main__":
    subscribe_to_eur_usd()
```

**Run it:**
```bash
python subscribe_eur_usd_ticks.py
```

**Expected Output:**
```
✓ Connected to FXCM
✓ Subscribing to EUR/USD real-time updates
Press Ctrl+C to stop

EUR/USD #1: Bid=1.08952, Ask=1.08958
EUR/USD #2: Bid=1.08951, Ask=1.08957
EUR/USD #3: Bid=1.08953, Ask=1.08959
...
```

## Data Types Explained

### Historical Data (OHLCV)

| Field | Description | Example |
|-------|-------------|---------|
| `Date` | Timestamp of bar | 2026-01-15 10:00:00 |
| `BidOpen` | Opening bid price | 1.08952 |
| `BidHigh` | Highest bid price | 1.09015 |
| `BidLow` | Lowest bid price | 1.08891 |
| `BidClose` | Closing bid price | 1.08985 |
| `Volume` | Number of trades | 12345 |

### Real-time Data (Tick)

| Field | Description | Example |
|-------|-------------|---------|
| `Bid` | Current bid price | 1.08952 |
| `Ask` | Current ask price | 1.08958 |
| `Time` | Update timestamp | 2026-01-15 10:30:45 |

## Timeframe Options

| Code | Description | Use Case |
|------|-------------|----------|
| `M1` | 1-minute bars | High-frequency trading |
| `M5` | 5-minute bars | Short-term analysis |
| `M15` | 15-minute bars | Day trading |
| `H1` | 1-hour bars | Swing trading |
| `H4` | 4-hour bars | Medium-term analysis |
| `D1` | Daily bars | Long-term analysis |
| `TICK` | Tick data | Real-time monitoring |

## Troubleshooting

### Problem: "Login failed"
**Solution:** Verify your credentials and ensure the URL is correct:
```python
# Correct URL format
url="www.fxcorporate.com/Hosts.jsp"
```

### Problem: "No data returned"
**Solution:** 
1. Check if EUR/USD is available during market hours
2. Verify date range is within available history
3. Try a different timeframe

### Problem: "Real-time updates not showing"
**Solution:**
1. Ensure market is open ( Forex markets are open 24/5 )
2. Check that you're subscribed to the correct instrument
3. Verify the callback function is properly defined

## Next Steps

1. **Explore more instruments**: Use `AvailableSymbols.md` to find other symbols
2. **Add CSV export**: Save historical data to files
3. **Implement trading logic**: Use market data for decision making
4. **Add error handling**: Make scripts more robust

## Quick Reference

```python
# Fetch historical data
history = fx.get_history("EUR/USD", "H1", date_from, date_to)

# Get current price
from forexconnect import Common
offer = Common.get_offer(fx, "EUR/USD")
print(f"Bid: {offer.bid}, Ask: {offer.ask}")

# Subscribe to real-time updates
offers_table = fx.get_table(ForexConnect.OFFERS)
listener = Common.subscribe_table_updates(offers_table, on_change_callback=callback)
```

## Support

- **Documentation**: See `MARKET_DATA_FETCHING.md` for detailed API reference
- **Email**: api@fxcm.com
- **FXCM API Wiki**: https://apiwiki.fxcorporate.com/

---

*Quick Start Guide Version: 1.0*
*Last Updated: 2026-01-15*
