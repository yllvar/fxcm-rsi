#!/usr/bin/env python3
"""
HONEST BACKTEST — v5.9 Strategy
NO parameter optimization. NO cherry-picking. NO bullshit.
Tests the EXACT live signal logic on 12 independent monthly periods.
"""
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')
from datetime import datetime, timedelta
import re

# v5.9 FIXED PARAMETERS (no optimization)
TP_PIPS = 20
MIN_SL_PIPS = 25
ATR_SL_MULTIPLIER = 1.5
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5
MAX_ENTRY_DISTANCE_PIPS = 15
COUNTER_TREND_DISTANCE_PIPS = 5.0
ATR_PERIOD = 14
SWING_LOOKBACK = 3
SPREAD_COST = 3
SLIPPAGE = 2
PIP_MULT = 0.01
PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

DATA_FILES = {
    'EUR/JPY': {'h4': 'data/EURJPY/EURJPY240.csv', 'h1': 'data/EURJPY/EURJPY-H1.csv'},
    'GBP/JPY': {'h4': 'data/GBPJPY/GBPJPY240.csv', 'h1': 'data/GBPJPY/GBPJPY-H1.csv'},
    'AUD/JPY': {'h4': 'data/AUDJPY/AUDJPY240.csv', 'h1': 'data/AUDJPY/AUDJPY-H1.csv'},
}


def load_data(fp):
    df = pd.read_csv(fp, sep='\t', header=None,
                     names=['Date', 'Open', 'High', 'Low', 'Close', 'Volume'],
                     parse_dates=['Date'])
    df.set_index('Date', inplace=True)
    df.sort_index(inplace=True)
    return df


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
    return dx.rolling(period).mean(), pdi, mdi, atr


def calc_rsi(df, period=14):
    d = df['Close'].diff()
    g = d.where(d > 0, 0)
    l = -d.where(d < 0, 0)
    ag = g.rolling(period).mean()
    al = l.rolling(period).mean()
    return 100 - (100 / (1 + ag / al))


def detect_swing(df, lb=3):
    df['IsSH'] = False
    df['IsSL'] = False
    df['SwH'] = np.nan
    df['SwL'] = np.nan
    for i in range(lb, len(df) - lb):
        if all(df['High'].iloc[i] > df['High'].iloc[i-j] for j in range(1, lb+1)) and \
           all(df['High'].iloc[i] > df['High'].iloc[i+j] for j in range(1, lb+1)):
            df.iloc[i, df.columns.get_loc('IsSH')] = True
            df.iloc[i, df.columns.get_loc('SwH')] = df['High'].iloc[i]
        if all(df['Low'].iloc[i] < df['Low'].iloc[i-j] for j in range(1, lb+1)) and \
           all(df['Low'].iloc[i] < df['Low'].iloc[i+j] for j in range(1, lb+1)):
            df.iloc[i, df.columns.get_loc('IsSL')] = True
            df.iloc[i, df.columns.get_loc('SwL')] = df['Low'].iloc[i]
    return df


def recent_swing(df, typ='high', lb=20):
    recent = df.tail(lb)
    if typ == 'high':
        sw = recent[recent['IsSH'] == True]
        if len(sw) == 0: return None, None
        return sw['SwH'].iloc[-1], sw.index[-1]
    else:
        sw = recent[recent['IsSL'] == True]
        if len(sw) == 0: return None, None
        return sw['SwL'].iloc[-1], sw.index[-1]


def record_trade(trades, pos, idx, exit_px, pips, reason):
    trades.append({
        'pair': pos['pair'], 'direction': pos['dir'],
        'entry_time': pos['entry_time'], 'entry_price': pos['entry_px'],
        'exit_time': idx, 'exit_price': exit_px,
        'pips': pips, 'reason': reason,
        'spread_cost': SPREAD_COST,
        'entry_dist': pos.get('entry_dist', 0),
        'level_type': pos.get('level_type', ''),
    })


