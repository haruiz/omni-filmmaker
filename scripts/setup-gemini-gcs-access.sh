#!/usr/bin/env bash
# Grant the Gemini service agent read access to the configured image bucket.
# Usage: ./scripts/setup-gemini-gcs-access.sh [--login]
# --login also configures local application-default credentials interactively.
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
login_adc=false
case "${1:-}" in
  "") ;;
  --login) login_adc=true ;;
  *) echo "Usage: $0 [--login]" >&2; exit 2 ;;
esac
if [[ $# -gt 1 ]]; then
  echo "Usage: $0 [--login]" >&2
  exit 2
fi
command -v gcloud >/dev/null || { echo "Install the Google Cloud CLI first." >&2; exit 1; }

if [[ -x "$repo_root/.venv/bin/python" ]]; then
  python_command=("$repo_root/.venv/bin/python")
else
  command -v uv >/dev/null || { echo "Run uv sync in the repository first." >&2; exit 1; }
  python_command=(uv run --project "$repo_root" --no-sync python)
fi

# Parse dotenv as data, never execute its contents or print credentials.
# Exported variables override .env, matching application settings precedence.
config="$("${python_command[@]}" - "$repo_root/.env" <<'PY'
import os
import re
import sys

from dotenv import dotenv_values

values = dotenv_values(sys.argv[1])
project = os.environ.get("GOOGLE_CLOUD_PROJECT", values.get("GOOGLE_CLOUD_PROJECT"))
bucket = os.environ.get("GCS_BUCKET_NAME", values.get("GCS_BUCKET_NAME"))
if not project or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
    sys.exit("Set a valid GOOGLE_CLOUD_PROJECT in .env or the environment.")
if not bucket or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]", bucket):
    sys.exit("Set GCS_BUCKET_NAME to a bucket name, without gs:// or a path.")
print(project + "\t" + bucket)
PY
)"
IFS=$'\t' read -r gemini_project_id image_bucket <<< "$config"

echo "Gemini project: $gemini_project_id"
echo "Image bucket: gs://$image_bucket"
echo "GOOGLE_CLOUD_PROJECT must be the project that owns your Gemini API key."

gcloud services enable generativelanguage.googleapis.com \
  --project="$gemini_project_id"

gemini_service_agent="$(gcloud beta services identity create \
  --service=generativelanguage.googleapis.com \
  --project="$gemini_project_id" \
  --format='value(email)')"

if [[ -z "$gemini_service_agent" || "$gemini_service_agent" != *@*.gserviceaccount.com ]]; then
  echo "Could not obtain the Gemini service-agent email; no bucket grant was attempted." >&2
  exit 1
fi

# Newly created service agents may take time to become visible to bucket IAM.
# Retry only that specific propagation error, never permission/policy failures.
for ((attempt = 1; attempt <= 13; attempt++)); do
  if grant_output="$(gcloud storage buckets add-iam-policy-binding "gs://$image_bucket" \
    --member="serviceAccount:$gemini_service_agent" \
    --role="roles/storage.objectViewer" \
    --format=none 2>&1)"; then
    break
  else
    grant_status=$?
  fi
  if [[ "$grant_output" != *"Service account $gemini_service_agent does not exist"* ]]; then
    printf '%s\n' "$grant_output" >&2
    exit "$grant_status"
  fi
  if [[ "$attempt" -eq 13 ]]; then
    printf '%s\n' "$grant_output" >&2
    echo "Service-agent visibility is still pending after 2 minutes. Wait and rerun this script. No bucket access grant was confirmed." >&2
    exit "$grant_status"
  fi
  echo "Waiting for the new Gemini service agent to become visible to IAM ($attempt/12)…"
  sleep 10
done

if [[ "$login_adc" == true ]]; then
  gcloud auth application-default login \
    --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/devstorage.read_only"
  gcloud auth application-default set-quota-project "$gemini_project_id"
fi

echo "Granted bucket read access to $gemini_service_agent."
echo "Restart the production runtime before retrying."
