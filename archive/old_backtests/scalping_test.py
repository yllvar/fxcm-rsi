#!/usr/bin/env python3
"""
M1 Scalping Strategy Test Script
==================================
Test various scalping configurations on M1 data.

Usage:
    python scalping_test.py                    # Run all tests
    python scalping_test.py --rsi 20 80       # Test RSI 20/80
    python scalping_test.py --tp 3 --sl 3     # Test 3/3 TP/SL
    python scalping_test.py --pairs EURJPY     # Test single pair
    python scalping_test.py --years 2          # Test last 2 years
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from collections import defaultdict

import pandas as pd
import numpy as np

os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/scalping_test.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Default pairs and configs
PAIRS = ['EURJPY', 'GBPJPY', 'AUDJPY', 'NZDUSD', 'USDCHF']

PAIRS_CONFIG = {
    'EURJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'GBPJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'AUDJPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'NZDUSD': {'pip_mult': 0.0001, 'max_spread': 2.5},
    'USDCHF': {'pip_mult': 0.0001, 'max_spread': 2.5},
}


class ScalpingTest:
    def __init__(self, args):
        self.args = args
        self.results = []
        
    def load_data(self, instrument):
        """Load M1 data for instrument"""
        filepath = f'data/{instrument}/{instrument}1.csv'
        
        if not os.path.exists(filepath):
            logger.warning(f"No data for {instrument}")
            return None
        
        try:
            df = pd.read_csv(filepath, sep='\t', header=None,
                           names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
            df['datetime'] = pd.to_datetime(df['datetime'])
            df.set_index('datetime', inplace=True)
            
            # Filter by date range
            if self.args.years:
                years_ago = datetime.now().year - self.args.years
                df = df[df.index >= f'{years_ago}-01-01']
            else:
                df = df[df.index >= '2024-01-01']
                
            return df
        except Exception as e:
            logger.error(f"Error loading {filepath}: {e}")
            return None
    
    def calculate_rsi(self, df, period=14):
        """Calculate RSI"""
        delta = df['close'].diff()
        gain = delta.clip(lower=0).rolling(window=period).mean()
        loss = (-delta.clip(upper=0)).rolling(window=period).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        return df
    
    def get_signal(self, df, i, rsi_oversold, rsi_overbought):
        """Get RSI signal at bar i"""
        if 'rsi' not in df.columns:
            return None
            
        rsi = df['rsi'].iloc[i]
        prev_rsi = df['rsi'].iloc[i-1]
        
        if pd.isna(rsi) or pd.isna(prev_rsi):
            return None
            
        if rsi < rsi_oversold and prev_rsi >= rsi_oversold:
            return 'LONG'
        elif rsi > rsi_overbought and prev_rsi <= rsi_overbought:
            return 'SHORT'
            
        return None
    
    def test_config(self, instrument, rsi_oversold, rsi_overbought, tp_pips, sl_pips, exit_bars):
        """Test a single configuration on one instrument"""
        df = self.load_data(instrument)
        if df is None or len(df) < 100:
            return None
            
        # Calculate RSI
        df = self.calculate_rsi(df)
        
        pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
        trades = []
        
        for i in range(50, len(df) - exit_bars - 1):
            signal = self.get_signal(df, i, rsi_oversold, rsi_overbought)
            
            if not signal:
                continue
                
            direction = 1 if signal == 'LONG' else -1
            entry = df['close'].iloc[i]
            
            tp_price = entry + (tp_pips * pip_mult * direction)
            sl_price = entry - (sl_pips * pip_mult * direction)
            
            # Look ahead for TP/SL hit
            future = df.iloc[i+1:i+exit_bars+1]['close']
            
            if direction == 1:  # LONG
                if (future >= tp_price).any():
                    trades.append(tp_pips)
                elif (future <= sl_price).any():
                    trades.append(-sl_pips)
            else:  # SHORT
                if (future <= tp_price).any():
                    trades.append(tp_pips)
                elif (future >= sl_price).any():
                    trades.append(-sl_pips)
        
        return trades
    
    def run_all_tests(self):
        """Run all scalping configurations"""
        
        # Parse RSI thresholds
        rsi_oversold = self.args.rsi_oversold
        rsi_overbought = self.args.rsi_overbought
        
        # Test all pairs
        all_trades = []
        pair_results = {}
        
        for instrument in self.args.pairs:
            trades = self.test_config(
                instrument,
                rsi_oversold,
                rsi_overbought,
                self.args.tp,
                self.args.sl,
                self.args.exit_bars
            )
            
            if trades:
                all_trades.extend(trades)
                pair_results[instrument] = trades
                
                wins = sum(1 for x in trades if x > 0)
                logger.info(f"  {instrument}: {len(trades)} trades, {wins/len(trades)*100:.1f}% WR")
        
        if not all_trades:
            logger.error("No trades generated!")
            return
            
        # Calculate aggregate metrics
        wins = sum(1 for x in all_trades if x > 0)
        losses = sum(1 for x in all_trades if x < 0)
        total_trades = len(all_trades)
        total_pips = sum(all_trades)
        
        win_rate = wins / total_trades * 100
        avg_pips = total_pips / total_trades
        
        # Estimate months of data
        if self.args.years:
            months = self.args.years * 12
        else:
            months = 2.5  # 2024 to now
            
        trades_per_month = total_trades / months
        monthly_pips = trades_per_month * avg_pips
        
        result = {
            'config': f'RSI {rsi_oversold}/{rsi_overbought} + {self.args.tp}/{self.args.sl} @ {self.args.exit_bars}',
            'pairs': self.args.pairs,
            'total_trades': total_trades,
            'wins': wins,
            'losses': losses,
            'win_rate': round(win_rate, 1),
            'total_pips': round(total_pips, 0),
            'avg_pips': round(avg_pips, 2),
            'trades_per_month': round(trades_per_month, 1),
            'monthly_pips': round(monthly_pips, 0),
        }
        
        self.results.append(result)
        
        # Print summary
        logger.info("\n" + "=" * 60)
        logger.info("SCALPING TEST RESULTS")
        logger.info("=" * 60)
        logger.info(f"Config: RSI {rsi_oversold}/{rsi_overbought}, TP={self.args.tp}, SL={self.args.sl}, Exit={self.args.exit_bars} bars")
        logger.info(f"Pairs: {', '.join(self.args.pairs)}")
        logger.info(f"Total Trades: {total_trades}")
        logger.info(f"Win Rate: {win_rate:.1f}%")
        logger.info(f"Average Pips: {avg_pips:.2f}")
        logger.info(f"Trades/Month: {trades_per_month:.1f}")
        logger.info(f"Expected Monthly Pips: {monthly_pips:.0f}")
        logger.info("=" * 60)
        
        return result
    
    def run_preset_tests(self):
        """Run predefined set of scalping tests"""
        
        configs = [
            # RSI threshold, TP/SL, exit bars
            ((25, 75), (5, 5), 60),
            ((20, 80), (5, 5), 60),
            ((15, 85), (5, 5), 60),
            ((25, 75), (3, 3), 30),
            ((20, 80), (3, 3), 30),
            ((15, 85), (3, 3), 30),
            ((25, 75), (10, 10), 60),
            ((20, 80), (10, 10), 60),
            ((10, 90), (5, 5), 60),
        ]
        
        all_results = []
        
        for (ro, rb), (tp, sl), exit_bars in configs:
            logger.info(f"\nTesting RSI {ro}/{rb}, TP/SL {tp}/{sl}, Exit {exit_bars} bars")
            
            all_trades = []
            for instrument in self.args.pairs:
                trades = self.test_config(instrument, ro, rb, tp, sl, exit_bars)
                if trades:
                    all_trades.extend(trades)
            
            if all_trades:
                wins = sum(1 for x in all_trades if x > 0)
                total = len(all_trades)
                total_pips = sum(all_trades)
                
                result = {
                    'rsi_oversold': ro,
                    'rsi_overbought': rb,
                    'tp': tp,
                    'sl': sl,
                    'exit_bars': exit_bars,
                    'total_trades': total,
                    'win_rate': round(wins / total * 100, 1),
                    'avg_pips': round(total_pips / total, 2),
                    'trades_per_month': round(total / 2.5 / 12, 1),
                    'monthly_pips': round(total / 2.5 / 12 * (total_pips / total), 0),
                }
                all_results.append(result)
                logger.info(f"  Result: {total} trades, {wins/total*100:.1f}% WR, avg={total_pips/total:.2f} pips")
        
        # Sort by monthly pips
        all_results.sort(key=lambda x: x['monthly_pips'], reverse=True)
        
        # Print comparison table
        print("\n" + "=" * 90)
        print("SCALPING CONFIGURATION COMPARISON")
        print("=" * 90)
        print(f"{'Config':<25} {'Trades':>7} {'WR%':>7} {'Avg':>7} {'TPM':>6} {'Pips/Mo':>8}")
        print("-" * 90)
        
        for r in all_results:
            config = f"RSI {r['rsi_oversold']}/{r['rsi_overbought']} {r['tp']}/{r['sl']}"
            print(f"{config:<25} {r['total_trades']:>7} {r['win_rate']:>6.1f}% {r['avg_pips']:>7.2f} {r['trades_per_month']:>6.1f} {r['monthly_pips']:>8.0f}")
        
        print("=" * 90)
        
        # Save results
        timestamp = datetime.now().strftime("%Y%m%d")
        output_file = f'results/scalping_comparison_{timestamp}.json'
        with open(output_file, 'w') as f:
            json.dump(all_results, f, indent=2)
        
        logger.info(f"\nResults saved to {output_file}")
        
        return all_results


def main():
    parser = argparse.ArgumentParser(description='M1 Scalping Strategy Test')
    
    # RSI parameters
    parser.add_argument('--rsi-oversold', type=int, default=25, help='RSI oversold threshold')
    parser.add_argument('--rsi-overbought', type=int, default=75, help='RSI overbought threshold')
    
    # TP/SL parameters
    parser.add_argument('--tp', type=int, default=5, help='Take profit in pips')
    parser.add_argument('--sl', type=int, default=5, help='Stop loss in pips')
    
    # Exit timeframe
    parser.add_argument('--exit-bars', type=int, default=60, help='Exit after N bars')
    
    # Pairs
    parser.add_argument('--pairs', nargs='+', default=PAIRS, help='Pairs to test')
    
    # Test range
    parser.add_argument('--years', type=int, default=None, help='Test last N years (default: 2024-present)')
    
    # Preset tests
    parser.add_argument('--preset', action='store_true', help='Run preset comparison tests')
    
    args = parser.parse_args()
    
    logger.info("=" * 60)
    logger.info("M1 SCALPING STRATEGY TEST")
    logger.info("=" * 60)
    
    test = ScalpingTest(args)
    
    if args.preset:
        test.run_preset_tests()
    else:
        test.run_all_tests()


if __name__ == '__main__':
    main()