"""Print the gold row counts and the run-log totals as a small markdown table (idempotency evidence).
Uses the same stores as the pipeline (.env). Never prints a connection string.   [AI-generated with Claude]

    python tools/gold_counts.py "after run 1"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd  # noqa: E402
from src.storage import gold_engine, qualify  # noqa: E402

label = sys.argv[1] if len(sys.argv) > 1 else "counts"
eng = gold_engine()
rows = []
for t in ["gold.daily_rides", "gold.hourly_profile", "gold.station_day", "gold.weather_daily", "gold.weather_hourly"]:
    rows.append((t, int(pd.read_sql(f"select count(*) as n from {qualify(t)}", eng)["n"].iloc[0])))
runs = pd.read_sql(f"select status, count(*) as n from {qualify('ops.pipeline_runs')} where step = 'pipeline' group by status", eng)
for _, r in runs.iterrows():
    rows.append((f"ops.pipeline_runs (pipeline {r['status']})", int(r["n"])))
print(f"\n**{label}**\n\n| table | rows |\n|---|---|")
for t, n in rows:
    print(f"| {t} | {n:,} |")
