# Security Implementation Plan

**Project:** FXCM Trading Platform API  
**Document Type:** Remediation Roadmap  
**Date:** April 21, 2026  
**Version:** 1.1 (Updated: April 25, 2026)

---

## Implementation Status

| Phase | Status | Completed Date |
|-------|--------|-----------------|
| P0-1: Credentials | ⚠️ NOT IMPLEMENTED | N/A - Intentional for live trading |
| P0-2: JWT Secret | ✅ COMPLETED | April 25, 2026 |
| P0-3: CORS | ✅ COMPLETED | April 25, 2026 |
| P0-4: Debug | ✅ COMPLETED | April 25, 2026 |
| P1-1: Token Blacklist | ⏳ PENDING | - |
| P1-2: Token Expiry | ✅ COMPLETED | April 25, 2026 |
| P1-3: Payment | ✅ COMPLETED | April 25, 2026 |

---

## 1. Overview

This document outlines the prioritized implementation plan for addressing security vulnerabilities identified in the Security Audit Report. The plan is organized into phases based on severity and dependency relationships.

### Goals

- Resolve all Critical (P1) vulnerabilities before production deployment
- Address High (P2) vulnerabilities within 2 weeks
- Complete Medium (P3) and Low (P4) fixes within 1 month
- Establish secure-by-default architecture

---

## 2. Phase 0: Immediate Actions (Before ANY Deployment)

**Timeline:** 0-2 hours  
**Total Effort:** 4-6 hours

These fixes MUST be completed before the next deployment to production.

### P0-1: Remove Hardcoded Credentials

| Attribute | Value |
|-----------|-------|
| **Priority** | P0 - CRITICAL |
| **Severity** | Critical |
| **Effort** | Small (1 hour) |
| **Risk if Delayed** | Immediate account compromise |
| **Dependencies** | None |

**Files to Modify:**

- `config.py` (lines 27-42)
- `live_trading_production.py` (lines 188-191)
- `app/api/v1/endpoints/market_data.py` (lines 122-125)

**Implementation:**

```python
# config.py - Remove all default fallbacks

def get_demo_config() -> FXCMConfig:
    """Get demo account configuration - requires environment variables"""
    username = os.environ.get('FXCM_USERNAME')
    password = os.environ.get('FXCM_PASSWORD')
    
    if not username or not password:
        raise ValueError(
            "FXCM_USERNAME and FXCM_PASSWORD environment variables are required. "
            "Set them before starting the application."
        )
    
    return FXCMConfig(
        username=username,
        password=password,
        url=os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
        connection="Demo"
    )
```

```python
# Add startup validation to live_trading_production.py
def validate_environment():
    """Validate required environment variables"""
    required = ['FXCM_USER_ID', 'FXCM_PASSWORD']
    missing = [var for var in required if not os.environ.get(var)]
    
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}\n"
            "Please set them before running the application."
        )

# Call at startup
validate_environment()
```

**Verification Steps:**

1. Start application without env vars - should fail immediately
2. Start with valid env vars - should work
3. Check logs - no credentials visible

---

### P0-2: Secure JWT Secret Key

| Attribute | Value |
|-----------|-------|
| **Priority** | P0 - CRITICAL |
| **Severity** | Critical |
| **Effort** | Small (1 hour) |
| **Risk if Delayed** | Complete account takeover |
| **Dependencies** | None |

**Files to Modify:**

- `app/core/config.py` (line 32)

**Implementation:**

```python
# app/core/config.py - Secure secret key handling

def get_secret_key() -> str:
    """Get JWT secret key with production enforcement"""
    import secrets
    
    key = os.environ.get('SECRET_KEY')
    environment = os.environ.get('ENVIRONMENT', 'development')
    
    if environment == 'production':
        if not key or len(key) < 32:
            raise ValueError(
                "SECRET_KEY environment variable is required in production. "
                "Minimum 32 characters.\n"
                "Generate with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return key
    
    # Development fallback
    if not key:
        warnings.warn(
            "SECRET_KEY not set - using insecure default for DEVELOPMENT only",
            UserWarning
        )
        return "dev-only-insecure-key-change-in-production-123"
    
    return key

class Settings(BaseSettings):
    SECRET_KEY: str = Field(default_factory=get_secret_key)
    # ... rest of config
```

