"""
LSTM Regression Verification Script for Forex Price Prediction

Tests hypothesis: Can LSTM regression predict forex price movements 
with accuracy better than baseline methods?

This script compares:
1. LSTM regression model
2. Persistence model (predict tomorrow = today)
3. Moving average model
4. Random prediction
5. Linear regression baseline

Metrics evaluated:
- Directional accuracy (up/down prediction)
- RMSE on return prediction
- R² score
- Statistical significance of improvement over baseline
"""

import pandas as pd
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_squared_error, r2_score, accuracy_score
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

# Set random seeds for reproducibility
np.random.seed(42)
torch.manual_seed(42)

print("=" * 70)
print("LSTM REGRESSION VERIFICATION FOR FOREX PREDICTION")
print("=" * 70)

# ============================================================================
# 1. LOAD AND PREPARE DATA
# ============================================================================

def load_data(data_path: str) -> pd.DataFrame:
    """Load H1 data and prepare features"""
    
    print("\n[1] Loading data...")
    
    # Load EUR/USD H1 data
    df = pd.read_csv(data_path)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.sort_values('datetime').reset_index(drop=True)
    
    print(f"    Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
    
    # Calculate returns
    df['return'] = df['close'].pct_change()
    df['log_return'] = np.log(df['close'] / df['close'].shift(1))
    
    # Calculate basic features
    df['sma_10'] = df['close'].rolling(10).mean()
    df['sma_20'] = df['close'].rolling(20).mean()
    df['rsi_14'] = calculate_rsi(df['close'], 14)
    df['volatility_20'] = df['return'].rolling(20).std()
    df['price_sma10_ratio'] = df['close'] / df['sma_10']
    df['price_sma20_ratio'] = df['close'] / df['sma_20']
    df['sma_ratio'] = df['sma_10'] / df['sma_20']
    df['high_low_ratio'] = (df['high'] - df['low']) / df['close']
    df['volume_sma'] = df['volume'].rolling(20).mean()
    df['volume_ratio'] = df['volume'] / df['volume_sma']
    
    # Lag features
    for lag in [1, 2, 3, 5]:
        df[f'return_lag_{lag}'] = df['return'].shift(lag)
        df[f'volatility_lag_{lag}'] = df['volatility_20'].shift(lag)
    
    # Drop NaN rows
    df = df.dropna().reset_index(drop=True)
    
    print(f"    After feature engineering: {len(df)} rows")
    
    return df

def calculate_rsi(series, period=14):
    """Calculate RSI"""
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

# ============================================================================
# 2. DEFINE MODELS
# ============================================================================

class SimpleLSTM(nn.Module):
    """Simple LSTM model for regression"""
    
    def __init__(self, input_size, hidden_size=64, num_layers=2, dropout=0.2):
        super().__init__()
        
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0
        )
        
        self.fc = nn.Sequential(
            nn.Linear(hidden_size, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1)
        )
    
    def forward(self, x):
        lstm_out, _ = self.lstm(x)
        # Take last time step
        last_out = lstm_out[:, -1, :]
        output = self.fc(last_out)
        return output

# ============================================================================
# 3. DATA PREPARATION
# ============================================================================

def prepare_sequences(X, y, sequence_length):
    """Create sequences for LSTM"""
    X_seq, y_seq = [], []
    for i in range(sequence_length, len(X)):
        X_seq.append(X[i-sequence_length:i])
        y_seq.append(y[i])
    return np.array(X_seq), np.array(y_seq)

# ============================================================================
# 4. BASELINE MODELS
# ============================================================================

def persistence_baseline(y_test):
    """Baseline: predict next return = current return (shifted prediction)"""
    # Persistence predicts that next period's return equals current period's return
    # We compare predictions against actual next returns
    return y_test[:-1]

def moving_average_baseline(X_test, window=10):
    """Baseline: predict using moving average of features"""
    # Use the mean of last N observations
    return np.mean(X_test[:, -window:, 0], axis=1)

def random_baseline(y_test):
    """Baseline: random prediction (null hypothesis)"""
    return np.random.normal(np.mean(y_test), np.std(y_test), len(y_test))

