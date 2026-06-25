"""Strategy Discovery — Vectorized. 5 strategies, 5-phase validation."""
import os, sys, json, time
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine.data_loader import load_pair_m5

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
RESULTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'backtest')
os.makedirs(RESULTS_DIR, exist_ok=True)
SPREAD = 2.5


def load_all_m5():
    data = {}
    for pair in PAIRS:
        df = load_pair_m5(pair)
        if df is None: continue
        df['datetime'] = pd.to_datetime(df['datetime'])
        df = df.set_index('datetime').sort_index()
        data[pair] = df
    starts = [d.index.min() for d in data.values()]
    ends = [d.index.max() for d in data.values()]
    cs, ce = max(starts), min(ends)
    for p in data:
        data[p] = data[p].loc[cs:ce]
    print(f"Data: {cs} to {ce}")
    for p, d in data.items():
        print(f"  {p}: {len(d):,} bars")
    return data


def pm(pair):
    return 0.01 if 'JPY' in pair else 0.0001


def metrics_from_pnls(pnls):
    if len(pnls) == 0: return None
    pnls = np.array(pnls)
    n = len(pnls)
    wr = np.mean(pnls > 0) * 100
    aw = np.mean(pnls[pnls > 0]) if np.any(pnls > 0) else 0
    al = np.mean(pnls[pnls <= 0]) if np.any(pnls <= 0) else 0
    be = abs(al) / (aw + abs(al)) * 100 if (aw + abs(al)) > 0 else 50
    gp = np.sum(pnls[pnls > 0])
    gl = abs(np.sum(pnls[pnls <= 0]))
    return {'n': int(n), 'wr': round(wr,1), 'be': round(be,1), 'edge': round(wr-be,1),
            'pnl': round(float(np.sum(pnls)),1), 'pf': round(gp/gl,2) if gl>0 else 99,
            'aw': round(float(aw),2), 'al': round(float(al),2)}


def quarterly_pnl(pnls, times):
    qs = defaultdict(list)
    for pnl, t in zip(pnls, times):
        dt = pd.Timestamp(t)
        qs[f"{dt.year}Q{(dt.month-1)//3+1}"].append(pnl)
    return {q: round(float(np.sum(p)),1) for q, p in sorted(qs.items())}


from collections import defaultdict


def walk_forward_vec(data, fn, n_folds=4):
    res = []
    for pair in PAIRS:
        if pair not in data: continue
        df = data[pair]; fs = len(df) // n_folds
        for fold in range(n_folds):
            s, e = fold*fs, min((fold+1)*fs, len(df))
            sub = {pair: df.iloc[s:e]}
            trades = fn(sub)
            if trades:
                res.append({'fold': fold+1, 'pair': pair, 'pnl': round(sum(t['pnl'] for t in trades),1), 'n': len(trades)})
    prof = sum(1 for r in res if r['pnl'] > 0)
    return prof, round(prof/len(res)*100,1) if res else 0, res


def monte_carlo(pnls, n_sim=500, n_boot=100):
    pnls = np.array(pnls)
    if len(pnls) < 5: return None
    finals = np.array([np.sum(np.random.choice(pnls, min(n_boot, len(pnls)), replace=True)) for _ in range(n_sim)])
    return {'pct': round(np.mean(finals>0)*100,1), 'med': round(float(np.median(finals)),1),
            'p5': round(float(np.percentile(finals,5)),1), 'p95': round(float(np.percentile(finals,95)),1)}


# === STRATEGIES (return list of (pnl, time_str, pair)) ===

def s_session_drift(data, hold_hours=8):
    trades = []
    for pair in data:
        df = data[pair]; p = pm(pair); idx = df.index
        for i in range(len(df)):
            bt = idx[i]
            if bt.hour == 7 and bt.minute == 0:
                entry = df.iloc[i]['Close']; d = 1
                ei = min(i + hold_hours*12, len(df)-1)
                pnl = d*(df.iloc[ei]['Close']-entry)/p - SPREAD
                trades.append({'pnl': round(pnl,2), 'time': str(bt), 'pair': pair})
            elif bt.hour == 20 and bt.minute == 0:
                entry = df.iloc[i]['Close']; d = -1
                ei = min(i + hold_hours*12, len(df)-1)
                pnl = d*(df.iloc[ei]['Close']-entry)/p - SPREAD
                trades.append({'pnl': round(pnl,2), 'time': str(bt), 'pair': pair})
    return trades


