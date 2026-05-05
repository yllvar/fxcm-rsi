#!/usr/bin/env python3
"""
M1 Trend-Following Strategy Discovery
=====================================
Test different approaches to find profitable M1 strategies:

1. MA Crossover (trend-following)
2. RSI Trend (RSI > 50 = LONG, < 50 = SHORT)  
3. RSI Reversal (RSI < 25 = LONG, > 75 = SHORT) - baseline
4. Various MA combinations + D1 trend filter

Goal: Find strategy that outperforms current +0.57 pips on M1
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from itertools import product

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


class M1TrendTest:
    def __init__(self, config):
        self.config = config
        self.name = config.get('name', 'Unknown')
        
    def load_m1_data(self, instrument):
        """Load M1 data"""
        filepath = f'data/{instrument}/{instrument}1.csv'
        
        if not os.path.exists(filepath):
            return None
        
        try:
            df = pd.read_csv(filepath, sep='\t', header=None, 
                           names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
            df['datetime'] = pd.to_datetime(df['datetime'])
            df.set_index('datetime', inplace=True)
            return df
        except Exception as e:
            logger.warning(f"Could not load {filepath}: {e}")
            return None
    
    def load_d1_data(self, instrument):
        """Load D1 data for trend filter"""
        filepath = f'data/{instrument}/{instrument}1440.csv'
        
        if not os.path.exists(filepath):
            return None
        
        try:
            df = pd.read_csv(filepath, sep='\t', header=None, 
                           names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
            df['datetime'] = pd.to_datetime(df['datetime'])
            df.set_index('datetime', inplace=True)
            return df
        except:
            return None
    
    def calculate_ma(self, df, period):
        """Calculate moving average"""
        if df is None:
            return df
        df[f'ma{period}'] = df['close'].rolling(window=period).mean()
        return df
    
    def calculate_rsi(self, df, period=14):
        """Calculate RSI"""
        if df is None or 'close' not in df.columns:
            return df
        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        return df
    
    def get_d1_trend(self, df, bar_index, lookback=20):
        """Get D1 trend at M1 bar index"""
        if df is None or len(df) < lookback:
            return 'NEUTRAL'
        
        if bar_index >= len(df):
            bar_index = len(df) - 1
        
        ma = df['close'].rolling(window=lookback).mean().iloc[bar_index]
        current = df['close'].iloc[bar_index]
        
        if pd.isna(ma):
            return 'NEUTRAL'
        return 'UP' if current > ma else 'DOWN'
    
    def run_backtest(self, start_year=2010, end_year=2026):
        """Run backtest across all pairs"""
        logger.info(f"\n{'='*60}")
        logger.info(f"Testing: {self.name}")
        logger.info(f"Period: {start_year} - {end_year}")
        logger.info(f"{'='*60}")
        
        total_trades = 0
        wins = 0
        losses = 0
        total_pips = 0
        
        use_d1_filter = self.config.get('use_d1_filter', False)
        
        for instrument in PAIRS:
            df = self.load_m1_data(instrument)
            if df is None or len(df) < 100:
                logger.warning(f"Insufficient M1 data for {instrument}")
                continue
            
            # Filter by date
            df = df[df.index >= f'{start_year}-01-01']
            df = df[df.index <= f'{end_year}-12-31']
            
            if len(df) < 100:
                continue
            
            # Calculate indicators based on strategy type
            strategy = self.config.get('strategy', 'ma_crossover')
            
            if strategy == 'ma_crossover':
                fast_ma = self.config.get('fast_ma', 10)
                slow_ma = self.config.get('slow_ma', 50)
                df = self.calculate_ma(df, fast_ma)
                df = self.calculate_ma(df, slow_ma)
            elif strategy in ['rsi_trend', 'rsi_reversal']:
                df = self.calculate_rsi(df, 14)
            
            # Load D1 data if needed
            d1_df = None
            if use_d1_filter:
                d1_df = self.load_d1_data(instrument)
            
            pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
            
            # Analyze each bar
            for i in range(50, len(df) - 5):
                signal = self.get_signal(df, i, strategy)
                
                if not signal:
                    continue
                
                # Apply D1 filter if enabled
                if use_d1_filter and d1_df is not None:
                    d1_trend = self.get_d1_trend(d1_df, i)
                    if signal == 'LONG' and d1_trend != 'UP':
                        continue
                    if signal == 'SHORT' and d1_trend != 'DOWN':
                        continue
                
                # Simulate trade
                close_price = df['close'].iloc[i]
                direction = 1 if signal == 'LONG' else -1
                tp_price = close_price + (TP_PIPS * pip_mult * direction)
                sl_price = close_price - (SL_PIPS * pip_mult * direction)
                
                trade_result = None
                max_lookahead = 20 * 24 * 60  # 20 days in M1
                
                for j in range(i+1, min(i+max_lookahead, len(df))):
                    future_price = df['close'].iloc[j]
                    
                    if direction > 0:  # LONG
                        if future_price >= tp_price:
                            trade_result = TP_PIPS
                            break
                        elif future_price <= sl_price:
                            trade_result = -SL_PIPS
                            break
                    else:  # SHORT
                        if future_price <= tp_price:
                            trade_result = TP_PIPS
                            break
                        elif future_price >= sl_price:
                            trade_result = -SL_PIPS
                            break
                
                if trade_result is not None:
                    total_trades += 1
                    total_pips += trade_result
                    if trade_result > 0:
                        wins += 1
                    else:
                        losses += 1
        
        win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
        avg_pips = total_pips / total_trades if total_trades > 0 else 0
        
        result = {
            'name': self.name,
            'strategy': self.config.get('strategy', 'ma_crossover'),
            'trades': total_trades,
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'total_pips': total_pips,
            'avg_pips': avg_pips,
            'start_year': start_year,
            'end_year': end_year,
            'config': self.config,
        }
        
        logger.info(f"\nResults for {self.name}:")
        logger.info(f"  Trades: {total_trades}")
        logger.info(f"  Win Rate: {win_rate:.1f}%")
        logger.info(f"  Total Pips: {total_pips:.0f}")
        logger.info(f"  Avg Pips: {avg_pips:.2f}")
        
        return result
    
    def get_signal(self, df, i, strategy):
        """Get trading signal based on strategy"""
        
        if strategy == 'ma_crossover':
            fast_ma = self.config.get('fast_ma', 10)
            slow_ma = self.config.get('slow_ma', 50)
            
            if i < 1:
                return None
            
            current_fast = df[f'ma{fast_ma}'].iloc[i]
            prev_fast = df[f'ma{fast_ma}'].iloc[i-1]
            current_slow = df[f'ma{slow_ma}'].iloc[i]
            prev_slow = df[f'ma{slow_ma}'].iloc[i-1]
            
            if pd.isna(current_fast) or pd.isna(prev_fast) or pd.isna(current_slow) or pd.isna(prev_slow):
                return None
            
            # Golden cross (bullish)
            if prev_fast <= prev_slow and current_fast > current_slow:
                return 'LONG'
            # Death cross (bearish)
            elif prev_fast >= prev_slow and current_fast < current_slow:
                return 'SHORT'
            
            return None
        
        elif strategy == 'rsi_trend':
            rsi = df['rsi'].iloc[i]
            if pd.isna(rsi):
                return None
            return 'LONG' if rsi > 50 else 'SHORT'
        
        elif strategy == 'rsi_reversal':
            rsi = df['rsi'].iloc[i]
            prev_rsi = df['rsi'].iloc[i-1]
            
            if pd.isna(rsi) or pd.isna(prev_rsi):
                return None
            
            rsi_oversold = self.config.get('rsi_oversold', 25)
            rsi_overbought = self.config.get('rsi_overbought', 75)
            
            if rsi < rsi_oversold and prev_rsi >= rsi_oversold:
                return 'LONG'
            elif rsi > rsi_overbought and prev_rsi <= rsi_overbought:
                return 'SHORT'
            
            return None
        
        return None


def get_test_configs():
    """Define all test configurations"""
    
    configs = []
    
    # Baseline: RSI Reversal (current M1 approach)
    configs.append({
        'name': 'RSI Reversal (25/75)',
        'strategy': 'rsi_reversal',
        'rsi_oversold': 25,
        'rsi_overbought': 75,
        'use_d1_filter': False,
    })
    
    configs.append({
        'name': 'RSI Reversal (25/75) + D1 Filter',
        'strategy': 'rsi_reversal',
        'rsi_oversold': 25,
        'rsi_overbought': 75,
        'use_d1_filter': True,
    })
    
    # RSI Trend (RSI > 50 = LONG, < 50 = SHORT)
    configs.append({
        'name': 'RSI Trend (RSI>50)',
        'strategy': 'rsi_trend',
        'use_d1_filter': False,
    })
    
    configs.append({
        'name': 'RSI Trend (RSI>50) + D1 Filter',
        'strategy': 'rsi_trend',
        'use_d1_filter': True,
    })
    
    # MA Crossover combinations
    ma_pairs = [
        (5, 50),
        (10, 50),
        (10, 100),
        (20, 50),
        (20, 100),
        (20, 200),
        (50, 200),
    ]
    
    for fast, slow in ma_pairs:
        configs.append({
            'name': f'MA {fast}/{slow}',
            'strategy': 'ma_crossover',
            'fast_ma': fast,
            'slow_ma': slow,
            'use_d1_filter': False,
        })
        
        configs.append({
            'name': f'MA {fast}/{slow} + D1',
            'strategy': 'ma_crossover',
            'fast_ma': fast,
            'slow_ma': slow,
            'use_d1_filter': True,
        })
    
    return configs


def main():
    parser = argparse.ArgumentParser(description='M1 Trend-Following Strategy Test')
    parser.add_argument('--start', type=int, default=2010, help='Start year')
    parser.add_argument('--end', type=int, default=2026, help='End year')
    parser.add_argument('--config', type=str, default=None, help='Specific config name to test')
    
    args = parser.parse_args()
    
    logger.info("=" * 60)
    logger.info("M1 TREND-FOLLOWING STRATEGY DISCOVERY")
    logger.info("=" * 60)
    logger.info(f"Period: {args.start} - {args.end}")
    logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS} pips")
    logger.info(f"Pairs: {PAIRS}")
    logger.info("=" * 60)
    
    configs = get_test_configs()
    
    # Filter by config name if specified
    if args.config:
        configs = [c for c in configs if args.config.lower() in c['name'].lower()]
    
    results = []
    
    for config in configs:
        strategy = M1TrendTest(config)
        result = strategy.run_backtest(args.start, args.end)
        results.append(result)
    
    # Sort by avg pips (descending)
    results.sort(key=lambda x: x['avg_pips'], reverse=True)
    
    # Summary
    logger.info("\n" + "=" * 80)
    logger.info("SUMMARY - ALL CONFIGS COMPARED (Sorted by Avg Pips)")
    logger.info("=" * 80)
    
    for r in results:
        logger.info(f"{r['name']:<40} Trades: {r['trades']:>5}, WR: {r['win_rate']:>5.1f}%, Avg: {r['avg_pips']:>7.2f}, Total: {r['total_pips']:>8.0f}")
    
    # Save results
    output_file = f'results/m1_trend_test_{args.start}_{args.end}.json'
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    logger.info(f"\nResults saved to {output_file}")
    
    # Print comparison table
    print("\n" + "=" * 100)
    print("COMPARISON TABLE - M1 STRATEGIES")
    print("=" * 100)
    print(f"{'Strategy':<40} {'Trades':>8} {'WR%':>8} {'Avg':>8} {'Total':>10}")
    print("-" * 100)
    for r in results:
        print(f"{r['name'][:39]:<40} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['avg_pips']:>8.2f} {r['total_pips']:>10.0f}")
    print("=" * 100)


if __name__ == '__main__':
    main()