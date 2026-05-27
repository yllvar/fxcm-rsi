"""
Portfolio-level validation across multiple parameter configurations.
Runs each config on the full 4-pair portfolio and compares results.
"""
import sys, os, json, time, copy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backtest.engine.backtest_runner import run_backtest
from backtest.engine.metrics import print_metrics_table
from backtest.visualization.charts import (
    plot_multi_equity, plot_comparison_bar, plot_metrics_radar
)
from live_trading_production import PAIRS_CONFIG as PC
import live_trading_production as ltp

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       'results', 'backtest')
os.makedirs(OUT_DIR, exist_ok=True)

PORTFOLIO_CONFIGS = {
    'v6.17_current': {
        'name': 'v6.17 Current',
        'pairs_conf': {
            'EUR/JPY': {'breakout_conf_pips': 1.5, 'buffer_pips': -1.0},
            'GBP/JPY': {'breakout_conf_pips': 1.5, 'buffer_pips': -1.0},
            'AUD/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': 3.0},
            'USD/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -1.0},
        },
        'max_open_positions': 4,
    },
    'buffer_fix': {
        'name': 'Buffer Fix Only',
        'pairs_conf': {
            'EUR/JPY': {'breakout_conf_pips': 1.5, 'buffer_pips': -3.0},
            'GBP/JPY': {'breakout_conf_pips': 1.5, 'buffer_pips': -3.0},
            'AUD/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': -3.0},
            'USD/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -3.0},
        },
        'max_open_positions': 4,
    },
    'conservative_upgrade': {
        'name': 'Conservative Upgrade',
        'pairs_conf': {
            'EUR/JPY': {'breakout_conf_pips': 3.0, 'buffer_pips': -3.0},
            'GBP/JPY': {'breakout_conf_pips': 3.0, 'buffer_pips': -3.0},
            'AUD/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': -3.0},
            'USD/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -3.0},
        },
        'max_open_positions': 4,
    },
    'medium_upgrade': {
        'name': 'Medium Upgrade',
        'pairs_conf': {
            'EUR/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': -3.0},
            'GBP/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': -3.0},
            'AUD/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -3.0},
            'USD/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -3.0},
        },
        'max_open_positions': 4,
    },
    'aggressive_upgrade': {
        'name': 'Aggressive Upgrade',
        'pairs_conf': {
            'EUR/JPY': {'breakout_conf_pips': 5.0, 'buffer_pips': -3.0},
            'GBP/JPY': {'breakout_conf_pips': 7.0, 'buffer_pips': -3.0},
            'AUD/JPY': {'breakout_conf_pips': 10.0, 'buffer_pips': -3.0},
            'USD/JPY': {'breakout_conf_pips': 10.0, 'buffer_pips': -3.0},
        },
        'max_open_positions': 4,
    },
}


def _apply_config(config):
    """Apply portfolio config to PAIRS_CONFIG and global settings."""
    for pair, params in config['pairs_conf'].items():
        if pair in PC:
            PC[pair]['breakout_conf_pips'] = params.get('breakout_conf_pips', PC[pair].get('breakout_conf_pips', 1.5))
            PC[pair]['buffer_pips'] = params.get('buffer_pips', PC[pair].get('buffer_pips', -1.0))


def run_portfolio_comparison(configs=None, start_date='2021-01-01', end_date='2025-12-31',
                             verbose=True):
    """Run all portfolio configs and return comparison results."""
    if configs is None:
        configs = PORTFOLIO_CONFIGS

    results = []
    for key, cfg in configs.items():
        if verbose:
            print(f"\n{'=' * 60}")
            print(f" Running: {cfg['name']}")
            print(f"{'=' * 60}")
            for pair, params in cfg['pairs_conf'].items():
                print(f"  {pair}: conf={params['breakout_conf_pips']}p, buf={params['buffer_pips']:+.1f}p")

        _apply_config(cfg)

        start_t = time.time()
        metrics, orders, all_orders = run_backtest(
            pairs=list(cfg['pairs_conf'].keys()),
            start_date=start_date,
            end_date=end_date,
            max_open_positions=cfg.get('max_open_positions', 4),
            verbose=False,
        )
        elapsed = time.time() - start_t

        entry = {
            'key': key,
            'name': cfg['name'],
            'config': cfg,
            'metrics': metrics,
            'n_orders': len(all_orders),
            'n_filled': len(orders),
            'orders': all_orders,  # For equity curve
            'elapsed_s': round(elapsed, 1),
        }
        results.append(entry)

        if verbose:
            print(f"\n  Results ({elapsed:.0f}s):")
            if 'error' in metrics:
                print(f"  ERROR: {metrics['error']}")
            else:
                print(f"  WR={metrics['win_rate_pct']}%  PF={metrics['profit_factor']}  "
                      f"EV={metrics['expectancy_pips']:+.2f}p  DD={metrics['max_dd_pct']}%  "
                      f"Trades={metrics['n_trades']}  P&L={metrics['total_pnl_pips']:+.0f}p")

    return results


