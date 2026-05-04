#!/usr/bin/env python3
"""
PHASE 2: Random Forest ML Model for Reversal Prediction

Predicts: After RSI extreme + candlestick pattern, will price move +10 pips before -10 pips?

Model: Random Forest (interpretable, feature importance, robust)
Validation: Strict walk-forward (3-year train, 1-year test, 13 periods)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix
from sklearn.model_selection import TimeSeriesSplit
import warnings
warnings.filterwarnings('ignore')

# Load Phase 1 features
print("=" * 80)
print("PHASE 2: Random Forest ML Model for Reversal Prediction")
print("=" * 80)

feature_path = Path("results/phase1_reversal_features.csv")
if not feature_path.exists():
    print(f"ERROR: {feature_path} not found. Run Phase 1 first.")
    exit(1)

df = pd.read_csv(feature_path)
print(f"\nLoaded {len(df)} signals from {df['pair'].nunique()} pairs")
print(f"Date range: {df['time'].min()} to {df['time'].max()}")
print(f"Overall reversal rate: {df['reversal_hit'].mean()*100:.1f}%")

# ============================================================================
# FEATURE ENGINEERING
# ============================================================================

print(f"\n{'='*80}")
print("FEATURE ENGINEERING")
print(f"{'='*80}")

# Select features for ML
feature_cols = [
    'is_long',
    'rsi_h4',
    'rsi_slope_3',
    'rsi_slope_5',
    'consec_bars',
    'atr_value',
    'atr_percentile',
    'dxy_vs_sma',
    'pattern_count',
    'has_hammer',
    'has_engulfing',
    'has_pin_bar',
    'has_doji',
    'has_morning_star',
    'has_outside_bar',
    'wick_ratio',
    'body_ratio',
    'h1_volume_ratio',
    'm30_pattern_count',
]

# Add interaction features
df['rsi_extreme'] = np.where(df['is_long'] == 1, 30 - df['rsi_h4'], df['rsi_h4'] - 70)
df['atr_x_consec'] = df['atr_percentile'] * df['consec_bars']
df['vol_x_pattern'] = df['h1_volume_ratio'] * df['pattern_count']
df['rsi_x_vol'] = df['rsi_h4'] * df['h1_volume_ratio']

feature_cols_extended = feature_cols + ['rsi_extreme', 'atr_x_consec', 'vol_x_pattern', 'rsi_x_vol']

X = df[feature_cols_extended].values
y = df['reversal_hit'].values
times = pd.to_datetime(df['time']).values

print(f"\nFeatures: {len(feature_cols_extended)}")
print(f"Samples: {len(df)}")
print(f"Positive class (reversal): {y.sum()} ({y.mean()*100:.1f}%)")
print(f"Negative class (no reversal): {(~y.astype(bool)).sum()} ({(1-y.mean())*100:.1f}%)")

# ============================================================================
# WALK-FORWARD VALIDATION
# ============================================================================

print(f"\n{'='*80}")
print("WALK-FORWARD VALIDATION (3-year train, 1-year test)")
print(f"{'='*80}")

# Sort by time
sort_idx = np.argsort(times)
X_sorted = X[sort_idx]
y_sorted = y[sort_idx]
times_sorted = times[sort_idx]

# Split into yearly periods
n_years = 16
bars_per_year = len(X_sorted) // n_years

wf_results = []
all_predictions = np.zeros(len(X_sorted))
all_probabilities = np.zeros(len(X_sorted))

for year in range(3, n_years):  # Start from year 3 (need 3 years of training data)
    train_end = year * bars_per_year
    test_end = (year + 1) * bars_per_year

    X_train = X_sorted[:train_end]
    y_train = y_sorted[:train_end]
    X_test = X_sorted[train_end:test_end]
    y_test = y_sorted[train_end:test_end]

    if len(X_test) == 0 or y_test.sum() == 0:
        continue

    # Train Random Forest
    rf = RandomForestClassifier(
        n_estimators=200,
        max_depth=8,
        min_samples_split=20,
        min_samples_leaf=10,
        class_weight='balanced',
        random_state=42,
        n_jobs=-1
    )
    rf.fit(X_train, y_train)

    # Predict
    y_pred = rf.predict(X_test)
    y_prob = rf.predict_proba(X_test)[:, 1]

    all_predictions[train_end:test_end] = y_pred
    all_probabilities[train_end:test_end] = y_prob

    # Metrics
    acc = accuracy_score(y_test, y_pred)
    prec = precision_score(y_test, y_pred, zero_division=0)
    rec = recall_score(y_test, y_pred, zero_division=0)
    f1 = f1_score(y_test, y_pred, zero_division=0)
    auc = roc_auc_score(y_test, y_prob) if len(np.unique(y_test)) > 1 else 0.5

    # Simulated trading metrics
    # Only take trades where model predicts reversal (y_pred == 1)
    predicted_trades = y_pred == 1
    if predicted_trades.sum() > 0:
        trade_wr = y_test[predicted_trades].mean() * 100
        n_trades = predicted_trades.sum()
    else:
        trade_wr = 0
        n_trades = 0

    # Baseline (no filter)
    baseline_wr = y_test.mean() * 100

    wf_results.append({
        'year': year,
        'train_samples': len(X_train),
        'test_samples': len(X_test),
        'accuracy': acc,
        'precision': prec,
        'recall': rec,
        'f1': f1,
        'auc': auc,
        'baseline_wr': baseline_wr,
        'model_wr': trade_wr,
        'n_predicted_trades': n_trades,
        'n_total_signals': len(X_test),
    })

    print(f"\n  Year {year}: Acc={acc:.3f} | AUC={auc:.3f} | F1={f1:.3f}")
    print(f"    Baseline WR: {baseline_wr:.1f}% | Model WR (predicted): {trade_wr:.1f}% | Trades: {n_trades}/{len(X_test)}")

# Overall metrics
print(f"\n{'='*80}")
print("OVERALL WALK-FORWARD RESULTS")
print(f"{'='*80}")

overall_acc = accuracy_score(y_sorted, all_predictions)
overall_auc = roc_auc_score(y_sorted, all_probabilities)

# Overall trading metrics
predicted_mask = all_predictions == 1
if predicted_mask.sum() > 0:
    overall_model_wr = y_sorted[predicted_mask].mean() * 100
    overall_n_trades = predicted_mask.sum()
else:
    overall_model_wr = 0
    overall_n_trades = 0

overall_baseline_wr = y_sorted.mean() * 100

print(f"\n  Overall Accuracy: {overall_acc:.3f}")
print(f"  Overall AUC: {overall_auc:.3f}")
print(f"  Baseline WR: {overall_baseline_wr:.1f}%")
print(f"  Model WR (predicted signals): {overall_model_wr:.1f}%")
print(f"  Total predicted trades: {overall_n_trades}/{len(y_sorted)}")

# Confusion matrix
cm = confusion_matrix(y_sorted, all_predictions)
print(f"\n  Confusion Matrix:")
print(f"    TN={cm[0,0]:5d}  FP={cm[0,1]:5d}")
print(f"    FN={cm[1,0]:5d}  TP={cm[1,1]:5d}")

# ============================================================================
# FEATURE IMPORTANCE
# ============================================================================

print(f"\n{'='*80}")
print("FEATURE IMPORTANCE (Random Forest)")
print(f"{'='*80}")

# Train on all data for feature importance
rf_full = RandomForestClassifier(
    n_estimators=200,
    max_depth=8,
    min_samples_split=20,
    min_samples_leaf=10,
    class_weight='balanced',
    random_state=42,
    n_jobs=-1
)
rf_full.fit(X, y)

importances = rf_full.feature_importances_
feature_importance_df = pd.DataFrame({
    'feature': feature_cols_extended,
    'importance': importances
}).sort_values('importance', ascending=False)

print(f"\n  {'Feature':25s} | {'Importance':>10s}")
print(f"  {'-'*40}")
for _, row in feature_importance_df.iterrows():
    bar = '█' * int(row['importance'] * 50)
    print(f"  {row['feature']:25s} | {row['importance']:10.4f} {bar}")

# ============================================================================
# MODEL COMPARISON
# ============================================================================

print(f"\n{'='*80}")
print("MODEL COMPARISON (Walk-Forward)")
print(f"{'='*80}")

models = {
    'Random Forest': RandomForestClassifier(n_estimators=200, max_depth=8, min_samples_split=20, min_samples_leaf=10, class_weight='balanced', random_state=42, n_jobs=-1),
    'Gradient Boost': GradientBoostingClassifier(n_estimators=100, max_depth=4, learning_rate=0.1, random_state=42),
    'Logistic Reg': LogisticRegression(class_weight='balanced', max_iter=1000, random_state=42),
}

model_results = {}

for name, model in models.items():
    wf_preds = np.zeros(len(X_sorted))
    wf_probs = np.zeros(len(X_sorted))

    for year in range(3, n_years):
        train_end = year * bars_per_year
        test_end = (year + 1) * bars_per_year

        X_train = X_sorted[:train_end]
        y_train = y_sorted[:train_end]
        X_test = X_sorted[train_end:test_end]
        y_test = y_sorted[train_end:test_end]

        if len(X_test) == 0:
            continue

        model.fit(X_train, y_train)
        wf_preds[train_end:test_end] = model.predict(X_test)
        wf_probs[train_end:test_end] = model.predict_proba(X_test)[:, 1]

    acc = accuracy_score(y_sorted, wf_preds)
    auc = roc_auc_score(y_sorted, wf_probs)
    pred_mask = wf_preds == 1
    model_wr = y_sorted[pred_mask].mean() * 100 if pred_mask.sum() > 0 else 0
    n_trades = pred_mask.sum()

    model_results[name] = {
        'accuracy': acc,
        'auc': auc,
        'model_wr': model_wr,
        'n_trades': int(n_trades),
    }

    print(f"\n  {name:20s}: Acc={acc:.3f} | AUC={auc:.3f} | Model WR={model_wr:.1f}% | Trades={n_trades}")

# ============================================================================
# THRESHOLD OPTIMIZATION
# ============================================================================

print(f"\n{'='*80}")
print("THRESHOLD OPTIMIZATION (What probability threshold maximizes WR?)")
print(f"{'='*80}")

best_threshold = 0.5
best_wr = 0
best_n = 0

for threshold in np.arange(0.3, 0.8, 0.05):
    mask = all_probabilities >= threshold
    if mask.sum() > 50:
        wr = y_sorted[mask].mean() * 100
        n = mask.sum()
        print(f"  Threshold {threshold:.2f}: WR={wr:.1f}% | Trades={n} | Coverage={n/len(y_sorted)*100:.1f}%")
        if wr > best_wr and n > 100:
            best_wr = wr
            best_threshold = threshold
            best_n = n

print(f"\n  Best threshold: {best_threshold:.2f}")
print(f"  WR at best threshold: {best_wr:.1f}%")
print(f"  Trades at best threshold: {best_n}")

# ============================================================================
# SAVE RESULTS
# ============================================================================

out_path = Path("results/phase2_ml_results.json")
out_path.parent.mkdir(parents=True, exist_ok=True)

results = {
    'overall': {
        'accuracy': float(overall_acc),
        'auc': float(overall_auc),
        'baseline_wr': float(overall_baseline_wr),
        'model_wr': float(overall_model_wr),
        'n_predicted_trades': int(overall_n_trades),
        'total_signals': int(len(y_sorted)),
    },
    'walk_forward': wf_results,
    'feature_importance': feature_importance_df.to_dict('records'),
    'model_comparison': model_results,
    'best_threshold': float(best_threshold),
    'best_wr': float(best_wr),
    'best_n_trades': int(best_n),
}

with open(out_path, 'w') as f:
    json.dump(results, f, indent=2, default=lambda x: int(x) if isinstance(x, (np.integer,)) else float(x) if isinstance(x, (np.floating,)) else str(x))

print(f"\nResults saved to: {out_path}")
print(f"\nPhase 2 complete.")
