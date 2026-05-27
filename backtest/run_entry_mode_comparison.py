import sys, time, json, os
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backtest.engine.backtest_runner import run_backtest
from backtest.engine.metrics import print_metrics_table


class NpEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, (np.ndarray,)):
            return obj.tolist()
        return super().default(obj)


PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
MODES = ['current', 'midpoint', 'fib_382', 'fib_618']
START = '2021-01-01'
END = '2025-12-31'

results = {}
for mode in MODES:
    print(f'\n{"="*60}')
    print(f'RUNNING: entry_mode={mode}')
    print(f'{"="*60}')
    t0 = time.time()
    m, orders, _ = run_backtest(
        pairs=PAIRS,
        start_date=START,
        end_date=END,
        entry_mode=mode,
        verbose=False,
    )
    elapsed = time.time() - t0
    m['entry_mode'] = mode
    m['n_orders'] = len(orders)
    results[mode] = m
    print(f'Time: {elapsed/60:.1f} min')
    print_metrics_table(m)

print(f'\n{"="*60}')
print(f'COMPARISON SUMMARY')
print(f'{"="*60}')
print(f'{"Entry Mode":<15} {"Orders":<8} {"Fill%":<8} {"WR%":<8} {"PF":<8} {"TotalP/L":<12} {"AvgP/L":<8} {"MaxDD%":<8} {"Time":<8}')
print('-'*80)
for mode in MODES:
    m = results[mode]
    fill_rate = m.get('fill_rate', 0) * 100
    wr = m.get('win_rate', 0) * 100
    pf = m.get('profit_factor', 0)
    total = m.get('total_profit', 0)
    avg = m.get('avg_pnl', 0)
    dd = m.get('max_drawdown_pct', 0)
    n_orders = m.get('n_orders', 0)
    elapsed = m.get('elapsed_min', 0)
    print(f'{mode:<15} {n_orders:<8} {fill_rate:<8.1f} {wr:<8.1f} {pf:<8.2f} {total:<12.2f} {avg:<8.2f} {dd:<8.1f} {elapsed:<8.1f}')

with open('backtest/backtest_entry_mode_results.json', 'w') as f:
    json.dump(results, f, cls=NpEncoder)
print(f'\nResults saved to backtest/backtest_entry_mode_results.json')
