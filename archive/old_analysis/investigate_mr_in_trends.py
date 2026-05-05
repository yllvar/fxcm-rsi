#!/usr/bin/env python3
"""
INVESTIGATION: How to capture LONG trades during uptrends when swing_lows are too far?

Tests multiple approaches to detect if any can catch entries when MR (35pip) misses.
"""
import pandas as pd, numpy as np, warnings
warnings.filterwarnings('ignore')
PIP=0.01; LA=6; TP=20; SL_MIN=25

PAIRS = ['EUR/JPY','GBP/JPY','AUD/JPY']
PATHS = {'EUR/JPY':'data/EURJPY/EURJPY240.csv','GBP/JPY':'data/GBPJPY/GBPJPY240.csv','AUD/JPY':'data/AUDJPY/AUDJPY240.csv'}

def load_h4(p):
    d=pd.read_csv(PATHS[p],sep='\t',header=None,names=['Date','O','H','L','C','V'],parse_dates=['Date'])
    d.set_index('Date',inplace=True); d.sort_index(inplace=True); return d

def detect_3bar(df):
    df['IsSH']=False;df['IsSL']=False;df['SwH']=np.nan;df['SwL']=np.nan
    for i in range(3,len(df)-3):
        if all(df['H'].iloc[i]>df['H'].iloc[i-j] for j in range(1,4)) and \
           all(df['H'].iloc[i]>df['H'].iloc[i+j] for j in range(1,4)):
            df.iloc[i,df.columns.get_loc('IsSH')]=True;df.iloc[i,df.columns.get_loc('SwH')]=df['H'].iloc[i]
        if all(df['L'].iloc[i]<df['L'].iloc[i-j] for j in range(1,4)) and \
           all(df['L'].iloc[i]<df['L'].iloc[i+j] for j in range(1,4)):
            df.iloc[i,df.columns.get_loc('IsSL')]=True;df.iloc[i,df.columns.get_loc('SwL')]=df['L'].iloc[i]
    return df

def add_atr(df):
    tr=pd.concat([df['H']-df['L'],abs(df['H']-df['C'].shift()),abs(df['L']-df['C'].shift())],axis=1).max(axis=1)
    df['ATR14']=tr.rolling(14).mean(); return df

def sim_trade(df, entry_method, threshold=35):
    """Simulate trades for a given entry method. Returns WR and avg distance."""
    results = []; dists = []
    for i in range(40, len(df)-LA):
        bar = df.iloc[i]; price = bar['C']
        sl_p = max(df['ATR14'].iloc[i-1]/PIP*1.5,SL_MIN) if pd.notna(df['ATR14'].iloc[i-1]) else SL_MIN
        
        if entry_method == 'mr_h4_low':
            # MR LONG at H4 swing_low (current method)
            window = df.iloc[i-20:i]
            wl = window[window['IsSL']==True]['SwL']
            if len(wl)==0: continue
            nl = min(wl, key=lambda x: abs(price-x))
            dl = abs(price-nl)/PIP
            if dl > threshold: continue
            entry = nl; tp = entry+(TP*PIP); sl = entry-(sl_p*PIP)
            fut = df.iloc[i+1:i+1+LA]
            if len(fut)>=LA:
                win=False
                for _,r in fut.iterrows():
                    if sl>=r['L'] and not (tp<=r['H']):break
                    if tp<=r['H']:win=True;break
                results.append(win); dists.append(dl)
        
        elif entry_method == 'breakout_high':
            # Trend-following: LONG when price breaks above recent swing_high
            window = df.iloc[i-10:i]
            wh = window[window['IsSH']==True]['SwH']
            if len(wh)==0: continue
            recent_sh = wh.iloc[-1]
            if price <= recent_sh: continue  # not a breakout
            dist = (price - recent_sh)/PIP
            if dist > 35: continue  # too far past
            entry = recent_sh  # Enter at the broken level
            tp = entry+(TP*PIP); sl = entry-(sl_p*PIP)
            fut = df.iloc[i+1:i+1+LA]
            if len(fut)>=LA:
                win=False
                for _,r in fut.iterrows():
                    if sl>=r['L'] and not (tp<=r['H']):break
                    if tp<=r['H']:win=True;break
                results.append(win); dists.append(dist)
        
        elif entry_method == 'market_buy_uptrend':
            # Trend-following: Market buy when price > 6-bar high (momentum)
            recent = df.tail(6)
            high_6 = recent['H'].iloc[:-1].max() if len(recent)>1 else recent['H'].iloc[0]
            if price <= high_6: continue
            entry = price  # Market entry
            tp = entry+(TP*PIP); sl = entry-(sl_p*PIP)
            fut = df.iloc[i+1:i+1+LA]
            if len(fut)>=LA:
                win=False
                for _,r in fut.iterrows():
                    if sl>=r['L'] and not (tp<=r['H']):break
                    if tp<=r['H']:win=True;break
                results.append(win); dists.append(0)
    
    return results, dists

print("="*70)
print("INVESTIGATION: How to catch LONG trades during uptrends")
print("="*70)

methods = [
    ('mr_h4_low', 'MR LONG at H4 swing_low (current)'),
    ('breakout_high', 'Breakout above H4 swing_high'),
    ('market_buy_uptrend', 'Market buy above 6-bar high'),
]

for method_id, method_desc in methods:
    print(f"\n--- {method_desc} ---")
    print(f"{'Pair':<12} {'Trades':<8} {'WR%':<8} {'AvgDist':<8}")
    print("-"*40)
    tt=0; tw=0
    for p in PAIRS:
        df = add_atr(detect_3bar(load_h4(p)))
        r,d = sim_trade(df, method_id, 35)
        if r:
            wr=sum(r)/len(r)*100; ad=np.mean(d) if d else 0
            print(f"{p:<12} {len(r):<8} {wr:<8.1f} {ad:<8.1f}")
            tt+=len(r); tw+=sum(r)
    if tt>0:
        print(f"{'TOTAL':<12} {tt:<8} {tw/tt*100:<8.1f}")

print("\nDone")