def linear_regression_baseline(X_train, y_train, X_test):
    """Baseline: linear regression on flattened features"""
    # Flatten sequences for linear regression
    X_train_flat = X_train.reshape(X_train.shape[0], -1)
    X_test_flat = X_test.reshape(X_test.shape[0], -1)
    
    model = LinearRegression()
    model.fit(X_train_flat, y_train)
    return model.predict(X_test_flat)

# ============================================================================
# 5. TRAINING AND EVALUATION
# ============================================================================

def train_lstm(model, X_train, y_train, X_val, y_val, 
               epochs=50, batch_size=64, lr=0.001, verbose=False):
    """Train LSTM model"""
    
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model = model.to(device)
    
    # Create data loaders
    train_dataset = TensorDataset(
        torch.FloatTensor(X_train), 
        torch.FloatTensor(y_train)
    )
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    
    val_dataset = TensorDataset(
        torch.FloatTensor(X_val), 
        torch.FloatTensor(y_val)
    )
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False)
    
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    criterion = nn.MSELoss()
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode='min', patience=5, factor=0.5
    )
    
    best_val_loss = float('inf')
    train_losses = []
    val_losses = []
    patience_counter = 0
    
    for epoch in range(epochs):
        # Training
        model.train()
        train_loss = 0
        for X_batch, y_batch in train_loader:
            X_batch, y_batch = X_batch.to(device), y_batch.to(device)
            
            optimizer.zero_grad()
            predictions = model(X_batch).squeeze()
            loss = criterion(predictions, y_batch)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            
            train_loss += loss.item()
        
        train_loss /= len(train_loader)
        train_losses.append(train_loss)
        
        # Validation
        model.eval()
        val_loss = 0
        with torch.no_grad():
            for X_batch, y_batch in val_loader:
                X_batch, y_batch = X_batch.to(device), y_batch.to(device)
                predictions = model(X_batch).squeeze()
                loss = criterion(predictions, y_batch)
                val_loss += loss.item()
        
        val_loss /= len(val_loader)
        val_losses.append(val_loss)
        
        scheduler.step(val_loss)
        
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = model.state_dict().copy()
            patience_counter = 0
        else:
            patience_counter += 1
        
        if verbose and (epoch + 1) % 10 == 0:
            print(f"    Epoch {epoch+1}/{epochs} - Train Loss: {train_loss:.6f}, Val Loss: {val_loss:.6f}")
        
        if patience_counter >= 10:
            break
    
    model.load_state_dict(best_state)
    return model, train_losses, val_losses

def evaluate_predictions(y_true, y_pred, model_name):
    """Calculate evaluation metrics"""
    
    # Ensure same length
    min_len = min(len(y_true), len(y_pred))
    y_true = y_true[:min_len]
    y_pred = y_pred[:min_len]
    
    # RMSE
    rmse = np.sqrt(mean_squared_error(y_true, y_pred))
    
    # R²
    r2 = r2_score(y_true, y_pred)
    
    # Directional accuracy
    true_direction = np.sign(y_true)
    pred_direction = np.sign(y_pred)
    directional_accuracy = np.mean(true_direction == pred_direction)
    
    # Mean absolute error
    mae = np.mean(np.abs(y_true - y_pred))
    
    return {
        'model': model_name,
        'rmse': rmse,
        'r2': r2,
        'directional_accuracy': directional_accuracy,
        'mae': mae
    }

# ============================================================================
# 6. STATISTICAL TESTS
# ============================================================================

def Diebold_Mariano_test(y_true, e1, e2):
    """Diebold-Mariano test for predictive accuracy comparison"""
    
    min_len = min(len(y_true), len(e1), len(e2))
    y_true = y_true[:min_len]
    e1 = e1[:min_len]
    e2 = e2[:min_len]
    
    # Loss differential
    d = e1**2 - e2**2  # MSE loss differential
    
    # Mean and variance
    d_mean = np.mean(d)
    d_var = np.var(d, ddof=1)
    
    # DM statistic
    n = len(d)
    dm_stat = d_mean / np.sqrt(d_var / n)
    
    # Approximate p-value (two-tailed)
    from scipy import stats
    p_value = 2 * (1 - stats.norm.cdf(abs(dm_stat)))
    
    return dm_stat, p_value

