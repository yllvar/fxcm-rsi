#!/usr/bin/env python3
"""
Rate Differential Analysis

Compares US interest rates with other countries:
- US vs Japan (for JPY pairs)
- US vs Eurozone (for EUR pairs)
- US vs UK (for GBP pairs)
- US vs Australia (for AUD pairs)
- US vs Canada (for CAD pairs)

Rate differentials are key drivers of forex movements.
"""

import os
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import logging

FRED_API_KEY = os.environ.get('FRED_API_KEY', 'ceab2eb18c10c50893f0e2375df996c8')
BASE_URL = "https://api.stlouisfed.org/fred"

logger = logging.getLogger(__name__)

# US Interest Rate Series
US_RATES = {
    'FEDFUNDS': 'Federal Funds Rate',
    'GS3M': '3-Month Treasury',
    'GS2': '2-Year Treasury',
    'GS5': '5-Year Treasury',
    'GS10': '10-Year Treasury',
    'GS30': '30-Year Treasury',
}

# Other Countries' Interest Rates (from FRED)
# Note: FRED has limited international rate data, we'll use what's available
INTERNATIONAL_RATES = {
    # Japan
    'INTDSRJPM193N': 'Japan Discount Rate',
    'IRLTLT01JPM156N': 'Japan 10Y Government Bond Yield',
    
    # Eurozone
    'ECBDFR': 'ECB Deposit Facility Rate',
    'IRLTLT01EZM156N': 'Eurozone 10Y Government Bond Yield',
    
    # UK
    'INTDSRUKM193N': 'UK Discount Rate',
    'IRLTLT01GBM156N': 'UK 10Y Government Bond Yield',
    
    # Canada
    'INTDSRCAM193N': 'Canada Discount Rate',
    'IRLTLT01CAM156N': 'Canada 10Y Government Bond Yield',
    
    # Australia
    'INTDSRAUM193N': 'Australia Discount Rate',
    'IRLTLT01AUM156N': 'Australia 10Y Government Bond Yield',
    
    # Switzerland
    'INTDSRCHM193N': 'Switzerland Discount Rate',
    'IRLTLT01CHM156N': 'Switzerland 10Y Government Bond Yield',
}

# Currency pairs and their rate relationships
CURRENCY_PAIRS = {
    'USD/JPY': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01JPM156N',
        'other_country': 'Japan',
        'description': 'US-Japan 10Y yield differential',
    },
    'EUR/USD': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01EZM156N',
        'other_country': 'Eurozone',
        'description': 'US-Eurozone 10Y yield differential',
    },
    'GBP/USD': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01GBM156N',
        'other_country': 'UK',
        'description': 'US-UK 10Y yield differential',
    },
    'AUD/USD': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01AUM156N',
        'other_country': 'Australia',
        'description': 'US-Australia 10Y yield differential',
    },
    'USD/CAD': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01CAM156N',
        'other_country': 'Canada',
        'description': 'US-Canada 10Y yield differential',
    },
    'USD/CHF': {
        'us_rate': 'GS10',
        'other_rate': 'IRLTLT01CHM156N',
        'other_country': 'Switzerland',
        'description': 'US-Switzerland 10Y yield differential',
    },
}


