#!/usr/bin/env python3
"""
Economic Event Alert System

Monitors key economic data releases and sends alerts:
- GDP releases
- CPI/Inflation data
- Employment reports
- Central bank decisions
- Trade balance

No trading action - just notifications for awareness.
"""

import os
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import logging

FRED_API_KEY = os.environ.get('FRED_API_KEY', 'ceab2eb18c10c50893f0e2375df996c8')
BASE_URL = "https://api.stlouisfed.org/fred"

logger = logging.getLogger(__name__)

# Key economic indicators to monitor
ECONOMIC_EVENTS = {
    # US Indicators
    'GDP': {
        'series_id': 'GDP',
        'name': 'US GDP',
        'importance': 'HIGH',
        'frequency': 'Quarterly',
        'description': 'Gross Domestic Product - measures economic growth',
    },
    'CPI': {
        'series_id': 'CPIAUCSL',
        'name': 'US CPI (Inflation)',
        'importance': 'HIGH',
        'frequency': 'Monthly',
        'description': 'Consumer Price Index - measures inflation',
    },
    'UNRATE': {
        'series_id': 'UNRATE',
        'name': 'US Unemployment Rate',
        'importance': 'HIGH',
        'frequency': 'Monthly',
        'description': 'Unemployment rate - labor market health',
    },
    'FEDFUNDS': {
        'series_id': 'FEDFUNDS',
        'name': 'Federal Funds Rate',
        'importance': 'HIGH',
        'frequency': 'Monthly',
        'description': 'Fed policy rate - monetary policy stance',
    },
    'UMCSENT': {
        'series_id': 'UMCSENT',
        'name': 'US Consumer Sentiment',
        'importance': 'MEDIUM',
        'frequency': 'Monthly',
        'description': 'University of Michigan consumer confidence',
    },
    'INDPRO': {
        'series_id': 'INDPRO',
        'name': 'US Industrial Production',
        'importance': 'MEDIUM',
        'frequency': 'Monthly',
        'description': 'Industrial output - manufacturing health',
    },
    'HOUST': {
        'series_id': 'HOUST',
        'name': 'US Housing Starts',
        'importance': 'MEDIUM',
        'frequency': 'Monthly',
        'description': 'New housing construction - real estate sector',
    },
    'RSAFS': {
        'series_id': 'RSAFS',
        'name': 'US Retail Sales',
        'importance': 'MEDIUM',
        'frequency': 'Monthly',
        'description': 'Consumer spending - economic activity',
    },
    'T10Y2Y': {
        'series_id': 'T10Y2Y',
        'name': 'US Yield Curve (10Y-2Y)',
        'importance': 'HIGH',
        'frequency': 'Daily',
        'description': 'Yield curve spread - recession indicator',
    },
    'DEXJPUS': {
        'series_id': 'DEXJPUS',
        'name': 'USD/JPY Exchange Rate',
        'importance': 'HIGH',
        'frequency': 'Daily',
        'description': 'USD/JPY rate - JPY pairs impact',
    },
}

# Threshold for significant changes
CHANGE_THRESHOLDS = {
    'GDP': 0.5,          # 0.5% change is significant
    'CPI': 0.3,          # 0.3% change is significant
    'UNRATE': 0.2,       # 0.2% change is significant
    'FEDFUNDS': 0.25,    # 0.25% change is significant
    'UMCSENT': 2.0,      # 2 point change is significant
    'INDPRO': 0.5,       # 0.5% change is significant
    'HOUST': 5.0,        # 5% change is significant
    'RSAFS': 1.0,        # 1% change is significant
    'T10Y2Y': 0.1,       # 0.1% change is significant
    'DEXJPUS': 1.0,      # 1.0 change is significant
}


