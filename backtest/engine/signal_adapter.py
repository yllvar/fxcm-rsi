"""
Signal adapter — wraps RSILiveTrader's pure-logic methods for backtesting.
Imports signal detection code from live_trading_production.py to guarantee parity.
"""
import sys, os
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from live_trading_production import (
    RSI_PERIOD, TP_PIPS, MIN_SL_PIPS, ATR_PERIOD,
    BREAKOUT_CONFIRMATION_PIPS, LEVEL_COOLDOWN_HOURS,
    SIGNAL_TIMEFRAME, SIGNAL_DAYS, COOLDOWN_MINUTES,
    MEAN_REVERSION_THRESHOLD, ADX_STRONG_TREND, ADX_RANGE,
    PAIRS_CONFIG,
)


PRE_SESSION_N_BARS = 3


def _get_session(hour):
    if 0 <= hour < 8:
        return 'TOKYO', 0
    elif 8 <= hour < 13:
        return 'LONDON', 8
    elif 13 <= hour < 21:
        return 'NY', 13
    return None, None


def _compute_pre_session_drift(df_h1, current_idx, current_hour):
    """Determine directional drift in bars just before current session opened.
    Returns 'UP', 'DOWN', 'FLAT', or None."""
    result = _get_session(current_hour)
    if result is None or result[0] is None:
        return None
    session, open_hour = result
    pre_hours = [(open_hour - i - 1) % 24 for i in range(PRE_SESSION_N_BARS)]
    drift_bars = []
    for h in pre_hours:
        for idx in range(current_idx - 1, max(0, current_idx - 100), -1):
            if df_h1.iloc[idx]['datetime'].hour == h:
                bar = df_h1.iloc[idx]
                drift_bars.append(1 if bar['Close'] > bar['Open'] else -1)
                break
    if len(drift_bars) < 2:
        return None
    avg = sum(drift_bars) / len(drift_bars)
    if avg > 0.3:
        return 'UP'
    elif avg < -0.3:
        return 'DOWN'
    return 'FLAT'


def compute_indicators(df_h1, df_h4=None):
    """Compute RSI, swing points, ATR on H1; ADX/DI on H4 (time-aligned per H1 bar)."""
    out = df_h1.copy()

    out = _calculate_rsi(out, RSI_PERIOD)
    out = _calculate_atr(out, ATR_PERIOD)
    out = _calculate_swing_points(out)

    if df_h4 is not None and len(df_h4) >= 20:
        df_h4_adx = _calculate_adx(df_h4.copy(), 14)
        h4_vals = df_h4_adx[['datetime', 'ADX', 'PLUS_DI', 'MINUS_DI']].copy().sort_values('datetime')
        h1_times = out[['datetime']].copy().sort_values('datetime')
        merged = pd.merge_asof(
            h1_times, h4_vals, on='datetime', direction='backward'
        )
        merged.index = out.index
        out['H4_ADX'] = merged['ADX']
        out['H4_PLUS_DI'] = merged['PLUS_DI']
        out['H4_MINUS_DI'] = merged['MINUS_DI']
    else:
        out['H4_ADX'] = np.nan
        out['H4_PLUS_DI'] = np.nan
        out['H4_MINUS_DI'] = np.nan

    return out


