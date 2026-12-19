"""
schema_registry.py — detect which BIXI file era a CSV belongs to, and map every era to
the one uniform silver schema. This is the heart of "schema drift handled explicitly".

Known eras (header fingerprints):
  era_a  2014–2020  start_date,start_station_code,end_date,end_station_code,duration_sec,is_member
  era_b  2021       start_date,emplacement_pk_start,end_date,emplacement_pk_end,duration_sec,is_member
  era_c  2022+      STARTSTATIONNAME,STARTSTATIONARRONDISSEMENT,STARTSTATIONLATITUDE,STARTSTATIONLONGITUDE,
                    ENDSTATIONNAME,ENDSTATIONARRONDISSEMENT,ENDSTATIONLATITUDE,ENDSTATIONLONGITUDE,
                    STARTTIMEMS,ENDTIMEMS           (epoch milliseconds, UTC; no duration, no member flag)
Station files:
  2014–2020  code,name,latitude,longitude  (2019: Code,name,latitude,longitude)
  2021       pk,name,latitude,longitude
  2022+      no station file: coordinates travel with every ride

A header that matches none of these raises SchemaDriftError: the run must stop and a human
must register the new era. That is the correct behaviour for a production pipeline.
"""
from __future__ import annotations

import hashlib
import unicodedata

import numpy as np
import pandas as pd

from . import config


class SchemaDriftError(Exception):
    pass


ERAS = {
    "era_a": {"start_date", "start_station_code", "end_date", "end_station_code", "duration_sec", "is_member"},
    "era_b": {"start_date", "emplacement_pk_start", "end_date", "emplacement_pk_end", "duration_sec", "is_member"},
    "era_c": {"STARTSTATIONNAME", "STARTSTATIONARRONDISSEMENT", "STARTSTATIONLATITUDE", "STARTSTATIONLONGITUDE",
              "ENDSTATIONNAME", "ENDSTATIONARRONDISSEMENT", "ENDSTATIONLATITUDE", "ENDSTATIONLONGITUDE",
              "STARTTIMEMS", "ENDTIMEMS"},
}


def detect_era(columns: list[str]) -> str:
    cols = {c.strip() for c in columns}
    for era, sig in ERAS.items():
        if sig.issubset(cols):
            return era
    raise SchemaDriftError(f"Unknown BIXI file schema: {sorted(cols)}")


def norm_name(s: str) -> str:
    """Station name key: lowercase, accents removed, spaces collapsed, common prefixes unified."""
    if s is None or pd.isna(s) or str(s).strip() == "":
        return None
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = " ".join(s.lower().replace("métro", "metro").split())
    for a, b in [(" / ", " / "), ("st-", "saint-"), ("ste-", "sainte-")]:
        s = s.replace(a, b)
    return s


def _code(series: pd.Series) -> pd.Series:
    """[fix 3] Station code as clean text. A file read with a missing value turns the whole column into floats
    ('6100' -> '6100.0'), which broke both the station-file lookup and the key. Missing stays missing."""
    s = series.astype("string").str.strip()
    s = s.str.replace(r"\.0$", "", regex=True)
    return s.mask(s.isin(["", "nan", "None", "<NA>"]))


def _num(values) -> np.ndarray:
    """Text/any → plain float64 with NaN for missing. pandas ≥ 3.1 returns pyarrow-backed numbers with <NA>,
    which break NaN checks downstream; this keeps every numeric silver column a classic float64 on all versions."""
    return pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype="float64", na_value=np.nan)


def _key(prefix: str, values: pd.Series) -> pd.Series:
    """'code:6100' / 'name:metro …' — or a real missing value (never the text 'code:nan' or 'name:None')."""
    v = values.astype("string")
    keyed = (prefix + v).astype(object)
    return pd.Series(np.where(v.notna().to_numpy(), keyed.to_numpy(), None), index=values.index, dtype=object)


def ride_id(parts: pd.DataFrame) -> pd.Series:
    """Deterministic id from the fields that identify a ride; makes re-runs idempotent and exposes duplicates."""
    key = None
    for c in parts.columns:
        col = parts[c].astype("string").fillna("")
        key = col if key is None else key + "|" + col
    return key.map(lambda k: hashlib.md5(str(k).encode()).hexdigest())


def to_silver(df: pd.DataFrame, era: str, source_file: str, stations: pd.DataFrame | None = None) -> pd.DataFrame:
    """Map one raw chunk to the uniform silver schema. Timestamps become tz-aware America/Toronto."""
    df = df.rename(columns=lambda c: c.strip())
    out = pd.DataFrame()
    if era in ("era_a", "era_b"):
        s_col, e_col = ("start_station_code", "end_station_code") if era == "era_a" else ("emplacement_pk_start", "emplacement_pk_end")
        out["start_ts"] = pd.to_datetime(df["start_date"], errors="coerce").dt.tz_localize(config.TZ, ambiguous="NaT", nonexistent="NaT")
        out["end_ts"] = pd.to_datetime(df["end_date"], errors="coerce").dt.tz_localize(config.TZ, ambiguous="NaT", nonexistent="NaT")
        out["duration_sec"] = _num(df["duration_sec"])
        out["start_station_key"] = _key("code:", _code(df[s_col]))
        out["end_station_key"] = _key("code:", _code(df[e_col]))
        out["is_member"] = _num(df["is_member"])
        for side, col in (("start", s_col), ("end", e_col)):
            if stations is not None:
                st = stations.set_index("code")
                codes = _code(df[col])
                out[f"{side}_lat"] = _num(codes.map(st["latitude"]))
                out[f"{side}_lon"] = _num(codes.map(st["longitude"]))
            else:
                out[f"{side}_lat"] = np.nan; out[f"{side}_lon"] = np.nan
    elif era == "era_c":
        out["start_ts"] = pd.to_datetime(pd.Series(_num(df["STARTTIMEMS"]), index=df.index), unit="ms", utc=True).dt.tz_convert(config.TZ)
        out["end_ts"] = pd.to_datetime(pd.Series(_num(df["ENDTIMEMS"]), index=df.index), unit="ms", utc=True).dt.tz_convert(config.TZ)
        out["duration_sec"] = _num((out["end_ts"] - out["start_ts"]).dt.total_seconds())
        out["start_station_key"] = _key("name:", df["STARTSTATIONNAME"].map(norm_name))
        out["end_station_key"] = _key("name:", df["ENDSTATIONNAME"].map(norm_name))
        out["is_member"] = np.nan                      # the field no longer exists: KPI continuity break
        out["start_lat"] = _num(df["STARTSTATIONLATITUDE"])
        out["start_lon"] = _num(df["STARTSTATIONLONGITUDE"])
        out["end_lat"] = _num(df["ENDSTATIONLATITUDE"])
        out["end_lon"] = _num(df["ENDSTATIONLONGITUDE"])
    else:
        raise SchemaDriftError(era)

    out["season"] = out["start_ts"].dt.year.astype("Int64")
    out["month"] = out["start_ts"].dt.month.astype("Int64")
    out["source_file"] = source_file
    out["schema_era"] = era
    out["ride_id"] = ride_id(out[["start_ts", "end_ts", "start_station_key", "end_station_key"]])
    return out[config.SILVER_COLUMNS]


def read_stations(path) -> pd.DataFrame:
    st = pd.read_csv(path)
    st = st.rename(columns={c: c.strip().lower() for c in st.columns}).rename(columns={"pk": "code"})
    st["code"] = _code(st["code"])
    return st[["code", "name", "latitude", "longitude"]]
