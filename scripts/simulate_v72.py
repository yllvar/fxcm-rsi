#!/usr/bin/env python3
"""simulate_v72.py -- Retest Pattern + Trend-Following DI (v7.2)

Two hypotheses:
  A. RETEST: After initial breakout, wait for price to retest swing level
     before entering. Enters MARKET on retest detection.
  B. TREND_DI: Only trade breakouts aligned with H4 DI direction,
     require ADX > 20 (trending market).
"""

import os, sys, json
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TRADING_DAYS = 30; WARMUP_H4 = 45; WARMUP_H1 = 35

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult':0.01,'max_spread':3.0,'breakout_conf_pips':1.5},
    'GBP/JPY': {'pip_mult':0.01,'max_spread':3.0,'breakout_conf_pips':1.5},
    'AUD/JPY': {'pip_mult':0.01,'max_spread':3.0,'breakout_conf_pips':5.0},
}

SL_PIPS=20; TP_PIPS=20; MEAN_REVERSION_THRESHOLD=35.0
ADX_PERIOD=14; RSI_PERIOD=14; TREND_BAR_COUNT=6; LIMIT_EXPIRY_HOURS=2
M1_SWING_NOISE_FILTER_PIPS=2.0; RETEST_EXPIRY_BARS=2

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results')
os.makedirs(OUTPUT_DIR, exist_ok=True)

