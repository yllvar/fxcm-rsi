#!/usr/bin/env python3
"""
REALITY CHECK: What could go wrong in live trading?

Tests:
1. Slippage impact (1-3 pips per entry/exit)
2. Spread widening during volatility (2-5 pips)
3. Execution delay (1-5 H4 bars)
4. Regime analysis (is the edge degrading over time?)
5. Out-of-sample test (train on 2010-2020, test on 2021-2026)
6. Maximum consecutive losses (what's the worst streak?)
7. What if we use conservative ATR (0.5/1.0) vs aggressive (2.0/3.0)?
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
        return None


def simulate_realistic(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                        use_atr=False, atr_m2=0.8, atr_m3=1.6,
                        tp_pips=30, sl_pips=10, max_bars=20,
                        slippage_pips=0, extra_spread=0, execution_delay_bars=0):
    """
    Realistic simulation with:
    - Slippage on entry and exit
    - Extra spread during volatility
    - Execution delay
    """
    total_spread = SPREAD + extra_spread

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
        # Slippage on market entry
        entries[0]['eff_entry'] = entries[0]['price'] + (total_spread + slippage_pips) / PIP_MULT

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    # Slippage on limit fill
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + (total_spread + slippage_pips * 0.5) / PIP_MULT
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

        # Execution delay: skip first N H4 bars
        start_exit_bar = 1 + execution_delay_bars

        init_sl = avg_entry - 10 / PIP_MULT
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / PIP_MULT

        hit = False
        pnl = 0
        for j in range(start_exit_bar, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            # Slippage on SL hit
            if bar['low'] <= init_sl:
                exit_price = init_sl - slippage_pips / PIP_MULT
                pnl = (exit_price - avg_entry) * PIP_MULT * (n_filled / 3)
                hit = True
                break
            if bar['low'] <= trail_stop:
                exit_p = (trail_stop - avg_entry) * PIP_MULT - slippage_pips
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

        trades.append({'pnl': pnl, 'win': pnl > 0})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
    }


def main():
    print("=" * 80)
    print("REALITY CHECK: What Could Go Wrong in Live Trading?")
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

    print(f"\nData: {len(h4)} H4 bars ({h4.index[0].date()} to {h4.index[-1].date()})")

    # ===== TEST 1: Slippage Impact =====
    print(f"\n{'='*60}")
    print("TEST 1: Slippage Impact")
    print(f"{'='*60}")

    for slippage in [0, 1, 2, 3, 5]:
        r = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                slippage_pips=slippage)
        if r:
            print(f"  Slippage {slippage} pips: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 2: Spread Widening =====
    print(f"\n{'='*60}")
    print("TEST 2: Spread Widening During Volatility")
    print(f"{'='*60}")

    for extra_spread in [0, 0.5, 1.0, 2.0, 3.0, 5.0]:
        r = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                extra_spread=extra_spread)
        if r:
            total_spread = SPREAD + extra_spread
            print(f"  Total spread {total_spread:.1f} pips: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 3: Execution Delay =====
    print(f"\n{'='*60}")
    print("TEST 3: Execution Delay (missed bars)")
    print(f"{'='*60}")

    for delay in [0, 1, 2, 3, 5]:
        r = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                execution_delay_bars=delay)
        if r:
            print(f"  Delay {delay} H4 bars: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 4: Combined Realistic Conditions =====
    print(f"\n{'='*60}")
    print("TEST 4: Combined Realistic Conditions")
    print(f"{'='*60}")

    scenarios = [
        ('Ideal', 0, 0, 0),
        ('Realistic Broker', 1, 0.5, 0),
        ('Bad Conditions', 2, 1.0, 1),
        ('Worst Case', 3, 2.0, 2),
        ('Disaster', 5, 5.0, 5),
    ]

    for label, slippage, extra_sp, delay in scenarios:
        r = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                slippage_pips=slippage, extra_spread=extra_sp,
                                execution_delay_bars=delay)
        if r:
            print(f"  {label:20s}: WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 5: Regime Analysis (is edge degrading?) =====
    print(f"\n{'='*60}")
    print("TEST 5: Regime Analysis (Edge Over Time)")
    print(f"{'='*60}")

    # Split into 4-year periods
    n_bars = len(h4)
    period_bars = n_bars // 4

    for i in range(4):
        start = i * period_bars
        end = start + period_bars
        h4_p = h4.iloc[start:end]
        rsi_p = rsi_h4.iloc[start:end]
        dxy_p = dxy_aligned.iloc[start:end]
        dxy_ma_p = dxy_sma10.iloc[start:end]
        atr_p = atr_h4.iloc[start:end]
        h1_p = h1[h1.index >= h4_p.index[0]]

        r = simulate_realistic(h4_p, h1_p, rsi_p, dxy_p, dxy_ma_p, atr_p,
                                use_atr=True, atr_m2=0.8, atr_m3=1.6)
        if r:
            print(f"  Period {i+1} ({h4_p.index[0].date()} to {h4_p.index[-1].date()}): "
                  f"WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 6: Out-of-Sample (train 2010-2020, test 2021-2026) =====
    print(f"\n{'='*60}")
    print("TEST 6: Out-of-Sample Test (2010-2020 train, 2021-2026 test)")
    print(f"{'='*60}")

    # Find the split point (2021-01-01)
    split_date = pd.Timestamp('2021-01-01')
    train_mask = h4.index < split_date
    test_mask = h4.index >= split_date

    h4_train = h4[train_mask]
    h4_test = h4[test_mask]
    rsi_train = rsi_h4[train_mask]
    rsi_test = rsi_h4[test_mask]
    dxy_train = dxy_aligned[train_mask]
    dxy_test = dxy_aligned[test_mask]
    dxy_ma_train = dxy_sma10[train_mask]
    dxy_ma_test = dxy_sma10[test_mask]
    atr_train = atr_h4[train_mask]
    atr_test = atr_h4[test_mask]
    h1_test = h1[h1.index >= h4_test.index[0]]

    # Test various ATR combos on out-of-sample
    for m2, m3 in [(0.5, 1.0), (0.8, 1.6), (1.2, 2.0), (1.5, 2.4), (2.0, 3.0)]:
        r = simulate_realistic(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test, atr_test,
                                use_atr=True, atr_m2=m2, atr_m3=m3)
        if r:
            print(f"  ATR {m2}/{m3} (OOS): WR={r['win_rate']:.1f}% | Exp={r['avg_pnl']:+.2f} | N={r['trades']}")

    # ===== TEST 7: Maximum Consecutive Losses =====
    print(f"\n{'='*60}")
    print("TEST 7: Maximum Consecutive Losses")
    print(f"{'='*60}")

    # Get individual trade results
    trades = []
    for sig_idx in range(11, len(h4)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue
        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
            continue

        h4_time = h4.index[sig_idx + 1] if sig_idx + 1 < len(h4) else None
        if h4_time is None:
            continue

        h1_window = h1[(h1.index >= h4_time) & (h1.index < h4_time + pd.Timedelta(hours=6))]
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
        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue
        tranche_pips = [0, -0.8 * current_atr * PIP_MULT, -1.6 * current_atr * PIP_MULT]

        entries = []
        for offset_pips in tranche_pips:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        h1_after = h1[h1.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(121, len(h1_after))):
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
        trail_stop = avg_entry - 10 / PIP_MULT

        hit = False
        pnl = 0
        for j in range(1, min(21, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]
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
                trail_stop = avg_entry + (peak_fav - 10) / PIP_MULT
            if not scaled_out and close_fav >= 30:
                first_pnl = 30 * 0.5
                scaled_out = True

        if not hit:
            last = h4.iloc[min(sig_idx + 1 + 20, len(h4) - 1)]
            pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / 3)

        trades.append(pnl > 0)

    # Find max consecutive losses
    max_consec_loss = 0
    current_consec = 0
    for win in trades:
        if not win:
            current_consec += 1
            max_consec_loss = max(max_consec_loss, current_consec)
        else:
            current_consec = 0

    print(f"  Total trades: {len(trades)}")
    print(f"  Win rate: {sum(trades)/len(trades)*100:.1f}%")
    print(f"  Max consecutive losses: {max_consec_loss}")

    # What's the probability of N consecutive losses?
    loss_rate = 1 - sum(trades)/len(trades)
    for n in range(1, 15):
        prob = loss_rate ** n * 100
        if prob > 0.01:
            print(f"  P({n} consecutive losses): {prob:.2f}%")

    # ===== TEST 8: Conservative vs Aggressive ATR =====
    print(f"\n{'='*60}")
    print("TEST 8: Conservative vs Aggressive ATR (with realistic conditions)")
    print(f"{'='*60}")

    for m2, m3 in [(0.3, 0.6), (0.5, 1.0), (0.8, 1.6), (1.2, 2.0), (1.5, 2.4), (2.0, 3.0)]:
        # Ideal
        r_ideal = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                      use_atr=True, atr_m2=m2, atr_m3=m3,
                                      slippage_pips=0, extra_spread=0, execution_delay_bars=0)
        # Realistic
        r_real = simulate_realistic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                     use_atr=True, atr_m2=m2, atr_m3=m3,
                                     slippage_pips=1, extra_spread=0.5, execution_delay_bars=0)
        if r_ideal and r_real:
            degradation = r_real['avg_pnl'] - r_ideal['avg_pnl']
            print(f"  ATR {m2}/{m3}: Ideal={r_ideal['avg_pnl']:+.2f} | Realistic={r_real['avg_pnl']:+.2f} | Degradation={degradation:+.2f}")

    # Save
    out_path = Path("results/reality_check.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with open(out_path, 'w') as f:
        json.dump({
            'max_consecutive_losses': max_consec_loss,
            'total_trades': len(trades),
            'win_rate': sum(trades)/len(trades)*100,
        }, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
