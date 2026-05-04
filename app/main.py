"""
FXCM Trading Platform - FastAPI Main Application

This is the main entry point for the FXCM Trading Platform SaaS API.
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from contextlib import asynccontextmanager
import time
import logging
from typing import AsyncGenerator

from app.api.v1.api import api_router
from app.core import config, security
from app.core.config import settings
from app.db.session import engine, Base
from app.utils.rate_limiter import RateLimiter

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """Application lifespan manager"""
    # Startup
    logger.info("Starting FXCM Trading Platform API...")
    
    # Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Initialize rate limiter
    rate_limiter = RateLimiter()
    app.state.rate_limiter = rate_limiter
    
    # Initialize FXCM connection pool
    from app.services.fxcm_service import FXCMConnectionPool
    pool = FXCMConnectionPool()
    app.state.fxcm_pool = pool
    
    logger.info("Application startup complete")
    
    yield
    
    # Shutdown
    logger.info("Shutting down FXCM Trading Platform API...")
    if hasattr(app.state, 'fxcm_pool'):
        await app.state.fxcm_pool.close_all()
    logger.info("Application shutdown complete")


# Create FastAPI application
# Disable docs in production for security
app = FastAPI(
    title="FXCM Trading Platform API",
    description="Full-featured Forex Trading API powered by FXCM ForexConnect",
    version="1.0.0",
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None,
    openapi_url="/openapi.json" if settings.ENVIRONMENT != "production" else None,
    lifespan=lifespan
)

# Add CORS middleware - strict in production, permissive in development
if settings.ENVIRONMENT == "production":
    if not settings.BACKEND_CORS_ORIGINS:
        raise ValueError(
            "BACKEND_CORS_ORIGINS must be configured in production. "
            "Set comma-separated domains in BACKEND_CORS_ORIGINS environment variable."
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )
else:
    # Development: permissive but no credentials
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.add_middleware(GZipMiddleware, minimum_size=1000)


# Request timing middleware
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Add processing time to response headers"""
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    return response


# Rate limiting middleware
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Apply rate limiting to requests"""
    # Skip rate limiting for health checks and docs
    if request.url.path in ["/", "/health", "/docs", "/redoc", "/openapi.json"]:
        return await call_next(request)
    
    # Check rate limit
    rate_limiter: RateLimiter = request.app.state.rate_limiter
    
    # Get API key from header
    api_key = request.headers.get("X-API-Key")
    if api_key:
        # Validate API key and get user
        from app.services.auth_service import AuthService
        auth_service = AuthService()
        user = await auth_service.validate_api_key(api_key)
        if user:
            is_allowed = await rate_limiter.check_rate_limit(
                str(user.id),
                request.url.path,
                user.subscription_plan
            )
            if not is_allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Rate limit exceeded. Please upgrade your subscription."}
                )
    
    response = await call_next(request)
    return response


# Include API router
app.include_router(api_router, prefix=settings.API_V1_STR)


# Health check endpoint
@app.get("/", tags=["Health"])
async def root():
    """Root health check"""
    return {
        "status": "healthy",
        "service": "FXCM Trading Platform API",
        "version": "1.0.0"
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """Detailed health check"""
    return {
        "status": "healthy",
        "database": "connected",
        "fxcm_pool": "active",
        "timestamp": time.time()
    }


# Exception handlers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Handle uncaught exceptions"""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error. Please contact support."}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level="info"
    )
