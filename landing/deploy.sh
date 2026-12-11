#!/usr/bin/env bash
# Build the landing page and deploy it to Cloud Run. Use --dry-run to build only.
set -euo pipefail
cd "$(dirname "$0")"

DRY=0
for a in "$@"; do [ "$a" = "--dry-run" ] && DRY=1; done

echo "==> Building (npm ci && npm run build)"
npm ci
npm run build
[ -f dist/index.html ] || { echo "ERROR: dist/index.html missing after build" >&2; exit 1; }
echo "==> Build ok: $(du -sh dist | cut -f1) in dist/"

if [ "$DRY" = "1" ]; then
  echo "==> --dry-run: skipping deploy"
  exit 0
fi

echo "==> gcloud account: $(gcloud config get-value account 2>/dev/null) | project: category-desk-1210-5423"
echo "==> Deploying to Cloud Run (category-desk-site, asia-south1)"
gcloud run deploy category-desk-site \
  --source . \
  --region asia-south1 \
  --project category-desk-1210-5423 \
  --allow-unauthenticated \
  --port 8080

URL="$(gcloud run services describe category-desk-site --region asia-south1 --project category-desk-1210-5423 --format='value(status.url)')"
echo "==> Live at: ${URL}"
