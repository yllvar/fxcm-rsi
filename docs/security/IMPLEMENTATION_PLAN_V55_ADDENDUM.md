# Implementation Plan - v5.5 Addendum

**Date:** April 25, 2026  
**Version:** 1.1

---

## Overview

This addendum confirms that the security implementation plan targets only the API application and has **zero impact** on the live trading logic (v5.5).

---

## v5.5 Trading Logic Awareness

The current live trading uses version v5.5 (Hybrid Approach v5.5) deployed on Railway.

### v5.5 Key Changes
- Entry distance filter now uses `abs()` formula (lines 983, 1008)
- Filter value: 30 pips
- Check interval: 10 seconds

---

## Implementation Impact Analysis

### Files That Can Be Modified Safely

| Component | File | Can Modify? | Affects Live Trading? |
|-----------|------|-----------|---------------------|
| Configuration | `config.py` | ✅ YES | ❌ NO - Not imported by live_trading.py |
| API Core | `app/core/config.py` | ✅ YES | ❌ NO |
| API Main | `app/main.py` | ✅ YES | ❌ NO |
| API Auth | `app/api/v1/endpoints/auth.py` | ✅ YES | ❌ NO |
| API Subscriptions | `app/api/v1/endpoints/subscriptions.py` | ✅ YES | ❌ NO |
| API Orders | `app/api/v1/endpoints/orders.py` | ✅ YES | ❌ NO |
| API Market Data | `app/api/v1/endpoints/market_data.py` | ✅ YES | ❌ NO |
| Live Trading | `live_trading_production.py` | ❌ **DO NOT MODIFY** | N/A |

---

## Implementation Scope

All Phase 0 security fixes target the **FastAPI API application only**:

| Phase | Task | Target | Impact on v5.5 |
|-------|------|--------|----------------|
| P0-1 | Remove hardcoded credentials | `config.py`, API configs | ❌ NO - Different file |
| P0-2 | Secure JWT secret | `app/core/config.py` | ❌ NO - API only |
| P0-3 | CORS restriction | `app/main.py` | ❌ NO - API only |
| P0-4 | Disable debug endpoints | `app/main.py` | ❌ NO - API only |

### Cross-Component Dependencies

```
live_trading_production.py (v5.5)
    │
    ├── forexconnect SDK (external)
    ├── config.py (shared - but NOT imported by live_trading.py)
    │
    └── Railway environment variables
        │
        └─► Security fixes target app/ only
             │
             ├── app/core/config.py
             ├── app/main.py  
             └── app/api/v1/endpoints/*.py
```

---

## Verification Strategy

After implementing security fixes:

1. **Test API app independently** - All security fixes should work
2. **Verify live trading continues** - No changes to live_trading.py
3. **Check Railway logs** - Trading logic unchanged
4. **Confirm API app secured** - FastAPI endpoints protected

---

## v5.5 - Trading Parameter Reference

For reference during implementation:

| Parameter | Value | Location |
|-----------|-------|----------|
| Strategy Version | v5.5 | Line 3 |
| MAX_ENTRY_DISTANCE_PIPS | 30 | Line 187 |
| CHECK_INTERVAL | 10 | Line 147 |
| MIN_SL_PIPS | 25 | Line 139 |
| ATR_SL_MULTIPLIER | 1.5 | Line 141 |

---

## Document Location

Main security documents updated with v5.5 awareness:

- `docs/security/SECURITY_AUDIT_REPORT.md` - Base report
- `docs/security/SECURITY_AUDIT_REPORT_V55_ADDENDUM.md` - v5.5 addendum (this file)
- `THREAT_MODEL.md` - No changes needed

---

**Document Version:** 1.1  
**Last Updated:** April 25, 2026