"""
Improved Backtest with Real Pullback Simulation (v3.6)
- Uses actual historical price movements to validate pullback
- Tracks price movement between bar checks
- More accurate backtest than random simulation
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
from forexconnect import ForexConnect
from datetime import datetime, timedelta
import json

ADX_STRONG_TREND = 40
ADX_RANGE = 25
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30
SL_PIPS = 10
RSI_PERIOD = 14
SMA_PERIOD = 20

PULLBACK_MIN_DISTANCE = 5   # Reduced from 10
PULLBACK_RETURN_PIPS = 8     # Increased from 5 (more flexible)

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

def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    df['ADX'] = adx
    return df

def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df

def find_swing_levels(df, lookback=10):
    highs = df['High'].values
    lows = df['Low'].values
    support, resistance = [], []
    for i in range(lookback, len(df) - lookback):
        is_supp = True
        for j in range(max(0, i-lookback), min(len(lows), i+lookback+1)):
            if j != i and lows[i] > lows[j]:
                is_supp = False
                break
        if is_supp:
            support.append(lows[i])
        is_res = True
        for j in range(max(0, i-lookback), min(len(highs), i+lookback+1)):
            if j != i and highs[i] < highs[j]:
                is_res = False
                break
        if is_res:
            resistance.append(highs[i])
    return support, resistance

def calculate_fibonacci(df, lookback=50):
    if len(df) < lookback:
        return [], []
    period_high = df['High'].rolling(window=lookback).max().iloc[-1]
    period_low = df['Low'].rolling(window=lookback).min().iloc[-1]
    diff = period_high - period_low
    levels = [0.236, 0.382, 0.5, 0.618, 0.786]
    support = [period_low + diff * l for l in levels]
    resistance = [period_high - diff * l for l in levels]
    return support, resistance

def get_levels(df, pip_mult=0.01):
    support, resistance = find_swing_levels(df.tail(60), 10)
    fib_support, fib_resistance = calculate_fibonacci(df.tail(50), 50)
    return {'support': support + fib_support, 'resistance': resistance + fib_resistance}

def get_h4_trend(df, periods=3):
    df = calculate_sma(df.copy(), SMA_PERIOD)
    recent = df.tail(periods)
    if all(recent['Close'] > recent['SMA']):
        return 'UP'
    elif all(recent['Close'] < recent['SMA']):
        return 'DOWN'
    return 'NEUTRAL'

class RealPullbackTracker:
    """
    Track pullback using actual historical bars.
    For each level touch, monitor subsequent bars until pullback confirmed or missed.
    """
    def __init__(self):
        self.active_tracks = {}  # {level_key: {'level': price, 'direction': 'LONG/SHORT', 'touch_bar': idx, 'max_move': pips}}
    
    def check_level_touch(self, price, level, direction, bar_idx, pip_mult):
        """Check if price is near a level - record if first touch"""
        distance = abs(price - level) / pip_mult
        key = f"{direction}_{level:.5f}"
        
        if key not in self.active_tracks and distance <= LEVEL_DISTANCE_PIPS:
            # First touch at this level
            self.active_tracks[key] = {
                'level': level,
                'direction': direction,
                'touch_price': price,
                'touch_bar': bar_idx,
                'max_move': 0,
                'entry_triggered': False
            }
            return True, 'new_touch'
        elif key in self.active_tracks:
            # Existing track - update max move
            track = self.active_tracks[key]
            if direction == 'LONG':
                if price < track['touch_price']:
                    move = (track['touch_price'] - price) / pip_mult
                    track['max_move'] = max(track['max_move'], move)
            else:
                if price > track['touch_price']:
                    move = (price - track['touch_price']) / pip_mult
                    track['max_move'] = max(track['max_move'], move)
            
            # Check if pullback valid
            if track['max_move'] >= PULLBACK_MIN_DISTANCE and distance <= PULLBACK_RETURN_PIPS:
                track['entry_triggered'] = True
                return True, 'pullback_confirmed'
            
            # Check if missed (too far from level)
            if distance > LEVEL_DISTANCE_PIPS:
                del self.active_tracks[key]
                return False, 'missed'
        
        return False, 'waiting'

def run_backtest(instrument, start_date, end_date):
    print(f"\n{'='*80}")
    print(f"{instrument} - {start_date} to {end_date}")
    print(f"{'='*80}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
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
        print(f"Insufficient data")
        fx.logout()
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    print(f"Bars: {len(df)}")
    
    results = {
        'no_pullback': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0, 'entries': 0},
        'with_pullback': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0, 'entries': 0, 'pullback_triggers': 0},
    }
    
    # For each potential entry point, simulate both strategies
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        price = float(prev['Close'])
        rsi = prev['RSI'] if not pd.isna(prev['RSI']) else 50
        adx = prev['ADX'] if not pd.isna(prev['ADX']) else 0
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        h4_trend = get_h4_trend(df.iloc[:i+1], 3)
        
        signal = None
        level_price = None
        level_type = None
        
        # Find signal (same logic as live)
        if adx >= ADX_STRONG_TREND:
            if h4_trend == 'UP':
                for support in levels['support']:
                    dist = (price - support) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        level_price = support
                        level_type = 'S/R'
                        break
                if not signal:
                    fib_support, _ = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_support:
                        dist = (price - fib) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'LONG'
                            level_price = fib
                            level_type = 'FIB'
                            break
            elif h4_trend == 'DOWN':
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        level_price = resistance
                        level_type = 'S/R'
                        break
                if not signal:
                    _, fib_res = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_res:
                        dist = (fib - price) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'SHORT'
                            level_price = fib
                            level_type = 'FIB'
                            break
        
        elif adx <= ADX_RANGE:
            if rsi < RSI_OVERSOLD:
                for support in levels['support']:
                    dist = (price - support) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        level_price = support
                        level_type = 'S/R'
                        break
                if not signal:
                    fib_support, _ = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_support:
                        dist = (price - fib) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'LONG'
                            level_price = fib
                            level_type = 'FIB'
                            break
            elif rsi > RSI_OVERBOUGHT:
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        level_price = resistance
                        level_type = 'S/R'
                        break
                if not signal:
                    _, fib_res = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_res:
                        dist = (fib - price) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'SHORT'
                            level_price = fib
                            level_type = 'FIB'
                            break
        
        if signal is None:
            continue
        
        # === NO PULLBACK (v3.5) ===
        tp = price + (TP_PIPS * pip_mult) if signal == 'LONG' else price - (TP_PIPS * pip_mult)
        sl_price = price - (SL_PIPS * pip_mult) if signal == 'LONG' else price + (SL_PIPS * pip_mult)
        
        future = df.iloc[i+1:i+60]
        exit_price = future.iloc[-1]['Close']
        exit_reason = 'TIMEOUT'
        
        for j, (idx, bar) in enumerate(future.iterrows()):
            if signal == 'LONG':
                if bar['High'] >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif bar['Low'] <= sl_price:
                    exit_price = sl_price
                    exit_reason = 'SL'
                    break
            else:
                if bar['Low'] <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif bar['High'] >= sl_price:
                    exit_price = sl_price
                    exit_reason = 'SL'
                    break
        
        pips = (exit_price - price) / pip_mult if signal == 'LONG' else (price - exit_price) / pip_mult
        results['no_pullback']['trades'].append({
            'bar': i, 'signal': signal, 'pips': pips, 'reason': exit_reason,
            'level': level_price, 'level_type': level_type
        })
        results['no_pullback']['entries'] += 1
        if pips > 0:
            results['no_pullback']['wins'] += 1
        else:
            results['no_pullback']['losses'] += 1
        results['no_pullback']['pips'] += pips
        if exit_reason == 'SL':
            results['no_pullback']['sl'] += 1
        elif exit_reason == 'TP':
            results['no_pullback']['tp'] += 1
        
        # === WITH PULLBACK (v3.6) - Simulate using future bars ===
        # Check if pullback condition is met within next 60 bars
        pullback_valid = False
        pullback_bars = 0
        
        # Track price movement from the entry bar
        entry_price = price
        max_move = 0
        touch_recorded = False
        
        for j in range(1, 60):
            if i + j >= len(df):
                break
            future_bar = df.iloc[i + j]
            future_price = float(future_bar['Close'])
            future_high = float(future_bar['High'])
            future_low = float(future_bar['Low'])
            
            # Calculate distance from level
            dist_from_level = abs(future_price - level_price) / pip_mult
            
            if not touch_recorded:
                # First touch - record it
                touch_recorded = True
            
            # Track max movement from touch
            if signal == 'LONG':
                if future_price < entry_price:
                    move = (entry_price - future_price) / pip_mult
                    max_move = max(max_move, move)
            else:
                if future_price > entry_price:
                    move = (future_price - entry_price) / pip_mult
                    max_move = max(max_move, move)
            
            # Check pullback valid conditions
            if max_move >= PULLBACK_MIN_DISTANCE and dist_from_level <= PULLBACK_RETURN_PIPS:
                pullback_valid = True
                pullback_bars = j
                break
            
            # Check if missed (price moved too far)
            if dist_from_level > LEVEL_DISTANCE_PIPS:
                break
        
        if pullback_valid:
            results['with_pullback']['pullback_triggers'] += 1
            
            # Entry at pullback confirmation, check exit
            entry_idx = i + pullback_bars
            if entry_idx >= len(df):
                continue
            
            entry_bar = df.iloc[entry_idx]
            entry_price = float(entry_bar['Close'])
            
            tp = entry_price + (TP_PIPS * pip_mult) if signal == 'LONG' else entry_price - (TP_PIPS * pip_mult)
            sl_price = entry_price - (SL_PIPS * pip_mult) if signal == 'LONG' else entry_price + (TP_PIPS * pip_mult)
            
            future = df.iloc[entry_idx+1:entry_idx+60]
            exit_price = future.iloc[-1]['Close'] if len(future) > 0 else entry_price
            exit_reason = 'TIMEOUT'
            
            for k, (idx, bar) in enumerate(future.iterrows()):
                if signal == 'LONG':
                    if bar['High'] >= tp:
                        exit_price = tp
                        exit_reason = 'TP'
                        break
                    elif bar['Low'] <= sl_price:
                        exit_price = sl_price
                        exit_reason = 'SL'
                        break
                else:
                    if bar['Low'] <= tp:
                        exit_price = tp
                        exit_reason = 'TP'
                        break
                    elif bar['High'] >= sl_price:
                        exit_price = sl_price
                        exit_reason = 'SL'
                        break
            
            pips = (exit_price - entry_price) / pip_mult if signal == 'LONG' else (entry_price - exit_price) / pip_mult
            results['with_pullback']['trades'].append({
                'bar': entry_idx, 'signal': signal, 'pips': pips, 'reason': exit_reason,
                'level': level_price, 'level_type': level_type, 'pullback_bars': pullback_bars
            })
            results['with_pullback']['entries'] += 1
            if pips > 0:
                results['with_pullback']['wins'] += 1
            else:
                results['with_pullback']['losses'] += 1
            results['with_pullback']['pips'] += pips
            if exit_reason == 'SL':
                results['with_pullback']['sl'] += 1
            elif exit_reason == 'TP':
                results['with_pullback']['tp'] += 1
    
    fx.logout()
    return results

def print_results(results, name):
    total = len(results['trades'])
    if total == 0:
        print(f"  {name}: No trades")
        return 0, 0, 0, 0, 0, 0, 0
    wins = results['wins']
    pips = results['pips']
    wr = wins / total * 100 if total > 0 else 0
    avg = pips / total if total > 0 else 0
    sl = results['sl']
    tp = results['tp']
    entries = results.get('entries', total)
    pullback_triggers = results.get('pullback_triggers', 0)
    
    print(f"  {name}:")
    print(f"    Entries Checked: {entries}")
    print(f"    Trades Executed: {total}")
    if pullback_triggers > 0:
        print(f"    Pullback Triggers: {pullback_triggers} ({pullback_triggers/entries*100:.1f}% of entries)")
    print(f"    Win Rate: {wr:.1f}%, Total Pips: {pips:+,.0f}, Avg: {avg:+.2f}")
    print(f"    SL: {sl} ({sl/total*100:.0f}%), TP: {tp} ({tp/total*100:.0f}%)")
    
    return total, wr, pips, avg, sl/total*100 if total > 0 else 0, tp/total*100 if total > 0 else 0, pullback_triggers/entries*100 if entries > 0 else 0

start_date = '2025-01-01'
end_date = '2026-03-31'

print("="*80)
print("IMPROVED PULLBACK BACKTEST - v3.6 (Real Simulation)")
print("="*80)
print(f"\nPeriod: {start_date} to {end_date}")
print(f"TP: {TP_PIPS} pips | SL: {SL_PIPS} pips")
print(f"Pullback: Move {PULLBACK_MIN_DISTANCE} pips away, return within {PULLBACK_RETURN_PIPS} pips")

pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
all_results = {}

for pair in pairs:
    all_results[pair] = run_backtest(pair, start_date, end_date)

print("\n" + "="*80)
print("DETAILED RESULTS BY PAIR")
print("="*80)

for pair in pairs:
    r = all_results[pair]
    if r is None:
        continue
    print(f"\n{pair}:")
    print("-" * 70)
    print_results(r['no_pullback'], "No Pullback (v3.5)")
    print_results(r['with_pullback'], "With Pullback (v3.6)")

print("\n" + "="*80)
print("COMBINED TOTALS - ALL 4 PAIRS")
print("="*80)

totals = {
    'no_pullback': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0, 'entries': 0, 'pullback_triggers': 0},
    'with_pullback': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0, 'entries': 0, 'pullback_triggers': 0},
}

for pair in pairs:
    if all_results[pair] is None:
        continue
    for k in totals.keys():
        totals[k]['trades'].extend(all_results[pair][k]['trades'])
        totals[k]['wins'] += all_results[pair][k]['wins']
        totals[k]['losses'] += all_results[pair][k]['losses']
        totals[k]['pips'] += all_results[pair][k]['pips']
        totals[k]['sl'] += all_results[pair][k]['sl']
        totals[k]['tp'] += all_results[pair][k]['tp']
        totals[k]['entries'] += all_results[pair][k].get('entries', len(all_results[pair][k]['trades']))
        totals[k]['pullback_triggers'] += all_results[pair][k].get('pullback_triggers', 0)

print(f"\n{'Strategy':<28} {'Entries':>8} {'Trades':>7} {'Win%':>7} {'Pips':>12} {'Avg':>8} {'SL%':>6} {'TP%':>6} {'PB%':>6}")
print("-" * 95)

for key in ['no_pullback', 'with_pullback']:
    t = totals[key]
    entries = t.get('entries', len(t['trades']))
    total = len(t['trades'])
    if total == 0:
        continue
    wr = t['wins'] / total * 100
    avg = t['pips'] / total
    sl_pct = t['sl'] / total * 100
    tp_pct = t['tp'] / total * 100
    pb_pct = t['pullback_triggers'] / entries * 100 if entries > 0 else 0
    
    name = "No Pullback (v3.5)" if key == 'no_pullback' else "With Pullback (v3.6)"
    print(f"{name:<28} {entries:>8} {total:>7} {wr:>6.1f}% {t['pips']:>+11,.0f} {avg:>+7.2f} {sl_pct:>5.1f}% {tp_pct:>5.1f}% {pb_pct:>5.1f}%")

np = totals['no_pullback']
wp = totals['with_pullback']

print("\n" + "="*80)
print("ANALYSIS")
print("="*80)
print(f"\n1. Trade Reduction: {len(np['trades'])} -> {len(wp['trades'])} ({'+' if len(wp['trades']) > len(np['trades']) else ''}{(len(wp['trades'])-len(np['trades']))/len(np['trades'])*100:.0f}%)")
print(f"2. Pullback Trigger Rate: {wp['pullback_triggers']/np['entries']*100:.1f}% of v3.5 entries qualified for pullback")
print(f"3. Win Rate Change: {np['wins']/len(np['trades'])*100:.1f}% -> {wp['wins']/len(wp['trades'])*100:.1f}%")
print(f"4. Pips Change: {np['pips']:+,.0f} -> {wp['pips']:+,.0f}")

# Save results
output = {
    'period': f'{start_date} to {end_date}',
    'pairs': pairs,
    'parameters': {
        'ADX_STRONG_TREND': ADX_STRONG_TREND,
        'ADX_RANGE': ADX_RANGE,
        'RSI_OVERSOLD': RSI_OVERSOLD,
        'RSI_OVERBOUGHT': RSI_OVERBOUGHT,
        'TP_PIPS': TP_PIPS,
        'SL_PIPS': SL_PIPS,
        'PULLBACK_MIN_DISTANCE': PULLBACK_MIN_DISTANCE,
        'PULLBACK_RETURN_PIPS': PULLBACK_RETURN_PIPS,
    },
    'results': {
        pair: all_results[pair] for pair in pairs if all_results[pair] is not None
    },
    'totals': {
        key: {
            'entries': totals[key]['entries'],
            'trades': len(totals[key]['trades']),
            'wins': totals[key]['wins'],
            'losses': totals[key]['losses'],
            'pips': totals[key]['pips'],
            'sl': totals[key]['sl'],
            'tp': totals[key]['tp'],
            'pullback_triggers': totals[key]['pullback_triggers'],
        } for key in totals.keys()
    }
}

with open('backtest_pullback_improved.json', 'w') as f:
    json.dump(output, f, indent=2)

print(f"\nResults saved to: backtest_pullback_improved.json")
print("="*80)
