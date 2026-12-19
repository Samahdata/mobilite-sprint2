# Changes to the starter code

**AI use:** these changes were written with Claude (Anthropic) and reviewed and run by me. Every changed spot in `src/` carries a `[fix N]` or `[AI-assisted (Claude)]` comment. The brief allows AI help if it is marked and I can explain it.

The starter pipeline ran. Each problem below was reproduced on data (or in a test), fixed, and covered by a test in `tests/test_fixes.py`.

| # | Problem found | Effect | Fix | Where |
|---|---|---|---|---|
| 1 | If Atlas or Neon was unreachable, the code fell back silently to local JSONL / SQLite files | A Cloud Run execution could exit 0 while writing nothing to Atlas or Neon (the container disk is thrown away) | `REQUIRE_REMOTE=1` (set in the Dockerfile and on the VM) makes the run fail instead | `config.py`, `storage.py`, `Dockerfile` |
| 2 | `ops.schema_registry` was loaded with every manifest field, including the zip records from `download_bixi` (`season`, `url`, a `members` list) | The real-data run crashed at the gold step. A list in `dq_results.seasons` crashed it too | The ops loads keep only the `schema.sql` columns, skip zip records and store lists as JSON text | `gold.py` (`load_ops`) |
| 3 | One missing station code made pandas read the whole column as floats, so `6100` became `6100.0` | On the practice data, **100 % of 2021 end coordinates were lost**, and arrivals and departures split into two keys (`station_day` had 157,387 rows, 141,237 after the fix) | CSVs are read as text; station codes are cleaned; a missing station is a real NULL | `silver.py`, `schema_registry.py` |
| 4 | Neon's `postgresql://` URL needs psycopg2 on SQLAlchemy 2.0, and psycopg2 is not installed | Silent fallback to SQLite | The URL is rewritten to `postgresql+psycopg://`; `pandera>=0.24` (SQLAlchemy stays `>=2.0` so Python 3.10 still installs) | `storage.py`, `requirements.txt` |
| 5 | Cleaning removed every out-of-range value before pandera, and pandera errors were not `QualityGateError` (which was never raised) | The gate could not fail, and a failure showed as a generic crash | `_gate()` turns pandera failures into `QualityGateError` ("PIPELINE STOPPED", exit 1) and logs them. Weather arrays of unequal length also stop the run | `silver.py` |
| 6 | On the DST fall-back night `01:00` appears twice, and both readings were set to NaT and dropped | The 25-hour day lost two real hours, logged as "1 duplicate + 2 missing" | The 1st occurrence is EDT and the 2nd is EST, so both are kept. Re-fetch duplicates are still removed. The reindex covers the whole calendar month | `silver.py` (`_localise_hours`) |
| 7 | A file once marked `UNKNOWN` stayed `UNKNOWN` in the manifest | After a new era was registered, the file still failed | Files marked `UNKNOWN` are checked again | `bronze.py` |
| 8 | `ops.pipeline_runs` was never loaded into Postgres | The deploy guide's idempotency check ("two runs") could not be done in SQL | The run log is copied to `ops.pipeline_runs` at the end of every run, failed runs included | `gold.py`, `run_pipeline.py`, `schema.sql` |
| 9 | `download_bixi` took the season from the first year anywhere in the URL, and BIXI links contain the upload folder first (`uploads/2024/01/DonneesOuvertes2023_12.zip`) | `--seasons 2021 2023 2024` would download the **2022 and 2023 files under the wrong season**, and find no 2021 at all (checked on the links of bixi.com/en/open-data, 19 Dec) | The season is read from the file name only (`season_of()`) | `download_bixi.py` |

