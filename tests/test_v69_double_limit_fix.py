#!/usr/bin/env python3
"""
v6.9 DOUBLE LIMIT FIX TESTS — Orphan LIMIT cleanup, double-order prevention.
Tests _cancel_stale_limit fix (stop swallowing DELETE_ORDER failures)
and safety-net reconciliation in place_order (cancel existing LIMITs before creating new).
"""
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timedelta
from unittest.mock import MagicMock, patch, call
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import (
    RSILiveTrader, TP_PIPS, MIN_SL_PIPS,
    MEAN_REVERSION_THRESHOLD, COOLDOWN_MINUTES,
    MAX_OPEN_POSITIONS, PAIRS, fxcorepy, PAIRS_CONFIG
)

PIP = 0.01


# ═══════════════════════════════════════════════════════════
# MOCK BUILDERS
# ═══════════════════════════════════════════════════════════

def make_mock_offer(instrument='EUR/JPY', bid=105.0, ask=105.03):
    o = MagicMock()
    o.instrument = instrument
    o.bid = bid
    o.ask = ask
    o.offer_id = 'O1'
    return o

def make_mock_order(order_id='ORD1', instrument='EUR/JPY', offer_id='O1'):
    o = MagicMock()
    o.instrument = instrument
    o.get_cell.side_effect = lambda i: {0: order_id, 1: offer_id, 2: 100000, 3: 'S', 4: 0}.get(i, order_id)
    return o

DEFAULT_COL_NAMES = ['order_id', 'offer_id', 'amount', 'buy_sell', 'rate']

def make_mock_columns(col_names):
    cols = MagicMock()
    cols.size = len(col_names)
    cols.get.side_effect = lambda i: MagicMock(id=col_names[i])
    return cols

def make_offers_table(offers):
    m = MagicMock()
    m.size = len(offers)
    m.get_row.side_effect = lambda i: offers[i]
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

def make_orders_table(orders, col_names=None):
    m = MagicMock()
    m.size = len(orders)
    cols_mock = make_mock_columns(col_names or DEFAULT_COL_NAMES)
    for order in orders:
        order.columns = cols_mock
    m.get_row.side_effect = lambda i: orders[i]
    return m

def base_trader():
    t = RSILiveTrader()
    t.fx = None
    t.close_position = MagicMock()
    t._save_position_snapshot = MagicMock()
    t.position_sl_pips = {}
    t.last_signal_time = {}
    t._processed_bar = set()
    t._signal_fired_this_cycle = False
    t.total_signals = 0
    return t


# ═══════════════════════════════════════════════════════════
# MODULE 1: _cancel_stale_limit CORE BEHAVIOUR
# ═══════════════════════════════════════════════════════════

