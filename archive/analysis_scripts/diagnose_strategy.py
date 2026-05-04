#!/usr/bin/env python3
"""
DIAGNOSE: What's wrong with the RSI + DXY strategy?

We have 30-50 pips daily range but only +2.54 pips/trade expectancy.
Let's find out WHY.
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


def load_usdjpy_h4():
    path = Path("data/USDJPY/USDJPY240.csv")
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


def analyze_price_paths(h4, rsi, dxy_aligned, dxy_sma10, max_bars=20):
    """
    For each RSI extreme signal, track what price actually does:
    - MFE: Max Favorable Excursion
    - MAE: Max Adverse Excursion
    - Does price reverse immediately or continue against us?
    - How many bars before reversal?
    """
    signals = []

    for i in range(11, len(h4)):
        prev_rsi = rsi.iloc[i-1]
        dxy_val = dxy_aligned.iloc[i-1]
        dxy_ma = dxy_sma10.iloc[i-1]

        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue

        # Check DXY filter
        dxy_confirms = True
        if prev_rsi < 30 and dxy_val < dxy_ma:
            dxy_confirms = False
        if prev_rsi > 70 and dxy_val > dxy_ma:
            dxy_confirms = False

        if not ((prev_rsi < 30 or prev_rsi > 70) and dxy_confirms):
            continue

        is_long = prev_rsi < 30
        entry_price = h4.iloc[i + 1]['open'] if i + 1 < len(h4) else None
        if entry_price is None:
            continue

        eff_entry = entry_price + SPREAD / PIP_MULT if is_long else entry_price - SPREAD / PIP_MULT

        # Track price path
        mfe = 0
        mae = 0
        bars_to_mfe = 0
        bars_to_mae = 0
        first_red_bars = 0
        first_green_bars = 0

        for j in range(1, min(max_bars + 1, len(h4) - i - 1)):
            bar = h4.iloc[i + 1 + j]
            if is_long:
                fav = (bar['high'] - eff_entry) * PIP_MULT
                adv = (eff_entry - bar['low']) * PIP_MULT
            else:
                fav = (eff_entry - bar['low']) * PIP_MULT
                adv = (bar['high'] - eff_entry) * PIP_MULT

            if fav > mfe:
                mfe = fav
                bars_to_mfe = j
            if adv > mae:
                mae = adv
                bars_to_mae = j

            # Count consecutive bars against us at start
            if is_long:
                bar_move = (bar['close'] - eff_entry) * PIP_MULT
            else:
                bar_move = (eff_entry - bar['close']) * PIP_MULT

            if first_green_bars == 0 and bar_move < 0:
                first_red_bars += 1
            elif first_green_bars == 0 and bar_move > 0:
                first_green_bars = j

        signals.append({
            'rsi': prev_rsi,
            'direction': 'LONG' if is_long else 'SHORT',
            'entry': entry_price,
            'mfe': mfe,
            'mae': mae,
            'bars_to_mfe': bars_to_mfe,
            'bars_to_mae': bars_to_mae,
            'first_red_bars': first_red_bars,
            'first_green_bars': first_green_bars if first_green_bars > 0 else max_bars,
            'net_at_end': (h4.iloc[min(i+1+max_bars, len(h4)-1)]['close'] - eff_entry) * PIP_MULT if is_long
                          else (eff_entry - h4.iloc[min(i+1+max_bars, len(h4)-1)]['close']) * PIP_MULT,
        })

    return pd.DataFrame(signals)


def main():
    print("=" * 80)
    print("DIAGNOSIS: What's Wrong With RSI + DXY Strategy?")
    print("=" * 80)

    h4 = load_usdjpy_h4()
    rsi = compute_rsi(h4['close'], 14)

    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    print(f"\nData: {len(h4)} H4 bars, {h4.index[0]} to {h4.index[-1]}")

    # ===== ANALYSIS 1: Price Paths =====
    print(f"\n{'='*60}")
    print("ANALYSIS 1: What happens AFTER RSI extreme + DXY confirms?")
    print(f"{'='*60}")

    paths = analyze_price_paths(h4, rsi, dxy_aligned, dxy_sma10, max_bars=20)

    print(f"\nTotal signals: {len(paths)}")
    print(f"  LONG: {(paths['direction'] == 'LONG').sum()}")
    print(f"  SHORT: {(paths['direction'] == 'SHORT').sum()}")

    print(f"\n--- Max Favorable Excursion (MFE) ---")
    print(f"  Mean: {paths['mfe'].mean():.1f} pips")
    print(f"  Median: {paths['mfe'].median():.1f} pips")
    print(f"  % reaching 10+ pips: {(paths['mfe'] >= 10).sum() / len(paths) * 100:.1f}%")
    print(f"  % reaching 20+ pips: {(paths['mfe'] >= 20).sum() / len(paths) * 100:.1f}%")
    print(f"  % reaching 30+ pips: {(paths['mfe'] >= 30).sum() / len(paths) * 100:.1f}%")
    print(f"  % reaching 50+ pips: {(paths['mfe'] >= 50).sum() / len(paths) * 100:.1f}%")

    print(f"\n--- Max Adverse Excursion (MAE) ---")
    print(f"  Mean: {paths['mae'].mean():.1f} pips")
    print(f"  Median: {paths['mae'].median():.1f} pips")
    print(f"  % hitting 10+ pips against: {(paths['mae'] >= 10).sum() / len(paths) * 100:.1f}%")
    print(f"  % hitting 20+ pips against: {(paths['mae'] >= 20).sum() / len(paths) * 100:.1f}%")

    print(f"\n--- Timing: When does the move happen? ---")
    print(f"  Avg bars to MFE: {paths['bars_to_mfe'].mean():.1f}")
    print(f"  Median bars to MFE: {paths['bars_to_mfe'].median():.1f}")
    print(f"  Avg bars to MAE: {paths['bars_to_mae'].mean():.1f}")
    print(f"  Median bars to MAE: {paths['bars_to_mae'].median():.1f}")

    print(f"\n--- First move direction ---")
    print(f"  % that go AGAINST us first (1+ red bars): {(paths['first_red_bars'] >= 1).sum() / len(paths) * 100:.1f}%")
    print(f"  % that go WITH us first (green before red): {(paths['first_green_bars'] <= paths['first_red_bars']).sum() / len(paths) * 100:.1f}%")
    print(f"  Avg first red bars: {paths['first_red_bars'].mean():.1f}")
    print(f"  Avg first green bars: {paths['first_green_bars'].mean():.1f}")

    # ===== ANALYSIS 2: RSI Depth vs Outcome =====
    print(f"\n{'='*60}")
    print("ANALYSIS 2: Does MORE extreme RSI = better results?")
    print(f"{'='*60}")

    for rsi_range in [(0, 20), (20, 25), (25, 30), (70, 75), (75, 80), (80, 100)]:
        if rsi_range[1] <= 50:
            subset = paths[(paths['rsi'] >= rsi_range[0]) & (paths['rsi'] < rsi_range[1])]
        else:
            subset = paths[(paths['rsi'] > rsi_range[0]) & (paths['rsi'] <= rsi_range[1])]

        if len(subset) > 10:
            print(f"  RSI {'<=' if rsi_range[1] <= 50 else '>'}{rsi_range[1] if rsi_range[1] <= 50 else rsi_range[0]}: "
                  f"N={len(subset):4d}, MFE={subset['mfe'].mean():.1f}, MAE={subset['mae'].mean():.1f}, "
                  f"Net={subset['net_at_end'].mean():+.1f}")

    # ===== ANALYSIS 3: Daily Range Analysis =====
    print(f"\n{'='*60}")
    print("ANALYSIS 3: What's the actual daily range at signal time?")
    print(f"{'='*60}")

    # Get daily ranges
    h4['date'] = h4.index.date
    daily_ranges = h4.groupby('date').agg(
        daily_high=('high', 'max'),
        daily_low=('low', 'min'),
    )
    daily_ranges['range_pips'] = (daily_ranges['daily_high'] - daily_ranges['daily_low']) * PIP_MULT

    print(f"  Mean daily range: {daily_ranges['range_pips'].mean():.1f} pips")
    print(f"  Median daily range: {daily_ranges['range_pips'].median():.1f} pips")

    # What range do we get on signal days?
    signal_dates = paths.index.map(lambda i: h4.iloc[i + 1].name.date() if i + 1 < len(h4) else None)
    # This is complex, let's simplify

    # ===== ANALYSIS 4: The Core Problem - Entry Timing =====
    print(f"\n{'='*60}")
    print("ANALYSIS 4: The Core Problem - Entry Timing")
    print(f"{'='*60}")

    print(f"\n  When we enter at NEXT bar open after RSI extreme:")
    print(f"  - {paths['first_red_bars'].mean():.1f} bars go against us on average FIRST")
    print(f"  - {paths['first_green_bars'].mean():.1f} bars before we see profit")
    print(f"  - {paths['mae'].mean():.1f} pips adverse before any favorable move")

    print(f"\n  This means: We enter, price CONTINUES against us (momentum),")
    print(f"  then eventually reverses. But by then our SL is hit or we're deep in red.")

    # ===== ANALYSIS 5: What if we waited for confirmation? =====
    print(f"\n{'='*60}")
    print("ANALYSIS 5: What if we waited for price to confirm reversal?")
    print(f"{'='*60}")

    # Simulate: wait 1 bar after signal, enter at bar 2 open
    delayed_paths = []
    for i in range(12, len(h4)):
        prev_rsi = rsi.iloc[i-2]  # RSI was extreme 2 bars ago
        dxy_val = dxy_aligned.iloc[i-2]
        dxy_ma = dxy_sma10.iloc[i-2]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue

        dxy_confirms = True
        if prev_rsi < 30 and dxy_val < dxy_ma:
            dxy_confirms = False
        if prev_rsi > 70 and dxy_val > dxy_ma:
            dxy_confirms = False

        if not ((prev_rsi < 30 or prev_rsi > 70) and dxy_confirms):
            continue

        is_long = prev_rsi < 30
        entry_price = h4.iloc[i + 1]['open'] if i + 1 < len(h4) else None
        if entry_price is None:
            continue

        eff_entry = entry_price + SPREAD / PIP_MULT if is_long else entry_price - SPREAD / PIP_MULT

        mfe = 0
        mae = 0
        for j in range(1, min(21, len(h4) - i - 1)):
            bar = h4.iloc[i + 1 + j]
            if is_long:
                fav = (bar['high'] - eff_entry) * PIP_MULT
                adv = (eff_entry - bar['low']) * PIP_MULT
            else:
                fav = (eff_entry - bar['low']) * PIP_MULT
                adv = (bar['high'] - eff_entry) * PIP_MULT
            if fav > mfe:
                mfe = fav
            if adv > mae:
                mae = adv

        delayed_paths.append({'mfe': mfe, 'mae': mae, 'direction': 'LONG' if is_long else 'SHORT'})

    if delayed_paths:
        dp = pd.DataFrame(delayed_paths)
        print(f"\n  Waiting 1 extra bar (enter at bar 2 open):")
        print(f"  Signals: {len(dp)}")
        print(f"  Mean MFE: {dp['mfe'].mean():.1f} pips")
        print(f"  Mean MAE: {dp['mae'].mean():.1f} pips")

    # ===== ANALYSIS 6: What if we used LIMIT orders at better prices? =====
    print(f"\n{'='*60}")
    print("ANALYSIS 6: What if we used LIMIT orders (enter at pullback)?")
    print(f"{'='*60}")

    # Simulate: enter at 5 pips better than market
    limit_paths = []
    for i in range(11, len(h4)):
        prev_rsi = rsi.iloc[i-1]
        dxy_val = dxy_aligned.iloc[i-1]
        dxy_ma = dxy_sma10.iloc[i-1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue

        dxy_confirms = True
        if prev_rsi < 30 and dxy_val < dxy_ma:
            dxy_confirms = False
        if prev_rsi > 70 and dxy_val > dxy_ma:
            dxy_confirms = False

        if not ((prev_rsi < 30 or prev_rsi > 70) and dxy_confirms):
            continue

        is_long = prev_rsi < 30
        market_price = h4.iloc[i + 1]['open'] if i + 1 < len(h4) else None
        if market_price is None:
            continue

        # Limit order: 5 pips better
        if is_long:
            limit_price = market_price - 5 / PIP_MULT
        else:
            limit_price = market_price + 5 / PIP_MULT

        # Check if limit gets filled
        filled = False
        fill_idx = None
        for j in range(1, min(6, len(h4) - i - 1)):
            bar = h4.iloc[i + 1 + j]
            if is_long and bar['low'] <= limit_price:
                filled = True
                fill_idx = j
                break
            if not is_long and bar['high'] >= limit_price:
                filled = True
                fill_idx = j
                break

        if not filled:
            continue

        eff_entry = limit_price + SPREAD / PIP_MULT if is_long else limit_price - SPREAD / PIP_MULT

        mfe = 0
        mae = 0
        for j in range(1, min(21, len(h4) - i - fill_idx - 1)):
            bar = h4.iloc[i + 1 + fill_idx + j]
            if is_long:
                fav = (bar['high'] - eff_entry) * PIP_MULT
                adv = (eff_entry - bar['low']) * PIP_MULT
            else:
                fav = (eff_entry - bar['low']) * PIP_MULT
                adv = (bar['high'] - eff_entry) * PIP_MULT
            if fav > mfe:
                mfe = fav
            if adv > mae:
                mae = adv

        limit_paths.append({'mfe': mfe, 'mae': mae, 'filled': True})

    if limit_paths:
        lp = pd.DataFrame(limit_paths)
        print(f"\n  Limit order 5 pips better:")
        print(f"  Signals filled: {len(lp)}/{len(paths)} ({len(lp)/len(paths)*100:.1f}%)")
        print(f"  Mean MFE: {lp['mfe'].mean():.1f} pips")
        print(f"  Mean MAE: {lp['mae'].mean():.1f} pips")
        print(f"  MFE-MAE (edge): {lp['mfe'].mean() - lp['mae'].mean():+.1f} pips")

    # ===== SAVE =====
    out_path = Path("results/diagnosis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        'total_signals': len(paths),
        'mfe_mean': paths['mfe'].mean(),
        'mfe_median': paths['mfe'].median(),
        'mae_mean': paths['mae'].mean(),
        'mae_median': paths['mae'].median(),
        'bars_to_mfe_mean': paths['bars_to_mfe'].mean(),
        'bars_to_mae_mean': paths['bars_to_mae'].mean(),
        'first_red_bars_mean': paths['first_red_bars'].mean(),
        'first_green_bars_mean': paths['first_green_bars'].mean(),
        'pct_reach_10_pips': (paths['mfe'] >= 10).sum() / len(paths) * 100,
        'pct_reach_20_pips': (paths['mfe'] >= 20).sum() / len(paths) * 100,
        'pct_reach_30_pips': (paths['mfe'] >= 30).sum() / len(paths) * 100,
        'pct_reach_50_pips': (paths['mfe'] >= 50).sum() / len(paths) * 100,
        'pct_hit_10_against': (paths['mae'] >= 10).sum() / len(paths) * 100,
        'pct_hit_20_against': (paths['mae'] >= 20).sum() / len(paths) * 100,
    }
    with open(out_path, 'w') as f:
        json.dump(summary, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
