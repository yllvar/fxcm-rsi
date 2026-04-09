# Quick Reference Card

## Live Trading System v2.2

### What Is It?
Rule-based forex reversal strategy (NOT machine learning)

### How It Works
1. RSI extreme on H4 (< 30 for LONG, > 70 for SHORT)
2. DXY alignment (above SMA for LONG, below SMA for SHORT)
3. H1 candlestick pattern detection
4. Weighted score ≥ 35/100
5. Trade execution with 10% Kelly sizing

### Pairs
USD/JPY, EUR/JPY, AUD/USD, USD/CAD

### Direction
**DYNAMIC** - All pairs trade BOTH LONG and SHORT

### Current Status
✅ LIVE on Railway  
⚠️ RSI neutral (no signals currently)

---

## Key Numbers

| Parameter | Value |
|-----------|-------|
| Kelly % | 10% per trade |
| TP | 30 pips |
| SL | 10 pips |
| Win Rate | 50% |
| Expected Trades | 15-50/month |

---

## Signal Conditions

**LONG Signal:**
- RSI(14) < 30 on H4
- DXY ≥ SMA(10)
- Bullish pattern on H1
- Score ≥ 35

**SHORT Signal:**
- RSI(14) > 70 on H4
- DXY ≤ SMA(10)
- Bearish pattern on H1
- Score ≥ 35

---

## Exit Strategy

1. Scale-out 50% at +30 pips
2. Trail remaining 50% with 10-pip stop
3. Hard stop at -10 pips (broker)

---

## Risk Limits

| Limit | Value |
|-------|-------|
| Max Daily Loss | 20% |
| Max Drawdown | 50% (stop system) |
| MaxSpread | 2.5-3.0 pips |
| Max Daily Trades | 10 total |

---

## Monitoring

```bash
# Check status
railway logs --tail 50

# Watch for signals
railway logs --tail 200 | grep "SIGNAL:"

# Local monitor
python monitor_signals.py
```

---

## Recent Changes

**v2.2 (April 7, 2026):**
- ✅ Dynamic direction (all pairs trade both ways)
- ✅ Pattern detection fix
- ✅ Documentation updated

**Impact:**
- +118% more trades
- +527% more profit
- Same 50% win rate

---

## Documents

| File | What |
|------|------|
| `CURRENT_STATUS.md` | Right now |
| `LIVE_TRADING_DOCUMENTATION.md` | Details |
| `THE_JOURNEY.md` | History |
| `CHANGELOG.md` | Changes |
| `THIS_FILE` | Quick ref |

---

## Emergency

If system stops:
1. Check Railway logs
2. Verify FXCM connection
3. Check DXY data cache
4. Look for errors in logs

---

**Status:** LIVE  
**Version:** 2.2  
**Updated:** April 7, 2026