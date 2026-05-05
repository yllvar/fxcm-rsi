#!/usr/bin/env python3
"""
Test 5 entry methods against 16 years of data.
NO opinions. NO recommendations. Just numbers.
Tests each method independently and reports WR.
"""
import pandas as pd, numpy as np, warnings
warnings.filterwarnings('ignore')

PIP = 0.01; LA = 6  # lookahead bars (24h)
TP = 20; SL_MIN = 25

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
FILES = {'EUR/JPY': 'data/EURJPY/EURJPY240.csv', 'GBP/JPY': 'data/GBPJPY/GBPJPY240.csv', 'AUD/JPY': 'data/AUDJPY/AUDJPY240.csv'}

def load(p):
    d = pd.read_csv(FILES[p], sep='\t', header=None, names=['Date','O','H','L','C','V'], parse_dates=['Date'])
    d.set_index('Date',inplace=True); d.sort_index(inplace=True); return d

def detect_strict(df):
    """3-bar lookback swing detection (same as live code)."""
    df['IsSH']=False; df['IsSL']=False; df['SwH']=np.nan; df['SwL']=np.nan
    for i in range(3, len(df)-3):
        if all(df['H'].iloc[i]>df['H'].iloc[i-j] for j in range(1,4)) and \
           all(df['H'].iloc[i]>df['H'].iloc[i+j] for j in range(1,4)):
            df.iloc[i,df.columns.get_loc('IsSH')]=True; df.iloc[i,df.columns.get_loc('SwH')]=df['H'].iloc[i]
        if all(df['L'].iloc[i]<df['L'].iloc[i-j] for j in range(1,4)) and \
           all(df['L'].iloc[i]<df['L'].iloc[i+j] for j in range(1,4)):
            df.iloc[i,df.columns.get_loc('IsSL')]=True; df.iloc[i,df.columns.get_loc('SwL')]=df['L'].iloc[i]
    return df

def get_simple_peaks(recent):
    """Simple peak detection (lookback=1)."""
    highs = []
    lows = []
    for i in range(1, len(recent)-1):
        if recent['H'].iloc[i]>recent['H'].iloc[i-1] and recent['H'].iloc[i]>=recent['H'].iloc[i+1]:
            highs.append(recent['H'].iloc[i])
        if recent['L'].iloc[i]<recent['L'].iloc[i-1] and recent['L'].iloc[i]<=recent['L'].iloc[i+1]:
            lows.append(recent['L'].iloc[i])
    return highs, lows

