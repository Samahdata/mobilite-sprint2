"""
gold.py — silver → gold marts in PostgreSQL (Neon) or SQLite fallback.

Marts (one row per …):
  gold.daily_rides      date            rides, median/mean duration, member share (NULL when the era has no flag),
                                        weather of the day (mean temp, total precip), weekday flag
  gold.hourly_profile   season × hour   share of rides starting at that hour
  gold.station_day      station × date  departures, arrivals (keyed by code: or name: key)
  gold.weather_daily    date            mean/min/max temp, precipitation, rainy-day flag
  ops.schema_registry   file            era, columns, rows in/out (from the manifest)
  ops.dq_results        run × file      cleaning log + warnings
  ops.pipeline_runs     step            status log

Loading is idempotent: every load deletes the partition (season/month) it is about to write.
"""
from __future__ import annotations

import json

import pandas as pd
from sqlalchemy import text

from . import config
from .silver import read_silver_rides, read_silver_weather
from .storage import gold_engine, qualify, bronze_db
from . import storage
from .bronze import log_run


def _delete_insert(df: pd.DataFrame, table: str, key_cols: list[str]) -> int:
    """Delete rows whose key values appear in df, then append df. Works on Postgres and SQLite."""
    eng = gold_engine(); t = qualify(table)
    if df.empty:
        return 0
    with eng.begin() as con:
        try:
            keys = df[key_cols].drop_duplicates()
            for _, row in keys.iterrows():
                cond = " AND ".join(f"{c} = :{c}" for c in key_cols)
                con.execute(text(f"DELETE FROM {t} WHERE {cond}"), {c: (row[c].item() if hasattr(row[c], 'item') else row[c]) for c in key_cols})
        except Exception:  # table may not exist yet on SQLite
            pass
    df.to_sql(t.split(".")[-1], eng, schema=(None if "." not in t else t.split(".")[0]), if_exists="append", index=False, method="multi",
              chunksize=max(1, 30_000 // max(len(df.columns), 1)))   # SQLite and Postgres cap the parameters per statement
    return len(df)


def build_daily_rides(rides: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    r = rides.copy(); r["date"] = r["start_ts"].dt.tz_convert(config.TZ).dt.date
    g = r.groupby("date").agg(rides=("ride_id", "count"), mean_duration_min=("duration_sec", lambda s: s.mean() / 60),
                              median_duration_min=("duration_sec", lambda s: s.median() / 60),
                              member_share=("is_member", "mean"), schema_era=("schema_era", "first")).reset_index()
    g["date"] = pd.to_datetime(g["date"]); g["season"] = g["date"].dt.year; g["month"] = g["date"].dt.month
    g["is_weekend"] = g["date"].dt.weekday >= 5
    if not weather.empty:
        w = weather.copy(); w["date"] = w["ts"].dt.tz_convert(config.TZ).dt.normalize().dt.tz_localize(None)
        wd = w.groupby("date").agg(temp_mean_c=("temp_c", "mean"), temp_max_c=("temp_c", "max"), precip_mm=("precip_mm", "sum")).reset_index()
        g = g.merge(wd, on="date", how="left")
    else:
        g["temp_mean_c"] = g["temp_max_c"] = g["precip_mm"] = None
    return g[["date", "season", "month", "is_weekend", "rides", "mean_duration_min", "median_duration_min", "member_share", "temp_mean_c", "temp_max_c", "precip_mm", "schema_era"]]


def build_hourly_profile(rides: pd.DataFrame) -> pd.DataFrame:
    r = rides.copy(); r["hour"] = r["start_ts"].dt.tz_convert(config.TZ).dt.hour; r["season"] = r["season"].astype(int)
    g = r.groupby(["season", "hour"]).size().rename("rides").reset_index()
    g["share"] = g["rides"] / g.groupby("season")["rides"].transform("sum")
    return g


def build_station_day(rides: pd.DataFrame) -> pd.DataFrame:
    r = rides.copy(); r["date"] = pd.to_datetime(r["start_ts"].dt.tz_convert(config.TZ).dt.date)
    dep = r.groupby(["date", "start_station_key"]).size().rename("departures").reset_index().rename(columns={"start_station_key": "station_key"})
    arr = r.dropna(subset=["end_station_key"]).groupby(["date", "end_station_key"]).size().rename("arrivals").reset_index().rename(columns={"end_station_key": "station_key"})
    g = dep.merge(arr, on=["date", "station_key"], how="outer").fillna({"departures": 0, "arrivals": 0})
    g[["departures", "arrivals"]] = g[["departures", "arrivals"]].astype(int)
    g["season"] = g["date"].dt.year; g["month"] = g["date"].dt.month
    return g[["date", "season", "month", "station_key", "departures", "arrivals"]]


def build_weather_daily(weather: pd.DataFrame) -> pd.DataFrame:
    if weather.empty:
        return pd.DataFrame()
    w = weather.copy(); w["date"] = w["ts"].dt.tz_convert(config.TZ).dt.normalize().dt.tz_localize(None)
    g = w.groupby("date").agg(temp_mean_c=("temp_c", "mean"), temp_min_c=("temp_c", "min"), temp_max_c=("temp_c", "max"),
                              precip_mm=("precip_mm", "sum"), snow_cm=("snow_cm", "sum"), wind_max_kmh=("wind_kmh", "max"),
                              hours_observed=("temp_c", "count")).reset_index()
    g["rainy_day"] = g["precip_mm"] >= 1.0; g["season"] = g["date"].dt.year; g["month"] = g["date"].dt.month
    return g


# [fix 2] the columns of sql/schema.sql — documents carry extra or missing fields; rows must not
OPS_REGISTRY_COLS = ["file_name", "path", "kind", "sha256", "size_bytes", "columns", "schema_era", "registered_at",
                     "processed", "rows_in", "rows_out", "processed_at"]
OPS_DQ_COLS = ["stage", "file", "schema_era", "rows_in", "rows_out", "cleaning_log", "warnings", "partitions",
               "year", "month", "partition", "seasons", "cross_file_duplicates_dropped", "note"]


def _as_json(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    return json.dumps(v, default=str, ensure_ascii=False) if isinstance(v, (list, dict, tuple)) else v


def _replace_table(df: pd.DataFrame, table: str) -> int:
    """Full refresh of a small ops table from its Mongo collection: delete all, insert all (idempotent)."""
    eng = gold_engine(); t = qualify(table)
    with eng.begin() as con:
        try:
            con.execute(text(f"DELETE FROM {t}"))
        except Exception:  # noqa: BLE001 — table not created yet
            pass
    schema, name = (None, t) if storage.IS_SQLITE else table.split(".")
    df.to_sql(name, eng, schema=schema, if_exists="append", index=False)
    return len(df)


def load_ops() -> dict:
    counts = {}
    db = bronze_db()
    man = pd.DataFrame(list(db["file_manifest"].find({})))
    if not man.empty:
        if "kind" in man.columns:
            man = man[man["kind"] != "zip"]                                # download records are not data files
        man = man.reindex(columns=OPS_REGISTRY_COLS)
        for c in man.columns:
            man[c] = man[c].map(_as_json)
        counts["ops.schema_registry"] = _replace_table(man, "ops.schema_registry")
    dq = pd.DataFrame(list(db["dq_results"].find({})))
    if not dq.empty:
        dq = dq.reindex(columns=OPS_DQ_COLS)
        for c in dq.columns:
            dq[c] = dq[c].map(_as_json)
        counts["ops.dq_results"] = _replace_table(dq, "ops.dq_results")
    runs = list(db["pipeline_runs"].find({}))                              # [fix 8] run log in Postgres too
    if runs:
        rr = pd.DataFrame({"step": [r.get("step") for r in runs], "status": [r.get("status") for r in runs],
                           "at": [r.get("at") for r in runs],
                           "detail": [json.dumps({k: v for k, v in r.items() if k not in ("_id", "step", "status", "at")},
                                                 default=str, ensure_ascii=False) for r in runs]})
        counts["ops.pipeline_runs"] = _replace_table(rr, "ops.pipeline_runs")
    return counts


def load_gold(seasons: list[int] | None = None) -> dict:
    rides = read_silver_rides(seasons); weather = read_silver_weather()
    if rides.empty:
        raise RuntimeError("no silver rides to load")
    counts = {}
    daily = build_daily_rides(rides, weather); counts["gold.daily_rides"] = _delete_insert(daily, "gold.daily_rides", ["season", "month"])
    hp = build_hourly_profile(rides); counts["gold.hourly_profile"] = _delete_insert(hp, "gold.hourly_profile", ["season"])
    sd = build_station_day(rides); counts["gold.station_day"] = _delete_insert(sd, "gold.station_day", ["season", "month"])
    wd = build_weather_daily(weather)
    if not wd.empty:
        counts["gold.weather_daily"] = _delete_insert(wd, "gold.weather_daily", ["season", "month"])
    # weather hourly: Mongo weather_raw (bronze) → silver → one row per hour in Postgres, with provenance
    if not weather.empty:
        wh = weather.copy()
        wh["season"] = wh["ts"].dt.year; wh["month"] = wh["ts"].dt.month
        wh["source_doc"] = "weather_raw:" + wh["season"].astype(str) + "-" + wh["month"].map("{:02d}".format)
        if storage.IS_SQLITE:
            wh["ts"] = wh["ts"].astype(str)
        counts["gold.weather_hourly"] = _delete_insert(wh, "gold.weather_hourly", ["season", "month"])
    # ops tables: Mongo documents → typed rows (step 6 of the roadmap)
    counts.update(load_ops())
    log_run("gold.load", "ok", **counts)
    return counts
