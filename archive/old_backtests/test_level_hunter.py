"""
Test: Level Hunter Strategy
Remove trend detection - enter at Fib/SR levels only
Compare with current H4 trend-based strategy
"""

import argparse
from datetime import datetime
import pandas as pd
from forexconnect import ForexConnect

# Current strategy parameters (v3.5)
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30
SL_PIPS = 10
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/CHF': {'pip_mult': 0.0001},
}


def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df


def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['+DI'] = plus_di
    df['-DI'] = minus_di
    return df


def find_swing_levels(df, lookback=10):
    if df is None or len(df) < lookback * 2:
        return [], []
    
    highs = df['High'].values
    lows = df['Low'].values
    
    support = []
    resistance = []
    
    for i in range(lookback, len(df) - lookback):
        is_support = True
        for j in range(i - lookback, i + lookback + 1):
            if j != i and lows[i] > lows[j]:
                is_support = False
                break
        if is_support:
            support.append(lows[i])
        
        is_resistance = True
        for j in range(i - lookback, i + lookback + 1):
            if j != i and highs[i] < highs[j]:
                is_resistance = False
                break
        if is_resistance:
            resistance.append(highs[i])
    
    return support, resistance


def calculate_fibonacci(df, lookback=50):
    if len(df) < lookback:
        return [], []
    
    period_high = df['High'].rolling(window=lookback).max().iloc[-1]
    period_low = df['Low'].rolling(window=lookback).min().iloc[-1]
    
    diff = period_high - period_low
    
    levels = [0.236, 0.382, 0.5, 0.618, 0.786]
    
    support = []
    resistance = []
    
    for level in levels:
        support.append(period_low + diff * level)
        resistance.append(period_high - diff * level)
    
    return support, resistance


def get_levels(df, pip_mult):
    support, resistance = find_swing_levels(df.tail(60), 10)
    fib_support, fib_resistance = calculate_fibonacci(df.tail(50), 50)
    
    all_support = support + fib_support
    all_resistance = resistance + fib_resistance
    
    return {'support': all_support, 'resistance': all_resistance}


def get_h4_trend(df, periods=3):
    if df is None or len(df) < periods + 5:
        return 'NEUTRAL'
    
    df = calculate_sma(df, SMA_PERIOD)
    recent = df.tail(periods)
    
    if all(recent['Close'] > recent['SMA']):
        return 'UP'
    elif all(recent['Close'] < recent['SMA']):
        return 'DOWN'
    else:
        return 'NEUTRAL'


def check_level_proximity(levels, current_price, direction, pip_mult):
    max_distance = LEVEL_DISTANCE_PIPS
    
    if direction == 'LONG':
        for support in levels['support']:
            distance = (current_price - support) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance
        for resistance in levels['resistance']:
            distance = (current_price - resistance) * (1/pip_mult)
            if -max_distance <= distance < 0:
                return True, distance
    else:
        for resistance in levels['resistance']:
            distance = (resistance - current_price) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance
        for support in levels['support']:
            distance = (support - current_price) * (1/pip_mult)
            if -max_distance <= distance < 0:
                return True, distance
    
    return False, float('inf')


