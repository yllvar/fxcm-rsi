#!/usr/bin/env python3
"""
Comprehensive candlestick pattern recognition test.
This script creates specific candle formations and verifies pattern detection logic.
"""

import pandas as pd
import numpy as np

def detect_patterns_at_index(df, idx):
    """Detect candlestick patterns at a specific index"""
    if idx < 2:
        return [], 0, 0

    try:
        bar = df.iloc[idx]
        prev = df.iloc[idx-1]
        prev2 = df.iloc[idx-2]

        # Handle FXCM column names (BidOpen or Open)
        open_col = 'BidOpen' if 'BidOpen' in df.columns else 'Open'
        high_col = 'BidHigh' if 'BidHigh' in df.columns else 'High'
        low_col = 'BidLow' if 'BidLow' in df.columns else 'Low'
        close_col = 'BidClose' if 'BidClose' in df.columns else 'Close'

        o = bar[open_col]
        h = bar[high_col]
        l = bar[low_col]
        c = bar[close_col]
        
        body = c - o
        range_hl = h - l
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        body_abs = abs(body)

        prev_open = prev[open_col]
        prev_close = prev[close_col]
        prev_high = prev[high_col]
        prev_low = prev[low_col]
        prev_body = prev_close - prev_open
        
        prev2_open = prev2[open_col]
        prev2_close = prev2[close_col]
        prev2_body = prev2_close - prev2_open

        safe_body = max(body_abs, 0.00001)
        safe_range = max(range_hl, 0.00001)

        patterns = []
        # Bullish patterns (for LONG signals)
        if body > 0 and lower_wick > 1.5 * safe_body and upper_wick < 0.5 * safe_body:
            patterns.append('hammer')
        if prev_body < 0 and body > 0 and c > prev_open and o < prev_close:
            patterns.append('bullish_engulfing')
        if lower_wick > 0.66 * safe_range and upper_wick < 0.15 * safe_range:
            patterns.append('pin_bar_bull')
        if body_abs < 0.1 * safe_range and prev_body < 0:
            patterns.append('doji_reversal')
        if prev2_body < 0 and body_abs < 0.3 * abs(prev2_body) and body > 0 and c > (prev2_open + prev2_close) / 2:
            patterns.append('morning_star')
        if prev_body < 0 and body_abs < 0.5 * abs(prev_body) and o > prev_close and c < prev_open:
            patterns.append('harami_bull')
        # Bearish patterns (for SHORT signals)
        if body < 0 and upper_wick > 1.5 * safe_body and lower_wick < 0.5 * safe_body:
            patterns.append('inverted_hammer')
        if prev_body > 0 and body < 0 and c < prev_open and o > prev_close:
            patterns.append('bearish_engulfing')
        if upper_wick > 0.66 * safe_range and lower_wick < 0.15 * safe_range:
            patterns.append('pin_bar_bear')
        if prev2_body > 0 and body_abs < 0.3 * abs(prev2_body) and body < 0 and c < (prev2_open + prev2_close) / 2:
            patterns.append('evening_star')
        # Universal patterns (both directions)
        if idx >= 1:
            prev_range = prev_high - prev_low
            if h >= prev_high and l <= prev_low and range_hl > prev_range:
                patterns.append('outside_bar')

        wick_ratio = lower_wick / safe_body if body > 0 else upper_wick / safe_body
        body_ratio = body_abs / safe_range

        return patterns, wick_ratio, body_ratio
    except Exception as e:
        print(f"Pattern detection error at index {idx}: {e}")
        return [], 0, 0


def analyze_candle(o, h, l, c):
    """Analyze candle properties"""
    body = c - o
    body_abs = abs(body)
    range_hl = h - l
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    safe_body = max(body_abs, 0.00001)
    safe_range = max(range_hl, 0.00001)
    
    print(f"  Candle: O={o:.5f}, H={h:.5f}, L={l:.5f}, C={c:.5f}")
    print(f"  Body: {body:.5f} ({'bullish' if body > 0 else 'bearish'})")
    print(f"  Range: {range_hl:.5f}")
    print(f"  Body/Range: {body_abs/range_hl:.2%}")
    print(f"  Lower wick: {lower_wick:.5f} ({lower_wick/safe_body:.2f}x body)")
    print(f"  Upper wick: {upper_wick:.5f} ({upper_wick/safe_body:.2f}x body)")