def print_comparison_table(results):
    print(f"\n{'=' * 90}")
    print(f" PORTFOLIO COMPARISON (sorted by composite score)")
    print(f"{'=' * 90}")
    print(f"  {'Name':<25}  {'WR':>5}  {'PF':>6}  {'EV':>7}  {'DD%':>5}  {'P&L':>8}  "
          f"{'Trades':>6}  {'Sharpe':>7}  {'Calmar':>7}  {'ConsW':>5}  {'ConsL':>5}")
    print(f"  {'-'*25}  {'-'*5}  {'-'*6}  {'-'*7}  {'-'*5}  {'-'*8}  {'-'*6}  {'-'*7}  {'-'*7}  {'-'*5}  {'-'*5}")

    scored = []
    for r in results:
        m = r['metrics']
        if 'error' in m:
            continue
        wr_s = min(m.get('win_rate_pct', 0), 100)
        pf_s = min(m.get('profit_factor', 0) * 10, 100)
        cl_s = min(m.get('calmar_ratio', 0) * 5, 100)
        sh_s = min(m.get('sharpe_ratio', 0) * 5, 100)
        score = wr_s * 0.40 + pf_s * 0.30 + cl_s * 0.20 + sh_s * 0.10
        r['composite_score'] = round(score, 1)
        scored.append(r)

    scored.sort(key=lambda x: -x.get('composite_score', 0))

    for i, r in enumerate(scored):
        m = r['metrics']
        print(f"  {i+1:2d}. {r['name']:<23}  "
              f"{m.get('win_rate_pct',0):>5.1f}  {m.get('profit_factor',0):>6.2f}  "
              f"{m.get('expectancy_pips',0):>+7.2f}  {m.get('max_dd_pct',0):>5.1f}  "
              f"{m.get('total_pnl_pips',0):>+8.0f}  {m.get('n_trades',0):>6}  "
              f"{m.get('sharpe_ratio',0):>7.2f}  {m.get('calmar_ratio',0):>7.2f}  "
              f"{m.get('max_consec_wins',0):>5}  {m.get('max_consec_losses',0):>5}")


def generate_charts(results, title_suffix="5-Year"):
    plot_multi_equity(
        results,
        title=f"Portfolio Equity Curves — {title_suffix}",
        filename=f"portfolio_equity_{title_suffix.lower().replace(' ','_')}.png",
    )

    for metric in ['win_rate_pct', 'profit_factor', 'max_dd_pct',
                   'expectancy_pips', 'n_trades', 'sharpe_ratio', 'calmar_ratio']:
        plot_comparison_bar(
            results, metric=metric,
            title=f'{metric} — {title_suffix}',
            filename=f'comparison_{metric}_{title_suffix.lower().replace(" ","_")}.png',
        )

    plot_metrics_radar(
        results,
        filename=f'radar_{title_suffix.lower().replace(" ","_")}.png',
    )


def save_results(results, filename='portfolio_comparison.json'):
    serializable = []
    for r in results:
        entry = {k: v for k, v in r.items() if k != 'orders'}
        entry['metrics'] = {k: v for k, v in r['metrics'].items() if k != 'equity_curve'}
        serializable.append(entry)
    filepath = os.path.join(OUT_DIR, filename)
    with open(filepath, 'w') as f:
        json.dump(serializable, f, indent=2, default=str)
    print(f"  Saved: {filepath}")


if __name__ == '__main__':
    import warnings
    warnings.filterwarnings('ignore')

    results = run_portfolio_comparison()
    print_comparison_table(results)
    print(f"\nGenerating charts...")
    generate_charts(results)
    save_results(results)
    print(f"\nDone. All charts in results/charts/")
