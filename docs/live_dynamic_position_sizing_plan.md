# Live Trading: Dynamic Position Sizing Plan

**Status:** Planning phase — NOT implemented. Paper trading continues with fixed 1 lot (100K units).  
**Target:** Live account deployment with Div=18 or Div=55 position scaling.  
**Prepared:** May 24, 2026  

---

## 1. Motivation

Paper trading uses a fixed 1 standard lot (100K units) per trade. This is appropriate for a $41K starting balance — 0.3% risk per trade. But a live account starting at $100 cannot safely trade 1 standard lot (that would be 126% risk per trade on a 20p SL).

The table-based model provides a proven scaling curve: lot size grows proportionally with capital, maintaining a constant risk percentage. This document captures the implementation plan for when a live account is ready.

---

## 2. Core Formula

```
risk_target     = balance / divisor
pip_value       = pip_mult / usd_jpy_rate     (per 1 unit)
raw_units       = risk_target / (SL_PIPS × pip_value)
units           = clamp(raw_units, MIN_UNITS, MAX_UNITS)
```

### Real Values (JPY Pairs, 20p SL)

| Variable | Value | Source |
|----------|-------|--------|
| `pip_mult` | 0.01 | JPY pairs (EUR/JPY, GBP/JPY, AUD/JPY) |
| `MIN_SL_PIPS` | 20 | Fixed SL |
| `USD/JPY rate` | ~158 (varies) | Live OFFERS table |
| `pip_value_per_unit` | $0.0000633 | 0.01 / 158 |

### Divisor Configuration

| Divisor | Risk % (after floor) | Growth Rate | Drawdown Profile |
|---------|---------------------|-------------|------------------|
| **18** | **5.7%** | Aggressive | Match table's risk level, higher DD |
| **55** | **1.8%** | Moderate | Safer, lower DD, slower compounding |
| **350** | **0.29%** | Minimal | Same risk as current paper trading |

---

## 3. Corrected Step-Based Growth Table

The original table's LOT values use a $1/pip model. With real JPY pip values ($0.316/pip at 5,000 units), PROF is ~5.5% higher across the board. Conversion: 1 LOT = 16,667 units (`5,000 ÷ 0.3`).

LOT schedule: same CAP thresholds as original. W/R=4 = 4 net winners/day (from ~12 trades at 65% WR). SL=TP=20 pips.

```
DATE   CAP    LOT  PIP  PROF    MC     WR  TOTAL
1      100    0.3  20   6.33    333.3   4   25.32
2      125    0.4  20   8.44    313.3   4   33.76
3      159    0.5  20   10.55   318.2   4   42.20
4      201    0.5  20   10.55   402.6   4   42.20
5      243    0.5  20   10.55   487.0   4   42.20
6      286    0.6  20   12.66   476.1   4   50.64
7      336    0.7  20   14.77   480.5   4   59.08
8      395    0.8  20   16.88   494.2   4   67.52
9      463    0.9  20   18.99   514.4   4   75.96
10     539    0.9  20   18.99   598.8   4   75.96
11     615    1.0  20   21.10   614.8   4   84.40
12     699    1.2  20   25.32   582.7   4   101.28
13     801    1.4  20   29.54   571.8   4   118.16
14     919    1.6  20   33.75   574.2   4   135.00
15     1054   1.8  20   37.97   585.4   4   151.88
16     1206   2.0  20   42.19   602.8   4   168.76
17     1374   2.5  20   52.74   549.7   4   210.96
18     1585   3.0  20   63.29   528.4   4   253.16
19     1838   3.5  20   73.84   525.3   4   295.36
20     2134   4.0  20   84.39   533.5   4   337.56
21     2471   4.5  20   94.94   549.2   4   379.76
22     2851   5.0  20   105.48  570.2   4   421.92
23     3273   5.5  20   116.03  595.1   4   464.12
24     3737   6.0  20   126.58  622.9   4   506.32
25     4243   6.5  20   137.13  652.8   4   548.52
26     4792   7.0  20   147.68  684.6   4   590.72
27     5383   7.5  20   158.23  717.7   4   632.92
28     6016   8.0  20   168.78  752.0   4   675.12
29     6691   8.5  20   179.32  787.1   4   717.28
30     7408   9.0  20   189.87  823.1   4   759.48
31     8168   9.5  20   200.42  859.7   4   801.68
32     8969   10.0 20   210.97  896.9   4   843.88
33     9813   11.0 20   232.07  892.1   4   928.28
34     10741  11.0 20   232.07  976.5   4   928.28
35     11670  11.0 20   232.07  1060.9  4   928.28
36     12598  11.0 20   232.07  1145.3  4   928.28
37     13526  11.0 20   232.07  1229.7  4   928.28
38     14454  11.0 20   232.07  1314.0  4   928.28
39     15383  11.0 20   232.07  1398.4  4   928.28
40     16311  11.0 20   232.07  1482.8  4   928.28
41     17239  11.0 20   232.07  1567.2  4   928.28
42     18168  11.0 20   232.07  1651.6  4   928.28
43     19096  11.0 20   232.07  1736.0  4   928.28
44     20024  11.0 20   232.07  1820.4  4   928.28
45     20952  11.0 20   232.07  1904.9  4   928.28
46     21881  11.0 20   232.07  1989.2  4   928.28
47     22809  11.0 20   232.07  2073.5  4   928.28
48     23737  11.0 20   232.07  2157.9  4   928.28
49     24666  11.0 20   232.07  2242.3  4   928.28
50     25594  11.0 20   232.07  2326.7  4   928.28
```

