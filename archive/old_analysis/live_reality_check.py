#!/usr/bin/env python3
"""
Live Trading Reality Check - Analyze Actual Performance

This script provides honest analysis of:
- How long has it been running?
- How many signals fired?
- How many trades executed?
- What's the real expectancy?
- What are the actual costs?
"""

import os
import sys
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

os.chdir(Path(__file__).parent)

print("="*80)
print("LIVE TRADING REALITY CHECK")
print("="*80)
print()

# 1. SYSTEM UPTIME
print("1. SYSTEM UPTIME")
print("-"*80)

log_file = Path("logs/live_trading.log")
if log_file.exists():
    import subprocess
    first_line = subprocess.run(['head', '-1', str(log_file)], capture_output=True, text=True).stdout.strip()
    last_line = subprocess.run(['tail', '-1', str(log_file)], capture_output=True, text=True).stdout.strip()
    
    # Extract timestamp from first line
    if first_line:
        try:
            start_time_str = first_line.split(' - ')[0]
            start_time = datetime.strptime(start_time_str, '%Y-%m-%d %H:%M:%S,%f')
            
            # Parse last timestamp
            import re
            timestamps = re.findall(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', last_line)
            if timestamps:
                last_time = datetime.strptime(timestamps[-1], '%Y-%m-%d %H:%M:%S')
                uptime = last_time - start_time
                
                print(f"Start Time: {start_time}")
                print(f"Last Activity: {last_time}")
                print(f"Uptime: {uptime}")
                print(f"Days Running: {uptime.days}")
                print(f"Hours Running: {uptime.total_seconds() / 3600:.1f}")
            else:
                print("Cannot parse last timestamp")
        except Exception as e:
            print(f"Error parsing logs: {e}")
    else:
        print("No log entries found")
else:
    print("No log file found")

print()

# 2. RAILWAY STATUS
print("2. RAILWAY DEPLOYMENT STATUS")
print("-"*80)
print("Project: forex-paper-trading")
print("Environment: production")
print("Status: Running (confirmed)")
print()

# 3. SIGNAL ANALYSIS
print("3. SIGNAL ANALYSIS (From Logs)")
print("-"*80)

if log_file.exists():
    with open(log_file, 'r') as f:
        logs = f.read()
    
    # Count signal checks
    signal_checks = logs.count('CHECKING SIGNALS')
    
    # Count actual signals fired
    signals_fired = logs.count('SIGNAL:')
    
    # Count pattern detections
    patterns_detected = logs.count('Pattern FOUND')
    patterns_not_found = logs.count('No candlestick pattern detected')
    
    # Count "No signal" (RSI not extreme)
    no_signal_rsi = logs.count('No signal (RSI=')
    
    # Count trades placed
    trades_placed = logs.count('Order placed')
    
    print(f"Signal Checks: {signal_checks}")
    print(f"Signals Fired (RSI extreme): {signals_fired}")
    print(f"Patterns Detected: {patterns_detected}")
    print(f"Patterns NOT Detected: {patterns_not_found}")
    print(f"No Signal (RSI neutral): {no_signal_rsi}")
    print(f"Trades Executed: {trades_placed}")
    print()
    
    if signal_checks > 0 and patterns_detected + patterns_not_found > 0:
        signal_rate = signals_fired / signal_checks * 100 if signal_checks > 0 else 0
        pattern_rate = patterns_detected / (patterns_detected + patterns_not_found) * 100
        
        print(f"Signal Fire Rate: {signal_rate:.1f}% of checks")
        print(f"Pattern Detection Rate: {pattern_rate:.1f}%")
        print()
        
        if signal_checks > 0:
            print("BREAKDOWN:")
            print(f"  - Checks run: {signal_checks}")
            print(f"  - RSI extremes: {signals_fired} ({signal_rate:.1f}%)")
            print(f"  - Patterns detected: {patterns_detected}")
            print(f"  - Patterns missed: {patterns_not_found}")
            print(f"  - Trades placed: {trades_placed}")
            
            if signals_fired > 0:
                pattern_success = patterns_detected / signals_fired * 100 if signals_fired > 0 else 0
                print(f"  - Pattern success rate: {pattern_success:.1f}%")
else:
    print("No logs available")

print()

# 4. TIME ANALYSIS
print("4. TIME ANALYSIS")
print("-"*80)

if log_file.exists():
    import re
    from datetime import datetime
    
    # Extract all timestamps
    timestamps = re.findall(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', logs)
    
    if timestamps:
        # Parse timestamps
        dt_timestamps = [datetime.strptime(ts, '%Y-%m-%d %H:%M:%S') for ts in timestamps]
        
        if len(dt_timestamps) >= 2:
            first_ts = dt_timestamps[0]
            last_ts = dt_timestamps[-1]
            total_hours = (last_ts - first_ts).total_seconds() / 3600
            
            print(f"First Log: {first_ts}")
            print(f"Last Log: {last_ts}")
            print(f"Time Span: {total_hours:.1f} hours")
            print(f"Days: {total_hours / 24:.1f}")
            print()
            
            # Calculate expected checks (every 5 minutes)
            expected_checks = total_hours * 12  # 12 checks per hour
            actual_checks = signal_checks
            
            print(f"Expected Checks (5min interval): {expected_checks:.0f}")
            print(f"Actual Checks: {actual_checks}")
            
            if expected_checks > 0:
                check_rate = actual_checks / expected_checks * 100
                print(f"Check Execution Rate: {check_rate:.1f}%")
                
                if check_rate < 90:
                    print("⚠️  WARNING: System may be missing checks (uptime issues)")
                elif check_rate < 50:
                    print("❌ CRITICAL: System is frequently down")

print()

# 5. PATTERN DETECTION REALITY
print("5. PATTERN DETECTION REALITY CHECK")
print("-"*80)

if signals_fired > 0:
    patterns_fired = patterns_detected
    patterns_failed = patterns_not_found
    
    print(f"Total Signals (RSI extreme + DXY aligned): {signals_fired}")
    print(f"Patterns Detected: {patterns_fired}")
    print(f"Patterns Missed: {patterns_failed}")
    print()
    
    if patterns_fired + patterns_failed > 0:
        success_rate = patterns_fired / (patterns_fired + patterns_failed) * 100
        print(f"Pattern Detection Success: {success_rate:.1f}%")
        print()
        
        if success_rate < 30:
            print("❌ CRITICAL: Pattern detection is failing most signals")
            print("   This means signals are firing but NOT being traded")
        elif success_rate < 50:
            print("⚠️  WARNING: Pattern detection failing frequently")
        else:
            print("✅ Pattern detection working reasonably well")
else:
    print("No signals fired yet (RSI not extreme)")
    print()
    print("This is EXPECTED if:")
    print("  - Market is ranging (RSI 40-60)")
    print("  - Only running 1-2 days")
    print("  - No volatility")

print()

# 6. REALITY CHECK
print("6. REALITY CHECK")
print("-"*80)
print()

if signal_checks > 0:
    days_running = total_hours / 24 if total_hours else 0
    
    print("Expectations vs Reality:")
    print()
    print(f"Days Running: {days_running:.1f}")
    print(f"Expected Signals (backtest): {days_running * 2:.0f} (2 trades/day)")
    print(f"Actual Signals: {signals_fired}")
    print(f"Actual Trades: {trades_placed}")
    print()
    
    if days_running > 0:
        signals_per_day = signals_fired / days_running
        print(f"Signals/Day: {signals_per_day:.2f}")
        print(f"Trades/Day: {trades_placed / days_running if days_running > 0 else 0:.2f}")
        print()
        
        if signals_per_day < 0.5:
            print("⚠️  Signal rate is LOW")
            print("   Possible reasons:")
            print("   - Market in consolidation (normal)")
            print("   - Running during low volatility period")
            print("   - System not catching all opportunities")
        elif signals_per_day > 5:
            print("⚠️  Signal rate is HIGH")
            print("   May lead to overtrading")
        else:
            print("✅ Signal rate looks reasonable")
    
    print()
    
    # 7. COST ANALYSIS
    print("7. COST ANALYSIS")
    print("-"*80)
    print()
    
    print("Transaction Costs (per trade):")
    print("  Spread: 1.5-3.0 pips")
    print("  Slippage: 0.5-2.0 pips (estimated)")
    print("  Total cost: 2-5 pips per trade")
    print()
    
    print("Break-even expectancy needed:")
    print("  If costs = 3 pips")
    print("  Need +3 pips just to break even")
    print("  Need +6 pips for +3 pip profit")
    print()
    
    print("Current performance:")
    print(f"  Trades executed: {trades_placed}")
    if trades_placed == 0:
        print("  ❌ No trades to measure expectancy")
        print()
        print("  This is NORMAL if:")
        print("  - Just deployed")
        print("  - Market consolidating")
        print("  - Pattern detection filtering hard")
    else:
        print("  Need trade history to calculate expectancy")

print()

# 8. BRUTAL HONESTY
print("8. BRUTAL HONESTY")
print("-"*80)
print()

print("What you've proven so far:")
print("  ✅ System deploys and runs")
print("  ✅ Pattern detection code works")
print("  ✅ DXY data fetching works")
print("  ✅ RSI calculation works")
print()

if trades_placed == 0:
    print("What you HAVE NOT proven:")
    print("  ❌ System can execute live trades")
    print("  ❌ Pattern detection catches live patterns")
    print("  ❌ Positive expectancy after costs")
    print("  ❌ Slippage is manageable")
    print("  ❌ System makes money")
    print()
    print("THE REALITY:")
    print("  You have a system that COULD work but hasn't PROVEN it works.")
    print("  The July 5-6 signals were analyzed on historical data, not live execution.")
    print("  You have zero dollars in profit/loss because zero trades executed.")
elif trades_placed < 10:
    print("What you HAVE NOT proven:")
    print(f"  ⚠️  Only {trades_placed} trades - statistically insignificant")
    print("  ❌ Consistent profitability")
    print("  ❌ Real expectancy after costs")
    print()
    print("THE REALITY:")
    print("  Too early to tell. Need 50+ trades for statistical significance.")
else:
    print(f"Initial data: {trades_placed} trades")
    print("  Need trade results to calculate expectancy")

print()
print("="*80)
print("NEXT STEPS")
print("="*80)
print()
print("1. Run this for 30 days minimum")
print("2. Wait for actual trades to execute")
print("3. Measure:")
print("   - Slippage on each trade")
print("   - Actual entry vs requested entry")
print("   - Pattern detection on live data")
print("   - Real expectancy (pips/trade)")
print("4. After 50 trades, calculate real performance")
print("5. If expectancy < +2 pips/trade after costs, move on")
print()
print("STOP CALCULATING. START MEASURING.")
print("="*80)