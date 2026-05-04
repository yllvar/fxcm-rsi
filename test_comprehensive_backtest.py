"""
Comprehensive Level Hunter Backtest - All 4 Instruments
Testing: v3.5.2 vs Level Hunter with SL variations
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
from forexconnect import ForexConnect
from datetime import datetime

ADX_STRONG_TREND = 40
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30
RSI_PERIOD = 14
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

def check_level(df, price, pip_mult):
    levels = get_levels(df, pip_mult)
    max_dist = LEVEL_DISTANCE_PIPS
    for sup in levels['support']:
        dist = (price - sup) / pip_mult
        if 0 <= dist <= max_dist:
            return 'LONG', dist
    for res in levels['resistance']:
        dist = (res - price) / pip_mult
        if 0 <= dist <= max_dist:
            return 'SHORT', dist
    return None, None

def run_test(instrument, start_date, end_date):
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
    
    results = {}
    for sl in [10, 15]:
        for trend_filter in [True, False]:
            key = f"{'orig' if trend_filter else 'lh'}_{sl}"
            results[key] = {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0}
    
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        price = float(prev['Close'])
        adx = prev['ADX'] if not pd.isna(prev['ADX']) else 0
        
        signal, _ = check_level(df.iloc[:i+1], price, pip_mult)
        if signal is None:
            continue
        
        for sl in [10, 15]:
            for trend_filter in [True, False]:
                key = f"{'orig' if trend_filter else 'lh'}_{sl}"
                
                if trend_filter:
                    if adx < ADX_STRONG_TREND:
                        continue
                    h4_trend = get_h4_trend(df.iloc[:i+1], 3)
                    if h4_trend == 'UP' and signal != 'LONG':
                        continue
                    if h4_trend == 'DOWN' and signal != 'SHORT':
                        continue
                
                tp = price + (TP_PIPS * pip_mult) if signal == 'LONG' else price - (TP_PIPS * pip_mult)
                sl_price = price - (sl * pip_mult) if signal == 'LONG' else price + (sl * pip_mult)
                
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
                
                results[key]['trades'].append({'signal': signal, 'pips': pips, 'reason': exit_reason})
                if pips > 0:
                    results[key]['wins'] += 1
                else:
                    results[key]['losses'] += 1
                results[key]['pips'] += pips
                if exit_reason == 'SL':
                    results[key]['sl'] += 1
                elif exit_reason == 'TP':
                    results[key]['tp'] += 1
    
    fx.logout()
    return results

def print_results(results, name):
    total = len(results['trades'])
    if total == 0:
        print(f"  {name}: No trades")
        return 0, 0, 0, 0, 0, 0
    wins = results['wins']
    pips = results['pips']
    wr = wins / total * 100
    avg = pips / total
    sl = results['sl']
    tp = results['tp']
    print(f"  {name}: {total:>4} trades, {wr:>5.1f}% WR, {pips:>+8,.0f} pips, Avg: {avg:>+6.2f} | SL: {sl:>3} ({sl/total*100:.0f}%), TP: {tp:>3} ({tp/total*100:.0f}%)")
    return total, wr, pips, avg, sl/total*100, tp/total*100

# Main
start_date = '2025-01-01'
end_date = '2026-03-31'

print("="*80)
print("COMPREHENSIVE LEVEL HUNTER BACKTEST - ALL 4 PAIRS")
print("="*80)
print(f"\nPeriod: {start_date} to {end_date}")
print(f"TP: {TP_PIPS} pips | SL: 10 & 15 pips tested")

pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
all_results = {}

for pair in pairs:
    all_results[pair] = run_test(pair, start_date, end_date)

# Summary by pair
print("\n" + "="*80)
print("DETAILED RESULTS BY PAIR")
print("="*80)

for pair in pairs:
    r = all_results[pair]
    if r is None:
        continue
    print(f"\n{pair}:")
    print("-" * 70)
    print_results(r['orig_10'], "Original (Trend)  SL10:")
    print_results(r['orig_15'], "Original (Trend)  SL15:")
    print_results(r['lh_10'], "LevelHunter (NoTrend) SL10:")
    print_results(r['lh_15'], "LevelHunter (NoTrend) SL15:")

# Totals
print("\n" + "="*80)
print("COMBINED TOTALS - ALL 4 PAIRS")
print("="*80)

totals = {k: {'trades': 0, 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0} for k in all_results['EUR/JPY'].keys()}

for pair in pairs:
    if all_results[pair] is None:
        continue
    for k in totals.keys():
        totals[k]['trades'] += len(all_results[pair][k]['trades'])
        totals[k]['wins'] += all_results[pair][k]['wins']
        totals[k]['losses'] += all_results[pair][k]['losses']
        totals[k]['pips'] += all_results[pair][k]['pips']
        totals[k]['sl'] += all_results[pair][k]['sl']
        totals[k]['tp'] += all_results[pair][k]['tp']

print(f"\n{'Strategy':<28} {'Trades':>7} {'Win%':>7} {'Pips':>12} {'Avg':>8} {'SL%':>6} {'TP%':>6}")
print("-" * 80)

names = {'orig_10': 'Original (Trend) SL10', 'orig_15': 'Original (Trend) SL15',
         'lh_10': 'LevelHunter SL10', 'lh_15': 'LevelHunter SL15'}

for key in ['orig_10', 'orig_15', 'lh_10', 'lh_15']:
    t = totals[key]
    total = t['trades']
    if total == 0:
        continue
    wr = t['wins'] / total * 100
    avg = t['pips'] / total
    sl_pct = t['sl'] / total * 100
    tp_pct = t['tp'] / total * 100
    print(f"{names[key]:<28} {total:>7} {wr:>6.1f}% {t['pips']:>+11,.0f} {avg:>+7.2f} {sl_pct:>5.1f}% {tp_pct:>5.1f}%")

print("\n" + "="*80)
print("KEY INSIGHTS")
print("="*80)

# Calculate deltas
orig10 = totals['orig_10']
lh10 = totals['lh_10']
orig15 = totals['orig_15']
lh15 = totals['lh_15']

print(f"\n1. REMOVING TREND FILTER (SL=10):")
print(f"   Trades: {orig10['trades']} -> {lh10['trades']} ({'+' if lh10['trades'] > orig10['trades'] else ''}{(lh10['trades']-orig10['trades'])/orig10['trades']*100:.0f}%)")
print(f"   Pips: {orig10['pips']:+,.0f} -> {lh10['pips']:+,.0f} ({'+' if lh10['pips'] > orig10['pips'] else ''}{(lh10['pips']-orig10['pips'])/abs(orig10['pips'])*100:.0f}%)")

print(f"\n2. WIDER SL (15 vs 10 pips):")
orig_wr_diff = (orig15['wins']/orig15['trades']*100) - (orig10['wins']/orig10['trades']*100) if orig10['trades'] > 0 else 0
lh_wr_diff = (lh15['wins']/lh15['trades']*100) - (lh10['wins']/lh10['trades']*100) if lh10['trades'] > 0 else 0
orig_pip_diff = orig15['pips'] - orig10['pips']
lh_pip_diff = lh15['pips'] - lh10['pips']
print(f"   Original: WR {orig_wr_diff:+.1f}%, Pips {orig_pip_diff:+,.0f}")
print(f"   LevelHunter: WR {lh_wr_diff:+.1f}%, Pips {lh_pip_diff:+,.0f}")

print("\n" + "="*80)
