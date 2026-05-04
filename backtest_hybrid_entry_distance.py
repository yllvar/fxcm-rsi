#!/usr/bin/env python3
"""
Backtest: Hybrid Approach Entry Distance Analysis
==================================================

Purpose: Analyze win rate by entry distance from swing point

Method:
1. Use Hybrid Approach (Price action + RSI confirmation + DI trend filter)
2. For each signal, record entry distance from swing point
3. Break down by 5-pip increments: 0-5, 5-10, 10-15, 15-20, 20-30
4. Calculate win rate for each distance category

Usage:
    python backtest_hybrid_entry_distance.py --days 90
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/JPY': {'pip_mult': 0.01},
}

# Hybrid Approach Parameters
RSI_PERIOD = 14
RSI_LONG_CONFIRM = 40
RSI_SHORT_CONFIRM = 60
SWING_LOOKBACK = 3
TP_PIPS = 20
SL_PIPS = 20


def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_adx_di(df, period=14):
    """Calculate ADX and DI"""
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan).fillna(0)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan).fillna(0)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def calculate_swing_points(df, lookback=3):
    """Calculate swing highs and lows"""
    df = df.copy()
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    
    highs = df['High'].values
    lows = df['Low'].values
    
    for i in range(lookback, len(df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('SwingHigh')] = highs[i]
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
        
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('SwingLow')] = lows[i]
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
    
    return df


def get_recent_swing(df, swing_type='high', lookback=20):
    """Get the most recent swing high or low"""
    if swing_type == 'high':
        swings = df[df['IsSwingHigh']].tail(lookback)
        if len(swings) > 0:
            return swings['SwingHigh'].iloc[-1], swings.index[-1]
    else:
        swings = df[df['IsSwingLow']].tail(lookback)
        if len(swings) > 0:
            return swings['SwingLow'].iloc[-1], swings.index[-1]
    return None, None


def get_distance_category(distance_pips):
    """Categorize distance from swing point"""
    if distance_pips <= 5:
        return '0-5'
    elif distance_pips <= 10:
        return '5-10'
    elif distance_pips <= 15:
        return '10-15'
    elif distance_pips <= 20:
        return '15-20'
    else:
        return '20-30'


def simulate_trade(entry_price, direction, df_future, tp_pips, sl_pips, pip_mult):
    """Simulate a trade and return outcome"""
    if direction == 'LONG':
        tp_price = entry_price + (tp_pips * pip_mult)
        sl_price = entry_price - (sl_pips * pip_mult)
    else:
        tp_price = entry_price - (tp_pips * pip_mult)
        sl_price = entry_price + (sl_pips * pip_mult)
    
    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips
            elif row['Low'] <= sl_price:
                return 'SL', -sl_pips
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips
            elif row['High'] >= sl_price:
                return 'SL', -sl_pips
    
    return 'OPEN', 0


def backtest_hybrid_entry_distance(days=90):
    """
    Backtest Hybrid Approach and analyze entry distance impact.
    """
    print(f"\n{'='*70}")
    print(f"HYBRID APPROACH - ENTRY DISTANCE ANALYSIS")
    print(f"Days: {days}")
    print(f"Pairs: {PAIRS}")
    print(f"{'='*70}\n")
    
    all_trades = []
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        for instrument in PAIRS:
            print(f"\nProcessing {instrument}...")
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
            
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)
            
            history = fx.get_history(instrument, 'H1', start_date, end_date)
            
            if history is None or len(history) < 100:
                print(f"  ERROR: Not enough data")
                continue
            
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            df = df.rename(columns={
                'BidClose': 'Close',
                'BidOpen': 'Open',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })
            
            print(f"  Got {len(df)} H1 bars")
            
            df = calculate_rsi(df, RSI_PERIOD)
            df = calculate_adx_di(df, 14)
            df = calculate_swing_points(df, SWING_LOOKBACK)
            
            for i in range(50, len(df) - 10):
                current_bar = df.iloc[i]
                future_bars = df.iloc[i+1:i+11]
                
                rsi = current_bar.get('RSI', np.nan)
                plus_di = current_bar.get('PLUS_DI', 0)
                minus_di = current_bar.get('MINUS_DI', 0)
                current_price = current_bar['Close']
                
                if pd.isna(rsi):
                    continue
                
                swing_high, _ = get_recent_swing(df.iloc[:i], 'high', 20)
                swing_low, _ = get_recent_swing(df.iloc[:i], 'low', 20)
                
                signal = None
                entry_distance = None
                
                # LONG SIGNAL
                if plus_di > minus_di:
                    if swing_high and current_price > swing_high:
                        entry_distance = (current_price - swing_high) / pip_mult
                        if rsi > RSI_LONG_CONFIRM:
                            signal = 'LONG'
                
                # SHORT SIGNAL
                elif minus_di > plus_di:
                    if swing_low and current_price < swing_low:
                        entry_distance = (swing_low - current_price) / pip_mult
                        if rsi < RSI_SHORT_CONFIRM:
                            signal = 'SHORT'
                
                if signal and entry_distance is not None and entry_distance <= 30:
                    outcome, pips = simulate_trade(
                        current_price, signal, future_bars, TP_PIPS, SL_PIPS, pip_mult
                    )
                    
                    category = get_distance_category(entry_distance)
                    
                    all_trades.append({
                        'instrument': instrument,
                        'time': df.index[i],
                        'direction': signal,
                        'entry_price': current_price,
                        'entry_distance': entry_distance,
                        'category': category,
                        'rsi': rsi,
                        'plus_di': plus_di,
                        'minus_di': minus_di,
                        'outcome': outcome,
                        'pips': pips
                    })
        
        fx.logout()
    
    # Analyze results
    print(f"\n{'='*70}")
    print("RESULTS BY ENTRY DISTANCE")
    print(f"{'='*70}")
    
    categories = ['0-5', '5-10', '10-15', '15-20', '20-30']
    results = []
    
    for category in categories:
        trades = [t for t in all_trades if t['category'] == category]
        
        if len(trades) == 0:
            continue
        
        wins = len([t for t in trades if t['outcome'] == 'TP'])
        losses = len([t for t in trades if t['outcome'] == 'SL'])
        total = wins + losses
        win_rate = (wins / total * 100) if total > 0 else 0
        total_pips = sum(t['pips'] for t in trades)
        avg_pips = total_pips / total if total > 0 else 0
        avg_distance = sum(t['entry_distance'] for t in trades) / len(trades)
        
        print(f"\n{category} pips from swing point:")
        print(f"  Trades: {total}")
        print(f"  Wins: {wins}, Losses: {losses}")
        print(f"  Win Rate: {win_rate:.1f}%")
        print(f"  Total Pips: {total_pips:.1f}")
        print(f"  Avg Pips/Trade: {avg_pips:.1f}")
        print(f"  Avg Distance: {avg_distance:.1f} pips")
        
        results.append({
            'category': category,
            'trades': total,
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'total_pips': total_pips,
            'avg_pips': avg_pips,
            'avg_distance': avg_distance
        })
    
    # Comparison: 0-10 vs 10-30
    print(f"\n{'='*70}")
    print("COMPARISON: 0-10 pips vs 10-30 pips")
    print(f"{'='*70}")
    
    close_trades = [t for t in all_trades if t['entry_distance'] <= 10]
    far_trades = [t for t in all_trades if t['entry_distance'] > 10]
    
    if close_trades:
        close_wins = len([t for t in close_trades if t['outcome'] == 'TP'])
        close_total = len([t for t in close_trades if t['outcome'] in ['TP', 'SL']])
        close_wr = (close_wins / close_total * 100) if close_total > 0 else 0
        close_pips = sum(t['pips'] for t in close_trades)
        
        print(f"\n0-10 pips (Close entries):")
        print(f"  Trades: {close_total}")
        print(f"  Win Rate: {close_wr:.1f}%")
        print(f"  Total Pips: {close_pips:.1f}")
    
    if far_trades:
        far_wins = len([t for t in far_trades if t['outcome'] == 'TP'])
        far_total = len([t for t in far_trades if t['outcome'] in ['TP', 'SL']])
        far_wr = (far_wins / far_total * 100) if far_total > 0 else 0
        far_pips = sum(t['pips'] for t in far_trades)
        
        print(f"\n10-30 pips (Far entries):")
        print(f"  Trades: {far_total}")
        print(f"  Win Rate: {far_wr:.1f}%")
        print(f"  Total Pips: {far_pips:.1f}")
    
    if close_trades and far_trades:
        print(f"\n{'='*70}")
        print("CONCLUSION")
        print(f"{'='*70}")
        
        diff = close_wr - far_wr
        if diff > 5:
            print(f"\n✅ Close entries (0-10 pips) have HIGHER win rate")
            print(f"   Difference: +{diff:.1f}%")
            print(f"   RECOMMENDATION: Reduce MAX_ENTRY_DISTANCE_PIPS to 10")
        elif diff < -5:
            print(f"\n⚠️  Far entries (10-30 pips) have HIGHER win rate")
            print(f"   Difference: +{abs(diff):.1f}%")
            print(f"   RECOMMENDATION: Keep MAX_ENTRY_DISTANCE_PIPS at 30")
        else:
            print(f"\n➡️  No significant difference")
            print(f"   Difference: {diff:.1f}%")
            print(f"   RECOMMENDATION: Either limit works")
    
    return all_trades, results


def main():
    parser = argparse.ArgumentParser(description='Hybrid Approach Entry Distance Analysis')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    
    args = parser.parse_args()
    
    backtest_hybrid_entry_distance(args.days)


if __name__ == '__main__':
    main()
