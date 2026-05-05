#!/usr/bin/env python3
"""
Professional RSI Approach Backtest
Compares:
1. Current: RSI 30/70 as trigger (lagging)
2. Professional: RSI 50 as bias + Price action as trigger
3. Hybrid: RSI as confirmation + Price action as trigger
"""

import sys
from datetime import datetime, timedelta
from forexconnect import ForexConnect, fxcorepy
import config
import pandas as pd
import numpy as np

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TP_PIPS = 20
SL_PIPS = 20
POSITION_SIZE = 100000

def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df

def calculate_adx(df, period=14):
    """Calculate ADX and DI"""
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = low.diff()
    
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0
    
    tr = pd.DataFrame({
        'hl': high - low,
        'hc': abs(high - close.shift()),
        'lc': abs(low - close.shift())
    }).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (abs(minus_dm).rolling(window=period).mean() / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    df['ATR'] = atr
    
    return df

def calculate_swing_points(df, lookback=5):
    """Calculate swing highs and lows"""
    df['SwingHigh'] = df['High'].rolling(window=lookback*2+1, center=True).max()
    df['SwingLow'] = df['Low'].rolling(window=lookback*2+1, center=True).min()
    
    # Mark swing points
    df['IsSwingHigh'] = (df['High'] == df['SwingHigh']) & (df['High'].shift(lookback) < df['High']) & (df['High'].shift(-lookback) < df['High'])
    df['IsSwingLow'] = (df['Low'] == df['SwingLow']) & (df['Low'].shift(lookback) > df['Low']) & (df['Low'].shift(-lookback) > df['Low'])
    
    return df

def get_recent_swing(df, i, swing_type='high', lookback=10):
    """Get most recent swing high or low"""
    if swing_type == 'high':
        swings = df.iloc[:i][df.iloc[:i]['IsSwingHigh'] == True]
    else:
        swings = df.iloc[:i][df.iloc[:i]['IsSwingLow'] == True]
    
    if len(swings) > 0:
        return swings.iloc[-1]['High'] if swing_type == 'high' else swings.iloc[-1]['Low']
    return None

def backtest_current_approach(pair, days=90):
    """
    Current approach: RSI 30/70 as trigger
    - LONG: RSI < 30 (oversold)
    - SHORT: RSI > 70 (overbought)
    """
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        data = fx.get_history(pair, 'H4', start_date, end_date)
        
        if data is None or len(data) < 100:
            return None
        
        df = pd.DataFrame(data, columns=['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 
                                         'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume'])
        df['Date'] = pd.to_datetime(df['Date'])
        df['Open'] = df['BidOpen']
        df['High'] = df['BidHigh']
        df['Low'] = df['BidLow']
        df['Close'] = df['BidClose']
        df = df.set_index('Date')
        
        df = calculate_rsi(df)
        df = calculate_adx(df)
        
        trades = []
        position = None
        
        for i in range(50, len(df)):
            current_bar = df.iloc[i]
            prev_bar = df.iloc[i-1]
            
            rsi = prev_bar['RSI']
            adx = prev_bar['ADX']
            plus_di = prev_bar['PLUS_DI']
            minus_di = prev_bar['MINUS_DI']
            
            if pd.isna(rsi) or pd.isna(adx) or pd.isna(plus_di) or pd.isna(minus_di):
                continue
            
            # Skip if DI values are invalid
            if plus_di == 0 and minus_di == 0:
                continue
            
            signal = None
            
            # Current approach: RSI extremes as trigger
            if rsi < 30 and plus_di > minus_di:
                signal = 'LONG'
            elif rsi > 70 and minus_di > plus_di:
                signal = 'SHORT'
            
            if signal and position is None:
                entry_price = current_bar['Open']
                pip_mult = 0.01 if 'JPY' in pair else 0.0001
                
                if signal == 'LONG':
                    sl = entry_price - (SL_PIPS * pip_mult)
                    tp = entry_price + (TP_PIPS * pip_mult)
                else:
                    sl = entry_price + (SL_PIPS * pip_mult)
                    tp = entry_price - (TP_PIPS * pip_mult)
                
                position = {
                    'entry_time': df.index[i],
                    'entry_price': entry_price,
                    'signal': signal,
                    'sl': sl,
                    'tp': tp,
                    'rsi': rsi,
                    'adx': adx,
                    'plus_di': plus_di,
                    'minus_di': minus_di
                }
            
            if position:
                current_price = current_bar['Close']
                
                if position['signal'] == 'LONG':
                    if current_price >= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price <= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                
                elif position['signal'] == 'SHORT':
                    if current_price <= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price >= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
        
        return trades

def backtest_professional_approach(pair, days=90):
    """
    Professional approach: RSI 50 as bias + Price action as trigger
    - LONG: RSI > 50 (bullish bias) + Price breaks above swing high
    - SHORT: RSI < 50 (bearish bias) + Price breaks below swing low
    """
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        data = fx.get_history(pair, 'H4', start_date, end_date)
        
        if data is None or len(data) < 100:
            return None
        
        df = pd.DataFrame(data, columns=['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 
                                         'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume'])
        df['Date'] = pd.to_datetime(df['Date'])
        df['Open'] = df['BidOpen']
        df['High'] = df['BidHigh']
        df['Low'] = df['BidLow']
        df['Close'] = df['BidClose']
        df = df.set_index('Date')
        
        df = calculate_rsi(df)
        df = calculate_adx(df)
        df = calculate_swing_points(df, lookback=3)
        
        trades = []
        position = None
        last_swing_high = None
        last_swing_low = None
        
        for i in range(50, len(df)):
            current_bar = df.iloc[i]
            prev_bar = df.iloc[i-1]
            
            rsi = prev_bar['RSI']
            adx = prev_bar['ADX']
            plus_di = prev_bar['PLUS_DI']
            minus_di = prev_bar['MINUS_DI']
            
            if pd.isna(rsi) or pd.isna(adx) or pd.isna(plus_di) or pd.isna(minus_di):
                continue
            
            # Skip if DI values are invalid
            if plus_di == 0 and minus_di == 0:
                continue
            
            # Update swing points
            if prev_bar['IsSwingHigh']:
                last_swing_high = prev_bar['High']
            if prev_bar['IsSwingLow']:
                last_swing_low = prev_bar['Low']
            
            signal = None
            
            # Professional approach: RSI 50 as bias + Price action as trigger
            # LONG: RSI > 50 (bullish bias) + Price breaks above swing high
            if rsi > 50 and plus_di > minus_di:
                if last_swing_high and current_bar['Close'] > last_swing_high:
                    signal = 'LONG'
            
            # SHORT: RSI < 50 (bearish bias) + Price breaks below swing low
            elif rsi < 50 and minus_di > plus_di:
                if last_swing_low and current_bar['Close'] < last_swing_low:
                    signal = 'SHORT'
            
            if signal and position is None:
                entry_price = current_bar['Open']
                pip_mult = 0.01 if 'JPY' in pair else 0.0001
                
                if signal == 'LONG':
                    sl = entry_price - (SL_PIPS * pip_mult)
                    tp = entry_price + (TP_PIPS * pip_mult)
                else:
                    sl = entry_price + (SL_PIPS * pip_mult)
                    tp = entry_price - (TP_PIPS * pip_mult)
                
                position = {
                    'entry_time': df.index[i],
                    'entry_price': entry_price,
                    'signal': signal,
                    'sl': sl,
                    'tp': tp,
                    'rsi': rsi,
                    'adx': adx,
                    'plus_di': plus_di,
                    'minus_di': minus_di
                }
            
            if position:
                current_price = current_bar['Close']
                
                if position['signal'] == 'LONG':
                    if current_price >= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price <= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                
                elif position['signal'] == 'SHORT':
                    if current_price <= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price >= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
        
        return trades

def backtest_hybrid_approach(pair, days=90):
    """
    Hybrid approach: RSI as confirmation + Price action as trigger
    - LONG: Price breaks swing high + RSI > 40 (momentum confirmed)
    - SHORT: Price breaks swing low + RSI < 60 (momentum confirmed)
    """
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        data = fx.get_history(pair, 'H4', start_date, end_date)
        
        if data is None or len(data) < 100:
            return None
        
        df = pd.DataFrame(data, columns=['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 
                                         'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume'])
        df['Date'] = pd.to_datetime(df['Date'])
        df['Open'] = df['BidOpen']
        df['High'] = df['BidHigh']
        df['Low'] = df['BidLow']
        df['Close'] = df['BidClose']
        df = df.set_index('Date')
        
        df = calculate_rsi(df)
        df = calculate_adx(df)
        df = calculate_swing_points(df, lookback=3)
        
        trades = []
        position = None
        last_swing_high = None
        last_swing_low = None
        
        for i in range(50, len(df)):
            current_bar = df.iloc[i]
            prev_bar = df.iloc[i-1]
            
            rsi = prev_bar['RSI']
            adx = prev_bar['ADX']
            plus_di = prev_bar['PLUS_DI']
            minus_di = prev_bar['MINUS_DI']
            
            if pd.isna(rsi) or pd.isna(adx) or pd.isna(plus_di) or pd.isna(minus_di):
                continue
            
            # Skip if DI values are invalid
            if plus_di == 0 and minus_di == 0:
                continue
            
            # Update swing points
            if prev_bar['IsSwingHigh']:
                last_swing_high = prev_bar['High']
            if prev_bar['IsSwingLow']:
                last_swing_low = prev_bar['Low']
            
            signal = None
            
            # Hybrid approach: Price action as trigger + RSI as confirmation
            # LONG: Price breaks swing high + RSI > 40 (momentum confirmed)
            if plus_di > minus_di:
                if last_swing_high and current_bar['Close'] > last_swing_high:
                    if rsi > 40:  # RSI confirms bullish momentum
                        signal = 'LONG'
            
            # SHORT: Price breaks swing low + RSI < 60 (momentum confirmed)
            elif minus_di > plus_di:
                if last_swing_low and current_bar['Close'] < last_swing_low:
                    if rsi < 60:  # RSI confirms bearish momentum
                        signal = 'SHORT'
            
            if signal and position is None:
                entry_price = current_bar['Open']
                pip_mult = 0.01 if 'JPY' in pair else 0.0001
                
                if signal == 'LONG':
                    sl = entry_price - (SL_PIPS * pip_mult)
                    tp = entry_price + (TP_PIPS * pip_mult)
                else:
                    sl = entry_price + (SL_PIPS * pip_mult)
                    tp = entry_price - (TP_PIPS * pip_mult)
                
                position = {
                    'entry_time': df.index[i],
                    'entry_price': entry_price,
                    'signal': signal,
                    'sl': sl,
                    'tp': tp,
                    'rsi': rsi,
                    'adx': adx,
                    'plus_di': plus_di,
                    'minus_di': minus_di
                }
            
            if position:
                current_price = current_bar['Close']
                
                if position['signal'] == 'LONG':
                    if current_price >= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price <= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                
                elif position['signal'] == 'SHORT':
                    if current_price <= position['tp']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': TP_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
                    elif current_price >= position['sl']:
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': df.index[i],
                            'pnl': -SL_PIPS,
                            'rsi': position['rsi'],
                            'adx': position['adx']
                        })
                        position = None
        
        return trades

