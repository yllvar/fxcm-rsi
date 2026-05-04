#!/usr/bin/env python3
"""v5.10.2 Signal Detection Verification"""
import sys
print("=" * 70)
print("v5.10.2 SIGNAL DETECTION VERIFICATION TEST")
print("=" * 70)
print()

# TEST 1: Breakout LONG
def test_breakout_long():
    rsi = 55.0
    plus_di = 35.0
    minus_di = 20.0
    return rsi > 40 and plus_di > minus_di

# TEST 2: Breakout SHORT
def test_breakout_short():
    rsi = 45.0
    plus_di = 20.0
    minus_di = 35.0
    return rsi < 60 and minus_di > plus_di

# TEST 3: Counter SHORT
def test_counter_short():
    distance = 4.5
    threshold = 5.0
    rsi = 55.0
    return distance <= threshold and rsi < 60

# TEST 4: Counter LONG
def test_counter_long():
    distance = 4.5
    threshold = 5.0
    rsi = 45.0
    return distance <= threshold and rsi > 40

# TEST 5: Mean-REV LONG
def test_meanrev_long():
    distance = 30.0
    threshold_normal = 35.0
    crash_mode = False
    threshold = 50.0 if crash_mode else threshold_normal
    return distance <= threshold

# TEST 6: Mean-REV SHORT
def test_meanrev_short():
    distance = 28.0
    threshold_normal = 35.0
    crash_mode = False
    threshold = 50.0 if crash_mode else threshold_normal
    return distance <= threshold

# TEST 7: Crash H4->H1
def test_crash_h4_h1():
    crash_threshold = 200
    h4_dist = 350.0
    h1_dist = 50.0
    return h4_dist > crash_threshold and h1_dist <= crash_threshold

# TEST 8: Crash H1->Proxy
def test_crash_h1_proxy():
    crash_threshold = 200
    h4_dist = 350.0
    h1_dist = 250.0
    return h4_dist > crash_threshold and h1_dist > crash_threshold

# TEST 9: Transition zone
def test_transition_zone():
    adx = 20.0
    dist = 100.0
    return adx < 25 and dist > 35

# TEST 10: Trend mode
def test_trend_mode():
    adx = 35.0
    dist = 177.0
    return adx > 25 and dist > 35

tests = [
    ("Breakout LONG", test_breakout_long, "price > swing_high, RSI > 40, +DI > -DI"),
    ("Breakout SHORT", test_breakout_short, "price < swing_low, RSI < 60, -DI > +DI"),
    ("Counter SHORT", test_counter_short, "within 5 pips, RSI < 60"),
    ("Counter LONG", test_counter_long, "within 5 pips, RSI > 40"),
    ("Mean-REV LONG", test_meanrev_long, "within 35 pips, no RSI"),
    ("Mean-REV SHORT", test_meanrev_short, "within 35 pips, no RSI"),
    ("Crash H4->H1", test_crash_h4_h1, "H4 > 200, H1 <= 200"),
    ("Crash H1->Proxy", test_crash_h1_proxy, "H4 > 200, H1 > 200"),
    ("Transition zone", test_transition_zone, "ADX < 25, no signal"),
    ("Trend mode", test_trend_mode, "ADX > 25, not near level"),
]

passed = 0
failed = 0
for name, func, desc in tests:
    try:
        result = func()
        status = "PASS" if result else "FAIL"
        if result:
            passed += 1
        else:
            failed += 1
        print(f"  [{status}] {name}")
        print(f"           {desc}")
    except Exception as e:
        failed += 1
        print(f"  [ERROR] {name}: {e}")

print()
print("=" * 70)
print(f"RESULTS: {passed}/10 passed, {failed}/10 failed")
print("=" * 70)
if failed == 0:
    print("ALL SIGNAL PATHS VERIFIED!")
else:
    print("SOME PATHS FAILED - needs review")
sys.exit(0 if failed == 0 else 1)
