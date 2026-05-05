#!/usr/bin/env python3
"""
Phase 4: Backtest Price Action Confirmation
============================================

Hypothesis: Price bounce from level before entry improves win rate.

Method:
1. Backtest past 90 days of data
2. For each signal, check:
   - Did price touch level in last 3-5 bars?
   - Did price bounce from level (close above support for LONG)?
   - Signal outcome (TP/SL)
3. Categorize by price action:
   - Bounce confirmed: Price touched and bounced from level
   - No bounce: Price near level but no touch/bounce
   - False breakout: Price broke through level
4. Calculate for each category:
   - Win rate
   - Average pips per trade
   - Total pips

Usage:
    python backtest_price_action.py --instrument EUR/JPY --days 90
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


def check_price_action(df, level, signal_direction, lookback_bars=5, pip_mult=0.01):
    """
    Check price action in recent bars.
    
    Returns:
        tuple: (touched, bounced, false_breakout)
    """
    touched = False
    bounced = False
    false_breakout = False
    
    # Check last 5 bars
    for i in range(-lookback_bars, 0):
        if abs(i) > len(df):
            continue
        
        bar = df.iloc[i]
        
        if signal_direction == 'LONG':
            # For LONG, check if price touched support
            if bar['Low'] <= level + (2 * pip_mult):  # Within 2 pips
                touched = True
                # Check if bounced (closed above support)
                if bar['Close'] > level:
                    bounced = True
                # Check if false breakout (closed below support)
                if bar['Close'] < level - (2 * pip_mult):
                    false_breakout = True
        else:  # SHORT
            # For SHORT, check if price touched resistance
            if bar['High'] >= level - (2 * pip_mult):  # Within 2 pips
                touched = True
                # Check if bounced (closed below resistance)
                if bar['Close'] < level:
                    bounced = True
                # Check if false breakout (closed above resistance)
                if bar['Close'] > level + (2 * pip_mult):
                    false_breakout = True
    
    return touched, bounced, false_breakout


def get_price_action_category(touched, bounced, false_breakout):
    """Categorize price action"""
    if bounced:
        return 'bounce_confirmed'
    elif false_breakout:
        return 'false_breakout'
    elif touched:
        return 'touched_no_bounce'
    else:
        return 'no_touch'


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


def backtest_price_action(instrument, days=90):
    """
    Backtest and analyze price action confirmation impact.
    
    Returns:
        dict with price action categories and their performance
    """
    print(f"\n{'='*60}")
    print(f"PHASE 4: PRICE ACTION BACKTEST")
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
    
    # Track trades by price action
    price_action_categories = {
        'bounce_confirmed': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        'touched_no_bounce': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        'no_touch': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
        'false_breakout': {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0},
    }
    
    # Iterate through data
    print("\nRunning backtest...")
    
    for i in range(50, len(df_h4) - 10):
        current_bar = df_h4.iloc[i]
        future_bars = df_h4.iloc[i+1:i+11]
        lookback_bars = df_h4.iloc[i-5:i]
        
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
        
        # TREND MODE
        if regime == 'TREND':
            if trend_direction == 'UP':
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        break
            elif trend_direction == 'DOWN':
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        break
        
        # RANGE MODE
        elif regime == 'RANGE':
            if rsi > RSI_OVERBOUGHT:
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        break
            elif rsi < RSI_OVERSOLD:
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        break
        
        if signal and entry_level:
            # Check price action
            touched, bounced, false_breakout = check_price_action(
                lookback_bars, entry_level, signal, lookback_bars=5, pip_mult=pip_mult
            )
            
            # Simulate trade
            outcome, pips = simulate_trade(
                current_price, signal, future_bars, TP_PIPS, SL_PIPS, pip_mult
            )
            
            # Get price action category
            category = get_price_action_category(touched, bounced, false_breakout)
            
            # Record trade
            trade = {
                'time': df_h4.index[i],
                'direction': signal,
                'entry_price': current_price,
                'entry_level': entry_level,
                'touched': touched,
                'bounced': bounced,
                'false_breakout': false_breakout,
                'rsi': rsi,
                'adx': adx,
                'regime': regime,
                'outcome': outcome,
                'pips': pips
            }
            
            price_action_categories[category]['trades'].append(trade)
            
            if outcome == 'TP':
                price_action_categories[category]['wins'] += 1
            elif outcome == 'SL':
                price_action_categories[category]['losses'] += 1
            
            price_action_categories[category]['total_pips'] += pips
    
    # Calculate statistics
    print("\n" + "="*60)
    print("RESULTS BY PRICE ACTION")
    print("="*60)
    
    results = []
    
    category_names = {
        'bounce_confirmed': 'Bounce Confirmed (Price touched and bounced)',
        'touched_no_bounce': 'Touched No Bounce (Price touched but no bounce)',
        'no_touch': 'No Touch (Price near level but no touch)',
        'false_breakout': 'False Breakout (Price broke through level)'
    }
    
    for category in ['bounce_confirmed', 'touched_no_bounce', 'no_touch', 'false_breakout']:
        data = price_action_categories[category]
        trades = data['trades']
        
        if len(trades) == 0:
            continue
        
        wins = data['wins']
        losses = data['losses']
        total = wins + losses
        win_rate = (wins / total * 100) if total > 0 else 0
        avg_pips = data['total_pips'] / total if total > 0 else 0
        
        print(f"\n{category_names[category]}:")
        print(f"  Trades: {total}")
        print(f"  Wins: {wins}, Losses: {losses}")
        print(f"  Win Rate: {win_rate:.1f}%")
        print(f"  Total Pips: {data['total_pips']:.1f}")
        print(f"  Avg Pips/Trade: {avg_pips:.1f}")
        
        results.append({
            'category': category,
            'description': category_names[category],
            'trades': total,
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'total_pips': data['total_pips'],
            'avg_pips': avg_pips
        })
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    
    if results:
        best = max(results, key=lambda x: x['win_rate'])
        worst = min(results, key=lambda x: x['win_rate'])
        
        print(f"\nBest Price Action: {best['description']}")
        print(f"  Win Rate: {best['win_rate']:.1f}%")
        print(f"  Total Pips: {best['total_pips']:.1f}")
        
        print(f"\nWorst Price Action: {worst['description']}")
        print(f"  Win Rate: {worst['win_rate']:.1f}%")
        print(f"  Total Pips: {worst['total_pips']:.1f}")
        
        # Recommendation
        print("\n" + "="*60)
        print("RECOMMENDATION")
        print("="*60)
        
        bounce = next((r for r in results if r['category'] == 'bounce_confirmed'), None)
        no_bounce = next((r for r in results if r['category'] in ['no_touch', 'touched_no_bounce']), None)
        
        if bounce and no_bounce:
            diff = bounce['win_rate'] - no_bounce['win_rate']
            if diff > 10:
                print(f"\n⚠️  Bounce confirmed has {bounce['win_rate']:.1f}% win rate vs {no_bounce['win_rate']:.1f}% without bounce")
                print(f"   Difference: +{diff:.1f}%")
                print("   RECOMMENDATION: Add price action filter")
                print("   Only take signals after price bounce from level")
            else:
                print(f"\n✅ Bounce doesn't significantly impact win rate")
                print(f"   Bounce: {bounce['win_rate']:.1f}%, No bounce: {no_bounce['win_rate']:.1f}%")
                print("   RECOMMENDATION: Price action filter may not be necessary")
        
        false_breakout = next((r for r in results if r['category'] == 'false_breakout'), None)
        if false_breakout and false_breakout['trades'] > 0:
            print(f"\n⚠️  Found {false_breakout['trades']} trades with false breakout")
            print(f"   Win Rate: {false_breakout['win_rate']:.1f}%")
            print("   RECOMMENDATION: Avoid signals after false breakout")
    
    return price_action_categories


def main():
    parser = argparse.ArgumentParser(description='Phase 4: Backtest Price Action')
    parser.add_argument('--instrument', type=str, default='EUR/JPY', help='Instrument to test')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    
    args = parser.parse_args()
    
    backtest_price_action(args.instrument, args.days)


if __name__ == '__main__':
    main()
