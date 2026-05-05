# v5.10.3 Implementation Plan
**LIVE TRADING - Weekend/Market Hours Protection**
**Last Updated:** 2026-05-02
**Status:** PLANNING
---
## 1. Problem Statement

### Current Issues (v5.10.2)
| Issue | Error | Impact |
|-------|-------|--------|
| Weekend trading | `get_table` AttributeError | High - Bot crashes |
| Market closed | `PriceHistoryCommunicator is not ready` | High - No data |
| No API response | None responses not handled | Medium - Errors logged |
| Resource waste | Running but doing nothing | Low - Inefficient |

### Root Causes
1. No market hours check before API calls
2. No graceful handling for None responses
3. No weekend detection
4. No early return when market closed

---
## 2. Solution Overview

### v5.10.3 Architecture
```
check_signals()
    ├─ is_market_open() → return if False
    ├─ get_offers() → handle None
    ├─ get_historical() → handle None
    └─ place_order() → handle None
```

### Key Features
1. **Market Hours Detection**: 22:00 UTC (Fri) - 21:00 UTC (Fri)
2. **Weekend Protection**: Skip all trading on Sat/Sun
3. **Graceful None Handling**: Check before every API call
4. **Clean State Machine**: OPEN → CLOSED → OPEN transitions

---
## 3. Implementation Details

### 3.1 New Constants (lines ~155)
```python
# v5.10.3: Market hours (UTC)
MARKET_OPEN_UTC = 22  # 10 PM UTC (start of trading week)
MARKET_CLOSE_UTC = 21  # 9 PM UTC (end of trading week)
TRADING_DAYS = [0, 1, 2, 3, 4]  # Mon-Fri (0=Mon)
WEEKEND_DAYS = [5, 6]  # Sat, Sun
```

### 3.2 New Function: is_market_open()

```python
def is_market_open(self) -> bool:
    """Check if market is open for trading"""
    current_utc = datetime.utcnow()
    current_hour = current_utc.weekday()
    current_minute = current_utc.hour
    
    # Weekend = closed
    if current_hour in WEEKEND_DAYS:
        logger.info(f"Market closed (weekend), skipping")
        return False
    
    # Friday after 9 PM = closed
    if current_hour == 4 and current_minute >= MARKET_CLOSE_UTC:
        logger.info(f"Market closed (Friday evening), skipping")
        return False
    
    # Monday before 10 AM = closed
    if current_hour == 0 and current_minute < MARKET_OPEN_UTC:
        logger.info(f"Market closed (Monday morning), skipping")
        return False
    
    return True
```

### 3.3 Guard in check_signals()

```python
def check_signals(self):
    # v5.10.3: Check market hours FIRST
    if not self.is_market_open():
        return []
```

### 3.4 None Handling for get_offer()

```python
offer = self.get_offer(instrument)
if offer is None:
    logger.warning(f"{instrument}: Offer unavailable")
    continue
```

### 3.5 None Handling for get_historical_data()

```python
df_h4 = self.get_historical_data(instrument, 'H4', days=10)
if df_h4 is None or len(df_h4) < 30:
    logger.warning(f"{instrument}: Historical data unavailable")
    continue
```

---
## 4. Testing

### Unit Tests for is_market_open()
| Test Case | Expected |
|----------|----------|
| Monday 10:00 UTC | True |
| Tuesday 18:00 UTC | True |
| Friday 20:00 UTC | True |
| Friday 21:00 UTC | False |
| Saturday 10:00 UTC | False |
| Sunday 10:00 UTC | False |
| Monday 09:00 UTC | False |

---
## 5. Deployment

1. Add constants
2. Add is_market_open() function
3. Add guards in check_signals()
4. Test locally
5. Deploy to Railway
6. Verify no errors on next Monday

---
## 6. Risk Assessment: LOW

- Simple time check
- No complex logic
- Easy to test
- Fast rollback if needed

---
**Version:** 1.0 | **Status:** PLANNING | **Target:** v5.10.3