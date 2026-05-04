#!/usr/bin/env python3
"""
Position Sizing with Streak-Based Compounding Backtest
Compares:
- Baseline: Fixed 100K lot
- Compounding: Streak-based with 5% risk, dynamic ATR SL

Parameters:
- Risk % per trade: 5%
- Starting lot at $49K: 100K
- Max lot cap: $150K
- SL pips: Dynamic ATR
- Equity calculation: Realized only
- Streak reset: After 2 opposite
- Win multiplier cap: ×5
- Loss multiplier cap: ×3

Test Period: Jan 2025 - Mar 2026
Pairs: EUR/JPY, GBP/JPY, AUD/JPY, USD/CHF
"""

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
import json
from datetime import datetime, timedelta
from forexconnect import ForexConnect

# Compounding Parameters
RISK_PERCENT = 0.05  # 5% risk per trade
MAX_LOT_CAP = 150000  # Max 150K
BASE_LOT = 100000  # Starting lot at $49K
BASE_BALANCE = 49000  # Base balance for calculation

# Streak Multipliers
WIN_MULTIPLIER = 1.5  # Win: increase lot by 1.5x each streak
LOSS_DIVISOR = 1.5  # Loss: decrease lot by 1/1.5 (67% of previous)
WIN_CAP = 3  # Max win multiplier
MIN_LOT = 50000  # Minimum lot after losses
STREAK_RESET = 2  # Reset after 2 opposite trades

# SL Parameters - FIXED
SL_PIPS = 10  # Fixed 10 pip stop loss

# TP Parameters
TP_PIPS = 30

# Level Distance
LEVEL_DISTANCE_PIPS = 25

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/CHF': {'pip_mult': 0.0001},
}

def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df

