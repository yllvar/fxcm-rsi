#!/usr/bin/env python3
"""
Analyze Missed Trading Opportunities Due to Hardcoded Directions

This script checks what trades would have been possible in recent hours
if we had been using dynamic direction (all pairs trade both directions)
vs the hardcoded approach that was in place.
"""

import sys
import os
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect
from config import get_demo_config

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s'
)
logger = logging.getLogger(__name__)

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
DXY_SMA_PERIOD = 10

PAIRS_HARDCODED = {
    'USD/JPY': 'long_only',
    'EUR/JPY': 'long_only',
    'AUD/USD': 'short_only',
    'USD/CAD': 'short_only',
}


def calculate_rsi(prices, period=14):
    prices = pd.Series(prices)
    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def fetch_dxy_from_yahoo(days=60):
    import urllib.request
    import ssl
    import json
    
    now = datetime.now()
    period1 = int((now - timedelta(days=days + 30)).timestamp())
    period2 = int((now + timedelta(days=1)).timestamp())
    
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
    
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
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
        return None
    
    dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
    dxy_series.sort_index(inplace=True)
    
    return dxy_series


def analyze_missed_opportunities(hours_back=24):
    """
    Analyze what trades were missed in the last N hours due to hardcoded directions
    """
    
    config = get_demo_config()
    
    logger.info(f"\n{'='*80}")
    logger.info(f"MISSED OPPORTUNITIES ANALYSIS - Last {hours_back} Hours")
    logger.info(f"{'='*80}")
    logger.info(f"Comparing:")
    logger.info(f"  HARDCODED: USD/JPY & EUR/JPY (LONG only), AUD/USD & USD/CAD (SHORT only)")
    logger.info(f"  DYNAMIC: ALL pairs trade BOTH directions")
    logger.info(f"{'='*80}\n")
    
    with ForexConnect() as fx:
        fx.login(config.username, config.password, config.url, config.connection)
        logger.info("Connected to FXCM\n")
        
        # Fetch DXY
        logger.info("Fetching DXY data...")
        dxy_daily = fetch_dxy_from_yahoo(days=60)
        
        if dxy_daily is None:
            logger.error("Failed to fetch DXY data")
            return
        
        logger.info(f"DXY: {len(dxy_daily)} bars, range: {dxy_daily.min():.2f} - {dxy_daily.max():.2f}\n")
        
        # Time window
        end_time = datetime.now()
        start_time = end_time - timedelta(hours=hours_back)
        
        opportunities = {
            'hardcoded': [],
            'dynamic': [],
            'blocked_by_hardcoding': []
        }
        
        for pair in PAIRS_HARDCODED.keys():
            logger.info(f"\n{'='*80}")
            logger.info(f"Analyzing {pair}")
            logger.info(f"{'='*80}")
            
            # Fetch H4 data
            logger.info(f"Fetching {pair} H4 data...")
            data = fx.get_history(pair, 'H4', start_time - timedelta(days=7), end_time)
            
            if data is None or len(data) == 0:
                logger.warning(f"  No data for {pair}")
                continue
            
            df = pd.DataFrame(data)
            df.columns = ['DateTime', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume']
            df['DateTime'] = pd.to_datetime(df['DateTime'])
            df = df.set_index('DateTime')
            
            logger.info(f"  {len(df)} bars fetched")
            
            # Calculate RSI
            rsi = calculate_rsi(df['BidClose'], RSI_PERIOD)
            df['RSI'] = rsi.values
            
            # Align DXY
            dxy_aligned = dxy_daily.reindex(df.index, method='ffill')
            dxy_sma = dxy_aligned.rolling(window=DXY_SMA_PERIOD).mean()
            df['DXY'] = dxy_aligned.values
            df['DXY_SMA'] = dxy_sma.values
            
            # Filter to time window
            df_window = df[df.index >= start_time]
            
            logger.info(f"  Analyzing {len(df_window)} H4 bars in time window\n")
            
            # Check each bar
            for idx in df_window.index:
                row = df_window.loc[idx]
                
                if pd.isna(row['RSI']) or pd.isna(row['DXY']) or pd.isna(row['DXY_SMA']):
                    continue
                
                rsi_val = row['RSI']
                dxy_val = row['DXY']
                dxy_sma_val = row['DXY_SMA']
                
                # Check for signals
                long_signal = rsi_val < RSI_OVERSOLD and dxy_val >= dxy_sma_val
                short_signal = rsi_val > RSI_OVERBOUGHT and dxy_val <= dxy_sma_val
                
                hardcoded_type = PAIRS_HARDCODED[pair]
                
                # HARDCODED approach
                hardcoded_signal = False
                hardcoded_direction = None
                
                if hardcoded_type == 'long_only':
                    if long_signal:
                        hardcoded_signal = True
                        hardcoded_direction = 'LONG'
                elif hardcoded_type == 'short_only':
                    if short_signal:
                        hardcoded_signal = True
                        hardcoded_direction = 'SHORT'
                
                # DYNAMIC approach
                dynamic_signal = False
                dynamic_direction = None
                
                if long_signal:
                    dynamic_signal = True
                    dynamic_direction = 'LONG'
                elif short_signal:
                    dynamic_signal = True
                    dynamic_direction = 'SHORT'
                
                # Record
                opp = {
                    'pair': pair,
                    'time': idx,
                    'rsi': rsi_val,
                    'dxy': dxy_val,
                    'dxy_sma': dxy_sma_val,
                    'direction': dynamic_direction if dynamic_signal else None,
                    'price': row['BidClose']
                }
                
                if dynamic_signal:
                    opportunities['dynamic'].append(opp)
                    logger.info(f"  DYNAMIC: {pair} {dynamic_direction} at {idx}")
                    logger.info(f"    RSI={rsi_val:.2f}, DXY={dxy_val:.2f} vs SMA={dxy_sma_val:.2f}")
                    
                    if hardcoded_signal:
                        opportunities['hardcoded'].append(opp)
                        logger.info(f"    ✓ ACCEPTED by hardcoded (would trade)")
                    else:
                        opportunities['blocked_by_hardcoding'].append(opp)
                        logger.info(f"    ✗ BLOCKED by hardcoded (direction not allowed)")
        
        fx.logout()
        
        # Summary
        logger.info(f"\n{'='*80}")
        logger.info(f"SUMMARY - Last {hours_back} Hours")
        logger.info(f"{'='*80}\n")
        
        logger.info(f"Dynamic Approach (allows both directions):")
        logger.info(f"  Total opportunities: {len(opportunities['dynamic'])}")
        
        long_ops = [o for o in opportunities['dynamic'] if o['direction'] == 'LONG']
        short_ops = [o for o in opportunities['dynamic'] if o['direction'] == 'SHORT']
        logger.info(f"  LONG signals: {len(long_ops)} (RSI < {RSI_OVERSOLD})")
        logger.info(f"  SHORT signals: {len(short_ops)} (RSI > {RSI_OVERBOUGHT})")
        
        logger.info(f"\nHardcoded Approach (direction restricted):")
        logger.info(f"  Total opportunities: {len(opportunities['hardcoded'])}")
        logger.info(f"  Blocked opportunities: {len(opportunities['blocked_by_hardcoding'])}")
        
        if opportunities['blocked_by_hardcoding']:
            logger.info(f"\n{'='*80}")
            logger.info(f"MISSED OPPORTUNITIES (BLOCKED BY HARDCODED DIRECTIONS):")
            logger.info(f"{'='*80}\n")
            
            by_pair = {}
            for opp in opportunities['blocked_by_hardcoding']:
                if opp['pair'] not in by_pair:
                    by_pair[opp['pair']] = []
                by_pair[opp['pair']].append(opp)
            
            for pair, opps in by_pair.items():
                logger.info(f"\n{pair}:")
                logger.info(f"  Blocked direction: {opps[0]['direction']}")
                logger.info(f"  Blocked by: {PAIRS_HARDCODED[pair]}")
                logger.info(f"  Missed trades: {len(opps)}")
                logger.info(f"  Times:")
                for opp in opps:
                    logger.info(f"    {opp['time']} - RSI={opp['rsi']:.2f}, Price={opp['price']:.5f}")
            
            # Calculate estimated potential profit
            logger.info(f"\n{'='*80}")
            logger.info(f"ESTIMATED PROFIT IMPACT:")
            logger.info(f"{'='*80}\n")
            
            # Get current prices to estimate P&L
            logger.info(f"Total missed opportunities: {len(opportunities['blocked_by_hardcoding'])}")
            logger.info(f"Assuming 50% win rate (from backtest):")
            logger.info(f"  Expected wins: ~{len(opportunities['blocked_by_hardcoding']) * 0.5:.0f}")
            logger.info(f"  Expected losses: ~{len(opportunities['blocked_by_hardcoding']) * 0.5:.0f}")
            logger.info(f"  Average win: ~30 pips (based on TP=30)")
            logger.info(f"  Average loss: ~10 pips (based on SL=10)")
            logger.info(f"  Expected P&L: ~{(len(opportunities['blocked_by_hardcoding']) * 0.5 * 30) - (len(opportunities['blocked_by_hardcoding']) * 0.5 * 10):.0f} pips")
            logger.info(f"  Opportunity cost: ~${(len(opportunities['blocked_by_hardcoding']) * 0.5 * 30 - len(opportunities['blocked_by_hardcoding']) * 0.5 * 10) * 10:.0f} (assuming $10/pip)")
        
        logger.info(f"\n{'='*80}\n")


if __name__ == '__main__':
    hours = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    analyze_missed_opportunities(hours_back=hours)