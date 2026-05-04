"""
Analyze feature importance from enhanced model
"""

import json
import pandas as pd

def analyze_features():
    """Analyze feature importance"""
    
    # Load results
    with open('enhanced_trading_system_results.json', 'r') as f:
        results = json.load(f)
    
    print("\n" + "=" * 70)
    print("ENHANCED MODEL FEATURE ANALYSIS")
    print("=" * 70)
    
    # Get feature importance
    feature_importance = results['training']['feature_importance']
    
    print(f"\nTop 15 Features by Importance:")
    print("-" * 70)
    
    for i, feat in enumerate(feature_importance):
        print(f"{i+1:2d}. {feat['feature']:<40} {feat['coefficient']:>8.4f} ({feat['direction']})")
    
    # Analyze by feature type
    print(f"\n" + "-" * 70)
    print("Feature Categories:")
    print("-" * 70)
    
    categories = {
        'Volatility-Adjusted': ['vol_adj', 'vol_regime', 'vol_expansion', 'vol_ma_ratio'],
        'Cross-Pair': ['USDJPY', 'GBPJPY', 'eur_jpy'],
        'Time-Based': ['hour_', 'day_', 'session', 'monday', 'friday'],
        'Basic Technical': ['rsi', 'macd', 'sma', 'ema', 'stoch', 'return'],
        'Interaction': ['interaction']
    }
    
    for category, patterns in categories.items():
        count = 0
        total_coeff = 0
        for feat in feature_importance:
            for pattern in patterns:
                if pattern.lower() in feat['feature'].lower():
                    count += 1
                    total_coeff += abs(feat['coefficient'])
                    break
        
        if count > 0:
            avg_coeff = total_coeff / count
            print(f"{category:<25}: {count:2d} features, avg abs coeff: {avg_coeff:.4f}")
    
    # Compare with baseline
    print(f"\n" + "-" * 70)
    print("COMPARISON WITH BASELINE MODEL:")
    print("-" * 70)
    
    baseline_results = {}
    try:
        with open('trading_system_results.json', 'r') as f:
            baseline_results = json.load(f)
    except:
        print("  No baseline results found")
        return
    
    baseline_acc = baseline_results['backtest']['win_rate'] * 100
    enhanced_acc = results['backtest']['win_rate'] * 100
    
    baseline_dir_acc = baseline_results['training']['test_metrics']['directional_accuracy'] * 100
    enhanced_dir_acc = results['training']['test_metrics']['directional_accuracy'] * 100
    
    print(f"  Directional Accuracy:")
    print(f"    Baseline:  {baseline_dir_acc:.2f}%")
    print(f"    Enhanced:  {enhanced_dir_acc:.2f}%")
    print(f"    Change:    {enhanced_dir_acc - baseline_dir_acc:+.2f}%")
    
    print(f"\n  Win Rate:")
    print(f"    Baseline:  {baseline_acc:.1f}%")
    print(f"    Enhanced:  {enhanced_acc:.1f}%")
    print(f"    Change:    {enhanced_acc - baseline_acc:+.1f}%")
    
    print(f"\n  Net Profit:")
    baseline_profit = baseline_results['backtest']['net_profit']
    enhanced_profit = results['backtest']['net_profit']
    print(f"    Baseline:  ${baseline_profit:.2f}")
    print(f"    Enhanced:  ${enhanced_profit:.2f}")
    print(f"    Change:    ${enhanced_profit - baseline_profit:+.2f}")
    
    print(f"\n  Total Trades:")
    baseline_trades = baseline_results['backtest']['total_trades']
    enhanced_trades = results['backtest']['total_trades']
    print(f"    Baseline:  {baseline_trades}")
    print(f"    Enhanced:  {enhanced_trades}")
    print(f"    Change:    {enhanced_trades - baseline_trades:+d}")
    
    print(f"\n  Signal Rate:")
    baseline_signal_rate = baseline_results['signals']['signal_rate'] * 100
    enhanced_signal_rate = results['signals']['signal_rate'] * 100
    print(f"    Baseline:  {baseline_signal_rate:.1f}%")
    print(f"    Enhanced:  {enhanced_signal_rate:.1f}%")
    print(f"    Change:    {enhanced_signal_rate - baseline_signal_rate:+.1f}%")

if __name__ == "__main__":
    analyze_features()