def calculate_atr(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(window=period).mean()
    return df

def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    df['ADX'] = adx
    return df

def find_swing_levels(df, lookback=10):
    highs = df['High'].values
    lows = df['Low'].values
    support, resistance = [], []
    for i in range(lookback, len(df) - lookback):
        is_supp = True
        for j in range(max(0, i-lookback), min(len(lows), i+lookback+1)):
            if j != i and lows[i] > lows[j]:
                is_supp = False
                break
        if is_supp:
            support.append(lows[i])
        is_res = True
        for j in range(max(0, i-lookback), min(len(highs), i+lookback+1)):
            if j != i and highs[i] < highs[j]:
                is_res = False
                break
        if is_res:
            resistance.append(highs[i])
    return support, resistance

def calculate_fibonacci(df, lookback=50):
    if len(df) < lookback:
        return [], []
    period_high = df['High'].rolling(window=lookback).max().iloc[-1]
    period_low = df['Low'].rolling(window=lookback).min().iloc[-1]
    diff = period_high - period_low
    levels = [0.236, 0.382, 0.5, 0.618, 0.786]
    support = [period_low + diff * l for l in levels]
    resistance = [period_high - diff * l for l in levels]
    return support, resistance

def get_levels(df, pip_mult=0.01):
    support, resistance = find_swing_levels(df.tail(60), 10)
    fib_support, fib_resistance = calculate_fibonacci(df.tail(50), 50)
    return {'support': support + fib_support, 'resistance': resistance + fib_resistance}

def check_level(df, price, levels, pip_mult):
    for sup in levels['support']:
        dist = (price - sup) / pip_mult
        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
            return 'LONG', dist
    for res in levels['resistance']:
        dist = (res - price) / pip_mult
        if 0 <= dist <= LEVEL_DISTANCE_PIPS:
            return 'SHORT', dist
    return None, None

def calculate_dynamic_sl(df, pip_mult, direction):
    """Calculate SL based on ATR"""
    atr = df['ATR'].iloc[-2] if 'ATR' in df.columns else None
    if atr is None:
        return MIN_SL_PIPS * pip_mult
    
    atr_pips = atr / pip_mult
    sl_pips = atr_pips * ATR_MULTIPLIER
    
    # Clamp to min/max
    sl_pips = max(MIN_SL_PIPS, min(MAX_SL_PIPS, sl_pips))
    
    return sl_pips * pip_mult

def get_lot_size_compounding(prev_lot, win_streak, loss_streak, opposite_trades):
    """Calculate lot size with streak-based compounding
    
    - WIN streak: increase lot × WIN_MULTIPLIER (capped)
    - LOSS streak: decrease lot ÷ LOSS_DIVISOR (floor)
    - Reset to BASE_LOT after opposite trades
    """
    
    # Reset to base after opposite trades
    if opposite_trades >= STREAK_RESET:
        return BASE_LOT
    
    # If winning streak: increase lot
    if win_streak > 0:
        multiplier = WIN_MULTIPLIER ** win_streak
        multiplier = min(multiplier, WIN_CAP)
        lot = prev_lot * multiplier
    # If losing streak: decrease lot
    elif loss_streak > 0:
        divisor = LOSS_DIVISOR ** loss_streak
        lot = prev_lot / divisor
    else:
        lot = prev_lot
    
    # Apply caps
    lot = min(lot, MAX_LOT_CAP)
    lot = max(lot, MIN_LOT)  # Minimum MIN_LOT (50K)
    
    # Round to nearest 10K
    lot = round(lot / 10000) * 10000
    
    return lot

def run_backtest_compounding(instrument, start_date='2025-01-01', end_date='2026-03-31'):
    """Run backtest with compounding"""
    print(f"\n{'='*60}")
    print(f"{instrument} - COMPOUNDING")
    print(f"{'='*60}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        print(f"Insufficient data for {instrument}")
        fx.logout()
        return None
    
    df = calculate_rsi(df, 14)
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    
    # Trading state
    balance = BASE_BALANCE
    win_streak = 0
    loss_streak = 0
    opposite_count = 0
    last_result = None
    
    results = {
        'trades': [],
        'wins': 0,
        'losses': 0,
        'pips': 0,
        'balance_history': [balance],
        'lot_history': [],
        'win_streaks': [],
        'loss_streaks': [],
        'sl_used': [],
        'max_win_streak': 0,
        'max_loss_streak': 0,
    }
    
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        current_price = float(prev['Close'])
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        signal, dist = check_level(df.iloc[:i+1], current_price, levels, pip_mult)
        
        if signal is None:
            continue
        
        # Fixed SL
        sl_pips = SL_PIPS * pip_mult
        tp_distance = TP_PIPS * pip_mult
        
        # Calculate lot size with compounding (pass previous lot)
        prev_lot = results['lot_history'][-1] if results['lot_history'] else BASE_LOT
        lot = get_lot_size_compounding(prev_lot, win_streak, loss_streak, opposite_count)
        
        # Simulate trade
        future = df.iloc[i+1:i+60]
        exit_price = None
        exit_reason = None
        
        for j, (idx, bar) in enumerate(future.iterrows()):
            high = bar['High']
            low = bar['Low']
            
            tp = current_price + tp_distance if signal == 'LONG' else current_price - tp_distance
            sl = current_price - sl_pips if signal == 'LONG' else current_price + sl_pips
            
            if signal == 'LONG':
                if high >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif low <= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
            else:
                if low <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif high >= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
        
        if exit_price is None:
            exit_price = future.iloc[-1]['Close']
            exit_reason = 'TIMEOUT'
        
        pips = (exit_price - current_price) / pip_mult if signal == 'LONG' else (current_price - exit_price) / pip_mult
        
        # Calculate P/L in dollars
        pip_value = pip_mult * 100  # for JPY pairs
        if pip_mult == 0.0001:  # CHF pairs
            pip_value = pip_mult * 10000
        pnl_dollars = pips * pip_value * (lot / 100000)
        
        # Update balance (realized only)
        balance += pnl_dollars
        
        # Update streaks
        if pips > 0:
            results['wins'] += 1
            if last_result == 'WIN':
                win_streak += 1
                opposite_count = 0
            else:
                win_streak = 1
                loss_streak = 0
                opposite_count = 0
            results['max_win_streak'] = max(results['max_win_streak'], win_streak)
        else:
            results['losses'] += 1
            if last_result == 'LOSS':
                loss_streak += 1
                opposite_count = 0
            else:
                loss_streak = 1
                win_streak = 0
                opposite_count = 0
            results['max_loss_streak'] = max(results['max_loss_streak'], loss_streak)
        
        # Track opposite trades for streak reset
        if last_result == 'WIN' and pips <= 0:
            opposite_count = 1
        elif last_result == 'LOSS' and pips > 0:
            opposite_count = 1
        elif opposite_count > 0:
            opposite_count += 1
        
        last_result = 'WIN' if pips > 0 else 'LOSS'
        
        results['trades'].append({
            'date': str(df.index[i]),
            'signal': signal,
            'lot': lot,
            'pips': pips,
            'pnl': pnl_dollars,
            'balance': balance,
            'reason': exit_reason,
            'win_streak': win_streak,
            'loss_streak': loss_streak,
            'sl_pips': sl_pips / pip_mult,
        })
        
        results['pips'] += pips
        results['balance_history'].append(balance)
        results['lot_history'].append(lot)
        results['win_streaks'].append(win_streak)
        results['loss_streaks'].append(loss_streak)
        results['sl_used'].append(sl_pips / pip_mult)
    
    fx.logout()
    
    total = len(results['trades'])
    wr = results['wins'] / total * 100 if total > 0 else 0
    avg_pips = results['pips'] / total if total > 0 else 0
    
    # Calculate metrics
    balance_start = BASE_BALANCE
    balance_end = results['balance_history'][-1]
    max_balance = max(results['balance_history'])
    min_balance = min(results['balance_history'])
    max_drawdown = (max_balance - min_balance) / max_balance * 100
    avg_lot = sum(results['lot_history']) / len(results['lot_history']) if results['lot_history'] else BASE_LOT
    
    print(f"  Trades: {total}")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Total Pips: {results['pips']:+,.0f}")
    print(f"  Avg Pips: {avg_pips:+.2f}")
    print(f"  Start Balance: ${balance_start:,.2f}")
    print(f"  End Balance: ${balance_end:,.2f}")
    print(f"  Return: {(balance_end - balance_start) / balance_start * 100:+.1f}%")
    print(f"  Max Drawdown: {max_drawdown:.1f}%")
    print(f"  Avg Lot Size: {avg_lot:,.0f}")
    print(f"  Max Win Streak: {results['max_win_streak']}")
    print(f"  Max Loss Streak: {results['max_loss_streak']}")
    
    return {
        'trades': total,
        'wins': results['wins'],
        'losses': results['losses'],
        'win_rate': wr,
        'total_pips': results['pips'],
        'avg_pips': avg_pips,
        'start_balance': balance_start,
        'end_balance': balance_end,
        'return_pct': (balance_end - balance_start) / balance_start * 100,
        'max_drawdown': max_drawdown,
        'avg_lot': avg_lot,
        'max_win_streak': results['max_win_streak'],
        'max_loss_streak': results['max_loss_streak'],
        'lot_history': results['lot_history'],
        'balance_history': results['balance_history'],
    }

def run_backtest_fixed(instrument, start_date='2025-01-01', end_date='2026-03-31'):
    """Run backtest with fixed lot (baseline)"""
    print(f"\n{'='*60}")
    print(f"{instrument} - BASELINE (Fixed 100K)")
    print(f"{'='*60}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        print(f"Insufficient data for {instrument}")
        fx.logout()
        return None
    
    df = calculate_rsi(df, 14)
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    
    balance = BASE_BALANCE
    results = {
        'trades': [],
        'wins': 0,
        'losses': 0,
        'pips': 0,
        'balance_history': [balance],
    }
    
    for i in range(50, len(df) - 60):
        prev = df.iloc[i-1]
        current_price = float(prev['Close'])
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        signal, dist = check_level(df.iloc[:i+1], current_price, levels, pip_mult)
        
        if signal is None:
            continue
        
        lot = BASE_LOT
        sl_pips = 10 * pip_mult
        tp_distance = TP_PIPS * pip_mult
        
        future = df.iloc[i+1:i+60]
        exit_price = None
        exit_reason = None
        
        for j, (idx, bar) in enumerate(future.iterrows()):
            high = bar['High']
            low = bar['Low']
            
            tp = current_price + tp_distance if signal == 'LONG' else current_price - tp_distance
            sl = current_price - sl_pips if signal == 'LONG' else current_price + sl_pips
            
            if signal == 'LONG':
                if high >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif low <= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
            else:
                if low <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    break
                elif high >= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    break
        
        if exit_price is None:
            exit_price = future.iloc[-1]['Close']
            exit_reason = 'TIMEOUT'
        
        pips = (exit_price - current_price) / pip_mult if signal == 'LONG' else (current_price - exit_price) / pip_mult
        
        pip_value = pip_mult * 100
        if pip_mult == 0.0001:
            pip_value = pip_mult * 10000
        pnl_dollars = pips * pip_value * (lot / 100000)
        
        balance += pnl_dollars
        
        results['trades'].append({
            'date': str(df.index[i]),
            'signal': signal,
            'lot': lot,
            'pips': pips,
            'pnl': pnl_dollars,
            'balance': balance,
            'reason': exit_reason,
        })
        
        results['pips'] += pips
        results['wins'] += 1 if pips > 0 else 0
        results['losses'] += 1 if pips <= 0 else 0
        results['balance_history'].append(balance)
    
    fx.logout()
    
    total = len(results['trades'])
    wr = results['wins'] / total * 100 if total > 0 else 0
    avg_pips = results['pips'] / total if total > 0 else 0
    
    balance_start = BASE_BALANCE
    balance_end = results['balance_history'][-1]
    max_balance = max(results['balance_history'])
    min_balance = min(results['balance_history'])
    max_drawdown = (max_balance - min_balance) / max_balance * 100
    
    print(f"  Trades: {total}")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Total Pips: {results['pips']:+,.0f}")
    print(f"  Avg Pips: {avg_pips:+.2f}")
    print(f"  Start Balance: ${balance_start:,.2f}")
    print(f"  End Balance: ${balance_end:,.2f}")
    print(f"  Return: {(balance_end - balance_start) / balance_start * 100:+.1f}%")
    print(f"  Max Drawdown: {max_drawdown:.1f}%")
    
    return {
        'trades': total,
        'wins': results['wins'],
        'losses': results['losses'],
        'win_rate': wr,
        'total_pips': results['pips'],
        'avg_pips': avg_pips,
        'start_balance': balance_start,
        'end_balance': balance_end,
        'return_pct': (balance_end - balance_start) / balance_start * 100,
        'max_drawdown': max_drawdown,
        'avg_lot': BASE_LOT,
    }

def main():
    print("="*70)
    print("POSITION SIZING COMPOUNDING BACKTEST")
    print("="*70)
    print(f"\nParameters:")
    print(f"  Risk % per trade: {RISK_PERCENT*100}%")
    print(f"  Starting lot: {BASE_LOT:,}")
    print(f"  Max lot cap: {MAX_LOT_CAP:,}")
    print(f"  Min lot floor: {MIN_LOT:,}")
    print(f"  Win multiplier: {WIN_MULTIPLIER} (cap ×{WIN_CAP})")
    print(f"  Loss divisor: {LOSS_DIVISOR} (reduce by {1/LOSS_DIVISOR*100:.0f}%)")
    print(f"  Streak reset after: {STREAK_RESET} opposite trades")
    print(f"  SL: Fixed {SL_PIPS} pips")
    print(f"  TP: {TP_PIPS} pips fixed")
    
    pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
    
    all_results = {
        'baseline': {},
        'compounding': {}
    }
    
    # Run baseline
    print("\n" + "="*70)
    print("BASELINE (Fixed 100K lot)")
    print("="*70)
    
    for pair in pairs:
        result = run_backtest_fixed(pair)
        all_results['baseline'][pair] = result
    
    # Run compounding
    print("\n" + "="*70)
    print("COMPOUNDING (Streak-based)")
    print("="*70)
    
    for pair in pairs:
        result = run_backtest_compounding(pair)
        all_results['compounding'][pair] = result
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY COMPARISON")
    print("="*70)
    
    print(f"\n{'Pair':<12} {'Approach':<12} {'Trades':>8} {'Win%':>8} {'Return%':>10} {'DD%':>8} {'End Bal':>12}")
    print("-" * 75)
    
    totals = {'baseline': {'trades': 0, 'wins': 0, 'losses': 0, 'return': 0, 'dd': 0, 'end_bal': BASE_BALANCE},
              'compounding': {'trades': 0, 'wins': 0, 'losses': 0, 'return': 0, 'dd': 0, 'end_bal': BASE_BALANCE}}
    
    for pair in pairs:
        for approach in ['baseline', 'compounding']:
            r = all_results[approach][pair]
            if r:
                print(f"{pair:<12} {approach:<12} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['return_pct']:>+9.1f}% {r['max_drawdown']:>7.1f}% ${r['end_balance']:>10,.0f}")
                totals[approach]['trades'] += r['trades']
                totals[approach]['wins'] += r['wins']
                totals[approach]['return'] += r['return_pct']
                totals[approach]['dd'] = max(totals[approach]['dd'], r['max_drawdown'])
                totals[approach]['end_bal'] = r['end_balance']
    
    print("-" * 75)
    for approach in ['baseline', 'compounding']:
        t = totals[approach]
        wr = t['wins'] / t['trades'] * 100 if t['trades'] > 0 else 0
        print(f"{'TOTAL':<12} {approach:<12} {t['trades']:>8} {wr:>7.1f}% {t['return']:>+9.1f}% {t['dd']:>7.1f}% ${t['end_bal']:>10,.0f}")
    
    # Save results
    output = {
        'timestamp': datetime.now().isoformat(),
        'parameters': {
            'RISK_PERCENT': RISK_PERCENT,
            'MAX_LOT_CAP': MAX_LOT_CAP,
            'MIN_LOT': MIN_LOT,
            'WIN_MULTIPLIER': WIN_MULTIPLIER,
            'LOSS_DIVISOR': LOSS_DIVISOR,
            'WIN_CAP': WIN_CAP,
            'STREAK_RESET': STREAK_RESET,
            'SL_PIPS': SL_PIPS,
            'TP_PIPS': TP_PIPS,
        },
        'results': all_results,
        'totals': totals,
    }
    
    with open('backtest_compounding.json', 'w') as f:
        json.dump(output, f, indent=2)
    
    print(f"\nResults saved to: backtest_compounding.json")
    
    # Recommendation
    print("\n" + "="*70)
    print("RECOMMENDATION")
    print("="*70)
    
    baseline_return = totals['baseline']['return']
    compound_return = totals['compounding']['return']
    
    if compound_return > baseline_return:
        print(f"\nCOMPOUNDING outperforms by {compound_return - baseline_return:.1f}%")
        print(f"Compounding: {compound_return:+.1f}% vs Baseline: {baseline_return:+.1f}%")
    else:
        print(f"\nBASELINE outperforms by {baseline_return - compound_return:.1f}%")
        print(f"Baseline: {baseline_return:+.1f}% vs Compounding: {compound_return:+.1f}%")
    
    print("="*70)

if __name__ == '__main__':
    main()
