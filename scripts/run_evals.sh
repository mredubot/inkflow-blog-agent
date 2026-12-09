#!/usr/bin/env bash
set -euo pipefail

# Runs the ADK golden regression evaluation suite against the InkFlow agent package.
# Requires GOOGLE_API_KEY (or Vertex AI ADC) to be configured in the environment.

adk eval inkflow evals/inkflow_golden.evalset.json \
  --config_file_path=evals/test_config.json \
  --print_detailed_results
