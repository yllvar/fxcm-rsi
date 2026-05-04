#!/bin/bash
# Live Trading Monitor - Run this to check status
# Save as: monitor_trading.sh

echo "================================================================"
echo "LIVE TRADING MONITOR - $(date)"
echo "================================================================"
echo ""

# Latest logs
echo "=== LATEST ACTIVITY (Last 5 checks) ==="
railway logs --tail 25 | grep -E "CHECKING SIGNALS|No signal"
echo ""

# RSI Status
echo "=== CURRENT RSI VALUES ==="
railway logs --tail 100 | grep "RSI=" | tail -4
echo ""

# Account Status
echo "=== ACCOUNT STATUS ==="
railway logs --tail 500 | grep -E "Balance:|Total Trades:|Open Positions:|Today's Trades:"
echo ""

# Check for signals
echo "=== SIGNAL CHECK (Last 200 lines) ==="
SIGNALS=$(railway logs --tail 200 | grep "SIGNAL:" | wc -l)
if [ "$SIGNALS" -gt 0 ]; then
    echo "⚠️  SIGNALS DETECTED: $SIGNALS"
    railway logs --tail 200 | grep "SIGNAL:"
else
    echo "✅ No signals (RSI in neutral range)"
fi
echo ""

# Check for errors
ERRORS=$(railway logs --tail 200 | grep -i "error\|exception\|traceback" | wc -l)
if [ "$ERRORS" -gt 0 ]; then
    echo "=== ⚠️  ERRORS DETECTED ==="
    railway logs --tail 200 | grep -i "error\|exception"
else
    echo "✅ No errors in last 200 lines"
fi
echo ""

# DXY Status
echo "=== DXY STATUS ==="
railway logs --tail 200 | grep "DXY fetched" | tail -1
echo ""

echo "================================================================"
echo "RSI ALERT THRESHOLDS:"
echo "  LONG pairs (USD/JPY, EUR/JPY): Need RSI < 30"
echo "  SHORT pairs (AUD/USD, USD/CAD): Need RSI > 70"
echo ""
echo "CURRENT DISTANCE TO THRESHOLD:"
railway logs --tail 100 | grep "RSI=" | tail -4 | while read line; do
    pair=$(echo "$line" | grep -o "Checking [A-Z/]*" | awk '{print $2}')
    rsi=$(echo "$line" | grep -o "RSI=[0-9.]*" | cut -d= -f2)
    echo "  $pair: RSI=$rsi"
done
echo "================================================================"