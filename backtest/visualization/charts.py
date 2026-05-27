"""
Equity curve and drawdown visualization.
Generates comparison charts across multiple portfolio configurations.
"""
import os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

CHART_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                         'results', 'charts')
os.makedirs(CHART_DIR, exist_ok=True)


def _color_for(metric_name):
    colors = {
        'win_rate_pct': '#2ecc71',
        'profit_factor': '#3498db',
        'max_dd_pct': '#e74c3c',
        'expectancy_pips': '#9b59b6',
        'n_trades': '#f39c12',
        'sharpe_ratio': '#1abc9c',
        'calmar_ratio': '#e67e22',
    }
    return colors.get(metric_name, '#95a5a6')


def _build_equity_curve(orders, initial_balance=40000, pip_to_usd=6.67):
    if not orders:
        return np.array([initial_balance]), np.array([0])

    events = {}
    for o in orders:
        if o.fill_idx is not None:
            events[o.fill_idx] = events.get(o.fill_idx, 0)
        if o.close_idx is not None and o.exit_reason in ('tp', 'sl'):
            pnl_usd = o.pnl_pips * pip_to_usd
            events[o.close_idx] = events.get(o.close_idx, 0) + pnl_usd

    if not events:
        return np.array([initial_balance]), np.array([0])

    max_bar = max(events.keys())
    cumulative = np.full(max_bar + 1, initial_balance, dtype=float)
    for bar_idx in sorted(events.keys()):
        cumulative[bar_idx:] += events[bar_idx]

    return cumulative, np.arange(len(cumulative))


