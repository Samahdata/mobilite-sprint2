"""
silver.py — bronze → silver. Uniform schema, de-duplicated, validated, written as parquet
partitioned by season/month (data/silver/rides/season=YYYY/month=MM/<source>.parquet).

Quality gates (pandera) run on every chunk; a failing gate raises and the run stops.
Soft checks (null shares, outlier rates) are recorded, not fatal — thresholds in GATES.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.pandas as pa

from . import config
from .bronze import register_file, mark_processed, log_run
from .schema_registry import to_silver, read_stations
from .storage import bronze_db

CHUNK = 250_000

GATES = {
    "max_duration_sec": 7_200,     # BIXI open data excludes > 2 h
    "min_duration_sec": 60,        # and < 1 min
    "max_null_share_end": 0.02,    # rides with no end station (bike not docked)
    "max_null_share_start": 0.001, # [fix 11] rides with no start station: dropped, warning above 0.1 %
    "max_dup_share": 0.05,         # exact duplicates across files
    "lat_range": (45.3, 45.8), "lon_range": (-74.1, -73.3),
}

RideSchema = pa.DataFrameSchema({
    "ride_id": pa.Column(str, nullable=False),
    "season": pa.Column("Int64", pa.Check.between(2014, 2035)),
    "month": pa.Column("Int64", pa.Check.between(1, 12)),
    "start_ts": pa.Column(pd.DatetimeTZDtype(tz=config.TZ), nullable=False),
    "end_ts": pa.Column(pd.DatetimeTZDtype(tz=config.TZ), nullable=True),
    "duration_sec": pa.Column(float, pa.Check.between(GATES["min_duration_sec"], GATES["max_duration_sec"]), nullable=True),
    "start_station_key": pa.Column(str, nullable=False),
    "end_station_key": pa.Column(str, nullable=True),
    "start_lat": pa.Column(float, pa.Check.between(*GATES["lat_range"]), nullable=True),
    "start_lon": pa.Column(float, pa.Check.between(*GATES["lon_range"]), nullable=True),
    "end_lat": pa.Column(float, pa.Check.between(*GATES["lat_range"]), nullable=True),
    "end_lon": pa.Column(float, pa.Check.between(*GATES["lon_range"]), nullable=True),
    "is_member": pa.Column(float, pa.Check.isin([0.0, 1.0]), nullable=True),
    "source_file": pa.Column(str), "schema_era": pa.Column(str),
}, coerce=True, strict=True)


class QualityGateError(Exception):
    pass


def _gate(schema: pa.DataFrameSchema, df: pd.DataFrame, what: str) -> pd.DataFrame:
    """[fix 5] A hard gate: pandera's error becomes QualityGateError, so run_pipeline reports
    'PIPELINE STOPPED' (exit 1) with the failing checks, not a generic traceback."""
    try:
        return schema.validate(df, lazy=True)
    except pa.errors.SchemaErrors as exc:
        fc = exc.failure_cases
        summary = fc.groupby(["column", "check"], dropna=False).size().reset_index(name="n").to_dict("records")
        log_run("quality_gate", "failed", what=what, failures=summary)
        raise QualityGateError(f"{what}: quality gate failed -> {summary}") from exc


def _clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Repairs that are *decisions*, each counted so the cleaning log is automatic."""
    n0 = len(df); log = {"rows_in": n0}
    # 1. timestamps that could not be parsed
    bad_ts = df["start_ts"].isna(); log["unparseable_start_ts"] = int(bad_ts.sum()); df = df[~bad_ts]
    # 2. end before start → impossible; drop
    neg = df["end_ts"].notna() & (df["end_ts"] < df["start_ts"]); log["end_before_start"] = int(neg.sum()); df = df[~neg]
    # 3. duration outside BIXI's published range → drop (the official files already apply it; files from other sources may not)
    out = df["duration_sec"].notna() & ~df["duration_sec"].between(GATES["min_duration_sec"], GATES["max_duration_sec"])
    log["duration_out_of_range"] = int(out.sum()); df = df[~out]
    # 4. swapped lat/lon (a longitude in the latitude column): fix, don't drop
    for side in ("start", "end"):
        sw = df[f"{side}_lat"].between(*GATES["lon_range"]) & df[f"{side}_lon"].between(*GATES["lat_range"])
        log[f"{side}_latlon_swapped"] = int(sw.sum())
        if sw.any():
            lat = df.loc[sw, f"{side}_lon"].values; lon = df.loc[sw, f"{side}_lat"].values
            df.loc[sw, f"{side}_lat"] = lat; df.loc[sw, f"{side}_lon"] = lon
    # 5. coordinates outside Montréal → set to null (keep the ride)
    for side in ("start", "end"):
        bad = df[f"{side}_lat"].notna() & ~(df[f"{side}_lat"].between(*GATES["lat_range"]) & df[f"{side}_lon"].between(*GATES["lon_range"]))
        log[f"{side}_coords_outside_mtl_nulled"] = int(bad.sum()); df.loc[bad, [f"{side}_lat", f"{side}_lon"]] = np.nan
    # 6. missing end station (bike never docked)
    # adapters now give a real missing value; the text forms are still accepted from older code / tests
    df.loc[df["end_station_key"].isin(["name:None", "code:nan", "name:nan"]), "end_station_key"] = None
    log["missing_end_station"] = int(df["end_station_key"].isna().sum())
    # 6b. [fix 11 — AI-assisted (Claude)] missing START station. The real 2023 file has 91 such rides out of ~11 M
    # (empty STARTSTATIONNAME). A ride must belong to a station to reach the station marts, so drop it and count it,
    # like the other decisions here. Before this, the hard not-null gate stopped the whole season on 91 rows.
    df.loc[df["start_station_key"].isin(["name:None", "code:nan", "name:nan", "name:"]), "start_station_key"] = None
    ms = df["start_station_key"].isna(); log["missing_start_station_dropped"] = int(ms.sum()); df = df[~ms]
    # 7. exact duplicates (same ride_id) within the chunk
    d = df.duplicated("ride_id"); log["duplicates_in_file"] = int(d.sum()); df = df[~d]
    log["rows_out"] = len(df)
    return df, log


