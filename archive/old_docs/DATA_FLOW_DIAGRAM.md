# ForexConnectAPI Data Flow Diagram

## Historical Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    Historical Data Flow                         │
└─────────────────────────────────────────────────────────────────┘

Client Application (Python Script)
        │
        │ 1. fx.login()
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  ForexConnectAPI Session                        │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Connection: Demo                                       │   │
│  │  URL: www.fxcorporate.com/Hosts.jsp                     │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 2. fx.get_history()
        │    instrument="EUR/USD"
        │    timeframe="H1"
        │    date_from=2026-01-01
        │    date_to=2026-01-15
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  FXCM Trading Servers                           │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Historical Database                                    │   │
│  │  • OHLCV Data (Open, High, Low, Close, Volume)         │   │
│  │  • Tick Data (Bid, Ask)                                 │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 3. Data returned (NumPy structured array)
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Client Application                             │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Processed Data:                                        │   │
│  │  • Display in console                                   │   │
│  │  • Save to CSV file                                     │   │
│  │  • Analyze with pandas                                  │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Real-time Data Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    Real-time Data Flow                          │
└─────────────────────────────────────────────────────────────────┘

Client Application (Python Script)
        │
        │ 1. fx.login()
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  ForexConnectAPI Session                        │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 2. fx.get_table(ForexConnect.OFFERS)
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  OFFERS Table (In-memory)                       │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Instrument | Bid      | Ask      | Time               │   │
│  │  EUR/USD    | 1.08952  | 1.08958  | 10:30:45           │   │
│  │  GBP/USD    | 1.27563  | 1.27569  | 10:30:45           │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 3. Common.subscribe_table_updates()
        │    on_change_callback=price_update_handler
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Table Listener                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Monitors changes in OFFERS table                       │   │
│  │  • Detects bid/ask updates                              │   │
│  │  • Triggers callback on change                          │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 4. Callback triggered on price change
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Price Update Handler                           │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  def on_price_update(row):                              │   │
│  │      if row.instrument == "EUR/USD":                    │   │
│  │          print(f"Bid: {row.bid}, Ask: {row.ask}")       │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
        │
        │ 5. Process and display
        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Real-time Output                               │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  EUR/USD: Bid=1.08952, Ask=1.08958                      │   │
│  │  EUR/USD: Bid=1.08951, Ask=1.08957                      │   │
│  │  EUR/USD: Bid=1.08953, Ask=1.08959                      │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Data Structure Overview

### Historical Data (NumPy Structured Array)

```python
# Each row contains:
{
    'Date': datetime64,      # Timestamp
    'BidOpen': float64,      # Opening bid price
    'BidHigh': float64,      # Highest bid price
    'BidLow': float64,       # Lowest bid price
    'BidClose': float64,     # Closing bid price
    'AskOpen': float64,      # Opening ask price
    'AskHigh': float64,      # Highest ask price
    'AskLow': float64,       # Lowest ask price
    'AskClose': float64,     # Closing ask price
    'Volume': int32          # Trade volume
}
```

### Real-time Data (Table Row)

```python
# Each row contains:
{
    'instrument': str,       # "EUR/USD"
    'bid': float,            # Current bid price
    'ask': float,            # Current ask price
    'high': float,           # Daily high
    'low': float,            # Daily low
    'time': str,             # Timestamp
    'volume': int,           # Volume
    'table_type': int        # Table type identifier
}
```

## Connection Lifecycle

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   LOGOUT    │◄────│ DISCONNECTED│◄────│  CONNECTED  │
└─────────────┘     └─────────────┘     └─────────────┘
       │                  │                  │
       │                  │                  │
       ▼                  ▼                  ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   IDLE      │     │ CONNECTING  │     │ LOGGED IN   │
└─────────────┘     └─────────────┘     └─────────────┘
       ▲                  │                  │
       │                  ▼                  ▼
       └──────────►  fx.login()  ────────────┘
```

## Data Availability

### Market Hours (UTC)
- **Forex markets**: Open 24 hours a day, 5 days a week
- **Weekend**: Closed (Friday 22:00 - Sunday 22:00)
- **Holidays**: Vary by currency pair

### Historical Data Availability
| Timeframe | Typical History |
|-----------|-----------------|
| TICK      | 1-2 weeks       |
| M1        | 1-3 months      |
| H1        | 1-2 years       |
| D1        | 10+ years       |

### Real-time Data
- **Updates**: Continuous during market hours
- **Latency**: ~100-500ms (depends on network)
- **Reliability**: High (with automatic reconnection)

## Error Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                        Error Handling                           │
└─────────────────────────────────────────────────────────────────┘

                    ┌──────────────┐
                    │   Operation  │
                    └──────┬───────┘
                           │
            ┌──────────────┴──────────────┐
            │                             │
            ▼                             ▼
    ┌──────────────┐             ┌──────────────┐
    │   Success    │             │   Exception  │
    └──────┬───────┘             └──────┬───────┘
           │                            │
           ▼                            ▼
    ┌──────────────┐             ┌──────────────┐
    │   Process    │             │   Log Error  │
    │    Data      │             │   Retry/Exit │
    └──────────────┘             └──────────────┘
```

## Performance Considerations

### Historical Data
- **Large datasets**: Use pagination (quotes_count parameter)
- **Time optimization**: Request only needed columns
- **Memory**: Data loaded into NumPy arrays (efficient)

### Real-time Data
- **Callback efficiency**: Keep callback functions lightweight
- **Subscription overhead**: Minimal (table-based updates)
- **Network**: Persistent connection (WebSocket-like)

## Security Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                      Security Architecture                      │
└─────────────────────────────────────────────────────────────────┘

Credentials ──► Secure Storage ──► Application ──► ForexConnectAPI
                                      │                  │
                                      │                  ▼
                                      │         Encrypted Connection
                                      │              (TLS 1.2+)
                                      │                  │
                                      ▼                  ▼
                               Environment        FXCM Trading
                               Variables           Servers
```

## Key Takeaways

1. **Historical Data**: One-time request, returns static dataset
2. **Real-time Data**: Continuous subscription, pushes updates
3. **Connection**: Must be established before any data operations
4. **Error Handling**: Always wrap in try/finally blocks
5. **Cleanup**: Unsubscribe and logout when done

---

*Diagram Version: 1.0*
*Last Updated: 2026-01-15*
