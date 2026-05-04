#!/usr/bin/env python3
"""
TP/SL Optimization - Exhaustive Grid Search
Tests all TP/SL combinations on H4 RSI strategy.

Two phases:
1. Optimize on RSI extreme signals only (no D1 filter) - hundreds of trades
2. Validate best combos with D1 trend confirmation applied
"""

import pandas as pd
import numpy as np
from itertools import product
from pathlib import Path
import json
import time

DATA_DIR = Path("statistical_arbitrage/data")

SPREAD = {
    'GBPUSD': 1.5,
    'USDJPY': 1.3,
}

PIP_MULTIPLIER = {
    'GBPUSD': 10000,
    'USDJPY': 100,
}


def load_data(pair):
    """Load H4 and D1 data"""
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    d1_path = DATA_DIR / pair / "ohlcv" / f"{pair}-D1-COMBINED.csv"

    h4_raw = pd.read_csv(h4_path)
    d1_raw = pd.read_csv(d1_path)

    cols = list(h4_raw.columns)
    h4 = pd.DataFrame()
    h4['open'] = h4_raw[cols[1]].astype(float)
    h4['high'] = h4_raw[cols[3]].astype(float)
    h4['low'] = h4_raw[cols[5]].astype(float)
    h4['close'] = h4_raw[cols[7]].astype(float)
    h4['volume'] = h4_raw[cols[8]].astype(float)
    h4.index = pd.to_datetime(h4_raw[cols[0]])
    h4.sort_index(inplace=True)

    d1 = pd.DataFrame()
    d1['open'] = d1_raw[cols[1]].astype(float)
    d1['high'] = d1_raw[cols[3]].astype(float)
    d1['low'] = d1_raw[cols[5]].astype(float)
    d1['close'] = d1_raw[cols[7]].astype(float)
    d1['volume'] = d1_raw[cols[8]].astype(float)
    d1.index = pd.to_datetime(d1_raw[cols[0]])
    d1.sort_index(inplace=True)

    return h4, d1