class RateDifferentialAnalysis:
    """Rate Differential Analysis for Forex Trading"""
    
    def __init__(self, api_key: str = None):
        self.api_key = api_key or FRED_API_KEY
        self.cache = {}
        self.cache_time = {}
        self.cache_duration = 3600  # 1 hour cache
    
    def _get_series(self, series_id: str) -> Optional[pd.DataFrame]:
        """Get series data from FRED with caching"""
        
        cache_key = series_id
        
        if cache_key in self.cache:
            if datetime.now().timestamp() - self.cache_time.get(cache_key, 0) < self.cache_duration:
                return self.cache[cache_key]
        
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
                    df = df[['date', 'value']].sort_values('date')
                    
                    self.cache[cache_key] = df
                    self.cache_time[cache_key] = datetime.now().timestamp()
                    
                    return df
        except Exception as e:
            logger.error(f"Error fetching {series_id}: {e}")
        
        return None
    
    def get_us_rates(self, days: int = 365) -> Dict:
        """Get US interest rates"""
        rates = {}
        
        for series_id, name in US_RATES.items():
            df = self._get_series(series_id)
            if df is not None and len(df) > 0:
                # Get last value
                rates[series_id] = {
                    'name': name,
                    'value': df['value'].iloc[-1],
                    'date': df['date'].iloc[-1],
                    'series': df.tail(days) if len(df) >= days else df,
                }
        
        return rates
    
    def get_international_rates(self, days: int = 365) -> Dict:
        """Get international interest rates"""
        rates = {}
        
        for series_id, name in INTERNATIONAL_RATES.items():
            df = self._get_series(series_id)
            if df is not None and len(df) > 0:
                rates[series_id] = {
                    'name': name,
                    'value': df['value'].iloc[-1],
                    'date': df['date'].iloc[-1],
                    'series': df.tail(days) if len(df) >= days else df,
                }
        
        return rates
    
    def get_rate_differential(self, pair: str) -> Optional[Dict]:
        """Get rate differential for a currency pair"""
        
        if pair not in CURRENCY_PAIRS:
            return None
        
        pair_info = CURRENCY_PAIRS[pair]
        
        us_df = self._get_series(pair_info['us_rate'])
        other_df = self._get_series(pair_info['other_rate'])
        
        if us_df is None or other_df is None:
            return None
        
        # Align dates
        us_df = us_df.set_index('date')
        other_df = other_df.set_index('date')
        
        # Get latest values
        us_latest = us_df['value'].iloc[-1]
        other_latest = other_df['value'].iloc[-1]
        
        differential = us_latest - other_latest
        
        # Get historical differentials
        merged = pd.merge(
            us_df, other_df, 
            left_index=True, right_index=True, 
            how='inner', suffixes=('_us', '_other')
        )
        
        if len(merged) > 0:
            merged['differential'] = merged['value_us'] - merged['value_other']
            merged['differential_change'] = merged['differential'].diff()
            
            return {
                'pair': pair,
                'us_rate': us_latest,
                'other_rate': other_latest,
                'differential': differential,
                'other_country': pair_info['other_country'],
                'description': pair_info['description'],
                'history': merged,
                'latest_date': merged.index[-1],
                '30d_avg_diff': merged['differential'].tail(30).mean(),
                '30d_change': merged['differential'].iloc[-1] - merged['differential'].iloc[-min(30, len(merged))],
            }
        
        return None
    
    def get_all_differentials(self) -> Dict:
        """Get rate differentials for all currency pairs"""
        differentials = {}
        
        for pair in CURRENCY_PAIRS.keys():
            diff = self.get_rate_differential(pair)
            if diff is not None:
                differentials[pair] = diff
        
        return differentials
    
    def analyze_carry_trade(self) -> Dict:
        """Analyze carry trade opportunities"""
        analysis = {}
        
        for pair, diff in self.get_all_differentials().items():
            # Positive differential = US rates higher = buy USD, sell other
            # Negative differential = US rates lower = sell USD, buy other
            
            carry_direction = 'LONG USD' if diff['differential'] > 0 else 'SHORT USD'
            carry_strength = 'STRONG' if abs(diff['differential']) > 2 else 'MODERATE' if abs(diff['differential']) > 1 else 'WEAK'
            
            analysis[pair] = {
                'differential': diff['differential'],
                'carry_direction': carry_direction,
                'carry_strength': carry_strength,
                'annual_carry': diff['differential'],  # Approximate annual carry
                'other_country': diff['other_country'],
            }
        
        return analysis
    
    def get_yield_curve_analysis(self) -> Dict:
        """Analyze US yield curve"""
        rates = self.get_us_rates()
        
        if 'GS2' not in rates or 'GS10' not in rates:
            return {}
        
        gs2 = rates['GS2']['value']
        gs10 = rates['GS10']['value']
        spread = gs10 - gs2
        
        # Yield curve interpretation
        if spread > 0:
            curve_status = 'NORMAL'
            interpretation = 'Healthy economy, expansion expected'
        elif spread > -0.5:
            curve_status = 'FLAT'
            interpretation = 'Transitioning, watch for signals'
        else:
            curve_status = 'INVERTED'
            interpretation = 'Recession warning, risk-off sentiment'
        
        return {
            '2y_rate': gs2,
            '10y_rate': gs10,
            'spread': spread,
            'status': curve_status,
            'interpretation': interpretation,
        }
    
    def format_differential_report(self, pair: str, diff: Dict) -> str:
        """Format differential report for display"""
        direction_emoji = '📈' if diff['differential'] > 0 else '📉'
        strength = 'STRONG' if abs(diff['differential']) > 2 else 'MODERATE'
        
        msg = f"""
{direction_emoji} {pair} RATE DIFFERENTIAL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🇺🇸 US 10Y Yield: {diff['us_rate']:.2f}%
🌍 {diff['other_country']} 10Y Yield: {diff['other_rate']:.2f}%
📊 Differential: {diff['differential']:+.2f}% ({strength})
📅 Date: {diff['latest_date'].strftime('%Y-%m-%d')}
📈 30d Avg Diff: {diff['30d_avg_diff']:.2f}%
📉 30d Change: {diff['30d_change']:+.2f}%

💡 Interpretation:
"""
        
        if diff['differential'] > 0:
            msg += f"• US rates {abs(diff['differential']):.2f}% higher than {diff['other_country']}\n"
            msg += f"• Favors USD strength vs {diff['other_country']} currency\n"
            msg += f"• Carry trade: Long USD/Short {diff['other_country']} currency\n"
        else:
            msg += f"• US rates {abs(diff['differential']):.2f}% lower than {diff['other_country']}\n"
            msg += f"• Favors {diff['other_country']} currency strength\n"
            msg += f"• Carry trade: Short USD/Long {diff['other_country']} currency\n"
        
        return msg
    
    def format_carry_trade_report(self) -> str:
        """Format carry trade analysis report"""
        analysis = self.analyze_carry_trade()
        
        msg = """
💰 CARRY TRADE ANALYSIS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

"""
        
        # Sort by differential (highest first)
        sorted_pairs = sorted(analysis.items(), key=lambda x: abs(x[1]['differential']), reverse=True)
        
        for pair, data in sorted_pairs:
            direction_emoji = '🟢' if data['differential'] > 0 else '🔴'
            strength_emoji = '💪' if data['carry_strength'] == 'STRONG' else '👍' if data['carry_strength'] == 'MODERATE' else '✋'
            
            msg += f"{direction_emoji} {pair}: {data['differential']:+.2f}% {strength_emoji}\n"
            msg += f"   Direction: {data['carry_direction']}\n"
            msg += f"   Annual Carry: ~{data['annual_carry']:.2f}%\n\n"
        
        return msg