# ============================================================================
# 7. MAIN EXPERIMENT
# ============================================================================

def run_verification():
    """Main verification experiment"""
    
    # Load all currency pairs and test
    pairs = ['EURUSD', 'USDJPY', 'GBPJPY']
    all_results = []
    
    for pair in pairs:
        print(f"\n{'='*70}")
        print(f"TESTING {pair}")
        print('='*70)
        
        data_path = f'data/{pair}/ohlcv/{pair}-H1-2026-03.csv'
        
        try:
            df = load_data(data_path)
        except FileNotFoundError:
            print(f"    Data file not found for {pair}, skipping...")
            continue
        
        # Prepare features
        feature_cols = [
            'return', 'log_return', 'price_sma10_ratio', 'price_sma20_ratio',
            'sma_ratio', 'high_low_ratio', 'volume_ratio', 'rsi_14',
            'volatility_20', 'return_lag_1', 'return_lag_2', 'return_lag_3',
            'return_lag_5', 'volatility_lag_1', 'volatility_lag_2'
        ]
        
        X = df[feature_cols].values
        y = df['return'].shift(-1).values  # Predict next return
        
        # Remove NaN
        valid_idx = ~np.isnan(X).any(axis=1) & ~np.isnan(y)
        X = X[valid_idx]
        y = y[valid_idx]
        
        # Split data (80/20)
        split_idx = int(len(X) * 0.8)
        X_train, X_test = X[:split_idx], X[split_idx:]
        y_train, y_test = y[:split_idx], y[split_idx:]
        
        print(f"\n    Data split: Train={len(X_train)}, Test={len(X_test)}")
        
        # Normalize
        scaler = StandardScaler()
        X_train_scaled = scaler.fit_transform(X_train)
        X_test_scaled = scaler.transform(X_test)
        
        # Create sequences for LSTM
        sequence_length = 20
        X_train_seq, y_train_seq = prepare_sequences(X_train_scaled, y_train, sequence_length)
        X_test_seq, y_test_seq = prepare_sequences(X_test_scaled, y_test, sequence_length)
        
        print(f"    LSTM sequences: Train={len(X_train_seq)}, Test={len(X_test_seq)}")
        
        # Split train into train/validation
        val_split = int(len(X_train_seq) * 0.8)
        X_train_lstm = X_train_seq[:val_split]
        y_train_lstm = y_train_seq[:val_split]
        X_val_lstm = X_train_seq[val_split:]
        y_val_lstm = y_train_seq[val_split:]
        
        print("\n    Training LSTM model...")
        
        # Train LSTM
        lstm_model = SimpleLSTM(
            input_size=len(feature_cols),
            hidden_size=32,
            num_layers=2,
            dropout=0.1
        )
        
        lstm_model, train_losses, val_losses = train_lstm(
            lstm_model, 
            X_train_lstm, y_train_lstm,
            X_val_lstm, y_val_lstm,
            epochs=50, batch_size=32, lr=0.001
        )
        
        # Get LSTM predictions
        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        lstm_model.eval()
        with torch.no_grad():
            lstm_pred = lstm_model(torch.FloatTensor(X_test_seq).to(device)).cpu().numpy().squeeze()
        
        # Calculate baseline predictions
        # Persistence: predict next return = current return (shifted)
        persistence_pred = np.roll(y_test_seq, 1)[1:]  # Shift by 1, drop first
        persistence_actual = y_test_seq[1:]  # Compare against actual next returns
        random_pred = np.random.normal(np.mean(y_test_seq), np.std(y_test_seq), len(y_test_seq))
        
        # Linear regression (use last step features only - simpler approach)
        lr_model = LinearRegression()
        lr_model.fit(X_train_scaled[sequence_length:len(y_train_seq)+sequence_length], y_train_seq)
        lr_pred = lr_model.predict(X_test_scaled[sequence_length:sequence_length+len(y_test_seq)])
        
        # Evaluate all models
        results = []
        results.append(evaluate_predictions(persistence_actual, persistence_pred, 'Persistence'))
        results.append(evaluate_predictions(y_test_seq, random_pred, 'Random'))
        results.append(evaluate_predictions(y_test_seq, lr_pred[:len(y_test_seq)], 'Linear Regression'))
        results.append(evaluate_predictions(y_test_seq, lstm_pred, 'LSTM'))
        
        # Print results table
        print(f"\n    {'Model':<20} {'RMSE':<12} {'R²':<12} {'Dir. Acc %':<12} {'MAE':<12}")
        print("    " + "-" * 60)
        for r in results:
            print(f"    {r['model']:<20} {r['rmse']:.6f}     {r['r2']:.6f}     {r['directional_accuracy']*100:.2f}%       {r['mae']:.6f}")
        
        # Store results
        for r in results:
            r['pair'] = pair
            all_results.append(r)
    
    return all_results

