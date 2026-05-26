"""
Multi-pair H1 CSV data loader.
Pairs with 100K rows: EUR/JPY, AUD/JPY, USD/JPY
Pairs with ~6K rows (fallback): GBP/JPY, others
"""
import os
import pandas as pd
import numpy as np

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'data')

PAIR_FILES = {
    'EUR/JPY': ('EURJPY/EURJPY60.csv', 'EURJPY/EURJPY-H1.csv'),
    'GBP/JPY': ('GBPJPY/GBPJPY60.csv', 'GBPJPY/GBPJPY-H1.csv'),
    'AUD/JPY': ('AUDJPY/AUDJPY60.csv', 'AUDJPY/AUDJPY-H1.csv'),
    'USD/JPY': ('USDJPY/USDJPY60.csv', 'USDJPY/USDJPY-H1.csv'),
}

_backtest_data_cache = {}
_M5_CACHE = {}


def load_pair_h1(pair):
    if pair in _backtest_data_cache:
        return _backtest_data_cache[pair].copy()

    if pair not in PAIR_FILES:
        raise ValueError(f"No H1 data configured for {pair}")

    primary, fallback = PAIR_FILES[pair]
    csv_path = os.path.join(DATA_DIR, primary)
    if not os.path.exists(csv_path):
        csv_path = os.path.join(DATA_DIR, fallback)
        if not os.path.exists(csv_path):
            raise FileNotFoundError(f"No H1 data found for {pair} at {primary} or {fallback}")

    try:
        df = pd.read_csv(csv_path, sep='\t', header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])
    except Exception:
        df = pd.read_csv(csv_path, header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])

    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    df = df.sort_values('datetime').reset_index(drop=True)
    df['pair'] = pair

    _backtest_data_cache[pair] = df.copy()
    return df


def load_all_pairs(pairs=None, start_date=None, end_date=None):
    if pairs is None:
        pairs = list(PAIR_FILES.keys())
    data = {}

    for pair in pairs:
        df = load_pair_h1(pair)
        if start_date:
            df = df[df['datetime'] >= pd.Timestamp(start_date)]
        if end_date:
            df = df[df['datetime'] <= pd.Timestamp(end_date)]
        df = df.set_index('datetime')
        data[pair] = df

    # Find common date range across all pairs
    all_starts = [d.index.min() for d in data.values()]
    all_ends = [d.index.max() for d in data.values()]
    common_start = max(all_starts)
    common_end = min(all_ends)

    # Slice each pair to common range
    for pair in data:
        data[pair] = data[pair].loc[common_start:common_end].sort_index()
        data[pair]['pair'] = pair
        data[pair] = data[pair].reset_index()

    common_idx = data[pairs[0]]['datetime'] if pairs else pd.Index([])

    return data, common_idx


def load_h4_for_pair(pair):
    pair_files = PAIR_FILES.get(pair, ('', ''))
    primary_h4 = pair_files[0].replace('60.csv', '240.csv').replace('-H1.csv', '-H4.csv')
    csv_path = os.path.join(DATA_DIR, primary_h4)
    if not os.path.exists(csv_path):
        fallback_h4 = pair_files[1].replace('-H1.csv', '-H4.csv')
        csv_path = os.path.join(DATA_DIR, fallback_h4)
    if not os.path.exists(csv_path):
        return None
    df = pd.read_csv(csv_path, sep='\t', header=None,
                     names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                     parse_dates=['datetime'])
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    df = df.sort_values('datetime').reset_index(drop=True)
    return df


def load_pair_m5(pair):
    """Load M5 data for a single pair (no cache)."""
    if pair not in PAIR_FILES:
        raise ValueError(f"No data configured for {pair}")
    primary_h1, fallback_h1 = PAIR_FILES[pair]
    base = os.path.dirname(primary_h1)
    m5_name = os.path.basename(primary_h1).replace('60', '5')
    csv_path = os.path.join(DATA_DIR, base, m5_name)
    if not os.path.exists(csv_path):
        m5_name = os.path.basename(fallback_h1).replace('-H1', '-M5')
        csv_path = os.path.join(DATA_DIR, base, m5_name)
        if not os.path.exists(csv_path):
            return None
    try:
        df = pd.read_csv(csv_path, sep='\t', header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])
    except Exception:
        df = pd.read_csv(csv_path, header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    df = df.sort_values('datetime').reset_index(drop=True)
    return df


def load_m5_for_pair(pair):
    """Load M5 data with caching. Returns DataFrame indexed by datetime."""
    if pair in _M5_CACHE:
        return _M5_CACHE[pair].copy()
    df = load_pair_m5(pair)
    if df is not None:
        df = df.set_index('datetime')
    _M5_CACHE[pair] = df.copy() if df is not None else None
    return df


def load_h1_for_pair(pair):
    """Load H1 data with no cache override."""
    return load_pair_h1(pair)


def get_data_summary(pairs=None):
    if pairs is None:
        pairs = list(PAIR_FILES.keys())
    summary = {}
    for pair in pairs:
        df = load_pair_h1(pair)
        summary[pair] = {
            'bars': len(df),
            'start': str(df['datetime'].iloc[0]),
            'end': str(df['datetime'].iloc[-1]),
            'years': round((df['datetime'].iloc[-1] - df['datetime'].iloc[0]).days / 365.25, 1),
        }
    return summary
