"""
Diagnose why 3 BO LONG trades all failed:
  - TID=224833098 EUR/JPY LONG entry=184.686 -> -19.6p heading to SL
  - TID=224833092 AUD/JPY LONG entry=113.353 -> closed +4.9p
  - TID=224834014 GBP/JPY LONG entry=213.602 -> -17.1p (refired at same level)
  
Reconstructs signal conditions at entry time for each trade.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from forexconnect import ForexConnect

FXCM_USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
FXCM_PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

RSI_PERIOD = 14
SIGNAL_DAYS = 5
ADX_STRONG_TREND = 40
ADX_RANGE = 25
MEAN_REVERSION_THRESHOLD = 35.0
COOLDOWN_MINUTES = 30
MIN_SL_PIPS = 25

PAIRS_CONFIG = {
    'EUR/JPY': {'digits': 3, 'pip_mult': 0.01, 'max_spread': 3.0},
    'GBP/JPY': {'digits': 3, 'pip_mult': 0.01, 'max_spread': 3.0},
    'AUD/JPY': {'digits': 3, 'pip_mult': 0.01, 'max_spread': 3.0},
}

def get_history(fx, instrument, timeframe, date_from, date_to):
    history = fx.get_history(
        instrument=instrument,
        timeframe=timeframe,
        date_from=date_from,
        date_to=date_to
    )
    if history is None or len(history) == 0:
        return None
    df = pd.DataFrame(history)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={
        'BidClose': 'Close', 'BidOpen': 'Open',
        'BidHigh': 'High', 'BidLow': 'Low'
    })
    return df

def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain/loss))
    return df

def calculate_adx(df, period=14):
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
    adx = dx.rolling(window=period).mean()
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    return df

def calculate_swing_points(df):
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
    return df

def get_nearest_swing(df, swing_type='high', current_price=None, lookback=20):
    if current_price is None:
        return None, None
    recent = df.tail(lookback)
    if swing_type == 'high':
        swings = recent[recent['IsSwingHigh'] == True]
        if len(swings) == 0:
            return None, None
        distances = abs(swings['SwingHigh'] - current_price)
        nearest_idx = distances.idxmin()
        return swings.loc[nearest_idx, 'SwingHigh'], nearest_idx
    else:
        swings = recent[recent['IsSwingLow'] == True]
        if len(swings) == 0:
            return None, None
        distances = abs(swings['SwingLow'] - current_price)
        nearest_idx = distances.idxmin()
        return swings.loc[nearest_idx, 'SwingLow'], nearest_idx

def reconstruct_signal(df_h1, df_h4, instrument, signal_time, entry_rate):
    """
    Reconstruct what get_adaptive_signal would have returned at signal_time.
    
    CRITICAL: entry_rate == swing_high for BO LONG (LIMIT_ENTRY at the swing level).
    At signal time, current_price was ABOVE the swing high. We use signal_price 
    (last H1 bar's Close) to check the breakout condition.
    """
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
    digits = PAIRS_CONFIG.get(instrument, {}).get('digits', 3)
    
    # ---- H1 indicators ----
    df_h1 = calculate_rsi(df_h1.copy(), RSI_PERIOD)
    df_h1 = calculate_swing_points(df_h1)
    
    last = df_h1.iloc[-1]
    rsi_value = last['RSI'] if not pd.isna(last['RSI']) else None
    signal_price = float(last['Close'])  # Last bar's close ≈ market price at signal time
    if rsi_value is None:
        return {'error': 'NaN RSI at entry'}
    
    # ---- H4 ADX ----
    df_h4 = calculate_adx(df_h4.copy(), 14)
    if len(df_h4) < 2:
        return {'error': 'Insufficient H4 data'}
    h4_prev = df_h4.iloc[-2]
    adx_value = h4_prev['ADX'] if not pd.isna(h4_prev['ADX']) else 0
    
    # ---- Regime (ADX-based, for logging only in actual code) ----
    if adx_value >= ADX_STRONG_TREND:
        regime = 'TREND'
    elif adx_value <= ADX_RANGE:
        regime = 'RANGE'
    else:
        regime = 'TRANSITION'
    
    # ---- Nearest swing levels (last 20 bars of H1) ----
    nearest_high, _ = get_nearest_swing(df_h1, 'high', entry_rate, lookback=20)
    nearest_low, _ = get_nearest_swing(df_h1, 'low', entry_rate, lookback=20)
    
    # ---- 6-bar trend filter ----
    trend_bar_count = 6
    trend_info = {}
    if len(df_h1) > trend_bar_count:
        closes = df_h1.tail(trend_bar_count)['Close'].values
        first_close = closes[0]
        above_first = sum(1 for c in closes[1:] if c > first_close)
        recent_uptrend = above_first >= 4
        recent_downtrend = above_first <= 2
        trend_info = {
            'above_first_count': int(above_first),
            'recent_uptrend': bool(recent_uptrend),
            'recent_downtrend': bool(recent_downtrend),
            'six_bar_range_pips': round(abs(closes[-1] - first_close) / pip_mult, 1),
            'first_close': round(float(first_close), 5),
            'last_close': round(float(closes[-1]), 5),
        }
    
    # ---- P1 filter check (uses signal_price since that's the market at signal time) ----
    p1_filtered = False
    p1_detail = {}
    if nearest_high is not None:
        dth = abs(signal_price - nearest_high) / pip_mult
        p1_detail['dist_to_high_signal_price_pips'] = round(dth, 1)
        if dth < 2:
            p1_filtered = True
    if nearest_low is not None:
        dtl = abs(signal_price - nearest_low) / pip_mult
        p1_detail['dist_to_low_signal_price_pips'] = round(dtl, 1)
        if dtl < 2:
            p1_filtered = True
    
    # ---- Check each of the 4 signal paths ----
    path_results = []
    winning_signal = None
    best_dist = 999
    signal_type = None
    
    # Path 1 — MR SHORT
    if nearest_high is not None and not trend_info.get('recent_uptrend', False):
        dth = abs(signal_price - nearest_high) / pip_mult
        if dth <= MEAN_REVERSION_THRESHOLD:
            mr_short = rsi_value > 65
            path_results.append({
                'path': 'MR_SHORT', 'level': round(float(nearest_high), digits),
                'dist_pips': round(dth, 1), 'rsi_gate': f'RSI > 65 ({rsi_value:.1f})',
                'fired': bool(mr_short), 'blocked': 'RSI gate' if not mr_short else None
            })
            if mr_short and winning_signal is None:
                winning_signal = 'SHORT'
                signal_type = 'SWING_HIGH_REJECTION'
                best_dist = dth
    elif nearest_high is not None and trend_info.get('recent_uptrend', False):
        path_results.append({
            'path': 'MR_SHORT_BLOCKED', 'level': round(float(nearest_high), digits),
            'reason': 'trend filter: uptrend blocks all SHORTs',
        })
    
    # Path 2 — BO SHORT
    if nearest_low is not None and not trend_info.get('recent_uptrend', False):
        if signal_price < nearest_low:
            dtlb = abs(signal_price - nearest_low) / pip_mult
            if dtlb <= MEAN_REVERSION_THRESHOLD:
                bo_short = rsi_value < 60
                path_results.append({
                    'path': 'BO_SHORT', 'level': round(float(nearest_low), digits),
                    'dist_pips': round(dtlb, 1), 'rsi_gate': f'RSI < 60 ({rsi_value:.1f})',
                    'fired': bool(bo_short), 'blocked': 'RSI gate' if not bo_short else None
                })
                if bo_short and (winning_signal is None or dtlb < best_dist):
                    winning_signal = 'SHORT'
                    signal_type = 'SWING_LOW_BREAK'
                    best_dist = dtlb
    elif nearest_low is not None and not trend_info.get('recent_uptrend', False) and signal_price >= nearest_low:
        path_results.append({
            'path': 'BO_SHORT_BLOCKED', 'level': round(float(nearest_low), digits),
            'reason': f'signal_price {round(signal_price, digits)} >= nearest_low {round(float(nearest_low), digits)} (no breakdown)',
        })
    
    # Path 3 — MR LONG
    if nearest_low is not None:
        if not trend_info.get('recent_downtrend', False):
            dtl = abs(signal_price - nearest_low) / pip_mult
            if dtl <= MEAN_REVERSION_THRESHOLD:
                mr_long = rsi_value < 35
                path_results.append({
                    'path': 'MR_LONG', 'level': round(float(nearest_low), digits),
                    'dist_pips': round(dtl, 1), 'rsi_gate': f'RSI < 35 ({rsi_value:.1f})',
                    'fired': bool(mr_long), 'blocked': 'RSI gate' if not mr_long else None
                })
                if mr_long and (winning_signal is None or dtl < best_dist):
                    winning_signal = 'LONG'
                    signal_type = 'SWING_LOW_BOUNCE'
                    best_dist = dtl
        else:
            path_results.append({
                'path': 'MR_LONG_BLOCKED', 'level': round(float(nearest_low), digits),
                'reason': 'trend filter: downtrend blocks all LONGs',
            })
    
    # Path 4 — BO LONG
    # Entry_rate IS the swing_high (LIMIT_ENTRY targets the level). Signal condition
    # checks if signal_price (last H1 close at bar close) > swing_high.
    if nearest_high is not None:
        if not trend_info.get('recent_downtrend', False):
            _bx_dist = (signal_price - nearest_high) / pip_mult
            if _bx_dist > 0:
                dthb = abs(entry_rate - nearest_high) / pip_mult
                path_results.append({
                    'path': 'BO_LONG', 'level': round(float(nearest_high), digits),
                    'dist_pips': round(dthb, 1),
                    'signal_price': round(signal_price, digits),
                    'rsi_gate': f'RSI > 40 ({rsi_value:.1f})',
                    'fired': bool(rsi_value > 40),
                    'breakout_dist_pips': round(_bx_dist, 2),
                })
                if rsi_value > 40 and (winning_signal is None or dthb < best_dist):
                    winning_signal = 'LONG'
                    signal_type = 'SWING_HIGH_BREAK'
                    best_dist = dthb
            else:
                path_results.append({
                    'path': 'BO_LONG_BLOCKED', 'level': round(float(nearest_high), digits),
                    'signal_price': round(signal_price, digits),
                    'breakout_dist_pips': round(_bx_dist, 2),
                    'reason': f'no breakout (signal_price {round(signal_price, digits)} <= nearest_high {round(float(nearest_high), digits)})',
                })
        else:
            path_results.append({
                'path': 'BO_LONG_BLOCKED', 'level': round(float(nearest_high), digits),
                'reason': 'trend filter: downtrend blocks all LONGs',
            })
    
    result = {
        'entry_time': signal_time.strftime('%Y-%m-%d %H:%M:%S'),
        'entry_rate': entry_rate,
        'rsi_value': round(float(rsi_value), 2),
        'adx_value': round(float(adx_value), 2),
        'regime': regime,
        'signal_price': round(float(signal_price), digits),
        'nearest_swing_high': round(float(nearest_high), digits) if nearest_high else None,
        'nearest_swing_low': round(float(nearest_low), digits) if nearest_low else None,
        'p1_filtered': p1_filtered,
        'p1_detail': p1_detail,
        'trend_filter': trend_info,
        'signal_paths': path_results,
        'winning_signal': winning_signal,
        'signal_type': signal_type,
        'dist_to_entry_level_pips': round(best_dist, 1) if best_dist < 999 else None,
    }
    return result


TRADE_IDS = ('224833098', '224833092', '224833352', '224834014')

def get_trade_details(fx):
    """Get entry times for trades from CLOSED_TRADES."""
    trades = {}
    
    closed_trades = fx.get_table(ForexConnect.CLOSED_TRADES)
    if closed_trades.size == 0:
        return trades
    
    cols = closed_trades.get_row(0).columns
    cn = {cols.get(j).id: j for j in range(cols.size)}
    for k in range(closed_trades.size):
        t = closed_trades.get_row(k)
        tid = str(t.get_cell(cn['trade_id']))
        if tid not in TRADE_IDS:
            continue
        inst = str(t.get_cell(cn['instrument']))
        bs = str(t.get_cell(cn['buy_sell']))
        entry = float(t.get_cell(cn['open_rate']))
        otime = t.get_cell(cn['open_time'])
        close_rate = float(t.get_cell(cn['close_rate']))
        close_time = str(t.get_cell(cn['close_time']))[:19]
        pl = float(t.get_cell(cn['pl']) or 0)
        direction = 'LONG' if bs.upper() == 'B' else 'SHORT'
        trades[tid] = {
            'instrument': inst, 'direction': direction,
            'entry_rate': entry, 'open_time': otime,
            'close_rate': close_rate, 'close_time': close_time,
            'pl': pl, 'source': 'CLOSED_TRADES'
        }
    
    return trades


def main():
    fx = ForexConnect()
    fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD,
             url=FXCM_URL, connection=FXCM_CONNECTION)
    print("[DIAGNOSE] Connected to FXCM\n")
    
    trades_info = get_trade_details(fx)
    
    if not trades_info:
        print("[ERROR] No target trades found in CLOSED_TRADES")
        fx.logout()
        sys.exit(1)
    
    print("=" * 80)
    print("FOUND TRADES:")
    print("=" * 80)
    for tid, info in sorted(trades_info.items()):
        ot = str(info['open_time'])[:19] if hasattr(info['open_time'], 'strftime') else str(info['open_time'])[:19]
        pip_mult = PAIRS_CONFIG.get(info['instrument'], {}).get('pip_mult', 0.01)
        direction = 1 if info['direction'] == 'LONG' else -1
        pips = (info['close_rate'] - info['entry_rate']) / pip_mult * direction
        print(f"  TID={tid} {info['instrument']} {info['direction']} "
              f"entry={info['entry_rate']} opened={ot} "
              f"closed={info['close_time']} close={info['close_rate']} "
              f"pips={pips:.1f}")
    
    print()
    print("=" * 80)
    print("RECONSTRUCTING SIGNAL CONDITIONS")
    print("(Signal checked at H1 bar close ~min50 before entry)")
    print("=" * 80)
    
    for tid, info in sorted(trades_info.items()):
        print(f"\n{'─' * 70}")
        print(f"TRADE: TID={tid} {info['instrument']} {info['direction']}")
        print(f"{'─' * 70}")
        
        instrument = info['instrument']
        entry_rate = info['entry_rate']
        ot = info['open_time']
        entry_time = ot if isinstance(ot, datetime) else pd.to_datetime(ot)
        
        # Signal was checked at H1 bar close (~min50) BEFORE entry
        # Truncate to start of entry hour -> last H1 bar is the one bot evaluated
        signal_time = entry_time.replace(minute=0, second=0, microsecond=0)
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
        digits = PAIRS_CONFIG.get(instrument, {}).get('digits', 3)
        
        # Fetch H1 data up to signal time (start of entry hour)
        h1_from = signal_time - timedelta(days=SIGNAL_DAYS)
        h1_to = signal_time
        df_h1 = get_history(fx, instrument, 'H1', h1_from, h1_to)
        
        # Fetch H4 data up to signal time
        h4_from = signal_time - timedelta(days=10)
        h4_to = signal_time
        df_h4 = get_history(fx, instrument, 'H4', h4_from, h4_to)
        
        if df_h1 is None or len(df_h1) < 30:
            print(f"  ⚠️  Insufficient H1 data ({len(df_h1) if df_h1 is not None else 0} bars)")
            continue
        
        if df_h4 is None or len(df_h4) < 20:
            print(f"  ⚠️  Insufficient H4 data ({len(df_h4) if df_h4 is not None else 0} bars)")
            continue
        
        result = reconstruct_signal(df_h1, df_h4, instrument, signal_time, entry_rate)
        
        if 'error' in result:
            print(f"  ❌ {result['error']}")
            continue
        
        # Print signal conditions
        print(f"  Entry time:      {result['entry_time']}")
        print(f"  Entry rate:      {entry_rate}")
        print(f"")
        print(f"  📊 MARKET CONDITIONS")
        print(f"     RSI:           {result['rsi_value']}")
        print(f"     ADX:           {result['adx_value']}")
        print(f"     Regime:        {result['regime']}")
        print(f"")
        print(f"  🎯 SWING LEVELS (nearest in last 20 H1 bars)")
        print(f"     Nearest high:  {result['nearest_swing_high']}")
        print(f"     Nearest low:   {result['nearest_swing_low']}")
        
        dist_to_high = abs(entry_rate - result['nearest_swing_high']) / pip_mult if result['nearest_swing_high'] else None
        dist_to_low = abs(entry_rate - result['nearest_swing_low']) / pip_mult if result['nearest_swing_low'] else None
        print(f"     Dist to high:  {dist_to_high:.1f} pips" if dist_to_high else "     Dist to high: N/A")
        print(f"     Dist to low:   {dist_to_low:.1f} pips" if dist_to_low else "     Dist to low: N/A")
        
        tf = result.get('trend_filter', {})
        print(f"")
        print(f"  📈 TREND FILTER (6 H1 close-vs-first)")
        above = tf.get('above_first_count', '?')
        print(f"     Bars above first: {above}/5")
        print(f"     Recent uptrend:   {tf.get('recent_uptrend', '?')} (blocks SHORT)")
        print(f"     Recent downtrend: {tf.get('recent_downtrend', '?')} (blocks LONG)")
        print(f"     6-bar range:      {tf.get('six_bar_range_pips', '?')} pips")
        
        print(f"")
        print(f"  🧪 P1 DISTANCE FILTER")
        if result['p1_detail']:
            for k, v in result['p1_detail'].items():
                print(f"     {k}: {v}")
        print(f"     Filtered:      {result['p1_filtered']}")
        
        print(f"")
        print(f"  🔍 SIGNAL PATHS (checked in priority order)")
        for sp in result['signal_paths']:
            if '_BLOCKED' in sp['path']:
                print(f"     [{sp['path']}] {sp.get('reason', 'blocked')}")
            else:
                fired_mark = "✅ FIRED" if sp['fired'] else "❌ Blocked"
                blocked_reason = f" ({sp['blocked']})" if sp.get('blocked') else ""
                rsi_info = sp.get('rsi_gate', '')
                print(f"     [{sp['path']}] level={sp['level']} dist={sp['dist_pips']}p "
                      f"{rsi_info} → {fired_mark}{blocked_reason}")
        
        print(f"")
        print(f"  🏆 WINNING SIGNAL: {result['winning_signal']} {result['signal_type']} "
              f"(entry dist={result['dist_to_entry_level_pips']} pips)")
        
        # Additional analysis
        if result['winning_signal'] == 'LONG' and result['signal_type'] == 'SWING_HIGH_BREAK':
            dist = result['dist_to_entry_level_pips']
            print(f"")
            print(f"  ⚠️  FALSE BREAKOUT RISK ANALYSIS")
            print(f"     Entry is {dist:.1f} pips ABOVE nearest swing high")
            print(f"     BO LONG requires price to continue UPWARD after breakout")
            print(f"     Spread support: ATR-based stop = {MIN_SL_PIPS} pips below entry")
            print(f"     SL rate: {entry_rate - (MIN_SL_PIPS * pip_mult):.{digits}f}")
            print(f"     False breakout risk: MEDIUM (entry is just {dist:.1f}p above level)")
        
        if 'close_rate' in info:
            close_rate = info['close_rate']
            exit_pips = (close_rate - entry_rate) / pip_mult
            print(f"")
            print(f"  📍 ACTUAL OUTCOME")
            print(f"     Closed at: {close_rate} ({exit_pips:+.1f} pips)")
            print(f"     Expected TP: {entry_rate + (20 * pip_mult):.{digits}f} (+20p)")
            print(f"     Expected SL: {entry_rate - (25 * pip_mult):.{digits}f} (-25p)")
            print(f"     Closed {abs(exit_pips):.1f}p from entry — NOT TP/SL hit (bot label was heuristic)")
    
    fx.logout()
    print(f"\n{'=' * 80}")
    print("[DIAGNOSE] Complete")


if __name__ == '__main__':
    main()
