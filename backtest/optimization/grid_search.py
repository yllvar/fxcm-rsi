"""
Efficient grid search with persistent enriched data cache.
"""
import sys, os, json, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backtest.engine.data_loader import load_all_pairs, load_h4_for_pair
from backtest.engine.signal_adapter import compute_indicators, evaluate_signal, compute_entry_price
from backtest.engine.order_simulator import OrderSimulator
from backtest.engine.portfolio import PortfolioManager
from backtest.engine.metrics import compute_metrics, rank_configs
from live_trading_production import PAIRS_CONFIG

_enriched_cache = {}  # {(pair, start, end): enriched_df}


def _get_enriched(pair, start_date, end_date):
    key = (pair, start_date, end_date)
    if key in _enriched_cache:
        return _enriched_cache[key].copy()

    df_dict, _ = load_all_pairs([pair], start_date, end_date)
    h4 = load_h4_for_pair(pair)
    enriched = compute_indicators(df_dict[pair], h4)
    _enriched_cache[key] = enriched.copy()
    return enriched


def fast_backtest(pairs, start_date, end_date, max_open_positions=4,
                  max_bars_pending=2, level_cooldown_bars=4, verbose=False):
    enriched = {}
    for pair in pairs:
        enriched[pair] = _get_enriched(pair, start_date, end_date)

    n_bars = min(len(enriched[p]) for p in pairs) if pairs else 0
    if n_bars == 0:
        return {'error': 'no_data'}, [], []

    simulator = OrderSimulator(max_bars_pending=max_bars_pending)
    portfolio = PortfolioManager(max_open_positions=max_open_positions,
                                 level_cooldown_bars=level_cooldown_bars)

    for bar_idx in range(50, n_bars):
        portfolio.on_new_bar()
        bar_data = {}
        for pair in pairs:
            df = enriched[pair]
            if bar_idx < len(df):
                bar_data[pair] = df.iloc[bar_idx]

        events = simulator.process_bar(bar_idx, bar_data)
        for order, reason in events:
            portfolio.on_order_closed(order)

        for pair in pairs:
            df = enriched[pair]
            if bar_idx >= len(df):
                continue
            signal = evaluate_signal(df, bar_idx, pair)
            if signal is None:
                continue
            entry = compute_entry_price(signal, pair)
            allowed, reason = portfolio.can_trade(pair, bar_idx, signal['entry_level'], signal['pip_mult'])
            if not allowed:
                continue
            order = simulator.place_order(pair, signal['signal'], entry['entry_price'],
                                          entry['tp'], entry['sl'], bar_idx, entry, signal['pip_mult'])
            portfolio.on_order_placed(order, bar_idx)

    completed = simulator.get_completed_orders()
    metrics = compute_metrics(completed)
    return metrics, completed, simulator.orders


def sweep_pair_param(pair, param_name, param_values,
                     start_date='2023-01-01', end_date='2025-12-31',
                     verbose=True):
    # First call warms the cache
    if verbose:
        print(f"  Warming cache for {pair}...", end=' ', flush=True)
    _get_enriched(pair, start_date, end_date)
    if verbose:
        print("done")

    results = []
    for val in param_values:
        original = PAIRS_CONFIG.get(pair, {}).get(param_name)
        if pair in PAIRS_CONFIG:
            PAIRS_CONFIG[pair][param_name] = val

        start = time.time()
        metrics, orders, all_orders = fast_backtest(
            pairs=[pair], start_date=start_date, end_date=end_date,
            max_open_positions=1, verbose=False,
        )
        elapsed = time.time() - start

        if pair in PAIRS_CONFIG and original is not None:
            PAIRS_CONFIG[pair][param_name] = original

        results.append({
            'config_name': f"{pair} {param_name}={val}",
            'params': {'pair': pair, param_name: val},
            'metrics': metrics,
            'n_orders': len(all_orders),
            'elapsed_s': round(elapsed, 1),
        })
        if verbose:
            m = metrics
            print(f"  {param_name}={val:6.1f}  "
                  f"WR={m.get('win_rate_pct','?'):>5.1f}%  PF={m.get('profit_factor','?'):>5.2f}  "
                  f"EV={m.get('expectancy_pips','?'):>+6.2f}p  DD={m.get('max_dd_pct','?'):>5.1f}%  "
                  f"trades={m.get('n_trades','?'):>4}  ({elapsed:.1f}s)")

    return rank_configs(results)


def print_ranking(ranked, top_n=15):
    if not ranked:
        print("  No results")
        return
    print(f"\n{'=' * 60}")
    print(f" RANKING (composite: 40%WR + 30%PF + 20%Calmar + 10%Sharpe)")
    print(f"{'=' * 60}")
    print(f"  {'Rank':>4}  {'Name':<35}  {'Score':>6}  {'WR':>5}  {'PF':>5}  {'DD':>5}  {'EV':>7}  {'Trades':>5}")
    print(f"  {'-'*4}  {'-'*35}  {'-'*6}  {'-'*5}  {'-'*5}  {'-'*5}  {'-'*7}  {'-'*5}")
    for i, r in enumerate(ranked[:top_n]):
        m = r.get('metrics', {})
        print(f"  {i+1:>4}  {r['config_name']:<35}  {r.get('composite_score',0):>6.1f}  "
              f"{m.get('win_rate_pct',0):>5.1f}  {m.get('profit_factor',0):>5.2f}  "
              f"{m.get('max_dd_pct',0):>5.1f}  {m.get('expectancy_pips',0):>+7.2f}  "
              f"{m.get('n_trades',0):>5}")


def run_full_sweep(start_date='2023-01-01', end_date='2025-12-31'):
    import warnings
    warnings.filterwarnings('ignore')

    all_results = {}

    for pair in ['USD/JPY', 'EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
        print(f"\n{'=' * 50}")
        print(f" {pair}")
        print(f"{'=' * 50}")

        print(f"\n--- Breakout Conf ---")
        if pair in ('USD/JPY', 'AUD/JPY'):
            confs = [1.0, 2.0, 3.0, 5.0, 7.0, 10.0]
        elif pair == 'EUR/JPY':
            confs = [0.5, 1.0, 1.5, 2.0, 3.0, 5.0]
        else:
            confs = [0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 7.0]

        r = sweep_pair_param(pair, 'breakout_conf_pips', confs, start_date, end_date)
        print_ranking(r)
        all_results[f'{pair}_breakout_conf'] = r

        print(f"\n--- Buffer Offset ---")
        offsets = [-3.0, -2.0, -1.0, 0.0, 1.0, 3.0, 5.0]
        r = sweep_pair_param(pair, 'buffer_pips', offsets, start_date, end_date)
        print_ranking(r)
        all_results[f'{pair}_buffer'] = r

    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                           'results', 'backtest')
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'grid_search_full.json'), 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f"\nFull results saved to results/backtest/grid_search_full.json")


if __name__ == '__main__':
    run_full_sweep()
