"""Copy original Garmin recordings into intervals.icu by date, for sessions that never synced.

Input (env TRANSFER_DATES): space-separated dates, e.g. "2026-12-09 2026-12-14". For each Garmin
activity starting on those dates that intervals.icu doesn't already have (no real activity within
10 minutes), the original file is downloaded from Garmin and uploaded to intervals.icu.
Only ids, start times and HTTP statuses are printed: the repository's Actions log is public.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from datetime import date, timedelta

import requests

from app.garmin import fetch_garmin_activities, garmin_token, GARMIN_BASE
from app.main import INTERVALS_BASE, intervals_get, is_placeholder, merge_garmin_activities, require_env


def main() -> None:
    days = sorted(date.fromisoformat(d) for d in os.environ["TRANSFER_DATES"].split())
    start, end = days[0], days[-1]
    garmin = [g for g in fetch_garmin_activities(start, end) if date.fromisoformat(g["start_date_local"][:10]) in days]
    existing = intervals_get("activities", {"oldest": start.isoformat(), "newest": (end + timedelta(days=1)).isoformat()})
    blocking = [a for a in existing if is_placeholder(a) and date.fromisoformat(a["start_date_local"][:10]) in days]
    if blocking:
        print(f"Strava placeholders still on these days, delete them first: {[a['start_date_local'][:16] for a in blocking]}")
    missing = [g for g in merge_garmin_activities(existing, garmin) if g.get("only_in_garmin")]
    auth = ("API_KEY", require_env("INTERVALS_API_KEY"))
    athlete = require_env("INTERVALS_ATHLETE_ID")
    for g in missing:
        garmin_id = g["id"].split(":", 1)[1]
        file = requests.get(
            f"{GARMIN_BASE}/download-service/files/activity/{garmin_id}",
            headers={"Authorization": f"Bearer {garmin_token()}"},
            timeout=60,
        )
        if file.status_code != 200:
            print(f"{g['start_date_local'][:16]} garmin {garmin_id}: download HTTP {file.status_code}")
            continue
        name, content = f"garmin_{garmin_id}.zip", file.content
        if content[:2] == b"PK":  # Garmin wraps the original in a ZIP; send the FIT itself
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                fit = next((n for n in archive.namelist() if n.lower().endswith(".fit")), None)
                if fit:
                    name, content = os.path.basename(fit), archive.read(fit)
        upload = requests.post(
            f"{INTERVALS_BASE}/athlete/{athlete}/activities",
            auth=auth,
            files={"file": (name, content, "application/octet-stream")},
            timeout=120,
        )
        print(f"{g['start_date_local'][:16]} garmin {garmin_id}: sent {name} ({len(content)} bytes), upload HTTP {upload.status_code} {upload.text[:120]}")
    if not missing:
        print("nothing to transfer: intervals.icu already has every Garmin session on these dates")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"transfer failed: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        raise
