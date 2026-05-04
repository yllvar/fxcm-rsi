#!/usr/bin/env python3
"""Walk-Forward v5.4 ATR - Fixed Version"""
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

print("="*50)
print("WALK-FORWARD: v5.4 ATR Validation")

PAIR = 'EURJPY'
h4 = pd.read_csv(f'data/{PAIR}/{PAIR}240.csv', sep='\t', 
                 names=['time','open','high','low','close','vol'],
                 header=None)
h4['time'] = pd.to_datetime(h4['time'], format='mixed', errors='coerce')
h4 = h4.dropna(subset=['time'])
h4 = h4.set_index('time').sort_index()
h4 = h4[['open','high','low','close']]

print(f"Loaded {len(h4)} bars ({h4.index[0].date()} to {h4.index[-1].date()})")

RSI_P, RSI_L, RSI_S = 14, 40, 60
SWING_LB, ENTRY_MAX, ATR_P = 3, 30, 14
TP_PIPS = 20

def calc_indicators(df):
    df = df.copy()
    d = df['close'].diff()
    g = d.where(d>0,0).rolling(RSI_P).mean()
    l = (-d.where(d<0,0)).rolling(RSI_P).mean()
    df['rsi'] = 100 - (100/(1+g/l))
    h, l, c = df['high'], df['low'], df['close']
    tr = pd.concat([h-l, abs(h-c.shift()), abs(l-c.shift())], axis=1).max(axis=1)
    df['atr'] = tr.rolling(ATR_P).mean()
    dm_p = h.diff().where(h.diff()>0, 0)
    dm_m = (-l.diff()).where((-l.diff())>0, 0)
    tr = pd.concat([h-l, abs(h-c.shift()), abs(l-c.shift())], axis=1).max(axis=1)
    atr = tr.rolling(ATR_P).mean()
    df['pdi'] = 100 * dm_p.rolling(ATR_P).mean() / atr
    df['mdi'] = 100 * dm_m.rolling(ATR_P).mean() / atr
    dx = 100 * abs(df['pdi']-df['mdi']) / (df['pdi']+df['mdi'])
    df['adx'] = dx.rolling(ATR_P).mean()
    df['sh'] = df['high'].rolling(50, center=True).max()
    df['sl'] = df['low'].rolling(50, center=True).min()
    return df

h4 = calc_indicators(h4)

# Rolling window - use integer indexing instead of dates
# 6 months = ~180 H4 bars (6*30*4/24*24 = ~720 per month, 6*30=180 bars for H4)
# H4 has ~4 bars/day * 30 days/month * 6 months = ~720 bars for train
# Test = 3 months = ~360 bars

train_bars = 700
test_bars = 350

results = []
period = 0
step = test_bars

while period * step + train_bars + test_bars <= len(h4):
    period += 1
    tr = h4.iloc[period*step:period*step+train_bars]
    te = h4.iloc[period*step+train_bars:period*step+train_bars+test_bars]
    
    if len(tr) < 50 or len(te) < 25:
        continue
    
    # Optimize on train
    best_params, best_pips = None, -9999
    for mult in [1.25, 1.5, 1.75]:
        for floor in [20, 25]:
            wins, pips_val = 0, 0
            t = 0
            for i in range(20, len(tr)-15, 15):
                row = tr.iloc[i-1]
                if pd.isna(row.get('adx')) or row.get('pdi',0) <= 0: continue
                r = row.get('rsi', 50)
                a = row.get('atr', 0)
                if pd.isna(r) or pd.isna(a) or a <= 0: continue
                price = tr.iloc[i]['close']
                sh = tr.iloc[:i]['sh'].max()
                sl = tr.iloc[:i]['sl'].min()
                if pd.isna(sh) or pd.isna(sl): continue
                
                sig = None
                if row['pdi'] > row['mdi'] and price > sh:
                    if (price-sh)/0.01 <= ENTRY_MAX and r > RSI_L: sig = 1
                elif row['mdi'] > row['pdi'] and price < sl:
                    if (sl-price)/0.01 <= ENTRY_MAX and r < RSI_S: sig = -1
                if sig is None: continue
                
                t += 1
                sl_dist = max(mult*a, floor*0.01)
                tp = price + (TP_PIPS*0.01*sig)
                slp = price - (sl_dist*sig)
                
                for j in range(i+1, min(i+30, len(tr))):
                    rbar = tr.iloc[j]
                    if sig > 0:
                        if rbar['high'] >= tp:
                            wins += 1
                            pips_val += TP_PIPS
                            break
                        elif rbar['low'] <= slp:
                            pips_val -= sl_dist/0.01
                            break
                    else:
                        if rbar['low'] <= tp:
                            wins += 1
                            pips_val += TP_PIPS
                            break
                        elif rbar['high'] >= slp:
                            pips_val -= sl_dist/0.01
                            break
            
            if t > 3 and pips_val > best_pips:
                best_pips = pips_val
                best_params = (mult, floor)
    
    if best_params is None:
        continue
    
    mult, floor = best_params
    
    # Test
    wins, pips_val = 0, 0
    t = 0
    for i in range(20, len(te)-15, 15):
        row = te.iloc[i-1]
        if pd.isna(row.get('adx')) or row.get('pdi',0) <= 0: continue
        r = row.get('rsi', 50)
        a = row.get('atr', 0)
        if pd.isna(r) or pd.isna(a) or a <= 0: continue
        price = te.iloc[i]['close']
        sh = te.iloc[:i]['sh'].max()
        sl = te.iloc[:i]['sl'].min()
        if pd.isna(sh) or pd.isna(sl): continue
        
        sig = None
        if row['pdi'] > row['mdi'] and price > sh:
            if (price-sh)/0.01 <= ENTRY_MAX and r > RSI_L: sig = 1
        elif row['mdi'] > row['pdi'] and price < sl:
            if (sl-price)/0.01 <= ENTRY_MAX and r < RSI_S: sig = -1
        if sig is None: continue
        
        t += 1
        sl_dist = max(mult*a, floor*0.01)
        tp = price + (TP_PIPS*0.01*sig)
        slp = price - (sl_dist*sig)
        
        for j in range(i+1, min(i+30, len(te))):
            rbar = te.iloc[j]
            if sig > 0:
                if rbar['high'] >= tp:
                    wins += 1
                    pips_val += TP_PIPS
                    break
                elif rbar['low'] <= slp:
                    pips_val -= sl_dist/0.01
                    break
            else:
                if rbar['low'] <= tp:
                    wins += 1
                    pips_val += TP_PIPS
                    break
                elif rbar['high'] >= slp:
                    pips_val -= sl_dist/0.01
                    break
    
    if t > 0:
        wr = wins/t*100
        print(f"Period {period}: {t}tr, {wr:.0f}%WR, {pips_val:+.0f}pips")
        results.append({'trades':t, 'wins':wins, 'pips':pips_val})
    
    if period >= 10:
        break

if not results:
    print("No results")
else:
    total = sum(r['trades'] for r in results)
    wins = sum(r['wins'] for r in results)
    pips = sum(r['pips'] for r in results)
    wr = wins/total*100 if total > 0 else 0
    print(f"\nAGGREGATE: {total} trades, {wr:.1f}%WR, {pips:+.0f}pips")
    print("STATUS:", "PASS" if wr >= 60 else "REVIEW")