# Compounding and Lot Sizing Mechanism

## Overview

This document describes the compounding mechanism and trading lot size architecture used in the live trading system (`live_trading_production.py`).

---

## 1. Position Sizing Mechanism

### Configuration Parameters

| Parameter | Value | Description |
|-----------|-------|-------------|
| `COMPOUND_PCT` | 10% | Kelly criterion percentage |
| `TP_PIPS` | 30 | Take Profit in pips |
| `SL_PIPS` | 10 | Stop Loss in pips |
| `SCALE_OUT_PIPS` | 30 | Scale-out trigger in pips |
| `TRAIL_PIPS` | 10 | Trailing stop in pips |

### Lot Size Calculation (Lines 330-334)

```python
# Step 1: Get broker's base unit size
base_unit_size = trading_settings.get_base_unit_size(instrument, account)

# Step 2: Calculate Kelly-based lot size
# Kelly Formula: (equity * COMPOUND_PCT / 100) / 1000
# Example: ($50,000 * 10% / 1000) = 5 units
kelly_size = (equity * COMPOUND_PCT / 100) / 1000

# Step 3: Cap at broker maximum
amount = min(base_unit_size, kelly_size * 1000)

# Step 4: Enforce minimum
amount = max(amount, 1000)  # Minimum 1000 units
```

### How It Works

1. **Base Unit Size**: The broker (`trading_settings.get_base_unit_size()`) provides the maximum allowable position size for each instrument based on account leverage and margin requirements.

2. **Kelly Criterion**: The Kelly formula calculates the optimal position size based on:
   - Current account equity
   - Kelly percentage (10% - conservative/safe growth)

3. **Caps and Floors**:
   - **Maximum**: Cannot exceed broker's `base_unit_size`
   - **Minimum**: Cannot go below 1000 units

4. **Result**: Position size scales with account equity

### Pip Value Calculation

```python
pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)

# For JPY pairs (EUR/JPY, GBP/JPY, AUD/JPY): pip_mult = 0.01
# For non-JPY pairs (NZD/USD, USD/CHF): pip_mult = 0.0001

pip_value = amount * pip_mult  # Value per pip in quote currency
```

### Current Pair Configuration

| Pair | Pip Size | pip_mult | 1 Standard Lot Pip Value |
|------|----------|----------|--------------------------|
| EUR/JPY | 0.01 (1 pip = ¥100) | 0.01 | ¥1,000 ($5.41) |
| GBP/JPY | 0.01 (1 pip = ¥100) | 0.01 | ¥1,000 ($4.69) |
| AUD/JPY | 0.01 (1 pip = ¥100) | 0.01 | ¥1,000 ($8.96) |
| NZD/USD | 0.0001 (1 pip = $10) | 0.0001 | $10 |
| USD/CHF | 0.0001 (1 pip = CHF 10) | 0.0001 | CHF 10 ($10.00) |

### Pip Value by Pair and Lot Size

| Pair | 1,000 Units | 10,000 Units | 50,000 Units | 100,000 Units | 450,000 Units |
|------|-------------|--------------|--------------|---------------|---------------|
| EUR/JPY | $0.05/pip | $0.54/pip | $2.70/pip | $5.41/pip | $24.32/pip |
| GBP/JPY | $0.05/pip | $0.47/pip | $2.35/pip | $4.69/pip | $21.13/pip |
| AUD/JPY | $0.09/pip | $0.90/pip | $4.48/pip | $8.96/pip | $40.32/pip |
| NZD/USD | $0.10/pip | $1.00/pip | $5.00/pip | $10.00/pip | $45.00/pip |
| USD/CHF | $0.10/pip | $1.00/pip | $5.00/pip | $10.00/pip | $45.00/pip |

### Current System: 10% Kelly with $50,000 Equity

```
Account Equity: $50,000
Kelly Calculation: ($50,000 × 10%) / 1000 = 5.00 units
After ×1000: 5,000 units
Enforced Minimum: 1,000 units
Final Position: 1,000 units (minimum cap)
```

### Profit/Loss by Pair at Minimum Size (1,000 Units)

