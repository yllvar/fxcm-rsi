import sys, time, json, os
import numpy as np
import pandas as pd
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backtest.engine.backtest_runner import run_backtest
from backtest.engine.data_loader import load_all_pairs

# Sessions (UTC)
def get_session(hour):
    if 0 <= hour < 8:
        return 'TOKYO'
    elif 8 <= hour < 16:
        return 'LONDON'
    elif 13 <= hour < 21:
        return 'NY'
    return 'CLOSED'

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
START = '2021-01-01'
END = '2025-12-31'

# Load common_idx to map bar indices to timestamps
print("Loading data...")
df_dict, common_idx = load_all_pairs(PAIRS, START, END)
common_idx = common_idx.sort_values()
n_bars = len(common_idx)
print(f"Total bars: {n_bars}")

# Pre-compute session for each bar index
bar_sessions = {}
for idx, ts in enumerate(common_idx):
    bar_sessions[idx] = get_session(ts.hour)

# Run backtest
print("\nRunning backtest (midpoint mode)...")
t0 = time.time()
m, completed_orders, all_orders = run_backtest(
    pairs=PAIRS,
    start_date=START,
    end_date=END,
    entry_mode='midpoint',
    verbose=False,
)
elapsed = time.time() - t0
print(f"Backtest complete: {elapsed/60:.1f} min")
print(f"Total orders: {len(all_orders)}, Completed (filled): {len(completed_orders)}")

# Tag each completed order with session
for order in completed_orders:
    idx = order.signal_idx
    ts = common_idx.iloc[idx] if idx < len(common_idx) else None
    order.session = get_session(ts.hour) if ts is not None else 'UNKNOWN'

# Tag all orders (including unfilled) with session for fill rate calc
for order in all_orders:
    idx = order.signal_idx
    ts = common_idx.iloc[idx] if idx < len(common_idx) else None
    order.session = get_session(ts.hour) if ts is not None else 'UNKNOWN'

# Analyze per session
print(f"\n{'='*70}")
print(f"PER-SESSION ANALYSIS (midpoint entry)")
print(f"{'='*70}")

all_sessions = ['TOKYO', 'LONDON', 'NY']
header = f"{'Session':<10} {'Pair':<10} {'Signals':<9} {'Filled':<9} {'Fill%':<8} {'Wins':<7} {'Losses':<7} {'WR%':<8} {'PF':<8} {'AvgP/L':<8} {'TotalP/L':<10}"
print(header)
print('-' * len(header))

totals = defaultdict(lambda: {'signals': 0, 'filled': 0, 'wins': 0, 'losses': 0, 'pnl': 0})

for sess in all_sessions:
    for pair in PAIRS:
        sess_orders = [o for o in all_orders if o.session == sess and o.pair == pair]
        filled = [o for o in sess_orders if o.state.value in ('closed_tp', 'closed_sl')]
        wins = [o for o in filled if o.state.value == 'closed_tp']
        losses = [o for o in filled if o.state.value == 'closed_sl']

        n_signals = len(sess_orders)
        n_filled = len(filled)
        n_wins = len(wins)
        n_losses = len(losses)

        pnl = sum(o.pnl_pips for o in filled)
        pf = (sum(o.pnl_pips for o in wins) / abs(sum(o.pnl_pips for o in losses))
              if sum(o.pnl_pips for o in losses) != 0 else float('inf'))
        wr = (n_wins / n_filled * 100) if n_filled > 0 else 0
        fill_rate = (n_filled / n_signals * 100) if n_signals > 0 else 0
        avg_pnl = (pnl / n_filled) if n_filled > 0 else 0

        if n_signals > 0:
            print(f"{sess:<10} {pair:<10} {n_signals:<9} {n_filled:<9} {fill_rate:<8.1f} {n_wins:<7} {n_losses:<7} {wr:<8.1f} {pf:<8.2f} {avg_pnl:<8.1f} {pnl:<10.0f}")

            totals[sess]['signals'] += n_signals
            totals[sess]['filled'] += n_filled
            totals[sess]['wins'] += n_wins
            totals[sess]['losses'] += n_losses
            totals[sess]['pnl'] += pnl
    print()

