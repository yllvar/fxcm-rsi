"""
Feature selection analysis to identify which features add value
"""

import pandas as pd
import numpy as np
from sklearn.feature_selection import SelectKBest, f_classif, mutual_info_classif
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import TimeSeriesSplit, cross_val_score
from sklearn.preprocessing import StandardScaler
import warnings
warnings.filterwarnings('ignore')

def load_and_prepare_data():
    """Load data and create features"""
    
    # Load data
    df = pd.read_csv('data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv')
    df['datetime'] = pd.to_datetime(df['datetime'])
    
    # Create basic features (from original model)
    df['return_1'] = df['close'].pct_change(1)
    df['return_5'] = df['close'].pct_change(5)
    df['return_10'] = df['close'].pct_change(10)
    df['return_20'] = df['close'].pct_change(20)
    
    # Moving averages
    for period in [5, 10, 20, 50]:
        df[f'sma_{period}'] = df['close'].rolling(period).mean()
        df[f'ema_{period}'] = df['close'].ewm(span=period).mean()
        df[f'price_sma_{period}_ratio'] = df['close'] / df[f'sma_{period}']
    
    # MA crossovers
    df['sma_5_20_cross'] = df['sma_5'] / df['sma_20']
    df['sma_10_50_cross'] = df['sma_10'] / df['sma_50']
    
    # Volatility
    df['volatility_5'] = df['return_1'].rolling(5).std()
    df['volatility_20'] = df['return_1'].rolling(20).std()
    df['vol_ratio_5_20'] = df['volatility_5'] / df['volatility_20']
    
    # RSI
    def calculate_rsi(series, period):
        delta = series.diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))
    
    df['rsi_14'] = calculate_rsi(df['close'], 14)
    
    # MACD
    ema_12 = df['close'].ewm(span=12).mean()
    ema_26 = df['close'].ewm(span=26).mean()
    df['macd'] = (ema_12 - ema_26) / df['close']
    df['macd_signal'] = df['macd'].ewm(span=9).mean()
    df['macd_histogram'] = df['macd'] - df['macd_signal']
    
    # Volume
    df['volume_sma_10'] = df['volume'].rolling(10).mean()
    df['volume_ratio_10'] = df['volume'] / df['volume_sma_10']
    
    # Time features
    df['hour'] = df['datetime'].dt.hour
    df['hour_sin'] = np.sin(2 * np.pi * df['hour'] / 24)
    df['hour_cos'] = np.cos(2 * np.pi * df['hour'] / 24)
    df['day_of_week'] = df['datetime'].dt.dayofweek
    df['is_monday'] = (df['day_of_week'] == 0).astype(int)
    df['is_friday'] = (df['day_of_week'] == 4).astype(int)
    
    # Target
    df['target'] = (df['close'].shift(-1) > df['close']).astype(int)
    
    # Drop NaN
    df = df.dropna()
    
    # Select features
    exclude_cols = ['target', 'open', 'high', 'low', 'close', 'volume', 
                   'datetime', 'date', 'time', 'hour', 'day_of_week']
    feature_cols = [col for col in df.columns if col not in exclude_cols]
    
    X = df[feature_cols].values
    y = df['target'].values
    
    # Time-based split
    split_idx = int(len(X) * 0.7)
    X_train = X[:split_idx]
    X_test = X[split_idx:]
    y_train = y[:split_idx]
    y_test = y[split_idx:]
    
    print(f"Data prepared:")
    print(f"  Training samples: {len(X_train)}")
    print(f"  Test samples: {len(X_test)}")
    print(f"  Features: {len(feature_cols)}")
    
    return X_train, X_test, y_train, y_test, feature_cols

def analyze_feature_importance():
    """Analyze which features are most important"""
    
    print("\n" + "=" * 70)
    print("FEATURE SELECTION ANALYSIS")
    print("=" * 70)
    
    X_train, X_test, y_train, y_test, feature_names = load_and_prepare_data()
    
    # Scale features
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    
    # Method 1: Univariate feature selection (F-test)
    print("\n1. Univariate Feature Selection (F-test):")
    print("-" * 50)
    
    selector = SelectKBest(f_classif, k='all')
    selector.fit(X_train_scaled, y_train)
    
    f_scores = pd.DataFrame({
        'feature': feature_names,
        'f_score': selector.scores_,
        'p_value': selector.pvalues_
    }).sort_values('f_score', ascending=False)
    
    print("Top 10 features by F-score:")
    for i, row in f_scores.head(10).iterrows():
        print(f"  {row['feature']:<30} F={row['f_score']:>8.2f}, p={row['p_value']:.4f}")
    
    # Method 2: Mutual information
    print("\n2. Mutual Information:")
    print("-" * 50)
    
    mi_scores = mutual_info_classif(X_train_scaled, y_train, random_state=42)
    
    mi_df = pd.DataFrame({
        'feature': feature_names,
        'mi_score': mi_scores
    }).sort_values('mi_score', ascending=False)
    
    print("Top 10 features by mutual information:")
    for i, row in mi_df.head(10).iterrows():
        print(f"  {row['feature']:<30} MI={row['mi_score']:.4f}")
    
    # Method 3: L1 regularization (Lasso)
    print("\n3. L1 Regularization (Lasso) Feature Importance:")
    print("-" * 50)
    
    lasso = LogisticRegression(
        penalty='l1',
        solver='saga',
        C=0.1,
        class_weight='balanced',
        max_iter=1000,
        random_state=42
    )
    lasso.fit(X_train_scaled, y_train)
    
    lasso_importance = pd.DataFrame({
        'feature': feature_names,
        'coefficient': lasso.coef_[0],
        'abs_coefficient': np.abs(lasso.coef_[0])
    }).sort_values('abs_coefficient', ascending=False)
    
    print("Top 10 features by Lasso coefficient:")
    for i, row in lasso_importance.head(10).iterrows():
        print(f"  {row['feature']:<30} coef={row['coefficient']:>8.4f}")
    
    # Method 4: Test with different feature subsets
    print("\n4. Performance with Different Feature Subsets:")
    print("-" * 50)
    
    # Get top features from each method
    top_f = f_scores.head(10)['feature'].tolist()
    top_mi = mi_df.head(10)['feature'].tolist()
    top_lasso = lasso_importance.head(10)['feature'].tolist()
    
    # Combine unique features
    all_top_features = list(set(top_f + top_mi + top_lasso))
    
    print(f"Total unique top features: {len(all_top_features)}")
    
    # Test performance with different subsets
    feature_subsets = {
        'All features': feature_names,
        'Top 10 F-score': top_f,
        'Top 10 MI': top_mi,
        'Top 10 Lasso': top_lasso,
        'Combined top features': all_top_features[:15]
    }
    
    for name, features in feature_subsets.items():
        if len(features) == 0:
            continue
            
        # Get feature indices
        feature_indices = [feature_names.index(f) for f in features if f in feature_names]
        
        if len(feature_indices) == 0:
            continue
        
        # Train and evaluate
        model = LogisticRegression(
            penalty='l2',
            C=0.1,
            class_weight='balanced',
            max_iter=1000,
            random_state=42
        )
        
        cv = TimeSeriesSplit(n_splits=3)
        cv_scores = cross_val_score(
            model, X_train_scaled[:, feature_indices], y_train,
            cv=cv, scoring='accuracy'
        )
        
        print(f"  {name:<25}: CV Accuracy = {cv_scores.mean():.4f} (+/- {cv_scores.std():.4f})")

if __name__ == "__main__":
    analyze_feature_importance()