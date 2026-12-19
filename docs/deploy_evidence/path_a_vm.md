# Path A evidence — Compute Engine VM + cron (no Docker)

Collected 2026-12-19T18:08Z on `mobilite-etl-vm` · Python 3.11.2 · e2-micro, us-central1-a

`.env` permissions: `-rw------- samah_sayed055` (values never printed)

## Run 1 — exit code 0
```
bronze store: MongoDB Atlas
silver ← 2021_donnees_ouvertes.csv [era_b] 52,000 → 51,696 rows; warnings: none
silver ← DonneesOuvertes2023.csv [era_c] 56,000 → 56,000 rows; warnings: none
silver ← DonneesOuvertes2024.csv [era_c] 63,600 → 60,000 rows; warnings: ['duplicate share 5.7% > 5%']
silver ← OD_2019_part1.csv [era_a] 25,110 → 25,035 rows; warnings: none
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 324, 'ops.pipeline_runs': 349}
done in 433.6s
```
gold store: Neon PostgreSQL

**after VM run 1**

| table | rows |
|---|---|
| gold.daily_rides | 857 |
| gold.hourly_profile | 96 |
| gold.station_day | 141,237 |
| gold.weather_daily | 976 |
| gold.weather_hourly | 23,428 |
| ops.pipeline_runs (pipeline ok) | 6 |
| ops.pipeline_runs (pipeline started) | 10 |
| ops.pipeline_runs (pipeline failed) | 6 |

## Run 2 (same data) — exit code 0
```
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 362, 'ops.pipeline_runs': 389}
done in 433.5s
```
gold store: Neon PostgreSQL

**after VM run 2**

| table | rows |
|---|---|
| gold.daily_rides | 857 |
| gold.hourly_profile | 96 |
| gold.station_day | 141,237 |
| gold.weather_daily | 976 |
| gold.weather_hourly | 23,428 |
| ops.pipeline_runs (pipeline ok) | 7 |
| ops.pipeline_runs (pipeline started) | 11 |
| ops.pipeline_runs (pipeline failed) | 6 |

## Gated failure — exit code 1 (1 expected)
```
bronze store: MongoDB Atlas
gold store: Neon PostgreSQL
PIPELINE STOPPED: bad_member_2019.csv: quality gate failed -> [{'column': 'is_member', 'check': 'isin([0.0, 1.0])', 'n': 1}]
```

## crontab -l
```
15 6 6 * * cd $HOME/mobilite && .venv/bin/python -m src.run_pipeline --sample >> data/logs/cron.log 2>&1   # mobilite monthly (6th, 06:15)
*/5 * * * * cd $HOME/mobilite && .venv/bin/python -m src.run_pipeline --sample >> data/logs/cron.log 2>&1   # mobilite TEST-REMOVE
```
VM timezone: Etc/UTC — cron times are VM time

## Run started by cron (data/logs/cron.log, last lines)
```
silver ← 2021_donnees_ouvertes.csv [era_b] 52,000 → 51,696 rows; warnings: none
silver ← DonneesOuvertes2023.csv [era_c] 56,000 → 56,000 rows; warnings: none
silver ← DonneesOuvertes2024.csv [era_c] 63,600 → 60,000 rows; warnings: ['duplicate share 5.7% > 5%']
silver ← OD_2019_part1.csv [era_a] 25,110 → 25,035 rows; warnings: none
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 478, 'ops.pipeline_runs': 512}
done in 285.1s
```
gold store: Neon PostgreSQL

**after the cron run (same counts = idempotent)**

| table | rows |
|---|---|
| gold.daily_rides | 857 |
| gold.hourly_profile | 96 |
| gold.station_day | 141,237 |
| gold.weather_daily | 976 |
| gold.weather_hourly | 23,428 |
| ops.pipeline_runs (pipeline ok) | 9 |
| ops.pipeline_runs (pipeline started) | 15 |
| ops.pipeline_runs (pipeline failed) | 7 |

## crontab -l after removing the test line
```
15 6 6 * * flock -n /tmp/mobilite.lock bash -c "cd $HOME/mobilite && .venv/bin/python -m src.run_pipeline --sample >> data/logs/cron.log 2>&1"   # mobilite monthly (6th, 06:15)
```