def _soft_gates(log: dict, n_in: int) -> list[str]:
    warnings = []
    if n_in and log["duplicates_in_file"] / n_in > GATES["max_dup_share"]:
        warnings.append(f"duplicate share {log['duplicates_in_file']/n_in:.1%} > {GATES['max_dup_share']:.0%}")
    if n_in and log["missing_end_station"] / n_in > GATES["max_null_share_end"]:
        warnings.append(f"missing end station {log['missing_end_station']/n_in:.1%} > {GATES['max_null_share_end']:.0%}")
    if n_in and log.get("missing_start_station_dropped", 0) / n_in > GATES["max_null_share_start"]:
        warnings.append(f"missing start station {log['missing_start_station_dropped']/n_in:.2%} > {GATES['max_null_share_start']:.1%}")
    return warnings


def process_rides_file(path: Path, stations_path: Path | None = None) -> dict:
    """One raw rides file → parquet partitions. Idempotent: partitions for this source are rewritten."""
    manifest = register_file(path, "rides")
    era = manifest["schema_era"]
    stations = read_stations(stations_path) if stations_path else None
    if stations_path:
        register_file(stations_path, "stations")
    total_in = total_out = 0; agg_log = {}
    parts = []
    # [fix 3] dtype=str: read every field as text and let the era adapter type it. Otherwise one missing
    # station code turns the column into floats and '6100' becomes '6100.0'.
    for chunk in pd.read_csv(path, chunksize=CHUNK, dtype=str, keep_default_na=True):
        s = to_silver(chunk, era, path.name, stations)
        s, log = _clean(s)
        for k, v in log.items():
            agg_log[k] = agg_log.get(k, 0) + v
        _gate(RideSchema, s, path.name)            # hard gate: raises QualityGateError
        total_in += len(chunk); total_out += len(s); parts.append(s)
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=config.SILVER_COLUMNS)
    # cross-chunk duplicates (same ride_id in two chunks)
    d = df.duplicated("ride_id"); agg_log["duplicates_in_file"] = agg_log.get("duplicates_in_file", 0) + int(d.sum()); df = df[~d]
    warnings = _soft_gates(agg_log, total_in)
    # write partitions; replace any previous output of the same source file (idempotent)
    written = []
    for (season, month), g in df.groupby(["season", "month"]):
        pdir = config.SILVER / "rides" / f"season={season}" / f"month={int(month):02d}"; pdir.mkdir(parents=True, exist_ok=True)
        out = pdir / f"{path.stem}.parquet"; g.to_parquet(out, index=False); written.append(str(out.relative_to(config.ROOT)))
    mark_processed(manifest["sha256"], total_in, len(df))
    result = {"file": path.name, "schema_era": era, "rows_in": total_in, "rows_out": len(df), "cleaning_log": agg_log,
              "warnings": warnings, "partitions": written}
    bronze_db()["dq_results"].insert_one({"stage": "silver", **result})
    log_run("silver.rides", "warning" if warnings else "ok", file=path.name, rows_in=total_in, rows_out=len(df), warnings=warnings)
    return result


# ------------------------------------------------------------------ weather bronze → silver
WeatherSchema = pa.DataFrameSchema({
    "ts": pa.Column(pd.DatetimeTZDtype(tz=config.TZ), nullable=False, unique=True),
    "temp_c": pa.Column(float, pa.Check.between(-45, 45), nullable=True),
    "precip_mm": pa.Column(float, pa.Check.ge(0), nullable=True),
    "rain_mm": pa.Column(float, pa.Check.ge(0), nullable=True),
    "snow_cm": pa.Column(float, pa.Check.ge(0), nullable=True),
    "wind_kmh": pa.Column(float, pa.Check.between(0, 200), nullable=True),
    "humidity_pct": pa.Column(float, pa.Check.between(0, 100), nullable=True),
}, coerce=True)