| Pair | Value/Pip | TP 30 Pips | SL 10 Pips |
|------|-----------|-------------|------------|
| EUR/JPY | $0.05 | +$1.62 | -$0.54 |
| GBP/JPY | $0.05 | +$1.41 | -$0.47 |
| AUD/JPY | $0.09 | +$2.69 | -$0.90 |
| NZD/USD | $0.10 | +$3.00 | -$1.00 |
| USD/CHF | $0.10 | +$3.00 | -$1.00 |

### Trading Units vs Lots

| Units | Standard Lots | Description |
|-------|--------------|-------------|
| 1,000 | 0.01 | Minimum in our system |
| 10,000 | 0.10 | Small position |
| 50,000 | 0.50 | Medium position |
| 100,000 | 1.00 | 1 Standard Lot |
| 450,000 | 4.50 | Large position (your example) |

---

## 2. Compounding Mechanism

### How Compounding Works

The system uses **equity-based compounding**:

```python
equity = float(account.equity)  # Gets current account equity
kelly_size = (equity * COMPOUND_PCT / 100) / 1000
```

### Compounding Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    TRADING CYCLE                            │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. Check Account Equity                                     │
│    equity = fx.get_table(ACCOUNTS).equity                  │
│    Example: $50,000                                         │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Calculate Kelly Size                                      │
│    kelly_size = (equity * 10% / 1000) = 5 units            │
│    Position = 5 * 1000 = 5,000 units                       │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. Place Trade                                              │
│    - Entry price from market                                │
│    - TP = Entry + 30 pips                                   │
│    - SL = Entry - 10 pips                                   │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. Trade Closes (TP or SL)                                  │
│    - P/L added to account equity                            │
│    - Equity increases or decreases                           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. Next Trade Uses NEW Equity                                │
│    - If profit: larger position size                        │
│    - If loss: smaller position size                          │
│    - This is COMPOUNDING                                     │
└─────────────────────────────────────────────────────────────┘
```

### Compounding Example

| Trade # | Starting Equity | Kelly 10% | Position Units | Result | Ending Equity |
|---------|-----------------|-----------|----------------|--------|---------------|
| 1 | $50,000 | 5 | 5,000 | +30 pips (+$1.50) | $50,001.50 |
| 2 | $50,001.50 | 5.00015 | 5,000 | +30 pips (+$1.50) | $50,003.00 |
| 3 | $50,003.00 | 5.0003 | 5,000 | -10 pips (-$0.50) | $50,002.50 |
| ... | ... | ... | ... | ... | ... |

### Key Points

1. **Equity-Based**: Compounding uses `account.equity` which includes all realized P/L
2. **Automatic**: Happens naturally - no manual intervention needed
3. **Capped**: The minimum 1000 units prevents position sizes from becoming too small during drawdowns

---

## 3. Architecture Logic

### Main Components

```
live_trading_production.py
├── RSILiveTrader Class
│   ├── __init__()          # Initialize parameters
│   ├── connect()           # Connect to FXCM
│   ├── run()               # Main trading loop
│   ├── check_signals()     # Check RSI + D1 signals
│   ├── get_h4_signal()     # Calculate RSI on H4
│   ├── get_d1_trend()      # Determine D1 trend
│   ├── place_order()       # Execute trade with TP/SL
│   ├── manage_positions()  # Monitor TP/SL triggers
│   └── close_position()    # Close trade via API
│
└── Configuration
    ├── PAIRS               # Trading pairs
    ├── PAIRS_CONFIG        # Pair-specific settings
    ├── COMPOUND_PCT        # Kelly percentage
    ├── TP_PIPS / SL_PIPS   # Risk parameters
    └── CHECK_INTERVAL      # Monitoring frequency
```

### Trade Execution Flow

```
run() [Every 5 minutes]
    │
    ▼
check_signals()
    │
    ├── For each pair in PAIRS:
    │   ├── Check if position exists
    │   ├── Get D1 trend (UP/DOWN/NEUTRAL)
    │   ├── Get H4 RSI signal
    │   ├── Validate: RSI < 30 + D1 UP = LONG
    │   └── Validate: RSI > 70 + D1 DOWN = SHORT
    │
    ▼
