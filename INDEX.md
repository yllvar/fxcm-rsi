# Live Trading Documentation Index

## Quick Start

1. **Verify Live**: `python test_v4_signals.py`
2. **Check Railway**: `railway logs --tail`

## Documentation Files

### Core Documentation

| File | Description |
|------|-------------|
| [AGENTS.md](AGENTS.md) | **Complete strategy guide** - v5.10.5 ATR-based SL, parameters, backtest results |
| [HYBRID_APPROACH_V5.md](HYBRID_APPROACH_V5.md) | Hybrid approach documentation |
| [backtest_atr_configurations.py](backtest_atr_configurations.py) | **v5.10.5 backtest** - 6 ATR configurations compared |
| [backtest_atr_sl.py](backtest_atr_sl.py) | ATR SL vs fixed SL backtest |

### Deployment

| File | Description |
|------|-------------|
| [Dockerfile](Dockerfile) | Docker build for Railway |
| [railway.toml](railway.toml) | Railway configuration |
| `live_trading_production.py` | Main script (single source of truth) |

### Implementation

| File | Description |
|------|-------------|
| [live_trading_production.py](live_trading_production.py) | **Main live trading script (v5.10.5)** |
| [config.py](config.py) | FXCM credentials configuration |
| [verify_trade_data.py](verify_trade_data.py) | Trade data verification tool |
| [verify_trade_entry.py](verify_trade_entry.py) | Trade entry verification tool |

## Current Strategy (v5.10.5 - ATR-Based Stop Loss)

### Signal Logic (Hybrid Approach)

| Condition | Action |
|-----------|--------|
| Price breaks swing HIGH + RSI > 40 + DI+ > DI- | Enter LONG |
| Price breaks swing LOW + RSI < 60 + DI- > DI+ | Enter SHORT |
| Entry distance > 30 pips from swing | SKIP |

### Exit (v5.10.5)

| Component | Value | Notes |
|-----------|-------|-------|
| TP | +20 pips (fixed) | |
| SL | max(ATR_H1 * 1.5, 25) pips | ATR-based, v5.10.5 |
| Trailing activate | +15 pips | v5.3 |
| Trailing stop | +5 pips | v5.3 |

### Expected Outcomes

| Scenario | Pips |
|----------|------|
| Best case (TP hit) | +20 |
| Trailing stop hit | +5 |
| SL hit (varies by ATR) | avg -34 |

## Validated Performance (Backtest: 90 days)

### v5.10.5 ATR-Based SL (H1 Min 25 + Trail)

| Pair | Trades | Win Rate | P/L |
|------|--------|----------|-----|
| EUR/JPY | 196 | 70.9% | +433 pips |
| GBP/JPY | 165 | 76.4% | +701 pips |
| AUD/JPY | 220 | 77.7% | +1308 pips |
| **Total** | **581** | **75.0%** | **+2442 pips** |

### v5.10.5 vs v5.3 Comparison

| Config | Trades | WR | Pips | PF |
|--------|--------|-----|------|-----|
| Fixed 20/20 (v5.3) | 608 | 64.0% | 2,050 | 1.47 |
| **ATR 1.5x H1 Min25 + Trail (v5.10.5)** | **581** | **75.0%** | **2,442** | **1.50** |

## Running Live Trading

### Local

```bash
python live_trading_production.py
```

### Railway

```bash
railway up
railway logs --tail
```

### Environment Variables

```
FXCM_USER_ID=<your_user_id>
FXCM_PASSWORD=<your_password>
FXCM_URL=www.fxcorporate.com/Hosts.jsp
FXCM_CONNECTION=Demo
```

## Troubleshooting

### No signals?

1. Check RSI is in range (40-60 for signals)
2. Check DI trend direction matches signal
3. Verify using completed H4 bar (iloc[-2]) for DI
4. Check entry distance < 30 pips from swing point

### Wrong SL calculation?

1. ATR is calculated on H1 data (14-period)
2. SL = max(ATR_H1 * 1.5, 25) pips
3. Check position_sl_pips dict in logs

### Platform issues?

1. Check forexconnect wheel for correct platform (Linux Python 3.7)
2. Verify FXCM credentials
3. Check account has sufficient balance

## Files Summary

```
ForexConnectAPI-master/
├── live_trading_production.py      ← Main script (v5.10.5, single source of truth)
├── Dockerfile                      ← Docker build for Railway
├── railway.toml                    ← Railway config
├── config.py                       ← FXCM credentials
├── economic_event_alerts.py         ← Economic data module
├── rate_differential_analysis.py   ← Rate analysis module
├── AGENTS.md                       ← Complete strategy guide
├── backtest_atr_configurations.py   ← v5.10.5 ATR backtest (6 configs)
├── backtest_atr_sl.py              ← ATR SL vs fixed SL backtest
├── backtest_hybrid_entry_distance.py ← Entry distance backtest
└── [other analysis/backtest scripts]
```

---

*Last updated: 2026-04-18*

## Changelog

### 2026-04-18 - v5.4 (ATR-Based Stop Loss) - PREVIOUS FEATURE, current is v5.10.5
- **ATR-based SL**: max(ATR_H1 * 1.5, 25 pips) instead of fixed 20 pips
- **Backtest**: 75% WR, +2442 pips, PF 1.50 (vs 64% WR, +2050 pips, PF 1.47)
- **Removed deploy_live/ directory**: Single source of truth
- **Bug fix**: Added missing sl_pips to all early returns in get_adaptive_signal()

### 2026-04-17 - v5.3 (Proper Trailing Stop)
- At +15 pips: activate trailing, move SL to +5 pips (instead of closing)
- Allows TP hits at +20 pips

### 2026-04-16 - v5.1 (Entry Distance Filter)
- Skip trades if entry distance > 30 pips from swing point

### 2026-04-16 - v5.0 (Hybrid Approach)
- Price action trigger + RSI confirmation + DI trend filter
- RSI 40/60 thresholds (not 30/70)
- Removed session filter