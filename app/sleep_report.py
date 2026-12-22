"""Monthly sleep summary from Garmin, sent to Telegram only (the Actions log is public).

Env SLEEP_MONTHS: how many months back (default 12). Per month: bedtime and wake time (local),
their spread (consistency), duration, deep / REM / awake minutes, awakenings, sleep stress,
average sleeping HR and Garmin's sleep score.
"""
from __future__ import annotations

import html
import os
import statistics as st
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from app.garmin import _windows, garmin_get
from app.main import send_telegram


def local_clock(ms: int | None) -> float | None:
    """Garmin's *Local timestamps are local wall time encoded as epoch ms; return minutes after 18:00."""
    if not ms:
        return None
    t = datetime.fromtimestamp(ms / 1000, timezone.utc)
    minutes = t.hour * 60 + t.minute
    return (minutes - 18 * 60) % (24 * 60)


def clock(m: float | None) -> str:
    if m is None:
        return "  -  "
    total = int(round(m + 18 * 60)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def main() -> None:
    months = int(os.getenv("SLEEP_MONTHS") or 12)
    end = date.today()
    start = (end.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    nights: dict[str, dict] = {}
    for a, b in _windows(start, end):
        for item in garmin_get(
            "/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": a.isoformat(), "endDate": b.isoformat()}
        ) or []:
            if isinstance(item, dict) and item.get("sleepTimeSeconds"):
                nights[str(item.get("calendarDate"))[:10]] = item

    by_month: dict[str, list[dict]] = defaultdict(list)
    for day, n in nights.items():
        by_month[day[:7]].append(n)

    def avg(values):
        values = [v for v in values if v is not None]
        return st.mean(values) if values else None

    def sd(values):
        values = [v for v in values if v is not None]
        return st.pstdev(values) if len(values) > 2 else None

    rows = ["month  n  bed   ±min wake  sleep deep REM awake wk str  HR  score"]
    for m in sorted(by_month):
        ns = by_month[m]
        beds = [local_clock(n.get("sleepStartTimestampLocal")) for n in ns]
        wakes = [local_clock(n.get("sleepEndTimestampLocal")) for n in ns]
        mins = lambda key: avg([(n.get(key) or 0) / 60 for n in ns])
        score = avg([((n.get("sleepScores") or {}).get("overall") or {}).get("value") for n in ns])
        f = lambda v, w=4, d=0: f"{v:{w}.{d}f}" if v is not None else " " * (w - 1) + "-"
        rows.append(
            f"{m[2:]} {len(ns):>2} {clock(avg(beds))} {f(sd(beds), 4)} {clock(avg(wakes))} "
            f"{f(avg([n['sleepTimeSeconds'] / 3600 for n in ns]), 5, 1)} {f(mins('deepSleepSeconds'))} "
            f"{f(mins('remSleepSeconds'), 3)} {f(mins('awakeSleepSeconds'), 5)} {f(avg([n.get('awakeCount') for n in ns]), 2)} "
            f"{f(avg([n.get('avgSleepStress') for n in ns]), 3)} {f(avg([n.get('avgHeartRate') for n in ns]), 3)} "
            f"{f(score, 5)}"
        )
    legend = (
        "bed/wake: average local time; ±min: spread of bedtime (lower = more regular); sleep: hours; "
        "deep/REM/awake: minutes per night; wk: awakenings; str: Garmin sleep stress; HR: avg sleeping HR."
    )
    send_telegram(
        f"<b>Sleep by month (Garmin, {len(nights)} nights)</b>\n<pre>{html.escape(chr(10).join(rows))}</pre>\n"
        + html.escape(legend)
    )
    print(f"sent {len(by_month)} months, {len(nights)} nights to Telegram")  # counts only


if __name__ == "__main__":
    main()