class TestCancelStaleLimit:
    """_cancel_stale_limit must preserve tracking when DELETE_ORDER fails."""

    def _setup(self, pending_limits=None, order_row=None):
        t = base_trader()
        t.pending_limits = dict(pending_limits or {})
        fx = MagicMock()
        t.fx = fx
        if order_row is None:
            fx.get_table.return_value = make_orders_table([])
        else:
            fx.get_table.return_value = make_orders_table([order_row])
        fx.send_request.return_value = MagicMock()
        return t

    def test_cancel_stale_no_pending_returns(self):
        """No pending_limits entry → returns without API calls."""
        t = self._setup()
        t._cancel_stale_limit('AUD/JPY')
        t.fx.get_table.assert_not_called()

    def test_cancel_stale_same_bar_skips(self):
        """LIMIT < 2h old → no cancel, tracking preserved."""
        t = self._setup(pending_limits={'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=1))})
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' in t.pending_limits
        t.fx.get_table.assert_not_called()

    def test_cancel_stale_success_removes_tracking(self):
        """LIMIT > 2h old, DELETE_ORDER succeeds → tracking removed."""
        t = self._setup(
            pending_limits={'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=3))},
            order_row=make_mock_order('ORD1', 'AUD/JPY')
        )
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' not in t.pending_limits
        t.fx.send_request.assert_called_once()

    def test_cancel_stale_failure_keeps_tracking(self):
        """LIMIT > 2h old, DELETE_ORDER returns None → tracking preserved for retry."""
        t = self._setup(
            pending_limits={'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=3))},
            order_row=make_mock_order('ORD1', 'AUD/JPY')
        )
        t.fx.send_request.return_value = None
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' in t.pending_limits
        t.fx.send_request.assert_called_once()

    def test_cancel_stale_order_not_found_removes_tracking(self):
        """LIMIT > 2h old, already filled (not in ORDERS) → tracking cleaned, no DELETE."""
        t = self._setup(
            pending_limits={'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=3))}
        )
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' not in t.pending_limits
        t.fx.send_request.assert_not_called()

    def test_cancel_stale_exception_keeps_tracking(self):
        """LIMIT > 2h old, get_table crashes → tracking preserved."""
        t = self._setup(
            pending_limits={'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=3))}
        )
        t.fx.get_table.side_effect = RuntimeError("connection lost")
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' in t.pending_limits


# ═══════════════════════════════════════════════════════════
# MODULE 2: SAFETY-NET IN place_order (LIMIT branch)
# ═══════════════════════════════════════════════════════════

class TestSafetyNetPlaceOrder:
    """place_order safety-net cancels existing LIMITs before creating new ones."""

    def _full_mock_trader(self, orders=None):
        t = base_trader()
        fx = MagicMock()
        fx.create_order_request.return_value = MagicMock()
        fx.send_request.return_value = MagicMock(order_id='NEW123')
        t.fx = fx
        offer = make_mock_offer(instrument='AUD/JPY', bid=113.0, ask=113.03)
        t.get_offer = MagicMock(return_value=offer)
        def mock_tables(ttype):
            if 'ACCOUNT' in str(ttype):
                return make_account_table()
            if 'OFFER' in str(ttype):
                return make_offers_table([offer])
            if 'ORDER' in str(ttype):
                return make_orders_table(orders or [])
            return MagicMock(size=0)
        fx.get_table.side_effect = mock_tables
        return t

    def test_safety_net_cancels_orphan_before_new_limit(self):
        """1 untracked LIMIT exists → safety net cancels it, then creates 1 new."""
        orphan = make_mock_order('ORPHAN1', 'AUD/JPY')
        t = self._full_mock_trader(orders=[orphan])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_LOW_BREAK', entry_level=112.50)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 1
        assert delete_calls[0].kwargs['ORDER_ID'] == 'ORPHAN1'
        create_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.CREATE_ORDER]
        assert len(create_calls) == 1

    def test_safety_net_cancels_multiple_orphans(self):
        """2 untracked LIMITs exist → both cancelled, 1 new created."""
        orphan1 = make_mock_order('ORPHAN1', 'AUD/JPY')
        orphan2 = make_mock_order('ORPHAN2', 'AUD/JPY')
        t = self._full_mock_trader(orders=[orphan1, orphan2])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_LOW_BREAK', entry_level=112.50)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 2
        create_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.CREATE_ORDER]
        assert len(create_calls) == 1

    def test_safety_net_noop_when_clean(self):
        """No existing LIMITs → only CREATE_ORDER sent."""
        t = self._full_mock_trader(orders=[])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_LOW_BREAK', entry_level=112.50)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 0
        create_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.CREATE_ORDER]
        assert len(create_calls) == 1

    def test_safety_net_runs_for_market_orders(self):
        """Safety net runs for all signal types — orphans cleaned regardless."""
        t = self._full_mock_trader(orders=[make_mock_order('ORPHAN1', 'AUD/JPY')])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_HIGH_REJECTION', entry_level=None)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 1

    def test_safety_net_does_not_affect_other_instruments(self):
        """LIMIT for different instrument → not cancelled."""
        orphan = make_mock_order('ORPHAN1', 'EUR/JPY', offer_id='O2')
        t = self._full_mock_trader(orders=[orphan])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_LOW_BREAK', entry_level=112.50)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 0

    def test_safety_net_proceeds_on_error(self):
        """get_table(ORDERS) fails → warning logged, order placement proceeds."""
        t = self._full_mock_trader(orders=[])
        original_safe = t.fx.get_table.side_effect
        def raise_orders_only(ttype):
            if 'ORDER' in str(ttype):
                raise RuntimeError("DB error")
            return original_safe(ttype)
        t.fx.get_table.side_effect = raise_orders_only
        t.pending_limits = {}
        result = t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                               level_type='SWING_LOW_BREAK', entry_level=112.50)
        assert result == 'NEW123'


# ═══════════════════════════════════════════════════════════
# MODULE 3: END-TO-END LOST-TRACKING RECOVERY
# ═══════════════════════════════════════════════════════════

class TestRecovery:
    """After tracking loss, the system recovers without double orders."""

    def test_retry_after_failed_cancel(self):
        """Cycle 1: cancel fails (tracking kept). Cycle 2: retry succeeds."""
        t = base_trader()
        fx = MagicMock()
        t.fx = fx
        t.pending_limits = {'AUD/JPY': ('ORD1', datetime.now() - timedelta(hours=3))}
        order_row = make_mock_order('ORD1', 'AUD/JPY')
        fx.get_table.return_value = make_orders_table([order_row])
        fx.send_request.return_value = None  # First attempt fails
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' in t.pending_limits  # Tracking kept
        fx.send_request.return_value = MagicMock()  # Second attempt succeeds
        t._cancel_stale_limit('AUD/JPY')
        assert 'AUD/JPY' not in t.pending_limits  # Now cleaned up

    def test_safety_net_catches_orphan_from_previous_run(self):
        """pending_limits empty but ORDERS has a LIMIT → safety net cleans it."""
        orphan = make_mock_order('SURVIVOR', 'AUD/JPY')
        t = TestSafetyNetPlaceOrder()._full_mock_trader(orders=[orphan])
        t.pending_limits = {}
        t.place_order('AUD/JPY', 'SHORT', sl_pips=25,
                      level_type='SWING_LOW_BREAK', entry_level=112.50)
        delete_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.DELETE_ORDER]
        assert len(delete_calls) == 1
        assert delete_calls[0].kwargs['ORDER_ID'] == 'SURVIVOR'
        create_calls = [c for c in t.fx.create_order_request.call_args_list
                        if c.kwargs.get('command') == fxcorepy.Constants.Commands.CREATE_ORDER]
        assert len(create_calls) == 1
        assert t.pending_limits.get('AUD/JPY') is not None
        assert t.pending_limits['AUD/JPY'][0] == 'NEW123'
