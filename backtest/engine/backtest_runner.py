"""
Main backtest runner. Ties together data_loader, signal_adapter, order_simulator, and portfolio.
"""
import sys, os
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backtest.engine.data_loader import load_all_pairs, load_h4_for_pair, load_h1_for_pair, load_m5_for_pair
from backtest.engine.signal_adapter import (
    compute_indicators, evaluate_signal, compute_entry_price,
)
from backtest.engine.order_simulator import OrderSimulator
from backtest.engine.portfolio import PortfolioManager
from backtest.engine.metrics import compute_metrics, print_metrics_table


PRESET_CONFIGS = {
    'v6.19': {
        'pairs': ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY'],
        'max_open_positions': 4,
        'max_bars_pending': 2,
        'level_cooldown_bars': 4,
        'use_m5_refinement': True,
    },
    'v6.17': {
        'pairs': ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY'],
        'max_open_positions': 4,
        'max_bars_pending': 2,
        'level_cooldown_bars': 4,
        'use_m5_refinement': False,
    },
    'v6.16': {
        'pairs': ['EUR/JPY', 'GBP/JPY', 'AUD/JPY'],
        'max_open_positions': 3,
        'max_bars_pending': 2,
        'level_cooldown_bars': 4,
        'use_m5_refinement': False,
    },
}


def run_backtest(
    pairs=None,
    start_date=None,
    end_date=None,
    max_open_positions=4,
    max_bars_pending=2,
    level_cooldown_bars=4,
    use_m5_refinement=False,
    entry_mode='current',
    trend_filter='h1_6bar',
    verbose=True,
    initial_balance=40000.0,
    pip_to_usd_estimate=6.67,
):
    """
    Run a full event-driven backtest.
    Returns (metrics_dict, orders_list, equity_curve).
    """
    if pairs is None:
        pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']

    if verbose:
        print(f"\n{'=' * 60}")
        print(f" BACKTEST: {', '.join(pairs)}")
        print(f"{'=' * 60}")
        print(f"  Period: {start_date or 'earliest'} to {end_date or 'latest'}")
        print(f"  Entry mode: {entry_mode}")
        print(f"  Trend filter: {trend_filter}")

    df_dict, common_idx = load_all_pairs(pairs, start_date, end_date)
    common_idx = common_idx.sort_values()
    n_bars = len(common_idx)

    if verbose:
        print(f"  Bars:   {n_bars}")
        print(f"  From:   {common_idx.values[0]}")
        print(f"  To:     {common_idx.values[-1]}")
        print(f"  Years:  {n_bars / 4000:.1f}")

    # Pre-compute H4 data for each pair
    h4_data = {}
    for pair in pairs:
        h4 = load_h4_for_pair(pair)
        h4_data[pair] = h4

    # Pre-compute indicators for each pair's H1 data
    enriched = {}
    m5_data = {}
    for pair in pairs:
        df = df_dict[pair].copy()
        df_h4 = h4_data.get(pair)
        enriched[pair] = compute_indicators(df, df_h4)
        if use_m5_refinement:
            df_m5 = load_m5_for_pair(pair)
            m5_data[pair] = df_m5 if df_m5 is not None else None

    # Initialize engine components
    simulator = OrderSimulator(max_bars_pending=max_bars_pending)
    portfolio = PortfolioManager(
        max_open_positions=max_open_positions,
        level_cooldown_bars=level_cooldown_bars,
    )

    # Bar-by-bar event loop
    bar_times = []
    for bar_idx in range(50, n_bars):
        if bar_idx % 5000 == 0 and verbose:
            pct = bar_idx / n_bars * 100
            print(f"  Progress: {bar_idx}/{n_bars} ({pct:.0f}%) | "
                  f"Trades: {len(simulator.get_completed_orders())} | "
                  f"Open: {portfolio.get_open_count()}")

        current_time = common_idx[bar_idx]
        bar_times.append(current_time)

        portfolio.on_new_bar()

        # Build bar_data dict for all pairs (for order simulation)
        bar_data = {}
        for pair in pairs:
            df = enriched[pair]
            if bar_idx < len(df):
                bar_data[pair] = df.iloc[bar_idx]

        # Process existing orders
        events = simulator.process_bar(bar_idx, bar_data)
        for order, reason in events:
            portfolio.on_order_closed(order)

        # Check for new signals (pairs in defined order)
        for pair in pairs:
            df = enriched[pair]
            if bar_idx >= len(df):
                continue

            signal = evaluate_signal(df, bar_idx, pair, trend_filter=trend_filter)
            if signal is None:
                continue

            df_m5 = m5_data.get(pair) if use_m5_refinement else None
            m5_slice = None
            if df_m5 is not None:
                bar_time = common_idx[bar_idx]
                m5_slice = df_m5[(df_m5.index >= bar_time - pd.Timedelta(hours=3)) &
                                 (df_m5.index <= bar_time)].copy().reset_index(drop=False)
            entry = compute_entry_price(signal, pair, df_m5=m5_slice, entry_mode=entry_mode)
            entry_level = signal['entry_level']
            pip_mult = signal['pip_mult']

            allowed, reason = portfolio.can_trade(
                pair, bar_idx, entry_level, pip_mult
            )
            if not allowed:
                if verbose and bar_idx % 1000 == 0:
                    pass
                continue

            order = simulator.place_order(
                pair=pair,
                direction=signal['signal'],
                entry_price=entry['entry_price'],
                tp=entry['tp'],
                sl=entry['sl'],
                signal_idx=bar_idx,
                signal_info=entry,
                pip_mult=pip_mult,
            )
            portfolio.on_order_placed(order, bar_idx)

            if verbose and False:
                pass

    completed = simulator.get_completed_orders()
    metrics = compute_metrics(completed, initial_balance, pip_to_usd_estimate)

    if verbose:
        print(f"\n{'=' * 60}")
        print(f" COMPLETED: {len(completed)} orders, {len(common_idx)} bars")
        print(f"{'=' * 60}")

    return metrics, completed, simulator.orders


def run_with_config(config_name, **overrides):
    config = dict(PRESET_CONFIGS.get(config_name, {}))
    config.update(overrides)
    return run_backtest(**config)


def compare_configs(configs):
    """Run multiple configs and return ranked results."""
    results = []
    for name, config in configs.items():
        print(f"\n>>> Running: {name}")
        metrics, orders, _ = run_backtest(**config, verbose=False)
        results.append({
            'config_name': name,
            'config': config,
            'metrics': metrics,
            'n_orders': len(orders),
        })

    from backtest.engine.metrics import rank_configs
    ranked = rank_configs(results)
    return ranked


if __name__ == '__main__':
    import json
    m, orders, _ = run_backtest(
        start_date='2021-01-01',
        end_date='2025-12-31',
        verbose=True,
    )
    print_metrics_table(m)

    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'backtest')
    os.makedirs(out_dir, exist_ok=True)

    with open(os.path.join(out_dir, 'backtest_results.json'), 'w') as f:
        json.dump(m, f, indent=2, default=str)
    print(f"\nResults saved to results/backtest/backtest_results.json")
