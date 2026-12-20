# Design decisions — Sprint 2 (Mobilité Montréal pipeline)

Diagram: [`architecture_mobilite.svg`](architecture_mobilite.svg) (PNG: [`architecture_mobilite.png`](architecture_mobilite.png)).
Each decision gives the choice, the alternative I rejected, and why.

---

## 1. Rides live in parquet (silver) and only aggregates go to PostgreSQL; MongoDB keeps evidence, not rides

**Chosen.** Rides are stored as parquet partitioned by `season=/month=`. PostgreSQL (Neon) holds only the marts, which are small and keyed. MongoDB (Atlas) holds the semi-structured evidence: the file manifest, the raw weather JSON, the run log, the cleaning results and the drift reports.

**Rejected: rides as documents in MongoDB, or every ride as a row in Postgres.** One real season is millions of flat rows. In MongoDB that would fill the 512 MB free tier and buy nothing, because rides have a fixed shape and are read by column. In Postgres it would fill the Neon free tier and make every re-load slow. Parquet is columnar and compressed, and a re-run replaces exactly one partition.

**Rule I followed:** semi-structured and append-only evidence goes to MongoDB, flat data queried by analysts goes to PostgreSQL, and large columnar data goes to parquet.

## 2. Loads are delete-insert by (season, month), not append and not row-by-row upsert

**Chosen.** Before writing a month, the load deletes that month's rows in each mart, then inserts. `hourly_profile` has a season grain, so it is deleted and rebuilt for the whole season. The proof: running the sample twice leaves `daily_rides = 857` and `station_day = 141 237` rows, and only the run log grows.

**Rejected:**
- **Append-only.** Every retry doubles the numbers, and a scheduler retries.
- **Upsert on `ride_id`.** That needs rides in Postgres (see decision 1) and a unique index on millions of rows. Delete-insert on the partition key is simpler and just as idempotent for marts. Upsert is kept where the grain is a natural key: the hourly weather keyed by `ts`.

## 3. An unknown file format stops the run (SchemaDriftError); it is not skipped or guessed

**Chosen.** Each era has a header fingerprint. A file that matches none raises `SchemaDriftError` and the run exits with code 1, so the scheduler marks it failed and someone is alerted. A file once marked `UNKNOWN` is checked again after a new era is registered.

**Rejected:**
- **Skip the file and continue.** The marts would silently miss a season, and the numbers would look right but be wrong.
- **Guess the columns by position or name similarity.** BIXI changed meaning as well as names in 2022 (epoch-ms UTC instead of local strings, no duration, no member flag). A guess produces plausible wrong numbers, which is worse than no numbers.

## 4. After 2022 stations are keyed by normalised name; there is no attempt to match them to old codes

**Chosen.** Era_c files carry no station id. The key is `name:` plus the name lowercased, without accents and with spaces collapsed. This unified 2,500 accent and case variants in the practice data (220 stations stay 220). Before 2022 the key is `code:<id>`.

**Rejected: fuzzy-matching post-2022 names to pre-2022 codes, or matching by coordinates.** No ground truth is available to check a match, stations move and get renamed, and a wrong match would quietly merge two stations' histories. The cost is stated in `LIMITATIONS.md`: station-level series do not continue across the 2022 break, and the station-mix PSI across the break is "major" by construction, not by behaviour.

## 5. Drift decisions use PSI with stated thresholds (0.10 and 0.25); KS is reported but does not decide

**Chosen.** PSI uses 10 quantile bins of the reference season, with < 0.10 stable, 0.10–0.25 moderate and > 0.25 major. It is computed on duration, hour of day, station mix and weekday, alongside the schema era, KPI continuity and daily volume. Results:
- **2021 → 2023:** the schema changed and `is_member` availability went from 1.00 to 0.00 (broken). This is the **data engineer's** job: a new adapter, and NULL rather than 0.
- **2023 → 2024 (practice data, shift planted on purpose):** duration PSI is 0.23 (moderate, median 12.5 → 9.6 min) and the peak hour moved from 17 h to 18 h, with the same schema. This shows the report catches a behaviour change; it is not a real finding. On a real shift of this kind, it would be the **analyst's or data scientist's** job to explain it and to check models trained on the previous season. On the real files, 2021 → 2023 shows no such shift (median 10.8 → 10.6 min, PSI 0.001).

**Rejected: deciding on the KS p-value.** With tens of thousands of rides, the p-value is about 0 for any shift (KS p = 5e-78 for a 1-minute change in median between 2021 and 2023). It answers "is there any difference", which is always yes, rather than "how big".

---

## Smaller decisions

- **Hard gate vs warning.** Out-of-range values after cleaning, impossible coordinates after repair and misaligned weather arrays are **stops**, because they mean a rule is broken. A duplicate share above 5 % or missing end stations above 2 % are **warnings**, because they are a real operational signal, not a bug.
- **Repairs are counted, never silent.** Swapped coordinates are fixed, (0, 0) coordinates become NULL and the ride is kept, and rides that end before they start are dropped. Each of these has a counter in `dq_results`.
- **Timestamps are always tz-aware (America/Toronto).** Era_c epoch-ms values are converted from UTC; era_a and era_b local strings are localised. On the fall-back night both 01:00 weather hours are kept (EDT, then EST).
- **No silent fallback in production.** `REQUIRE_REMOTE=1` on the VM and on Cloud Run makes an unreachable Atlas or Neon a failure instead of a quiet write to a throw-away local file.
- **The Cloud Run image carries the practice bronze files (≈ 23 MB, no secrets)**, so the scheduled job is reproducible and needs no network access to bixi.com. For real seasons, the same image runs with `--season YYYY --month MM --download`, fetching the zip into the ephemeral disk at run time (its URL and sha256 land in the manifest). Rejected: a GCS mount (gcsfuse), which is one more moving part for a monthly job.
- **Everything runs in `us-central1`**, not Montréal (`northamerica-northeast1`): the free e2-micro VM and the free US storage tier exist only in us-west1, us-central1 and us-east1. The latency cost is irrelevant for a batch job.
