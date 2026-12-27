#!/bin/bash
# 
# YouTube Subscription Playlist Sync - Quota Usage Simulator
# 
# Run the quota simulator to estimate API usage and costs.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$(dirname "$SCRIPT_DIR")")"

cd "$PROJECT_DIR"

echo "Running YouTube API quota usage simulator..."
echo "This estimates quota costs based on typical usage patterns."
echo ""

uv run python yt_sub_playlist/scripts/quota_simulator.py