"""
API Router

Main API router that includes all endpoint modules.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import auth, users, market_data, orders, subscriptions

api_router = APIRouter()

# Include endpoint routers
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(users.router, prefix="/users", tags=["Users"])
api_router.include_router(market_data.router, prefix="/market", tags=["Market Data"])
api_router.include_router(orders.router, prefix="/orders", tags=["Orders"])
api_router.include_router(subscriptions.router, prefix="/subscriptions", tags=["Subscriptions"])
