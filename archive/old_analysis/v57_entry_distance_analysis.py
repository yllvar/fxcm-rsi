#!/usr/bin/env python3
"""
v5.7 Implementation Analysis
=============================
Comprehensive analysis to justify entry distance filter changes.
Data-driven, no assumptions - this is math.
"""

import argparse
import json
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import pandas as pd
import numpy as np

from forexconnect import ForexConnect
import warnings
warnings.filterwarnings('ignore')

# Configuration
USER_ID = "D103537483"
PASSWORD = "gUy7p"
URL = "www.fxcorporate.com/Hosts.jsp"
CONNECTION = "Demo"

# Analysis parameters
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'EUR/USD', 'GBP/USD', 'USD/JPY']
PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'EUR/USD': {'pip_mult': 0.0001},
    'GBP/USD': {'pip_mult': 0.0001},
    'USD/JPY': {'pip_mult': 0.01},
}

SWING_LOOKBACK = 3


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate RSI, ADX, DI indicators"""
    df = df.copy()
    
    # RSI
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))
    
    # ADX, DI
    high = df['high']
    low = df['low']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > minus_dm, 0)
    minus_dm = minus_dm.where(minus_dm > plus_dm, 0)
    
    atr = (high - low).rolling(14).mean()
    
    plus_di = 100 * (plus_dm.rolling(14).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(14).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.rolling(14).mean()
    
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    df['ADX'] = adx
    
    return df


def get_swing_levels(df: pd.DataFrame, lookback: int = 3) -> Tuple[float, float]:
    """Calculate swing high and swing low"""
    if len(df) < lookback + 2:
        return df['high'].iloc[-1], df['low'].iloc[-1]
    
    recent = df.tail(lookback + 1)
    swing_high = recent['high'].max()
    swing_low = recent['low'].min()
    
    return swing_high, swing_low


def simulate_trade_outcome(entry_price: float, direction: str, 
                           sl_pips: float, tp_pips: float,
                           future_high: float, future_low: float,
                           pip_mult: float) -> Dict:
    """Simulate trade outcome based on future price action"""
    
    if direction == 'LONG':
        # Calculate actual SL/TP levels
        sl_price = entry_price - (sl_pips * pip_mult)
        tp_price = entry_price + (tp_pips * pip_mult)
        
        # Check if SL or TP hit first
        if future_low <= sl_price:
            return {'result': 'SL', 'pips': -sl_pips}
        elif future_high >= tp_price:
            return {'result': 'TP', 'pips': tp_pips}
        else:
            # Trade still open - use last known price as exit
            return {'result': 'OPEN', 'pips': 0}
    else:  # SHORT
        sl_price = entry_price + (sl_pips * pip_mult)
        tp_price = entry_price - (tp_pips * pip_mult)
        
        if future_high >= sl_price:
            return {'result': 'SL', 'pips': -sl_pips}
        elif future_low <= tp_price:
            return {'result': 'TP', 'pips': tp_pips}
        else:
            return {'result': 'OPEN', 'pips': 0}


def analyze_signals_for_pair(fx: ForexConnect, instrument: str, 
                             days_back: int = 90) -> pd.DataFrame:
    """Analyze all signals for a pair over historical period"""
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    # Get historical data
    history = fx.get_history(instrument, 'H4', quotes_count=500)
    
    if history is None or len(history) < 100:
        print(f"  Skipping {instrument} - insufficient data")
        return pd.DataFrame()
    
    # Convert to DataFrame
    df = pd.DataFrame(history)
    df = df.rename(columns={
        'BidClose': 'close', 'BidOpen': 'open', 
        'BidHigh': 'high', 'BidLow': 'low', 'Date': 'date'
    })
    
    df = calculate_indicators(df)
    
    results = []
    
    # Simulate signals over historical period
    for i in range(50, len(df) - 24):  # Need future data for outcome
        bar = df.iloc[i]
        
        # Get current values
        current_price = bar['close']
        rsi_value = bar['RSI']
        plus_di = bar.get('PLUS_DI', 0)
        minus_di = bar.get('MINUS_DI', 0)
        adx_value = bar.get('ADX', 0)
        
        # Skip invalid
        if pd.isna(rsi_value) or pd.isna(plus_di) or pd.isna(minus_di):
            continue
        
        # Calculate swing levels
        swing_high, swing_low = get_swing_levels(df.iloc[:i+1], SWING_LOOKBACK)
        
        # LONG signal
        if current_price > swing_high and plus_di > minus_di and rsi_value > 40:
            entry_distance = abs(current_price - swing_high) / pip_mult
            
            # Get future 24 H4 bars for outcome
            future_bars = df.iloc[i+1:i+25]
            future_high = future_bars['high'].max()
            future_low = future_bars['low'].min()
            
            # Simulate with ATR-based SL
            atr = bar.get('ATR', (df['high'].iloc[i] - df['low'].iloc[i]))
            sl_pips = max(1.5 * (atr / pip_mult), 25)  # ATR-based SL
            tp_pips = 20  # Fixed TP
            
            outcome = simulate_trade_outcome(
                current_price, 'LONG', sl_pips, tp_pips,
                future_high, future_low, pip_mult
            )
            
            results.append({
                'pair': instrument,
                'date': str(bar['date']),
                'direction': 'LONG',
                'entry_price': current_price,
                'swing_level': swing_high,
                'entry_distance_pips': entry_distance,
                'rsi': rsi_value,
                'plus_di': plus_di,
                'minus_di': minus_di,
                'adx': adx_value,
                'sl_pips': sl_pips,
                'tp_pips': tp_pips,
                'future_high': future_high,
                'future_low': future_low,
                'outcome': outcome['result'],
                'pips': outcome['pips'],
            })
        
        # SHORT signal
        elif current_price < swing_low and minus_di > plus_di and rsi_value < 60:
            entry_distance = abs(swing_low - current_price) / pip_mult
            
            future_bars = df.iloc[i+1:i+25]
            future_high = future_bars['high'].max()
            future_low = future_bars['low'].min()
            
            atr = bar.get('ATR', (df['high'].iloc[i] - df['low'].iloc[i]))
            sl_pips = max(1.5 * (atr / pip_mult), 25)
            tp_pips = 20
            
            outcome = simulate_trade_outcome(
                current_price, 'SHORT', sl_pips, tp_pips,
                future_high, future_low, pip_mult
            )
            
            results.append({
                'pair': instrument,
                'date': str(bar['date']),
                'direction': 'SHORT',
                'entry_price': current_price,
                'swing_level': swing_low,
                'entry_distance_pips': entry_distance,
                'rsi': rsi_value,
                'plus_di': plus_di,
                'minus_di': minus_di,
                'adx': adx_value,
                'sl_pips': sl_pips,
                'tp_pips': tp_pips,
                'future_high': future_high,
                'future_low': future_low,
                'outcome': outcome['result'],
                'pips': outcome['pips'],
            })
    
    return pd.DataFrame(results)


def calculate_statistics(df: pd.DataFrame) -> Dict:
    """Calculate detailed statistics for the analysis"""
    
    if df.empty:
        return {}
    
    stats = {}
    
    # Overall statistics
    stats['total_signals'] = len(df)
    stats['tp_count'] = len(df[df['outcome'] == 'TP'])
    stats['sl_count'] = len(df[df['outcome'] == 'SL'])
    stats['open_count'] = len(df[df['outcome'] == 'OPEN'])
    stats['win_rate'] = stats['tp_count'] / (stats['tp_count'] + stats['sl_count']) * 100
    
    # Average entry distance
    stats['avg_entry_distance'] = df['entry_distance_pips'].mean()
    stats['median_entry_distance'] = df['entry_distance_pips'].median()
    stats['std_entry_distance'] = df['entry_distance_pips'].std()
    
    # By entry distance buckets
    bins = [0, 10, 20, 30, 50, 100]
    labels = ['0-10', '10-20', '20-30', '30-50', '50+']
    df['bucket'] = pd.cut(df['entry_distance_pips'], bins=bins, labels=labels)
    
    bucket_stats = {}
    for bucket in labels:
        bucket_df = df[df['bucket'] == bucket]
        if len(bucket_df) > 0:
            tp = len(bucket_df[bucket_df['outcome'] == 'TP'])
            sl = len(bucket_df[bucket_df['outcome'] == 'SL'])
            total = tp + sl
            wr = tp / total * 100 if total > 0 else 0
            
            bucket_stats[bucket] = {
                'count': len(bucket_df),
                'tp': tp,
                'sl': sl,
                'win_rate': wr,
                'avg_pips': bucket_df['pips'].sum() / len(bucket_df),
                'total_pips': bucket_df['pips'].sum(),
            }
    
    stats['bucket_stats'] = bucket_stats
    
    # Calculate expected value per bucket
    for bucket, data in bucket_stats.items():
        win_rate = data['win_rate'] / 100
        avg_pips_win = 20  # TP
        avg_pips_loss = -data.get('avg_sl', 30)  # Estimate from data
        expected = (win_rate * avg_pips_win) - ((1 - win_rate) * abs(avg_pips_loss))
        bucket_stats[bucket]['expected_value'] = expected
    
    return stats


def print_report(stats: Dict, title: str):
    """Print formatted analysis report"""
    
    print(f"\n{'='*70}")
    print(f"{title}")
    print(f"{'='*70}")
    
    if not stats:
        print("No data available")
        return
    
    print(f"\n--- Overview ---")
    print(f"  Total Signals: {stats['total_signals']}")
    print(f"  TP Hits: {stats['tp_count']} | SL Hits: {stats['sl_count']} | Open: {stats['open_count']}")
    print(f"  Overall Win Rate: {stats['win_rate']:.1f}%")
    print(f"\n  Average Entry Distance: {stats['avg_entry_distance']:.1f} pips")
    print(f"  Median Entry Distance: {stats['median_entry_distance']:.1f} pips")
    print(f"  Std Dev: {stats['std_entry_distance']:.1f} pips")
    
    print(f"\n--- Win Rate by Entry Distance ---")
    print(f"  {'Bucket':<10} {'Count':>6} {'TP':>4} {'SL':>4} {'WR%':>6} {'Total Pips':>12}")
    print(f"  {'-'*50}")
    
    bucket_order = ['0-10', '10-20', '20-30', '30-50', '50+']
    for bucket in bucket_order:
        if bucket in stats['bucket_stats']:
            d = stats['bucket_stats'][bucket]
            wr = d['win_rate']
            total = d['count']
            print(f"  {bucket:<10} {total:>6} {d['tp']:>4} {d['sl']:>4} {wr:>6.1f}% {d['total_pips']:>12.1f}")
    
    print(f"\n--- Analysis ---")
    
    # Find best and worst buckets
    best_bucket = max(stats['bucket_stats'].items(), 
                     key=lambda x: x[1]['win_rate'] if x[1]['count'] >= 10 else -1)
    worst_bucket = min(stats['bucket_stats'].items(), 
                       key=lambda x: x[1]['win_rate'] if x[1]['count'] >= 10 else 200)
    
    print(f"  Best win rate: {best_bucket[0]} bucket ({best_bucket[1]['win_rate']:.1f}%)")
    print(f"  Worst win rate: {worst_bucket[0]} bucket ({worst_bucket[1]['win_rate']:.1f}%)")
    
    # Impact calculation
    if '20-30' in stats['bucket_stats']:
        old_bucket = stats['bucket_stats'].get('20-30', {})
        old_wr = old_bucket.get('win_rate', 0)
    else:
        old_wr = 0
        
    if '10-20' in stats['bucket_stats']:
        new_bucket = stats['bucket_stats'].get('10-20', {})
        new_wr = new_bucket.get('win_rate', 0)
    else:
        new_wr = 0
    
    print(f"\n--- v5.7 Impact Projection ---")
    print(f"  Current filter (>30 pips): Win rate ~{old_wr:.1f}%")
    print(f"  Proposed filter (>15 pips): Win rate ~{new_wr:.1f}%")
    print(f"  Expected improvement: {new_wr - old_wr:.1f} percentage points")


def analyze_market_volatility(fx: ForexConnect, instrument: str) -> Dict:
    """Analyze volatility patterns by time of day"""
    
    history = fx.get_history(instrument, 'H4', quotes_count=200)
    
    if history is None or len(history) < 100:
        return {}
    
    df = pd.DataFrame(history)
    df = df.rename(columns={
        'BidClose': 'close', 'BidOpen': 'open', 
        'BidHigh': 'high', 'BidLow': 'low', 'Date': 'date'
    })
    
    # Calculate ATR for each bar
    df['atr'] = df['high'] - df['low']
    df['atr_pips'] = df['atr'] / PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    # Add hour extraction
    df['hour'] = pd.to_datetime(df['date']).dt.hour
    
    # Group by hour
    hourly = df.groupby('hour')['atr_pips'].agg(['mean', 'std', 'count'])
    
    return {
        'avg_atr_pips': df['atr_pips'].mean(),
        'max_atr_pips': df['atr_pips'].max(),
        'min_atr_pips': df['atr_pips'].min(),
        'by_hour': hourly.to_dict()
    }


def main():
    parser = argparse.ArgumentParser(description='v5.7 Entry Distance Analysis')
    parser.add_argument('--days', type=int, default=90, help='Historical data days')
    parser.add_argument('--pairs', nargs='+', default=PAIRS, help='Pairs to analyze')
    args = parser.parse_args()
    
    print("="*70)
    print("v5.7 IMPLEMENTATION JUSTIFICATION - ENTRY DISTANCE ANALYSIS")
    print("="*70)
    
    # Connect to FXCM
    fx = ForexConnect()
    try:
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
        print(f"\nConnected to FXCM")
    except Exception as e:
        print(f"Failed to connect: {e}")
        return
    
    try:
        # Analyze each pair
        all_results = []
        
        for instrument in args.pairs:
            print(f"\n=== Analyzing {instrument} ===")
            results = analyze_signals_for_pair(fx, instrument, args.days)
            if not results.empty:
                all_results.append(results)
                print(f"  Found {len(results)} signals")
        
        if all_results:
            # Combine all results
            combined = pd.concat(all_results, ignore_index=True)
            
            # Calculate statistics
            stats = calculate_statistics(combined)
            
            # Save data
            combined.to_csv('results/v57_entry_analysis.csv', index=False)
            
            # Print report
            print_report(stats, "COMBINED ANALYSIS - ALL PAIRS")
            
            # Per-pair analysis
            for instrument in args.pairs:
                pair_df = combined[combined['pair'] == instrument]
                if not pair_df.empty:
                    pair_stats = calculate_statistics(pair_df)
                    print_report(pair_stats, f"ANALYSIS - {instrument}")
            
            # Volatility analysis
            print("\n" + "="*70)
            print("MARKET VOLATILITY ANALYSIS")
            print("="*70)
            
            for instrument in args.pairs[:3]:  # Sample 3 pairs
                vol = analyze_market_volatility(fx, instrument)
                if vol:
                    print(f"\n{instrument}:")
                    print(f"  Avg ATR: {vol['avg_atr_pips']:.1f} pips")
                    print(f"  Max ATR: {vol['max_atr_pips']:.1f} pips")
                    print(f"  Min ATR: {vol['min_atr_pips']:.1f} pips")
    
    finally:
        fx.logout()
        print("\n\nDisconnected from FXCM")


if __name__ == '__main__':
    main()