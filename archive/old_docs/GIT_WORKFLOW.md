# Git Workflow Guide

## Repository Information

- **GitHub:** https://github.com/yllvar/fxcm-stats-arb
- **Local Path:** `/Users/apple/ForexConnectAPI-master/statistical_arbitrage`
- **Remote:** `origin` → `git@github.com:yllvar/fxcm-stats-arb.git`
- **Branch:** `main`

## Quick Commands

### Daily Workflow

```bash
# Check status
git status

# View changes
git diff

# Stage changes
git add .

# Commit changes
git commit -m "Your message here"

# Push to GitHub
git push

# Pull latest changes
git pull
```

### After Making Changes

```bash
# 1. Check what changed
git status --short

# 2. Stage specific files
git add src/strategy/usdjpy_trend.py
git add paper_trading/engine.py

# OR stage all changes
git add .

# 3. Commit with descriptive message
git commit -m "Fix: Update stop loss logic for H1 volatility"

# 4. Push to GitHub
git push
```

## Commit Message Format

```
<type>: <subject>

<body (optional)>

Types:
- feat:     New feature
- fix:      Bug fix
- docs:     Documentation changes
- style:    Formatting, missing semicolons, etc.
- refactor: Code restructuring
- test:     Adding tests
- chore:    Maintenance tasks
```

## Branches

### Create Feature Branch

```bash
# Create branch
git checkout -b feature/improve-stop-loss

# Work on feature
git add .
git commit -m "feat: Add volatility-based stop loss"
git push -u origin feature/improve-stop-loss

# Create pull request on GitHub

# After merge, switch back
git checkout main
git pull
```

### Hotfix Branch

```bash
# Create hotfix
git checkout -b hotfix/fix-pip-calculation

# Fix issue
git add .
git commit -m "fix: Correct JPY pip calculation"
git push -u origin hotfix/fix-pip-calculation

# Merge to main after PR
git checkout main
git pull
```

## Undoing Changes

### Discard Local Changes

```bash
# Discard changes to specific file
git checkout -- filename.py

# Discard all local changes
git checkout -- .
```

### Undo Last Commit

```bash
# Undo commit but keep changes
git reset --soft HEAD~1

# Undo commit and discard changes
git reset --hard HEAD~1
```

### Amend Last Commit

```bash
# Add more files to last commit
git add forgotten_file.py
git commit --amend -m "Updated commit message"
```

## Syncing with GitHub

### Fetch vs Pull

```bash
# Check for updates without merging
git fetch origin

# Pull and merge
git pull origin main

# Pull and rebase (cleaner history)
git pull --rebase origin main
```

### Force Push (Use Carefully!)

```bash
# Only use if you know what you're doing
git push --force origin main
```

## Tagging

### Create Version Tags

```bash
# Create tag
git tag -a v1.2.0 -m "Version 1.2.0: Bug fixes for intrabar stops"

# Push tags
git push origin --tags

# List tags
git tag

# Checkout specific tag
git checkout v1.2.0
```

## .gitignore

Files excluded from git:
- `data/` - Market data (proprietary)
- `paper_trading_results/` - Session results
- `results/` - Backtest outputs
- `validation_results/` - Validation data
- `logs/` - Log files
- `*.png` - Charts
- `*.csv` - Generated CSVs
- `.env*` - Environment variables

## Railway Integration

### Option 1: GitHub Auto-Deploy

1. Go to Railway Dashboard
2. Link GitHub repository
3. Enable auto-deploy on `main` branch
4. Future: `git push` → auto-deploy to Railway

### Option 2: Manual Railway Deploy

```bash
# Option A: Railway CLI (current)
railway up --detach

# Option B: GitHub integration (future)
git push origin main  # Railway auto-deploys
```

## Best Practices

### 1. Commit Often

```bash
# Good: Small, focused commits
git commit -m "fix: Update pip calculation for JPY pairs"
git commit -m "feat: Add intrabar stop loss checking"
git commit -m "docs: Update performance results"

# Bad: One giant commit
git commit -m "fix: Fixed everything"
```

### 2. Pull Before Push

```bash
# Always pull before pushing
git pull --rebase origin main
git push
```

### 3. Write Descriptive Messages

```bash
# Good
git commit -m "fix: Correct JPY pip calculation formula

The pip calculation was using the wrong formula for JPY pairs.
Fixed to multiply by 100 instead of dividing by entry price
and multiplying by 10000.

- OLD: pips = (diff / entry) * 10000
- NEW: pips = diff * 100

Fixes #123"

# Bad
git commit -m "fixed bug"
```

### 4. Use Branches for Features

```bash
# Create feature branch
git checkout -b feature/add-trailing-stop

# Work on feature
# ...

# Push and create PR
git push -u origin feature/add-trailing-stop
```

## Common Workflows

### Update Documentation

```bash
# Edit files
vim docs/USDJPY_TREND_STRATEGY.md

# Stage and commit
git add docs/USDJPY_TREND_STRATEGY.md
git commit -m "docs: Add intrabar stop loss explanation"

# Push
git push
```

### Fix Bug

```bash
# Fix code
vim src/strategy/usdjpy_trend.py

# Test fix
pytest tests/unit/test_strategy.py

# Commit
git add src/strategy/usdjpy_trend.py
git commit -m "fix: Update stop calculation for edge cases"

# Push
git push
```

### Add New Feature

```bash
# Create branch
git checkout -b feature/volatility-filter

# Implement feature
vim src/risk/risk_manager.py

# Test
pytest

# Commit
git add .
git commit -m "feat: Add volatility-based entry filter

- Calculate ATR for volatility measurement
- Skip entries when ATR > 15 pips
- Improve win rate by avoiding volatile periods"

# Push and create PR
git push -u origin feature/volatility-filter
```

## Troubleshooting

### Merge Conflicts

```bash
# Pull latest
git pull

# If conflict occurs
# Edit conflicted files manually
# Look for <<<<<<< HEAD markers
# Resolve conflicts

# Stage resolved files
git add resolved_file.py

# Continue merge
git commit
```

### Detached HEAD

```bash
# If you see "detached HEAD" state
git checkout main

# Or create branch from current position
git checkout -b new-branch-name
```

### Undo Push (If No One Has Pulled)

```bash
# Undo last commit and push
git reset --soft HEAD~1
git push --force origin main
```

## Git Aliases (Optional)

Add to `~/.gitconfig`:

```ini
[alias]
    co = checkout
    br = branch
    ci = commit
    st = status
    unstage = reset HEAD --
    last = log -1 HEAD
    visual = log --graph --oneline --all
```

Usage:
```bash
git co main
git st
git ci -m "message"
git visual
```

## GitHub Integration

### Pull Requests

1. Create feature branch
2. Push to GitHub
3. Go to github.com/yllvar/fxcm-stats-arb
4. Click "Compare & pull request"
5. Add description
6. Click "Create pull request"
7. Merge after review

### Issues

1. Go to "Issues" tab on GitHub
2. Click "New issue"
3. Add title and description
4. Submit

### Reference in Commits

```bash
# Reference issue in commit
git commit -m "fix: Update stop loss logic

Closes #42"
```

## Resources

- [Git Documentation](https://git-scm.com/doc)
- [GitHub Guides](https://guides.github.com/)
- [Pro Git Book](https://git-scm.com/book/en/v2)
- [Conventional Commits](https://www.conventionalcommits.org/)

---

**Repository:** `yllvar/fxcm-stats-arb`
**Initialized:** 2026-04-03
**First Commit:** `a9d8e3d`