def compute_rsi(closes, period=14):
    """Compute RSI using SMA method"""
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def simulate_trades(h4, rsi, tp_pips, sl_pips, spread_pips, pip_mult,
                    signal_mask=None, max_bars=100):
    """
    Simulate trades with fixed TP/SL on H4 data.
    
    Entry: next bar open after signal
    Exit: TP or SL hit (checked via high/low of subsequent bars)
    Spread accounted for on entry.
    
    signal_mask: boolean array, True = trade signal. If None, use all RSI extremes.
    """
    if signal_mask is None:
        # Default: RSI extremes only
        signal_mask = (rsi.shift(1) < 30) | (rsi.shift(1) > 70)

    trades = []
    used_indices = set()

    for sig_idx in range(len(h4)):
        if sig_idx in used_indices:
            continue
        if not signal_mask.iloc[sig_idx] if hasattr(signal_mask, 'iloc') else not signal_mask[sig_idx]:
            continue

        # Determine direction
        prev_rsi = rsi.iloc[sig_idx] if hasattr(rsi, 'iloc') else rsi[sig_idx]
        is_long = prev_rsi < 30

        # Entry at NEXT bar open
        if sig_idx + 1 >= len(h4):
            continue

        entry_price = h4.iloc[sig_idx + 1]['open']

        # Adjust for spread (pay spread on entry)
        if is_long:
            effective_entry = entry_price + spread_pips / pip_mult
            tp_price = effective_entry + tp_pips / pip_mult
            sl_price = effective_entry - sl_pips / pip_mult
        else:
            effective_entry = entry_price - spread_pips / pip_mult
            tp_price = effective_entry - tp_pips / pip_mult
            sl_price = effective_entry + sl_pips / pip_mult

        # Walk forward checking bars for TP/SL hit
        hit = False
        bars_to_exit = 0
        result = None

        for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]
            bars_to_exit = j

            if is_long:
                if bar['high'] >= tp_price:
                    result = 'TP'
                    hit = True
                    break
                if bar['low'] <= sl_price:
                    result = 'SL'
                    hit = True
                    break
            else:
                if bar['low'] <= tp_price:
                    result = 'TP'
                    hit = True
                    break
                if bar['high'] >= sl_price:
                    result = 'SL'
                    hit = True
                    break

        if hit:
            pnl_pips = tp_pips if result == 'TP' else -sl_pips
            trades.append({
                'result': result,
                'pnl_pips': pnl_pips,
                'bars': bars_to_exit,
                'direction': 'LONG' if is_long else 'SHORT',
            })
            for k in range(sig_idx, sig_idx + 1 + bars_to_exit + 1):
                used_indices.add(k)

    if len(trades) == 0:
        return None

    wins = sum(1 for t in trades if t['result'] == 'TP')
    losses = sum(1 for t in trades if t['result'] == 'SL')
    total = len(trades)
    win_rate = wins / total * 100
    avg_pnl = sum(t['pnl_pips'] for t in trades) / total
    avg_bars = np.mean([t['bars'] for t in trades])

    gross_profit = sum(t['pnl_pips'] for t in trades if t['pnl_pips'] > 0)
    gross_loss = abs(sum(t['pnl_pips'] for t in trades if t['pnl_pips'] < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    long_trades = [t for t in trades if t['direction'] == 'LONG']
    short_trades = [t for t in trades if t['direction'] == 'SHORT']
    long_wr = sum(1 for t in long_trades if t['result'] == 'TP') / len(long_trades) * 100 if long_trades else 0
    short_wr = sum(1 for t in short_trades if t['result'] == 'TP') / len(short_trades) * 100 if short_trades else 0

    return {
        'tp': tp_pips,
        'sl': sl_pips,
        'total_trades': total,
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'avg_pnl_pips': avg_pnl,
        'avg_bars_to_exit': avg_bars,
        'profit_factor': profit_factor,
        'gross_profit': gross_profit,
        'gross_loss': gross_loss,
        'long_trades': len(long_trades),
        'short_trades': len(short_trades),
        'long_win_rate': long_wr,
        'short_win_rate': short_wr,
    }


def optimize_pair(h4, d1, pair):
    """Full TP/SL optimization for one pair"""
    pip_mult = PIP_MULTIPLIER[pair]
    spread = SPREAD[pair]

    rsi = compute_rsi(h4['close'].values, period=14)

    # D1 trend: close above/below SMA(20) - more signals than 3-bar consecutive
    d1_sma = d1['close'].rolling(window=20).mean()
    d1_trend = np.where(d1['close'] > d1_sma, 1, np.where(d1['close'] < d1_sma, -1, 0))
    d1_trend_series = pd.Series(d1_trend, index=d1.index)

    # Align D1 trend to H4 (forward fill)
    d1_aligned = d1_trend_series.reindex(h4.index, method='ffill').fillna(0)

    # Split data: 60% train, 40% test
    split_idx = int(len(h4) * 0.6)
    h4_train = h4.iloc[:split_idx]
    h4_test = h4.iloc[split_idx:]
    rsi_train = rsi.iloc[:split_idx]
    rsi_test = rsi.iloc[split_idx:]
    d1_train = d1_aligned.iloc[:split_idx]
    d1_test = d1_aligned.iloc[split_idx:]

    tp_values = [5, 8, 10, 12, 15, 20, 25, 30, 40, 50]
    sl_values = [5, 8, 10, 12, 15, 20, 25, 30, 40, 50]

    print(f"\n{'='*80}")
    print(f"{pair} - TP/SL OPTIMIZATION")
    print(f"{'='*80}")
    print(f"  H4 bars: {len(h4)} | Train: {len(h4_train)} | Test: {len(h4_test)}")
    print(f"  Spread: {spread} pips")
    print(f"  RSI < 30 (train): {(rsi_train.shift(1) < 30).sum()}")
    print(f"  RSI > 70 (train): {(rsi_train.shift(1) > 70).sum()}")
    print(f"  D1 UP (train): {(d1_train == 1).sum()}")
    print(f"  D1 DOWN (train): {(d1_train == -1).sum()}")

    # Phase 1: Optimize on RSI extremes only (no D1 filter) - TRAIN
    print(f"\n--- Phase 1: RSI Extremes Only (Training) ---")
    train_rsi_results = []
    for tp, sl in product(tp_values, sl_values):
        result = simulate_trades(h4_train, rsi_train, tp, sl, spread, pip_mult, max_bars=100)
        if result and result['total_trades'] >= 10:
            train_rsi_results.append(result)

    train_rsi_results.sort(key=lambda x: x['avg_pnl_pips'], reverse=True)
    print(f"  Valid combos: {len(train_rsi_results)}")
    print(f"  Top 10 (by expectancy):")
    for i, r in enumerate(train_rsi_results[:10]):
        print(f"    {i+1}. TP={r['tp']:2d}, SL={r['sl']:2d} | "
              f"Win%={r['win_rate']:5.1f} | Exp={r['avg_pnl_pips']:+6.2f} | "
              f"Trades={r['total_trades']:3d} | PF={r['profit_factor']:.2f}")

    # Phase 2: Validate top combos with D1 trend filter - TRAIN
    print(f"\n--- Phase 2: RSI + D1 Trend (Training) ---")
    train_d1_mask = (
        ((rsi_train.shift(1) < 30) & (d1_train == 1)) |
        ((rsi_train.shift(1) > 70) & (d1_train == -1))
    )

    train_d1_results = []
    for tp, sl in product(tp_values, sl_values):
        result = simulate_trades(h4_train, rsi_train, tp, sl, spread, pip_mult,
                                signal_mask=train_d1_mask, max_bars=100)
        if result and result['total_trades'] >= 3:
            train_d1_results.append(result)

    train_d1_results.sort(key=lambda x: x['avg_pnl_pips'], reverse=True)
    print(f"  Valid combos: {len(train_d1_results)}")
    if train_d1_results:
        print(f"  Top 10 (by expectancy):")
        for i, r in enumerate(train_d1_results[:10]):
            print(f"    {i+1}. TP={r['tp']:2d}, SL={r['sl']:2d} | "
                  f"Win%={r['win_rate']:5.1f} | Exp={r['avg_pnl_pips']:+6.2f} | "
                  f"Trades={r['total_trades']:3d} | PF={r['profit_factor']:.2f}")

    # Phase 3: Out-of-sample test - RSI extremes only
    print(f"\n--- Phase 3: RSI Extremes Only (Test/Out-of-Sample) ---")
    test_rsi_results = []
    for r in train_rsi_results[:20]:
        tp, sl = r['tp'], r['sl']
        result = simulate_trades(h4_test, rsi_test, tp, sl, spread, pip_mult, max_bars=100)
        if result:
            result['train_expectancy'] = r['avg_pnl_pips']
            result['train_win_rate'] = r['win_rate']
            test_rsi_results.append(result)

    test_rsi_results.sort(key=lambda x: x['avg_pnl_pips'], reverse=True)
    print(f"  Top 10 (by test expectancy):")
    for i, r in enumerate(test_rsi_results[:10]):
        deg = r['avg_pnl_pips'] - r['train_expectancy']
        print(f"    {i+1}. TP={r['tp']:2d}, SL={r['sl']:2d} | "
              f"Win%={r['win_rate']:5.1f} | Exp={r['avg_pnl_pips']:+6.2f} | "
              f"Trades={r['total_trades']:3d} | PF={r['profit_factor']:.2f} | "
              f"Deg: {deg:+.2f}")

    # Phase 4: Out-of-sample test - RSI + D1 trend
    print(f"\n--- Phase 4: RSI + D1 Trend (Test/Out-of-Sample) ---")
    test_d1_mask = (
        ((rsi_test.shift(1) < 30) & (d1_test == 1)) |
        ((rsi_test.shift(1) > 70) & (d1_test == -1))
    )

    test_d1_results = []
    for r in train_d1_results[:20] if train_d1_results else train_rsi_results[:20]:
        tp, sl = r['tp'], r['sl']
        result = simulate_trades(h4_test, rsi_test, tp, sl, spread, pip_mult,
                                signal_mask=test_d1_mask, max_bars=100)
        if result:
            result['train_expectancy'] = r['avg_pnl_pips']
            result['train_win_rate'] = r['win_rate']
            test_d1_results.append(result)

    test_d1_results.sort(key=lambda x: x['avg_pnl_pips'], reverse=True)
    if test_d1_results:
        print(f"  Top 10 (by test expectancy):")
        for i, r in enumerate(test_d1_results[:10]):
            deg = r['avg_pnl_pips'] - r['train_expectancy']
            print(f"    {i+1}. TP={r['tp']:2d}, SL={r['sl']:2d} | "
                  f"Win%={r['win_rate']:5.1f} | Exp={r['avg_pnl_pips']:+6.2f} | "
                  f"Trades={r['total_trades']:3d} | PF={r['profit_factor']:.2f} | "
                  f"Deg: {deg:+.2f}")
    else:
        print(f"  No valid trades on test set with D1 filter")

    best_rsi_train = train_rsi_results[0] if train_rsi_results else None
    best_rsi_test = test_rsi_results[0] if test_rsi_results else None
    best_d1_train = train_d1_results[0] if train_d1_results else None
    best_d1_test = test_d1_results[0] if test_d1_results else None

    return {
        'best_rsi_train': best_rsi_train,
        'best_rsi_test': best_rsi_test,
        'best_d1_train': best_d1_train,
        'best_d1_test': best_d1_test,
        'train_rsi_top10': train_rsi_results[:10],
        'test_rsi_top10': test_rsi_results[:10],
        'train_d1_top10': train_d1_results[:10] if train_d1_results else [],
        'test_d1_top10': test_d1_results[:10] if test_d1_results else [],
    }


def main():
    pairs = ['GBPUSD', 'USDJPY']
    all_results = {}

    for pair in pairs:
        print(f"\nLoading {pair} data...")
        h4, d1 = load_data(pair)
        print(f"  H4: {len(h4)} bars, D1: {len(d1)} bars")

        results = optimize_pair(h4, d1, pair)
        all_results[pair] = results

    # Final summary
    print(f"\n{'='*80}")
    print("FINAL SUMMARY")
    print(f"{'='*80}")

    for pair in pairs:
        r = all_results[pair]
        print(f"\n{pair}:")
        print(f"  RSI Only - Train: TP={r['best_rsi_train']['tp']}, SL={r['best_rsi_train']['sl']} | "
              f"Win%={r['best_rsi_train']['win_rate']:.1f} | Exp={r['best_rsi_train']['avg_pnl_pips']:+.2f} | "
              f"Trades={r['best_rsi_train']['total_trades']}")
        print(f"  RSI Only - Test:  TP={r['best_rsi_test']['tp']}, SL={r['best_rsi_test']['sl']} | "
              f"Win%={r['best_rsi_test']['win_rate']:.1f} | Exp={r['best_rsi_test']['avg_pnl_pips']:+.2f} | "
              f"Trades={r['best_rsi_test']['total_trades']}")
        if r['best_d1_train'] and r['best_d1_test']:
            print(f"  RSI+D1 - Train: TP={r['best_d1_train']['tp']}, SL={r['best_d1_train']['sl']} | "
                  f"Win%={r['best_d1_train']['win_rate']:.1f} | Exp={r['best_d1_train']['avg_pnl_pips']:+.2f} | "
                  f"Trades={r['best_d1_train']['total_trades']}")
            print(f"  RSI+D1 - Test:  TP={r['best_d1_test']['tp']}, SL={r['best_d1_test']['sl']} | "
                  f"Win%={r['best_d1_test']['win_rate']:.1f} | Exp={r['best_d1_test']['avg_pnl_pips']:+.2f} | "
                  f"Trades={r['best_d1_test']['total_trades']}")

    # Save
    output = {}
    for pair in pairs:
        r = all_results[pair]
        output[pair] = {
            'best_rsi_train': {k: v for k, v in r['best_rsi_train'].items() if k not in ('train_expectancy', 'train_win_rate')},
            'best_rsi_test': {k: v for k, v in r['best_rsi_test'].items() if k not in ('train_expectancy', 'train_win_rate')},
            'best_d1_train': {k: v for k, v in r['best_d1_train'].items() if k not in ('train_expectancy', 'train_win_rate')} if r['best_d1_train'] else None,
            'best_d1_test': {k: v for k, v in r['best_d1_test'].items() if k not in ('train_expectancy', 'train_win_rate')} if r['best_d1_test'] else None,
            'test_rsi_top10': [{k: v for k, v in x.items() if k not in ('train_expectancy', 'train_win_rate')} for x in r['test_rsi_top10']],
            'test_d1_top10': [{k: v for k, v in x.items() if k not in ('train_expectancy', 'train_win_rate')} for x in r['test_d1_top10']],
        }

    out_path = Path("results/tp_sl_optimization.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
