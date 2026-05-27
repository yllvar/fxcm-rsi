"""Test session-alignment hypothesis on midpoint entry signals.
Configs: no_filter, skip_misaligned, buffer_boost.
Single data load, three simulation passes.
"""
import sys, time, os, copy
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live_trading_production import PAIRS_CONFIG
from backtest.engine.signal_adapter import (
    compute_indicators, evaluate_signal, compute_entry_price,
)
from backtest.engine.data_loader import load_all_pairs, load_h4_for_pair, load_m5_for_pair
from backtest.engine.order_simulator import OrderSimulator
from backtest.engine.portfolio import PortfolioManager

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
START = '2021-01-01'
END = '2025-12-31'


def simulate(signals_by_bar, entry_mode='midpoint', session_filter='none'):
    """Run order simulation on pre-computed signals.
    Returns {total_signals, filled, wins, losses, fill_rate, wr, pf, total_profit}
    """
    simulator = OrderSimulator(max_bars_pending=2)
    portfolio = PortfolioManager(max_open_positions=4, level_cooldown_bars=4)

    total_signals = 0
    skipped = 0
    n_bars = max(bar_idx for bar_idx in signals_by_bar) + 1 if signals_by_bar else 0

    for bar_idx in range(n_bars):
        portfolio.on_new_bar()
        bar_data = {}
        for pair, df in enriched.items():
            if bar_idx < len(df):
                bar_data[pair] = df.iloc[bar_idx]

        events = simulator.process_bar(bar_idx, bar_data)
        for order, reason in events:
            portfolio.on_order_closed(order)

        if bar_idx not in signals_by_bar:
            continue

        for signal in signals_by_bar[bar_idx]:
            total_signals += 1
            aligned = signal.get('session_aligned', False)
            pair = signal['pair']
            m5_pair = m5_data.get(pair)

            if session_filter == 'skip_misaligned' and not aligned:
                skipped += 1
                continue

            m5_slice = None
            if m5_pair is not None:
                bar_time = bar_idx_to_time[bar_idx]
                m5_slice = m5_pair[
                    (m5_pair.index >= bar_time - pd.Timedelta(hours=3)) &
                    (m5_pair.index <= bar_time)
                ].copy().reset_index(drop=False)

            if session_filter == 'buffer_boost' and not aligned:
                orig = PAIRS_CONFIG.get(pair, {}).get('buffer_pips', -1.0)
                boosted = orig * 2
                old = PAIRS_CONFIG[pair].get('buffer_pips')
                PAIRS_CONFIG[pair]['buffer_pips'] = boosted
                entry = compute_entry_price(signal, pair, df_m5=m5_slice, entry_mode=entry_mode)
                PAIRS_CONFIG[pair]['buffer_pips'] = old if old is not None else -1.0
                skipped += 1
            else:
                entry = compute_entry_price(signal, pair, df_m5=m5_slice, entry_mode=entry_mode)

            entry_level = signal['entry_level']
            pip_mult = signal['pip_mult']
            allowed, reason = portfolio.can_trade(pair, bar_idx, entry_level, pip_mult)
            if not allowed:
                continue

            simulator.place_order(
                pair=pair,
                direction=signal['signal'],
                entry_price=entry['entry_price'],
                tp=entry['tp'],
                sl=entry['sl'],
                signal_idx=bar_idx,
                signal_info={**entry, **signal},
                pip_mult=pip_mult,
            )
            portfolio.on_order_placed(simulator.orders[-1], bar_idx)

    completed = simulator.get_completed_orders()
    filled = [o for o in completed if o.state.value in ('closed_tp', 'closed_sl')]
    wins = [o for o in filled if o.state.value == 'closed_tp']
    losses = [o for o in filled if o.state.value == 'closed_sl']
    total_profit = sum(o.pnl_pips for o in filled)

    # Also separate aligned vs misaligned
    a_filled = [o for o in filled if o.signal_info.get('session_aligned')]
    m_filled = [o for o in filled if not o.signal_info.get('session_aligned')]

    return {
        'total_signals': total_signals,
        'filled': len(filled),
        'fill_rate': len(filled) / total_signals * 100 if total_signals else 0,
        'wins': len(wins),
        'losses': len(losses),
        'wr': len(wins) / len(filled) * 100 if filled else 0,
        'pf': (sum(o.pnl_pips for o in wins) /
               abs(sum(o.pnl_pips for o in losses))
               ) if losses and sum(o.pnl_pips for o in losses) != 0 else (float('inf') if wins else 0),
        'total_profit': total_profit,
        'skipped': skipped,
        'aligned_fills': len(a_filled),
        'misaligned_fills': len(m_filled),
        'aligned_wr': sum(1 for o in a_filled if o.state.value == 'closed_tp') / len(a_filled) * 100 if a_filled else 0,
        'misaligned_wr': sum(1 for o in m_filled if o.state.value == 'closed_tp') / len(m_filled) * 100 if m_filled else 0,
        'aligned_pnl': sum(o.pnl_pips for o in a_filled),
        'misaligned_pnl': sum(o.pnl_pips for o in m_filled),
    }