class EconomicEventAlert:
    """Economic Event Alert System"""
    
    def __init__(self, api_key: str = None):
        self.api_key = api_key or FRED_API_KEY
        self.last_values = {}
        self.last_dates = {}
        self.alerts = []
    
    def _get_series(self, series_id: str) -> Optional[pd.DataFrame]:
        """Get series data from FRED"""
        params = {
            'series_id': series_id,
            'api_key': self.api_key,
            'file_type': 'json',
        }
        
        try:
            response = requests.get(f"{BASE_URL}/series/observations", params=params)
            
            if response.status_code == 200:
                data = response.json()
                if 'observations' in data:
                    df = pd.DataFrame(data['observations'])
                    df['date'] = pd.to_datetime(df['date'])
                    df['value'] = pd.to_numeric(df['value'], errors='coerce')
                    return df[['date', 'value']].sort_values('date')
        except Exception as e:
            logger.error(f"Error fetching {series_id}: {e}")
        
        return None
    
    def _get_series_info(self, series_id: str) -> Optional[Dict]:
        """Get series metadata"""
        params = {
            'series_id': series_id,
            'api_key': self.api_key,
            'file_type': 'json',
        }
        
        try:
            response = requests.get(f"{BASE_URL}/series", params=params)
            
            if response.status_code == 200:
                data = response.json()
                if 'seriess' in data and len(data['seriess']) > 0:
                    return data['seriess'][0]
        except Exception as e:
            logger.error(f"Error fetching series info: {e}")
        
        return None
    
    def check_for_updates(self) -> List[Dict]:
        """Check all indicators for updates"""
        alerts = []
        
        for event_id, event_info in ECONOMIC_EVENTS.items():
            series_id = event_info['series_id']
            
            df = self._get_series(series_id)
            if df is None or len(df) == 0:
                continue
            
            latest = df.iloc[-1]
            latest_date = latest['date']
            latest_value = latest['value']
            
            # Check if this is a new release
            if event_id in self.last_dates:
                if latest_date > self.last_dates[event_id]:
                    # New data released!
                    prev_value = self.last_values[event_id]
                    change = latest_value - prev_value
                    pct_change = (change / prev_value * 100) if prev_value != 0 else 0
                    
                    threshold = CHANGE_THRESHOLDS.get(event_id, 0.5)
                    is_significant = abs(pct_change) >= threshold or abs(change) >= threshold
                    
                    alert = {
                        'event_id': event_id,
                        'name': event_info['name'],
                        'importance': event_info['importance'],
                        'date': latest_date,
                        'value': latest_value,
                        'prev_value': prev_value,
                        'change': change,
                        'pct_change': pct_change,
                        'is_significant': is_significant,
                        'description': event_info['description'],
                    }
                    
                    alerts.append(alert)
                    logger.info(f"[ECONOMIC ALERT] {event_info['name']}: {latest_value:.2f} ({pct_change:+.2f}%)")
            
            # Update last values
            self.last_dates[event_id] = latest_date
            self.last_values[event_id] = latest_value
        
        self.alerts.extend(alerts)
        return alerts
    
    def get_recent_releases(self, days: int = 7) -> List[Dict]:
        """Get recent economic releases"""
        releases = []
        cutoff_date = datetime.now() - timedelta(days=days)
        
        for event_id, event_info in ECONOMIC_EVENTS.items():
            series_id = event_info['series_id']
            
            df = self._get_series(series_id)
            if df is None or len(df) == 0:
                continue
            
            # Filter to recent releases
            recent = df[df['date'] >= cutoff_date]
            
            if len(recent) > 0:
                latest = recent.iloc[-1]
                prev = df[df['date'] < latest['date']].iloc[-1] if len(df) > 1 else None
                
                change = latest['value'] - prev['value'] if prev is not None else 0
                pct_change = (change / prev['value'] * 100) if prev is not None and prev['value'] != 0 else 0
                
                releases.append({
                    'event_id': event_id,
                    'name': event_info['name'],
                    'importance': event_info['importance'],
                    'date': latest['date'],
                    'value': latest['value'],
                    'prev_value': prev['value'] if prev is not None else None,
                    'change': change,
                    'pct_change': pct_change,
                    'description': event_info['description'],
                })
        
        return sorted(releases, key=lambda x: x['date'], reverse=True)
    
    def get_upcoming_releases(self) -> List[Dict]:
        """Get upcoming economic releases (estimated based on frequency)"""
        upcoming = []
        
        for event_id, event_info in ECONOMIC_EVENTS.items():
            series_id = event_info['series_id']
            
            df = self._get_series(series_id)
            if df is None or len(df) == 0:
                continue
            
            latest = df.iloc[-1]
            latest_date = latest['date']
            
            # Estimate next release date based on frequency
            if event_info['frequency'] == 'Quarterly':
                next_date = latest_date + timedelta(days=90)
            elif event_info['frequency'] == 'Monthly':
                next_date = latest_date + timedelta(days=30)
            elif event_info['frequency'] == 'Daily':
                next_date = datetime.now() + timedelta(days=1)
            else:
                next_date = latest_date + timedelta(days=30)
            
            upcoming.append({
                'event_id': event_id,
                'name': event_info['name'],
                'importance': event_info['importance'],
                'last_date': latest_date,
                'last_value': latest['value'],
                'estimated_next': next_date,
                'days_until': (next_date - datetime.now()).days,
                'description': event_info['description'],
            })
        
        return sorted(upcoming, key=lambda x: x['days_until'])
    
    def format_alert(self, alert: Dict) -> str:
        """Format alert for display"""
        importance_emoji = '🔴' if alert['importance'] == 'HIGH' else '🟡'
        change_emoji = '📈' if alert['change'] > 0 else '📉' if alert['change'] < 0 else '➡️'
        
        msg = f"""
{importance_emoji} ECONOMIC DATA RELEASE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 {alert['name']}
📅 Date: {alert['date'].strftime('%Y-%m-%d')}
💰 Value: {alert['value']:.2f}
{change_emoji} Change: {alert['change']:+.2f} ({alert['pct_change']:+.2f}%)
📝 {alert['description']}
"""
        
        if alert.get('is_significant'):
            msg += "⚠️ SIGNIFICANT CHANGE DETECTED\n"
        
        return msg
    
    def format_upcoming(self, upcoming: Dict) -> str:
        """Format upcoming release for display"""
        importance_emoji = '🔴' if upcoming['importance'] == 'HIGH' else '🟡'
        
        msg = f"""
{importance_emoji} UPCOMING RELEASE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📊 {upcoming['name']}
📅 Estimated: {upcoming['estimated_next'].strftime('%Y-%m-%d')}
⏰ Days until: {upcoming['days_until']} days
📝 {upcoming['description']}
"""
        
        return msg


