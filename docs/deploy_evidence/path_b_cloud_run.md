# Path B evidence — Cloud Run Job + Cloud Scheduler

Collected 2026-12-19T18:01Z · project `mobilite-sprint2` · region `us-central1`

## Scheduler configuration
```
httpTarget:
  httpMethod: POST
  uri: https://run.googleapis.com/v2/projects/mobilite-sprint2/locations/us-central1/jobs/mobilite-etl:run
lastAttemptTime: '2026-12-19T17:59:11.085327Z'
name: projects/mobilite-sprint2/locations/us-central1/jobs/mobilite-etl-monthly
schedule: 15 6 6 * *
state: ENABLED
status: {}
timeZone: America/Toronto
```

## Job configuration (secrets by name only)
```
metadata:
  name: mobilite-etl
spec:
  template:
    spec:
      template:
        spec:
          containers:
          - args:
            - --sample
            env:
            - name: MONGODB_URI
              valueFrom:
                secretKeyRef:
                  key: latest
                  name: mobilite-mongo
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  key: latest
                  name: mobilite-pg
            image: us-central1-docker.pkg.dev/mobilite-sprint2/cloud-run-source-deploy/mobilite-etl@sha256:abbe82a20aa19dd4d6d8b23b8726b1075d1a5bcf50b108f68df9657dd228fa9a
            resources:
              limits:
                cpu: '1'
                memory: 2Gi
```

## Executions (newest first) — succeeded vs failed
```
NAME: mobilite-etl-kzwhf
COMPLETION_TIME: 
SUCCEEDED_COUNT: 
FAILED_COUNT: 

NAME: mobilite-etl-qc9qt
COMPLETION_TIME: 2026-12-19T17:58:47.162617Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-xrlpk
COMPLETION_TIME: 2026-12-19T17:57:23.305409Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-s7hjz
COMPLETION_TIME: 2026-12-19T17:55:47.285371Z
SUCCEEDED_COUNT: 1
FAILED_COUNT: 

NAME: mobilite-etl-pkhn4
COMPLETION_TIME: 2026-12-19T17:53:25.255057Z
SUCCEEDED_COUNT: 1
FAILED_COUNT: 

NAME: mobilite-etl-jkzr7
COMPLETION_TIME: 2026-12-19T17:46:53.818925Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-jtp5s
COMPLETION_TIME: 2026-12-19T17:41:29.556763Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-vlp45
COMPLETION_TIME: 2026-12-19T17:40:09.331924Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-vpfkm
COMPLETION_TIME: 2026-12-19T17:38:55.235291Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1

NAME: mobilite-etl-wktkl
COMPLETION_TIME: 2026-12-19T17:37:31.128466Z
SUCCEEDED_COUNT: 
FAILED_COUNT: 1
```

## Log of mobilite-etl-kzwhf
```
bronze store: MongoDB Atlas
silver ← 2021_donnees_ouvertes.csv [era_b] 52,000 → 51,696 rows; warnings: none
silver ← DonneesOuvertes2023.csv [era_c] 56,000 → 56,000 rows; warnings: none
silver ← DonneesOuvertes2024.csv [era_c] 63,600 → 60,000 rows; warnings: ['duplicate share 5.7% > 5%']
silver ← OD_2019_part1.csv [era_a] 25,110 → 25,035 rows; warnings: none
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 286, 'ops.pipeline_runs': 309}
done in 72.2s
Container called exit(0).
```

## Log of mobilite-etl-qc9qt
```
bronze store: MongoDB Atlas
gold store: Neon PostgreSQL
PIPELINE STOPPED: bad_member_2019.csv: quality gate failed -> [{'column': 'is_member', 'check': 'isin([0.0, 1.0])', 'n': 1}]
Container called exit(1).
```

## Log of mobilite-etl-xrlpk
```
bronze store: MongoDB Atlas
gold store: Neon PostgreSQL
PIPELINE STOPPED: new_format_2026.csv: header ['trip_id', 'started_at', 'ended_at', 'start_dock', 'end_dock', 'bike_type'] still matches no registered era. Register the new era in schema_registry.py.
Container called exit(1).
```

## Log of mobilite-etl-s7hjz
```
bronze store: MongoDB Atlas
silver ← 2021_donnees_ouvertes.csv [era_b] 52,000 → 51,696 rows; warnings: none
silver ← DonneesOuvertes2023.csv [era_c] 56,000 → 56,000 rows; warnings: none
silver ← DonneesOuvertes2024.csv [era_c] 63,600 → 60,000 rows; warnings: ['duplicate share 5.7% > 5%']
silver ← OD_2019_part1.csv [era_a] 25,110 → 25,035 rows; warnings: none
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 248, 'ops.pipeline_runs': 266}
done in 69.4s
Container called exit(0).
```

## Log of mobilite-etl-pkhn4
```
bronze store: MongoDB Atlas
silver ← 2021_donnees_ouvertes.csv [era_b] 52,000 → 51,696 rows; warnings: none
silver ← DonneesOuvertes2023.csv [era_c] 56,000 → 56,000 rows; warnings: none
silver ← DonneesOuvertes2024.csv [era_c] 63,600 → 60,000 rows; warnings: ['duplicate share 5.7% > 5%']
silver ← OD_2019_part1.csv [era_a] 25,110 → 25,035 rows; warnings: none
silver ← OD_2019_part2.csv [era_a] 21,390 → 21,322 rows; warnings: none
gold store: Neon PostgreSQL
gold: {'gold.daily_rides': 857, 'gold.hourly_profile': 96, 'gold.station_day': 141237, 'gold.weather_daily': 976, 'gold.weather_hourly': 23428, 'ops.schema_registry': 11, 'ops.dq_results': 210, 'ops.pipeline_runs': 226}
done in 79.9s
Container called exit(0).
```

## Log of mobilite-etl-jkzr7
```
bronze store: MongoDB Atlas
no rides files found in data/bronze/bixi — run src/download_bixi.py or src/make_sample_data.py
Container called exit(1).
```
