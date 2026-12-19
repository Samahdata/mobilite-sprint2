# Shared settings for the deploy scripts. Sourced, not run.   [AI-assisted (Claude)]
# Everything lives in us-central1: the free e2-micro VM and the US free-tier storage only exist in
# us-west1 / us-central1 / us-east1.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."                 # project root

PROJECT="$(gcloud config get-value project 2>/dev/null)"
if [ -z "$PROJECT" ] || [ "$PROJECT" = "(unset)" ]; then
  echo "No project selected. Run:  gcloud config set project <your-project-id>"; exit 1
fi
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
REGION="us-central1"
ZONE="us-central1-a"
JOB="mobilite-etl"
SCHED="mobilite-etl-monthly"
VM="mobilite-etl-vm"
SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
EVID="docs/deploy_evidence"
mkdir -p "$EVID"

# Read one value from .env without printing it.
env_value() {
  python3 - "$1" <<'PY'
import sys, pathlib
key = sys.argv[1]
for line in pathlib.Path(".env").read_text(encoding="utf-8-sig").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        if k.strip() == key:
            print(v.strip().strip('"').strip("'"), end="")
            break
PY
}

say() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
