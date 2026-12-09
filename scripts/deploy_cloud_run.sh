#!/usr/bin/env bash
set -euo pipefail

# Deploys InkFlow to Google Cloud Run (with ADK Web UI) using the official ADK CLI.
: "${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT before deploying}"
GOOGLE_CLOUD_LOCATION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
SERVICE_NAME="${INKFLOW_SERVICE_NAME:-inkflow-blog-agent}"

adk deploy cloud_run \
  --project="${GOOGLE_CLOUD_PROJECT}" \
  --region="${GOOGLE_CLOUD_LOCATION}" \
  --service_name="${SERVICE_NAME}" \
  --app_name="inkflow" \
  --with_ui \
  inkflow
