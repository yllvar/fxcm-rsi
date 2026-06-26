#!/usr/bin/env python3
"""
ORB-SHORT Compounding Simulation — 6-Month Projection (REALISTIC)

Monte Carlo bootstrap from actual per-pair trade results with slippage,
spread, and conservative lot sizing.

Per-pair params (from exit optimization):
  EUR/JPY: SL=18, TP=30, scale=0.7
  GBP/JPY: SL=12, TP=30, scale=0.7
  AUD/JPY: SL=20, TP=25, scale=0.7

Realistic cost model:
  - FXCM demo spreads: EURJPY ~2.5p, GBPJPY ~3.5p, AUDJPY ~2.5p (round-trip)
  - Slippage: 0.5-2.0 pips per fill (market orders on H1)
  - Total cost per trade = spread + slippage_entry + slippage_exit
  - These are ADDED to the backtest cost (COST=5.0 already in pips)

Lot sizing:
  - FIXED lots (no compounding) OR
  - Conservative compounding: risk 1% of equity per trade
  - Max lot cap configurable
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd, numpy as np
from math import sqrt
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = '/Users/apple/ForexConnectAPI-master/data'
BACKTEST_COST = 5.0  # already in backtest pips
USDJPY = 150.0
PIP_TO_USD_1LOT = 100_000 * 0.01 / USDJPY  # $6.67 per pip per 1.0 lot
P = lambda *a, **kw: print(*a, **kw, flush=True)

# ─── Realistic cost model ───
# Slippage per fill in pips (random uniform)
SLIPPAGE_MIN = 0.5
SLIPPAGE_MAX = 2.0
# Additional spread cost beyond what's already in backtest (pips)
# Backtest COST=5.0 is optimistic; real FXCM demo spreads are wider
EXTRA_SPREAD_PIPS = {
    'EURJPY': 1.0,   # real spread ~2.5p vs backtest assumed ~1.5p
    'GBPJPY': 2.0,   # real spread ~3.5p vs backtest assumed ~1.5p
    'AUDJPY': 1.5,   # real spread ~3.0p vs backtest assumed ~1.5p
}


def load_h1(sym):
    fp = f'{DATA_DIR}/{sym}/{sym}5.csv'
    df = pd.read_csv(fp, sep='\t', header=None, names=['dt','O','H','L','C','V'], parse_dates=['dt'])
    df = df.dropna(subset=['O']).set_index('dt').sort_index()
    h = df.resample('1h').agg({'O':'first','H':'max','L':'min','C':'last','V':'sum'}).dropna()
    h['prev_O'] = h['O'].shift(1)
    h['prev_H'] = h['H'].shift(1)
    h['prev_L'] = h['L'].shift(1)
    h['prev_R'] = (h['prev_H'] - h['prev_L'])
    return h.dropna()


def sim_detailed(O, H, L, C, times, entry_mask, sl_p, tp_p, max_hold=15):
    """Exact copy of orb_deep_dive.sim_detailed — entry at O[i], pnl in pips (net of cost)."""
    n = len(O); sl_dist = sl_p * 0.01; tp_dist = tp_p * 0.01
    trades = []; i = 0
    while i < n - 1:
        if entry_mask[i]:
            entry = O[i]; hit = False
            for j in range(i+1, min(i+max_hold+1, n)):
                if H[j] >= entry + sl_dist:
                    trades.append(dict(entry_time=times[i], exit_time=times[j],
                        entry=entry, exit=entry+sl_dist,
                        pnl=-sl_p - BACKTEST_COST, reason='SL', bars=j-i)); hit = True; break
                if L[j] <= entry - tp_dist:
                    trades.append(dict(entry_time=times[i], exit_time=times[j],
                        entry=entry, exit=entry-tp_dist,
                        pnl=tp_p - BACKTEST_COST, reason='TP', bars=j-i)); hit = True; break
            if not hit:
                last = min(i+max_hold, n-1)
                trades.append(dict(entry_time=times[i], exit_time=times[last],
                    entry=entry, exit=C[last],
                    pnl=(entry - C[last]) / 0.01 - BACKTEST_COST, reason='TIME', bars=last-i))
            i = min(i + max_hold + 1, n)
        else:
            i += 1
    return trades


def extract_per_pair_pips():
    """Run ORB-SHORT backtest on each pair, return per-trade pips arrays."""
    configs = [
        ('EURJPY', 18, 30, 0.7),
        ('GBPJPY', 12, 30, 0.7),
        ('AUDJPY', 20, 25, 0.7),
    ]
    results = {}
    for sym, sl, tp, scale in configs:
        h1 = load_h1(sym)
        pr_O = h1['prev_O'].values
        pr_R = h1['prev_R'].values
        C = h1['C'].values; O = h1['O'].values; H = h1['H'].values; L = h1['L'].values
        entry = C < pr_O - pr_R * scale
        trades = sim_detailed(O, H, L, C, h1.index.values, entry, sl, tp)
        pips = np.array([t['pnl'] for t in trades])
        results[sym] = {
            'pips': pips,
            'n_trades': len(pips),
            'mean': float(pips.mean()),
            'wr': float((pips > 0).mean() * 100),
            'median': float(np.median(pips)),
            'std': float(pips.std()),
            'min': float(pips.min()),
            'max': float(pips.max()),
            'pf': float(pips[pips>0].sum() / abs(pips[pips<=0].sum())) if np.any(pips<=0) else 999,
            'sl_count': int(np.sum(pips <= -sl + BACKTEST_COST)),
            'tp_count': int(np.sum(pips >= tp - BACKTEST_COST)),
        }
    return results


def add_realistic_costs(pair_pips, rng):
    """
    Adjust pips for realistic slippage and spread costs.
    Returns new pips arrays with costs applied.
    """
    adjusted = {}
    for sym, data in pair_pips.items():
        pips = data['pips'].copy()
        extra_spread = EXTRA_SPREAD_PIPS.get(sym, 1.5)
        n_trades = len(pips)

        # Slippage on entry fill (random)
        slippage_entry = rng.uniform(SLIPPAGE_MIN, SLIPPAGE_MAX, n_trades)
        # Slippage on exit fill (random)
        slippage_exit = rng.uniform(SLIPPAGE_MIN, SLIPPAGE_MAX, n_trades)
        # Total extra cost per trade
        total_slippage = slippage_entry + slippage_exit  # 1.0 - 4.0 pips

        # Adjust pips: subtract slippage and extra spread
        adjusted_pips = pips - total_slippage - extra_spread

        adjusted[sym] = {
            'pips': adjusted_pips,
            'raw_pips': pips,
            'slippage_total': total_slippage,
            'extra_spread': extra_spread,
        }
    return adjusted


def simulate_full_trajectory(pair_pips_all, start_capital=300.0, start_lot=0.20,
                             max_lot=None, compound=True, rng=None):
    """
    Simulate 6-month trajectory with realistic costs.

    compound=True:  lot = (capital / start_capital) * start_lot  (full compounding)
    compound=False: lot stays fixed at start_lot
    """
    if rng is None:
        rng = np.random.default_rng()

    capital = start_capital
    lot = start_lot
    peak = capital
    max_dd = 0.0
    monthly_equity = [capital]
    monthly_pnl = []

    for month in range(6):
        month_pnl = 0.0

        for sym, data in pair_pips_all.items():
            pips_arr = data['pips']
            n_draw = max(8, int(len(pips_arr) / 78 + 0.5))
            drawn = rng.choice(pips_arr, n_draw, replace=True)

            for p in drawn:
                # Scale lot with equity (compounding)
                if compound and capital > 0:
                    lot = (capital / start_capital) * start_lot
                    if max_lot is not None:
                        lot = min(lot, max_lot)
                    lot = max(lot, 0.01)

                usd = p * lot * PIP_TO_USD_1LOT
                capital += usd
                month_pnl += usd

                if capital > peak:
                    peak = capital
                dd = peak - capital
                if dd > max_dd:
                    max_dd = dd

                if capital <= 0:
                    capital = 0
                    break

            if capital <= 0:
                break

        if capital <= 0:
            while len(monthly_equity) < 7:
                monthly_equity.append(0)
            break

        monthly_equity.append(capital)
        monthly_pnl.append(month_pnl)

    while len(monthly_equity) < 7:
        monthly_equity.append(monthly_equity[-1] if monthly_equity else 0)

    return capital, monthly_equity, max_dd, monthly_pnl


def monte_carlo_6month(pair_pips, n_sims=10000, start_capital=300.0,
                       start_lot=0.20, max_lot=None, compound=True):
    """
    Run n_sims bootstrap simulations with realistic costs.
    """
    all_finals = []
    all_monthly = []
    all_max_dds = []

    master_rng = np.random.default_rng(42)

    for _ in range(n_sims):
        sim_rng = np.random.default_rng(master_rng.integers(0, 2**31))
        adjusted = add_realistic_costs(pair_pips, sim_rng)

        final, monthly_eq, max_dd, _ = simulate_full_trajectory(
            adjusted, start_capital, start_lot, max_lot, compound, rng=sim_rng
        )
        all_finals.append(final)
        all_monthly.append(np.array(monthly_eq))
        all_max_dds.append(max_dd)

    finals = np.array(all_finals)
    monthly = np.array(all_monthly)
    max_dds = np.array(all_max_dds)

    return finals, monthly, max_dds


# ──────────────── Output Formatting ────────────────

def print_backtest_stats(pair_pips):
    P(f"\n{'='*80}")
    P(f"  BACKTEST STATS (net of {BACKTEST_COST}p cost)")
    P(f"{'='*80}")
    P(f"  {'Pair':>7} {'N':>6} {'Mean':>7} {'Median':>7} {'Std':>7} {'WR%':>6} {'PF':>6} {'Min':>7} {'Max':>7}")
    P(f"  {'-'*64}")
    for sym, data in pair_pips.items():
        P(f"  {sym:>7} {data['n_trades']:>6} {data['mean']:>+6.1f}p {data['median']:>+6.1f}p "
          f"{data['std']:>6.1f} {data['wr']:>5.1f}% {data['pf']:>5.2f} {data['min']:>+6.1f}p {data['max']:>+6.1f}p")

    # Loss distribution
    P(f"\n  Loss distribution (per trade):")
    for sym, data in pair_pips.items():
        pips = data['pips']
        losses = pips[pips <= 0]
        if len(losses) == 0:
            continue
        P(f"  {sym:>7}: {len(losses):>4} losses | mean={losses.mean():+.1f}p | "
          f"median={np.median(losses):+.1f}p | worst={losses.min():+.1f}p | "
          f"P5={np.percentile(losses,5):+.1f}p | P95={np.percentile(losses,95):+.1f}p")


def print_projection_table(finals, monthly, max_dds, start_capital=300.0, label=""):
    P(f"\n{'='*80}")
    P(f"  6-MONTH PROJECTION — {label}")
    P(f"  Starting: ${start_capital:,.0f} | Realistic slippage + spread")
    P(f"{'='*80}")

    P(f"\n  Final Capital Distribution ({len(finals):,} simulations):")
    P(f"  {'Percentile':>14} {'Capital':>12} {'Growth':>12} {'Max DD':>10}")
    P(f"  {'-'*50}")
    for lbl, pct in [('P5 (worst)', 5), ('P25', 25), ('P50 (median)', 50),
                      ('P75', 75), ('P95 (best)', 95), ('Mean', None)]:
        val = np.percentile(finals, pct) if pct is not None else np.mean(finals)
        growth = (val / start_capital - 1) * 100
        dd = np.percentile(max_dds, pct) if pct is not None else np.mean(max_dds)
        P(f"  {lbl:>14} ${val:>11,.0f} {growth:>+11.0f}% ${dd:>9,.0f}")

    ruin = np.mean(finals <= start_capital * 0.5) * 100
    below = np.mean(finals <= start_capital) * 100
    zero = np.mean(finals <= 0) * 100
    P(f"\n  Ruin (below ${start_capital*0.5:,.0f}): {ruin:.1f}%")
    P(f"  Below starting: {below:.1f}%")
    P(f"  Total wipeout: {zero:.1f}%")

    # Monthly progression
    P(f"\n  Monthly Progression (median / P5 / P95):")
    P(f"  {'Month':>7} {'P5':>10} {'Median':>10} {'P95':>10} {'Med growth':>12}")
    P(f"  {'-'*50}")
    for m in range(7):
        p5 = np.percentile(monthly[:, m], 5)
        med = np.percentile(monthly[:, m], 50)
        p95 = np.percentile(monthly[:, m], 95)
        g = (med / start_capital - 1) * 100
        P(f"  {m:>7} ${p5:>9,.0f} ${med:>9,.0f} ${p95:>9,.0f} {g:>+11.0f}%")

    # Monthly drawdown
    P(f"\n  Drawdown from peak by month (median / P95):")
    P(f"  {'Month':>7} {'Median DD':>12} {'P95 DD':>12}")
    P(f"  {'-'*32}")
    for m in range(1, 7):
        peak_at_m = monthly[:, :m+1].max(axis=1)
        dd_at_m = peak_at_m - monthly[:, m]
        P(f"  {m:>7} ${np.median(dd_at_m):>11,.0f} ${np.percentile(dd_at_m, 95):>11,.0f}")


def print_scenario_comparison(pair_pips, start_capital=300.0):
    """Compare compounding with different lot caps."""
    P(f"\n{'='*80}")
    P(f"  COMPOUNDING SCENARIOS — Median final capital (5,000 sims)")
    P(f"  Start: $300 @ 0.20 lots, compound proportionally with equity")
    P(f"{'='*80}")
    P(f"  {'Lot Cap':>12} {'P5':>10} {'Median':>10} {'P95':>10} {'Ruin%':>8} {'DD P95':>10}")
    P(f"  {'-'*64}")

    caps = [
        ('No cap', None),
        ('10 lots', 10.0),
        ('5 lots', 5.0),
        ('3 lots', 3.0),
        ('2 lots', 2.0),
        ('1 lot', 1.0),
    ]

    for label, max_lot in caps:
        finals, _, max_dds = monte_carlo_6month(
            pair_pips, n_sims=5000, start_capital=start_capital,
            start_lot=0.20, max_lot=max_lot, compound=True,
        )
        med = np.percentile(finals, 50)
        p5 = np.percentile(finals, 5)
        p95 = np.percentile(finals, 95)
        ruin = np.mean(finals <= start_capital * 0.5) * 100
        dd_p95 = np.percentile(max_dds, 95)
        P(f"  {label:>12} ${p5:>9,.0f} ${med:>9,.0f} ${p95:>9,.0f} {ruin:>7.1f}% ${dd_p95:>9,.0f}")


def print_slippage_impact(pair_pips, start_capital=300.0):
    """Show how slippage affects results."""
    P(f"\n{'='*80}")
    P(f"  SLIPPAGE IMPACT — Median final capital (5,000 sims, fixed 0.20 lots)")
    P(f"{'='*80}")
    P(f"  {'Slippage':>15} {'Median':>10} {'P5':>10} {'P95':>10} {'Ruin%':>8}")
    P(f"  {'-'*55}")

    # Override slippage temporarily
    import backtest.run_compounding_sim as sim

    for sl_min, sl_max in [(0, 0), (0.5, 1.0), (0.5, 2.0), (1.0, 3.0), (2.0, 5.0)]:
        old_min, old_max = sim.SLIPPAGE_MIN, sim.SLIPPAGE_MAX
        sim.SLIPPAGE_MIN = sl_min
        sim.SLIPPAGE_MAX = sl_max
        finals, _, _ = monte_carlo_6month(
            pair_pips, n_sims=5000, start_capital=start_capital,
            start_lot=0.20, max_lot=None, fixed_lots=True,
        )
        sim.SLIPPAGE_MIN = old_min
        sim.SLIPPAGE_MAX = old_max
        med = np.percentile(finals, 50)
        p5 = np.percentile(finals, 5)
        p95 = np.percentile(finals, 95)
        ruin = np.mean(finals <= start_capital * 0.5) * 100
        P(f"  {sl_min:.1f}-{sl_max:.1f}p{'':>8} ${med:>9,.0f} ${p5:>9,.0f} ${p95:>9,.0f} {ruin:>7.1f}%")


# ──────────────── Main ────────────────

if __name__ == '__main__':
    t0 = time.time()
    P("=" * 80)
    P("  ORB-SHORT COMPOUNDING SIMULATION — 6-Month (REALISTIC)")
    P("  Entry: Close < PrevOpen - 0.7 * PrevRange | SHORT")
    P("  Pairs: EUR/JPY (SL=18, TP=30) | GBP/JPY (SL=12, TP=30) | AUD/JPY (SL=20, TP=25)")
    P(f"  Pip-to-USD: ${PIP_TO_USD_1LOT:.2f}/pip/lot (USDJPY={USDJPY:.0f})")
    P(f"  Slippage: {SLIPPAGE_MIN}-{SLIPPAGE_MAX}p per fill | Extra spread: 1.0-2.0p")
    P("  Start: $300 @ 0.20 lots → compound proportionally with equity")
    P("=" * 80)

    # Step 1: Backtest stats
    P("\n[1] Running ORB-SHORT backtest...")
    pair_pips = extract_per_pair_pips()
    print_backtest_stats(pair_pips)

    # Step 2: Monte Carlo — Compounding (no cap)
    P("\n[2] Monte Carlo — Compounding, no lot cap (10,000 sims)...")
    finals_nocap, monthly_nocap, max_dds_nocap = monte_carlo_6month(
        pair_pips, n_sims=10000, start_capital=300.0,
        start_lot=0.20, max_lot=None, compound=True,
    )
    print_projection_table(finals_nocap, monthly_nocap, max_dds_nocap,
                           label="Compounding — No lot cap")

    # Step 3: Monte Carlo — Compounding with 5 lot cap
    P("\n[3] Monte Carlo — Compounding, max 5 lots (10,000 sims)...")
    finals_5, monthly_5, max_dds_5 = monte_carlo_6month(
        pair_pips, n_sims=10000, start_capital=300.0,
        start_lot=0.20, max_lot=5.0, compound=True,
    )
    print_projection_table(finals_5, monthly_5, max_dds_5,
                           label="Compounding — Max 5 lots")

    # Step 4: Lot cap comparison
    print_scenario_comparison(pair_pips)

    elapsed = time.time() - t0
    P(f"\nCompleted in {elapsed:.1f}s")
