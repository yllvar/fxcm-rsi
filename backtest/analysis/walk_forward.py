"""
Walk-forward analysis without per-window grid search.
Tests Medium Upgrade stability across time windows.
"""
import sys, os, json, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backtest.engine.data_loader import load_pair_h1
from backtest.engine.signal_adapter import compute_indicators, evaluate_signal, compute_entry_price
from backtest.engine.order_simulator import OrderSimulator
from backtest.engine.portfolio import PortfolioManager
from backtest.engine.metrics import compute_metrics
from live_trading_production import PAIRS_CONFIG as PC

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       'results', 'walk_forward')
os.makedirs(OUT_DIR, exist_ok=True)

CONFIGS_TO_TEST = {
    'v6.17_current': {
        'EUR/JPY': (1.5, -1.0),
        'GBP/JPY': (1.5, -1.0),
        'AUD/JPY': (5.0, 3.0),
        'USD/JPY': (7.0, -1.0),
    },
    'medium_upgrade': {
        'EUR/JPY': (5.0, -3.0),
        'GBP/JPY': (5.0, -3.0),
        'AUD/JPY': (7.0, -3.0),
        'USD/JPY': (7.0, -3.0),
    },
    'buffer_fix': {
        'EUR/JPY': (1.5, -3.0),
        'GBP/JPY': (1.5, -3.0),
        'AUD/JPY': (5.0, -3.0),
        'USD/JPY': (7.0, -3.0),
    },
}

_enriched_cache = {}


def _get_enriched(pair):
    if pair in _enriched_cache:
        return _enriched_cache[pair]
    df = load_pair_h1(pair)
    enriched = compute_indicators(df, None)
    _enriched_cache[pair] = enriched
    return enriched


def _make_windows():
    import pandas as pd
    windows = []
    starts = [
        '2021-01-01', '2021-07-01', '2022-01-01', '2022-07-01',
        '2023-01-01', '2023-07-01', '2024-01-01', '2024-07-01',
    ]
    for s in starts:
        is_s = pd.Timestamp(s)
        is_e = is_s + pd.DateOffset(months=12)
        oos_s = is_e
        oos_e = oos_s + pd.DateOffset(months=6)
        if oos_e > pd.Timestamp('2026-01-01'):
            continue
        windows.append({
            'label': f"{is_s.strftime('%m/%y')}-{oos_e.strftime('%m/%y')}",
            'is_start': is_s, 'is_end': is_e,
            'oos_start': oos_s, 'oos_end': oos_e,
        })
    return windows


def _run_on_range(pair, enriched, start_dt, end_dt, max_pos=1):
    df = enriched[(enriched['datetime'] >= start_dt) &
                  (enriched['datetime'] < end_dt)].reset_index(drop=True)
    n = len(df)
    if n < 100:
        return {'error': 'too_few_bars'}, []

    sim = OrderSimulator(max_bars_pending=2)
    pf = PortfolioManager(max_open_positions=1, level_cooldown_bars=4)

    for bi in range(50, n):
        pf.on_new_bar()
        evts = sim.process_bar(bi, {pair: df.iloc[bi]})
        for o, _ in evts:
            pf.on_order_closed(o)

        sig = evaluate_signal(df, bi, pair)
        if sig is None:
            continue
        entry = compute_entry_price(sig, pair)
        ok, _ = pf.can_trade(pair, bi, sig['entry_level'], sig['pip_mult'])
        if not ok:
            continue
        o = sim.place_order(pair, sig['signal'], entry['entry_price'],
                            entry['tp'], entry['sl'], bi, entry, sig['pip_mult'])
        pf.on_order_placed(o, bi)

    completed = sim.get_completed_orders()
    return compute_metrics(completed), completed


def _apply_config(config, pair):
    conf, buf = config[pair]
    PC[pair]['breakout_conf_pips'] = conf
    PC[pair]['buffer_pips'] = buf


