#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if ! docker info >/dev/null 2>&1; then
  echo "Start Docker Desktop, wait until it is ready, then run this file again."
  read -r -p "Press Enter to close."
  exit 1
fi
docker compose up --build -d
address="$(docker compose port web 8080)"
url="http://localhost:${address##*:}"
echo "Fieldwork is starting at $url"
for attempt in {1..60}; do
  if curl -fsS "$url/api/health" >/dev/null 2>&1; then
    open "$url"
    exit 0
  fi
  sleep 1
done
echo "Startup is taking longer than expected. Run: docker compose logs"
