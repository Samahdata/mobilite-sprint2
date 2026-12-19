"""Two files for the checkpoint demos. [AI-generated with Claude]
  data/demo/new_format_2026.csv  -> a header no era knows       -> SchemaDriftError, exit 1
  data/demo/bad_member_2019.csv  -> is_member = 2 (impossible)  -> quality gate fails, exit 1
"""
from pathlib import Path
d = Path(__file__).resolve().parents[1] / "data" / "demo"; d.mkdir(parents=True, exist_ok=True)
(d / "new_format_2026.csv").write_text("trip_id,started_at,ended_at,start_dock,end_dock,bike_type\n1,2026-06-01T08:00:00Z,2026-06-01T08:12:00Z,A,B,ebike\n")
(d / "bad_member_2019.csv").write_text("start_date,start_station_code,end_date,end_station_code,duration_sec,is_member\n"
                                       "2019-06-01 08:00:00,6001,2019-06-01 08:10:00,6002,600,1\n"
                                       "2019-06-01 09:00:00,6002,2019-06-01 09:10:00,6001,600,2\n")
print("demo files written to", d)
