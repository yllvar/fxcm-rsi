#!/usr/bin/env python3
"""
RSI Strategy Improvement Test - Using Local Historical Data
============================================================
Tests:
1. Baseline: H4 RSI + D1 Trend (SL=10)
2. H1 Entry Timing (reduce lag)
3. DXY Filter (improve quality)
4. SL=15 pips (wider stop)

Uses local CSV data from data/ directory (16 years: 2010-2026)
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime

import pandas as pd

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/improvement_test_local.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Configuration
PAIRS = ['EURJPY', 'GBPJPY', 'AUDJPY', 'NZDUSD', 'USDCHF']

PAIRS_CONFIG = {
    'EURJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'GBPJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'AUDJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'NZDUSD': {'pip_mult': 0.0001, 'max_spread': 2.5},
    'USDCHF': {'pip_mult': 0.0001, 'max_spread': 2.5},
}

# Strategy parameters
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 30
SL_PIPS_CURRENT = 10
SL_PIPS_NEW = 15

# Test configurations
TEST_CONFIGS = {
    'baseline': {
        'name': 'Baseline: H4 RSI + D1 Trend (SL=10)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 20,
        'd1_bars_ago': 10,
    },
    'rsi_tight': {
        'name': 'RSI 25/75 (tighter extremes)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 25,
        'rsi_overbought': 75,
        'd1_lookback': 20,
        'd1_bars_ago': 10,
    },
    'rsi_loose': {
        'name': 'RSI 35/65 (looser extremes)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 35,
        'rsi_overbought': 65,
        'd1_lookback': 20,
        'd1_bars_ago': 10,
    },
    'd1_lookback_10': {
        'name': 'D1 MA(10) lookback',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 10,
        'd1_bars_ago': 10,
    },
    'd1_lookback_30': {
        'name': 'D1 MA(30) lookback',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 30,
        'd1_bars_ago': 10,
    },
    'd1_bars_ago_5': {
        'name': 'D1 bars ago 5 (faster entry)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 20,
        'd1_bars_ago': 5,
    },
    'd1_bars_ago_15': {
        'name': 'D1 bars ago 15 (slower entry)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 20,
        'd1_bars_ago': 15,
    },
    'sl_15': {
        'name': 'SL=15 (wider stop)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 15,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 20,
        'd1_bars_ago': 10,
    },
    'dxy_filter_sl15': {
        'name': 'DXY Filter + SL=15',
        'timeframe': 'H4',
        'use_dxy': True,
        'sl_pips': 15,
        'rsi_oversold': 30,
        'rsi_overbought': 70,
        'd1_lookback': 20,
        'd1_bars_ago': 10,
    },
}


class RSILocalTestStrategy:
    def __init__(self, config_name):
        self.config = TEST_CONFIGS[config_name]
        self.name = config_name
        
        self.trades = []
        self.wins = 0
        self.losses = 0
        self.total_pips = 0
        
    def load_daily_data(self, instrument, start_year=2010, end_year=2026):
        """Load daily data from local CSV files"""
        dfs = []
        
        # Check for file in different naming conventions
        possible_files = [
            f'data/{instrument}/{instrument}1440.csv',
            f'data/{instrument}/{instrument}D1.csv',
        ]
        
        for filepath in possible_files:
            if os.path.exists(filepath):
                try:
                    # Tab-separated, no header
                    df = pd.read_csv(filepath, sep='\t', header=None, 
                                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
                    df['datetime'] = pd.to_datetime(df['datetime'])
                    df.set_index('datetime', inplace=True)
                    dfs.append(df)
                    logger.info(f"Loaded {len(df)} bars from {filepath}")
                    break
                except Exception as e:
                    logger.warning(f"Could not load {filepath}: {e}")
        
        if not dfs:
            logger.warning(f"No data found for {instrument}")
            return None
        
        # Combine all dataframes
        combined = pd.concat(dfs)
        combined = combined.sort_index()
        
        # Remove duplicates
        combined = combined[~combined.index.duplicated(keep='first')]
        
        # Filter by date range
        if start_year:
            combined = combined[combined.index >= f'{start_year}-01-01']
        if end_year:
            combined = combined[combined.index <= f'{end_year}-12-31']
        
        return combined
    
    def load_h1_data(self, instrument):
        """Load H1 data from local CSV"""
        filepath = f'data/{instrument}/{instrument}-H1.csv'
        
        if not os.path.exists(filepath):
            return None
        
        try:
            df = pd.read_csv(filepath, sep='\t')
            df['datetime'] = pd.to_datetime(df['datetime'])
            df.set_index('datetime', inplace=True)
            df.columns = [c.lower() for c in df.columns]
            return df
        except Exception as e:
            logger.warning(f"Could not load H1 data for {instrument}: {e}")
            return None
    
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
    
    def calculate_ma(self, df, period):
        """Calculate SMA"""
        if df is None or 'close' not in df.columns:
            return df
        df[f'ma{period}'] = df['close'].rolling(window=period).mean()
        return df
    
    def get_d1_trend_at_bar(self, df, bar_index, lookback=20, bars_ago=10):
        """Get D1 trend at a specific bar index - look back from that point
        Args:
            df: dataframe with daily data
            bar_index: current bar index
            lookback: MA period for trend calculation
            bars_ago: check trend N bars ago (not at signal time). This is critical
                      because when RSI crosses oversold, the trend is already DOWN.
                      We need to check trend BEFORE the signal triggered.
        """
        check_index = bar_index - bars_ago
        if check_index < lookback:
            return 'NEUTRAL'
        
        # Get historical data up to this point (N bars ago)
        historical = df.iloc[:check_index]
        
        if len(historical) < lookback:
            return 'NEUTRAL'
        
        # Calculate MA on historical data
        ma = historical['close'].rolling(window=lookback).mean().iloc[-1]
        current = historical['close'].iloc[-1]
        
        if pd.isna(ma):
            return 'NEUTRAL'
        
        if current > ma:
            return 'UP'
        elif current < ma:
            return 'DOWN'
        return 'NEUTRAL'
    
    def get_dxy_signal(self):
        """Get DXY signal - use USD/CHF as proxy"""
        df = self.load_daily_data('USDCHF', 2020, 2026)
        if df is None or len(df) < 30:
            return None
        
        df = self.calculate_ma(df, 10)
        
        current = df['close'].iloc[-1]
        ma10 = df[f'ma10'].iloc[-1]
        
        if pd.isna(ma10):
            return None
            
        # USD/CHF rising = USD stronger = DXY higher
        return 'SHORT' if current > ma10 else 'LONG'
    
    def check_h1_entry(self, instrument, signal):
        """Check H1 RSI for entry timing"""
        if 'entry_timeframe' not in self.config:
            return True
        
        h1_df = self.load_h1_data(instrument)
        if h1_df is None or len(h1_df) < 20:
            return True
        
        h1_df = self.calculate_rsi(h1_df, RSI_PERIOD)
        
        # Get current H1 RSI
        h1_rsi = h1_df['rsi'].iloc[-2] if len(h1_df) > 1 else h1_df['rsi'].iloc[-1]
        
        # H1 confirmation rule
        if signal == 'LONG':
            return h1_rsi < 35  # Confirming oversold
        elif signal == 'SHORT':
            return h1_rsi > 65  # Confirming overbought
        
        return True
    
    def run_backtest(self, start_year=2010, end_year=2026):
        """Run backtest for all pairs"""
        logger.info(f"\n{'='*60}")
        logger.info(f"Testing: {self.config['name']}")
        logger.info(f"Period: {start_year} - {end_year}")
        logger.info(f"{'='*60}")
        
        total_trades = 0
        wins = 0
        losses = 0
        total_pips = 0
        
        # Get DXY signal if enabled
        dxy_signal = self.get_dxy_signal() if self.config.get('use_dxy') else None
        logger.info(f"DXY Signal: {dxy_signal}")
        
        for instrument in PAIRS:
            logger.info(f"Processing {instrument}...")
            
            # Load daily data
            df = self.load_daily_data(instrument, start_year, end_year)
            if df is None or len(df) < 50:
                logger.warning(f"Insufficient data for {instrument}")
                continue
            
            # Calculate RSI on daily
            df = self.calculate_rsi(df, RSI_PERIOD)
            
            # Get RSI thresholds from config
            rsi_oversold = self.config.get('rsi_oversold', RSI_OVERSOLD)
            rsi_overbought = self.config.get('rsi_overbought', RSI_OVERBOUGHT)
            d1_lookback = self.config.get('d1_lookback', 20)
            d1_bars_ago = self.config.get('d1_bars_ago', 10)
            
            logger.info(f"  {instrument}: bars = {len(df)}")
            
            # Check RSI values
            rsi_extreme_count = sum((df['rsi'] < rsi_oversold) | (df['rsi'] > rsi_overbought))
            logger.info(f"  {instrument}: RSI extreme bars = {rsi_extreme_count}")
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
            
            # Analyze each bar
            bar_count = 0
            for i in range(30, len(df) - 5):
                rsi = df['rsi'].iloc[i]
                prev_rsi = df['rsi'].iloc[i-1]
                close_price = df['close'].iloc[i]
                
                # Detect RSI cross
                signal = None
                if rsi < rsi_oversold and prev_rsi >= rsi_oversold:
                    signal = 'LONG'
                elif rsi > rsi_overbought and prev_rsi <= rsi_overbought:
                    signal = 'SHORT'
                
                if not signal:
                    continue
                
                # Get D1 trend at this specific bar
                d1_trend = self.get_d1_trend_at_bar(df, i, lookback=d1_lookback, bars_ago=d1_bars_ago)
                
                # Apply D1 trend filter
                if signal == 'LONG' and d1_trend != 'UP':
                    continue
                if signal == 'SHORT' and d1_trend != 'DOWN':
                    continue
                
                # Apply DXY filter
                if self.config.get('use_dxy') and dxy_signal:
                    if signal == 'LONG' and dxy_signal == 'SHORT':
                        continue
                    if signal == 'SHORT' and dxy_signal == 'LONG':
                        continue
                
                # Apply H1 entry timing
                if not self.check_h1_entry(instrument, signal):
                    continue
                
                # Simulate trade
                sl_pips = self.config['sl_pips']
                tp_pips = TP_PIPS
                
                direction = 1 if signal == 'LONG' else -1
                entry_price = close_price
                tp_price = entry_price + (tp_pips * pip_mult * direction)
                sl_price = entry_price - (sl_pips * pip_mult * direction)
                
                # Check future bars for TP/SL (next 20 days)
                trade_result = None
                for j in range(i+1, min(i+20, len(df))):
                    future_price = df['close'].iloc[j]
                    
                    if direction > 0:  # LONG
                        if future_price >= tp_price:
                            trade_result = tp_pips
                            break
                        elif future_price <= sl_price:
                            trade_result = -sl_pips
                            break
                    else:  # SHORT
                        if future_price <= tp_price:
                            trade_result = tp_pips
                            break
                        elif future_price >= sl_price:
                            trade_result = -sl_pips
                            break
                
                if trade_result is not None:
                    total_trades += 1
                    total_pips += trade_result
                    bar_count += 1
                    if trade_result > 0:
                        wins += 1
                    else:
                        losses += 1
            
            logger.info(f"  {instrument}: {bar_count} trades")
        
        win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
        avg_pips = total_pips / total_trades if total_trades > 0 else 0
        
        result = {
            'name': self.config['name'],
            'trades': total_trades,
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'total_pips': total_pips,
            'avg_pips': avg_pips,
            'start_year': start_year,
            'end_year': end_year,
        }
        
        logger.info(f"\nResults for {self.config['name']}:")
        logger.info(f"  Trades: {total_trades}")
        logger.info(f"  Win Rate: {win_rate:.1f}%")
        logger.info(f"  Total Pips: {total_pips:.0f}")
        logger.info(f"  Avg Pips: {avg_pips:.2f}")
        
        return result


def main():
    parser = argparse.ArgumentParser(description='RSI Strategy Test - Local Data')
    parser.add_argument('--start', type=int, default=2010, help='Start year')
    parser.add_argument('--end', type=int, default=2026, help='End year')
    parser.add_argument('--config', type=str, default='all', 
                        choices=['all', 'baseline', 'h1_entry', 'dxy_filter', 'both', 'wider_sl'],
                        help='Test configuration')
    
    args = parser.parse_args()
    
    # Create logs directory
    os.makedirs('logs', exist_ok=True)
    os.makedirs('results', exist_ok=True)
    
    logger.info("=" * 60)
    logger.info("RSI STRATEGY TEST - LOCAL HISTORICAL DATA")
    logger.info("=" * 60)
    logger.info(f"Period: {args.start} - {args.end}")
    logger.info(f"RSI Period: {RSI_PERIOD}")
    logger.info(f"RSI Oversold: {RSI_OVERSOLD}, Overbought: {RSI_OVERBOUGHT}")
    logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS_CURRENT}/{SL_PIPS_NEW} pips")
    logger.info(f"Pairs: {PAIRS}")
    logger.info("=" * 60)
    
    # Run tests
    results = []
    
    configs_to_test = list(TEST_CONFIGS.keys()) if args.config == 'all' else [args.config]
    
    for config_name in configs_to_test:
        strategy = RSILocalTestStrategy(config_name)
        result = strategy.run_backtest(args.start, args.end)
        results.append(result)
    
    # Summary
    logger.info("\n" + "=" * 60)
    logger.info("SUMMARY - ALL CONFIGS COMPARED")
    logger.info("=" * 60)
    
    for r in results:
        logger.info(f"\n{r['name']}")
        logger.info(f"  Trades: {r['trades']}, WR: {r['win_rate']:.1f}%, Avg: {r['avg_pips']:.2f}, Total: {r['total_pips']:.0f}")
    
    # Save results
    output_file = f'results/improvement_test_local_{args.start}_{args.end}.json'
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    logger.info(f"\nResults saved to {output_file}")
    
    # Print comparison table
    print("\n" + "=" * 80)
    print("COMPARISON TABLE")
    print("=" * 80)
    print(f"{'Config':<45} {'Trades':>8} {'WR%':>8} {'Avg':>8} {'Total':>10}")
    print("-" * 80)
    for r in results:
        print(f"{r['name'][:44]:<45} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['avg_pips']:>8.2f} {r['total_pips']:>10.0f}")
    print("=" * 80)


if __name__ == '__main__':
    main()