---

## 4. Scaling Curve (Div=18 vs Div=55)

### Div=18 (Matches Table's 5.7% Risk)

| Balance | Units | Standard Lots | Risk % |
|---------|-------|---------------|--------|
| $100 | 1,000 | 0.01 | 1.3% (floor) |
| $200 | 2,200 | 0.02 | 2.3% |
| $300 | 3,298 | 0.03 | 2.7% |
| $500 | **5,498** | 0.05 | **5.7%** |
| $1,000 | 10,995 | 0.11 | 5.7% |
| $5,000 | 54,975 | 0.55 | 5.7% |
| $10,000 | 109,948 | 1.10 | 5.7% |
| $50,000 | 549,740 | 5.50 | 5.7% |
| $100,000 | 1,099,480 | 10.99 | 5.7% |
| $500,000 | 5,497,400 | 54.97 | 5.7% |
| $591,000 | 6,500,000 | 65.00 | 5.7% (cap) |

### Div=55 (Safer — 1.8% Risk)

| Balance | Units | Standard Lots | Risk % |
|---------|-------|---------------|--------|
| $100 | 1,000 | 0.01 | 1.3% (floor) |
| $200 | 2,874 | 0.03 | 1.8% |
| $500 | 7,184 | 0.07 | 1.8% |
| $1,000 | 14,368 | 0.14 | 1.8% |
| $5,000 | 71,840 | 0.72 | 1.8% |
| $10,000 | 143,680 | 1.44 | 1.8% |
| $50,000 | 718,400 | 7.18 | 1.8% |
| $100,000 | 1,436,800 | 14.37 | 1.8% |
| $452,000 | 6,500,000 | 65.00 | 1.8% (cap) |

---

## 5. Code Plan (For Implementation Day)

### 5a. New Constants (`live_trading_production.py`, after line 86)

```python
POSITION_DIVISOR = 0       # 0 = disabled (fixed 100K). Set >0 for dynamic sizing.
POSITION_MIN_UNITS = 1000  # 1 micro lot (FXCM minimum)
POSITION_MAX_UNITS = 6500000  # 65 standard lots (broker cap)
```

### 5b. New Method

```python
def calculate_position_size(self, instrument, divisor=None):
    """
    Return position size in units for a trade.
    divisor=0 or None → legacy fixed 100K (paper trading).
    """
    if divisor is None or divisor == 0:
        return 100000  # paper trading unchanged

    balance = float(self.account.balance) if self.account else 0
    if balance <= 0:
        logger.warning("No account balance, using fallback 100K units")
        return 100000

    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    usd_jpy_offer = self.get_offer('USD/JPY')
    if usd_jpy_offer is None:
        logger.warning("Cannot get USD/JPY rate, using fallback 100K units")
        return 100000

    usd_jpy_rate = float(usd_jpy_offer.bid)
    pip_value_per_unit = pip_mult / usd_jpy_rate  # e.g. 0.01/158 = 0.0000633
    risk_target = balance / divisor
    raw_units = risk_target / (MIN_SL_PIPS * pip_value_per_unit)
    units = max(POSITION_MIN_UNITS, min(POSITION_MAX_UNITS, int(raw_units)))

    logger.info(
        f"Position size: {units} units ({units/100000:.2f} lots), "
        f"divisor={divisor}, balance=${balance:.0f}, "
        f"USD/JPY={usd_jpy_rate:.2f}, "
        f"risk=${risk_target:.2f} ({risk_target/balance*100:.1f}%)"
    )
    return units
```

### 5c. One-Line Change in `place_order()` (line 664)

Replace:
```python
amount = 100000  # Fixed 100K units per trade
```

With:
```python
amount = self.calculate_position_size(instrument, POSITION_DIVISOR)
```

### 5d. Activation

Steps 5a-5c are deployed with `POSITION_DIVISOR = 0` (paper trading unaffected).  
Activation is a one-constant change: `POSITION_DIVISOR = 18` or `POSITION_DIVISOR = 55`.

---

## 6. Implications for the Strategy

