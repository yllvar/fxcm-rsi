"""
Detailed debugging of backtest engine
"""

import pandas as pd
import numpy as np
import sys
import os
from datetime import datetime
import logging

# Add trading_system to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trading_system'))

from models.logistic_model import ForexLogisticModel
from models.signal_generator import SignalGenerator
from backtesting.backtest_engine import BacktestEngine, Trade

# Configure logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def debug_backtest_detailed():
    """Debug backtest in detail"""
    
    print("\n" + "=" * 70)
    print("DETAILED BACKTEST DEBUGGING")
    print("=" * 70)
    
    # Load data
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    df = pd.read_csv(data_path)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.sort_values('datetime').reset_index(drop=True)
    
    print(f"Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
    
    # Get test data (last 30%)
    test_size = int(len(df) * 0.3)
    test_df = df.iloc[-test_size:].copy()
    
    print(f"Test data: {len(test_df)} bars from {test_df['datetime'].min()} to {test_df['datetime'].max()}")
    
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
    
    # Initialize signal generator
    signal_generator = SignalGenerator(
        low_confidence_threshold=0.52,
        medium_confidence_threshold=0.58,
        high_confidence_threshold=0.65,
        base_stop_loss_pips=25.0,  # Updated
        base_take_profit_pips=37.5  # Updated
    )
    
    # Generate signals
    volatilities = test_df['close'].pct_change().rolling(20).std().values
    signals = signal_generator.generate_signals_batch(
        probabilities=probabilities,
        timestamps=test_df['datetime'].values,
        symbol="EURUSD",
        prices=test_df['close'].values,
        volatilities=volatilities
    )
    
    # Get statistics
    stats = signal_generator.get_statistics()
    
    print(f"\nSignal Statistics:")
    print(f"  Total predictions: {stats['total_predictions']}")
    print(f"  Signals generated: {stats['signals_generated']}")
    print(f"  Signal rate: {stats['signal_rate']*100:.1f}%")
    print(f"  Low confidence: {stats['low_confidence_signals']}")
    print(f"  Medium confidence: {stats['medium_confidence_signals']}")
    print(f"  High confidence: {stats['high_confidence_signals']}")
    
    # Prepare price data for backtest
    prices = test_df[['datetime', 'open', 'high', 'low', 'close', 'volume']].copy()
    prices = prices.set_index('datetime')
    
    print(f"\nPrice data shape: {prices.shape}")
    print(f"Price index range: {prices.index.min()} to {prices.index.max()}")
    
    # Manually simulate backtest with detailed logging
    print(f"\n" + "-" * 70)
    print("MANUAL BACKTEST SIMULATION (first 50 bars)")
    print("-" * 70)
    
    current_positions = []
    trades = []
    max_concurrent = 10
    
    for idx in range(min(50, len(prices) - 1)):
        current_bar = prices.iloc[idx]
        next_bar = prices.iloc[idx + 1]
        timestamp = prices.index[idx]
        next_timestamp = prices.index[idx + 1]
        
        # Check if we have a signal for this timestamp
        signal = signals[idx] if idx < len(signals) else None
        
        # Check exit conditions for all open positions
        positions_to_close = []
        for pos in current_positions:
            # Simplified exit check
            high = current_bar['high']
            low = current_bar['low']
            direction = pos.direction
            
            exit_price = None
            exit_reason = None
            
            if direction > 0:  # Long
                if low <= pos.stop_loss:
                    exit_price = pos.stop_loss
                    exit_reason = "SL"
                elif high >= pos.take_profit:
                    exit_price = pos.take_profit
                    exit_reason = "TP"
            else:  # Short
                if high >= pos.stop_loss:
                    exit_price = pos.stop_loss
                    exit_reason = "SL"
                elif low <= pos.take_profit:
                    exit_price = pos.take_profit
                    exit_reason = "TP"
            
            if exit_price:
                print(f"  Bar {idx}: Position closed! Exit={exit_reason}, Price={exit_price:.5f}")
                positions_to_close.append(pos)
        
        # Remove closed positions
        for pos in positions_to_close:
            current_positions.remove(pos)
        
        # Open new position if we have a signal and room
        if len(current_positions) < max_concurrent and signal is not None and signal.signal_type.value != 0:
            # Open position
            print(f"  Bar {idx}: Opening {signal.signal_type.name} position")
            print(f"    Signal probability: {signal.probability:.3f}")
            print(f"    Stop loss: {signal.stop_loss_pips:.1f} pips")
            print(f"    Take profit: {signal.take_profit_pips:.1f} pips")
            
            # Create position
            entry_price = next_bar['open']  # Use next bar open
            pip_mult = 10000  # For EUR/USD
            sl_distance = signal.stop_loss_pips / pip_mult
            tp_distance = signal.take_profit_pips / pip_mult
            
            if signal.signal_type.value > 0:  # Long
                stop_loss = entry_price - sl_distance
                take_profit = entry_price + tp_distance
            else:  # Short
                stop_loss = entry_price + sl_distance
                take_profit = entry_price - tp_distance
            
            new_pos = Trade(
                entry_time=timestamp,
                exit_time=timestamp,
                symbol="EURUSD",
                direction=signal.signal_type.value,
                entry_price=entry_price,
                exit_price=0,
                stop_loss=stop_loss,
                take_profit=take_profit,
                size=0.1,
                confidence=signal.confidence
            )
            current_positions.append(new_pos)
            
            print(f"    Entry price: {entry_price:.5f}")
            print(f"    Stop loss: {stop_loss:.5f} ({(entry_price - stop_loss) * 10000:.1f} pips)")
            print(f"    Take profit: {take_profit:.5f} ({(take_profit - entry_price) * 10000:.1f} pips)")
        
        # Print status every 10 bars
        if idx % 10 == 0:
            print(f"\nBar {idx}: {len(current_positions)} open positions, {len(trades)} closed trades")
    
    print(f"\nFinal: {len(current_positions)} positions still open")
    print(f"Total trades closed: {len(trades)}")
    
    # Now run the actual backtest engine
    print(f"\n" + "-" * 70)
    print("ACTUAL BACKTEST ENGINE TEST")
    print("-" * 70)
    
    # Create a simple backtest engine
    engine = BacktestEngine(
        initial_balance=10000,
        risk_per_trade=0.02,
        spread_pips=1.5,
        commission_per_lot=7.0,
        max_concurrent_trades=10
    )
    
    # Run backtest on first 100 bars only
    result = engine.run_backtest(
        signals=signals[:100],
        prices=prices.iloc[:100],
        symbol="EURUSD"
    )
    
    print(f"Backtest Results (first 100 bars):")
    print(f"  Total trades: {result.total_trades}")
    print(f"  Winning trades: {result.winning_trades}")
    print(f"  Losing trades: {result.losing_trades}")
    print(f"  Win rate: {result.win_rate*100:.1f}%")
    print(f"  Net profit: ${result.net_profit:.2f}")
    print(f"  Avg trade duration: {result.avg_trade_duration_hours:.1f} hours")
    
    if result.trades:
        print(f"\nFirst 5 trades:")
        for i, trade in enumerate(result.trades[:5]):
            print(f"  Trade {i+1}:")
            print(f"    Direction: {'LONG' if trade.direction > 0 else 'SHORT'}")
            print(f"    Entry: {trade.entry_price:.5f} at {trade.entry_time}")
            print(f"    Exit: {trade.exit_price:.5f} at {trade.exit_time}")
            print(f"    Exit reason: {trade.exit_reason}")
            print(f"    P&L: ${trade.pnl_dollars:.2f} ({trade.pnl_pips:.1f} pips)")
            print(f"    Duration: {(trade.exit_time - trade.entry_time).total_seconds() / 3600:.1f} hours")

if __name__ == "__main__":
    debug_backtest_detailed()