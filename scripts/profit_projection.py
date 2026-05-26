#!/usr/bin/env python3
"""
Profit Projection — Monte Carlo Simulation (Refined)
Starting capital: $100 with proportional lot sizing for capital security.

Matches user's model structure:
  - 4 trades per day
  - 20 pip TP/SL
  - $1 per pip per standard lot
  - Lot size scales with capital
  - Lot cap at 65 (broker maximum)

Key difference from user's model:
  - 65% win rate (validated) instead of 100% (assumed)
"""

import json
import math
import os
import random
from datetime import datetime

# ============================================================
# Parameters
# ============================================================
STARTING_CAPITAL = 100.0      # Match user's starting point
PIP_VALUE = 1.0                # $1 per pip per standard lot (user's model)
TRADE_PIPS = 20                # Fixed TP and SL
TRADE_PNL = PIP_VALUE * TRADE_PIPS  # $20 per lot per win/loss
WIN_RATE = 0.65                # Realistic (validated 63-69%)
LOSS_RATE = 1.0 - WIN_RATE

TRADES_PER_DAY = 4             # User's model: 4 trades per cycle
TRADING_DAYS_PER_MONTH = 22
TRADES_PER_MONTH = TRADES_PER_DAY * TRADING_DAYS_PER_MONTH  # 88
SIMULATION_MONTHS = 24
NUM_SIMULATIONS = 5000

# Lot sizing: LOT = CAP / DIVISOR
# User's table starts at CAP/LOT = 333 ($100 / 0.3).
# Higher divisor = smaller lots = more capital security.
RISK_DIVISOR = 350

# Maximum lot size (broker constraint)
MAX_LOTS = 65

# Minimum lot size (broker minimum)
MIN_LOTS = 0.1

random.seed(42)


def scenario_label(divisor):
    """Risk label for a given divisor."""
    risk_pct = 100.0 / divisor * TRADE_PIPS * PIP_VALUE
    return f"Div={divisor} ({risk_pct:.1f}%/trade)"


def run_simulation(divisor=RISK_DIVISOR, months=SIMULATION_MONTHS):
    equity = STARTING_CAPITAL
    equity_curve = [equity]
    peak_equity = equity
    max_dd = 0.0
    monthly_pnl = []
    month_start_equity = equity
    trades_this_month = 0
    total_days = TRADING_DAYS_PER_MONTH * months

    for day in range(total_days):
        # Lot size: proportional to capital, clamped
        raw_lots = equity / divisor
        lots = max(MIN_LOTS, min(MAX_LOTS, raw_lots))
        lots = round(lots, 1)

        day_pnl = 0.0
        for _ in range(TRADES_PER_DAY):
            if random.random() < WIN_RATE:
                trade_pnl = TRADE_PNL * lots
            else:
                trade_pnl = -TRADE_PNL * lots
            day_pnl += trade_pnl
            equity += trade_pnl

            # Safety: if equity drops below $50, bankruptcy check
            if equity < 50:
                break

        equity_curve.append(equity)

        if equity > peak_equity:
            peak_equity = equity
        dd = (peak_equity - equity) / peak_equity * 100
        if dd > max_dd:
            max_dd = dd

        trades_this_month += TRADES_PER_DAY
        if trades_this_month >= TRADES_PER_MONTH or day == total_days - 1 or equity < 50:
            monthly_pnl.append(equity - month_start_equity)
            month_start_equity = equity
            trades_this_month = 0

        if equity < 50:
            # Blow-up: fill remaining months with 0 P&L
            remaining = (total_days - day - 1) // TRADING_DAYS_PER_MONTH
            for _ in range(remaining):
                monthly_pnl.append(0.0)
            # And pad equity curve flat
            for _ in range(total_days - day - 1):
                equity_curve.append(equity)
            break

    return {
        'equity_curve': equity_curve,
        'max_drawdown_pct': max_dd,
        'monthly_pnl': monthly_pnl,
        'final_equity': equity,
        'total_pnl': equity - STARTING_CAPITAL,
        'blow_up': equity < 50,
    }


def percentile(sorted_data, p):
    idx = int(len(sorted_data) * p / 100.0)
    idx = max(0, min(idx, len(sorted_data) - 1))
    return sorted_data[idx]


