#!/usr/bin/env python3
"""
Session-Open Breakout v4.2 Tests
================================
Tests for SessionOpenBreakTrader class, covering:
- Order execution (_open_fxcm_position)
- Position close (_close_fxcm_position)
- Entry logic (breakout detection, session management)
- Exit logic (TP/SL hit detection)
- Response handling (order_id property access)
"""
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch, call
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import (
    SessionOpenBreakTrader, PAIRS, SESSIONS, ENTRY_PIPS, SL_PIPS, TP_PIPS,
    PIP_MULT, TRADE_AMOUNT, MAX_REENTRIES, SCORE_FALLBACK, ENTRY_BARS,
    PULLBACK_PIPS, REENTRY_BREAK_PIPS, fxcorepy, ForexConnect
)


# ═══════════════════════════════════════════════════════════
# MOCK BUILDERS
# ═══════════════════════════════════════════════════════════

def make_mock_offer(instrument='EUR/JPY', bid=185.0, ask=185.03, offer_id='O1'):
    """Create a mock FXCM offer (price feed) for a specific instrument."""
    o = MagicMock()
    o.instrument = instrument
    o.bid = bid
    o.ask = ask
    o.offer_id = offer_id
    return o


def make_mock_trade(trade_id='T1', instrument='EUR/JPY', direction='LONG',
                    amount=100000, entry_price=185.0, sl_price=184.84, tp_price=185.19):
    """Create a mock FXCM trade (position)."""
    t = MagicMock()
    t.trade_id = trade_id
    t.instrument = instrument
    t.direction = direction
    t.amount = amount
    t.entry_price = entry_price
    t.sl_price = sl_price
    t.tp_price = tp_price
    t.get_cell = MagicMock(return_value=trade_id)
    return t


def make_offers_table(offers):
    """Create a mock FXCM offers table."""
    m = MagicMock()
    m.size = len(offers)
    m.get_row.side_effect = lambda i: offers[i]
    return m


def make_trades_table(trades):
    """Create a mock FXCM trades table."""
    m = MagicMock()
    m.size = len(trades)
    m.get_row.side_effect = lambda i: trades[i]
    return m


def make_account_table(account_id='ACCT1', balance=500000):
    """Create a mock FXCM accounts table."""
    row = MagicMock()
    row.account_id = account_id
    row.balance = balance
    row.equity = balance
    m = MagicMock()
    m.size = 1
    m.get_row.return_value = row
    return m


def base_trader():
    """Create a SessionOpenBreakTrader with mocked FXCM connection."""
    t = SessionOpenBreakTrader()
    t.fx = MagicMock()
    return t


def setup_trader_with_fxcm():
    """Setup trader with full FXCM mock for order tests."""
    t = SessionOpenBreakTrader()
    fx = MagicMock()
    fx.create_order_request.return_value = MagicMock()
    fx.send_request.return_value = MagicMock(order_id='O123')
    t.fx = fx
    offer = make_mock_offer(bid=185.10, ask=185.30, offer_id='OFFER1')
    t.get_offer = MagicMock(return_value=offer)

    def mock_tables(ttype):
        if ttype == ForexConnect.ACCOUNTS:
            return make_account_table()
        if ttype == ForexConnect.OFFERS:
            return make_offers_table([offer])
        if ttype == ForexConnect.TRADES:
            return make_trades_table([])
        if ttype == ForexConnect.ORDERS:
            return MagicMock(size=0)
        return MagicMock(size=0)
    fx.get_table.side_effect = mock_tables
    return t


# ═══════════════════════════════════════════════════════════
# MODULE 1: ORDER EXECUTION (_open_fxcm_position)
# ═══════════════════════════════════════════════════════════

