#!/bin/bash
# 
# YouTube Subscription Playlist Sync - Dry Run
# 
# Run the playlist sync in dry-run mode to see what would be added
# without making any actual changes.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$(dirname "$SCRIPT_DIR")")"

cd "$PROJECT_DIR"

echo "Running yt-sub-playlist in DRY RUN mode..."
echo "This will show what videos would be added without making changes."
echo ""

uv run python -m yt_sub_playlist --dry-run --verbose "$@"