#!/usr/bin/env python3
"""Debug: Check why no signals are generated"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA_DIR = Path("statistical_arbitrage/data")

def load_data(pair):
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    d1_path = DATA_DIR / pair / "ohlcv" / f"{pair}-D1-COMBINED.csv"

    h4_raw = pd.read_csv(h4_path)
    d1_raw = pd.read_csv(d1_path)

    cols = list(h4_raw.columns)
    h4 = pd.DataFrame()
    h4['datetime'] = pd.to_datetime(h4_raw[cols[0]])
    h4['open'] = h4_raw[cols[1]].astype(float)
    h4['high'] = h4_raw[cols[3]].astype(float)
    h4['low'] = h4_raw[cols[5]].astype(float)
    h4['close'] = h4_raw[cols[7]].astype(float)
    h4['volume'] = h4_raw[cols[8]].astype(float)
    h4.set_index('datetime', inplace=True)

    d1 = pd.DataFrame()
    d1['datetime'] = pd.to_datetime(d1_raw[cols[0]])
    d1['open'] = d1_raw[cols[1]].astype(float)
    d1['high'] = d1_raw[cols[3]].astype(float)
    d1['low'] = d1_raw[cols[5]].astype(float)
    d1['close'] = d1_raw[cols[7]].astype(float)
    d1['volume'] = d1_raw[cols[8]].astype(float)
    d1.set_index('datetime', inplace=True)

    return h4, d1


def compute_rsi(closes, period=14):
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def compute_d1_trend(d1_df, lookback=3):
    closes = d1_df['close'].values
    trends = np.full(len(closes), 0)
    for i in range(lookback, len(closes)):
        segment = closes[i - lookback:i + 1]
        if all(segment[j] < segment[j + 1] for j in range(len(segment) - 1)):
            trends[i] = 1
        elif all(segment[j] > segment[j + 1] for j in range(len(segment) - 1)):
            trends[i] = -1
    return pd.Series(trends, index=d1_df.index)


h4, d1 = load_data('GBPUSD')
print(f"H4 shape: {h4.shape}")
print(f"D1 shape: {d1.shape}")
print(f"H4 date range: {h4.index[0]} to {h4.index[-1]}")
print(f"D1 date range: {d1.index[0]} to {d1.index[-1]}")

# Compute RSI
rsi = compute_rsi(h4['close'].values, period=14)
print(f"\nRSI stats:")
print(f"  Min: {rsi.min():.2f}")
print(f"  Max: {rsi.max():.2f}")
print(f"  Mean: {rsi.mean():.2f}")
print(f"  RSI < 30: {(rsi < 30).sum()}")
print(f"  RSI > 70: {(rsi > 70).sum()}")

# Compute D1 trend
d1_trend = compute_d1_trend(d1)
print(f"\nD1 trend distribution:")
print(f"  UP (1):    {(d1_trend == 1).sum()}")
print(f"  DOWN (-1): {(d1_trend == -1).sum()}")
print(f"  NEUTRAL (0): {(d1_trend == 0).sum()}")

# Align D1 trend to H4
d1_aligned = d1_trend.reindex(h4.index, method='ffill').fillna(0).values
print(f"\nD1 aligned to H4:")
print(f"  UP (1):    {(d1_aligned == 1).sum()}")
print(f"  DOWN (-1): {(d1_aligned == -1).sum()}")
print(f"  NEUTRAL (0): {(d1_aligned == 0).sum()}")

# Check signals
signals_long = (rsi.shift(1) < 30) & (d1_aligned == 1)
signals_short = (rsi.shift(1) > 70) & (d1_aligned == -1)
print(f"\nSignals:")
print(f"  LONG signals:  {signals_long.sum()}")
print(f"  SHORT signals: {signals_short.sum()}")

# Check individual conditions
rsi_oversold = (rsi.shift(1) < 30).sum()
rsi_overbought = (rsi.shift(1) > 70).sum()
d1_up = (d1_aligned == 1).sum()
d1_down = (d1_aligned == -1).sum()

print(f"\nIndividual conditions:")
print(f"  RSI < 30: {rsi_oversold}")
print(f"  RSI > 70: {rsi_overbought}")
print(f"  D1 UP: {d1_up}")
print(f"  D1 DOWN: {d1_down}")

# Check overlap
print(f"\nOverlap analysis:")
print(f"  RSI<30 AND D1=UP: {signals_long.sum()}")
print(f"  RSI>70 AND D1=DOWN: {signals_short.sum()}")

# Show some RSI<30 timestamps
rsi_low_idx = rsi[rsi < 30].index
print(f"\nTimestamps where RSI < 30:")
for idx in rsi_low_idx[:10]:
    h4_idx = h4.index.get_loc(idx)
    d1_val = d1_aligned[h4_idx]
    print(f"  {idx}: RSI={rsi.loc[idx]:.2f}, D1_trend={d1_val}")
