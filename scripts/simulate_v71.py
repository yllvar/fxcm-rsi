#!/usr/bin/env python3
"""
simulate_v71.py — M15 Swing Optimization (v7.1)

3 tracks:
  1. Lowest Effective TF: M15 / M5 swings (with H1 RSI/trend/DI filters)
  2. Dynamic SL: SL = N x swing_range (min 10p)
  3. H1 Context Gate: block M15 breakouts against H1 swing trajectory

SimV3 — clean implementation following v71_M15_SWING_OPTIMIZATION.md
"""

import os, sys, json, time
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TRADING_DAYS = 30
WARMUP_H4 = 45
WARMUP_H1 = 35

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 1.5},
    'GBP/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 1.5},
    'AUD/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 5.0},
}

SL_PIPS = 20; TP_PIPS = 20
MEAN_REVERSION_THRESHOLD = 35.0
ADX_PERIOD = 14; RSI_PERIOD = 14; TREND_BAR_COUNT = 6; LIMIT_EXPIRY_HOURS = 2
M1_SWING_NOISE_FILTER_PIPS = 2.0

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results')
os.makedirs(OUTPUT_DIR, exist_ok=True)

def calc_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain / loss))
    return df

def calc_adx(df, period=14):
    high, low, close = df['High'], df['Low'], df['Close']
    plus_dm = high.diff(); minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > 0, 0); minus_dm = minus_dm.where(minus_dm > 0, 0)
    tr1 = high - low; tr2 = abs(high - close.shift()); tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['DI+'] = plus_di; df['DI-'] = minus_di
    return df

def swing_points(df, noise_filter_pips=None, pip_mult=0.01):
    df = df.copy()
    df['IsSwingHigh'] = False; df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan; df['SwingLow'] = np.nan
    for i in range(1, len(df)-1):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    if noise_filter_pips is not None:
        n = noise_filter_pips * pip_mult
        for i in range(1, len(df)-1):
            if df['IsSwingHigh'].iloc[i] and df['IsSwingHigh'].iloc[i-1] and abs(df['SwingHigh'].iloc[i] - df['SwingHigh'].iloc[i-1]) < n:
                df.iloc[i, df.columns.get_loc('IsSwingHigh')] = False; df.iloc[i, df.columns.get_loc('SwingHigh')] = np.nan
            if df['IsSwingLow'].iloc[i] and df['IsSwingLow'].iloc[i-1] and abs(df['SwingLow'].iloc[i] - df['SwingLow'].iloc[i-1]) < n:
                df.iloc[i, df.columns.get_loc('IsSwingLow')] = False; df.iloc[i, df.columns.get_loc('SwingLow')] = np.nan
    return df

def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument, timeframe=tf, date_from=now-timedelta(days=days), date_to=now)
    if hist is None or len(hist) == 0: return None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True); df = df.sort_index()
    old = {str(c): c for c in df.columns}
    for std in ['Open','High','Low','Close']:
        if 'Bid'+std in old: df[std] = df['Bid'+std]
        if 'Ask'+std in old: df['Ask'+std] = df['Ask'+std]
    return df

def fetch_all(fx):
    data = {}
    for pair in PAIRS:
        print(f"  {pair}: M1...", end=' ', flush=True); m1 = fetch(fx, pair, 'm1', TRADING_DAYS+5)
        print(f"H1...", end=' ', flush=True); h1 = fetch(fx, pair, 'H1', WARMUP_H1)
        print(f"H4...", end=' ', flush=True); h4 = fetch(fx, pair, 'H4', WARMUP_H4)
        data[pair] = {'M1':m1,'H1':h1,'H4':h4}
        print(f"  M1:{len(m1) if m1 is not None else 0} H1:{len(h1) if h1 is not None else 0} H4:{len(h4) if h4 is not None else 0}")
    return data

def resample_tf(m1, minutes):
    ohlc = m1.resample(f'{minutes}min', closed='left', label='left').agg({
        'Open':'first','High':'max','Low':'min','Close':'last',
    })
    ask = m1.resample(f'{minutes}min', closed='left', label='left').agg({
        'AskOpen':'first','AskHigh':'max','AskLow':'min','AskClose':'last',
    })
    for c in ['AskOpen','AskHigh','AskLow','AskClose']: ohlc[c] = ask[c]
    return ohlc.dropna()

