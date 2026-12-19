"""
run_pipeline.py — the orchestrator. One command, idempotent, re-runnable for any month.

  python -m src.run_pipeline --sample                 # process every file in data/bronze/bixi + weather JSON on disk
  python -m src.run_pipeline --season 2023            # process the raw files whose name contains 2023, fetch weather Apr–Nov 2023
  python -m src.run_pipeline --season 2024 --month 6  # one month of weather + the 2024 file(s)
  python -m src.run_pipeline --drift 2021 2023        # drift report only
  python -m src.run_pipeline                          # no arguments = last calendar month (what the schedulers call)
  python -m src.run_pipeline --season 2024 --month 6 --download   # fetch the season zip from bixi.com first (Cloud Run)

--month limits the weather fetch to that month; the season's ride files are re-processed and the season's marts
re-loaded (delete-insert), which is idempotent and keeps hourly_profile (a whole-season mart) correct.
Months outside the BIXI season (Dec–Mar) exit 0 with "nothing to do" so the monthly schedule does not raise
an alert every winter.

Steps: bronze (register + weather) → silver (transform, validate, parquet) → gold (marts) → drift.
Exit code 1 on a hard failure (schema drift, quality gate) so a scheduler can alert.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from pathlib import Path

from . import config
from .bronze import fetch_weather, load_weather_file, log_run
from .silver import process_rides_file, process_weather, QualityGateError
from .gold import load_gold
from .drift import drift_report
from .schema_registry import SchemaDriftError
import pandas as pd


def find_station_file(rides_file: Path) -> Path | None:
    """Pre-2022 files come with a Stations_<year>.csv next to them."""
    year = next((y for y in range(2014, 2022) if str(y) in rides_file.name), None)
    if year is None:
        return None
    for cand in sorted(rides_file.parent.glob("*.csv")):
        if "tation" in cand.name.lower() and str(year) in cand.name:
            return cand
    return None


def rides_files(season: int | None) -> list[Path]:
    files = sorted(p for p in (config.BRONZE / "bixi").rglob("*.csv") if "tation" not in p.name.lower())
    if season:
        # [fix 10 — AI-assisted (Claude)] the real 2023 zip holds "DonneesOuvertes (1).csv": no year in the name.
        # download_bixi.py unzips each season into data/bronze/bixi/<season>/, so the folder name counts too.
        files = [f for f in files if str(season) in f.name or f.parent.name == str(season)]
    return files


def _sync_run_log() -> None:
    """Copy the Mongo run log to ops.pipeline_runs after the final status is written, failures included,
    so 'did last night's run fail?' can be answered in SQL. Never hides the real outcome."""
    try:
        from .gold import load_ops
        load_ops()
    except Exception as exc:  # noqa: BLE001
        print(f"(run log not copied to Postgres: {type(exc).__name__})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true", help="process everything already in data/bronze (no network)")
    ap.add_argument("--season", type=int); ap.add_argument("--month", type=int)
    ap.add_argument("--drift", nargs=2, type=int, metavar=("REF", "CUR"))
    ap.add_argument("--skip-weather", action="store_true")
    ap.add_argument("--file", type=Path, help="process one raw rides file only (bronze → silver), e.g. the checkpoint demos")
    ap.add_argument("--download", action="store_true", help="download the season's zip from bixi.com if no file is on disk")
    a = ap.parse_args(argv)
    # [AI-assisted (Claude)] argument checks and a default month for the schedulers
    if a.month and not a.season:
        ap.error("--month needs --season")
    if a.month and not 1 <= a.month <= 12:
        ap.error("--month must be 1–12")
    if a.file:   # demo / debugging: one file through bronze → silver, same gates, same exit codes
        try:
            res = process_rides_file(a.file, find_station_file(a.file))
            print(f"silver ← {a.file.name} [{res['schema_era']}] {res['rows_in']:,} → {res['rows_out']:,} rows"); return 0
        except (SchemaDriftError, QualityGateError) as exc:
            log_run("pipeline", "failed", error=str(exc), file=str(a.file)); _sync_run_log(); print("PIPELINE STOPPED:", exc); return 1
    if not (a.sample or a.season or a.drift):
        last = pd.Timestamp.now(tz=config.TZ).normalize().replace(day=1) - pd.Timedelta(days=1)
        a.season, a.month = last.year, last.month
        print(f"no arguments: running last month {a.season}-{a.month:02d}")
    t0 = time.time(); log_run("pipeline", "started", args=vars(a))
    if a.month and a.month not in config.SEASON_MONTHS and not a.sample:
        print(f"{a.season}-{a.month:02d} is outside the BIXI season (Apr–Nov): nothing to do")
        log_run("pipeline", "skipped", reason="off-season month", season=a.season, month=a.month); return 0
    try:
        if a.drift and not (a.sample or a.season):
            print(drift_report(*a.drift).to_string(index=False)); return 0
        # ---- bronze: weather
        if not a.skip_weather:
            if a.sample:
                for f in sorted((config.BRONZE / "weather").glob("*.json")):
                    d = load_weather_file(f); process_weather(d["year"], d["month"])
            else:
                months = [a.month] if a.month else config.SEASON_MONTHS
                for m in months:
                    d = fetch_weather(a.season, m); process_weather(d["year"], d["month"])
        # ---- bronze → silver: rides
        files = rides_files(None if a.sample else a.season)
        if not files and a.download and a.season:
            from .download_bixi import discover, download
            links = discover()
            if a.season in links:
                download(links[a.season], a.season); files = rides_files(a.season)
        if not files:
            print("no rides files found in data/bronze/bixi — run src/download_bixi.py or src/make_sample_data.py"); return 1
        for f in files:
            res = process_rides_file(f, find_station_file(f))
            print(f"silver ← {f.name} [{res['schema_era']}] {res['rows_in']:,} → {res['rows_out']:,} rows; warnings: {res['warnings'] or 'none'}")
        # ---- gold
        counts = load_gold(None if a.sample else [a.season]); print("gold:", counts)
        # ---- drift
        if a.drift:
            print(drift_report(*a.drift).to_string(index=False))
        log_run("pipeline", "ok", seconds=round(time.time() - t0, 1)); _sync_run_log(); print(f"done in {time.time()-t0:.1f}s")
        return 0
    except (SchemaDriftError, QualityGateError) as exc:
        log_run("pipeline", "failed", error=str(exc)); _sync_run_log(); print("PIPELINE STOPPED:", exc); return 1
    except Exception as exc:  # noqa: BLE001
        log_run("pipeline", "failed", error=repr(exc)); traceback.print_exc(); _sync_run_log(); return 1


if __name__ == "__main__":
    sys.exit(main())
