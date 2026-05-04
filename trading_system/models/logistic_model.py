"""
Logistic Regression Model for Forex Direction Prediction

This module implements a logistic regression classifier to predict
the direction (up/down) of the next price movement.

Key features:
- Probability-based predictions for confidence filtering
- Feature importance analysis
- Cross-validation for robust evaluation
"""

import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression, LogisticRegressionCV
from sklearn.preprocessing import StandardScaler, RobustScaler
from sklearn.model_selection import TimeSeriesSplit, cross_val_score
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, 
    f1_score, roc_auc_score, confusion_matrix, classification_report
)
from sklearn.pipeline import Pipeline
from typing import Dict, List, Tuple, Optional
import pickle
import json
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')


class ForexLogisticModel:
    """
    Logistic Regression model for forex direction prediction
    """
    
    def __init__(
        self,
        C: float = 1.0,
        penalty: str = 'l2',
        class_weight: str = 'balanced',
        probability_threshold: float = 0.5,
        n_splits: int = 5
    ):
        """
        Initialize the model
        
        Args:
            C: Regularization strength (smaller = stronger regularization)
            penalty: Regularization type ('l1', 'l2', 'elasticnet')
            class_weight: Handle class imbalance ('balanced' or None)
            probability_threshold: Minimum probability for signal generation
            n_splits: Number of cross-validation splits
        """
        self.C = C
        self.penalty = penalty
        self.class_weight = class_weight
        self.probability_threshold = probability_threshold
        self.n_splits = n_splits
        
        # Initialize model
        self.model = LogisticRegression(
            C=C,
            penalty=penalty,
            class_weight=class_weight,
            solver='saga' if penalty in ['l1', 'elasticnet'] else 'lbfgs',
            max_iter=1000,
            random_state=42,
            n_jobs=-1
        )
        
        # Scaler
        self.scaler = RobustScaler()
        
        # Feature names
        self.feature_names: List[str] = []
        
        # Training history
        self.training_metrics: Dict = {}
        
        # Model is not trained yet
        self.is_trained = False
    
    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create comprehensive feature set for logistic regression
        """
        
        df = df.copy()
        
        # === PRICE RETURNS ===
        df['return_1'] = df['close'].pct_change(1)
        df['return_2'] = df['close'].pct_change(2)
        df['return_3'] = df['close'].pct_change(3)
        df['return_5'] = df['close'].pct_change(5)
        df['return_10'] = df['close'].pct_change(10)
        df['return_20'] = df['close'].pct_change(20)
        
        # Log returns
        df['log_return_1'] = np.log(df['close'] / df['close'].shift(1))
        df['log_return_5'] = np.log(df['close'] / df['close'].shift(5))
        
        # === MOVING AVERAGES ===
        for period in [5, 10, 20, 50]:
            df[f'sma_{period}'] = df['close'].rolling(period).mean()
            df[f'ema_{period}'] = df['close'].ewm(span=period).mean()
            df[f'price_sma_{period}_ratio'] = df['close'] / df[f'sma_{period}']
            df[f'price_ema_{period}_ratio'] = df['close'] / df[f'ema_{period}']
        
        # MA crossovers
        df['sma_5_20_cross'] = df['sma_5'] / df['sma_20']
        df['sma_10_50_cross'] = df['sma_10'] / df['sma_50']
        df['ema_5_20_cross'] = df['ema_5'] / df['ema_20']
        
        # MA slope (trend strength)
        df['sma_20_slope'] = (df['sma_20'] - df['sma_20'].shift(5)) / df['sma_20'].shift(5)
        df['sma_50_slope'] = (df['sma_50'] - df['sma_50'].shift(5)) / df['sma_50'].shift(5)
        
        # === VOLATILITY ===
        df['volatility_5'] = df['return_1'].rolling(5).std()
        df['volatility_10'] = df['return_1'].rolling(10).std()
        df['volatility_20'] = df['return_1'].rolling(20).std()
        df['vol_ratio_5_20'] = df['volatility_5'] / df['volatility_20']
        df['vol_ratio_10_20'] = df['volatility_10'] / df['volatility_20']
        
        # ATR-like volatility
        df['high_low_range'] = (df['high'] - df['low']) / df['close']
        df['range_ma_ratio'] = df['high_low_range'] / df['high_low_range'].rolling(20).mean()
        
        # === MOMENTUM INDICATORS ===
        # RSI
        df['rsi_7'] = self._calculate_rsi(df['close'], 7)
        df['rsi_14'] = self._calculate_rsi(df['close'], 14)
        df['rsi_21'] = self._calculate_rsi(df['close'], 21)
        df['rsi_7_zscore'] = (df['rsi_7'] - df['rsi_7'].rolling(20).mean()) / df['rsi_7'].rolling(20).std()
        
        # MACD
        ema_12 = df['close'].ewm(span=12).mean()
        ema_26 = df['close'].ewm(span=26).mean()
        df['macd'] = (ema_12 - ema_26) / df['close']
        df['macd_signal'] = df['macd'].ewm(span=9).mean()
        df['macd_histogram'] = df['macd'] - df['macd_signal']
        df['macd_histogram_change'] = df['macd_histogram'].diff()
        
        # Stochastic
        df['stoch_k'] = self._calculate_stochastic(df, 14)
        df['stoch_d'] = df['stoch_k'].rolling(3).mean()
        df['stoch_cross'] = df['stoch_k'] - df['stoch_d']
        
        # Rate of change
        df['roc_5'] = df['close'].pct_change(5)
        df['roc_10'] = df['close'].pct_change(10)
        df['roc_20'] = df['close'].pct_change(20)
        
        # === VOLUME INDICATORS ===
        df['volume_sma_10'] = df['volume'].rolling(10).mean()
        df['volume_sma_20'] = df['volume'].rolling(20).mean()
        df['volume_ratio_10'] = df['volume'] / df['volume_sma_10']
        df['volume_ratio_20'] = df['volume'] / df['volume_sma_20']
        df['volume_trend'] = df['volume_sma_10'] / df['volume_sma_20']
        
        # === PATTERN FEATURES ===
        # Candle patterns
        df['body_size'] = abs(df['close'] - df['open']) / df['close']
        df['upper_shadow'] = (df['high'] - df[['close', 'open']].max(axis=1)) / df['close']
        df['lower_shadow'] = (df[['close', 'open']].min(axis=1) - df['low']) / df['close']
        df['is_bullish'] = (df['close'] > df['open']).astype(int)
        
        # Consecutive patterns
        df['consecutive_bullish'] = self._count_consecutive(df['is_bullish'], 1)
        df['consecutive_bearish'] = self._count_consecutive(1 - df['is_bullish'], 0)
        
        # === MARKET REGIME FEATURES ===
        # Trend detection
        df['above_sma_20'] = (df['close'] > df['sma_20']).astype(int)
        df['above_sma_50'] = (df['close'] > df['sma_50']).astype(int)
        df['trend_strength'] = df['above_sma_20'] + df['above_sma_50']
        
        # Support/Resistance proximity
        df['high_20'] = df['high'].rolling(20).max()
        df['low_20'] = df['low'].rolling(20).min()
        df['sr_position'] = (df['close'] - df['low_20']) / (df['high_20'] - df['low_20'])
        
        # === LAG FEATURES ===
        for lag in [1, 2, 3, 5]:
            df[f'return_lag_{lag}'] = df['return_1'].shift(lag)
            df[f'rsi_lag_{lag}'] = df['rsi_14'].shift(lag)
            df[f'volume_ratio_lag_{lag}'] = df['volume_ratio_10'].shift(lag)
        
        # === INTERACTION FEATURES ===
        df['rsi_vol_interaction'] = df['rsi_14'] * df['volatility_20']
        df['trend_vol_interaction'] = df['trend_strength'] * df['volatility_20']
        df['macd_rsi_interaction'] = df['macd'] * df['rsi_14']
        
        return df
    
    def _calculate_rsi(self, series: pd.Series, period: int) -> pd.Series:
        """Calculate RSI"""
        delta = series.diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))
    
    def _calculate_stochastic(self, df: pd.DataFrame, period: int) -> pd.Series:
        """Calculate Stochastic %K"""
        lowest_low = df['low'].rolling(period).min()
        highest_high = df['high'].rolling(period).max()
        return 100 * (df['close'] - lowest_low) / (highest_high - lowest_low)
    
    def _count_consecutive(self, series: pd.Series, value: int) -> pd.Series:
        """Count consecutive occurrences of a value"""
        result = []
        count = 0
        for val in series:
            if val == value:
                count += 1
            else:
                count = 0
            result.append(count)
        return pd.Series(result, index=series.index)
    
    def prepare_data(
        self, 
        df: pd.DataFrame, 
        target_horizon: int = 1,
        test_size: float = 0.2
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, List[str]]:
        """
        Prepare data for training
        
        Args:
            df: DataFrame with OHLCV data
            target_horizon: Number of periods ahead to predict
            test_size: Proportion of data for testing
            
        Returns:
            X_train, X_test, y_train, y_test, feature_names
        """
        
        # Create features
        df = self.create_features(df)
        
        # Create target (next period direction)
        df['target'] = (df['close'].shift(-target_horizon) > df['close']).astype(int)
        
        # Drop NaN rows
        df = df.dropna()
        
        # Select feature columns (exclude target and raw OHLCV)
        exclude_cols = ['target', 'open', 'high', 'low', 'close', 'volume', 
                       'datetime', 'date', 'time']
        feature_cols = [col for col in df.columns if col not in exclude_cols]
        
        X = df[feature_cols].values
        y = df['target'].values
        
        # Time-based split (no shuffle for time series)
        split_idx = int(len(X) * (1 - test_size))
        
        X_train = X[:split_idx]
        X_test = X[split_idx:]
        y_train = y[:split_idx]
        y_test = y[split_idx:]
        
        self.feature_names = feature_cols
        
        print(f"Data prepared:")
        print(f"  Training samples: {len(X_train)}")
        print(f"  Test samples: {len(X_test)}")
        print(f"  Features: {len(feature_cols)}")
        print(f"  Class balance (train): {y_train.mean():.2%} up")
        print(f"  Class balance (test): {y_test.mean():.2%} up")
        
        return X_train, X_test, y_train, y_test, feature_cols
    
    def train(
        self, 
        X_train: np.ndarray, 
        y_train: np.ndarray,
        optimize_hyperparams: bool = True
    ) -> Dict:
        """
        Train the logistic regression model
        """
        
        print("\nTraining Logistic Regression Model...")
        print("-" * 50)
        
        # Scale features
        X_train_scaled = self.scaler.fit_transform(X_train)
        
        if optimize_hyperparams:
            # Use cross-validated logistic regression to find best C
            print("  Optimizing regularization parameter (C)...")
            model_cv = LogisticRegressionCV(
                Cs=[0.001, 0.01, 0.1, 1.0, 10.0],
                penalty=self.penalty,
                class_weight=self.class_weight,
                cv=TimeSeriesSplit(n_splits=3),
                scoring='roc_auc',
                max_iter=1000,
                random_state=42,
                n_jobs=-1
            )
            model_cv.fit(X_train_scaled, y_train)
            self.model = model_cv
            best_C = model_cv.C_[0]
            print(f"  Best C: {best_C}")
        else:
            self.model.fit(X_train_scaled, y_train)
        
        # Cross-validation scores
        cv = TimeSeriesSplit(n_splits=self.n_splits)
        cv_scores = cross_val_score(
            self.model, X_train_scaled, y_train, 
            cv=cv, scoring='accuracy'
        )
        
        # Training predictions
        y_train_pred = self.model.predict(X_train_scaled)
        y_train_proba = self.model.predict_proba(X_train_scaled)[:, 1]
        
        # Store training metrics
        self.training_metrics = {
            'cv_scores_mean': cv_scores.mean(),
            'cv_scores_std': cv_scores.std(),
            'train_accuracy': accuracy_score(y_train, y_train_pred),
            'train_auc': roc_auc_score(y_train, y_train_proba),
        }
        
        print(f"\n  Training Results:")
        print(f"    CV Accuracy: {cv_scores.mean():.4f} (+/- {cv_scores.std():.4f})")
        print(f"    Train Accuracy: {self.training_metrics['train_accuracy']:.4f}")
        print(f"    Train AUC: {self.training_metrics['train_auc']:.4f}")
        
        self.is_trained = True
        
        return self.training_metrics
    
    def predict(self, X: np.ndarray, return_proba: bool = True) -> np.ndarray:
        """
        Make predictions
        
        Args:
            X: Feature array
            return_proba: If True, return probability; else return class
            
        Returns:
            Predictions (probabilities or classes)
        """
        
        if not self.is_trained:
            raise ValueError("Model not trained. Call train() first.")
        
        X_scaled = self.scaler.transform(X)
        
        if return_proba:
            return self.model.predict_proba(X_scaled)[:, 1]
        else:
            return self.model.predict(X_scaled)
    
    def evaluate(
        self, 
        X_test: np.ndarray, 
        y_test: np.ndarray,
        probability_threshold: float = None
    ) -> Dict:
        """
        Evaluate model performance
        """
        
        if probability_threshold is None:
            probability_threshold = self.probability_threshold
        
        # Get probabilities
        y_proba = self.predict(X_test, return_proba=True)
        
        # Apply threshold to get predictions
        y_pred = (y_proba >= probability_threshold).astype(int)
        
        # Calculate metrics
        metrics = {
            'accuracy': accuracy_score(y_test, y_pred),
            'precision': precision_score(y_test, y_pred, zero_division=0),
            'recall': recall_score(y_test, y_pred, zero_division=0),
            'f1': f1_score(y_test, y_pred, zero_division=0),
            'auc': roc_auc_score(y_test, y_proba),
            'confusion_matrix': confusion_matrix(y_test, y_pred).tolist()
        }
        
        # Directional accuracy
        true_direction = y_test
        pred_direction = y_pred
        metrics['directional_accuracy'] = np.mean(true_direction == pred_direction)
        
        # Confidence statistics
        metrics['avg_confidence_up'] = y_proba[y_pred == 1].mean() if (y_pred == 1).any() else 0
        metrics['avg_confidence_down'] = y_proba[y_pred == 0].mean() if (y_pred == 0).any() else 0
        
        # Signal statistics
        high_conf_mask = (y_proba > 0.6) | (y_proba < 0.4)
        if high_conf_mask.any():
            metrics['high_confidence_accuracy'] = accuracy_score(
                y_test[high_conf_mask], 
                y_pred[high_conf_mask]
            )
            metrics['high_confidence_pct'] = high_conf_mask.mean()
        
        print(f"\n  Test Results (threshold={probability_threshold}):")
        print(f"    Directional Accuracy: {metrics['directional_accuracy']*100:.2f}%")
        print(f"    AUC: {metrics['auc']:.4f}")
        print(f"    Precision: {metrics['precision']:.4f}")
        print(f"    Recall: {metrics['recall']:.4f}")
        print(f"    F1 Score: {metrics['f1']:.4f}")
        
        if 'high_confidence_accuracy' in metrics:
            print(f"    High Confidence Accuracy: {metrics['high_confidence_accuracy']*100:.2f}%")
            print(f"    High Confidence Signals: {metrics['high_confidence_pct']*100:.1f}%")
        
        return metrics
    
    def get_feature_importance(self, top_n: int = 20) -> pd.DataFrame:
        """
        Get feature importance (coefficients)
        """
        
        if not self.is_trained:
            raise ValueError("Model not trained. Call train() first.")
        
        # Get coefficients
        coefficients = self.model.coef_[0]
        
        # Create DataFrame
        importance_df = pd.DataFrame({
            'feature': self.feature_names,
            'coefficient': coefficients,
            'abs_coefficient': np.abs(coefficients),
            'direction': np.where(coefficients > 0, 'up', 'down')
        })
        
        # Sort by absolute coefficient value
        importance_df = importance_df.sort_values('abs_coefficient', ascending=False)
        
        # Get top features
        top_features = importance_df.head(top_n)
        
        return top_features
    
    def find_optimal_threshold(
        self, 
        X_test: np.ndarray, 
        y_test: np.ndarray,
        metric: str = 'f1'
    ) -> Tuple[float, float]:
        """
        Find optimal probability threshold for trading
        
        Args:
            X_test: Test features
            y_test: True labels
            metric: Metric to optimize ('f1', 'profit', 'accuracy')
            
        Returns:
            optimal_threshold, best_score
        """
        
        y_proba = self.predict(X_test, return_proba=True)
        
        thresholds = np.arange(0.3, 0.7, 0.05)
        best_threshold = 0.5
        best_score = 0
        
        for threshold in thresholds:
            y_pred = (y_proba >= threshold).astype(int)
            
            if metric == 'f1':
                score = f1_score(y_test, y_pred, zero_division=0)
            elif metric == 'accuracy':
                score = accuracy_score(y_test, y_pred)
            else:
                score = f1_score(y_test, y_pred, zero_division=0)
            
            if score > best_score:
                best_score = score
                best_threshold = threshold
        
        print(f"  Optimal threshold: {best_threshold:.2f}")
        print(f"  Best {metric}: {best_score:.4f}")
        
        return best_threshold, best_score
    
    def save(self, filepath: str):
        """Save model to file"""
        
        model_data = {
            'model': self.model,
            'scaler': self.scaler,
            'feature_names': self.feature_names,
            'training_metrics': self.training_metrics,
            'params': {
                'C': self.C,
                'penalty': self.penalty,
                'class_weight': self.class_weight,
                'probability_threshold': self.probability_threshold
            }
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_data, f)
        
        print(f"Model saved to {filepath}")
    
    @classmethod
    def load(cls, filepath: str) -> 'ForexLogisticModel':
        """Load model from file"""
        
        with open(filepath, 'rb') as f:
            model_data = pickle.load(f)
        
        # Create instance with saved params
        instance = cls(**model_data['params'])
        
        # Restore state
        instance.model = model_data['model']
        instance.scaler = model_data['scaler']
        instance.feature_names = model_data['feature_names']
        instance.training_metrics = model_data['training_metrics']
        instance.is_trained = True
        
        return instance