def run_backtest_original(instrument, start_date, end_date):
    """Current strategy: H4 trend + Fib/SR levels"""
    print(f"\n{'='*70}")
    print(f"ORIGINAL STRATEGY (H4 Trend + Levels): {instrument}")
    print(f"{'='*70}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0}
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        print(f"Insufficient data for {instrument}")
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    df = calculate_sma(df, SMA_PERIOD)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
    
    print(f"Total H4 bars: {len(df)}")
    
    for i in range(50, len(df) - 1):
        previous = df.iloc[i-1]
        current_price = float(previous['Close'])
        adx_value = previous['ADX'] if not pd.isna(previous['ADX']) else 0
        
        if pd.isna(previous['RSI']) or pd.isna(adx_value):
            continue
        
        # TREND MODE (ADX >= 40)
        if adx_value >= ADX_STRONG_TREND:
            h4_trend = get_h4_trend(df.iloc[:i+1], 3)
            levels = get_levels(df.iloc[:i+1], pip_mult)
            
            signal = None
            
            if h4_trend == 'UP':
                is_near, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult)
                if is_near:
                    signal = 'LONG'
            elif h4_trend == 'DOWN':
                is_near, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
                if is_near:
                    signal = 'SHORT'
            
            if signal is None:
                continue
            
            entry_price = current_price
            tp = entry_price + (TP_PIPS * pip_mult) if signal == 'LONG' else entry_price - (TP_PIPS * pip_mult)
            sl = entry_price - (SL_PIPS * pip_mult) if signal == 'LONG' else entry_price + (SL_PIPS * pip_mult)
            
            # Simulate trade
            future = df.iloc[i+1:i+60]
            exit_price = None
            exit_reason = None
            
            for j, (idx, future_bar) in enumerate(future.iterrows()):
                high = future_bar['High']
                low = future_bar['Low']
                
                if signal == 'LONG':
                    if high >= tp:
                        exit_price = tp
                        exit_reason = 'TP'
                        break
                    elif low <= sl:
                        exit_price = sl
                        exit_reason = 'SL'
                        break
                else:
                    if low <= tp:
                        exit_price = tp
                        exit_reason = 'TP'
                        break
                    elif high >= sl:
                        exit_price = sl
                        exit_reason = 'SL'
                        break
            
            if exit_price is None:
                exit_price = future.iloc[-1]['Close']
                exit_reason = 'TIMEOUT'
            
            pips = (exit_price - entry_price) * (1/pip_mult) if signal == 'LONG' else (entry_price - exit_price) * (1/pip_mult)
            
            results['trades'].append({
                'date': df.index[i],
                'signal': signal,
                'entry': entry_price,
                'exit': exit_price,
                'pips': pips,
                'reason': exit_reason
            })
            
            if pips > 0:
                results['wins'] += 1
            else:
                results['losses'] += 1
            results['total_pips'] += pips
    
    fx.logout()
    
    total = len(results['trades'])
    wr = (results['wins'] / total * 100) if total > 0 else 0
    avg = results['total_pips'] / total if total > 0 else 0
    
    print(f"\nRESULTS ({start_date} to {end_date}):")
    print(f"  Trades: {total}")
    print(f"  Wins: {results['wins']} | Losses: {results['losses']}")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Total Pips: {results['total_pips']:+,.1f}")
    print(f"  Avg Pips: {avg:+,.2f}")
    
    return results


