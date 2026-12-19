#!/usr/bin/env bash
# Run ~12 minutes after 02_path_a_vm.sh: adds the cron-triggered run's log to the evidence and removes the test line.   [AI-assisted (Claude)]
source "$(dirname "$0")/common.sh"
say "Collect the scheduled (cron) run and remove the every-5-minutes test line"
gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command '
  cd ~/mobilite
  { echo; echo "## Run started by cron (data/logs/cron.log, last lines)"; echo "\`\`\`"; tail -8 data/logs/cron.log 2>/dev/null || echo "(no cron run yet — wait 5 more minutes and run this script again)"; echo "\`\`\`"; } >> docs/deploy_evidence/path_a_vm.md
  flock /tmp/mobilite.lock true   # wait if a cron run is still going
  .venv/bin/python tools/gold_counts.py "after the cron run (same counts = idempotent)" >> docs/deploy_evidence/path_a_vm.md
  crontab -l | grep -v TEST-REMOVE | crontab -
  { echo; echo "## crontab -l after removing the test line"; echo "\`\`\`"; crontab -l; echo "\`\`\`"; } >> docs/deploy_evidence/path_a_vm.md
  echo "test line removed"'
gcloud compute scp "$VM":~/mobilite/docs/deploy_evidence/path_a_vm.md "$EVID/path_a_vm.md" --zone "$ZONE" --quiet
grep -Eiq 'mongodb\+srv://|postgresql://[^ ]*@' "$EVID/path_a_vm.md" && echo "!! a connection string appeared — do not commit it" || echo "   checked: no connection string in the evidence"
say "Done. Evidence: $EVID/path_a_vm.md and $EVID/path_b_*.md — download them (⋮ → Download) into docs/deploy_evidence/ on your computer."