**Verification Steps:**

1. Start production without SECRET_KEY - should fail
2. Start production with weak key (<32 chars) - should fail
3. Start with valid 32+ char key - should work
4. Check logs - no weak keys visible

---

### P0-3: CORS Restriction

| Attribute | Value |
|-----------|-------|
| **Priority** | P0 - CRITICAL |
| **Severity** | High |
| **Effort** | Small (30 minutes) |
| **Risk if Delayed** | Cross-origin attacks |
| **Dependencies** | None |

**Files to Modify:**

- `app/core/config.py` (lines 25-29)
- `app/main.py` (lines 72-78)

**Implementation:**

```python
# app/core/config.py

class Settings(BaseSettings):
    # Remove default CORS origins - require explicit configuration
    BACKEND_CORS_ORIGINS: List[str] = Field(default_factory=list)
    
    # Add new config option
    CORS_ALLOW_CREDENTIALS: bool = True
    
    @validator("BACKEND_CORS_ORIGINS", pre=True)
    def validate_cors_origins(cls, v):
        if not v:
            return []
        if isinstance(v, str):
            origins = [i.strip() for i in v.split(",")]
        else:
            origins = list(v)
        
        # Warn about wildcard in production
        environment = os.environ.get('ENVIRONMENT', 'development')
        if environment == 'production':
            for origin in origins:
                if origin == '*' or 'yourdomain' in origin.lower():
                    raise ValueError(
                        f"Invalid CORS origin in production: {origin}. "
                        "Use exact domain names, not wildcards or placeholders."
                    )
        return origins
```

```python
# app/main.py - Strict CORS in production
from app.core.config import settings

if settings.ENVIRONMENT == 'production':
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )
else:
    # Development: allow all
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
```

**Verification Steps:**

1. Check production config - no wildcard origins
2. Check production config - no "yourdomain.com"
3. Test CORS headers in production - only exact origins allowed

---

### P0-4: Disable Debug Endpoints in Production

| Attribute | Value |
|-----------|-------|
| **Priority** | P0 - CRITICAL |
| **Severity** | Low |
| **Effort** | Small (15 minutes) |
| **Risk if Delayed** | Information disclosure |
| **Dependencies** | None |

**Files to Modify:**

- `app/main.py` (lines 60-69)

**Implementation:**

```python
# app/main.py
app = FastAPI(
    title="FXCM Trading Platform API",
    description="Full-featured Forex Trading API powered by FXCM ForexConnect",
    version="1.0.0",
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
    openapi_url="/openapi.json" if settings.ENVIRONMENT != "production" else None,
    lifespan=lifespan
)
```

---

## 3. Phase 1: Authentication & Authorization (Week 1)

**Timeline:** Week 1  
**Total Effort:** 16-20 hours

### P1-1: Token Blacklist Implementation

| Attribute | Value |
|-----------|-------|
| **Priority** | P1 - HIGH |
| **Severity** | High |
| **Effort** | Medium (6 hours) |
| **Risk if Delayed** | Extended attack window |
| **Dependencies** | P0-2 (JWT Secret) |

**Files to Create:**

- `app/core/token_manager.py` (new)

**Files to Modify:**

- `app/api/v1/endpoints/auth.py` (logout endpoint)
- `app/core/security.py` (add token validation)

**Implementation Steps:**

1. Create Redis-backed token blacklist
2. Modify logout to add token to blacklist
3. Add middleware to check blacklist on each request
4. Handle refresh token invalidation

