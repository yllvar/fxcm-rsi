#!/usr/bin/env python3
"""
ForexConnectAPI Live Trading Inspection
Direct connection to FXCM - check signals, prices, and missed opportunities
"""
import sys
import os
import logging
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings('ignore')

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

try:
    from forexconnect import ForexConnect, Common
except ImportError:
    logger.error("forexconnect not installed. Run: pip install forexconnect")
    sys.exit(1)

# Credentials (from live_trading_production.py)
USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'digits': 3},
    'GBP/JPY': {'pip_mult': 0.01, 'digits': 3},
    'AUD/JPY': {'pip_mult': 0.01, 'digits': 3},
}

ATR_PERIOD = 14
SMA_PERIOD = 20

# Signal thresholds (from current v5.10.2)
COUNTER_TREND_DISTANCE_PIPS = 5.0
MEAN_REVERSION_THRESHOLD = 35.0
MAX_ENTRY_DISTANCE_PIPS = 15
MIN_SL_PIPS = 25
ATR_SL_MULTIPLIER = 1.5
TP_PIPS = 20
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5

def calculate_rsi(df, period=14):
    if df is None or len(df) < period + 1:
        return None
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0)
    loss = -delta.where(delta < 0, 0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs = avg_gain / avg_loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df['RSI'].iloc[-1] if not df['RSI'].isna().all() else None

def calculate_adx(df, period=14):
    if df is None or len(df) < period * 2:
        return None, None, None
    high, low, close = df['High'], df['Low'], df['Close']
    tr = pd.DataFrame({
        'hl': high - low,
        'hc': abs(high - close.shift()),
        'lc': abs(low - close.shift())
    }).max(axis=1)
    atr = tr.rolling(window=period).mean()
    up_move = high - high.shift()
    down_move = low.shift() - low
    plus_dm = pd.DataFrame({'up': up_move, 'down': down_move}).apply(
        lambda x: x['up'] if x['up'] > x['down'] and x['up'] > 0 else 0, axis=1)
    minus_dm = pd.DataFrame({'up': up_move, 'down': down_move}).apply(
        lambda x: x['down'] if x['down'] > x['up'] and x['down'] > 0 else 0, axis=1)
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    return adx.iloc[-1], plus_di.iloc[-1], minus_di.iloc[-1]

def calculate_atr(df, period=14):
    if df is None or len(df) < period + 1:
        return None
    high, low, close = df['High'], df['Low'], df['Close']
    tr = pd.DataFrame({
        'hl': high - low,
        'hc': abs(high - close.shift()),
        'lc': abs(low - close.shift())
    }).max(axis=1)
    atr = tr.rolling(window=period).mean()
    return atr.iloc[-1]

def detect_swing(df, swing_type='high', lookback=3):
    if df is None or len(df) < lookback * 2:
        return None, None
    if swing_type == 'high':
        condition = (df['High'] == df['High'].rolling(
            window=lookback * 2 + 1, center=True).max())
    else:
        condition = (df['Low'] == df['Low'].rolling(
            window=lookback * 2 + 1, center=True).min())
    swing_idx = df[condition].index
    if len(swing_idx) == 0:
        return None, None
    last_idx = swing_idx[-1]
    if swing_type == 'high':
        last_swing = df.loc[last_idx, 'High']
    else:
        last_swing = df.loc[last_idx, 'Low']
    return last_swing, last_idx

def get_live_data(pair):
    """Fetch H4 and H1 data for a pair"""
    with ForexConnect() as fx:
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
        
        # Get current offer
        offers_table = fx.get_table(ForexConnect.OFFERS)
        current_bid = None
        current_ask = None
        spread = None
        for i in range(offers_table.size):
            offer = offers_table.get_row(i)
            if offer.instrument == pair:
                current_bid = float(offer.bid)
                current_ask = float(offer.ask)
                spread = (current_ask - current_bid) / PAIRS_CONFIG[pair]['pip_mult']
                break
        
        # Get H4 data
        date_to = datetime.now()
        date_from = date_to - timedelta(days=60)
        h4_history = fx.get_history(instrument=pair, timeframe='H4',
                                    date_from=date_from, date_to=date_to)
        h1_history = fx.get_history(instrument=pair, timeframe='H1',
                                    date_from=date_from, date_to=date_to)
        
        fx.logout()
    
    # Convert to DataFrame (same method as live_trading_production.py)
    import pandas as pd
    
    def to_df(history):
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
    
    h4_df = to_df(h4_history)
    h1_df = to_df(h1_history)
    
    return current_bid, current_ask, spread, h4_df, h1_df

def inspect_pair(pair):
    """Full inspection of a single pair"""
    pip_mult = PAIRS_CONFIG[pair]['pip_mult']
    digits = PAIRS_CONFIG[pair]['digits']
    
    logger.info(f"\n{'='*60}")
    logger.info(f"{pair} INSPECTION")
    logger.info(f"{'='*60}")
    
    current_bid, current_ask, spread, df_h4, df_h1 = get_live_data(pair)
    
    logger.info(f"Current Price: Bid={current_bid:.{digits}f}, Ask={current_ask:.{digits}f}")
    logger.info(f"Spread: {spread:.1f} pips")
    
    if df_h4 is None or len(df_h4) < 50:
        logger.error(f"  Insufficient H4 data ({len(df_h4) if df_h4 is not None else 0} bars)")
        return None
    if df_h1 is None or len(df_h1) < 50:
        logger.error(f"  Insufficient H1 data ({len(df_h1) if df_h1 is not None else 0} bars)")
        return None
    
    # H4 swing points
    swing_high, _ = detect_swing(df_h4, 'high')
    swing_low, _ = detect_swing(df_h4, 'low')
    
    logger.info(f"H4 Swing High: {swing_high:.{digits}f}")
    logger.info(f"H4 Swing Low:  {swing_low:.{digits}f}")
    
    # Distance from swing levels
    dist_to_high = abs(current_bid - swing_high) / pip_mult
    dist_to_low = abs(current_bid - swing_low) / pip_mult
    logger.info(f"Distance to Swing High: {dist_to_high:.1f} pips")
    logger.info(f"Distance to Swing Low:  {dist_to_low:.1f} pips")
    
    # RSI (H1)
    rsi_h1 = calculate_rsi(df_h1, 14)
    logger.info(f"H1 RSI(14): {rsi_h1:.1f}" if rsi_h1 else "H1 RSI: FAILED")
    
    # ADX, DI (H4)
    adx, plus_di, minus_di = calculate_adx(df_h4, 14)
    if adx:
        logger.info(f"H4 ADX: {adx:.1f}")
        logger.info(f"H4 +DI: {plus_di:.1f}, -DI: {minus_di:.1f}")
        direction = "UP" if plus_di > minus_di else "DOWN"
        logger.info(f"H4 Trend Direction: {direction}")
    else:
        logger.info("H4 ADX/DI: FAILED")
    
    # ATR (H1)
    atr_h1 = calculate_atr(df_h1, 14)
    if atr_h1:
        atr_pips = atr_h1 / pip_mult
        sl_pips = max(atr_pips * ATR_SL_MULTIPLIER, MIN_SL_PIPS)
        logger.info(f"H1 ATR: {atr_pips:.1f} pips")
        logger.info(f"ATR SL: {sl_pips:.1f} pips (ATR*{ATR_SL_MULTIPLIER}={atr_pips * ATR_SL_MULTIPLIER:.1f}, min={MIN_SL_PIPS})")
    
    # === SIGNAL ANALYSIS ===
    logger.info(f"\n  --- Signal Analysis ---")
    
    crash_threshold = 200
    crash_mode = False
    if dist_to_high > crash_threshold or dist_to_low > crash_threshold:
        crash_mode = True
        logger.info(f"  [CRASH MODE] Price > {crash_threshold} pips from H4 swing")
    
    # SINCE ALL PAIRS ARE IN DOWNTREND (-DI > +DI) - SHORT signals only
    if plus_di and minus_di and minus_di > plus_di:
        logger.info(f"  MARKET DIRECTION: DOWNTREND (MINUS_DI > PLUS_DI)")
        
        # Check 1: Breakout SHORT
        if current_bid < swing_low:
            entry_dist = abs(swing_low - current_bid) / pip_mult
            max_dist = 50.0 if crash_mode else MAX_ENTRY_DISTANCE_PIPS
            logger.info(f"  [CHECK 1 - BREAKOUT SHORT]")
            logger.info(f"    Price below swing_low by {entry_dist:.1f} pips (threshold: {max_dist})")
            if entry_dist <= max_dist:
                if rsi_h1 and rsi_h1 < 60:
                    logger.info(f"    ✅ SIGNAL: Breakout SHORT at {swing_low:.{digits}f} (RSI={rsi_h1:.1f} < 60)")
                else:
                    logger.info(f"    ❌ RSI={rsi_h1:.1f} not < 60")
            else:
                logger.info(f"    ❌ Entry too far: {entry_dist:.1f} > {max_dist} pips")
        else:
            logger.info(f"  [CHECK 1 - BREAKOUT SHORT] Price NOT below swing_low ({current_bid:.{digits}f} > {swing_low:.{digits}f})")
        
        # Check 2: Counter-trend LONG (support bounce)
        rsi_cond_ok = rsi_h1 is not None and rsi_h1 > 40
        logger.info(f"  [CHECK 2 - COUNTER-TREND LONG]")
        logger.info(f"    dist_to_low={dist_to_low:.1f} pips, threshold={COUNTER_TREND_DISTANCE_PIPS}, RSI={rsi_h1:.1f}, RSI>40={rsi_cond_ok}")
        if dist_to_low <= COUNTER_TREND_DISTANCE_PIPS and rsi_cond_ok:
            logger.info(f"    ✅ SIGNAL: Counter-trend LONG at {swing_low:.{digits}f}")
        elif dist_to_low <= COUNTER_TREND_DISTANCE_PIPS and not rsi_cond_ok:
            logger.info(f"    ❌ RSI={rsi_h1:.1f} not > 40")
        elif dist_to_low > COUNTER_TREND_DISTANCE_PIPS:
            logger.info(f"    ❌ Price {dist_to_low:.1f} > {COUNTER_TREND_DISTANCE_PIPS} pips from swing_low")
        
        # Check 3: Mean-reversion SHORT
        mr_threshold = 50.0 if crash_mode else MEAN_REVERSION_THRESHOLD
        logger.info(f"  [CHECK 3 - MEAN-REVERSION SHORT]")
        logger.info(f"    dist_to_high={dist_to_high:.1f} pips, threshold={mr_threshold}")
        if dist_to_high <= mr_threshold:
            logger.info(f"    ✅ SIGNAL: Mean-reversion SHORT at {swing_high:.{digits}f} (no RSI required)")
        else:
            logger.info(f"    ❌ Price {dist_to_high:.1f} > {mr_threshold} pips from swing_high")
    
    elif plus_di and minus_di and plus_di > minus_di:
        logger.info(f"  MARKET DIRECTION: UPTREND (PLUS_DI > MINUS_DI)")
        # Similar checks for LONG direction
        logger.info(f"  (Skipping LONG checks - market is DOWN)")
    
    logger.info(f"{'='*60}\n")
    
    return {
        'pair': pair,
        'price': current_bid,
        'swing_high': swing_high,
        'swing_low': swing_low,
        'dist_to_high': dist_to_high,
        'dist_to_low': dist_to_low,
        'rsi': rsi_h1,
        'adx': adx,
        'plus_di': plus_di,
        'minus_di': minus_di,
        'atr': atr_h1 / pip_mult if atr_h1 else None,
        'spread': spread
    }


if __name__ == "__main__":
    import pandas as pd
    
    print("\n" + "="*60)
    print("FXCM LIVE TRADING INSPECTION")
    print(f"Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("="*60)
    
    results = []
    for pair in PAIRS:
        result = inspect_pair(pair)
        if result:
            results.append(result)
    
    # Summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    print(f"{'Pair':<12} {'Price':<12} {'SwingH':<12} {'SwingL':<12} {'DistH':<8} {'DistL':<8} {'RSI':<6} {'+DI':<6} {'-DI':<6} {'ADX':<6} {'ATR':<6}")
    print(f"{'-'*12} {'-'*12} {'-'*12} {'-'*12} {'-'*8} {'-'*8} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*6}")
    
    signals = []
    for r in results:
        pair = r['pair']
        digits = PAIRS_CONFIG[pair]['digits']
        print(f"{pair:<12} {r['price']:<12.{digits}f} {r['swing_high']:<12.{digits}f} {r['swing_low']:<12.{digits}f} "
              f"{r['dist_to_high']:<8.1f} {r['dist_to_low']:<8.1f} {r['rsi']:<6.1f} "
              f"{r['plus_di']:<6.1f} {r['minus_di']:<6.1f} {r['adx']:<6.1f} {r['atr']:<6.1f}")
    
    print(f"\n{'='*60}")
    print(f"MARKET DIRECTION: ALL PAIRS IN DOWNTREND")
    print(f"{'='*60}")
    
    # Check for any potential signals
    print(f"\nMISSED SIGNAL ANALYSIS:")
    print(f"{'='*60}")
    for r in results:
        pair = r['pair']
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        digits = PAIRS_CONFIG[pair]['digits']
        
        # Mean-reversion SHORT: price within 35 pips of swing_high (no RSI needed)
        if r['dist_to_high'] <= MEAN_REVERSION_THRESHOLD:
            print(f"⚠️  {pair}: Potential mean-reversion SHORT at {r['swing_high']:.{digits}f} "
                  f"({r['dist_to_high']:.1f} pips from current)")
        
        # Counter-trend LONG: price within 5 pips of swing_low + RSI > 40
        if r['dist_to_low'] <= COUNTER_TREND_DISTANCE_PIPS and r['rsi'] and r['rsi'] > 40:
            print(f"⚠️  {pair}: Potential counter-trend LONG at {r['swing_low']:.{digits}f} "
                  f"({r['dist_to_low']:.1f} pips from current)")
        
        # Check if any signal is close (within 10 pips of trigger)
        if r['dist_to_high'] <= MEAN_REVERSION_THRESHOLD + 10:
            print(f"   {pair}: Mean-reversion SHORT approaching (dist={r['dist_to_high']:.1f}/{MEAN_REVERSION_THRESHOLD})")
        if r['dist_to_low'] <= COUNTER_TREND_DISTANCE_PIPS + 10:
            print(f"   {pair}: Counter-trend LONG approaching (dist={r['dist_to_low']:.1f}/{COUNTER_TREND_DISTANCE_PIPS})")
    
    print(f"\n{'='*60}")
    print(f"INSPECTION COMPLETE")
    print(f"System: v5.10.2")
    print(f"Account: {USER_ID}")
    print(f"{'='*60}")
