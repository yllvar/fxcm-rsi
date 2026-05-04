#!/usr/bin/env python3
"""
Entry Improvements Backtest Test
Compares 3 approaches for Level Hunter entries:
- Approach A: Wait for Pullback (30 min cooldown after close, enter on 10-20 pip pullback)
- Approach D: Multi-Level Confirmation (both swing + Fib within 10 pips)
- Baseline: Current v4.0 (0-25 pips from any level)

Test Period: Jan 2025 - Mar 2026 (or available data)
Pairs: EUR/JPY, GBP/JPY, AUD/JPY, USD/CHF
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
import json
from datetime import datetime, timedelta
from forexconnect import ForexConnect

# Parameters
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 30
SL_PIPS = 10
PULLBACK_MIN_PIPS = 10
PULLBACK_MAX_PIPS = 20
COOLDOWN_MINUTES = 30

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

def check_level_baseline(df, price, levels, pip_mult, max_dist=25):
    """Baseline: Check if price is within 25 pips of any level"""
    for sup in levels['support']:
        dist = (price - sup) / pip_mult
        if 0 <= dist <= max_dist:
            return 'LONG', dist, 'SUPPORT'
    for res in levels['resistance']:
        dist = (res - price) / pip_mult
        if 0 <= dist <= max_dist:
            return 'SHORT', dist, 'RESISTANCE'
    return None, None, None

def check_level_pullback(df, price, levels, pip_mult, last_entry_level, last_direction, cooldown_bar, current_bar_idx):
    """Approach A: Wait for pullback after entry"""
    if last_entry_level is None:
        return check_level_baseline(df, price, levels, pip_mult, 25)
    
    pullback_dist = (price - last_entry_level) / pip_mult if last_direction == 'LONG' else (last_entry_level - price) / pip_mult
    
    if last_direction == 'LONG' and pullback_dist >= PULLBACK_MIN_PIPS and pullback_dist <= PULLBACK_MAX_PIPS:
        for sup in levels['support']:
            dist = (price - sup) / pip_mult
            if 0 <= dist <= 25:
                return 'LONG', dist, 'PULLBACK_SUPPORT'
    elif last_direction == 'SHORT' and pullback_dist >= PULLBACK_MIN_PIPS and pullback_dist <= PULLBACK_MAX_PIPS:
        for res in levels['resistance']:
            dist = (res - price) / pip_mult
            if 0 <= dist <= 25:
                return 'SHORT', dist, 'PULLBACK_RESISTANCE'
    
    return None, None, None

def check_level_multilevel(df, price, levels, pip_mult, max_dist=10):
    """Approach D: Both swing AND Fibonacci must align"""
    for sup in levels['support']:
        dist = (price - sup) / pip_mult
        if 0 <= dist <= max_dist:
            fib_support, _ = calculate_fibonacci(df.tail(50), 50)
            for fib in fib_support:
                fib_dist = abs(price - fib) / pip_mult
                if fib_dist <= max_dist:
                    return 'LONG', dist, 'MULTI_SUPPORT'
    
    for res in levels['resistance']:
        dist = (res - price) / pip_mult
        if 0 <= dist <= max_dist:
            _, fib_res = calculate_fibonacci(df.tail(50), 50)
            for fib in fib_res:
                fib_dist = abs(price - fib) / pip_mult
                if fib_dist <= max_dist:
                    return 'SHORT', dist, 'MULTI_RESISTANCE'
    
    return None, None, None

def simulate_trade(signal, entry_price, direction, pip_mult, future_df):
    tp = entry_price + (TP_PIPS * pip_mult) if direction == 'LONG' else entry_price - (TP_PIPS * pip_mult)
    sl = entry_price - (SL_PIPS * pip_mult) if direction == 'LONG' else entry_price + (SL_PIPS * pip_mult)
    
    exit_price = None
    exit_reason = None
    
    for j, (idx, bar) in enumerate(future_df.iterrows()):
        high = bar['High']
        low = bar['Low']
        
        if direction == 'LONG':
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
        exit_price = future_df.iloc[-1]['Close']
        exit_reason = 'TIMEOUT'
    
    pips = (exit_price - entry_price) / pip_mult if direction == 'LONG' else (entry_price - exit_price) / pip_mult
    return pips, exit_reason

def run_backtest(instrument, approach='baseline', start_date='2025-01-01', end_date='2026-03-31'):
    """Run backtest for a specific approach"""
    print(f"\n{'='*60}")
    print(f"{instrument} - {approach.upper()}")
    print(f"{'='*60}")
    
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
        print(f"Insufficient data for {instrument}")
        fx.logout()
        return None
    
    df = calculate_rsi(df, 14)
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    
    results = {'trades': [], 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0, 'timeout': 0}
    
    last_entry_level = None
    last_direction = None
    cooldown_until = None
    
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        current_price = float(prev['Close'])
        current_dt = df.index[i-1]
        
        if cooldown_until and current_dt < cooldown_until:
            continue
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        
        if approach == 'baseline':
            signal, dist, level_type = check_level_baseline(df.iloc[:i+1], current_price, levels, pip_mult)
        elif approach == 'pullback':
            signal, dist, level_type = check_level_pullback(
                df.iloc[:i+1], current_price, levels, pip_mult,
                last_entry_level, last_direction, cooldown_until, i
            )
        elif approach == 'multilevel':
            signal, dist, level_type = check_level_multilevel(df.iloc[:i+1], current_price, levels, pip_mult)
        else:
            signal, dist, level_type = None, None, None
        
        if signal is None:
            continue
        
        future = df.iloc[i+1:i+60]
        pips, reason = simulate_trade(signal, current_price, signal, pip_mult, future)
        
        results['trades'].append({
            'date': str(df.index[i]),
            'signal': signal,
            'entry': current_price,
            'pips': pips,
            'reason': reason,
            'level_type': level_type
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        results['pips'] += pips
        if reason == 'SL':
            results['sl'] += 1
        elif reason == 'TP':
            results['tp'] += 1
        else:
            results['timeout'] += 1
        
        last_entry_level = current_price
        last_direction = signal
        cooldown_until = current_dt + timedelta(minutes=COOLDOWN_MINUTES)
    
    fx.logout()
    
    total = len(results['trades'])
    wr = results['wins'] / total * 100 if total > 0 else 0
    avg = results['pips'] / total if total > 0 else 0
    
    print(f"  Trades: {total}")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Total Pips: {results['pips']:+,.0f}")
    print(f"  Avg Pips: {avg:+.2f}")
    print(f"  SL: {results['sl']} ({results['sl']/total*100:.1f}%) | TP: {results['tp']} ({results['tp']/total*100:.1f}%)")
    
    return results

def main():
    print("="*70)
    print("LEVEL HUNTER ENTRY IMPROVEMENTS BACKTEST")
    print("="*70)
    print(f"\nPeriod: 2025-01-01 to 2026-03-31")
    print(f"Approaches:")
    print(f"  1. BASELINE: Current v4.0 (0-25 pips from level)")
    print(f"  2. PULLBACK: Wait for 10-20 pip pullback after entry")
    print(f"  3. MULTI: Both swing + Fib must align (within 10 pips)")
    
    pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
    approaches = ['baseline', 'pullback', 'multilevel']
    
    all_results = {}
    
    for approach in approaches:
        all_results[approach] = {}
        for pair in pairs:
            result = run_backtest(pair, approach)
            all_results[approach][pair] = result
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY COMPARISON - ALL 4 PAIRS")
    print("="*70)
    
    print(f"\n{'Approach':<15} {'Trades':>8} {'Win%':>8} {'Pips':>12} {'Avg':>8} {'SL%':>8} {'TP%':>8}")
    print("-" * 70)
    
    totals = {a: {'trades': 0, 'wins': 0, 'losses': 0, 'pips': 0, 'sl': 0, 'tp': 0} for a in approaches}
    
    for approach in approaches:
        for pair in pairs:
            r = all_results[approach][pair]
            if r:
                totals[approach]['trades'] += len(r['trades'])
                totals[approach]['wins'] += r['wins']
                totals[approach]['losses'] += r['losses']
                totals[approach]['pips'] += r['pips']
                totals[approach]['sl'] += r['sl']
                totals[approach]['tp'] += r['tp']
    
    names = {'baseline': 'BASELINE', 'pullback': 'PULLBACK', 'multilevel': 'MULTI-LEVEL'}
    
    for approach in approaches:
        t = totals[approach]
        total = t['trades']
        if total == 0:
            continue
        wr = t['wins'] / total * 100
        avg = t['pips'] / total
        sl_pct = t['sl'] / total * 100
        tp_pct = t['tp'] / total * 100
        print(f"{names[approach]:<15} {total:>8} {wr:>7.1f}% {t['pips']:>+11,.0f} {avg:>+7.2f} {sl_pct:>7.1f}% {tp_pct:>7.1f}%")
    
    # Per-pair breakdown
    print("\n" + "="*70)
    print("PER-PAIR BREAKDOWN")
    print("="*70)
    
    for pair in pairs:
        print(f"\n{pair}:")
        for approach in approaches:
            r = all_results[approach][pair]
            if r:
                total = len(r['trades'])
                wr = r['wins'] / total * 100 if total > 0 else 0
                avg = r['pips'] / total if total > 0 else 0
                print(f"  {names[approach]:<12}: {total:>5} trades, {wr:>5.1f}% WR, {r['pips']:>+8,.0f} pips, {avg:>+6.2f} avg")
    
    # Save results
    output = {
        'timestamp': datetime.now().isoformat(),
        'period': {'start': '2025-01-01', 'end': '2026-03-31'},
        'parameters': {
            'LEVEL_DISTANCE_PIPS': LEVEL_DISTANCE_PIPS,
            'TP_PIPS': TP_PIPS,
            'SL_PIPS': SL_PIPS,
            'PULLBACK_MIN_PIPS': PULLBACK_MIN_PIPS,
            'PULLBACK_MAX_PIPS': PULLBACK_MAX_PIPS,
            'COOLDOWN_MINUTES': COOLDOWN_MINUTES
        },
        'totals': totals,
        'per_pair': all_results
    }
    
    with open('backtest_entry_improvements.json', 'w') as f:
        json.dump(output, f, indent=2)
    
    print("\n" + "="*70)
    print("Results saved to: backtest_entry_improvements.json")
    print("="*70)
    
    # Recommendation
    print("\n" + "="*70)
    print("RECOMMENDATION")
    print("="*70)
    
    best_approach = max(approaches, key=lambda a: totals[a]['pips'])
    worst_approach = min(approaches, key=lambda a: totals[a]['pips'])
    
    print(f"\nBest Pips: {names[best_approach]} ({totals[best_approach]['pips']:+,.0f} pips)")
    print(f"Worst Pips: {names[worst_approach]} ({totals[worst_approach]['pips']:+,.0f} pips)")
    print(f"Baseline Pips: {totals['baseline']['pips']:+,.0f}")
    
    print("\n" + "="*70)

if __name__ == '__main__':
    main()
