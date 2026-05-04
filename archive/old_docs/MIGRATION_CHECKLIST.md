# ForexConnectAPI Migration Checklist

## Pre-Migration Preparation

### 1. Environment Setup
- [ ] Install ForexConnectAPI SDK (download from http://www.fxcodebase.com/wiki/index.php/Download)
- [ ] Install Python dependencies: `pip install pandas numpy`
- [ ] Set up environment variables (see `.env.example`)
- [ ] Configure demo account credentials: `D103537483` / `gUy7p`

### 2. Code Review
- [ ] Identify all IC Markets REST API endpoints used
- [ ] Document current API call patterns
- [ ] List all instruments traded
- [ ] Review error handling and logging
- [ ] Identify any custom indicators or calculations

## Migration Steps

### 3. Authentication Migration
- [ ] Replace `requests.Session()` with `ForexConnect()` context manager
- [ ] Update login credentials to FXCM format
- [ ] Remove API key/header authentication
- [ ] Add session status callback for connection monitoring

**Before (IC Markets):**
```python
session = requests.Session()
session.headers.update({'Authorization': f'Bearer {api_key}'})
```

**After (FXCM):**
```python
with ForexConnect() as fx:
    fx.login(username="D103537483", password="gUy7p", 
             url="www.fxcorporate.com/Hosts.jsp", connection="Demo")
```

### 4. Historical Data Migration
- [ ] Replace REST GET calls with `fx.get_history()`
- [ ] Update timeframe format (e.g., "1hour" → "H1")
- [ ] Adjust date handling (ForexConnectAPI uses datetime objects)
- [ ] Update data parsing (NumPy structured arrays vs JSON)

**Instrument Naming Changes:**
- [ ] Update "EURUSD" → "EUR/USD"
- [ ] Update "GBPUSD" → "GBP/USD"
- [ ] Update all other instrument symbols with "/" separator

### 5. Real-time Data Migration
- [ ] Replace polling loop with table subscription
- [ ] Implement callback function for price updates
- [ ] Update quote data structure access
- [ ] Remove polling delays (event-driven approach)

**Before (IC Markets - Polling):**
```python
while True:
    response = requests.get('https://api.icmarkets.com/quotes?symbols=EUR/USD')
    quotes = response.json()
    process_quotes(quotes)
    time.sleep(1)
```

**After (FXCM - Event-driven):**
```python
offers_table = fx.get_table(ForexConnect.OFFERS)
subscription = Common.subscribe_table_updates(
    offers_table,
    on_change_callback=price_update_callback
)
```

### 6. Order Management Migration
- [ ] Update order placement methods
- [ ] Map order types (MARKET, LIMIT, STOP, etc.)
- [ ] Update account ID handling
- [ ] Implement order confirmation logic

**Order Type Mapping:**
| IC Markets | ForexConnectAPI |
|------------|-----------------|
| MARKET     | MARKET          |
| LIMIT      | LIMIT           |
| STOP       | STOP            |
| STOP_LIMIT | STOP_LIMIT      |

### 7. Error Handling Migration
- [ ] Update exception types
- [ ] Add connection error handling
- [ ] Implement reconnection logic
- [ ] Update logging format

**Error Type Changes:**
- IC Markets: `requests.exceptions.HTTPError`
- ForexConnectAPI: `Exception` (generic)

### 8. Data Structure Updates
- [ ] Update data parsing logic
- [ ] Handle NumPy structured arrays
- [ ] Update timestamp formatting
- [ ] Adjust numeric precision (5 decimal places for forex)

## Testing

### 9. Unit Testing
- [ ] Test historical data fetching
- [ ] Test real-time subscription
- [ ] Test order placement (demo account only)
- [ ] Test error handling
- [ ] Test connection/disconnection

### 10. Integration Testing
- [ ] Verify data accuracy against IC Markets
- [ ] Test during market hours
- [ ] Test weekend/holiday behavior
- [ ] Verify order execution

### 11. Performance Testing
- [ ] Measure historical data fetch times
- [ ] Test real-time data latency
- [ ] Verify memory usage
- [ ] Test with multiple instruments

## Validation

### 12. Data Accuracy
- [ ] Compare historical data with IC Markets
- [ ] Verify real-time quotes match
- [ ] Test spread calculations
- [ ] Validate order prices

### 13. Functionality
- [ ] Verify all trading strategies work
- [ ] Test risk management logic
- [ ] Validate position sizing
- [ ] Check stop-loss/take-profit placement

### 14. Compliance
- [ ] Verify order routing
- [ ] Test audit trail logging
- [ ] Validate regulatory requirements
- [ ] Review risk disclosures

## Deployment

### 15. Production Preparation
- [ ] Switch from Demo to Real account
- [ ] Update environment variables
- [ ] Set appropriate trade limits
- [ ] Configure monitoring/alerts

### 16. Go-Live Checklist
- [ ] Run in parallel with IC Markets (if needed)
- [ ] Monitor for discrepancies
- [ ] Have rollback plan ready
- [ ] Document all changes

## Post-Migration

### 17. Monitoring
- [ ] Monitor connection stability
- [ ] Track data accuracy
- [ ] Log any errors/issues
- [ ] Review performance metrics

### 18. Optimization
- [ ] Optimize data fetching
- [ ] Reduce memory usage
- [ ] Improve callback efficiency
- [ ] Add caching if needed

## Quick Reference

### Common Issues and Solutions

| Issue | Solution |
|-------|----------|
| "Instrument not found" | Check symbol format (use "EUR/USD" not "EURUSD") |
| "Login failed" | Verify credentials and URL format |
| "No data returned" | Check market hours and date range |
| "Connection lost" | Implement reconnection logic |
| "Order rejected" | Check account balance and margin |

### Key Files Created
- `get_eur_usd_history.py` - Historical data fetching
- `subscribe_eur_usd_ticks.py` - Real-time subscription
- `demo_market_data.py` - Comprehensive demo
- `config.py` - Configuration management
- `migration_template.py` - Migration reference
- `.env.example` - Environment template

## Support Resources
- ForexConnectAPI Documentation: http://www.fxcodebase.com/wiki/index.php/Category:ForexConnect
- FXCM API Wiki: https://apiwiki.fxcorporate.com/
- Support Email: api@fxcm.com

---
*Document Version: 1.0*
*Last Updated: 2026-01-15*
