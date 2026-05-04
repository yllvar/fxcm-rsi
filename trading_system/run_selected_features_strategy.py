"""
Trading Strategy using Only Top 10 Features

Based on feature selection analysis, using only the top 10 features
by F-score gives the best CV accuracy (52.31%).

Top 10 features:
1. hour_cos
2. price_sma_50_ratio
3. macd
4. vol_ratio_5_20
5. sma_10_50_cross
6. ema_5
7. sma_5
8. macd_signal
9. ema_10
10. sma_10
"""

import pandas as pd
import numpy as np
import sys
import os
from typing import Dict, List, Tuple
import json
import logging

# Add trading_system to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from models.signal_generator import SignalGenerator
from backtesting.backtest_engine import BacktestEngine, print_backtest_report
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit, cross_val_score
from sklearn.metrics import accuracy_score, roc_auc_score

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class SelectedFeaturesTradingSystem:
    """
    Trading system using only the top 10 most predictive features
    """
    
    def __init__(self, config: dict = None):
        """Initialize trading system"""
        
        self.config = config or self._default_config()
        
        # Top 10 features from feature selection analysis
        self.top_features = [
            'hour_cos', 'price_sma_50_ratio', 'macd', 'vol_ratio_5_20',
            'sma_10_50_cross', 'ema_5', 'sma_5', 'macd_signal', 'ema_10', 'sma_10'
        ]
        
        # Initialize components
        self.model = LogisticRegression(
            C=self.config['model']['C'],
            penalty=self.config['model']['penalty'],
            class_weight=self.config['model']['class_weight'],
            max_iter=1000,
            random_state=42
        )
        
        self.scaler = StandardScaler()
        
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
                'probability_threshold': 0.5
            },
            'signals': {
                'low_confidence': 0.52,
                'medium_confidence': 0.58,
                'high_confidence': 0.65
            },
            'risk': {
                'stop_loss_pips': 25.0,
                'take_profit_pips': 37.5
            },
            'backtest': {
                'initial_balance': 10000,
                'risk_per_trade': 0.02,
                'spread_pips': 1.5,
                'commission_per_lot': 7.0,
                'test_size': 0.3
            }
        }
    
    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Create only the top 10 features"""
        
        df = df.copy()
        
        # Moving averages
        for period in [5, 10, 20, 50]:
            df[f'sma_{period}'] = df['close'].rolling(period).mean()
            df[f'ema_{period}'] = df['close'].ewm(span=period).mean()
            df[f'price_sma_{period}_ratio'] = df['close'] / df[f'sma_{period}']
        
        # MA crossovers
        df['sma_5_20_cross'] = df['sma_5'] / df['sma_20']
        df['sma_10_50_cross'] = df['sma_10'] / df['sma_50']
        
        # Volatility
        df['return_1'] = df['close'].pct_change(1)
        df['volatility_5'] = df['return_1'].rolling(5).std()
        df['volatility_20'] = df['return_1'].rolling(20).std()
        df['vol_ratio_5_20'] = df['volatility_5'] / df['volatility_20']
        
        # MACD
        ema_12 = df['close'].ewm(span=12).mean()
        ema_26 = df['close'].ewm(span=26).mean()
        df['macd'] = (ema_12 - ema_26) / df['close']
        df['macd_signal'] = df['macd'].ewm(span=9).mean()
        
        # Time features
        df['hour'] = df['datetime'].dt.hour
        df['hour_cos'] = np.cos(2 * np.pi * df['hour'] / 24)
        
        return df
    
    def load_data(self, data_path: str) -> pd.DataFrame:
        """Load OHLCV data"""
        
        logger.info(f"Loading data from {data_path}")
        
        df = pd.read_csv(data_path)
        df['datetime'] = pd.to_datetime(df['datetime'])
        df = df.sort_values('datetime').reset_index(drop=True)
        
        logger.info(f"Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
        
        return df
    
    def train(self, df: pd.DataFrame) -> Dict:
        """Train model with selected features"""
        
        logger.info("Training model with selected features...")
        
        # Create features
        df = self.create_features(df)
        
        # Create target
        df['target'] = (df['close'].shift(-1) > df['close']).astype(int)
        
        # Drop NaN
        df = df.dropna()
        
        # Select only top features
        X = df[self.top_features].values
        y = df['target'].values
        
        # Time-based split
        test_size = self.config['backtest']['test_size']
        split_idx = int(len(X) * (1 - test_size))
        
        X_train = X[:split_idx]
        X_test = X[split_idx:]
        y_train = y[:split_idx]
        y_test = y[split_idx:]
        
        print(f"\nSelected Features Data:")
        print(f"  Training samples: {len(X_train)}")
        print(f"  Test samples: {len(X_test)}")
        print(f"  Features: {len(self.top_features)} (selected from 85+)")
        print(f"  Class balance (train): {y_train.mean():.2%} up")
        
        # Scale features
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)
        
        # Cross-validate
        cv = TimeSeriesSplit(n_splits=3)
        cv_scores = cross_val_score(
            self.model, X_train_scaled, y_train,
            cv=cv, scoring='accuracy'
        )
        
        # Train model
        self.model.fit(X_train_scaled, y_train)
        
        # Evaluate
        y_train_pred = self.model.predict(X_train_scaled)
        y_train_proba = self.model.predict_proba(X_train_scaled)[:, 1]
        y_test_pred = self.model.predict(X_test_scaled)
        y_test_proba = self.model.predict_proba(X_test_scaled)[:, 1]
        
        # Store metrics
        train_metrics = {
            'cv_scores_mean': cv_scores.mean(),
            'cv_scores_std': cv_scores.std(),
            'train_accuracy': accuracy_score(y_train, y_train_pred),
            'train_auc': roc_auc_score(y_train, y_train_proba),
        }
        
        test_metrics = {
            'directional_accuracy': accuracy_score(y_test, y_test_pred),
            'auc': roc_auc_score(y_test, y_test_proba)
        }
        
        print(f"\n  Training Results:")
        print(f"    CV Accuracy: {cv_scores.mean():.4f} (+/- {cv_scores.std():.4f})")
        print(f"    Train Accuracy: {train_metrics['train_accuracy']:.4f}")
        print(f"    Train AUC: {train_metrics['train_auc']:.4f}")
        
        print(f"\n  Test Results:")
        print(f"    Directional Accuracy: {test_metrics['directional_accuracy']*100:.2f}%")
        print(f"    AUC: {test_metrics['auc']:.4f}")
        
        self.results['training'] = {
            'train_metrics': train_metrics,
            'test_metrics': test_metrics,
            'features_used': self.top_features
        }
        
        return {
            'X_test': X_test,
            'y_test': y_test,
            'probabilities': y_test_proba,
            'test_df': df.iloc[-len(X_test):].copy()
        }
    
    def generate_signals(self, test_data: Dict) -> List:
        """Generate trading signals"""
        
        logger.info("Generating trading signals...")
        
        probabilities = test_data['probabilities']
        test_df = test_data['test_df']
        
        # Get volatility
        volatilities = test_df['close'].pct_change().rolling(20).std().values
        volatilities = np.where(np.isnan(volatilities), 0.01, volatilities)
        
        # Generate signals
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
        
        # Prepare price data
        prices = test_df[['datetime', 'open', 'high', 'low', 'close', 'volume']].copy()
        prices = prices.set_index('datetime')
        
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
        
        # Print report
        print_backtest_report(result)
        
        return result
    
    def save_results(self, output_path: str):
        """Save results to JSON"""
        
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
        print("SELECTED FEATURES TRADING SYSTEM")
        print("Using Top 10 Features from Feature Selection Analysis")
        print("=" * 70)
        
        # 1. Load data
        df = self.load_data(data_path)
        
        # 2. Train model
        test_data = self.train(df)
        
        # 3. Generate signals
        signals, test_df = self.generate_signals(test_data)
        
        # 4. Run backtest
        backtest_result = self.backtest(signals, test_df)
        
        # 5. Save results
        self.save_results('selected_features_results.json')
        
        # 6. Print summary
        print(f"\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        test_acc = self.results['training']['test_metrics']['directional_accuracy']
        win_rate = self.results['backtest']['win_rate']
        net_profit = self.results['backtest']['net_profit']
        
        print(f"  Directional Accuracy: {test_acc*100:.2f}%")
        print(f"  Win Rate: {win_rate*100:.1f}%")
        print(f"  Net Profit: ${net_profit:.2f}")
        print(f"  Features Used: {len(self.top_features)}")
        
        if test_acc >= 0.53:
            print(f"\n  ✅ SUCCESS: Achieved 53%+ directional accuracy!")
        else:
            print(f"\n  ⚠️  MARGINAL: {test_acc*100:.2f}% accuracy (target: 53%+)")
        
        return self.results


def main():
    """Main entry point"""
    
    config = {
        'model': {
            'C': 0.1,
            'penalty': 'l2',
            'class_weight': 'balanced',
            'probability_threshold': 0.5
        },
        'signals': {
            'low_confidence': 0.52,
            'medium_confidence': 0.58,
            'high_confidence': 0.65
        },
        'risk': {
            'stop_loss_pips': 25.0,
            'take_profit_pips': 37.5
        },
        'backtest': {
            'initial_balance': 10000,
            'risk_per_trade': 0.02,
            'spread_pips': 1.5,
            'commission_per_lot': 7.0,
            'test_size': 0.3
        }
    }
    
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    
    if not os.path.exists(data_path):
        print("Error: No data file found.")
        return
    
    # Create and run system
    system = SelectedFeaturesTradingSystem(config)
    results = system.run(data_path)
    
    return results


if __name__ == "__main__":
    main()