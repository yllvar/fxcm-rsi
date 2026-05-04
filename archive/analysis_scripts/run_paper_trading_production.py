#!/usr/bin/env python3
"""
Production Live Trading - RSI Multi-Timeframe Strategy
Replaces the old paper trading with live FXCM trading
"""

# Import and run the live trading production script
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Run live trading
from live_trading_production import main

if __name__ == "__main__":
    main()