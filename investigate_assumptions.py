#!/usr/bin/env python3
"""
INVESTIGATION: Are the current strategy's assumptions valid?

Tests each assumption independently on 16 years of data.
Reports honest results — if something doesn't work, it says so.
"""
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

PIP = 0.01
LOOKAHEAD_BARS = 6  # 6 H4 bars = 24 hours
TP_PIPS = 20
SL_PIPS = 25  # minimum SL

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
FILES = {
    'EUR/JPY': 'data/EURJPY/EURJPY240.csv',
    'GBP/JPY': 'data/GBPJPY/GBPJPY240.csv',
    'AUD/JPY': 'data/AUDJPY/AUDJPY240.csv',
}

def load(pair):
    df = pd.read_csv(FILES[pair], sep='\t', header=None,
                     names=['Date','Open','High','Low','Close','Volume'],
                     parse_dates=['Date'])
    df.set_index('Date', inplace=True)
    df.sort_index(inplace=True)
    return df

def calc_rsi(series, period=14):
    d = series.diff()
    g = d.where(d > 0, 0).rolling(period).mean()
    l = (-d.where(d < 0, 0)).rolling(period).mean()
    rs = g / l
    return 100 - (100 / (1 + rs))

def calc_adx(df, period=14):
    h, l, c = df['High'], df['Low'], df['Close']
    tr = pd.concat([h-l, abs(h-c.shift()), abs(l-c.shift())], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    up = h - h.shift()
    dn = l.shift() - l
    pdm = up.where((up > dn) & (up > 0), 0)
    mdm = dn.where((dn > up) & (dn > 0), 0)
    pdi = 100 * (pdm.rolling(period).mean() / atr)
    mdi = 100 * (mdm.rolling(period).mean() / atr)
    dx = 100 * abs(pdi - mdi) / (pdi + mdi)
    adx = dx.rolling(period).mean()
    return adx, pdi, mdi, atr

def detect_swing(df, lookback=3):
    df['IsSH'] = False
    df['IsSL'] = False
    df['SwH'] = np.nan
    df['SwL'] = np.nan
    for i in range(lookback, len(df) - lookback):
        if all(df['High'].iloc[i] > df['High'].iloc[i-j] for j in range(1, lookback+1)) and \
           all(df['High'].iloc[i] > df['High'].iloc[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('IsSH')] = True
            df.iloc[i, df.columns.get_loc('SwH')] = df['High'].iloc[i]
        if all(df['Low'].iloc[i] < df['Low'].iloc[i-j] for j in range(1, lookback+1)) and \
           all(df['Low'].iloc[i] < df['Low'].iloc[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('IsSL')] = True
            df.iloc[i, df.columns.get_loc('SwL')] = df['Low'].iloc[i]
    return df

def test_breakout_continuation(df, direction='SHORT'):
    """
    Assumption: When price breaks a swing level, it continues +20 pips.
    Test: Enter at swing level. Does TP hit before SL within 24h?
    """
    results = []
    for i in range(30, len(df) - LOOKAHEAD_BARS):
        bar = df.iloc[i]
        if direction == 'SHORT' and not bar['IsSL']:
            continue
        elif direction == 'LONG' and not bar['IsSH']:
            continue
        
        if direction == 'SHORT':
            entry_level = bar['SwL']
            tp = entry_level - (TP_PIPS * PIP)
            sl = entry_level + (SL_PIPS * PIP)
        else:
            entry_level = bar['SwH']
            tp = entry_level + (TP_PIPS * PIP)
            sl = entry_level - (SL_PIPS * PIP)
        
        future = df.iloc[i+1:i+1+LOOKAHEAD_BARS]
        if len(future) < LOOKAHEAD_BARS:
            continue
        
        tp_hit_before_sl = False
        for _, row in future.iterrows():
            h, l = row['High'], row['Low']
            tp_hit = (tp <= h) if direction == 'LONG' else (tp >= l)
            sl_hit = (sl >= l) if direction == 'LONG' else (sl <= h)
            if sl_hit and not tp_hit:
                break
            if tp_hit:
                tp_hit_before_sl = True
                break
        
        results.append(tp_hit_before_sl)
    
    return results

def test_swing_bounce(df, lookback=20, threshold_pips=35, direction='LONG'):
    """
    Assumption: When price is near a swing level, it bounces +20 pips.
    Test: Enter at swing level. Does TP hit before SL within 24h?
    """
    results = []
    
    for i in range(30, len(df) - LOOKAHEAD_BARS):
        bar = df.iloc[i]
        val = bar['Low'] if direction == 'LONG' else bar['High']
        
        lookback_window = df.iloc[i-lookback:i]
        
        if direction == 'LONG':
            swings = lookback_window[lookback_window['IsSL'] == True]['SwL']
            if len(swings) == 0:
                continue
            nearest_swing = swings.iloc[-1]
            distance = abs(val - nearest_swing) / PIP
            entry = nearest_swing
            tp = entry + (TP_PIPS * PIP)
            sl = entry - (SL_PIPS * PIP)
        else:
            swings = lookback_window[lookback_window['IsSH'] == True]['SwH']
            if len(swings) == 0:
                continue
            nearest_swing = swings.iloc[-1]
            distance = abs(nearest_swing - val) / PIP
            entry = nearest_swing
            tp = entry - (TP_PIPS * PIP)
            sl = entry + (SL_PIPS * PIP)
        
        if distance > threshold_pips:
            continue
        
        future = df.iloc[i+1:i+1+LOOKAHEAD_BARS]
        if len(future) < LOOKAHEAD_BARS:
            continue
        
        tp_hit_before_sl = False
        for _, row in future.iterrows():
            h, l = row['High'], row['Low']
            tp_hit = (tp <= h) if direction == 'LONG' else (tp >= l)
            sl_hit = (sl >= l) if direction == 'LONG' else (sl <= h)
            if sl_hit and not tp_hit:
                tp_hit_before_sl = False
                break
            if tp_hit:
                tp_hit_before_sl = True
                break
        
        results.append(tp_hit_before_sl)
    
    return results

def test_rsi_filter(df_h4, df_h1, direction='LONG'):
    """
    Assumption: RSI > 40 (LONG) / RSI < 60 (SHORT) improves entry accuracy.
    Test: Bounce from swing level with RSI condition vs without. TP vs SL.
    """
    rsi = calc_rsi(df_h1['Close'], 14)
    df_h1['RSI'] = rsi
    
    df_h4['H1_RSI'] = np.nan
    for i in range(1, len(df_h4)):
        h4_time = df_h4.index[i]
        h1_before = df_h1[df_h1.index <= h4_time]
        if len(h1_before) > 0:
            df_h4.iloc[i, df_h4.columns.get_loc('H1_RSI')] = h1_before['RSI'].iloc[-1]
    
    results_cond = []
    results_nocond = []
    
    for i in range(40, len(df_h4) - LOOKAHEAD_BARS):
        bar = df_h4.iloc[i]
        rsi_val = bar['H1_RSI']
        if pd.isna(rsi_val):
            continue
        
        val = bar['Low'] if direction == 'LONG' else bar['High']
        
        lookback_window = df_h4.iloc[i-20:i]
        if direction == 'LONG':
            swings = lookback_window[lookback_window['IsSL'] == True]['SwL']
            if len(swings) == 0:
                continue
            entry = swings.iloc[-1]
            distance = abs(val - entry) / PIP
            tp = entry + (TP_PIPS * PIP)
            sl = entry - (SL_PIPS * PIP)
            cond_met = rsi_val > 40
        else:
            swings = lookback_window[lookback_window['IsSH'] == True]['SwH']
            if len(swings) == 0:
                continue
            entry = swings.iloc[-1]
            distance = abs(entry - val) / PIP
            tp = entry - (TP_PIPS * PIP)
            sl = entry + (SL_PIPS * PIP)
            cond_met = rsi_val < 60
        
        if distance > 35:
            continue
        
        future = df_h4.iloc[i+1:i+1+LOOKAHEAD_BARS]
        if len(future) < LOOKAHEAD_BARS:
            continue
        
        tp_hit_before_sl = False
        for _, row in future.iterrows():
            h, l = row['High'], row['Low']
            tp_hit = (tp <= h) if direction == 'LONG' else (tp >= l)
            sl_hit = (sl >= l) if direction == 'LONG' else (sl <= h)
            if sl_hit and not tp_hit:
                break
            if tp_hit:
                tp_hit_before_sl = True
                break
        
        if cond_met:
            results_cond.append(tp_hit_before_sl)
        else:
            results_nocond.append(tp_hit_before_sl)
    
    return results_cond, results_nocond

def test_di_filter(df, direction='LONG'):
    """
    Assumption: DI filter improves breakout accuracy.
    Test: Breakout WITH DI alignment vs WITHOUT DI alignment. TP vs SL.
    """
    adx, pdi, mdi, atr = calc_adx(df)
    
    results_cond = []
    results_nocond = []
    
    for i in range(40, len(df) - LOOKAHEAD_BARS):
        if pd.isna(adx.iloc[i]):
            continue
        
        di_cond = (pdi.iloc[i] > mdi.iloc[i]) if direction == 'LONG' else (mdi.iloc[i] > pdi.iloc[i])
        
        bar = df.iloc[i]
        if direction == 'LONG':
            if not bar['IsSH']:
                continue
            entry = bar['SwH']
            tp = entry + (TP_PIPS * PIP)
            sl = entry - (SL_PIPS * PIP)
        else:
            if not bar['IsSL']:
                continue
            entry = bar['SwL']
            tp = entry - (TP_PIPS * PIP)
            sl = entry + (SL_PIPS * PIP)
        
        future = df.iloc[i+1:i+1+LOOKAHEAD_BARS]
        if len(future) < LOOKAHEAD_BARS:
            continue
        
        tp_hit_before_sl = False
        for _, row in future.iterrows():
            h, l = row['High'], row['Low']
            tp_hit = (tp <= h) if direction == 'LONG' else (tp >= l)
            sl_hit = (sl >= l) if direction == 'LONG' else (sl <= h)
            if sl_hit and not tp_hit:
                break
            if tp_hit:
                tp_hit_before_sl = True
                break
        
        if di_cond:
            results_cond.append(tp_hit_before_sl)
        else:
            results_nocond.append(tp_hit_before_sl)
    
    return results_cond, results_nocond

def calc_wr(results):
    if len(results) == 0:
        return 0, 0
    wins = sum(1 for r in results if r)
    return wins / len(results) * 100, len(results)

def print_section(title):
    print(f"\n{'='*75}")
    print(f"  {title}")
    print(f"{'='*75}")

def main():
    print("Loading 16 years of data...")
    pair_data = {}
    for pair in PAIRS:
        h4 = load(pair)
        h4 = detect_swing(h4, 3)
        # Load H1 for RSI tests
        pair_code = pair.replace('/', '')
        h1_file = f"data/{pair_code}/{pair_code}-H1.csv"
        h1 = pd.read_csv(h1_file, sep='\t', header=None,
                        names=['Date','Open','High','Low','Close','Volume'],
                        parse_dates=['Date'])
        h1.set_index('Date', inplace=True)
        h1.sort_index(inplace=True)
        pair_data[pair] = {'h4': h4, 'h1': h1}
        print(f"  {pair}: H4={len(h4)} bars ({h4.index[0].strftime('%Y-%m-%d')} → {h4.index[-1].strftime('%Y-%m-%d')})")
    
    # ================
    # ASSUMPTION 1: BREAKOUT CONTINUATION
    # ================
    print_section("ASSUMPTION 1: Breakout → continuation of +20 pips")
    print(f"{'Pair':<12} {'Direction':<10} {'WR%':<8} {'Count':<8} {'Avg Move':<10} {'Verdict':<12}")
    print(f"{'-'*60}")
    
    for pair in PAIRS:
        df = pair_data[pair]['h4']
        
        for direction in ['SHORT', 'LONG']:
            results = test_breakout_continuation(df, direction)
            wr, count = calc_wr(results)
            
            if count > 100:
                if wr > 55:
                    verdict = "✅ WORKS"
                elif wr > 50:
                    verdict = "⚠️  WEAK"
                else:
                    verdict = "❌ FAILS"
            else:
                verdict = "❌ NO DATA"
            
            print(f"{pair:<12} {direction:<10} {wr:<8.1f} {count:<8} {'-':<10} {verdict:<12}")
    
    # ================
    # ASSUMPTION 2: SWING BOUNCE → REVERSAL
    # ================
    print_section("ASSUMPTION 2: Swing bounce → +20 pips reversal")
    
    for threshold in [5, 15, 35]:
        print(f"\n  Threshold: {threshold} pips from swing level")
        print(f"{'Pair':<12} {'Direction':<10} {'WR%':<8} {'Count':<8} {'Avg Move':<10} {'Verdict':<12}")
        print(f"{'-'*60}")
        
        for pair in PAIRS:
            df = pair_data[pair]['h4']
            
            for direction in ['LONG', 'SHORT']:
                results = test_swing_bounce(df, lookback=20, threshold_pips=threshold, direction=direction)
                wr, count = calc_wr(results)
                
                if count > 100:
                    if wr > 55:
                        verdict = "✅ WORKS"
                    elif wr > 50:
                        verdict = "⚠️  WEAK"
                    else:
                        verdict = "❌ FAILS"
                else:
                    verdict = "❌ NO DATA"
                
                print(f"{pair:<12} {direction:<10} {wr:<8.1f} {count:<8} {'-':<10} {verdict:<12}")
    
    # ================
    # ASSUMPTION 3: RSI FILTER
    # ================
    print_section("ASSUMPTION 3: RSI filter improves entry accuracy")
    print(f"{'Pair':<12} {'Direction':<10} {'Cond WR%':<10} {'Cond Ct':<8} {'NoCond WR%':<10} {'NoCond Ct':<8} {'Diff':<8} {'Verdict':<12}")
    print(f"{'-'*75}")
    
    for pair in PAIRS:
        df_h4 = pair_data[pair]['h4']
        df_h1 = pair_data[pair]['h1']
        
        for direction in ['LONG', 'SHORT']:
            cond, nocond = test_rsi_filter(df_h4, df_h1, direction)
            wr_cond, ct_cond = calc_wr(cond)
            wr_nocond, ct_nocond = calc_wr(nocond)
            diff = wr_cond - wr_nocond
            
            if ct_cond > 100 and ct_nocond > 100:
                if diff > 3:
                    verdict = "✅ HELPS"
                elif diff > 0:
                    verdict = "⚠️  TINY"
                elif diff > -3:
                    verdict = "⚠️  NEGLIGIBLE"
                else:
                    verdict = "❌ HARMS"
            else:
                verdict = "❌ NO DATA"
            
            print(f"{pair:<12} {direction:<10} {wr_cond:<10.1f} {ct_cond:<8} {wr_nocond:<10.1f} {ct_nocond:<8} {diff:<+8.1f} {verdict:<12}")
    
    # ================
    # ASSUMPTION 4: DI FILTER
    # ================
    print_section("ASSUMPTION 4: DI filter improves breakout accuracy")
    print(f"{'Pair':<12} {'Direction':<10} {'DI Match WR':<12} {'DI Match Ct':<10} {'DI Not WR':<10} {'DI Not Ct':<8} {'Diff':<8} {'Verdict':<12}")
    print(f"{'-'*80}")
    
    for pair in PAIRS:
        df = pair_data[pair]['h4']
        
        for direction in ['LONG', 'SHORT']:
            cond, nocond = test_di_filter(df, direction)
            wr_cond, ct_cond = calc_wr(cond)
            wr_nocond, ct_nocond = calc_wr(nocond)
            diff = wr_cond - wr_nocond
            
            if ct_cond > 100 and ct_nocond > 100:
                if diff > 3:
                    verdict = "✅ HELPS"
                elif diff > 0:
                    verdict = "⚠️  TINY"
                elif diff > -3:
                    verdict = "⚠️  NEGLIGIBLE"
                else:
                    verdict = "❌ HARMS"
            else:
                verdict = "❌ NO DATA"
            
            print(f"{pair:<12} {direction:<10} {wr_cond:<12.1f} {ct_cond:<10} {wr_nocond:<10.1f} {ct_nocond:<8} {diff:<+8.1f} {verdict:<12}")
    
    # ================
    # SUMMARY
    # ================
    print_section("SUMMARY")
    print("If ALL assumptions fail → current strategy has no edge.")
    print("If SOME assumptions hold → strip the strategy to only those components.")
    print("Random entry baseline: ~50% WR for +20 pip moves in 24h.")
    print()

if __name__ == '__main__':
    main()