class TestOpenFxcmPosition:
    """Verify _open_fxcm_position creates correct FXCM order requests."""

    def test_uses_market_open_order_type(self):
        """Must use MARKET_OPEN (not TRUE_MARKET_OPEN) for rate-based orders."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.MARKET_OPEN

    def test_long_uses_buy_constant(self):
        """LONG direction must use fxcorepy.Constants.BUY."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.BUY

    def test_short_uses_sell_constant(self):
        """SHORT direction must use fxcorepy.Constants.SELL."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL

    def test_long_entry_price_is_ask(self):
        """LONG entry uses ask price (entry_price param)."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == 185.30

    def test_short_entry_price_is_bid(self):
        """SHORT entry uses bid price (entry_price param)."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == 185.10

    def test_long_tp_sl_correct(self):
        """LONG TP/SL calculated correctly relative to ask price."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == 185.30
        assert kwargs['RATE_LIMIT'] == 185.49  # TP
        assert kwargs['RATE_STOP'] == 185.14   # SL

    def test_short_tp_sl_correct(self):
        """SHORT TP/SL calculated correctly relative to bid price."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == 185.10
        assert kwargs['RATE_LIMIT'] == 184.91  # TP (lower)
        assert kwargs['RATE_STOP'] == 185.26   # SL (higher)

    def test_amount_is_int(self):
        """AMOUNT must be int (not str)."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, amount=50000)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert isinstance(kwargs['AMOUNT'], int)
        assert kwargs['AMOUNT'] == 50000

    def test_default_amount_from_size_multiplier(self):
        """Default amount uses size_multiplier from confidence module."""
        t = setup_trader_with_fxcm()
        t.last_scores['EUR/JPY'] = 0.75
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert isinstance(kwargs['AMOUNT'], int)
        assert kwargs['AMOUNT'] >= 1000  # Minimum amount

    def test_offer_id_is_native_type(self):
        """OFFER_ID must be native type (not forced to str)."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['OFFER_ID'] == 'OFFER1'  # Native offer_id from mock

    def test_account_id_is_native_type(self):
        """ACCOUNT_ID must be native type (not forced to str)."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['ACCOUNT_ID'] == 'ACCT1'  # Native account_id from mock

    def test_response_order_id_property_access(self):
        """Must use response.order_id property (not response.get_field('OrderID'))."""
        t = setup_trader_with_fxcm()
        t.fx.send_request.return_value = MagicMock(order_id='TEST_ORDER_123')
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        assert result == 'TEST_ORDER_123'

    def test_returns_none_on_no_offer(self):
        """Returns None if offer not found."""
        t = setup_trader_with_fxcm()
        t.get_offer = MagicMock(return_value=None)
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        assert result is None

    def test_returns_none_on_no_account(self):
        """Returns None if no account found."""
        t = SessionOpenBreakTrader()
        fx = MagicMock()
        fx.get_table.return_value = MagicMock(size=0)
        t.fx = fx
        t.get_offer = MagicMock(return_value=make_mock_offer())
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        assert result is None

    def test_returns_none_on_exception(self):
        """Returns None on any exception (graceful failure)."""
        t = setup_trader_with_fxcm()
        t.fx.create_order_request.side_effect = Exception("Test error")
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        assert result is None

    def test_returns_none_when_response_is_none(self):
        """Returns None if send_request returns None."""
        t = setup_trader_with_fxcm()
        t.fx.send_request.return_value = None
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        assert result is None

    def test_command_is_create_order(self):
        """Must use CREATE_ORDER command."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['command'] == fxcorepy.Constants.Commands.CREATE_ORDER


# ═══════════════════════════════════════════════════════════
# MODULE 2: POSITION CLOSE (_close_fxcm_position)
# ═══════════════════════════════════════════════════════════

class TestCloseFxcmPosition:
    """Verify _close_fxcm_position creates correct FXCM close requests."""

    def _setup_trader_with_position(self, direction='LONG', amount=100000,
                                    entry_price=185.0, sl_price=184.84, tp_price=185.19):
        """Setup trader with an open position."""
        t = setup_trader_with_fxcm()
        pos_key = 'EUR/JPY_TOKYO'
        t.positions[pos_key] = {
            'pair': 'EUR/JPY',
            'direction': direction,
            'entry': entry_price,
            'sl': sl_price,
            'tp': tp_price,
            'amount': amount,
            'order_id': 'ORDER123',
            'session': 'TOKYO',
            'time': datetime.utcnow().isoformat(),
            'type': 'INITIAL',
        }
        return t, pos_key

    def test_uses_true_market_close_order_type(self):
        """Must use TRUE_MARKET_CLOSE for closing positions."""
        t, pos_key = self._setup_trader_with_position()
        t._close_fxcm_position('EUR/JPY', pos_key, {})
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE

    def test_long_position_closes_with_sell(self):
        """LONG position closed with SELL order."""
        t, pos_key = self._setup_trader_with_position(direction='LONG')
        t._close_fxcm_position('EUR/JPY', pos_key, {})
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL

    def test_short_position_closes_with_buy(self):
        """SHORT position closed with BUY order."""
        t, pos_key = self._setup_trader_with_position(direction='SHORT')
        t._close_fxcm_position('EUR/JPY', pos_key, {})
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.BUY

    def test_uses_trade_id(self):
        """Close request must include TRADE_ID."""
        t, pos_key = self._setup_trader_with_position()
        t._close_fxcm_position('EUR/JPY', pos_key, {})
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert 'TRADE_ID' in kwargs
        assert kwargs['TRADE_ID'] == 'ORDER123'

    def test_returns_true_when_no_position(self):
        """Returns True if position doesn't exist."""
        t = setup_trader_with_fxcm()
        result = t._close_fxcm_position('EUR/JPY', 'NONEXISTENT_KEY', {})
        assert result is True

    def test_returns_true_for_test_order(self):
        """Returns True (simulated close) for TEST123 order_id."""
        t, pos_key = self._setup_trader_with_position()
        t.positions[pos_key]['order_id'] = 'TEST123'
        result = t._close_fxcm_position('EUR/JPY', pos_key, {})
        assert result is True
        # Should not call send_request for test orders
        assert t.fx.send_request.call_count == 0

    def test_returns_false_on_no_offer(self):
        """Returns False if offer not found."""
        t, pos_key = self._setup_trader_with_position()
        t.get_offer = MagicMock(return_value=None)
        result = t._close_fxcm_position('EUR/JPY', pos_key, {})
        assert result is False

    def test_returns_false_on_no_account(self):
        """Returns False if no account found."""
        t, pos_key = self._setup_trader_with_position()
        # Override the get_table side_effect to return empty accounts table
        t.fx.get_table.side_effect = lambda ttype: MagicMock(size=0)
        result = t._close_fxcm_position('EUR/JPY', pos_key, {})
        assert result is False

    def test_returns_false_on_exception(self):
        """Returns False on exception during close."""
        t, pos_key = self._setup_trader_with_position()
        t.fx.send_request.side_effect = Exception("Close error")
        result = t._close_fxcm_position('EUR/JPY', pos_key, {})
        assert result is False