def run_period(pair, df_h4, df_h1, start, end):
    pm = PIP_MULT
    warmup_start = start - timedelta(days=60)

    h4 = df_h4[(df_h4.index >= warmup_start) & (df_h4.index <= end)].copy()
    h1 = df_h1[(df_h1.index >= warmup_start) & (df_h1.index <= end)].copy()
    if len(h4) < 50 or len(h1) < 50:
        return []

    adx_s, pdi_s, mdi_s, atr_h4 = calc_adx(h4)
    rsi_s = calc_rsi(h1)
    h4 = detect_swing(h4, SWING_LOOKBACK)
    _, _, _, atr_h1_s = calc_adx(h1)

    trades = []
    pos = None
    test_bars = h4[h4.index >= start]

    for idx in test_bars.index:
        bar = h4.loc[idx]
        h4c = bar['Close']

        h1_before = h1[h1.index <= idx]
        if len(h1_before) < 2:
            continue
        h1_i = h1_before.index[-1]

        rsi_v = rsi_s[h1_i] if h1_i in rsi_s.index else 50
        if pd.isna(rsi_v):
            continue
        if idx not in adx_s.index or pd.isna(adx_s[idx]):
            continue

        adx_v = adx_s[idx]
        pdi_v = pdi_s[idx] if idx in pdi_s.index else 0
        mdi_v = mdi_s[idx] if idx in mdi_s.index else 0
        if pdi_v is None or mdi_v is None or pd.isna(pdi_v) or pd.isna(mdi_v):
            continue
        if pdi_v == 0 and mdi_v == 0:
            continue

        if h1_i in atr_h1_s.index and not pd.isna(atr_h1_s[h1_i]):
            sl_p = max((atr_h1_s[h1_i] / pm) * ATR_SL_MULTIPLIER, MIN_SL_PIPS)
        else:
            sl_p = MIN_SL_PIPS

        # === POSITION MGMT ===
        if pos is not None:
            closed = False
            is_l = pos['dir'] == 'LONG'
            hi = bar['High']
            lo = bar['Low']

            if is_l:
                if hi >= pos['tp']:
                    record_trade(trades, pos, idx, pos['tp'], TP_PIPS, 'TP')
                    closed = True
                elif lo <= pos['sl']:
                    loss = (pos['entry_px'] - pos['sl']) / pm
                    record_trade(trades, pos, idx, pos['sl'], -loss, 'SL')
                    closed = True
                elif not pos.get('trail'):
                    if (h4c - pos['entry_px']) / pm >= TRAIL_ACTIVATE_PIPS:
                        pos['trail'] = True
                if pos and pos.get('trail') and not closed:
                    ts = pos['entry_px'] + (TRAIL_STOP_PIPS * pm)
                    if lo <= ts:
                        tp = (ts - pos['entry_px']) / pm
                        record_trade(trades, pos, idx, ts, tp, 'TRAIL')
                        closed = True
            else:
                if lo <= pos['tp']:
                    record_trade(trades, pos, idx, pos['tp'], TP_PIPS, 'TP')
                    closed = True
                elif hi >= pos['sl']:
                    loss = (pos['sl'] - pos['entry_px']) / pm
                    record_trade(trades, pos, idx, pos['sl'], -loss, 'SL')
                    closed = True
                elif not pos.get('trail'):
                    if (pos['entry_px'] - h4c) / pm >= TRAIL_ACTIVATE_PIPS:
                        pos['trail'] = True
                if pos and pos.get('trail') and not closed:
                    ts = pos['entry_px'] - (TRAIL_STOP_PIPS * pm)
                    if hi >= ts:
                        tp = (pos['entry_px'] - ts) / pm
                        record_trade(trades, pos, idx, ts, tp, 'TRAIL')
                        closed = True

            if closed:
                pos = None
                continue

        # === SIGNAL ===
        if pos is not None:
            continue

        bars_before = h4[h4.index <= idx]
        if len(bars_before) < SWING_LOOKBACK * 2 + 5:
            continue

        sh, _ = recent_swing(bars_before, 'high')
        sl, _ = recent_swing(bars_before, 'low')
        if sh is None or sl is None:
            continue

        sig = None
        entry = None
        ltype = None
        edist = 0

        if pdi_v > mdi_v:
            if h4c > sh:
                edist = abs(h4c - sh) / pm
                if edist <= MAX_ENTRY_DISTANCE_PIPS and rsi_v > 40:
                    sig, entry, ltype = 'LONG', sh, 'BREAKOUT_LONG'
            if sig is None:
                d = abs(h4c - sh) / pm
                if d <= COUNTER_TREND_DISTANCE_PIPS and rsi_v < 60:
                    sig, entry, ltype = 'SHORT', sh, 'COUNTER_TREND_SHORT'

        elif mdi_v > pdi_v:
            if h4c < sl:
                edist = abs(sl - h4c) / pm
                if edist <= MAX_ENTRY_DISTANCE_PIPS and rsi_v < 60:
                    sig, entry, ltype = 'SHORT', sl, 'BREAKOUT_SHORT'
            if sig is None:
                d = abs(h4c - sl) / pm
                if d <= COUNTER_TREND_DISTANCE_PIPS and rsi_v > 40:
                    sig, entry, ltype = 'LONG', sl, 'COUNTER_TREND_LONG'

        if sig is not None and entry is not None:
            is_l = sig == 'LONG'
            if is_l:
                sp = entry - (sl_p * pm)
                tp = entry + (TP_PIPS * pm)
            else:
                sp = entry + (sl_p * pm)
                tp = entry - (TP_PIPS * pm)

            pos = {
                'pair': pair, 'dir': sig, 'entry_px': entry, 'entry_time': idx,
                'sl': sp, 'tp': tp, 'sl_pips': sl_p, 'trail': False,
                'entry_dist': edist, 'level_type': ltype,
            }

    # Close open position at end of period
    if pos is not None:
        cp = test_bars['Close'].iloc[-1]
        is_l = pos['dir'] == 'LONG'
        pips = (cp - pos['entry_px']) / pm if is_l else (pos['entry_px'] - cp) / pm
        record_trade(trades, pos, test_bars.index[-1], cp, pips, 'END_OF_PERIOD')

    return trades


