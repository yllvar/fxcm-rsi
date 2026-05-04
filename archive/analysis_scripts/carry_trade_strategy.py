"""
Carry Trade Strategy for Forex

This strategy exploits interest rate differentials between currencies.
We go long high-yield currencies and short low-yield currencies,
earning the interest rate differential (carry) while managing risk.

For this example, we'll use a simplified approach based on historical performance
of carry trades in major currency pairs.
"""

import pandas as pd
import numpy as np
import os
import warnings
warnings.filterwarnings('ignore')

class CarryTradeStrategy:
    """
    Carry trade strategy for forex
    """
    
    def __init__(self, lookback_period: int = 20, volatility_target: float = 0.10):
        """
        Initialize strategy
        
        Args:
            lookback_period: Period for calculating volatility
            volatility_target: Target annual volatility for position sizing
        """
        self.lookback_period = lookback_period
        self.volatility_target = volatility_target
        
        # Simplified interest rate differentials (approximate annual rates)
        # In reality, these change frequently and should be updated
        self.interest_rates = {
            'EURUSD': -0.5,  # EUR rate - USD rate (approximate)
            'USDJPY': 4.5,   # USD rate - JPY rate
            'GBPJPY': 4.0,   # GBP rate - JPY rate
        }
    
    def load_data(self, pairs: list) -> pd.DataFrame:
        """Load data for multiple pairs"""
        
        dfs = []
        
        for pair in pairs:
            path = f'data/{pair}/ohlcv/{pair}-H1-COMBINED.csv'
            if not os.path.exists(path):
                print(f"Warning: {path} not found")
                continue
            
            df = pd.read_csv(path)
            df['datetime'] = pd.to_datetime(df['datetime'])
            df = df.set_index('datetime')
            df = df[['close']].rename(columns={'close': pair})
            dfs.append(df)
        
        if not dfs:
            return None
        
        # Merge all pairs
        result = dfs[0]
        for df in dfs[1:]:
            result = pd.merge_asof(
                result.sort_index(),
                df.sort_index(),
                left_index=True,
                right_index=True,
                direction='backward'
            )
        
        # Calculate returns for each pair
        for pair in pairs:
            result[f'{pair}_return'] = result[pair].pct_change()
            result[f'{pair}_vol'] = result[f'{pair}_return'].rolling(self.lookback_period).std() * np.sqrt(252 * 24)  # Annualized hourly volatility
        
        result = result.dropna()
        
        print(f"Data loaded: {len(result)} bars")
        print(f"Date range: {result.index.min()} to {result.index.max()}")
        
        return result
    
    def calculate_carry_scores(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate carry scores for each pair"""
        
        df = df.copy()
        
        for pair in self.interest_rates:
            if pair not in df.columns:
                continue
            
            # Carry score = interest rate differential / volatility
            # Higher score means better risk-adjusted carry
            carry = self.interest_rates[pair]
            vol = df[f'{pair}_vol']
            df[f'{pair}_carry_score'] = carry / vol
        
        return df
    
    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Generate trading signals based on carry scores"""
        
        df = self.calculate_carry_scores(df)
        
        # Initialize signals
        for pair in self.interest_rates:
            if f'{pair}_carry_score' in df.columns:
                df[f'{pair}_signal'] = 0
        
        # Simple strategy: go long pairs with positive carry score > 1
        # This is a simplified version - real carry trades consider many factors
        
        for pair in self.interest_rates:
            if f'{pair}_carry_score' not in df.columns:
                continue
            
            # Entry condition: carry score > 1 (good risk-adjusted carry)
            df.loc[df[f'{pair}_carry_score'] > 1.0, f'{pair}_signal'] = 1
            
            # Exit condition: carry score < 0.5
            df.loc[df[f'{pair}_carry_score'] < 0.5, f'{pair}_signal'] = 0
        
        return df
    
    def backtest(self, df: pd.DataFrame, initial_capital: float = 10000) -> dict:
        """Backtest the carry trade strategy"""
        
        df = self.generate_signals(df)
        
        # Track results for each pair
        all_results = {}
        
        for pair in self.interest_rates:
            if f'{pair}_signal' not in df.columns:
                continue
            
            capital = initial_capital
            position = 0
            trades = []
            equity_curve = [capital]
            
            for i in range(1, len(df)):
                current_signal = df[f'{pair}_signal'].iloc[i]
                prev_signal = df[f'{pair}_signal'].iloc[i-1]
                
                # Check for position change
                if current_signal != prev_signal:
                    # Close previous position if exists
                    if prev_signal == 1:
                        # Calculate P&L from price movement
                        price_return = (df[pair].iloc[i] - df[pair].iloc[i-1]) / df[pair].iloc[i-1]
                        pnl = capital * price_return * 0.1  # 10% position size
                        
                        # Add carry (simplified - 1 hour of interest)
                        daily_carry = self.interest_rates[pair] / (252 * 24)  # Hourly carry
                        pnl += capital * daily_carry * 0.1
                        
                        capital += pnl
                        
                        trades.append({
                            'entry_time': df.index[i-1],
                            'exit_time': df.index[i],
                            'pnl': pnl,
                            'pnl_pct': pnl / capital * 100
                        })
                    
                    # Open new position if signal exists
                    if current_signal == 1:
                        pass  # Position tracking handled above
                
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
            
            all_results[pair] = {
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
                'equity_curve': equity_curve,
                'carry_score_avg': df[f'{pair}_carry_score'].mean() if f'{pair}_carry_score' in df.columns else 0
            }
        
        return all_results
    
    def print_results(self, results: dict):
        """Print backtest results"""
        
        print("\n" + "=" * 70)
        print("CARRY TRADE STRATEGY BACKTEST RESULTS")
        print("=" * 70)
        
        for pair, result in results.items():
            print(f"\n📊 {pair}")
            print("-" * 50)
            print(f"  Total Trades:        {result['total_trades']}")
            print(f"  Win Rate:            {result['win_rate']*100:.1f}%")
            print(f"  Net Profit:          ${result['net_profit']:.2f}")
            print(f"  Net Profit %:        {result['net_profit_pct']:.2f}%")
            print(f"  Profit Factor:       {result['profit_factor']:.2f}")
            print(f"  Max Drawdown:        {result['max_drawdown']*100:.2f}%")
            print(f"  Avg Carry Score:     {result['carry_score_avg']:.2f}")
        
        # Overall verdict
        total_profit = sum(r['net_profit'] for r in results.values())
        avg_win_rate = np.mean([r['win_rate'] for r in results.values()])
        
        print(f"\n" + "=" * 70)
        print("OVERALL VERDICT")
        print("=" * 70)
        print(f"  Total Net Profit:    ${total_profit:.2f}")
        print(f"  Average Win Rate:    {avg_win_rate*100:.1f}%")
        
        if total_profit > 0 and avg_win_rate > 0.5:
            print("  ✅ CARRY TRADE STRATEGY IS PROMISING")
        elif total_profit > 0:
            print("  ⚠️  CARRY TRADE IS MARGINALLY PROFITABLE")
        else:
            print("  ❌ CARRY TRADE STRATEGY IS NOT PROFITABLE")
        
        print("=" * 70 + "\n")


def main():
    """Main function"""
    
    print("\n" + "=" * 70)
    print("CARRY TRADE STRATEGY")
    print("Exploiting Interest Rate Differentials")
    print("=" * 70)
    
    # Initialize strategy
    strategy = CarryTradeStrategy(
        lookback_period=20,
        volatility_target=0.10
    )
    
    # Load data
    pairs = ['EURUSD', 'USDJPY', 'GBPJPY']
    df = strategy.load_data(pairs)
    
    if df is None:
        print("Error: Could not load data")
        return
    
    # Backtest
    results = strategy.backtest(df)
    
    # Print results
    strategy.print_results(results)
    
    return results


if __name__ == "__main__":
    main()