place_order() [If signal valid]
    │
    ├── Calculate lot size:
    │   ├── Get broker base unit size
    │   ├── Calculate Kelly size from equity
    │   └── Apply min/max caps
    │
    ├── Calculate TP/SL:
    │   ├── Entry = current ask/bid
    │   ├── TP = Entry + 30 pips
    │   └── SL = Entry - 10 pips
    │
    └── Send order with attached TP/SL
        └── TRUE_MARKET_OPEN with RATE_STOP and RATE_LIMIT
    
    ▼
manage_positions() [After each check]
    │
    ├── For each open position:
    │   ├── Calculate current P/L in pips
    │   ├── Check TP hit (>= 30 pips)
    │   ├── Check SL hit (<= -10 pips)
    │   ├── Check scale-out (>= 30 pips)
    │   └── If triggered: close_position()
    │
    ▼
close_position()
    │
    ├── Create close order request:
    │   ├── order_type = TRUE_MARKET_CLOSE
    │   ├── TRADE_ID = from position
    │   └── BUY_SELL = opposite of entry
    │
    ├── Send request to FXCM
    │
    └── Update trade_history
    
    ▼
Sleep 300 seconds (5 minutes)
```

### Position Monitoring Logic

```python
# In manage_positions()
pnl_pips = (current_rate - entry_rate) / pip_mult * direction

if pnl_pips >= TP_PIPS:      # >= 30 pips
    close_position()          # Take profit
elif pnl_pips <= -SL_PIPS:   # <= -10 pips
    close_position()          # Stop loss
elif pnl_pips >= SCALE_OUT_PIPS:  # >= 30 pips
    close_position(50%)      # Scale out 50%
```

---

## 4. Risk Management

### Current Settings

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| TP | 30 pips | Reward |
| SL | 10 pips | Risk |
| Risk:Reward | 1:3 | Good risk/reward |
| Scale-out | 30 pips | Lock in partial profit |
| Trailing | 10 pips | Protect remaining position |
| Kelly % | 10% | Conservative growth |

### Position Limits

- **Max 1 position per pair**: Prevents over-concentration
- **Spread filter**: Skip if spread > 3.0 pips (for JPY pairs)
- **4-hour cooldown**: After closing, wait 4 hours before re-entry

---

## 5. Live Account Considerations

### For Production/Live Trading

1. **Lot Size Increase**: Current minimum of 1000 units is very conservative. For live accounts:
   - Consider using 10,000-50,000 units for meaningful P/L
   - Remove minimum cap or set to 10,000

2. **Slippage**: With larger lots:
   - Expected slippage: 0-2 pips normal, 5-10+ pips during news
   - Consider widening SL slightly for live accounts

3. **Margin Management**: Monitor margin utilization:
   - Current: ~$1,462.50 required for 450K units
   - Keep margin usage below 50% of available

4. **OCO Orders**: On live accounts, TP/SL may execute automatically:
   - No manual close needed
   - Test with small lots first

### Broker Differences

| Feature | Demo Account | Live Account |
|---------|--------------|--------------|
| TP/SL Auto-close | May not work | Should work |
| Slippage | Minimal | Variable |
| Margin |虚拟 | Real |
| Execution | Instant | Market dependent |

---

## 6. Summary

### Compounding Mechanism
- **Type**: Equity-based compounding
- **Formula**: Kelly criterion (10% of equity)
- **Capping**: Min 1000, Max broker limit
- **Automatic**: Yes - no manual intervention needed

### Lot Sizing
- **Calculation**: `min(base_unit_size, equity * 10% / 1000 * 1000)`
- **Minimum**: 1000 units
- **Scales with**: Account equity
- **Effect**: Small with current $50K account and 1000 unit minimum

### Key Files
- `live_trading_production.py` - Main trading logic
- `results/trade_history.json` - Trade record
- `results/positions_YYYYMMDD.json` - Daily position snapshots
- `logs/live_trading.log` - Application logs
