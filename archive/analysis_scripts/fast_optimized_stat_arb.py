"""
Fast Optimized Statistical Arbitrage Strategy

Simplified version with faster parameter optimization
"""

import pandas as pd
import numpy as np
import os
import warnings
from itertools import product
warnings.filterwarnings('ignore')


class FastOptimizedStatArb:
    """Fast optimized statistical arbitrage"""
    
    def __init__(self, 
                 lookback_period: int = 20,
                 entry_threshold: float = 2.0,
                 exit_threshold: float = 0.5,
                 stop_loss_threshold: float = 3.0,
                 min_correlation: float = 0.7,
                 position_size_pct: float = 0.1,
                 transaction_cost_pips: float = 1.5):
        
        self.lookback_period = lookback_period
        self.entry_threshold = entry_threshold
        self.exit_threshold = exit_threshold
        self.stop_loss_threshold = stop_loss_threshold
        self.min_correlation = min_correlation
        self.position_size_pct = position_size_pct
        self.transaction_cost_pips = transaction_cost_pips
    
    def load_data(self, pair1_path: str, pair2_path: str) -> pd.DataFrame:
        """Load and align data"""
        
        # Load EUR/USD
        eurusd = pd.read_csv(pair1_path)
        eurusd['datetime'] = pd.to_datetime(eurusd['datetime'])
        eurusd = eurusd.set_index('datetime')[['close']].rename(columns={'close': 'eurusd'})
        
        # Load GBP/USD
        gbpusd = pd.read_csv(pair2_path)
        gbpusd['datetime'] = pd.to_datetime(gbpusd['datetime'])
        gbpusd = gbpusd.set_index('datetime')[['close']].rename(columns={'close': 'gbpusd'})
        
        # Merge
        df = pd.merge_asof(
            eurusd.sort_index(),
            gbpusd.sort_index(),
            left_index=True,
            right_index=True,
            direction='backward'
        )
        
        # Calculate returns and spread
        df['eurusd_return'] = df['eurusd'].pct_change()
        df['gbpusd_return'] = df['gbpusd'].pct_change()
        df['spread'] = df['eurusd_return'] - df['gbpusd_return']
        
        # Calculate rolling correlation
        df['correlation'] = df['eurusd_return'].rolling(self.lookback_period).corr(df['gbpusd_return'])
        
        # Calculate z-score
        df['spread_mean'] = df['spread'].rolling(self.lookback_period).mean()
        df['spread_std'] = df['spread'].rolling(self.lookback_period).std()
        df['zscore'] = (df['spread'] - df['spread_mean']) / df['spread_std']
        
        # Drop NaN
        df = df.dropna()
        
        return df
    
    def backtest(self, df: pd.DataFrame, initial_capital: float = 10000) -> dict:
        """Fast backtest"""
        
        # Generate signals
        signals = np.zeros(len(df))
        position = 0
        
        for i in range(1, len(df)):
            zscore = df['zscore'].iloc[i]
            correlation = df['correlation'].iloc[i]
            
            if correlation < self.min_correlation:
                position = 0
            elif position == 0:
                if zscore < -self.entry_threshold:
                    position = 1
                elif zscore > self.entry_threshold:
                    position = -1
            elif position == 1:
                if zscore > -self.exit_threshold or zscore < -self.stop_loss_threshold:
                    position = 0
            elif position == -1:
                if zscore < self.exit_threshold or zscore > self.stop_loss_threshold:
                    position = 0
            
            signals[i] = position
        
        # Calculate P&L (simplified)
        capital = initial_capital
        trades = []
        
        # Track position changes
        position_changes = np.where(np.diff(signals) != 0)[0] + 1
        
        for idx in position_changes:
            if signals[idx-1] != 0:  # Closing position
                # Calculate return for the holding period
                start_idx = idx - 1
                end_idx = idx
                
                if start_idx >= 0 and end_idx < len(df):
                    eurusd_return = (df['eurusd'].iloc[end_idx] - df['eurusd'].iloc[start_idx]) / df['eurusd'].iloc[start_idx]
                    gbpusd_return = (df['gbpusd'].iloc[end_idx] - df['gbpusd'].iloc[start_idx]) / df['gbpusd'].iloc[start_idx]
                    
                    # Apply transaction costs
                    trade_cost = (self.transaction_cost_pips / 10000) * 2
                    
                    if signals[idx-1] == 1:
                        pnl = capital * self.position_size_pct * (eurusd_return - gbpusd_return - trade_cost)
                    else:
                        pnl = capital * self.position_size_pct * (-eurusd_return + gbpusd_return - trade_cost)
                    
                    capital += pnl
                    trades.append(pnl)
        
        # Calculate metrics
        trades_array = np.array(trades) if trades else np.array([0])
        
        total_trades = len(trades)
        winning_trades = np.sum(trades_array > 0)
        losing_trades = np.sum(trades_array < 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        gross_profit = np.sum(trades_array[trades_array > 0])
        gross_loss = abs(np.sum(trades_array[trades_array < 0]))
        net_profit = capital - initial_capital
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        # Calculate Sharpe
        if len(trades_array) > 1 and np.std(trades_array) > 0:
            sharpe = np.mean(trades_array) / np.std(trades_array) * np.sqrt(252)
        else:
            sharpe = 0
        
        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'net_profit': net_profit,
            'profit_factor': profit_factor,
            'sharpe_ratio': sharpe,
            'final_capital': capital
        }
    
    def optimize(self, df: pd.DataFrame) -> dict:
        """Fast optimization"""
        
        param_grid = {
            'lookback_period': [15, 20, 25],
            'entry_threshold': [1.8, 2.0, 2.2],
            'exit_threshold': [0.4, 0.5, 0.6],
            'stop_loss_threshold': [2.8, 3.0, 3.2],
            'min_correlation': [0.65, 0.7, 0.75]
        }
        
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        param_combinations = list(product(*param_values))
        
        print(f"Testing {len(param_combinations)} parameter combinations...")
        
        best_score = -float('inf')
        best_params = None
        best_result = None
        
        for i, combo in enumerate(param_combinations):
            params = dict(zip(param_names, combo))
            
            # Create strategy
            strategy = FastOptimizedStatArb(**params)
            
            # Run backtest
            result = strategy.backtest(df.copy())
            
            # Calculate score
            if result['total_trades'] > 5:
                score = (
                    result['profit_factor'] * 0.4 +
                    result['sharpe_ratio'] * 0.3 +
                    result['win_rate'] * 0.3
                )
            else:
                score = -100
            
            if score > best_score:
                best_score = score
                best_params = params
                best_result = result
            
            if (i + 1) % 10 == 0:
                print(f"  Progress: {i+1}/{len(param_combinations)}")
        
        return {
            'best_params': best_params,
            'best_result': best_result,
            'best_score': best_score
        }