def evaluate_signal(df_h1, current_idx, pair, trend_filter='h1_6bar'):
    """
    Evaluate signal at current_idx using data up to (and including) current_idx.
    Mirrors get_adaptive_signal() from live_trading_production.py lines 385-596.
    
    trend_filter modes:
      'h1_6bar':   6-bar H1 close count (current)
      'h4_di':     H4 DI cross (+DI > -DI = bullish block SHORT, etc.)
      'consensus': Both h1_6bar AND h4_di must agree to block
    """
    pip_mult = PAIRS_CONFIG.get(pair, {}).get('pip_mult', 0.01)
    breakout_conf = PAIRS_CONFIG.get(pair, {}).get('breakout_conf_pips', BREAKOUT_CONFIRMATION_PIPS)

    current = df_h1.iloc[current_idx]
    current_price = current['Close']
    lookback = current_idx + 1

    if lookback < 30:
        return None

    df_window = df_h1.iloc[:lookback].copy()

    rsi_val = current.get('RSI', np.nan)
    if pd.isna(rsi_val):
        return None

    swing_highs = df_window.loc[df_window['IsSwingHigh'], 'SwingHigh'].dropna()
    swing_lows = df_window.loc[df_window['IsSwingLow'], 'SwingLow'].dropna()

    if len(swing_highs) == 0 or len(swing_lows) == 0:
        return None

    # P1 filter: distance to nearest swing < 2 pips
    nearest_high_val, nearest_high_idx = _get_nearest_swing_val(swing_highs, current_price)
    nearest_low_val, nearest_low_idx = _get_nearest_swing_val(swing_lows, current_price)

    if nearest_high_val is not None:
        dist_h = abs(current_price - nearest_high_val) / pip_mult
        if dist_h < 2:
            return None
    if nearest_low_val is not None:
        dist_l = abs(current_price - nearest_low_val) / pip_mult
        if dist_l < 2:
            return None

    # Trend filter: 6-bar close comparison
    trend_bar_count = 6
    recent_uptrend = False
    recent_downtrend = False
    if lookback >= trend_bar_count:
        closes = df_window.tail(trend_bar_count)['Close'].values
        first_close = closes[0]
        above_first = sum(1 for c in closes[1:] if c > first_close)
        recent_uptrend = above_first >= 4
        recent_downtrend = above_first <= 2

    # H4 DI trend
    plus_di = current.get('H4_PLUS_DI', np.nan)
    minus_di = current.get('H4_MINUS_DI', np.nan)
    di_threshold = 3.0
    h4_bullish = (not pd.isna(plus_di) and not pd.isna(minus_di)
                  and plus_di > minus_di + di_threshold)
    h4_bearish = (not pd.isna(plus_di) and not pd.isna(minus_di)
                  and minus_di > plus_di + di_threshold)

    # Apply trend_filter mode
    if trend_filter == 'h4_di':
        block_short = h4_bullish
        block_long = h4_bearish
    elif trend_filter == 'consensus':
        block_short = recent_uptrend and h4_bullish
        block_long = recent_downtrend and h4_bearish
    else:  # 'h1_6bar' (current)
        block_short = recent_uptrend
        block_long = recent_downtrend

    # Adx regime
    adx_val = current.get('H4_ADX', np.nan)
    if pd.isna(adx_val):
        adx_val = 0
    if adx_val >= ADX_STRONG_TREND:
        regime = 'TREND'
    elif adx_val <= ADX_RANGE:
        regime = 'RANGE'
    else:
        regime = 'TRANSITION'

    signal = None
    entry_level = None
    level_type = None
    bar_low = None
    bar_high = None

    # BO SHORT
    if nearest_low_val is not None and not block_short:
        if current_price < nearest_low_val:
            dist_break = abs(current_price - nearest_low_val) / pip_mult
            if breakout_conf <= dist_break <= MEAN_REVERSION_THRESHOLD:
                if rsi_val < 60:
                    signal = 'SHORT'
                    entry_level = nearest_low_val
                    level_type = 'SWING_LOW_BREAK'
                    if nearest_low_idx is not None:
                        bar_high = df_window.loc[nearest_low_idx, 'High']
                        bar_low = df_window.loc[nearest_low_idx, 'Low']

    # BO LONG
    if signal is None and nearest_high_val is not None and not block_long:
        if current_price > nearest_high_val:
            dist_break = abs(current_price - nearest_high_val) / pip_mult
            if breakout_conf <= dist_break <= MEAN_REVERSION_THRESHOLD:
                if rsi_val > 40:
                    signal = 'LONG'
                    entry_level = nearest_high_val
                    level_type = 'SWING_HIGH_BREAK'
                    if nearest_high_idx is not None:
                        bar_low = df_window.loc[nearest_high_idx, 'Low']
                        bar_high = df_window.loc[nearest_high_idx, 'High']

    if signal is None:
        return None

    # Pre-session drift alignment (v6.21+)
    current_hour = current['datetime'].hour if hasattr(current, 'datetime') else None
    if current_hour is not None:
        pre_drift = _compute_pre_session_drift(df_h1, current_idx, current_hour)
    else:
        pre_drift = None
    session_aligned = (
        pre_drift is not None and
        ((signal == 'LONG' and pre_drift == 'UP') or
         (signal == 'SHORT' and pre_drift == 'DOWN'))
    )

    return {
        'signal': signal,
        'entry_level': entry_level,
        'level_type': level_type,
        'rsi': rsi_val,
        'regime': regime,
        'adx': adx_val,
        'current_price': current_price,
        'pip_mult': pip_mult,
        'breakout_conf': breakout_conf,
        'bar_low': bar_low,
        'bar_high': bar_high,
        'session': _get_session(current_hour)[0] if current_hour is not None else None,
        'pre_session_drift': pre_drift,
        'session_aligned': session_aligned,
    }


