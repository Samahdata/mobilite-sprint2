"""
test_fixes.py — one test per bug found in the review (fixes 1–8). [AI-generated with Claude — marked as required]
Runs offline with the JSONL + SQLite fallbacks pointed at a temporary folder.
"""
import json

import numpy as np
import pandas as pd
import pytest

from src import config, storage


@pytest.fixture
def tmp_stores(tmp_path, monkeypatch):
    """Fresh, empty local stores for one test."""
    monkeypatch.setattr(config, "MONGODB_URI", ""); monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "GOLD_SQLITE", tmp_path / "gold.db"); monkeypatch.setattr(config, "BRONZE", tmp_path / "bronze")
    monkeypatch.setattr(storage, "_bronze", None); monkeypatch.setattr(storage, "_engine", None)
    yield tmp_path
    storage._bronze = None; storage._engine = None


# fix 1 — production never falls back silently
def test_require_remote_refuses_local_fallback(monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_REMOTE", True); monkeypatch.setattr(config, "MONGODB_URI", "")
    monkeypatch.setattr(storage, "_bronze", None)
    with pytest.raises(RuntimeError, match="REQUIRE_REMOTE"):
        storage.bronze_db()
    monkeypatch.setattr(config, "DATABASE_URL", ""); monkeypatch.setattr(storage, "_engine", None)
    with pytest.raises(RuntimeError, match="REQUIRE_REMOTE"):
        storage.gold_engine()


# fix 2 — download records (zip, extra fields, lists) and list-valued fields do not break the ops load
def test_ops_load_survives_real_data_manifest(tmp_stores):
    from src.gold import load_ops
    db = storage.bronze_db()
    db["file_manifest"].insert_one({"file_name": "a.csv", "kind": "rides", "sha256": "1", "columns": ["x", "y"], "schema_era": "era_c"})
    db["file_manifest"].insert_one({"file_name": "2023.zip", "kind": "zip", "sha256": "2", "season": 2023, "url": "u", "members": ["a.csv"]})
    db["dq_results"].insert_one({"stage": "silver_read", "seasons": [2023, 2024], "cross_file_duplicates_dropped": 3})
    counts = load_ops()
    assert counts["ops.schema_registry"] == 1                       # the zip record is not a data file
    eng = storage.gold_engine()
    seasons = pd.read_sql("select seasons from ops_dq_results", eng)["seasons"].iloc[0]
    assert json.loads(seasons) == [2023, 2024]


# fix 3 — a missing station code does not turn '6100' into '6100.0'
def test_station_codes_survive_a_missing_value():
    from src.schema_registry import to_silver
    raw = pd.DataFrame({"start_date": ["2021-06-01 08:00:00", "2021-06-01 09:00:00"], "emplacement_pk_start": ["1001", "1002"],
                        "end_date": ["2021-06-01 08:10:00", None], "emplacement_pk_end": ["1002", None],
                        "duration_sec": ["600", None], "is_member": ["1", "0"]})
    st = pd.DataFrame({"code": ["1001", "1002"], "name": ["a", "b"], "latitude": [45.5, 45.51], "longitude": [-73.6, -73.58]})
    s = to_silver(raw.astype(float, errors="ignore"), "era_b", "t.csv", st)  # also when pandas guessed floats
    assert s["end_station_key"].tolist() == ["code:1002", None]
    assert s["end_lat"].iloc[0] == 45.51 and np.isnan(s["end_lat"].iloc[1])


# fix 4 — Neon's 'postgresql://' URL uses the installed psycopg 3 driver
def test_postgres_url_uses_psycopg3():
    assert storage.pg_url("postgresql://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert storage.pg_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")


# fix 5 — a failed pandera check is a QualityGateError (exit 1, "PIPELINE STOPPED"), not a generic crash
def test_gate_raises_quality_gate_error(tmp_stores):
    from src.silver import _gate, RideSchema, QualityGateError
    ts = pd.Series(pd.date_range("2023-06-01 08:00", periods=2, freq="h", tz=config.TZ))
    df = pd.DataFrame({"ride_id": ["a", "b"], "season": 2023, "month": 6, "start_ts": ts, "end_ts": ts + pd.Timedelta(minutes=10),
                       "duration_sec": [600.0, 600.0], "start_station_key": "name:a", "end_station_key": "name:b",
                       "start_lat": 45.5, "start_lon": -73.6, "end_lat": 45.5, "end_lon": -73.6,
                       "is_member": [1.0, 2.0], "source_file": "t", "schema_era": "era_a"})   # is_member = 2 is impossible
    with pytest.raises(QualityGateError, match="is_member"):
        _gate(RideSchema, df, "t.csv")


# fix 6 — the fall-back hour keeps both readings; a re-fetch overlap is still removed
def test_dst_fallback_keeps_both_hours():
    from src.silver import _localise_hours
    t = ["2024-11-03T00:00", "2024-11-03T01:00", "2024-11-03T01:00", "2024-11-03T02:00", "2024-11-03T00:00"]  # last = re-fetch
    out = _localise_hours(pd.DataFrame({"time": t, "temp_c": [5, 4, 3.5, 3, 5]}))
    out = out.drop_duplicates("ts")
    assert len(out) == 4 and out["ts"].is_unique
    assert out["temp_c"].tolist() == [5, 4, 3.5, 3]
    assert [x.utcoffset().total_seconds() / 3600 for x in out["ts"]] == [-4, -4, -5, -5]


# fix 7 — a file once marked UNKNOWN is re-checked after a new era is registered
def test_unknown_file_is_rechecked(tmp_stores, monkeypatch):
    from src import bronze, schema_registry
    f = tmp_stores / "new_format_2026.csv"; f.write_text("ride,began,ended\n1,a,b\n")
    monkeypatch.setattr(bronze.config, "ROOT", tmp_stores)
    with pytest.raises(schema_registry.SchemaDriftError):
        bronze.register_file(f)
    monkeypatch.setitem(schema_registry.ERAS, "era_d", {"ride", "began", "ended"})   # a human registers the new era
    assert bronze.register_file(f)["schema_era"] == "era_d"


# fix 8 — the run log reaches Postgres (the deploy guide's idempotency check counts runs there)
def test_pipeline_runs_land_in_ops(tmp_stores):
    from src.gold import load_ops
    from src.bronze import log_run
    log_run("pipeline", "ok", seconds=1.0); log_run("pipeline", "ok", seconds=1.2)
    load_ops(); load_ops()                                         # loading twice must not duplicate
    runs = pd.read_sql("select * from ops_pipeline_runs", storage.gold_engine())
    assert len(runs) == 2 and set(runs["status"]) == {"ok"}


# fix 9 — the season comes from the file name, not from the upload folder in the URL
def test_download_bixi_reads_the_season_from_the_file_name():
    from src.download_bixi import season_of
    base = "https://cdn.bixi.com/wp-content/uploads/"
    assert season_of(base + "2024/01/DonneesOuvertes2023_12.zip") == 2023
    assert season_of(base + "2025/01/DonneesOuvertes2024_010203040506070809101112.zip") == 2024
    assert season_of(base + "2023/08/DonneesOuverte2022.zip") == 2022
    assert season_of(base + "2023/06/Historique-BIXI-2021.zip") == 2021


def test_fix10_season_from_folder(tmp_path, monkeypatch):
    """[fix 10] A real season file without the year in its name is found through its season folder."""
    from src import config, run_pipeline
    d = tmp_path / "bixi" / "2023"; d.mkdir(parents=True)
    (d / "DonneesOuvertes (1).csv").write_text("x\n")
    (tmp_path / "bixi" / "OD_2019_part1.csv").write_text("x\n")
    monkeypatch.setattr(config, "BRONZE", tmp_path)
    assert [f.name for f in run_pipeline.rides_files(2023)] == ["DonneesOuvertes (1).csv"]
    assert [f.name for f in run_pipeline.rides_files(2019)] == ["OD_2019_part1.csv"]


def test_fix11_missing_start_station_dropped_and_counted():
    """[fix 11] A few rides with no start station are dropped and counted, not a reason to stop the season."""
    import pandas as pd
    from src.schema_registry import to_silver
    from src.silver import _clean, _gate, RideSchema
    raw = pd.DataFrame({
        "STARTSTATIONNAME": ["Metro Mont-Royal", "", "Metro Mont-Royal"],
        "STARTSTATIONARRONDISSEMENT": ["x"] * 3,
        "STARTSTATIONLATITUDE": ["45.52"] * 3, "STARTSTATIONLONGITUDE": ["-73.58"] * 3,
        "ENDSTATIONNAME": ["Berri"] * 3, "ENDSTATIONARRONDISSEMENT": ["x"] * 3,
        "ENDSTATIONLATITUDE": ["45.51"] * 3, "ENDSTATIONLONGITUDE": ["-73.56"] * 3,
        "STARTTIMEMS": ["1688220000000", "1688220100000", "1688220200000"],
        "ENDTIMEMS": ["1688220600000", "1688220700000", "1688220800000"],
    })
    s, log = _clean(to_silver(raw, "era_c", "t.csv"))
    assert log["missing_start_station_dropped"] == 1 and len(s) == 2
    _gate(RideSchema, s, "t.csv")   # passes now
