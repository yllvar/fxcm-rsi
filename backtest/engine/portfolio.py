"""
Portfolio manager — enforces global and per-pair constraints
that mirror live_trading_production.py's check_signals() logic.
"""
import pandas as pd


LEVEL_COOLDOWN_HOURS = 4


class PortfolioManager:
    def __init__(self, max_open_positions=4, level_cooldown_bars=4):
        self.max_open_positions = max_open_positions
        self.level_cooldown_bars = level_cooldown_bars
        self.active_positions = {}  # {order_id: SimulatedOrder}
        self.exhausted_levels = {}  # {pair: [(level, expiry_bar_idx)]}
        self.signal_fired_this_bar = False
        self.last_signal_bar = {}  # {pair: last_bar_idx_with_signal}
        self.last_trade_bar = {}   # {pair: last_bar_idx_with_trade}
        self.processed_bars = set()

    def can_trade(self, pair, bar_idx, entry_level, pip_mult):
        """Check all constraints. Returns (allowed, reason)."""
        if len(self.active_positions) >= self.max_open_positions:
            return False, 'max_positions'

        if self.signal_fired_this_bar:
            return False, 'correlation_filter'

        if pair in self.active_positions:
            return False, 'existing_position'

        last_trade = self.last_trade_bar.get(pair)
        if last_trade is not None and (bar_idx - last_trade) < 1:
            return False, 'cooldown'

        bar_key = f"{pair}_{bar_idx}"
        if bar_key in self.processed_bars:
            return False, 'bar_dedup'

        exhausted = self.exhausted_levels.get(pair, [])
        exhausted = [(lv, ex) for lv, ex in exhausted if ex > bar_idx]
        self.exhausted_levels[pair] = exhausted
        for lv, _ in exhausted:
            if abs(entry_level - lv) < pip_mult * 1.5:
                return False, 'level_exhausted'

        return True, None

    def on_order_placed(self, order, bar_idx):
        """Record order placement for constraint tracking."""
        self.active_positions[order.order_id] = order
        self.signal_fired_this_bar = True
        self.last_trade_bar[order.pair] = bar_idx
        self.processed_bars.add(f"{order.pair}_{bar_idx}")

        if order.pair not in self.exhausted_levels:
            self.exhausted_levels[order.pair] = []
        self.exhausted_levels[order.pair].append(
            (order.entry_price, bar_idx + self.level_cooldown_bars)
        )

    def on_order_closed(self, order):
        """Remove from active positions when trade closes."""
        if order.order_id in self.active_positions:
            del self.active_positions[order.order_id]

    def on_new_bar(self):
        """Reset bar-level flags."""
        self.signal_fired_this_bar = False

    def get_open_count(self):
        return len(self.active_positions)
