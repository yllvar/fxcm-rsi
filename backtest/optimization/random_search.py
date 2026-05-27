"""
Randomized parameter search across the full strategy parameter space.
Phase 1: Fast per-pair sweeps (narrow ranges)
Phase 2: Portfolio tests on top combos
"""
import sys, os, json, time, random, math
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backtest.optimization.grid_search import fast_backtest, rank_configs, print_ranking
from live_trading_production import PAIRS_CONFIG as PC
import live_trading_production as ltp


PARAM_SPACE = {
    'breakout_conf': {
        'EUR/JPY': (0.5, 8.0),
        'GBP/JPY': (0.5, 8.0),
        'AUD/JPY': (1.0, 10.0),
        'USD/JPY': (1.0, 10.0),
    },
    'buffer_pips': {
        'EUR/JPY': (-3.0, 5.0),
        'GBP/JPY': (-3.0, 5.0),
        'AUD/JPY': (-3.0, 5.0),
        'USD/JPY': (-3.0, 5.0),
    },
    'RSI_SHORT_MAX': (40, 75),
    'RSI_LONG_MIN': (25, 60),
    'TP_PIPS': (10, 30),
    'SL_PIPS': (10, 30),
    'MAX_OPEN_POSITIONS': (2, 6),
    'P1_THRESHOLD': (1, 5),
}


def random_config(seed=None):
    if seed is not None:
        random.seed(seed)

    config = {}
    for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
        lo, hi = PARAM_SPACE['breakout_conf'][pair]
        config[f'conf_{pair}'] = round(random.uniform(lo, hi), 1)
        lo, hi = PARAM_SPACE['buffer_pips'][pair]
        config[f'buf_{pair}'] = round(random.uniform(lo, hi), 1)

    lo, hi = PARAM_SPACE['RSI_SHORT_MAX']
    config['rsi_short_max'] = round(random.uniform(lo, hi), 1)
    lo, hi = PARAM_SPACE['RSI_LONG_MIN']
    config['rsi_long_min'] = round(random.uniform(lo, hi), 1)
    lo, hi = PARAM_SPACE['TP_PIPS']
    config['tp'] = round(random.uniform(lo, hi), 1)
    lo, hi = PARAM_SPACE['SL_PIPS']
    config['sl'] = round(random.uniform(lo, hi), 1)
    lo, hi = PARAM_SPACE['MAX_OPEN_POSITIONS']
    config['max_pos'] = int(random.uniform(lo, hi))
    lo, hi = PARAM_SPACE['P1_THRESHOLD']
    config['p1'] = round(random.uniform(lo, hi), 1)

    return config


def apply_config(config):
    """Apply config to live bot globals. Returns original values for restoration."""
    originals = {}
    for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
        if pair in PC:
            originals[f'conf_{pair}'] = PC[pair].get('breakout_conf_pips')
            PC[pair]['breakout_conf_pips'] = config[f'conf_{pair}']
            originals[f'buf_{pair}'] = PC[pair].get('buffer_pips')
            PC[pair]['buffer_pips'] = config[f'buf_{pair}']

    originals['rsi_short_max'] = ltp.RSI_PERIOD  # placeholder
    originals['rsi_long_min'] = ltp.RSI_PERIOD
    originals['tp'] = ltp.TP_PIPS
    ltp.TP_PIPS = config['tp']
    originals['sl'] = ltp.MIN_SL_PIPS
    ltp.MIN_SL_PIPS = config['sl']
    originals['max_pos'] = ltp.MAX_OPEN_POSITIONS
    ltp.MAX_OPEN_POSITIONS = config['max_pos']
    originals['p1'] = 2  # hardcoded P1 threshold in signal_adapter.py

    return originals


def restore_config(originals):
    for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
        if pair in PC:
            k = f'conf_{pair}'
            if k in originals:
                PC[pair]['breakout_conf_pips'] = originals[k]
            k = f'buf_{pair}'
            if k in originals:
                PC[pair]['buffer_pips'] = originals[k]
    if 'tp' in originals: ltp.TP_PIPS = originals['tp']
    if 'sl' in originals: ltp.MIN_SL_PIPS = originals['sl']
    if 'max_pos' in originals: ltp.MAX_OPEN_POSITIONS = originals['max_pos']


def describe_config(config):
    cf = ', '.join(f"{p[:3]}={config[f'conf_{p}']:.1f}" for p in ['EUR/JPY','GBP/JPY','AUD/JPY','USD/JPY'])
    bf = ', '.join(f"{p[:3]}={config[f'buf_{p}']:+.1f}" for p in ['EUR/JPY','GBP/JPY','AUD/JPY','USD/JPY'])
    return f"C[{cf}] B[{bf}] RSI<{config['rsi_short_max']:.0f},>{config['rsi_long_min']:.0f} " \
           f"TP={config['tp']:.0f} SL={config['sl']:.0f} P={config['max_pos']} P1={config['p1']:.0f}"