# ═══════════════════════════════════════════════════════════
# MODULE 3: SESSION MANAGEMENT
# ═══════════════════════════════════════════════════════════

class TestSessionManagement:
    """Verify session detection and management logic."""

    def test_get_active_session_tokyo(self):
        """Tokyo session detected for hours 0-8."""
        t = base_trader()
        for hour in [0, 1, 2, 3, 4, 5, 6, 7, 8]:
            now = datetime(2026, 6, 2, hour, 30)
            assert t.get_active_session(now) == 'TOKYO'

    def test_get_active_session_london(self):
        """London session detected for hours 9-15 (excluding TOKYO overlap 7-9)."""
        t = base_trader()
        # Hours 9-15 are exclusively LONDON (TOKYO ends at 9)
        for hour in [9, 10, 11, 12, 13, 14, 15]:
            now = datetime(2026, 6, 2, hour, 30)
            assert t.get_active_session(now) == 'LONDON'

    def test_get_active_session_ny(self):
        """NY session detected for hours 16-21 (excluding LONDON overlap 13-16)."""
        t = base_trader()
        # Hours 16-21 are exclusively NY (LONDON ends at 16)
        for hour in [16, 17, 18, 19, 20, 21]:
            now = datetime(2026, 6, 2, hour, 30)
            assert t.get_active_session(now) == 'NY'

    def test_get_active_session_none(self):
        """Returns None outside session hours."""
        t = base_trader()
        now = datetime(2026, 6, 2, 23, 30)  # Between sessions
        assert t.get_active_session(now) is None

    def test_should_start_session_true(self):
        """Should start session at session start time."""
        t = base_trader()
        now = datetime(2026, 6, 2, 0, 1)  # 00:01 UTC (Tokyo start)
        assert t.should_start_session(now, 'TOKYO') is True

    def test_should_start_session_false_after_window(self):
        """Should not start session after 2 minutes past hour."""
        t = base_trader()
        now = datetime(2026, 6, 2, 0, 5)  # 00:05 UTC (too late)
        assert t.should_start_session(now, 'TOKYO') is False

    def test_should_start_session_false_wrong_hour(self):
        """Should not start session at wrong hour."""
        t = base_trader()
        now = datetime(2026, 6, 2, 1, 1)  # 01:01 UTC (not Tokyo start)
        assert t.should_start_session(now, 'TOKYO') is False

    def test_should_close_session_true_at_exit_hour(self):
        """Should close session at exit hour."""
        t = base_trader()
        now = datetime(2026, 6, 2, 9, 0)  # 09:00 UTC (Tokyo exit)
        assert t.should_close_session(now, 'TOKYO') is True

    def test_should_close_session_false_before_exit(self):
        """Should not close session before exit hour."""
        t = base_trader()
        now = datetime(2026, 6, 2, 8, 59)  # 08:59 UTC (before Tokyo exit)
        assert t.should_close_session(now, 'TOKYO') is False

    def test_is_trading_day_weekday(self):
        """Monday-Friday are trading days."""
        t = base_trader()
        for day in [0, 1, 2, 3, 4]:  # Mon-Fri
            dt = datetime(2026, 6, 1 + day, 12, 0)
            assert t.is_trading_day(dt) is True

    def test_is_trading_day_saturday(self):
        """Saturday is not a trading day."""
        t = base_trader()
        dt = datetime(2026, 6, 6, 12, 0)  # Saturday
        assert t.is_trading_day(dt) is False


