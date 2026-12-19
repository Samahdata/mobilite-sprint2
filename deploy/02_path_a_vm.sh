#!/usr/bin/env bash
# Path A — no Docker: a free e2-micro Compute Engine VM, a venv, and cron.   [AI-assisted (Claude)]
# Run from Cloud Shell, in the project folder. Copies the project (with .env) to the VM and sets it up there.
source "$(dirname "$0")/common.sh"

if gcloud compute instances describe "$VM" --zone "$ZONE" >/dev/null 2>&1; then
  say "VM $VM already exists"
else
  say "Create the VM (e2-micro + 30 GB standard disk = free tier in $ZONE)"
  gcloud compute instances create "$VM" --zone "$ZONE" --machine-type e2-micro \
    --image-family debian-12 --image-project debian-cloud --boot-disk-size 30GB --boot-disk-type pd-standard --quiet
fi

say "Wait until SSH answers (the first time Cloud Shell also creates an SSH key: just press Enter if asked)"
for i in $(seq 1 20); do
  gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command "true" >/dev/null 2>&1 && break
  echo "   not yet… ($i)"; sleep 10
done

say "Copy the project to the VM (with .env, without local data)"
tar czf /tmp/mobilite.tgz --exclude=./.venv --exclude=./.git --exclude=./data/silver --exclude=./data/gold.db \
  --exclude=./data/bronze/_mongo_fallback --exclude=./data/logs --exclude=./data/demo --exclude=./notebooks \
  --exclude='./data/bronze/bixi/*/*' --exclude='*.ipynb' --exclude=__pycache__ .
gcloud compute scp /tmp/mobilite.tgz "$VM":~/mobilite.tgz --zone "$ZONE" --quiet
rm -f /tmp/mobilite.tgz

say "Set up and run on the VM (5–10 min: install Python packages, 2 ok runs, 1 gated failure, cron)"
gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command \
  "rm -rf ~/mobilite && mkdir -p ~/mobilite && tar xzf ~/mobilite.tgz -C ~/mobilite && rm ~/mobilite.tgz && bash ~/mobilite/deploy/vm_setup.sh"

say "Bring the evidence back to Cloud Shell"
gcloud compute scp "$VM":~/mobilite/docs/deploy_evidence/path_a_vm.md "$EVID/path_a_vm.md" --zone "$ZONE" --quiet
echo "   wrote $EVID/path_a_vm.md"
say "Done. In 12 minutes run:  bash deploy/04_vm_after_cron.sh   (collects the scheduled run's log, removes the test line)"
