ARG CACHE_BUST=20260429-0200-v59-fix-one-directional-bug
FROM python:3.7-slim

# Force rebuild v5 - Python 3.7 for forexconnect
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir pandas numpy requests

# Install forexconnect (try different versions)
RUN pip install --no-cache-dir forexconnect || \
    pip install --no-cache-dir forexconnect==1.6.5 || \
    echo "WARNING: forexconnect not installed"

# Copy the live trading script and economic data modules
COPY live_trading_production.py .
COPY economic_event_alerts.py .
COPY rate_differential_analysis.py .

# Create directories for logs and results
RUN mkdir -p logs results

# Run the script
CMD ["python", "live_trading_production.py"]