```python
# app/core/token_manager.py
import redis.asyncio as redis
from datetime import datetime, timedelta
from typing import Optional

class TokenBlacklist:
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self._redis: Optional[redis.Redis] = None
    
    async def _get_redis(self) -> redis.Redis:
        if not self._redis:
            self._redis = await redis.from_url(self.redis_url)
        return self._redis
    
    async def add_to_blacklist(self, token: str, expiry_seconds: int = 604800) -> None:
        """Add token to blacklist (default: 7 days = token max age)"""
        r = await self._get_redis()
        # Use JTI (JWT ID) as key if available, otherwise hash the token
        await r.setex(f"blacklist:{token}", expiry_seconds, "1")
    
    async def is_blacklisted(self, token: str) -> bool:
        """Check if token is blacklisted"""
        r = await self._get_redis()
        return await r.exists(f"blacklist:{token}") > 0

# Singleton instance
token_blacklist = TokenBlacklist(os.environ['REDIS_URL'])
```

---

### P1-2: Reduce Token Expiry

| Attribute | Value |
|-----------|-------|
| **Priority** | P1 - HIGH |
| **Severity** | Medium |
| **Effort** | Small (1 hour) |
| **Risk if Delayed** | Extended attack window |
| **Dependencies** | P1-1 (Blacklist) |

**Files to Modify:**

- `app/core/config.py` (line 33-34)

**Implementation:**

```python
# app/core/config.py
ACCESS_TOKEN_EXPIRE_MINUTES: int = 15   # Was: 10080 (7 days)
REFRESH_TOKEN_EXPIRE_DAYS: int = 1      # Was: 30
```

---

### P1-3: Payment Validation

| Attribute | Value |
|-----------|-------|
| **Priority** | P1 - HIGH |
| **Severity** | Critical |
| **Effort** | Medium (8 hours) |
| **Risk if Delayed** | Subscription fraud |
| **Dependencies** | None |

**Files to Modify:**

- `app/api/v1/endpoints/subscriptions.py` (lines 130-162)
- Add Stripe webhook handling

**Implementation Steps:**

1. Create Stripe webhook endpoint
2. Validate payment intent before upgrade
3. Handle payment failures
4. Add subscription ID validation

---

## 4. Phase 2: Rate Limiting & API Security (Week 2)

**Timeline:** Week 2  
**Total Effort:** 12-16 hours

### P2-1: Per-Endpoint Rate Limiting

| Attribute | Value |
|-----------|-------|
| **Priority** | P2 - HIGH |
| **Severity** | High |
| **Effort** | Medium (8 hours) |
| **Risk if Delayed** | API abuse, DoS |
| **Dependencies** | P0-2 (JWT Secret) |

### P2-2: Request Signing for Financial Endpoints

| Attribute | Value |
|-----------|-------|
| **Priority** | P2 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Medium (8 hours) |
| **Risk if Delayed** | MITM order modification |
| **Dependencies** | None |

### P2-3: Input Validation - Instrument Allowlist

| Attribute | Value |
|-----------|-------|
| **Priority** | P2 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Small (2 hours) |
| **Risk if Delayed** | Injection attacks |
| **Dependencies** | None |

---

## 5. Phase 3: Data Protection & Auditing (Weeks 3-4)

**Timeline:** Weeks 3-4  
**Total Effort:** 20-24 hours

### P3-1: FXCM Credential Encryption

| Attribute | Value |
|-----------|-------|
| **Priority** | P3 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Medium (6 hours) |
| **Risk if Delayed** | Credential exposure |
| **Dependencies** | P0-1 (Credentials) |

### P3-2: Comprehensive Audit Logging

| Attribute | Value |
|-----------|-------|
| **Priority** | P3 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Medium (8 hours) |
| **Risk if Delayed** | No forensic trail |
| **Dependencies** | None |

### P3-3: HTTPS/HSTS Enforcement

| Attribute | Value |
|-----------|-------|
| **Priority** | P3 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Small (2 hours) |
| **Risk if Delayed** | MITM attacks |
| **Dependencies** | None |

### P3-4: FXCM Account Ownership Verification

| Attribute | Value |
|-----------|-------|
| **Priority** | P3 - MEDIUM |
| **Severity** | Medium |
| **Effort** | Medium (6 hours) |
| **Risk if Delayed** | Unauthorized trading |
| **Dependencies** | P0-1 (Credentials) |

---

## 6. Implementation Checklist

### Phase 0 - Immediate (Before Deploy)

