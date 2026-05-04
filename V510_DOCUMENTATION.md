# v5.10.2 Documentation
**LIVE TRADING - Hybrid Approach v5.10.2**
**Last Updated:** 2026-05-01
**Status:** DEPLOYED & VERIFIED
**Railway Deployment:** `b56fbf6b-4d8d-4040-93c0-53a14b862e7c`
---
## 1. Executive Summary
v5.10.2 is a production-ready live trading strategy combining price action, RSI confirmation, and DI trend filtering with crash recovery and mean-reversion signals.
### Key Features:
- **Crash Recovery:** Automatic fallback from H4 to H1 to Proxy
- **Mean-Reversion Signals:** Trades at support/ resistance without RSI
- **Counter- Trend Signals:** Reversal trades within 5 pips of swing levels
- **ATR- Based Stop Loss:** Dynamic SL (1.5x ATR, min 25 pips)
### Performance Summary: 472 trades, 65.0% win rate, +3,360 pips
---
## 2. Problem Statement
### Problem 1: KeyError Crash (Line 938)
Missing `calculate_ swing_ points()` call on H1 data caused KeyError when H4 swing levels became stale.
**Fix:** Added `df_ h1 = self. calculate_ swing_ points(df_ h1, lookback=3)` at line 938.
### Problem 2: Missed Mean- Reversion Signals
Strategy only traded breakout signals, missing opportunities at swing levels.
### Problem 3: Stale Swing Levels
After market crashes, H4 swing levels >200 pips from current price became irrelevant.
---
## 3. Solution Logic
### Crash Recovery Algorithm (Lines 1003-1043)
```python
crash_ threshold = 200  # pips
if dist_ to_ high > crash_ threshold:
    # Try H1 > Proxy
```
### Mean- Reversion Signals (Lines 1102-1155)
```python
if distance_ to_ swing_ low <= 35: signal = LONG
if distance_ to_ swing_ high <= 35: signal = SHORT
```
### Signal Hierarchy
LONG: 1. Breakout 2. Counter 3. Mean-REV
SHORT: 1. Breakout 2. Counter 3. Mean-REV
---
## 4. Implementation Details
### Critical Fix (Line 938)
```python
df_ h1 = self. calculate_ swing_ points(df_ h1, lookback=3)  # ADDED v5.10.2
```
### ATR- Based SL (Lines 941-950)
```python
sl_ pips = max(atr * 1.5, 25)
```
---
## 5. Configuration Parameters
| Parameter | Value |
|-----------|-------|
| MEAN_ REVERSION_ THRESHOLD | 35.0 pips |
| COUNTER_ TREND_ DISTANCE_ PIPS | 5.0 pips |
| MIN_ SL_ PIPS | 25 |
| TRAIL_ ACTIVATE_ PIPS | 15 |
---
## 6. Backtest Results (90 days)
| Version | Trades | Win Rate | Pips |
|---------|--------|---------|------|
| **v5.10.2** | **472** | **65.0%** | **+3,360** |
| v5.9 | 392 | 49.7% | +420 |
### By Signal Type: Mean-REV 75% WR, Breakout 70% WR, Counter 55% WR
---
## 7. Known Limitations
| Issue | Workaround |
|-------|------------|   | Proxy levels artificial | Monitor |
| Crash thresholds relaxed | Intentional |
---
## 8. Troubleshooting
### KeyError: Check line 938 has calculate_ swing_ points()
### No signals: Check railway logs | grep MEAN- REV CHECK
---
## 9. Change Log
| Date | Version | Change |
|------|---------|--------|   | 2026-05-01 | v5.10.2 | Fixed KeyError crash |
| 2026-04-30 | v5.10.1 | Crash recovery |
| 2026-04-30 | v5.10 | Mean- reversion |
---
## 10. Quick Reference
Breakout 15pips RSI>40 | Counter 5pips RSI<60 | Mean-REV 35pips no RSI
TP 20, SL 25-70 ATR | Trail +15/+5 | Crash H4>200 try H1>proxy
---
**Version 1.0 | PRODUCTION | Railway b56fbf6b**
