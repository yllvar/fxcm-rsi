#!/usr/bin/env python3
"""Test scalping strategies on today's M1 data"""
import sys, os, json
sys.path.insert(0, '.')
os.environ['FXCM_USER_ID'] = 'WSGV7X4C'
os.environ['FXCM_PASSWORD'] = 'gUy7p'
os.environ['FXCM_URL'] = 'www.fxcorporate.com/Hosts.jsp'
os.environ['FXCM_CONNECTION'] = 'Demo'

from live_trading_production import RSILiveTrader, PAIRS, PAIRS_CONFIG, logger
import logging
logging.getLogger().setLevel(logging.WARNING)

import pandas as pd
import numpy as np

def fetch_m1(trader, instrument, days=1):
    df = trader.get_historical_data(instrument, 'M1', days=days)
    if df is not None and len(df) > 0:
        print(f"  {instrument}: {len(df)} M1 bars")
        return df
    return None

def strategy1_intra_bar_scalp(df, instrument, pip_mult):
    """
    Intra-bar scalping on M1:
    - Entry: Price crosses above 20-period SMA with RSI > 50 (LONG)
             Price crosses below 20-period SMA with RSI < 50 (SHORT)
    - TP: 5 pips
    - SL: 10 pips
    - Max 1 trade per bar
    """
    if df is None or len(df) < 20:
        return []
    
    df = df.copy()
    df['SMA20'] = df['Close'].rolling(20).mean()
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    df['RSI'] = 100 - (100 / (1 + gain / loss))
    
    trades = []
    in_position = False
    entry_price = 0
    direction = None
    entry_idx = 0
    
    for i in range(21, len(df)):
        if in_position:
            if direction == 'LONG':
                pnl = (df['Close'].iloc[i] - entry_price) / pip_mult
                if pnl >= 5:
                    trades.append({'instrument': instrument, 'direction': 'LONG', 'entry': entry_price, 'exit': df['Close'].iloc[i], 'pnl_pips': round(pnl, 1), 'outcome': 'TP'})
                    in_position = False
                elif pnl <= -10:
                    trades.append({'instrument': instrument, 'direction': 'LONG', 'entry': entry_price, 'exit': df['Close'].iloc[i], 'pnl_pips': round(pnl, 1), 'outcome': 'SL'})
                    in_position = False
            elif direction == 'SHORT':
                pnl = (entry_price - df['Close'].iloc[i]) / pip_mult
                if pnl >= 5:
                    trades.append({'instrument': instrument, 'direction': 'SHORT', 'entry': entry_price, 'exit': df['Close'].iloc[i], 'pnl_pips': round(pnl, 1), 'outcome': 'TP'})
                    in_position = False
                elif pnl <= -10:
                    trades.append({'instrument': instrument, 'direction': 'SHORT', 'entry': entry_price, 'exit': df['Close'].iloc[i], 'pnl_pips': round(pnl, 1), 'outcome': 'SL'})
                    in_position = False
            continue
        
        if pd.isna(df['RSI'].iloc[i]) or pd.isna(df['SMA20'].iloc[i]):
            continue
        
        # LONG: price crosses above SMA20 and RSI > 50
        if df['Close'].iloc[i-1] <= df['SMA20'].iloc[i-1] and df['Close'].iloc[i] > df['SMA20'].iloc[i] and df['RSI'].iloc[i] > 50:
            in_position = True
            direction = 'LONG'
            entry_price = df['Close'].iloc[i]
            entry_idx = i
        # SHORT: price crosses below SMA20 and RSI < 50
        elif df['Close'].iloc[i-1] >= df['SMA20'].iloc[i-1] and df['Close'].iloc[i] < df['SMA20'].iloc[i] and df['RSI'].iloc[i] < 50:
            in_position = True
            direction = 'SHORT'
            entry_price = df['Close'].iloc[i]
            entry_idx = i
    
    return trades


