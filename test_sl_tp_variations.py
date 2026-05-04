"""
Backtest SL/TP Variations
Testing different Risk:Reward ratios to find optimal settings
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
from forexconnect import ForexConnect
from datetime import datetime

ADX_STRONG_TREND = 40
ADX_RANGE = 25
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
LEVEL_DISTANCE_PIPS = 25
RSI_PERIOD = 14
SMA_PERIOD = 20

PULLBACK_MIN_DISTANCE = 5
PULLBACK_RETURN_PIPS = 10
PULLBACK_LOOKBACK = 20

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/CHF': {'pip_mult': 0.0001},
}

# Test variations
VARIATIONS = [
    {'name': '3:1 (30/10)', 'tp': 30, 'sl': 10},  # Current
    {'name': '2:1 (30/15)', 'tp': 30, 'sl': 15},  # Wider SL
    {'name': '2:1 (20/10)', 'tp': 20, 'sl': 10},  # Tighter TP
    {'name': '1.5:1 (30/20)', 'tp': 30, 'sl': 20},  # Much wider SL
    {'name': '1:1 (20/20)', 'tp': 20, 'sl': 20},  # Symmetric small
    {'name': '1:1 (30/30)', 'tp': 30, 'sl': 30},  # Symmetric large
    {'name': '1:1 (25/25)', 'tp': 25, 'sl': 25},  # Symmetric medium
]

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
    """Check if pullback happened in past PULLBACK_LOOKBACK bars"""
    start_bar = max(0, bar_idx - PULLBACK_LOOKBACK)
    for j in range(start_bar, bar_idx):
        if j >= len(df):
            break
        bar = df.iloc[j]
        bar_price = float(bar['Close'])
        
        if direction == 'LONG':
            if bar_price < level:
                move_pips = (level - bar_price) / pip_mult
                if move_pips >= PULLBACK_MIN_DISTANCE:
                    for k in range(j+1, bar_idx+1):
                        if k >= len(df):
                            break
                        future_bar = df.iloc[k]
                        future_price = float(future_bar['Close'])
                        future_dist = abs(future_price - level) / pip_mult
                        if future_dist <= PULLBACK_RETURN_PIPS:
                            return True
        else:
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
    print(f"\n{instrument}...", end=" ", flush=True)
    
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
        fx.logout()
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    
    # Initialize results for each variation
    results = {}
    for var in VARIATIONS:
        results[var['name']] = {'trades': 0, 'wins': 0, 'pips': 0, 'sl_hits': 0, 'tp_hits': 0}
    
    # Find all valid entry points first
    entries = []
    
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
                        if check_pullback_filter(df, i-1, support, 'LONG', pip_mult):
                            signal = 'LONG'
                            level_price = support
                            break
            elif h4_trend == 'DOWN':
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        if check_pullback_filter(df, i-1, resistance, 'SHORT', pip_mult):
                            signal = 'SHORT'
                            level_price = resistance
                            break
        
        elif adx <= ADX_RANGE:
            if rsi < RSI_OVERSOLD:
                for support in levels['support']:
                    dist = (price - support) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        if check_pullback_filter(df, i-1, support, 'LONG', pip_mult):
                            signal = 'LONG'
                            level_price = support
                            break
            elif rsi > RSI_OVERBOUGHT:
                for resistance in levels['resistance']:
                    dist = (resistance - price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        if check_pullback_filter(df, i-1, resistance, 'SHORT', pip_mult):
                            signal = 'SHORT'
                            level_price = resistance
                            break
        
        if signal:
            entries.append({'bar': i, 'price': price, 'signal': signal, 'level': level_price})
    
    # Test each variation on the same entries
    for entry in entries:
        i = entry['bar']
        price = entry['price']
        signal = entry['signal']
        
        for var in VARIATIONS:
            tp_pips = var['tp']
            sl_pips = var['sl']
            
            tp = price + (tp_pips * pip_mult) if signal == 'LONG' else price - (tp_pips * pip_mult)
            sl_price = price - (sl_pips * pip_mult) if signal == 'LONG' else price + (sl_pips * pip_mult)
            
            future = df.iloc[i+1:i+60]
            exit_price = future.iloc[-1]['Close'] if len(future) > 0 else price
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
            
            results[var['name']]['trades'] += 1
            results[var['name']]['pips'] += pips
            if pips > 0:
                results[var['name']]['wins'] += 1
            if exit_reason == 'SL':
                results[var['name']]['sl_hits'] += 1
            elif exit_reason == 'TP':
                results[var['name']]['tp_hits'] += 1
    
    fx.logout()
    print(f"{len(entries)} entries", flush=True)
    return results

# Main
start_date = '2025-01-01'
end_date = '2026-03-31'

print("="*100)
print("SL/TP VARIATION BACKTEST")
print("="*100)
print(f"Period: {start_date} to {end_date}")
print(f"Using Pullback Filter: {PULLBACK_MIN_DISTANCE} pips away, return within {PULLBACK_RETURN_PIPS} pips")
print("\nFetching data...")

pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
all_results = {}

for pair in pairs:
    all_results[pair] = run_backtest(pair, start_date, end_date)

# Aggregate results
print("\n" + "="*100)
print("COMBINED RESULTS - ALL 4 PAIRS")
print("="*100)

totals = {}
for var in VARIATIONS:
    totals[var['name']] = {'trades': 0, 'wins': 0, 'pips': 0, 'sl_hits': 0, 'tp_hits': 0}

for pair in pairs:
    if all_results[pair] is None:
        continue
    for var_name in totals.keys():
        totals[var_name]['trades'] += all_results[pair][var_name]['trades']
        totals[var_name]['wins'] += all_results[pair][var_name]['wins']
        totals[var_name]['pips'] += all_results[pair][var_name]['pips']
        totals[var_name]['sl_hits'] += all_results[pair][var_name]['sl_hits']
        totals[var_name]['tp_hits'] += all_results[pair][var_name]['tp_hits']

print(f"\n{'Variation':<18} {'Trades':>7} {'Win%':>7} {'Pips':>10} {'Avg':>8} {'SL%':>7} {'TP%':>7} {'Breakeven':>10}")
print("-" * 90)

for var in VARIATIONS:
    name = var['name']
    t = totals[name]
    total = t['trades']
    if total == 0:
        continue
    
    wr = t['wins'] / total * 100
    avg = t['pips'] / total
    sl_pct = t['sl_hits'] / total * 100
    tp_pct = t['tp_hits'] / total * 100
    
    # Calculate breakeven WR for this RR
    tp_pips = var['tp']
    sl_pips = var['sl']
    breakeven_wr = sl_pips / (tp_pips + sl_pips) * 100
    
    # Highlight if profitable
    status = "OK" if wr > breakeven_wr else "X"
    
    print(f"{name:<18} {total:>7} {wr:>6.1f}% {t['pips']:>+9.0f} {avg:>+7.2f} {sl_pct:>6.1f}% {tp_pct:>6.1f}% {breakeven_wr:>8.1f}% [{status}]")

# Detailed by pair
print("\n" + "="*100)
print("RESULTS BY PAIR")
print("="*100)

for pair in pairs:
    if all_results[pair] is None:
        continue
    print(f"\n{pair}:")
    print(f"  {'Variation':<18} {'Trades':>6} {'Win%':>7} {'Pips':>9} {'Avg':>8}")
    print(f"  " + "-" * 55)
    for var in VARIATIONS:
        name = var['name']
        r = all_results[pair][name]
        total = r['trades']
        if total == 0:
            continue
        wr = r['wins'] / total * 100
        avg = r['pips'] / total
        print(f"  {name:<18} {total:>6} {wr:>6.1f}% {r['pips']:>+8.0f} {avg:>+7.2f}")

# Analysis
print("\n" + "="*100)
print("ANALYSIS & RECOMMENDATION")
print("="*100)

best_pips = max(totals.values(), key=lambda x: x['pips'])
best_var = [k for k, v in totals.items() if v['pips'] == best_pips['pips']][0]
best_wr = max(totals.values(), key=lambda x: x['wins']/x['trades'] if x['trades'] > 0 else 0)
best_wr_var = [k for k, v in totals.items() if v['wins'] == best_wr['wins']][0]

print(f"\n1. HIGHEST TOTAL PIPS: {best_var}")
print(f"   Pips: {best_pips['pips']:+,.0f}, WR: {best_pips['wins']/best_pips['trades']*100:.1f}%")

print(f"\n2. HIGHEST WIN RATE: {best_wr_var}")
print(f"   WR: {best_wr['wins']/best_wr['trades']*100:.1f}%, Pips: {best_wr['pips']:+,.0f}")

print("\n3. KEY INSIGHTS:")
for var in VARIATIONS:
    name = var['name']
    t = totals[name]
    if t['trades'] == 0:
        continue
    wr = t['wins'] / t['trades'] * 100
    breakeven = var['sl'] / (var['tp'] + var['sl']) * 100
    edge = wr - breakeven
    print(f"   {name}: Edge = {edge:+.1f}% (WR {wr:.1f}% vs Breakeven {breakeven:.1f}%)")

print("\n" + "="*100)