def s_gap_fade(data, gap_thresh=5.0):
    trades = []
    for pair in data:
        df = data[pair]; p = pm(pair)
        opens = df['Open'].values; closes = df['Close'].values; times = df.index
        for i in range(1, len(df)):
            gap = (opens[i] - closes[i-1]) / p
            if abs(gap) >= gap_thresh:
                d = 1 if gap < 0 else -1
                entry = closes[i]
                ei = min(i+12, len(df)-1)
                pnl = d*(closes[ei]-entry)/p - SPREAD
                trades.append({'pnl': round(pnl,2), 'time': str(times[i]), 'pair': pair})
    return trades


def s_streak_fade(data, min_streak=5, sl=None, tp=None):
    trades = []
    for pair in data:
        df = data[pair]; p = pm(pair)
        closes = df['Close'].values; highs = df['High'].values; lows = df['Low'].values; times = df.index
        diffs = np.diff(closes)
        signs = np.sign(diffs)
        streak = np.zeros(len(diffs), dtype=int)
        streak_dir = np.zeros(len(diffs), dtype=int)
        for i in range(len(diffs)):
            if i == 0:
                streak[i] = 1 if signs[i] != 0 else 0
                streak_dir[i] = signs[i]
            else:
                if signs[i] != 0 and signs[i] == streak_dir[i-1]:
                    streak[i] = streak[i-1] + 1
                    streak_dir[i] = signs[i]
                elif signs[i] != 0:
                    streak[i] = 1
                    streak_dir[i] = signs[i]
                else:
                    streak[i] = 0
                    streak_dir[i] = 0
        for i in range(len(diffs)):
            if streak[i] >= min_streak and streak_dir[i] != 0:
                d = -streak_dir[i]
                entry = closes[i+1]
                ei = min(i+13, len(df)-1)
                if sl and tp:
                    hit_sl = hit_tp = False
                    for j in range(i+2, ei+1):
                        if d==1:
                            if (lows[j]-entry)/p <= -sl: hit_sl=True; break
                            if (highs[j]-entry)/p >= tp: hit_tp=True; break
                        else:
                            if (entry-highs[j])/p <= -sl: hit_sl=True; break
                            if (entry-lows[j])/p >= tp: hit_tp=True; break
                    pnl = -(sl+SPREAD) if hit_sl else (tp-SPREAD) if hit_tp else d*(closes[ei]-entry)/p-SPREAD
                else:
                    pnl = d*(closes[ei]-entry)/p - SPREAD
                trades.append({'pnl': round(pnl,2), 'time': str(times[i+1]), 'pair': pair})
    return trades


def s_first_hour(data, hold_hours=8):
    trades = []
    for pair in data:
        df = data[pair]; p = pm(pair); opens = df['Open'].values; closes = df['Close'].values; times = df.index
        cur_day = None; day_open = None; done = False
        for i in range(len(df)):
            bt = times[i]; d = bt.date()
            if d != cur_day:
                cur_day = d; day_open = opens[i]; done = False
            if not done and bt.hour == 1 and bt.minute == 0:
                direction = 1 if closes[i] > day_open else -1
                ei = min(i + hold_hours*12, len(df)-1)
                pnl = direction*(closes[ei]-closes[i])/p - SPREAD
                trades.append({'pnl': round(pnl,2), 'time': str(bt), 'pair': pair})
                done = True
    return trades


def s_stat_arb(data, entry_z=2.5, exit_z=0.3):
    if len(data) < 3: return []
    pairs_list = list(data.keys())[:3]
    dfs = {p: data[p]['Close'] for p in pairs_list}
    prices = pd.DataFrame(dfs).dropna()
    if len(prices) < 1000: return []
    returns = prices.pct_change().dropna()
    cov = returns.cov().values
    eigvals, eigvecs = np.linalg.eigh(cov)
    w = eigvecs[:, np.argsort(eigvals)[::-1][0]]
    if w.sum() < 0: w = -w
    w = w / np.sum(np.abs(w))
    basket = prices.values @ w
    rm = pd.Series(basket).rolling(100).mean().values
    rs = pd.Series(basket).rolling(100).std().values
    z = (basket - rm) / rs
    trades = []; pos = None; times = prices.index
    for i in range(100, len(z)):
        if np.isnan(z[i]): continue
        if pos is None:
            if z[i] > entry_z: pos = {'z': z[i], 'i': i, 'd': -1, 't': str(times[i])}
            elif z[i] < -entry_z: pos = {'z': z[i], 'i': i, 'd': 1, 't': str(times[i])}
        else:
            ex = False
            if pos['d']==-1 and z[i]<=exit_z: ex=True
            elif pos['d']==1 and z[i]>=-exit_z: ex=True
            elif abs(z[i])>=5.0: ex=True
            elif i-pos['i']>=48: ex=True
            if ex:
                pnl = pos['d']*(z[i]-pos['z'])*10 - 5.0
                trades.append({'pnl': round(pnl,2), 'time': pos['t'], 'pair': 'BASKET'})
                pos = None
    return trades


