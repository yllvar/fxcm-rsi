#!/usr/bin/env python3
"""
FRED Economic Data Integration for Trading Strategy

Provides access to:
- Exchange rates (USD/JPY, USD/EUR, USD/GBP)
- Interest rates (Fed Funds, Treasury yields)
- Economic indicators (GDP, CPI, Unemployment)
- Dollar Index
"""

import os
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, Dict, List

FRED_API_KEY = os.environ.get('FRED_API_KEY', 'ceab2eb18c10c50893f0e2375df996c8')
BASE_URL = "https://api.stlouisfed.org/fred"

# Predefined series for forex trading
FOREX_SERIES = {
    'USDJPY': 'DEXJPUS',
    'USDEUR': 'DEXUSEU',
    'USDGBP': 'DEXUSUK',
    'USDAUD': 'DEXUSAL',
    'USDCAD': 'DEXCAUS',
    'USDCHF': 'DEXSZUS',
}

INTEREST_RATE_SERIES = {
    'FEDFUNDS': 'Federal Funds Rate',
    'GS10': '10-Year Treasury',
    'GS2': '2-Year Treasury',
    'T10Y2Y': 'Yield Curve Spread',
    'GS3M': '3-Month Treasury',
}

ECONOMIC_INDICATORS = {
    'GDP': 'Gross Domestic Product',
    'CPIAUCSL': 'Consumer Price Index',
    'UNRATE': 'Unemployment Rate',
    'UMCSENT': 'Consumer Sentiment',
    'INDPRO': 'Industrial Production',
    'HOUST': 'Housing Starts',
    'RSAFS': 'Retail Sales',
}

DOLLAR_INDEX = {
    'DTWEXBGS': 'Nominal Broad Dollar Index',
    'DTWEXEXS': 'Nominal Major Currencies Dollar Index',
}


class FREDEconomicData:
    """FRED Economic Data Provider"""
    
    def __init__(self, api_key: str = None):
        self.api_key = api_key or FRED_API_KEY
        self.cache = {}
        self.cache_time = {}
        self.cache_duration = 3600  # 1 hour cache
    
    def _get_series(self, series_id: str, observation_start: str = None, 
                    observation_end: str = None) -> Optional[pd.DataFrame]:
        """Get time series data from FRED with caching"""
        
        cache_key = f"{series_id}_{observation_start}_{observation_end}"
        
        if cache_key in self.cache:
            if datetime.now().timestamp() - self.cache_time.get(cache_key, 0) < self.cache_duration:
                return self.cache[cache_key]
        
        params = {
            'series_id': series_id,
            'api_key': self.api_key,
            'file_type': 'json',
        }
        
        if observation_start:
            params['observation_start'] = observation_start
        if observation_end:
            params['observation_end'] = observation_end
        
        try:
            response = requests.get(f"{BASE_URL}/series/observations", params=params)
            
            if response.status_code == 200:
                data = response.json()
                if 'observations' in data:
                    df = pd.DataFrame(data['observations'])
                    df['date'] = pd.to_datetime(df['date'])
                    df['value'] = pd.to_numeric(df['value'], errors='coerce')
                    df = df[['date', 'value']].set_index('date')
                    
                    self.cache[cache_key] = df
                    self.cache_time[cache_key] = datetime.now().timestamp()
                    
                    return df
        except Exception as e:
            print(f"Error fetching {series_id}: {e}")
        
        return None
    
    def get_exchange_rate(self, pair: str, days: int = 30) -> Optional[pd.DataFrame]:
        """Get exchange rate data"""
        series_id = FOREX_SERIES.get(pair.upper())
        if not series_id:
            return None
        
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        
        return self._get_series(series_id, start_date, end_date)
    
    def get_interest_rate(self, rate_type: str, days: int = 30) -> Optional[pd.DataFrame]:
        """Get interest rate data"""
        series_id = rate_type.upper()
        if series_id not in INTEREST_RATE_SERIES:
            return None
        
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        
        return self._get_series(series_id, start_date, end_date)
    
    def get_economic_indicator(self, indicator: str, months: int = 12) -> Optional[pd.DataFrame]:
        """Get economic indicator data"""
        series_id = indicator.upper()
        if series_id not in ECONOMIC_INDICATORS:
            return None
        
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=months*30)).strftime('%Y-%m-%d')
        
        return self._get_series(series_id, start_date, end_date)
    
    def get_dollar_index(self, days: int = 30) -> Optional[pd.DataFrame]:
        """Get dollar index data"""
        end_date = datetime.now().strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        
        return self._get_series('DTWEXBGS', start_date, end_date)
    
    def get_yield_curve(self) -> Dict:
        """Get current yield curve data"""
        rates = {}
        
        for series_id in ['GS3M', 'GS2', 'GS5', 'GS10', 'GS30']:
            df = self._get_series(series_id)
            if df is not None and len(df) > 0:
                rates[series_id] = df['value'].iloc[-1]
        
        return rates
    
    def get_forex_sentiment(self) -> Dict:
        """Get forex market sentiment indicators"""
        sentiment = {}
        
        # Dollar Index
        dollar_idx = self.get_dollar_index(7)
        if dollar_idx is not None and len(dollar_idx) > 0:
            sentiment['dollar_index'] = dollar_idx['value'].iloc[-1]
            sentiment['dollar_index_change'] = dollar_idx['value'].iloc[-1] - dollar_idx['value'].iloc[0]
        
        # Yield Curve
        yield_curve = self.get_yield_curve()
        if yield_curve:
            sentiment['yield_curve'] = yield_curve
            sentiment['yield_curve_spread'] = yield_curve.get('GS10', 0) - yield_curve.get('GS2', 0)
        
        # Fed Funds Rate
        fed_funds = self.get_interest_rate('FEDFUNDS', 30)
        if fed_funds is not None and len(fed_funds) > 0:
            sentiment['fed_funds_rate'] = fed_funds['value'].iloc[-1]
        
        return sentiment
    
    def get_jpy_analysis(self) -> Dict:
        """Get JPY-specific analysis"""
        analysis = {}
        
        # USD/JPY exchange rate
        usdjpy = self.get_exchange_rate('USDJPY', 30)
        if usdjpy is not None and len(usdjpy) > 0:
            analysis['usdjpy'] = usdjpy['value'].iloc[-1]
            analysis['usdjpy_change_30d'] = usdjpy['value'].iloc[-1] - usdjpy['value'].iloc[0]
            analysis['usdjpy_high_30d'] = usdjpy['value'].max()
            analysis['usdjpy_low_30d'] = usdjpy['value'].min()
        
        # US-Japan interest rate differential
        us_10y = self.get_interest_rate('GS10', 30)
        if us_10y is not None and len(us_10y) > 0:
            analysis['us_10y_yield'] = us_10y['value'].iloc[-1]
        
        # Dollar Index
        dollar_idx = self.get_dollar_index(7)
        if dollar_idx is not None and len(dollar_idx) > 0:
            analysis['dollar_index'] = dollar_idx['value'].iloc[-1]
        
        return analysis


