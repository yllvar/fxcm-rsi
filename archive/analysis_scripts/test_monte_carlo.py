#!/usr/bin/env python3
"""
MONTE CARLO SIMULATION: Risk analysis for ATR 0.8/1.6 strategy

Uses actual trade distribution from backtest (not synthetic random walks).
Resamples trades with replacement to simulate possible future outcomes.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import urllib.request
import ssl
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULT = 100
SPREAD = 1.3


def load_h4():
    path = Path("data/USDJPY/USDJPY240.csv")
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1():
    path = Path("data/USDJPY/USDJPY60.csv")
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


def get_trade_pnls(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                    use_atr=False, atr_m2=0.8, atr_m3=1.6,
                    tp_pips=30, sl_pips=10, max_bars=20):
    """Get list of individual trade P/L values"""
    pnls = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue

        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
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
            lower_wick = min(bar['open'], bar['close']) - bar['low']
            if body > 0 and lower_wick > body * 1.5:
                reversal_found = True
                break

        if not reversal_found:
            continue

        market_price = h1_window.iloc[0]['open']

        if use_atr:
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            tranche_pips = [0, -atr_m2 * current_atr * PIP_MULT, -atr_m3 * current_atr * PIP_MULT]
        else:
            tranche_pips = [0, -10, -20]

        entries = []
        for offset_pips in tranche_pips:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + SPREAD / PIP_MULT
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

        init_sl = avg_entry - 10 / PIP_MULT
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / PIP_MULT

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if bar['low'] <= init_sl:
                pnl = (init_sl - avg_entry) * PIP_MULT * (n_filled / 3)
                hit = True
                break
            if bar['low'] <= trail_stop:
                exit_p = (trail_stop - avg_entry) * PIP_MULT
                pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                hit = True
                break
            close_fav = (bar['close'] - avg_entry) * PIP_MULT
            if close_fav > peak_fav:
                peak_fav = close_fav
                trail_stop = avg_entry + (peak_fav - sl_pips) / PIP_MULT
            if not scaled_out and close_fav >= tp_pips:
                first_pnl = tp_pips * 0.5
                scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / 3)

        pnls.append(pnl)

    return pnls


def monte_carlo_compounding(trade_pnls, n_simulations=10000, n_months=12,
                              trades_per_month=1.5, initial_capital=100,
                              kelly_pct=0.27, sl_pips=10):
    """
    Monte Carlo simulation with compounding.
    Resamples trades with replacement, compounds capital each trade.
    """
    pip_value_base = initial_capital * kelly_pct / sl_pips  # $2.70/pip at $100

    final_capitals = []
    max_drawdowns = []
    monthly_returns = []

    for sim in range(n_simulations):
        capital = initial_capital
        peak_capital = initial_capital
        max_dd = 0
        sim_monthly = []

        for month in range(n_months):
            month_start_capital = capital
            n_trades = max(1, int(np.round(np.random.poisson(trades_per_month))))

            for _ in range(n_trades):
                # Resample a trade P/L
                trade_pnl_pips = np.random.choice(trade_pnls)

                # Scale pip value to current capital
                pip_value = capital * kelly_pct / sl_pips
                trade_pnl_dollars = trade_pnl_pips * pip_value / pip_value_base

                capital += trade_pnl_dollars
                capital = max(capital, 0)  # Can't go below 0

                if capital > peak_capital:
                    peak_capital = capital
                dd = (peak_capital - capital) / peak_capital * 100
                if dd > max_dd:
                    max_dd = dd

            month_return = (capital - month_start_capital) / month_start_capital * 100 if month_start_capital > 0 else 0
            sim_monthly.append(month_return)

        final_capitals.append(capital)
        max_drawdowns.append(max_dd)
        monthly_returns.append(sim_monthly)

    final_capitals = np.array(final_capitals)
    max_drawdowns = np.array(max_drawdowns)
    monthly_returns = np.array(monthly_returns)

    return {
        'final_capital_mean': np.mean(final_capitals),
        'final_capital_median': np.median(final_capitals),
        'final_capital_5th': np.percentile(final_capitals, 5),
        'final_capital_25th': np.percentile(final_capitals, 25),
        'final_capital_75th': np.percentile(final_capitals, 75),
        'final_capital_95th': np.percentile(final_capitals, 95),
        'final_capital_min': np.min(final_capitals),
        'final_capital_max': np.max(final_capitals),
        'pct_profitable': np.mean(final_capitals > initial_capital) * 100,
        'pct_doubled': np.mean(final_capitals > initial_capital * 2) * 100,
        'pct_halved': np.mean(final_capitals < initial_capital * 0.5) * 100,
        'pct_bust': np.mean(final_capitals < initial_capital * 0.1) * 100,
        'max_dd_mean': np.mean(max_drawdowns),
        'max_dd_median': np.median(max_drawdowns),
        'max_dd_95th': np.percentile(max_drawdowns, 95),
        'monthly_return_mean': np.mean(monthly_returns),
        'monthly_return_median': np.median(monthly_returns),
        'monthly_return_std': np.std(monthly_returns),
    }


def main():
    print("=" * 80)
    print("MONTE CARLO SIMULATION: ATR 0.8/1.6 Strategy")
    print("=" * 80)

    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)
    atr_h4 = compute_atr(h4, 14)

    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    # Get actual trade P/L values
    print(f"\nExtracting trade P/L values from backtest...")
    pnls = get_trade_pnls(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                           use_atr=True, atr_m2=0.8, atr_m3=1.6)

    print(f"  Total trades: {len(pnls)}")
    print(f"  Win rate: {sum(1 for p in pnls if p > 0) / len(pnls) * 100:.1f}%")
    print(f"  Mean P/L: {np.mean(pnls):+.2f} pips")
    print(f"  Median P/L: {np.median(pnls):+.2f} pips")
    print(f"  Std P/L: {np.std(pnls):.2f} pips")
    print(f"  Min: {np.min(pnls):+.2f}, Max: {np.max(pnls):+.2f}")

    # Monte Carlo simulations
    print(f"\n{'='*60}")
    print("MONTE CARLO: 10,000 simulations, 12 months, Half Kelly")
    print(f"{'='*60}")

    for trades_pm in [1.0, 1.5, 2.0]:
        print(f"\n  --- Trades/month: {trades_pm} ---")
        results = monte_carlo_compounding(pnls, n_simulations=10000, n_months=12,
                                           trades_per_month=trades_pm,
                                           initial_capital=100, kelly_pct=0.27, sl_pips=10)

        print(f"  Final Capital (mean):   ${results['final_capital_mean']:,.2f}")
        print(f"  Final Capital (median): ${results['final_capital_median']:,.2f}")
        print(f"  5th percentile:         ${results['final_capital_5th']:,.2f}")
        print(f"  25th percentile:        ${results['final_capital_25th']:,.2f}")
        print(f"  75th percentile:        ${results['final_capital_75th']:,.2f}")
        print(f"  95th percentile:        ${results['final_capital_95th']:,.2f}")
        print(f"  Min:                    ${results['final_capital_min']:,.2f}")
        print(f"  Max:                    ${results['final_capital_max']:,.2f}")
        print(f"  % Profitable:           {results['pct_profitable']:.1f}%")
        print(f"  % Doubled:              {results['pct_doubled']:.1f}%")
        print(f"  % Halved:               {results['pct_halved']:.1f}%")
        print(f"  % Bust (<$10):          {results['pct_bust']:.1f}%")
        print(f"  Max Drawdown (mean):    {results['max_dd_mean']:.1f}%")
        print(f"  Max Drawdown (95th):    {results['max_dd_95th']:.1f}%")
        print(f"  Monthly Return (mean):  {results['monthly_return_mean']:+.1f}%")
        print(f"  Monthly Return (median):{results['monthly_return_median']:+.1f}%")

    # Also test without compounding (fixed position size)
    print(f"\n{'='*60}")
    print("MONTE CARLO: Fixed Position Size (no compounding)")
    print(f"{'='*60}")

    fixed_pnl_dollars = [p * 2.70 / 2.70 for p in pnls]  # $2.70/pip, $27 risk

    for trades_pm in [1.5]:
        print(f"\n  --- Trades/month: {trades_pm} (Fixed $27 risk/trade) ---")
        n_sim = 10000
        final_results = []
        for sim in range(n_sim):
            capital = 100
            n_trades = max(1, int(np.round(np.random.poisson(trades_pm)))) * 12
            for _ in range(n_trades):
                trade_pnl = np.random.choice(pnls)
                capital += trade_pnl  # 1 pip = $1 at fixed $27 risk / 10 pip SL... no
                # Actually: pip_value = $27/10 = $2.70/pip
                capital += trade_pnl * 0  # Reset, do it properly
            # Simpler: just sum random trades
            total_pips = sum(np.random.choice(pnls) for _ in range(n_trades))
            final_cap = 100 + total_pips * 2.70
            final_results.append(max(final_cap, 0))

        final_results = np.array(final_results)
        print(f"  Final Capital (mean):   ${np.mean(final_results):,.2f}")
        print(f"  Final Capital (median): ${np.median(final_results):,.2f}")
        print(f"  5th percentile:         ${np.percentile(final_results, 5):,.2f}")
        print(f"  95th percentile:        ${np.percentile(final_results, 95):,.2f}")
        print(f"  % Profitable:           {np.mean(final_results > 100)*100:.1f}%")

    # Save
    out_path = Path("results/monte_carlo.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {
        'trade_stats': {
            'n_trades': len(pnls),
            'win_rate': sum(1 for p in pnls if p > 0) / len(pnls) * 100,
            'mean_pnl': float(np.mean(pnls)),
            'median_pnl': float(np.median(pnls)),
            'std_pnl': float(np.std(pnls)),
            'min_pnl': float(np.min(pnls)),
            'max_pnl': float(np.max(pnls)),
        },
    }

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
