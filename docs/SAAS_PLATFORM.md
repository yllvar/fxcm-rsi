# FXCM Trading Platform - SaaS API Documentation

## Overview

This is a FastAPI-based SaaS trading platform that provides Forex trading capabilities powered by FXCM's ForexConnect API.

## Features

### Core Features
- **User Authentication**: JWT-based authentication with API keys
- **Market Data**: Historical OHLCV data and real-time quotes
- **Order Execution**: Place market, limit, stop, and stop-limit orders
- **Subscription Management**: Tiered subscription plans with Stripe integration
- **Rate Limiting**: Per-user request limits based on subscription

### Subscription Plans

| Plan | Price | Daily Requests | Features |
|------|-------|----------------|----------|
| Free | $0 | 100 | Basic data access |
| Basic | $29/mo | 10,000 | Full data, 10 instruments |
| Pro | $99/mo | 100,000 | Order execution, unlimited |
| Enterprise | $299/mo | Unlimited | Dedicated support, SLA |

## Quick Start

### Prerequisites
- Python 3.10+
- Railway account (https://railway.app)
- GitHub repository
- FXCM Demo Account: `D103537483` / `gUy7p`

### Installation

#### Option 1: Deploy to Railway (Recommended)

1. **Push to GitHub**:
```bash
git add .
git commit -m "Initial commit"
git push origin main
```

2. **Deploy on Railway**:
   - Log in to https://railway.app
   - Click "New Project" → "Deploy from GitHub repo"
   - Select your repository

3. **Add Database Plugins** (in Railway dashboard):
   - PostgreSQL (for user data, orders)
   - Redis (for caching & rate limiting)

4. **Configure Environment Variables**:
   ```
   SECRET_KEY=your-secret-key-here
   DEBUG=false
   ENVIRONMENT=production
   ```

5. **Deploy**: Click Deploy button

#### Option 2: Local Development

1. **Clone and setup**:
```bash
cd fxcm-trading-platform
cp .env.example .env
# Edit .env with your configuration
```

2. **Install dependencies**:
```bash
# Install Python dependencies
pip install -r requirements.txt

# Install ForexConnect (from wheel file)
# Download from: http://www.fxcodebase.com/wiki/index.php/Download
pip install forexconnect-1.6.43-*.whl
```

3. **Set up local database** (optional - uses SQLite for dev):
```bash
# Create database
python -c "from app.db.session import engine, Base; import asyncio; asyncio.run(engine.connect())"
# Note: For production, use PostgreSQL
```

4. **Start server**:
```bash
uvicorn app.main:app --reload
```

The platform will be available at http://localhost:8000

### Railway Services

The deployed platform uses:
- **API**: FastAPI application (auto-scaled)
- **PostgreSQL**: Database (Railway plugin)
- **Redis**: Cache (Railway plugin)

## API Endpoints

### Authentication
- `POST /api/v1/auth/register` - Register new user
- `POST /api/v1/auth/login` - Login and get tokens
- `POST /api/v1/auth/refresh` - Refresh access token
- `POST /api/v1/auth/change-password` - Change password
- `GET /api/v1/auth/me` - Get current user

### Market Data
- `GET /api/v1/market/instruments` - List available instruments
- `GET /api/v1/market/history/{instrument}` - Get historical OHLCV
- `GET /api/v1/market/quote/{instrument}` - Get current quote

### Orders
- `POST /api/v1/orders` - Place new order
- `GET /api/v1/orders` - List order history
- `GET /api/v1/orders/{order_id}` - Get order details
- `DELETE /api/v1/orders/{order_id}` - Cancel order
- `GET /api/v1/orders/active/list` - Get active orders

### Subscriptions
- `GET /api/v1/subscriptions/plans` - View available plans
- `GET /api/v1/subscriptions/current` - Current subscription
- `POST /api/v1/subscriptions` - Subscribe to plan
- `POST /api/v1/subscriptions/cancel` - Cancel subscription

### User Management
- `GET /api/v1/users/me` - Get profile
- `PATCH /api/v1/users/me` - Update profile
- `GET /api/v1/users/me/api-keys` - List API keys
- `POST /api/v1/users/me/api-keys` - Create API key
- `DELETE /api/v1/users/me/api-keys/{key_id}` - Revoke API key
- `GET /api/v1/users/me/usage` - View usage statistics

## API Usage Examples

### Authentication
```python
import requests

# Register
response = requests.post("http://localhost:8000/api/v1/auth/register", json={
    "email": "user@example.com",
    "username": "trader123",
    "password": "securepassword"
})

# Login
response = requests.post("http://localhost:8000/api/v1/auth/login", json={
    "email": "user@example.com",
    "password": "securepassword"
})
tokens = response.json()
access_token = tokens["access_token"]

# Use token
headers = {"Authorization": f"Bearer {access_token}"}
```

### Historical Data
```python
import requests

headers = {"Authorization": f"Bearer {access_token}"}

# Get EUR/USD hourly data
response = requests.get(
    "http://localhost:8000/api/v1/market/history/EUR/USD",
    params={"period": "H1", "number": 100},
    headers=headers
)
data = response.json()
```

### Place Order
```python
import requests

headers = {"Authorization": f"Bearer {access_token}"}

# Place market order
response = requests.post(
    "http://localhost:8000/api/v1/orders",
    json={
        "instrument": "EUR/USD",
        "order_type": "MARKET",
        "side": "BUY",
        "amount": 1000
    },
    headers=headers
)
order = response.json()
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_NAME` | Application name | FXCM Trading Platform |
| `SECRET_KEY` | JWT secret key | (required) |
| `DATABASE_URL` | PostgreSQL connection | postgresql://... |
| `REDIS_URL` | Redis connection | redis://... |
| `FXCM_URL` | FXCM server URL | www.fxcorporate.com/Hosts.jsp |
| `STRIPE_SECRET_KEY` | Stripe secret key | (required for payments) |

## Project Structure

```
fxcm-trading-platform/
├── app/
│   ├── main.py                 # FastAPI application
│   ├── api/
│   │   └── v1/
│   │       ├── api.py          # Router configuration
│   │       └── endpoints/      # API endpoints
│   │           ├── auth.py
│   │           ├── users.py
│   │           ├── market_data.py
│   │           ├── orders.py
│   │           └── subscriptions.py
│   ├── core/
│   │   ├── config.py           # Configuration
│   │   └── security.py         # Authentication
│   ├── db/
│   │   └── session.py          # Database connection
│   ├── models/
│   │   └── user.py             # SQLAlchemy models
│   ├── schemas/
│   │   └── schemas.py          # Pydantic schemas
│   ├── services/
│   │   ├── fxcm_service.py     # FXCM API wrapper
│   │   └── user_service.py     # User management
│   └── utils/
│       ├── cache.py            # Redis cache
│       └── rate_limiter.py     # Rate limiting
├── docs/
│   └── RAILWAY_DEPLOYMENT.md    # Railway deployment guide
├── railway.toml                 # Railway configuration
├── tests/
├── docs/
├── requirements.txt
└── .env.example
```

## Testing

### Run Tests
```bash
# Unit tests
pytest tests/unit -v

# Integration tests
pytest tests/integration -v

# All tests with coverage
pytest tests/ --cov=app --cov-report=html
```

### API Documentation

Once running, visit:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Deployment

### Railway Deployment (Recommended)

See [RAILWAY_DEPLOYMENT.md](./RAILWAY_DEPLOYMENT.md) for detailed instructions.

Quick steps:
1. Push code to GitHub
2. Create new project on Railway
3. Add PostgreSQL & Redis plugins
4. Set environment variables
5. Deploy!

### Production Checklist

1. [ ] Set `DEBUG=false`
2. [ ] Generate strong `SECRET_KEY`
3. [ ] Verify Railway plugins (PostgreSQL, Redis)
4. [ ] Setup Stripe API keys (optional)
5. [ ] Configure custom domain (optional)
6. [ ] Set up monitoring alerts in Railway
7. [ ] Test thoroughly with demo account

### Scaling

- **Railway Pro**: More resources & instances
- **Railway Team**: Multiple environments
- **Redis**: Increase cache size for better performance
- **FXCM**: Consider dedicated connections for enterprise

## Security Considerations

1. **API Keys**: Rotate regularly
2. **HTTPS**: Always use in production
3. **Rate Limiting**: Prevents abuse
4. **Input Validation**: All inputs validated with Pydantic
5. **SQL Injection**: SQLAlchemy prevents this
6. **XSS**: FastAPI handles this automatically

## License

Proprietary - All rights reserved

## Support

- Email: support@yourdomain.com
- Documentation: https://docs.yourdomain.com
