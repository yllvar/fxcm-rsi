#!/usr/bin/env python3
"""
Analyze actual price movement after blocked signals to verify opportunity cost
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


def analyze_actual_performance():
    """
    Analyze what actually happened after blocked signals
    """
    
    config = get_demo_config()
    
    logger.info(f"\n{'='*80}")
    logger.info(f"ACTUAL PERFORMANCE ANALYSIS - What Happened After Blocked Signals?")
    logger.info(f"{'='*80}\n")
    
    with ForexConnect() as fx:
        fx.login(config.username, config.password, config.url, config.connection)
        logger.info("Connected to FXCM\n")
        
        # Fetch DXY
        dxy_daily = fetch_dxy_from_yahoo(days=60)
        
        if dxy_daily is None:
            logger.error("Failed to fetch DXY data")
            return
        
        # Time window - last 72 hours to capture the signals and their aftermath
        end_time = datetime.now()
        start_time = end_time - timedelta(hours=72)
        
        # Analyze USD/JPY SHORT signals (blocked by long_only)
        logger.info(f"\n{'='*80}")
        logger.info(f"USD/JPY - BLOCKED SHORT SIGNALS")
        logger.info(f"Hardcoded direction: LONG ONLY")
        logger.info(f"{'='*80}\n")
        
        pair = 'USD/JPY'
        data = fx.get_history(pair, 'H4', start_time - timedelta(days=10), end_time)
        
        if data is None or len(data) == 0:
            logger.warning("No data")
            return
        
        df = pd.DataFrame(data)
        df.columns = ['DateTime', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume']
        df['DateTime'] = pd.to_datetime(df['DateTime'])
        df = df.set_index('DateTime')
        
        # Calculate RSI
        rsi = calculate_rsi(df['BidClose'], RSI_PERIOD)
        df['RSI'] = rsi.values
        
        # Align DXY
        dxy_aligned = dxy_daily.reindex(df.index, method='ffill')
        dxy_sma = dxy_aligned.rolling(window=DXY_SMA_PERIOD).mean()
        df['DXY'] = dxy_aligned.values
        df['DXY_SMA'] = dxy_sma.values
        
        # Find SHORT signals (RSI > 70 + DXY below SMA)
        df_signals = df[df.index >= start_time - timedelta(hours=24)]
        
        signal_times = []
        for idx in df_signals.index:
            row = df_signals.loc[idx]
            
            if pd.isna(row['RSI']) or pd.isna(row['DXY']) or pd.isna(row['DXY_SMA']):
                continue
            
            rsi_val = row['RSI']
            dxy_val = row['DXY']
            dxy_sma_val = row['DXY_SMA']
            
            short_signal = rsi_val > RSI_OVERBOUGHT and dxy_val <= dxy_sma_val
            
            if short_signal:
                signal_times.append({
                    'time': idx,
                    'rsi': rsi_val,
                    'dxy': dxy_val,
                    'dxy_sma': dxy_sma_val,
                    'price': row['BidClose']
                })
        
        if not signal_times:
            logger.info("No blocked SHORT signals found in the analysis period\n")
        else:
            logger.info(f"Found {len(signal_times)} blocked SHORT signal(s)\n")
            
            for sig in signal_times:
                logger.info(f"\n Signal Time: {sig['time']}")
                logger.info(f"  Entry Price: {sig['price']:.5f}")
                logger.info(f"  RSI: {sig['rsi']:.2f} (overbought >70)")
                logger.info(f"  DXY: {sig['dxy']:.2f} vs SMA {sig['dxy_sma']:.2f}")
                logger.info(f"  Direction: SHORT (blocked by long_only)")
                
                # Find price movement in next bars
                sig_idx = df.index.get_loc(sig['time'])
                
                # Check actual price movement after signal
                for bars_after in [1, 2, 3, 6, 12]:  # 4h, 8h, 12h, 24h, 48h
                    if sig_idx + bars_after < len(df):
                        future_row = df.iloc[sig_idx + bars_after]
                        future_price = future_row['BidClose']
                        
                        if bars_after == 1:
                            price_change = (sig['price'] - future_price) * 100  # Convert to pips
                            bars_label = "4h"
                        elif bars_after == 2:
                            price_change = (sig['price'] - future_price) * 100
                            bars_label = "8h"
                        elif bars_after == 3:
                            price_change = (sig['price'] - future_price) * 100
                            bars_label = "12h"
                        elif bars_after == 6:
                            price_change = (sig['price'] - future_price) * 100
                            bars_label = "24h"
                        elif bars_after == 12:
                            price_change = (sig['price'] - future_price) * 100
                            bars_label = "48h"
                        
                        # For SHORT: positive means price dropped (profit)
                        #            negative means price rose (loss)
                        profit_pips = price_change
                        
                        logger.info(f"  {bars_label} later: Price={future_price:.5f}, P&L={profit_pips:+.1f} pips ({'PROFIT' if profit_pips > 0 else 'LOSS'})")
        
        # Also show what USD/CAD did (it wasn't blocked)
        logger.info(f"\n\n{'='*80}")
        logger.info(f"USD/CAD - ACCEPTED SHORT SIGNALS (Not Blocked)")
        logger.info(f"Hardcoded direction: SHORT ONLY (matched)")
        logger.info(f"{'='*80}\n")
        
        pair = 'USD/CAD'
        data = fx.get_history(pair, 'H4', start_time - timedelta(days=10), end_time)
        
        if data is None or len(data) == 0:
            logger.warning("No data")
            return
        
        df = pd.DataFrame(data)
        df.columns = ['DateTime', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume']
        df['DateTime'] = pd.to_datetime(df['DateTime'])
        df = df.set_index('DateTime')
        
        # Calculate RSI
        rsi = calculate_rsi(df['BidClose'], RSI_PERIOD)
        df['RSI'] = rsi.values
        
        # Align DXY
        dxy_aligned = dxy_daily.reindex(df.index, method='ffill')
        dxy_sma = dxy_aligned.rolling(window=DXY_SMA_PERIOD).mean()
        df['DXY'] = dxy_aligned.values
        df['DXY_SMA'] = dxy_sma.values
        
        # Find SHORT signals
        df_signals = df[df.index >= start_time - timedelta(hours=24)]
        
        signal_times = []
        for idx in df_signals.index:
            row = df_signals.loc[idx]
            
            if pd.isna(row['RSI']) or pd.isna(row['DXY']) or pd.isna(row['DXY_SMA']):
                continue
            
            rsi_val = row['RSI']
            dxy_val = row['DXY']
            dxy_sma_val = row['DXY_SMA']
            
            short_signal = rsi_val > RSI_OVERBOUGHT and dxy_val <= dxy_sma_val
            
            if short_signal:
                signal_times.append({
                    'time': idx,
                    'rsi': rsi_val,
                    'dxy': dxy_val,
                    'dxy_sma': dxy_sma_val,
                    'price': row['BidClose']
                })
        
        if not signal_times:
            logger.info("No accepted SHORT signals found in the analysis period\n")
        else:
            logger.info(f"Found {len(signal_times)} accepted SHORT signal(s)\n")
            
            for sig in signal_times:
                logger.info(f"\n  Signal Time: {sig['time']}")
                logger.info(f"  Entry Price: {sig['price']:.5f}")
                logger.info(f"  RSI: {sig['rsi']:.2f} (overbought >70)")
                logger.info(f"  DXY: {sig['dxy']:.2f} vs SMA {sig['dxy_sma']:.2f}")
                logger.info(f"  Direction: SHORT (accepted by short_only)")
                
                # Find price movement in next bars
                sig_idx = df.index.get_loc(sig['time'])
                
                # Check actual price movement after signal
                for bars_after in [1, 2, 3, 6, 12]:  # 4h, 8h, 12h, 24h, 48h
                    if sig_idx + bars_after < len(df):
                        future_row = df.iloc[sig_idx + bars_after]
                        future_price = future_row['BidClose']
                        
                        if bars_after == 1:
                            price_change = (sig['price'] - future_price) / sig['price'] * 10000  # Pips for USD/CAD
                            bars_label = "4h"
                        elif bars_after == 2:
                            price_change = (sig['price'] - future_price) / sig['price'] * 10000
                            bars_label = "8h"
                        elif bars_after == 3:
                            price_change = (sig['price'] -future_price) / sig['price'] * 10000
                            bars_label = "12h"
                        elif bars_after == 6:
                            price_change = (sig['price'] - future_price) / sig['price'] * 10000
                            bars_label = "24h"
                        elif bars_after == 12:
                            price_change = (sig['price'] -future_price) / sig['price'] * 10000
                            bars_label = "48h"
                        
                        profit_pips = price_change
                        
                        logger.info(f"  {bars_label} later: Price={future_price:.5f}, P&L={profit_pips:+.1f} pips ({'PROFIT' if profit_pips > 0 else 'LOSS'})")
        
        fx.logout()
        
        logger.info(f"\n{'='*80}\n")


if __name__ == '__main__':
    analyze_actual_performance()