def compute_statistics(results):
    n = len(results)
    days = len(results[0]['equity_curve'])
    months = len(results[0]['monthly_pnl'])

    day_percentiles = {}
    for d in range(days):
        col = sorted(r['equity_curve'][d] for r in results if d < len(r['equity_curve']))
        if len(col) < n * 0.5:
            break
        day_percentiles[d] = {
            'p5': percentile(col, 5),
            'p25': percentile(col, 25),
            'p50': percentile(col, 50),
            'p75': percentile(col, 75),
            'p95': percentile(col, 95),
            'mean': sum(col) / len(col),
        }

    monthly_stats = []
    for m in range(months):
        col = sorted(r['monthly_pnl'][m] for r in results if m < len(r['monthly_pnl']))
        monthly_stats.append({
            'month': m + 1,
            'p5': percentile(col, 5),
            'p25': percentile(col, 25),
            'p50': percentile(col, 50),
            'p75': percentile(col, 75),
            'p95': percentile(col, 95),
            'mean': sum(col) / len(col),
        })

    final_eq = sorted(r['final_equity'] for r in results)
    dds = sorted(r['max_drawdown_pct'] for r in results)
    blow_ups = sum(1 for r in results if r['blow_up'])

    target_vals = [500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000]
    target_probs = {}
    for t in target_vals:
        count = sum(1 for r in results if r['final_equity'] >= t)
        target_probs[t] = round(count / n * 100, 1)
    target_probs['fmt'] = {t: f'${t:>8,}' for t in target_vals}

    return {
        'num_simulations': n,
        'blow_up_rate': blow_ups / n * 100,
        'survival_rate': (1 - blow_ups / n) * 100,
        'day_percentiles': day_percentiles,
        'monthly_stats': monthly_stats,
        'final_equity': {
            'p5': percentile(final_eq, 5),
            'p25': percentile(final_eq, 25),
            'p50': percentile(final_eq, 50),
            'p75': percentile(final_eq, 75),
            'p95': percentile(final_eq, 95),
            'mean': sum(final_eq) / n,
            'min': final_eq[0],
            'max': final_eq[-1],
        },
        'max_drawdown': {
            'p50': percentile(dds, 50),
            'p75': percentile(dds, 75),
            'p95': percentile(dds, 95),
            'p99': percentile(dds, 99),
            'mean': sum(dds) / n,
        },
        'target_probabilities': target_probs,
    }