def process_weather(year: int, month: int) -> dict:
    """Mongo weather_raw document → tidy hourly parquet (one row per hour, gaps filled with NaN)."""
    doc = bronze_db()["weather_raw"].find_one({"year": year, "month": month})
    if not doc:
        raise FileNotFoundError(f"no weather_raw document for {year}-{month:02d}; run bronze.fetch_weather first")
    h = doc["payload"]["hourly"]
    lengths = {k: len(v) for k, v in h.items()}
    if len(set(lengths.values())) != 1:     # parallel arrays must line up, or every later hour is shifted
        raise QualityGateError(f"weather {year}-{month:02d}: parallel arrays of unequal length {lengths}")
    raw = pd.DataFrame({"time": h["time"], "temp_c": h.get("temperature_2m"), "precip_mm": h.get("precipitation"),
                        "rain_mm": h.get("rain"), "snow_cm": h.get("snowfall"), "wind_kmh": h.get("wind_speed_10m"),
                        "humidity_pct": h.get("relative_humidity_2m")})
    log = {"rows_in": len(raw)}
    df = _localise_hours(raw)
    log["dst_repeated_hour_kept"] = int(df.pop("_dst_second").sum())
    log["duplicate_hours"] = int(df.duplicated("ts").sum()); df = df.drop_duplicates("ts")   # re-fetched overlap
    # [fix 6] reindex on the whole calendar month (a gap at the very end of the month is a gap too)
    first = pd.Timestamp(year=year, month=month, day=1, tz=config.TZ)
    full = pd.date_range(first, first + pd.offsets.MonthBegin(1), freq="h", tz=config.TZ, inclusive="left")
    log["hours_outside_month_dropped"] = int((~df["ts"].isin(full)).sum())
    df = df.set_index("ts").reindex(full).rename_axis("ts").reset_index()
    log["missing_hours_filled_nan"] = int(df["temp_c"].isna().sum())
    for c in ["temp_c", "precip_mm", "rain_mm", "snow_cm", "wind_kmh", "humidity_pct"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    _gate(WeatherSchema, df, f"weather {year}-{month:02d}")
    out = config.SILVER / "weather" / f"weather_{year}-{month:02d}.parquet"; df.to_parquet(out, index=False)
    log["rows_out"] = len(df)
    res = {"year": year, "month": month, "cleaning_log": log, "partition": str(out.relative_to(config.ROOT))}
    bronze_db()["dq_results"].insert_one({"stage": "silver_weather", **res}); log_run("silver.weather", "ok", **res)
    return res


def _localise_hours(raw: pd.DataFrame) -> pd.DataFrame:
    """[fix 6] Open-Meteo local-time strings → tz-aware hours.
    On the fall-back night '01:00' appears twice: the 1st is EDT, the 2nd is EST — both are real hours and both
    are kept. A re-fetch overlap repeats strings too; occurrences beyond the DST pair are true duplicates."""
    naive = pd.to_datetime(raw["time"])
    occ = raw.groupby("time").cumcount().to_numpy()
    probe = naive.dt.tz_localize(config.TZ, ambiguous="NaT", nonexistent="shift_forward")
    amb = probe.isna().to_numpy() & naive.notna().to_numpy()
    is_dst = np.where(amb, occ % 2 == 0, True)          # 1st occurrence of an ambiguous hour = summer time
    out = raw.drop(columns="time").copy()
    out.insert(0, "ts", naive.dt.tz_localize(config.TZ, ambiguous=is_dst, nonexistent="shift_forward"))
    out["_dst_second"] = amb & (occ % 2 == 1) & (occ < 2)
    return out


def read_silver_rides(seasons: list[int] | None = None) -> pd.DataFrame:
    files = sorted((config.SILVER / "rides").rglob("*.parquet"))
    if seasons:
        files = [f for f in files if any(f"season={s}" in str(f) for s in seasons)]
    if not files:
        return pd.DataFrame(columns=config.SILVER_COLUMNS)
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    # the same ride can appear in two source files (overlapping extracts): keep one, count it
    n_dup = int(df.duplicated("ride_id").sum())
    if n_dup:
        bronze_db()["dq_results"].insert_one({"stage": "silver_read", "seasons": seasons, "cross_file_duplicates_dropped": n_dup,
                                              "note": "same ride_id in two source files (overlapping extracts)"})
    return df.drop_duplicates("ride_id")


def read_silver_weather() -> pd.DataFrame:
    files = sorted((config.SILVER / "weather").glob("*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True).drop_duplicates("ts") if files else pd.DataFrame()
