#!/usr/bin/env python3
"""Find what conditions precede 20-pip moves"""
import sys, os, logging
sys.path.insert(0, os.path.dirname(__file__))
logging.basicConfig(level=logging.WARNING)

from live_trading_production import RSILiveTrader, PAIRS, PAIRS_CONFIG
import pandas as pd, numpy as np

t=RSILiveTrader(); t.connect()
data={}
for p in PAIRS:
    df=t.get_historical_data(p,'m1',days=1)
    if df is not None and len(df)>0: data[p]=df
t.disconnect()

for pair in PAIRS:
    df=data.get(pair)
    if df is None: continue
    pm=PAIRS_CONFIG[pair]['pip_mult']
    
    # For each bar, check if 20+ pip move happens in next 60 min
    # Record the conditions at that bar
    prints=0
    for i in range(60, len(df)-60):
        c=df['Close'].iloc[i]
        o=df['Open'].iloc[i]
        h=df['High'].iloc[i]
        l=df['Low'].iloc[i]
        
        fwd_high=df['High'].iloc[i+1:i+61].max()
        fwd_low=df['Low'].iloc[i+1:i+61].min()
        
        move_up=(fwd_high-c)/pm
        move_dn=(c-fwd_low)/pm
        
        if move_up>=20 or move_dn>=20:
            # This bar precedes a 20-pip move
            # What's special about it?
            dir='UP' if move_up>=20 else 'DN'
            sz=round(move_up if move_up>=20 else move_dn,0)
            
            if prints<10:
                # Check if price is near a recent swing
                past_high=df['High'].iloc[i-20:i].max()
                past_low=df['Low'].iloc[i-20:i].min()
                near_high=(past_high-c)/pm
                near_low=(c-past_low)/pm
                
                # Check RSI
                dl=df['Close'].diff()
                g=dl.where(dl>0,0).rolling(14).mean()
                l_=(-dl.where(dl<0,0)).rolling(14).mean()
                rsi=100-(100/(1+g/l_))
                rsi_val=rsi.iloc[i] if pd.notna(rsi.iloc[i]) else 0
                
                print(f"  {pair} | {df.index[i].strftime('%H:%M')} | {dir} {sz:.0f}p | Close={c:.3f} | RSI={rsi_val:.0f} | near_high={near_high:.0f}p | near_low={near_low:.0f}p")
                prints+=1
    print()
