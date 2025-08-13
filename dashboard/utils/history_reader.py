# dashboard/utils/history_reader.py
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
import csv

from django.conf import settings
from django.utils import timezone as tz


@dataclass
class HistoryReader:
    device_id: int

    @property
    def base(self) -> Path:
        return Path(settings.DATA_DIR) / f"dev{self.device_id}"

    def range(self, start: datetime, end: datetime, decimate_every: int = 1):
        """
        Return points within [start, end] inclusive.
        Accepts naive or aware datetimes; everything is normalized to UTC-aware.
        """
        # Normalize bounds to aware UTC
        if start.tzinfo is None:
            start = tz.make_aware(start, tz.get_current_timezone())
        if end.tzinfo is None:
            end = tz.make_aware(end, tz.get_current_timezone())
        start = start.astimezone(dt_timezone.utc)
        end = end.astimezone(dt_timezone.utc)

        results = []
        take = 0

        files = sorted(self.base.glob("*.csv"))
        for f in files:
            with f.open("r", encoding="utf-8") as fh:
                rd = csv.DictReader(fh)
                for r in rd:
                    ts_raw = r.get("ts")
                    if not ts_raw:
                        continue

                    # CSV 'ts' may already include an offset (e.g., +00:00)
                    ts = datetime.fromisoformat(ts_raw)
                    if ts.tzinfo is None:
                        # Treat naive CSV timestamps as UTC (adjust if your files are local-time)
                        ts = tz.make_aware(ts, dt_timezone.utc)
                    ts = ts.astimezone(dt_timezone.utc)

                    if ts < start or ts > end:
                        continue

                    take += 1
                    if take % max(1, decimate_every) != 0:
                        continue

                    results.append(
                        {
                            "ts": ts.isoformat(),
                            "power_w": float(r.get("power_w") or 0),
                            "voltage_v": float(r.get("voltage_v") or 0),
                            "current_ma": float(r.get("current_ma") or 0),
                            "is_on": (r.get("is_on") == "True"),
                        }
                    )

        return results
