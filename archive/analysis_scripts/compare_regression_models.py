"""
Model Comparison: Linear vs Isotonic vs Logistic Regression for Forex Prediction

Compares three approaches:
1. Linear Regression - Predict return magnitude
2. Isotonic Regression - Non-parametric regression
3. Logistic Regression - Predict direction (classification)

All compared on directional accuracy - the key metric for trading.
"""

import pandas as pd
import numpy as np
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.isotonic import IsotonicRegression
from sklearn.preprocessing import StandardScaler, LabelEncoder
from sklearn.metrics import (
    mean_squared_error, r2_score, accuracy_score, 
    precision_score, recall_score, f1_score, roc_auc_score,
    classification_report, confusion_matrix
)
import warnings
warnings.filterwarnings('ignore')

np.random.seed(42)

print("=" * 70)
print("MODEL COMPARISON: LINEAR vs ISOTONIC vs LOGISTIC REGRESSION")
print("=" * 70)

# ============================================================================
# DATA LOADING AND FEATURE ENGINEERING
# ============================================================================

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def prepare_features(df):
    """Prepare feature set for modeling"""
    
    df = df.copy()
    
    # Returns
    df['return'] = df['close'].pct_change()
    df['log_return'] = np.log(df['close'] / df['close'].shift(1))
    
    # Moving averages
    df['sma_5'] = df['close'].rolling(5).mean()
    df['sma_10'] = df['close'].rolling(10).mean()
    df['sma_20'] = df['close'].rolling(20).mean()
    df['ema_12'] = df['close'].ewm(span=12).mean()
    df['ema_26'] = df['close'].ewm(span=26).mean()
    
    # Price ratios
    df['price_sma5_ratio'] = df['close'] / df['sma_5']
    df['price_sma10_ratio'] = df['close'] / df['sma_10']
    df['price_sma20_ratio'] = df['close'] / df['sma_20']
    df['sma5_sma20_ratio'] = df['sma_5'] / df['sma_20']
    df['ema_cross'] = df['ema_12'] / df['ema_26']
    
    # RSI
    df['rsi_7'] = calculate_rsi(df['close'], 7)
    df['rsi_14'] = calculate_rsi(df['close'], 14)
    
    # Volatility
    df['volatility_5'] = df['return'].rolling(5).std()
    df['volatility_20'] = df['return'].rolling(20).std()
    df['vol_ratio'] = df['volatility_5'] / df['volatility_20']
    
    # Range features
    df['high_low_ratio'] = (df['high'] - df['low']) / df['close']
    df['close_open_ratio'] = (df['close'] - df['open']) / df['open']
    
    # Volume
    df['volume_sma'] = df['volume'].rolling(20).mean()
    df['volume_ratio'] = df['volume'] / df['volume_sma']
    
    # Lag features
    for lag in [1, 2, 3, 5]:
        df[f'return_lag_{lag}'] = df['return'].shift(lag)
        df[f'rsi_lag_{lag}'] = df['rsi_14'].shift(lag)
    
    # Rolling statistics
    df['return_mean_5'] = df['return'].rolling(5).mean()
    df['return_mean_10'] = df['return'].rolling(10).mean()
    df['return_skew_10'] = df['return'].rolling(10).skew()
    
    # Target: Next period return and direction
    df['next_return'] = df['return'].shift(-1)
    df['next_direction'] = (df['next_return'] > 0).astype(int)
    
    # Drop NaN
    df = df.dropna().reset_index(drop=True)
    
    return df

# ============================================================================
# MODEL DEFINITIONS
# ============================================================================

def run_linear_regression(X_train, y_train, X_test, y_test):
    """Linear Regression - Predict return magnitude"""
    
    print("\n[LINEAR REGRESSION]")
    print("-" * 50)
    
    model = LinearRegression()
    model.fit(X_train, y_train)
    
    # Predictions
    y_pred = model.predict(X_test)
    
    # Metrics
    rmse = np.sqrt(mean_squared_error(y_test, y_pred))
    r2 = r2_score(y_test, y_pred)
    
    # Directional accuracy
    true_dir = np.sign(y_test)
    pred_dir = np.sign(y_pred)
    dir_accuracy = np.mean(true_dir == pred_dir)
    
    # Classification metrics
    true_class = (y_test > 0).astype(int)
    pred_class = (y_pred > 0).astype(int)
    
    print(f"  RMSE:                   {rmse:.6f}")
    print(f"  R² Score:               {r2:.6f}")
    print(f"  Directional Accuracy:   {dir_accuracy*100:.2f}%")
    print(f"  Precision (up):         {precision_score(true_class, pred_class, zero_division=0):.4f}")
    print(f"  Recall (up):            {recall_score(true_class, pred_class, zero_division=0):.4f}")
    print(f"  F1 Score:               {f1_score(true_class, pred_class, zero_division=0):.4f}")
    
    return {
        'model': 'Linear Regression',
        'type': 'regression',
        'rmse': rmse,
        'r2': r2,
        'directional_accuracy': dir_accuracy,
        'precision': precision_score(true_class, pred_class, zero_division=0),
        'recall': recall_score(true_class, pred_class, zero_division=0),
        'f1': f1_score(true_class, pred_class, zero_division=0),
        'predictions': y_pred,
        'pred_direction': pred_class
    }


