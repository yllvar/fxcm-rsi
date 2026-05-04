#!/usr/bin/env python3
"""
COMPOUNDING BACKTEST: Full Half Kelly compounding across all 4 pairs

Uses actual historical trade data from the backtest.
Starts with $100 (or $50K), risks 27% of CURRENT balance per trade.
Compounds profits/losses into position sizing.
Shows equity curve, max drawdown, and final results.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {
    'USDJPY': 100,
    'EURJPY': 100,
    'AUDUSD': 10000,
    'USDCAD': 10000,
}

SPREADS = {
    'USDJPY': 1.3,
    'EURJPY': 1.5,
    'AUDUSD': 1.2,
    'USDCAD': 1.5,
}


def load_h4(pair):
    path = Path(f"data/{pair}/{pair}240.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1(pair):
    path = Path(f"data/{pair}/{pair}60.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(h4, period=14):
    high = h4['high']
    low = h4['low']
    close = h4['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
    import urllib.request
    import ssl
    try:
        period1 = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
        period2 = int(datetime.strptime(end_date, '%Y-%m-%d').timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=30)
        data = json.loads(response.read().decode())
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        dxy_data = [(pd.Timestamp(ts, unit='s'), c) for ts, c in zip(timestamps, closes) if c is not None]
        if not dxy_data:
            return None
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        return dxy_series
    except Exception as e:
        return None


def get_all_trades_with_timing(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                                signal_type, atr_m2=0.8, atr_m3=1.6,
                                tp_pips=30, sl_pips=10, max_bars=20):
    """Get all trades with exact timing for compounding simulation"""
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        signal = False
        is_long = False

        if signal_type == 'long_only':
            if prev_rsi < 30:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                    signal = True
                    is_long = True

        elif signal_type == 'short_only':
            if prev_rsi > 70:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                    signal = True
                    is_long = False

        if not signal:
            continue

        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        reversal_found = False
        for j in range(min(3, len(h1_window))):
            bar = h1_window.iloc[j]
            body = bar['close'] - bar['open']
            if is_long:
                lower_wick = min(bar['open'], bar['close']) - bar['low']
                if body > 0 and lower_wick > body * 1.5:
                    reversal_found = True
                    break
            else:
                upper_wick = bar['high'] - max(bar['open'], bar['close'])
                if body < 0 and upper_wick > abs(body) * 1.5:
                    reversal_found = True
                    break

        if not reversal_found:
            continue

        market_price = h1_window.iloc[0]['open']

        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue
        tranche_pips = [0, -atr_m2 * current_atr * pip_mult, -atr_m3 * current_atr * pip_mult]

        entries = []
        for offset_pips in tranche_pips:
            if is_long:
                limit_price = market_price + offset_pips / pip_mult
            else:
                limit_price = market_price - offset_pips / pip_mult
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + spread / pip_mult if is_long else entries[0]['price'] - spread / pip_mult

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if is_long and bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + spread / pip_mult
                    break
                if not is_long and bar['high'] >= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] - spread / pip_mult
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

        init_sl = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / pip_mult if is_long else avg_entry + sl_pips / pip_mult

        hit = False
        pnl = 0
        exit_bar = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - avg_entry) * pip_mult * (n_filled / 3)
                    hit = True
                    exit_bar = j
                    break
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - avg_entry) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    exit_bar = j
                    break
                close_fav = (bar['close'] - avg_entry) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry + (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (avg_entry - init_sl) * pip_mult * (n_filled / 3)
                    hit = True
                    exit_bar = j
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (avg_entry - trail_stop) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    exit_bar = j
                    break
                close_fav = (avg_entry - bar['close']) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry - (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * pip_mult * (n_filled / 3) if is_long else (avg_entry - last['close']) * pip_mult * (n_filled / 3)
            exit_bar = max_bars

        trades.append({
            'pair': pair,
            'entry_time': h4_time,
            'exit_bar': exit_bar,
            'pnl_pips': pnl,
            'win': pnl > 0,
            'direction': 'LONG' if is_long else 'SHORT',
            'n_filled': n_filled,
        })

    return trades


def compound_backtest(all_trades, initial_capital=100, kelly_pct=0.27, sl_pips=10):
    """
    Run compounding backtest on actual trade sequence.
    
    Trades are processed in chronological order across all pairs.
    Each trade risks kelly_pct of CURRENT balance.
    Position size scales with balance.
    """
    # Sort all trades by entry time
    all_trades_sorted = sorted(all_trades, key=lambda x: x['entry_time'])

    balance = initial_capital
    peak_balance = initial_capital
    max_drawdown = 0
    max_drawdown_pct = 0

    equity_curve = [{'time': all_trades_sorted[0]['entry_time'] if all_trades_sorted else None,
                     'balance': initial_capital, 'trade': 0}]

    trade_results = []

    for i, trade in enumerate(all_trades_sorted):
        # Risk 27% of current balance
        risk_amount = balance * kelly_pct

        # Pip value scales with position size
        # At $100 balance: risk $27, 10 pip SL = $2.70/pip
        # At $1000 balance: risk $270, 10 pip SL = $27.00/pip
        pip_value = risk_amount / sl_pips

        # Trade P/L in dollars
        trade_pnl_dollars = trade['pnl_pips'] * pip_value

        balance += trade_pnl_dollars

        if balance > peak_balance:
            peak_balance = balance

        drawdown = peak_balance - balance
        drawdown_pct = drawdown / peak_balance * 100 if peak_balance > 0 else 0

        if drawdown > max_drawdown:
            max_drawdown = drawdown
            max_drawdown_pct = drawdown_pct

        trade_results.append({
            'trade_num': i + 1,
            'pair': trade['pair'],
            'time': trade['entry_time'],
            'direction': trade['direction'],
            'pnl_pips': trade['pnl_pips'],
            'balance_before': balance - trade_pnl_dollars,
            'risk_amount': risk_amount,
            'pip_value': pip_value,
            'pnl_dollars': trade_pnl_dollars,
            'balance_after': balance,
            'drawdown_pct': drawdown_pct,
        })

        equity_curve.append({
            'time': trade['entry_time'],
            'balance': balance,
            'trade': i + 1,
        })

    final_balance = balance
    total_return = (final_balance - initial_capital) / initial_capital * 100

    # Calculate win rate
    wins = sum(1 for t in trade_results if t['pnl_dollars'] > 0)
    losses = sum(1 for t in trade_results if t['pnl_dollars'] <= 0)

    # Calculate max consecutive losses
    max_consec_loss = 0
    current_consec = 0
    for t in trade_results:
        if t['pnl_dollars'] <= 0:
            current_consec += 1
            max_consec_loss = max(max_consec_loss, current_consec)
        else:
            current_consec = 0

    # Per-pair breakdown
    pair_stats = {}
    for pair in set(t['pair'] for t in trade_results):
        pair_trades = [t for t in trade_results if t['pair'] == pair]
        pair_wins = sum(1 for t in pair_trades if t['pnl_dollars'] > 0)
        pair_pnl = sum(t['pnl_dollars'] for t in pair_trades)
        pair_stats[pair] = {
            'trades': len(pair_trades),
            'wins': pair_wins,
            'win_rate': pair_wins / len(pair_trades) * 100,
            'total_pnl': pair_pnl,
            'avg_pnl': pair_pnl / len(pair_trades),
        }

    return {
        'initial_capital': initial_capital,
        'final_balance': final_balance,
        'total_return': total_return,
        'total_trades': len(trade_results),
        'wins': wins,
        'losses': losses,
        'win_rate': wins / len(trade_results) * 100,
        'max_drawdown': max_drawdown,
        'max_drawdown_pct': max_drawdown_pct,
        'max_consecutive_losses': max_consec_loss,
        'pair_stats': pair_stats,
        'trade_results': trade_results,
        'equity_curve': equity_curve,
    }


def main():
    print("=" * 80)
    print("COMPOUNDING BACKTEST: Full Half Kelly Across All 4 Pairs")
    print("=" * 80)

    pairs_config = {
        'USDJPY': {'signal_type': 'long_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'EURJPY': {'signal_type': 'long_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'AUDUSD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'USDCAD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
    }

    # Load all data
    all_h4 = {}
    all_h1 = {}
    all_rsi = {}
    all_atr = {}

    start_date = '2010-01-01'
    end_date = '2026-04-04'

    for pair in pairs_config:
        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            print(f"ERROR: Could not load {pair}")
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)

    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return

    all_dxy = {}
    all_dxy_sma = {}
    for pair in all_h4:
        all_dxy[pair] = dxy_daily.reindex(all_h4[pair].index, method='ffill')
        all_dxy_sma[pair] = all_dxy[pair].rolling(window=10).mean()

    # Get all trades for all pairs
    print(f"\nCollecting trades from all 4 pairs...")
    all_trades = []
    for pair, config in pairs_config.items():
        trades = get_all_trades_with_timing(
            all_h4[pair], all_h1[pair], all_rsi[pair],
            all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
            pair, config['signal_type'],
            config['atr_m2'], config['atr_m3']
        )
        all_trades.extend(trades)
        print(f"  {pair}: {len(trades)} trades")

    print(f"\nTotal trades across all pairs: {len(all_trades)}")

    # ===== TEST 1: $100 starting capital =====
    print(f"\n{'='*60}")
    print("TEST 1: $100 Starting Capital (Full Compounding)")
    print(f"{'='*60}")

    result_100 = compound_backtest(all_trades, initial_capital=100, kelly_pct=0.27, sl_pips=10)

    print(f"\n  Initial Capital: ${result_100['initial_capital']:,.2f}")
    print(f"  Final Balance:   ${result_100['final_balance']:,.2f}")
    print(f"  Total Return:    {result_100['total_return']:+,.1f}%")
    print(f"  Total Trades:    {result_100['total_trades']}")
    print(f"  Win Rate:        {result_100['win_rate']:.1f}%")
    print(f"  Max Drawdown:    ${result_100['max_drawdown']:,.2f} ({result_100['max_drawdown_pct']:.1f}%)")
    print(f"  Max Cons Losses: {result_100['max_consecutive_losses']}")

    print(f"\n  Per-Pair Breakdown:")
    for pair, stats in result_100['pair_stats'].items():
        print(f"    {pair:10s}: {stats['trades']:4d} trades | WR={stats['win_rate']:5.1f}% | P/L=${stats['total_pnl']:+,.2f}")

    # ===== TEST 2: $50,000 starting capital (demo account) =====
    print(f"\n{'='*60}")
    print("TEST 2: $50,000 Starting Capital (Demo Account)")
    print(f"{'='*60}")

    result_50k = compound_backtest(all_trades, initial_capital=50000, kelly_pct=0.27, sl_pips=10)

    print(f"\n  Initial Capital: ${result_50k['initial_capital']:,.2f}")
    print(f"  Final Balance:   ${result_50k['final_balance']:,.2f}")
    print(f"  Total Return:    {result_50k['total_return']:+,.1f}%")
    print(f"  Total Trades:    {result_50k['total_trades']}")
    print(f"  Win Rate:        {result_50k['win_rate']:.1f}%")
    print(f"  Max Drawdown:    ${result_50k['max_drawdown']:,.2f} ({result_50k['max_drawdown_pct']:.1f}%)")
    print(f"  Max Cons Losses: {result_50k['max_consecutive_losses']}")

    print(f"\n  Per-Pair Breakdown:")
    for pair, stats in result_50k['pair_stats'].items():
        print(f"    {pair:10s}: {stats['trades']:4d} trades | WR={stats['win_rate']:5.1f}% | P/L=${stats['total_pnl']:+,.2f}")

    # ===== TEST 3: Milestone tracking =====
    print(f"\n{'='*60}")
    print("TEST 3: Growth Milestones ($100 start)")
    print(f"{'='*60}")

    milestones = [200, 500, 1000, 2000, 5000, 10000, 25000, 50000, 100000]
    for target in milestones:
        reached = None
        for t in result_100['trade_results']:
            if t['balance_after'] >= target:
                reached = t
                break
        if reached:
            print(f"  ${target:>8,}: Reached at trade #{reached['trade_num']} ({reached['time'].date()})")
        else:
            print(f"  ${target:>8,}: Not reached")

    # ===== TEST 4: Year-by-year breakdown =====
    print(f"\n{'='*60}")
    print("TEST 4: Year-by-Year Performance ($100 start)")
    print(f"{'='*60}")

    yearly = {}
    for t in result_100['trade_results']:
        year = t['time'].year
        if year not in yearly:
            yearly[year] = {'trades': 0, 'wins': 0, 'pnl': 0, 'start_balance': t['balance_before']}
        yearly[year]['trades'] += 1
        if t['pnl_dollars'] > 0:
            yearly[year]['wins'] += 1
        yearly[year]['pnl'] += t['pnl_dollars']
        yearly[year]['end_balance'] = t['balance_after']

    print(f"\n  {'Year':6s} | {'Trades':7s} | {'WR':6s} | {'Start':>10s} | {'End':>10s} | {'P/L':>10s} | {'Return':>8s}")
    print(f"  {'-'*65}")

    for year in sorted(yearly.keys()):
        y = yearly[year]
        wr = y['wins'] / y['trades'] * 100 if y['trades'] > 0 else 0
        ret = (y['end_balance'] - y['start_balance']) / y['start_balance'] * 100 if y['start_balance'] > 0 else 0
        print(f"  {year:6d} | {y['trades']:7d} | {wr:5.1f}% | ${y['start_balance']:9.2f} | ${y['end_balance']:9.2f} | ${y['pnl']:+9.2f} | {ret:+7.1f}%")

    # ===== SAVE =====
    out_path = Path("results/compounding_backtest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {
        'test_100': {
            'initial_capital': result_100['initial_capital'],
            'final_balance': result_100['final_balance'],
            'total_return': result_100['total_return'],
            'total_trades': result_100['total_trades'],
            'win_rate': result_100['win_rate'],
            'max_drawdown': result_100['max_drawdown'],
            'max_drawdown_pct': result_100['max_drawdown_pct'],
            'max_consecutive_losses': result_100['max_consecutive_losses'],
            'pair_stats': result_100['pair_stats'],
        },
        'test_50k': {
            'initial_capital': result_50k['initial_capital'],
            'final_balance': result_50k['final_balance'],
            'total_return': result_50k['total_return'],
            'total_trades': result_50k['total_trades'],
            'win_rate': result_50k['win_rate'],
            'max_drawdown': result_50k['max_drawdown'],
            'max_drawdown_pct': result_50k['max_drawdown_pct'],
            'max_consecutive_losses': result_50k['max_consecutive_losses'],
            'pair_stats': result_50k['pair_stats'],
        },
        'yearly': {str(k): v for k, v in yearly.items()},
    }

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
