# Test Suite — 245 tests

```bash
python -m pytest tests/ -v
```

## Test Files

### `test_live_trading.py` (25 tests)
Core signal logic tests for the original hybrid approach. Covers RSI calculation, trend detection (H4 ADX+DI), and basic signal flow. **NOTE:** These use H4 trend detection logic from v6.0-6.6. Some tests may not reflect current H1 trend filter (added v6.7).

### `test_v62.py` (~85 tests)
Comprehensive v6.2-era test suite. Covers:
- Swing detection (strict peaks, nearest swing)
- 4 signal paths (MR SHORT → BO SHORT → MR LONG → BO LONG)
- Trend filter (H4 ADX+DI, H1 DI check)
- Position management (TP, SL, cooldown)
- Data integrity, stress tests, market scenarios

### `test_v63.py` (~80 tests)
v6.3-era tests with deeper signal path coverage. Covers:
- Individual test classes per signal path (Path1-4)
- Priority routing (shorter distance wins)
- Trend filter gates (H4 + H1)
- Exit logic (TP/SL calculations)
- Risk controls (cooldown, max positions, spread, weekend)
- Edge cases & negative tests
- P1 filter (v6.7), bar dedup, full pipeline

### `test_v67_gap_coverage.py` (~40 tests)
v6.7+ feature coverage: RSI gates, place_order, correlation filter, bar dedup timing, check_signals guards, manage_positions (TP/SL), trailing (archived), P1 filter, log messages.

### `test_v69_double_limit_fix.py` (12 tests)
Stale LIMIT cancellation + safety net for LEGACY double-limit fix (v6.9.0).

### `test_v691_double_limit_fix_v2.py` (~18 tests)
Improved safety net with column mapping tests (OID-based order identification) for v6.9.1.

### `test_v692_limit_lifecycle.py` (14 tests)
LIMIT lifecycle management: young LIMITs not cancelled prematurely, pending-alive skips signals, filled/expired → clean tracking (v6.9.2).

## What's Covered

| Category | Test Files |
|----------|-----------|
| Swing detection (peaks, nearest swing) | v62, v63 |
| 4 signal paths + priority routing | v62, v63 |
| P1 filter (<2p from swing) | v63, v67 |
| H4 ADX+DI trend filter | v62, v63 |
| H1 trend filter (8-bar DI) | v63 |
| RSI gates (MR needs >65/<35, BO needs >40/<60) | v63, v67 |
| Position management (TP, SL, cooldown) | v62, v63, v67 |
| Risk controls (max 3 positions, spread, weekend) | v63 |
| Bar dedup (1 signal per H1 bar) | v63, v67 |
| Correlation filter | v67 |
| LIMIT lifecycle (v6.9.2) | v692 |
| Stale LIMIT cancel + safety net | v69, v691 |
| Data integrity (NaN, inf, empty, sorting) | v62 |
| Edge cases (identical bars, massive spikes) | v62, v63 |
| Negative tests (wrong col names, negative prices) | v62, v63 |