def main():
    """Main function"""
    
    print("\n" + "=" * 70)
    print("FAST OPTIMIZED STATISTICAL ARBITRAGE")
    print("=" * 70)
    
    # Load data
    eurusd_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    gbpusd_path = 'data/GBPUSD/ohlcv/GBPUSD-H1-COMBINED.csv'
    
    if not os.path.exists(eurusd_path) or not os.path.exists(gbpusd_path):
        print("Error: Data files not found.")
        return
    
    # Load data
    baseline = FastOptimizedStatArb()
    df = baseline.load_data(eurusd_path, gbpusd_path)
    
    print(f"Data loaded: {len(df)} bars")
    print(f"Average correlation: {df['correlation'].mean():.4f}")
    
    # Run baseline
    print("\n1. BASELINE STRATEGY")
    print("-" * 70)
    
    baseline_results = baseline.backtest(df.copy())
    
    print(f"  Total Trades:    {baseline_results['total_trades']}")
    print(f"  Win Rate:        {baseline_results['win_rate']*100:.1f}%")
    print(f"  Net Profit:      ${baseline_results['net_profit']:.2f}")
    print(f"  Profit Factor:   {baseline_results['profit_factor']:.2f}")
    print(f"  Sharpe Ratio:    {baseline_results['sharpe_ratio']:.2f}")
    
    # Run optimization
    print("\n2. PARAMETER OPTIMIZATION")
    print("-" * 70)
    
    optimizer = FastOptimizedStatArb()
    optimization_results = optimizer.optimize(df.copy())
    
    print(f"\nBest Parameters:")
    for k, v in optimization_results['best_params'].items():
        print(f"  {k}: {v}")
    
    print(f"\nOptimization Score: {optimization_results['best_score']:.4f}")
    
    # Run optimized
    print("\n3. OPTIMIZED STRATEGY")
    print("-" * 70)
    
    optimized_results = optimization_results['best_result']
    
    print(f"  Total Trades:    {optimized_results['total_trades']}")
    print(f"  Win Rate:        {optimized_results['win_rate']*100:.1f}%")
    print(f"  Net Profit:      ${optimized_results['net_profit']:.2f}")
    print(f"  Profit Factor:   {optimized_results['profit_factor']:.2f}")
    print(f"  Sharpe Ratio:    {optimized_results['sharpe_ratio']:.2f}")
    
    # Compare
    print("\n4. COMPARISON")
    print("-" * 70)
    
    print(f"{'Metric':<20} {'Baseline':>12} {'Optimized':>12} {'Improvement':>12}")
    print("-" * 70)
    
    metrics = [
        ('Net Profit', 'net_profit', '${:.2f}'),
        ('Win Rate', 'win_rate', '{:.1%}'),
        ('Profit Factor', 'profit_factor', '{:.2f}'),
        ('Sharpe Ratio', 'sharpe_ratio', '{:.2f}'),
        ('Total Trades', 'total_trades', '{:.0f}')
    ]
    
    for name, key, fmt in metrics:
        baseline_val = baseline_results[key]
        optimized_val = optimized_results[key]
        
        if key in ['net_profit', 'win_rate', 'profit_factor', 'sharpe_ratio']:
            if baseline_val != 0:
                improvement = ((optimized_val - baseline_val) / abs(baseline_val)) * 100
                improvement_str = f'{improvement:+.1f}%'
            else:
                improvement_str = 'N/A'
        else:
            improvement_str = 'N/A'
        
        print(f"{name:<20} {fmt.format(baseline_val):>12} {fmt.format(optimized_val):>12} {improvement_str:>12}")
    
    # Verdict
    print("\n" + "=" * 70)
    print("VERDICT")
    print("=" * 70)
    
    if optimized_results['net_profit'] > 0 and optimized_results['win_rate'] > 0.5 and optimized_results['profit_factor'] > 1.2:
        print("  ✅ OPTIMIZED STRATEGY IS PROFITABLE")
    elif optimized_results['net_profit'] > 0:
        print("  ⚠️  OPTIMIZED STRATEGY IS MARGINALLY PROFITABLE")
    elif optimized_results['profit_factor'] > 0.9 and optimized_results['sharpe_ratio'] > 0:
        print("  📊 OPTIMIZED STRATEGY SHOWS PROMISE")
    else:
        print("  ❌ OPTIMIZED STRATEGY IS NOT PROFITABLE")
    
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()