def run_backtest_level_hunter(instrument, start_date, end_date):
    """NEW Strategy: Levels only, no trend detection"""
    print(f"\n{'='*70}")
    print(f"LEVEL HUNTER (No Trend): {instrument}")
    print(f"{'='*70}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0}
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        print(f"Insufficient data for {instrument}")
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
    
    print(f"Total H4 bars: {len(df)}")
    
    for i in range(50, len(df) - 1):
        previous = df.iloc[i-1]
        current_price = float(previous['Close'])
        adx_value = previous['ADX'] if not pd.isna(previous['ADX']) else 0
        
        if pd.isna(previous['RSI']) or pd.isna(adx_value):
            continue
        
        # LEVEL HUNTER: Enter at levels, no trend filter
        # Trade in BOTH directions at support/resistance
        levels = get_levels(df.iloc[:i+1], pip_mult)
        
        signal = None
        is_near_support, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult)
        is_near_resistance, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
        
        if is_near_support:
            signal = 'LONG'
        elif is_near_resistance:
            signal = 'SHORT'
        
        if signal is None:
            continue
        
        entry_price = current_price
        tp = entry_price + (TP_PIPS * pip_mult) if signal == 'LONG' else entry_price - (TP_PIPS * pip_mult)
        sl = entry_price - (SL_PIPS * pip_mult) if signal == 'LONG' else entry_price + (SL_PIPS * pip_mult)
        
        # Simulate trade
        future = df.iloc[i+1:i+60]
        exit_price = None
        exit_reason = None
        
        for j, (idx, future_bar) in enumerate(future.iterrows()):
            high = future_bar['High']
            low = future_bar['Low']
            
            if signal == 'LONG':
                if high >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif low <= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
            else:
                if low <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif high >= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
        
        if exit_price is None:
            exit_price = future.iloc[-1]['Close']
            exit_reason = 'TIMEOUT'
        
        pips = (exit_price - entry_price) * (1/pip_mult) if signal == 'LONG' else (entry_price - exit_price) * (1/pip_mult)
        
        results['trades'].append({
            'date': df.index[i],
            'signal': signal,
            'entry': entry_price,
            'exit': exit_price,
            'pips': pips,
            'reason': exit_reason
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        results['total_pips'] += pips
    
    fx.logout()
    
    total = len(results['trades'])
    wr = (results['wins'] / total * 100) if total > 0 else 0
    avg = results['total_pips'] / total if total > 0 else 0
    
    print(f"\nRESULTS ({start_date} to {end_date}):")
    print(f"  Trades: {total}")
    print(f"  Wins: {results['wins']} | Losses: {results['losses']}")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Total Pips: {results['total_pips']:+,.1f}")
    print(f"  Avg Pips: {avg:+,.2f}")
    
    return results


def run_comparison():
    print("\n" + "="*80)
    print("LEVEL HUNTER BACKTEST - NO TREND DETECTION")
    print("="*80)
    print("\nHypothesis: Remove H4 trend filter, trade at levels only")
    print("Expected: More trades, risk managed by SL/TP")
    
    pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
    periods = [
        ('2024-01-01', '2024-06-30', 'H1 2024'),
        ('2024-07-01', '2024-12-31', 'H2 2024'),
        ('2025-01-01', '2025-12-31', 'Full 2025'),
        ('2026-01-01', '2026-03-31', 'Q1 2026 (Recent)'),
    ]
    
    for start_date, end_date, period_name in periods:
        print(f"\n\n{'='*80}")
        print(f"PERIOD: {period_name} ({start_date} to {end_date})")
        print(f"{'='*80}")
        
        original_total = {'trades': 0, 'wins': 0, 'losses': 0, 'pips': 0}
        levelhunter_total = {'trades': 0, 'wins': 0, 'losses': 0, 'pips': 0}
        
        for pair in pairs:
            try:
                orig = run_backtest_original(pair, start_date, end_date)
                lh = run_backtest_level_hunter(pair, start_date, end_date)
                
                if orig:
                    original_total['trades'] += len(orig['trades'])
                    original_total['wins'] += orig['wins']
                    original_total['losses'] += orig['losses']
                    original_total['pips'] += orig['total_pips']
                
                if lh:
                    levelhunter_total['trades'] += len(lh['trades'])
                    levelhunter_total['wins'] += lh['wins']
                    levelhunter_total['losses'] += lh['losses']
                    levelhunter_total['pips'] += lh['total_pips']
                    
            except Exception as e:
                print(f"Error with {pair}: {e}")
        
        print(f"\n{'='*80}")
        print(f"COMPARISON - {period_name}")
        print(f"{'='*80}")
        print(f"\n{'Strategy':<25} {'Trades':>10} {'Win Rate':>12} {'Total Pips':>15} {'Avg Pips':>12}")
        print("-" * 75)
        
        if original_total['trades'] > 0:
            orig_wr = original_total['wins'] / original_total['trades'] * 100
            orig_avg = original_total['pips'] / original_total['trades']
            print(f"{'ORIGINAL (H4 Trend)':<25} {original_total['trades']:>10} {orig_wr:>11.1f}% {original_total['pips']:>+14,.1f} {orig_avg:>+11.2f}")
        
        if levelhunter_total['trades'] > 0:
            lh_wr = levelhunter_total['wins'] / levelhunter_total['trades'] * 100
            lh_avg = levelhunter_total['pips'] / levelhunter_total['trades']
            print(f"{'LEVEL HUNTER (No Trend)':<25} {levelhunter_total['trades']:>10} {lh_wr:>11.1f}% {levelhunter_total['pips']:>+14,.1f} {lh_avg:>+11.2f}")
        
        if original_total['trades'] > 0 and levelhunter_total['trades'] > 0:
            trade_change = (levelhunter_total['trades'] - original_total['trades']) / original_total['trades'] * 100
            print(f"\nDifference:")
            print(f"  Trades: {trade_change:+.1f}% {'more' if trade_change > 0 else 'fewer'}")
            print(f"  Pips: {levelhunter_total['pips'] - original_total['pips']:+,.1f} vs Original")


if __name__ == '__main__':
    run_comparison()
