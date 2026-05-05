"""
Quick Test: Level Hunter vs Original
Run on EUR/JPY only for faster results
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
from forexconnect import ForexConnect
from datetime import datetime

ADX_STRONG_TREND = 40
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30
SL_PIPS = 10
RSI_PERIOD = 14
SMA_PERIOD = 20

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
        if all(lows[i] <= lows[j] for j in range(max(0, i-lookback), min(len(lows), i+lookback+1)) if j != i):
            support.append(lows[i])
        if all(highs[i] >= highs[j] for j in range(max(0, i-lookback), min(len(highs), i+lookback+1)) if j != i):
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

print("="*70)
print("LEVEL HUNTER BACKTEST - EUR/JPY")
print("="*70)
print("\nTesting: Remove H4 trend filter, trade at levels only")
print("Comparing to: Original (H4 Trend + Levels)\n")

fx = ForexConnect()
fx.login(user_id='D103537483', password='gUy7p', 
         url='www.fxcorporate.com/Hosts.jsp', connection='Demo')

start_date = '2025-01-01'
end_date = '2026-03-31'
pip_mult = 0.01

print(f"Period: {start_date} to {end_date}")
print(f"Strategy: EUR/JPY only\n")

date_to = datetime.strptime(end_date, '%Y-%m-%d')
date_from = datetime.strptime(start_date, '%Y-%m-%d')

h4_data = fx.get_history(instrument='EUR/JPY', timeframe='H4', 
                         date_from=date_from, date_to=date_to)

df = pd.DataFrame(h4_data)
df['datetime'] = pd.to_datetime(df['Date'])
df.set_index('datetime', inplace=True)
df = df.sort_index()
df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                       'BidHigh': 'High', 'BidLow': 'Low'})

df = calculate_rsi(df, RSI_PERIOD)
df = calculate_adx(df, 14)

print(f"Total H4 bars: {len(df)}")
print("\n" + "="*70)

# ORIGINAL: Trend + Levels
orig_trades = []
for i in range(50, len(df) - 60):
    prev = df.iloc[i-1]
    price = float(prev['Close'])
    adx = prev['ADX'] if not pd.isna(prev['ADX']) else 0
    
    if adx < ADX_STRONG_TREND:
        continue
    
    h4_trend = get_h4_trend(df.iloc[:i+1], 3)
    signal, _ = check_level(df.iloc[:i+1], price, pip_mult)
    
    if signal is None:
        continue
    if h4_trend == 'UP' and signal != 'LONG':
        continue
    if h4_trend == 'DOWN' and signal != 'SHORT':
        continue
    
    tp = price + (TP_PIPS * pip_mult) if signal == 'LONG' else price - (TP_PIPS * pip_mult)
    sl = price - (SL_PIPS * pip_mult) if signal == 'LONG' else price + (SL_PIPS * pip_mult)
    
    future = df.iloc[i+1:i+60]
    exit_price = future.iloc[-1]['Close']
    exit_reason = 'TIMEOUT'
    
    for j, (idx, bar) in enumerate(future.iterrows()):
        if signal == 'LONG':
            if bar['High'] >= tp:
                exit_price = tp
                exit_reason = 'TP'
                break
            elif bar['Low'] <= sl:
                exit_price = sl
                exit_reason = 'SL'
                break
        else:
            if bar['Low'] <= tp:
                exit_price = tp
                exit_reason = 'TP'
                break
            elif bar['High'] >= sl:
                exit_price = sl
                exit_reason = 'SL'
                break
    
    pips = (exit_price - price) / pip_mult if signal == 'LONG' else (price - exit_price) / pip_mult
    orig_trades.append({'signal': signal, 'pips': pips, 'reason': exit_reason})

# LEVEL HUNTER: Levels only
lh_trades = []
for i in range(50, len(df) - 60):
    prev = df.iloc[i-1]
    price = float(prev['Close'])
    
    signal, _ = check_level(df.iloc[:i+1], price, pip_mult)
    
    if signal is None:
        continue
    
    tp = price + (TP_PIPS * pip_mult) if signal == 'LONG' else price - (TP_PIPS * pip_mult)
    sl = price - (SL_PIPS * pip_mult) if signal == 'LONG' else price + (SL_PIPS * pip_mult)
    
    future = df.iloc[i+1:i+60]
    exit_price = future.iloc[-1]['Close']
    exit_reason = 'TIMEOUT'
    
    for j, (idx, bar) in enumerate(future.iterrows()):
        if signal == 'LONG':
            if bar['High'] >= tp:
                exit_price = tp
                exit_reason = 'TP'
                break
            elif bar['Low'] <= sl:
                exit_price = sl
                exit_reason = 'SL'
                break
        else:
            if bar['Low'] <= tp:
                exit_price = tp
                exit_reason = 'TP'
                break
            elif bar['High'] >= sl:
                exit_price = sl
                exit_reason = 'SL'
                break
    
    pips = (exit_price - price) / pip_mult if signal == 'LONG' else (price - exit_price) / pip_mult
    lh_trades.append({'signal': signal, 'pips': pips, 'reason': exit_reason})

fx.logout()

# Results
print("\nRESULTS COMPARISON:")
print("="*70)

orig_wins = sum(1 for t in orig_trades if t['pips'] > 0)
orig_total = len(orig_trades)
orig_pips = sum(t['pips'] for t in orig_trades)
orig_wr = orig_wins / orig_total * 100 if orig_total > 0 else 0
orig_avg = orig_pips / orig_total if orig_total > 0 else 0

print(f"\nORIGINAL (H4 Trend + Levels):")
print(f"  Trades: {orig_total}")
print(f"  Win Rate: {orig_wr:.1f}%")
print(f"  Total Pips: {orig_pips:+,.1f}")
print(f"  Avg Pips: {orig_avg:+,.2f}")

lh_wins = sum(1 for t in lh_trades if t['pips'] > 0)
lh_total = len(lh_trades)
lh_pips = sum(t['pips'] for t in lh_trades)
lh_wr = lh_wins / lh_total * 100 if lh_total > 0 else 0
lh_avg = lh_pips / lh_total if lh_total > 0 else 0

print(f"\nLEVEL HUNTER (No Trend):")
print(f"  Trades: {lh_total}")
print(f"  Win Rate: {lh_wr:.1f}%")
print(f"  Total Pips: {lh_pips:+,.1f}")
print(f"  Avg Pips: {lh_avg:+,.2f}")

print(f"\n" + "="*70)
print("ANALYSIS:")
print("="*70)
print(f"\nDifference:")
print(f"  Trades: {lh_total - orig_total:+d} ({'+' if lh_total > orig_total else ''}{(lh_total - orig_total) / orig_total * 100:.1f}%)")
print(f"  Win Rate: {lh_wr - orig_wr:+,.1f}%")
print(f"  Pips: {lh_pips - orig_pips:+,.1f}")
print(f"  Avg Pips: {lh_avg - orig_avg:+,.2f}")

# Breakdown
orig_long_wins = sum(1 for t in orig_trades if t['signal'] == 'LONG' and t['pips'] > 0)
orig_long_total = sum(1 for t in orig_trades if t['signal'] == 'LONG')
orig_short_wins = sum(1 for t in orig_trades if t['signal'] == 'SHORT' and t['pips'] > 0)
orig_short_total = sum(1 for t in orig_trades if t['signal'] == 'SHORT')

lh_long_wins = sum(1 for t in lh_trades if t['signal'] == 'LONG' and t['pips'] > 0)
lh_long_total = sum(1 for t in lh_trades if t['signal'] == 'LONG')
lh_short_wins = sum(1 for t in lh_trades if t['signal'] == 'SHORT' and t['pips'] > 0)
lh_short_total = sum(1 for t in lh_trades if t['signal'] == 'SHORT')

print(f"\nDirection Breakdown:")
print(f"\n  ORIGINAL:")
print(f"    LONG: {orig_long_wins}/{orig_long_total} ({orig_long_wins/orig_long_total*100:.1f}% WR)")
print(f"    SHORT: {orig_short_wins}/{orig_short_total} ({orig_short_wins/orig_short_total*100:.1f}% WR)")

print(f"\n  LEVEL HUNTER:")
print(f"    LONG: {lh_long_wins}/{lh_long_total} ({lh_long_wins/lh_long_total*100:.1f}% WR)")
print(f"    SHORT: {lh_short_wins}/{lh_short_total} ({lh_short_wins/lh_short_total*100:.1f}% WR)")

# SL/TP breakdown
orig_sl = sum(1 for t in orig_trades if t['reason'] == 'SL')
orig_tp = sum(1 for t in orig_trades if t['reason'] == 'TP')
orig_timeout = sum(1 for t in orig_trades if t['reason'] == 'TIMEOUT')

lh_sl = sum(1 for t in lh_trades if t['reason'] == 'SL')
lh_tp = sum(1 for t in lh_trades if t['reason'] == 'TP')
lh_timeout = sum(1 for t in lh_trades if t['reason'] == 'TIMEOUT')

print(f"\nExit Reason:")
print(f"\n  ORIGINAL: SL={orig_sl} ({orig_sl/orig_total*100:.1f}%), TP={orig_tp} ({orig_tp/orig_total*100:.1f}%), Timeout={orig_timeout}")
print(f"  LEVEL HUNTER: SL={lh_sl} ({lh_sl/lh_total*100:.1f}%), TP={lh_tp} ({lh_tp/lh_total*100:.1f}%), Timeout={lh_timeout}")

print(f"\n" + "="*70)
