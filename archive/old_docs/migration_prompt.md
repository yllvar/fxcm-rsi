# Migration Prompt: IC Markets REST API to ForexConnectAPI

## Overview

This prompt guides a coding agent to migrate existing trading systems from IC Markets REST API to ForexConnectAPI for FXCM brokerage services.

## Migration Objectives

1. Replace IC Markets REST API calls with ForexConnectAPI methods
2. Maintain existing trading logic and strategies
3. Update authentication mechanism
4. Adapt data fetching patterns (historical and real-time)
5. Preserve error handling and logging

## Current Implementation (IC Markets REST API)

### Typical IC Markets REST API Patterns:

```python
# Authentication
import requests
session = requests.Session()
session.headers.update({'Authorization': f'Bearer {api_key}'})

# Historical data
response = session.get(
    f'https://api.icmarkets.com/history?symbol={symbol}&resolution={timeframe}'
)

# Real-time quotes
response = session.get(
    f'https://api.icmarkets.com/quotes?symbols={symbols}'
)

# Place order
order_data = {
    'symbol': 'EUR/USD',
    'side': 'BUY',
    'volume': 1000,
    'price': 1.0895
}
response = session.post('https://api.icmarkets.com/orders', json=order_data)
```

## ForexConnectAPI Migration Guide

### 1. Installation and Setup

**ForexConnectAPI Installation:**
```bash
# Download ForexConnectAPI SDK from:
# http://www.fxcodebase.com/wiki/index.php/Download

# Install the wheel file (platform-specific)
pip install forexconnect-1.6.5-py3-none-any.whl
```

**Key Dependencies:**
- `forexconnect` (ForexConnectAPI SDK)
- `pandas` (for data manipulation)
- `numpy` (for numerical operations)

### 2. Authentication Changes

**IC Markets (REST):**
```python
api_key = "your_api_key"
headers = {'Authorization': f'Bearer {api_key}'}
```

**ForexConnectAPI:**
```python
from forexconnect import ForexConnect

with ForexConnect() as fx:
    fx.login(
        username="D103537483",  # Your FXCM username
        password="gUy7p",       # Your FXCM password
        url="www.fxcorporate.com/Hosts.jsp",
        connection="Demo",      # Use "Real" for live account
        session_id=None,
        pin=None
    )
```

### 3. Historical Data Migration

**IC Markets REST:**
```python
# GET /history
response = requests.get(
    f'https://api.icmarkets.com/history?symbol=EUR/USD&resolution=H1&count=100'
)
data = response.json()
```

**ForexConnectAPI:**
```python
from forexconnect import ForexConnect
import datetime

with ForexConnect() as fx:
    fx.login(username="D103537483", password="gUy7p", 
             url="www.fxcorporate.com/Hosts.jsp", connection="Demo")
    
    # Define date range
    date_to = datetime.datetime.now()
    date_from = date_to - datetime.timedelta(days=7)
    
    # Fetch historical data
    history = fx.get_history(
        instrument="EUR/USD",
        timeframe="H1",
        date_from=date_from,
        date_to=date_to,
        quotes_count=100
    )
    
    # Access data
    for row in history:
        print(f"Date: {row['Date']}, Open: {row['BidOpen']}, "
              f"High: {row['BidHigh']}, Low: {row['BidLow']}, "
              f"Close: {row['BidClose']}, Volume: {row['Volume']}")
```

**Timeframe Mapping:**
| IC Markets | ForexConnectAPI |
|------------|-----------------|
| 1min       | M1              |
| 5min       | M5              |
| 15min      | M15             |
| 30min      | M30             |
| 1hour      | H1              |
| 4hour      | H4              |
| 1day       | D1              |
| 1week      | W1              |
| 1month     | MN1             |

### 4. Real-time Quotes Migration

**IC Markets REST:**
```python
# Polling quotes
while True:
    response = requests.get(
        'https://api.icmarkets.com/quotes?symbols=EUR/USD,GBP/USD'
    )
    quotes = response.json()
    process_quotes(quotes)
    time.sleep(1)  # Polling interval
```

**ForexConnectAPI (Event-driven):**
```python
from forexconnect import ForexConnect, fxcorepy, Common

class PriceListener:
    def __init__(self):
        self.quotes = {}
    
    def on_price_update(self, table_listener, row_id, row):
        if row.table_type == fxcorepy.O2GTableType.OFFERS:
            symbol = row.instrument
            bid = getattr(row, 'bid', None)
            ask = getattr(row, 'ask', None)
            
            if bid and ask:
                self.quotes[symbol] = {
                    'bid': bid,
                    'ask': ask,
                    'timestamp': getattr(row, 'time', '')
                }
                print(f"{symbol}: Bid={bid:.5f}, Ask={ask:.5f}")

# Subscribe to real-time updates
with ForexConnect() as fx:
    fx.login(username="D103537483", password="gUy7p", 
             url="www.fxcorporate.com/Hosts.jsp", connection="Demo")
    
    listener = PriceListener()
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
        offers_listener.unsubscribe()
```

