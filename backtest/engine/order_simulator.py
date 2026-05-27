"""
Event-driven LIMIT order simulator.
On H1 data, each bar simulates the LIMIT lifecycle:
  place → wait for fill (price retraces to fill level) → monitor SL/TP → timeout/cancel
"""
import numpy as np
import pandas as pd
from enum import Enum


class OrderState(Enum):
    PENDING = 'pending'
    FILLED = 'filled'
    CANCELLED = 'cancelled'
    CLOSED_TP = 'closed_tp'
    CLOSED_SL = 'closed_sl'
    CLOSED_TIMEOUT = 'closed_timeout'
    EXPIRED = 'expired'


class SimulatedOrder:
    def __init__(self, pair, direction, entry_price, tp, sl,
                 signal_idx, signal_info, pip_mult, order_id=0):
        self.order_id = order_id
        self.pair = pair
        self.direction = direction
        self.entry_price = entry_price
        self.tp = tp
        self.sl = sl
        self.pip_mult = pip_mult
        self.signal_idx = signal_idx
        self.signal_info = signal_info
        self.state = OrderState.PENDING
        self.fill_idx = None
        self.close_idx = None
        self.fill_price = None
        self.close_price = None
        self.bars_to_fill = None
        self.bars_held = None
        self.pnl_pips = 0.0
        self.exit_reason = None

    def is_active(self):
        return self.state in (OrderState.PENDING, OrderState.FILLED)

    def to_dict(self):
        return {
            'order_id': self.order_id,
            'pair': self.pair,
            'direction': self.direction,
            'entry_price': self.entry_price,
            'tp': self.tp,
            'sl': self.sl,
            'state': self.state.value,
            'fill_idx': self.fill_idx,
            'close_idx': self.close_idx,
            'fill_price': self.fill_price,
            'close_price': self.close_price,
            'bars_to_fill': self.bars_to_fill,
            'bars_held': self.bars_held,
            'pnl_pips': self.pnl_pips,
            'exit_reason': self.exit_reason,
            'signal_idx': self.signal_idx,
            'signal_rsi': self.signal_info.get('rsi'),
            'signal_regime': self.signal_info.get('regime'),
            'signal_adx': self.signal_info.get('adx'),
            'breakout_conf': self.signal_info.get('breakout_conf'),
        }


class OrderSimulator:
    """
    Processes orders bar-by-bar across all pairs.
    On each bar:
      1. Check pending LIMITs for fill (price retraced to entry level)
      2. Check filled trades for SL/TP hit
      3. Cancel stale TIMEOUT orders (>2 hours = 2 bars on H1; but we use 2 bars for simplicity)
    """

    def __init__(self, max_bars_pending=2):
        self.orders = []
        self.next_id = 1
        self.max_bars_pending = max_bars_pending

    def place_order(self, pair, direction, entry_price, tp, sl,
                    signal_idx, signal_info, pip_mult):
        order = SimulatedOrder(
            pair=pair, direction=direction,
            entry_price=entry_price, tp=tp, sl=sl,
            signal_idx=signal_idx, signal_info=signal_info,
            pip_mult=pip_mult, order_id=self.next_id,
        )
        self.next_id += 1
        self.orders.append(order)
        return order

    def process_bar(self, bar_idx, df_dict):
        """
        Process one H1 bar across all pairs.
        df_dict: {pair: DataFrame with High/Low/Close for this bar index}
        Returns list of (order, exit_reason) for orders that closed this bar.
        """
        events = []

        for order in self.orders:
            if not order.is_active():
                continue

            bar_data = df_dict.get(order.pair)
            if bar_data is None:
                continue

            bar_high = bar_data['High']
            bar_low = bar_data['Low']

            if order.state == OrderState.PENDING:
                limit_alive = (bar_idx - order.signal_idx) <= self.max_bars_pending
                if not limit_alive:
                    order.state = OrderState.EXPIRED
                    order.exit_reason = 'expired_timeout'
                    events.append((order, 'expired_timeout'))
                    continue

                fill_occurred = (order.entry_price >= bar_low and
                                 order.entry_price <= bar_high)
                if fill_occurred:
                    order.state = OrderState.FILLED
                    order.fill_idx = bar_idx
                    order.fill_price = order.entry_price
                    order.bars_to_fill = bar_idx - order.signal_idx

            if order.state == OrderState.FILLED:
                if order.direction == 'LONG':
                    tp_hit = bar_high >= order.tp
                    sl_hit = bar_low <= order.sl
                else:
                    tp_hit = bar_low <= order.tp
                    sl_hit = bar_high >= order.sl

                if tp_hit:
                    order.state = OrderState.CLOSED_TP
                    order.close_idx = bar_idx
                    order.close_price = order.tp
                    order.bars_held = bar_idx - order.fill_idx
                    order.pnl_pips = order.signal_info.get('tp_pips', 20)
                    order.exit_reason = 'tp'
                    events.append((order, 'tp'))
                elif sl_hit:
                    order.state = OrderState.CLOSED_SL
                    order.close_idx = bar_idx
                    order.close_price = order.sl
                    order.bars_held = bar_idx - order.fill_idx
                    order.pnl_pips = -order.signal_info.get('sl_pips', 20)
                    order.exit_reason = 'sl'
                    events.append((order, 'sl'))

        return events

    def get_active_orders(self, pair=None):
        if pair:
            return [o for o in self.orders if o.is_active() and o.pair == pair]
        return [o for o in self.orders if o.is_active()]

    def get_pending_orders(self, pair=None):
        if pair:
            return [o for o in self.orders if o.state == OrderState.PENDING and o.pair == pair]
        return [o for o in self.orders if o.state == OrderState.PENDING]

    def get_filled_orders(self, pair=None):
        if pair:
            return [o for o in self.orders if o.state == OrderState.FILLED and o.pair == pair]
        return [o for o in self.orders if o.state == OrderState.FILLED]

    def get_completed_orders(self):
        return [o for o in self.orders if o.state in (
            OrderState.CLOSED_TP, OrderState.CLOSED_SL,
            OrderState.CLOSED_TIMEOUT, OrderState.EXPIRED)]

    def has_active_order_for_pair(self, pair):
        return any(o.is_active() and o.pair == pair for o in self.orders)
