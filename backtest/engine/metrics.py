"""
Performance metrics and risk analysis.
Computes Sharpe, Sortino, Calmar, profit factor, max drawdown, etc.
"""
import numpy as np
import pandas as pd
import math


def compute_metrics(completed_orders, initial_balance=40000.0, pip_to_usd_estimate=6.67):
    if not completed_orders:
        return {'error': 'no_trades'}

    orders = [o for o in completed_orders if o.exit_reason in ('tp', 'sl')]
    if not orders:
        return {'error': 'no_closed_trades'}

    pnl_pips_list = np.array([o.pnl_pips for o in orders])
    winners = pnl_pips_list > 0
    losers = pnl_pips_list < 0

    n_trades = len(orders)
    n_wins = int(winners.sum())
    n_losses = int(losers.sum())
    win_rate = n_wins / n_trades * 100 if n_trades > 0 else 0

    total_pnl_pips = pnl_pips_list.sum()
    avg_pnl_pips = float(pnl_pips_list.mean())
    std_pnl_pips = float(pnl_pips_list.std()) if n_trades > 1 else 0

    gross_profit = float(pnl_pips_list[winners].sum()) if n_wins > 0 else 0
    gross_loss = float(abs(pnl_pips_list[losers].sum())) if n_losses > 0 else 0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    avg_winner = float(pnl_pips_list[winners].mean()) if n_wins > 0 else 0
    avg_loser = float(pnl_pips_list[losers].mean()) if n_losses > 0 else 0

    expectancy = avg_pnl_pips
    expectancy_ratio = abs(avg_winner / avg_loser) if avg_loser != 0 else float('inf')

    # Consecutive wins/losses
    binary = (pnl_pips_list > 0).astype(int)
    max_consec_wins = 0
    max_consec_losses = 0
    current_streak = 0
    current_type = None
    for b in binary:
        if b == 1:
            if current_type == 'win':
                current_streak += 1
            else:
                current_streak = 1
                current_type = 'win'
            max_consec_wins = max(max_consec_wins, current_streak)
        else:
            if current_type == 'loss':
                current_streak += 1
            else:
                current_streak = 1
                current_type = 'loss'
            max_consec_losses = max(max_consec_losses, current_streak)

    # Build equity curve from bar-level P&L + MTM
    equity_curve = _build_equity_curve(completed_orders, initial_balance, pip_to_usd_estimate)

    max_dd_pct = 0
    max_dd_pips = 0
    if len(equity_curve) > 1:
        equity_vals = np.array([e['equity'] for e in equity_curve])
        peak = np.maximum.accumulate(equity_vals)
        dd_pct = (peak - equity_vals) / peak * 100
        max_dd_idx = np.argmax(dd_pct)
        max_dd_pct = float(dd_pct[max_dd_idx])
        max_dd_pips = float(peak[max_dd_idx] - equity_vals[max_dd_idx])

    bars_per_year = 4000

    # Sharpe (annualized)
    if std_pnl_pips > 0:
        sharpe = (avg_pnl_pips / std_pnl_pips) * math.sqrt(bars_per_year)
    else:
        sharpe = 0

    # Sortino (downside deviation only)
    downside = pnl_pips_list[pnl_pips_list < 0]
    if len(downside) > 1:
        downside_std = float(downside.std())
        sortino = (avg_pnl_pips / downside_std) * math.sqrt(bars_per_year) if downside_std > 0 else 0
    else:
        sortino = 0

    # Calmar
    annual_return = total_pnl_pips * (bars_per_year / len(equity_curve)) if len(equity_curve) > 0 else 0
    calmar = annual_return / max_dd_pips if max_dd_pips > 0 else 0

    # Time analysis
    bars_held = np.array([o.bars_held for o in orders if o.bars_held is not None])
    avg_bars_held = float(bars_held.mean()) if len(bars_held) > 0 else 0
    bars_to_fill = np.array([o.bars_to_fill for o in orders if o.bars_to_fill is not None])
    avg_bars_to_fill = float(bars_to_fill.mean()) if len(bars_to_fill) > 0 else 0

    return {
        'n_trades': n_trades,
        'n_wins': n_wins,
        'n_losses': n_losses,
        'win_rate_pct': round(win_rate, 2),
        'total_pnl_pips': round(total_pnl_pips, 2),
        'avg_pnl_pips': round(avg_pnl_pips, 4),
        'std_pnl_pips': round(std_pnl_pips, 4),
        'gross_profit_pips': round(gross_profit, 2),
        'gross_loss_pips': round(gross_loss, 2),
        'profit_factor': round(profit_factor, 4),
        'expectancy_pips': round(expectancy, 4),
        'expectancy_ratio': round(expectancy_ratio, 4),
        'avg_winner_pips': round(avg_winner, 4),
        'avg_loser_pips': round(avg_loser, 4),
        'max_consec_wins': max_consec_wins,
        'max_consec_losses': max_consec_losses,
        'max_dd_pct': round(max_dd_pct, 2),
        'max_dd_pips': round(max_dd_pips, 2),
        'sharpe_ratio': round(sharpe, 4),
        'sortino_ratio': round(sortino, 4),
        'calmar_ratio': round(calmar, 4),
        'avg_bars_held': round(avg_bars_held, 2),
        'avg_bars_to_fill': round(avg_bars_to_fill, 2),
        'total_orders_placed': len(completed_orders),
        'filled_pct': round(n_trades / len(completed_orders) * 100, 1) if completed_orders else 0,
    }


