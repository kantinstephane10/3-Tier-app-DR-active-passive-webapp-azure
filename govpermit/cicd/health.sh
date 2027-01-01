#!/usr/bin/env bash
set -euo pipefail
for attempt in {1..20}; do
  if curl -fsS --max-time 1 http://127.0.0.1:8000/api/health | grep -q '"status":"ok"' &&
     curl -fsS --max-time 1 http://127.0.0.1:8000/ | grep -q 'GovPermit'; then
    exit 0
  fi
  sleep 1
done
exit 1
