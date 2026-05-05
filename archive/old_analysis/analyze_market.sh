#!/bin/bash
# Live Market Analysis - Current State
# Generated: $(date)

echo "================================================================"
echo "CURRENT MARKET ANALYSIS - $(date '+%Y-%m-%d %H:%M:%S UTC')"
echo "================================================================"
echo ""

# Get last 50 checks
railway logs --tail 200 | grep "Checking" | tail -5
echo ""

echo "=== PAIR STATUS ==="
echo ""

# Get most recent data for each pair
echo "USD/JPY (LONG pair):"
railway logs --tail 200 | grep "USD/JPY:" | tail -1
railway logs --tail 100 | grep -A 1 "Checking USD/JPY" | grep "RSI=" | tail -1
echo ""

echo "EUR/JPY (LONG pair):"
railway logs --tail 200 | grep "EUR/JPY:" | tail -1
railway logs --tail 100 | grep -A 1 "Checking EUR/JPY" | grep "RSI=" | tail -1
echo ""

echo "AUD/USD (SHORT pair):"
railway logs --tail 200 | grep "AUD/USD:" | tail -1
railway logs --tail 100 | grep -A 1 "Checking AUD/USD" | grep "RSI=" | tail -1
echo ""

echo "USD/CAD (SHORT pair):"
railway logs --tail 200 | grep "USD/CAD:" | tail -1
railway logs --tail 100 | grep -A 1 "Checking USD/CAD" | grep "RSI=" | tail -1
echo ""

echo "=== DXY STATUS ==="
railway logs --tail 100 | grep "DXY fetched" | tail -1
railway logs --tail 100 | grep "DXY=" | tail -1
echo ""

echo "================================================================"