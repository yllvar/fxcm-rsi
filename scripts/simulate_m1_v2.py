#!/usr/bin/env python3
"""
M1 Walk-Forward V2 - OHLC Range Simulation + MAE Tracking

Uses M1 BidHigh/BidLow range to model intra-minute fills:
  - BO fires if price *reached* swing level (not just Close)
  - LIMIT fills if AskLow <= entry / BidHigh >= entry
  - TP/SL hit if price reached level at any point in the minute

Tracks per-trade MAE (max adverse excursion) and MFE (max favorable).

6 scenarios:
  1  H1-LIMIT   Current baseline (v6.12)
  2  H1-MARKET  Immediate breakout entry
  3  M5-LIMIT   Faster swing detection
  4  M5-MARKET  Fastest reasonable
  5  M1-LIMIT   Max sensitivity
  6  M1-MARKET  Absolute fastest

Output: results/m1_v2_<timestamp>.json
"""

import os, sys, json, time
from datetime import datetime, timedelta
from collections import defaultdict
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

SL_PIPS = 20
TP_PIPS = 20
MEAN_REVERSION_THRESHOLD = 35.0
ADX_PERIOD = 14
RSI_PERIOD = 14
TREND_BAR_COUNT = 6
SWING_LOOKBACK = 20
LIMIT_EXPIRY_HOURS = 2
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
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['DI+'] = plus_di
    df['DI-'] = minus_di
    return df

def swing_points(df, noise_filter_pips=None, pip_mult=0.01):
    df = df.copy()
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    for i in range(1, len(df) - 1):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    if noise_filter_pips is not None:
        n = noise_filter_pips * pip_mult
        for i in range(1, len(df)-1):
            if df['IsSwingHigh'].iloc[i] and df['IsSwingHigh'].iloc[i-1]:
                if abs(df['SwingHigh'].iloc[i] - df['SwingHigh'].iloc[i-1]) < n:
                    df.iloc[i, df.columns.get_loc('IsSwingHigh')] = False
                    df.iloc[i, df.columns.get_loc('SwingHigh')] = np.nan
            if df['IsSwingLow'].iloc[i] and df['IsSwingLow'].iloc[i-1]:
                if abs(df['SwingLow'].iloc[i] - df['SwingLow'].iloc[i-1]) < n:
                    df.iloc[i, df.columns.get_loc('IsSwingLow')] = False
                    df.iloc[i, df.columns.get_loc('SwingLow')] = np.nan
    return df

def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument, timeframe=tf,
                          date_from=now - timedelta(days=days), date_to=now)
    if hist is None or len(hist) == 0:
        return None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    old = {str(c): c for c in df.columns}
    for std in ['Open', 'High', 'Low', 'Close']:
        bidc = 'Bid' + std
        askc = 'Ask' + std
        if bidc in old:
            df[std] = df[bidc]
        if askc in old:
            df['Ask' + std] = df[askc]
    return df

def fetch_all(fx):
    data = {}
    for pair in PAIRS:
        print(f"  {pair}: M1 ({TRADING_DAYS}d)...")
        m1 = fetch(fx, pair, 'm1', TRADING_DAYS + 5)
        print(f"  {pair}: H1 ({WARMUP_H1}d)...")
        h1 = fetch(fx, pair, 'H1', WARMUP_H1)
        print(f"  {pair}: H4 ({WARMUP_H4}d)...")
        h4 = fetch(fx, pair, 'H4', WARMUP_H4)
        data[pair] = {'M1': m1, 'H1': h1, 'H4': h4}
        print(f"    M1:{len(m1) if m1 is not None else 0} H1:{len(h1) if h1 is not None else 0} H4:{len(h4) if h4 is not None else 0}")
    return data

