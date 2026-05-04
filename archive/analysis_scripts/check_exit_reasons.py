"""
Check exit reasons in backtest results
"""

import json
import pandas as pd

def check_exit_reasons():
    """Check exit reasons from backtest"""
    
    # Load results
    with open('trading_system_results.json', 'r') as f:
        results = json.load(f)
    
    print("\n" + "=" * 70)
    print("BACKTEST RESULTS ANALYSIS")
    print("=" * 70)
    
    backtest = results.get('backtest', {})
    print(f"Total Trades: {backtest.get('total_trades', 0)}")
    print(f"Win Rate: {backtest.get('win_rate', 0)*100:.1f}%")
    print(f"Net Profit: ${backtest.get('net_profit', 0):.2f}")
    
    # The results don't include individual trades, so let's run a quick backtest
    # and analyze the trades
    
    print(f"\n" + "-" * 70)
    print("RUNNING QUICK BACKTEST FOR ANALYSIS")
    print("-" * 70)
    
    # Run backtest on first 500 bars only for speed
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trading_system'))
    
    from models.logistic_model import ForexLogisticModel
    from models.signal_generator import SignalGenerator
    from backtesting.backtest_engine import BacktestEngine
    import numpy as np
    
    # Load data
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    df = pd.read_csv(data_path)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.sort_values('datetime').reset_index(drop=True)
    
    # Get test data (last 30%)
    test_size = int(len(df) * 0.3)
    test_df = df.iloc[-test_size:].copy()
    
    # Initialize model
    model = ForexLogisticModel(C=0.1, penalty='l2', class_weight='balanced', probability_threshold=0.5)
    
    # Prepare data
    X_train, X_test, y_train, y_test, feature_names = model.prepare_data(df, target_horizon=1, test_size=0.3)
    
    # Train model
    train_metrics = model.train(X_train, y_train, optimize_hyperparams=True)
    
    # Get optimal threshold
    optimal_threshold, best_f1 = model.find_optimal_threshold(X_test, y_test)
    optimal_threshold = max(0.52, min(optimal_threshold, 0.60))
    model.probability_threshold = optimal_threshold
    
    # Get predictions
    probabilities = model.predict(X_test)
    
    # Get test period data
    test_df = test_df.iloc[-len(probabilities):].copy()
    
    # Initialize signal generator
    signal_generator = SignalGenerator(
        low_confidence_threshold=0.52,
        medium_confidence_threshold=0.58,
        high_confidence_threshold=0.65,
        base_stop_loss_pips=25.0,
        base_take_profit_pips=37.5
    )
    
    # Generate signals
    volatilities = test_df['close'].pct_change().rolling(20).std().values
    volatilities = np.where(np.isnan(volatilities), 0.01, volatilities)
    signals = signal_generator.generate_signals_batch(
        probabilities=probabilities,
        timestamps=test_df['datetime'].values,
        symbol="EURUSD",
        prices=test_df['close'].values,
        volatilities=volatilities
    )
    
    # Prepare price data for backtest
    prices = test_df[['datetime', 'open', 'high', 'low', 'close', 'volume']].copy()
    prices = prices.set_index('datetime')
    
    # Run backtest on first 500 bars only
    engine = BacktestEngine(
        initial_balance=10000,
        risk_per_trade=0.02,
        spread_pips=1.5,
        commission_per_lot=7.0,
        max_concurrent_trades=10
    )
    
    result = engine.run_backtest(
        signals=signals[:500],
        prices=prices.iloc[:500],
        symbol="EURUSD"
    )
    
    print(f"\nBacktest Results (first 500 bars):")
    print(f"  Total trades: {result.total_trades}")
    print(f"  Winning trades: {result.winning_trades}")
    print(f"  Losing trades: {result.losing_trades}")
    print(f"  Win rate: {result.win_rate*100:.1f}%")
    print(f"  Net profit: ${result.net_profit:.2f}")
    
    # Analyze exit reasons
    exit_reasons = {}
    for trade in result.trades:
        reason = trade.exit_reason
        exit_reasons[reason] = exit_reasons.get(reason, 0) + 1
    
    print(f"\nExit Reasons:")
    for reason, count in exit_reasons.items():
        print(f"  {reason}: {count} ({count/result.total_trades*100:.1f}%)")
    
    # Analyze by direction
    long_trades = [t for t in result.trades if t.direction > 0]
    short_trades = [t for t in result.trades if t.direction < 0]
    
    print(f"\nTrades by Direction:")
    print(f"  Long trades: {len(long_trades)}")
    print(f"  Short trades: {len(short_trades)}")
    
    if long_trades:
        long_wins = sum(1 for t in long_trades if t.is_winner)
        print(f"  Long win rate: {long_wins/len(long_trades)*100:.1f}%")
    
    if short_trades:
        short_wins = sum(1 for t in short_trades if t.is_winner)
        print(f"  Short win rate: {short_wins/len(short_trades)*100:.1f}%")
    
    # Show first 10 trades
    print(f"\nFirst 10 Trades:")
    for i, trade in enumerate(result.trades[:10]):
        direction = "LONG" if trade.direction > 0 else "SHORT"
        winner = "WIN" if trade.is_winner else "LOSS"
        print(f"  Trade {i+1}: {direction} {winner}")
        print(f"    Entry: {trade.entry_price:.5f} at {trade.entry_time}")
        print(f"    Exit: {trade.exit_price:.5f} at {trade.exit_time}")
        print(f"    Exit reason: {trade.exit_reason}")
        print(f"    P&L: ${trade.pnl_dollars:.2f} ({trade.pnl_pips:.1f} pips)")
        print(f"    SL: {trade.stop_loss:.5f}, TP: {trade.take_profit:.5f}")
        print(f"    Highest: {trade.highest_price:.5f}, Lowest: {trade.lowest_price:.5f}")
        print()

if __name__ == "__main__":
    check_exit_reasons()