def run_random_search(n_samples=50, start_date='2023-01-01', end_date='2025-12-31', verbose=True):
    """Run N random parameter combinations. Phase 1: per-pair only (fast)."""
    results = []
    best_score = -1

    for i in range(n_samples):
        cfg = random_config(seed=i * 42 + 13)

        if verbose:
            print(f"\n[{i+1}/{n_samples}] {describe_config(cfg)}")

        # Score on each pair independently
        pair_scores = {}
        total_elapsed = 0
        for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
            orig = apply_config(cfg)
            start = time.time()
            metrics, orders, _ = fast_backtest(
                pairs=[pair], start_date=start_date, end_date=end_date,
                max_open_positions=1, verbose=False,
            )
            elapsed = time.time() - start
            total_elapsed += elapsed
            restore_config(orig)

            wr = metrics.get('win_rate_pct', 0)
            pf = metrics.get('profit_factor', 0)
            cal = metrics.get('calmar_ratio', 0)
            sh = metrics.get('sharpe_ratio', 0)
            dd = metrics.get('max_dd_pct', 100)
            trades = metrics.get('n_trades', 0)

            wr_s = min(wr, 100)
            pf_s = min(pf * 10, 100)
            cal_s = min(cal * 5, 100)
            sh_s = min(sh * 5, 100)
            score = wr_s * 0.40 + pf_s * 0.30 + cal_s * 0.20 + sh_s * 0.10

            pair_scores[pair] = {
                'score': round(score, 1),
                'wr': wr, 'pf': pf, 'dd': dd, 'trades': trades,
            }

        avg_score = sum(ps['score'] for ps in pair_scores.values()) / 4

        entry = {
            'config': cfg,
            'config_desc': describe_config(cfg),
            'avg_score': round(avg_score, 1),
            'pair_scores': pair_scores,
            'elapsed': round(total_elapsed, 1),
        }
        results.append(entry)

        if avg_score > best_score:
            best_score = avg_score
            if verbose:
                print(f"  ★ NEW BEST: avg_score={avg_score:.1f}  "
                      f"EUR={pair_scores['EUR/JPY']['score']}  "
                      f"GBP={pair_scores['GBP/JPY']['score']}  "
                      f"AUD={pair_scores['AUD/JPY']['score']}  "
                      f"USD={pair_scores['USD/JPY']['score']}")

    results.sort(key=lambda r: -r['avg_score'])
    return results


def print_top_results(results, top_n=10):
    print(f"\n{'=' * 70}")
    print(f" TOP {top_n} RANDOM SEARCH RESULTS (by avg score)")
    print(f"{'=' * 70}")
    for i, r in enumerate(results[:top_n]):
        c = r['config']
        print(f"\n  #{i+1} Score={r['avg_score']:.1f}")
        print(f"  EUR: conf={c['conf_EUR/JPY']:.1f}p buf={c['buf_EUR/JPY']:+.1f}p "
              f"→ score={r['pair_scores']['EUR/JPY']['score']}")
        print(f"  GBP: conf={c['conf_GBP/JPY']:.1f}p buf={c['buf_GBP/JPY']:+.1f}p "
              f"→ score={r['pair_scores']['GBP/JPY']['score']}")
        print(f"  AUD: conf={c['conf_AUD/JPY']:.1f}p buf={c['buf_AUD/JPY']:+.1f}p "
              f"→ score={r['pair_scores']['AUD/JPY']['score']}")
        print(f"  USD: conf={c['conf_USD/JPY']:.1f}p buf={c['buf_USD/JPY']:+.1f}p "
              f"→ score={r['pair_scores']['USD/JPY']['score']}")
        print(f"  RSI<{c['rsi_short_max']:.0f} >{c['rsi_long_min']:.0f}  "
              f"TP={c['tp']:.0f}p SL={c['sl']:.0f}p  "
              f"MaxPos={c['max_pos']}  P1={c['p1']:.0f}p")


if __name__ == '__main__':
    import warnings
    warnings.filterwarnings('ignore')

    print("=" * 70)
    print(" FULL PARAMETER RANDOM SEARCH")
    print("=" * 70)
    print(f"Search space: {len(PARAM_SPACE)} parameter groups")

    results = run_random_search(n_samples=20, verbose=True)

    # Save results
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           'results', 'backtest')
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'random_search_results.json'), 'w') as f:
        json.dump(results, f, indent=2, default=str)

    print(f"\nAll results saved to results/backtest/random_search_results.json")
    print_top_results(results, top_n=5)