def run_walk_forward(verbose=True):
    pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
    windows = _make_windows()
    all_results = []

    for w in windows:
        if verbose:
            print(f"\n--- Window: IS {w['is_start'].date()}–{w['is_end'].date()} "
                  f"OOS {w['oos_start'].date()}–{w['oos_end'].date()} ---")

        window_results = {'window_label': w['label'], 'pairs': []}

        for pair in pairs:
            enriched = _get_enriched(pair)

            pair_row = {'pair': pair, 'configs': []}

            for cfg_name, cfg_params in CONFIGS_TO_TEST.items():
                _apply_config(cfg_params, pair)

                is_m, is_orders = _run_on_range(pair, enriched, w['is_start'], w['is_end'])
                oos_m, oos_orders = _run_on_range(pair, enriched, w['oos_start'], w['oos_end'])

                entry = {
                    'config': cfg_name,
                    'is_wr': is_m.get('win_rate_pct'),
                    'oos_wr': oos_m.get('win_rate_pct'),
                    'is_pf': is_m.get('profit_factor'),
                    'oos_pf': oos_m.get('profit_factor'),
                    'is_ev': is_m.get('expectancy_pips'),
                    'oos_ev': oos_m.get('expectancy_pips'),
                    'is_trades': is_m.get('n_trades', 0),
                    'oos_trades': oos_m.get('n_trades', 0),
                    'is_dd': is_m.get('max_dd_pct'),
                    'oos_dd': oos_m.get('max_dd_pct'),
                }
                pair_row['configs'].append(entry)

            window_results['pairs'].append(pair_row)

        all_results.append(window_results)

    _save_results(all_results)
    return all_results


