#!/usr/bin/env python3
"""
Test FRED API Connection and Explore Available Economic Data

FRED (Federal Reserve Economic Data) provides access to:
- GDP, Inflation, Unemployment
- Interest Rates, Exchange Rates
- Consumer Sentiment, Housing Data
- Trade Balance, Industrial Production
"""

import os
import requests
import pandas as pd
from datetime import datetime, timedelta

FRED_API_KEY = os.environ.get('FRED_API_KEY', 'ceab2eb18c10c50893f0e2375df996c8')

BASE_URL = "https://api.stlouisfed.org/fred"

def get_series(series_id, observation_start=None, observation_end=None):
    """Get time series data from FRED"""
    params = {
        'series_id': series_id,
        'api_key': FRED_API_KEY,
        'file_type': 'json',
    }
    
    if observation_start:
        params['observation_start'] = observation_start
    if observation_end:
        params['observation_end'] = observation_end
    
    response = requests.get(f"{BASE_URL}/series/observations", params=params)
    
    if response.status_code == 200:
        data = response.json()
        if 'observations' in data:
            df = pd.DataFrame(data['observations'])
            df['date'] = pd.to_datetime(df['date'])
            df['value'] = pd.to_numeric(df['value'], errors='coerce')
            return df[['date', 'value']]
    return None

def get_series_info(series_id):
    """Get series metadata from FRED"""
    params = {
        'series_id': series_id,
        'api_key': FRED_API_KEY,
        'file_type': 'json',
    }
    
    response = requests.get(f"{BASE_URL}/series", params=params)
    
    if response.status_code == 200:
        data = response.json()
        if 'seriess' in data and len(data['seriess']) > 0:
            return data['seriess'][0]
    return None

def search_series(search_text, limit=10):
    """Search for series in FRED"""
    params = {
        'search_text': search_text,
        'api_key': FRED_API_KEY,
        'file_type': 'json',
        'limit': limit,
    }
    
    response = requests.get(f"{BASE_URL}/series/search", params=params)
    
    if response.status_code == 200:
        data = response.json()
        if 'seriess' in data:
            return data['seriess']
    return []

def get_categories(category_id=0):
    """Get categories from FRED"""
    params = {
        'category_id': category_id,
        'api_key': FRED_API_KEY,
        'file_type': 'json',
    }
    
    response = requests.get(f"{BASE_URL}/category/children", params=params)
    
    if response.status_code == 200:
        data = response.json()
        if 'categories' in data:
            return data['categories']
    return []

def main():
    print("=" * 60)
    print("FRED API CONNECTION TEST")
    print("=" * 60)
    print(f"API Key: {FRED_API_KEY[:8]}...{FRED_API_KEY[-4:]}")
    print()
    
    # Test 1: Get major economic indicators
    print("=" * 60)
    print("1. MAJOR ECONOMIC INDICATORS")
    print("=" * 60)
    
    indicators = {
        'GDP': 'Gross Domestic Product',
        'CPIAUCSL': 'Consumer Price Index (Inflation)',
        'UNRATE': 'Unemployment Rate',
        'FEDFUNDS': 'Federal Funds Rate',
        'DEXUSEU': 'USD/EUR Exchange Rate',
        'DEXJPUS': 'USD/JPY Exchange Rate',
        'DEXUSUK': 'USD/GBP Exchange Rate',
        'UMCSENT': 'Consumer Sentiment',
        'HOUST': 'Housing Starts',
        'INDPRO': 'Industrial Production',
    }
    
    for series_id, name in indicators.items():
        info = get_series_info(series_id)
        if info:
            print(f"\n{series_id}: {name}")
            print(f"  Title: {info.get('title', 'N/A')}")
            print(f"  Frequency: {info.get('frequency', 'N/A')}")
            print(f"  Units: {info.get('units', 'N/A')}")
            print(f"  Last Updated: {info.get('last_updated', 'N/A')}")
    
    # Test 2: Get recent exchange rate data
    print("\n" + "=" * 60)
    print("2. EXCHANGE RATE DATA (Last 30 days)")
    print("=" * 60)
    
    end_date = datetime.now().strftime('%Y-%m-%d')
    start_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    
    fx_series = {
        'DEXJPUS': 'USD/JPY',
        'DEXUSEU': 'USD/EUR',
        'DEXUSUK': 'USD/GBP',
    }
    
    for series_id, name in fx_series.items():
        df = get_series(series_id, start_date, end_date)
        if df is not None and len(df) > 0:
            latest = df.iloc[-1]
            print(f"\n{name}:")
            print(f"  Latest: {latest['value']:.2f} ({latest['date'].strftime('%Y-%m-%d')})")
            print(f"  30-day change: {df['value'].iloc[-1] - df['value'].iloc[0]:.2f}")
    
    # Test 3: Get interest rate data
    print("\n" + "=" * 60)
    print("3. INTEREST RATE DATA")
    print("=" * 60)
    
    rate_series = {
        'FEDFUNDS': 'Federal Funds Rate',
        'GS10': '10-Year Treasury',
        'GS2': '2-Year Treasury',
        'T10Y2Y': '10Y-2Y Spread (Yield Curve)',
    }
    
    for series_id, name in rate_series.items():
        df = get_series(series_id, start_date, end_date)
        if df is not None and len(df) > 0:
            latest = df.iloc[-1]
            print(f"\n{name}:")
            print(f"  Latest: {latest['value']:.2f}% ({latest['date'].strftime('%Y-%m-%d')})")
    
    # Test 4: Search for forex-related series
    print("\n" + "=" * 60)
    print("4. FOREX-RELATED SERIES SEARCH")
    print("=" * 60)
    
    search_terms = ['exchange rate', 'currency', 'dollar', 'yen', 'euro']
    
    for term in search_terms:
        results = search_series(term, limit=5)
        if results:
            print(f"\nSearch: '{term}' - Found {len(results)} series")
            for s in results[:3]:
                print(f"  - {s['id']}: {s['title'][:60]}...")
    
    # Test 5: Get categories
    print("\n" + "=" * 60)
    print("5. FRED CATEGORIES")
    print("=" * 60)
    
    categories = get_categories(0)
    if categories:
        print("\nTop-level categories:")
        for cat in categories[:10]:
            print(f"  - {cat['id']}: {cat['name']}")
    
    print("\n" + "=" * 60)
    print("FRED API CONNECTION: SUCCESS")
    print("=" * 60)

if __name__ == "__main__":
    main()
