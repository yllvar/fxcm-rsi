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
- **Single deployment file**: `live_trading_production.py` (deployed to Railway via root `Dockerfile` and `railway.toml`)
- **No duplicate directories**: `deploy_live/` was removed in v5.4 to avoid confusion.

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

### Current Live Strategy (v5.4 - ATR-Based Stop Loss)

- **Version:** 5.4 (ATR-Based SL + Trailing Stop)
- **File:** `live_trading_production.py` (root directory - single source of truth)
- **Strategy:** Hybrid Approach (Price action + RSI + DI) with ATR-based dynamic SL

#### v5.4 Key Features

| Feature | Impact | Status |
|---------|--------|--------|
| Price action trigger | Immediate, no lag | ✅ Active |
| RSI confirmation (40/60) | 76.5% WR | ✅ Active |
| DI trend filter | Trend alignment | ✅ Active |
| Swing point detection | Structural levels | ✅ Active |
| Entry distance filter (30 pips) | Skip late entries | ✅ Active |
| **ATR-based SL (1.5x H1 ATR, min 25)** | **+11% WR, +392 pips** | ✅ **NEW v5.4** |
| Proper trailing stop (+15/+5) | Allows TP hits | ✅ Active |
| Session filter | REMOVED | ❌ Disabled |

#### v5.4: ATR-Based Stop Loss (April 18, 2026)

**Problem:** Fixed 20-pip SL was placed too close to recent support/resistance levels. Investigation showed EUR/JPY SL was only 1.1 pips below the recent H4 low, causing premature stops.

**Solution:** SL = max(ATR_H1 * 1.5, 25 pips). Uses H1 ATR for volatility-adaptive stop placement with a minimum floor of 25 pips.

**Backtest results (90 days, 3 pairs):**

| Configuration | Trades | Win Rate | Pips | Profit Factor |
|---------------|--------|----------|------|---------------|
| Fixed 20/20 (v5.3) | 608 | 64.0% | 2,050 | 1.47 |
| H1 ATR No Min + Trail | 586 | 73.5% | 2,274 | 1.46 |
| **H1 ATR Min25 + Trail (v5.4)** | **581** | **75.0%** | **2,442** | **1.50** |
| H4 ATR No Min + Trail | 527 | 87.1% | 3,288 | 1.74 |

H4 ATR had higher WR but avg SL = 67.6 pips (too risky per trade). H1 Min 25 is the sweet spot.

**Implementation:**
- ATR calculated on H1 data (same timeframe as RSI)
- SL distance = max(ATR * 1.5, 25 pips)
- `sl_pips` passed from signal generation to order placement to position management
- `position_sl_pips` dict stores per-position SL for manage_positions()

**SL Distribution (H1 Min 25):**
- 20-30 pips: 43%
- 30-40 pips: 35%
- 40-50 pips: 14%
- 50+ pips: 8%

#### v5.3: Proper Trailing Stop (April 17, 2026)

**Previous behavior (v5.1):** Close position at +15 pips
**New behavior (v5.3):** At +15 pips, activate trailing SL at +5 pips

**Expected outcomes:**
- Best case: +20 pips (TP)
- Worst case (after trailing): +5 pips
- Worst case (before trailing): varies by ATR (avg ~34 pips with v5.4)

#### v5.1: Entry Distance Filter (April 16, 2026)

**Problem:** Swing points become stale in strong trends, causing entries 50-70 pips from swing point.

**Solution:** Skip trades if entry distance > 30 pips from swing point.

#### v5.0: Hybrid Approach (April 16, 2026)

**Signal Logic:**
- **LONG:** Price breaks swing high + RSI > 40 + DI+ > DI-
- **SHORT:** Price breaks swing low + RSI < 60 + DI- > DI+

#### Session Filter Removed

**Reason:** Skipping 62.5% of trading time is not wise. Markets have ranges and profitable trades during all sessions.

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

# v5.4: ATR-Based Stop Loss
TP_PIPS = 20                 # Fixed TP target
MIN_SL_PIPS = 25             # Minimum SL distance (ATR floor)
ATR_PERIOD = 14              # ATR calculation period
ATR_SL_MULTIPLIER = 1.5      # SL = ATR * multiplier

# Trailing Stop (v5.3)
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing at +15 pips
TRAIL_STOP_PIPS = 5       # Move SL to +5 pips when trailing

# Regime Detection (for logging only)
ADX_STRONG_TREND = 40
ADX_RANGE = 25

