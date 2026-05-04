#!/usr/bin/env python3
"""
SKEPTICAL VALIDATION: Re-verify Phase 3 and test ATR scaling robustness

Questions to answer:
1. Are Phase 3 results correct with the fixed fill logic?
2. Is ATR 0.8/1.6 overfit, or does it work across a wide range?
3. Does ATR scaling work in ALL walk-forward periods, or just most?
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

PIP_MULT = 100
SPREAD = 1.3


def load_h4():
    path = Path("data/USDJPY/USDJPY240.csv")
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1():
    path = Path("data/USDJPY/USDJPY60.csv")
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
        print(f"Error: {e}")
        return None


def simulate(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
             use_atr=False, atr_m2=0.8, atr_m3=1.6,
             tp_pips=30, sl_pips=10, max_bars=20):
    """Corrected simulation with proper H1 fill logic"""
    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue

        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
            continue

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
            lower_wick = min(bar['open'], bar['close']) - bar['low']
            if body > 0 and lower_wick > body * 1.5:
                reversal_found = True
                break

        if not reversal_found:
            continue

        market_price = h1_window.iloc[0]['open']

        if use_atr:
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            tranche_pips = [0, -atr_m2 * current_atr * PIP_MULT, -atr_m3 * current_atr * PIP_MULT]
        else:
            tranche_pips = [0, -10, -20]

        entries = []
        for offset_pips in tranche_pips:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + SPREAD / PIP_MULT
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

        init_sl = avg_entry - 10 / PIP_MULT
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / PIP_MULT

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if bar['low'] <= init_sl:
                pnl = (init_sl - avg_entry) * PIP_MULT * (n_filled / 3)
                hit = True
                break
            if bar['low'] <= trail_stop:
                exit_p = (trail_stop - avg_entry) * PIP_MULT
                pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                hit = True
                break
            close_fav = (bar['close'] - avg_entry) * PIP_MULT
            if close_fav > peak_fav:
                peak_fav = close_fav
                trail_stop = avg_entry + (peak_fav - sl_pips) / PIP_MULT
            if not scaled_out and close_fav >= tp_pips:
                first_pnl = tp_pips * 0.5
                scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / 3)

        trades.append({'pnl': pnl, 'win': pnl > 0, 'tranches': n_filled})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
        'avg_tranches': np.mean([t['tranches'] for t in trades]),
    }


def main():
    print("=" * 80)
    print("SKEPTICAL VALIDATION: Re-verify Phase 3 + ATR Robustness")
    print("=" * 80)

    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)
    atr_h4 = compute_atr(h4, 14)

    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    print(f"\nData: {len(h4)} H4 bars")

    # ===== TEST 1: Re-verify Phase 3 baseline =====
    print(f"\n{'='*60}")
    print("TEST 1: Re-verify Phase 3 Baseline (fixed pips)")
    print(f"{'='*60}")

    r = simulate(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, use_atr=False)
    print(f"  Full Period: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # Walk-forward
    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_baseline = []
    start = 0
    period = 0
    while start + train_bars + test_bars <= len(h4):
        period += 1
        test_end = start + train_bars + test_bars
        h4_t = h4.iloc[start + train_bars:test_end]
        rsi_t = rsi_h4.iloc[start + train_bars:test_end]
        dxy_t = dxy_aligned.iloc[start + train_bars:test_end]
        dxy_ma_t = dxy_sma10.iloc[start + train_bars:test_end]
        h1_t = h1[h1.index >= h4_t.index[0]]

        r = simulate(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_h4.iloc[start + train_bars:test_end], use_atr=False)
        if r:
            wf_baseline.append(r)
            print(f"  Period {period:2d}: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")
        start += step

    print(f"  AVG: WR={np.mean([r['win_rate'] for r in wf_baseline]):.1f}% | Exp={np.mean([r['avg_pnl'] for r in wf_baseline]):+.2f}")
    print(f"  Profitable: {sum(1 for r in wf_baseline if r['avg_pnl'] > 0)}/{len(wf_baseline)}")

    # ===== TEST 2: ATR Scaling - Wide Range Sweep =====
    print(f"\n{'='*60}")
    print("TEST 2: ATR Scaling - Wide Range Sweep (check for overfit)")
    print(f"{'='*60}")

    # Test many ATR multiplier combinations
    atr_results = {}
    for m2 in [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.5, 1.8, 2.0]:
        for m3 in [0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.4, 3.0]:
            if m3 <= m2:
                continue
            r = simulate(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                         use_atr=True, atr_m2=m2, atr_m3=m3)
            if r:
                atr_results[(m2, m3)] = r

    # Sort by expectancy
    sorted_atr = sorted(atr_results.items(), key=lambda x: x[1]['avg_pnl'], reverse=True)

    print(f"\n  Top 15 ATR combinations (by full period expectancy):")
    print(f"  {'M2':>5s} {'M3':>5s} | {'WR':>6s} | {'Exp':>7s} | {'N':>5s} | {'Total':>8s}")
    print(f"  {'-'*45}")
    for (m2, m3), r in sorted_atr[:15]:
        print(f"  {m2:5.1f} {m3:5.1f} | {r['win_rate']:5.1f}% | {r['avg_pnl']:+6.2f} | {r['trades']:5d} | {r['total_pnl']:+8.1f}")

    # ===== TEST 3: ATR Scaling - Walk-Forward Robustness =====
    print(f"\n{'='*60}")
    print("TEST 3: ATR Scaling - Walk-Forward Robustness")
    print(f"{'='*60}")

    # Test top 5 ATR combos in walk-forward
    top_combos = [(m2, m3) for (m2, m3), _ in sorted_atr[:5]]

    for m2, m3 in top_combos:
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

            r = simulate(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t, use_atr=True, atr_m2=m2, atr_m3=m3)
            if r:
                wf.append(r)
            start += step

        avg_wr = np.mean([r['win_rate'] for r in wf])
        avg_exp = np.mean([r['avg_pnl'] for r in wf])
        profitable = sum(1 for r in wf if r['avg_pnl'] > 0)

        print(f"  ATR {m2}/{m3}: WF WR={avg_wr:.1f}% | Exp={avg_exp:+.2f} | Profitable={profitable}/{len(wf)}")

    # ===== TEST 4: Sensitivity Analysis =====
    print(f"\n{'='*60}")
    print("TEST 4: Sensitivity - How much does the 'best' combo stand out?")
    print(f"{'='*60}")

    # Get walk-forward expectancy for ALL tested ATR combos
    all_wf_results = {}
    for (m2, m3) in atr_results.keys():
        wf = []
        start = 0
        while start + train_bars + test_bars <= len(h4):
            test_end = start + train_bars + test_bars
            h4_t = h4.iloc[start + train_bars:test_end]
            rsi_t = rsi_h4.iloc[start + train_bars:test_end]
            dxy_t = dxy_aligned.iloc[start + train_bars:test_end]
            dxy_ma_t = dxy_sma10.iloc[start + train_bars:test_end]
            atr_t = atr_h4.iloc[start + train_bars:test_end]
            h1_t = h1[h1.index >= h4_t.index[0]]

            r = simulate(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t, use_atr=True, atr_m2=m2, atr_m3=m3)
            if r:
                wf.append(r['avg_pnl'])
            start += step

        if len(wf) == 13:
            all_wf_results[(m2, m3)] = {
                'avg_exp': np.mean(wf),
                'profitable': sum(1 for e in wf if e > 0),
                'min_exp': min(wf),
                'max_exp': max(wf),
            }

    # How many combos achieve 13/13 profitability?
    perfect = {k: v for k, v in all_wf_results.items() if v['profitable'] == 13}
    print(f"\n  Total ATR combos tested: {len(all_wf_results)}")
    print(f"  Combos with 13/13 profitable periods: {len(perfect)}")
    print(f"  Combos with 10+/13 profitable periods: {sum(1 for v in all_wf_results.values() if v['profitable'] >= 10)}")

    if perfect:
        perfect_sorted = sorted(perfect.items(), key=lambda x: x[1]['avg_exp'], reverse=True)
        print(f"\n  Top 10 combos with 13/13 profitability:")
        print(f"  {'M2':>5s} {'M3':>5s} | {'AvgExp':>7s} | {'MinExp':>7s} | {'MaxExp':>7s}")
        print(f"  {'-'*40}")
        for (m2, m3), v in perfect_sorted[:10]:
            print(f"  {m2:5.1f} {m3:5.1f} | {v['avg_exp']:+7.2f} | {v['min_exp']:+7.2f} | {v['max_exp']:+7.2f}")

    # ===== SAVE =====
    out_path = Path("results/skeptical_validation.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {
        'phase3_baseline': {
            'full_period': {k: v for k, v in r.items()} if 'r' in dir() else None,
            'walk_forward': [{k: v for k, v in x.items()} for x in wf_baseline],
        },
        'atr_full_period_top15': [{
            'm2': m2, 'm3': m3,
            **{k: v for k, v in r.items()}
        } for (m2, m3), r in sorted_atr[:15]],
        'atr_perfect_combos': [{
            'm2': m2, 'm3': m3,
            **v
        } for (m2, m3), v in perfect_sorted[:20]] if perfect else [],
        'total_combos_tested': len(all_wf_results),
        'perfect_combos': len(perfect),
    }

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
