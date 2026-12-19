# Path B — idempotency (same data, two Cloud Run executions)
gold store: Neon PostgreSQL

**after Cloud Run execution 1**

| table | rows |
|---|---|
| gold.daily_rides | 857 |
| gold.hourly_profile | 96 |
| gold.station_day | 141,237 |
| gold.weather_daily | 976 |
| gold.weather_hourly | 23,428 |
| ops.pipeline_runs (pipeline ok) | 3 |
| ops.pipeline_runs (pipeline started) | 7 |
| ops.pipeline_runs (pipeline failed) | 4 |
gold store: Neon PostgreSQL

**after Cloud Run execution 2**

| table | rows |
|---|---|
| gold.daily_rides | 857 |
| gold.hourly_profile | 96 |
| gold.station_day | 141,237 |
| gold.weather_daily | 976 |
| gold.weather_hourly | 23,428 |
| ops.pipeline_runs (pipeline ok) | 4 |
| ops.pipeline_runs (pipeline started) | 8 |
| ops.pipeline_runs (pipeline failed) | 4 |
