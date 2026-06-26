"""
M5 Strategy Discovery — Novel strategies based on EDA findings.

3 strategies tested:
  1. Volume Climax Fade: Fade high-volume exhaustion candles
  2. Consecutive Candle Exhaustion: Fade after 4+ same-direction candles
  3. Combined: Volume climax + consecutive candle together

Run: python backtest/run_m5_strategies.py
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
SPREAD_PIPS = 2.5  # Realistic FXCM spread
INITIAL_BALANCE = 40000.0
LOT_SIZE = 0.1
SL_PIPS = 8.0      # Tight SL for mean-reversion
TP_PIPS = 8.0      # 1:1 R:R
EXIT_BARS = 12     # 60 min max hold for time exit
COOLDOWN_BARS = 6  # 30 min cooldown per pair
MAX_POSITIONS = 3  # Global max


def load_m5(symbol):
    filepath = os.path.join(DATA_DIR, symbol, f'{symbol}5.csv')
    df = pd.read_csv(filepath, sep='\t', header=None,
                     names=['dt','O','H','L','C','V'], parse_dates=['dt'])
    df = df.dropna(subset=['O']).set_index('dt').sort_index()
    return df


def compute_indicators(df):
    """Add indicators needed for all strategies."""
    c = df['C'].values
    o = df['O'].values
    h = df['H'].values
    l = df['L'].values
    v = df['V'].values.astype(float)
    
    # Returns
    rets = np.zeros(len(c))
    rets[1:] = (c[1:] - c[:-1]) / 0.01  # pips
    
    # Body ratio: |close-open| / (high-low)
    body = np.abs(c - o)
    rng = h - l
    body_ratio = np.where(rng > 0, body / rng, 0)
    
    # Bull/bear candles
    bull = c > o
    bear = c < o
    
    # Consecutive candle count
    bull_streak = np.zeros(len(c), dtype=int)
    bear_streak = np.zeros(len(c), dtype=int)
    for i in range(1, len(c)):
        if bull[i]:
            bull_streak[i] = bull_streak[i-1] + 1
        else:
            bull_streak[i] = 0
        if bear[i]:
            bear_streak[i] = bear_streak[i-1] + 1
        else:
            bear_streak[i] = 0
    
    # Volume 50-bar moving average
    vol_ma = pd.Series(v).rolling(50, min_periods=20).mean().values
    vol_ratio = np.where(vol_ma > 0, v / vol_ma, 1.0)
    
    # ATR-14
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c,1)), np.abs(l - np.roll(c,1))))
    tr[0] = h[0] - l[0]
    atr = pd.Series(tr).rolling(14).mean().values
    
    # Body direction candle: +1 if bull, -1 if bear, 0 if doji
    candle_dir = np.where(c > o, 1, np.where(c < o, -1, 0))
    
    # Cumulative direction over last N bars (signed sum of candle_dir)
    cum_dir_3 = pd.Series(candle_dir).rolling(3).sum().values
    cum_dir_5 = pd.Series(candle_dir).rolling(5).sum().values
    
    return {
        'closes': c, 'opens': o, 'highs': h, 'lows': l, 'volumes': v,
        'returns_pips': rets,
        'body_ratio': body_ratio,
        'bull': bull, 'bear': bear,
        'bull_streak': bull_streak, 'bear_streak': bear_streak,
        'vol_ratio': vol_ratio,
        'atr': atr,
        'candle_dir': candle_dir,
        'cum_dir_3': cum_dir_3, 'cum_dir_5': cum_dir_5,
    }


def backtest_strategy(signals_func, strategy_name, max_hold_bars=EXIT_BARS):
    """
    Generic backtest engine. signals_func(df, i, indicators) -> signal or None.
    signal = {'direction': 1/-1, 'entry': float, 'sl': float, 'tp': float}
    """
    all_trades = []
    pair_trades = {p: [] for p in PAIRS}
    
    for pair_name, (symbol, pip_mult, pip_to_usd) in PAIRS.items():
        df = load_m5(symbol)
        ind = compute_indicators(df)
        n = len(df)
        
        # Position tracking
        in_position = False
        entry_price = 0
        entry_idx = 0
        direction = 0
        sl_pips = 0
        tp_pips = 0
        cooldown_until = 0
        
        trades = []
        
        for i in range(50, n):
            # Check existing position
            if in_position:
                bars_held = i - entry_idx
                current = ind['closes'][i]
                current_high = ind['highs'][i]
                current_low = ind['lows'][i]
                
                if direction == 1:  # LONG
                    pnl_pips = (current - entry_price) / pip_mult
                    hit_sl = (current_low - entry_price) / pip_mult <= -sl_pips
                    hit_tp = (current_high - entry_price) / pip_mult >= tp_pips
                else:  # SHORT
                    pnl_pips = (entry_price - current) / pip_mult
                    hit_sl = (entry_price - current_high) / pip_mult <= -sl_pips
                    hit_tp = (entry_price - current_low) / pip_mult >= tp_pips
                
                exit_price = current
                exit_reason = None
                
                if hit_sl:
                    exit_price = entry_price + direction * (-sl_pips * pip_mult)
                    exit_reason = 'SL'
                elif hit_tp:
                    exit_price = entry_price + direction * (tp_pips * pip_mult)
                    exit_reason = 'TP'
                elif bars_held >= max_hold_bars:
                    exit_reason = 'TIME'
                
                if exit_reason:
                    if direction == 1:
                        final_pnl = (exit_price - entry_price) / pip_mult - SPREAD_PIPS
                    else:
                        final_pnl = (entry_price - exit_price) / pip_mult - SPREAD_PIPS
                    
                    usd_pnl = final_pnl * pip_to_usd * LOT_SIZE * 100000
                    trades.append({
                        'pair': pair_name,
                        'direction': 'LONG' if direction == 1 else 'SHORT',
                        'entry': entry_price,
                        'exit': exit_price,
                        'pnl_pips': final_pnl,
                        'usd_pnl': usd_pnl,
                        'bars_held': bars_held,
                        'exit_reason': exit_reason,
                        'entry_idx': entry_idx,
                    })
                    in_position = False
                    cooldown_until = i + COOLDOWN_BARS
            
            # Check for new signal
            if not in_position and i >= cooldown_until:
                sig = signals_func(df, i, ind)
                if sig is not None:
                    direction = sig['direction']
                    entry_price = sig['entry']
                    sl_pips = sig['sl']
                    tp_pips = sig['tp']
                    entry_idx = i
                    in_position = True
        
        pair_trades[pair_name] = trades
        all_trades.extend(trades)
    
    return all_trades, pair_trades


def analyze_trades(trades, strategy_name):
    """Print comprehensive trade analysis."""
    if not trades:
        print(f"  NO TRADES")
        return None
    
    n = len(trades)
    winners = [t for t in trades if t['pnl_pips'] > 0]
    losers = [t for t in trades if t['pnl_pips'] <= 0]
    wr = len(winners) / n * 100
    
    total_pnl = sum(t['pnl_pips'] for t in trades)
    total_usd = sum(t['usd_pnl'] for t in trades)
    avg_pnl = np.mean([t['pnl_pips'] for t in trades])
    avg_win = np.mean([t['pnl_pips'] for t in winners]) if winners else 0
    avg_loss = np.mean([t['pnl_pips'] for t in losers]) if losers else 0
    
    # Exit reasons
    reasons = {}
    for t in trades:
        r = t['exit_reason']
        if r not in reasons:
            reasons[r] = {'count': 0, 'pnl': 0, 'wins': 0}
        reasons[r]['count'] += 1
        reasons[r]['pnl'] += t['pnl_pips']
        if t['pnl_pips'] > 0:
            reasons[r]['wins'] += 1
    
    # By pair
    pair_stats = {}
    for t in trades:
        p = t['pair']
        if p not in pair_stats:
            pair_stats[p] = {'count': 0, 'pnl': 0, 'wins': 0}
        pair_stats[p]['count'] += 1
        pair_stats[p]['pnl'] += t['pnl_pips']
        if t['pnl_pips'] > 0:
            pair_stats[p]['wins'] += 1
    
    # By direction
    longs = [t for t in trades if t['direction'] == 'LONG']
    shorts = [t for t in trades if t['direction'] == 'SHORT']
    
    # Profit factor
    gross_profit = sum(t['pnl_pips'] for t in winners)
    gross_loss = abs(sum(t['pnl_pips'] for t in losers))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
    
    # Max drawdown (on cumulative pips)
    cum_pnl = np.cumsum([t['pnl_pips'] for t in trades])
    peak = np.maximum.accumulate(cum_pnl)
    dd = peak - cum_pnl
    max_dd = dd.max()
    
    # Expectancy
    expectancy = (wr/100 * avg_win) + ((1-wr/100) * avg_loss)
    
    print(f"\n{'='*70}")
    print(f"  {strategy_name}")
    print(f"{'='*70}")
    print(f"  Total trades: {n}")
    print(f"  Winners: {len(winners)} ({wr:.1f}%)")
    print(f"  Losers:  {len(losers)} ({100-wr:.1f}%)")
    print(f"  Total PnL: {total_pnl:+.1f} pips | ${total_usd:+,.0f}")
    print(f"  Avg PnL: {avg_pnl:+.3f} pips/trade")
    print(f"  Avg Win: {avg_win:+.2f}p | Avg Loss: {avg_loss:+.2f}p")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Expectancy: {expectancy:+.3f} pips/trade")
    print(f"  Max Drawdown: {max_dd:.1f} pips")
    print(f"  Avg Bars Held: {np.mean([t['bars_held'] for t in trades]):.1f}")
    
    print(f"\n  EXIT REASONS:")
    for reason, stats in sorted(reasons.items()):
        wr_r = stats['wins']/stats['count']*100 if stats['count'] > 0 else 0
        print(f"    {reason:>6}: {stats['count']:>5} trades | {stats['pnl']:+8.1f}p | WR: {wr_r:.1f}%")
    
    print(f"\n  BY PAIR:")
    for p, stats in pair_stats.items():
        wr_p = stats['wins']/stats['count']*100 if stats['count'] > 0 else 0
        print(f"    {p}: {stats['count']:>5} trades | {stats['pnl']:+8.1f}p | WR: {wr_p:.1f}%")
    
    print(f"\n  BY DIRECTION:")
    if longs:
        l_wr = sum(1 for t in longs if t['pnl_pips'] > 0) / len(longs) * 100
        l_pnl = sum(t['pnl_pips'] for t in longs)
        print(f"    LONG:  {len(longs):>5} trades | {l_pnl:+8.1f}p | WR: {l_wr:.1f}%")
    if shorts:
        s_wr = sum(1 for t in shorts if t['pnl_pips'] > 0) / len(shorts) * 100
        s_pnl = sum(t['pnl_pips'] for t in shorts)
        print(f"    SHORT: {len(shorts):>5} trades | {s_pnl:+8.1f}p | WR: {s_wr:.1f}%")
    
    return {
        'name': strategy_name, 'n_trades': n, 'wr': wr,
        'total_pnl': total_pnl, 'total_usd': total_usd,
        'avg_pnl': avg_pnl, 'pf': pf, 'expectancy': expectancy,
        'max_dd': max_dd, 'avg_win': avg_win, 'avg_loss': avg_loss,
    }


def walk_forward_split(trades, train_pct=0.7):
    """Split trades into train/test by time index."""
    if not trades:
        return [], []
    n = len(trades)
    split_idx = int(n * train_pct)
    return trades[:split_idx], trades[split_idx:]


def monte_carlo(trades, n_sims=1000, n_samples=None):
    """Random resample to get distribution of total PnL."""
    if not trades:
        return {}
    pnls = [t['pnl_pips'] for t in trades]
    if n_samples is None:
        n_samples = len(pnls)
    
    results = []
    for _ in range(n_sims):
        sample = np.random.choice(pnls, size=n_samples, replace=True)
        results.append(sample.sum())
    
    return {
        'mean': np.mean(results),
        'median': np.median(results),
        'p5': np.percentile(results, 5),
        'p25': np.percentile(results, 25),
        'p75': np.percentile(results, 75),
        'p95': np.percentile(results, 95),
        'pct_profitable': (np.array(results) > 0).mean() * 100,
    }


# ============================================================
# STRATEGY DEFINITIONS
# ============================================================

def strategy_volume_climax_fade(df, i, ind):
    """
    Strategy 1: Volume Climax Fade
    
    EDA findings:
    - After bullish high-vol bars: next bar mean = -0.150 to -0.305p
    - After bearish high-vol bars: next bar mean = +0.033 to +0.085p
    - 48% positive after bullish high-vol (consistent across all pairs)
    
    Logic:
    - Volume > 2.5x 50-bar average
    - Body ratio > 0.6 (strong directional candle)
    - Fade the direction (short after bullish, long after bearish)
    """
    v_ratio = ind['vol_ratio'][i]
    body_r = ind['body_ratio'][i]
    bull = ind['bull'][i]
    bear = ind['bear'][i]
    atr = ind['atr'][i]
    
    if np.isnan(atr) or atr < 0.001:
        return None
    
    if v_ratio < 2.5:
        return None
    if body_r < 0.6:
        return None
    
    entry = ind['closes'][i]
    
    if bull:
        # High-volume bullish candle -> fade SHORT
        return {'direction': -1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    elif bear:
        # High-volume bearish candle -> fade LONG
        return {'direction': 1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    
    return None


def strategy_consecutive_exhaustion(df, i, ind):
    """
    Strategy 2: Consecutive Candle Exhaustion
    
    EDA findings:
    - After 4+ bull candles: 51-53% bear next, -0.14 to -0.18p mean
    - After 4+ bear candles: 52-54% bull next, +0.12 to +0.17p mean
    - GBP/JPY N=6 bear: 54.4% bull, +0.418p
    
    Logic:
    - 4+ consecutive same-direction candles
    - Fade the direction
    """
    bull_str = ind['bull_streak'][i]
    bear_str = ind['bear_streak'][i]
    atr = ind['atr'][i]
    
    if np.isnan(atr) or atr < 0.001:
        return None
    
    entry = ind['closes'][i]
    
    if bull_str >= 4:
        # 4+ bull candles -> fade SHORT
        return {'direction': -1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    elif bear_str >= 4:
        # 4+ bear candles -> fade LONG
        return {'direction': 1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    
    return None


def strategy_combined_climax_exhaustion(df, i, ind):
    """
    Strategy 3: Combined Volume + Consecutive
    
    Logic:
    - 3+ consecutive same-direction candles
    - Latest candle has volume > 2x average AND body ratio > 0.5
    - Fade the direction
    """
    bull_str = ind['bull_streak'][i]
    bear_str = ind['bear_streak'][i]
    v_ratio = ind['vol_ratio'][i]
    body_r = ind['body_ratio'][i]
    atr = ind['atr'][i]
    
    if np.isnan(atr) or atr < 0.001:
        return None
    
    entry = ind['closes'][i]
    
    # Bull streak + high volume bearish candle (blowoff top)
    if bull_str >= 3 and v_ratio >= 2.0 and body_r >= 0.5 and ind['bear'][i]:
        return {'direction': -1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    
    # Bear streak + high volume bullish candle (washout bottom)
    if bear_str >= 3 and v_ratio >= 2.0 and body_r >= 0.5 and ind['bull'][i]:
        return {'direction': 1, 'entry': entry, 'sl': SL_PIPS, 'tp': TP_PIPS}
    
    return None


# ============================================================
# MAIN
# ============================================================

if __name__ == '__main__':
    t0 = time.time()
    
    print("=" * 70)
    print("  M5 STRATEGY DISCOVERY — Novel EDA-Based Strategies")
    print(f"  Spread: {SPREAD_PIPS}p | SL/TP: {SL_PIPS}/{TP_PIPS}p | Max Hold: {EXIT_BARS} bars")
    print("=" * 70)
    
    strategies = [
        ('Volume Climax Fade', strategy_volume_climax_fade),
        ('Consecutive Candle Exhaustion', strategy_consecutive_exhaustion),
        ('Combined Climax+Exhaustion', strategy_combined_climax_exhaustion),
    ]
    
    all_results = []
    
    for name, func in strategies:
        print(f"\n{'─'*70}")
        print(f"  Running: {name}")
        print(f"{'─'*70}")
        
        trades, pair_trades = backtest_strategy(func, name)
        stats = analyze_trades(trades, name)
        
        if stats is None:
            continue
        
        # Walk-forward validation
        train, test = walk_forward_split(trades)
        if train and test:
            print(f"\n  WALK-FORWARD (70/30 split):")
            train_stats = analyze_trades(train, f"{name} [TRAIN]")
            test_stats = analyze_trades(test, f"{name} [TEST]")
            if test_stats:
                stats['test_pnl'] = test_stats['total_pnl']
                stats['test_wr'] = test_stats['wr']
        
        # Monte Carlo
        mc = monte_carlo(trades, n_sims=1000)
        if mc:
            print(f"\n  MONTE CARLO (1000 sims):")
            print(f"    Median total PnL: {mc['median']:+.1f}p")
            print(f"    5th percentile:  {mc['p5']:+.1f}p")
            print(f"    95th percentile: {mc['p95']:+.1f}p")
            print(f"    P(profitable):   {mc['pct_profitable']:.1f}%")
            stats['mc'] = mc
        
        all_results.append(stats)
    
    # Summary comparison
    print(f"\n{'='*70}")
    print(f"  STRATEGY COMPARISON")
    print(f"{'='*70}")
    print(f"  {'Strategy':<35} {'Trades':>7} {'WR%':>6} {'PnL':>9} {'PF':>6} {'Exp':>8} {'MaxDD':>8}")
    for s in all_results:
        print(f"  {s['name']:<35} {s['n_trades']:>7} {s['wr']:>5.1f}% {s['total_pnl']:>+8.1f}p {s['pf']:>6.2f} {s['expectancy']:>+7.3f}p {s['max_dd']:>7.1f}p")
    
    elapsed = time.time() - t0
    print(f"\n  Completed in {elapsed:.1f}s")
    
    # Save results
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'm5_strategies')
    os.makedirs(out_dir, exist_ok=True)
    
    with open(os.path.join(out_dir, 'm5_strategy_results.json'), 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f"  Results saved to results/m5_strategies/m5_strategy_results.json")
