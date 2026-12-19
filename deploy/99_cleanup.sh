#!/usr/bin/env bash
# AFTER the course has graded the deployment: delete everything so nothing can cost money.   [AI-assisted (Claude)]
source "$(dirname "$0")/common.sh"
read -r -p "Delete the VM, the Cloud Run job, the scheduler, the images and the secrets in $PROJECT? Type yes: " ok
[ "$ok" = "yes" ] || { echo "cancelled"; exit 0; }
gcloud scheduler jobs delete "$SCHED" --location "$REGION" --quiet || true
gcloud run jobs delete "$JOB" --region "$REGION" --quiet || true
gcloud compute instances delete "$VM" --zone "$ZONE" --quiet || true
gcloud artifacts repositories delete cloud-run-source-deploy --location "$REGION" --quiet || true
gcloud secrets delete mobilite-mongo --quiet || true
gcloud secrets delete mobilite-pg --quiet || true
say "Deleted. Billing → Reports should show nothing new from tomorrow."
