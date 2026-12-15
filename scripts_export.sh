#!/usr/bin/env bash
# Packs the harness's records (no secrets are stored in them) for review: data/ and conversations/.
cd "$(dirname "$0")"
tar czf /mnt/c/Users/itbin/Downloads/w2-data.tgz data conversations 2>/dev/null
echo "Saved to your Windows Downloads folder as w2-data.tgz"
