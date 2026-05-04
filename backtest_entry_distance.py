#!/usr/bin/env python3
"""
Phase 3: Backtest Entry Distance
=================================

Hypothesis: Entries closer to support/resistance levels have higher win rate.

Method:
1. Backtest past 90 days of data
2. For each signal, record:
   - Distance from level (in pips)
   - Signal outcome (TP/SL)
   - Pips gained/lost
3. Separate trades by distance:
   - 0-5 pips from level
   - 5-10 pips from level
   - 10-15 pips from level
   - 15-20 pips from level
   - 20-25 pips from level
4. Calculate for each distance:
   - Win rate
   - Average pips per trade
   - Total pips
   - Number of trades

Usage:
    python backtest_entry_distance.py --instrument EUR/JPY --days 90
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20
TP_PIPS = 20
SL_PIPS = 20
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25


def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_sma(df, period=20):
    """Calculate SMA"""
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df


def calculate_adx(df, period=14):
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
    
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def find_swing_levels(df, lookback=10):
    """Find swing highs and lows"""
    if df is None or len(df) < lookback * 2:
        return [], []
    
    highs = df['High'].values
    lows = df['Low'].values
    
    support = []
    resistance = []
    
    for i in range(lookback, len(df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append(highs[i])
        
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append(lows[i])
    
    return support, resistance


def get_distance_category(distance_pips):
    """Categorize distance from level"""
    if distance_pips <= 5:
        return '0-5'
    elif distance_pips <= 10:
        return '5-10'
    elif distance_pips <= 15:
        return '10-15'
    elif distance_pips <= 20:
        return '15-20'
    else:
        return '20-25'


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


def backtest_entry_distance(instrument, days=90):
    """
    Backtest and analyze entry distance impact.
    
    Returns:
        dict with distance categories and their performance
    """
    print(f"\n{'='*60}")
    print(f"PHASE 3: ENTRY DISTANCE BACKTEST")
    print(f"Instrument: {instrument}")
    print(f"Days: {days}")
    print(f"{'='*60}\n")
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    # Get historical data
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    print(f"Fetching data from {start_date.date()} to {end_date.date()}...")
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        # Get H4 data
        history = fx.get_history(instrument, 'H4', start_date, end_date)
        
        fx.logout()
    
    if history is None or len(history) < 100:
        print(f"ERROR: Not enough data (got {len(history) if history is not None else 0} bars)")
        return None
    
    # Convert to DataFrame and rename columns
    df_h4 = pd.DataFrame(history)
    df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
    df_h4.set_index('datetime', inplace=True)
    df_h4 = df_h4.sort_index()
    df_h4 = df_h4.rename(columns={
        'BidClose': 'Close',
        'BidOpen': 'Open',
        'BidHigh': 'High',
        'BidLow': 'Low'
    })
    
    print(f"Got {len(df_h4)} H4 bars")
    
    # Calculate indicators
    df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
    df_h4 = calculate_sma(df_h4, SMA_PERIOD)
    df_h4 = calculate_adx(df_h4, 14)
    
    # Track trades by distance
    distance_categories = {
        '0-5': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        '5-10': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        '10-15': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        '15-20': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        '20-25': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
    }
    
    # Iterate through data
    print("\nRunning backtest...")
    
    for i in range(50, len(df_h4) - 10):
        current_bar = df_h4.iloc[i]
        future_bars = df_h4.iloc[i+1:i+11]
        
        # Get indicators
        rsi = current_bar.get('RSI', np.nan)
        adx = current_bar.get('ADX', 0)
        plus_di = current_bar.get('PLUS_DI', 0)
        minus_di = current_bar.get('MINUS_DI', 0)
        
        if pd.isna(rsi) or pd.isna(adx):
            continue
        
        # Determine regime
        if adx >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif adx <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue
        
        # Determine trend direction
        trend_direction = 'UP' if plus_di > minus_di else 'DOWN'
        
        # Find levels
        support, resistance = find_swing_levels(df_h4.iloc[:i])
        
        current_price = current_bar['Close']
        
        # Check for signals
        signal = None
        entry_level = None
        distance_pips = None
        
        # TREND MODE
        if regime == 'TREND':
            if trend_direction == 'UP':
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        distance_pips = dist
                        break
            elif trend_direction == 'DOWN':
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        distance_pips = dist
                        break
        
        # RANGE MODE
        elif regime == 'RANGE':
            if rsi > RSI_OVERBOUGHT:
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        distance_pips = dist
                        break
            elif rsi < RSI_OVERSOLD:
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        distance_pips = dist
                        break
        
        if signal and distance_pips is not None:
            # Simulate trade
            outcome, pips = simulate_trade(
                current_price, signal, future_bars, TP_PIPS, SL_PIPS, pip_mult
            )
            
            # Get distance category
            category = get_distance_category(distance_pips)
            
            # Record trade
            trade = {
                'time': df_h4.index[i],
                'direction': signal,
                'entry_price': current_price,
                'distance_pips': distance_pips,
                'entry_level': entry_level,
                'rsi': rsi,
                'adx': adx,
                'regime': regime,
                'outcome': outcome,
                'pips': pips
            }
            
            distance_categories[category]['trades'].append(trade)
            
            if outcome == 'TP':
                distance_categories[category]['wins'] += 1
            elif outcome == 'SL':
                distance_categories[category]['losses'] += 1
            
            distance_categories[category]['total_pips'] += pips
    
    # Calculate statistics
    print("\n" + "="*60)
    print("RESULTS BY ENTRY DISTANCE")
    print("="*60)
    
    results = []
    
    for category in ['0-5', '5-10', '10-15', '15-20', '20-25']:
        data = distance_categories[category]
        trades = data['trades']
        
        if len(trades) == 0:
            continue
        
        wins = data['wins']
        losses = data['losses']
        total = wins + losses
        win_rate = (wins / total * 100) if total > 0 else 0
        avg_pips = data['total_pips'] / total if total > 0 else 0
        avg_distance = sum(t['distance_pips'] for t in trades) / len(trades)
        
        print(f"\n{category} pips from level:")
        print(f"  Trades: {total}")
        print(f"  Wins: {wins}, Losses: {losses}")
        print(f"  Win Rate: {win_rate:.1f}%")
        print(f"  Total Pips: {data['total_pips']:.1f}")
        print(f"  Avg Pips/Trade: {avg_pips:.1f}")
        print(f"  Avg Distance: {avg_distance:.1f} pips")
        
        results.append({
            'category': category,
            'trades': total,
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'total_pips': data['total_pips'],
            'avg_pips': avg_pips,
            'avg_distance': avg_distance
        })
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    
    if results:
        best = max(results, key=lambda x: x['win_rate'])
        worst = min(results, key=lambda x: x['win_rate'])
        
        print(f"\nBest Distance: {best['category']} pips")
        print(f"  Win Rate: {best['win_rate']:.1f}%")
        print(f"  Total Pips: {best['total_pips']:.1f}")
        
        print(f"\nWorst Distance: {worst['category']} pips")
        print(f"  Win Rate: {worst['win_rate']:.1f}%")
        print(f"  Total Pips: {worst['total_pips']:.1f}")
        
        # Recommendation
        print("\n" + "="*60)
        print("RECOMMENDATION")
        print("="*60)
        
        # Check if closer entries have higher win rate
        close_results = [r for r in results if r['category'] in ['0-5', '5-10', '10-15']]
        far_results = [r for r in results if r['category'] in ['15-20', '20-25']]
        
        if close_results and far_results:
            close_win_rate = sum(r['wins'] for r in close_results) / sum(r['trades'] for r in close_results) * 100
            far_win_rate = sum(r['wins'] for r in far_results) / sum(r['trades'] for r in far_results) * 100
            
            if close_win_rate > far_win_rate + 10:
                print(f"\n⚠️  Closer entries (0-15 pips) have {close_win_rate:.1f}% win rate")
                print(f"   Far entries (15-25 pips) have {far_win_rate:.1f}% win rate")
                print(f"   Difference: +{close_win_rate - far_win_rate:.1f}%")
                print("   RECOMMENDATION: Tighten LEVEL_DISTANCE_PIPS to 15")
            else:
                print(f"\n✅ Distance doesn't significantly impact win rate")
                print(f"   Close (0-15): {close_win_rate:.1f}%, Far (15-25): {far_win_rate:.1f}%")
                print("   RECOMMENDATION: Keep current LEVEL_DISTANCE_PIPS = 25")
    
    return distance_categories


def main():
    parser = argparse.ArgumentParser(description='Phase 3: Backtest Entry Distance')
    parser.add_argument('--instrument', type=str, default='EUR/JPY', help='Instrument to test')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    
    args = parser.parse_args()
    
    backtest_entry_distance(args.instrument, args.days)


if __name__ == '__main__':
    main()
