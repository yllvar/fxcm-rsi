ARG CACHE_BUST=20260625-v9
FROM python:3.7-slim

# Force rebuild v9 - ORB-SHORT strategy v9.0
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (minimal — numpy only, no torch/sklearn)
COPY requirements.txt .
RUN pip install --no-cache-dir pandas numpy requests

# Install forexconnect (try different versions)
RUN pip install --no-cache-dir forexconnect || \
    pip install --no-cache-dir forexconnect==1.6.5 || \
    echo "WARNING: forexconnect not installed"

# Force UTF-8 encoding to prevent UnicodeEncodeError in logs
ENV PYTHONIOENCODING=utf-8

# Copy the live trading script
COPY live_trading_production.py .

# Create directories for logs and results
RUN mkdir -p logs results

# Run the script
CMD ["python", "live_trading_production.py"]