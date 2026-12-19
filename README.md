# Mobilité Montréal — BIXI + weather pipeline (Sprint 2 · Data Engineer)

**420-977-VA · AI Development Project · Vanier College** · Instructor: Steve Ataky, Ph.D. · Student: **Samah** *(add your last name)*

A monthly batch pipeline: BIXI trip files (three incompatible formats since 2014) and Open-Meteo hourly weather go
**bronze** (raw files + MongoDB Atlas) → **silver** (one uniform schema, validated, parquet) → **gold** (marts in Neon PostgreSQL).
It stops on an unknown format or a failed quality gate, counts every repair, reports drift between seasons, and gives
the same numbers when run twice.

| Document | What it is |
|---|---|
| [`docs/architecture_mobilite.svg`](docs/architecture_mobilite.svg) | Architecture diagram (stores, scheduler, monitoring, alert path) |
| [`docs/DESIGN_DECISIONS.md`](docs/DESIGN_DECISIONS.md) | Five design decisions with the rejected alternative |
| [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) | What the marts cannot say, and why |
| [`docs/EXECUTIVE_SUMMARY.md`](docs/EXECUTIVE_SUMMARY.md) | One page for the City's mobility director |
| [`notebooks/pipeline_walkthrough.ipynb`](notebooks/pipeline_walkthrough.ipynb) | Evidence for every layer, executed |
| [`docs/deploy_guide.md`](docs/deploy_guide.md) | GCP deployment, both paths |
| [`CHANGES.md`](CHANGES.md) | Bugs found in the starter code and how they were fixed |

## Run it from a fresh clone

Python 3.10 or newer. Without credentials everything runs locally (JSONL instead of MongoDB, SQLite instead of Postgres).

**Windows (PowerShell)**
```powershell
python -m venv $HOME\venvs\sprint2
Set-ExecutionPolicy -Scope Process Bypass
& $HOME\venvs\sprint2\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # then put your Atlas and Neon links in .env (never commit it)
```

**Linux / macOS**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Create the Postgres tables once: paste `sql/schema.sql` into the Neon SQL Editor, or `psql "$DATABASE_URL" -f sql/schema.sql`.

```bash
python -c "from src.storage import bronze_db, gold_engine; bronze_db(); gold_engine()"   # Atlas + Neon reachable?
python -m src.run_pipeline --sample --drift 2021 2023    # bronze → silver → gold → drift (about 1 min)
python -m src.run_pipeline --drift 2023 2024
python -m pytest -q                                      # 15 passed, 1 skipped
python tools/make_demo_files.py
python -m src.run_pipeline --file data/demo/bad_member_2019.csv   # quality gate fails → exit 1
python -m src.run_pipeline --file data/demo/new_format_2026.csv   # SchemaDriftError → exit 1
```

## Data

- **Practice data (included, `data/bronze/`).** The instructor's sample folders were missing from the shared package, so
  `tools/make_practice_data.py` builds a seeded replica of the three BIXI formats (2019, 2021, 2023, 2024) and 32 months of
  weather, with the **14 planted defects of the brief**. Exact counts: `data/practice_ground_truth.json`. Rebuilding it gives the same bytes.
- **Real data:** `python -m src.download_bixi --seasons 2021 2023 2024`, then `python -m src.run_pipeline --season 2023` for each season
  (this also fetches the weather for April to November).

## Results on the practice data

| | |
|---|---|
| Files registered (manifest) | 7 (5 ride files + 2 station files) · re-registering is a no-op (same sha256) |
| Silver parquet rows | 2019: 46 357 · 2021: 51 696 · 2023: 56 000 · 2024: 60 000 (after cleaning; the 498 cross-file 2019 duplicates are dropped when silver is read) |
| Gold | daily_rides 857 · hourly_profile 96 · station_day 141 237 · weather_daily 976 · weather_hourly 23 428 |
| **Idempotency** | second run: **same counts** in every gold table; only `ops.pipeline_runs` grows |
| member_share | a value on every day of 2019 (0.84) and 2021 (0.80) · **NULL** on every day of 2023–2024, never 0 |
| Drift 2021 → 2023 | schema era changed · `is_member` availability 1.00 → 0.00 (**broken**) · behaviour stable |
| Drift 2023 → 2024 | same schema · duration PSI **0.23 (moderate)**, median 12.5 → 9.6 min · peak 17 h → 18 h |