def run_isotonic_regression(X_train, y_train, X_test, y_test, feature_idx=0):
    """
    Isotonic Regression - Non-parametric regression
    
    Note: Isotonic regression works on 1D data, so we use the most predictive feature
    """
    
    print("\n[ISOTONIC REGRESSION]")
    print("-" * 50)
    
    # Isotonic regression requires 1D input - use first feature or most predictive
    X_train_1d = X_train[:, feature_idx]
    X_test_1d = X_test[:, feature_idx]
    
    # Sort for isotonic regression
    sort_idx = np.argsort(X_train_1d)
    X_train_sorted = X_train_1d[sort_idx]
    y_train_sorted = y_train[sort_idx]
    
    model = IsotonicRegression(out_of_bounds='clip')
    model.fit(X_train_sorted, y_train_sorted)
    
    # Predictions
    y_pred = model.predict(X_test_1d)
    
    # Metrics
    rmse = np.sqrt(mean_squared_error(y_test, y_pred))
    r2 = r2_score(y_test, y_pred)
    
    # Directional accuracy
    true_dir = np.sign(y_test)
    pred_dir = np.sign(y_pred)
    dir_accuracy = np.mean(true_dir == pred_dir)
    
    # Classification metrics
    true_class = (y_test > 0).astype(int)
    pred_class = (y_pred > 0).astype(int)
    
    print(f"  RMSE:                   {rmse:.6f}")
    print(f"  R² Score:               {r2:.6f}")
    print(f"  Directional Accuracy:   {dir_accuracy*100:.2f}%")
    print(f"  Precision (up):         {precision_score(true_class, pred_class, zero_division=0):.4f}")
    print(f"  Recall (up):            {recall_score(true_class, pred_class, zero_division=0):.4f}")
    print(f"  F1 Score:               {f1_score(true_class, pred_class, zero_division=0):.4f}")
    
    return {
        'model': 'Isotonic Regression',
        'type': 'regression',
        'rmse': rmse,
        'r2': r2,
        'directional_accuracy': dir_accuracy,
        'precision': precision_score(true_class, pred_class, zero_division=0),
        'recall': recall_score(true_class, pred_class, zero_division=0),
        'f1': f1_score(true_class, pred_class, zero_division=0),
        'predictions': y_pred,
        'pred_direction': pred_class
    }


def run_logistic_regression(X_train, y_train_class, X_test, y_test_class):
    """Logistic Regression - Predict direction (classification)"""
    
    print("\n[LOGISTIC REGRESSION]")
    print("-" * 50)
    
    model = LogisticRegression(max_iter=1000, random_state=42, C=1.0)
    model.fit(X_train, y_train_class)
    
    # Predictions
    y_pred_class = model.predict(X_test)
    y_pred_proba = model.predict_proba(X_test)[:, 1]
    
    # Metrics
    accuracy = accuracy_score(y_test_class, y_pred_class)
    precision = precision_score(y_test_class, y_pred_class, zero_division=0)
    recall = recall_score(y_test_class, y_pred_class, zero_division=0)
    f1 = f1_score(y_test_class, y_pred_class, zero_division=0)
    
    # ROC AUC
    try:
        auc = roc_auc_score(y_test_class, y_pred_proba)
    except:
        auc = 0.5
    
    print(f"  Accuracy:               {accuracy*100:.2f}%")
    print(f"  Directional Accuracy:   {accuracy*100:.2f}%")
    print(f"  Precision (up):         {precision:.4f}")
    print(f"  Recall (up):            {recall:.4f}")
    print(f"  F1 Score:               {f1:.4f}")
    print(f"  ROC AUC:                {auc:.4f}")
    
    return {
        'model': 'Logistic Regression',
        'type': 'classification',
        'rmse': None,
        'r2': None,
        'directional_accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1': f1,
        'auc': auc,
        'predictions': y_pred_proba,
        'pred_direction': y_pred_class
    }