def _build_equity_curve(completed_orders, initial_balance, pip_to_usd):
    bars = {}
    for o in completed_orders:
        if o.fill_idx is not None:
            bars[o.fill_idx] = bars.get(o.fill_idx, 0)
        if o.close_idx is not None:
            pnl_usd = o.pnl_pips * pip_to_usd
            bars[o.close_idx] = bars.get(o.close_idx, 0) + pnl_usd

    if not bars:
        return [{'bar': 0, 'equity': initial_balance}]

    sorted_bars = sorted(bars.items())
    equity = initial_balance
    curve = []
    for bar_idx, pnl in sorted_bars:
        equity += pnl
        curve.append({'bar': bar_idx, 'equity': round(equity, 2), 'pnl': round(pnl, 2)})

    return curve


def print_metrics_table(metrics, title="Backtest Results"):
    if not metrics or 'error' in metrics:
        print(f"{title}: {metrics.get('error', 'unknown error')}")
        return

    print(f"\n{'=' * 60}")
    print(f" {title}")
    print(f"{'=' * 60}")
    print(f"  Trades:          {metrics['n_trades']:5d}  ({metrics['n_wins']}W / {metrics['n_losses']}L)")
    print(f"  Win Rate:        {metrics['win_rate_pct']:>6.1f}%")
    print(f"  Profit Factor:   {metrics['profit_factor']:>8.2f}")
    print(f"  Expectancy:      {metrics['expectancy_pips']:>+8.2f} pips")
    print(f"  Avg Winner:      {metrics['avg_winner_pips']:>+8.2f} pips")
    print(f"  Avg Loser:       {metrics['avg_loser_pips']:>+8.2f} pips")
    print(f"  Total P&L:       {metrics['total_pnl_pips']:>+8.2f} pips")
    print(f"  Max DD:          {metrics['max_dd_pct']:>7.2f}%  ({metrics['max_dd_pips']:>7.2f} pips)")
    print(f"  Sharpe:          {metrics['sharpe_ratio']:>8.4f}")
    print(f"  Sortino:         {metrics['sortino_ratio']:>8.4f}")
    print(f"  Calmar:          {metrics['calmar_ratio']:>8.4f}")
    print(f"  Max Cons Win:    {metrics['max_consec_wins']:5d}")
    print(f"  Max Cons Loss:   {metrics['max_consec_losses']:5d}")
    print(f"  Avg Bars Held:   {metrics['avg_bars_held']:>8.2f}")
    print(f"  Avg Bars Fill:   {metrics['avg_bars_to_fill']:>8.2f}")
    print(f"  Filled / Total:  {metrics['filled_pct']:>6.1f}%  ({metrics['n_trades']}/{metrics['total_orders_placed']})")
    print(f"{'=' * 60}")


def rank_configs(config_results):
    """
    Rank parameter configs by composite score.
    Target: profitable entry accuracy.
    Score weights:
      40% Win Rate
      30% Profit Factor
      20% Calmar Ratio
      10% Sharpe Ratio
    """
    if not config_results:
        return []

    scored = []
    for r in config_results:
        m = r.get('metrics', {})
        if 'error' in m:
            continue
        wr = m.get('win_rate_pct', 0)
        pf = m.get('profit_factor', 0)
        calmar = m.get('calmar_ratio', 0)
        sharpe = m.get('sharpe_ratio', 0)

        # Normalize to 0-100 scale
        wr_score = min(wr, 100)
        pf_score = min(pf * 10, 100)
        calmar_score = min(calmar * 5, 100)
        sharpe_score = min(sharpe * 5, 100)

        composite = (wr_score * 0.40 + pf_score * 0.30 +
                     calmar_score * 0.20 + sharpe_score * 0.10)
        r['composite_score'] = round(composite, 2)
        scored.append(r)

    scored.sort(key=lambda x: -x['composite_score'])
    return scored
