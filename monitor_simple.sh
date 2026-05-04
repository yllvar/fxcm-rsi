#!/bin/bash
# Simple monitoring script for Railway trading logs

echo "========================================"
echo "TRADING MONITOR - Started at $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "========================================"
echo ""

while true; do
    echo "[$(date -u '+%H:%M:%S')] Checking logs..."
    
    # Get latest logs
    LOGS=$(railway logs --lines 100 2>&1)
    
    # Check for trades
    if echo "$LOGS" | grep -q "Position opened\|TRADE"; then
        echo "✅ TRADE DETECTED!"
        echo "$LOGS" | grep "Position opened\|TRADE" | tail -5
    fi
    
    # Check for DI changes
    DI_CHANGES=$(echo "$LOGS" | grep "DI DEBUG" | tail -6)
    if [ -n "$DI_CHANGES" ]; then
        echo "📊 DI Values:"
        echo "$DI_CHANGES" | grep "Final\|Trend direction"
    fi
    
    # Check for economic alerts
    if echo "$LOGS" | grep -q "ECONOMIC\|Rate Differential"; then
        echo "📊 ECONOMIC ALERT!"
        echo "$LOGS" | grep "ECONOMIC\|Rate Differential" | tail -10
    fi
    
    # Check for errors
    if echo "$LOGS" | grep -q "ERROR\|Exception"; then
        echo "❌ ERROR DETECTED!"
        echo "$LOGS" | grep "ERROR\|Exception" | tail -5
    fi
    
    # Show current status
    echo ""
    echo "Current Status:"
    echo "$LOGS" | grep "Regime=" | tail -3
    echo ""
    
    # Wait for next check
    sleep 60
done
