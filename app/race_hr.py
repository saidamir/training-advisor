"""Send the athlete their all-day (background) heart rate over a race window, per leg, via Telegram.

Used when the watch didn't record a race leg as an activity. Nothing is printed: the repository's
Actions logs are public, so health data only goes to the athlete's own Telegram chat.

Input (env HR_WINDOW): "YYYY-MM-DD HH:MM:SS leg=MM:SS leg=MM:SS ..." in local time, e.g.
"2026-12-13 12:59:57 swim=8:34 t1=0:30 bike=17:33 t2=0:29 run=12:17".
"""
from __future__ import annotations

import html
import os
import sys
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.garmin import garmin_get
from app.main import load_profile, send_telegram


def parse_window(spec: str) -> tuple[datetime, list[tuple[str, datetime, datetime]]]:
    day, clock, *legs = spec.split()
    tz = ZoneInfo(load_profile().get("timezone", "UTC"))
    start = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=tz)
    out, t = [], start
    for leg in legs:
        name, dur = leg.split("=")
        m, s = dur.split(":")
        end = t + timedelta(minutes=int(m), seconds=int(s))
        out.append((name, t, end))
        t = end
    return start, out


def hr_samples(payload: Any) -> list[tuple[int, int]]:
    """Find the [timestamp_ms, bpm] pairs, wherever the response keeps them."""
    if isinstance(payload, dict):
        for value in payload.values():
            found = hr_samples(value)
            if found:
                return found
        return []
    if isinstance(payload, list) and payload and all(isinstance(p, list) and len(p) == 2 for p in payload[:5]):
        return [(int(ts), int(bpm)) for ts, bpm in payload if isinstance(ts, (int, float)) and isinstance(bpm, (int, float))]
    return []


def main() -> None:
    start, legs = parse_window(os.environ["HR_WINDOW"])
    samples = hr_samples(garmin_get("/wellness-service/wellness/dailyHeartRate", {"date": start.date().isoformat()}))
    if not samples:
        send_telegram("Garmin returned no all-day heart rate for " + start.date().isoformat() + ".")
        print("no samples")
        return
    tz = start.tzinfo
    points = [(datetime.fromtimestamp(ts / 1000, tz), bpm) for ts, bpm in samples]
    lines = [f"<b>All-day heart rate, {start:%d %b} (Garmin background readings)</b>"]
    rows = []
    for name, a, b in legs:
        vals = [bpm for t, bpm in points if a <= t < b]
        if vals:
            rows.append(f"{name:<5} {a:%H:%M:%S}-{b:%H:%M:%S}  n={len(vals):<2} avg {sum(vals)/len(vals):5.0f}  max {max(vals)}")
        else:
            rows.append(f"{name:<5} {a:%H:%M:%S}-{b:%H:%M:%S}  no readings")
    lines.append("<pre>" + html.escape("\n".join(rows)) + "</pre>")
    around = [(t, bpm) for t, bpm in points if start - timedelta(minutes=10) <= t < legs[-1][2] + timedelta(minutes=15)]
    lines.append("<pre>" + html.escape("\n".join(f"{t:%H:%M:%S} {bpm}" for t, bpm in around)) + "</pre>")
    send_telegram("\n".join(lines))
    print(f"sent {len(around)} readings to Telegram")  # counts only; values stay out of the public log


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"race_hr failed: {type(exc).__name__}", file=sys.stderr)
        raise
