#!/usr/bin/env python3
"""
DXY LEVEL ANALYSIS: Find DXY levels/behaviors that precede strong reversals.

Analyzes all 4 pairs: USD/JPY, EUR/JPY, AUD/USD, USD/CAD
Looks for:
1. DXY absolute levels that correlate with winning trades
2. DXY distance from SMA (how far above/below)
3. DXY slope (rising/falling)
4. DXY percentile (is DXY at extreme levels?)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {'USDJPY': 100, 'EURJPY': 100, 'AUDUSD': 10000, 'USDCAD': 10000}
SPREADS = {'USDJPY': 1.3, 'EURJPY': 1.5, 'AUDUSD': 1.2, 'USDCAD': 1.5}


def load_h4(pair):
    path = Path(f"data/{pair}/{pair}240.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1(pair):
    path = Path(f"data/{pair}/{pair}60.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(df, period=14):
    high = df['high']
    low = df['low']
    close = df['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
    import urllib.request, ssl
    try:
        period1 = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
        period2 = int(datetime.strptime(end_date, '%Y-%m-%d').timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=30)
        data = json.loads(response.read().decode())
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        dxy_data = [(pd.Timestamp(ts, unit='s'), c) for ts, c in zip(timestamps, closes) if c is not None]
        if not dxy_data:
            return None
        return pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
    except:
        return None


def detect_patterns_at_index(df, idx):
    if idx < 2:
        return False
    try:
        bar = df.iloc[idx]
        prev = df.iloc[idx-1]
        o, h, l, c = bar['open'], bar['high'], bar['low'], bar['close']
        body = c - o
        range_hl = h - l
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        body_abs = abs(body)
        prev_body = prev['close'] - prev['open']
        safe_body = max(body_abs, 0.00001)
        safe_range = max(range_hl, 0.00001)
        if body > 0 and lower_wick > 1.5 * safe_body and upper_wick < 0.5 * safe_body:
            return True
        if prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']:
            return True
        if lower_wick > 0.66 * safe_range and upper_wick < 0.15 * safe_range:
            return True
        if body_abs < 0.1 * safe_range and prev_body < 0:
            return True
        if idx >= 2:
            prev2 = df.iloc[idx-2]
            prev2_body = prev2['close'] - prev2['open']
            if prev2_body < 0 and body_abs < 0.3 * abs(prev2_body) and body > 0 and c > (prev2['open'] + prev2['close']) / 2:
                return True
        if prev_body < 0 and body_abs < 0.5 * abs(prev_body) and o > prev['close'] and c < prev['open']:
            return True
        if idx >= 1:
            prev_range = df.iloc[idx-1]['high'] - df.iloc[idx-1]['low']
            if h >= df.iloc[idx-1]['high'] and l <= df.iloc[idx-1]['low'] and range_hl > prev_range:
                return True
        return False
    except:
        return False


def collect_all_trades(all_h4, all_h1, all_rsi, all_dxy, all_dxy_sma, all_atr, pairs_config):
    """Collect all trades with DXY features for analysis"""
    all_trades = []
    
    for pair, config in pairs_config.items():
        h4_df = all_h4[pair]
        h1_df = all_h1[pair]
        rsi_h4 = all_rsi[pair]
        dxy_aligned = all_dxy[pair]
        dxy_sma10 = all_dxy_sma[pair]
        atr_h4 = all_atr[pair]
        signal_type = config['signal_type']
        pip_mult = PIP_MULTIPLIERS[pair]
        spread = SPREADS[pair]
        
        for sig_idx in range(200, len(h4_df)):
            prev_rsi = rsi_h4.iloc[sig_idx - 1]
            
            signal = False
            is_long = False
            if signal_type == 'long_only':
                if prev_rsi < 30:
                    dxy_val = dxy_aligned.iloc[sig_idx - 1]
                    dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                    if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                        signal = True
                        is_long = True
            elif signal_type == 'short_only':
                if prev_rsi > 70:
                    dxy_val = dxy_aligned.iloc[sig_idx - 1]
                    dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                    if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                        signal = True
                        is_long = False
            
            if not signal:
                continue
            
            h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
            if h4_time is None:
                continue
            
            h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
            if len(h1_window) < 2:
                continue
            
            pattern_found = False
            for j in range(min(3, len(h1_window))):
                h1_idx = h1_df.index.get_loc(h1_window.index[j])
                if detect_patterns_at_index(h1_df, h1_idx):
                    pattern_found = True
                    break
            
            if not pattern_found:
                continue
            
            # Get DXY features at signal time
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma10 = dxy_sma10.iloc[sig_idx - 1]
            
            # DXY distance from SMA (percentage)
            dxy_dist_pct = (dxy_val - dxy_ma10) / dxy_ma10 * 100 if dxy_ma10 > 0 else 0
            
            # DXY slope (5-bar change)
            dxy_slope = 0
            if sig_idx >= 6:
                dxy_slope = dxy_aligned.iloc[sig_idx - 1] - dxy_aligned.iloc[sig_idx - 6]
            
            # DXY percentile (where is DXY relative to its 100-day range?)
            dxy_100d = dxy_aligned.iloc[max(0, sig_idx-100):sig_idx]
            dxy_percentile = (dxy_val - dxy_100d.min()) / (dxy_100d.max() - dxy_100d.min()) * 100 if len(dxy_100d) > 1 and dxy_100d.max() != dxy_100d.min() else 50
            
            # Entry and simulate trade
            market_price = h1_window.iloc[0]['open']
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            
            atr_m2, atr_m3 = 0.8, 1.6
            tranche_pips = [0, -atr_m2 * current_atr * pip_mult, -atr_m3 * current_atr * pip_mult]
            
            entries = []
            for offset_pips in tranche_pips:
                if is_long:
                    limit_price = market_price + offset_pips / pip_mult
                else:
                    limit_price = market_price - offset_pips / pip_mult
                entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})
            
            entries[0]['filled'] = True
            entries[0]['eff_entry'] = entries[0]['price'] + spread / pip_mult if is_long else entries[0]['price'] - spread / pip_mult
            
            h1_after = h1_df[h1_df.index >= h4_time]
            for e_idx in range(1, len(entries)):
                for j in range(1, min(121, len(h1_after))):
                    bar = h1_after.iloc[j]
                    if is_long and bar['low'] <= entries[e_idx]['price']:
                        entries[e_idx]['filled'] = True
                        entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + spread / pip_mult
                        break
                    if not is_long and bar['high'] >= entries[e_idx]['price']:
                        entries[e_idx]['filled'] = True
                        entries[e_idx]['eff_entry'] = entries[e_idx]['price'] - spread / pip_mult
                        break
            
            filled = [e for e in entries if e['filled']]
            if not filled:
                continue
            
            avg_entry = np.mean([e['eff_entry'] for e in filled])
            n_filled = len(filled)
            
            # Simulate exit
            init_sl = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
            scaled_out = False
            first_pnl = 0
            peak_fav = 0
            trail_stop = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
            
            hit = False
            pnl = 0
            for j in range(1, min(21, len(h4_df) - sig_idx - 1)):
                bar = h4_df.iloc[sig_idx + 1 + j]
                if is_long:
                    if bar['low'] <= init_sl:
                        pnl = (init_sl - avg_entry) * pip_mult * (n_filled / 3)
                        hit = True
                        break
                    if bar['low'] <= trail_stop:
                        exit_p = (trail_stop - avg_entry) * pip_mult
                        pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                        hit = True
                        break
                    close_fav = (bar['close'] - avg_entry) * pip_mult
                    if close_fav > peak_fav:
                        peak_fav = close_fav
                        trail_stop = avg_entry + (peak_fav - 10) / pip_mult
                    if not scaled_out and close_fav >= 30:
                        first_pnl = 30 * 0.5
                        scaled_out = True
                else:
                    if bar['high'] >= init_sl:
                        pnl = (avg_entry - init_sl) * pip_mult * (n_filled / 3)
                        hit = True
                        break
                    if bar['high'] >= trail_stop:
                        exit_p = (avg_entry - trail_stop) * pip_mult
                        pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                        hit = True
                        break
                    close_fav = (avg_entry - bar['close']) * pip_mult
                    if close_fav > peak_fav:
                        peak_fav = close_fav
                        trail_stop = avg_entry - (peak_fav - 10) / pip_mult
                    if not scaled_out and close_fav >= 30:
                        first_pnl = 30 * 0.5
                        scaled_out = True
            
            if not hit:
                last = h4_df.iloc[min(sig_idx + 1 + 20, len(h4_df) - 1)]
                pnl = (last['close'] - avg_entry) * pip_mult * (n_filled / 3) if is_long else (avg_entry - last['close']) * pip_mult * (n_filled / 3)
            
            all_trades.append({
                'pair': pair,
                'is_long': is_long,
                'pnl': pnl,
                'win': pnl > 0,
                'dxy_value': dxy_val,
                'dxy_ma10': dxy_ma10,
                'dxy_dist_pct': dxy_dist_pct,
                'dxy_slope': dxy_slope,
                'dxy_percentile': dxy_percentile,
                'rsi': prev_rsi,
            })
    
    return pd.DataFrame(all_trades)


def main():
    print("=" * 80)
    print("DXY LEVEL ANALYSIS: What DXY behaviors precede strong reversals?")
    print("=" * 80)
    
    pairs_config = {
        'USDJPY': {'signal_type': 'long_only'},
        'EURJPY': {'signal_type': 'long_only'},
        'AUDUSD': {'signal_type': 'short_only'},
        'USDCAD': {'signal_type': 'short_only'},
    }
    
    all_h4, all_h1, all_rsi, all_atr = {}, {}, {}, {}
    start_date = '2010-01-01'
    end_date = '2026-04-04'
    
    for pair in pairs_config:
        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)
    
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return
    
    all_dxy = {p: dxy_daily.reindex(all_h4[p].index, method='ffill') for p in all_h4}
    all_dxy_sma = {p: all_dxy[p].rolling(window=10).mean() for p in all_h4}
    
    # Collect all trades
    print("\nCollecting trades with DXY features...")
    trades_df = collect_all_trades(all_h4, all_h1, all_rsi, all_dxy, all_dxy_sma, all_atr, pairs_config)
    print(f"Total trades collected: {len(trades_df)}")
    
    if len(trades_df) == 0:
        print("No trades found")
        return
    
    # ========================================================================
    # ANALYSIS 1: DXY absolute levels
    # ========================================================================
    print(f"\n{'='*80}")
    print("ANALYSIS 1: DXY Absolute Levels vs Trade Success")
    print(f"{'='*80}")
    
    # Bin DXY values
    trades_df['dxy_bin'] = pd.qcut(trades_df['dxy_value'], 5, labels=['Very Low', 'Low', 'Medium', 'High', 'Very High'])
    
    print(f"\n  {'DXY Level':12s} | {'Trades':>7s} | {'Win Rate':>9s} | {'Avg P/L':>9s} | {'Total P/L':>11s}")
    print(f"  {'-'*60}")
    
    for level in trades_df['dxy_bin'].cat.categories:
        subset = trades_df[trades_df['dxy_bin'] == level]
        if len(subset) > 0:
            wr = subset['win'].mean() * 100
            avg_pnl = subset['pnl'].mean()
            total_pnl = subset['pnl'].sum()
            print(f"  {str(level):12s} | {len(subset):7d} | {wr:8.1f}% | {avg_pnl:+8.2f} | {total_pnl:+10.1f}")
    
    # ========================================================================
    # ANALYSIS 2: DXY distance from SMA
    # ========================================================================
    print(f"\n{'='*80}")
    print("ANALYSIS 2: DXY Distance from 10-Day SMA vs Trade Success")
    print(f"{'='*80}")
    
    # Bin DXY distance
    trades_df['dxy_dist_bin'] = pd.qcut(trades_df['dxy_dist_pct'].abs(), 5, labels=['Very Close', 'Close', 'Medium', 'Far', 'Very Far'])
    
    print(f"\n  {'DXY Distance':14s} | {'Trades':>7s} | {'Win Rate':>9s} | {'Avg P/L':>9s}")
    print(f"  {'-'*50}")
    
    for level in trades_df['dxy_dist_bin'].cat.categories:
        subset = trades_df[trades_df['dxy_dist_bin'] == level]
        if len(subset) > 0:
            wr = subset['win'].mean() * 100
            avg_pnl = subset['pnl'].mean()
            print(f"  {str(level):14s} | {len(subset):7d} | {wr:8.1f}% | {avg_pnl:+8.2f}")
    
    # ========================================================================
    # ANALYSIS 3: DXY slope (momentum)
    # ========================================================================
    print(f"\n{'='*80}")
    print("ANALYSIS 3: DXY Slope (5-bar momentum) vs Trade Success")
    print(f"{'='*80}")
    
    trades_df['dxy_slope_bin'] = pd.qcut(trades_df['dxy_slope'], 5, labels=['Falling Fast', 'Falling', 'Flat', 'Rising', 'Rising Fast'])
    
    print(f"\n  {'DXY Slope':14s} | {'Trades':>7s} | {'Win Rate':>9s} | {'Avg P/L':>9s}")
    print(f"  {'-'*50}")
    
    for level in trades_df['dxy_slope_bin'].cat.categories:
        subset = trades_df[trades_df['dxy_slope_bin'] == level]
        if len(subset) > 0:
            wr = subset['win'].mean() * 100
            avg_pnl = subset['pnl'].mean()
            print(f"  {str(level):14s} | {len(subset):7d} | {wr:8.1f}% | {avg_pnl:+8.2f}")
    
    # ========================================================================
    # ANALYSIS 4: DXY percentile (extreme levels)
    # ========================================================================
    print(f"\n{'='*80}")
    print("ANALYSIS 4: DXY Percentile (100-day range) vs Trade Success")
    print(f"{'='*80}")
    
    trades_df['dxy_pct_bin'] = pd.qcut(trades_df['dxy_percentile'], 5, labels=['Bottom 20%', '20-40%', '40-60%', '60-80%', 'Top 20%'])
    
    print(f"\n  {'DXY Percentile':14s} | {'Trades':>7s} | {'Win Rate':>9s} | {'Avg P/L':>9s}")
    print(f"  {'-'*50}")
    
    for level in trades_df['dxy_pct_bin'].cat.categories:
        subset = trades_df[trades_df['dxy_pct_bin'] == level]
        if len(subset) > 0:
            wr = subset['win'].mean() * 100
            avg_pnl = subset['pnl'].mean()
            print(f"  {str(level):14s} | {len(subset):7d} | {wr:8.1f}% | {avg_pnl:+8.2f}")
    
    # ========================================================================
    # ANALYSIS 5: By pair
    # ========================================================================
    print(f"\n{'='*80}")
    print("ANALYSIS 5: DXY Features by Pair")
    print(f"{'='*80}")
    
    for pair in pairs_config:
        subset = trades_df[trades_df['pair'] == pair]
        if len(subset) == 0:
            continue
        
        print(f"\n  {pair}:")
        
        # DXY value for winners vs losers
        winners = subset[subset['win']]
        losers = subset[~subset['win']]
        
        print(f"    DXY Value - Winners: {winners['dxy_value'].mean():.2f}, Losers: {losers['dxy_value'].mean():.2f}")
        print(f"    DXY Dist% - Winners: {winners['dxy_dist_pct'].mean():+.2f}%, Losers: {losers['dxy_dist_pct'].mean():+.2f}%")
        print(f"    DXY Slope - Winners: {winners['dxy_slope'].mean():+.4f}, Losers: {losers['dxy_slope'].mean():+.4f}")
        print(f"    DXY Pctile - Winners: {winners['dxy_percentile'].mean():.1f}%, Losers: {losers['dxy_percentile'].mean():.1f}%")
    
    # Save results
    out_path = Path("results/dxy_level_analysis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    results = {
        'dxy_levels': trades_df.groupby('dxy_bin').agg({'win': ['mean', 'count'], 'pnl': 'mean'}).to_dict(),
        'dxy_distance': trades_df.groupby('dxy_dist_bin').agg({'win': ['mean', 'count'], 'pnl': 'mean'}).to_dict(),
        'dxy_slope': trades_df.groupby('dxy_slope_bin').agg({'win': ['mean', 'count'], 'pnl': 'mean'}).to_dict(),
        'dxy_percentile': trades_df.groupby('dxy_pct_bin').agg({'win': ['mean', 'count'], 'pnl': 'mean'}).to_dict(),
    }
    
    with open(out_path, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