def analyze_results(trades, label):
    """Analyze backtest results"""
    if not trades:
        print(f"\n{label}: No trades")
        return None
    
    df = pd.DataFrame(trades)
    
    total_trades = len(df)
    wins = len(df[df['pnl'] > 0])
    losses = len(df[df['pnl'] < 0])
    win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
    total_pnl = df['pnl'].sum()
    avg_pnl = df['pnl'].mean()
    
    print(f"\n{label}:")
    print(f"  Total Trades: {total_trades}")
    print(f"  Win Rate: {win_rate:.1f}%")
    print(f"  Total P/L: {total_pnl:+.0f} pips")
    print(f"  Avg P/L: {avg_pnl:+.2f} pips/trade")
    
    # RSI analysis
    if 'rsi' in df.columns:
        print(f"\n  RSI Analysis:")
        for rsi_range in [(0, 30), (30, 40), (40, 50), (50, 60), (60, 70), (70, 100)]:
            rsi_trades = df[(df['rsi'] >= rsi_range[0]) & (df['rsi'] < rsi_range[1])]
            if len(rsi_trades) > 0:
                rsi_wins = len(rsi_trades[rsi_trades['pnl'] > 0])
                rsi_wr = (rsi_wins / len(rsi_trades) * 100)
                rsi_pnl = rsi_trades['pnl'].sum()
                print(f"    RSI {rsi_range[0]}-{rsi_range[1]}: {len(rsi_trades)} trades, {rsi_wr:.1f}% WR, {rsi_pnl:+.0f} pips")
    
    return {
        'trades': total_trades,
        'win_rate': win_rate,
        'total_pnl': total_pnl,
        'avg_pnl': avg_pnl
    }

