"""
Market Data Endpoints

Historical data, real-time quotes, and instrument information.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
import json
import asyncio

from app.db.session import get_db
from app.schemas.schemas import (
    HistoricalDataRequest,
    HistoricalDataResponse,
    OHLCBar,
    CurrentQuote,
    InstrumentListResponse,
    InstrumentInfo
)
from app.services.user_service import UserService
from app.core.security import get_current_active_user
from app.models.user import User

router = APIRouter()


def get_fxcm_service():
    """Get FXCM service from app state"""
    from app.main import app
    return app.state.fxcm_pool


@router.get("/instruments", response_model=InstrumentListResponse)
async def get_instruments(
    category: str = Query(None, description="Filter by category"),
    current_user: User = Depends(get_current_active_user)
):
    """Get list of available trading instruments"""
    
    # Get FXCM service
    pool = get_fxcm_service()
    fxcm_service = pool  # This would be the actual service
    
    # For now, return hardcoded list (would use FXCM service in production)
    instruments = [
        InstrumentInfo(
            instrument="EUR/USD",
            description="Euro / US Dollar",
            category="Forex",
            pip_size=0.00001,
            min_trade_amount=1000,
            max_trade_amount=10000000
        ),
        InstrumentInfo(
            instrument="GBP/USD",
            description="British Pound / US Dollar",
            category="Forex",
            pip_size=0.00001,
            min_trade_amount=1000,
            max_trade_amount=10000000
        ),
        InstrumentInfo(
            instrument="USD/JPY",
            description="US Dollar / Japanese Yen",
            category="Forex",
            pip_size=0.01,
            min_trade_amount=1000,
            max_trade_amount=10000000
        ),
        InstrumentInfo(
            instrument="XAU/USD",
            description="Gold / US Dollar",
            category="Metals",
            pip_size=0.01,
            min_trade_amount=100,
            max_trade_amount=100000
        ),
    ]
    
    # Filter by category if provided
    if category:
        instruments = [i for i in instruments if i.category.lower() == category.lower()]
    
    return InstrumentListResponse(
        instruments=instruments,
        total=len(instruments)
    )


@router.get("/history/{instrument}", response_model=HistoricalDataResponse)
async def get_historical_data(
    instrument: str,
    period: str = Query(..., description="Timeframe: m1, m5, m15, m30, H1, H4, D1, W1"),
    number: int = Query(100, ge=1, le=10000, description="Number of bars"),
    start_date: str = Query(None, description="Start date (ISO format)"),
    end_date: str = Query(None, description="End date (ISO format)"),
    current_user: User = Depends(get_current_active_user)
):
    """Get historical OHLCV data for an instrument"""
    
    # Validate instrument format
    if '/' not in instrument:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid instrument format. Use format like EUR/USD"
        )
    
    # Validate period
    valid_periods = ['m1', 'm5', 'm15', 'm30', 'H1', 'H4', 'D1', 'W1']
    if period.upper() not in valid_periods and period.lower() not in valid_periods:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid period. Must be one of: {', '.join(valid_periods)}"
        )
    
    # Check subscription for historical data limits
    # Free tier: limited historical data
    # Basic/Pro/Enterprise: full access
    
    # Get user FXCM credentials (demo for now)
    # In production, users would link their FXCM accounts
    fxcm_user_id = "D103537483"  # Demo account
    fxcm_password = "gUy7p"  # Demo password
    
    # Get FXCM service
    pool = get_fxcm_service()
    
    # For demo purposes, return sample data
    # In production, would use actual FXCM service
    from datetime import datetime, timedelta
    import numpy as np
    
    # Generate sample data
    bars = []
    base_price = 1.0900 if 'EUR' in instrument else 150.00
    
    for i in range(number):
        date = datetime.utcnow() - timedelta(hours=number - i)
        
        # Random price variation
        variation = np.random.uniform(-0.005, 0.005)
        open_price = base_price + variation
        high_price = open_price + abs(np.random.uniform(0, 0.002))
        low_price = open_price - abs(np.random.uniform(0, 0.002))
        close_price = open_price + np.random.uniform(-0.001, 0.001)
        
        bars.append(OHLCBar(
            Date=date,
            BidOpen=round(open_price, 5),
            BidHigh=round(high_price, 5),
            BidLow=round(low_price, 5),
            BidClose=round(close_price, 5),
            Volume=int(np.random.randint(1000, 10000))
        ))
    
    return HistoricalDataResponse(
        instrument=instrument.upper(),
        period=period.upper(),
        bars=bars,
        bar_count=len(bars),
        oldest_date=bars[0].Date,
        newest_date=bars[-1].Date,
        cached=False
    )


@router.get("/quote/{instrument}", response_model=CurrentQuote)
async def get_current_quote(
    instrument: str,
    current_user: User = Depends(get_current_active_user)
):
    """Get current bid/ask quote for an instrument"""
    
    # Validate instrument
    if '/' not in instrument:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid instrument format"
        )
    
    # Get quote (demo data for now)
    from datetime import datetime
    import random
    
    base_price = 1.0900 if 'EUR' in instrument else 150.00
    
    spread = 0.00006 if 'EUR' in instrument else 0.05
    
    bid = base_price + random.uniform(-0.001, 0.001)
    ask = bid + spread
    
    return CurrentQuote(
        instrument=instrument.upper(),
        bid=round(bid, 5),
        ask=round(ask, 5),
        spread=round(spread, 5),
        timestamp=datetime.utcnow()
    )


@router.get("/stream/{instruments}")
async def stream_quotes(
    instruments: str,
    current_user: User = Depends(get_current_active_user)
):
    """WebSocket endpoint for real-time quotes streaming"""
    
    # Parse instruments
    instrument_list = [i.strip() for i in instruments.split(',')]
    
    if len(instrument_list) > 10:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 10 instruments per stream"
        )
    
    # This would return a WebSocket connection
    # For now, return a message explaining this
    raise HTTPException(
        status_code=status.HTTP_NOT_IMPLEMENTED,
        detail="WebSocket streaming not yet implemented. Use polling for now."
    )
