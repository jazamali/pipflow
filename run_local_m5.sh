#!/usr/bin/env bash
# Run M5 scan every 5 minutes locally on your machine
# Usage: ./run_local_m5.sh
# For 24/7: run in tmux/screen or add to systemd

set -euo pipefail

cd "$(dirname "$0")"
source .venv/bin/activate

export OANDA_ENV=practice
# Secrets loaded from .env via python-dotenv in the scripts

echo "[$(date -u)] Starting local M5 scan loop (every 5 min)..."

while true; do
    MINUTE=$(date -u +%M)
    # Run at :00, :05, :10, :15, :20, :25, :30, :35, :40, :45, :50, :55
    # Sleep until next 5-min boundary
    SECONDS_UNTIL_NEXT=$(( (5 - (10#$MINUTE % 5)) * 60 - $(date -u +%S) ))
    if [ $SECONDS_UNTIL_NEXT -gt 0 ]; then
        echo "[$(date -u)] Sleeping ${SECONDS_UNTIL_NEXT}s until next 5-min candle close..."
        sleep $SECONDS_UNTIL_NEXT
    fi

    echo "[$(date -u)] Running M5 scan..."
    python scripts/publish_m5_snapshot.py || echo "Scan failed, continuing..."

    # Commit & push if changed
    if ! git diff --quiet dashboard/public/scan-snapshot.json dashboard/public/workspace-snapshot.json 2>/dev/null; then
        git config user.name "local-bot"
        git config user.email "local-bot@pipflow"
        git add dashboard/public/scan-snapshot.json dashboard/public/workspace-snapshot.json
        git commit -m "chore: local M5 scan snapshot $(date -u +%H:%M)" || true
        git pull --rebase origin main || true
        git push origin main || echo "Push failed (network?), will retry next cycle"
    fi
done