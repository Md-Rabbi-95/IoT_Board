from pathlib import Path
import csv
from datetime import datetime, timezone as dt_timezone

from django.conf import settings

MAX_BYTES = int(getattr(settings, "MAX_CSV_BYTES", 2 * 1024 * 1024))
FIELDS = ["ts", "power_w", "voltage_v", "current_ma", "is_on"]

class CsvLogger:
    def __init__(self, device_id: int):
        self.dir = Path(settings.DATA_DIR) / f"dev{device_id}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _next_path(self) -> Path:
        files = sorted(self.dir.glob("*.csv"))
        if not files:
            return self.dir / "0001.csv"
        last = files[-1]
        if last.stat().st_size >= MAX_BYTES:
            next_index = str(int(last.stem) + 1).zfill(4)
            return self.dir / f"{next_index}.csv"
        return last

    def write(self, ts, power_w, voltage_v, current_ma, is_on):
        # ensure timestamp is an ISO UTC string
        if not isinstance(ts, str):
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=dt_timezone.utc)
            ts = ts.astimezone(dt_timezone.utc).isoformat()

        path = self._next_path()
        new_file = not path.exists() or path.stat().st_size == 0

        with path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            if new_file:
                w.writeheader()
            w.writerow({
                "ts": ts,
                "power_w": float(power_w or 0),
                "voltage_v": float(voltage_v or 0),
                "current_ma": float(current_ma or 0),
                "is_on": bool(is_on),
            })
