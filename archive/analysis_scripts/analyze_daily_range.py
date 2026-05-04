#!/usr/bin/env python3
"""Analyze actual daily price range - how many pips can realistically be captured?"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA_DIR = Path("statistical_arbitrage/data")

def load_d1(pair):
    d1_path = DATA_DIR / pair / "ohlcv" / f"{pair}-D1-COMBINED.csv"
    raw = pd.read_csv(d1_path)
    cols = list(raw.columns)
    df = pd.DataFrame()
    df['open'] = raw[cols[1]].astype(float)
    df['high'] = raw[cols[3]].astype(float)
    df['low'] = raw[cols[5]].astype(float)
    df['close'] = raw[cols[7]].astype(float)
    df.index = pd.to_datetime(raw[cols[0]])
    df.sort_index(inplace=True)
    return df

def analyze_daily_range(pair):
    pip_mult = 100 if 'JPY' in pair else 10000
    df = load_d1(pair)

    # Daily range (high - low)
    df['range_pips'] = (df['high'] - df['low']) * pip_mult

    # Daily body (close - open, absolute)
    df['body_pips'] = abs(df['close'] - df['open']) * pip_mult

    # Directional move from open to high (for LONG potential)
    df['up_move'] = (df['high'] - df['open']) * pip_mult

    # Directional move from open to low (for SHORT potential)
    df['down_move'] = (df['open'] - df['low']) * pip_mult

    print(f"\n{'='*70}")
    print(f"{pair} - DAILY RANGE ANALYSIS ({len(df)} days)")
    print(f"{'='*70}")

    print(f"\n  Daily Range (High - Low):")
    print(f"    Mean:   {df['range_pips'].mean():.1f} pips")
    print(f"    Median: {df['range_pips'].median():.1f} pips")
    print(f"    Min:    {df['range_pips'].min():.1f} pips")
    print(f"    Max:    {df['range_pips'].max():.1f} pips")
    print(f"    25th:   {df['range_pips'].quantile(0.25):.1f} pips")
    print(f"    75th:   {df['range_pips'].quantile(0.75):.1f} pips")

    print(f"\n  Daily Body (|Close - Open|):")
    print(f"    Mean:   {df['body_pips'].mean():.1f} pips")
    print(f"    Median: {df['body_pips'].median():.1f} pips")

    print(f"\n  Up Move (High - Open):")
    print(f"    Mean:   {df['up_move'].mean():.1f} pips")
    print(f"    Median: {df['up_move'].median():.1f} pips")

    print(f"\n  Down Move (Open - Low):")
    print(f"    Mean:   {df['down_move'].mean():.1f} pips")
    print(f"    Median: {df['down_move'].median():.1f} pips")

    # What % of days have range >= X pips?
    thresholds = [10, 20, 30, 40, 50, 60, 70, 80, 100]
    print(f"\n  % of days with range >= X pips:")
    for t in thresholds:
        pct = (df['range_pips'] >= t).sum() / len(df) * 100
        print(f"    >= {t:3d} pips: {pct:.1f}%")

    # What % of days have up_move >= X (for LONG trades)?
    print(f"\n  % of days with up move >= X pips (LONG potential):")
    for t in thresholds:
        pct = (df['up_move'] >= t).sum() / len(df) * 100
        print(f"    >= {t:3d} pips: {pct:.1f}%")

    # What % of days have down_move >= X (for SHORT trades)?
    print(f"\n  % of days with down move >= X pips (SHORT potential):")
    for t in thresholds:
        pct = (df['down_move'] >= t).sum() / len(df) * 100
        print(f"    >= {t:3d} pips: {pct:.1f}%")

    # H4-level analysis: how many H4 bars in a typical day?
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    h4_raw = pd.read_csv(h4_path)
    cols = list(h4_raw.columns)
    h4 = pd.DataFrame()
    h4['open'] = h4_raw[cols[1]].astype(float)
    h4['high'] = h4_raw[cols[3]].astype(float)
    h4['low'] = h4_raw[cols[5]].astype(float)
    h4['close'] = h4_raw[cols[7]].astype(float)
    h4.index = pd.to_datetime(h4_raw[cols[0]])
    h4.sort_index(inplace=True)

    h4['range_pips'] = (h4['high'] - h4['low']) * pip_mult

    print(f"\n  H4 Bar Range (High - Low):")
    print(f"    Mean:   {h4['range_pips'].mean():.1f} pips")
    print(f"    Median: {h4['range_pips'].median():.1f} pips")
    print(f"    90th:   {h4['range_pips'].quantile(0.90):.1f} pips")
    print(f"    Max:    {h4['range_pips'].max():.1f} pips")

    # % of H4 bars with range >= X
    h4_thresholds = [5, 10, 15, 20, 25, 30, 40, 50]
    print(f"\n  % of H4 bars with range >= X pips:")
    for t in h4_thresholds:
        pct = (h4['range_pips'] >= t).sum() / len(h4) * 100
        print(f"    >= {t:3d} pips: {pct:.1f}%")

    return df, h4


def main():
    for pair in ['GBPUSD', 'USDJPY']:
        analyze_daily_range(pair)

    print(f"\n{'='*70}")
    print("REALITY CHECK: Can TP=50 be achieved?")
    print(f"{'='*70}")
    print("""
  TP=50 means you need price to move 50 pips in your favor
  BEFORE it moves 5 pips against you.

  This is a 10:1 reward-to-risk ratio.
  It requires catching a significant directional move.

  Key question: After an RSI extreme signal, does price typically
  move 50 pips in one direction before pulling back 5 pips?

  Answer: Usually NO. RSI extremes often mean:
  - Price is at a local reversal point
  - The move back is often a bounce, not a 50-pip trend
  - A 5-pip SL would get stopped out by normal noise

  The HIGH expectancy of TP=50/SL=5 comes from rare big winners,
  but 80% of trades are small losses. This works mathematically
  but is psychologically brutal and execution-risky (slippage on SL).
""")


if __name__ == '__main__':
    main()
