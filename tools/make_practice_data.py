"""
make_practice_data.py — PRACTICE data while the instructor's sprint2_sample_data is missing.
[AI-generated with Claude — marked as required by the brief.]

Writes, with a fixed seed (same bytes every run):
  data/bronze/bixi/      OD_2019_part1.csv, OD_2019_part2.csv, Stations_2019.csv   (era_a)
                         2021_donnees_ouvertes.csv, 2021_stations.csv             (era_b)
                         DonneesOuvertes2023.csv, DonneesOuvertes2024.csv         (era_c)
  data/bronze/weather/   open-meteo_YYYY-MM.json for Apr–Nov of 2019, 2021, 2023, 2024
  data/practice_ground_truth.json   the planted defects and their exact counts

The formats copy the real BIXI headers of each era. The defects are the 14 listed on page 2
of the brief. This is NOT the instructor's sample: counts will differ from his ground truth.

    python tools/make_practice_data.py
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BIXI = ROOT / "data" / "bronze" / "bixi"
WEATHER = ROOT / "data" / "bronze" / "weather"
TZ = "America/Toronto"
rng = np.random.default_rng(977)
GT: dict = {"note": "Practice data made with tools/make_practice_data.py, not the instructor's sample.", "planted": {}}

# ------------------------------------------------------------------ stations
STREETS = ["Saint-Denis", "Mont-Royal", "Rachel", "Sherbrooke", "Saint-Laurent", "Laurier", "Papineau", "de Maisonneuve",
           "Sainte-Catherine", "Berri", "Duluth", "Marie-Anne", "Fullum", "Parthenais", "de Lorimier", "Saint-Urbain",
           "Clark", "Saint-Hubert", "Beaubien", "Bélanger", "Jean-Talon", "Saint-Zotique", "Masson", "Ontario",
           "Notre-Dame", "de la Commune", "Wellington", "Atwater", "Guy", "Peel", "University", "Côte-Sainte-Catherine",
           "Van Horne", "Bernard", "Fairmount", "Saint-Viateur", "Gilford", "Boyer", "Chambord", "Garnier"]
METROS = ["Mont-Royal", "Laurier", "Sherbrooke", "Berri-UQAM", "Papineau", "Jean-Talon", "Rosemont", "Beaubien", "Atwater", "Peel"]
ARRONDS = ["Le Plateau-Mont-Royal", "Ville-Marie", "Rosemont - La Petite-Patrie", "Outremont", "Le Sud-Ouest", "Mercier - Hochelaga-Maisonneuve"]


def make_stations(n: int = 220) -> pd.DataFrame:
    names = set()
    for m in METROS:
        names.add(f"Métro {m} ({rng.choice(STREETS)} / {rng.choice(STREETS)})")
    while len(names) < n:
        a, b = rng.choice(STREETS, 2, replace=False)
        names.add(f"{a} / {b}")
    names = sorted(names)
    lat = rng.uniform(45.46, 45.56, n).round(6); lon = rng.uniform(-73.66, -73.54, n).round(6)
    pop = rng.pareto(1.6, n) + 1; pop = pop / pop.sum()          # a few busy stations, many quiet ones
    return pd.DataFrame({"name": names, "latitude": lat, "longitude": lon, "arrond": rng.choice(ARRONDS, n), "pop": pop})


STATIONS = make_stations()
CODES_A = np.arange(6001, 6001 + len(STATIONS))                # 2014–2020 codes
PKS_B = rng.permutation(np.arange(1, len(STATIONS) + 1)) + 1000  # 2021 'emplacement_pk', different numbering


# ------------------------------------------------------------------ weather (hourly, local time) → also drives ride volume
MONTH_TEMP = {4: 6, 5: 13, 6: 19, 7: 21.5, 8: 20.5, 9: 15.5, 10: 9, 11: 2.5}


def weather_month(year: int, month: int) -> pd.DataFrame:
    start = pd.Timestamp(year=year, month=month, day=1, tz=TZ)
    hours = pd.date_range(start, start + pd.offsets.MonthBegin(1), freq="h", tz=TZ, inclusive="left")
    n = len(hours); h = hours.hour.values
    day_noise = np.repeat(rng.normal(0, 3, n // 20 + 2), 24)[:n]
    temp = MONTH_TEMP[month] + 5 * np.sin((h - 9) / 24 * 2 * np.pi) + day_noise + rng.normal(0, 0.8, n)
    wet_day = np.repeat(rng.random(n // 24 + 2) < 0.3, 24)[:n]
    precip = np.where(wet_day & (rng.random(n) < 0.35), rng.gamma(1.2, 1.1, n), 0.0)
    snow = np.where(temp < 0, precip * 0.7, 0.0)
    return pd.DataFrame({"ts": hours, "temperature_2m": temp.round(1), "precipitation": precip.round(1),
                         "rain": np.where(temp >= 0, precip, 0).round(1), "snowfall": snow.round(2),
                         "wind_speed_10m": np.abs(rng.normal(14, 6, n)).round(1),
                         "relative_humidity_2m": np.clip(rng.normal(70, 12, n), 20, 100).round(0)})


def write_weather(year: int, month: int, df: pd.DataFrame, time_strings: list[str] | None = None) -> None:
    times = time_strings or df["ts"].dt.strftime("%Y-%m-%dT%H:%M").tolist()
    payload = {"latitude": 45.51, "longitude": -73.59, "generationtime_ms": 0.9, "utc_offset_seconds": -14400,
               "timezone": TZ, "timezone_abbreviation": "EDT", "elevation": 52.0,
               "hourly_units": {"time": "iso8601", "temperature_2m": "°C", "precipitation": "mm", "rain": "mm",
                                "snowfall": "cm", "wind_speed_10m": "km/h", "relative_humidity_2m": "%"},
               "hourly": {"time": times, **{c: df[c].tolist() for c in df.columns if c != "ts"}}}
    (WEATHER / f"open-meteo_{year}-{month:02d}.json").write_text(json.dumps(payload), encoding="utf-8")


def make_weather(year: int) -> pd.DataFrame:
    """Writes Apr–Nov JSON for one year, with the three weather traps; returns clean hourly weather for ride volumes."""
    clean = []
    for m in range(4, 12):
        df = weather_month(year, m); clean.append(df)
        out = df.copy()
        times = None
        if year == 2023 and m == 7:                          # trap: six hours missing from the response
            drop = out.index[(out["ts"].dt.day == 12) & out["ts"].dt.hour.between(9, 14)]
            out = out.drop(drop)
            GT["planted"]["weather_missing_hours"] = {"file": "open-meteo_2023-07.json", "hours": len(drop), "where": "2023-07-12 09:00–14:00"}
        if year == 2024 and m == 8:                          # trap: a re-fetch appended the same 24 hours again
            again = out[out["ts"].dt.day == 10]
            out = pd.concat([out, again])
            GT["planted"]["weather_refetch_overlap"] = {"file": "open-meteo_2024-08.json", "duplicate_hours": len(again), "where": "2024-08-10 appears twice"}
        if m == 11:                                          # trap: DST fall-back, local 01:00 appears twice
            times = out["ts"].dt.strftime("%Y-%m-%dT%H:%M").tolist()
            dup = out["ts"].dt.strftime("%Y-%m-%dT%H:%M"); night = dup[dup.duplicated()].iloc[0]
            GT["planted"].setdefault("weather_dst_fallback", []).append(f"open-meteo_{year}-11.json: '{night}' appears twice (fall-back)")
        write_weather(year, m, out, times)
    return pd.concat(clean, ignore_index=True)


# ------------------------------------------------------------------ rides
def ride_times(year: int, weather: pd.DataFrame, total: int, peak_shift: int = 0, outage: tuple | None = None) -> pd.DatetimeIndex:
    days = pd.date_range(f"{year}-04-15", f"{year}-11-15", freq="D")
    w = weather.assign(d=weather["ts"].dt.tz_localize(None).dt.normalize()).groupby("d").agg(t=("temperature_2m", "mean"), p=("precipitation", "sum"))
    t = w.reindex(days)["t"].fillna(10).values; p = w.reindex(days)["p"].fillna(0).values
    weight = np.clip(t + 6, 1, None) * np.where(p > 5, 0.55, 1.0) * np.where(days.weekday >= 5, 0.85, 1.0)
    if outage:
        weight[(days >= outage[0]) & (days <= outage[1])] = 0
    per_day = rng.multinomial(total, weight / weight.sum())
    # hour-of-day profile: commute peaks 8 h and 17 h, midday plateau
    hrs = np.arange(24)
    prof = 0.3 + 2.2 * np.exp(-0.5 * ((hrs - 8) / 1.2) ** 2) + 3.0 * np.exp(-0.5 * ((hrs - (17 + peak_shift)) / 1.8) ** 2) + 1.2 * np.exp(-0.5 * ((hrs - 13) / 3) ** 2)
    prof[:5] = [0.35, 0.2, 0.12, 0.08, 0.1]; prof = prof / prof.sum()
    stamps = []
    for d, k in zip(days, per_day):
        if k == 0:
            continue
        h = rng.choice(24, k, p=prof); s = rng.integers(0, 3600, k)
        stamps.append(d + pd.to_timedelta(h * 3600 + s, unit="s"))
    naive = pd.DatetimeIndex(np.sort(np.concatenate([x.values for x in stamps])))
    return naive                                                 # local wall-clock time, naive


def pick_stations(n: int) -> tuple[np.ndarray, np.ndarray]:
    a = rng.choice(len(STATIONS), n, p=STATIONS["pop"].values); b = rng.choice(len(STATIONS), n, p=STATIONS["pop"].values)
    same = a == b; b[same] = (b[same] + 1) % len(STATIONS)
    return a, b


def durations(n: int, median_min: float) -> np.ndarray:
    d = np.exp(np.log(median_min * 60) + 0.55 * rng.standard_normal(n))
    return np.clip(d, 61, 7_150).round().astype(int)


def fmt_local(ts) -> pd.Series:
    return pd.Series(ts).dt.strftime("%Y-%m-%d %H:%M:%S").values


def era_a_2019(weather: pd.DataFrame) -> None:
    start = ride_times(2019, weather, 46_000); n = len(start)
    s, e = pick_stations(n); dur = durations(n, 13.0)
    long = rng.choice(n, 140, replace=False); dur[long] = rng.integers(7_300, 20_000, 140)      # trap: > 2 h
    df = pd.DataFrame({"start_date": fmt_local(start), "start_station_code": CODES_A[s],
                       "end_date": fmt_local(start + pd.to_timedelta(dur, unit="s")), "end_station_code": CODES_A[e],
                       "duration_sec": dur, "is_member": (rng.random(n) < 0.83).astype(int)})
    cut = pd.Timestamp("2019-07-31 23:59:59")
    first = df[pd.to_datetime(df["start_date"]) <= cut]; second = df[pd.to_datetime(df["start_date"]) > cut]
    overlap = first.tail(500)                                                                   # trap: overlapping extracts
    first.to_csv(BIXI / "OD_2019_part1.csv", index=False)
    pd.concat([overlap, second]).to_csv(BIXI / "OD_2019_part2.csv", index=False)
    st = pd.DataFrame({"Code": CODES_A, "name": STATIONS["name"], "latitude": STATIONS["latitude"], "longitude": STATIONS["longitude"]})
    st.to_csv(BIXI / "Stations_2019.csv", index=False)                                           # trap: 'Code' capitalised
    GT["planted"]["era_a_cross_file_duplicates"] = 500
    GT["planted"]["era_a_duration_over_2h"] = 140
    GT["planted"]["stations_2019_capitalised_Code_header"] = True


def era_b_2021(weather: pd.DataFrame) -> None:
    start = ride_times(2021, weather, 52_000); n = len(start)
    s, e = pick_stations(n); dur = durations(n, 13.5)
    end = start + pd.to_timedelta(dur, unit="s")
    neg = rng.choice(n, 300, replace=False)                                                     # trap: end before start
    end = end.values.copy(); end[neg] = (start[neg] - pd.to_timedelta(rng.integers(120, 3_000, 300), unit="s")).values
    dur = dur.copy(); dur[neg] = ((end[neg] - start[neg].values) / np.timedelta64(1, "s")).astype(int)
    end_pk = PKS_B[e].astype(object)
    undock = rng.choice(np.setdiff1d(np.arange(n), neg), int(0.01 * n), replace=False)          # trap: never docked
    end_pk[undock] = None
    end_s = fmt_local(pd.DatetimeIndex(end)).astype(object); end_s[undock] = None
    dur_o = dur.astype(object); dur_o[undock] = None
    pd.DataFrame({"start_date": fmt_local(start), "emplacement_pk_start": PKS_B[s], "end_date": end_s,
                  "emplacement_pk_end": end_pk, "duration_sec": dur_o,
                  "is_member": (rng.random(n) < 0.80).astype(int)}).to_csv(BIXI / "2021_donnees_ouvertes.csv", index=False)
    st = pd.DataFrame({"pk": PKS_B, "name": STATIONS["name"], "latitude": STATIONS["latitude"], "longitude": STATIONS["longitude"]})
    swapped = int(STATIONS["pop"].values.argsort()[-15])                                      # trap: one station lat/lon swapped
    lat0, lon0 = float(st.at[swapped, "latitude"]), float(st.at[swapped, "longitude"])
    st.at[swapped, "latitude"], st.at[swapped, "longitude"] = lon0, lat0
    st.to_csv(BIXI / "2021_stations.csv", index=False)
    GT["planted"]["era_b_end_before_start"] = 300
    GT["planted"]["era_b_never_docked"] = len(undock)
    GT["planted"]["stations_2021_latlon_swapped"] = {"pk": int(PKS_B[swapped]), "name": STATIONS["name"][swapped],
                                                     "rides_starting_there": int((s == swapped).sum()),
                                                     "rides_ending_there": int(((e == swapped) & ~np.isin(np.arange(n), undock)).sum())}


def variant(name: str) -> str:
    r = rng.random()
    if r < 0.33:
        return name.upper()
    if r < 0.66:
        return name.replace("é", "e").replace("É", "E").replace("ô", "o").replace("è", "e")
    return name.lower()


def era_c(year: int, weather: pd.DataFrame, total: int, median_min: float, peak_shift: int, outage=None,
          zero_coords: int = 0, undock_share: float = 0.0, reexport_share: float = 0.0, variants: int = 0) -> None:
    start_local = ride_times(year, weather, total, peak_shift, outage); n = len(start_local)
    start_utc = start_local.tz_localize(TZ, ambiguous=True, nonexistent="shift_forward").tz_convert("UTC")
    s, e = pick_stations(n); dur = durations(n, median_min)
    end_utc = start_utc + pd.to_timedelta(dur, unit="s")
    ms = lambda t: ((t - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(milliseconds=1)).astype("int64")
    df = pd.DataFrame({
        "STARTSTATIONNAME": STATIONS["name"].values[s], "STARTSTATIONARRONDISSEMENT": STATIONS["arrond"].values[s],
        "STARTSTATIONLATITUDE": STATIONS["latitude"].values[s], "STARTSTATIONLONGITUDE": STATIONS["longitude"].values[s],
        "ENDSTATIONNAME": STATIONS["name"].values[e].astype(object), "ENDSTATIONARRONDISSEMENT": STATIONS["arrond"].values[e].astype(object),
        "ENDSTATIONLATITUDE": STATIONS["latitude"].values[e].astype(object), "ENDSTATIONLONGITUDE": STATIONS["longitude"].values[e].astype(object),
        "STARTTIMEMS": ms(start_utc), "ENDTIMEMS": ms(end_utc).astype(object)})
    info = {}
    if variants:                                                                                 # trap: accent / case variants
        idx = rng.choice(n, variants, replace=False)
        df.loc[idx, "STARTSTATIONNAME"] = [variant(x) for x in df.loc[idx, "STARTSTATIONNAME"]]
        info["station_name_variants"] = variants
    if zero_coords:                                                                              # trap: rides at (0, 0)
        idx = rng.choice(n, zero_coords, replace=False)
        df.loc[idx, ["ENDSTATIONLATITUDE", "ENDSTATIONLONGITUDE"]] = 0.0
        info["end_coords_at_0_0"] = zero_coords
    if undock_share:                                                                             # trap: never docked
        idx = rng.choice(n, int(undock_share * n), replace=False)
        df.loc[idx, ["ENDSTATIONNAME", "ENDSTATIONARRONDISSEMENT", "ENDSTATIONLATITUDE", "ENDSTATIONLONGITUDE", "ENDTIMEMS"]] = None
        info["never_docked"] = len(idx)
    if reexport_share:                                                                           # trap: re-export appended duplicate rows
        dup = df.sample(int(reexport_share * n), random_state=year)
        df = pd.concat([df, dup], ignore_index=True)
        info["reexport_duplicate_rows"] = len(dup)
    if outage:
        info["outage_days_without_rides"] = f"{outage[0].date()} to {outage[1].date()} (3 days)"
    info["rides_before_traps"] = n
    df.to_csv(BIXI / f"DonneesOuvertes{year}.csv", index=False)
    GT["planted"][f"era_c_{year}"] = info


def main() -> None:
    for d in (BIXI, WEATHER):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
    w = {y: make_weather(y) for y in (2019, 2021, 2023, 2024)}
    era_a_2019(w[2019])
    era_b_2021(w[2021])
    era_c(2023, w[2023], 56_000, 12.5, 0, outage=(pd.Timestamp("2023-06-19"), pd.Timestamp("2023-06-21")),
          zero_coords=180, undock_share=0.02, variants=2_500)
    era_c(2024, w[2024], 60_000, 12.5 * 0.76, 1, undock_share=0.02, reexport_share=0.06, variants=2_500)
    GT["planted"]["member_flag_disappears_2022"] = "era_c files have no is_member column"
    GT["expected_drift"] = {"2021->2023": "schema changed era_b -> era_c; is_member availability 1.0 -> 0.0 (broken)",
                            "2023->2024": "median duration about -24 %; evening peak 17 h -> 18 h; same schema"}
    (ROOT / "data" / "practice_ground_truth.json").write_text(json.dumps(GT, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    for p in sorted(BIXI.glob("*.csv")):
        print(f"{p.name:32s} {p.stat().st_size/1e6:6.2f} MB")
    print(f"weather files: {len(list(WEATHER.glob('*.json')))}")


if __name__ == "__main__":
    main()