def strategy2_break_of_structure(df, instrument, pip_mult):
    """
    Break of structure on M1:
    - Find minor swing highs/lows (5-bar lookback)
    - Entry: price breaks above recent swing high (LONG) or below swing low (SHORT)
    - TP: 15 pips
    - SL: 10 pips
    - Max 1 trade per structure break
    """
    if df is None or len(df) < 20:
        return []
    
    df = df.copy()
    
    # Find swing highs and lows
    df['swing_high'] = False
    df['swing_low'] = False
    for i in range(5, len(df)-5):
        if df['High'].iloc[i] == max(df['High'].iloc[i-5:i+5]):
            df.loc[df.index[i], 'swing_high'] = True
        if df['Low'].iloc[i] == min(df['Low'].iloc[i-5:i+5]):
            df.loc[df.index[i], 'swing_low'] = True
    
    # Find the most recent swing level
    last_swing_high = None
    last_swing_high_price = None
    last_swing_low = None
    last_swing_low_price = None
    
    trades = []
    
    for i in range(5, len(df)):
        if df['swing_high'].iloc[i]:
            last_swing_high = i
            last_swing_high_price = df['High'].iloc[i]
        if df['swing_low'].iloc[i]:
            last_swing_low = i
            last_swing_low_price = df['Low'].iloc[i]
        
        if last_swing_high is not None and i > last_swing_high + 2:
            # Check breakout above recent swing high
            if df['High'].iloc[i] > last_swing_high_price:
                dist = (df['High'].iloc[i] - last_swing_high_price) / pip_mult
                if dist <= 5:
                    entry = df['High'].iloc[i]  # break price
                    sl = entry - (10 * pip_mult)
                    tp = entry + (15 * pip_mult)
                    
                    # Simulate: check subsequent bars
                    for j in range(i+1, min(i+30, len(df))):
                        hit_high = df['High'].iloc[j]
                        hit_low = df['Low'].iloc[j]
                        if direction == 'LONG':
                            if hit_high >= tp:
                                trades.append({'instrument': instrument, 'direction': 'LONG', 'entry': entry, 'exit': tp, 'pnl_pips': 15, 'outcome': 'TP'})
                                break
                            elif hit_low <= sl:
                                trades.append({'instrument': instrument, 'direction': 'LONG', 'entry': entry, 'exit': sl, 'pnl_pips': -10, 'outcome': 'SL'})
                                break
                    
                    last_swing_high = None  # prevent re-entry
        
        if last_swing_low is not None and i > last_swing_low + 2:
            # Check breakdown below recent swing low
            if df['Low'].iloc[i] < last_swing_low_price:
                dist = (last_swing_low_price - df['Low'].iloc[i]) / pip_mult
                if dist <= 5:
                    entry = df['Low'].iloc[i]
                    sl = entry + (10 * pip_mult)
                    tp = entry - (15 * pip_mult)
                    
                    for j in range(i+1, min(i+30, len(df))):
                        hit_high = df['High'].iloc[j]
                        hit_low = df['Low'].iloc[j]
                        if direction == 'SHORT':
                            if hit_low <= tp:
                                trades.append({'instrument': instrument, 'direction': 'SHORT', 'entry': entry, 'exit': tp, 'pnl_pips': 15, 'outcome': 'TP'})
                                break
                            elif hit_high >= sl:
                                trades.append({'instrument': instrument, 'direction': 'SHORT', 'entry': entry, 'exit': sl, 'pnl_pips': -10, 'outcome': 'SL'})
                                break
                    
                    last_swing_low = None
    
    return trades


def main():
    trader = RSILiveTrader()
    if not trader.connect():
        print("FATAL: Cannot connect to FXCM")
        return
    
    all_data = {}
    for pair in PAIRS:
        df = fetch_m1(trader, pair, days=1)
        if df is not None:
            all_data[pair] = df
    
    trader.disconnect()
    
    print(f"\n{'='*60}")
    print("SCALPING STRATEGY TEST RESULTS")
    print(f"{'='*60}")
    
    for pair, df in all_data.items():
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        
        t1 = strategy1_intra_bar_scalp(df, pair, pip_mult)
        t2 = strategy2_break_of_structure(df, pair, pip_mult)
        
        print(f"\n--- {pair} ---")
        print(f"  Data: {len(df)} M1 bars")
        
        print(f"\n  Strategy 1: Intra-bar Scalp (5pip TP / 10pip SL)")
        if t1:
            wins = sum(1 for t in t1 if t['pnl_pips'] > 0)
            total_pnl = sum(t['pnl_pips'] for t in t1)
            print(f"    Trades: {len(t1)} | Wins: {wins} ({wins/len(t1)*100:.0f}%) | PnL: {total_pnl:.1f} pips")
            for t in t1[:5]:
                print(f"      {t['direction']} @{t['entry']:.3f} → {t['exit']:.3f} ({t['outcome']}, {t['pnl_pips']}pips)")
        else:
            print(f"    No trades")
        
        print(f"\n  Strategy 2: Break of Structure (15pip TP / 10pip SL)")
        if t2:
            wins = sum(1 for t in t2 if t['pnl_pips'] > 0)
            total_pnl = sum(t['pnl_pips'] for t in t2)
            print(f"    Trades: {len(t2)} | Wins: {wins} ({wins/len(t2)*100:.0f}%) | PnL: {total_pnl:.1f} pips")
            for t in t2[:5]:
                print(f"      {t['direction']} @{t['entry']:.3f} → {t['exit']:.3f} ({t['outcome']}, {t['pnl_pips']}pips)")
        else:
            print(f"    No trades")

if __name__ == '__main__':
    main()