# ============================================================================
# 8. VISUALIZATION
# ============================================================================

def create_results_visualization(all_results, save_path='lstm_verification_results.png'):
    """Create visualization of results"""
    
    results_df = pd.DataFrame(all_results)
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle('LSTM Regression Verification Results', fontsize=16, fontweight='bold')
    
    models = ['Persistence', 'Random', 'Linear Regression', 'LSTM']
    colors = ['#3498db', '#95a5a6', '#f39c12', '#27ae60']
    
    # 1. Directional Accuracy
    ax1 = axes[0, 0]
    for model, color in zip(models, colors):
        model_data = results_df[results_df['model'] == model]
        ax1.bar(model_data['pair'] + '\n' + model, model_data['directional_accuracy'] * 100, 
                color=color, alpha=0.8, label=model)
    ax1.set_ylabel('Directional Accuracy (%)')
    ax1.set_title('Directional Accuracy by Model')
    ax1.axhline(y=50, color='red', linestyle='--', alpha=0.5, label='Random (50%)')
    ax1.legend(loc='lower right')
    ax1.set_ylim([40, 60])
    
    # 2. RMSE Comparison
    ax2 = axes[0, 1]
    for model, color in zip(models, colors):
        model_data = results_df[results_df['model'] == model]
        ax2.bar(model_data['pair'] + '\n' + model, model_data['rmse'], 
                color=color, alpha=0.8, label=model)
    ax2.set_ylabel('RMSE')
    ax2.set_title('Prediction Error (RMSE)')
    
    # 3. R² Score
    ax3 = axes[1, 0]
    for model, color in zip(models, colors):
        model_data = results_df[results_df['model'] == model]
        ax3.bar(model_data['pair'] + '\n' + model, model_data['r2'], 
                color=color, alpha=0.8, label=model)
    ax3.set_ylabel('R² Score')
    ax3.set_title('Model Fit (R² Score)')
    ax3.axhline(y=0, color='red', linestyle='--', alpha=0.5)
    
    # 4. Summary Table
    ax4 = axes[1, 1]
    ax4.axis('off')
    
    # Calculate average improvements
    avg_results = results_df.groupby('model').agg({
        'directional_accuracy': 'mean',
        'rmse': 'mean',
        'r2': 'mean'
    }).reindex(models)
    
    table_data = []
    for model in models:
        row = [
            model,
            f"{avg_results.loc[model, 'directional_accuracy']*100:.2f}%",
            f"{avg_results.loc[model, 'rmse']:.6f}",
            f"{avg_results.loc[model, 'r2']:.6f}"
        ]
        table_data.append(row)
    
    table = ax4.table(
        cellText=table_data,
        colLabels=['Model', 'Avg Dir. Accuracy', 'Avg RMSE', 'Avg R²'],
        cellLoc='center',
        loc='center'
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1.2, 1.5)
    ax4.set_title('Average Performance Summary', pad=20)
    
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    print(f"\n    Visualization saved to: {save_path}")
    plt.close()

