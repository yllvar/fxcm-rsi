#!/usr/bin/env python3
"""
M1 Strategy Quick Test - Efficient Version
"""

import pandas as pd
import numpy as np
import json
import os

PAIRS = ['EURJPY', 'GBPJPY', 'AUDJPY', 'NZDUSD', 'USDCHF']
PAIRS_CONFIG = {
    'EURJPY': 0.01, 'GBPJPY': 0.01, 'AUDJPY': 0.01, 'NZDUSD': 0.0001, 'USDCHF': 0.0001
}
TP, SL = 30, 10
YEARS = 16


def load_data(inst):
    f = f'data/{inst}/{inst}1.csv'
    if not os.path.exists(f): return None
    df = pd.read_csv(f, sep='\t', header=None, names=['datetime','open','high','low','close','volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df = df[(df.index >= '2010-01-01') & (df.index <= '2026-12-31')]
    return df


def test_strategy(inst, strat_func):
    df = load_data(inst)
    if df is None: return None
    
    pm = PAIRS_CONFIG[inst]
    df = strat_func(df)
    
    results = []
    for i in range(50, len(df)-5):
        signal = df.iloc[i].get('signal')
        if pd.isna(signal): continue
        
        direction = 1 if signal == 1 else -1
        entry = df.iloc[i]['close']
        tp = entry + TP * pm * direction
        sl = entry - SL * pm * direction
        
        future = df.iloc[i+1:i+28801]['close']
        if direction == 1:
            hit_tp = (future >= tp).any()
            hit_sl = (future <= sl).any()
        else:
            hit_tp = (future <= tp).any()
            hit_sl = (future >= sl).any()
        
        if hit_tp and not hit_sl:
            results.append(TP)
        elif hit_sl:
            results.append(-SL)
        elif hit_tp:
            results.append(TP)
    
    if not results: return None
    return {'trades': len(results), 'wins': sum(1 for r in results if r > 0), 'pips': sum(results)}


def make_rsi_reversal():
    def strat(df):
        delta = df['close'].diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        
        prev_rsi = df['rsi'].shift(1)
        df['signal'] = np.where((df['rsi'] < 25) & (prev_rsi >= 25), 1,
                       np.where((df['rsi'] > 75) & (prev_rsi <= 75), -1, np.nan))
        return df
    return strat


def make_ma(fast, slow):
    def strat(df):
        df[f'ma{fast}'] = df['close'].rolling(fast).mean()
        df[f'ma{slow}'] = df['close'].rolling(slow).mean()
        prev_fast = df[f'ma{fast}'].shift(1)
        prev_slow = df[f'ma{slow}'].shift(1)
        df['signal'] = np.where((df[f'ma{fast}'] > df[f'ma{slow}']) & (prev_fast <= prev_slow), 1,
                       np.where((df[f'ma{fast}'] < df[f'ma{slow}']) & (prev_fast >= prev_slow), -1, np.nan))
        return df
    return strat


def make_rsi_trend():
    def strat(df):
        delta = df['close'].diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        
        prev_rsi = df['rsi'].shift(1)
        df['signal'] = np.where((df['rsi'] > 50) & (prev_rsi <= 50), 1,
                       np.where((df['rsi'] < 50) & (prev_rsi >= 50), -1, np.nan))
        return df
    return strat


strategies = [
    ('RSI Rev 25/75 (baseline)', make_rsi_reversal()),
    ('MA 10/50', make_ma(10, 50)),
    ('MA 10/100', make_ma(10, 100)),
    ('MA 20/50', make_ma(20, 50)),
    ('MA 20/100', make_ma(20, 100)),
    ('MA 20/200', make_ma(20, 200)),
    ('MA 50/200', make_ma(50, 200)),
    ('RSI Trend >50', make_rsi_trend()),
]

print("Running M1 Strategy Tests...")
print("="*70)

results = []
for sname, strat in strategies:
    total_trades = 0
    total_wins = 0
    total_pips = 0
    
    for inst in PAIRS:
        r = test_strategy(inst, strat)
        if r:
            total_trades += r['trades']
            total_wins += r['wins']
            total_pips += r['pips']
    
    avg_pips = total_pips / total_trades if total_trades else 0
    win_rate = total_wins / total_trades * 100 if total_trades else 0
    tpm = total_trades / YEARS / 12
    
    results.append({
        'name': sname,
        'trades': total_trades,
        'win_rate': win_rate,
        'avg_pips': avg_pips,
        'trades_per_month': tpm
    })
    print(f"  {sname}: {total_trades} trades, {win_rate:.1f}% WR, {avg_pips:.2f} avg pips, {tpm:.1f}/mo")

results.sort(key=lambda x: x['avg_pips'], reverse=True)

print("\n" + "="*85)
print("M1 STRATEGY RESULTS (Sorted by Avg Pips)")
print("="*85)
print(f"{'Strategy':<22} {'Trades':>8} {'WR%':>8} {'Avg':>8} {'TPM':>8}")
print("-"*85)
for r in results:
    print(f"{r['name']:<22} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['avg_pips']:>8.2f} {r['trades_per_month']:>7.1f}")
print("="*85)

# Save
with open('results/m1_strategies.json', 'w') as f:
    json.dump(results, f, indent=2)

print("\n*** TOP STRATEGY ***")
print(f"{results[0]['name']}: {results[0]['avg_pips']:.2f} avg pips per trade")
print(f"Expected monthly: {results[0]['trades_per_month']:.1f} trades x {results[0]['avg_pips']:.2f} = {results[0]['trades_per_month']*results[0]['avg_pips']:.1f} pips/month")