## Smaller changes
- `gold.weather_hourly` (step 6 of the roadmap: Mongo `weather_raw` → one row per hour, `ts` primary key, `source_doc` provenance); `ops.schema_registry.sha256` primary key; `ops.pipeline_runs` table (`sql/schema.sql`).
- `run_pipeline` with **no arguments** runs last month, which is what both schedulers call. Months outside the season (Dec–Mar) exit 0 with "nothing to do". `--month` needs `--season`. `--download` fetches the season zip when no file is on disk (Cloud Run). `--file` runs one file (checkpoint demos).
- Insert batches are sized by column count (SQLite failed with "too many SQL variables" on the 10-column weather table).
- `load_weather_file` uses the most common month in the file, not the first timestamp, and `fetch_weather` fetches a recent month again if its last hours are null (the archive lags a few days).
- Deploy guide: cron runs on the 6th with no arguments (the old line sent `--season 2027 --month 12` in January), the Cloud Run job no longer always runs June 2024, and the IAM roles are listed.
- Numbers in silver are always plain `float64` (`_num()` in `schema_registry.py`). pandas 3.1 returned pyarrow-backed numbers with `<NA>`, which broke the NaN checks.
- `.env.example`, `.gitignore`, `.dockerignore`, `pytest.ini` (so plain `pytest -q` finds `src`), `src/__init__.py` added.

## Practice data
The instructor's `sprint2_sample_data` folders were not in the shared package (see the Teams thread, 12 Dec), so `tools/make_practice_data.py` builds a seeded replica of the three formats with the 14 defects listed in the brief. Exact counts are in `data/practice_ground_truth.json`. The pipeline runs unchanged on the instructor's sample once it is available.

## Verified
Tested on Python 3.10 + pandas 2.3, Python 3.13 + pandas 3.0 and pandas 3.1: identical row counts and drift values.
- `pytest -q`: 15 passed, 1 skipped (6 original + 9 new; the ground-truth test is skipped because that file is instructor-only).
- `python -m src.run_pipeline --sample --drift 2021 2023` exits 0 on SQLite **and on PostgreSQL 16 with `sql/schema.sql` applied**. A second run gives identical row counts in every gold table.
- Gate demo and schema-drift demo both stop with exit 1 and appear in `ops.pipeline_runs`.

## Known limits (for LIMITATIONS.md)
- Rides starting in the repeated 01:00 hour of the fall-back night (era_a/b local strings) cannot be placed in EDT or EST. They are dropped and counted under `unparseable_start_ts` (5 rides in the practice data).
- Station keys differ across eras (`code:` before 2022, `name:` after), so `start_station_mix` PSI across the 2022 break is "major" by construction. That is not a behaviour change.


## Deployment fixes (19 Dec 2026, found while deploying)   [AI-assisted (Claude)]

- `.dockerignore`: removed `data/bronze/bixi/*/`. Docker reads it as `data/bronze/bixi/*`, so the image had no bronze files
  and every Cloud Run execution exited 1 with "no rides files found".
- `deploy/vm_setup.sh`: write `/etc/timezone` and restart cron after `timedatectl` (cron only reads the timezone at start);
  wrap the cron command in `flock -n` so two runs never overlap; the test line runs once, 3 minutes later, instead of every 5 minutes.
- `deploy/04_vm_after_cron.sh`: waits for the lock before counting, so it never counts during a run.
- `.gitignore`: also ignores `.pytest_cache/` and `data/demo/`.

## Fixes found on the REAL BIXI data (19 Dec 2026)   [AI-assisted (Claude)]

- **Fix 10 — `run_pipeline.rides_files`**: the real 2023 zip holds `DonneesOuvertes (1).csv`, with no year in the name, so
  `--season 2023` found no file. The season folder (`data/bronze/bixi/2023/`) now counts too. Test: `test_fix10_season_from_folder`.
- **Fix 11 — `silver._clean`**: the real 2023 file has 91 rides with an empty start station (out of ~11 M). The hard
  not-null gate stopped the whole season on them. They are now dropped and counted (`missing_start_station_dropped`),
  with a soft-gate warning above 0.1 %; the hard gate stays as a backstop. Test: `test_fix11_missing_start_station_dropped_and_counted`.