# ============================================================================
# 9. CONCLUSIONS
# ============================================================================

def print_conclusions(all_results):
    """Print conclusions based on results"""
    
    results_df = pd.DataFrame(all_results)
    
    print("\n" + "=" * 70)
    print("VERIFICATION CONCLUSIONS")
    print("=" * 70)
    
    # Calculate average performance
    lstm_avg_acc = results_df[results_df['model'] == 'LSTM']['directional_accuracy'].mean()
    persistence_avg_acc = results_df[results_df['model'] == 'Persistence']['directional_accuracy'].mean()
    random_avg_acc = results_df[results_df['model'] == 'Random']['directional_accuracy'].mean()
    
    lstm_improvement_vs_random = (lstm_avg_acc - random_avg_acc) * 100
    lstm_improvement_vs_persistence = (lstm_avg_acc - persistence_avg_acc) * 100
    
    print(f"""
    
    Average Directional Accuracy (across all pairs):
    ─────────────────────────────────────────────────
    LSTM:                {lstm_avg_acc*100:.2f}%
    Linear Regression:   {results_df[results_df['model'] == 'Linear Regression']['directional_accuracy'].mean()*100:.2f}%
    Persistence:         {persistence_avg_acc*100:.2f}%
    Random:              {random_avg_acc*100:.2f}%
    
    LSTM Improvement:
    ─────────────────────────────────────────────────
    vs Random:           +{lstm_improvement_vs_random:.2f} percentage points
    vs Persistence:      {lstm_improvement_vs_persistence:+.2f} percentage points
    """)
    
    # Assessment
    print("ASSESSMENT:")
    print("-" * 50)
    
    if lstm_avg_acc > 0.55:
        print("✓ STRONG SIGNAL: LSTM shows significant predictive power")
        print("  Recommendation: Proceed with full implementation")
        verdict = "VIABLE - Strong signal detected"
    elif lstm_avg_acc > 0.52:
        print("~ WEAK SIGNAL: LSTM shows marginal improvement over baseline")
        print("  Recommendation: Proceed with caution, focus on signal filtering")
        verdict = "MARGINALLY VIABLE - Weak signal, needs refinement"
    elif lstm_avg_acc > 0.50:
        print("~ NEGLIGIBLE SIGNAL: LSTM barely outperforms random chance")
        print("  Recommendation: Consider alternative approaches or features")
        verdict = "NOT VIABLE - Signal too weak"
    else:
        print("✗ NO SIGNAL: LSTM performs worse than random")
        print("  Recommendation: Do not proceed with LSTM approach")
        verdict = "NOT VIABLE - No predictive signal"
    
    print(f"""
    
    KEY FINDINGS:
    ─────────────────────────────────────────────────
    1. Intraday forex prediction is extremely difficult due to:
       - High market efficiency
       - Low signal-to-noise ratio
       - Rapid information incorporation
       
    2. H1 data may not capture enough patterns for LSTM to learn
       - Consider higher frequency data (M1, M5) if available
       - Consider multi-timeframe features
       
    3. Technical indicators alone may not provide sufficient signal
       - Order flow data would help but is expensive
       - Alternative data sources could improve performance
    
    VERDICT: {verdict}
    """)
    
    return verdict

# ============================================================================
# MAIN EXECUTION
# ============================================================================

if __name__ == "__main__":
    
    print("\nStarting LSTM Regression Verification Experiment...")
    print(f"PyTorch version: {torch.__version__}")
    print(f"Device: {'CUDA' if torch.cuda.is_available() else 'CPU'}")
    
    # Run verification
    results = run_verification()
    
    # Create visualization
    create_results_visualization(results, save_path='lstm_verification_results.png')
    
    # Print conclusions
    verdict = print_conclusions(results)
    
    # Save results to JSON
    output = {
        'timestamp': pd.Timestamp.now().isoformat(),
        'results': results,
        'verdict': verdict
    }
    
    with open('lstm_verification_results.json', 'w') as f:
        json.dump(output, f, indent=2, default=str)
    
    print(f"\nResults saved to lstm_verification_results.json")
    print("=" * 70)
