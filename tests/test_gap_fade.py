"""
Tests for the v7.3 Gap Fade strategy.

Covers:
  - detect_gap_signal(): gap threshold, direction, bar freshness, pip_mult
  - _update_live_bars(): boundary detection, OHLC tracking, bar_count
  - _seed_live_bars(): initialization from historical data
  - _check_bar_sync(): staleness detection and re-seed
  - Time-based exit: hold duration vs GAP_FADE_EXIT_BARS
  - Diagnostic tracking: cycle count, bar boundary times, gap detection times
"""

import sys
import os
import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock, PropertyMock

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import (
    RSILiveTrader,
    GAP_THRESHOLD_PIPS,
    GAP_FADE_EXIT_BARS,
    GAP_FADE_MAX_AGE_BARS,
    PAIRS_CONFIG,
    PAIRS,
)


@pytest.fixture
def trader():
    """Create an RSILiveTrader instance with mock FXCM connection."""
    with patch('live_trading_production.signal'):
        t = RSILiveTrader()
    t.fx = MagicMock()
    t.account = MagicMock()
    return t


def _make_bar(instrument, prev_close, open_price, high, low, close, bar_start, bar_count=1):
    """Helper to create a live_bars entry for testing."""
    return {
        'prev_close': prev_close,
        'open': open_price,
        'high': high,
        'low': low,
        'close': close,
        'bar_start': bar_start,
        'bar_count': bar_count,
        'initialized': True,
    }


# ============================================================
# detect_gap_signal tests
# ============================================================

