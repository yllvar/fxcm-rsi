"""
v6.9.2 LIMIT LIFECYCLE FIX TESTS — 2h validity, no replacement.
Fixes premature LIMIT cancellation and new-signal replacement.
3 changes: (1) datetime tracking, (2) age-based cancel, (3) signal gate.
14 tests, zero redundancy. See docs/v69_2_LIMIT_LIFECYCLE_FIX.md.
"""
import pytest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from collections import defaultdict
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import RSILiveTrader, fxcorepy, ForexConnect, PAIRS

DEFAULT_COL_NAMES = ['order_id', 'offer_id', 'amount', 'buy_sell', 'rate']


def make_mock_columns(col_names):
    cols = MagicMock()
    cols.size = len(col_names)
    cols.get.side_effect = lambda i: MagicMock(id=col_names[i])
    return cols


def make_mock_offer(instrument='EUR/JPY', bid=105.0, ask=105.03):
    o = MagicMock()
    o.instrument = instrument
    o.bid = bid
    o.ask = ask
    o.offer_id = 'O1'
    return o


def make_mock_order(order_id='ORD1', instrument='EUR/JPY', offer_id='O1',
                    amount=100000, buy_sell='B', rate=105.0):
    o = MagicMock()
    o.instrument = instrument
    vals = [order_id, offer_id, amount, buy_sell, rate]
    o.get_cell.side_effect = lambda idx: vals[idx]
    return o


def make_orders_table(orders, col_names=None):
    m = MagicMock()
    m.size = len(orders)
    cols_mock = make_mock_columns(col_names or DEFAULT_COL_NAMES)
    for order in orders:
        order.columns = cols_mock
    m.get_row.side_effect = lambda i: orders[i]
    return m


def make_account_table():
    row = MagicMock()
    row.account_id = 'ACCT1'
    row.balance = 50000
    row.equity = 50000
    m = MagicMock()
    m.size = 1
    m.get_row.return_value = row
    return m


def base_trader():
    t = RSILiveTrader()
    t.fx = MagicMock()
    t.get_offer = MagicMock(return_value=make_mock_offer())
    t.get_open_positions = MagicMock(return_value=[])
    t.get_adaptive_signal = MagicMock(return_value=('SHORT', 45, 'RANGE', 20, 105.5, 'SWING_LOW_BREAK', 25, True))
    t._save_trade = MagicMock()
    t.last_signal_time = {}
    t._processed_bar = set()
    t._signal_fired_this_cycle = False
    accounts = make_account_table()
    orders_empty = make_orders_table([])
    tables = {ForexConnect.ACCOUNTS: accounts, ForexConnect.ORDERS: orders_empty}
    t.fx.get_table.side_effect = lambda tt: tables.get(tt, orders_empty)
    t.fx.create_order_request = MagicMock()
    t.fx.send_request = MagicMock(return_value=MagicMock(order_id='NEW_OID'))
    return t


# ============================================================
# MODULE 1: _cancel_stale_limit — Age-Based Cancellation (Tests 1-5)
# ============================================================

class TestCancelStaleLimit:

    @pytest.fixture(autouse=True)
    def setup(self):
        self.t = base_trader()

    def test_1_new_limit_not_cancelled(self):
        """LIMIT < 2h old → not cancelled."""
        self.t.pending_limits['AUD/JPY'] = ('ORD1', datetime.now() - timedelta(hours=1))
        self.t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' in self.t.pending_limits

    def test_2_old_limit_cancelled(self):
        """LIMIT > 2h old → DELETE_ORDER sent, tracking removed."""
        self.t.pending_limits['AUD/JPY'] = ('ORD1', datetime.now() - timedelta(hours=3))
        order = make_mock_order(order_id='ORD1', instrument='AUD/JPY')
        orders_table = make_orders_table([order])
        accounts = make_account_table()
        def get_table(tt):
            if tt == ForexConnect.ACCOUNTS:
                return accounts
            return orders_table
        self.t.fx.get_table.side_effect = get_table
        self.t.fx.send_request.return_value = MagicMock()
        self.t._cancel_stale_limit('AUD/JPY')
        self.t.fx.send_request.assert_called_once()
        assert 'AUD/JPY' not in self.t.pending_limits

    def test_3_boundary_2h_is_stale(self):
        """LIMIT exactly at 2h boundary → cancelled (age >= 7200 is stale)."""
        self.t.pending_limits['AUD/JPY'] = ('ORD1', datetime.now() - timedelta(seconds=7200))
        self.t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' not in self.t.pending_limits

    def test_4_noop_when_no_pending(self):
        """No pending LIMIT → no-op, no crash."""
        self.t.pending_limits = {}
        self.t._cancel_stale_limit('AUD/JPY')

    def test_5_filled_order_cleaned(self):
        """LIMIT > 2h old but NOT in ORDERS (filled) → tracking cleaned, no DELETE."""
        self.t.pending_limits['AUD/JPY'] = ('MISSING_OID', datetime.now() - timedelta(hours=3))
        self.t.fx.send_request = MagicMock()
        self.t._cancel_stale_limit('AUD/JPY')  # orders table has 0 size → cleanup
        self.t.fx.send_request.assert_not_called()
        assert 'AUD/JPY' not in self.t.pending_limits


# ============================================================
# MODULE 2: check_signals — Pending LIMIT Gate (Tests 6-8)
# ============================================================