def resample_m5(m1):
    ohlc = m1.resample('5T', closed='left', label='left').agg({
        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last',
    })
    ask = m1.resample('5T', closed='left', label='left').agg({
        'AskOpen': 'first', 'AskHigh': 'max', 'AskLow': 'min', 'AskClose': 'last',
    })
    for c in ['AskOpen', 'AskHigh', 'AskLow', 'AskClose']:
        ohlc[c] = ask[c]
    return ohlc.dropna()

def prep_swing_indicators(df, noise_pips=None, pip_mult=0.01):
    if df is None or len(df) < 20:
        return None
    sw = swing_points(df, noise_filter_pips=noise_pips, pip_mult=pip_mult)
    rec_h, rec_l, near_h, near_l = [], [], [], []
    for i in range(len(sw)):
        chunk = sw.iloc[:i+1]
        sh = chunk[chunk['IsSwingHigh'] == True]
        rec_h.append(sh.iloc[-1]['SwingHigh'] if len(sh) > 0 else None)
        sl = chunk[chunk['IsSwingLow'] == True]
        rec_l.append(sl.iloc[-1]['SwingLow'] if len(sl) > 0 else None)
        pt = chunk['Close'].iloc[-1]
        if len(sh) > 0:
            dh = abs(sh['SwingHigh'] - pt)
            near_h.append(sh.loc[dh.idxmin(), 'SwingHigh'])
        else:
            near_h.append(None)
        if len(sl) > 0:
            dl = abs(sl['SwingLow'] - pt)
            near_l.append(sl.loc[dl.idxmin(), 'SwingLow'])
        else:
            near_l.append(None)
    sw['rec_high'] = rec_h; sw['rec_low'] = rec_l
    sw['near_high'] = near_h; sw['near_low'] = near_l
    return sw

def prep_h1(df_h1):
    if df_h1 is None or len(df_h1) < 30: return None
    df = df_h1.copy()
    df = calc_rsi(df, RSI_PERIOD)
    sw = swing_points(df)
    rec_h, rec_l, near_h, near_l = [], [], [], []
    uptrends, downtrends = [], []
    for i in range(len(sw)):
        chunk = sw.iloc[:i+1]
        sh = chunk[chunk['IsSwingHigh'] == True]
        sl = chunk[chunk['IsSwingLow'] == True]
        rec_h.append(sh.iloc[-1]['SwingHigh'] if len(sh) > 0 else None)
        rec_l.append(sl.iloc[-1]['SwingLow'] if len(sl) > 0 else None)
        pt = chunk['Close'].iloc[-1]
        if len(sh) > 0:
            dh = abs(sh['SwingHigh'] - pt)
            near_h.append(sh.loc[dh.idxmin(), 'SwingHigh'])
        else: near_h.append(None)
        if len(sl) > 0:
            dl = abs(sl['SwingLow'] - pt)
            near_l.append(sl.loc[dl.idxmin(), 'SwingLow'])
        else: near_l.append(None)
        if i >= TREND_BAR_COUNT:
            closes = chunk.iloc[i-TREND_BAR_COUNT+1:i+1]['Close'].values
            above = sum(1 for c in closes[1:] if c > closes[0])
            uptrends.append(above >= 4)
            downtrends.append(above <= 2)
        else:
            uptrends.append(False); downtrends.append(False)
    df['near_high'] = near_h; df['near_low'] = near_l
    df['rec_high'] = rec_h; df['rec_low'] = rec_l
    df['uptrend'] = uptrends; df['downtrend'] = downtrends
    return df

def prep_h4(df_h4):
    if df_h4 is None or len(df_h4) < 20: return None
    df = df_h4.copy()
    df = calc_adx(df, ADX_PERIOD)
    return df

SCENARIOS = [
    ('H1_LIMIT', 'H1', 'LIMIT'), ('H1_MARKET', 'H1', 'MARKET'),
    ('M5_LIMIT', 'M5', 'LIMIT'), ('M5_MARKET', 'M5', 'MARKET'),
    ('M1_LIMIT', 'M1', 'LIMIT'), ('M1_MARKET', 'M1', 'MARKET'),
]
SCENARIO_KEYS = [s[0] for s in SCENARIOS]

