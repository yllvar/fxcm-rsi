# AGENTS.md

This document provides guidelines for working with the ForexConnectAPI Python scripts repository.

## 1. Build/Lint/Test Commands

This repository contains Python scripts that interact with the FXCM ForexConnectAPI SDK. It does not use a standard build system (like `setuptools` or `poetry`) but relies on the installed `forexconnect` package.

### Dependencies
Ensure the `forexconnect` package is installed:
```bash
pip install forexconnect
```

### Running Scripts (Testing)
There are no formal unit tests in this repository. "Testing" involves running the provided example scripts with valid credentials.

To run a single script (e.g., `ChangeOrder.py`):
```bash
python ChangeOrder.py --username <YOUR_USERNAME> --password <YOUR_PASSWORD> --url "www.fxcorporate.com/Hosts.jsp" --connection "Demo" --instrument "EUR/USD" --lots 10 --rate 1.05 --order-id <ORDER_ID> --account <ACCOUNT_ID>
```

*Note: Arguments vary by script. Use `--help` to see available options for each script.*

### Linting
No linting configuration is present. Standard Python linting tools (e.g., `flake8`, `pylint`, `ruff`) can be used:
```bash
ruff check .
```

### Type Checking
No type checking configuration is present. `mypy` can be used if type hints are added:
```bash
mypy .
```

## 2. Code Style Guidelines

### Imports
- **Standard Library**: Import standard library modules at the top.
- **Third-Party**: Import third-party libraries (e.g., `forexconnect`) after standard libraries.
- **Local Modules**: Import local modules (e.g., `common_samples`) after third-party libraries.
- **Grouping**: Group imports by source (standard, third-party, local) with a blank line between groups.

Example:
```python
import argparse
from time import sleep
from threading import Event

from forexconnect import fxcorepy, ForexConnect, Common

import common_samples
```

### Formatting
- **Indentation**: Use 4 spaces per indentation level.
- **Line Length**: Limit lines to 88 characters (common standard, though not strictly enforced in existing code).
- **Blank Lines**: Use blank lines to separate functions and classes, and within functions to separate logical sections.
- **Quotes**: Use double quotes for strings that contain single quotes, otherwise prefer single quotes for consistency (existing code uses single quotes mostly).

### Types
- **Dynamic Typing**: Python is dynamically typed. Type hints are optional but encouraged for new functions.
- **Existing Code**: The existing codebase does not use type hints.

### Naming Conventions
- **Variables**: `snake_case` (e.g., `str_user_id`, `order_row`).
- **Functions**: `snake_case` (e.g., `parse_args`, `on_added_order`).
- **Classes**: `PascalCase` (e.g., `OrdersMonitor`, `Args`).
- **Constants**: `UPPER_CASE` (e.g., `COMMAND` from `tkinter` - though usage of `tkinter.COMMAND` seems erroneous in `CreateOCOOrder.py`).

### Error Handling
- **Exceptions**: Use `try...except` blocks for API calls and operations that might fail.
- **Raising Exceptions**: Raise `Exception` with descriptive messages (e.g., `raise Exception("The account '{0}' is not valid".format(str_account))`).
- **Cleanup**: Ensure resources (like listeners) are unsubscribed or closed in `finally` blocks or via context managers where possible.
    - *Observation*: In existing scripts, `orders_listener.unsubscribe()` is called in `except` and `else` blocks. Ensure this pattern is maintained or improved with `try...finally`.

### Comments and Documentation
- **Inline Comments**: Use `#` for inline comments. Existing code uses comments to explain logic (e.g., `# example code how to change order...`).
- **Docstrings**: Add docstrings to functions and classes. Existing code lacks docstrings; new code should include them.

