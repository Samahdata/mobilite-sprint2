# Deploying the pipeline on GCP — two paths

> **Scripted version:** `deploy/00_setup.sh` → `01_path_b_cloud_run.sh` → `02_path_a_vm.sh` → `04_vm_after_cron.sh` (run in Cloud Shell; see the README).
> They use **us-central1** instead of northamerica-northeast1 below, because the free e2-micro VM only exists in us-west1 / us-central1 / us-east1.

The pipeline is a **batch job**: it runs, processes new files and weather for a month, loads the marts, writes its run log, and exits with code 0 (ok) or 1 (stopped by a quality gate or schema drift). That exit code is what the scheduler alerts on.

Prerequisites: a GCP project with billing, `gcloud` authenticated, `MONGODB_URI` and `DATABASE_URL` working locally (`python -m src.run_pipeline --sample` succeeds), and the sample data pushed to a bucket:

```bash
gcloud storage buckets create gs://<project>-mobilite --location=northamerica-northeast1
gcloud storage cp -r data/bronze/bixi data/bronze/weather gs://<project>-mobilite/bronze/
```

## Path A — without Docker: Compute Engine VM + cron

```bash
gcloud compute instances create mobilite-etl --machine-type=e2-medium --zone=northamerica-northeast1-a \
  --image-family=debian-12 --image-project=debian-cloud --scopes=storage-ro
gcloud compute ssh mobilite-etl --zone=northamerica-northeast1-a
# on the VM
sudo apt-get update && sudo apt-get install -y python3-venv git
git clone https://github.com/<you>/<repo>.git && cd <repo>
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cat > .env <<EOF
MONGODB_URI=...
DATABASE_URL=...
EOF
gcloud storage cp -r gs://<project>-mobilite/bronze/* data/bronze/      # pull raw files
python -m src.run_pipeline --sample                                     # first full run
echo "REQUIRE_REMOTE=1" >> .env                                          # never fall back to local files on the VM
# schedule: 6th of every month at 06:15 (the weather archive lags a few days), log to data/logs
crontab -e
# 15 6 6 * * cd /home/$USER/<repo> && .venv/bin/python -m src.run_pipeline >> data/logs/cron.log 2>&1
#   no arguments = last calendar month (season AND month taken from the same date, so January → December of last year);
#   Dec–Mar runs exit 0 with "nothing to do"
```

What you had to do by hand: install Python, clone, create the venv, write the `.env`, pull the data, edit the crontab, and remember that the VM costs money 24/7 even though the job runs 15 minutes a month. Note each of these in the comparison table.

## Path B — with Docker: Cloud Run Job + Cloud Scheduler

```bash
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudscheduler.googleapis.com secretmanager.googleapis.com
# secrets
printf '%s' "$MONGODB_URI"  | gcloud secrets create mobilite-mongo --data-file=-
printf '%s' "$DATABASE_URL" | gcloud secrets create mobilite-pg    --data-file=-
# build + create the job (source build: Cloud Build uses the Dockerfile)
gcloud run jobs deploy mobilite-etl --source . --region northamerica-northeast1 \
  --set-secrets MONGODB_URI=mobilite-mongo:latest,DATABASE_URL=mobilite-pg:latest \
  --task-timeout=30m --memory=2Gi --max-retries=1
# no --args: the image runs `run_pipeline --download` = last month, season zip downloaded from bixi.com at run time.
# to run one specific month by hand:  gcloud run jobs execute mobilite-etl --region … --args="--season,2024,--month,6,--download" --wait
# permissions the job's service account needs (default compute SA here):
gcloud projects add-iam-policy-binding <project> --member serviceAccount:<project-number>-compute@developer.gserviceaccount.com --role roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding <project> --member serviceAccount:<project-number>-compute@developer.gserviceaccount.com --role roles/run.invoker
# Atlas → Network Access: Cloud Run has no fixed IP, so allow 0.0.0.0/0 for the sprint (say so in LIMITATIONS.md)
gcloud run jobs execute mobilite-etl --region northamerica-northeast1 --wait   # run once, watch the logs
# schedule: 1st of every month 06:15 (Montréal time)
gcloud scheduler jobs create http mobilite-etl-monthly --location northamerica-northeast1 \
  --schedule="15 6 6 * *" --time-zone="America/Toronto" \
  --uri="https://northamerica-northeast1-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/<project>/jobs/mobilite-etl:run" \
  --http-method POST --oauth-service-account-email <project-number>-compute@developer.gserviceaccount.com
```

The container is built once, runs only when triggered, scales to zero, and the secrets never touch the image. Exit code 1 marks the execution as failed in the console; add an alerting policy on `run.googleapis.com/job/completed_execution_count` with `result=failed`.

Bronze files in the container: the job's disk is ephemeral. Either download the month's file at run time (`src/download_bixi.py`) or mount / copy from the bucket (`gcloud storage cp` in an entrypoint script, or `gcsfuse`). Say which you chose and why in the README.

**Chosen here: download at run time** (`run_pipeline --download`). No extra package or mount in the image, and the
zip's sha256 + URL land in the manifest, so provenance is kept. Trade-off: each run re-downloads the season zip, and the
run depends on bixi.com being up. The image sets `REQUIRE_REMOTE=1`: if Atlas or Neon is unreachable the execution
fails (exit 1) instead of "succeeding" into the container's throw-away disk.
Drift needs silver parquet for two seasons, which a fresh container does not have: run drift locally or on the VM.

## Comparison table to fill in (README)

| | Path A (VM + cron) | Path B (Cloud Run Job + Scheduler) |
|---|---|---|
| Steps done by hand | | |
| Time to redeploy after a code change | | |
| What runs when nothing is scheduled (and what it costs) | | |
| Where the secrets live | | |
| How you know a run failed | | |
| What breaks if Python or a library is upgraded on the host | | |

## Idempotency check (both paths)

Run the same month twice. Row counts in `gold.daily_rides` and `gold.station_day` for that month must not change, and `ops.pipeline_runs` must show two runs. If counts double, your load is append-only — fix the delete-insert.

## Proving a failed run is visible (both paths)

```bash
python tools/make_demo_files.py
python -m src.run_pipeline --file data/demo/bad_member_2019.csv ; echo "exit=$?"     # quality gate → exit 1
python -m src.run_pipeline --file data/demo/new_format_2026.csv ; echo "exit=$?"     # schema drift → exit 1
psql "$DATABASE_URL" -c "select step, status, at from ops.pipeline_runs order by at desc limit 5"
```
