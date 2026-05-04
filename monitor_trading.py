#!/usr/bin/env python3
"""
Trading Performance Monitor
Monitors Railway logs for:
- Trade executions
- DI trend direction changes
- Economic alerts
- Signal quality
"""

import subprocess
import time
import re
from datetime import datetime
from collections import defaultdict

class TradingMonitor:
    def __init__(self):
        self.trades = []
        self.di_history = defaultdict(list)
        self.signals = []
        self.last_check = None
        
    def get_railway_logs(self, lines=200):
        """Get latest Railway logs"""
        try:
            result = subprocess.run(
                ['railway', 'logs', '--lines', str(lines)],
                capture_output=True,
                text=True,
                timeout=30
            )
            return result.stdout
        except Exception as e:
            print(f"Error getting logs: {e}")
            return ""
    
    def parse_logs(self, logs):
        """Parse logs for relevant information"""
        lines = logs.split('\n')
        
        for line in lines:
            # Parse DI values
            di_match = re.search(r'(\w+/\w+): \[DI DEBUG\] Final \+DI=([\d.]+), -DI=([\d.]+)', line)
            if di_match:
                pair = di_match.group(1)
                plus_di = float(di_match.group(2))
                minus_di = float(di_match.group(3))
                trend = "UP" if plus_di > minus_di else "DOWN"
                
                self.di_history[pair].append({
                    'time': datetime.now(),
                    'plus_di': plus_di,
                    'minus_di': minus_di,
                    'trend': trend
                })
                
                # Check for trend change
                if len(self.di_history[pair]) > 1:
                    prev_trend = self.di_history[pair][-2]['trend']
                    if trend != prev_trend:
                        print(f"\n🔔 TREND CHANGE: {pair} {prev_trend} → {trend}")
                        print(f"   +DI: {plus_di:.2f}, -DI: {minus_di:.2f}")
            
            # Parse signals
            signal_match = re.search(r'(\w+/\w+): (ADX=[\d.]+ Regime=\w+, RSI=[\d.]+)', line)
            if signal_match:
                pair = signal_match.group(1)
                signal_info = signal_match.group(2)
                self.signals.append({
                    'time': datetime.now(),
                    'pair': pair,
                    'info': signal_info
                })
            
            # Parse trades
            if 'Position opened' in line or 'TRADE' in line:
                print(f"\n✅ TRADE: {line}")
                self.trades.append({
                    'time': datetime.now(),
                    'line': line
                })
            
            # Parse economic alerts
            if 'ECONOMIC' in line or 'Rate Differential' in line:
                print(f"\n📊 ECONOMIC: {line}")
            
            # Parse errors
            if 'ERROR' in line or 'Exception' in line:
                print(f"\n❌ ERROR: {line}")
    
    def analyze_di_accuracy(self):
        """Analyze DI trend direction accuracy"""
        print("\n" + "="*60)
        print("DI TREND DIRECTION ANALYSIS")
        print("="*60)
        
        for pair, history in self.di_history.items():
            if len(history) < 2:
                continue
            
            print(f"\n{pair}:")
            print(f"  Current: +DI={history[-1]['plus_di']:.2f}, -DI={history[-1]['minus_di']:.2f} → {history[-1]['trend']}")
            
            # Check consistency
            trends = [h['trend'] for h in history[-5:]]
            if len(set(trends)) == 1:
                print(f"  ✅ Consistent trend over last {len(trends)} checks")
            else:
                print(f"  ⚠️  Trend changed {len(set(trends))-1} times in last {len(trends)} checks")
    
    def analyze_signal_quality(self):
        """Analyze signal quality"""
        print("\n" + "="*60)
        print("SIGNAL QUALITY ANALYSIS")
        print("="*60)
        
        recent_signals = [s for s in self.signals if (datetime.now() - s['time']).total_seconds() < 3600]
        
        if not recent_signals:
            print("\nNo signals in the last hour")
            return
        
        # Group by pair
        by_pair = defaultdict(list)
        for s in recent_signals:
            by_pair[s['pair']].append(s)
        
        for pair, signals in by_pair.items():
            print(f"\n{pair}:")
            for s in signals[-3:]:  # Last 3 signals
                print(f"  {s['time'].strftime('%H:%M:%S')}: {s['info']}")
    
    def run(self, interval=60):
        """Run monitoring loop"""
        print("="*60)
        print("TRADING PERFORMANCE MONITOR")
        print("="*60)
        print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Check interval: {interval} seconds")
        print("="*60)
        
        while True:
            try:
                print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Checking logs...")
                
                logs = self.get_railway_logs()
                self.parse_logs(logs)
                
                # Analyze every 5 minutes
                if self.last_check and (datetime.now() - self.last_check).total_seconds() >= 300:
                    self.analyze_di_accuracy()
                    self.analyze_signal_quality()
                    self.last_check = datetime.now()
                elif not self.last_check:
                    self.last_check = datetime.now()
                
                time.sleep(interval)
                
            except KeyboardInterrupt:
                print("\n\nMonitor stopped by user")
                self.analyze_di_accuracy()
                self.analyze_signal_quality()
                break
            except Exception as e:
                print(f"Error: {e}")
                time.sleep(interval)

if __name__ == "__main__":
    monitor = TradingMonitor()
    monitor.run(interval=60)
