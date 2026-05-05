# FXCM Trading Platform - Railway Deployment Guide

## Overview

This guide explains how to deploy the FXCM Trading Platform to Railway cloud.

## Prerequisites

1. **Railway Account**: Sign up at https://railway.app
2. **GitHub Repository**: Push your code to GitHub
3. **FXCM Account**: Demo account for testing

## Railway Setup

### Step 1: Create New Project

1. Log in to Railway (https://railway.app)
2. Click "New Project"
3. Select "Deploy from GitHub repo"
4. Choose your repository

### Step 2: Add Database Plugins

In your Railway project dashboard:

1. **PostgreSQL Database**
   - Click "New" → "Database" → "PostgreSQL"
   - Note the connection string

2. **Redis Cache**
   - Click "New" → "Database" → "Redis"
   - Note the connection string

### Step 3: Configure Environment Variables

In Railway project settings:

Click "Variables" and add:

```env
# Application
APP_NAME=FXCM Trading Platform
APP_VERSION=1.0.0
ENVIRONMENT=production
DEBUG=false

# Security (generate a strong secret key)
SECRET_KEY=your-super-secret-key-change-this

# Database (use Railway connection string)
DATABASE_URL=postgresql://user:password@host:5432/railway

# Redis (use Railway connection string)
REDIS_URL=redis://host:6379/0

# FXCM Configuration
FXCM_URL=www.fxcorporate.com/Hosts.jsp
FXCM_CONNECTION_DEMO=Demo
FXCM_CONNECTION_REAL=Real

# Stripe (optional - for payments)
STRIPE_SECRET_KEY=sk_live_xxxxx
STRIPE_PUBLISHABLE_KEY=pk_live_xxxxx

# Email (optional)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
```

### Step 4: Deploy

1. In Railway dashboard, go to your project
2. Click "Deploy" (or push to GitHub to trigger auto-deploy)
3. Wait for deployment to complete
4. Click the generated URL to access the API

## Configuration Files

### railway.toml

Create `railway.toml` in your project root:
```toml
[build]
builder = "nixpacks"
buildCommand = "pip install -r requirements.txt && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT"

[deploy]
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 10

[[services]]
name = "fxcm-trading-api"
buildCommand = "pip install -r requirements.txt && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT"
startCommand = "python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT"
```

### Alternative: Dockerfile (Railway supports Docker too)

```dockerfile
FROM python:3.10-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ ./app/

# Expose port
EXPOSE $PORT

# Run
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## Environment Variables Reference

| Variable | Required | Description | Default |
|----------|----------|-------------|---------|
| `APP_NAME` | No | Application name | FXCM Trading Platform |
| `ENVIRONMENT` | No | Environment | development |
| `DEBUG` | No | Debug mode | false |
| `SECRET_KEY` | Yes | JWT secret key | (required) |
| `DATABASE_URL` | Yes | PostgreSQL connection | (required) |
| `REDIS_URL` | Yes | Redis connection | (required) |
| `FXCM_URL` | No | FXCM server | www.fxcorporate.com/Hosts.jsp |
| `STRIPE_SECRET_KEY` | No | Stripe for payments | - |
| `SMTP_HOST` | No | Email server | - |

## Database Setup

### First Run (Migrations)

After first deployment, run migrations:

1. In Railway dashboard, go to your service
2. Click "Shell"
3. Run:
```bash
alembic upgrade head
```

Or use a startup command that runs migrations automatically.

## Domain Setup (Optional)

### Custom Domain

1. In Railway dashboard, go to your project
2. Click "Settings" → "Domains"
3. Add your custom domain
4. Update DNS records as instructed

### HTTPS

Railway automatically provides SSL for custom domains.

## Monitoring

### Logs

View logs in Railway dashboard:
- Service → "Logs" tab

### Metrics

Railway provides:
- CPU/Memory usage
- Request count
- Response times

### Health Check

The API includes health check endpoints:
- `GET /` - Basic health
- `GET /health` - Detailed health

## Troubleshooting

### Deployment Fails

1. Check logs in Railway dashboard
2. Verify environment variables are set
3. Ensure requirements.txt is correct
4. Check Python version compatibility (3.10)

### Connection Errors

1. Verify DATABASE_URL format
2. Check PostgreSQL/Redis plugins are active
3. Ensure network connectivity

### FXCM Connection Issues

1. Verify FXCM credentials
2. Check network access to fxcorporate.com
3. Ensure account has API access

## Scaling

### Horizontal Scaling

Railway supports multiple instances:
1. In Railway dashboard, go to service settings
2. Adjust "Scale" (number of containers)

Note: FXCM connection pooling handles multiple instances.

### Vertical Scaling

Upgrade your Railway plan for more resources.

## Backup & Recovery

### Database Backups

Railway handles automated PostgreSQL backups. To restore:
1. Create new database
2. Use Railway CLI or pg_dump/pg_restore

### Application Version

Use Git tags for version control:
```bash
git tag -a v1.0.0 -m "Production release"
git push origin v1.0.0
```

## Security Checklist

- [ ] Set `DEBUG=false`
- [ ] Use strong `SECRET_KEY`
- [ ] Enable PostgreSQL SSL
- [ ] Configure Redis password
- [ ] Use HTTPS (automatic with Railway)
- [ ] Set up monitoring alerts
- [ ] Configure backup strategy

## Support

- Railway Docs: https://docs.railway.app
- Railway Discord: https://discord.gg/railway
- FXCM API Support: api@fxcm.com
