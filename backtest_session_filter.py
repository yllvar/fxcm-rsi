#!/usr/bin/env python3
"""
Session Filter Backtest - Phase 1
Tests if trading only during London-NY overlap improves performance
"""

import sys
from datetime import datetime, timedelta
from forexconnect import ForexConnect, fxcorepy
import config
import pandas as pd
import numpy as np

# Session definitions (UTC)
SESSIONS = {
    'TOKYO': {'start': 0, 'end': 9, 'name': 'Tokyo (Asian)'},
    'LONDON': {'start': 7, 'end': 16, 'name': 'London (European)'},
    'NEW_YORK': {'start': 13, 'end': 21, 'name': 'New York (American)'}
}

# Best trading windows
BEST_WINDOWS = {
    'LONDON_NY_OVERLAP': {'start': 13, 'end': 16, 'name': 'London-NY Overlap'},
    'LONDON_OPEN': {'start': 7, 'end': 10, 'name': 'London Open'},
    'NY_OPEN': {'start': 13, 'end': 16, 'name': 'NY Open'}
}

# Skip trading during
SKIP_WINDOWS = {
    'ASIAN_LOW_VOL': {'start': 0, 'end': 7, 'name': 'Asian Low Vol'},
    'SESSION_TRANSITION': {'start': 9, 'end': 10, 'name': 'Session Transition'},
    'FRIDAY_CLOSE': {'start': 20, 'end': 21, 'name': 'Friday Close'}
}

# Strategy parameters
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
ADX_STRONG_TREND = 40
ADX_RANGE = 25
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 20
SL_PIPS = 20
POSITION_SIZE = 100000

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

def is_best_window(hour_utc):
    """Check if current hour is in best trading window"""
    # London-NY overlap (13:00-16:00 UTC)
    if 13 <= hour_utc < 16:
        return True, 'LONDON_NY_OVERLAP'
    # London open (07:00-10:00 UTC)
    elif 7 <= hour_utc < 10:
        return True, 'LONDON_OPEN'
    else:
        return False, None

def should_skip(hour_utc):
    """Check if we should skip trading"""
    # Asian low vol (00:00-07:00 UTC)
    if 0 <= hour_utc < 7:
        return True, 'ASIAN_LOW_VOL'
    # Session transition (09:00-10:00 UTC)
    elif 9 <= hour_utc < 10:
        return True, 'SESSION_TRANSITION'
    # Friday close (20:00-21:00 UTC)
    elif 20 <= hour_utc < 21:
        return True, 'FRIDAY_CLOSE'
    else:
        return False, None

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

def backtest_with_session_filter(pair, days=90, session_filter=True):
    """Backtest with session filter"""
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
            
            # Check session filter
            if session_filter:
                is_best, window = is_best_window(hour_utc)
                should_skip_trade, skip_reason = should_skip(hour_utc)
                
                if should_skip_trade:
                    continue
                
                if not is_best:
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
                    'session': get_session(hour_utc),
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
        return
    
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
    
    # Session breakdown
    if 'session' in df.columns:
        print(f"\n  By Session:")
        for session in df['session'].unique():
            session_trades = df[df['session'] == session]
            session_wins = len(session_trades[session_trades['pnl'] > 0])
            session_total = len(session_trades)
            session_wr = (session_wins / session_total * 100) if session_total > 0 else 0
            session_pnl = session_trades['pnl'].sum()
            print(f"    {session}: {session_total} trades, {session_wr:.1f}% WR, {session_pnl:+.0f} pips")
    
    # Hour breakdown
    if 'hour' in df.columns:
        print(f"\n  By Hour (UTC):")
        for hour in sorted(df['hour'].unique()):
            hour_trades = df[df['hour'] == hour]
            hour_wins = len(hour_trades[hour_trades['pnl'] > 0])
            hour_total = len(hour_trades)
            hour_wr = (hour_wins / hour_total * 100) if hour_total > 0 else 0
            hour_pnl = hour_trades['pnl'].sum()
            print(f"    {hour:02d}:00 - {hour_total} trades, {hour_wr:.1f}% WR, {hour_pnl:+.0f} pips")

def main():
    """Main backtest function"""
    print("="*80)
    print("SESSION FILTER BACKTEST - PHASE 1")
    print("="*80)
    print(f"Period: 90 days")
    print(f"Pairs: {PAIRS}")
    print(f"TP/SL: {TP_PIPS}/{SL_PIPS} pips")
    print("="*80)
    
    # Test without session filter
    print("\n" + "="*80)
    print("TEST 1: WITHOUT SESSION FILTER")
    print("="*80)
    
    all_trades_no_filter = []
    for pair in PAIRS:
        print(f"\nBacktesting {pair}...")
        trades = backtest_with_session_filter(pair, days=90, session_filter=False)
        if trades:
            all_trades_no_filter.extend(trades)
    
    analyze_results(all_trades_no_filter, "NO SESSION FILTER")
    
    # Test with session filter
    print("\n" + "="*80)
    print("TEST 2: WITH SESSION FILTER (London-NY Overlap Only)")
    print("="*80)
    
    all_trades_with_filter = []
    for pair in PAIRS:
        print(f"\nBacktesting {pair}...")
        trades = backtest_with_session_filter(pair, days=90, session_filter=True)
        if trades:
            all_trades_with_filter.extend(trades)
    
    analyze_results(all_trades_with_filter, "WITH SESSION FILTER")
    
    # Comparison
    print("\n" + "="*80)
    print("COMPARISON")
    print("="*80)
    
    if all_trades_no_filter and all_trades_with_filter:
        df_no = pd.DataFrame(all_trades_no_filter)
        df_yes = pd.DataFrame(all_trades_with_filter)
        
        no_wr = len(df_no[df_no['pnl'] > 0]) / len(df_no) * 100
        yes_wr = len(df_yes[df_yes['pnl'] > 0]) / len(df_yes) * 100
        
        no_pnl = df_no['pnl'].sum()
        yes_pnl = df_yes['pnl'].sum()
        
        print(f"\n{'Metric':<25} {'No Filter':<15} {'With Filter':<15} {'Improvement'}")
        print("-" * 70)
        print(f"{'Total Trades':<25} {len(df_no):<15} {len(df_yes):<15}")
        print(f"{'Win Rate':<25} {no_wr:.1f}%{'':<10} {yes_wr:.1f}%{'':<10} {yes_wr - no_wr:+.1f}%")
        print(f"{'Total P/L (pips)':<25} {no_pnl:+.0f}{'':<10} {yes_pnl:+.0f}{'':<10} {yes_pnl - no_pnl:+.0f}")
        
        if yes_wr > no_wr and yes_pnl > no_pnl:
            print("\n✅ SESSION FILTER IMPROVES PERFORMANCE")
        elif yes_wr > no_wr:
            print("\n⚠️ SESSION FILTER IMPROVES WIN RATE BUT REDUCES TOTAL P/L")
        else:
            print("\n❌ SESSION FILTER DOES NOT IMPROVE PERFORMANCE")
    
    print("\n" + "="*80)

if __name__ == '__main__':
    main()