def run_scenario(divisor):
    label = scenario_label(divisor)
    print(f"\n  --- {label} ---")
    runs = []
    chunk = max(1, NUM_SIMULATIONS // 20)
    for i in range(NUM_SIMULATIONS):
        runs.append(run_simulation(divisor=divisor))
        if (i + 1) % chunk == 0:
            print(f"     {i + 1}/{NUM_SIMULATIONS}")
    return compute_statistics(runs)


def print_results(label, stats):
    fe = stats['final_equity']
    dd = stats['max_drawdown']
    ms = stats['monthly_stats']
    tp = stats['target_probabilities']
    months = len(ms)

    print(f"\n{'=' * 72}")
    print(f"  SCENARIO: {label}")
    print(f"  {stats['num_simulations']} simulations x {months} months")
    print(f"{'=' * 72}")
    print(f"  SURVIVAL RATE: {stats['survival_rate']:.1f}%")
    if stats['blow_up_rate'] > 0:
        print(f"  BLOW-UP RATE:  {stats['blow_up_rate']:.1f}%")
    print()
    print(f"  FINAL EQUITY:")
    print(f"    Median:   ${fe['p50']:>10,.0f}  (+${fe['p50'] - STARTING_CAPITAL:>+9,.0f})")
    print(f"    25th-75th: ${fe['p25']:>8,.0f}  to  ${fe['p75']:>8,.0f}")
    print(f"    5th-95th:  ${fe['p5']:>8,.0f}  to  ${fe['p95']:>8,.0f}")
    print(f"    Mean:      ${fe['mean']:>8,.0f}")
    print(f"    Min:       ${fe['min']:>8,.0f}")
    print(f"    Max:       ${fe['max']:>8,.0f}")

    print(f"\n  MAX DRAWDOWN (peak-to-trough):")
    print(f"    Median: {dd['p50']:.2f}%")
    print(f"    95th:   {dd['p95']:.2f}%")
    print(f"    99th:   {dd['p99']:.2f}%")

    print(f"\n  MONTHLY P&L (median, with 90% range):")
    for m_idx in [0, 5, 11, 17, 23]:
        if m_idx < len(ms):
            s = ms[m_idx]
            print(f"    Month {s['month']:>2}:  ${s['p50']:>8,.0f}  "
                  f"(90%: ${s['p5']:>8,.0f} to ${s['p95']:>8,.0f})")
    avg_m = sum(m['mean'] for m in ms) / len(ms) if ms else 0
    print(f"    Avg:       ${avg_m:>8,.0f}")

    print(f"\n  PROBABILITY OF REACHING TARGET:")
    for t in sorted(k for k in tp if k != 'fmt'):
        prob = tp[t]
        fmt = tp.get('fmt', {}).get(t, f'${t:,}')
        print(f"    {fmt}:  {prob:>5.1f}%")
    print()


def main():
    print(f"{'=' * 72}")
    print(f"  PROFIT PROJECTION — MONTE CARLO SIMULATION")
    print(f"  Starting capital: $100  |  4 trades/day  |  65% win rate")
    print(f"  Lot sizing: CAP / DIVISOR  |  Max lots: {MAX_LOTS}")
    print(f"{'=' * 72}")
    rpt = 100.0 / RISK_DIVISOR * TRADE_PIPS * PIP_VALUE
    print(f"  Default risk per trade: {rpt:.1f}% of capital")
    print(f"  Simulation: {SIMULATION_MONTHS} months x {NUM_SIMULATIONS:,} runs")
    print(f"{'=' * 72}")

    # Run multiple divisors to find the sweet spot
    divisors = [250, 350, 500, 750, 1000]
    all_stats = {}

    for div in divisors:
        all_stats[div] = run_scenario(div)
        print_results(scenario_label(div), all_stats[div])

    # --- Comparison ---
    print(f"\n{'=' * 72}")
    print(f"  DIVISOR COMPARISON (higher = safer, slower)")
    print(f"{'=' * 72}")
    header = f"  {'':<12s}"
    for div in divisors:
        rpt = 100.0 / div * TRADE_PIPS
        header += f" {'Div=' + str(div) + ' (' + f'{rpt:.1f}%' + ')':>18s}"
    print(header)
    print(f"  {'-' * 78}")
    for label, key in [
        ('Survival', 'survival'),
        ('Median eq.', 'p50'),
        ('Mean eq.', 'mean'),
        ('95th eq.', 'p95'),
        ('Median DD', 'dd50'),
        ('95th DD', 'dd95'),
        ('To $1K', 1000),
        ('To $10K', 10000),
        ('To $100K', 100000),
    ]:
        vals = []
        for div in divisors:
            s = all_stats[div]
            if key == 'survival':
                vals.append(f"{s['survival_rate']:.0f}%")
            elif key == 'dd50':
                vals.append(f"{s['max_drawdown']['p50']:.1f}%")
            elif key == 'dd95':
                vals.append(f"{s['max_drawdown']['p95']:.1f}%")
            elif key == 1000:
                vals.append(f"{s['target_probabilities'].get(1000, 0):.0f}%")
            elif key == 10000:
                vals.append(f"{s['target_probabilities'].get(10000, 0):.0f}%")
            elif key == 100000:
                vals.append(f"{s['target_probabilities'].get(100000, 0):.0f}%")
            else:
                vals.append(f"${s['final_equity'][key]:>8,.0f}")
        print(f"  {label:<12s} {'  '.join(vals):>66s}")

    # --- Save ---
    output = {
        'generated': datetime.now().isoformat(),
        'parameters': {
            'starting_capital': STARTING_CAPITAL,
            'win_rate': WIN_RATE,
            'trade_pips': TRADE_PIPS,
            'pip_value': PIP_VALUE,
            'trade_pnl_per_lot': TRADE_PNL,
            'trades_per_day': TRADES_PER_DAY,
            'trading_days_per_month': TRADING_DAYS_PER_MONTH,
            'simulation_months': SIMULATION_MONTHS,
            'num_simulations': NUM_SIMULATIONS,
            'max_lots': MAX_LOTS,
            'min_lots': MIN_LOTS,
        },
        'scenarios': {},
    }
    for div in divisors:
        s = all_stats[div]
        output['scenarios'][f'div_{div}'] = {
            'divisor': div,
            'risk_per_trade_pct': round(100.0 / div * TRADE_PIPS, 2),
            'survival_rate': s['survival_rate'],
            'blow_up_rate': s['blow_up_rate'],
            'final_equity': s['final_equity'],
            'max_drawdown': s['max_drawdown'],
            'target_probabilities': {str(k): v for k, v in s['target_probabilities'].items() if k != 'fmt'},
            'monthly_stats': s['monthly_stats'],
        }

    os.makedirs('results/profit_projection', exist_ok=True)
    path = 'results/profit_projection/simulation_results_100_start.json'
    with open(path, 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\n  Results saved to {path}")
    print(f"{'=' * 72}\n")


if __name__ == '__main__':
    main()