### Specific Observations from Codebase
- **`CreateOCOOrder.py`**: Contains unused imports (`from distutils.cmd import Command`, `from tkinter import COMMAND`). These should be removed if not used.
- **Common Samples**: The `common_samples` module is imported but not visible in the root. It is likely part of the SDK or a helper utility. Ensure it is available in the Python path when running scripts.
- **Context Managers**: The `ForexConnect` object is used with a `with` statement (`with ForexConnect() as fx:`), which is a good practice for resource management.

## 3. Repository Structure
- Root directory contains Python scripts (`.py`) and documentation (`.md`, `.zip`, `.7z`).
- No formal project structure (e.g., `src/`, `tests/`) is present.
- Scripts are standalone examples for specific API operations.

### Implementation Scripts
The following scripts demonstrate EUR/USD market data fetching:

| Script | Purpose | Usage |
|--------|---------|-------|
| `get_eur_usd_history.py` | Fetch historical OHLCV data | `python get_eur_usd_history.py --username <user> --password <pass>` |
| `subscribe_eur_usd_ticks.py` | Subscribe to real-time price updates | `python subscribe_eur_usd_ticks.py --username <user> --password <pass>` |
| `demo_market_data.py` | Comprehensive demo of both historical and real-time data | `python demo_market_data.py --username <user> --password <pass>` |

## 4. Documentation

This repository includes comprehensive documentation for working with market data:

- **MARKET_DATA_FETCHING.md**: Detailed guide on fetching historical and real-time market data, including API reference and implementation patterns.
- **EUR_USD_QUICKSTART.md**: Quick start guide specifically for fetching EUR/USD market data with your demo account.
- **DATA_FLOW_DIAGRAM.md**: Visual diagrams illustrating data flow for historical and real-time data operations.
- **IMPLEMENTATION_README.md**: Usage instructions for the implementation scripts.
- **AvailableSymbols.md**: List of available trading instruments and timeframes.

### Key Documentation Sections

1. **Historical Data**: Using `fx.get_history()` to fetch OHLCV data
2. **Real-time Data**: Subscribing to OFFERS table for live price updates
3. **API Reference**: Complete list of ForexConnectAPI methods
4. **Error Handling**: Common errors and solutions
5. **Best Practices**: Connection management, data processing, and performance optimization

### Current Live Strategy (v5.3 - Proper Trailing Stop)

- **Version:** 5.3 (Proper Trailing Stop)
- **File:** `live_trading_production.py`
- **Strategy:** Price action trigger + RSI confirmation + DI trend filter + Entry distance filter + Proper trailing stop

#### v5.3 Key Features (Proper Trailing Stop)

| Feature | Impact | Status |
|---------|--------|--------|
| Price action trigger | Immediate, no lag | ✅ Active |
| RSI confirmation (40/60) | 76.5% WR | ✅ Active |
| DI trend filter | Trend alignment | ✅ Active |
| Swing point detection | Structural levels | ✅ Active |
| Entry distance filter | Skip late entries | ✅ Active |
| Proper trailing stop | Allows TP hits | ✅ Active |
| Session filter | REMOVED | ❌ Disabled |

#### v5.3: Proper Trailing Stop Discovery

**Previous behavior (v5.1):**
- At +15 pips: CLOSE position immediately
- Trades never reached TP at +20 pips
- Result: +15 pips max

**New behavior (v5.3):**
- At +15 pips: ACTIVATE trailing, move SL to +5 pips
- If price reaches +20 pips: TP HIT (+20 pips)
- If price reverses to +5 pips: TRAILING SL HIT (+5 pips)
- If price never reaches +15 pips: SL HIT (-20 pips)

**Expected outcomes:**
- Best case: +20 pips (TP)
- Worst case (after trailing): +5 pips
- Worst case (before trailing): -20 pips

#### v5.1: Entry Distance Filter

**Problem:** Swing points become stale in strong trends, causing entries 50-70 pips from swing point.

**Solution:** Skip trades if entry distance > 30 pips from swing point.

**Evidence:**
- Entries <= 30 pips: 75-85% WR
- Entries > 50 pips: 73% WR

