#!/usr/bin/env bash
# Deploy Category Desk to Cloud Run (asia-south1). Run from anywhere; builds from app/ with Cloud Build.
# OPEN_DEMO=1: no passcode needed for calls or console writes (all spend caps stay); the passcode still guards /api/reset and the unredacted policy numbers.
# Secrets (gemini-api-key, demo-passcode) live in Secret Manager; the runtime SA needs secretAccessor + roles/datastore.user.
set -euo pipefail
cd "$(dirname "$0")/.."
ACCOUNT="${GCLOUD_ACCOUNT:-$(gcloud config get-value account 2>/dev/null)}"
PROJECT="${GCLOUD_PROJECT:-category-desk-1210-5423}"
export PATH="$PATH:/opt/homebrew/share/google-cloud-sdk/bin"

gcloud --quiet --account="$ACCOUNT" --project="$PROJECT" run deploy category-desk \
  --source . \
  --region asia-south1 \
  --session-affinity \
  --timeout=3600 \
  --min-instances=0 \
  --max-instances=1 \
  --concurrency 20 \
  --allow-unauthenticated \
  --set-env-vars "STORE=firestore,MODE=live,GOOGLE_CLOUD_PROJECT=$PROJECT,MAX_CALL_MINUTES=10,MAX_CALL_MINUTES_PER_DAY=120,MAX_CONCURRENT_CALLS=3,OPEN_DEMO=1,PUBLIC_BASE_URL=https://category-desk-32541678980.asia-south1.run.app,ALLOWED_ORIGINS=https://category-desk-xmrrwni5iq-el.a.run.app" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest,DEMO_PASSCODE=demo-passcode:latest"