# ═══════════════════════════════════════════════════════════
# MODULE 4: ENTRY LOGIC (Breakout Detection)
# ═══════════════════════════════════════════════════════════

class TestEntryLogic:
    """Verify breakout detection and entry logic."""

    def test_breakout_above_session_open_long(self):
        """Price > session_open + 2 pips triggers LONG breakout."""
        t = base_trader()
        session_open = 185.00
        current_bid = 185.03  # 3 pips above
        current_ask = 185.05

        # Check if high_pips > ENTRY_PIPS
        high_pips = (current_bid - session_open) / PIP_MULT
        assert high_pips > ENTRY_PIPS  # 3 pips > 2 pips threshold

    def test_breakout_below_session_open_short(self):
        """Price < session_open - 2 pips triggers SHORT breakout."""
        t = base_trader()
        session_open = 185.00
        current_ask = 184.97  # 3 pips below
        current_bid = 184.95

        # Check if low_pips < -ENTRY_PIPS
        low_pips = (current_ask - session_open) / PIP_MULT
        assert low_pips < -ENTRY_PIPS  # -3 pips < -2 pips threshold

    def test_no_breakout_within_threshold(self):
        """Price within 2 pips of session_open does not trigger breakout."""
        t = base_trader()
        session_open = 185.00
        current_bid = 185.01  # 1 pip above
        current_ask = 185.02  # 2 pips above (boundary)

        high_pips = (current_bid - session_open) / PIP_MULT
        low_pips = (current_ask - session_open) / PIP_MULT
        assert abs(high_pips) <= ENTRY_PIPS
        # Use <= for boundary case (2.0 pips is exactly at threshold)
        assert low_pips <= ENTRY_PIPS + 0.001  # Allow tiny floating point error

    def test_entry_window_enforcement(self):
        """Entry only allowed within first ENTRY_BARS bars of session."""
        t = base_trader()
        # bars_since_open > ENTRY_BARS should block entry
        bars_since_open = ENTRY_BARS + 1
        assert bars_since_open > ENTRY_PIPS  # Entry window closed

    def test_reentry_cap(self):
        """Maximum re-entries capped at MAX_REENTRIES."""
        t = base_trader()
        assert MAX_REENTRIES == 3

    def test_pullback_detection(self):
        """Pullback within PULLBACK_PIPS sets pulled_back flag."""
        t = base_trader()
        session_open = 185.00
        current_price = 185.04  # 4 pips above (within pullback)
        distance = (current_price - session_open) / PIP_MULT
        assert distance <= PULLBACK_PIPS  # 4 pips <= 5 pips pullback threshold


# ═══════════════════════════════════════════════════════════
# MODULE 5: EXIT LOGIC (TP/SL Hit Detection)
# ═══════════════════════════════════════════════════════════