# Session totals
print(f"\n{'='*70}")
print(f"SESSION TOTALS (all pairs)")
print(f"{'='*70}")
print(f"{'Session':<10} {'Signals':<9} {'Filled':<9} {'Fill%':<8} {'WR%':<8} {'PF':<8} {'TotalP/L':<10}")
print('-' * 65)
for sess in all_sessions:
    t = totals[sess]
    n_filled = t['filled']
    n_wins = t['wins']
    n_losses = t['losses']
    pnl = t['pnl']
    pf = (sum(o.pnl_pips for o in completed_orders if o.session == sess and o.state.value == 'closed_tp') /
          abs(sum(o.pnl_pips for o in completed_orders if o.session == sess and o.state.value == 'closed_sl'))
          ) if abs(sum(o.pnl_pips for o in completed_orders if o.session == sess and o.state.value == 'closed_sl')) > 0 else float('inf')
    wr = (n_wins / n_filled * 100) if n_filled > 0 else 0
    fill_rate = (n_filled / t['signals'] * 100) if t['signals'] > 0 else 0
    print(f"{sess:<10} {t['signals']:<9} {n_filled:<9} {fill_rate:<8.1f} {wr:<8.1f} {pf:<8.2f} {pnl:<10.0f}")

# Pair totals per session (for identifying best session per pair)
print(f"\n{'='*70}")
print(f"BEST SESSION PER PAIR")
print(f"{'='*70}")
print(f"{'Pair':<10} {'Best Session':<15} {'WR%':<8} {'PF':<8} {'Fill%':<8} {'TotalP/L':<10}")
print('-' * 60)
for pair in PAIRS:
    best_sess = None
    best_pf = 0
    best_wr = 0
    for sess in all_sessions:
        filled = [o for o in completed_orders if o.session == sess and o.pair == pair]
        n_wins = sum(1 for o in filled if o.state.value == 'closed_tp')
        n_losses = sum(1 for o in filled if o.state.value == 'closed_sl')
        n_filled = len(filled)
        if n_filled < 20:
            continue
        wr = n_wins / n_filled * 100
        pf_ = (sum(o.pnl_pips for o in filled if o.state.value == 'closed_tp') /
               abs(sum(o.pnl_pips for o in filled if o.state.value == 'closed_sl'))
               ) if abs(sum(o.pnl_pips for o in filled if o.state.value == 'closed_sl')) > 0 else float('inf')
        if pf_ > best_pf:
            best_pf = pf_
            best_wr = wr
            best_sess = sess

    if best_sess:
        signals = [o for o in all_orders if o.session == best_sess and o.pair == pair]
        filled = [o for o in completed_orders if o.session == best_sess and o.pair == pair]
        fill_rate = len(filled) / len(signals) * 100 if signals else 0
        total_pnl = sum(o.pnl_pips for o in filled)
        print(f"{pair:<10} {best_sess:<15} {best_wr:<8.1f} {best_pf:<8.2f} {fill_rate:<8.1f} {total_pnl:<10.0f}")

# Also show ALL sessions per pair
print(f"\n{'='*70}")
print(f"ALL SESSIONS PER PAIR (detailed)")
print(f"{'='*70}")
for pair in PAIRS:
    print(f"\n--- {pair} ---")
    print(f"{'Session':<10} {'Signals':<9} {'Filled':<9} {'Fill%':<8} {'WR%':<8} {'PF':<8} {'TotalP/L':<10}")
    for sess in all_sessions:
        signals = [o for o in all_orders if o.session == sess and o.pair == pair]
        filled = [o for o in completed_orders if o.session == sess and o.pair == pair]
        if not signals:
            continue
        n_wins = sum(1 for o in filled if o.state.value == 'closed_tp')
        n_losses = sum(1 for o in filled if o.state.value == 'closed_sl')
        wr = n_wins / len(filled) * 100 if filled else 0
        pf_ = (sum(o.pnl_pips for o in filled if o.state.value == 'closed_tp') /
               abs(sum(o.pnl_pips for o in filled if o.state.value == 'closed_sl'))
               ) if filled and abs(sum(o.pnl_pips for o in filled if o.state.value == 'closed_sl')) > 0 else float('inf')
        fill_rate = len(filled) / len(signals) * 100 if signals else 0
        total_pnl = sum(o.pnl_pips for o in filled)
        print(f"{sess:<10} {len(signals):<9} {len(filled):<9} {fill_rate:<8.1f} {wr:<8.1f} {pf_:<8.2f} {total_pnl:<10.0f}")
