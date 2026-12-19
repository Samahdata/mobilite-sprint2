#!/usr/bin/env bash
# Step 0 — APIs, permissions and secrets. Safe to run again.   [AI-assisted (Claude)]
source "$(dirname "$0")/common.sh"

[ -f .env ] || { echo "No .env in $(pwd). Upload the project folder WITH its .env first."; exit 1; }
MONGO="$(env_value MONGODB_URI)"; PG="$(env_value DATABASE_URL)"
[ -n "$MONGO" ] && [ -n "$PG" ] || { echo ".env must contain MONGODB_URI and DATABASE_URL"; exit 1; }

say "Project: $PROJECT  (region $REGION)"
say "Enabling the APIs (1–2 min the first time)"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  cloudscheduler.googleapis.com secretmanager.googleapis.com compute.googleapis.com logging.googleapis.com

say "Permissions for the default compute service account (builds, secrets, scheduler → job)"
for role in roles/cloudbuild.builds.builder roles/secretmanager.secretAccessor roles/run.invoker roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role="$role" --condition=None --quiet >/dev/null
  echo "  granted $role"
done

say "Secrets in Secret Manager (values read from .env, never printed)"
put_secret() {   # create the secret, or add a new version if it exists
  if gcloud secrets describe "$1" >/dev/null 2>&1; then
    printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=- >/dev/null
  else
    printf '%s' "$2" | gcloud secrets create "$1" --replication-policy=automatic --data-file=- >/dev/null
  fi
  echo "  $1: ok"
}
put_secret mobilite-mongo "$MONGO"
put_secret mobilite-pg "$PG"

say "Alert: e-mail when a Cloud Run execution fails (exit 1)"
read -r -p "   Your e-mail for failure alerts (Enter to skip): " EMAIL
set +e   # the alert is optional: a problem here must not stop the setup
if [ -n "$EMAIL" ]; then
  gcloud services enable monitoring.googleapis.com
  CH="$(gcloud beta monitoring channels list --filter="labels.email_address=\"$EMAIL\"" --format='value(name)' | head -1)"
  [ -n "$CH" ] || CH="$(gcloud beta monitoring channels create --display-name="mobilite alerts" --type=email \
                         --channel-labels=email_address="$EMAIL" --format='value(name)')"
  if ! gcloud alpha monitoring policies list --filter='displayName="mobilite-etl failed execution"' --format='value(name)' | grep -q .; then
    cat > /tmp/policy.json <<JSON
{
  "displayName": "mobilite-etl failed execution",
  "combiner": "OR",
  "conditions": [{
    "displayName": "Cloud Run job execution failed",
    "conditionThreshold": {
      "filter": "resource.type = \"cloud_run_job\" AND resource.labels.job_name = \"$JOB\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\"",
      "aggregations": [{"alignmentPeriod": "300s", "perSeriesAligner": "ALIGN_DELTA", "crossSeriesReducer": "REDUCE_SUM"}],
      "comparison": "COMPARISON_GT", "thresholdValue": 0, "duration": "0s", "trigger": {"count": 1}
    }
  }],
  "notificationChannels": ["$CH"],
  "alertStrategy": {"autoClose": "1800s"}
}
JSON
    gcloud alpha monitoring policies create --policy-from-file=/tmp/policy.json >/dev/null && echo "  alert policy created → $EMAIL"
  else
    echo "  alert policy already exists"
  fi
fi
set -e

say "Done. Next:  bash deploy/01_path_b_cloud_run.sh"
