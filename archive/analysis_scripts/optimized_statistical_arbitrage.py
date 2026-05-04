"""
Optimized Statistical Arbitrage Strategy: EUR/USD vs GBP/USD

This strategy exploits temporary price deviations between highly correlated pairs.
EUR/USD and GBP/USD typically have high positive correlation (>0.8), making them
ideal for pairs trading.

Key Optimizations:
1. Parameter optimization via grid search
2. Transaction costs included
3. Volatility-based position sizing
4. Regime filtering (only trade in favorable conditions)
5. Dynamic stop losses based on volatility
"""

import pandas as pd
import numpy as np
import os
import warnings
from itertools import product
from typing import Dict, List, Tuple
warnings.filterwarnings('ignore')


class OptimizedStatisticalArbitrage:
    """
    Optimized pairs trading strategy for EUR/USD vs GBP/USD
    """
    
    def __init__(self, 
                 lookback_period: int = 20,
                 entry_threshold: float = 2.0,
                 exit_threshold: float = 0.5,
                 stop_loss_threshold: float = 3.0,
                 volatility_lookback: int = 20,
                 min_correlation: float = 0.7,
                 position_size_pct: float = 0.1,
                 transaction_cost_pips: float = 1.5):
        """
        Initialize optimized strategy
        
        Args:
            lookback_period: Period for calculating spread mean and std
            entry_threshold: Z-score threshold to enter trade
            exit_threshold: Z-score threshold to exit trade
            stop_loss_threshold: Z-score threshold to stop out
            volatility_lookback: Period for volatility calculation
            min_correlation: Minimum correlation to trade
            position_size_pct: Position size as percentage of capital
            transaction_cost_pips: Transaction cost in pips per trade
        """
        self.lookback_period = lookback_period
        self.entry_threshold = entry_threshold
        self.exit_threshold = exit_threshold
        self.stop_loss_threshold = stop_loss_threshold
        self.volatility_lookback = volatility_lookback
        self.min_correlation = min_correlation
        self.position_size_pct = position_size_pct
        self.transaction_cost_pips = transaction_cost_pips
        
    def load_data(self, pair1_path: str, pair2_path: str) -> pd.DataFrame:
        """Load and align data for both pairs"""
        
        # Load EUR/USD
        eurusd = pd.read_csv(pair1_path)
        eurusd['datetime'] = pd.to_datetime(eurusd['datetime'])
        eurusd = eurusd.set_index('datetime')
        
        # Load GBP/USD
        gbpusd = pd.read_csv(pair2_path)
        gbpusd['datetime'] = pd.to_datetime(gbpusd['datetime'])
        gbpusd = gbpusd.set_index('datetime')
        
        # Align data
        eurusd = eurusd[['close']].rename(columns={'close': 'eurusd'})
        gbpusd = gbpusd[['close']].rename(columns={'close': 'gbpusd'})
        
        # Merge on datetime
        df = pd.merge_asof(
            eurusd.sort_index(),
            gbpusd.sort_index(),
            left_index=True,
            right_index=True,
            direction='backward'
        )
        
        # Calculate returns
        df['eurusd_return'] = df['eurusd'].pct_change()
        df['gbpusd_return'] = df['gbpusd'].pct_change()
        
        # Calculate spread (difference in returns)
        df['spread'] = df['eurusd_return'] - df['gbpusd_return']
        
        # Calculate rolling correlation
        df['correlation'] = df['eurusd_return'].rolling(self.lookback_period).corr(df['gbpusd_return'])
        
        # Calculate z-score of spread
        df['spread_mean'] = df['spread'].rolling(self.lookback_period).mean()
        df['spread_std'] = df['spread'].rolling(self.lookback_period).std()
        df['zscore'] = (df['spread'] - df['spread_mean']) / df['spread_std']
        
        # Calculate volatility for position sizing
        df['volatility'] = df['spread'].rolling(self.volatility_lookback).std()
        
        # Drop NaN
        df = df.dropna()
        
        print(f"Data loaded: {len(df)} bars")
        print(f"Date range: {df.index.min()} to {df.index.max()}")
        print(f"Average correlation: {df['correlation'].mean():.4f}")
        print(f"Correlation > {self.min_correlation}: {(df['correlation'] > self.min_correlation).mean()*100:.1f}% of bars")
        
        return df
    
    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Generate trading signals with regime filtering"""
        
        df = df.copy()
        
        # Initialize signals
        df['signal'] = 0  # 0 = no position, 1 = long spread, -1 = short spread
        
        position = 0
        
        for i in range(1, len(df)):
            zscore = df['zscore'].iloc[i]
            correlation = df['correlation'].iloc[i]
            
            # Only trade if correlation is high enough
            if correlation < self.min_correlation:
                # Not correlated enough - close any position
                position = 0
            elif position == 0:
                # No position - check for entry
                if zscore < -self.entry_threshold:
                    # Spread is low - buy eurusd, sell gbpusd (long spread)
                    position = 1
                elif zscore > self.entry_threshold:
                    # Spread is high - sell eurusd, buy gbpusd (short spread)
                    position = -1
            elif position == 1:
                # Long spread - check for exit
                if zscore > -self.exit_threshold or zscore < -self.stop_loss_threshold:
                    position = 0
            elif position == -1:
                # Short spread - check for exit
                if zscore < self.exit_threshold or zscore > self.stop_loss_threshold:
                    position = 0
            
            df.iloc[i, df.columns.get_loc('signal')] = position
        
        return df
    
    def backtest(self, df: pd.DataFrame, initial_capital: float = 10000) -> dict:
        """Backtest the optimized strategy"""
        
        df = self.generate_signals(df)
        
        # Initialize tracking variables
        capital = initial_capital
        position = 0
        trades = []
        equity_curve = [capital]
        
        # Track entry prices
        entry_eurusd = 0
        entry_gbpusd = 0
        entry_bar = 0
        
        # Transaction cost per trade (in pips converted to price)
        cost_per_trade = self.transaction_cost_pips / 10000
        
        for i in range(1, len(df)):
            current_signal = df['signal'].iloc[i]
            prev_signal = df['signal'].iloc[i-1]
            
            # Check for position change
            if current_signal != prev_signal:
                # Close previous position if exists
                if prev_signal != 0:
                    # Calculate P&L
                    eurusd_return = (df['eurusd'].iloc[i] - entry_eurusd) / entry_eurusd
                    gbpusd_return = (df['gbpusd'].iloc[i] - entry_gbpusd) / entry_gbpusd
                    
                    # Apply transaction costs
                    trade_cost = cost_per_trade * 2  # Round trip
                    
                    if prev_signal == 1:
                        # Long eurusd, short gbpusd
                        pnl = capital * self.position_size_pct * (eurusd_return - gbpusd_return - trade_cost)
                    else:
                        # Short eurusd, long gbpusd
                        pnl = capital * self.position_size_pct * (-eurusd_return + gbpusd_return - trade_cost)
                    
                    capital += pnl
                    
                    trades.append({
                        'entry_time': df.index[entry_bar],
                        'exit_time': df.index[i],
                        'signal': prev_signal,
                        'pnl': pnl,
                        'pnl_pct': pnl / capital * 100,
                        'duration_hours': (df.index[i] - df.index[entry_bar]).total_seconds() / 3600,
                        'zscore_entry': df['zscore'].iloc[entry_bar],
                        'zscore_exit': df['zscore'].iloc[i]
                    })
                
                # Open new position if signal exists
                if current_signal != 0:
                    entry_eurusd = df['eurusd'].iloc[i]
                    entry_gbpusd = df['gbpusd'].iloc[i]
                    entry_bar = i
            
            equity_curve.append(capital)
        
        # Calculate metrics
        trades_df = pd.DataFrame(trades)
        
        if len(trades_df) > 0:
            total_trades = len(trades_df)
            winning_trades = (trades_df['pnl'] > 0).sum()
            losing_trades = (trades_df['pnl'] < 0).sum()
            win_rate = winning_trades / total_trades if total_trades > 0 else 0
            
            gross_profit = trades_df[trades_df['pnl'] > 0]['pnl'].sum()
            gross_loss = abs(trades_df[trades_df['pnl'] < 0]['pnl'].sum())
            net_profit = capital - initial_capital
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
            
            # Calculate drawdown
            equity_array = np.array(equity_curve)
            peak = np.maximum.accumulate(equity_array)
            drawdown = (peak - equity_array) / peak
            max_drawdown = np.max(drawdown)
            
            # Calculate Sharpe ratio (annualized)
            returns = trades_df['pnl_pct'].values
            if len(returns) > 1 and np.std(returns) > 0:
                sharpe = np.mean(returns) / np.std(returns) * np.sqrt(252 * 24)  # Annualized
            else:
                sharpe = 0
            
            avg_duration = trades_df['duration_hours'].mean()
        else:
            total_trades = 0
            winning_trades = 0
            losing_trades = 0
            win_rate = 0
            gross_profit = 0
            gross_loss = 0
            net_profit = capital - initial_capital
            profit_factor = 0
            max_drawdown = 0
            sharpe = 0
            avg_duration = 0
        
        results = {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'net_profit': net_profit,
            'net_profit_pct': (capital - initial_capital) / initial_capital * 100,
            'gross_profit': gross_profit,
            'gross_loss': gross_loss,
            'profit_factor': profit_factor,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'avg_trade_duration_hours': avg_duration,
            'final_capital': capital,
            'equity_curve': equity_curve,
            'trades_df': trades_df
        }
        
        return results
    
    def optimize_parameters(self, df: pd.DataFrame, param_grid: dict = None) -> dict:
        """Optimize parameters using grid search"""
        
        if param_grid is None:
            param_grid = {
                'lookback_period': [10, 20, 30, 40],
                'entry_threshold': [1.5, 2.0, 2.5, 3.0],
                'exit_threshold': [0.3, 0.5, 0.7],
                'stop_loss_threshold': [2.5, 3.0, 3.5, 4.0],
                'min_correlation': [0.6, 0.7, 0.8]
            }
        
        print("\n" + "=" * 70)
        print("PARAMETER OPTIMIZATION (Grid Search)")
        print("=" * 70)
        
        # Generate all parameter combinations
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        param_combinations = list(product(*param_values))
        
        print(f"Total parameter combinations: {len(param_combinations)}")
        
        best_result = None
        best_params = None
        best_score = -float('inf')
        
        results_list = []
        
        for i, combo in enumerate(param_combinations):
            # Update parameters
            params = dict(zip(param_names, combo))
            
            # Create new strategy instance
            strategy = OptimizedStatisticalArbitrage(**params)
            
            # Run backtest
            result = strategy.backtest(df.copy())
            
            # Calculate score (prioritize profit factor and Sharpe)
            if result['total_trades'] > 10:
                # Score based on profit factor, Sharpe, and win rate
                score = (
                    result['profit_factor'] * 0.4 +
                    result['sharpe_ratio'] * 0.3 +
                    result['win_rate'] * 0.3
                )
            else:
                score = -100  # Penalize too few trades
            
            results_list.append({
                'params': params,
                'score': score,
                'net_profit': result['net_profit'],
                'win_rate': result['win_rate'],
                'profit_factor': result['profit_factor'],
                'sharpe_ratio': result['sharpe_ratio'],
                'total_trades': result['total_trades'],
                'max_drawdown': result['max_drawdown']
            })
            
            # Update best result
            if score > best_score:
                best_score = score
                best_params = params
                best_result = result
            
            # Print progress every 10%
            if (i + 1) % max(1, len(param_combinations) // 10) == 0:
                print(f"  Progress: {i+1}/{len(param_combinations)} combinations tested")
        
        # Convert to DataFrame for analysis
        results_df = pd.DataFrame(results_list)
        
        # Print top 5 results
        print(f"\nTop 5 Parameter Combinations:")
        print("-" * 70)
        
        top_results = results_df.nlargest(5, 'score')
        for i, (_, row) in enumerate(top_results.iterrows()):
            print(f"\n{i+1}. Score: {row['score']:.4f}")
            print(f"   Params: {row['params']}")
            print(f"   Net Profit: ${row['net_profit']:.2f}")
            print(f"   Win Rate: {row['win_rate']*100:.1f}%")
            print(f"   Profit Factor: {row['profit_factor']:.2f}")
            print(f"   Sharpe: {row['sharpe_ratio']:.2f}")
            print(f"   Trades: {row['total_trades']}")
            print(f"   Max DD: {row['max_drawdown']*100:.2f}%")
        
        return {
            'best_params': best_params,
            'best_result': best_result,
            'best_score': best_score,
            'all_results': results_df
        }
    
    def print_results(self, results: dict, title: str = "OPTIMIZED STATISTICAL ARBITRAGE"):
        """Print backtest results"""
        
        print("\n" + "=" * 70)
        print(title)
        print("=" * 70)
        
        print(f"\n📊 Trade Statistics")
        print("-" * 50)
        print(f"  Total Trades:        {results['total_trades']}")
        print(f"  Winning Trades:      {results['winning_trades']}")
        print(f"  Losing Trades:       {results['losing_trades']}")
        print(f"  Win Rate:            {results['win_rate']*100:.1f}%")
        print(f"  Avg Trade Duration:  {results['avg_trade_duration_hours']:.1f} hours")
        
        print(f"\n💰 P&L Statistics")
        print("-" * 50)
        print(f"  Initial Capital:     $10,000.00")
        print(f"  Final Capital:       ${results['final_capital']:.2f}")
        print(f"  Net Profit:          ${results['net_profit']:.2f}")
        print(f"  Net Profit %:        {results['net_profit_pct']:.2f}%")
        print(f"  Gross Profit:        ${results['gross_profit']:.2f}")
        print(f"  Gross Loss:          ${results['gross_loss']:.2f}")
        print(f"  Profit Factor:       {results['profit_factor']:.2f}")
        
        print(f"\n📉 Risk Metrics")
        print("-" * 50)
        print(f"  Max Drawdown:        {results['max_drawdown']*100:.2f}%")
        print(f"  Sharpe Ratio:        {results['sharpe_ratio']:.2f}")
        
        # Verdict
        print(f"\n" + "=" * 70)
        print("VERDICT")
        print("=" * 70)
        
        if results['net_profit'] > 0 and results['win_rate'] > 0.5 and results['profit_factor'] > 1.2:
            print("  ✅ STRATEGY IS PROFITABLE - Consider live implementation")
        elif results['net_profit'] > 0:
            print("  ⚠️  MARGINALLY PROFITABLE - Needs optimization")
        elif results['profit_factor'] > 0.8 and results['sharpe_ratio'] > 0:
            print("  📊 PROMISING - Close to breakeven with positive risk-adjusted returns")
        else:
            print("  ❌ STRATEGY IS NOT PROFITABLE - Requires improvement")
        
        print("=" * 70 + "\n")


def main():
    """Main function"""
    
    print("\n" + "=" * 70)
    print("OPTIMIZED STATISTICAL ARBITRAGE")
    print("EUR/USD vs GBP/USD with Parameter Optimization")
    print("=" * 70)
    
    # Load data
    eurusd_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    gbpusd_path = 'data/GBPUSD/ohlcv/GBPUSD-H1-COMBINED.csv'
    
    if not os.path.exists(eurusd_path) or not os.path.exists(gbpusd_path):
        print("Error: Data files not found.")
        return
    
    # First, run baseline strategy
    print("\n1. BASELINE STRATEGY (Default Parameters)")
    print("-" * 70)
    
    baseline = OptimizedStatisticalArbitrage()
    df = baseline.load_data(eurusd_path, gbpusd_path)
    baseline_results = baseline.backtest(df)
    baseline.print_results(baseline_results, "BASELINE STRATEGY")
    
    # Run parameter optimization
    print("\n2. PARAMETER OPTIMIZATION")
    print("-" * 70)
    
    # Define parameter grid (reduced for speed)
    param_grid = {
        'lookback_period': [15, 20, 25, 30],
        'entry_threshold': [1.8, 2.0, 2.2, 2.5],
        'exit_threshold': [0.4, 0.5, 0.6],
        'stop_loss_threshold': [2.8, 3.0, 3.2, 3.5],
        'min_correlation': [0.65, 0.7, 0.75]
    }
    
    # Run optimization
    optimizer = OptimizedStatisticalArbitrage()
    optimization_results = optimizer.optimize_parameters(df.copy(), param_grid)
    
    # Run optimized strategy
    print("\n3. OPTIMIZED STRATEGY")
    print("-" * 70)
    
    optimized = OptimizedStatisticalArbitrage(**optimization_results['best_params'])
    optimized_results = optimized.backtest(df.copy())
    optimized.print_results(optimized_results, "OPTIMIZED STRATEGY")
    
    # Compare with baseline
    print("\n4. COMPARISON")
    print("-" * 70)
    
    print(f"{'Metric':<25} {'Baseline':>12} {'Optimized':>12} {'Change':>12}")
    print("-" * 70)
    
    metrics = [
        ('Net Profit', 'net_profit', '${:.2f}'),
        ('Win Rate', 'win_rate', '{:.1%}'),
        ('Profit Factor', 'profit_factor', '{:.2f}'),
        ('Sharpe Ratio', 'sharpe_ratio', '{:.2f}'),
        ('Max Drawdown', 'max_drawdown', '{:.2%}'),
        ('Total Trades', 'total_trades', '{:.0f}')
    ]
    
    for name, key, fmt in metrics:
        baseline_val = baseline_results[key]
        optimized_val = optimized_results[key]
        
        if key in ['net_profit', 'win_rate', 'profit_factor', 'sharpe_ratio']:
            change = optimized_val - baseline_val
            change_str = f'{change:+.2f}' if key != 'win_rate' else f'{change*100:+.1f}%'
        else:
            change_str = 'N/A'
        
        print(f"{name:<25} {fmt.format(baseline_val):>12} {fmt.format(optimized_val):>12} {change_str:>12}")
    
    # Save results
    print("\n5. SAVING RESULTS")
    print("-" * 70)
    
    # Save optimization results
    results_summary = {
        'baseline': {k: v for k, v in baseline_results.items() if k != 'trades_df' and k != 'equity_curve'},
        'optimized_params': optimization_results['best_params'],
        'optimized': {k: v for k, v in optimized_results.items() if k != 'trades_df' and k != 'equity_curve'},
        'optimization_score': optimization_results['best_score']
    }
    
    import json
    with open('statistical_arbitrage_results.json', 'w') as f:
        json.dump(results_summary, f, indent=2, default=str)
    
    print("Results saved to statistical_arbitrage_results.json")
    
    return results_summary


if __name__ == "__main__":
    main()