def print_stability_report(all_results, verbose_detail=False):
    print(f"\n{'=' * 120}")
    print(f" WALK-FORWARD STABILITY REPORT")
    print(f"{'=' * 120}")

    configs = list(CONFIGS_TO_TEST.keys())
    for cfg_name in configs:
        print(f"\n>>> {cfg_name}")
        print(f"  {'Pair':<8} {'Win':>5} {':IS WR':>8} {'OOS WR':>8} {':IS PF':>8} {'OOS PF':>8} "
              f"{':IS EV':>8} {'OOS EV':>8} {':DD':>5} {':OOS DD':>5} {'Trades':>7}")
        print(f"  {'-'*8} {'-'*5} {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*8} {'-'*5} {'-'*5} {'-'*7}")

        pair_totals = {}
        for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
            pair_totals[pair] = {'is_wr': [], 'oos_wr': [], 'is_pf': [], 'oos_pf': [],
                                 'is_ev': [], 'oos_ev': [], 'is_t': 0, 'oos_t': 0, 'stable': 0, 'total': 0}

        stable_across = 0
        total_windows = 0

        for w_idx, w_result in enumerate(all_results):
            label = w_result['window_label']
            for pr in w_result['pairs']:
                pair = pr['pair']
                for c in pr['configs']:
                    if c['config'] != cfg_name:
                        continue
                    pair_totals[pair]['is_wr'].append(c['is_wr'] or 0)
                    pair_totals[pair]['oos_wr'].append(c['oos_wr'] or 0)
                    pair_totals[pair]['is_pf'].append(c['is_pf'] or 0)
                    pair_totals[pair]['oos_pf'].append(c['oos_pf'] or 0)
                    pair_totals[pair]['is_ev'].append(c['is_ev'] or 0)
                    pair_totals[pair]['oos_ev'].append(c['oos_ev'] or 0)
                    pair_totals[pair]['is_t'] += c['is_trades']
                    pair_totals[pair]['oos_t'] += c['oos_trades']

                    stable = (c['oos_wr'] or 0) >= (c['is_wr'] or 0) * 0.7 and (c['oos_wr'] or 0) > 50
                    if stable:
                        pair_totals[pair]['stable'] += 1
                    pair_totals[pair]['total'] += 1

                    if verbose_detail:
                        print(f"  {w_idx+1:<3} {pair:<8} {label:<5} "
                              f"{(c['is_wr'] or 0):>7.1f}% {(c['oos_wr'] or 0):>7.1f}% "
                              f"{(c['is_pf'] or 0):>7.2f}  {(c['oos_pf'] or 0):>7.2f}  "
                              f"{(c['is_ev'] or 0):>+7.2f} {(c['oos_ev'] or 0):>+7.2f} "
                              f"{(c['is_dd'] or 0):>4.1f}%  {(c['oos_dd'] or 0):>5.1f}%  "
                              f"{c['is_trades']+c['oos_trades']:>5}")

        # Print per-pair averages
        print(f"\n  {'='*80}")
        print(f"  {'Pair':<8}  {'Avg IS WR':>10} {'Avg OOS WR':>10} {'Avg IS PF':>10} "
              f"{'Avg OOS PF':>10} {'Avg IS EV':>10} {'Avg OOS EV':>10} {'Stable%':>8}")
        print(f"  {'-'*8}  {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*10} {'-'*8}")
        for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']:
            pt = pair_totals[pair]
            if not pt['is_wr']:
                continue
            avg_is_wr = sum(pt['is_wr']) / len(pt['is_wr'])
            avg_oos_wr = sum(pt['oos_wr']) / len(pt['oos_wr'])
            avg_is_pf = sum(pt['is_pf']) / len(pt['is_pf'])
            avg_oos_pf = sum(pt['oos_pf']) / len(pt['oos_pf'])
            avg_is_ev = sum(pt['is_ev']) / len(pt['is_ev'])
            avg_oos_ev = sum(pt['oos_ev']) / len(pt['oos_ev'])
            stbl = pt['stable'] / max(pt['total'], 1) * 100
            stable_across += pt['stable']
            total_windows += pt['total']
            print(f"  {pair:<8}  {avg_is_wr:>9.1f}%  {avg_oos_wr:>9.1f}%  "
                  f"{avg_is_pf:>9.2f}   {avg_oos_pf:>9.2f}   "
                  f"{avg_is_ev:>+9.2f}  {avg_oos_ev:>+9.2f}  {stbl:>7.0f}%")

        overall_stable = stable_across / max(total_windows, 1) * 100
        verdict = "✓ STABLE" if overall_stable >= 50 else "✗ UNSTABLE"
        print(f"\n  Overall stability: {stable_across}/{total_windows} windows ({overall_stable:.0f}%)")
        print(f"  Verdict: {verdict}")


def _save_results(results):
    flat = []
    for w in results:
        for pr in w['pairs']:
            for c in pr['configs']:
                flat.append({
                    'window': w['window_label'],
                    'pair': pr['pair'],
                    'config': c['config'],
                    'is_wr': c['is_wr'],
                    'oos_wr': c['oos_wr'],
                    'is_pf': c['is_pf'],
                    'oos_pf': c['oos_pf'],
                    'is_ev': c['is_ev'],
                    'oos_ev': c['oos_ev'],
                    'is_trades': c['is_trades'],
                    'oos_trades': c['oos_trades'],
                    'is_dd': c['is_dd'],
                    'oos_dd': c['oos_dd'],
                })
    with open(os.path.join(OUT_DIR, 'walk_forward_results.json'), 'w') as f:
        json.dump(flat, f, indent=2, default=str)
    print(f"\n  Saved: {OUT_DIR}/walk_forward_results.json")


if __name__ == '__main__':
    import warnings
    warnings.filterwarnings('ignore')

    print("WALK-FORWARD ANALYSIS")
    print("Configs: v6.17 Current, Medium Upgrade, Buffer Fix")
    print("Windows: 8 rolling (1yr IS / 6mo OOS)")
    print(f"{'=' * 120}")

    start_t = time.time()
    results = run_walk_forward(verbose=True)
    elapsed = time.time() - start_t

    print(f"\n{'=' * 120}")
    print(f" Completed in {elapsed:.0f}s ({elapsed/60:.1f}min)")
    print_stability_report(results)
