"""
Hour 22 UTC Long Bias Strategy — M5 implementation.

EDA finding: Hour 22 UTC shows +2.2p/H1 bar (EUR/JPY), +2.4p (GBP/JPY), +1.6p (AUD/JPY)
Hypothesis: After NY close (22:00 UTC), JPY pairs tend to drift bullish as:
  - NY traders square positions
  - Asian session carry traders enter
  - Low-liquidity drift upward

Strategy: Enter LONG at 22:00 UTC on M5, hold 1-3 H1 bars (5-15 M5 bars)
"""
import sys, os, time, json
import pandas as pd
import numpy as np
from math import sqrt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PAIRS = {
    'EUR/JPY': ('EURJPY', 0.01, 6.67),
    'GBP/JPY': ('GBPJPY', 0.01, 6.67),
    'AUD/JPY': ('AUDJPY', 0.01, 6.67),
}

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
SPREAD_PIPS = 2.5
INITIAL_BALANCE = 40000.0
LOT_SIZE = 0.1
COOLDOWN_BARS = 6  # 30 min


def load_m5(symbol):
    filepath = os.path.join(DATA_DIR, symbol, f'{symbol}5.csv')
    df = pd.read_csv(filepath, sep='\t', header=None,
                     names=['dt','O','H','L','C','V'], parse_dates=['dt'])
    df = df.dropna(subset=['O']).set_index('dt').sort_index()
    return df


def backtest_hour22(sl_pips, tp_pips, max_hold_bars, direction='LONG_ONLY'):
    """
    Enter LONG at 22:00 UTC (M5 bar at 22:00).
    Hold until SL, TP, or max_hold_bars.
    """
    all_trades = []
    pair_trades = {p: [] for p in PAIRS}
    
    for pair_name, (symbol, pip_mult, pip_to_usd) in PAIRS.items():
        df = load_m5(symbol)
        c = df['C'].values
        h = df['H'].values
        l = df['L'].values
        n = len(df)
        times = df.index
        
        trades = []
        cooldown_until = 0
        
        for i in range(1, n):
            if i < cooldown_until:
                continue
            
            bar_time = times[i]
            prev_time = times[i-1]
            
            # Entry condition: bar at 22:00 UTC AND previous bar was NOT 22:00
            if bar_time.hour == 22 and bar_time.minute == 0 and prev_time.hour != 22:
                entry_price = c[i]  # Close of the 22:00 bar
                entry_idx = i
                in_position = True
                direction_d = 1  # LONG
                
                for j in range(i+1, min(i+max_hold_bars+1, n)):
                    if direction_d == 1:
                        hit_sl = (l[j] - entry_price) / pip_mult <= -sl_pips
                        hit_tp = (h[j] - entry_price) / pip_mult >= tp_pips
                    else:
                        hit_sl = (entry_price - h[j]) / pip_mult <= -sl_pips
                        hit_tp = (entry_price - l[j]) / pip_mult >= tp_pips
                    
                    if hit_sl:
                        exit_price = entry_price + direction_d * (-sl_pips * pip_mult)
                        pnl = -sl_pips - SPREAD_PIPS
                        trades.append({
                            'pair': pair_name, 'direction': 'LONG',
                            'entry': entry_price, 'exit': exit_price,
                            'pnl_pips': pnl, 'usd_pnl': pnl * pip_to_usd * LOT_SIZE * 100000,
                            'bars_held': j - i, 'exit_reason': 'SL',
                        })
                        cooldown_until = j + COOLDOWN_BARS
                        break
                    elif hit_tp:
                        exit_price = entry_price + direction_d * (tp_pips * pip_mult)
                        pnl = tp_pips - SPREAD_PIPS
                        trades.append({
                            'pair': pair_name, 'direction': 'LONG',
                            'entry': entry_price, 'exit': exit_price,
                            'pnl_pips': pnl, 'usd_pnl': pnl * pip_to_usd * LOT_SIZE * 100000,
                            'bars_held': j - i, 'exit_reason': 'TP',
                        })
                        cooldown_until = j + COOLDOWN_BARS
                        break
                    elif j == i + max_hold_bars:
                        # Time exit
                        if direction_d == 1:
                            pnl = (c[j] - entry_price) / pip_mult - SPREAD_PIPS
                        else:
                            pnl = (entry_price - c[j]) / pip_mult - SPREAD_PIPS
                        trades.append({
                            'pair': pair_name, 'direction': 'LONG',
                            'entry': entry_price, 'exit': c[j],
                            'pnl_pips': pnl, 'usd_pnl': pnl * pip_to_usd * LOT_SIZE * 100000,
                            'bars_held': j - i, 'exit_reason': 'TIME',
                        })
                        cooldown_until = j + COOLDOWN_BARS
                        break
        
        pair_trades[pair_name] = trades
        all_trades.extend(trades)
    
    return all_trades, pair_trades


