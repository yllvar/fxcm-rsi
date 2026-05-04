#!/usr/bin/env python3
"""
CANDLESTICK PATTERN ENTRY TEST (Optimized)

Only checks patterns at signal times, not all H1 bars.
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


def compute_atr(h4, period=14):
    high = h4['high']
    low = h4['low']
    close = h4['close']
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


def check_pattern_at_index(h1_df, idx, pattern_type):
    """Check if a specific H1 bar has a bullish pattern"""
    if idx < 1 or idx >= len(h1_df):
        return False

    bar = h1_df.iloc[idx]
    prev = h1_df.iloc[idx-1]

    o, h, l, c = bar['open'], bar['high'], bar['low'], bar['close']
    body = c - o
    range_hl = h - l
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    prev_body = prev['close'] - prev['open']

    if pattern_type == 'hammer':
        return body > 0 and lower_wick > body * 1.5 and upper_wick < body * 0.5
    elif pattern_type == 'engulfing':
        return prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']
    elif pattern_type == 'pin_bar':
        return range_hl > 0 and lower_wick > range_hl * 0.66 and upper_wick < range_hl * 0.15
    elif pattern_type == 'doji_reversal':
        return range_hl > 0 and abs(body) < range_hl * 0.1 and prev_body < 0
    elif pattern_type == 'any':
        # Check all patterns
        if body > 0 and lower_wick > body * 1.5 and upper_wick < body * 0.5:
            return True
        if prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']:
            return True
        if range_hl > 0 and lower_wick > range_hl * 0.66 and upper_wick < range_hl * 0.15:
            return True
        if range_hl > 0 and abs(body) < range_hl * 0.1 and prev_body < 0:
            return True
        return False
    return False


def get_trades_with_pattern(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                             signal_type, pattern_type='hammer',
                             atr_m2=0.8, atr_m3=1.6, tp_pips=30, sl_pips=10, max_bars=20):
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    # Find H1 index for each H4 bar
    h1_times = h1_df.index
    h4_times = h4_df.index

    trades = []
    for sig_idx in range(11, len(h4_df)):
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

        # Find H1 bars in the next 6 hours
        h1_start = h4_time
        h1_end = h4_time + pd.Timedelta(hours=6)
        h1_window = h1_df[(h1_df.index >= h1_start) & (h1_df.index < h1_end)]
        if len(h1_window) < 2:
            continue

        # Check for pattern in first 3 H1 bars
        pattern_found = False
        for j in range(min(3, len(h1_window))):
            h1_idx = h1_df.index.get_loc(h1_window.index[j])
            if check_pattern_at_index(h1_df, h1_idx, pattern_type):
                pattern_found = True
                break

        if not pattern_found:
            continue

        # Simulate trade
        market_price = h1_window.iloc[0]['open']

        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue
        tranche_pips = [0, -atr_m2 * current_atr * pip_mult, -atr_m3 * current_atr * pip_mult]

        entries = []
        for offset_pips in tranche_pips:
            limit_price = market_price + offset_pips / pip_mult if is_long else market_price - offset_pips / pip_mult
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + spread / pip_mult if is_long else entries[0]['price'] - spread / pip_mult

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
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

        init_sl = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / pip_mult if is_long else avg_entry + sl_pips / pip_mult

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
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
                    trail_stop = avg_entry + (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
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
                    trail_stop = avg_entry - (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * pip_mult * (n_filled / 3) if is_long else (avg_entry - last['close']) * pip_mult * (n_filled / 3)

        trades.append({'pnl': pnl, 'win': pnl > 0})

    return trades


def main():
    print("=" * 80)
    print("CANDLESTICK PATTERN ENTRY TEST (Optimized)")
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

    pattern_types = ['hammer', 'engulfing', 'pin_bar', 'doji_reversal', 'any']

    print(f"\n{'='*80}")
    print("FULL PERIOD RESULTS BY PATTERN TYPE (all 4 pairs combined)")
    print(f"{'='*80}")

    all_results = {}

    for pattern_type in pattern_types:
        total_trades = 0
        total_wins = 0
        total_pnl = 0

        for pair, config in pairs_config.items():
            print(f"  Processing {pair} with {pattern_type}...", end='', flush=True)
            trades = get_trades_with_pattern(
                all_h4[pair], all_h1[pair], all_rsi[pair],
                all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
                pair, config['signal_type'],
                pattern_type=pattern_type
            )
            print(f" {len(trades)} trades")

            if trades:
                wins = sum(1 for t in trades if t['win'])
                pnl = sum(t['pnl'] for t in trades)
                total_trades += len(trades)
                total_wins += wins
                total_pnl += pnl

        if total_trades > 0:
            wr = total_wins / total_trades * 100
            avg_pnl = total_pnl / total_trades
            all_results[pattern_type] = {
                'trades': total_trades,
                'win_rate': wr,
                'avg_pnl': avg_pnl,
                'total_pnl': total_pnl,
            }

    print(f"\n  {'Pattern':20s} | {'Trades':7s} | {'WR':6s} | {'Avg P/L':9s} | {'Total P/L':11s}")
    print(f"  {'-'*65}")

    for pattern_type in pattern_types:
        if pattern_type in all_results:
            r = all_results[pattern_type]
            label = pattern_type.replace('_', ' ').title()
            print(f"  {label:20s} | {r['trades']:7d} | {r['win_rate']:5.1f}% | {r['avg_pnl']:+8.2f} | {r['total_pnl']:+10.1f}")

    # Walk-forward for top patterns
    print(f"\n{'='*80}")
    print("WALK-FORWARD: Top 3 Pattern Types")
    print(f"{'='*80}")

    h4_bars_per_year = len(all_h4['USDJPY']) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    top_patterns = sorted(all_results.items(), key=lambda x: x[1]['avg_pnl'], reverse=True)[:3]

    for pattern_type, _ in top_patterns:
        print(f"\n  Pattern: {pattern_type.replace('_', ' ').title()}")

        wf_results = []
        start = 0
        period = 0
        while start + train_bars + test_bars <= len(all_h4['USDJPY']):
            period += 1
            test_end = start + train_bars + test_bars

            period_trades = 0
            period_wins = 0
            period_pnl = 0

            for pair, config in pairs_config.items():
                h4_t = all_h4[pair].iloc[start + train_bars:test_end]
                rsi_t = all_rsi[pair].iloc[start + train_bars:test_end]
                dxy_t = all_dxy[pair].iloc[start + train_bars:test_end]
                dxy_ma_t = all_dxy_sma[pair].iloc[start + train_bars:test_end]
                atr_t = all_atr[pair].iloc[start + train_bars:test_end]
                h1_t = all_h1[pair][all_h1[pair].index >= h4_t.index[0]]

                trades = get_trades_with_pattern(
                    h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t,
                    pair, config['signal_type'],
                    pattern_type=pattern_type
                )

                if trades:
                    period_trades += len(trades)
                    period_wins += sum(1 for t in trades if t['win'])
                    period_pnl += sum(t['pnl'] for t in trades)

            if period_trades > 0:
                wf_results.append({
                    'period': period,
                    'trades': period_trades,
                    'win_rate': period_wins / period_trades * 100,
                    'avg_pnl': period_pnl / period_trades,
                })

            start += step

        if wf_results:
            avg_wr = np.mean([r['win_rate'] for r in wf_results])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results])
            profitable = sum(1 for r in wf_results if r['avg_pnl'] > 0)

            print(f"    {profitable}/{len(wf_results)} periods profitable")
            print(f"    Avg WR: {avg_wr:.1f}%, Avg Exp: {avg_exp:+.2f}")
            for r in wf_results:
                print(f"    Period {r['period']:2d}: WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:3d}")

    # Save
    out_path = Path("results/candlestick_pattern_test.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