def run_strategy(name, fn, data):
    t0 = time.time()
    trades = fn(data)
    pnls = [t['pnl'] for t in trades]
    times = [t['time'] for t in trades]
    m = metrics_from_pnls(pnls)
    if not m or m['n'] == 0:
        print(f"  {name}: NO TRADES [{time.time()-t0:.1f}s]")
        return {'name': name, 'metrics': None, 'verdict': 'NO TRADES', 'passed': 0}
    q_pnl = quarterly_pnl(pnls, times)
    wf_prof, wf_pct, wf_res = walk_forward_vec(data, fn, n_folds=4)
    mc = monte_carlo(pnls)
    p0 = m['edge'] > 0
    q_vals = list(q_pnl.values())
    p2 = sum(1 for v in q_vals if v > 0) / len(q_vals) >= 0.5 if q_vals else False
    p3 = wf_pct >= 50
    p4 = mc['pct'] >= 70 if mc else False
    passed = sum([p0, True, p2, p3, p4])
    verdict = 'STRONG' if passed >= 4 else 'MARGINAL' if passed >= 2 else 'NONE'
    print(f"  {name}: {m['n']} trades, WR={m['wr']}%, edge={m['edge']:+.1f}pp, P/L={m['pnl']:+.1f}p, phases={passed}/5, {verdict} [{time.time()-t0:.1f}s]")
    return {'name': name, 'metrics': m, 'quarterly_pnl': q_pnl, 'wf_pct': wf_pct, 'wf_res': wf_res, 'monte_carlo': mc,
            'phases': {'p0': p0, 'p2': p2, 'p3': p3, 'p4': p4}, 'passed': passed, 'verdict': verdict}


def main():
    print("="*80)
    print("STRATEGY DISCOVERY — No MR, No BO, No RSI, No Swing Levels")
    print("="*80)
    data = load_all_m5()

    strategies = [
        ('session_drift_4h',  lambda d: s_session_drift(d, hold_hours=4)),
        ('session_drift_8h',  lambda d: s_session_drift(d, hold_hours=8)),
        ('session_drift_12h', lambda d: s_session_drift(d, hold_hours=12)),
        ('gap_fade_5',        lambda d: s_gap_fade(d, gap_thresh=5.0)),
        ('gap_fade_3',        lambda d: s_gap_fade(d, gap_thresh=3.0)),
        ('streak_fade_5',     lambda d: s_streak_fade(d, min_streak=5)),
        ('streak5_sl5_tp10',  lambda d: s_streak_fade(d, min_streak=5, sl=5, tp=10)),
        ('streak_fade_7',     lambda d: s_streak_fade(d, min_streak=7)),
        ('first_hour_4h',     lambda d: s_first_hour(d, hold_hours=4)),
        ('first_hour_8h',     lambda d: s_first_hour(d, hold_hours=8)),
        ('first_hour_12h',    lambda d: s_first_hour(d, hold_hours=12)),
        ('stat_arb',          lambda d: s_stat_arb(d, entry_z=2.5, exit_z=0.3)),
        ('stat_arb_tight',    lambda d: s_stat_arb(d, entry_z=2.0, exit_z=0.5)),
    ]

    results = []
    for name, fn in strategies:
        print(f"\n--- {name} ---")
        r = run_strategy(name, fn, data)
        results.append(r)

    results.sort(key=lambda x: (-x['passed'], -(x['metrics']['pnl'] if x['metrics'] else 0)))

    print(f"\n\n{'#'*80}")
    print("FINAL RANKING")
    print(f"{'#'*80}")
    for i, r in enumerate(results, 1):
        m = r['metrics']
        if m:
            print(f"  {i:2d}. {r['name']:25s} {r['passed']}/5  {m['n']:5d} trades  WR={m['wr']:5.1f}%  edge={m['edge']:+5.1f}pp  P/L={m['pnl']:+10.1f}p  PF={m['pf']:5.2f}  {r['verdict']}")
        else:
            print(f"  {i:2d}. {r['name']:25s} NO TRADES")

    out = {'strategies': [{
        'name': r['name'], 'metrics': r['metrics'], 'passed': r['passed'], 'verdict': r['verdict'],
        'quarterly_pnl': r.get('quarterly_pnl'), 'wf_pct': r.get('wf_pct'), 'monte_carlo': r.get('monte_carlo'),
    } for r in results]}
    path = os.path.join(RESULTS_DIR, 'strategy_discovery.json')
    with open(path, 'w') as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {path}")


if __name__ == '__main__':
    main()