def simulate_entry(df, entry_method='baseline', threshold=35):
    """
    Run simulation for one entry method across the entire dataframe.
    Returns list of True/False for each trade (True = TP hit before SL).
    
    entry_method:
      'baseline'  — LIMIT at strict 3-bar swing level (current live code-ish)
      'option1'   — MARKET at close of signal bar
      'option2'   — LIMIT at 30% distance from price toward swing level
      'option4'   — 50% MARKET + 50% LIMIT (average entry)
      'option5'   — LIMIT at strict 3-bar swing level (same as baseline but 
                     using 3-bar flag instead of simple peak)
    """
    results = []
    
    for i in range(30, len(df)-LA):
        bar = df.iloc[i]
        window = df.iloc[i-20:i]
        
        if entry_method == 'option5':
            # Use strict 3-bar swings
            swings_h = window[window['IsSH']==True]['SwH']
            swings_l = window[window['IsSL']==True]['SwL']
        else:
            # Use simple peaks (baseline)
            sh, sl = get_simple_peaks(window)
            swings_h = pd.Series(sh)
            swings_l = pd.Series(sl)
        
        # SHORT check
        if len(swings_h) > 0:
            nearest_h = min(swings_h, key=lambda x: abs(bar['C'] - x)) if entry_method != 'option2' else \
                       min(swings_h, key=lambda x: abs(bar['C'] - x))
            
            if entry_method == 'option5':
                idx = (swings_h - nearest_h).abs().idxmin() if len(swings_h) > 0 else None
                if idx is not None:
                    nearest_h = swings_h.loc[idx]
            
            dist_h = abs(bar['C'] - nearest_h) / PIP if nearest_h is not None else 999
            
            if dist_h <= threshold:
                # Determine entry price based on method
                if entry_method == 'baseline' or entry_method == 'option5':
                    entry = nearest_h  # LIMIT at swing level
                elif entry_method == 'option1':
                    entry = bar['C']  # MARKET at close
                elif entry_method == 'option2':
                    # Entry at 30% of distance from price toward swing
                    # For SHORT: current_price - 30% * distance = entry further from swing, closer to price
                    if bar['C'] > nearest_h:  # price above swing_high (normal SHORT)
                        entry = bar['C'] - (dist_h * PIP * 0.3)
                    else:  # price below swing_high (unusual)
                        entry = bar['C']
                elif entry_method == 'option4':
                    entry = (bar['C'] + nearest_h) / 2  # 50% MARKET + 50% LIMIT
                
                tp = entry - (TP * PIP)
                # SL based on ATR (approximate)
                atr = pd.concat([df['H']-df['L'], abs(df['H']-df['C'].shift()), abs(df['L']-df['C'].shift())], axis=1).max(axis=1)
                sl_pips = max(atr.rolling(14).mean().iloc[i-1] / PIP * 1.5, SL_MIN) if i > 14 else SL_MIN
                sl = entry + (sl_pips * PIP)
                
                fut = df.iloc[i+1:i+1+LA]
                if len(fut) >= LA:
                    win = False
                    for _, r in fut.iterrows():
                        if sl <= r['H'] and not (tp >= r['L']): break
                        if tp >= r['L']: win = True; break
                    results.append(win)
        
        # LONG check
        if len(swings_l) > 0:
            nearest_l = min(swings_l, key=lambda x: abs(bar['C'] - x))
            dist_l = abs(bar['C'] - nearest_l) / PIP if nearest_l is not None else 999
            
            if dist_l <= threshold:
                if entry_method == 'baseline' or entry_method == 'option5':
                    entry = nearest_l
                elif entry_method == 'option1':
                    entry = bar['C']
                elif entry_method == 'option2':
                    if bar['C'] < nearest_l:  # price below swing_low
                        entry = bar['C'] + (dist_l * PIP * 0.3)
                    else:
                        entry = bar['C']
                elif entry_method == 'option4':
                    entry = (bar['C'] + nearest_l) / 2
                
                tp = entry + (TP * PIP)
                atr = pd.concat([df['H']-df['L'], abs(df['H']-df['C'].shift()), abs(df['L']-df['C'].shift())], axis=1).max(axis=1)
                sl_pips = max(atr.rolling(14).mean().iloc[i-1] / PIP * 1.5, SL_MIN) if i > 14 else SL_MIN
                sl = entry - (sl_pips * PIP)
                
                fut = df.iloc[i+1:i+1+LA]
                if len(fut) >= LA:
                    win = False
                    for _, r in fut.iterrows():
                        if sl >= r['L'] and not (tp <= r['H']): break
                        if tp <= r['H']: win = True; break
                    results.append(win)
    
    return results


print("=" * 75)
print("  ENTRY METHOD COMPARISON — 16 years of data")
print(f"  TP={TP}, SL=ATR-based (min {SL_MIN}), threshold=35 pips")
print("=" * 75)

methods = [
    ('baseline', 'LIMIT at simple-peak swing level (current)'),
    ('option5',  'LIMIT at strict 3-bar swing level'),
    ('option2',  'Entry at 30% distance toward swing'),
    ('option1',  'MARKET at current close'),
    ('option4',  '50% MARKET + 50% LIMIT (average entry)'),
]

header = f"{'Method':<10} {'Pair':<10} {'Trades':<8} {'WR%':<8} {'Wins':<6} {'Losses':<8}"
print(f"\n{header}")
print("-" * 55)

for method_id, method_desc in methods:
    for pair in PAIRS:
        df = load(pair)
        df = detect_strict(df)
        r = simulate_entry(df, entry_method=method_id, threshold=35)
        if r:
            wr = sum(r)/len(r)*100
            print(f"{method_id:<10} {pair:<10} {len(r):<8} {wr:<8.1f} {sum(r):<6} {len(r)-sum(r):<8}")
        else:
            print(f"{method_id:<10} {pair:<10} {'N/A':<8} {'N/A':<8} {'0':<6} {'0':<8}")
    print()

print("Done")
