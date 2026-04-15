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

### Current Live Strategy (v4.1 - Session Filter)

- **Version:** 4.1 (Session Filter - Tokyo Session Only)
- **File:** `deploy_live/live_trading_production.py`
- **Strategy:** Multi-timeframe (H4 + H1) with session filter for JPY pairs

#### v4.1 Key Features (Session Filter)

| Feature | Impact | Status |
|---------|--------|--------|
| Tokyo session filter | +40 pips, 52.3% WR | ✅ Active |
| H1 RSI for entry timing | +160 pips | ✅ Included |
| TREND Mode signals | +940 pips | ✅ Included |
| Volume Profile levels | +2860 pips | ✅ Included |

#### Session Filter Details

**Tokyo Session Only for JPY Pairs:**
- Hours: 00:00-09:00 UTC
- Pairs: EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY
- Backtest: +40 pips, 52.3% WR (vs -40 pips, 49.1% WR without filter)
- Avoids London-NY overlap: -80 pips, 41.7% WR (unprofitable for JPY pairs)

**Session Schedule:**
- TOKYO: 00:00-09:00 UTC (JPY pairs)
- LONDON: 07:00-16:00 UTC (EUR/USD, GBP/USD)
- NEW_YORK: 13:00-21:00 UTC (EUR/USD, GBP/USD, USD/CAD)
- CLOSED: 21:00-00:00 UTC (no trading)

#### Removed Features (Too Restrictive)

| Feature | Impact | Status |
|---------|--------|--------|
| OBV Divergence filter | 0 trades | ❌ Removed |
| Volume confirmation | Reduces trades | ❌ Removed |
| Trend filter in RANGE | Too restrictive | ❌ Removed |

#### Key Parameters

```python
# Session Filter (v4.1)
SESSION_FILTER_ENABLED = True
TOKYO_SESSION_START = 0    # 00:00 UTC
TOKYO_SESSION_END = 9      # 09:00 UTC

# Pair-Session Mapping
PAIR_SESSION_MAP = {
    'EUR/JPY': ['TOKYO'],
    'GBP/JPY': ['TOKYO'],
    'AUD/JPY': ['TOKYO'],
    'USD/JPY': ['TOKYO'],
}

# Regime Detection
ADX_STRONG_TREND = 40  # TREND mode when ADX > 40
ADX_RANGE = 25         # RANGE mode when ADX < 25

# RSI Thresholds
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70

# Risk Management
TP_PIPS = 20
SL_PIPS = 20
POSITION_SIZE = 100000
MAX_OPEN_POSITIONS = 3
```

#### Backtest Results (90 days)

**With Session Filter (v4.1):**
| Pair | Trades | Win Rate | P/L |
|------|--------|----------|-----|
| EUR/JPY | 53 | 77.4% | +580 pips |
| GBP/JPY | 81 | 87.7% | +1220 pips |
| AUD/JPY | 88 | 79.5% | +1040 pips |
| **Total** | **222** | **82.0%** | **+2840 pips** |

### Migration Resources
- **migration_prompt.md**: Complete guide for migrating from IC Markets REST API to ForexConnectAPI
- **migration_template.py**: Template code with examples of common operations
- **MIGRATION_CHECKLIST.md**: Step-by-step checklist for migration process
- **config.py**: Configuration management for credentials
- **.env.example**: Environment variable template for secure credential storage

## 5. Cursor/Copilot Rules
No `.cursor/rules/` or `.github/copilot-instructions.md` files were found in the repository. Existing guidelines in this `AGENTS.md` should be followed.