def run_naive_baselines(y_test, y_test_class):
    """Run naive baselines for comparison"""
    
    print("\n[NAIVE BASELINES]")
    print("-" * 50)
    
    # Random prediction
    random_dir = np.random.randint(0, 2, len(y_test_class))
    random_accuracy = accuracy_score(y_test_class, random_dir)
    
    # Always predict up (majority class strategy)
    always_up = np.ones(len(y_test_class))
    always_up_accuracy = accuracy_score(y_test_class, always_up)
    
    # Persistence (current direction = next direction)
    persistence = np.roll(y_test_class, 1)
    persistence[0] = 0  # First value
    persistence_accuracy = accuracy_score(y_test_class[1:], persistence[1:])
    
    print(f"  Random:                 {random_accuracy*100:.2f}%")
    print(f"  Always Up (Majority):   {always_up_accuracy*100:.2f}%")
    print(f"  Persistence:            {persistence_accuracy*100:.2f}%")
    
    return {
        'random': random_accuracy,
        'always_up': always_up_accuracy,
        'persistence': persistence_accuracy
    }

# ============================================================================
# MAIN EXPERIMENT
# ============================================================================

def main():
    
    pairs = ['EURUSD', 'USDJPY', 'GBPJPY']
    all_results = []
    
    for pair in pairs:
        print(f"\n{'='*70}")
        print(f"TESTING: {pair}")
        print('='*70)
        
        # Load data
        data_path = f'data/{pair}/ohlcv/{pair}-H1-2026-03.csv'
        
        try:
            df = pd.read_csv(data_path)
            df['datetime'] = pd.to_datetime(df['datetime'])
            df = df.sort_values('datetime').reset_index(drop=True)
            print(f"  Loaded {len(df)} bars")
        except FileNotFoundError:
            print(f"  File not found, skipping...")
            continue
        
        # Prepare features
        df = prepare_features(df)
        print(f"  After feature engineering: {len(df)} rows")
        
        # Feature columns
        feature_cols = [
            'return', 'log_return', 'price_sma5_ratio', 'price_sma10_ratio',
            'price_sma20_ratio', 'sma5_sma20_ratio', 'ema_cross',
            'rsi_7', 'rsi_14', 'volatility_5', 'volatility_20', 'vol_ratio',
            'high_low_ratio', 'close_open_ratio', 'volume_ratio',
            'return_lag_1', 'return_lag_2', 'return_lag_3', 'return_lag_5',
            'rsi_lag_1', 'rsi_lag_2', 'return_mean_5', 'return_mean_10',
            'return_skew_10'
        ]
        
        X = df[feature_cols].values
        y = df['next_return'].values
        y_class = df['next_direction'].values
        
        # Split data (80/20)
        split_idx = int(len(X) * 0.8)
        
        X_train = X[:split_idx]
        X_test = X[split_idx:]
        y_train = y[:split_idx]
        y_test = y[split_idx:]
        y_train_class = y_class[:split_idx]
        y_test_class = y_class[split_idx:]
        
        print(f"  Train: {len(X_train)}, Test: {len(X_test)}")
        print(f"  Class balance (train): {y_train_class.mean():.2%} up")
        
        # Scale features
        scaler = StandardScaler()
        X_train_scaled = scaler.fit_transform(X_train)
        X_test_scaled = scaler.transform(X_test)
        
        # Run baselines
        baselines = run_naive_baselines(y_test, y_test_class)
        
        # Run models
        lr_result = run_linear_regression(X_train_scaled, y_train, X_test_scaled, y_test)
        iso_result = run_isotonic_regression(X_train_scaled, y_train, X_test_scaled, y_test, feature_idx=0)
        log_result = run_logistic_regression(X_train_scaled, y_train_class, X_test_scaled, y_test_class)
        
        # Store results
        for result in [lr_result, iso_result, log_result]:
            result['pair'] = pair
            all_results.append(result)
    
    return all_results, baselines

# ============================================================================
# RESULTS ANALYSIS
# ============================================================================

