"""
Backtest: Pullback as FILTER not Delayed Entry
- Entry at original level price (not after pullback)
- Only enter if pullback condition was met in past N bars
- This maintains entry price but filters weak setups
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

PULLBACK_MIN_DISTANCE = 5
PULLBACK_RETURN_PIPS = 10
PULLBACK_LOOKBACK = 20  # Check if pullback happened in past 20 bars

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

def check_pullback_filter(df, bar_idx, level, direction, pip_mult):
    """
    Check if pullback happened in past N bars before current bar.
    Returns True if pullback condition was met.
    """
    start_bar = max(0, bar_idx - PULLBACK_LOOKBACK)
    
    for j in range(start_bar, bar_idx):
        bar = df.iloc[j]
        bar_price = float(bar['Close'])
        dist_from_level = abs(bar_price - level) / pip_mult
        
        # Check if we had significant move away from level
        if direction == 'LONG':
            # For LONG: check if price dropped below level significantly
            if bar_price < level:
                move_pips = (level - bar_price) / pip_mult
                if move_pips >= PULLBACK_MIN_DISTANCE:
                    # Now check if price returned close to level
                    for k in range(j+1, bar_idx+1):
                        if k >= len(df):
                            break
                        future_bar = df.iloc[k]
                        future_price = float(future_bar['Close'])
                        future_dist = abs(future_price - level) / pip_mult
                        if future_dist <= PULLBACK_RETURN_PIPS:
                            return True
        else:
            # For SHORT: check if price rose above level significantly
            if bar_price > level:
                move_pips = (bar_price - level) / pip_mult
                if move_pips >= PULLBACK_MIN_DISTANCE:
                    for k in range(j+1, bar_idx+1):
                        if k >= len(df):
                            break
                        future_bar = df.iloc[k]
                        future_price = float(future_bar['Close'])
                        future_dist = abs(future_price - level) / pip_mult
                        if future_dist <= PULLBACK_RETURN_PIPS:
                            return True
    
    return False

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
        'no_filter': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0},
        'with_filter': {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0},
    }
    
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        price = float(prev['Close'])
        rsi = prev['RSI'] if not pd.isna(prev['RSI']) else 50
        adx = prev['ADX'] if not pd.isna(prev['ADX']) else 0
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        h4_trend = get_h4_trend(df.iloc[:i+1], 3)
        
        signal = None
        level_price = None
        
        if adx >= ADX_STRONG_TREND:
            if h4_trend == 'UP':
                for support in levels['support']:
                    dist = (price - support) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        level_price = support
                        break
                if not signal:
                    fib_support, _ = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_support:
                        dist = (price - fib) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'LONG'
                            level_price = fib
                            break
            elif h4_trend == 'DOWN':
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        level_price = resistance
                        break
                if not signal:
                    _, fib_res = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_res:
                        dist = (fib - price) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'SHORT'
                            level_price = fib
                            break
        
        elif adx <= ADX_RANGE:
            if rsi < RSI_OVERSOLD:
                for support in levels['support']:
                    dist = (price - support) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        level_price = support
                        break
                if not signal:
                    fib_support, _ = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_support:
                        dist = (price - fib) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'LONG'
                            level_price = fib
                            break
            elif rsi > RSI_OVERBOUGHT:
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        level_price = resistance
                        break
                if not signal:
                    _, fib_res = calculate_fibonacci(df.iloc[:i+1].tail(50), 50)
                    for fib in fib_res:
                        dist = (fib - price) / pip_mult
                        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                            signal = 'SHORT'
                            level_price = fib
                            break
        
        if signal is None:
            continue
        
        # === NO FILTER (v3.5) ===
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
        results['no_filter']['trades'].append({'pips': pips, 'reason': exit_reason})
        if pips > 0:
            results['no_filter']['wins'] += 1
        else:
            results['no_filter']['losses'] += 1
        results['no_filter']['pips'] += pips
        if exit_reason == 'SL':
            results['no_filter']['sl'] += 1
        elif exit_reason == 'TP':
            results['no_filter']['tp'] += 1
        
        # === WITH PULLBACK FILTER ===
        # Check if pullback happened in past bars BEFORE current entry
        pullback_ok = check_pullback_filter(df, i-1, level_price, signal, pip_mult)
        
        if pullback_ok:
            # Enter at original price (not delayed)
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
            results['with_filter']['trades'].append({'pips': pips, 'reason': exit_reason})
            if pips > 0:
                results['with_filter']['wins'] += 1
            else:
                results['with_filter']['losses'] += 1
            results['with_filter']['pips'] += pips
            if exit_reason == 'SL':
                results['with_filter']['sl'] += 1
            elif exit_reason == 'TP':
                results['with_filter']['tp'] += 1
    
    fx.logout()
    return results

def print_results(results, name):
    total = len(results['trades'])
    if total == 0:
        print(f"  {name}: No trades")
        return 0
    wins = results['wins']
    pips = results['pips']
    wr = wins / total * 100
    avg = pips / total
    sl = results['sl']
    tp = results['tp']
    print(f"  {name}: {total} trades, {wr:.1f}% WR, {pips:+,} pips, Avg: {avg:+.2f} | SL: {sl} ({sl/total*100:.0f}%), TP: {tp} ({tp/total*100:.0f}%)")
    return total

start_date = '2025-01-01'
end_date = '2026-03-31'

print("="*80)
print("PULLBACK AS FILTER BACKTEST")
print("="*80)
print(f"Period: {start_date} to {end_date}")
print(f"TP: {TP_PIPS} pips | SL: {SL_PIPS} pips")
print(f"Pullback Filter: {PULLBACK_MIN_DISTANCE} pips away, return within {PULLBACK_RETURN_PIPS} pips")
print(f"Lookback: {PULLBACK_LOOKBACK} bars")

pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
all_results = {}

for pair in pairs:
    all_results[pair] = run_backtest(pair, start_date, end_date)

print("\n" + "="*80)
print("RESULTS BY PAIR")
print("="*80)

for pair in pairs:
    r = all_results[pair]
    if r is None:
        continue
    print(f"\n{pair}:")
    print_results(r['no_filter'], "No Filter:")
    print_results(r['with_filter'], "With Filter:")

print("\n" + "="*80)
print("COMBINED TOTALS")
print("="*80)

totals = {'no_filter': {'wins': 0, 'pips': 0, 'sl': 0, 'tp': 0}, 'with_filter': {'wins': 0, 'pips': 0, 'sl': 0, 'tp': 0}}

for pair in pairs:
    if all_results[pair] is None:
        continue
    for k in totals.keys():
        totals[k]['wins'] += all_results[pair][k]['wins']
        totals[k]['pips'] += all_results[pair][k]['pips']
        totals[k]['sl'] += all_results[pair][k]['sl']
        totals[k]['tp'] += all_results[pair][k]['tp']

for key in ['no_filter', 'with_filter']:
    t = totals[key]
    total = len(all_results['EUR/JPY'][key]['trades']) + len(all_results['GBP/JPY'][key]['trades']) + len(all_results['AUD/JPY'][key]['trades']) + len(all_results['USD/CHF'][key]['trades'])
    if total == 0:
        continue
    wr = t['wins'] / total * 100
    avg = t['pips'] / total
    name = "No Filter (v3.5)" if key == 'no_filter' else "With Filter (v3.6)"
    print(f"{name}: {total} trades, {wr:.1f}% WR, {t['pips']:+,} pips, Avg: {avg:+.2f}")

print("="*80)