def main():
    """Test economic event alerts"""
    alert_system = EconomicEventAlert()
    
    print("=" * 60)
    print("ECONOMIC EVENT ALERT SYSTEM")
    print("=" * 60)
    
    # Test 1: Recent releases
    print("\n" + "=" * 60)
    print("1. RECENT ECONOMIC RELEASES (Last 7 days)")
    print("=" * 60)
    
    recent = alert_system.get_recent_releases(7)
    for release in recent[:5]:
        print(alert_system.format_alert(release))
    
    # Test 2: Upcoming releases
    print("\n" + "=" * 60)
    print("2. UPCOMING ECONOMIC RELEASES")
    print("=" * 60)
    
    upcoming = alert_system.get_upcoming_releases()
    for event in upcoming[:5]:
        print(alert_system.format_upcoming(event))
    
    # Test 3: Check for updates
    print("\n" + "=" * 60)
    print("3. CHECKING FOR NEW RELEASES")
    print("=" * 60)
    
    # First check - initializes last values
    alert_system.check_for_updates()
    print("Initial check complete - monitoring for new releases...")
    
    # Test 4: Summary
    print("\n" + "=" * 60)
    print("4. MONITORED INDICATORS")
    print("=" * 60)
    
    for event_id, event_info in ECONOMIC_EVENTS.items():
        importance = '🔴' if event_info['importance'] == 'HIGH' else '🟡'
        print(f"{importance} {event_info['name']} ({event_info['frequency']})")
    
    print("\n" + "=" * 60)
    print("ECONOMIC ALERT SYSTEM: READY")
    print("=" * 60)


if __name__ == "__main__":
    main()