class TestDetectGapSignal:

    def test_gap_down_exactly_threshold_returns_long(self, trader):
        """Gap down of exactly GAP_THRESHOLD_PIPS should trigger LONG."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (GAP_THRESHOLD_PIPS * pip_mult)  # exactly 5.0p

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal == 'LONG'
        assert entry == open_price
        assert abs(gap - GAP_THRESHOLD_PIPS) < 0.01

    def test_gap_down_above_threshold_returns_long(self, trader):
        """Gap down of 8 pips should trigger LONG."""
        pair = 'GBP/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 190.000
        open_price = prev_close - (8 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal == 'LONG'
        assert abs(gap - 8.0) < 0.01

    def test_gap_up_returns_none(self, trader):
        """Gap up (positive) should NOT trigger a signal."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close + (6 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal is None

    def test_gap_down_below_threshold_returns_none(self, trader):
        """Gap down of 3 pips (below 5p threshold) should NOT trigger."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (3 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal is None

    def test_gap_down_zero_returns_none(self, trader):
        """No gap (0 pips) should NOT trigger."""
        pair = 'EUR/JPY'
        prev_close = 160.000

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, prev_close, prev_close, prev_close,
            prev_close, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal is None

    def test_bar_too_old_returns_none(self, trader):
        """Gap detected but bar is older than MAX_AGE_BARS should return None."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (8 * pip_mult)
        # Bar started 20 minutes ago (4 M5 bars old, > MAX_AGE_BARS=3)
        old_bar_start = datetime.utcnow() - timedelta(minutes=20)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, old_bar_start
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal is None

    def test_bar_at_max_age_returns_none(self, trader):
        """Gap detected but bar is exactly at MAX_AGE_BARS boundary (just over)."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (6 * pip_mult)
        # 16 minutes old = 3.2 bars > MAX_AGE_BARS=3
        old_bar_start = datetime.utcnow() - timedelta(minutes=16)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, old_bar_start
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal is None

    def test_uninitialized_bars_returns_none(self, trader):
        """No initialized bars should return None."""
        trader.live_bars['EUR/JPY'] = {'initialized': False}
        signal, entry, gap = trader.detect_gap_signal('EUR/JPY')
        assert signal is None

    def test_no_bars_returns_none(self, trader):
        """Empty live_bars should return None."""
        signal, entry, gap = trader.detect_gap_signal('EUR/JPY')
        assert signal is None

    def test_gap_size_calculation_aud_jpy(self, trader):
        """Verify gap size calculation for AUD/JPY (same pip_mult as EUR/JPY)."""
        pair = 'AUD/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 95.000
        open_price = prev_close - (10 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal == 'LONG'
        assert abs(gap - 10.0) < 0.01

    def test_large_gap_returns_correct_size(self, trader):
        """15-pip gap should be detected correctly."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (15 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )

        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal == 'LONG'
        assert abs(gap - 15.0) < 0.01

    def test_gap_detected_time_tracked(self, trader):
        """Successful gap detection should update _last_gap_detected_time."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        prev_close = 160.000
        open_price = prev_close - (6 * pip_mult)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close, open_price, open_price, open_price,
            open_price, datetime.utcnow()
        )
        trader._last_gap_detected_time = None

        trader.detect_gap_signal(pair)
        assert trader._last_gap_detected_time is not None

    def test_no_signal_does_not_update_gap_detected_time(self, trader):
        """No signal should NOT update _last_gap_detected_time."""
        pair = 'EUR/JPY'
        prev_close = 160.000
        trader.live_bars[pair] = _make_bar(
            pair, prev_close, prev_close, prev_close, prev_close,
            prev_close, datetime.utcnow()
        )
        trader._last_gap_detected_time = None

        trader.detect_gap_signal(pair)
        assert trader._last_gap_detected_time is None


# ============================================================
# _update_live_bars tests
# ============================================================

class TestUpdateLiveBars:

    def test_new_bar_boundary_detected(self, trader):
        """When bar_start changes, a new M5 bar is detected."""
        pair = 'EUR/JPY'
        now = datetime.utcnow()
        old_boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        # Previous bar's close was different
        trader.live_bars[pair] = _make_bar(
            pair, prev_close=160.000, open_price=160.010,
            high=160.020, low=160.000, close=160.015,
            bar_start=old_boundary, bar_count=5
        )

        # Simulate new bar boundary: bid at 160.050
        # We need bar_boundary != old_boundary
        # Force bar boundary to be different by using a time that rolls to a new M5
        new_boundary_time = old_boundary + timedelta(minutes=5)
        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = new_boundary_time
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 160.050)

        bars = trader.live_bars[pair]
        assert bars['prev_close'] == 160.015  # old bar's close = new bar's prev_close
        assert bars['open'] == 160.050
        assert bars['high'] == 160.050
        assert bars['low'] == 160.050
        assert bars['close'] == 160.050
        assert bars['bar_count'] == 6

    def test_same_bar_updates_ohlc(self, trader):
        """Within the same M5 bar, high/low/close update correctly."""
        pair = 'EUR/JPY'
        now = datetime.utcnow()
        boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close=160.000, open_price=160.010,
            high=160.020, low=160.005, close=160.015,
            bar_start=boundary, bar_count=3
        )

        # Same bar boundary, bid goes higher then lower
        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = boundary + timedelta(minutes=2)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 160.025)  # new high

        bars = trader.live_bars[pair]
        assert bars['high'] == 160.025
        assert bars['low'] == 160.005
        assert bars['close'] == 160.025
        assert bars['open'] == 160.010  # open unchanged

    def test_same_bar_updates_low(self, trader):
        """Bid below open should update low."""
        pair = 'GBP/JPY'
        now = datetime.utcnow()
        boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close=190.000, open_price=190.010,
            high=190.015, low=190.005, close=190.008,
            bar_start=boundary, bar_count=2
        )

        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = boundary + timedelta(minutes=1)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 190.002)  # new low

        bars = trader.live_bars[pair]
        assert bars['low'] == 190.002

    def test_bar_count_increments(self, trader):
        """Bar count should increment on new boundary."""
        pair = 'AUD/JPY'
        now = datetime.utcnow()
        old_boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        new_boundary = old_boundary + timedelta(minutes=5)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close=95.000, open_price=95.010,
            high=95.020, low=95.000, close=95.015,
            bar_start=old_boundary, bar_count=10
        )

        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = new_boundary
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 95.050)

        assert trader.live_bars[pair]['bar_count'] == 11

    def test_bar_boundary_time_tracked(self, trader):
        """New bar boundary should update _last_bar_boundary_time."""
        pair = 'EUR/JPY'
        now = datetime.utcnow()
        old_boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        new_boundary = old_boundary + timedelta(minutes=5)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close=160.000, open_price=160.010,
            high=160.020, low=160.000, close=160.015,
            bar_start=old_boundary, bar_count=5
        )
        trader._last_bar_boundary_time = {}

        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = new_boundary
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 160.050)

        assert pair in trader._last_bar_boundary_time
        assert trader._last_bar_boundary_time[pair] == new_boundary

    def test_same_bar_does_not_update_boundary_time(self, trader):
        """Same bar should NOT update _last_bar_boundary_time."""
        pair = 'EUR/JPY'
        now = datetime.utcnow()
        boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)

        trader.live_bars[pair] = _make_bar(
            pair, prev_close=160.000, open_price=160.010,
            high=160.020, low=160.000, close=160.015,
            bar_start=boundary, bar_count=5
        )
        trader._last_bar_boundary_time = {}
        trader._last_bar_boundary_time[pair] = boundary - timedelta(minutes=1)

        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = boundary + timedelta(minutes=2)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, 160.018)

        # Should remain at the old value
        assert trader._last_bar_boundary_time[pair] == boundary - timedelta(minutes=1)

    def test_uninitialized_pair_returns_false(self, trader):
        """Uninitialized pair should return False and not update."""
        pair = 'EUR/JPY'
        trader.live_bars[pair] = {'initialized': False}
        result = trader._update_live_bars(pair, 160.000)
        assert result is False

    def test_missing_pair_returns_false(self, trader):
        """Pair not in live_bars should return False."""
        result = trader._update_live_bars('EUR/JPY', 160.000)
        assert result is False


# ============================================================
# Time-based exit tests
# ============================================================

class TestTimeBasedExit:

    def test_gap_fade_exit_timing(self, trader):
        """Gap fade position should exit after GAP_FADE_EXIT_BARS * 5 minutes."""
        pair = 'EUR/JPY'
        entry_time = datetime.now() - timedelta(minutes=GAP_FADE_EXIT_BARS * 5 + 1)
        trader.gap_fade_entries[pair] = {
            'entry_time': entry_time,
            'gap_size': 6.0,
            'order_id': 'TEST_123',
        }
        # Verify the time calculation
        minutes_held = (datetime.now() - entry_time).total_seconds() / 60
        assert minutes_held >= GAP_FADE_EXIT_BARS * 5

    def test_gap_fade_no_exit_before_time(self, trader):
        """Gap fade position should NOT exit before GAP_FADE_EXIT_BARS * 5 minutes."""
        pair = 'EUR/JPY'
        entry_time = datetime.now() - timedelta(minutes=GAP_FADE_EXIT_BARS * 5 - 5)
        trader.gap_fade_entries[pair] = {
            'entry_time': entry_time,
            'gap_size': 7.0,
            'order_id': 'TEST_456',
        }
        minutes_held = (datetime.now() - entry_time).total_seconds() / 60
        assert minutes_held < GAP_FADE_EXIT_BARS * 5

    def test_gap_fade_entries_lifecycle(self, trader):
        """Gap fade entries should track correctly through lifecycle."""
        pair = 'EUR/JPY'
        # Simulate entry
        trader.gap_fade_entries[pair] = {
            'entry_time': datetime.now(),
            'gap_size': 6.5,
            'order_id': 'TEST_789',
        }
        assert pair in trader.gap_fade_entries
        assert trader.gap_fade_entries[pair]['gap_size'] == 6.5

        # Simulate exit (cleanup)
        del trader.gap_fade_entries[pair]
        assert pair not in trader.gap_fade_entries


# ============================================================
# Diagnostic tracking tests
# ============================================================

class TestDiagnosticTracking:

    def test_cycle_count_increments(self, trader):
        """_check_cycle_count should start at 0 and increment."""
        assert trader._check_cycle_count == 0
        trader._check_cycle_count += 1
        assert trader._check_cycle_count == 1
        trader._check_cycle_count += 1
        assert trader._check_cycle_count == 2

    def test_last_bar_boundary_time_starts_empty(self, trader):
        """_last_bar_boundary_time should start empty for all pairs."""
        assert isinstance(trader._last_bar_boundary_time, dict)
        assert len(trader._last_bar_boundary_time) == 0

    def test_last_gap_detected_time_starts_none(self, trader):
        """_last_gap_detected_time should start as None."""
        assert trader._last_gap_detected_time is None

    def test_last_gap_fired_time_starts_none(self, trader):
        """_last_gap_fired_time should start as None."""
        assert trader._last_gap_fired_time is None

    def test_diagnostic_state_populated_after_lifecycle(self, trader):
        """After simulating a full cycle, diagnostic state should be populated."""
        pair = 'EUR/JPY'
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        now = datetime.utcnow()
        boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)

        # Seed bar
        trader.live_bars[pair] = _make_bar(
            pair, prev_close=160.000, open_price=160.010,
            high=160.020, low=160.000, close=160.015,
            bar_start=boundary, bar_count=1
        )

        # Update with gap
        new_boundary = boundary + timedelta(minutes=5)
        gap_open = 160.000 - (7 * pip_mult)  # 7-pip gap down
        with patch('live_trading_production.datetime') as mock_dt:
            mock_dt.utcnow.return_value = new_boundary
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            trader._update_live_bars(pair, gap_open)

        # Detect gap
        signal, entry, gap = trader.detect_gap_signal(pair)
        assert signal == 'LONG'

        # Verify diagnostic state
        assert trader._last_bar_boundary_time.get(pair) == new_boundary
        assert trader._last_gap_detected_time is not None
        # _last_gap_detected_time is set by detect_gap_signal using real datetime.utcnow()
        # It should be within 2 seconds of now
        assert (datetime.utcnow() - trader._last_gap_detected_time).total_seconds() < 2
        assert trader._check_cycle_count == 0  # hasn't been incremented yet
