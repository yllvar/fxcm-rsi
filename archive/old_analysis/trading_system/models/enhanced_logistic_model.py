"""
Enhanced Logistic Regression Model for Forex Direction Prediction

This module extends the basic logistic regression with:
1. Ridge regression (L2) with optimized regularization
2. Volatility-adjusted technical indicators
3. Cross-pair features using related currency pairs
4. Time-based features (hour of day, day of week)
5. Better feature engineering

Key improvements over basic model:
- Features normalized by current volatility regime
- Cross-pair correlations and relative movements
- Intraday and weekly patterns
- Enhanced regularization for better generalization
"""

import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression, LogisticRegressionCV, RidgeClassifier
from sklearn.preprocessing import StandardScaler, RobustScaler, PowerTransformer
from sklearn.model_selection import TimeSeriesSplit, cross_val_score, GridSearchCV
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, 
    f1_score, roc_auc_score, confusion_matrix
)
from sklearn.pipeline import Pipeline
from typing import Dict, List, Tuple, Optional
import pickle
import warnings
warnings.filterwarnings('ignore')


class EnhancedForexLogisticModel:
    """
    Enhanced Logistic Regression model for forex direction prediction
    with volatility-adjusted features and cross-pair analysis
    """
    
    def __init__(
        self,
        C: float = 1.0,
        penalty: str = 'l2',
        class_weight: str = 'balanced',
        probability_threshold: float = 0.5,
        n_splits: int = 5,
        use_ridge: bool = True
    ):
        """
        Initialize the enhanced model
        
        Args:
            C: Regularization strength (smaller = stronger regularization)
            penalty: Regularization type ('l1', 'l2')
            class_weight: Handle class imbalance ('balanced' or None)
            probability_threshold: Minimum probability for signal generation
            n_splits: Number of cross-validation splits
            use_ridge: Use RidgeClassifier instead of LogisticRegression
        """
        self.C = C
        self.penalty = penalty
        self.class_weight = class_weight
        self.probability_threshold = probability_threshold
        self.n_splits = n_splits
        self.use_ridge = use_ridge
        
        # Initialize model
        if use_ridge:
            # Ridge classifier for better generalization with many features
            self.model = RidgeClassifier(
                alpha=1.0 / C,  # Ridge alpha is inverse of C
                class_weight=class_weight,
                random_state=42
            )
        else:
            self.model = LogisticRegression(
                C=C,
                penalty=penalty,
                class_weight=class_weight,
                solver='lbfgs',
                max_iter=1000,
                random_state=42,
                n_jobs=-1
            )
        
        # Scalers
        self.scaler = RobustScaler()
        self.power_transformer = PowerTransformer(method='yeo-johnson', standardize=False)
        
        # Feature names
        self.feature_names: List[str] = []
        
        # Training history
        self.training_metrics: Dict = {}
        
        # Cross-pair data storage
        self.cross_pair_data: Dict[str, pd.DataFrame] = {}
        
        # Model is not trained yet
        self.is_trained = False
    
    def load_cross_pair_data(self, pair: str, filepath: str):
        """Load data for cross-pair features"""
        df = pd.read_csv(filepath)
        df['datetime'] = pd.to_datetime(df['datetime'])
        self.cross_pair_data[pair] = df
        print(f"Loaded cross-pair data for {pair}: {len(df)} bars")
    
    def create_volatility_adjusted_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create volatility-adjusted technical indicators
        These features are normalized by current volatility regime
        """
        
        df = df.copy()
        
        # Current volatility measures
        df['volatility_10'] = df['close'].pct_change().rolling(10).std()
        df['volatility_20'] = df['close'].pct_change().rolling(20).std()
        df['volatility_50'] = df['close'].pct_change().rolling(50).std()
        
        # ATR-like volatility
        df['true_range'] = np.maximum(
            df['high'] - df['low'],
            np.maximum(
                abs(df['high'] - df['close'].shift(1)),
                abs(df['low'] - df['close'].shift(1))
            )
        )
        df['atr_14'] = df['true_range'].rolling(14).mean()
        df['atr_ratio'] = df['true_range'] / df['atr_14']
        
        # Volatility regime (0=low, 1=medium, 2=high)
        vol_percentile = df['volatility_20'].rolling(100).rank(pct=True)
        df['vol_regime'] = pd.cut(vol_percentile, bins=[0, 0.33, 0.66, 1.0], labels=[0, 1, 2]).astype(float)
        
        # Volatility-adjusted returns
        df['vol_adj_return_1'] = df['close'].pct_change(1) / df['volatility_20']
        df['vol_adj_return_5'] = df['close'].pct_change(5) / df['volatility_20']
        df['vol_adj_return_10'] = df['close'].pct_change(10) / df['volatility_20']
        
        # Volatility-adjusted RSI
        rsi = self._calculate_rsi(df['close'], 14)
        df['vol_adj_rsi'] = (rsi - 50) / df['volatility_20'] / 100
        
        # Volatility-adjusted momentum
        df['vol_adj_momentum'] = (df['close'] - df['close'].shift(10)) / df['close'].shift(10) / df['volatility_20']
        
        # Volatility-adjusted moving average distances
        for period in [10, 20, 50]:
            ma = df['close'].rolling(period).mean()
            df[f'vol_adj_ma_{period}_dist'] = (df['close'] - ma) / ma / df['volatility_20']
        
        # Volatility expansion/contraction
        df['vol_expansion'] = df['volatility_10'] / df['volatility_50']
        df['vol_ma_ratio'] = df['volatility_10'] / df['volatility_20']
        
        return df
    
    def create_time_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create time-based features (intraday and weekly patterns)
        """
        
        df = df.copy()
        
        # Hour of day (0-23)
        df['hour'] = df['datetime'].dt.hour
        
        # Encode hour cyclically
        df['hour_sin'] = np.sin(2 * np.pi * df['hour'] / 24)
        df['hour_cos'] = np.cos(2 * np.pi * df['hour'] / 24)
        
        # Day of week (0=Monday, 6=Sunday)
        df['day_of_week'] = df['datetime'].dt.dayofweek
        
        # Encode day cyclically
        df['day_sin'] = np.sin(2 * np.pi * df['day_of_week'] / 7)
        df['day_cos'] = np.cos(2 * np.pi * df['day_of_week'] / 7)
        
        # Session indicators (approximate)
        # Asian session: 00:00-08:00 GMT
        # European session: 08:00-16:00 GMT
        # US session: 13:00-21:00 GMT (overlaps with European)
        df['is_asian_session'] = ((df['hour'] >= 0) & (df['hour'] < 8)).astype(int)
        df['is_european_session'] = ((df['hour'] >= 8) & (df['hour'] < 16)).astype(int)
        df['is_us_session'] = ((df['hour'] >= 13) | (df['hour'] < 1)).astype(int)
        
        # Monday effect (first day of week often has gaps)
        df['is_monday'] = (df['day_of_week'] == 0).astype(int)
        df['is_friday'] = (df['day_of_week'] == 4).astype(int)
        
        return df
    
    def create_cross_pair_features(self, df: pd.DataFrame, target_pair: str = 'EURUSD') -> pd.DataFrame:
        """
        Create cross-pair features using related currency pairs
        """
        
        df = df.copy()
        
        # Define related pairs
        related_pairs = {
            'EURUSD': ['USDJPY', 'GBPJPY'],  # USD pairs and JPY crosses
            'USDJPY': ['EURUSD', 'GBPJPY'],
            'GBPJPY': ['EURUSD', 'USDJPY']
        }
        
        for pair in related_pairs.get(target_pair, []):
            if pair in self.cross_pair_data:
                pair_df = self.cross_pair_data[pair].copy()
                pair_df['datetime'] = pd.to_datetime(pair_df['datetime'])
                
                # Merge on datetime
                pair_df_prefixed = pair_df[['datetime', 'open', 'high', 'low', 'close', 'volume']].add_prefix(f'{pair}_')
                pair_df_prefixed.rename(columns={f'{pair}_datetime': 'datetime'}, inplace=True)
                
                df = pd.merge_asof(
                    df.sort_values('datetime'),
                    pair_df_prefixed.sort_values('datetime'),
                    on='datetime',
                    direction='backward'
                )
                
                # Calculate cross-pair features
                if f'{pair}_close' in df.columns:
                    # Correlation with related pair
                    df[f'{pair}_return_1'] = df[f'{pair}_close'].pct_change(1)
                    df[f'{pair}_return_5'] = df[f'{pair}_close'].pct_change(5)
                    
                    # Relative strength
                    target_return_5 = df['close'].pct_change(5)
                    pair_return_5 = df[f'{pair}_close'].pct_change(5) if f'{pair}_close' in df.columns else 0
                    df[f'{pair}_relative_strength'] = target_return_5 - pair_return_5
                    
                    # Cross-pair ratio changes
                    if target_pair == 'EURUSD' and pair == 'USDJPY':
                        # EUR/JPY approximation = EUR/USD * USD/JPY
                        df['eur_jpy_approx'] = df['close'] * df[f'{pair}_close']
                        df['eur_jpy_change'] = df['eur_jpy_approx'].pct_change(1)
                    
                    # Volatility comparison
                    target_vol = df['close'].pct_change().rolling(20).std()
                    pair_vol = df[f'{pair}_close'].pct_change().rolling(20).std() if f'{pair}_close' in df.columns else target_vol
                    df[f'{pair}_vol_ratio'] = target_vol / pair_vol
        
        return df
    
    def create_basic_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create basic technical indicators (from original model)
        """
        
        df = df.copy()
        
        # Returns
        df['return_1'] = df['close'].pct_change(1)
        df['return_5'] = df['close'].pct_change(5)
        df['return_10'] = df['close'].pct_change(10)
        df['return_20'] = df['close'].pct_change(20)
        
        # Log returns
        df['log_return_1'] = np.log(df['close'] / df['close'].shift(1))
        df['log_return_5'] = np.log(df['close'] / df['close'].shift(5))
        
        # Moving averages
        for period in [5, 10, 20, 50]:
            df[f'sma_{period}'] = df['close'].rolling(period).mean()
            df[f'ema_{period}'] = df['close'].ewm(span=period).mean()
            df[f'price_sma_{period}_ratio'] = df['close'] / df[f'sma_{period}']
        
        # MA crossovers
        df['sma_5_20_cross'] = df['sma_5'] / df['sma_20']
        df['sma_10_50_cross'] = df['sma_10'] / df['sma_50']
        
        # RSI
        df['rsi_7'] = self._calculate_rsi(df['close'], 7)
        df['rsi_14'] = self._calculate_rsi(df['close'], 14)
        
        # MACD
        ema_12 = df['close'].ewm(span=12).mean()
        ema_26 = df['close'].ewm(span=26).mean()
        df['macd'] = (ema_12 - ema_26) / df['close']
        df['macd_signal'] = df['macd'].ewm(span=9).mean()
        df['macd_histogram'] = df['macd'] - df['macd_signal']
        
        # Stochastic
        df['stoch_k'] = self._calculate_stochastic(df, 14)
        df['stoch_d'] = df['stoch_k'].rolling(3).mean()
        
        # Volume features
        df['volume_sma_10'] = df['volume'].rolling(10).mean()
        df['volume_ratio_10'] = df['volume'] / df['volume_sma_10']
        
        # Candle patterns
        df['body_size'] = abs(df['close'] - df['open']) / df['close']
        df['is_bullish'] = (df['close'] > df['open']).astype(int)
        
        # Lag features
        for lag in [1, 2, 3]:
            df[f'return_lag_{lag}'] = df['return_1'].shift(lag)
            df[f'rsi_lag_{lag}'] = df['rsi_14'].shift(lag)
        
        return df
    
    def create_features(self, df: pd.DataFrame, target_pair: str = 'EURUSD') -> pd.DataFrame:
        """
        Create comprehensive feature set combining all feature types
        """
        
        print("Creating enhanced features...")
        
        # Basic features
        df = self.create_basic_features(df)
        print(f"  Basic features created")
        
        # Volatility-adjusted features
        df = self.create_volatility_adjusted_features(df)
        print(f"  Volatility-adjusted features created")
        
        # Time features
        df = self.create_time_features(df)
        print(f"  Time features created")
        
        # Cross-pair features
        df = self.create_cross_pair_features(df, target_pair)
        print(f"  Cross-pair features created")
        
        # Interaction features
        df['rsi_vol_interaction'] = df['rsi_14'] * df['volatility_20']
        df['macd_vol_interaction'] = df['macd'] * df['volatility_20']
        
        print(f"  Total features: {len([c for c in df.columns if c not in ['datetime', 'open', 'high', 'low', 'close', 'volume']])}")
        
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
    
    def prepare_data(
        self, 
        df: pd.DataFrame, 
        target_pair: str = 'EURUSD',
        target_horizon: int = 1,
        test_size: float = 0.2
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, List[str]]:
        """
        Prepare data for training
        """
        
        # Create features
        df = self.create_features(df, target_pair)
        
        # Create target (next period direction)
        df['target'] = (df['close'].shift(-target_horizon) > df['close']).astype(int)
        
        # Drop NaN rows
        df = df.dropna()
        
        # Select feature columns
        exclude_cols = ['target', 'open', 'high', 'low', 'close', 'volume', 
                       'datetime', 'date', 'time', 'hour', 'day_of_week']
        feature_cols = [col for col in df.columns if col not in exclude_cols]
        
        X = df[feature_cols].values
        y = df['target'].values
        
        # Time-based split
        split_idx = int(len(X) * (1 - test_size))
        
        X_train = X[:split_idx]
        X_test = X[split_idx:]
        y_train = y[:split_idx]
        y_test = y[split_idx:]
        
        self.feature_names = feature_cols
        
        print(f"\nEnhanced Data prepared:")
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
        Train the enhanced logistic regression model
        """
        
        print("\nTraining Enhanced Logistic Regression Model...")
        print("-" * 50)
        
        # Scale features
        X_train_scaled = self.scaler.fit_transform(X_train)
        
        if optimize_hyperparams:
            if self.use_ridge:
                # Optimize Ridge alpha
                print("  Optimizing Ridge regularization (alpha)...")
                alphas = np.logspace(-3, 1, 10)
                best_alpha = 1.0
                best_score = -1
                
                for alpha in alphas:
                    model = RidgeClassifier(
                        alpha=alpha,
                        class_weight=self.class_weight,
                        random_state=42
                    )
                    cv_scores = cross_val_score(
                        model, X_train_scaled, y_train,
                        cv=TimeSeriesSplit(n_splits=3),
                        scoring='roc_auc'
                    )
                    if cv_scores.mean() > best_score:
                        best_score = cv_scores.mean()
                        best_alpha = alpha
                
                self.model = RidgeClassifier(
                    alpha=best_alpha,
                    class_weight=self.class_weight,
                    random_state=42
                )
                print(f"  Best alpha: {best_alpha:.4f}")
            else:
                # Use LogisticRegressionCV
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
        
        # Fit the model
        self.model.fit(X_train_scaled, y_train)
        
        # Cross-validation scores
        cv = TimeSeriesSplit(n_splits=self.n_splits)
        cv_scores = cross_val_score(
            self.model, X_train_scaled, y_train, 
            cv=cv, scoring='accuracy'
        )
        
        # Training predictions
        if self.use_ridge:
            # Ridge classifier doesn't have predict_proba, use decision_function
            y_train_scores = self.model.decision_function(X_train_scaled)
            y_train_proba = 1 / (1 + np.exp(-y_train_scores))  # Convert to probabilities
            y_train_pred = self.model.predict(X_train_scaled)
        else:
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
        """
        
        if not self.is_trained:
            raise ValueError("Model not trained. Call train() first.")
        
        X_scaled = self.scaler.transform(X)
        
        if return_proba:
            if self.use_ridge:
                # Convert decision function to probabilities
                scores = self.model.decision_function(X_scaled)
                return 1 / (1 + np.exp(-scores))
            else:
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
        metrics['directional_accuracy'] = np.mean(y_test == y_pred)
        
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
        
        print(f"\n  Enhanced Model Test Results (threshold={probability_threshold}):")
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
        Get feature importance
        """
        
        if not self.is_trained:
            raise ValueError("Model not trained. Call train() first.")
        
        if self.use_ridge:
            # Ridge uses coef_
            coefficients = self.model.coef_[0]
        else:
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
                'probability_threshold': self.probability_threshold,
                'use_ridge': self.use_ridge
            }
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_data, f)
        
        print(f"Enhanced model saved to {filepath}")
    
    @classmethod
    def load(cls, filepath: str) -> 'EnhancedForexLogisticModel':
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