#!/usr/bin/env bash
# Path B — Docker image → Cloud Run Job, triggered monthly by Cloud Scheduler.   [AI-assisted (Claude)]
# Builds from the Dockerfile with Cloud Build (no Docker needed on your computer).
source "$(dirname "$0")/common.sh"

say "Build the image and create/update the Cloud Run Job (5–8 min the first time)"
gcloud run jobs deploy "$JOB" --source . --region "$REGION" --quiet \
  --set-secrets "MONGODB_URI=mobilite-mongo:latest,DATABASE_URL=mobilite-pg:latest" \
  --service-account "$SA" --cpu 1 --memory 2Gi --task-timeout 30m --max-retries 0 \
  --args="--sample"

say "A small Python environment in Cloud Shell to read the counts in Neon (1–2 min, once)"
[ -x "$HOME/.mobvenv/bin/python" ] || python3 -m venv "$HOME/.mobvenv"
"$HOME/.mobvenv/bin/pip" install -q -r requirements-prod.txt
COUNTS="$EVID/path_b_idempotency.md"
echo "# Path B — idempotency (same data, two Cloud Run executions)" > "$COUNTS"

say "Run 1 (ok expected) — wait for it"
gcloud run jobs execute "$JOB" --region "$REGION" --wait || true
REQUIRE_REMOTE=1 "$HOME/.mobvenv/bin/python" tools/gold_counts.py "after Cloud Run execution 1" | tee -a "$COUNTS"

say "Run 2, same data (idempotency: gold counts must not change)"
gcloud run jobs execute "$JOB" --region "$REGION" --wait || true
REQUIRE_REMOTE=1 "$HOME/.mobvenv/bin/python" tools/gold_counts.py "after Cloud Run execution 2" | tee -a "$COUNTS"

say "Run 3: a file with an unknown header (failure expected → execution marked FAILED, exit 1)"
gcloud run jobs execute "$JOB" --region "$REGION" --args="--file,data/demo/new_format_2026.csv" --wait \
  && echo "!! expected a failure" || echo "   failed as expected (exit 1)"

say "Run 4: a quality-gate failure (is_member = 2) — failure expected"
gcloud run jobs execute "$JOB" --region "$REGION" --args="--file,data/demo/bad_member_2019.csv" --wait \
  && echo "!! expected a failure" || echo "   failed as expected (exit 1)"

say "Cloud Scheduler: 6th of every month at 06:15, Montréal time"
URI="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$JOB:run"
if gcloud scheduler jobs describe "$SCHED" --location "$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$SCHED" --location "$REGION" --schedule="15 6 6 * *" --time-zone="America/Toronto" \
    --uri="$URI" --http-method POST --oauth-service-account-email "$SA" --quiet
else
  gcloud scheduler jobs create http "$SCHED" --location "$REGION" --schedule="15 6 6 * *" --time-zone="America/Toronto" \
    --uri="$URI" --http-method POST --oauth-service-account-email "$SA" --quiet
fi

say "Trigger the schedule once now (shows Scheduler → Job works without waiting for the 6th)"
gcloud scheduler jobs run "$SCHED" --location "$REGION"
echo "   waiting 120 s for that execution to finish…"; sleep 120

say "Save the evidence"
bash "$(dirname "$0")/03_evidence_path_b.sh"
say "Done. Next:  bash deploy/02_path_a_vm.sh"