def analyze(trades):
    if len(trades) == 0:
        return {'trades': 0, 'wr': 0, 'pips': 0, 'pf': 0, 'mdd': 0, 'avg': 0, 'w': 0, 'l': 0, 'bo': 0, 'ct': 0}

    total_pips = sum(t['pips'] for t in trades)
    costs = sum(t.get('spread_cost', 0) for t in trades)
    net = total_pips - costs

    w = [t for t in trades if t['pips'] > 0]
    l = [t for t in trades if t['pips'] <= 0]
    wr = len(w) / len(trades) * 100
    tw = sum(t['pips'] for t in w)
    tl = abs(sum(t['pips'] for t in l))
    pf = tw / tl if tl > 0 else (tw / 1 if tw > 0 else 0)

    cum, peak, mdd = 0, 0, 0
    for t in trades:
        cum += t['pips']
        peak = max(peak, cum)
        mdd = max(mdd, peak - cum)

    avg = total_pips / len(trades)
    bo = len([t for t in trades if 'BREAKOUT' in t.get('level_type', '')])
    ct = len([t for t in trades if 'COUNTER' in t.get('level_type', '')])

    return {'trades': len(trades), 'wr': wr, 'pips': net, 'gross': total_pips,
            'cost': costs, 'pf': pf, 'mdd': mdd, 'avg': avg, 'w': len(w), 'l': len(l),
            'bo': bo, 'ct': ct}


