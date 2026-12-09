#!/usr/bin/env bash
set -euo pipefail

# Deploys InkFlow to Vertex AI Agent Engine using the official ADK CLI.
: "${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT before deploying}"
GOOGLE_CLOUD_LOCATION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
STAGING_BUCKET="${INKFLOW_STAGING_BUCKET:-gs://${GOOGLE_CLOUD_PROJECT}-inkflow-blog-agent-staging-dev}"

adk deploy agent_engine \
  --project="${GOOGLE_CLOUD_PROJECT}" \
  --region="${GOOGLE_CLOUD_LOCATION}" \
  --staging_bucket="${STAGING_BUCKET}" \
  --display_name="InkFlow Blog Publisher Agent" \
  inkflow