### What Changes
- **Position size** varies per trade based on account balance
- **All 4 signal paths** use the same sizing (MR SHORT, BO SHORT, MR LONG, BO LONG)
- **USD/JPY rate** is fetched once per signal (via `get_offer('USD/JPY')`)

### What Does NOT Change
- Signal logic (same RSI gates, trend filter, swing detection)
- Entry method (LIMIT for BO, MARKET for MR)
- SL/TP levels (still 20 pips from entry)
- Spread buffer, P1 filter, cooldowns, exhaustion, dedup
- Correlation filter, max positions

### Risk Per Trade Comparison

| Scenario | Position | SL in $ | Risk % | Monthly EV* |
|----------|----------|---------|--------|-------------|
| Paper trading ($41K) | 100K fixed | $126.60 | 0.3% | +$11,300 |
| Live Div=18 ($100) | 1K (floor) | $1.27 | 1.3% | +$1.52/day |
| Live Div=18 ($500) | 5.5K | $6.96 | 1.4% | +$8.35/day |
| Live Div=18 ($5K) | 55K | $69.60 | 1.4% | +$84/day |
| Live Div=18 ($50K) | 550K | $696 | 1.4% | +$835/day |

*At 65% WR, 4 trades/day, 1:1 R:R. EV = trades × edge × risk.

---

## 7. Monte Carlo Projection (Div=18, $100 Start)

From `scripts/profit_projection.py` (5,000 simulations, 24 months):

| Metric | Div=18 (5.7%) | Div=55 (1.8%) | Div=350 (0.29%) |
|--------|---------------|---------------|-----------------|
| Survival | ~99% | 100% | 100% |
| Median 24mo | ~$744K | ~$708K | ~$447K |
| Median DD | ~32% | ~28% | ~13% |
| 95th DD | ~56% | ~46% | ~21% |
| To $100K | 99% | 100% | 100% |
| To $500K | 99% | 100% | 18% |

Key insight: All three divisors reach $400K+ in 24 months. The difference is drawdown severity, not final destination. Div=18 grows fastest but can experience 56% drawdown in bad cases.

---

## 8. Test Plan

**File:** `tests/test_v613_position_scaling.py` — ~25 tests, mock-based, zero FXCM dependency.

### Categories

| # | Tests | What They Cover |
|---|-------|-----------------|
| 1-8 | **Div=55 scaling** | Floor ($100), mid ($500), high ($100K), cap ($2M+) |
| 9-11 | **Div=18 scaling** | Same points with aggressive divisor |
| 12-13 | **USD/JPY rate variance** | Rate=140 vs rate=160 |
| 14-16 | **Fallback behavior** | Zero balance, no account, no USD/JPY offer |
| 17 | **Logging** | Divisor, risk %, balance in log output |
| 18-20 | **place_order integration** | Correct AMOUNT in create_order_request |
| 21-25 | **Edge cases** | Negative balance, determinism, int output, clamping |

### Mock Helpers (Reuse from existing tests)

```python
def make_mock_offer(instrument, bid, ask=None):
    """Create mock FXCM offer row. Existing pattern in test_v692_limit_lifecycle.py"""

def make_account(balance):
    """Create mock ACCOUNTS table row with given balance."""
```

---

## 9. Deployment Steps (Future)

```
1. git checkout -b feature/position-scaling
2. Add constants (POSITION_DIVISOR = 0)
3. Add calculate_position_size() method
4. Replace amount = 100000 with calculate_position_size() call
5. Add test file
6. python -m pytest tests/test_v613_position_scaling.py -v
7. git commit -m "v6.14 Add dynamic position sizing (disabled, divisor=0)"
8. Deploy to Railway → verify paper trading unchanged
9. When live account ready:
   a. Set POSITION_DIVISOR = 18 (or 55)
   b. Deploy to Railway
   c. Monitor first 20 trades for correct sizing
```

---

## 10. Open Questions (For When Implementation Starts)

1. **Div=18 or Div=55?** Div=18 matches the table's 5.7% risk profile. Div=55 is safer (1.8%). The choice depends on risk tolerance.

2. **Should MR MARKET entries also use dynamic sizing?** Current plan: yes, all 4 paths. Market orders fill immediately, so there's no execution uncertainty.

3. **Fallback if USD/JPY rate fails?** Current plan: use fixed 100K and log warning. Alternative: cache rate, re-fetch next cycle.

4. **Floor at 1K units?** At Div=18, the floor prevents reaching 5.7% risk until ~$500. Before that, risk is 1.3-4%. Acceptable? If not, consider using a smaller minimum (if broker allows fractional lots) or accepting the lower initial risk.

5. **Lot cap at 65?** This matches the original table. Above 65 lots, slippage and fill quality degrade significantly. The cap is conservative.

---

*This document is a planning reference. No code changes have been made to the production bot. Paper trading continues with fixed 1 lot until deployment to a live account.*