#### v5.0: Hybrid Approach Details

**Signal Logic:**
- **LONG:** Price breaks swing high + RSI > 40 + DI+ > DI-
- **SHORT:** Price breaks swing low + RSI < 60 + DI- > DI+

**Key Discovery (April 16, 2026):**
- RSI 30/70 extremes produced **ZERO trades** in 90 days
- RSI mid-range (40-60) has **higher win rate** than extremes
- Price action is **immediate**, RSI is **lagging**

**RSI Range Analysis:**
| RSI Range | Trades | Win Rate | P/L |
|-----------|--------|----------|-----|
| 50-60 | 26 | **96.2%** | +480 pips |
| 40-50 | 14 | **92.9%** | +240 pips |
| 60-70 | 28 | 82.1% | +360 pips |
| 70-100 | 49 | 67.3% | +340 pips |
| 0-30 | 25 | 60.0% | +100 pips |

**Why RSI is Lagging:**
1. Derived from price, not direct
2. Smoothed (14-period moving average)
3. Time-averaged (needs historical data)
4. Bounded (0-100 scale)

**Professional RSI Usage:**
- RSI as **confirmation**, not trigger
- RSI midline (50) more important than extremes
- Dynamic zones based on trend
- Combine with price structure

#### Session Filter Removed

**Reason:** Skipping 62.5% of trading time is not wise. Markets have ranges and profitable trades during all sessions.

**Impact:**
- Before: 9 hours trading window (Tokyo only)
- After: 24 hours trading window (all sessions)

#### Key Parameters

```python
# Session Filter (v5.0)
SESSION_FILTER_ENABLED = False  # Disabled - trade all sessions

# Hybrid Approach Thresholds
RSI_LONG_CONFIRM = 40   # RSI > 40 for LONG confirmation
RSI_SHORT_CONFIRM = 60  # RSI < 60 for SHORT confirmation

# Swing Point Detection
SWING_LOOKBACK = 3  # Bars to look for swing points

# Entry Distance Filter (v5.1)
MAX_ENTRY_DISTANCE_PIPS = 30  # Maximum distance from swing point

# Trailing Stop (v5.3)
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing at +15 pips
TRAIL_STOP_PIPS = 5       # Move SL to +5 pips when trailing

# Regime Detection (for logging only)
ADX_STRONG_TREND = 40
ADX_RANGE = 25

# Risk Management
TP_PIPS = 20
SL_PIPS = 20
POSITION_SIZE = 100000
MAX_OPEN_POSITIONS = 3
```

#### Backtest Results (90 days)

**Hybrid Approach (v5.0):**
| Approach | Trades | Win Rate | P/L |
|----------|--------|----------|-----|
| Current (RSI 30/70) | **0** | N/A | N/A |
| Professional (RSI 50 bias) | 160 | 76.2% | +1680 pips |
| **Hybrid (Price + RSI)** | **162** | **76.5%** | **+1720 pips** |

**First Live Trade (April 16, 2026):**
- AUD/JPY LONG at 10:27 UTC
- Entry: 114.00100
- Signal: Price broke swing high 113.40500, RSI=53.4 > 40, +DI=40.6 > -DI=14.1

#### Documentation

- **HYBRID_APPROACH_V5.md**: Complete documentation of the hybrid approach
- **backtest_professional_rsi.py**: Backtest comparison script

### Migration Resources
- **migration_prompt.md**: Complete guide for migrating from IC Markets REST API to ForexConnectAPI
- **migration_template.py**: Template code with examples of common operations
- **MIGRATION_CHECKLIST.md**: Step-by-step checklist for migration process
- **config.py**: Configuration management for credentials
- **.env.example**: Environment variable template for secure credential storage

## 5. Cursor/Copilot Rules
No `.cursor/rules/` or `.github/copilot-instructions.md` files were found in the repository. Existing guidelines in this `AGENTS.md` should be followed.