def main():
    """Test FRED integration"""
    fred = FREDEconomicData()
    
    print("=" * 60)
    print("FRED ECONOMIC DATA INTEGRATION TEST")
    print("=" * 60)
    
    # Test 1: Exchange Rates
    print("\n1. EXCHANGE RATES (Last 30 days)")
    print("-" * 40)
    
    for pair in ['USDJPY', 'USDEUR', 'USDGBP']:
        df = fred.get_exchange_rate(pair, 30)
        if df is not None:
            latest = df['value'].iloc[-1]
            change = df['value'].iloc[-1] - df['value'].iloc[0]
            print(f"{pair}: {latest:.2f} (30d change: {change:+.2f})")
    
    # Test 2: Interest Rates
    print("\n2. INTEREST RATES")
    print("-" * 40)
    
    for rate_type in ['FEDFUNDS', 'GS2', 'GS10', 'T10Y2Y']:
        df = fred.get_interest_rate(rate_type, 30)
        if df is not None:
            latest = df['value'].iloc[-1]
            print(f"{rate_type}: {latest:.2f}%")
    
    # Test 3: Yield Curve
    print("\n3. YIELD CURVE")
    print("-" * 40)
    
    yield_curve = fred.get_yield_curve()
    for maturity, rate in yield_curve.items():
        print(f"{maturity}: {rate:.2f}%")
    
    # Test 4: Dollar Index
    print("\n4. DOLLAR INDEX")
    print("-" * 40)
    
    dollar_idx = fred.get_dollar_index(30)
    if dollar_idx is not None:
        latest = dollar_idx['value'].iloc[-1]
        change = dollar_idx['value'].iloc[-1] - dollar_idx['value'].iloc[0]
        print(f"Dollar Index: {latest:.2f} (30d change: {change:+.2f})")
    
    # Test 5: Forex Sentiment
    print("\n5. FOREX SENTIMENT")
    print("-" * 40)
    
    sentiment = fred.get_forex_sentiment()
    for key, value in sentiment.items():
        if isinstance(value, dict):
            print(f"{key}:")
            for k, v in value.items():
                print(f"  {k}: {v:.2f}")
        else:
            print(f"{key}: {value:.2f}")
    
    # Test 6: JPY Analysis
    print("\n6. JPY ANALYSIS")
    print("-" * 40)
    
    jpy_analysis = fred.get_jpy_analysis()
    for key, value in jpy_analysis.items():
        print(f"{key}: {value:.2f}")
    
    print("\n" + "=" * 60)
    print("FRED INTEGRATION: READY FOR TRADING STRATEGY")
    print("=" * 60)


if __name__ == "__main__":
    main()