def analyze(trades, name):
    if not trades:
        print(f"  {name}: NO TRADES")
        return None
    
    n = len(trades)
    winners = [t for t in trades if t['pnl_pips'] > 0]
    losers = [t for t in trades if t['pnl_pips'] <= 0]
    wr = len(winners) / n * 100
    total_pnl = sum(t['pnl_pips'] for t in trades)
    total_usd = sum(t['usd_pnl'] for t in trades)
    avg_win = np.mean([t['pnl_pips'] for t in winners]) if winners else 0
    avg_loss = np.mean([t['pnl_pips'] for t in losers]) if losers else 0
    gross_profit = sum(t['pnl_pips'] for t in winners)
    gross_loss = abs(sum(t['pnl_pips'] for t in losers))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
    expectancy = (wr/100 * avg_win) + ((1-wr/100) * avg_loss)
    
    # Pair breakdown
    pair_stats = {}
    for t in trades:
        p = t['pair']
        if p not in pair_stats:
            pair_stats[p] = {'n':0, 'pnl':0, 'wins':0}
        pair_stats[p]['n'] += 1
        pair_stats[p]['pnl'] += t['pnl_pips']
        if t['pnl_pips'] > 0: pair_stats[p]['wins'] += 1
    
    # Exit reasons
    reasons = {}
    for t in trades:
        r = t['exit_reason']
        if r not in reasons: reasons[r] = {'n':0, 'pnl':0, 'wins':0}
        reasons[r]['n'] += 1
        reasons[r]['pnl'] += t['pnl_pips']
        if t['pnl_pips'] > 0: reasons[r]['wins'] += 1
    
    # Cumulative PnL & drawdown
    cum = np.cumsum([t['pnl_pips'] for t in trades])
    peak = np.maximum.accumulate(cum)
    max_dd = (peak - cum).max()
    
    print(f"\n  {name}")
    print(f"  {'─'*60}")
    print(f"  Trades: {n} | WR: {wr:.1f}% | PnL: {total_pnl:+.1f}p | ${total_usd:+,.0f}")
    print(f"  PF: {pf:.2f} | Exp: {expectancy:+.3f}p | AvgWin: {avg_win:+.2f}p | AvgLoss: {avg_loss:+.2f}p")
    print(f"  MaxDD: {max_dd:.1f}p | AvgHold: {np.mean([t['bars_held'] for t in trades]):.1f} bars")
    
    print(f"  Exits: ", end="")
    for r, s in sorted(reasons.items()):
        wr_r = s['wins']/s['n']*100 if s['n'] > 0 else 0
        print(f"{r}={s['n']}({wr_r:.0f}%) ", end="")
    print()
    
    for p, s in pair_stats.items():
        wr_p = s['wins']/s['n']*100 if s['n'] > 0 else 0
        print(f"    {p}: {s['n']:>4} trades | {s['pnl']:+7.1f}p | WR: {wr_p:.1f}%")
    
    return {
        'name': name, 'n': n, 'wr': wr, 'pnl': total_pnl, 'usd': total_usd,
        'pf': pf, 'exp': expectancy, 'max_dd': max_dd,
        'avg_win': avg_win, 'avg_loss': avg_loss,
    }


def walk_forward(trades, train_pct=0.7):
    if not trades: return [], []
    split = int(len(trades) * train_pct)
    return trades[:split], trades[split:]


def monte_carlo(trades, n_sims=1000):
    if not trades: return {}
    pnls = np.array([t['pnl_pips'] for t in trades])
    results = [np.random.choice(pnls, size=len(pnls), replace=True).sum() for _ in range(n_sims)]
    return {
        'median': np.median(results), 'p5': np.percentile(results, 5),
        'p95': np.percentile(results, 95),
        'pct_profit': (np.array(results) > 0).mean() * 100,
    }