Defects found and counted (all 14): cross-file duplicates (498) · `Code` header (read correctly) · end before start (300) ·
durations > 2 h (142) · swapped station coordinates (547 starts + 556 ends fixed) · (0, 0) coordinates (177 nulled) ·
never docked (520 + 1 120 + 1 260) · 2 500 accent/case variants a year (220 stations stay 220) · re-export duplicates (3 600, warning 5.7 % > 5 %) ·
3-day outage (19–21 June 2023, no rows) · 6 missing weather hours (NaN) · 24-hour re-fetch overlap (24 dropped) ·
DST fall-back hour (both readings kept) · member flag gone in 2022 (NULL).

## Deployment (GCP)

Run from **Cloud Shell** in the project folder (with `.env`). Everything is in `us-central1` so it stays in the GCP free tier:

```bash
bash deploy/00_setup.sh            # APIs, permissions, secrets from .env → Secret Manager
bash deploy/01_path_b_cloud_run.sh # Path B: build image, 2 ok runs + 2 gated failures, Cloud Scheduler, evidence
bash deploy/02_path_a_vm.sh        # Path A: e2-micro VM, venv, 2 ok runs + 1 gated failure, cron
bash deploy/04_vm_after_cron.sh    # 10 min later: the cron-triggered run's log, then the test line is removed
bash deploy/99_cleanup.sh          # after grading: delete everything
```

The job image (`requirements-prod.txt`, no notebook tools) carries the practice bronze files and runs `--sample`. Real seasons use
`--season YYYY --month MM --download`. Monthly schedule: the 6th at 06:15 Montréal time (the weather archive lags a few days).
Evidence: [`docs/deploy_evidence/`](docs/deploy_evidence/). Manual reference: [`docs/deploy_guide.md`](docs/deploy_guide.md).

| | Path A (VM + cron) | Path B (Cloud Run Job + Scheduler) |
|---|---|---|
| Steps done by hand | Create the VM, copy the project with `.env`, create the venv, install packages, set the timezone, write the crontab (all scripted in `02_path_a_vm.sh` + `vm_setup.sh`) | One `gcloud run jobs deploy --source .`, secrets once, one scheduler job (`01_path_b_cloud_run.sh`) |
| Time to redeploy after a code change | Copy the code again and reinstall if requirements changed (about 10 min on e2-micro, the install is slow) | Rebuild the image with the same command (about 5 min, done by Cloud Build) |
| What runs when nothing is scheduled (and what it costs) | The VM runs 24/7 (free tier e2-micro, but the external IP may cost a few dollars a month) | Nothing: the container only exists during an execution (well inside the free tier) |
| Where the secrets live | `.env` on the VM (chmod 600) | Secret Manager → env vars |
| How you know a run failed | Only by reading `data/logs/cron.log` on the VM (no alert unless you add one) | The execution is marked FAILED (exit 1) in the console, and a Monitoring alert sends an e-mail |
| What breaks if Python or a library is upgraded on the host | The OS Python or a `pip install` can change under the venv and break the job | Nothing: Python 3.12 and the pinned packages are frozen in the image |
| Problems met while deploying | The timezone stayed UTC until cron was restarted; a run takes ~5–7 min on 1 GB RAM, so the every-5-min test line overlapped itself (fixed with `flock`) | `.dockerignore` excluded all bronze files (`bixi/*/` matched files); a zip made on Windows lost folder permissions (fixed with `chmod -R u+rwX`) |

## Personal data (Law 25)

BIXI open data and Open-Meteo contain **no personal data** (no user id, name or card). If rides carried a user id, it would be
pseudonymised at bronze with a keyed hash, raw files kept in a restricted bucket with a retention limit, and only aggregates
published in gold (details in `docs/LIMITATIONS.md`).

## Data licences

BIXI Montréal open data, CC BY 4.0 (Ville de Montréal open-data portal) · Open-Meteo historical weather, CC BY 4.0.

## AI use

I used Claude (Anthropic) as an assistant. It helped me find and fix nine bugs in the starter code (listed in `CHANGES.md`),
write the practice-data generator and the tests in `tests/test_fixes.py`, and draft the documentation in `docs/`. Every changed
spot in `src/` is marked `[fix N]` or `[AI-assisted (Claude)]`. I ran every command myself on my machine with MongoDB Atlas and Neon.

## Contributions

| Member | Work |
|---|---|
| Samah | Everything (individual submission) |
