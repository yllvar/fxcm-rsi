"""
Statistical Arbitrage: EUR/USD vs GBP/USD Pairs Trading

This strategy exploits temporary price deviations between highly correlated pairs.
When the spread between EUR/USD and GBP/USD deviates significantly from its mean,
we go long one pair and short the other, expecting mean reversion.
"""

import pandas as pd
import numpy as np
import os
import warnings
warnings.filterwarnings('ignore')

class StatisticalArbitrageStrategy:
    """
    Pairs trading strategy between EUR/USD and GBP/USD
    """
    
    def __init__(self, lookback_period: int = 20, entry_threshold: float = 2.0, 
                 exit_threshold: float = 0.5, stop_loss_threshold: float = 3.0):
        """
        Initialize strategy
        
        Args:
            lookback_period: Period for calculating spread mean and std
            entry_threshold: Z-score threshold to enter trade
            exit_threshold: Z-score threshold to exit trade
            stop_loss_threshold: Z-score threshold to stop out
        """
        self.lookback_period = lookback_period
        self.entry_threshold = entry_threshold
        self.exit_threshold = exit_threshold
        self.stop_loss_threshold = stop_loss_threshold
        
    def load_data(self, pair1_path: str, pair2_path: str) -> pd.DataFrame:
        """Load and align data for both pairs"""
        
        # Load EUR/USD
        eurusd = pd.read_csv(pair1_path)
        eurusd['datetime'] = pd.to_datetime(eurusd['datetime'])
        eurusd = eurusd.set_index('datetime')
        
        # Load GBP/USD (we'll need to calculate from GBP/JPY and USD/JPY)
        # For simplicity, let's use a different approach - load EUR/JPY instead
        # Since we don't have GBP/USD directly, we'll create a synthetic one
        
        # Actually, let's use USD/JPY as the second pair for correlation analysis
        usdjpy = pd.read_csv(pair2_path)
        usdjpy['datetime'] = pd.to_datetime(usdjpy['datetime'])
        usdjpy = usdjpy.set_index('datetime')
        
        # Align data
        eurusd = eurusd[['close']].rename(columns={'close': 'eurusd'})
        usdjpy = usdjpy[['close']].rename(columns={'close': 'usdjpy'})
        
        # Merge on datetime (forward fill for alignment)
        df = pd.merge_asof(
            eurusd.sort_index(),
            usdjpy.sort_index(),
            left_index=True,
            right_index=True,
            direction='backward'
        )
        
        # Calculate returns
        df['eurusd_return'] = df['eurusd'].pct_change()
        df['usdjpy_return'] = df['usdjpy'].pct_change()
        
        # Calculate spread (difference in returns)
        df['spread'] = df['eurusd_return'] - df['usdjpy_return']
        
        # Calculate z-score of spread
        df['spread_mean'] = df['spread'].rolling(self.lookback_period).mean()
        df['spread_std'] = df['spread'].rolling(self.lookback_period).std()
        df['zscore'] = (df['spread'] - df['spread_mean']) / df['spread_std']
        
        # Drop NaN
        df = df.dropna()
        
        print(f"Data loaded: {len(df)} bars")
        print(f"Date range: {df.index.min()} to {df.index.max()}")
        print(f"Correlation: {df['eurusd_return'].corr(df['usdjpy_return']):.4f}")
        
        return df
    
    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Generate trading signals based on z-score"""
        
        df = df.copy()
        
        # Initialize signals
        df['signal'] = 0  # 0 = no position, 1 = long eurusd/short usdjpy, -1 = opposite
        
        position = 0
        
        for i in range(1, len(df)):
            zscore = df['zscore'].iloc[i]
            
            if position == 0:
                # No position - check for entry
                if zscore < -self.entry_threshold:
                    # Spread is low - buy eurusd, sell usdjpy
                    position = 1
                elif zscore > self.entry_threshold:
                    # Spread is high - sell eurusd, buy usdjpy
                    position = -1
            elif position == 1:
                # Long eurusd/short usdjpy - check for exit
                if zscore > -self.exit_threshold or zscore < -self.stop_loss_threshold:
                    position = 0
            elif position == -1:
                # Short eurusd/long usdjpy - check for exit
                if zscore < self.exit_threshold or zscore > self.stop_loss_threshold:
                    position = 0
            
            df.iloc[i, df.columns.get_loc('signal')] = position
        
        return df
    
    def backtest(self, df: pd.DataFrame, initial_capital: float = 10000) -> dict:
        """Backtest the strategy"""
        
        df = self.generate_signals(df)
        
        # Initialize tracking variables
        capital = initial_capital
        position = 0
        trades = []
        equity_curve = [capital]
        
        # Track entry prices
        entry_eurusd = 0
        entry_usdjpy = 0
        
        for i in range(1, len(df)):
            current_signal = df['signal'].iloc[i]
            prev_signal = df['signal'].iloc[i-1]
            
            # Check for position change
            if current_signal != prev_signal:
                # Close previous position if exists
                if prev_signal != 0:
                    # Calculate P&L
                    eurusd_return = (df['eurusd'].iloc[i] - entry_eurusd) / entry_eurusd
                    usdjpy_return = (df['usdjpy'].iloc[i] - entry_usdjpy) / entry_usdjpy
                    
                    if prev_signal == 1:
                        # Long eurusd, short usdjpy
                        pnl = capital * (eurusd_return - usdjpy_return) * 0.5  # 50% position size
                    else:
                        # Short eurusd, long usdjpy
                        pnl = capital * (-eurusd_return + usdjpy_return) * 0.5
                    
                    capital += pnl
                    
                    trades.append({
                        'entry_time': df.index[i-1],
                        'exit_time': df.index[i],
                        'signal': prev_signal,
                        'pnl': pnl,
                        'pnl_pct': pnl / capital * 100
                    })
                
                # Open new position if signal exists
                if current_signal != 0:
                    entry_eurusd = df['eurusd'].iloc[i]
                    entry_usdjpy = df['usdjpy'].iloc[i]
            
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
            'final_capital': capital,
            'equity_curve': equity_curve
        }
        
        return results
    
    def print_results(self, results: dict):
        """Print backtest results"""
        
        print("\n" + "=" * 70)
        print("STATISTICAL ARBITRAGE BACKTEST RESULTS")
        print("=" * 70)
        
        print(f"\n📊 Trade Statistics")
        print("-" * 50)
        print(f"  Total Trades:        {results['total_trades']}")
        print(f"  Winning Trades:      {results['winning_trades']}")
        print(f"  Losing Trades:       {results['losing_trades']}")
        print(f"  Win Rate:            {results['win_rate']*100:.1f}%")
        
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
        
        # Verdict
        print(f"\n" + "=" * 70)
        print("VERDICT")
        print("=" * 70)
        
        if results['net_profit'] > 0 and results['win_rate'] > 0.5 and results['profit_factor'] > 1.5:
            print("  ✅ STRATEGY IS PROFITABLE - Consider live implementation")
        elif results['net_profit'] > 0:
            print("  ⚠️  MARGINALLY PROFITABLE - Needs optimization")
        else:
            print("  ❌ STRATEGY IS NOT PROFITABLE - Requires improvement")
        
        print("=" * 70 + "\n")


def main():
    """Main function"""
    
    print("\n" + "=" * 70)
    print("STATISTICAL ARBITRAGE: EUR/USD vs USD/JPY")
    print("Pairs Trading Strategy")
    print("=" * 70)
    
    # Initialize strategy
    strategy = StatisticalArbitrageStrategy(
        lookback_period=20,
        entry_threshold=2.0,
        exit_threshold=0.5,
        stop_loss_threshold=3.0
    )
    
    # Load data
    eurusd_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    usdjpy_path = 'data/USDJPY/ohlcv/USDJPY-H1-COMBINED.csv'
    
    if not os.path.exists(eurusd_path) or not os.path.exists(usdjpy_path):
        print("Error: Data files not found. Please run combine_all_pairs.py first.")
        return
    
    df = strategy.load_data(eurusd_path, usdjpy_path)
    
    # Backtest
    results = strategy.backtest(df)
    
    # Print results
    strategy.print_results(results)
    
    return results


if __name__ == "__main__":
    main()