def prep_swing(df_ohlc, noise_pips=None, pip_mult=0.01):
    if df_ohlc is None or len(df_ohlc) < 20: return None
    sw = swing_points(df_ohlc, noise_filter_pips=noise_pips, pip_mult=pip_mult)
    rec_h, rec_l, near_h, near_l = [], [], [], []
    for i in range(len(sw)):
        chunk = sw.iloc[:i+1]
        sh = chunk[chunk['IsSwingHigh']==True]; sl = chunk[chunk['IsSwingLow']==True]
        rec_h.append(sh.iloc[-1]['SwingHigh'] if len(sh)>0 else None)
        rec_l.append(sl.iloc[-1]['SwingLow'] if len(sl)>0 else None)
        pt = chunk['Close'].iloc[-1]
        if len(sh)>0: dh=abs(sh['SwingHigh']-pt); near_h.append(sh.loc[dh.idxmin(),'SwingHigh'])
        else: near_h.append(None)
        if len(sl)>0: dl=abs(sl['SwingLow']-pt); near_l.append(sl.loc[dl.idxmin(),'SwingLow'])
        else: near_l.append(None)
    sw['rec_high']=rec_h; sw['rec_low']=rec_l
    sw['near_high']=near_h; sw['near_low']=near_l
    return sw

def prep_h1(df_h1):
    if df_h1 is None or len(df_h1) < 30: return None
    df = df_h1.copy(); df = calc_rsi(df, RSI_PERIOD); sw = swing_points(df)
    rec_h, rec_l, near_h, near_l = [], [], [], []
    uptrends, downtrends = [], []
    prev_sh, prev_sl = [], []  # 2nd-to-last swing (for trajectory)
    for i in range(len(sw)):
        chunk = sw.iloc[:i+1]
        sh = chunk[chunk['IsSwingHigh']==True]; sl = chunk[chunk['IsSwingLow']==True]
        rec_h.append(sh.iloc[-1]['SwingHigh'] if len(sh)>0 else None)
        rec_l.append(sl.iloc[-1]['SwingLow'] if len(sl)>0 else None)
        prev_sh.append(sh.iloc[-2]['SwingHigh'] if len(sh)>=2 else None)
        prev_sl.append(sl.iloc[-2]['SwingLow'] if len(sl)>=2 else None)
        pt = chunk['Close'].iloc[-1]
        if len(sh)>0: dh=abs(sh['SwingHigh']-pt); near_h.append(sh.loc[dh.idxmin(),'SwingHigh'])
        else: near_h.append(None)
        if len(sl)>0: dl=abs(sl['SwingLow']-pt); near_l.append(sl.loc[dl.idxmin(),'SwingLow'])
        else: near_l.append(None)
        if i >= TREND_BAR_COUNT:
            closes = chunk.iloc[i-TREND_BAR_COUNT+1:i+1]['Close'].values
            above = sum(1 for c in closes[1:] if c > closes[0])
            uptrends.append(above>=4); downtrends.append(above<=2)
        else: uptrends.append(False); downtrends.append(False)
    df['near_high']=near_h; df['near_low']=near_l
    df['rec_high']=rec_h; df['rec_low']=rec_l
    df['prev_high']=prev_sh; df['prev_low']=prev_sl
    df['uptrend']=uptrends; df['downtrend']=downtrends
    return df

def prep_h4(df_h4):
    if df_h4 is None or len(df_h4) < 20: return None
    df = df_h4.copy(); df = calc_adx(df, ADX_PERIOD); return df

