#!/usr/bin/env python3
"""
v79 Strategy Tests
==================
Tests for v79 M5 Swing Break + M15 4h Trend Confirmation strategy.
"""
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch, call
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import (
    SessionOpenBreakTrader, PAIRS, PIP_MULT, TRADE_AMOUNT,
    fxcorepy, ForexConnect, MIN_SL_PIPS, TP_PIPS, M5_MIN_BREAK_VOLUME,
    M15_SWING_LOOKBACK, DI_THRESHOLD, COOLDOWN_MINUTES, CHECK_INTERVAL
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
# TESTS: ORDER EXECUTION
# ═══════════════════════════════════════════════════════════

class TestOpenFxcmPosition:
    """Verify _open_fxcm_position creates correct FXCM order requests."""

    def test_uses_true_market_open_order_type(self):
        """Must use TRUE_MARKET_OPEN for v79 strategy."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.TRUE_MARKET_OPEN

    def test_long_uses_buy_constant(self):
        """LONG direction must use fxcorepy.Constants.BUY."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.BUY

    def test_short_uses_sell_constant(self):
        """SHORT direction must use fxcorepy.Constants.SELL."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL

    def test_long_entry_price_is_ask(self):
        """LONG entry uses ask price."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == '185.3'

    def test_short_entry_price_is_bid(self):
        """SHORT entry uses bid price."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == '185.1'

    def test_long_tp_sl_correct(self):
        """LONG TP/SL calculated correctly."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == '185.3'
        assert kwargs['RATE_LIMIT'] == '185.49'  # TP
        assert kwargs['RATE_STOP'] == '185.14'   # SL

    def test_short_tp_sl_correct(self):
        """SHORT TP/SL calculated correctly."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'SHORT', 185.10, 185.26, 184.91, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['RATE'] == '185.1'
        assert kwargs['RATE_LIMIT'] == '184.91'  # TP (lower)
        assert kwargs['RATE_STOP'] == '185.26'   # SL (higher)

    def test_default_amount_is_trade_amount(self):
        """Default amount uses TRADE_AMOUNT."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert isinstance(kwargs['AMOUNT'], str)
        assert int(kwargs['AMOUNT']) == TRADE_AMOUNT

    def test_returns_none_on_no_offer(self):
        """Returns None if offer not found."""
        t = setup_trader_with_fxcm()
        t.get_offer = MagicMock(return_value=None)
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        assert result is None

    def test_returns_none_on_no_account(self):
        """Returns None if no account found."""
        t = SessionOpenBreakTrader()
        fx = MagicMock()
        fx.get_table.return_value = MagicMock(size=0)
        t.fx = fx
        t.get_offer = MagicMock(return_value=make_mock_offer())
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        assert result is None

    def test_returns_none_on_exception(self):
        """Returns None on any exception."""
        t = setup_trader_with_fxcm()
        t.fx.create_order_request.side_effect = Exception("Test error")
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        assert result is None

    def test_returns_none_when_response_is_none(self):
        """Returns None if send_request returns None."""
        t = setup_trader_with_fxcm()
        t.fx.send_request.return_value = None
        result = t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        assert result is None

    def test_command_is_create_order(self):
        """Must use CREATE_ORDER command."""
        t = setup_trader_with_fxcm()
        t._open_fxcm_position('EUR/JPY', 'LONG', 185.30, 185.14, 185.49, TRADE_AMOUNT)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['command'] == fxcorepy.Constants.Commands.CREATE_ORDER


# ═══════════════════════════════════════════════════════════
# TESTS: POSITION CLOSE
# ═══════════════════════════════════════════════════════════

class TestCloseFxcmPosition:
    """Verify _close_fxcm_position creates correct FXCM close requests."""

    def test_uses_true_market_close_order_type(self):
        """Must use TRUE_MARKET_CLOSE for v79 strategy."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['order_type'] == fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE

    def test_long_position_closes_with_sell(self):
        """LONG position must close with SELL."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.SELL

    def test_short_position_closes_with_buy(self):
        """SHORT position must close with BUY."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'SHORT',
            'entry': 185.0,
            'sl': 185.19,
            'tp': 184.84,
            'amount': 100000,
            'order_id': 'T123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['BUY_SELL'] == fxcorepy.Constants.BUY

    def test_uses_trade_id(self):
        """Must use TRADE_ID parameter."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        kwargs = t.fx.create_order_request.call_args.kwargs
        assert kwargs['TRADE_ID'] == 'T123'

    def test_returns_true_when_no_position(self):
        """Returns True if position not found."""
        t = setup_trader_with_fxcm()
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        result = t._close_fxcm_position('EUR/JPY', 'NONEXISTENT', prices)
        assert result is True

    def test_returns_true_for_test_order(self):
        """Returns True for test orders (order_id='TEST123')."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'TEST123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        result = t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        assert result is True

    def test_returns_false_on_no_offer(self):
        """Returns False if offer not found."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        t.get_offer = MagicMock(return_value=None)
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        result = t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        assert result is False

    def test_returns_false_on_no_account(self):
        """Returns False if no account found."""
        t = SessionOpenBreakTrader()
        fx = MagicMock()
        fx.get_table.return_value = MagicMock(size=0)
        t.fx = fx
        t.get_offer = MagicMock(return_value=make_mock_offer())
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        result = t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        assert result is False

    def test_returns_false_on_exception(self):
        """Returns False on any exception."""
        t = setup_trader_with_fxcm()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        t.fx.create_order_request.side_effect = Exception("Test error")
        prices = {'EUR/JPY': {'bid': 185.50, 'ask': 185.53}}
        result = t._close_fxcm_position('EUR/JPY', 'EUR/JPY_v79', prices)
        assert result is False


# ═══════════════════════════════════════════════════════════
# TESTS: DATA FETCHING
# ═══════════════════════════════════════════════════════════

class TestDataFetching:
    """Verify data fetching methods work correctly."""

    def test_get_m5_bars_from_m1(self):
        """M5 bars are correctly resampled from M1 data."""
        t = base_trader()
        
        # Create mock M1 data
        now = datetime.utcnow()
        m1_bars = []
        for i in range(20):
            m1_bars.append({
                'time': now - timedelta(minutes=20-i),
                'open': 100.0 + i * 0.01,
                'high': 100.02 + i * 0.01,
                'low': 99.98 + i * 0.01,
                'close': 100.01 + i * 0.01,
                'volume': 100
            })
        t.m1_bars['EUR/JPY'] = m1_bars
        
        m5_bars = t._get_m5_bars('EUR/JPY', 10)
        assert len(m5_bars) > 0
        assert len(m5_bars) <= 10

    def test_get_m15_bars_from_m5(self):
        """M15 bars are correctly resampled from M5 data."""
        t = base_trader()
        
        # Create mock M1 data
        now = datetime.utcnow()
        m1_bars = []
        for i in range(60):
            m1_bars.append({
                'time': now - timedelta(minutes=60-i),
                'open': 100.0 + i * 0.01,
                'high': 100.02 + i * 0.01,
                'low': 99.98 + i * 0.01,
                'close': 100.01 + i * 0.01,
                'volume': 100
            })
        t.m1_bars['EUR/JPY'] = m1_bars
        
        m15_bars = t._get_m15_bars('EUR/JPY', 10)
        assert len(m15_bars) > 0
        assert len(m15_bars) <= 10

    def test_get_h1_bars_from_m15(self):
        """H1 bars are correctly resampled from M15 data."""
        t = base_trader()
        
        # Create mock M1 data
        now = datetime.utcnow()
        m1_bars = []
        for i in range(120):
            m1_bars.append({
                'time': now - timedelta(minutes=120-i),
                'open': 100.0 + i * 0.01,
                'high': 100.02 + i * 0.01,
                'low': 99.98 + i * 0.01,
                'close': 100.01 + i * 0.01,
                'volume': 100
            })
        t.m1_bars['EUR/JPY'] = m1_bars
        
        h1_bars = t._get_h1_bars('EUR/JPY', 10)
        assert len(h1_bars) > 0
        assert len(h1_bars) <= 10

    def test_get_h4_bars_from_h1(self):
        """H4 bars are correctly resampled from H1 data."""
        t = base_trader()
        
        # Create mock M1 data
        now = datetime.utcnow()
        m1_bars = []
        for i in range(240):
            m1_bars.append({
                'time': now - timedelta(minutes=240-i),
                'open': 100.0 + i * 0.01,
                'high': 100.02 + i * 0.01,
                'low': 99.98 + i * 0.01,
                'close': 100.01 + i * 0.01,
                'volume': 100
            })
        t.m1_bars['EUR/JPY'] = m1_bars
        
        h4_bars = t._get_h4_bars('EUR/JPY', 10)
        assert len(h4_bars) > 0
        assert len(h4_bars) <= 10


# ═══════════════════════════════════════════════════════════
# TESTS: INDICATOR CALCULATIONS
# ═══════════════════════════════════════════════════════════

class TestIndicatorCalculations:
    """Verify indicator calculations work correctly."""

    def test_rsi_calculation(self):
        """RSI is calculated correctly."""
        t = base_trader()
        
        # Create sample closes
        closes = pd.Series([100, 101, 102, 101, 100, 99, 98, 99, 100, 101, 102, 103, 104, 105])
        rsi = t._calculate_rsi(closes, 14)
        
        assert 0 <= rsi <= 100
        assert isinstance(rsi, float)

    def test_rsi_returns_50_when_insufficient_data(self):
        """RSI returns 50 when insufficient data."""
        t = base_trader()
        
        closes = pd.Series([100, 101, 102])
        rsi = t._calculate_rsi(closes, 14)
        
        assert rsi == 50.0

    def test_rsi_returns_100_when_no_losses(self):
        """RSI returns 100 when no losses (all gains)."""
        t = base_trader()
        
        # Create series with only gains
        closes = pd.Series([100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114])
        rsi = t._calculate_rsi(closes, 14)
        
        assert rsi == 100.0


# ═══════════════════════════════════════════════════════════
# TESTS: POSITION MANAGEMENT
# ═══════════════════════════════════════════════════════════

class TestPositionManagement:
    """Verify position management works correctly."""

    def test_has_position_for_pair(self):
        """_has_position_for_pair correctly identifies positions."""
        t = base_trader()
        t.positions['EUR/JPY_v79'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        
        assert t._has_position_for_pair('EUR/JPY') is True
        assert t._has_position_for_pair('GBP/JPY') is False

    def test_has_position_for_pair_with_fxcm_loaded(self):
        """_has_position_for_pair works with FXCM-loaded positions."""
        t = base_trader()
        t.positions['EUR/JPY_FXCM'] = {
            'pair': 'EUR/JPY',
            'direction': 'LONG',
            'entry': 185.0,
            'sl': 184.84,
            'tp': 185.19,
            'amount': 100000,
            'order_id': 'T123',
        }
        
        assert t._has_position_for_pair('EUR/JPY') is True


# ═══════════════════════════════════════════════════════════
# TESTS: CONSTANTS
# ═══════════════════════════════════════════════════════════

class TestConstants:
    """Verify v79 constants are correct."""

    def test_min_sl_pips(self):
        """MIN_SL_PIPS is 20."""
        assert MIN_SL_PIPS == 20

    def test_tp_pips(self):
        """TP_PIPS is 20."""
        assert TP_PIPS == 20

    def test_m5_min_break_volume(self):
        """M5_MIN_BREAK_VOLUME is 500."""
        assert M5_MIN_BREAK_VOLUME == 500

    def test_m15_swing_lookback(self):
        """M15_SWING_LOOKBACK is 16."""
        assert M15_SWING_LOOKBACK == 16

    def test_di_threshold(self):
        """DI_THRESHOLD is 3.0."""
        assert DI_THRESHOLD == 3.0

    def test_cooldown_minutes(self):
        """COOLDOWN_MINUTES is 30."""
        assert COOLDOWN_MINUTES == 30

    def test_check_interval(self):
        """CHECK_INTERVAL is 3."""
        assert CHECK_INTERVAL == 3