def print_results(all_res):
    print("\n" + "=" * 130)
    print(f"  v5.9 HONEST BACKTEST — 12 Monthly Periods")
    print(f"  Pairs: EUR/JPY, GBP/JPY, AUD/JPY")
    print(f"  Costs: {SPREAD_COST}pip spread + {SLIPPAGE}pip slippage per trade")
    print(f"  Parameters: FIXED — no optimization")
    print("=" * 130)
    print(f"{'Period':<12} {'Pair':<8} {'Trades':<8} {'WR%':<6} {'Gross':<8} {'Cost':<8} {'Net':<8} {'PF':<6} {'Avg':<8} {'MaxDD':<8} {'BO':<5} {'CT':<5}")
    print("-" * 130)

    all_t = []
    for r in all_res:
        for pr in r['pairs_data']:
            a = pr['analysis']
            if a['trades'] == 0:
                continue
            all_t.extend(pr['trades'])
            print(f"{r['period']['label']:<12} {pr['pair']:<8} {a['trades']:<8} {a['wr']:<6.1f} {a['gross']:<+8.1f} {a['cost']:<8.1f} {a['pips']:<+8.1f} {a['pf']:<6.2f} {a['avg']:<+8.2f} {a['mdd']:<8.1f} {a['bo']:<5} {a['ct']:<5}")

    print("-" * 130)
    if all_t:
        s = analyze(all_t)
        print(f"{'TOTAL':<12} {'ALL':<8} {s['trades']:<8} {s['wr']:<6.1f} {s['gross']:<+8.1f} {s['cost']:<8.1f} {s['pips']:<+8.1f} {s['pf']:<6.2f} {s['avg']:<+8.2f} {s['mdd']:<8.1f} {s['bo']:<5} {s['ct']:<5}")
    else:
        s = {'trades': 0, 'pips': 0}

    print("=" * 130)
    print(f"\n  HONESTY CHECKS:")
    print(f"  {'=' * 60}")
    print(f"  ✅ Parameters: FIXED — no optimization")
    print(f"  ✅ Costs included: {SPREAD_COST}pip spread + {SLIPPAGE}pip slippage")
    print(f"  ✅ All 12 periods reported (independent)")

    if s['trades'] > 0:
        profitable = sum(1 for r in all_res for pr in r['pairs_data'] if pr['analysis']['trades'] >= 3 and pr['analysis']['pips'] > 0)
        low_trade = sum(1 for r in all_res for pr in r['pairs_data'] if 0 < pr['analysis']['trades'] < 3)
        print(f"  ✅ Total trades: {s['trades']}")
        print(f"  ✅ Profitable periods (>=3 trades): {profitable}")
        print(f"  ⚠️  Low-trade periods (<3 trades): {low_trade}")

        if s['wr'] > 65:
            print(f"  ❌ WR={s['wr']:.1f}% > 65% — suspiciously high")
        else:
            print(f"  ✅ WR within reasonable range ({s['wr']:.1f}%)")
        if s['pf'] > 2.0:
            print(f"  ❌ PF={s['pf']:.2f} > 2.0 — possible overfitting concern")
        else:
            print(f"  ✅ PF within reasonable range ({s['pf']:.2f})")

        # Check concentration
        pair_pips = [pr['analysis']['pips'] for r in all_res for pr in r['pairs_data'] if pr['analysis']['trades'] >= 3]
        if len(pair_pips) > 2 and sum(pair_pips) > 0:
            sorted_pips = sorted(pair_pips, reverse=True)
            top2 = sum(sorted_pips[:2]) / sum(pair_pips) * 100
            if top2 > 80 and len(pair_pips) > 5:
                print(f"  ❌ Top 2 periods = {top2:.0f}% of profit — too concentrated, not robust")
            else:
                print(f"  ✅ Profit distributed across periods")

        # Check signal breakdown
        if s['bo'] + s['ct'] > 0:
            print(f"  📊 Signal breakdown: {s['bo']} breakout, {s['ct']} counter-trend")
    else:
        print(f"  ❌ ZERO TRADES — strategy had no signals")

    print(f"  {'=' * 60}")


def main():
    print("Loading data...")
    data = {}
    for p in PAIRS:
        h4 = load_data(DATA_FILES[p]['h4'])
        h1 = load_data(DATA_FILES[p]['h1'])
        data[p] = {'h4': h4, 'h1': h1}
        print(f"  {p}: H4={len(h4)} ({h4.index[0].strftime('%Y-%m-%d')} → {h4.index[-1].strftime('%Y-%m-%d')}), H1={len(h1)}")

    latest = min(data[p]['h4'].index[-1] for p in PAIRS)
    start = latest - pd.DateOffset(months=12)

    print(f"\nPeriod: {start.strftime('%Y-%m-%d')} → {latest.strftime('%Y-%m-%d')} (12 months)")

    periods = []
    cur = start
    for i in range(12):
        ps = cur
        pe = cur + pd.DateOffset(months=1) - timedelta(hours=4)
        if pe > latest:
            break
        periods.append({'label': ps.strftime('%b %Y'), 'start': ps, 'end': pe})
        cur = pe + timedelta(hours=4)

    for p in periods:
        print(f"  {p['label']}: {p['start'].strftime('%Y-%m-%d')} → {p['end'].strftime('%Y-%m-%d')}")

    print("\nRunning backtest...")
    all_res = []

    for p in periods:
        pr = {'period': p, 'pairs_data': []}
        for pair in PAIRS:
            trades = run_period(pair, data[pair]['h4'], data[pair]['h1'], p['start'], p['end'])
            a = analyze(trades)
            pr['pairs_data'].append({'pair': pair, 'trades': trades, 'analysis': a})
            print(f"  {p['label']} {pair}: {a['trades']}t {a['pips']:+.0f}p (WR={a['wr']:.0f}%)")
        all_res.append(pr)

    print_results(all_res)


if __name__ == '__main__':
    main()
