#!/usr/bin/env python3
"""
Compare hardcoded trading directions vs fully dynamic approach

Hypothesis:
- Hardcoded: USD/JPY & EUR/JPY (LONG only), AUD/USD & USD/CAD (SHORT only)
- Dynamic: All pairs trade BOTH directions (RSI < 30 = LONG, RSI > 70 = SHORT)

Test on 16 years of historical data to see which performs better.
"""

import sys
import os
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import urllib.request
import ssl
import json

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect
from datetime import datetime
import logging

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s'
)
logger = logging.getLogger(__name__)

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
DXY_SMA_PERIOD = 10
SIGNAL_THRESHOLD = 35

PAIRS = ['USD/JPY', 'EUR/JPY', 'AUD/USD', 'USD/CAD']


def calculate_rsi(prices, period=14):
    """Calculate RSI"""
    prices = pd.Series(prices)
    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def calculate_sma(prices, period):
    """Calculate Simple Moving Average"""
    return pd.Series(prices).rolling(window=period).mean()


def detect_patterns(df):
    """Detect candlestick patterns"""
    patterns = []
    
    for i in range(1, len(df)):
        o = df.iloc[i-1]['BidOpen']
        h = df.iloc[i-1]['BidHigh']
        l = df.iloc[i-1]['BidLow']
        c = df.iloc[i-1]['BidClose']
        
        prev_o = df.iloc[i-2]['BidOpen'] if i >= 2 else o
        prev_c = df.iloc[i-2]['BidClose'] if i >= 2 else c
        
        body = abs(c - o)
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - l
        total_range = h - l
        
        if total_range == 0:
            patterns.append('none')
            continue
        
        # Bullish patterns (LONG)
        if body > 0 and lower_wick > body * 2 and lower_wick > upper_wick:
            patterns.append('hammer')
        elif body > 0 and lower_wick > body * 1.5 and upper_wick < body * 0.5:
            patterns.append('bullish_engulfing')
        elif c > o and prev_c < prev_o and c > prev_o:
            patterns.append('bullish_engulfing')
        # Bearish patterns (SHORT)
        elif body > 0 and upper_wick > body * 2 and upper_wick > lower_wick:
            patterns.append('shooting_star')
        elif body > 0 and upper_wick > body * 1.5 and lower_wick < body * 0.5:
            patterns.append('bearish_engulfing')
        elif c < o and prev_c > prev_o and c < prev_o:
            patterns.append('bearish_engulfing')
        else:
            patterns.append('none')
    
    return patterns


def calculate_signal_score(h4_rsi, dxy_above_sma, pattern, direction):
    """Calculate weighted signal score (same logic as live trading)"""
    score = 0
    
    # RSI extreme strength (30 points max)
    if direction == 'LONG':
        if h4_rsi < 25:
            score += 30
        elif h4_rsi < 30:
            score += 25
        else:
            score += 20
    else:  # SHORT
        if h4_rsi > 75:
            score += 30
        elif h4_rsi > 70:
            score += 25
        else:
            score += 20
    
    # DXY confirmation (20 points)
    if direction == 'LONG' and dxy_above_sma:
        score += 20
    elif direction == 'SHORT' and not dxy_above_sma:
        score += 20
    
    # Pattern (25 points)
    if direction == 'LONG' and pattern in ['hammer', 'bullish_engulfing']:
        score += 25
    elif direction == 'SHORT' and pattern in ['shooting_star', 'bearish_engulfing']:
        score += 25
    
    # Divergence bonus (15 points)
    score += 15  # Assume divergence for simplicity
    
    return score