| # | Task | Owner | Status | Verification |
|---|------|-------|--------|--------------|
| P0-1 | Remove hardcoded credentials | Dev | [ ] | Test without env vars |
| P0-2 | Secure JWT secret | Dev | [ ] | Test with weak key in prod |
| P0-3 | CORS restriction | Dev | [ ] | No wildcards in prod |
| P0-4 | Disable debug endpoints | Dev | [ ] | /docs returns 404 |

### Phase 1 - Week 1

| # | Task | Owner | Status | Verification |
|---|------|-------|--------|--------------|
| P1-1 | Token blacklist | Dev | [ ] | Logout invalidates token |
| P1-2 | Reduce token expiry | Dev | [ ] | Tokens expire in 15 min |
| P1-3 | Payment validation | Dev | [ ] | No free enterprise plans |

### Phase 2 - Week 2

| # | Task | Owner | Status | Verification |
|---|------|-------|--------|--------------|
| P2-1 | Per-endpoint rate limiting | Dev | [ ] | Expensive endpoints limited |
| P2-2 | Request signing | Dev | [ ] | MITM cannot modify orders |
| P2-3 | Instrument allowlist | Dev | [ ] | Invalid instruments rejected |

### Phase 3 - Weeks 3-4

| # | Task | Owner | Status | Verification |
|---|------|-------|--------|--------------|
| P3-1 | FXCM credential encryption | Dev | [ ] | DB dump doesn't expose FXCM passwords |
| P3-2 | Audit logging | Dev | [ ] | All trades logged |
| P3-3 | HSTS | Dev | [ ] | Strict-Transport-Security header |
| P3-4 | Account verification | Dev | [ ] | Only own FXCM account tradable |

---

## 7. Dependencies Map

```
P0-1 (Credentials) ─────────┐
                            ├─► P1-3 (Payment)
P0-2 (JWT Secret) ──────────┼─► P1-1 (Blacklist)
                            │    │
P0-3 (CORS) ───────────────┘    │
                                 ▼
P1-2 (Token Expiry) ◄──────┘
                                 
P1-3 (Payment) ──────────────────────► P3-4 (Account Verification)
                                       
None ─────────────────────────────────► P2-1 (Rate Limiting)
                                       
None ─────────────────────────────────► P2-2 (Request Signing)
                                       
None ─────────────────────────────────► P2-3 (Instrument Allowlist)
                                       
P0-1 (Credentials) ───────────────────► P3-1 (FXCM Encryption)
                                       
None ─────────────────────────────────► P3-2 (Audit Logging)
                                       
None ─────────────────────────────────► P3-3 (HSTS)
```

---

## 8. Risk Acceptance

For vulnerabilities that cannot be immediately fixed:

| Vulnerability | Risk Accepted | Conditions | Review Date |
|--------------|--------------|------------|-------------|
| P2-1 Rate Limiting | Medium | Enhanced monitoring in place | 2 weeks |
| P3-2 Audit Logging | Medium | Manual logging during Phase 1 | 1 week |

---

## 9. Testing Requirements

### Pre-Deployment Testing

1. **Credential Validation Test**
   - Run without env vars - must fail
   - Run with weak SECRET_KEY in prod mode - must fail

2. **Authentication Tests**
   - Token expiry after 15 minutes
   - Logged-out token rejected
   - Refresh token rotation works

3. **Authorization Tests**
   - Cannot upgrade to paid plan without payment
   - Cannot access other users' orders

4. **CORS Tests**
   - Production rejects wildcard origins
   - Only exact origins allowed

### Regression Tests (After Each Phase)

- All existing authentication flows still work
- Token refresh works correctly
- API rate limits enforced per-endpoint

---

## 10. Rollback Procedures

### If P0-1 (Credentials) Causes Deployment Failure

1. Temporarily add environment variable validation bypass (comment out)
2. Deploy with correct env vars
3. Restore validation immediately after

### If P0-2 (JWT Secret) Causes Deployment Failure

1. Ensure SECRET_KEY is set in deployment pipeline
2. Add to deployment checklist
3. Cannot be bypassed - security critical

---

**Document Version:** 1.0  
**Last Updated:** April 21, 2026  
**Next Review:** After Phase 0 completion