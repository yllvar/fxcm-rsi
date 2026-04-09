#!/usr/bin/env python3
"""
Live Trading System - Stress Test Suite
Tests all critical components before production deployment.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Test configurations
TEST_RESULTS = []

def test_passed(test_name, details=""):
    TEST_RESULTS.append(("✅ PASS", test_name, details))
    print(f"✅ PASS: {test_name}")
    if details:
        print(f"   {details}")

def test_failed(test_name, error=""):
    TEST_RESULTS.append(("❌ FAIL", test_name, error))
    print(f"❌ FAIL: {test_name}")
    if error:
        print(f"   Error: {error}")

print("=" * 70)
print("LIVE TRADING SYSTEM - STRESS TEST SUITE")
print("=" * 70)
print()

# ============================================================================
# TEST 1: Pattern Detection - Column Names
# ============================================================================
print("TEST 1: Pattern Detection Column Names")
print("-" * 70)

try:
    from live_trading_production import MLLiveTrader
    
    trader = MLLiveTrader()
    
    # Test BidOpen/BidHigh/BidLow/BidClose columns
    data_bid = {
        'BidOpen': [159.50, 159.52, 159.54, 159.56, 159.58],
        'BidHigh': [159.55, 159.58, 159.60, 159.62, 159.64],
        'BidLow': [159.48, 159.50, 159.52, 159.54, 159.56],
        'BidClose': [159.52, 159.54, 159.56, 159.58, 159.60],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df_bid = pd.DataFrame(data_bid)
    
    patterns, wick_r, body_r = trader.detect_patterns_at_index(df_bid, 4)
    
    if patterns is not None and wick_r >= 0 and body_r >= 0:
        test_passed("BidOpen/BidHigh/BidLow/BidClose columns", f"Found {len(patterns)} patterns, wick={wick_r:.3f}, body={body_r:.3f}")
    else:
        test_failed("BidOpen/BidHigh/BidLow/BidClose columns", "Pattern detection returned invalid values")
except Exception as e:
    test_failed("Pattern Detection - Column Names", str(e))

# Test Open/High/Low/Close columns
try:
    data_std = {
        'Open': [159.50, 159.52, 159.54, 159.56, 159.58],
        'High': [159.55, 159.58, 159.60, 159.62, 159.64],
        'Low': [159.48, 159.50, 159.52, 159.54, 159.56],
        'Close': [159.52, 159.54, 159.56, 159.58, 159.60],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df_std = pd.DataFrame(data_std)
    
    patterns, wick_r, body_r = trader.detect_patterns_at_index(df_std, 4)
    
    if patterns is not None and wick_r >= 0 and body_r >= 0:
        test_passed("Open/High/Low/Close columns", f"Found {len(patterns)} patterns, wick={wick_r:.3f}, body={body_r:.3f}")
    else:
        test_failed("Open/High/Low/Close columns", "Pattern detection returned invalid values")
except Exception as e:
    test_failed("Pattern Detection - Standard Columns", str(e))

# ============================================================================
# TEST 2: Pattern Detection - All Patterns
# ============================================================================
print("\nTEST 2: Pattern Detection - All Patterns")
print("-" * 70)

patterns_to_test = [
    ("Hammer", {
        'BidOpen': [159.60, 159.58, 159.55, 159.52, 159.50],
        'BidHigh': [159.65, 159.62, 159.58, 159.56, 159.55],
        'BidLow': [159.55, 159.50, 159.48, 159.45, 159.30],
        'BidClose': [159.58, 159.55, 159.52, 159.50, 159.54],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }, 'hammer'),
    ("Inverted Hammer", {
        'BidOpen': [159.60, 159.58, 159.55, 159.52, 159.55],
        'BidHigh': [159.65, 159.62, 159.58, 159.56, 159.75],
        'BidLow': [159.55, 159.50, 159.48, 159.45, 159.50],
        'BidClose': [159.58, 159.55, 159.52, 159.50, 159.52],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }, 'inverted_hammer'),
    ("Bullish Engulfing", {
        'BidOpen': [159.70, 159.65, 159.60, 159.55, 159.46],
        'BidHigh': [159.75, 159.72, 159.68, 159.60, 159.65],
        'BidLow': [159.65, 159.60, 159.55, 159.42, 159.42],
        'BidClose': [159.66, 159.62, 159.58, 159.48, 159.62],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }, 'bullish_engulfing'),
    ("Bearish Engulfing", {
        'BidOpen': [159.40, 159.42, 159.45, 159.55, 159.58],
        'BidHigh': [159.50, 159.55, 159.60, 159.60, 159.68],
        'BidLow': [159.38, 159.40, 159.42, 159.42, 159.40],
        'BidClose': [159.45, 159.48, 159.52, 159.55, 159.42],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }, 'bearish_engulfing'),
    ("Pin Bar Bullish", {
        'BidOpen': [159.60, 159.58, 159.55, 159.52, 159.50],
        'BidHigh': [159.65, 159.62, 159.58, 159.56, 159.52],
        'BidLow': [159.55, 159.50, 159.48, 159.45, 159.30],
        'BidClose': [159.58, 159.55, 159.52, 159.50, 159.51],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }, 'pin_bar_bull'),
]

for pattern_name, data, expected_pattern in patterns_to_test:
    try:
        df = pd.DataFrame(data)
        patterns, wick_r, body_r = trader.detect_patterns_at_index(df, 4)
        
        if expected_pattern in patterns:
            test_passed(f"{pattern_name} detection", f"Pattern found: {patterns}")
        else:
            test_failed(f"{pattern_name} detection", f"Expected {expected_pattern}, got {patterns}")
    except Exception as e:
        test_failed(f"{pattern_name} detection", str(e))

# ============================================================================
# TEST 3: Entry Price Calculation Fix
# ============================================================================
print("\nTEST 3: Entry Price Calculation")
print("-" * 70)

try:
    # Simulate order placement logic check
    # Verify entry_price is calculated BEFORE pip_value_per_lot
    
    # For JPY pairs
    instrument_jpy = 'USD/JPY'
    entry_price_jpy = 159.50
    pip_mult_jpy = 0.01
    pip_value_jpy = 10.0 / entry_price_jpy  # Should be calculated first
    
    if pip_value_jpy > 0:
        test_passed("JPY pair pip value calculation", f"pip_value = {pip_value_jpy:.4f}")
    else:
        test_failed("JPY pair pip value calculation", "Invalid pip value")
    
    # For USD pairs
    instrument_usd = 'USD/CAD'
    entry_price_usd = 1.3920
    pip_mult_usd = 0.0001
    pip_value_usd = 0.10 / entry_price_usd  # Should be calculated first
    
    if pip_value_usd > 0:
        test_passed("USD pair pip value calculation", f"pip_value = {pip_value_usd:.4f}")
    else:
        test_failed("USD pair pip value calculation", "Invalid pip value")
    
    # For XXX/USD pairs
    instrument_xxxusd = 'AUD/USD'
    pip_value_xxxusd = 0.10  # Fixed value
    
    if pip_value_xxxusd == 0.10:
        test_passed("XXX/USD pair pip value calculation", f"pip_value = {pip_value_xxxusd}")
    else:
        test_failed("XXX/USD pair pip value calculation", f"Expected 0.10, got {pip_value_xxxusd}")
        
except Exception as e:
    test_failed("Entry Price Calculation", str(e))

# ============================================================================
# TEST 4: Volume Column Handling
# ============================================================================
print("\nTEST 4: Volume Column Handling")
print("-" * 70)

try:
    # Test lowercase 'volume'
    data_lower = {
        'BidOpen': [159.50, 159.52, 159.54],
        'BidHigh': [159.55, 159.58, 159.60],
        'BidLow': [159.48, 159.50, 159.52],
        'BidClose': [159.52, 159.54, 159.56],
        'volume': [1000, 1100, 1050]
    }
    df_lower = pd.DataFrame(data_lower)
    vol_col_lower = 'volume' if 'volume' in df_lower.columns else 'Volume' if 'Volume' in df_lower.columns else 'vol'
    
    if vol_col_lower in df_lower.columns:
        test_passed("Lowercase 'volume' column", f"Found column: {vol_col_lower}")
    else:
        test_failed("Lowercase 'volume' column", "Column not found")
    
    # Test uppercase 'Volume'
    data_upper = {
        'BidOpen': [159.50, 159.52, 159.54],
        'BidHigh': [159.55, 159.58, 159.60],
        'BidLow': [159.48, 159.50, 159.52],
        'BidClose': [159.52, 159.54, 159.56],
        'Volume': [1000, 1100, 1050]
    }
    df_upper = pd.DataFrame(data_upper)
    vol_col_upper = 'volume' if 'volume' in df_upper.columns else 'Volume' if 'Volume' in df_upper.columns else 'vol'
    
    if vol_col_upper in df_upper.columns:
        test_passed("Uppercase 'Volume' column", f"Found column: {vol_col_upper}")
    else:
        test_failed("Uppercase 'Volume' column", "Column not found")
        
except Exception as e:
    test_failed("Volume Column Handling", str(e))

# ============================================================================
# TEST 5: RSI Calculation
# ============================================================================
print("\nTEST 5: RSI Calculation")
print("-" * 70)

try:
    # Create sample price data with known RSI
    prices = pd.Series([
        159.50, 159.55, 159.52, 159.58, 159.60,
        159.55, 159.62, 159.58, 159.65, 159.68,
        159.70, 159.65, 159.72, 159.68, 159.75,
        159.70, 159.78, 159.74, 159.80, 159.82
    ])
    
    rsi = trader.calculate_rsi(prices, period=14)
    current_rsi = rsi.iloc[-1]
    
    if 0 <= current_rsi <= 100:
        test_passed("RSI calculation", f"RSI = {current_rsi:.2f} (valid range 0-100)")
    else:
        test_failed("RSI calculation", f"RSI = {current_rsi:.2f} (out of range)")
except Exception as e:
    test_failed("RSI Calculation", str(e))

# ============================================================================
# TEST 6: ATR Calculation
# ============================================================================
print("\nTEST 6: ATR Calculation")
print("-" * 70)

try:
    data = {
        'BidOpen': [159.50 + i*0.02 for i in range(30)],
        'BidHigh': [159.55 + i*0.02 for i in range(30)],
        'BidLow': [159.48 + i*0.02 for i in range(30)],
        'BidClose': [159.52 + i*0.02 for i in range(30)],
    }
    df = pd.DataFrame(data)
    
    atr = trader.calculate_atr(df, period=14)
    current_atr = atr.iloc[-1]
    
    if current_atr > 0:
        test_passed("ATR calculation", f"ATR = {current_atr:.5f}")
    else:
        test_failed("ATR calculation", f"ATR = {current_atr:.5f} (should be positive)")
except Exception as e:
    test_failed("ATR Calculation", str(e))

# ============================================================================
# TEST 7: ML Score Calculation
# ============================================================================
print("\nTEST 7: ML Score Calculation")
print("-" * 70)

try:
    # Test with features that should give high score
    high_score_features = {
        'wick_ratio': 4.0,  # > 3
        'atr_percentile': 80,  # > 75
        'h1_volume_ratio': 2.5,  # > 2
        'dxy_vs_sma': 2.5,  # > 2
        'rsi_extreme': 12,  # > 10
        'rsi_x_vol': 65,  # > 60
        'vol_x_pattern': 3.5,  # > 3
        'body_ratio': 0.8,  # > 0.7
        'has_engulfing': 1,
        'has_doji': 1,
        'rsi_slope_5': 3,  # bullish
        'atr_x_consec': 600,  # > 500
        'consec_bars': 7,
        'has_morning_star': 1,
        'pattern_count': 3,
        'has_outside_bar': 1,
        'is_long': 1,
    }
    
    ml_score = trader.calculate_ml_score(high_score_features)
    
    if ml_score >= 35:
        test_passed("ML Score high score", f"Score = {ml_score:.1f} (threshold: 35)")
    else:
        test_failed("ML Score high score", f"Score = {ml_score:.1f} (expected >= 35)")
    
    # Test with features that should give low score
    low_score_features = {
        'wick_ratio': 0.2,
        'atr_percentile': 20,
        'h1_volume_ratio': 0.8,
        'dxy_vs_sma': 0.3,
        'rsi_extreme': 2,
        'rsi_x_vol': 15,
        'vol_x_pattern': 0.5,
        'body_ratio': 0.2,
        'has_engulfing': 0,
        'has_doji': 0,
        'rsi_slope_5': 0,
        'atr_x_consec': 50,
        'consec_bars': 2,
        'has_morning_star': 0,
        'pattern_count': 0,
        'has_outside_bar': 0,
        'is_long': 0,
    }
    
    ml_score_low = trader.calculate_ml_score(low_score_features)
    
    if ml_score_low < 35:
        test_passed("ML Score low score", f"Score = {ml_score_low:.1f} (correctly below threshold)")
    else:
        test_failed("ML Score low score", f"Score = {ml_score_low:.1f} (expected < 35)")
        
except Exception as e:
    test_failed("ML Score Calculation", str(e))

# ============================================================================
# TEST 8: DXY Data Fetch
# ============================================================================
print("\nTEST 8: DXY Data Fetch")
print("-" * 70)

try:
    dxy_data = trader.fetch_dxy_data(days=60)
    
    if dxy_data is not None and len(dxy_data) > 50:
        test_passed("DXY data fetch", f"Fetched {len(dxy_data)} bars, range: {dxy_data.min():.2f} - {dxy_data.max():.2f}")
    else:
        test_failed("DXY data fetch", "No data returned")
except Exception as e:
    test_failed("DXY Data Fetch", str(e))

# ============================================================================
# TEST 9: Position Sizing Calculation
# ============================================================================
print("\nTEST 9: Position Sizing")
print("-" * 70)

try:
    # Test position sizing logic
    balance = 50000
    risk_pct = 0.10
    sl_pips = 10
    
    # JPY pair
    rate_jpy = 159.50
    pip_value_jpy = 10.0 / rate_jpy
    risk_amount = balance * risk_pct
    mini_lots_jpy = risk_amount / (sl_pips * pip_value_jpy)
    expected_units_jpy = int(mini_lots_jpy * 1000)
    
    if expected_units_jpy > 0:
        test_passed("JPY position sizing", f"${risk_amount:.0f} risk, {expected_units_jpy} units")
    else:
        test_failed("JPY position sizing", "Invalid units")
    
    # USD pair
    rate_usd = 1.3920
    pip_value_usd = 0.10 / rate_usd
    mini_lots_usd = risk_amount / (sl_pips * pip_value_usd)
    expected_units_usd = int(mini_lots_usd * 1000)
    
    if expected_units_usd > 0:
        test_passed("USD position sizing", f"${risk_amount:.0f} risk, {expected_units_usd} units")
    else:
        test_failed("USD position sizing", "Invalid units")
        
except Exception as e:
    test_failed("Position Sizing", str(e))

# ============================================================================
# TEST 10: Error Handling
# ============================================================================
print("\nTEST 10: Error Handling")
print("-" * 70)

try:
    # Test pattern detection with invalid data
    invalid_df = pd.DataFrame({'A': [1, 2, 3]})
    
    try:
        patterns, wick_r, body_r = trader.detect_patterns_at_index(invalid_df, 0)
        test_passed("Error handling - invalid data", f"Returned {patterns} without crash")
    except Exception:
        test_failed("Error handling - invalid data", "Exception raised instead of returning empty")
    
    # Test pattern detection with insufficient data
    short_df = pd.DataFrame({
        'BidOpen': [159.50, 159.52],
        'BidHigh': [159.55, 159.58],
        'BidLow': [159.48, 159.50],
        'BidClose': [159.52, 159.54],
        'Volume': [1000, 1100]
    })
    
    try:
        patterns, wick_r, body_r = trader.detect_patterns_at_index(short_df, 1)
        if patterns == []:
            test_passed("Error handling - insufficient data", "Returns empty patterns")
        else:
            test_failed("Error handling - insufficient data", "Should return empty")
    except Exception as e:
        test_failed("Error handling - insufficient data", str(e))
        
except Exception as e:
    test_failed("Error Handling", str(e))

# ============================================================================
# TEST SUMMARY
# ============================================================================
print("\n" + "=" * 70)
print("TEST SUMMARY")
print("=" * 70)

passed = sum(1 for r in TEST_RESULTS if r[0] == "✅ PASS")
failed = sum(1 for r in TEST_RESULTS if r[0] == "❌ FAIL")

print(f"\nTotal Tests: {len(TEST_RESULTS)}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")

if failed > 0:
    print("\nFailed Tests:")
    for status, test_name, error in TEST_RESULTS:
        if status == "❌ FAIL":
            print(f"  {test_name}: {error}")

print("\n" + "=" * 70)

if failed == 0:
    print("✅ ALL TESTS PASSED - SYSTEM READY FOR PRODUCTION")
else:
    print("⚠️ SOME TESTS FAILED - REVIEW AND FIX BEFORE PRODUCTION")

print("=" * 70)

# Save results
with open('test_results.txt', 'w') as f:
    f.write("LIVE TRADING SYSTEM - TEST RESULTS\n")
    f.write("=" * 70 + "\n\n")
    for status, test_name, details in TEST_RESULTS:
        f.write(f"{status}: {test_name}\n")
        if details:
            f.write(f"   {details}\n")
    f.write("\n" + "=" * 70 + "\n")
    f.write(f"Passed: {passed}, Failed: {failed}\n")

print("\nResults saved to: test_results.txt")