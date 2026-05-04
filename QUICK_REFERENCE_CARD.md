# Quick Reference Card

## Live Trading System v5.10.5 (Nearest Swing Fix)

### Signal Priority (first match wins)
1. **Breakout** → Recent swing level + RSI 40/60 + DI crossover
2. **Counter-trend** → Within 5 pips of recent swing level + RSI 40/60
3. **Mean-reversion** → Within 35 pips of NEAREST swing level (no RSI)

### Entry Logic (LONG in uptrend +DI > -DI)
- Breakout LONG: Price > swing_high AND RSI > 40
- Counter-trend SHORT: Price within 5 pips of swing_high AND RSI < 60
- Mean-reversion LONG: Price within 35 pips of NEAREST swing_low

### Entry Logic (SHORT in downtrend -DI > +DI)
- Breakout SHORT: Price < swing_low AND RSI < 60
- Counter-trend LONG: Price within 5 pips of swing_low AND RSI > 40
- Mean-reversion SHORT: Price within 35 pips of NEAREST swing_high

### Key Parameters
| Parameter | Value |
|-----------|-------|
| TP | 20 pips |
| SL | max(ATR_H1 * 1.5, 25 pips) |
| Trail activate | +15 pips |
| Trail stop | +5 pips |
| Entry distance | max 15 pips (breakout) |
| Counter-trend | 5 pips |
| Mean-reversion | 35 pips |
| Check interval | 10 seconds |
| Max positions | 3 |

### Swing Detection
| Type | Method | Used For |
|------|--------|----------|
| Most recent | 3-bar peak (IsSwingHigh) | Breakout, Counter-trend |
| Nearest | 1-bar peak (simple) | Mean-reversion |

### Crash Recovery
- H4 swing > 200 pips away → switch to H1
- H1 ALSO > 200 pips away → proxy (price ± 50 pips)

### Market Hours
- Opens: Sunday 21:00 UTC
- Closes: Friday 21:00 UTC
- Saturday: CLOSED

### Deployment
- Railway deployment: `5edb022b-55f7-409e-b30b-9cb68557267e`
- VERSION constant at line 168
- Log verification: `[HYBRID v5.10.5]`, `[NEAREST]`

### Version History
| Ver | Date | Feature |
|-----|------|---------|
| 5.10.5 | May 4 | Nearest swing fix |
| 5.10.4 | May 3 | Market hours |
| 5.10.2 | May 1 | KeyError fix |
| 5.10.1 | May 1 | Crash recovery |
| 5.10 | Apr 30 | Mean-reversion |
| 5.9 | Apr 29 | Counter-trend |
| 5.8 | Apr 29 | LIMIT orders |
| 5.7 | Apr 23 | Entry distance=15 |