### 5. Order Placement Migration

**IC Markets REST:**
```python
order_data = {
    'symbol': 'EUR/USD',
    'side': 'BUY',
    'volume': 1000,
    'type': 'MARKET',
    'price': None  # For market orders
}
response = requests.post(
    'https://api.icmarkets.com/orders',
    json=order_data,
    headers={'Authorization': f'Bearer {api_key}'}
)
```

**ForexConnectAPI:**
```python
from forexconnect import ForexConnect, fxcorepy, Common

with ForexConnect() as fx:
    fx.login(username="D103537483", password="gUy7p", 
             url="www.fxcorporate.com/Hosts.jsp", connection="Demo")
    
    # Get account and offer information
    account = Common.get_account(fx, "account_id")  # Replace with actual account ID
    offer = Common.get_offer(fx, "EUR/USD")
    
    # Create market order
    request = fx.create_order_request(
        command=fxcorepy.Constants.Commands.CREATE_ORDER,
        order_type=fxcorepy.Constants.Orders.MARKET,
        BUY_SELL=fxcorepy.Constants.BUY,  # or SELL
        ACCOUNT_ID=account.account_id,
        OFFER_ID=offer.offer_id,
        RATE=offer.bid,  # Current bid price
        AMOUNT=1000  # Trade size
    )
    
    # Send order
    response = fx.send_request(request)
    order_id = response.order_id
    print(f"Order placed: {order_id}")
```

### 6. Error Handling Migration

**IC Markets REST:**
```python
try:
    response = requests.get(url, headers=headers)
    response.raise_for_status()
    data = response.json()
except requests.exceptions.HTTPError as e:
    print(f"HTTP Error: {e}")
except requests.exceptions.RequestException as e:
    print(f"Request Error: {e}")
```

**ForexConnectAPI:**
```python
try:
    with ForexConnect() as fx:
        fx.login(username="D103537483", password="gUy7p", 
                 url="www.fxcorporate.com/Hosts.jsp", connection="Demo")
        
        # Your trading logic here
        
except Exception as e:
    print(f"ForexConnect Error: {e}")
finally:
    try:
        fx.logout()
    except:
        pass
```

### 7. Data Structure Comparison

**IC Markets REST Response:**
```json
{
  "symbol": "EUR/USD",
  "bid": 1.08952,
  "ask": 1.08958,
  "timestamp": "2026-01-15T10:30:45Z"
}
```

**ForexConnectAPI Response:**
```python
# Historical data (NumPy structured array)
{
    'Date': numpy.datetime64('2026-01-15T10:00:00'),
    'BidOpen': 1.08952,
    'BidHigh': 1.09015,
    'BidLow': 1.08891,
    'BidClose': 1.08985,
    'Volume': 12345
}

# Real-time data (Table row)
{
    'instrument': 'EUR/USD',
    'bid': 1.08952,
    'ask': 1.08958,
    'time': '2026-01-15 10:30:45'
}
```

### 8. Key Points to Remember

#### A. Connection Management
- ForexConnectAPI uses persistent connections (not stateless like REST)
- Always use context managers (`with ForexConnect() as fx:`)
- Login once, perform multiple operations, then logout

#### B. Data Formats
- Historical data returned as NumPy structured arrays
- Real-time data via table subscriptions (event-driven)
- No JSON parsing required

#### C. Market Hours
- Forex markets: 24 hours a day, 5 days a week
- Closed weekends (Friday 22:00 - Sunday 22:00 UTC)
- Historical data availability varies by timeframe

#### D. Instrument Naming
- FXCM uses "EUR/USD" format (with slash)
- IC Markets may use "EURUSD" format (no slash)
- Update all instrument references

#### E. Order Types
| IC Markets | ForexConnectAPI |
|------------|-----------------|
| MARKET     | MARKET          |
| LIMIT      | LIMIT           |
| STOP       | STOP            |
| STOP_LIMIT | STOP_LIMIT      |

### 9. Migration Checklist

- [ ] Update authentication mechanism
- [ ] Replace REST API calls with ForexConnectAPI methods
- [ ] Update instrument naming conventions
- [ ] Adapt historical data fetching
- [ ] Implement real-time subscription pattern
- [ ] Update order placement logic
- [ ] Test error handling
- [ ] Verify data accuracy
- [ ] Update configuration files
- [ ] Document changes

