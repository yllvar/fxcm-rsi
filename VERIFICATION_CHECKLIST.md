# VERIFICATION CHECKLIST - MANDATORY BEFORE ANY CLAIM

## THIS CHECKLIST MUST BE FOLLOWED BEFORE MAKING ANY STATEMENT

### WHEN CLAIMING "vX.X IS RUNNING":
- [ ] Read ACTUAL log output (not cached, not assumed)
- [ ] Run `railway logs --tail 100 | grep -E "VERSION|v5\."` 
- [ ] Verify commit hash matches: `git rev-parse --short HEAD`
- [ ] Confirm deployment ID matches Railway dashboard
- [ ] Check IMMUTABLE FINGERPRINT in logs shows correct commit

### WHEN CLAIMING "BACKTEST SHOWS X% WR":
- [ ] Run the ACTUAL backtest script
- [ ] Count trades manually: `grep -c "SIGNAL:" backtest.log`
- [ ] Verify the script uses correct logic (read the code)
- [ ] Check ALL 3 pairs are included
- [ ] Post ACTUAL trade-by-trade output, not summaries

### WHEN CLAIMING "CODE IS FIXED":
- [ ] Read the ACTUAL file at the line numbers claimed
- [ ] Run `grep -n "search_term" file.py` to verify
- [ ] Test the fix actually works (run script, check output)
- [ ] Never claim "FIXED" without seeing proof

### WHEN CLAIMING "DEPLOYMENT SUCCESSFUL":
- [ ] Check Railway status: `railway status`
- [ ] Read startup logs for version banner
- [ ] Verify NO import errors in logs
- [ ] Confirm "Connected to FXCM" message appears
- [ ] Check all 3 pairs are being monitored

### RED FLAGS (STOP IMMEDIATELY):
- ❌ "I think..." / "Probably..." / "Likely..."
- ❌ Making claims without tool output
- ❌ Trusting cached information
- ❌ Guessing version numbers
- ❌ Inventing backtest results
- ❌ Saying "should be" instead of "IS"

### REQUIRED FORMAT FOR CLAIMS:
```
✅ VERIFIED: [Tool output showing proof]
NOT: [My assumption/guess]
```

## PENALTY FOR VIOLATION:
If I make unverified claims, the user should:
1. Point out the exact line where I lied
2. Require me to run the verification tool
3. Make me admit the mistake explicitly
4. Force me to re-verify from scratch