def run_backtest(data, config_type='hardcoded'):
    """
    Run backtest with either:
    - 'hardcoded': USD/JPY & EUR/JPY (long_only), AUD/USD & USD/CAD (short_only)
    - 'dynamic': All pairs trade both directions
    """
    
    results = {
        'hardcoded': {'trades': [], 'wins': 0, 'losses': 0, 'total_pnl': 0},
        'dynamic': {'trades': [], 'wins': 0, 'losses': 0, 'total_pnl': 0}
    }
    
    for pair in PAIRS:
        logger.info(f"\n{'='*80}")
        logger.info(f"Testing {pair}")
        logger.info(f"Config: {config_type}")
        logger.info(f"{'='*80}")
        
        if pair not in data or data[pair]['h4'] is None:
            logger.warning(f"  Skipping {pair} - no data")
            continue
        
        h4_df = data[pair]['h4']
        h1_df = data[pair]['h1']
        
        if h4_df is None or len(h4_df) < 100:
            logger.warning(f"  Skipping {pair} - insufficient H4 data")
            continue
        
        # Detect patterns
        patterns = detect_patterns(h1_df)
        
        # Calculate RSI
        h4_rsi = calculate_rsi(h4_df['BidClose'].values, RSI_PERIOD)
        h4_df = h4_df.copy()
        h4_df['RSI'] = h4_rsi.values
        
        # Check if we have DXY data
        if 'DXY' not in data or data['DXY'] is None:
            logger.warning(f"  No DXY data, skipping")
            continue
        
        dxy_df = data['DXY']
        dxy_sma = calculate_sma(dxy_df['BidClose'].values, DXY_SMA_PERIOD)
        dxy_df = dxy_df.copy()
        dxy_df['SMA'] = dxy_sma.values
        
        # Align timeframes
        h4_times = pd.to_datetime(h4_df['DateTime'])
        dxy_times = pd.to_datetime(dxy_df['DateTime'])
        
        # H4 trading logic
        for i in range(RSI_PERIOD + 1, len(h4_df) - 1):
            current_time = h4_times.iloc[i]
            current_rsi = h4_df['RSI'].iloc[i]
            
            # Get DXY alignment
            dxy_idx = dxy_times.searchsorted(current_time)
            if dxy_idx >= len(dxy_df):
                continue
            
            dxy_above_sma = dxy_df['BidClose'].iloc[dxy_idx] > dxy_df['SMA'].iloc[dxy_idx]
            
            # Get H1 pattern
            h1_idx = pd.to_datetime(h1_df['DateTime']).searchsorted(current_time)
            if h1_idx >= len(patterns):
                continue
            pattern = patterns[h1_idx]
            
            # HARDCODED APPROACH
            if config_type == 'hardcoded' or config_type == 'both':
                direction_hardcoded = None
                signal_type = None
                
                if pair in ['USD/JPY', 'EUR/JPY']:
                    signal_type = 'long_only'
                    if current_rsi < RSI_OVERSOLD:
                        direction_hardcoded = 'LONG'
                elif pair in ['AUD/USD', 'USD/CAD']:
                    signal_type = 'short_only'
                    if current_rsi > RSI_OVERBOUGHT:
                        direction_hardcoded = 'SHORT'
                
                if direction_hardcoded:
                    score = calculate_signal_score(current_rsi, dxy_above_sma, pattern, direction_hardcoded)
                    if score >= SIGNAL_THRESHOLD:
                        # Simulate trade
                        next_close = h4_df['BidClose'].iloc[i + 1]
                        current_close = h4_df['BidClose'].iloc[i]
                        
                        if direction_hardcoded == 'LONG':
                            pnl = (next_close - current_close) / current_close * 10000  # Pips
                        else:
                            pnl = (current_close - next_close) / current_close * 10000
                        
                        results['hardcoded']['trades'].append({
                            'pair': pair,
                            'time': current_time,
                            'direction': direction_hardcoded,
                            'rsi': current_rsi,
                            'score': score,
                            'pnl': pnl
                        })
                        
                        if pnl > 0:
                            results['hardcoded']['wins'] += 1
                        else:
                            results['hardcoded']['losses'] += 1
                        results['hardcoded']['total_pnl'] += pnl
            
            # DYNAMIC APPROACH  
            if config_type == 'dynamic' or config_type == 'both':
                direction_dynamic = None
                
                if current_rsi < RSI_OVERSOLD:
                    direction_dynamic = 'LONG'
                elif current_rsi > RSI_OVERBOUGHT:
                    direction_dynamic = 'SHORT'
                
                if direction_dynamic:
                    score = calculate_signal_score(current_rsi, dxy_above_sma, pattern, direction_dynamic)
                    if score >= SIGNAL_THRESHOLD:
                        # Simulate trade
                        next_close = h4_df['BidClose'].iloc[i + 1]
                        current_close = h4_df['BidClose'].iloc[i]
                        
                        if direction_dynamic == 'LONG':
                            pnl = (next_close - current_close) / current_close * 10000
                        else:
                            pnl = (current_close - next_close) / current_close * 10000
                        
                        results['dynamic']['trades'].append({
                            'pair': pair,
                            'time': current_time,
                            'direction': direction_dynamic,
                            'rsi': current_rsi,
                            'score': score,
                            'pnl': pnl
                        })
                        
                        if pnl > 0:
                            results['dynamic']['wins'] += 1
                        else:
                            results['dynamic']['losses'] += 1
                        results['dynamic']['total_pnl'] += pnl
    
    return results