class TestCheckSignalsGate:

    @pytest.fixture(autouse=True)
    def setup(self):
        self.t = base_trader()
        # Make get_adaptive_signal return signal only for CALLED pairs
        # check_signals iterates EUR/JPY, GBP/JPY, AUD/JPY in order
        self.t.get_adaptive_signal = MagicMock(return_value=(None, None, 'UNKNOWN', 0, None, None, 25, True))

    def test_6_pending_alive_skips_signal(self):
        """Pending LIMIT < 2h → get_adaptive_signal NOT called for that pair."""
        self.t.pending_limits['EUR/JPY'] = ('OID', datetime.now() - timedelta(minutes=30))
        self.t.check_signals()
        # EUR/JPY should be skipped; GBP/JPY and AUD/JPY should not
        called_pairs = [c[0][0] for c in self.t.get_adaptive_signal.call_args_list]
        assert 'EUR/JPY' not in called_pairs
        assert 'GBP/JPY' in called_pairs
        assert 'AUD/JPY' in called_pairs

    def test_7_pending_expired_allows_signal(self):
        """Pending LIMIT > 2h → get_adaptive_signal IS called for that pair."""
        self.t.pending_limits['EUR/JPY'] = ('OID', datetime.now() - timedelta(hours=3))
        self.t.check_signals()
        called_pairs = [c[0][0] for c in self.t.get_adaptive_signal.call_args_list]
        assert 'EUR/JPY' in called_pairs  # expired → allowed

    def test_8_no_pending_normal_flow(self):
        """No pending LIMIT → signal checked for all pairs."""
        self.t.pending_limits = {}
        self.t.check_signals()
        assert self.t.get_adaptive_signal.call_count == 3


# ============================================================
# MODULE 3: place_order — Tracking Format (Tests 9-11)
# ============================================================

class TestPlaceOrderTracking:

    @pytest.fixture(autouse=True)
    def setup(self):
        self.t = base_trader()
        self.t.fx.send_request.return_value = MagicMock(order_id='NEW_OID')

    def test_9_bo_limit_tracks_datetime(self):
        """BO LIMIT placed → pending_limits stores (order_id, datetime)."""
        before = datetime.now()
        oid = self.t.place_order('EUR/JPY', 'SHORT', sl_pips=25, level_type='SWING_LOW_BREAK', entry_level=105.5)
        after = datetime.now()
        assert oid == 'NEW_OID'
        assert 'EUR/JPY' in self.t.pending_limits
        stored = self.t.pending_limits['EUR/JPY']
        assert len(stored) == 2
        assert stored[0] == 'NEW_OID'
        assert isinstance(stored[1], datetime)
        assert before <= stored[1] <= after

    def test_10_mr_market_no_tracking(self):
        """MR MARKET placed → pending_limits unchanged."""
        self.t.pending_limits = {}
        oid = self.t.place_order('EUR/JPY', 'SHORT', sl_pips=25, level_type='SWING_HIGH_REJECTION', entry_level=105.5)
        assert oid == 'NEW_OID'
        assert 'EUR/JPY' not in self.t.pending_limits

    def test_11_bo_limit_failed_no_tracking(self):
        """BO LIMIT fails → pending_limits unchanged."""
        self.t.pending_limits = {}
        self.t.fx.send_request.return_value = None
        oid = self.t.place_order('EUR/JPY', 'SHORT', sl_pips=25, level_type='SWING_HIGH_BREAK', entry_level=105.5)
        assert oid is None
        assert 'EUR/JPY' not in self.t.pending_limits


# ============================================================
# MODULE 4: Integration — Combined Flow (Tests 12-14)
# ============================================================

class TestIntegration:

    @pytest.fixture(autouse=True)
    def setup(self):
        self.t = base_trader()
        self.t.get_adaptive_signal = MagicMock(return_value=(None, None, 'UNKNOWN', 0, None, None, 25, True))

    def test_12_lifecycle_alive_skips_signal(self):
        """LIMIT placed, <2h old, new cycle → signal skipped, LIMIT preserved."""
        placed = datetime.now() - timedelta(minutes=30)
        self.t.pending_limits['EUR/JPY'] = ('EXISTING_OID', placed)
        self.t.check_signals()
        called_pairs = [c[0][0] for c in self.t.get_adaptive_signal.call_args_list]
        assert 'EUR/JPY' not in called_pairs
        assert self.t.pending_limits['EUR/JPY'] == ('EXISTING_OID', placed)

    def test_13_lifecycle_filled_clears_tracking(self):
        """LIMIT placed, filled (not in ORDERS) → tracking cleared, signal allowed."""
        self.t.pending_limits['EUR/JPY'] = ('FILLED_OID', datetime.now() - timedelta(hours=3))
        self.t._cancel_stale_limit('EUR/JPY')
        assert 'EUR/JPY' not in self.t.pending_limits
        self.t.check_signals()
        called_pairs = [c[0][0] for c in self.t.get_adaptive_signal.call_args_list]
        assert 'EUR/JPY' in called_pairs

    def test_14_lifecycle_expired_gets_cancelled(self):
        """LIMIT placed, expired (>2h) → cancelled, new signal allowed."""
        self.t.pending_limits['EUR/JPY'] = ('EXPIRED_OID', datetime.now() - timedelta(hours=3))
        order = make_mock_order(order_id='EXPIRED_OID', instrument='EUR/JPY')
        orders_table = make_orders_table([order])
        accounts = make_account_table()
        def get_table(tt):
            if tt == ForexConnect.ACCOUNTS:
                return accounts
            return orders_table
        self.t.fx.get_table.side_effect = get_table
        self.t.fx.send_request.return_value = MagicMock()
        self.t._cancel_stale_limit('EUR/JPY')
        assert 'EUR/JPY' not in self.t.pending_limits
        self.t.fx.send_request.assert_called()
        self.t.check_signals()
        called_pairs = [c[0][0] for c in self.t.get_adaptive_signal.call_args_list]
        assert 'EUR/JPY' in called_pairs
