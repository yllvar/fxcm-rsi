#!/usr/bin/env python3
"""
VERIFY_DEPLOYMENT.py - MANDATORY verification before any claims
Run this BEFORE making ANY statement about version/backtest/deployment
"""
import subprocess
import os
import sys
import hashlib
import re

def run_cmd(cmd, cwd=None):
    """Run command and return output"""
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=cwd)
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except Exception as e:
        return "", str(e), 1

def verify_deployment():
    """Verify ACTUAL deployment state - NO GUESSING"""
    print("="*60)
    print("DEPLOYMENT VERIFICATION - READ-ONLY FACTS")
    print("="*60)
    
    # 1. Git state
    script_dir = os.path.dirname(os.path.abspath(__file__))
    commit_short, _, _ = run_cmd("git rev-parse --short HEAD", cwd=script_dir)
    commit_full, _, _ = run_cmd("git rev-parse HEAD", cwd=script_dir)
    status, _, _ = run_cmd("git status --porcelain", cwd=script_dir)
    is_dirty = "YES (UNCOMMITED CHANGES)" if status else "NO (clean)"
    
    print(f"\n[1] GIT STATE:")
    print(f"    Commit (short): {commit_short}")
    print(f"    Commit (full): {commit_full}")
    print(f"    Working tree: {is_dirty}")
    
    # 2. File MD5 (immutable fingerprint)
    file_path = os.path.join(script_dir, "live_trading_production.py")
    if os.path.exists(file_path):
        with open(file_path, 'rb') as f:
            file_hash = hashlib.md5(f.read()).hexdigest()[:8]
        
        # Check version string in file
        with open(file_path, 'r') as f:
            content = f.read()
            version_match = re.search(r'v5\.\d+', content)
            version_in_file = version_match.group(0) if version_match else "NOT FOUND"
            
        print(f"\n[2] FILE FINGERPRINT:")
        print(f"    File: {file_path}")
        print(f"    MD5 (first 8): {file_hash}")
        print(f"    Version string in code: {version_in_file}")
    else:
        print(f"\n[2] FILE: NOT FOUND")
    
    # 3. Railway state (requires CLI)
    print(f"\n[3] RAILWAY CLI:")
    whoami, _, _ = run_cmd("railway whoami")
    print(f"    Logged in as: {whoami if whoami else 'NOT LOGGED IN'}")
    
    status, _, _ = run_cmd("railway status")
    if status:
        print(f"    Status output:")
        for line in status.split('\n'):
            print(f"        {line}")
    
    print(f"\n[4] TO GET LIVE LOGS (run manually):")
    print(f"    railway logs --tail 100 | grep -E 'VERSION|v5\\.|HYBRID'")
    
    print("\n" + "="*60)
    print("END OF VERIFICATION - Use these FACTS only")
    print("="*60)

if __name__ == "__main__":
    verify_deployment()