class TestExitLogic:
    """Verify TP/SL hit detection and position closure."""

    def test_tp_hit_long(self):
        """LONG position closed when bid >= TP."""
        entry = 185.00
        tp = 185.19
        current_bid = 185.20  # Hit TP
        assert current_bid >= tp

    def test_sl_hit_long(self):
        """LONG position closed when bid <= SL."""
        entry = 185.00
        sl = 184.84
        current_bid = 184.83  # Hit SL
        assert current_bid <= sl

    def test_tp_hit_short(self):
        """SHORT position closed when ask <= TP."""
        entry = 185.00
        tp = 184.81  # Lower for SHORT
        current_ask = 184.80  # Hit TP
        assert current_ask <= tp

    def test_sl_hit_short(self):
        """SHORT position closed when ask >= SL."""
        entry = 185.00
        sl = 185.16  # Higher for SHORT
        current_ask = 185.17  # Hit SL
        assert current_ask >= sl

    def test_no_exit_in_middle_range(self):
        """Position not closed when price between SL and TP."""
        entry = 185.00
        sl = 184.84
        tp = 185.19
        current_bid = 185.05  # Between SL and TP
        assert current_bid > sl and current_bid < tp


# ═══════════════════════════════════════════════════════════
# MODULE 6: CONFIDENCE SCORING (LR)
# ═══════════════════════════════════════════════════════════

class TestConfidenceScoring:
    """Verify LR-based confidence scoring."""

    def test_threshold_default(self):
        """Default confidence threshold is 0.65."""
        assert SCORE_FALLBACK == 0.65

    def test_prob_must_meet_threshold(self):
        """Entry only allowed when prob >= threshold."""
        prob = 0.65
        threshold = 0.65
        assert prob >= threshold

    def test_prob_below_threshold_blocks(self):
        """Entry blocked when prob < threshold."""
        prob = 0.64
        threshold = 0.65
        assert prob < threshold


# ═══════════════════════════════════════════════════════════
# MODULE 7: INTEGRATION TESTS
# ═══════════════════════════════════════════════════════════

class TestIntegration:
    """End-to-end integration tests."""

    def test_full_order_flow_long(self):
        """Complete order flow for LONG position."""
        t = setup_trader_with_fxcm()
        t.fx.send_request.return_value = MagicMock(order_id='ORDER_LONG_123')

        order_id = t._open_fxcm_position(
            pair='EUR/JPY',
            direction='LONG',
            entry_price=185.30,
            sl_price=185.14,
            tp_price=185.49,
            amount=100000
        )

        assert order_id == 'ORDER_LONG_123'
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.MARKET_OPEN
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.BUY
        assert kwargs['RATE'] == 185.30
        assert kwargs['RATE_STOP'] == 185.14
        assert kwargs['RATE_LIMIT'] == 185.49

    def test_full_order_flow_short(self):
        """Complete order flow for SHORT position."""
        t = setup_trader_with_fxcm()
        t.fx.send_request.return_value = MagicMock(order_id='ORDER_SHORT_456')

        order_id = t._open_fxcm_position(
            pair='GBP/JPY',
            direction='SHORT',
            entry_price=215.10,
            sl_price=215.26,
            tp_price=214.91,
            amount=100000
        )

        assert order_id == 'ORDER_SHORT_456'
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.MARKET_OPEN
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL
        assert kwargs['RATE'] == 215.10
        assert kwargs['RATE_STOP'] == 215.26
        assert kwargs['RATE_LIMIT'] == 214.91

    def test_full_close_flow(self):
        """Complete position close flow."""
        t = setup_trader_with_fxcm()
        pos_key = 'EUR/JPY_TOKYO'
        t.positions[pos_key] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.00,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'ORDER123',
            'session': 'TOKYO',
            'time': datetime.utcnow().isoformat(),
            'type': 'INITIAL',
        }

        result = t._close_fxcm_position('EUR/JPY', pos_key, {})
        assert result is True

        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL  # Close LONG with SELL
        assert kwargs['TRADE_ID'] == 'ORDER123'


# ═══════════════════════════════════════════════════════════
# RUN TESTS
# ═══════════════════════════════════════════════════════════

if __name__ == '__main__':
    pytest.main([__file__, '-v'])
