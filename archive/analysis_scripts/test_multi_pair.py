#!/usr/bin/env python3
"""
MULTI-PAIR ANALYSIS: Test the strategy on EURJPY, AUDUSD, USDCAD

Same methodology as USD/JPY analysis:
1. RSI < 30 + DXY confirms → LONG (or pair-specific logic)
2. H1 Reversal Candle confirmation
3. ATR-based scale-in (3 tranches)
4. Scale@30/Trail@10 exit
5. Rolling walk-forward validation (13 periods)

Goal: Find which pairs have the strongest edge, then combine them.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import urllib.request
import ssl
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {
    'EURJPY': 100,
    'AUDUSD': 10000,
    'USDCAD': 10000,
}

# Typical spreads for each pair
SPREADS = {
    'EURJPY': 1.5,
    'AUDUSD': 1.2,
    'USDCAD': 1.5,
}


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
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        return dxy_series
    except Exception as e:
        return None


def simulate_pair(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                   use_atr=True, atr_m2=0.8, atr_m3=1.6,
                   tp_pips=30, sl_pips=10, max_bars=20,
                   signal_type='long_only'):
    """
    Simulate strategy on a single pair.

    signal_type:
    - 'long_only': RSI < 30 + DXY confirms (for JPY crosses, USD pairs)
    - 'short_only': RSI > 70 + DXY rejects (for inverse pairs like AUDUSD, USDCAD when USD weak)
    - 'both': Both directions
    """
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        # Signal logic based on pair type
        signal = False
        is_long = False

        if signal_type == 'long_only':
            # For JPY crosses: buy when oversold
            if prev_rsi < 30:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                    signal = True
                    is_long = True

        elif signal_type == 'short_only':
            # For inverse pairs: sell when overbought (USD weak = pair down)
            if prev_rsi > 70:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                    signal = True
                    is_long = False

        elif signal_type == 'both':
            if prev_rsi < 30:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                    signal = True
                    is_long = True
            elif prev_rsi > 70:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                    signal = True
                    is_long = False

        if not signal:
            continue

        # H1 Reversal Candle confirmation
        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        reversal_found = False
        for j in range(min(3, len(h1_window))):
            bar = h1_window.iloc[j]
            body = bar['close'] - bar['open']
            if is_long:
                lower_wick = min(bar['open'], bar['close']) - bar['low']
                if body > 0 and lower_wick > body * 1.5:
                    reversal_found = True
                    break
            else:
                upper_wick = bar['high'] - max(bar['open'], bar['close'])
                if body < 0 and upper_wick > abs(body) * 1.5:
                    reversal_found = True
                    break

        if not reversal_found:
            continue

        market_price = h1_window.iloc[0]['open']

        if use_atr:
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            tranche_pips = [0, -atr_m2 * current_atr * pip_mult, -atr_m3 * current_atr * pip_mult]
        else:
            tranche_pips = [0, -10, -20]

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

        trades.append({'pnl': pnl, 'win': pnl > 0, 'direction': 'LONG' if is_long else 'SHORT'})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
        'long_trades': sum(1 for t in trades if t['direction'] == 'LONG'),
        'short_trades': sum(1 for t in trades if t['direction'] == 'SHORT'),
    }


def main():
    print("=" * 80)
    print("MULTI-PAIR ANALYSIS: EURJPY, AUDUSD, USDCAD")
    print("=" * 80)

    # Fetch DXY data once
    start_date = '2010-01-01'
    end_date = '2026-04-04'
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY data")
        return

    pairs_config = {
        'EURJPY': {'signal_type': 'long_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'AUDUSD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'USDCAD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
    }

    all_results = {}

    for pair, config in pairs_config.items():
        print(f"\n{'='*60}")
        print(f"Analyzing {pair}")
        print(f"{'='*60}")

        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            print(f"  ERROR: Could not load data for {pair}")
            continue

        rsi_h4 = compute_rsi(h4['close'], 14)
        atr_h4 = compute_atr(h4, 14)

        dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
        dxy_sma10 = dxy_aligned.rolling(window=10).mean()

        print(f"  Data: {len(h4)} H4 bars ({h4.index[0].date()} to {h4.index[-1].date()})")
        print(f"  Signal type: {config['signal_type']}")
        print(f"  ATR scaling: {config['atr_m2']}/{config['atr_m3']}")

        # Full period test
        r = simulate_pair(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                           use_atr=True, atr_m2=config['atr_m2'], atr_m3=config['atr_m3'],
                           signal_type=config['signal_type'])
        if r:
            print(f"\n  FULL PERIOD: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']} | LONG={r['long_trades']} SHORT={r['short_trades']}")
            all_results[pair] = {'full_period': r}
        else:
            print(f"  No trades generated")
            continue

        # Walk-forward test
        h4_bars_per_year = len(h4) / 16
        train_bars = int(h4_bars_per_year * 3)
        test_bars = int(h4_bars_per_year * 1)
        step = test_bars

        wf = []
        start = 0
        period = 0
        while start + train_bars + test_bars <= len(h4):
            period += 1
            test_end = start + train_bars + test_bars
            h4_t = h4.iloc[start + train_bars:test_end]
            rsi_t = rsi_h4.iloc[start + train_bars:test_end]
            dxy_t = dxy_aligned.iloc[start + train_bars:test_end]
            dxy_ma_t = dxy_sma10.iloc[start + train_bars:test_end]
            atr_t = atr_h4.iloc[start + train_bars:test_end]
            h1_t = h1[h1.index >= h4_t.index[0]]

            r = simulate_pair(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t, pair,
                               use_atr=True, atr_m2=config['atr_m2'], atr_m3=config['atr_m3'],
                               signal_type=config['signal_type'])
            if r:
                wf.append({
                    'period': period,
                    'start': str(h4_t.index[0].date()),
                    'end': str(h4_t.index[-1].date()),
                    **r
                })
            start += step

        if wf:
            avg_wr = np.mean([r['win_rate'] for r in wf])
            avg_exp = np.mean([r['avg_pnl'] for r in wf])
            profitable = sum(1 for r in wf if r['avg_pnl'] > 0)

            print(f"\n  WALK-FORWARD: {profitable}/{len(wf)} profitable | Avg WR={avg_wr:.1f}% | Avg Exp={avg_exp:+.2f}")
            all_results[pair]['walk_forward'] = wf

            # Print per-period results
            for r in wf:
                print(f"    Period {r['period']:2d}: WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:3d}")

    # ===== SUMMARY =====
    print(f"\n{'='*80}")
    print("MULTI-PAIR SUMMARY")
    print(f"{'='*80}")

    print(f"\n  {'Pair':10s} | {'Full WR':8s} | {'Full Exp':9s} | {'WF Profit':10s} | {'WF Avg WR':10s} | {'WF Avg Exp':11s} | {'Total N':8s}")
    print(f"  {'-'*80}")

    for pair, res in all_results.items():
        fp = res['full_period']
        wf = res.get('walk_forward', [])
        if wf:
            avg_wr = np.mean([r['win_rate'] for r in wf])
            avg_exp = np.mean([r['avg_pnl'] for r in wf])
            profitable = f"{sum(1 for r in wf if r['avg_pnl'] > 0)}/{len(wf)}"
        else:
            avg_wr = 0
            avg_exp = 0
            profitable = "N/A"

        print(f"  {pair:10s} | {fp['win_rate']:7.1f}% | {fp['avg_pnl']:+8.2f} | {profitable:10s} | {avg_wr:9.1f}% | {avg_exp:+10.2f} | {fp['trades']:8d}")

    # Save
    out_path = Path("results/multi_pair_analysis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {}
    for pair, res in all_results.items():
        save_data[pair] = {
            'full_period': {k: v for k, v in res['full_period'].items()},
            'walk_forward': [{k: v for k, v in r.items()} for r in res.get('walk_forward', [])],
        }

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
