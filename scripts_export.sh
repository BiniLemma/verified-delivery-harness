#!/usr/bin/env bash
# Packs the harness's records for review. Leaves out desk.db, which holds the run's app token.
cd "$(dirname "$0")"
tar czf /mnt/c/Users/itbin/Downloads/w2-data.tgz --exclude='data/desk.db*' data $( [ -d conversations ] && echo conversations )
echo "Saved to your Windows Downloads folder as w2-data.tgz"
