#!/usr/bin/env bash
# Runs ON THE VM (called by 02_path_a_vm.sh). Debian 12, e2-micro (1 GB RAM).   [AI-assisted (Claude)]
set -euo pipefail
cd ~/mobilite
mkdir -p data/logs docs/deploy_evidence
OUT=docs/deploy_evidence/path_a_vm.md

echo "==> swap (e2-micro has 1 GB RAM; pandas installs and runs more safely with 2 GB swap)"
if ! sudo swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
fi

echo "==> timezone America/Toronto (so cron 06:15 means Montréal time)"
sudo timedatectl set-timezone America/Toronto || true
echo America/Toronto | sudo tee /etc/timezone >/dev/null
sudo systemctl restart cron || true   # cron reads the timezone only at start

echo "==> Python venv + packages (by hand — this is what Docker saves you)"
sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv >/dev/null
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-prod.txt

echo "==> secrets: .env on the VM, readable by this user only; production refuses local fallbacks"
sed -i '/^REQUIRE_REMOTE=/d' .env && echo "REQUIRE_REMOTE=1" >> .env
chmod 600 .env

.venv/bin/python tools/make_demo_files.py >/dev/null
run() { set +e; .venv/bin/python -m src.run_pipeline "$@" > /tmp/run.log 2>&1; code=$?; set -e; cat /tmp/run.log >> data/logs/manual.log; }

{
  echo "# Path A evidence — Compute Engine VM + cron (no Docker)"
  echo; echo "Collected $(date -u +%Y-%m-%dT%H:%MZ) on \`$(hostname)\` · $(python3 --version) · e2-micro, us-central1-a"
  echo; echo "\`.env\` permissions: \`$(stat -c '%A %U' .env)\` (values never printed)"
} > "$OUT"

echo "==> run 1 (ok expected)"
run --sample
{ echo; echo "## Run 1 — exit code $code"; echo '```'; tail -12 /tmp/run.log; echo '```'; } >> "$OUT"
.venv/bin/python tools/gold_counts.py "after VM run 1" >> "$OUT"

echo "==> run 2, same data (idempotency)"
run --sample
{ echo; echo "## Run 2 (same data) — exit code $code"; echo '```'; tail -4 /tmp/run.log; echo '```'; } >> "$OUT"
.venv/bin/python tools/gold_counts.py "after VM run 2" >> "$OUT"

echo "==> gated failure (is_member = 2)"
run --file data/demo/bad_member_2019.csv
{ echo; echo "## Gated failure — exit code $code (1 expected)"; echo '```'; tail -4 /tmp/run.log; echo '```'; } >> "$OUT"

echo "==> cron: monthly line + a one-time test line (in 3 minutes) to prove the scheduler runs it"
# flock: a run takes ~7 min on e2-micro, so never let two runs overlap   [fix: VM test]
CMD="flock -n /tmp/mobilite.lock bash -c \"cd \$HOME/mobilite && .venv/bin/python -m src.run_pipeline --sample >> data/logs/cron.log 2>&1\""
T="$(date -d '+3 min' '+%M %H')"
( crontab -l 2>/dev/null | grep -v 'mobilite' || true
  echo "15 6 6 * * $CMD   # mobilite monthly (6th, 06:15)"
  echo "$T * * * $CMD   # mobilite TEST-REMOVE" ) | crontab -
{ echo; echo "## crontab -l"; echo '```'; crontab -l; echo '```'; } >> "$OUT"
echo "VM timezone: $(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone) — cron times are VM time" >> "$OUT"
echo "==> done on the VM"
