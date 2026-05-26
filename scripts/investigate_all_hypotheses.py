"""
Investigate ALL 5 hypotheses from v615_HYPOTHESIS_CODEX.md
Uses FXCM ForexConnect API exclusively (no Railway logs).
v2: Uses actual entry price as current_price for signal reconstruction.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PIP = 0.01
MEAN_REVERSION_THRESHOLD = 35
RSI_PERIOD = 14

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 1.5, 'buffer_pips': -1.0},
    'GBP/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 1.5, 'buffer_pips': -1.0},
    'AUD/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 5.0, 'buffer_pips': 3.0},
}

DEPLOY_UTC = datetime(2026, 5, 26, 6, 44)

STATEMENT = {
    '224845957': ('GBP/JPY', 'SHORT', 203.505, -100.00, '5/24', '6:01', 'PM'),
    '224845991': ('EUR/JPY', 'SHORT', 171.292, -100.00, '5/24', '6:02', 'PM'),
    '224845995': ('AUD/JPY', 'LONG', 103.633, 100.00, '5/24', '6:29', 'PM'),
    '224846422': ('GBP/JPY', 'SHORT', 203.542, -100.00, '5/24', '7:07', 'PM'),
    '224848262': ('AUD/JPY', 'LONG', 103.377, 100.00, '5/24', '10:57', 'PM'),
    '224851273': ('EUR/JPY', 'LONG', 171.729, -100.00, '5/25', '7:55', 'AM'),
    '224851850': ('GBP/JPY', 'LONG', 212.637, -100.00, '5/25', '9:57', 'AM'),
    '224852507': ('AUD/JPY', 'LONG', 104.311, -100.00, '5/25', '11:57', 'AM'),
    '224857549': ('EUR/JPY', 'SHORT', 170.582, -100.00, '5/25', '9:43', 'PM'),
    '224858596': ('GBP/JPY', 'SHORT', 212.633, -56.29, '5/26', '1:07', 'AM'),
    '224858584': ('AUD/JPY', 'SHORT', 103.184, -100.00, '5/26', '1:16', 'AM'),
    '224859234': ('EUR/JPY', 'LONG', 185.074, 126.88, '5/26', '3:05', 'AM'),
    '224859809': ('GBP/JPY', 'LONG', 214.526, None, '5/26', '4:46', 'AM'),
    '224861555': ('EUR/JPY', 'SHORT', 185.225, None, '5/26', '8:05', 'AM'),
    '224861935': ('AUD/JPY', 'SHORT', 114.140, None, '5/26', '9:01', 'AM'),
}

def edt_to_utc(dt_str, time_str, ap):
    mo = int(dt_str.split('/')[0])
    dy = int(dt_str.split('/')[1])
    h = int(time_str.split(':')[0])
    m = int(time_str.split(':')[1])
    if ap == 'PM' and h != 12: h += 12
    if ap == 'AM' and h == 12: h = 0
    h += 4
    if h >= 24: h -= 24; dy += 1
    return datetime(2026, mo, dy, h, m)

def calc_adx_and_di(df, period=14):
    high = pd.to_numeric(df['BidHigh'], errors='coerce')
    low = pd.to_numeric(df['BidLow'], errors='coerce')
    close = pd.to_numeric(df['BidClose'], errors='coerce')
    plus_dm = high.diff(); minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean().replace(0, np.nan)
    plus_di = 100 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(period).mean() / atr)
    return np.array(plus_di, dtype=float), np.array(minus_di, dtype=float)

def calc_rsi(df, period=14):
    close = pd.to_numeric(df['BidClose'], errors='coerce')
    delta = close.diff()
    gain = delta.where(delta > 0, 0)
    loss = -delta.where(delta < 0, 0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return np.array(rsi, dtype=float)

def detect_swing_highs_lows(df):
    highs = pd.to_numeric(df['BidHigh'], errors='coerce').values
    lows = pd.to_numeric(df['BidLow'], errors='coerce').values
    n = len(highs)
    swing_highs = np.full(n, np.nan)
    swing_lows = np.full(n, np.nan)
    is_swing_high = np.zeros(n, dtype=bool)
    is_swing_low = np.zeros(n, dtype=bool)
    for i in range(1, n - 1):
        if highs[i] > highs[i-1] and highs[i] > highs[i+1]:
            swing_highs[i] = highs[i]; is_swing_high[i] = True
        if lows[i] < lows[i-1] and lows[i] < lows[i+1]:
            swing_lows[i] = lows[i]; is_swing_low[i] = True
    return swing_highs, swing_lows, is_swing_high, is_swing_low

def get_nearest_swing(swing_array, cp, is_sw, lookback=20):
    indices = np.where(is_sw)[0]
    if len(indices) == 0: return None, None
    recent = [i for i in indices if i >= len(swing_array) - lookback]
    if len(recent) == 0: recent = indices[-lookback:] if len(indices) >= lookback else indices
    vals = swing_array[recent]
    dists = np.abs(vals - cp)
    bi = recent[np.argmin(dists)]
    return float(swing_array[bi]), int(bi)

def fix_dt(s):
    s = str(s)
    return s[:19] if len(s) > 19 else s

def analyze_trade(tid, pair, direction, entry_price, pnl, edt_date, edt_time, ampm):
    utc_entry = edt_to_utc(edt_date, edt_time, ampm)
    version = 'v6.15' if utc_entry >= DEPLOY_UTC else 'v6.13'
    if pnl is not None and pnl > 0: outcome = 'WIN'
    elif pnl is not None and pnl <= 0: outcome = 'LOSS'
    else: outcome = 'OPEN'

    pip_mult = PAIRS_CONFIG.get(pair, {}).get('pip_mult', 0.01)
    breakout_conf_pips = PAIRS_CONFIG.get(pair, {}).get('breakout_conf_pips', 3.0)
    buffer_pips = PAIRS_CONFIG.get(pair, {}).get('buffer_pips')

    h1 = fx.get_history(pair, 'H1', utc_entry - timedelta(days=3), utc_entry + timedelta(hours=4))
    if h1 is None or len(h1) < 30:
        return {'tid': tid, 'error': 'insufficient H1 data'}

    df1 = pd.DataFrame(h1)
    h1_times = np.array([datetime.strptime(fix_dt(str(x)), '%Y-%m-%d %H:%M:%S') for x in df1['Date']])
    n = len(h1_times)
    entry_idx = None
    for i in range(n - 1):
        if h1_times[i] <= utc_entry < h1_times[i + 1]: entry_idx = i; break
    if entry_idx is None and h1_times[-1] <= utc_entry: entry_idx = n - 1
    if entry_idx is None: return {'tid': tid, 'error': 'entry time not in H1 range'}

    current_price = entry_price
    pip_mult = 0.01

    rsi = calc_rsi(df1, RSI_PERIOD)
    rsi_val = float(rsi[entry_idx]) if entry_idx >= RSI_PERIOD and not np.isnan(rsi[entry_idx]) else None

    swing_highs, swing_lows, is_sh, is_sl = detect_swing_highs_lows(df1)
    nearest_high, _ = get_nearest_swing(swing_highs, current_price, is_sh)
    nearest_low, _ = get_nearest_swing(swing_lows, current_price, is_sl)

    six_bar_uptrend = None; six_bar_downtrend = None; above_first = None
    if entry_idx >= 5:
        closes = pd.to_numeric(df1['BidClose'], errors='coerce').values[entry_idx-5:entry_idx+1]
        first_close = closes[0]
        above_first = int(sum(1 for c in closes[1:] if c > first_close))
        six_bar_uptrend = above_first >= 4
        six_bar_downtrend = above_first <= 2

    dist_to_high = abs(current_price - nearest_high) / pip_mult if nearest_high is not None else None
    dist_to_low = abs(current_price - nearest_low) / pip_mult if nearest_low is not None else None

    signal = None; level_type = None; entry_level = None

    if direction == 'SHORT':
        if nearest_high is not None and (six_bar_uptrend is None or not six_bar_uptrend):
            if dist_to_high is not None and dist_to_high <= MEAN_REVERSION_THRESHOLD:
                if rsi_val is not None and rsi_val > 65:
                    signal = 'MR_SHORT'; level_type = 'SWING_HIGH_REJECTION'; entry_level = nearest_high
        if nearest_low is not None and signal is None and (six_bar_uptrend is None or not six_bar_uptrend):
            if current_price < nearest_low:
                dist = abs(current_price - nearest_low) / pip_mult
                if dist >= breakout_conf_pips and dist <= MEAN_REVERSION_THRESHOLD:
                    if rsi_val is not None and rsi_val < 60:
                        signal = 'BO_SHORT'; level_type = 'SWING_LOW_BREAK'; entry_level = nearest_low
    elif direction == 'LONG':
        if nearest_low is not None and (six_bar_downtrend is None or not six_bar_downtrend):
            if dist_to_low is not None and dist_to_low <= MEAN_REVERSION_THRESHOLD:
                if rsi_val is not None and rsi_val < 35:
                    signal = 'MR_LONG'; level_type = 'SWING_LOW_BOUNCE'; entry_level = nearest_low
        if nearest_high is not None and signal is None and (six_bar_downtrend is None or not six_bar_downtrend):
            if current_price > nearest_high:
                dist = abs(current_price - nearest_high) / pip_mult
                if dist >= breakout_conf_pips and dist <= MEAN_REVERSION_THRESHOLD:
                    if rsi_val is not None and rsi_val > 40:
                        signal = 'BO_LONG'; level_type = 'SWING_HIGH_BREAK'; entry_level = nearest_high

    expected_entry = None
    if signal in ('BO_SHORT', 'BO_LONG') and entry_level is not None:
        if buffer_pips is not None:
            buf = buffer_pips * pip_mult
            expected_entry = float(entry_level + buf) if direction == 'LONG' else float(entry_level - buf)
    entry_matches = None
    if expected_entry is not None:
        entry_matches = abs(entry_price - expected_entry) / PIP < 0.5

    di_p, di_n = calc_adx_and_di(df1)
    h1_di_bullish = None
    if entry_idx >= RSI_PERIOD:
        dp = float(di_p[entry_idx]) if not np.isnan(di_p[entry_idx]) else 0
        dn = float(di_n[entry_idx]) if not np.isnan(di_n[entry_idx]) else 0
        h1_di_bullish = dp > dn if (dp + dn) > 0 else None

    h4 = fx.get_history(pair, 'H4', utc_entry - timedelta(days=5), utc_entry + timedelta(hours=4))
    h4_di_bullish = None; h4_di_plus = None; h4_di_minus = None
    if h4 is not None and len(h4) > 20:
        df4 = pd.DataFrame(h4)
        h4_di_p, h4_di_n = calc_adx_and_di(df4)
        h4_times = np.array([datetime.strptime(fix_dt(str(x)), '%Y-%m-%d %H:%M:%S') for x in df4['Date']])
        h4_idx = None
        for i in range(len(h4_times) - 1):
            if h4_times[i] <= utc_entry < h4_times[i + 1]: h4_idx = i; break
        if h4_idx is None and len(h4_times) > 0 and h4_times[-1] <= utc_entry: h4_idx = len(h4_times) - 1
        if h4_idx is None: h4_idx = 0
        if h4_idx >= 14:
            dp4 = float(h4_di_p[h4_idx]) if not np.isnan(h4_di_p[h4_idx]) else 0
            dn4 = float(h4_di_n[h4_idx]) if not np.isnan(h4_di_n[h4_idx]) else 0
            h4_di_bullish = dp4 > dn4 if (dp4 + dn4) > 0 else None
            h4_di_plus = dp4; h4_di_minus = dn4

    trend_align = 'UNKNOWN'
    if h1_di_bullish is not None:
        if direction == 'LONG': trend_align = 'WITH' if h1_di_bullish else 'AGAINST'
        else: trend_align = 'AGAINST' if h1_di_bullish else 'WITH'
    h4_align = 'UNKNOWN'
    if h4_di_bullish is not None:
        if direction == 'LONG': h4_align = 'WITH' if h4_di_bullish else 'AGAINST'
        else: h4_align = 'AGAINST' if h4_di_bullish else 'WITH'

    return {
        'tid': tid, 'pair': pair, 'dir': direction, 'entry': entry_price,
        'version': version, 'outcome': outcome, 'pnl': pnl,
        'utc_entry': str(utc_entry), 'signal_type': signal, 'level_type': level_type,
        'rsi': rsi_val,
        'nearest_high': nearest_high, 'nearest_low': nearest_low,
        'entry_level': entry_level, 'expected_entry': expected_entry,
        'entry_matches': entry_matches,
        'dist_to_high_pips': float(dist_to_high) if dist_to_high is not None else None,
        'dist_to_low_pips': float(dist_to_low) if dist_to_low is not None else None,
        'six_bar_uptrend': bool(six_bar_uptrend) if six_bar_uptrend is not None else None,
        'six_bar_downtrend': bool(six_bar_downtrend) if six_bar_downtrend is not None else None,
        'six_bar_above_first': above_first,
        'h1_di_bullish': h1_di_bullish,
        'h1_di_plus': float(di_p[entry_idx]) if entry_idx < len(di_p) and not np.isnan(di_p[entry_idx]) else None,
        'h1_di_minus': float(di_n[entry_idx]) if entry_idx < len(di_n) and not np.isnan(di_n[entry_idx]) else None,
        'h4_di_bullish': h4_di_bullish, 'h4_di_plus': h4_di_plus, 'h4_di_minus': h4_di_minus,
        'trend_alignment': trend_align, 'h4_alignment': h4_align,
    }

fx = ForexConnect()
fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)

results = []
for tid in sorted(STATEMENT.keys()):
    pair, direction, entry_price, pnl, edt_date, edt_time, ampm = STATEMENT[tid]
    print(f"Analyzing {tid} {pair} {direction} entry={entry_price:.3f}...", end=' ')
    row = analyze_trade(tid, pair, direction, entry_price, pnl, edt_date, edt_time, ampm)
    results.append(row)
    if 'error' in row:
        print(f"ERROR: {row['error']}")
    else:
        rsi_s = f"{row['rsi']:.1f}" if row['rsi'] is not None else '?'
        h1_s = 'BULL' if row['h1_di_bullish'] else ('BEAR' if row['h1_di_bullish'] is not None else '?')
        print(f"sig={row['signal_type']} rsi={rsi_s} 6bar={row['six_bar_above_first']} H1={h1_s} align={row['trend_alignment']}")

fx.logout()

os.makedirs('results/hypothesis', exist_ok=True)
with open('results/hypothesis/reconstructed_signals.json', 'w') as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nSaved {len(results)} records to results/hypothesis/reconstructed_signals.json")

# ===== HYPOTHESIS ANALYSIS =====
print("\n\n" + "=" * 80)
print("HYPOTHESIS ANALYSIS (5 Hypotheses)")
print("=" * 80)

valid = [r for r in results if 'error' not in r]
closed = [r for r in valid if r['outcome'] in ('WIN', 'LOSS')]

# --- HYPOTHESIS C: AUD/JPY SHORT #224861935 signal type ---
print("\n--- HYPOTHESIS C: AUD/JPY SHORT #224861935 signal type ---")
hc = [r for r in valid if r['tid'] == '224861935']
if hc:
    r = hc[0]
    print(f"  Signal: {r['signal_type']}")
    print(f"  Level type: {r['level_type']}")
    print(f"  Nearest high: {r['nearest_high']}")
    print(f"  Nearest low: {r['nearest_low']}")
    print(f"  RSI: {r['rsi']:.1f}")
    print(f"  6-bar above_first: {r['six_bar_above_first']}")
    print(f"  H1 DI: +{r['h1_di_plus']:.1f} / -{r['h1_di_minus']:.1f}")
    print(f"  Trend alignment: {r['trend_alignment']}")
else:
    print("  NOT FOUND")

# --- HYPOTHESIS D: MR vs BO WR ---
print("\n--- HYPOTHESIS D: MR vs BO signal WR comparison ---")
for sig_type in ['MR_SHORT', 'BO_SHORT', 'MR_LONG', 'BO_LONG', None]:
    trades = [r for r in closed if r['signal_type'] == sig_type]
    sig_name = sig_type if sig_type is not None else 'NO_MATCH'
    if trades:
        wins = sum(1 for r in trades if r['outcome'] == 'WIN')
        wr = wins / len(trades) * 100
        print(f"  {sig_name:15s}: {wins}/{len(trades)} = {wr:.0f}% WR")
        for r in trades:
            h1_s = 'BULL' if r['h1_di_bullish'] else ('BEAR' if r['h1_di_bullish'] is not None else '?')
            print(f"    {r['tid']} {r['pair']:7s} {r['dir']:5s} rsi={r['rsi']:.1f} "
                  f"6bar={r['six_bar_above_first']} H1={h1_s} align={r['trend_alignment']:7s} -> {r['outcome']}")
    else:
        print(f"  {sig_name:15s}: 0 trades")

# Combined MR vs BO
mr_trades = [r for r in closed if r['signal_type'] and 'MR' in r['signal_type']]
bo_trades = [r for r in closed if r['signal_type'] and 'BO' in r['signal_type']]
no_match_trades = [r for r in closed if r['signal_type'] is None]
print(f"\n  {'MR (combined)':15s}: {sum(1 for r in mr_trades if r['outcome']=='WIN')}/{len(mr_trades)} = {sum(1 for r in mr_trades if r['outcome']=='WIN')/len(mr_trades)*100:.0f}% WR" if mr_trades else "")
print(f"  {'BO (combined)':15s}: {sum(1 for r in bo_trades if r['outcome']=='WIN')}/{len(bo_trades)} = {sum(1 for r in bo_trades if r['outcome']=='WIN')/len(bo_trades)*100:.0f}% WR" if bo_trades else "")
print(f"  {'NO_MATCH':15s}: {sum(1 for r in no_match_trades if r['outcome']=='WIN')}/{len(no_match_trades)} = {sum(1 for r in no_match_trades if r['outcome']=='WIN')/len(no_match_trades)*100:.0f}% WR" if no_match_trades else "")

# --- HYPOTHESIS A: 6-bar vs DI disagreement ---
print("\n--- HYPOTHESIS A: 6-bar H1 filter vs DI disagreement ---")
discordant = []
for r in valid:
    if r['h1_di_bullish'] is None or r['six_bar_uptrend'] is None: continue
    di_bull = r['h1_di_bullish']
    six_up = r['six_bar_uptrend']
    six_down = r['six_bar_downtrend']
    if di_bull and six_up: discordant.append((r, 'AGREE_BULL'))
    elif di_bull and not six_up: discordant.append((r, 'DISAGREE_NB'))
    elif not di_bull and six_down: discordant.append((r, 'AGREE_BEAR'))
    elif not di_bull and not six_down: discordant.append((r, 'DISAGREE_NB'))

agreements = [t for t in discordant if 'AGREE' in t[1]]
disagreements = [t for t in discordant if 'DISAGREE' in t[1]]
total = len(agreements) + len(disagreements)
if total > 0:
    print(f"  Total trades with both signals: {total}")
    print(f"  Agree with DI: {len(agreements)} ({len(agreements)/total*100:.0f}%)")
    print(f"  Disagree (6-bar says neutral but DI has direction): {len(disagreements)} ({len(disagreements)/total*100:.0f}%)")
    print(f"\n  Disagreement details (DI says one thing, 6-bar says neutral):")
    for t, label in disagreements:
        r = t
        h1_s = 'BULL' if r['h1_di_bullish'] else 'BEAR'
        print(f"    {r['tid']} {r['pair']:7s} {r['dir']:5s} DI={h1_s} "
              f"6bar_above={r['six_bar_above_first']} align={r['trend_alignment']:7s} -> {r['outcome']}")
else:
    print("  No trades with both signals available")

# --- HYPOTHESIS E: H1 DI filter hypothetical ---
print("\n--- HYPOTHESIS E: Would H1 DI filter have blocked the losers? ---")
print("  Rule: If H1 +DI > -DI -> block SHORT. If H1 -DI > +DI -> block LONG.")
blocked = []; allowed = []
for r in closed:
    if r['h1_di_bullish'] is None: continue
    block = (r['dir'] == 'SHORT' and r['h1_di_bullish']) or (r['dir'] == 'LONG' and not r['h1_di_bullish'])
    (blocked if block else allowed).append(r)

if blocked:
    wins = sum(1 for r in blocked if r['outcome'] == 'WIN')
    losses = sum(1 for r in blocked if r['outcome'] == 'LOSS')
    print(f"  Would BLOCK: {len(blocked)} trades ({wins} wins, {losses} losses)")
    for r in blocked:
        print(f"    {r['tid']} {r['pair']:7s} {r['dir']:5s} sig={r['signal_type']} align={r['trend_alignment']} -> {r['outcome']}")
if allowed:
    wins = sum(1 for r in allowed if r['outcome'] == 'WIN')
    losses = sum(1 for r in allowed if r['outcome'] == 'LOSS')
    print(f"  Would ALLOW: {len(allowed)} trades ({wins} wins, {losses} losses)")
    wr_allow = wins/len(allowed)*100 if allowed else 0
    wr_block = sum(1 for r in blocked if r['outcome']=='WIN')/len(blocked)*100 if blocked else 0
    print(f"    Allowed WR: {wr_allow:.0f}%  Blocked WR (if taken anyway): {wr_block:.0f}%")

# Summary
print(f"\n  If H1 DI filter applied to all 12 closed trades:")
print(f"    Blocked: {len(blocked)} trades (would skip)")
print(f"    Allowed: {len(allowed)} trades")
if allowed:
    all_wins = sum(1 for r in allowed if r['outcome'] == 'WIN')
    all_losses = sum(1 for r in allowed if r['outcome'] == 'LOSS')
    print(f"    Net WR after filter: {all_wins}/{len(allowed)} = {all_wins/len(allowed)*100:.0f}%")

# --- HYPOTHESIS B: Negative buffer analysis ---
print("\n--- HYPOTHESIS B: Negative buffer conversion analysis ---")
print("  Only relevant for LIMIT (BO) entries with negative buffer.")
print("  Trades that were actually LIMIT entries:")
for r in closed + [r for r in valid if r['outcome'] == 'OPEN']:
    if r['signal_type'] in ('BO_LONG', 'BO_SHORT'):
        if r['expected_entry'] is not None:
            buf_val = r['entry'] - r['entry_level'] if r['entry_level'] is not None else 0
            dir_sign = 1 if r['dir'] == 'LONG' else -1
            actual_buffer = (r['entry'] - r['entry_level']) / PIP * (-1 if r['dir'] == 'SHORT' else 1) if r['entry_level'] else None
            print(f"  {r['tid']} {r['pair']:7s} {r['dir']:5s} swing={r['entry_level']:.3f} "
                  f"entry={r['entry']:.3f} buf={actual_buffer:+.1f}p "
                  f"align={r['trend_alignment']:7s} -> {r['outcome']}")

print("\n--- INVESTIGATION COMPLETE ---")
print(f"Results saved to results/hypothesis/reconstructed_signals.json")