def calc_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta>0,0).rolling(window=period).mean()
    loss = (-delta.where(delta<0,0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100/(1+gain/loss))
    return df

def calc_adx(df, period=14):
    h,l,c = df['High'],df['Low'],df['Close']
    pdm = h.diff(); mdm = -l.diff()
    pdm = pdm.where(pdm>0,0); mdm = mdm.where(mdm>0,0)
    tr = pd.concat([h-l,abs(h-c.shift()),abs(l-c.shift())],axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    pdi = 100*(pdm.rolling(window=period).mean()/atr.replace(0,np.nan))
    mdi = 100*(mdm.rolling(window=period).mean()/atr.replace(0,np.nan))
    pdi = pdi.replace([np.inf,-np.inf],np.nan)
    mdi = mdi.replace([np.inf,-np.inf],np.nan)
    dx = 100*abs(pdi-mdi)/(pdi+mdi)
    df['ADX']=dx.rolling(window=period).mean()
    df['DI+']=pdi; df['DI-']=mdi
    return df

def swing_points(df, nf=None, pm=0.01):
    df = df.copy()
    df['IsSwingHigh']=False; df['IsSwingLow']=False
    df['SwingHigh']=np.nan; df['SwingLow']=np.nan
    for i in range(1,len(df)-1):
        if df['High'].iloc[i]>df['High'].iloc[i-1] and df['High'].iloc[i]>df['High'].iloc[i+1]:
            df.iloc[i,df.columns.get_loc('IsSwingHigh')]=True
            df.iloc[i,df.columns.get_loc('SwingHigh')]=df['High'].iloc[i]
        if df['Low'].iloc[i]<df['Low'].iloc[i-1] and df['Low'].iloc[i]<df['Low'].iloc[i+1]:
            df.iloc[i,df.columns.get_loc('IsSwingLow')]=True
            df.iloc[i,df.columns.get_loc('SwingLow')]=df['Low'].iloc[i]
    if nf is not None:
        n = nf*pm
        for i in range(1,len(df)-1):
            if df['IsSwingHigh'].iloc[i] and df['IsSwingHigh'].iloc[i-1] and abs(df['SwingHigh'].iloc[i]-df['SwingHigh'].iloc[i-1])<n:
                df.iloc[i,df.columns.get_loc('IsSwingHigh')]=False; df.iloc[i,df.columns.get_loc('SwingHigh')]=np.nan
            if df['IsSwingLow'].iloc[i] and df['IsSwingLow'].iloc[i-1] and abs(df['SwingLow'].iloc[i]-df['SwingLow'].iloc[i-1])<n:
                df.iloc[i,df.columns.get_loc('IsSwingLow')]=False; df.iloc[i,df.columns.get_loc('SwingLow')]=np.nan
    return df

def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument,timeframe=tf,date_from=now-timedelta(days=days),date_to=now)
    if hist is None or len(hist)==0: return None
    df = pd.DataFrame(hist)
    df['datetime']=pd.to_datetime(df['Date']); df.set_index('datetime',inplace=True); df=df.sort_index()
    old = {str(c):c for c in df.columns}
    for std in ['Open','High','Low','Close']:
        if 'Bid'+std in old: df[std]=df['Bid'+std]
        if 'Ask'+std in old: df['Ask'+std]=df['Ask'+std]
    return df

def fetch_all(fx):
    data={}
    for pair in PAIRS:
        print(f"  {pair}: M1...",end=' ',flush=True)
        m1=fetch(fx,pair,'m1',TRADING_DAYS+5)
        print(f"H1...",end=' ',flush=True)
        h1=fetch(fx,pair,'H1',WARMUP_H1)
        print(f"H4...",end=' ',flush=True)
        h4=fetch(fx,pair,'H4',WARMUP_H4)
        data[pair]={'M1':m1,'H1':h1,'H4':h4}
        print(f"  M1:{len(m1) if m1 is not None else 0} H1:{len(h1) if h1 is not None else 0} H4:{len(h4) if h4 is not None else 0}")
    return data

def resample_tf(m1, minutes):
    ohlc = m1.resample(f'{minutes}min',closed='left',label='left').agg({'Open':'first','High':'max','Low':'min','Close':'last'})
    ask = m1.resample(f'{minutes}min',closed='left',label='left').agg({'AskOpen':'first','AskHigh':'max','AskLow':'min','AskClose':'last'})
    for c in ['AskOpen','AskHigh','AskLow','AskClose']: ohlc[c]=ask[c]
    return ohlc.dropna()

def prep_swing(df_ohlc, noise_pips=None, pip_mult=0.01):
    if df_ohlc is None or len(df_ohlc)<20: return None
    sw = swing_points(df_ohlc, nf=noise_pips, pm=pip_mult)
    rh,rl,nh,nl=[],[],[],[]
    for i in range(len(sw)):
        ch=sw.iloc[:i+1]; sh=ch[ch['IsSwingHigh']==True]; sl=ch[ch['IsSwingLow']==True]
        rh.append(sh.iloc[-1]['SwingHigh'] if len(sh)>0 else None)
        rl.append(sl.iloc[-1]['SwingLow'] if len(sl)>0 else None)
        pt=ch['Close'].iloc[-1]
        if len(sh)>0: dh=abs(sh['SwingHigh']-pt); nh.append(sh.loc[dh.idxmin(),'SwingHigh'])
        else: nh.append(None)
        if len(sl)>0: dl=abs(sl['SwingLow']-pt); nl.append(sl.loc[dl.idxmin(),'SwingLow'])
        else: nl.append(None)
    sw['rec_high']=rh; sw['rec_low']=rl; sw['near_high']=nh; sw['near_low']=nl
    return sw

def prep_h1(df_h1):
    if df_h1 is None or len(df_h1)<30: return None
    df=df_h1.copy(); df=calc_rsi(df,RSI_PERIOD); sw=swing_points(df)
    rh,rl,nh,nl=[],[],[],[]; ut,dt=[],[]
    for i in range(len(sw)):
        ch=sw.iloc[:i+1]; sh=ch[ch['IsSwingHigh']==True]; sl=ch[ch['IsSwingLow']==True]
        rh.append(sh.iloc[-1]['SwingHigh'] if len(sh)>0 else None)
        rl.append(sl.iloc[-1]['SwingLow'] if len(sl)>0 else None)
        pt=ch['Close'].iloc[-1]
        if len(sh)>0: dh=abs(sh['SwingHigh']-pt); nh.append(sh.loc[dh.idxmin(),'SwingHigh'])
        else: nh.append(None)
        if len(sl)>0: dl=abs(sl['SwingLow']-pt); nl.append(sl.loc[dl.idxmin(),'SwingLow'])
        else: nl.append(None)
        if i>=TREND_BAR_COUNT:
            cl=ch.iloc[i-TREND_BAR_COUNT+1:i+1]['Close'].values
            ab=sum(1 for c in cl[1:] if c>cl[0])
            ut.append(ab>=4); dt.append(ab<=2)
        else: ut.append(False); dt.append(False)
    df['near_high']=nh; df['near_low']=nl; df['rec_high']=rh; df['rec_low']=rl
    df['uptrend']=ut; df['downtrend']=dt
    return df

def prep_h4(df_h4):
    if df_h4 is None or len(df_h4)<20: return None
    df=df_h4.copy(); df=calc_adx(df,ADX_PERIOD); return df


class SimV72:
    def __init__(self, fx, name, use_retest=False, use_trend_di=False,
                 swing_tf=15, min_di_bars=4):
        self.fx=fx; self.name=name
        self.use_retest=use_retest
        self.use_trend_di=use_trend_di
        self.swing_tf=swing_tf
        self.min_di_bars=min_di_bars
        self.data=None
        self.results={}
        self.total_signals={pair:{'A':0,'B':1} for pair in PAIRS}
        self.total_trades={pair:0 for pair in PAIRS}
        self.total_wins={pair:0 for pair in PAIRS}
        self.total_pips={pair:0.0 for pair in PAIRS}
        self.total_mae={pair:0.0 for pair in PAIRS}
        self.total_mfe={pair:0.0 for pair in PAIRS}
        self.rejected={pair:0 for pair in PAIRS}

    def run(self):
        print(f"\n{'='*60}")
        print(f"Running {self.name}")
        print(f"  Retest: {self.use_retest}, Trend DI: {self.use_trend_di}")
        print(f"  Swing TF: M{self.swing_tf}")
        print(f"{'='*60}")

        all_data={}
        for pair in PAIRS:
            cfg=PAIRS_CONFIG[pair]; pm=cfg['pip_mult']
            print(f"\n{pair}: fetching...")
            raw=fetch_all(self.fx)
            m1=raw[pair]['M1']; h1=raw[pair]['H1']; h4=raw[pair]['H4']
            if m1 is None or h1 is None or h4 is None:
                print(f"  SKIP {pair}: missing data"); continue
            if len(m1)<100: print(f"  SKIP {pair}: M1 too short {len(m1)}"); continue

            m15=resample_tf(m1,self.swing_tf)
            if m15 is None or len(m15)<20: print(f"  SKIP {pair}: M15 too short"); continue

            sw=prep_swing(m15, noise_pips=M1_SWING_NOISE_FILTER_PIPS, pip_mult=pm)
            h4_prep=prep_h4(h4); h1_prep=prep_h1(h1)
            all_data[pair]={'m1':m1,'m15':m15,'swing':sw,'h1':h1_prep,'h4':h4_prep}

        for pair in PAIRS:
            d=all_data.get(pair)
            if d is None: continue
            self._simulate_pair(pair,d)
        return self._results_summary()

    def _check_swing_level_break(self, m15_bar, swing, direction):
        # Check if current M15 bar breaks the most recent swing level
        if direction=='long':
            level=swing['rec_high']
            return level is not None and m15_bar['High']>level+0.001
        else:
            level=swing['rec_low']
            return level is not None and m15_bar['Low']<level-0.001

    def _check_di_direction(self, h4_idx, h4_df):
        # H4 DI direction: DI+ > DI- ?
        if h4_idx is None or h4_idx<0 or h4_idx>=len(h4_df): return None
        row=h4_df.iloc[h4_idx]
        if pd.isna(row.get('DI+')) or pd.isna(row.get('DI-')): return None
        if row['DI+']>row['DI-']: return 'long'
        elif row['DI-']>row['DI+']: return 'short'
        else: return None

    def _check_adx(self, h4_idx, h4_df):
        if h4_idx is None or h4_idx<0 or h4_idx>=len(h4_df): return False
        adx=h4_df.iloc[h4_idx].get('ADX')
        if pd.isna(adx): return False
        return adx>20

    def _simulate_pair(self, pair, d):
        m1=d['m1']; m15=d['m15']; sw=d['swing']; h1=d['h1']; h4=d['h4']
        cfg=PAIRS_CONFIG[pair]; pm=cfg['pip_mult']; bp=cfg['breakout_conf_pips']
        print(f"  Simulating {pair}...", end=' ', flush=True)

        # Build lookup index
        sw_idx=0; m15_idx=0
        sw_times=list(sw.index); m15_times=list(m15.index)
        h4_times=list(h4.index) if h4 is not None else []

        pending_signals=[]
        active_trade=None
        stats={'signals':0,'trades':0,'wins':0,'pips':0.0,'mae_sum':0.0,'mfe_sum':0.0,'rejected':0}

        for i in range(len(m1)):
            row=m1.iloc[i]
            m1_time=row.name

            # Advance swing/M15 index
            while sw_idx<len(sw_times)-1 and m1_time>=sw_times[sw_idx+1]: sw_idx+=1
            while m15_idx<len(m15_times)-1 and m1_time>=m15_times[m15_idx+1]: m15_idx+=1
            if sw_idx>=len(sw) or m15_idx>=len(m15): continue

            sw_row=sw.iloc[sw_idx]; m15_row=m15.iloc[m15_idx]

            # --- Check for new breakout signal on each new M15 bar ---
            if i>0 and m15_idx>0:
                prev_m15=m15.iloc[m15_idx-1]
                # Check if this is the first M1 bar of a NEW M15 bar
                if prev_m15.name!=m15_row.name:
                    # New M15 bar formed — check for breakout
                    bpips=bp*pm
                    direction=None
                    # Break above swing high
                    sh=sw_row['rec_high']
                    if sh is not None and m15_row['High']>sh+bpips:
                        direction='long'
                    # Break below swing low
                    sl=sw_row['rec_low']
                    if sl is not None and m15_row['Low']<sl-bpips:
                        if direction=='long':
                            # Both happen — pick the stronger one
                            long_dist=m15_row['High']-sh if sh else 0
                            short_dist=sl-m15_row['Low'] if sl else 0
                            direction='long' if long_dist>short_dist else 'short'
                        else:
                            direction='short'

                    if direction is not None:
                        # Trend DI filter
                        if self.use_trend_di:
                            h4_dt=m1_time-timedelta(hours=4)
                            h4_pos=np.searchsorted(h4_times,h4_dt)-1
                            if h4_pos<0 or h4_pos>=len(h4): h4_pos=None
                            di_dir=self._check_di_direction(h4_pos,h4) if h4_pos is not None else None
                            if di_dir is None: stats['rejected']+=1; continue
                            if direction=='long' and di_dir!='long': stats['rejected']+=1; continue
                            if direction=='short' and di_dir!='short': stats['rejected']+=1; continue
                            adx_ok=self._check_adx(h4_pos,h4)
                            if not adx_ok: stats['rejected']+=1; continue

                        entry_price=m15_row['High']+0.5*pm if direction=='long' else m15_row['Low']-0.5*pm
                        sl_price=entry_price-SL_PIPS*pm if direction=='long' else entry_price+SL_PIPS*pm
                        tp_price=entry_price+TP_PIPS*pm if direction=='long' else entry_price-TP_PIPS*pm

                        if self.use_retest:
                            pending_signals.append({
                                'direction':direction,'entry':entry_price,
                                'sl':sl_price,'tp':tp_price,
                                'swing_level':sh if direction=='long' else sl,
                                'signal_time':m1_time,'expire_after':m1_time+timedelta(minutes=RETEST_EXPIRY_BARS*self.swing_tf)
                            })
                        else:
                            # Enter immediately (MARKET)
                            stats['signals']+=1
                            self._process_signal(stats, m1, i, direction, entry_price, sl_price, tp_price, m1_time, pm)
                        stats['signals']+=1

            # --- Handle pending retest entries ---
            active_pending=[]
            for sig in pending_signals:
                if m1_time>sig['expire_after']: continue
                level=sig['swing_level']
                if sig['direction']=='long':
                    if row['Low']<=level+0.5*pm:
                        self._process_signal(stats, m1, i, sig['direction'], sig['entry'], sig['sl'], sig['tp'], m1_time, pm)
                        continue
                else:
                    if row['High']>=level-0.5*pm:
                        self._process_signal(stats, m1, i, sig['direction'], sig['entry'], sig['sl'], sig['tp'], m1_time, pm)
                        continue
                active_pending.append(sig)
            pending_signals=active_pending

        self.results[pair]=stats; self.total_signals[pair]['A']=stats['signals']
        self.total_trades[pair]=stats['trades']; self.total_wins[pair]=stats['wins']
        self.total_pips[pair]=stats['pips']
        print(f"signals:{stats['signals']} trades:{stats['trades']} wins:{stats['wins']} pips:{stats['pips']:.0f} rejected:{stats['rejected']}")

    def _process_signal(self, stats, m1, i, direction, entry, sl, tp, entry_time, pm):
        for j in range(i, len(m1)):
            row=m1.iloc[j]
            hi=row.get('AskHigh',row['High']); lo=row.get('AskLow',row['Low'])
            if direction=='long':
                if lo<=sl: stats['trades']+=1; stats['pips']-=SL_PIPS; return
                if hi>=tp: stats['wins']+=1; stats['trades']+=1; stats['pips']+=TP_PIPS; return
            else:
                if hi>=sl: stats['trades']+=1; stats['pips']-=SL_PIPS; return
                if lo<=tp: stats['wins']+=1; stats['trades']+=1; stats['pips']+=TP_PIPS; return
        stats['trades']+=1

    def _results_summary(self):
        lines=[f"\n{'='*60}",f"RESULTS: {self.name}",f"{'='*60}"]
        t_sig=0; t_tr=0; t_w=0; t_p=0.0
        for pair in PAIRS:
            s=self.results.get(pair,{})
            sig=s.get('signals',0);tr=s.get('trades',0);w=s.get('wins',0);p=s.get('pips',0.0)
            wr=(w/tr*100) if tr>0 else 0
            t_sig+=sig;t_tr+=tr;t_w+=w;t_p+=p
            rj=s.get('rejected',0)
            lines.append(f"  {pair}: sig={sig} tr={tr} wr={wr:.1f}% pips={p:.0f} rj={rj}")
            lines.append(f"         MAE={s.get('mae_sum',0)/max(tr,1):.1f} MFE={s.get('mfe_sum',0)/max(tr,1):.1f}")
        wr_all=(t_w/t_tr*100) if t_tr>0 else 0
        lines.append(f"  TOTAL: sig={t_sig} tr={t_tr} wr={wr_all:.1f}% pips={t_p:.0f}")
        lines.append(f"{'='*60}")
        print('\n'.join(lines))
        return {'name':self.name,'signals':t_sig,'trades':t_tr,'wins':t_w,'pips':t_p,'pairs':self.results}


def main():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    k, _, v = line.partition('=')
                    os.environ[k.strip()] = v.strip()

    fx=ForexConnect()
    fx.login(
        user_id=os.environ.get('FXCM_USER_ID'),
        password=os.environ.get('FXCM_PASSWORD'),
        url=os.environ.get('FXCM_URL','www.fxcorporate.com/Hosts.jsp'),
        connection=os.environ.get('FXCM_CONNECTION','Demo'),
    )
    print("Connected.")

    # Scenario A: Baseline (M15, MARKET, no filters) — V3 comparison
    a=SimV72(fx,'A_Baseline',use_retest=False,use_trend_di=False,swing_tf=15)
    res_a=a.run()

    # Scenario B: Retest only
    b=SimV72(fx,'B_Retest',use_retest=True,use_trend_di=False,swing_tf=15)
    res_b=b.run()

    # Scenario C: Trend DI only
    c=SimV72(fx,'C_TrendDI',use_retest=False,use_trend_di=True,swing_tf=15)
    res_c=c.run()

    # Scenario D: Retest + Trend DI
    d=SimV72(fx,'D_Retest_TrendDI',use_retest=True,use_trend_di=True,swing_tf=15)
    res_d=d.run()

    # Scenario E: Trend DI with H4 ADX>20 check (stricter)
    e=SimV72(fx,'E_TrendDI_Strict',use_retest=False,use_trend_di=True,swing_tf=15,min_di_bars=8)
    res_e=e.run()

    fx.logout()
    print("Disconnected.")

    all_results=[res_a,res_b,res_c,res_d,res_e]
    out=os.path.join(OUTPUT_DIR,'sim_v72_results.json')
    with open(out,'w') as f: json.dump(all_results,f,indent=2,default=str)
    print(f"\nResults saved to {out}")

    # Print comparison
    print(f"\n{'='*60}")
    print("COMPARISON TABLE")
    print(f"{'='*60}")
    print(f"{'Scenario':<25} {'Sig':>6} {'Trades':>7} {'WR%':>6} {'Pips':>8}")
    print(f"{'-'*55}")
    for r in all_results:
        wr=(r['wins']/r['trades']*100) if r['trades']>0 else 0
        print(f"{r['name']:<25} {r['signals']:>6} {r['trades']:>7} {wr:>5.1f}% {r['pips']:>+8.0f}")

if __name__=='__main__':
    main()