def main():
    """Main backtest function"""
    print("="*80)
    print("PROFESSIONAL RSI APPROACH BACKTEST")
    print("="*80)
    print(f"Period: 90 days")
    print(f"Pairs: {PAIRS}")
    print(f"TP/SL: {TP_PIPS}/{SL_PIPS} pips")
    print("="*80)
    
    approaches = {
        'CURRENT': ('Current: RSI 30/70 as trigger', backtest_current_approach),
        'PROFESSIONAL': ('Professional: RSI 50 as bias + Price action', backtest_professional_approach),
        'HYBRID': ('Hybrid: Price action + RSI confirmation', backtest_hybrid_approach)
    }
    
    results = {}
    
    for approach_key, (approach_name, backtest_func) in approaches.items():
        print("\n" + "="*80)
        print(f"TEST: {approach_name}")
        print("="*80)
        
        all_trades = []
        for pair in PAIRS:
            print(f"\nBacktesting {pair}...")
            trades = backtest_func(pair, days=90)
            if trades:
                all_trades.extend(trades)
        
        result = analyze_results(all_trades, approach_name)
        if result:
            results[approach_key] = result
    
    # Comparison
    print("\n" + "="*80)
    print("COMPARISON SUMMARY")
    print("="*80)
    
    print(f"\n{'Approach':<50} {'Trades':<10} {'Win Rate':<12} {'Total P/L':<12} {'Avg P/L'}")
    print("-" * 100)
    
    for approach_key, (approach_name, _) in approaches.items():
        if approach_key in results:
            r = results[approach_key]
            print(f"{approach_name:<50} {r['trades']:<10} {r['win_rate']:.1f}%{'':<6} {r['total_pnl']:+.0f}{'':<6} {r['avg_pnl']:+.2f}")
    
    # Find best approach
    if results:
        best_approach = max(results.items(), key=lambda x: x[1]['total_pnl'])
        best_name = approaches[best_approach[0]][0]
        print(f"\n[BEST APPROACH]: {best_name}")
        print(f"   Total P/L: {best_approach[1]['total_pnl']:+.0f} pips")
        print(f"   Win Rate: {best_approach[1]['win_rate']:.1f}%")
    
    print("\n" + "="*80)

if __name__ == '__main__':
    main()
