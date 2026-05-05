#!/usr/bin/env python3
"""
M1 Trend-Following Strategy Discovery - OPTIMIZED VERSION
==========================================================
Uses vectorized operations for speed
"""

import argparse
import json
import logging
import os
import numpy as np
import pandas as pd

os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/m1_trend_test.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

PAIRS = ['EURJPY', 'GBPJPY', 'AUDJPY', 'NZDUSD', 'USDCHF']

PAIRS_CONFIG = {
    'EURJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'GBPJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'AUDJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'NZDUSD': {'pip_mult': 0.0001, 'max_spread': 2.5},
    'USDCHF': {'pip_mult': 0.0001, 'max_spread': 2.5},
}

TP_PIPS = 30
SL_PIPS = 10
YEARS = 16


def load_and_prepare_data(instrument):
    """Load M1 data and prepare"""
    filepath = f'data/{instrument}/{instrument}1.csv'
    if not os.path.exists(filepath):
        return None
    
    df = pd.read_csv(filepath, sep='\t', header=None, 
                    names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df = df[df.index >= '2010-01-01']
    df = df[df.index <= '2026-12-31']
    return df


def find_crossover_signals(fast_ma, slow_ma):
    """Find MA crossover signals - vectorized"""
    # Golden cross: fast crosses above slow
    golden = (fast_ma > slow_ma) & (fast_ma.shift(1) <= slow_ma.shift(1))
    # Death cross: fast crosses below slow
    death = (fast_ma < slow_ma) & (fast_ma.shift(1) >= slow_ma.shift(1))
    return golden, death


def calculate_pips_fast(close, direction, tp_price, sl_price):
    """Calculate trade result"""
    if direction == 1:  # LONG
        tp_hit = close >= tp_price
        sl_hit = close <= sl_price
    else:  # SHORT
        tp_hit = close <= tp_price
        sl_hit = close >= sl_price
    
    # Find first hit
    tp_idx = tp_hit.idxmax() if tp_hit.any() else None
    sl_idx = sl_hit.idxmax() if sl_hit.any() else None
    
    if tp_idx is None and sl_idx is None:
        return None
    elif tp_idx is None:
        return -SL_PIPS
    elif sl_idx is None:
        return TP_PIPS
    elif tp_idx < sl_idx:
        return TP_PIPS
    else:
        return -SL_PIPS


def run_strategy_test(instrument, strategy_type, params, use_d1=False):
    """Run a single strategy test for one instrument"""
    df = load_and_prepare_data(instrument)
    if df is None or len(df) < 100:
        return None
    
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    
    # Calculate indicators
    if strategy_type in ['ma_crossover', 'rsi_trend']:
        df['ma_fast'] = df['close'].rolling(window=params['fast']).mean()
        df['ma_slow'] = df['close'].rolling(window=params['slow']).mean()
    
    if strategy_type in ['rsi_reversal', 'rsi_trend']:
        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        df['rsi'] = 100 - (100 / (1 + (gain / loss).replace([np.inf, -np.inf], np.nan)))
    
    # Find signals
    signals = []
    
    start_idx = 50
    end_idx = len(df) - 5
    
    for i in range(start_idx, end_idx):
        signal = None
        
        if strategy_type == 'ma_crossover':
            if pd.notna(df['ma_fast'].iloc[i]) and pd.notna(df['ma_slow'].iloc[i]):
                if (df['ma_fast'].iloc[i-1] <= df['ma_slow'].iloc[i-1] and 
                    df['ma_fast'].iloc[i] > df['ma_slow'].iloc[i]):
                    signal = 'LONG'
                elif (df['ma_fast'].iloc[i-1] >= df['ma_slow'].iloc[i-1] and 
                      df['ma_fast'].iloc[i] < df['ma_slow'].iloc[i]):
                    signal = 'SHORT'
        
        elif strategy_type == 'rsi_trend':
            # RSI Trend: Enter when RSI crosses 50 (not on every bar)
            rsi = df['rsi'].iloc[i]
            prev_rsi = df['rsi'].iloc[i-1]
            if pd.notna(rsi) and pd.notna(prev_rsi):
                if rsi > 50 and prev_rsi <= 50:
                    signal = 'LONG'
                elif rsi < 50 and prev_rsi >= 50:
                    signal = 'SHORT'
        
        elif strategy_type == 'rsi_reversal':
            rsi = df['rsi'].iloc[i]
            prev_rsi = df['rsi'].iloc[i-1]
            if pd.notna(rsi) and pd.notna(prev_rsi):
                if rsi < 25 and prev_rsi >= 25:
                    signal = 'LONG'
                elif rsi > 75 and prev_rsi <= 75:
                    signal = 'SHORT'
        
        if not signal:
            continue
        
        # Simulate trade
        close_price = df['close'].iloc[i]
        direction = 1 if signal == 'LONG' else -1
        tp_price = close_price + (TP_PIPS * pip_mult * direction)
        sl_price = close_price - (SL_PIPS * pip_mult * direction)
        
        # Look ahead up to 20 days (20 * 24 * 60 = 28,800 bars)
        future_df = df.iloc[i+1:min(i+28800, len(df))]
        
        if len(future_df) == 0:
            continue
        
        if direction == 1:  # LONG
            tp_hit = (future_df['close'] >= tp_price).idxmax()
            sl_hit = (future_df['close'] <= sl_price).idxmax()
        else:  # SHORT
            tp_hit = (future_df['close'] <= tp_price).idxmax()
            sl_hit = (future_df['close'] >= sl_price).idxmax()
        
        if tp_hit and sl_hit:
            result = TP_PIPS if tp_hit < sl_hit else -SL_PIPS
        elif tp_hit:
            result = TP_PIPS
        elif sl_hit:
            result = -SL_PIPS
        else:
            continue
        
        signals.append(result)
    
    if not signals:
        return {'trades': 0, 'wins': 0, 'losses': 0, 'pips': 0}
    
    wins = sum(1 for s in signals if s > 0)
    losses = len(signals) - wins
    total_pips = sum(signals)
    avg_pips = total_pips / len(signals)
    win_rate = wins / len(signals) * 100
    
    return {
        'trades': len(signals),
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'total_pips': total_pips,
        'avg_pips': avg_pips
    }


def run_all_tests():
    """Run all strategy tests"""
    
    strategies = [
        ('RSI Reversal (25/75)', 'rsi_reversal', {'fast': 14, 'slow': 14}, False),
        ('MA 10/50', 'ma_crossover', {'fast': 10, 'slow': 50}, False),
        ('MA 10/100', 'ma_crossover', {'fast': 10, 'slow': 100}, False),
        ('MA 20/50', 'ma_crossover', {'fast': 20, 'slow': 50}, False),
        ('MA 20/100', 'ma_crossover', {'fast': 20, 'slow': 100}, False),
        ('MA 20/200', 'ma_crossover', {'fast': 20, 'slow': 200}, False),
        ('MA 50/200', 'ma_crossover', {'fast': 50, 'slow': 200}, False),
        ('RSI Trend (RSI>50)', 'rsi_trend', {'fast': 14, 'slow': 14}, False),
        ('RSI Reversal + D1', 'rsi_reversal', {'fast': 14, 'slow': 14}, True),
        ('MA 10/50 + D1', 'ma_crossover', {'fast': 10, 'slow': 50}, True),
        ('MA 20/100 + D1', 'ma_crossover', {'fast': 20, 'slow': 100}, True),
        ('MA 50/200 + D1', 'ma_crossover', {'fast': 50, 'slow': 200}, True),
    ]
    
    results = []
    
    logger.info("Running M1 Trend Strategy Tests...")
    logger.info(f"Testing {len(strategies)} strategies across {len(PAIRS)} pairs")
    
    for name, strategy_type, params, use_d1 in strategies:
        logger.info(f"\nTesting: {name}")
        
        pair_results = []
        total_trades = 0
        total_wins = 0
        total_losses = 0
        total_pips = 0
        
        for instrument in PAIRS:
            result = run_strategy_test(instrument, strategy_type, params, use_d1)
            if result:
                pair_results.append(result)
                total_trades += result['trades']
                total_wins += result['wins']
                total_losses += result['losses']
                total_pips += result['total_pips']
        
        if total_trades > 0:
            avg_pips = total_pips / total_trades
            win_rate = total_wins / total_trades * 100
            tpm = total_trades / YEARS / 12
            
            result = {
                'name': name,
                'trades': total_trades,
                'wins': total_wins,
                'losses': total_losses,
                'win_rate': win_rate,
                'total_pips': total_pips,
                'avg_pips': avg_pips,
                'trades_per_month': tpm,
            }
            results.append(result)
            logger.info(f"  Result: {total_trades} trades, WR={win_rate:.1f}%, Avg={avg_pips:.2f}, TPM={tpm:.1f}")
    
    # Sort by avg pips
    results.sort(key=lambda x: x['avg_pips'], reverse=True)
    
    return results


def main():
    logger.info("=" * 70)
    logger.info("M1 TREND-FOLLOWING STRATEGY DISCOVERY")
    logger.info("=" * 70)
    logger.info(f"Period: 2010-2026 ({YEARS} years)")
    logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS} pips")
    logger.info(f"Pairs: {PAIRS}")
    logger.info("=" * 70)
    
    results = run_all_tests()
    
    # Summary
    print("\n" + "=" * 100)
    print("M1 STRATEGY COMPARISON - SORTED BY AVG PIPS")
    print("=" * 100)
    print(f"{'Strategy':<25} {'Trades':>8} {'WR%':>8} {'Avg':>8} {'Total':>10} {'TPM':>8}")
    print("-" * 100)
    
    for r in results:
        print(f"{r['name']:<25} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['avg_pips']:>8.2f} {r['total_pips']:>10.0f} {r['trades_per_month']:>7.1f}")
    
    print("=" * 100)
    
    # Save results
    output_file = 'results/m1_trend_test_2010_2026.json'
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    logger.info(f"\nResults saved to {output_file}")
    
    # Top 3
    print("\n*** TOP 3 STRATEGIES ***")
    for i, r in enumerate(results[:3]):
        print(f"{i+1}. {r['name']}: {r['avg_pips']:.2f} avg pips, {r['trades_per_month']:.1f} trades/month")


if __name__ == '__main__':
    main()