### 10. Example Migration Script

```python
"""
IC Markets to ForexConnectAPI Migration Template

This script demonstrates how to migrate common IC Markets REST API
operations to ForexConnectAPI.
"""

import datetime
import time
from forexconnect import ForexConnect, fxcorepy, Common


class ForexConnectWrapper:
    """Wrapper class to mimic IC Markets REST API interface"""
    
    def __init__(self, username, password):
        self.username = username
        self.password = password
        self.fx = None
    
    def connect(self):
        """Establish connection to FXCM"""
        self.fx = ForexConnect()
        self.fx.login(
            username=self.username,
            password=self.password,
            url="www.fxcorporate.com/Hosts.jsp",
            connection="Demo"
        )
        return self
    
    def __enter__(self):
        return self.connect()
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fx:
            self.fx.logout()
    
    def get_historical_data(self, symbol, timeframe, count=100):
        """Get historical data (replaces IC Markets /history endpoint)"""
        # Map timeframe
        timeframe_map = {
            '1min': 'M1',
            '5min': 'M5',
            '15min': 'M15',
            '30min': 'M30',
            '1hour': 'H1',
            '4hour': 'H4',
            '1day': 'D1',
            '1week': 'W1',
            '1month': 'MN1'
        }
        
        tf = timeframe_map.get(timeframe, timeframe)
        
        # Calculate date range
        date_to = datetime.datetime.now()
        days_back = count * (1/24 if 'H' in tf else 1)
        date_from = date_to - datetime.timedelta(days=days_back)
        
        # Fetch data
        history = self.fx.get_history(
            instrument=symbol,
            timeframe=tf,
            date_from=date_from,
            date_to=date_to,
            quotes_count=count
        )
        
        # Convert to list of dicts (IC Markets format)
        data = []
        for row in history:
            data.append({
                'symbol': symbol,
                'timestamp': str(row['Date']),
                'open': row['BidOpen'],
                'high': row['BidHigh'],
                'low': row['BidLow'],
                'close': row['BidClose'],
                'volume': row['Volume']
            })
        
        return data
    
    def get_quote(self, symbol):
        """Get current quote (replaces IC Markets /quotes endpoint)"""
        offer = Common.get_offer(self.fx, symbol)
        if offer:
            return {
                'symbol': symbol,
                'bid': offer.bid,
                'ask': offer.ask,
                'timestamp': getattr(offer, 'time', '')
            }
        return None
    
    def place_order(self, symbol, side, volume, order_type='MARKET', price=None):
        """Place order (replaces IC Markets /orders endpoint)"""
        account = Common.get_account(self.fx, "account_id")  # Replace with actual ID
        offer = Common.get_offer(self.fx, symbol)
        
        if not account or not offer:
            raise Exception("Account or instrument not found")
        
        # Create order request
        request = self.fx.create_order_request(
            command=fxcorepy.Constants.Commands.CREATE_ORDER,
            order_type=order_type.upper(),
            BUY_SELL=fxcorepy.Constants.BUY if side.upper() == 'BUY' else fxcorepy.Constants.SELL,
            ACCOUNT_ID=account.account_id,
            OFFER_ID=offer.offer_id,
            RATE=price if price else (offer.bid if side.upper() == 'BUY' else offer.ask),
            AMOUNT=volume
        )
        
        # Send order
        response = self.fx.send_request(request)
        return {
            'order_id': response.order_id,
            'status': 'submitted'
        }


# Usage Example
if __name__ == "__main__":
    # Initialize with your credentials
    with ForexConnectWrapper("D103537483", "gUy7p") as api:
        # Get historical data
        history = api.get_historical_data("EUR/USD", "1hour", count=50)
        print(f"Retrieved {len(history)} historical bars")
        
        # Get current quote
        quote = api.get_quote("EUR/USD")
        if quote:
            print(f"EUR/USD: Bid={quote['bid']:.5f}, Ask={quote['ask']:.5f}")
        
        # Place order (uncomment to use)
        # order = api.place_order("EUR/USD", "BUY", 1000)
        # print(f"Order placed: {order['order_id']}")
```

## Additional Resources

- **ForexConnectAPI Documentation**: http://www.fxcodebase.com/wiki/index.php/Category:ForexConnect
- **FXCM API Wiki**: https://apiwiki.fxcorporate.com/
- **Available Symbols**: See `AvailableSymbols.md` in this repository
- **Implementation Examples**: See `get_eur_usd_history.py` and `subscribe_eur_usd_ticks.py`

## Support

For technical issues:
- Email: api@fxcm.com
- FXCM API Support Portal: https://apiwiki.fxcorporate.com/

---
*Document Version: 1.0*
*Last Updated: 2026-01-15*