def test_hammer():
    """
    Standard Hammer Definition:
    - Bullish candle (close > open)
    - Small body at top
    - Long lower wick (at least 2x bodylength)
    - Minimal upper wick
    """
    print("\n" + "=" * 70)
    print("TEST 1: HAMMER (Bullish Reversal)")
    print("=" * 70)
    
    # Create a classic hammer
    o, h, l, c = 159.50, 159.55, 159.30, 159.54  # Small bullish body, long lower wick
    
    print("Expected: Hammer detected")
    print("  - Bullish candle")
    print("  - Lower wick > 1.5x body")
    print("  - Upper wick < 0.5x body")
    analyze_candle(o, h, l, c)
    
    # Create DataFrame
    data = {
        'Open': [159.60, 159.58, 159.55, 159.52, o],
        'High': [159.65, 159.62, 159.58, 159.56, h],
        'Low': [159.55, 159.50, 159.48, 159.45, l],
        'Close': [159.58, 159.55, 159.52, 159.50, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Wick ratio: {wick_ratio:.2f}")
    print(f"  Body ratio: {body_ratio:.2f}")
    print(f"  Status: {'✅ PASS' if 'hammer' in patterns else '❌ FAIL'}")
    
    # Verify math
    body = c - o
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    print(f"\n  Manual check:")
    print(f"    body > 0: {body > 0}")
    print(f"    lower_wick({lower_wick:.4f}) > 1.5 * body({abs(body):.4f}) = {lower_wick > 1.5 * abs(body)}")
    print(f"    upper_wick({upper_wick:.4f}) < 0.5 * body({abs(body):.4f}) = {upper_wick < 0.5 * abs(body)}")


def test_inverted_hammer():
    """
    Standard Inverted Hammer Definition:
    - Bearish candle (close < open)
    - Small body at bottom
    - Long upper wick (at least 2x body length)
    - Minimal lower wick
    """
    print("\n" + "=" * 70)
    print("TEST 2: INVERTED HAMMER (Bearish Reversal)")
    print("=" * 70)
    
    # Create a classic inverted hammer
    o, h, l, c = 159.55, 159.75, 159.50, 159.52  # Small bearish body, long upper wick
    
    print("Expected: Inverted hammer detected")
    print("  - Bearish candle")
    print("  - Upper wick > 1.5x body")
    print("  - Lower wick < 0.5x body")
    analyze_candle(o, h, l, c)
    
    data = {
        'Open': [159.60, 159.58, 159.55, 159.52, o],
        'High': [159.65, 159.62, 159.58, 159.56, h],
        'Low': [159.55, 159.50, 159.48, 159.45, l],
        'Close': [159.58, 159.55, 159.52, 159.50, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Wick ratio: {wick_ratio:.2f}")
    print(f"  Body ratio: {body_ratio:.2f}")
    print(f"  Status: {'✅ PASS' if 'inverted_hammer' in patterns else '❌ FAIL'}")


def test_bullish_engulfing():
    """
    Standard Bullish Engulfing Definition:
    - Previous candle: Bearish (close < open)
    - Current candle: Bullish (close > open)
    - Current body engulfs previous body
    """
    print("\n" + "=" * 70)
    print("TEST 3: BULLISH ENGULFING")
    print("=" * 70)
    
    # Previous: Bearish candle
    prev_o, prev_h, prev_l, prev_c = 159.55, 159.60, 159.45, 159.48
    
    # Current: Bullish candle that engulfs previous
    o, h, l, c = 159.46, 159.65, 159.42, 159.62
    
    print("Expected: Bullish engulfing detected")
    print(f"  Previous candle: O={prev_o:.2f}, C={prev_c:.2f} (bearish: {prev_c < prev_o})")
    print(f"  Current candle: O={o:.2f}, C={c:.2f} (bullish: {c > o})")
    print(f"  Engulfing: current_open({o:.2f}) < prev_close({prev_c:.2f}) and current_close({c:.2f}) > prev_open({prev_o:.2f})")
    
    data = {
        'Open': [159.70, 159.65, 159.60, prev_o, o],
        'High': [159.75, 159.72, 159.68, prev_h, h],
        'Low': [159.65, 159.60, 159.55, prev_l, l],
        'Close': [159.66, 159.62, 159.58, prev_c, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'bullish_engulfing' in patterns else '❌ FAIL'}")


def test_bearish_engulfing():
    """
    Standard Bearish Engulfing Definition:
    - Previous candle: Bullish (close > open)
    - Current candle: Bearish (close < open)
    - Current body engulfs previous body
    """
    print("\n" + "=" * 70)
    print("TEST 4: BEARISH ENGULFING")
    print("=" * 70)
    
    # Previous: Bullish candle
    prev_o, prev_h, prev_l, prev_c = 159.45, 159.60, 159.42, 159.55
    
    # Current: Bearish candle that engulfs previous
    o, h, l, c = 159.58, 159.68, 159.40, 159.42
    
    print("Expected: Bearish engulfing detected")
    print(f"  Previous candle: O={prev_o:.2f}, C={prev_c:.2f} (bullish: {prev_c > prev_o})")
    print(f"  Current candle: O={o:.2f}, C={c:.2f} (bearish: {c < o})")
    print(f"  Engulfing: current_open({o:.2f}) > prev_close({prev_c:.2f}) and current_close({c:.2f}) < prev_open({prev_o:.2f})")
    
    data = {
        'Open': [159.40, 159.42, 159.45, prev_o, o],
        'High': [159.50, 159.55, 159.60, prev_h, h],
        'Low': [159.38, 159.40, 159.42, prev_l, l],
        'Close': [159.45, 159.48,159.52, prev_c, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'bearish_engulfing' in patterns else '❌ FAIL'}")


def test_doji_reversal():
    """
    Standard Doji Definition:
    - very small body (open ≈ close)
    - Long wicks
    - For reversal: previous candle should be trending
    """
    print("\n" + "=" * 70)
    print("TEST 5: DOJI REVERSAL (after bearish trend)")
    print("=" * 70)
    
    # Previous: Bearish candle
    prev_o, prev_h, prev_l, prev_c = 159.55, 159.60, 159.45, 159.48
    
    # Current: Doji (open ≈ close)
    o, h, l, c = 159.50, 159.60, 159.40, 159.505  # Very small body
    
    print("Expected: Doji reversal detected")
    range_hl = h - l
    body_abs = abs(c - o)
    print(f"  Body: {body_abs:.5f}")
    print(f"  Range: {range_hl:.5f}")
    print(f"  Body/Range: {body_abs/range_hl:.2%} (should be < 10%)")
    print(f"  Previous candle: bearish = {prev_c < prev_o}")
    
    data = {
        'Open': [159.70, 159.65, 159.60, prev_o, o],
        'High': [159.75, 159.72, 159.68, prev_h, h],
        'Low': [159.65, 159.60, 159.55, prev_l, l],
        'Close': [159.66, 159.62, 159.58, prev_c, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Body ratio: {body_ratio:.2f}")
    print(f"  Status: {'✅ PASS' if 'doji_reversal' in patterns else '❌ FAIL'}")


def test_pin_bar_bull():
    """
    Standard Pin Bar (Bullish) Definition:
    - Long lower wick (at least 2/3 of range)
    - Small upper wick (less than 1/3 of range)
    - Body can be either direction
    """
    print("\n" + "=" * 70)
    print("TEST 6: PIN BAR BULLISH")
    print("=" * 70)
    
    # Classic pin bar with long lower wick
    o, h, l, c = 159.50, 159.52, 159.30, 159.51
    
    print("Expected: Pin bar bull detected")
    range_hl = h - l
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    print(f"  Range: {range_hl:.5f}")
    print(f"  Lower wick: {lower_wick:.5f} ({lower_wick/range_hl:.1%} of range, target > 66%)")
    print(f"  Upper wick: {upper_wick:.5f} ({upper_wick/range_hl:.1%} of range, target < 15%)")
    
    data = {
        'Open': [159.60, 159.58, 159.55, 159.52, o],
        'High': [159.65, 159.62, 159.58, 159.56, h],
        'Low': [159.55, 159.50, 159.48, 159.45, l],
        'Close': [159.58, 159.55, 159.52, 159.50, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'pin_bar_bull' in patterns else '❌ FAIL'}")


def test_pin_bar_bear():
    """
    Standard Pin Bar (Bearish) Definition:
    - Long upper wick (at least 2/3 of range)
    - Small lower wick (less than 1/3 of range)
    - Body can be either direction
    """
    print("\n" + "=" * 70)
    print("TEST 7: PIN BAR BEARISH")
    print("=" * 70)
    
    # Classic pin bar with long upper wick
    o, h, l, c = 159.50, 159.72, 159.48, 159.51
    
    print("Expected: Pin bar bear detected")
    range_hl = h - l
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    print(f"  Range: {range_hl:.5f}")
    print(f"  Upper wick: {upper_wick:.5f} ({upper_wick/range_hl:.1%} of range, target > 66%)")
    print(f"  Lower wick: {lower_wick:.5f} ({lower_wick/range_hl:.1%} of range, target < 15%)")
    
    data = {
        'Open': [159.60, 159.58, 159.55, 159.52, o],
        'High': [159.65, 159.62, 159.58, 159.56, h],
        'Low': [159.55, 159.50, 159.48, 159.45, l],
        'Close': [159.58, 159.55, 159.52, 159.50, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'pin_bar_bear' in patterns else '❌ FAIL'}")


def test_outside_bar():
    """
    Standard Outside Bar Definition:
    - Current high > previous high
    - Current low < previous low
    - Current range > previous range
    """
    print("\n" + "=" * 70)
    print("TEST 8: OUTSIDE BAR")
    print("=" * 70)
    
    # Previous candle
    prev_o, prev_h, prev_l, prev_c = 159.50, 159.58, 159.45, 159.55
    
    # Current candle that engulfs range
    o, h, l, c = 159.48, 159.65, 159.42, 159.60
    
    print("Expected: Outside bar detected")
    print(f"  Previous: H={prev_h:.2f}, L={prev_l:.2f}, Range={prev_h-prev_l:.2f}")
    print(f"  Current: H={h:.2f}, L={l:.2f}, Range={h-l:.2f}")
    print(f"  High engulfing: {h} > {prev_h} = {h > prev_h}")
    print(f"  Low engulfing: {l} < {prev_l} = {l < prev_l}")
    print(f"  Range expansion: {h-l} > {prev_h-prev_l} = {(h-l) > (prev_h-prev_l)}")
    
    data = {
        'Open': [159.70, 159.65, 159.60, prev_o, o],
        'High': [159.75, 159.72, 159.68, prev_h, h],
        'Low': [159.65, 159.60, 159.55, prev_l, l],
        'Close': [159.66, 159.62, 159.58, prev_c, c],
        'Volume': [1000, 1100, 1050, 1200, 1150]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 4)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'outside_bar' in patterns else '❌ FAIL'}")


def test_morning_star():
    """
    Standard Morning Star Definition:
    - First candle: Large bearish candle
    - Second candle: Small body (star)
    - Third candle: Large bullish candle closing above midpoint of first candle
    """
    print("\n" + "=" * 70)
    print("TEST 9: MORNING STAR")
    print("=" * 70)
    
    # Candle 3: Large bearish (2 bars ago)
    c3_o, c3_h, c3_l, c3_c = 159.65, 159.68, 159.45, 159.48
    
    # Candle 2: Small body (star) (1 bar ago)
    c2_o, c2_h, c2_l, c2_c = 159.47, 159.52, 159.44, 159.49
    
    # Candle 1: Bullish closing above midpoint of candle 3
    c1_o, c1_h, c1_l, c1_c = 159.50, 159.65, 159.48, 159.60
    
    print("Expected: Morning star detected")
    print(f"  Candle 3 (bearish): O={c3_o:.2f}, C={c3_c:.2f}, body={abs(c3_c-c3_o):.2f}")
    print(f"  Candle 2 (star): body={abs(c2_c-c2_o):.2f} (< 30% of candle 3 body)")
    print(f"  Candle 1 (bullish): O={c1_o:.2f}, C={c1_c:.2f}")
    print(f"  Candle 1 closes > midpoint of candle 3: {c1_c} > {(c3_o+c3_c)/2:.2f} = {c1_c > (c3_o+c3_c)/2}")
    
    data = {
        'Open': [159.70, c3_o, c2_o, c1_o],
        'High': [159.75, c3_h, c2_h, c1_h],
        'Low': [159.65, c3_l, c2_l, c1_l],
        'Close': [159.66, c3_c, c2_c, c1_c],
        'Volume': [1000, 1100, 1050, 1200]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 3)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'morning_star' in patterns else '❌ FAIL'}")


def test_evening_star():
    """
    Standard Evening Star Definition:
    - First candle: Large bullish candle
    - Second candle: Small body (star)
    - Third candle: Large bearish candle closing below midpoint of first candle
    """
    print("\n" + "=" * 70)
    print("TEST 10: EVENING STAR")
    print("=" * 70)
    
    # Candle 3: Large bullish (2 bars ago)
    c3_o, c3_h, c3_l, c3_c = 159.45, 159.68, 159.42, 159.65
    
    # Candle 2: Small body (star) (1 bar ago)
    c2_o, c2_h, c2_l, c2_c = 159.64, 159.70, 159.60, 159.62
    
    # Candle 1: Bearish closing below midpoint of candle 3
    c1_o, c1_h, c1_l, c1_c = 159.60, 159.62, 159.40, 159.42
    
    print("Expected: Evening star detected")
    print(f"  Candle 3 (bullish): O={c3_o:.2f}, C={c3_c:.2f}, body={abs(c3_c-c3_o):.2f}")
    print(f"  Candle 2 (star): body={abs(c2_c-c2_o):.2f} (< 30% of candle 3 body)")
    print(f"  Candle 1 (bearish): O={c1_o:.2f}, C={c1_c:.2f}")
    print(f"  Candle 1 closes < midpoint of candle 3: {c1_c} < {(c3_o+c3_c)/2:.2f} = {c1_c < (c3_o+c3_c)/2}")
    
    data = {
        'Open': [159.40, c3_o, c2_o, c1_o],
        'High': [159.50, c3_h, c2_h, c1_h],
        'Low': [159.38, c3_l, c2_l, c1_l],
        'Close': [159.45, c3_c, c2_c, c1_c],
        'Volume': [1000, 1100, 1050, 1200]
    }
    df = pd.DataFrame(data)
    
    patterns, wick_ratio, body_ratio = detect_patterns_at_index(df, 3)
    
    print(f"\nResult: {patterns}")
    print(f"  Status: {'✅ PASS' if 'evening_star' in patterns else '❌ FAIL'}")


def test_real_world_scenario():
    """Test with real-world looking H1 data that might appear during trading"""
    print("\n" + "=" * 70)
    print("TEST 11: REAL-WORLD H1 SCENARIO (USD/CAD)")
    print("=" * 70)
    
    # Simulate 4 hours of H1 data during a potential reversal
    data = {
        'Open': [1.3920, 1.3918, 1.3915, 1.3917, 1.3919],
        'High': [1.3925, 1.3922, 1.3920, 1.3923, 1.3928],
        'Low': [1.3915, 1.3912, 1.3910, 1.3913, 1.3916],
        'Close': [1.3918, 1.3915, 1.3917, 1.3920, 1.3925],
        'Volume': [5200, 4800, 5500, 5100, 6000]
    }
    
    df = pd.DataFrame(data)
    print("H1 bars during potential reversal:")
    print(df.to_string(index=False))
    
    # Check each of the last 3 bars for patterns
    print("\nChecking last 3 H1 bars for patterns:")
    for i in range(max(0, len(df)-3), len(df)):
        idx = i
        patterns, wick_r, body_r = detect_patterns_at_index(df, idx)
        bar = df.iloc[idx]
        print(f"\n  Bar {idx+1} (O={bar['Open']:.4f}, H={bar['High']:.4f}, L={bar['Low']:.4f}, C={bar['Close']:.4f}):")
        print(f"    Patterns: {patterns if patterns else 'None'}")
        print(f"    Wick ratio: {wick_r:.3f}, Body ratio: {body_r:.3f}")


if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("CANDLESTICK PATTERN RECOGNITION TEST SUITE")
    print("=" * 70)
    
    test_hammer()
    test_inverted_hammer()
    test_bullish_engulfing()
    test_bearish_engulfing()
    test_doji_reversal()
    test_pin_bar_bull()
    test_pin_bar_bear()
    test_outside_bar()
    test_morning_star()
    test_evening_star()
    test_real_world_scenario()
    
    print("\n" + "=" * 70)
    print("TEST SUITE COMPLETE")
    print("=" * 70)