class SimV2:
    def __init__(self, pair, m1, h1, h4):
        self.pair = pair
        self.m1 = m1
        cfg = PAIRS_CONFIG.get(pair, {})
        self.pip = cfg.get('pip_mult', 0.01)
        self.bc = cfg.get('breakout_conf_pips', 1.5)
        print(f"    Pre-compute H1..."); self.h1_ind = prep_h1(h1)
        print(f"    Pre-compute H4..."); self.h4_ind = prep_h4(h4)
        print(f"    Resample M5..."); self.m5 = resample_m5(m1)
        print(f"    M5 swings..."); self.m5_sw = prep_swing_indicators(self.m5)
        print(f"    M1 swings (noise {M1_SWING_NOISE_FILTER_PIPS}p)...")
        self.m1_sw = prep_swing_indicators(m1, noise_pips=M1_SWING_NOISE_FILTER_PIPS, pip_mult=self.pip)
        self.current_time = None

    def h1_at(self, mt):
        if self.h1_ind is None: return None
        c = self.h1_ind[self.h1_ind.index <= mt]
        if len(c) < TREND_BAR_COUNT + 5: return None
        return c.iloc[-1]

    def h4_di(self, mt):
        if self.h4_ind is None: return None, None, False
        c = self.h4_ind[self.h4_ind.index <= mt]
        if len(c) < 2: return None, None, False
        r = c.iloc[-1]
        dp, dn = r.get('DI+', np.nan), r.get('DI-', np.nan)
        if pd.isna(dp) or pd.isna(dn) or dp == 0 or dn == 0: return dp, dn, False
        return dp, dn, True

    def swing_at(self, tf, mt):
        src = {'H1': self.h1_ind, 'M5': self.m5_sw, 'M1': self.m1_sw}[tf]
        if src is None: return None, None, None, None
        c = src[src.index <= mt]
        if len(c) < 5: return None, None, None, None
        r = c.iloc[-1]
        return r.get('near_high'), r.get('near_low'), r.get('rec_high'), r.get('rec_low')

    def check_bo(self, row, h1r, dp, dn, dv, nh, nl):
        if nh is None or nl is None or h1r is None: return []
        bl = row.get('Low', row.get('BidLow', 0))
        bh = row.get('High', row.get('BidHigh', 0))
        if bl == 0: bl = row.get('BidLow', 0)
        if bh == 0: bh = row.get('BidHigh', 0)
        h4b = dv and dp > dn
        rsi, ut, dt = h1r.get('RSI', 50), h1r.get('uptrend', False), h1r.get('downtrend', False)
        out = []
        if nl is not None and not ut and bl < nl:
            d = abs(bl - nl) / self.pip
            if d >= self.bc and d <= MEAN_REVERSION_THRESHOLD and not pd.isna(rsi) and rsi < 60:
                out.append({'type':'BO_SHORT','swing':nl,'breach':float(bl),'dist':round(d,2),'rsi':round(rsi,1),'dp':round(dp,2) if dp else None,'dn':round(dn,2) if dn else None,'dv':dv,'h4b':h4b,'ut':ut,'dt':dt})
        if nh is not None and not dt and bh > nh:
            d = abs(bh - nh) / self.pip
            if d >= self.bc and d <= MEAN_REVERSION_THRESHOLD and not pd.isna(rsi) and rsi > 40:
                out.append({'type':'BO_LONG','swing':nh,'breach':float(bh),'dist':round(d,2),'rsi':round(rsi,1),'dp':round(dp,2) if dp else None,'dn':round(dn,2) if dn else None,'dv':dv,'h4b':h4b,'ut':ut,'dt':dt})
        return out

    def run(self):
        print(f"    Running...", flush=True)
        n = len(self.m1)
        st = {}  # scenario state
        for sk in SCENARIO_KEYS:
            st[sk] = {'state':'WAITING','blocked':False,'pos':None,'lim':None,'sig':None,
                      'filled':0,'wins':0,'losses':0,'pips':0,
                      'maes':[],'mfes':[],'mae_win':[],'mae_loss':[],'mfe_win':[],'mfe_loss':[],
                      'bars_to_exit':[],'minutes':[],'sigs':[],'di_blocked':0}
        dedup = {'H1':set(),'M5':set(),'M1':set()}
        bkfn = {'H1':lambda t: int(t.timestamp()//3600), 'M5':lambda t: int(t.timestamp()//300), 'M1':lambda t: int(t.timestamp()//60)}

        for idx, (t, row) in enumerate(self.m1.iterrows()):
            self.current_time = t
            h1r = self.h1_at(t)
            dp, dn, dv = self.h4_di(t)
            for tf in ['H1','M5','M1']:
                nh, nl, _, _ = self.swing_at(tf, t)
                for sig in self.check_bo(row, h1r, dp, dn, dv, nh, nl):
                    for em in ['LIMIT','MARKET']:
                        sk = f'{tf}_{em}'; s = st[sk]
                        if s['state'] != 'WAITING': continue
                        bk = bkfn[tf](t)
                        dk = f'{self.pair}_{bk}'
                        if dk in dedup[tf]: continue
                        dedup[tf].add(dk)
                        h4b = dv and dp > dn
                        blocked = (sig['type']=='BO_SHORT' and dv and h4b) or (sig['type']=='BO_LONG' and dv and not h4b)
                        sig2 = dict(sig, t=str(t), em=em, mb=t.minute, blocked=blocked)
                        if blocked:
                            s['state'] = 'WAITING'; s['blocked'] = True; s['di_blocked'] += 1
                            sig2['outcome'] = 'FILTERED'; sig2['pips'] = 0; s['sigs'].append(sig2)
                            continue
                        s['sig'] = sig2; s['sigs'].append(sig2); s['minutes'].append(t.minute)
                        bid = row.get('Bid', row.get('Close', row.get('BidClose', 0)))
                        ask = row.get('Ask', row.get('Close', row.get('AskClose', 0)))
                        spread = ask - bid
                        if em == 'MARKET':
                            ep = ask if sig['type']=='BO_LONG' else bid
                            sig2['ep'] = round(ep,5); sig2['fill'] = str(t)
                            s['state'] = 'OPEN'
                            s['pos'] = {'type':sig['type'],'fp':ep,'ft':t,'idx':idx,'mae':0,'mfe':0}
                            s['filled'] += 1
                        else:
                            buf = max(self.pip*0.5, spread*0.5)
                            ep = (nh if sig['type']=='BO_LONG' else nl) + (buf if sig['type']=='BO_LONG' else -buf)
                            sig2['ep'] = round(ep,5); sig2['lim'] = str(t)
                            al = row.get('AskLow', row.get('AskLow', row.get('Low', 0)))
                            bhv = row.get('High', row.get('BidHigh', 0))
                            fill = (sig['type']=='BO_SHORT' and al <= ep) or (sig['type']=='BO_LONG' and bhv >= ep)
                            if fill:
                                fp = al if sig['type']=='BO_SHORT' else bhv
                                sig2['fp'] = round(fp,5); sig2['fill'] = str(t)
                                s['state'] = 'OPEN'
                                s['pos'] = {'type':sig['type'],'fp':fp,'ft':t,'idx':idx,'mae':0,'mfe':0}
                                s['filled'] += 1
                            else:
                                sig2['fp'] = None
                                s['state'] = 'LIMIT'; s['lim'] = {'ep':ep,'exp':bkfn['H1'](t)+LIMIT_EXPIRY_HOURS}
            for sk in SCENARIO_KEYS:
                s = st[sk]
                if s['state'] == 'LIMIT' and s['lim']:
                    lm = s['lim']; sg = s['sig']
                    al = row.get('AskLow', row.get('Low', 0))
                    bhv = row.get('High', row.get('BidHigh', 0))
                    fill = (sg['type']=='BO_SHORT' and al <= lm['ep']) or (sg['type']=='BO_LONG' and bhv >= lm['ep'])
                    if fill:
                        fp = al if sg['type']=='BO_SHORT' else bhv
                        sg['fp'] = round(fp,5); sg['fill'] = str(t)
                        s['state'] = 'OPEN'
                        s['pos'] = {'type':sg['type'],'fp':fp,'ft':t,'idx':idx,'mae':0,'mfe':0}
                        s['filled'] += 1; s['lim'] = None
                    elif bkfn['H1'](t) > lm['exp']:
                        sg['outcome'] = 'EXPIRED'; sg['pips'] = 0; s['state'] = 'WAITING'; s['lim'] = None
                if s['state'] == 'OPEN' and s['pos']:
                    p = s['pos']; sg = s['sig']
                    bl = row.get('Low', row.get('BidLow', 0))
                    bh = row.get('High', row.get('BidHigh', 0))
                    al = row.get('AskLow', row.get('Low', 0))
                    ah = row.get('AskHigh', row.get('High', 0))
                    if p['type'] == 'BO_SHORT':
                        adv = max(ah - p['fp'], 0) / self.pip; fav = max(p['fp'] - bl, 0) / self.pip
                        tp = p['fp'] - TP_PIPS * self.pip; sl = p['fp'] + SL_PIPS * self.pip
                        if ah >= sl: oc = 'SL'; epx = sl; pip = -SL_PIPS
                        elif bl <= tp: oc = 'TP'; epx = tp; pip = TP_PIPS
                        else: oc = None; epx = None; pip = 0
                    else:
                        adv = max(p['fp'] - bl, 0) / self.pip; fav = max(ah - p['fp'], 0) / self.pip
                        tp = p['fp'] + TP_PIPS * self.pip; sl = p['fp'] - SL_PIPS * self.pip
                        if bl <= sl: oc = 'SL'; epx = sl; pip = -SL_PIPS
                        elif ah >= tp: oc = 'TP'; epx = tp; pip = TP_PIPS
                        else: oc = None; epx = None; pip = 0
                    p['mae'] = max(p['mae'], adv); p['mfe'] = max(p['mfe'], fav)
                    if oc:
                        sg['outcome'] = oc; sg['pips'] = pip; sg['exit'] = str(t)
                        sg['mae'] = round(p['mae'],2); sg['mfe'] = round(p['mfe'],2)
                        sg['mae_sl_ratio'] = round(p['mae']/SL_PIPS*100, 1) if SL_PIPS > 0 else 0
                        sg['bars'] = len(self.m1.iloc[p['idx']:idx+1])
                        s['pips'] += pip; s['maes'].append(p['mae']); s['mfes'].append(p['mfe'])
                        if oc == 'TP': s['wins'] += 1; s['mae_win'].append(p['mae']); s['mfe_win'].append(p['mfe'])
                        else: s['losses'] += 1; s['mae_loss'].append(p['mae']); s['mfe_loss'].append(p['mfe'])
                        s['bars_to_exit'].append(sg['bars']); s['state'] = 'WAITING'; s['pos'] = None
        # Close remaining
        for sk in SCENARIO_KEYS:
            s = st[sk]
            if s['state'] == 'OPEN' and s['pos']:
                sg = s['sig']; sg['outcome'] = 'OPEN_END'; sg['pips'] = 0
                sg['mae'] = round(s['pos']['mae'],2); sg['mfe'] = round(s['pos']['mfe'],2)
                s['maes'].append(s['pos']['mae']); s['mfes'].append(s['pos']['mfe'])
            if s.get('lim') and s.get('sig'):
                if 'outcome' not in s['sig'] or s['sig'].get('outcome') is None:
                    s['sig']['outcome'] = 'UNFILLED_END'; s['sig']['pips'] = 0
        closed = sum(s['wins']+s['losses'] for s in st.values())
        return st


def print_table(rows, headers):
    cols = len(headers)
    w = [len(h) for h in headers]
    for r in rows:
        for i in range(cols):
            w[i] = max(w[i], len(str(r[i])))
    fmt = '  '.join('{:<' + str(x) + '}' for x in w)
    print(fmt.format(*headers))
    print('  '.join('-' * x for x in w))
    for r in rows:
        print(fmt.format(*[str(x) for x in r]))

def fmt_mae(maes):
    if not maes: return 'N/A'
    return f"{np.mean(maes):.1f} (max {np.max(maes):.1f})"

def main():
    print("=" * 70)
    print("M1 WALK-FORWARD V2 — OHLC Range + MAE Tracking")
    print("=" * 70)
    print(f"Pairs: {PAIRS} | SL {SL_PIPS} TP {TP_PIPS}")
    print(f"Scenarios: {len(SCENARIOS)} (3 swing TFs x 2 entry methods)")
    print()

    fx = ForexConnect()
    fx.login(user_id=os.environ.get('FXCM_USER_ID'), password=os.environ.get('FXCM_PASSWORD'),
             url=os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
             connection=os.environ.get('FXCM_CONNECTION', 'Demo'))
    print("Connected.\nFetching data...")
    data = fetch_all(fx)
    fx.logout()
    print("Done.\n")

    all_minutes = []
    mid_late_all = []
    pair_detail = {}
    combined = {}
    for sk in SCENARIO_KEYS:
        combined[sk] = {'signals':0,'blocked':0,'filled':0,'wins':0,'losses':0,'pips':0,
                        'maes':[],'mfes':[],'mae_win':[],'mae_loss':[],'mfe_win':[],'mfe_loss':[],
                        'bars':[],'di_blocked':0}

    for pair in PAIRS:
        m1, h1, h4 = data[pair]['M1'], data[pair]['H1'], data[pair]['H4']
        if m1 is None or h1 is None or h4 is None:
            print(f"SKIP {pair}: missing data"); continue
        print(f"\n{'='*60}\n{pair}\n{'='*60}")
        print(f"  M1:{len(m1)} H1:{len(h1)} H4:{len(h4)}")
        sim = SimV2(pair, m1, h1, h4)
        st = sim.run()
        # Per-pair detail
        pair_detail[pair] = {}
        for sk in SCENARIO_KEYS:
            s = st[sk]
            pd = {
                'signals': len(s['sigs']),
                'blocked': s['di_blocked'],
                'filled': s['filled'],
                'wins': s['wins'],
                'losses': s['losses'],
                'pips': s['pips'],
                'wr': round(s['wins']/max(s['wins']+s['losses'],1)*100,1),
                'avg_mae': round(np.mean(s['maes']),2) if s['maes'] else 0,
                'avg_mae_win': round(np.mean(s['mae_win']),2) if s['mae_win'] else 0,
                'avg_mae_loss': round(np.mean(s['mae_loss']),2) if s['mae_loss'] else 0,
            }
            pair_detail[pair][sk] = pd
            
            # Mid/late bar outcomes from H1_LIMIT
        for sig in st['H1_LIMIT']['sigs']:
            if 'mb' in sig:
                all_minutes.append(sig['mb'])
                mid_late_all.append((sig['mb'], sig.get('outcome'), sig.get('pips',0)))
        
        for sk in SCENARIO_KEYS:
            s = st[sk]; c = combined[sk]
            c['blocked'] += s['di_blocked']
            c['filled'] += s['filled']
            c['wins'] += s['wins']
            c['losses'] += s['losses']
            c['pips'] += s['pips']
            c['maes'].extend(s['maes'])
            c['mfes'].extend(s['mfes'])
            c['mae_win'].extend(s['mae_win'])
            c['mae_loss'].extend(s['mae_loss'])
            c['mfe_win'].extend(s['mfe_win'])
            c['mfe_loss'].extend(s['mfe_loss'])
            c['bars'].extend(s['bars_to_exit'])

    print(f"\n{'='*70}")
    print("COMBINED RESULTS (all pairs)")
    print(f"{'='*70}")
    rows = []
    headers = ['Scenario','SW','Entry','Sig','Block','Fill','W','L','WR','Pips','AvgPip','MAE_avg','MAE_win','MAE_lo','MAE%SL','Bars']
    for sk in SCENARIO_KEYS:
        c = combined[sk]; tf, em = sk.split('_')
        closed = c['wins'] + c['losses']
        wr = round(c['wins']/max(closed,1)*100,1)
        ap = round(c['pips']/max(closed,1),2) if closed else 0
        ma = round(np.mean(c['maes']),1) if c['maes'] else 0
        mw = round(np.mean(c['mae_win']),1) if c['mae_win'] else 0
        ml = round(np.mean(c['mae_loss']),1) if c['mae_loss'] else 0
        mr = round(np.mean(c['maes'])/SL_PIPS*100,1) if c['maes'] else 0
        bm = round(np.mean(c['bars']),1) if c['bars'] else 0
        sigs = c['filled'] + c['blocked']
        sig_display = f"{sigs}" if tf in ['H1','M5'] else f"{sigs}*"
        rows.append((sk, tf, em, sig_display, c['blocked'], c['filled'], c['wins'], c['losses'], wr, c['pips'], ap, ma, mw, ml, mr, bm))
    print_table(rows, headers)

    # Per-pair MAE
    print(f"\n{'='*70}")
    print("MAE BY PAIR (H1_LIMIT — current baseline)")
    print(f"{'='*70}")
    ptbl = [('Pair','Signals','Filled','W','L','WR','Pips','MAE_Win','MAE_Loss')]
    for pair in PAIRS:
        if pair not in pair_detail: continue
        pd = pair_detail[pair].get('H1_LIMIT', {})
        ptbl.append((pair, pd.get('signals',0), pd.get('filled',0),
                     pd.get('wins',0), pd.get('losses',0), f"{pd.get('wr',0)}%",
                     pd.get('pips',0), pd.get('avg_mae_win',0), pd.get('avg_mae_loss',0)))
    print_table(ptbl[1:], ptbl[0])

    # Per-scenario DI filter impact
    print(f"\n{'='*70}")
    print("DI FILTER IMPACT PER SCENARIO")
    print(f"{'='*70}")
    for sk in SCENARIO_KEYS:
        c = combined[sk]
        wr_allowed = round(c['wins']/max(c['wins']+c['losses'],1)*100,1) if (c['wins']+c['losses']) > 0 else 0
        print(f"  {sk}: blocked={c['blocked']}, filled={c['filled']}, WR={wr_allowed}%")

    # Mid/late bar outcomes
    print(f"\n{'='*70}")
    print("MID-BAR vs LATE-BAR OUTCOMES (H1_LIMIT)")
    print(f"{'='*70}")
    if mid_late_all:
        early = [(m,o,p) for m,o,p in mid_late_all if m < 15]
        mid = [(m,o,p) for m,o,p in mid_late_all if 15 <= m < 30]
        late = [(m,o,p) for m,o,p in mid_late_all if m >= 30]
        
        def analyze_group(label, items):
            wins = sum(1 for _,o,_ in items if o == 'TP')
            losses = sum(1 for _,o,_ in items if o == 'SL')
            pips = sum(p for _,_,p in items)
            print(f"  {label}: {len(items)} sigs, {wins}W/{losses}L, WR={round(wins/max(wins+losses,1)*100,1)}%, {pips:+d}p")
        
        analyze_group("Minute 0-14 (early)", early)
        analyze_group("Minute 15-29 (mid)", mid)
        analyze_group("Minute 30-59 (late)", late)

    # MAE distribution by pair
    print(f"\n{'='*70}")
    print("MAE DISTRIBUTION DETAIL")
    print(f"{'='*70}")
    for pair in PAIRS:
        if pair not in pair_detail: continue
        pd = pair_detail[pair].get('H1_LIMIT', {})
        if pd.get('signals',0) > 0:
            print(f"  {pair}: MAE_win={pd.get('avg_mae_win',0)}p MAE_loss={pd.get('avg_mae_loss',0)}p WR={pd.get('wr',0)}%")

    # Scenario comparison: H1 MARKET vs H1 LIMIT
    print(f"\n{'='*70}")
    print("KEY COMPARISONS")
    print(f"{'='*70}")
    for label, sk_a, sk_b in [
        ('Entry: LIMIT vs MARKET (H1 swings)', 'H1_LIMIT', 'H1_MARKET'),
        ('Swing TF: H1 vs M5 (LIMIT entry)', 'H1_LIMIT', 'M5_LIMIT'),
        ('Swing TF: H1 vs M1 (LIMIT entry)', 'H1_LIMIT', 'M1_LIMIT'),
    ]:
        ca, cb = combined[sk_a], combined[sk_b]
        ca_closed = ca['wins'] + ca['losses']
        cb_closed = cb['wins'] + cb['losses']
        print(f"\n  {label}:")
        print(f"    {sk_a}: WR {round(ca['wins']/max(ca_closed,1)*100,1)}% | {ca['pips']} pips | Filled {ca['filled']} | Avg MAE {round(np.mean(ca['maes']),1) if ca['maes'] else 0}")
        print(f"    {sk_b}: WR {round(cb['wins']/max(cb_closed,1)*100,1)}% | {cb['pips']} pips | Filled {cb['filled']} | Avg MAE {round(np.mean(cb['maes']),1) if cb['maes'] else 0}")

    # Mid-bar timing (captured from main loop)
    print(f"\n{'='*70}")
    print("MID-BAR SIGNAL TIMING (H1_LIMIT)")
    print(f"{'='*70}")
    if all_minutes:
        print(f"  Total signals: {len(all_minutes)}")
        print(f"  Minute < 50: {sum(1 for m in all_minutes if m < 50)} ({sum(1 for m in all_minutes if m < 50)/len(all_minutes)*100:.1f}%)")
        print(f"  Minute >= 50: {sum(1 for m in all_minutes if m >= 50)}")
        print(f"  Avg minute: {np.mean(all_minutes):.1f}")

    # Save full results
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    outpath = os.path.join(OUTPUT_DIR, f'm1_v2_{ts}.json')
    # Build output
    out = {'config': {'pairs':PAIRS,'sl':SL_PIPS,'tp':TP_PIPS,'trading_days':TRADING_DAYS}, 'results': {}, 'per_pair': pair_detail}
    for sk in SCENARIO_KEYS:
        c = combined[sk]
        closed = c['wins'] + c['losses']
        out['results'][sk] = {
            'signals': c['filled'] + c['blocked'],
            'blocked': c['blocked'],
            'filled': c['filled'],
            'wins': c['wins'], 'losses': c['losses'], 'pips': c['pips'],
            'wr': round(c['wins']/max(closed,1)*100,1),
            'avg_pip': round(c['pips']/max(closed,1),2) if closed else 0,
            'avg_mae': round(np.mean(c['maes']),2) if c['maes'] else 0,
            'avg_mae_win': round(np.mean(c['mae_win']),2) if c['mae_win'] else 0,
            'avg_mae_loss': round(np.mean(c['mae_loss']),2) if c['mae_loss'] else 0,
            'avg_mae_sl_pct': round(np.mean(c['maes'])/SL_PIPS*100,1) if c['maes'] else 0,
            'avg_bars': round(np.mean(c['bars']),1) if c['bars'] else 0,
        }
    with open(outpath, 'w') as f:
        json.dump(out, f, indent=2)
    print(f"\nFull results: {outpath}")

if __name__ == '__main__':
    main()