def refine_entry_level_with_m5(entry_level, direction, df_m5, pip_mult, max_dist_pips=5.0):
    """Find a more precise swing level on M5 data near the H1 entry level.
    Returns refined entry level, or original if no nearby M5 swing found.
    """
    df_m5 = df_m5.copy()
    sh = np.full(len(df_m5), np.nan)
    sl = np.full(len(df_m5), np.nan)
    for i in range(1, len(df_m5) - 1):
        if df_m5['High'].iloc[i] > df_m5['High'].iloc[i-1] and df_m5['High'].iloc[i] > df_m5['High'].iloc[i+1]:
            sh[i] = df_m5['High'].iloc[i]
        if df_m5['Low'].iloc[i] < df_m5['Low'].iloc[i-1] and df_m5['Low'].iloc[i] < df_m5['Low'].iloc[i+1]:
            sl[i] = df_m5['Low'].iloc[i]
    if direction == 'SHORT':
        candidates = sl[~np.isnan(sl)]
    else:
        candidates = sh[~np.isnan(sh)]
    if len(candidates) == 0:
        return entry_level
    nearest = candidates[np.argmin(np.abs(candidates - entry_level))]
    if abs(nearest - entry_level) / pip_mult <= max_dist_pips:
        return nearest
    return entry_level


def compute_entry_price(signal_info, pair, df_m5=None, entry_mode='current'):
    """Mirrors place_order LIMIT entry price calculation (live_bot lines 684-698).
    Uses M5 swing refinement when df_m5 is provided.
    
    entry_mode options:
      'current':   entry_level + buffer (existing — entry at swing extreme)
      'midpoint':  (entry_level + bar_low/bar_high) / 2 + buffer (entry at bar center)
      'fib_382':   entry_level - 0.382*range for LONG, +0.382*range for SHORT + buffer
      'fib_618':   entry_level - 0.618*range for LONG, +0.618*range for SHORT + buffer
    """
    entry_level = signal_info['entry_level']
    direction = signal_info['signal']
    pip_mult = signal_info['pip_mult']
    bar_low = signal_info.get('bar_low')
    bar_high = signal_info.get('bar_high')

    # M5 entry level refinement
    if df_m5 is not None:
        entry_level = refine_entry_level_with_m5(entry_level, direction, df_m5, pip_mult)

    config_buffer = PAIRS_CONFIG.get(pair, {}).get('buffer_pips')
    if config_buffer is not None:
        buffer = config_buffer * pip_mult
    else:
        buffer = max(pip_mult * 0.5, 0.0)

    # Apply entry mode to shift entry_level away from the swing extreme
    if entry_mode != 'current' and bar_low is not None and bar_high is not None:
        bar_range = bar_high - bar_low
        if direction == 'LONG':
            if entry_mode == 'midpoint':
                entry_level = bar_low + bar_range / 2
            elif entry_mode == 'fib_382':
                entry_level = bar_high - 0.382 * bar_range
            elif entry_mode == 'fib_618':
                entry_level = bar_high - 0.618 * bar_range
        else:  # SHORT — pull entry UP from swing_low toward bar_high
            if entry_mode == 'midpoint':
                entry_level = bar_low + bar_range / 2
            elif entry_mode == 'fib_382':
                entry_level = bar_low + 0.382 * bar_range
            elif entry_mode == 'fib_618':
                entry_level = bar_low + 0.618 * bar_range

    if direction == 'LONG':
        entry_price = entry_level + buffer
    else:
        entry_price = entry_level - buffer

    tp_pips = TP_PIPS * pip_mult
    sl_pips = MIN_SL_PIPS * pip_mult

    if direction == 'LONG':
        tp = entry_price + tp_pips
        sl = entry_price - sl_pips
    else:
        tp = entry_price - tp_pips
        sl = entry_price + sl_pips

    return {
        'entry_price': entry_price,
        'tp': tp,
        'sl': sl,
        'tp_pips': TP_PIPS,
        'sl_pips': MIN_SL_PIPS,
    }