def analyze_results(all_results, baselines):
    """Comprehensive analysis of results"""
    
    results_df = pd.DataFrame(all_results)
    
    print("\n" + "=" * 70)
    print("COMPREHENSIVE RESULTS ANALYSIS")
    print("=" * 70)
    
    # Summary table
    print("\nDirectional Accuracy by Model:")
    print("-" * 50)
    
    summary = results_df.groupby('model').agg({
        'directional_accuracy': ['mean', 'std'],
        'precision': 'mean',
        'recall': 'mean',
        'f1': 'mean'
    }).round(4)
    
    print(summary.to_string())
    
    # Compare models
    print("\n\nModel Ranking (by Directional Accuracy):")
    print("-" * 50)
    
    model_acc = results_df.groupby('model')['directional_accuracy'].mean().sort_values(ascending=False)
    
    for rank, (model, acc) in enumerate(model_acc.items(), 1):
        print(f"  {rank}. {model:<25} {acc*100:.2f}%")
    
    # Compare to baselines
    avg_baseline = np.mean([baselines['random'], baselines['persistence']])
    best_model_acc = model_acc.iloc[0]
    best_model_name = model_acc.index[0]
    
    print(f"\n\nComparison to Baselines:")
    print("-" * 50)
    print(f"  Random baseline:        {baselines['random']*100:.2f}%")
    print(f"  Persistence baseline:   {baselines['persistence']*100:.2f}%")
    print(f"  Average baseline:       {avg_baseline*100:.2f}%")
    print(f"  Best model ({best_model_name}): {best_model_acc*100:.2f}%")
    print(f"  Improvement over random: {(best_model_acc - baselines['random'])*100:+.2f}%")
    
    # Per-pair comparison
    print("\n\nPer-Pair Comparison:")
    print("-" * 50)
    
    pivot = results_df.pivot_table(
        index='pair', 
        columns='model', 
        values='directional_accuracy'
    )
    print((pivot * 100).round(2).to_string())
    
    # Statistical significance (simple test)
    print("\n\nModel Characteristics:")
    print("-" * 50)
    
    for model in results_df['model'].unique():
        model_data = results_df[results_df['model'] == model]
        print(f"\n  {model}:")
        print(f"    Type: {model_data['type'].iloc[0]}")
        print(f"    Avg Direction Accuracy: {model_data['directional_accuracy'].mean()*100:.2f}%")
        print(f"    Avg F1 Score: {model_data['f1'].mean():.4f}")
        if model_data['rmse'].notna().any():
            print(f"    Avg RMSE: {model_data['rmse'].mean():.6f}")
        if 'auc' in model_data.columns and model_data['auc'].notna().any():
            print(f"    Avg ROC AUC: {model_data['auc'].mean():.4f}")
    
    return results_df

def print_recommendations(results_df, baselines):
    """Print recommendations based on results"""
    
    model_acc = results_df.groupby('model')['directional_accuracy'].mean().sort_values(ascending=False)
    best_model = model_acc.index[0]
    best_acc = model_acc.iloc[0]
    
    print("\n" + "=" * 70)
    print("RECOMMENDATIONS")
    print("=" * 70)
    
    # Determine trading viability
    min_viable_accuracy = 0.55  # 55% minimum for trading
    edge_threshold = 0.05  # Need at least 5% edge over random
    
    has_edge = (best_acc - baselines['random']) > edge_threshold / 100
    is_viable = best_acc > min_viable_accuracy
    
    print(f"""
    
    1. BEST PERFORMING MODEL: {best_model}
       - Directional accuracy: {best_acc*100:.2f}%
       - Edge over random: {(best_acc - baselines['random'])*100:+.2f}%
    
    2. TRADING VIABILITY:
       - Minimum viable accuracy: {min_viable_accuracy*100:.0f}%
       - Current best accuracy: {best_acc*100:.2f}%
       - Status: {'✓ VIABLE' if is_viable else '✗ NOT VIABLE'}
    
    3. KEY INSIGHTS:
""")
    
    if best_model == 'Logistic Regression':
        print("       - Classification (direction prediction) outperforms regression")
        print("       - Focus on binary up/down prediction rather than magnitude")
        print("       - Logistic regression provides probability scores for confidence")
    
    elif best_model == 'Linear Regression':
        print("       - Simple linear relationships exist in the data")
        print("       - Consider regularization (Ridge, Lasso) for better generalization")
        print("       - Regression allows for magnitude-based position sizing")
    
    elif best_model == 'Isotonic Regression':
        print("       - Non-linear monotonic relationships detected")
        print("       - Consider adding polynomial features to linear models")
        print("       - Isotonic may not generalize well to out-of-sample data")
    
    print(f"""
    4. PRACTICAL RECOMMENDATIONS:
""")
    
    if is_viable:
        print(f"       ✓ Proceed with {best_model} for initial strategy")
        print("       ✓ Focus on classification if Logistic Regression is best")
        print("       ✓ Add confidence filtering (only trade when probability > threshold)")
        print("       ✓ Implement proper risk management regardless of model")
    else:
        print(f"       ✗ Current accuracy ({best_acc*100:.2f}%) is below trading threshold")
        print("       ✗ Consider these improvements:")
        print("         - Add more features (sentiment, macro data)")
        print("         - Use higher frequency data (M1, M5)")
        print("         - Implement ensemble methods")
        print("         - Focus on volatility prediction instead of direction")
        print("         - Consider regime-based models")
    
    print("""
    5. NEXT STEPS:
       - Implement the best model in a simple backtest
       - Test with different probability thresholds
       - Add position sizing based on model confidence
       - Monitor for model degradation over time
""")

# ============================================================================
# EXECUTION
# ============================================================================

if __name__ == "__main__":
    
    print("\nRunning model comparison experiment...\n")
    
    results, baselines = main()
    results_df = analyze_results(results, baselines)
    print_recommendations(results_df, baselines)
    
    # Save results
    results_df.to_csv('model_comparison_results.csv', index=False)
    print("\nResults saved to model_comparison_results.csv")
    
    print("\n" + "=" * 70)