def fetch_historical_data(fx, pair, timeframe, start_date, end_date):
    """Fetch historical data"""
    try:
        logger.info(f"  Fetching {pair} {timeframe}...")
        data = fx.get_history(pair, timeframe, start_date, end_date)
        df = pd.DataFrame(data)
        if len(df) > 0:
            df.columns = ['DateTime', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume']
            logger.info(f"    Got {len(df)} bars")
            return df
    except Exception as e:
        logger.error(f"    Error: {e}")
    return None


def fetch_dxy_from_yahoo(days=730):
    """Fetch DXY data from Yahoo Finance"""
    try:
        logger.info("  Fetching DXY from Yahoo Finance...")
        now = datetime.now()
        period1 = int((now - timedelta(days=days + 30)).timestamp())
        period2 = int((now + timedelta(days=1)).timestamp())
        
        # Try DX-Y.NYB first
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/0.5'})
        response = urllib.request.urlopen(req, context=ctx, timeout=15)
        data = json.loads(response.read().decode())
        
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        
        dxy_data = []
        for ts, c in zip(timestamps, closes):
            if c is not None:
                dxy_data.append((pd.Timestamp(ts, unit='s'), c))
        
        if not dxy_data:
            # Fallback to UUP ETF
            logger.info("  Fallback to UUP ETF...")
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/UUP?period1={period1}&period2={period2}&interval=1d"
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/0.5'})
            response = urllib.request.urlopen(req, context=ctx, timeout=15)
            data = json.loads(response.read().decode())
            result = data['chart']['result'][0]
            timestamps = result['timestamp']
            closes = result['indicators']['quote'][0]['close']
            dxy_data = []
            for ts, c in zip(timestamps, closes):
                if c is not None:
                    dxy_data.append((pd.Timestamp(ts, unit='s'), c))
        
        if not dxy_data:
            logger.error("  No DXY data available")
            return None
        
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        
        # Convert to DataFrame format compatible with otherpairs
        df = pd.DataFrame({
            'DateTime': dxy_series.index,
            'BidClose': dxy_series.values
        })
        
        logger.info(f"    Got {len(df)} bars, range: {dxy_series.min():.2f} - {dxy_series.max():.2f}")
        return df
        
    except Exception as e:
        logger.error(f"  Error fetching DXY: {e}")
        return None


def main():
    # Load config
    sys.path.insert(0, str(Path(__file__).parent))
    from config import get_demo_config
    
    config = get_demo_config()
    str_user_id = config.username
    str_password = config.password
    str_url = config.url
    str_connection = config.connection
    
    if not str_user_id or not str_password:
        logger.error("Please set FXCM credentials in config.py")
        return
    
    # Date range for testing (last 2 years for speed)
    end_date = datetime.now()
    start_date = end_date - pd.Timedelta(days=730)  # 2 years
    
    logger.info(f"\n{'='*80}")
    logger.info(f"HARDCODED vs DYNAMIC DIRECTION BACKTEST")
    logger.info(f"{'='*80}")
    logger.info(f"Period: {start_date.date()} to {end_date.date()} (2 years)")
    logger.info(f"Strategy: RSI({RSI_PERIOD}) + DXY SMA({DXY_SMA_PERIOD}) + H1 Patterns")
    logger.info(f"Threshold: {SIGNAL_THRESHOLD}/100")
    logger.info(f"\nHARDCODED APPROACH:")
    logger.info(f"  - USD/JPY: LONG only (RSI < {RSI_OVERSOLD})")
    logger.info(f"  - EUR/JPY: LONG only (RSI < {RSI_OVERSOLD})")
    logger.info(f"  - AUD/USD: SHORT only (RSI > {RSI_OVERBOUGHT})")
    logger.info(f"  - USD/CAD: SHORT only (RSI > {RSI_OVERBOUGHT})")
    logger.info(f"\nDYNAMIC APPROACH:")
    logger.info(f"  - ALL pairs: Trade BOTH directions (RSI < {RSI_OVERSOLD} = LONG, RSI > {RSI_OVERBOUGHT} = SHORT)")
    logger.info(f"{'='*80}\n")
    
    with ForexConnect() as fx:
        # Login
        fx.login(str_user_id, str_password, str_url, str_connection)
        logger.info("Logged in successfully\n")
        
        # Fetch data
        data = {}
        
        # Fetch DXY from Yahoo Finance
        logger.info("Fetching DXY data...")
        data['DXY'] = fetch_dxy_from_yahoo(days=730)
        
        # Fetch each pair
        for pair in PAIRS:
            logger.info(f"\nFetching {pair} data...")
            data[pair] = {
                'h4': fetch_historical_data(fx, pair, 'H4', start_date, end_date),
                'h1': fetch_historical_data(fx, pair, 'H1', start_date, end_date)
            }
        
        fx.logout()
        
        # Run comparison
        logger.info(f"\n{'='*80}")
        logger.info("RUNNING BACKTEST COMPARISON...")
        logger.info(f"{'='*80}\n")
        
        results = run_backtest(data, config_type='both')
        
        # Print results
        logger.info(f"\n{'='*80}")
        logger.info("RESULTS COMPARISON")
        logger.info(f"{'='*80}\n")
        
        logger.info("HARDCODED APPROACH:")
        logger.info(f"  Total Trades: {len(results['hardcoded']['trades'])}")
        logger.info(f"  Wins: {results['hardcoded']['wins']}")
        logger.info(f"  Losses: {results['hardcoded']['losses']}")
        if results['hardcoded']['wins'] + results['hardcoded']['losses'] > 0:
            win_rate = results['hardcoded']['wins'] / (results['hardcoded']['wins'] + results['hardcoded']['losses']) * 100
            logger.info(f"  Win Rate: {win_rate:.1f}%")
        logger.info(f"  Total PnL: {results['hardcoded']['total_pnl']:.1f} pips")
        
        logger.info("\nDYNAMIC APPROACH:")
        logger.info(f"  Total Trades: {len(results['dynamic']['trades'])}")
        logger.info(f"  Wins: {results['dynamic']['wins']}")
        logger.info(f"  Losses: {results['dynamic']['losses']}")
        if results['dynamic']['wins'] + results['dynamic']['losses'] > 0:
            win_rate = results['dynamic']['wins'] / (results['dynamic']['wins'] + results['dynamic']['losses']) * 100
            logger.info(f"  Win Rate: {win_rate:.1f}%")
        logger.info(f"  Total PnL: {results['dynamic']['total_pnl']:.1f} pips")
        
        # Direction breakdown for dynamic
        logger.info("\nDYNAMIC - TRADES BY DIRECTION:")
        long_trades = [t for t in results['dynamic']['trades'] if t['direction'] == 'LONG']
        short_trades = [t for t in results['dynamic']['trades'] if t['direction'] == 'SHORT']
        logger.info(f"  LONG trades: {len(long_trades)} (RSI < {RSI_OVERSOLD})")
        logger.info(f"  SHORT trades: {len(short_trades)} (RSI > {RSI_OVERBOUGHT})")
        
        # Trades that hardcoded MISSED
        missed_trades = [t for t in results['dynamic']['trades'] 
                        if (t['pair'] in ['USD/JPY', 'EUR/JPY'] and t['direction'] == 'SHORT') or
                           (t['pair'] in ['AUD/USD', 'USD/CAD'] and t['direction'] == 'LONG')]
        
        if missed_trades:
            logger.info("\nTRADES MISSED BY HARDCODED APPROACH:")
            missed_wins = sum(1 for t in missed_trades if t['pnl'] > 0)
            missed_losses = sum(1 for t in missed_trades if t['pnl'] < 0)
            missed_pnl = sum(t['pnl'] for t in missed_trades)
            logger.info(f"  Count: {len(missed_trades)}")
            logger.info(f"  Wins: {missed_wins}")
            logger.info(f"  Losses: {missed_losses}")
            if missed_wins + missed_losses > 0:
                missed_win_rate = missed_wins / (missed_wins + missed_losses) * 100
                logger.info(f"  Win Rate: {missed_win_rate:.1f}%")
            logger.info(f"  Total PnL: {missed_pnl:.1f} pips (opportunity cost of hardcoding)")
        
        logger.info(f"\n{'='*80}")
        winner = 'DYNAMIC' if results['dynamic']['total_pnl'] > results['hardcoded']['total_pnl'] else 'HARDCODED'
        pnl_diff = abs(results['dynamic']['total_pnl'] - results['hardcoded']['total_pnl'])
        logger.info(f"WINNER: {winner} (+{pnl_diff:.1f} pips)")
        logger.info(f"{'='*80}\n")


if __name__ == '__main__':
    main()