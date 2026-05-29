# Test Suite — 212 pass, 30 pre-existing fail

```bash
python -m pytest tests/ -v
```

212 tests pass. 30 failures are pre-existing — all test the LIMIT/pending order system that was removed in v78.

## Test Files

### `test_live_trading.py` (25 tests)
Core signal logic tests. Covers RSI calculation, trend detection (H4 ADX+DI), and basic signal flow. Uses H4 trend detection logic from v6.0-6.6 (not current H1 6-bar trend filter).

### `test_v62.py` (~85 tests)
v6.2-era suite. Covers swing detection, 4 signal paths, H4+H1 trend filters, position management, data integrity, stress tests.

### `test_v63.py` (~80 tests)
v6.3-era suite. Signal path coverage, priority routing, trend gates, exit logic, risk controls, edge cases, P1 filter, bar dedup.

### `test_v67_gap_coverage.py` (~40 tests)
v6.7+ features: RSI gates, correlation filter, bar dedup timing, P1 filter, manage_positions.

### `test_v69_double_limit_fix.py` (12 tests)
Stale LIMIT cancellation tests for v6.9.0 legacy double-limit fix. **FAILS** — LIMIT system removed.

### `test_v691_double_limit_fix_v2.py` (~18 tests)
v6.9.1 improved safety net with OID-based order identification. **FAILS** — LIMIT system removed.

### `test_v692_limit_lifecycle.py` (14 tests)
LIMIT lifecycle management. **FAILS** — LIMIT system removed.

## What's Covered

| Category | Test Files |
|----------|-----------|
| Swing detection (peaks, nearest swing) | v62, v63 |
| 4 signal paths + priority routing | v62, v63 |
| P1 filter (<2p from swing) | v63, v67 |
| H4 ADX+DI trend filter | v62, v63 |
| H1 trend filter (8-bar DI) | v63 |
| RSI gates | v63, v67 |
| Position management (TP, SL, cooldown) | v62, v63, v67 |
| Risk controls (max 3 positions, spread, weekend) | v63 |
| Bar dedup (1 signal per H1 bar) | v63, v67 |
| Correlation filter | v67 |
| LIMIT lifecycle (v6.9.2) — **pre-existing fail** | v692 |
| Stale LIMIT cancel — **pre-existing fail** | v69, v691 |
| Data integrity (NaN, inf, empty, sorting) | v62 |
| Edge cases (identical bars, massive spikes) | v62, v63 |

## Gaps (not tested)

- M15 4h swing filter (`_is_m15_low_broken`, `_is_m15_high_broken`)
- M5 MARKET entry path (`M5EntryManager`)
- v79 stale order cleanup
- Unicode/em dash handling
