# Executive summary — BIXI + weather data platform

**To:** Director of Mobility, Ville de Montréal · **From:** Studio Mobilité, data engineering · **Sprint 2, December 2026**

## What the platform delivers every month

Once a month, without anyone opening a file by hand, the platform collects BIXI trip data and hourly weather, cleans them, and publishes ready-to-use tables:

- **Daily rides** with the weather of the day (temperature, rain): how many trips, how long, and on which days.
- **Hourly profile** per season: when Montrealers ride (the evening peak is the busiest hour).
- **Station activity per day**: departures and arrivals at every station.
- **Daily and hourly weather** for Montréal.

These tables feed the analysts' SQL, the dashboard, and next season's forecasting models. Running the same month twice gives exactly the same numbers, so a retry can never double-count.

## What it watches by itself

- **Format changes.** BIXI has changed its file format three times since 2014. If a new format appears, the platform **stops and raises an alert** instead of guessing.
- **Bad data.** Impossible values (rides ending before they start, coordinates outside Montréal, trips over 2 hours) are repaired or removed, and **every repair is counted**. If something is still wrong after cleaning, the run stops.
- **Changes in behaviour.** Each season is compared with the previous one. Findings on the real BIXI data (2021 → 2023, 17 million trips):
  - Since 2022, BIXI no longer says whether a rider is a member, so **member statistics stop in 2021**. They are shown as "unknown", never as zero.
  - **Ridership grew strongly:** about 24 800 trips a day in 2021, about 43 650 in 2023 (+76 %).
  - **How people ride did not change:** the typical trip stayed close to 11 minutes (10.8 → 10.6), the evening peak stayed at 5 pm, and the weekend share stayed near 27 %.
  - The 2023 → 2024 comparison in the technical files used **simulated (practice) data**, built to check that the platform detects a shift. It does not describe real riders.

## What it cannot answer yet

- **Member vs occasional rider** after 2021, because the data is gone from the source.
- **Whether a change in trip length comes from e-bikes**, because there is no bike type in the data.
- **One station's history across 2022**, because stations lost their ids and are known only by name since then.
- **Exact trip counts**, because there is no official trip id, so two identical trips could be counted once.

## Data to request from BIXI

1. A **native trip id**.
2. **Station ids** in the 2022+ files, or an official id ↔ name table.
3. **Bike type** (mechanical / electric) per trip.
4. The **member or pass type** again (anonymised).
5. The **end location of undocked bikes** (about 2 % of trips have none).

*No personal data is processed: BIXI open data and Open-Meteo hold no user information (Law 25). Sources: BIXI Montréal open data (CC BY 4.0), Open-Meteo (CC BY 4.0).*
