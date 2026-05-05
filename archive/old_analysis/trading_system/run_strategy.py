"""
Main Trading Script - Logistic Regression Forex Trading System

This script orchestrates the complete workflow:
1. Load historical data
2. Train logistic regression model
3. Generate trading signals with confidence filtering
4. Run backtest
5. Analyze and report results
"""

import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path
from typing import Dict, List, Tuple
import json
from datetime import datetime
import logging

# Add trading_system to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from models.logistic_model import ForexLogisticModel
from models.signal_generator import SignalGenerator, SignalType
from backtesting.backtest_engine import BacktestEngine, print_backtest_report

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class LogisticTradingSystem:
    """
    Complete trading system using logistic regression
    """
    
    def __init__(self, config: dict = None):
        """Initialize trading system with configuration"""
        
        self.config = config or self._default_config()
        
        # Initialize components
        self.model = ForexLogisticModel(
            C=self.config['model']['C'],
            penalty=self.config['model']['penalty'],
            class_weight=self.config['model']['class_weight'],
            probability_threshold=self.config['model']['probability_threshold']
        )
        
        self.signal_generator = SignalGenerator(
            low_confidence_threshold=self.config['signals']['low_confidence'],
            medium_confidence_threshold=self.config['signals']['medium_confidence'],
            high_confidence_threshold=self.config['signals']['high_confidence'],
            base_stop_loss_pips=self.config['risk']['stop_loss_pips'],
            base_take_profit_pips=self.config['risk']['take_profit_pips']
        )
        
        self.backtest_engine = BacktestEngine(
            initial_balance=self.config['backtest']['initial_balance'],
            risk_per_trade=self.config['backtest']['risk_per_trade'],
            spread_pips=self.config['backtest']['spread_pips'],
            commission_per_lot=self.config['backtest']['commission_per_lot']
        )
        
        # Results storage
        self.results: Dict = {}
    
    def _default_config(self) -> dict:
        """Default configuration"""
        return {
            'model': {
                'C': 0.1,
                'penalty': 'l2',
                'class_weight': 'balanced',
                'probability_threshold': 0.5,
                'optimize_hyperparams': True
            },
            'signals': {
                'low_confidence': 0.52,      # Minimum threshold for any signal
                'medium_confidence': 0.58,    # Medium confidence threshold
                'high_confidence': 0.65       # High confidence threshold
            },
            'risk': {
                'stop_loss_pips': 50.0,
                'take_profit_pips': 75.0
            },
            'backtest': {
                'initial_balance': 10000,
                'risk_per_trade': 0.02,
                'spread_pips': 1.5,
                'commission_per_lot': 7.0,
                'test_size': 0.3
            }
        }
    
    def load_data(self, data_path: str) -> pd.DataFrame:
        """Load OHLCV data from CSV"""
        
        logger.info(f"Loading data from {data_path}")
        
        df = pd.read_csv(data_path)
        df['datetime'] = pd.to_datetime(df['datetime'])
        df = df.sort_values('datetime').reset_index(drop=True)
        
        logger.info(f"Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
        
        return df
    
    def train(self, df: pd.DataFrame) -> Dict:
        """Train the model"""
        
        logger.info("Training model...")
        
        # Prepare data
        test_size = self.config['backtest']['test_size']
        X_train, X_test, y_train, y_test, feature_names = self.model.prepare_data(
            df, target_horizon=1, test_size=test_size
        )
        logger.info(f"X_test shape: {X_test.shape}")
        
        # Train model
        train_metrics = self.model.train(
            X_train, y_train,
            optimize_hyperparams=self.config['model']['optimize_hyperparams']
        )
        
        # Find optimal threshold
        optimal_threshold, best_f1 = self.model.find_optimal_threshold(X_test, y_test)
        
        # Update model threshold - use sensible default
        # Optimal threshold from finding may be too low for trading
        optimal_threshold = max(0.52, min(optimal_threshold, 0.60))
        self.model.probability_threshold = optimal_threshold
        self.signal_generator.low_confidence_threshold = optimal_threshold
        logger.info(f"Using threshold: {optimal_threshold}")
        
        # Evaluate on test set
        test_metrics = self.model.evaluate(X_test, y_test)
        
        # Get feature importance
        feature_importance = self.model.get_feature_importance(top_n=15)
        
        self.results['training'] = {
            'train_metrics': train_metrics,
            'test_metrics': test_metrics,
            'optimal_threshold': optimal_threshold,
            'feature_importance': feature_importance.to_dict('records')
        }
        
        return {
            'X_test': X_test,
            'y_test': y_test,
            'feature_names': feature_names
        }
    
    def generate_signals(
        self, 
        df: pd.DataFrame, 
        test_data: Dict
    ) -> List:
        """Generate trading signals for test period"""
        
        logger.info("Generating trading signals...")
        
        # Get predictions on test data
        probabilities = self.model.predict(test_data['X_test'])
        
        # Get test period data
        test_size = int(len(df) * self.config['backtest']['test_size'])
        test_df = df.iloc[-test_size:].copy()
        test_df = test_df.iloc[-len(probabilities):].copy()
        
        # Get volatility for each point
        volatilities = test_df['close'].pct_change().rolling(20).std().values
        # Fill NaN values with a reasonable default (0.01 = 1% daily volatility)
        volatilities = np.where(np.isnan(volatilities), 0.01, volatilities)
        
        # Generate signals
        logger.info(f"Using low_confidence_threshold: {self.signal_generator.low_confidence_threshold}")
        signals = self.signal_generator.generate_signals_batch(
            probabilities=probabilities,
            timestamps=test_df['datetime'].values,
            symbol="EURUSD",
            prices=test_df['close'].values,
            volatilities=volatilities
        )
        
        # Get statistics
        signal_stats = self.signal_generator.get_statistics()
        self.results['signals'] = signal_stats
        
        logger.info(f"Generated {signal_stats['signals_generated']} signals from "
                    f"{signal_stats['total_predictions']} predictions")
        
        return signals, test_df
    
    def backtest(self, signals: List, test_df: pd.DataFrame) -> Dict:
        """Run backtest"""
        
        logger.info("Running backtest...")
        
        # Prepare price data for backtest
        prices = test_df[['datetime', 'open', 'high', 'low', 'close', 'volume']].copy()
        prices = prices.set_index('datetime')
        
        # Count non-None signals
        non_none_signals = [s for s in signals if s is not None]
        logger.info(f"Non-HOLD signals: {len(non_none_signals)}")
        
        # Run backtest
        result = self.backtest_engine.run_backtest(
            signals=signals,
            prices=prices,
            symbol="EURUSD"
        )
        
        # Store results
        self.results['backtest'] = {
            'total_trades': result.total_trades,
            'win_rate': result.win_rate,
            'net_profit': result.net_profit,
            'profit_factor': result.profit_factor,
            'sharpe_ratio': result.sharpe_ratio,
            'max_drawdown_pct': result.max_drawdown_pct,
            'avg_risk_reward': result.avg_risk_reward
        }
        
        # Print detailed report
        print_backtest_report(result)
        
        return result
    
    def analyze_results(self) -> str:
        """Generate analysis summary"""
        
        train = self.results.get('training', {})
        test = train.get('test_metrics', {})
        signals = self.results.get('signals', {})
        backtest = self.results.get('backtest', {})
        
        analysis = f"""
        
{'='*70}
LOGISTIC REGRESSION TRADING SYSTEM - ANALYSIS SUMMARY
{'='*70}

1. MODEL PERFORMANCE
   - Test Accuracy: {test.get('directional_accuracy', 0)*100:.2f}%
   - Test AUC: {test.get('auc', 0):.4f}
   - Optimal Threshold: {train.get('optimal_threshold', 0):.2f}

2. SIGNAL GENERATION
   - Total Predictions: {signals.get('total_predictions', 0)}
   - Signals Generated: {signals.get('signals_generated', 0)}
   - Signal Rate: {signals.get('signal_rate', 0)*100:.1f}%
   - High Confidence: {signals.get('high_confidence_signals', 0)}

3. BACKTEST PERFORMANCE
   - Total Trades: {backtest.get('total_trades', 0)}
   - Win Rate: {backtest.get('win_rate', 0)*100:.1f}%
   - Net Profit: ${backtest.get('net_profit', 0):.2f}
   - Profit Factor: {backtest.get('profit_factor', 0):.2f}
   - Sharpe Ratio: {backtest.get('sharpe_ratio', 0):.2f}
   - Max Drawdown: {backtest.get('max_drawdown_pct', 0)*100:.2f}%

4. RECOMMENDATIONS
"""
        
        win_rate = backtest.get('win_rate', 0)
        profit_factor = backtest.get('profit_factor', 0)
        sharpe = backtest.get('sharpe_ratio', 0)
        dd = backtest.get('max_drawdown_pct', 0)
        
        if win_rate > 0.55 and profit_factor > 1.5 and sharpe > 1:
            analysis += "   ✅ Strategy shows promise. Consider further optimization.\n"
            analysis += "   ✅ Add ensemble methods and sentiment data for improvement.\n"
        elif win_rate > 0.5 and profit_factor > 1:
            analysis += "   ⚠️ Marginal performance. Focus on confidence filtering.\n"
            analysis += "   ⚠️ Consider adding regime detection and position sizing.\n"
        else:
            analysis += "   ❌ Current approach not profitable.\n"
            analysis += "   ❌ Consider: volatility prediction, alternative data, or different model.\n"
        
        analysis += f"\n{'='*70}\n"
        
        return analysis
    
    def save_results(self, output_path: str):
        """Save results to JSON"""
        
        # Prepare results for JSON (convert numpy types)
        results_json = {}
        for key, value in self.results.items():
            if isinstance(value, dict):
                results_json[key] = {
                    k: float(v) if isinstance(v, (np.floating, np.integer)) else v
                    for k, v in value.items()
                }
            else:
                results_json[key] = value
        
        with open(output_path, 'w') as f:
            json.dump(results_json, f, indent=2, default=str)
        
        logger.info(f"Results saved to {output_path}")
    
    def run(self, data_path: str) -> Dict:
        """Run complete workflow"""
        
        print("\n" + "=" * 70)
        print("LOGISTIC REGRESSION FOREX TRADING SYSTEM")
        print("=" * 70)
        
        # 1. Load data
        df = self.load_data(data_path)
        
        # 2. Train model
        test_data = self.train(df)
        
        # 3. Generate signals
        signals, test_df = self.generate_signals(df, test_data)
        
        # 4. Run backtest
        backtest_result = self.backtest(signals, test_df)
        
        # 5. Analyze results
        analysis = self.analyze_results()
        print(analysis)
        
        # 6. Save results
        self.save_results('trading_system_results.json')
        
        return self.results


def main():
    """Main entry point"""
    
    # Configuration
    config = {
        'model': {
            'C': 0.1,
            'penalty': 'l2',
            'class_weight': 'balanced',
            'probability_threshold': 0.5,
            'optimize_hyperparams': True
        },
        'signals': {
            'low_confidence': 0.52,      # Minimum threshold for any signal
            'medium_confidence': 0.58,    # Medium confidence threshold
            'high_confidence': 0.65       # High confidence threshold
        },
        'risk': {
            'stop_loss_pips': 25.0,  # Reduced from 50 for H1 timeframe
            'take_profit_pips': 37.5  # Reduced from 75 for H1 timeframe
        },
        'backtest': {
            'initial_balance': 10000,
            'risk_per_trade': 0.02,
            'spread_pips': 1.5,
            'commission_per_lot': 7.0,
            'test_size': 0.3
        }
    }
    
    # Data path - use combined data for better training
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    
    if not os.path.exists(data_path):
        print("Error: No data file found. Please run download_historical.py first.")
        return
    
    # Create and run system
    system = LogisticTradingSystem(config)
    results = system.run(data_path)
    
    return results


if __name__ == "__main__":
    main()
