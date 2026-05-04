"""
Debug script to understand backtest signal distribution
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

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def debug_signals():
    """Debug signal generation"""
    
    print("\n" + "=" * 70)
    print("DEBUGGING SIGNAL GENERATION")
    print("=" * 70)
    
    # Load data
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    df = pd.read_csv(data_path)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.sort_values('datetime').reset_index(drop=True)
    
    print(f"Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
    
    # Initialize model
    model = ForexLogisticModel(C=0.1, penalty='l2', class_weight='balanced', probability_threshold=0.5)
    
    # Prepare data
    test_size = 0.3
    X_train, X_test, y_train, y_test, feature_names = model.prepare_data(df, target_horizon=1, test_size=test_size)
    
    print(f"Training samples: {len(X_train)}, Test samples: {len(X_test)}")
    
    # Train model
    train_metrics = model.train(X_train, y_train, optimize_hyperparams=True)
    
    # Get optimal threshold
    optimal_threshold, best_f1 = model.find_optimal_threshold(X_test, y_test)
    optimal_threshold = max(0.52, min(optimal_threshold, 0.60))
    model.probability_threshold = optimal_threshold
    
    print(f"Model trained. Optimal threshold: {optimal_threshold:.3f}")
    
    # Get predictions
    probabilities = model.predict(X_test)
    
    # Get test period data
    test_df = df.iloc[-len(X_test):].copy()
    
    # Initialize signal generator
    signal_generator = SignalGenerator(
        low_confidence_threshold=0.52,
        medium_confidence_threshold=0.58,
        high_confidence_threshold=0.65,
        base_stop_loss_pips=50.0,
        base_take_profit_pips=75.0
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
    
    # Analyze probability distribution
    print(f"\nProbability Distribution:")
    print(f"  Mean: {np.mean(probabilities):.3f}")
    print(f"  Std: {np.std(probabilities):.3f}")
    print(f"  Min: {np.min(probabilities):.3f}")
    print(f"  Max: {np.max(probabilities):.3f}")
    
    # Count signals by direction
    buy_signals = [s for s in signals if s is not None and s.signal_type.value > 0]
    sell_signals = [s for s in signals if s is not None and s.signal_type.value < 0]
    
    print(f"\nSignal Direction:")
    print(f"  Buy signals: {len(buy_signals)}")
    print(f"  Sell signals: {len(sell_signals)}")
    
    # Check signal timing - are signals consecutive?
    signal_indices = [i for i, s in enumerate(signals) if s is not None]
    if len(signal_indices) > 1:
        gaps = np.diff(signal_indices)
        print(f"\nSignal Timing:")
        print(f"  Avg gap between signals: {np.mean(gaps):.1f} bars")
        print(f"  Min gap: {np.min(gaps)} bars")
        print(f"  Max gap: {np.max(gaps)} bars")
        
        # Count consecutive signals (gap=1)
        consecutive = sum(1 for g in gaps if g == 1)
        print(f"  Consecutive signals: {consecutive} ({consecutive/len(gaps)*100:.1f}%)")
    
    # Test backtest engine with single position logic
    print(f"\n" + "-" * 70)
    print("TESTING SINGLE POSITION BACKTEST LOGIC")
    print("-" * 70)
    
    # Simulate backtest logic
    current_position = None
    trades_closed = 0
    trades_opened = 0
    missed_signals = 0
    
    for i, signal in enumerate(signals):
        if signal is None:
            continue
            
        if current_position is None:
            # Open position
            current_position = signal
            trades_opened += 1
        else:
            # Already have a position, skip this signal
            missed_signals += 1
            
        # Check if we should close position (simplified)
        # In real backtest, this checks SL/TP
        if current_position is not None and i > 0:
            # Simplified: close position after 10 bars
            if i % 10 == 0:
                current_position = None
                trades_closed += 1
    
    print(f"Trades opened: {trades_opened}")
    print(f"Trades closed: {trades_closed}")
    print(f"Missed signals: {missed_signals}")
    print(f"Final position open: {current_position is not None}")
    
    print(f"\n" + "=" * 70)
    print("CONCLUSION:")
    print("=" * 70)
    print(f"With single position logic:")
    print(f"  - We can only have 1 open position at a time")
    print(f"  - {missed_signals} signals were skipped because position was open")
    print(f"  - This explains why backtest shows only 1 trade!")
    print(f"\nFix needed: Allow multiple concurrent positions (up to max_concurrent_trades)")
    print("=" * 70)

if __name__ == "__main__":
    debug_signals()