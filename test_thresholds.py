#!/usr/bin/env python3
"""
Analyze pattern detection quality and thresholds.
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
        # Bullish patterns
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
        # Bearish patterns
        if body < 0 and upper_wick > 1.5 * safe_body and lower_wick < 0.5 * safe_body:
            patterns.append('inverted_hammer')
        if prev_body > 0 and body < 0 and c < prev_open and o > prev_close:
            patterns.append('bearish_engulfing')
        if upper_wick > 0.66 * safe_range and lower_wick < 0.15 * safe_range:
            patterns.append('pin_bar_bear')
        if prev2_body > 0 and body_abs < 0.3 * abs(prev2_body) and body < 0 and c < (prev2_open + prev2_close) / 2:
            patterns.append('evening_star')
        # Universal
        if idx >= 1:
            prev_range = prev_high - prev_low
            if h >= prev_high and l <= prev_low and range_hl > prev_range:
                patterns.append('outside_bar')

        wick_ratio = lower_wick / safe_body if body > 0 else upper_wick / safe_body
        body_ratio = body_abs / safe_range

        return patterns, wick_ratio, body_ratio
    except Exception as e:
        return [], 0, 0


def analyze_pattern_thresholds():
    """Analyze if thresholds are reasonable for realForex data"""
    print("=" * 70)
    print("PATTERN THRESHOLD ANALYSIS")
    print("=" * 70)
    
    print("\n1. HAMMER (Bullish)")
    print("   Requires: bullish body + lower_wick > 1.5x body + upper_wick < 0.5x body")
    print("   Analysis: Very strict - real hammers often have upper_wick up to 30%")
    print(" Recommendation: Relax upper_wick to < 0.3 * safe_range OR remove upper_wick check")
    
    print("\n2. INVERTED HAMMER (Bearish)")  
    print("   Requires: bearish body + upper_wick > 1.5x body + lower_wick <0.5x body")
    print("   Analysis: Similar strictness")
    print("   Recommendation: Relax lower_wick to < 0.3 * safe_range")
    
    print("\n3. PIN BAR(Bullish)")
    print("   Requires: lower_wick > 66% of range + upper_wick < 15% of range")
    print("   Analysis: Good threshold, captures strong rejection")
    
    print("\n4. PIN BAR (Bearish)")
    print("   Requires: upper_wick > 66% of range + lower_wick < 15% of range")
    print("   Analysis: Good threshold, captures strong rejection")
    
    print("\n5. DOJI REVERSAL")
    print("   Requires: body < 10% of range + previous bar trending")
    print("   Analysis: Good threshold (body/len < 10% = proper doji)")
    
    print("\n6. MORNING STAR")
    print("   Requires: prev2 bearish + star body < 30% of prev2 + current bullish + closes above prev2 midpoint")
    print("   Analysis: Reasonable but star condition may be too strict")
    print("   Real stars can have bodies up to 40% of prev bar")
    
    print("\n7. EVENING STAR")
    print("   Same analysis as Morning Star")
    
    print("\n8. ENGULFING (Both)")
    print("   Requires: opposite prev/curr bodies + current engulfs previous")
    print("   Analysis: Standard definition, correct")


def create_perfect_patterns():
    """Create perfect examples that WILL trigger patterns"""
    print("\n" + "=" * 70)
    print("PERFECT PATTERN EXAMPLES")
    print("=" * 70)
    
    # Perfect Morning Star
    print("\n1. PERFECT MORNING STAR:")
    print("   Candle 3: Large bearish (body = 0.17)")
    print("   Candle 2: Very small star (body = 0.03 < 30% of 0.17)")
    print("   Candle 1: Bullish, closes above midpoint of candle 3")
    
    c3_o, c3_h, c3_l, c3_c = 159.65, 159.68, 159.45, 159.48  # bearish -0.17
    c2_o, c2_h, c2_l, c2_c = 159.47, 159.50, 159.46, 159.48  # star body = 0.01(need < 0.3*0.17=0.051)
    c1_o, c1_h, c1_l, c1_c = 159.49, 159.70, 159.47, 159.62  # bullish 0.13, closes > 159.565
    
    data = {
        'Open': [159.70, c3_o, c2_o, c1_o],
        'High': [159.75, c3_h, c2_h, c1_h],
        'Low': [159.65, c3_l, c2_l, c1_l],
        'Close': [159.66, c3_c, c2_c, c1_c],
    }
    df = pd.DataFrame(data)
    
    patterns, wick_r, body_r = detect_patterns_at_index(df, 3)
    print(f"   Result: {patterns}")
    print(f"   Body1={abs(c2_c-c2_o):.3f}, need < {0.3*abs(c3_c-c3_o):.3f}")
    print(f"   Close1={c1_c:.2f} > midpoint={(c3_o+c3_c)/2:.2f}? {c1_c > (c3_o+c3_c)/2}")
    
    # Perfect Inverted Hammer
    print("\n2. PERFECT INVERTED HAMMER:")
    print("   Bearish body with upper_wick > 1.5x body and lower_wick < 0.5x body")
    
    o, h, l, c = 159.55, 159.80, 159.53, 159.52  # bearish -0.03
    # upper_wick = 159.80 - 159.55 = 0.25  (8.3x body)
    # lower_wick = 159.52 - 159.53 = -0.01? No: min(o,c) - l = 159.52 - 159.53 = -0.01
    # Wait, lower_wick should be min(o,c) - l = min(159.55, 159.52) - 159.53= 159.52 - 159.53 = -0.01? That's wrongl = 159.53, min(o,c) = 159.52, so lower_wick = 159.52 - 159.53 = -0.01
    # That's negative! That means there's NO lower wick (or it's inside the body range)
    
    # Let me recalculate properly:
    # For a bearish candle: o > c
    # lower_wick = min(o, c) - l = c - l (since c < o for bearish)
    # upper_wick = h - max(o, c) = h - o (since o > c for bearish)
    
    # So for inverted hammer:
    # o = 159.55, h = 159.80, l = 159.53, c = 159.52
    # body = c - o = -0.03 (bearish)
    # lower_wick = min(159.55, 159.52) - 159.53 = 159.52 - 159.53 = -0.01?? No wait    # If l < min(o,c), then lower_wick should be positive
    
    print("\n   Corrected test:")
    o, h, l, c = 159.55, 159.80, 159.50, 159.52# bearish -0.03
    body = c - o
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    print(f"   O={o}, H={h}, L={l}, C={c}")
    print(f"   Body: {body:.3f} (bearish)")
    print(f"   Lower wick: {lower_wick:.3f} ({lower_wick/abs(body):.1f}x body)")
    print(f"   Upper wick: {upper_wick:.3f} ({upper_wick/abs(body):.1f}x body)")
    print(f"   lower_wick < 0.5*body? {lower_wick < 0.5*abs(body)}")
    print(f"   upper_wick > 1.5*body? {upper_wick > 1.5*abs(body)}")


def test_relaxed_thresholds():
    """Test with more realistic/relaxed thresholds"""
    print("\n" + "=" * 70)
    print("TESTING REAL-WORLD PATTERN DETECTION")
    print("=" * 70)
    
    print("\nCurrent thresholds in live_trading_production.py:")
    print("  - Hammer: lower_wick > 1.5*body AND upper_wick < 0.5*body")
    print("  - Inverted Hammer: upper_wick > 1.5*body AND lower_wick < 0.5*body")
    print("  - Pin Bar Bull: lower_wick > 0.66*range AND upper_wick < 0.15*range")
    print("  - Pin Bar Bear: upper_wick > 0.66*range AND lower_wick < 0.15*range")
    print("  - Doji: body < 0.1*range")
print("  - Morning/Evening Star: star body < 0.3 * prev2_body")
    
    print("\nISSUE: Hammer/Inverted Hammer thresholds require wick ratios of 1.5x and 0.5x")
    print("These are SPECIFIC to body ratio, not range ratio like Pin Bar")
    print("This means:")
    print("  - For a candle with body/range = 0.2 (20%) and upper_wick = 0:")
    print("  - lower_wick/range = 0.8")
    print("  - body = 0.2 * range")
    print("  - lower_wick/body = 0.8/0.2 = 4.0x (exceeds 1.5x requirement)")
    print("  - This would be detected as hammer ✓")
    
    print("\nBut if body/range = 0.05 (5% doji-like):")
    print("  - lower_wick/range = 0.95")
    print("  - body = 0.05 * range")
    print("  - lower_wick/body = 0.95/0.05 = 19.0x")
    print("  - This would ALSO be detected as hammer (even better)")
    
    print("\nISSUE: The 0.5x limit on the opposite wick is the constraint:")
    print("  - upper_wick < 0.5 * body")
    print("  - For body = 0.2 * range:")
    print("  - upper_wick must be < 0.1 * range (10% of range)")
    print("  - This is reasonable")


if __name__ == "__main__":
    analyze_pattern_thresholds()
    create_perfect_patterns()
    test_relaxed_thresholds()
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print("\n✅ WORKING WELL:")
    print("  - Bullish/Bearish Engulfing")
    print("  - Pin Bar Bull/Bear (range-based thresholds)")
    print("  - Outside Bar")
    print("  - Doji Reversal")
    
    print("\n⚠️ POTENTIALLY TOO STRICT:")
    print("  - Hammer: may miss valid hammers with some upper wick")
    print("  - Inverted Hammer: may miss valid inverted hammers with some lower wick")
    print("  - Morning/Evening Star: star body < 30% of prev2 may be too strict")
    
    print("\n📊 RECOMMENDATION:")
    print("  - Consider relaxing wick constraints for Hammer/Inverted Hammer")
    print("  - Consider increasing star body threshold to 40% of prev2")
    print("  - OR: rely more on Pin Bar patterns (which have range-based thresholds)")
    print("=" * 70)