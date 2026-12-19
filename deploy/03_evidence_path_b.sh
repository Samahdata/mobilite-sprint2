#!/usr/bin/env bash
# Collects Path B evidence into docs/deploy_evidence/ (no secret values: secrets appear by NAME only).   [AI-assisted (Claude)]
source "$(dirname "$0")/common.sh"
OUT="$EVID/path_b_cloud_run.md"
{
  echo "# Path B evidence — Cloud Run Job + Cloud Scheduler"
  echo; echo "Collected $(date -u +%Y-%m-%dT%H:%MZ) · project \`$PROJECT\` · region \`$REGION\`"
  echo; echo "## Scheduler configuration"; echo '```'
  gcloud scheduler jobs describe "$SCHED" --location "$REGION" --format="yaml(name,schedule,timeZone,state,httpTarget.uri,httpTarget.httpMethod,lastAttemptTime,status)"
  echo '```'
  echo; echo "## Job configuration (secrets by name only)"; echo '```'
  gcloud run jobs describe "$JOB" --region "$REGION" --format="yaml(metadata.name,spec.template.spec.template.spec.containers[0].image,spec.template.spec.template.spec.containers[0].args,spec.template.spec.template.spec.containers[0].env,spec.template.spec.template.spec.containers[0].resources)"
  echo '```'
  echo; echo "## Executions (newest first) — succeeded vs failed"; echo '```'
  gcloud run jobs executions list --job "$JOB" --region "$REGION" --limit 10 \
    --format="table(metadata.name,status.completionTime,status.succeededCount,status.failedCount)"
  echo '```'
  for ex in $(gcloud run jobs executions list --job "$JOB" --region "$REGION" --limit 6 --format="value(metadata.name)"); do
    echo; echo "## Log of $ex"; echo '```'
    gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$ex\"" \
      --limit 40 --order asc --format="value(textPayload)" | grep -v '^$' | tail -25
    echo '```'
  done
} > "$OUT"
echo "   wrote $OUT"
grep -Eiq 'mongodb\+srv://|postgresql://[^ ]*@' "$OUT" && echo "!! a connection string appeared in the evidence — do not commit it" || echo "   checked: no connection string in the evidence"