print("=" * 70)
print("SESSION ALIGNMENT ANALYSIS")
print("=" * 70)

# === Load data once ===
print("\nLoading data...")
t0 = time.time()
df_dict, common_idx = load_all_pairs(PAIRS, START, END)
common_idx = common_idx.sort_values()
n_bars = len(common_idx)
print(f"  {n_bars} bars, {time.time()-t0:.0f}s")

# Pre-compute enriched data + M5
h4_data = {p: load_h4_for_pair(p) for p in PAIRS}
enriched = {}
for p in PAIRS:
    enriched[p] = compute_indicators(df_dict[p], h4_data[p])
    print(f"  {p}: {len(enriched[p])} bars")

m5_data = {p: load_m5_for_pair(p) for p in PAIRS}

# Pre-compute bar_idx -> timestamp mapping
bar_idx_to_time = {idx: common_idx.iloc[idx] for idx in range(len(common_idx))}
print(f"  Data loaded in {time.time()-t0:.0f}s")

# === Generate all signals once ===
print("\nGenerating signals...")
t0 = time.time()
signals_by_bar = {}
for bar_idx in range(50, n_bars):
    for pair in PAIRS:
        df = enriched[pair]
        if bar_idx >= len(df):
            continue
        signal = evaluate_signal(df, bar_idx, pair)
        if signal is not None:
            signal['pair'] = pair
            signals_by_bar.setdefault(bar_idx, []).append(signal)
print(f"  {sum(len(v) for v in signals_by_bar.values())} total signals in {time.time()-t0:.0f}s")

# === Run 3 configurations ===
results = []
print("\n" + "=" * 70)
for config_name, session_filter in [
    ('[1/3] no_filter (baseline)', 'none'),
    ('[2/3] skip_misaligned', 'skip_misaligned'),
    ('[3/3] buffer_boost 2x', 'buffer_boost'),
]:
    print(f"\nRunning: {config_name}...")
    t0 = time.time()
    r = simulate(signals_by_bar, entry_mode='midpoint', session_filter=session_filter)
    r['config'] = config_name
    results.append(r)
    elapsed = time.time() - t0
    print(f"  Time: {elapsed:.0f}s")
    print(f"  Signals: {r['total_signals']}, Filled: {r['filled']} ({r['fill_rate']:.1f}%)")
    print(f"  WR: {r['wr']:.1f}%, PF: {r['pf']:.2f}, Total P/L: {r['total_profit']:.0f}p")
    print(f"  Wins: {r['wins']}, Losses: {r['losses']}")
    if r['skipped'] > 0:
        print(f"  Filtered/Skipped: {r['skipped']}")
    print(f"  Aligned fills: {r['aligned_fills']} ({r['aligned_wr']:.1f}% WR, {r['aligned_pnl']:.0f}p)")
    print(f"  Misaligned fills: {r['misaligned_fills']} ({r['misaligned_wr']:.1f}% WR, {r['misaligned_pnl']:.0f}p)")

# Summary
bl, skip, boost = results
print(f"\n{'='*70}")
print(f"COMPARISON")
print(f"{'='*70}")
print(f"{'Config':<30} {'Signals':<9} {'Filled':<9} {'Fill%':<8} {'WR%':<8} {'PF':<8} {'TotalP/L':<10} {'Skip':<7}")
print('-' * 82)
print(f"{'no_filter (baseline)':<30} {bl['total_signals']:<9} {bl['filled']:<9} {bl['fill_rate']:<8.1f} {bl['wr']:<8.1f} {bl['pf']:<8.2f} {bl['total_profit']:<10.0f} {0:<7}")
print(f"{'  Aligned subset':<30} {0:<9} {bl['aligned_fills']:<9} {0:<8} {bl['aligned_wr']:<8.1f} {0:<8} {bl['aligned_pnl']:<10.0f} {0:<7}")
print(f"{'  Misaligned subset':<30} {0:<9} {bl['misaligned_fills']:<9} {0:<8} {bl['misaligned_wr']:<8.1f} {0:<8} {bl['misaligned_pnl']:<10.0f} {0:<7}")
print(f"{'skip_misaligned':<30} {skip['total_signals']:<9} {skip['filled']:<9} {skip['fill_rate']:<8.1f} {skip['wr']:<8.1f} {skip['pf']:<8.2f} {skip['total_profit']:<10.0f} {skip['skipped']:<7}")
print(f"{'buffer_boost 2x':<30} {boost['total_signals']:<9} {boost['filled']:<9} {boost['fill_rate']:<8.1f} {boost['wr']:<8.1f} {boost['pf']:<8.2f} {boost['total_profit']:<10.0f} {boost['skipped']:<7}")
