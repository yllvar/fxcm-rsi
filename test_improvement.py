#!/usr/bin/env python3
"""
RSI Strategy Improvement Test
==============================
Tests:
1. H1 Entry Timing (reduce lag from 4h to 1h)
2. DXY Filter (improve quality)
3. SL=15 pips (wider stop)

Uses FXCM ForexConnect for historical data.
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from threading import Event

import pandas as pd
from forexconnect import ForexConnect, fxcorepy, Common

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/improvement_test.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Configuration
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'NZD/USD', 'USD/CHF']

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'GBP/JPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'AUD/JPY': {'pip_mult': 0.01, 'max_spread': 3.0},
    'NZD/USD': {'pip_mult': 0.0001, 'max_spread': 2.5},
    'USD/CHF': {'pip_mult': 0.0001, 'max_spread': 2.5},
}

# Current strategy (baseline)
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 30
SL_PIPS_CURRENT = 10
SL_PIPS_NEW = 15

# Test configurations
TEST_CONFIGS = {
    'baseline': {
        'name': 'Current: H4 RSI + D1 Trend (SL=10)',
        'timeframe': 'H4',
        'use_dxy': False,
        'sl_pips': 10,
    },
    'h1_entry': {
        'name': 'Test: H4 RSI signal + H1 entry timing (SL=15)',
        'timeframe': 'H4',
        'entry_timeframe': 'H1',
        'use_dxy': False,
        'sl_pips': 15,
    },
    'dxy_filter': {
        'name': 'Test: H4 RSI + D1 Trend + DXY Filter (SL=15)',
        'timeframe': 'H4',
        'use_dxy': True,
        'sl_pips': 15,
    },
    'both': {
        'name': 'Test: H4 RSI + D1 + DXY + H1 Entry (SL=15)',
        'timeframe': 'H4',
        'entry_timeframe': 'H1',
        'use_dxy': True,
        'sl_pips': 15,
    },
}


class RSITestStrategy:
    def __init__(self, fx, config_name):
        self.fx = fx
        self.config = TEST_CONFIGS[config_name]
        self.name = config_name
        
        # Results tracking
        self.trades = []
        self.wins = 0
        self.losses = 0
        self.total_pips = 0
        
    def get_historical_data(self, instrument, timeframe, days=30):
        """Fetch historical data from FXCM"""
        try:
            date_to = datetime.now()
            date_from = date_to - timedelta(days=days)
            
            history = self.fx.get_history(
                instrument=instrument,
                timeframe=timeframe,
                date_from=date_from,
                date_to=date_to
            )
            
            if history is None or len(history) == 0:
                logger.warning(f"No data for {instrument} {timeframe}")
                return None
            
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            df = df.rename(columns={'BidClose': 'Close'})
            
            if len(df) < 20:
                logger.warning(f"Insufficient data for {instrument} {timeframe}: {len(df)} bars")
                return None
            
            return df
            
        except Exception as e:
            logger.error(f"Error fetching {instrument} {timeframe}: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def calculate_rsi(self, df, period=14):
        """Calculate RSI"""
        if df is None or 'Close' not in df.columns:
            return df
            
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        
        rs = gain / loss
        df['RSI'] = 100 - (100 / (1 + rs))
        
        return df
    
    def calculate_ma(self, df, period, column='Close'):
        """Calculate moving average"""
        if df is None or column not in df.columns:
            return df
        df[f'MA{period}'] = df[column].rolling(window=period).mean()
        return df
    
    def get_d1_trend(self, instrument):
        """Get D1 trend from D1 data"""
        df = self.get_historical_data(instrument, 'D1', days=60)
        if df is None or len(df) < 30:
            return 'NEUTRAL'
        
        df = self.calculate_ma(df, 20)
        current_price = df['Close'].iloc[-1]
        ma20 = df['MA20'].iloc[-1]
        
        if pd.isna(ma20):
            return 'NEUTRAL'
        
        if current_price > ma20:
            return 'UP'
        elif current_price < ma20:
            return 'DOWN'
        return 'NEUTRAL'
        
        # Simple trend: price > MA20 on D1 = UP
        df = self.calculate_ma(df, 20)
        current_price = df['Close'].iloc[-1]
        ma20 = df['MA20'].iloc[-1]
        
        if pd.isna(ma20):
            return 'NEUTRAL'
        
        if current_price > ma20:
            return 'UP'
        elif current_price < ma20:
            return 'DOWN'
        return 'NEUTRAL'
    
    def get_dxy_signal(self):
        """Get DXY (Dollar Index) signal"""
        # Simplified - use USD/CHF as proxy for DXY
        # If USD/CHF is rising = USD stronger = DXY higher
        try:
            df = self.get_historical_data('USD/CHF', 'D1', days=10)
            if df is None or len(df) < 20:
                return None
            
            df = self.calculate_ma(df, 10)
            
            current = df['Close'].iloc[-1]
            ma10 = df['MA10'].iloc[-1]
            
            if pd.isna(ma10):
                return None
                
            # USD/CHF rising = USD stronger = DXY higher = SHORT bias for EUR/USD
            return 'SHORT' if current > ma10 else 'LONG'
            
        except Exception as e:
            logger.error(f"Error getting DXY signal: {e}")
            return None
    
    def check_h1_entry(self, instrument):
        """Check H1 RSI for entry timing"""
        if 'entry_timeframe' not in self.config:
            return True  # No H1 filter, always allow
        
        df = self.get_historical_data(instrument, 'H1', days=3)
        if df is None or len(df) < 10:
            return True  # No H1 data, allow entry
        
        df = self.calculate_rsi(df, RSI_PERIOD)
        
        # Check if H1 RSI is also at extreme
        current_rsi = df['RSI'].iloc[-1]
        
        # Get H4 signal for context
        h4_df = self.get_historical_data(instrument, 'H4', days=5)
        if h4_df is None:
            return True
        h4_df = self.calculate_rsi(h4_df, RSI_PERIOD)
        h4_rsi = h4_df['RSI'].iloc[-2]
        
        # H1 entry rule: 
        # - For LONG: H4 RSI < 30 AND H1 RSI < 35 (confirming)
        # - For SHORT: H4 RSI > 70 AND H1 RSI > 65 (confirming)
        if h4_rsi < RSI_OVERSOLD:
            return current_rsi < 35  # Confirming oversold
        elif h4_rsi > RSI_OVERBOUGHT:
            return current_rsi > 65  # Confirming overbought
        
        return True
    
    def run_backtest(self, days=90):
        """Run backtest for all pairs"""
        logger.info(f"\n{'='*60}")
        logger.info(f"Testing: {self.config['name']}")
        logger.info(f"{'='*60}")
        
        total_trades = 0
        wins = 0
        losses = 0
        total_pips = 0
        
        # Get DXY signal if enabled
        dxy_signal = self.get_dxy_signal() if self.config.get('use_dxy') else None
        logger.info(f"DXY Signal: {dxy_signal}")
        
        for instrument in PAIRS:
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
            
            # Get H4 data
            df = self.get_historical_data(instrument, 'H4', days=days)
            if df is None:
                continue
            
            df = self.calculate_rsi(df, RSI_PERIOD)
            
            # Get D1 trend
            d1_trend = self.get_d1_trend(instrument)
            
            # Analyze each bar
            for i in range(20, len(df) - 1):
                rsi = df['RSI'].iloc[i]
                prev_rsi = df['RSI'].iloc[i-1]
                close_price = df['Close'].iloc[i]
                
                signal = None
                if rsi < RSI_OVERSOLD and prev_rsi >= RSI_OVERSOLD:
                    signal = 'LONG'
                elif rsi > RSI_OVERBOUGHT and prev_rsi <= RSI_OVERBOUGHT:
                    signal = 'SHORT'
                
                if not signal:
                    continue
                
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
                if not self.check_h1_entry(instrument):
                    continue
                
                # Simulate trade
                sl_pips = self.config['sl_pips']
                tp_pips = TP_PIPS
                
                direction = 1 if signal == 'LONG' else -1
                
                # Simulate price movement (simplified)
                # Use next 50 bars to see if TP or SL hit
                entry_price = close_price
                tp_price = entry_price + (tp_pips * pip_mult * direction)
                sl_price = entry_price - (sl_pips * pip_mult * direction)
                
                # Check next bars for TP/SL
                trade_result = None
                for j in range(i+1, min(i+50, len(df))):
                    future_price = df['Close'].iloc[j]
                    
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
                    if trade_result > 0:
                        wins += 1
                    else:
                        losses += 1
        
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
        }
        
        logger.info(f"\nResults for {self.config['name']}:")
        logger.info(f"  Trades: {total_trades}")
        logger.info(f"  Win Rate: {win_rate:.1f}%")
        logger.info(f"  Total Pips: {total_pips:.0f}")
        logger.info(f"  Avg Pips: {avg_pips:.1f}")
        
        return result


def main():
    parser = argparse.ArgumentParser(description='RSI Strategy Improvement Test')
    parser.add_argument('--days', type=int, default=90, help='Days to test')
    parser.add_argument('--config', type=str, default='all', 
                        choices=['all', 'baseline', 'h1_entry', 'dxy_filter', 'both'],
                        help='Test configuration')
    parser.add_argument('--username', type=str, required=True, help='FXCM username')
    parser.add_argument('--password', type=str, required=True, help='FXCM password')
    parser.add_argument('--url', type=str, default='https://www.fxcorporate.com/Hosts.jsp',
                        help='FXCM URL')
    parser.add_argument('--connection', type=str, default='Demo', help='Connection type')
    
    args = parser.parse_args()
    
    # Create logs directory
    os.makedirs('logs', exist_ok=True)
    
    logger.info("=" * 60)
    logger.info("RSI STRATEGY IMPROVEMENT TEST")
    logger.info("=" * 60)
    logger.info(f"Test Period: {args.days} days")
    logger.info(f"RSI Period: {RSI_PERIOD}")
    logger.info(f"RSI Oversold: {RSI_OVERSOLD}, Overbought: {RSI_OVERBOUGHT}")
    logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS_CURRENT}/{SL_PIPS_NEW} pips")
    logger.info("=" * 60)
    
    # Connect to FXCM
    try:
        logger.info("Connecting to FXCM...")
        with ForexConnect() as fx:
            fx.login(args.username, args.password, args.url, args.connection)
            logger.info("Connected successfully")
            
            # Run tests
            results = []
            
            configs_to_test = ['baseline', 'h1_entry', 'dxy_filter', 'both'] if args.config == 'all' else [args.config]
            
            for config_name in configs_to_test:
                strategy = RSITestStrategy(fx, config_name)
                result = strategy.run_backtest(args.days)
                results.append(result)
            
            # Summary
            logger.info("\n" + "=" * 60)
            logger.info("SUMMARY - ALL CONFIGS COMPARED")
            logger.info("=" * 60)
            
            for r in results:
                logger.info(f"\n{r['name']}")
                logger.info(f"  Trades: {r['trades']}, WR: {r['win_rate']:.1f}%, Avg: {r['avg_pips']:.1f}, Total: {r['total_pips']:.0f}")
            
            # Save results
            with open('results/improvement_test_results.json', 'w') as f:
                json.dump(results, f, indent=2)
            
            logger.info(f"\nResults saved to results/improvement_test_results.json")
            
            fx.logout()
            
    except Exception as e:
        logger.error(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()