def main():
    """Test rate differential analysis"""
    analysis = RateDifferentialAnalysis()
    
    print("=" * 60)
    print("RATE DIFFERENTIAL ANALYSIS")
    print("=" * 60)
    
    # Test 1: US Rates
    print("\n" + "=" * 60)
    print("1. US INTEREST RATES")
    print("=" * 60)
    
    us_rates = analysis.get_us_rates()
    for series_id, data in us_rates.items():
        print(f"{data['name']}: {data['value']:.2f}% ({data['date'].strftime('%Y-%m-%d')})")
    
    # Test 2: International Rates
    print("\n" + "=" * 60)
    print("2. INTERNATIONAL INTEREST RATES")
    print("=" * 60)
    
    intl_rates = analysis.get_international_rates()
    for series_id, data in intl_rates.items():
        print(f"{data['name']}: {data['value']:.2f}% ({data['date'].strftime('%Y-%m-%d')})")
    
    # Test 3: Rate Differentials
    print("\n" + "=" * 60)
    print("3. RATE DIFFERENTIALS BY CURRENCY PAIR")
    print("=" * 60)
    
    differentials = analysis.get_all_differentials()
    for pair, diff in differentials.items():
        print(analysis.format_differential_report(pair, diff))
    
    # Test 4: Carry Trade Analysis
    print("\n" + "=" * 60)
    print("4. CARRY TRADE ANALYSIS")
    print("=" * 60)
    
    print(analysis.format_carry_trade_report())
    
    # Test 5: Yield Curve
    print("\n" + "=" * 60)
    print("5. US YIELD CURVE ANALYSIS")
    print("=" * 60)
    
    yield_curve = analysis.get_yield_curve_analysis()
    if yield_curve:
        print(f"2Y Rate: {yield_curve['2y_rate']:.2f}%")
        print(f"10Y Rate: {yield_curve['10y_rate']:.2f}%")
        print(f"Spread: {yield_curve['spread']:.2f}%")
        print(f"Status: {yield_curve['status']}")
        print(f"Interpretation: {yield_curve['interpretation']}")
    
    print("\n" + "=" * 60)
    print("RATE DIFFERENTIAL ANALYSIS: READY")
    print("=" * 60)


if __name__ == "__main__":
    main()
