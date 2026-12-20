# LIMITATIONS — what these marts cannot say, and why

This file lists what the pipeline does **not** do, what the numbers **cannot** support, and where I took a shortcut. Each item says why it happens and what would fix it.

## 1. Questions the marts cannot answer

| Question | Why not | What would fix it |
|---|---|---|
| **Share of members after 2021** | From 2022 the BIXI files have no member flag. `member_share` is **NULL** from 2022, never 0: 0 would say "no members", NULL says "unknown". | BIXI publishing the member or pass type again |
| **Do e-bikes change trip length?** | The files have **no bike type**, so no trip can be linked to an e-bike. (The 12.5 → 9.6 min drop between 2023 and 2024 in my evidence comes from practice data, where I planted it; on real data the median stayed near 11 min from 2021 to 2023.) | A bike-type / e-bike flag per ride |
| **One station's history across 2021 → 2022** | Before 2022 stations have numeric codes; from 2022 they have only names. There is no reliable bridge, so the series breaks (decision 4). The station-mix PSI across the break (4.88, "major") measures the key change, not behaviour. | Station ids in the 2022+ files, or an official code ↔ name table |
| **Exact counts of genuinely distinct rides** | BIXI gives no ride id. Our `ride_id` is a hash of (start, end, start station, end station). Two real rides with identical times and stations would be merged as one duplicate. | A native ride id |
| **Where undocked bikes ended up** | About 2 % of rides have no end station (the bike was never docked). They count as departures but not as arrivals, so `station_day.arrivals` is slightly low. | An end location for undocked rides |
| **Days with zero rides vs days with no data** | A day with no rides (the 3-day outage of 19–21 June 2023 in the practice data) has **no row** in `daily_rides`. A reader cannot tell "zero rides" from "data missing" without a calendar join. | A calendar table and an explicit `data_available` flag |
| **Weather for a specific neighbourhood** | One weather point (downtown Montréal) represents the whole island. | Several grid points, or the nearest point per station |

## 2. Decisions that lose a little data (counted, not hidden)

- **Rides in the repeated 01:00 hour of the fall-back night (2014–2021 files).** Local time strings cannot say whether 01:30 is EDT or EST, so these rides are dropped and counted under `unparseable_start_ts`: 1 ride in 2019 and 4 in 2021 in the practice data. The label is a little misleading, because they are *ambiguous* rather than unparseable. A separate counter would be clearer. *(The 2022+ files use UTC epoch-ms, so they are not affected. In the weather, both readings of that hour are kept.)*
- **Durations outside 1 min – 2 h are dropped, not repaired** (142 rides in 2019). BIXI's own published files apply the same filter. A ride of 2 h 05 is real but excluded.
- **Coordinates outside Montréal become NULL** (177 rides at (0, 0) in 2023). The ride is kept but cannot be placed on a map.

## 3. Practice data, not the instructor's sample

The instructor's `sprint2_sample_data` folders were missing from the shared package (Teams thread, 12 December). The pipeline was therefore developed and tested on **practice data I generated** (`tools/make_practice_data.py`). It uses the same three formats and the 14 defects from the brief, with known counts in `data/practice_ground_truth.json`.

- The **counts in my evidence will differ** from the instructor's ground truth.
- Because I wrote both the defects and the rules, the tests could share my blind spots. A defect I did not imagine would not be in the data. The real seasons are the independent check.
- Generated data is cleaner than real data in ways I cannot list. For example, every station has the same 220 names in every year.

## 4. Real seasons

**Status (19 Dec 2026): 2021 and 2023 ran on the real BIXI files; 2024 did not** (time). Numbers are in the README.

- **Two problems only the real files showed** (now fixes 10 and 11): the 2023 CSV has no year in its name
  (`DonneesOuvertes (1).csv`), and 91 of 11.8 M rides have an empty start station, which stopped the season at the hard gate.
- **Practice and real data can mix.** Practice silver files with another name stayed next to the real 2023 ones and were
  loaded together into gold. I found it by listing the partitions, moved the practice files out and reloaded gold for 2023.
  A real fix would write each run into a clean partition, or key silver files by season and source.