if __name__ == '__main__':
    t0 = time.time()
    
    print("=" * 70)
    print("  HOUR 22 UTC LONG BIAS — M5 Backtest")
    print(f"  Spread: {SPREAD_PIPS}p")
    print("=" * 70)
    
    configs = [
        ('H22 SL=8 TP=12 Hold=15', 8, 12, 15),
        ('H22 SL=8 TP=15 Hold=15', 8, 15, 15),
        ('H22 SL=10 TP=15 Hold=15', 10, 15, 15),
        ('H22 SL=10 TP=20 Hold=15', 10, 20, 15),
        ('H22 SL=12 TP=20 Hold=15', 12, 20, 15),
        ('H22 SL=15 TP=25 Hold=15', 15, 25, 15),
        ('H22 SL=8 TP=12 Hold=10', 8, 12, 10),
        ('H22 SL=10 TP=15 Hold=10', 10, 15, 10),
    ]
    
    all_results = []
    
    for name, sl, tp, hold in configs:
        trades, pair_trades = backtest_hour22(sl, tp, hold)
        stats = analyze(trades, name)
        if stats is None: continue
        
        # Walk-forward
        train, test = walk_forward(trades)
        if train and test:
            train_wr = sum(1 for t in train if t['pnl_pips'] > 0) / len(train) * 100
            test_wr = sum(1 for t in test if t['pnl_pips'] > 0) / len(test) * 100
            train_pnl = sum(t['pnl_pips'] for t in train)
            test_pnl = sum(t['pnl_pips'] for t in test)
            print(f"  WF: Train {len(train)}t {train_wr:.1f}% {train_pnl:+.1f}p | Test {len(test)}t {test_wr:.1f}% {test_pnl:+.1f}p")
            stats['train_pnl'] = train_pnl
            stats['test_pnl'] = test_pnl
        
        # Monte Carlo
        mc = monte_carlo(trades)
        if mc:
            print(f"  MC: Median {mc['median']:+.1f}p | P5 {mc['p5']:+.1f}p | P95 {mc['p95']:+.1f}p | P(profit) {mc['pct_profit']:.1f}%")
        
        all_results.append(stats)
    
    # Summary
    print(f"\n{'='*70}")
    print(f"  SUMMARY — Hour 22 UTC Long Bias")
    print(f"{'='*70}")
    print(f"  {'Config':<30} {'N':>5} {'WR%':>6} {'PnL':>9} {'PF':>6} {'Exp':>8} {'DD':>8}")
    for s in all_results:
        print(f"  {s['name']:<30} {s['n']:>5} {s['wr']:>5.1f}% {s['pnl']:>+8.1f}p {s['pf']:>6.2f} {s['exp']:>+7.3f}p {s['max_dd']:>7.1f}p")
    
    # Also test SHORT bias at hour 20-21 (bearish hours)
    print(f"\n{'='*70}")
    print(f"  TESTING SHORT BIAS AT HOUR 20-21 UTC")
    print(f"{'='*70}")
    
    for entry_hour in [20, 21]:
        all_trades = []
        for pair_name, (symbol, pip_mult, pip_to_usd) in PAIRS.items():
            df = load_m5(symbol)
            c, h, l = df['C'].values, df['H'].values, df['L'].values
            times = df.index
            trades = []
            
            for i in range(1, len(df)):
                bar_time = times[i]
                prev_time = times[i-1]
                
                if bar_time.hour == entry_hour and bar_time.minute == 0 and prev_time.hour != entry_hour:
                    entry_price = c[i]
                    sl_pips, tp_pips, max_hold = 10, 15, 15
                    
                    for j in range(i+1, min(i+max_hold+1, len(df))):
                        hit_sl = (entry_price - h[j]) / pip_mult <= -sl_pips
                        hit_tp = (entry_price - l[j]) / pip_mult >= tp_pips
                        
                        if hit_sl:
                            trades.append({'pnl_pips': -sl_pips - SPREAD_PIPS})
                            break
                        elif hit_tp:
                            trades.append({'pnl_pips': tp_pips - SPREAD_PIPS})
                            break
                        elif j == i + max_hold:
                            pnl = (entry_price - c[j]) / pip_mult - SPREAD_PIPS
                            trades.append({'pnl_pips': pnl})
                            break
            
            all_trades.extend(trades)
        
        if all_trades:
            n = len(all_trades)
            wr = sum(1 for t in all_trades if t['pnl_pips'] > 0) / n * 100
            total = sum(t['pnl_pips'] for t in all_trades)
            print(f"  Hour {entry_hour} SHORT: {n} trades | WR: {wr:.1f}% | PnL: {total:+.1f}p")
    
    elapsed = time.time() - t0
    print(f"\n  Completed in {elapsed:.1f}s")
    
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'm5_strategies')
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'hour22_results.json'), 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