def _calculate_rsi(df, period=14):
    """Wilder's RSI — matches live_bot lines 259-265."""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df = df.copy()
    df['RSI'] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))
    df['RSI'] = df['RSI'].fillna(50.0)
    return df


def _calculate_atr(df, period=14):
    """Average True Range — matches live_bot lines 370-383."""
    df = df.copy()
    high, low, close = df['High'], df['Low'], df['Close']
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(window=period).mean()
    return df


def _calculate_swing_points(df):
    """3-bar pivot detection — matches live_bot lines 303-329."""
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


def _calculate_adx(df, period=14):
    """ADX/DI calculation — matches live_bot lines 267-301."""
    df = df.copy()
    high, low, close = df['High'].values, df['Low'].values, df['Close'].values
    n = len(df)
    true_range = np.zeros(n)
    plus_dm = np.zeros(n)
    minus_dm = np.zeros(n)

    for i in range(1, n):
        true_range[i] = max(high[i] - low[i], abs(high[i] - close[i-1]), abs(low[i] - close[i-1]))
        h_move = high[i] - high[i-1]
        l_move = low[i-1] - low[i]
        plus_dm[i] = h_move if h_move > l_move and h_move > 0 else 0
        minus_dm[i] = l_move if l_move > h_move and l_move > 0 else 0

    atr_arr = np.zeros(n)
    plus_di_arr = np.zeros(n)
    minus_di_arr = np.zeros(n)
    dx_arr = np.zeros(n)

    atr_arr[period] = np.mean(true_range[1:period+1])
    plus_di_arr[period] = 100 * np.mean(plus_dm[1:period+1]) / atr_arr[period] if atr_arr[period] > 0 else 0
    minus_di_arr[period] = 100 * np.mean(minus_dm[1:period+1]) / atr_arr[period] if atr_arr[period] > 0 else 0

    for i in range(period + 1, n):
        atr_arr[i] = (atr_arr[i-1] * (period - 1) + true_range[i]) / period
        plus_di_arr[i] = 100 * ((plus_di_arr[i-1] * (period - 1) / 100 * atr_arr[i-1] + plus_dm[i]) / period) / atr_arr[i] if atr_arr[i] > 0 else 0
        minus_di_arr[i] = 100 * ((minus_di_arr[i-1] * (period - 1) / 100 * atr_arr[i-1] + minus_dm[i]) / period) / atr_arr[i] if atr_arr[i] > 0 else 0

    di_sum = plus_di_arr + minus_di_arr
    di_diff = np.abs(plus_di_arr - minus_di_arr)
    dx_arr = np.where(di_sum > 0, 100 * di_diff / di_sum, 0)

    adx_arr = np.zeros(n)
    adx_arr[period + period - 1] = np.mean(dx_arr[period:period+period])
    for i in range(period + period, n):
        adx_arr[i] = (adx_arr[i-1] * (period - 1) + dx_arr[i]) / period

    df['PLUS_DI'] = plus_di_arr
    df['MINUS_DI'] = minus_di_arr
    df['ADX'] = adx_arr
    return df


def _get_nearest_swing_val(swing_series, current_price):
    """Find the swing level closest in price. Returns (value, index) or (None, None)."""
    if len(swing_series) == 0:
        return None, None
    values = swing_series.values
    distances = np.abs(values - current_price)
    nearest_idx = np.argmin(distances)
    return values[nearest_idx], swing_series.index[nearest_idx]
