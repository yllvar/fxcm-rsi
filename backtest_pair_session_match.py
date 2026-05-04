#!/usr/bin/env python3
"""
Session Filter Backtest - Phase 3: Pair-Session Matching
Tests if matching pairs to their optimal sessions improves performance
"""

import sys
from datetime import datetime, timedelta
from forexconnect import ForexConnect, fxcorepy
import config
import pandas as pd
import numpy as np

# Session definitions (UTC)
SESSIONS = {
    'TOKYO': {'start': 0, 'end': 9, 'pairs': ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']},
    'LONDON': {'start': 7, 'end': 16, 'pairs': ['EUR/USD', 'GBP/USD', 'EUR/GBP', 'EUR/JPY', 'GBP/JPY']},
    'NEW_YORK': {'start': 13, 'end': 21, 'pairs': ['EUR/USD', 'GBP/USD', 'USD/CAD', 'USD/JPY']}
}

# Strategy parameters
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
ADX_STRONG_TREND = 40
ADX_RANGE = 25
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 20
SL_PIPS = 20

def get_session(hour_utc):
    """Determine which session is active"""
    if 0 <= hour_utc < 9:
        return 'TOKYO'
    elif 7 <= hour_utc < 16:
        return 'LONDON'
    elif 13 <= hour_utc < 21:
        return 'NEW_YORK'
    else:
        return 'CLOSED'

def is_pair_active_in_session(pair, session):
    """Check if pair is active in given session"""
    if session not in SESSIONS:
        return False
    return pair in SESSIONS[session]['pairs']

def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df

def calculate_adx(df, period=14):
    """Calculate ADX"""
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
    
    return df

def backtest_pair_session_match(pair, days=90, session_filter='pair_matched'):
    """Backtest with pair-session matching"""
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        # Get historical data
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        data = fx.get_history(pair, 'H4', start_date, end_date)
        
        if data is None or len(data) < 100:
            print(f"{pair}: Insufficient data")
            return None
        
        # Convert to DataFrame
        df = pd.DataFrame(data, columns=['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 
                                         'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume'])
        df['Date'] = pd.to_datetime(df['Date'])
        df['Open'] = df['BidOpen']
        df['High'] = df['BidHigh']
        df['Low'] = df['BidLow']
        df['Close'] = df['BidClose']
        df = df.set_index('Date')
        
        # Calculate indicators
        df = calculate_rsi(df)
        df = calculate_adx(df)
        
        # Simulate trades
        trades = []
        position = None
        
        for i in range(50, len(df)):
            current_bar = df.iloc[i]
            current_time = df.index[i]
            hour_utc = current_time.hour
            
            # Get current session
            session = get_session(hour_utc)
            
            # Apply session filter
            if session_filter == 'pair_matched':
                # Only trade if pair is active in current session
                if not is_pair_active_in_session(pair, session):
                    continue
            elif session_filter == 'tokyo_only':
                # Only trade during Tokyo session
                if session != 'TOKYO':
                    continue
            elif session_filter == 'london_ny_only':
                # Only trade during London-NY overlap
                if not (13 <= hour_utc < 16):
                    continue
            
            # Get previous bar (confirmed)
            prev_bar = df.iloc[i-1]
            
            rsi = prev_bar['RSI']
            adx = prev_bar['ADX']
            plus_di = prev_bar['PLUS_DI']
            minus_di = prev_bar['MINUS_DI']
            
            if pd.isna(rsi) or pd.isna(adx):
                continue
            
            # Determine regime
            if adx >= ADX_STRONG_TREND:
                regime = 'TREND'
            elif adx <= ADX_RANGE:
                regime = 'RANGE'
            else:
                regime = 'TRANSITION'
                continue
            
            # Check for signal
            signal = None
            
            if regime == 'TREND':
                # Trend following
                if plus_di > minus_di and rsi < RSI_OVERBOUGHT:
                    signal = 'LONG'
                elif minus_di > plus_di and rsi > RSI_OVERSOLD:
                    signal = 'SHORT'
            
            elif regime == 'RANGE':
                # Mean reversion
                if rsi > RSI_OVERBOUGHT:
                    signal = 'SHORT'
                elif rsi < RSI_OVERSOLD:
                    signal = 'LONG'
            
            if signal and position is None:
                # Enter trade
                entry_price = current_bar['Open']
                pip_mult = 0.01 if 'JPY' in pair else 0.0001
                
                if signal == 'LONG':
                    sl = entry_price - (SL_PIPS * pip_mult)
                    tp = entry_price + (TP_PIPS * pip_mult)
                else:
                    sl = entry_price + (SL_PIPS * pip_mult)
                    tp = entry_price - (TP_PIPS * pip_mult)
                
                position = {
                    'entry_time': current_time,
                    'entry_price': entry_price,
                    'signal': signal,
                    'sl': sl,
                    'tp': tp,
                    'session': session,
                    'hour': hour_utc
                }
            
            # Check if position should close
            if position:
                current_price = current_bar['Close']
                
                if position['signal'] == 'LONG':
                    if current_price >= position['tp']:
                        # TP hit
                        pnl = TP_PIPS
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': current_time,
                            'entry_price': position['entry_price'],
                            'exit_price': current_price,
                            'pnl': pnl,
                            'session': position['session'],
                            'hour': position['hour']
                        })
                        position = None
                    elif current_price <= position['sl']:
                        # SL hit
                        pnl = -SL_PIPS
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': current_time,
                            'entry_price': position['entry_price'],
                            'exit_price': current_price,
                            'pnl': pnl,
                            'session': position['session'],
                            'hour': position['hour']
                        })
                        position = None
                
                elif position['signal'] == 'SHORT':
                    if current_price <= position['tp']:
                        # TP hit
                        pnl = TP_PIPS
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': current_time,
                            'entry_price': position['entry_price'],
                            'exit_price': current_price,
                            'pnl': pnl,
                            'session': position['session'],
                            'hour': position['hour']
                        })
                        position = None
                    elif current_price >= position['sl']:
                        # SL hit
                        pnl = -SL_PIPS
                        trades.append({
                            'pair': pair,
                            'signal': position['signal'],
                            'entry_time': position['entry_time'],
                            'exit_time': current_time,
                            'entry_price': position['entry_price'],
                            'exit_price': current_price,
                            'pnl': pnl,
                            'session': position['session'],
                            'hour': position['hour']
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
    
    return {
        'trades': total_trades,
        'win_rate': win_rate,
        'total_pnl': total_pnl,
        'avg_pnl': avg_pnl
    }

def main():
    """Main backtest function"""
    print("="*80)
    print("SESSION FILTER BACKTEST - PHASE 3: PAIR-SESSION MATCHING")
    print("="*80)
    print(f"Period: 90 days")
    print(f"Pairs: {PAIRS}")
    print(f"TP/SL: {TP_PIPS}/{SL_PIPS} pips")
    print("="*80)
    
    # Test different session filters
    filters = {
        'NO_FILTER': 'No Session Filter',
        'PAIR_MATCHED': 'Pair-Session Matched (JPY pairs in Tokyo)',
        'TOKYO_ONLY': 'Tokyo Session Only',
        'LONDON_NY_ONLY': 'London-NY Overlap Only'
    }
    
    results = {}
    
    for filter_key, filter_name in filters.items():
        print("\n" + "="*80)
        print(f"TEST: {filter_name}")
        print("="*80)
        
        all_trades = []
        for pair in PAIRS:
            print(f"\nBacktesting {pair}...")
            
            if filter_key == 'NO_FILTER':
                trades = backtest_pair_session_match(pair, days=90, session_filter='none')
            elif filter_key == 'PAIR_MATCHED':
                trades = backtest_pair_session_match(pair, days=90, session_filter='pair_matched')
            elif filter_key == 'TOKYO_ONLY':
                trades = backtest_pair_session_match(pair, days=90, session_filter='tokyo_only')
            elif filter_key == 'LONDON_NY_ONLY':
                trades = backtest_pair_session_match(pair, days=90, session_filter='london_ny_only')
            
            if trades:
                all_trades.extend(trades)
        
        result = analyze_results(all_trades, filter_name)
        if result:
            results[filter_key] = result
    
    # Comparison
    print("\n" + "="*80)
    print("COMPARISON SUMMARY")
    print("="*80)
    
    print(f"\n{'Filter':<25} {'Trades':<10} {'Win Rate':<12} {'Total P/L':<12} {'Avg P/L'}")
    print("-" * 80)
    
    for filter_key, filter_name in filters.items():
        if filter_key in results:
            r = results[filter_key]
            print(f"{filter_name:<25} {r['trades']:<10} {r['win_rate']:.1f}%{'':<6} {r['total_pnl']:+.0f}{'':<6} {r['avg_pnl']:+.2f}")
    
    # Find best filter
    best_filter = max(results.items(), key=lambda x: x[1]['total_pnl'])
    print(f"\n✅ BEST FILTER: {filters[best_filter[0]]}")
    print(f"   Total P/L: {best_filter[1]['total_pnl']:+.0f} pips")
    print(f"   Win Rate: {best_filter[1]['win_rate']:.1f}%")
    
    print("\n" + "="*80)

if __name__ == '__main__':
    main()