# --- Scenario Definitions ---
# (key, tf, entry_method, dynamic_sl_mult, h1_context_gate)
SCENARIO_DEFS = [
    ('H1_BASELINE', 'H1', 'LIMIT', None, False),
    ('M15_LIMIT', 'M15', 'LIMIT', None, False),
    ('M15_MARKET', 'M15', 'MARKET', None, False),
    ('M5_LIMIT', 'M5', 'LIMIT', None, False),
    ('M5_MARKET', 'M5', 'MARKET', None, False),
    ('M1_LIMIT', 'M1', 'LIMIT', None, False),
    ('M1_MARKET', 'M1', 'MARKET', None, False),
    ('M15_SL15', 'M15', 'LIMIT', 1.5, False),
    ('M15_SL20', 'M15', 'LIMIT', 2.0, False),
    ('M15_SL25', 'M15', 'LIMIT', 2.5, False),
    ('M15_SL30', 'M15', 'LIMIT', 3.0, False),
    ('M15_SL40', 'M15', 'LIMIT', 4.0, False),
    ('M15_GATE', 'M15', 'LIMIT', None, True),
]
ALL_KEYS = [s[0] for s in SCENARIO_DEFS]

class SimV3:
    def __init__(self, pair, m1, h1, h4):
        self.pair = pair
        self.m1 = m1
        cfg = PAIRS_CONFIG.get(pair, {})
        self.pip = cfg.get('pip_mult', 0.01)
        self.bc = cfg.get('breakout_conf_pips', 1.5)
        print(f"    Pre-compute H1...", flush=True); self.h1 = prep_h1(h1)
        print(f"    Pre-compute H4...", flush=True); self.h4 = prep_h4(h4)
        print(f"    Resample M15/M5/M1...", flush=True)
        self.m15 = resample_tf(m1, 15); self.m5 = resample_tf(m1, 5)
        self.m1_sw = prep_swing(m1, noise_pips=M1_SWING_NOISE_FILTER_PIPS, pip_mult=self.pip)
        print(f"    M15 swings...", flush=True)
        self.m15_sw = prep_swing(self.m15)
        print(f"    M5 swings...", flush=True)
        self.m5_sw = prep_swing(self.m5)

    def h1_at(self, t):
        if self.h1 is None: return None
        c = self.h1[self.h1.index <= t]
        if len(c) < TREND_BAR_COUNT + 5: return None
        return c.iloc[-1]

    def h4_di(self, t):
        if self.h4 is None: return None, None, False
        c = self.h4[self.h4.index <= t]
        if len(c) < 2: return None, None, False
        r = c.iloc[-1]
        dp = r.get('DI+', np.nan); dn = r.get('DI-', np.nan)
        if pd.isna(dp) or pd.isna(dn) or dp == 0 or dn == 0: return dp, dn, False
        return dp, dn, True

    def swing(self, tf, t):
        src = {'H1':self.h1,'M15':self.m15_sw,'M5':self.m5_sw,'M1':self.m1_sw}.get(tf)
        if src is None: return None, None, None, None
        c = src[src.index <= t]
        if len(c) < 5: return None, None, None, None
        r = c.iloc[-1]
        nh = r.get('near_high'); nl = r.get('near_low')
        rh = r.get('rec_high'); rl = r.get('rec_low')
        return nh, nl, rh, rl

    def swing_range_pips(self, t):
        """Swing range at time t (for dynamic SL)."""
        nh, nl, _, _ = self.swing('H1', t)
        if nh is None or nl is None: return None
        return abs(nh - nl) / self.pip

    def h1_trajectory(self, t):
        """Check H1 swing trajectory for context gate.
        Returns (highs_rising, lows_rising) or (None, None)."""
        if self.h1 is None: return None, None
        c = self.h1[self.h1.index <= t]
        if len(c) < 5: return None, None
        r = c.iloc[-1]
        rec_h = r.get('rec_high'); rec_l = r.get('rec_low')
        prev_h = r.get('prev_high'); prev_l = r.get('prev_low')
        if rec_h is None or prev_h is None or rec_l is None or prev_l is None:
            return None, None
        return (rec_h > prev_h, rec_l > prev_l)  # highs_rising, lows_rising

    def check_bo(self, row, h1r, dp, dn, dv, nh, nl):
        if nh is None or nl is None or h1r is None: return []
        bl = row.get('Low', row.get('BidLow', 0))
        bh = row.get('High', row.get('BidHigh', 0))
        if bl == 0: bl = row.get('BidLow', 0)
        if bh == 0: bh = row.get('BidHigh', 0)
        rsi, ut, dt = h1r.get('RSI', 50), h1r.get('uptrend', False), h1r.get('downtrend', False)
        out = []
        if nl is not None and not ut and bl < nl:
            d = abs(bl-nl)/self.pip
            if d >= self.bc and d <= MEAN_REVERSION_THRESHOLD and not pd.isna(rsi) and rsi < 60:
                out.append({'type':'BO_SHORT','swing':nl,'breach':float(bl),'dist':round(d,2)})
        if nh is not None and not dt and bh > nh:
            d = abs(bh-nh)/self.pip
            if d >= self.bc and d <= MEAN_REVERSION_THRESHOLD and not pd.isna(rsi) and rsi > 40:
                out.append({'type':'BO_LONG','swing':nh,'breach':float(bh),'dist':round(d,2)})
        return out

    def run(self):
        print(f"    Running {len(SCENARIO_DEFS)} scenarios...", flush=True)
        n = len(self.m1)
        st = {}
        for sd in SCENARIO_DEFS:
            key, tf, em, dsl, hcg = sd
            st[key] = {'state':'WAITING','pos':None,'lim':None,'sig':None,
                       'filled':0,'wins':0,'losses':0,'pips':0,
                       'maes':[],'mae_win':[],'mae_loss':[],
                       'bars':[],'sigs':[],'blocked':0,'hcg_blocked':0}

        dedup = {'H1':set(),'M15':set(),'M5':set(),'M1':set()}
        bkfn = {'H1':lambda t:int(t.timestamp()//3600), 'M15':lambda t:int(t.timestamp()//900),
                'M5':lambda t:int(t.timestamp()//300), 'M1':lambda t:int(t.timestamp()//60)}

        for idx, (t, row) in enumerate(self.m1.iterrows()):
            h1r = self.h1_at(t)
            dp, dn, dv = self.h4_di(t)

            for sd in SCENARIO_DEFS:
                key, tf, em, dsl, hcg = sd
                s = st[key]
                if s['state'] != 'WAITING': continue

                nh, nl, rh, rl = self.swing(tf, t)
                sigs = self.check_bo(row, h1r, dp, dn, dv, nh, nl)
                if not sigs: continue

                for sig in sigs:
                    bk = bkfn[tf](t); dk = f'{self.pair}_{bk}'
                    if dk in dedup[tf]: continue
                    dedup[tf].add(dk)

                    # Track 3: H1 context gate
                    if hcg:
                        hh_rise, hl_rise = self.h1_trajectory(t)
                        if hl_rise is not None and hh_rise is not None:
                            blocked = (sig['type']=='BO_SHORT' and hl_rise) or (sig['type']=='BO_LONG' and not hh_rise)
                        else:
                            blocked = False
                        if blocked:
                            s['hcg_blocked'] += 1
                            sig2 = dict(sig, t=str(t), em=em, outcome='HCG_BLOCKED', pips=0)
                            s['sigs'].append(sig2); s['state'] = 'WAITING'; continue

                    # DI filter (same as bot)
                    h4b = dv and dp > dn
                    di_blocked = (sig['type']=='BO_SHORT' and dv and h4b) or (sig['type']=='BO_LONG' and dv and not h4b)
                    if di_blocked:
                        s['blocked'] += 1
                        sig2 = dict(sig, t=str(t), em=em, outcome='FILTERED', pips=0)
                        s['sigs'].append(sig2); s['state'] = 'WAITING'; continue

                    # Compute SL/TP (Track 2: dynamic)
                    if dsl is not None:
                        sr = self.swing_range_pips(t)
                        if sr is None or sr < 3:
                            sr = 10
                        sl_pips = max(10, int(round(dsl * sr)))
                        tp_pips = sl_pips
                    else:
                        sl_pips = SL_PIPS; tp_pips = TP_PIPS

                    sig2 = dict(sig, t=str(t), em=em, mb=t.minute, sl=sl_pips, tp=tp_pips)
                    s['sig'] = sig2; s['sigs'].append(sig2)

                    bid = row.get('Bid', row.get('Close', row.get('BidClose', 0)))
                    ask = row.get('Ask', row.get('Close', row.get('AskClose', 0)))

                    if em == 'MARKET':
                        ep = ask if sig['type']=='BO_LONG' else bid
                        sig2['ep']=round(ep,5); sig2['fill']=str(t)
                        s['state']='OPEN'; s['filled']+=1
                        s['pos']={'type':sig['type'],'fp':ep,'ft':t,'idx':idx,'mae':0,'mfe':0,'sl':sl_pips,'tp':tp_pips}
                    else:
                        buf = max(self.pip*0.5, (ask-bid)*0.5)
                        sw = sig['swing']
                        ep = (sw+buf) if sig['type']=='BO_LONG' else (sw-buf)
                        sig2['ep']=round(ep,5); sig2['lim']=str(t)
                        al = row.get('AskLow', row.get('Low', 0)); bhv = row.get('High', row.get('BidHigh', 0))
                        fill = (sig['type']=='BO_SHORT' and al<=ep) or (sig['type']=='BO_LONG' and bhv>=ep)
                        if fill:
                            fp = al if sig['type']=='BO_SHORT' else bhv
                            sig2['fp']=round(fp,5); sig2['fill']=str(t)
                            s['state']='OPEN'; s['filled']+=1
                            s['pos']={'type':sig['type'],'fp':fp,'ft':t,'idx':idx,'mae':0,'mfe':0,'sl':sl_pips,'tp':tp_pips}
                        else:
                            sig2['fp']=None
                            s['state']='LIMIT'; s['lim']={'ep':ep,'exp':bkfn['H1'](t)+LIMIT_EXPIRY_HOURS,'sl':sl_pips,'tp':tp_pips}

            # --- LIMIT fill + position management ---
            for sd in SCENARIO_DEFS:
                key, tf, em, dsl, hcg = sd
                s = st[key]
                if s['state'] == 'LIMIT' and s['lim']:
                    lm = s['lim']; sg = s['sig']
                    al = row.get('AskLow', row.get('Low', 0)); bhv = row.get('High', row.get('BidHigh', 0))
                    fill = (sg['type']=='BO_SHORT' and al<=lm['ep']) or (sg['type']=='BO_LONG' and bhv>=lm['ep'])
                    if fill:
                        fp = al if sg['type']=='BO_SHORT' else bhv
                        sg['fp']=round(fp,5); sg['fill']=str(t)
                        s['state']='OPEN'
                        s['pos']={'type':sg['type'],'fp':fp,'ft':t,'idx':idx,'mae':0,'mfe':0,'sl':lm['sl'],'tp':lm['tp']}
                        s['filled']+=1; s['lim']=None
                    elif bkfn['H1'](t) > lm['exp']:
                        sg['outcome']='EXPIRED'; sg['pips']=0; s['state']='WAITING'; s['lim']=None
                if s['state'] == 'OPEN' and s['pos']:
                    p = s['pos']; sg = s['sig']
                    sl_p = p['sl']; tp_p = p['tp']
                    bl = row.get('Low', row.get('BidLow', 0))
                    bh = row.get('High', row.get('BidHigh', 0))
                    ah = row.get('AskHigh', row.get('High', 0))
                    if p['type'] == 'BO_SHORT':
                        adv = max(ah-p['fp'],0)/self.pip; fav = max(p['fp']-bl,0)/self.pip
                        tp = p['fp']-tp_p*self.pip; sl = p['fp']+sl_p*self.pip
                        if ah>=sl: oc='SL'; pip=-sl_p
                        elif bl<=tp: oc='TP'; pip=tp_p
                        else: oc=None; pip=0
                    else:
                        adv = max(p['fp']-bl,0)/self.pip; fav = max(ah-p['fp'],0)/self.pip
                        tp = p['fp']+tp_p*self.pip; sl = p['fp']-sl_p*self.pip
                        if bl<=sl: oc='SL'; pip=-sl_p
                        elif ah>=tp: oc='TP'; pip=tp_p
                        else: oc=None; pip=0
                    p['mae']=max(p['mae'],adv); p['mfe']=max(p['mfe'],fav)
                    if oc:
                        sg['outcome']=oc; sg['pips']=pip; sg['exit']=str(t)
                        sg['mae']=round(p['mae'],2); sg['bars']=len(self.m1.iloc[p['idx']:idx+1])
                        s['pips']+=pip; s['maes'].append(p['mae'])
                        s['mae_win'].append(p['mae']) if oc=='TP' else s['mae_loss'].append(p['mae'])
                        if oc=='TP': s['wins']+=1
                        else: s['losses']+=1
                        s['bars'].append(sg['bars']); s['state']='WAITING'; s['pos']=None

        # End-of-sim cleanup
        for sd in SCENARIO_DEFS:
            key,_,_,_,_ = sd; s = st[key]
            if s['state']=='OPEN' and s['pos']:
                sg=s['sig']; sg['outcome']='OPEN_END'; sg['pips']=0
                sg['mae']=round(s['pos']['mae'],2); s['maes'].append(s['pos']['mae'])
            if s.get('lim') and s.get('sig'):
                if 'outcome' not in s['sig']: s['sig']['outcome']='UNFILLED_END'; s['sig']['pips']=0
        return st

def print_table(rows, headers):
    if not rows: return
    w = [len(h) for h in headers]
    for r in rows:
        for i in range(len(headers)):
            w[i] = max(w[i], len(str(r[i])))
    fmt = '  '.join('{:<' + str(x) + '}' for x in w)
    print(fmt.format(*headers))
    print('  '.join('-' * x for x in w))
    for r in rows:
        print(fmt.format(*[str(x) for x in r]))

def main():
    print("=" * 70)
    print("SIMULATE V7.1 -- M15 Swing Optimization")
    print("=" * 70)
    print(f"Pairs: {PAIRS} | Tracks: TF sweep + Dynamic SL + H1 context gate")
    print()

    fx = ForexConnect()
    fx.login(user_id=os.environ.get('FXCM_USER_ID'), password=os.environ.get('FXCM_PASSWORD'),
             url=os.environ.get('FXCM_URL','www.fxcorporate.com/Hosts.jsp'),
             connection=os.environ.get('FXCM_CONNECTION','Demo'))
    print("Connected.\nFetching data...")
    data = fetch_all(fx); fx.logout(); print("Done.\n")

    combined = {}
    for sd in SCENARIO_DEFS:
        key,_,_,_,_ = sd
        combined[key] = {'filled':0,'wins':0,'losses':0,'pips':0,'blocked':0,'hcg_blocked':0,
                         'maes':[],'mae_win':[],'mae_loss':[],'bars':[],'sigs_count':0}

    for pair in PAIRS:
        m1 = data[pair]['M1']; h1 = data[pair]['H1']; h4 = data[pair]['H4']
        if m1 is None or h1 is None or h4 is None: print(f"SKIP {pair}"); continue
        print(f"\n{'='*60}\n{pair}\n{'='*60}")
        print(f"  M1:{len(m1)} H1:{len(h1)} H4:{len(h4)}")
        sim = SimV3(pair, m1, h1, h4)
        st = sim.run()
        for sd in SCENARIO_DEFS:
            key,_,_,_,_ = sd; s = st[key]; c = combined[key]
            c['filled']+=s['filled']; c['wins']+=s['wins']; c['losses']+=s['losses']
            c['pips']+=s['pips']; c['blocked']+=s['blocked']; c['hcg_blocked']+=s['hcg_blocked']
            c['maes'].extend(s['maes']); c['mae_win'].extend(s['mae_win'])
            c['mae_loss'].extend(s['mae_loss']); c['bars'].extend(s['bars'])
            c['sigs_count']+=len(s['sigs'])

    print(f"\n{'='*70}")
    print("RESULTS -- All Scenarios Combined (3 pairs, 30 days)")
    print(f"{'='*70}")
    headers = ['Key','TF','Entry','Sig','DiBlk','HCGBlk','Fill','W','L','WR','Pips','AvgPip','MAE_W','MAE_L','Bars','SL']
    rows = []
    for sd in SCENARIO_DEFS:
        key,tf,em,dsl,hcg = sd; c = combined[key]
        closed = c['wins']+c['losses']
        wr = round(c['wins']/max(closed,1)*100,1)
        ap = round(c['pips']/max(closed,1),2) if closed else 0
        mw = round(np.mean(c['mae_win']),1) if c['mae_win'] else 0
        ml = round(np.mean(c['mae_loss']),1) if c['mae_loss'] else 0
        bm = round(np.mean(c['bars']),1) if c['bars'] else 0
        sl_lbl = f"DSLx{dsl}" if dsl else ("Gate" if hcg else "20")
        rows.append((key[:10],tf,em,c['sigs_count'],c['blocked'],c['hcg_blocked'],c['filled'],c['wins'],c['losses'],wr,c['pips'],ap,mw,ml,bm,sl_lbl))
    print_table(rows, headers)

    print(f"\n{'='*70}")
    print("TRACK 1: LOWEST EFFECTIVE SWING TF (LIMIT, SL20/TP20)")
    print(f"{'='*70}")
    t1 = ['H1_BASELINE','M15_LIMIT','M5_LIMIT','M1_LIMIT']
    t1r = []
    for k in t1:
        c=combined[k]; cl=c['wins']+c['losses']
        t1r.append((k[:10],c['filled'],c['wins'],c['losses'],round(c['wins']/max(cl,1)*100,1),c['pips'],
                    round(np.mean(c['mae_win']),1) if c['mae_win'] else 0,
                    round(np.mean(c['mae_loss']),1) if c['mae_loss'] else 0))
    print_table(t1r, ['Scenario','Fill','W','L','WR','Pips','MAE_W','MAE_L'])

    print(f"\n{'='*70}")
    print("TRACK 2: DYNAMIC SL ON M15 (vs fixed 20p)")
    print(f"{'='*70}")
    t2 = [('M15_LIMIT','Fixed20')]
    for m in [1.5,2.0,2.5,3.0,4.0]: t2.append((f'M15_SL{int(m*10)}',f'DSLx{m}'))
    t2r = []
    for k,lbl in t2:
        c=combined[k]; cl=c['wins']+c['losses']
        sr = round(np.mean(c['maes']),1) if c['maes'] else 0
        t2r.append((k[:10],lbl,c['filled'],c['wins'],c['losses'],
                    round(c['wins']/max(cl,1)*100,1),c['pips'],
                    round(c['pips']/max(cl,1),2) if cl else 0,
                    sr,round(np.mean(c['mae_win']),1) if c['mae_win'] else 0,
                    round(np.mean(c['mae_loss']),1) if c['mae_loss'] else 0))
    print_table(t2r, ['Scenario','SL','Fill','W','L','WR','Pips','AvgP','MAE','MAE_W','MAE_L'])

    print(f"\n{'='*70}")
    print("TRACK 3: H1 CONTEXT GATE ON M15")
    print(f"{'='*70}")
    t3r = []
    for k in ['M15_LIMIT','M15_GATE']:
        c=combined[k]; cl=c['wins']+c['losses']
        t3r.append((k[:10],c['sigs_count'],c['hcg_blocked'],c['filled'],
                    c['wins'],c['losses'],round(c['wins']/max(cl,1)*100,1),c['pips']))
    print_table(t3r, ['Scenario','Sig','HCGBlk','Fill','W','L','WR','Pips'])

    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    out = {'config':{'pairs':PAIRS,'days':TRADING_DAYS}, 'results':{}}
    for sd in SCENARIO_DEFS:
        key,_,_,_,_=sd; c=combined[key]; cl=c['wins']+c['losses']
        out['results'][key]={
            'signals':c['sigs_count'],'blocked':c['blocked'],'hcg_blocked':c['hcg_blocked'],
            'filled':c['filled'],'wins':c['wins'],'losses':c['losses'],'pips':c['pips'],
            'wr':round(c['wins']/max(cl,1)*100,1),
            'avg_pip':round(c['pips']/max(cl,1),2) if cl else 0,
            'avg_mae_win':round(np.mean(c['mae_win']),2) if c['mae_win'] else 0,
            'avg_mae_loss':round(np.mean(c['mae_loss']),2) if c['mae_loss'] else 0,
        }
    path = os.path.join(OUTPUT_DIR, f'sim_v71_{ts}.json')
    with open(path,'w') as f: json.dump(out,f,indent=2)
    print(f"\nFull results: {path}")

if __name__ == '__main__':
    main()
