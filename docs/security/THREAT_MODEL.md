# Threat Model

**Project:** FXCM Trading Platform API  
**Document Type:** Threat Modeling & Attack Surface Analysis  
**Date:** April 21, 2026  
**Version:** 1.0  

---

## 1. Overview

This document provides a comprehensive threat model for the FXCM Trading Platform API. It identifies assets, attack surfaces, threat actors, and mitigations using the STRIDE methodology.

### Scope

| Included | Excluded |
|----------|----------|
| FastAPI application | FXCM backend systems |
| Authentication/Authorization | End-user devices |
| API endpoints | Third-party integrations (Stripe) |
| Database layer | Browser/frontend |
| Redis caching | Network infrastructure |

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           CLIENTS                                        │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │   Web App   │  │ Mobile App  │  │  Trading Bot │  │   Scripts   │    │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘    │
└─────────┼────────────────┼────────────────┼────────────────┼───────────┘
          │                │                │                │
          ▼                ▼                ▼                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           EDGE LAYER                                     │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                      Load Balancer / CDN                        │   │
│  │                  (AWS ALB / CloudFlare / Railway)               │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                    │                                      │
│                                    ▼                                      │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    FastAPI Application                          │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐         │   │
│  │  │  Auth API    │  │ Orders API   │  │ Market Data  │         │   │
│  │  │  /auth/*     │  │ /orders/*    │  │ /market-data │         │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘         │   │
│  │         │                 │                 │                   │   │
│  │         ▼                 ▼                 ▼                   │   │
│  │  ┌──────────────────────────────────────────────────────────┐  │   │
│  │  │              Authentication & Authorization               │  │   │
│  │  │         (JWT / OAuth2 / API Keys / Rate Limiting)        │  │   │
│  │  └──────────────────────────────────────────────────────────┘  │   │
│  └─────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
                    ▼               ▼               ▼
          ┌───────────────┐ ┌───────────────┐ ┌───────────────┐
          │   PostgreSQL  │ │    Redis     │ │   FXCM API   │
          │  (User Data)  │ │  (Cache/     │ │  (Trading)   │
          │               │ │   Sessions)  │ │              │
          └───────────────┘ └───────────────┘ └───────────────┘
```

---

## 3. Asset Inventory

### Critical Assets

| Asset | Classification | Owner | Sensitivity |
|-------|---------------|-------|-------------|
| JWT Secret Key | Critical | System | Confidentiality + Integrity |
| FXCM Credentials | Critical | User | Confidentiality |
| User Passwords | Critical | User | Confidentiality |
| Stripe Keys | Critical | System | Confidentiality |
| Refresh Tokens | Critical | User | Authenticity |
| Trade Orders | Critical | User | Integrity |

### High-Value Assets

| Asset | Classification | Owner | Sensitivity |
|-------|---------------|-------|-------------|
| Access Tokens | High | User | Authenticity |
| API Keys | High | User | Authentication |
| Subscription Status | High | System | Integrity |
| Order History | High | User | Confidentiality |
| User PII (email, name) | High | User | Confidentiality |

### Medium Assets

| Asset | Classification | Owner | Sensitivity |
|-------|---------------|-------|-------------|
| Market Data | Medium | Public | Availability |
| Rate Limits | Medium | System | Availability |
| Audit Logs | Medium | System | Integrity |
| Session Data | Medium | User | Confidentiality |

---

## 4. Trust Boundaries

```
┌────────────────────────────────────────────────────────────────────┐
│                        UNTRUSTED ZONE                              │
│                                                                    │
│   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐      │
│   │   Internet   │    │  Attacker    │    │ Malicious    │      │
│   │   Users      │    │   Network    │    │   Insider    │      │
│   └──────┬───────┘    └──────┬───────┘    └──────┬───────┘      │
│          │                   │                   │              │
└──────────┼───────────────────┼───────────────────┼──────────────┘
           │                   │                   │
           ▼                   ▼                   ▼
┌────────────────────────────────────────────────────────────────────┐
│                         EDGE FIREWALL                              │
│              TLS Termination, DDoS Protection                       │
└────────────────────────────────────────────────────────────────────┘
           │                   │                   │
           ▼                   ▼                   ▼
┌────────────────────────────────────────────────────────────────────┐
│                     API GATEWAY (Trusted)                          │
│                                                                    │
│   ┌──────────────────────────────────────────────────────────┐     │
│   │              Authentication Boundary                      │     │
│   │   - JWT Validation                                        │     │
│   │   - API Key Validation                                    │     │
│   │   - Rate Limiting                                         │     │
│   └──────────────────────────────────────────────────────────┘     │
│          │                   │                   │                  │
│          ▼                   ▼                   ▼                  │
└────────────────────────────────────────────────────────────────────┘
           │                   │                   │
           ▼                   ▼                   ▼
┌────────────────────────────────────────────────────────────────────┐
│                   APPLICATION CORE (Trusted)                       │
│                                                                    │
│   ┌──────────────────────────────────────────────────────────┐     │
│   │              Business Logic Layer                         │     │
│   │   - Order Processing                                      │     │
│   │   - Subscription Management                               │     │
│   │   - User Management                                       │     │
│   └──────────────────────────────────────────────────────────┘     │
│          │                   │                   │                  │
│          ▼                   ▼                   ▼                  │
│   ┌───────────┐      ┌───────────┐      ┌───────────┐             │
│   │  Database │      │   Redis   │      │ FXCM API  │             │
│   │ (Users)   │      │ (Sessions)│      │ (Trading) │             │
│   └───────────┘      └───────────┘      └───────────┘             │
└────────────────────────────────────────────────────────────────────┘
```

---

## 5. Attack Surface Analysis

### Entry Points

| Endpoint | Method | Authentication | Input | Risk Level |
|----------|--------|----------------|-------|------------|
| `/api/v1/auth/register` | POST | None | User data | Medium |
| `/api/v1/auth/login` | POST | None | Credentials | High |
| `/api/v1/auth/refresh` | POST | Refresh Token | Token | High |
| `/api/v1/auth/logout` | POST | Access Token | None | High |
| `/api/v1/orders` | POST | Access Token | Order params | Critical |
| `/api/v1/orders` | GET | Access Token | Filters | Medium |
| `/api/v1/orders/{id}` | GET | Access Token | Order ID | Medium |
| `/api/v1/orders/{id}` | DELETE | Access Token | Order ID | High |
| `/api/v1/subscriptions` | POST | Access Token | Plan | Critical |
| `/api/v1/market-data/history/{instrument}` | GET | Access Token | Instrument, period | Medium |
| `/api/v1/market-data/quote/{instrument}` | GET | Access Token | Instrument | Low |

### Data Flows

| Flow | Source | Destination | Data | Encryption |
|------|--------|-------------|------|------------|
| User Registration | Client | API | Email, password | TLS |
| Login | Client | API | Credentials | TLS |
| JWT Token | API | Client | Signed JWT | None (opaque) |
| Order Placement | Client | API | Instrument, amount, SL/TP | TLS |
| Order Response | API | Client | Order ID, status | TLS |
| FXCM Query | API | FXCM | Credentials | TLS |
| FXCM Trade | API | FXCM | Order details | TLS |

---

## 6. Threat Actor Profiles

### TA-1: Anonymous Internet User

| Attribute | Value |
|-----------|-------|
| **Capability** | Low - No credentials |
| **Intent** | Credential theft, service abuse |
| **Opportunity** | Public API access |
| **Target** | Login endpoint, registration |

**Attack Vectors:**
- Brute force login attempts
- Credential stuffing
- Account enumeration via registration

---

### TA-2: Authenticated User (Malicious)

| Attribute | Value |
|-----------|-------|
| **Capability** | Medium - Valid account |
| **Intent** | Escalate privileges, access other data |
| **Opportunity** | Valid session |
| **Target** | Other users' orders, subscription elevation |

**Attack Vectors:**
- IDOR attacks on orders
- Subscription fraud
- API quota abuse

---

### TA-3: Compromised Account (Credential Stuffing)

| Attribute | Value |
|-----------|-------|
| **Capability** | Medium - Stolen credentials |
| **Intent** | Financial fraud |
| **Opportunity** | Valid token |
| **Target** | Trading account, funds |

**Attack Vectors:**
- Place orders with user's linked FXCM account
- Modify withdrawal details
- Account takeover

---

### TA-4: Malicious Insider

| Attribute | Value |
|-----------|-------|
| **Capability** | High - Internal access |
| **Intent** | Data theft, fraud |
| **Opportunity** | Database access |
| **Target** | User credentials, PII |

**Attack Vectors:**
- Query user credentials
- Modify subscription status
- Access FXCM credentials

---

### TA-5: Man-in-the-Middle Attacker

| Attribute | Value |
|-----------|-------|
| **Capability** | High - Network position |
| **Intent** | Session hijacking, data theft |
| **Opportunity** | Unencrypted traffic |
| **Target** | Tokens, credentials |

**Attack Vectors:**
- Intercept JWT tokens
- Modify order parameters
- SSL stripping

---

### TA-6: Automated Bot

| Attribute | Value |
|-----------|-------|
| **Capability** | Low - Scripted |
| **Intent** | DoS, scraping |
| **Opportunity** | Public access |
| **Target** | Rate-limited endpoints |

**Attack Vectors:**
- Exhaust rate limits
- Scrape market data
- Flood expensive endpoints

---

## 7. STRIDE Analysis

### Spoofing

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T1 | Forge JWT token | High | Critical | Secure secret, token validation |
| T2 | Impersonate user via stolen token | High | Critical | Token blacklist, short expiry |
| T3 | Login as other user (brute force) | Medium | High | Rate limiting, account lockout |
| T4 | Use revoked API key | Medium | High | Key validation on each request |

### Tampering

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T5 | Modify order parameters in transit | Medium | Critical | Request signing, HTTPS |
| T6 | Alter subscription status | Low | High | Payment validation, audit log |
| T7 | Tamper with rate limit counters | Low | Medium | Server-side tracking |
| T8 | Modify cached market data | Medium | Medium | Data signing, TTL limits |

### Repudiation

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T9 | User denies placing order | Low | High | Audit logging, IP capture |
| T10 | Admin denies action | Low | High | Admin audit log |
| T11 | No proof of subscription payment | Medium | High | Payment webhook validation |

### Information Disclosure

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T12 | Expose JWT secret in logs | Low | Critical | Log sanitization |
| T13 | Return other users' orders (IDOR) | Medium | High | Authorization checks |
| T14 | Stack trace in error response | Medium | Medium | Error handler sanitization |
| T15 | Rate limit info leakage | Low | Low | Generic error messages |

### Denial of Service

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T16 | Exhaust API rate limit | High | Medium | Per-endpoint limits |
| T17 | Flood expensive endpoints | High | High | Resource limits, caching |
| T18 | Infinite token refresh loop | Low | Medium | Token rotation limits |
| T19 | Database query exhaustion | Medium | High | Query limits, pagination |

### Elevation of Privilege

| Threat | Description | Likelihood | Impact | Mitigation |
|--------|-------------|------------|--------|------------|
| T20 | Elevate to admin | Medium | Critical | Role validation |
| T21 | Upgrade subscription without payment | High | High | Payment validation |
| T22 | Access FXCM account without ownership | Low | High | Account verification |

---

## 8. Attack Trees

### AT-1: Account Takeover

```
                    [ATTACKER]
                        │
                        ▼
           ┌────────────────────────┐
           │ Obtain User Credentials │
           └───────────┬────────────┘
                       │
        ┌──────────────┼──────────────┐
        │              │              │
        ▼              ▼              ▼
   ┌─────────┐   ┌──────────┐   ┌──────────┐
   │ Brute   │   │ Credential│  │  Social  │
   │ Force   │   │ Stuffing │  │  Engineering
   └────┬────┘   └────┬─────┘   └────┬─────┘
        │             │              │
        └─────────────┼──────────────┘
                      ▼
            ┌─────────────────┐
            │ Valid Credentials │
            └────────┬────────┘
                     │
                     ▼
           ┌───────────────────────┐
           │   Forge JWT Token     │◄─────────────┐
           │   (or steal token)    │               │
           └───────────┬───────────┘               │
                       │                           │
                       ▼                           │
            ┌────────────────────┐                 │
            │  Access User API   │                 │
            └─────────┬──────────┘                 │
                      │                             │
                      ▼                             │
            ┌────────────────────┐    No Blacklist  │
            │  Impersonate User  │◄────────────────┘
            └─────────┬──────────┘
                      │
         ┌────────────┼────────────┐
         ▼            ▼            ▼
   ┌──────────┐ ┌──────────┐ ┌──────────┐
   │ View     │ │ Place    │ │ Access   │
   │ Orders   │ │ Orders   │ │ FXCM     │
   └──────────┘ └──────────┘ └──────────┘
```

### AT-2: Subscription Fraud

```
                    [ATTACKER]
                        │
                        ▼
            ┌───────────────────────┐
            │ Register Free Account │
            └───────────┬───────────┘
                        │
                        ▼
            ┌───────────────────────┐
            │ Call /subscriptions   │
            │ POST with plan: PRO   │
            └───────────┬───────────┘
                        │
                        ▼
           ┌────────────────────────┐
           │ Update Subscription    │◄─────────────┐
           │ (No payment check!)    │               │
           └───────────┬────────────┘               │
                       │                           │
                       ▼                     Payment Validation
            ┌────────────────────┐    ◄──────────── Missing
            │ PRO Plan Activated  │
            └─────────┬───────────┘
                      │
                      ▼
            ┌────────────────────┐
            │ Use PRO Features   │
            │ Unlimited Rate Limit│
            └────────────────────┘
```

### AT-3: Data Exfiltration via IDOR

```
                    [ATTACKER]
                        │
                        ▼
            ┌───────────────────────┐
            │ Authenticate Normally  │
            └───────────┬───────────┘
                        │
                        ▼
            ┌───────────────────────┐
            │ Access /orders/{id}   │
            └───────────┬───────────┘
                        │
           ┌────────────┴────────────┐
           │                         │
           ▼                         ▼
   ┌───────────────┐       ┌───────────────┐
   │ Own Order ID  │       │ Guessed Order │
   │ (authorized)  │       │ ID (not       │
   └───────┬───────┘       │ authorized!)  │
           │                └───────┬───────┘
           │                         │
           └────────────┬────────────┘
                        ▼
           ┌───────────────────────┐
           │ Missing Authorization  │
           │ Check on Order ID     │
           └───────────┬───────────┘
                       │
                       ▼
           ┌───────────────────────┐
           │ Return Other User     │
           │ Order Data            │
           └───────────────────────┘
```

---

## 9. Security Controls Matrix

| Control | Implemented | Required | Gap |
|---------|-------------|----------|-----|
| TLS 1.2+ | ✅ Infrastructure | ✅ | None |
| JWT with HMAC | ✅ | ✅ | None |
| Password hashing (bcrypt) | ✅ | ✅ | None |
| Token blacklist | ❌ | ✅ | **CRITICAL** |
| Short token expiry | ❌ (7 days) | ✅ | **HIGH** |
| Rate limiting | Partial | ✅ | **HIGH** |
| Request signing | ❌ | ✅ | **MEDIUM** |
| Payment validation | ❌ | ✅ | **CRITICAL** |
| HSTS | ❌ | ✅ | **MEDIUM** |
| Audit logging | Partial | ✅ | **MEDIUM** |
| CORS restriction | Partial | ✅ | **HIGH** |
| Input validation | Partial | ✅ | **MEDIUM** |

---

## 10. Risk Matrix

### Current State (Before Fixes)

| Likelihood | Impact | Risk |
|------------|--------|------|
| High | Critical | Critical |
| High | High | Critical |
| Medium | Critical | Critical |
| Medium | High | High |
| High | Medium | High |
| Low | Critical | High |
| Medium | Medium | Medium |
| Low | High | Medium |
| Medium | Low | Low |

### Target State (After All Fixes)

| Likelihood | Impact | Risk |
|------------|--------|------|
| Low | Critical | Medium |
| Medium | High | Medium |
| Low | High | Low |
| Medium | Medium | Low |
| High | Low | Low |
| Low | Low | Low |

---

## 11. Mitigation Priority

### Immediate (Before Deploy)

1. **M1:** Implement token blacklist (blocks AT-1)
2. **M2:** Validate payments before subscription (blocks AT-2)
3. **M3:** Secure JWT secret handling (blocks T1)
4. **M4:** Restrict CORS (blocks T14)

### Short-Term (Sprint 1)

5. **M5:** Reduce token expiry to 15 minutes
6. **M6:** Add per-endpoint rate limiting
7. **M7:** Add request signing for orders

### Medium-Term (Sprint 2)

8. **M8:** Implement HSTS
9. **M9:** Comprehensive audit logging
10. **M10:** Add FXCM account ownership verification

---

## 12. Monitoring & Detection

### Metrics to Monitor

| Metric | Threshold | Alert |
|--------|-----------|-------|
| Failed login attempts | >10/min/user | Security team |
| Token refresh rate | >100/min | Security team |
| Subscription upgrades without payment webhook | >0 | Immediate |
| Orders with modified parameters | >0 | Immediate |
| CORS errors | >100/min | Ops team |
| Rate limit hits | >1000/min | Ops team |

### Incident Response

| Scenario | Response Time | Escalation |
|----------|--------------|------------|
| Account takeover detected | 15 minutes | Security lead |
| Subscription fraud | 1 hour | Finance lead |
| Data breach | 15 minutes | CEO, Legal |
| DoS attack | 30 minutes | Ops lead |

---

## 13. Compliance Considerations

| Standard | Relevance | Status |
|----------|-----------|--------|
| PCI-DSS | Payment handling | Not applicable (Stripe handles cards) |
| SOC 2 | Security controls | Target for Q3 |
| GDPR | User data (EU users) | Review needed |
| CCPA | User data (CA users) | Review needed |

---

## 14. Recommendations Summary

### Must Fix (Before Production)

1. Token blacklist implementation
2. Payment validation
3. JWT secret handling
4. CORS restriction

### Should Fix (Sprint 1)

5. Token expiry reduction
6. Per-endpoint rate limiting
7. Request signing

### Should Fix (Sprint 2)

8. HSTS implementation
9. Audit logging
10. FXCM account verification

### Nice to Have

11. Enhanced monitoring
12. Automated security testing
13. Penetration testing

---

**Document Version:** 1.0  
**Last Updated:** April 21, 2026  
**Next Review:** After Phase 1 completion

**Authors:** Security Engineering Team  
**Approvers:** [Pending]