FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (without forexconnect)
COPY requirements.txt .
RUN pip install --no-cache-dir pandas numpy || true

# Try to install forexconnect from possible sources
RUN pip install --no-cache-dir forexconnect || echo "forexconnect not on PyPI - will need manual install"

# Copy the live trading script and economic data modules
COPY live_trading_production.py .
COPY economic_event_alerts.py .
COPY rate_differential_analysis.py .

# Create directories for logs and results
RUN mkdir -p logs results

# Run the script
CMD ["python", "live_trading_production.py"]