- **Neon now holds a mix:** real 2021 and 2023, practice 2019 and 2024. The scheduled jobs (`--sample`) would have reloaded
  practice 2021 and 2023 on their next run (the image and the VM carry the practice files); they were deleted on 19 Dec.
- **Memory:** the silver step keeps every chunk of a file in memory. 11.8 M rows worked on a 16 GB laptop but would not on
  the 1 GB e2-micro VM or in a 2 GB Cloud Run job. Fix: write each chunk's partitions as it goes.
- **Drift artefacts:** the station-mix PSI (1.76) compares station codes (2021) with station names (2023), so most of it is the
  key change, not riders. A code ↔ name map from the 2021 stations file would make the two comparable. The KS test is
  "significant" on any difference when n is in the millions; PSI is the better measure here.
- **DST:** era_b timestamps are local without an offset, so the ambiguous fall-back hour becomes NaT and is dropped and counted
  (`unparseable_start_ts`). era_c (epoch ms, UTC) has no such loss.

## 5. Deployment and operations

- **Atlas network access was open to `0.0.0.0/0` while the GCP jobs existed.** Cloud Run has no fixed outgoing IP, so the password was the only protection. After the cleanup (19 Dec 2026) the access list holds only my own IP. A production setup would use VPC peering or a fixed egress IP.
- **Drift cannot run inside Cloud Run as built.** A fresh container has the silver parquet of the current season only, and drift needs two seasons. Drift runs locally or on the VM. Fix: keep silver in a GCS bucket.
- **The scheduled Cloud Run job and the VM cron process the practice data** baked into the image or copied to the VM (`--sample`). Running real seasons on schedule means `--download`, which downloads the whole season zip again on every run and depends on bixi.com being reachable. A real season (millions of rides) also needs more memory than the free e2-micro VM has (1 GB).
- **The infrastructure lives in `us-central1`, not in Canada**, to stay in the free tier. That is fine for open data, but a dataset with personal data might have to stay in a Canadian region.
- **The weather archive lags real time by a few days.** The monthly run is scheduled on the 6th, and a recent month with empty final hours is fetched again.
- **Neon free tier.** `station_day` grows by about 0.3 M rows per real season. After several seasons it would need pruning or a coarser grain (station-week).
- **Deployment status (19 Dec 2026): both paths ran** in project `mobilite-sprint2`, region `us-central1`, on Atlas + Neon.
  - Path B: 2 ok executions with identical gold counts, 2 executions FAILED on purpose (unknown header, `is_member = 2`), the
    Cloud Scheduler job triggered once by hand and succeeded, and the e-mail alert policy exists.
  - Path A: 2 ok runs with identical counts, 1 gated failure (exit 1), then one run started by cron alone, with the same counts.
  - Evidence: `docs/deploy_evidence/path_a_vm.md`, `path_b_cloud_run.md`, `path_b_idempotency.md`.
- **Two deployment bugs found and fixed:** `.dockerignore` excluded every bronze file (the first 4 Cloud Run executions failed
  with "no rides files found"), and on the VM the timezone stayed UTC and the test cron line overlapped itself (a run takes
  ~5–7 min on e2-micro). Fixes: removed the `.dockerignore` line; restart cron after the timezone change; `flock` in the crontab.
- **Cost:** a $1 budget alert is set. Everything was deleted on 19 Dec 2026, after the evidence was saved (`deploy/99_cleanup.sh`), so the scheduled jobs can no longer reload practice data into Neon. The scripts `00`–`02` redeploy it in about 40 minutes.

## 6. Personal data (Law 25)

BIXI open data and Open-Meteo contain **no personal data**: there is no user id, no name and no card. If rides carried a user id, I would:
1. pseudonymise it at bronze with a keyed hash (secret in Secret Manager), so raw ids never reach silver or gold,
2. keep the raw file in a restricted bucket with a retention limit,
3. never put user-level rows in gold (aggregates only, with a minimum group size),
4. document the purpose and retention in a privacy notice, and name a person responsible.