def plot_equity_curve(orders, title="Equity Curve", filename="equity_curve.png",
                      initial_balance=40000, pip_to_usd=6.67):
    equity, bars = _build_equity_curve(orders, initial_balance, pip_to_usd)
    if len(equity) < 2:
        print(f"  [SKIP] {title}: too few bars ({len(equity)})")
        return

    peak = np.maximum.accumulate(equity)
    dd = (peak - equity) / peak * 100
    max_dd_idx = np.argmax(dd)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3, 1]})

    ax1.plot(bars, equity, color='#2ecc71', linewidth=0.8, label='Equity')
    ax1.fill_between(bars, initial_balance, equity, where=equity >= initial_balance,
                     color='#2ecc71', alpha=0.1)
    ax1.fill_between(bars, initial_balance, equity, where=equity < initial_balance,
                     color='#e74c3c', alpha=0.1)
    ax1.axhline(y=initial_balance, color='#95a5a6', linestyle='--', linewidth=0.5)
    ax1.set_ylabel('Equity ($)')
    ax1.set_title(title, fontsize=12, fontweight='bold')
    ax1.legend(loc='upper left')
    ax1.grid(True, alpha=0.3)

    ax2.fill_between(bars, 0, dd, color='#e74c3c', alpha=0.5, label='Drawdown')
    ax2.set_ylabel('Drawdown (%)')
    ax2.set_xlabel('Bar Index')
    ax2.legend(loc='lower left')
    ax2.grid(True, alpha=0.3)

    if max_dd_idx > 0:
        ax2.annotate(f'Max DD: {dd[max_dd_idx]:.1f}%',
                     xy=(max_dd_idx, dd[max_dd_idx]),
                     xytext=(max_dd_idx, dd[max_dd_idx] + 5),
                     arrowprops=dict(arrowstyle='->', color='red'),
                     fontsize=9, color='red')

    plt.tight_layout()
    filepath = os.path.join(CHART_DIR, filename)
    plt.savefig(filepath, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {filepath}")
    return filepath


def plot_comparison_bar(comparison_results, metric='win_rate_pct',
                        title=None, filename='comparison.png'):
    names = [r['name'] for r in comparison_results]
    values = [r['metrics'].get(metric, 0) for r in comparison_results]
    if not names:
        return

    if title is None:
        title = f'Comparison: {metric}'

    fig, ax = plt.subplots(figsize=(12, max(5, len(names) * 0.4)))
    colors = ['#2ecc71' if v >= 0 else '#e74c3c' for v in values]
    bars = ax.barh(names, values, color=colors, alpha=0.8)

    for bar, val in zip(bars, values):
        label = f'{val:.1f}'
        ax.text(bar.get_width() + max(values) * 0.02 if val >= 0 else bar.get_width() - max(values) * 0.02,
                bar.get_y() + bar.get_height() / 2, label,
                va='center', fontsize=8)

    ax.set_xlabel(metric)
    ax.set_title(title, fontsize=12, fontweight='bold')
    ax.grid(True, alpha=0.3, axis='x')
    plt.tight_layout()

    filepath = os.path.join(CHART_DIR, filename)
    plt.savefig(filepath, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {filepath}")
    return filepath


def plot_multi_equity(config_results, title="Portfolio Comparison",
                      filename="multi_equity.png", initial_balance=40000,
                      pip_to_usd=6.67):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8),
                                    gridspec_kw={'height_ratios': [3, 1]})
    colors = ['#2ecc71', '#3498db', '#e74c3c', '#9b59b6', '#f39c12', '#1abc9c', '#e67e22']

    for i, result in enumerate(config_results):
        orders = result.get('orders', [])
        if not orders:
            continue
        equity, bars = _build_equity_curve(orders, initial_balance, pip_to_usd)
        if len(equity) < 2:
            continue
        color = colors[i % len(colors)]
        label = f"{result['name']} (${equity[-1]:.0f})"
        ax1.plot(bars, equity, color=color, linewidth=0.6, label=label, alpha=0.8)

        peak = np.maximum.accumulate(equity)
        dd = (peak - equity) / peak * 100
        ax2.plot(bars, dd, color=color, linewidth=0.6, alpha=0.8)

    ax1.axhline(y=initial_balance, color='#95a5a6', linestyle='--', linewidth=0.5)
    ax1.set_ylabel('Equity ($)')
    ax1.set_title(title, fontsize=12, fontweight='bold')
    ax1.legend(loc='upper left', fontsize=8)
    ax1.grid(True, alpha=0.3)

    ax2.set_ylabel('Drawdown (%)')
    ax2.set_xlabel('Bar Index')
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    filepath = os.path.join(CHART_DIR, filename)
    plt.savefig(filepath, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {filepath}")
    return filepath


def plot_parameter_surface(conf_values, offset_values, wr_matrix,
                           pair="", filename="param_surface.png"):
    fig, ax = plt.subplots(figsize=(10, 7))
    X, Y = np.meshgrid(conf_values, offset_values)
    Z = np.array(wr_matrix).reshape(len(offset_values), len(conf_values))

    im = ax.pcolormesh(X, Y, Z, cmap='RdYlGn', shading='auto', vmin=50, vmax=90)
    for i in range(len(offset_values)):
        for j in range(len(conf_values)):
            ax.text(conf_values[j], offset_values[i],
                    f'{Z[i,j]:.0f}%', ha='center', va='center',
                    fontsize=7, color='black', fontweight='bold')

    ax.set_xlabel('Breakout Conf (pips)')
    ax.set_ylabel('Buffer Offset (pips)')
    ax.set_title(f'{pair} — WR by Parameters', fontsize=12, fontweight='bold')
    fig.colorbar(im, ax=ax, label='Win Rate (%)')

    plt.tight_layout()
    filepath = os.path.join(CHART_DIR, filename)
    plt.savefig(filepath, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {filepath}")
    return filepath


def plot_metrics_radar(config_results, filename="metrics_radar.png"):
    from math import pi
    metrics_to_show = ['win_rate_pct', 'profit_factor', 'calmar_ratio', 'sharpe_ratio', 'expectancy_pips']

    names = [r['name'] for r in config_results]
    data = {}
    for m in metrics_to_show:
        vals = [r['metrics'].get(m, 0) for r in config_results]
        max_val = max(abs(v) for v in vals) if vals else 1
        data[m] = [v / max_val * 100 if max_val > 0 else 0 for v in vals]

    n_metrics = len(metrics_to_show)
    angles = [n / n_metrics * 2 * pi for n in range(n_metrics)]
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(8, 8), subplot_kw=dict(polar=True))
    colors = ['#2ecc71', '#3498db', '#e74c3c', '#9b59b6', '#f39c12', '#1abc9c']

    for i, name in enumerate(names):
        values = [data[m][i] for m in metrics_to_show]
        values += values[:1]
        ax.plot(angles, values, color=colors[i % len(colors)],
                linewidth=1.5, label=name)
        ax.fill(angles, values, color=colors[i % len(colors)], alpha=0.05)

    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(metrics_to_show, fontsize=9)
    ax.set_title('Portfolio Comparison — Normalized Metrics', fontsize=12, fontweight='bold')
    ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1), fontsize=8)

    filepath = os.path.join(CHART_DIR, filename)
    plt.savefig(filepath, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {filepath}")
    return filepath