# Risk Management
POSITION_SIZE = 100000
MAX_OPEN_POSITIONS = 3
```

#### Backtest Results (90 days)

**v5.4 ATR-Based SL (H1 Min 25 + Trail):**
| Pair | Trades | Win Rate | P/L |
|------|--------|----------|-----|
| EUR/JPY | 196 | 70.9% | +433 pips |
| GBP/JPY | 165 | 76.4% | +701 pips |
| AUD/JPY | 220 | 77.7% | +1308 pips |
| **Total** | **581** | **75.0%** | **+2442 pips** |

#### Documentation

- **HYBRID_APPROACH_V5.md**: Complete documentation of the hybrid approach
- **backtest_atr_configurations.py**: Backtest comparing ATR configurations
- **backtest_atr_sl.py**: Backtest comparing ATR SL vs fixed SL

### Migration Resources
- **migration_prompt.md**: Complete guide for migrating from IC Markets REST API to ForexConnectAPI
- **migration_template.py**: Template code with examples of common operations
- **MIGRATION_CHECKLIST.md**: Step-by-step checklist for migration process
- **config.py**: Configuration management for credentials
- **.env.example**: Environment variable template for secure credential storage

## 5. MANDATORY VERIFICATION RULES (READ BEFORE CLAIMING ANYTHING)

### ❌ NEVER DO THESE (AUTOMATIC FAILURE):
- Claim version numbers without reading ACTUAL log output
- State "vX.Y is running" without running `railway logs | grep -E "VERSION|v5\."`
- Report backtest results without running the actual script
- Say "I think..." or "Probably..." or "Likely..."  
- Trust cached information over actual tool output
- Make claims without showing proof from tools

### ✅ REQUIRED BEFORE ANY CLAIM:

**For Version Claims:**
```bash
railway logs --tail 100 2>&1 | grep -E "VERSION|v5\." | head -5
git rev-parse --short HEAD
railway status
```
- Must show ACTUAL output before claiming version

**For Backtest Claims:**
```bash
python backtest_v59_honest.py 2>&1 | grep -E "TOTAL|Win Rate|Trades"
```
- Must run FULL backtest before reporting numbers
- Must verify script uses correct logic (read the code)
- Must confirm ALL 3 pairs are included

**For Code Fix Claims:**
```bash
grep -n "search_term" live_trading_production.py
```
- Must read ACTUAL file at claimed line numbers
- Must run script to verify fix works
- Never claim "FIXED" without seeing proof

### 🔴 PENALTY FOR VIOLATIONS:
When I make unverified claims, you must:
1. Call out exact line where I lied
2. Force me to run verification tool
3. Make me admit mistake explicitly  
4. Require re-verification from scratch

---

## CURRENT LIVE STRATEGY (v5.10.5 - NEAREST SWING FIX)

- **Version:** 5.10.5 (Nearest Swing Fix)
- **File:** `live_trading_production.py` (root directory)
- **Strategy:** Hybrid Approach + Counter-Trend + Mean-Reversion (Nearest Swing)

### v5.10.5 Key Features (May 4, 2026):

| Feature | Impact | Status |
|---------|--------|--------|
| Mean-reversion with NEAREST swing | Catches signals at older swing levels | ✅ ACTIVE |
| Simple peak detection (lookback=1) | Finds ALL nearby support/resistance | ✅ ACTIVE |
| Breakout (most recent swing) | Unchanged | ✅ ACTIVE |
| Counter-trend (most recent swing) | Unchanged | ✅ ACTIVE |
| ATR-based SL (v5.4) | 75.0% WR baseline | ✅ ACTIVE |
| Crash recovery (H4→H1→Proxy) | Auto-fallback for stale levels | ✅ ACTIVE |
| Mean-reversion (35 pip threshold) | No RSI required | ✅ ACTIVE |

### v5.10.5: Nearest Swing Fix (May 4, 2026)

**Problem:** Mean-reversion only checked the MOST RECENT swing level. If an older swing level was closer to current price, it was missed. AUD/JPY had swing_high at 113.205 (28 pips away) but system used 114.432 (150+ pips) because it was more recent.

**Solution:** Added `get_nearest_swing()` method that uses simple peak detection (lookback=1) to find ALL nearby swing levels:
- Mean-reversion now checks distance to CLOSEST swing level, not most recent
- Breakout and counter-trend still use most recent swing (unchanged)
- Signal priority: Breakout → Counter-trend → Mean-reversion (nearest)

**Real FXCM Trade Data (April 29 - BEST day):**
| Date | P/L | Version |
|------|-----|---------|
| April 29 | +356.65 | v5.9 (counter-trend added) |
| April 30 | -36.52 | v5.10 (mean-reversion added) |

### Version History (Quick Reference):
| Version | Date | Key Feature |
|---------|------|-------------|
| 5.10.5 | May 4 | NEAREST SWING FIX - mean-reversion uses closest level |
| 5.10.4 | May 3 | Market hours fix (Sun 21:00 UTC) |
| 5.10.2 | May 1 | KeyError fix, sanity checks, version cleanup |
| 5.10.1 | May 1 | Crash recovery H4→H1→Proxy |
| 5.10 | Apr 30 | Mean-reversion (35 pips, no RSI) |
| 5.9 | Apr 29 | Counter-trend signals (5 pips) |
| 5.8 | Apr 29 | LIMIT orders at swing level |
| 5.7 | Apr 23 | Entry distance filter (15 pips) |

### Deployment Verification:
- **Railway CLI:** `railway logs | grep "v5.10.5"`
- **Deployment ID:** `5edb022b-55f7-409e-b30b-9cb68557267e`
- **VERSION constant:** `VERSION = "5.10.5"` at line 168
- **Signal verification:** Look for `[NEAREST]` in Railway logs |

### Deployment Verification:
- **Railway CLI:** `railway logs | grep "v5.9"`
- **Immutable Fingerprint:** Git commit + MD5 hash in startup log
- **Deployment ID:** Check Railway dashboard matches `2cde8ccd-9073-45ab-817a-4a2118b7884b`

---

## 5. Cursor/Copilot Rules
No `.cursor/rules/` or `.github/copilot-instructions.md` files were found in this repository. Existing guidelines in this `AGENTS.md` should be followed.