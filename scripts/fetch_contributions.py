"""Scrape public GitHub contribution calendar into data/contributions.json."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "gulmohargautam2005-bit")
ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "contributions.json"


def fetch_contributions(username: str = USERNAME) -> dict:
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; GitHubProfileCards/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", "ignore")

    # Map element id -> exact tooltip count
    tooltip_counts: dict[str, int] = {}
    for elem_id, text in re.findall(
        r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]+)</tool-tip>', html
    ):
        m = re.match(r"(\d+)\s+contribution", text.strip())
        tooltip_counts[elem_id] = int(m.group(1)) if m else 0

    # Parse every calendar cell: date, level, id
    days = []
    td_pattern = re.compile(
        r'<td\b[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="([^"]+)"[^>]*data-level="(\d)"[^>]*>'
        r'|<td\b[^>]*id="([^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"[^>]*>',
        re.S,
    )
    # Use attribute extraction per <td ... class="ContributionCalendar-day">
    for tag in re.findall(r'<td\b[^>]*ContributionCalendar-day[^>]*>', html):
        d_m = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        id_m = re.search(r'id="([^"]+)"', tag)
        lv_m = re.search(r'data-level="(\d)"', tag)
        if not d_m:
            continue
        date_str = d_m.group(1)
        elem_id = id_m.group(1) if id_m else ""
        level = int(lv_m.group(1)) if lv_m else 0
        count = tooltip_counts.get(elem_id, 0)
        days.append({"date": date_str, "count": count, "level": level})

    days.sort(key=lambda x: x["date"])
    if not days:
        raise RuntimeError(f"Failed to parse any contribution days from {url}")

    total = sum(d["count"] for d in days)
    active_days = sum(1 for d in days if d["count"] > 0)
    busiest = max(days, key=lambda d: (d["count"], d["date"]))

    # Longest streak across the scraped 1-year calendar
    longest_streak = 0
    running = 0
    for d in days:
        if d["count"] > 0:
            running += 1
            if running > longest_streak:
                longest_streak = running
        else:
            running = 0

    # Current streak ending at today (or yesterday if today has 0 so far)
    current_streak = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx]["count"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["count"] > 0:
        current_streak += 1
        idx -= 1

    # Monthly aggregates (ordered chronologically)
    monthly_map: dict[str, int] = defaultdict(int)
    for d in days:
        monthly_map[d["date"][:7]] += d["count"]

    monthly = []
    for ym in sorted(monthly_map.keys()):
        dt = datetime.strptime(ym, "%Y-%m")
        monthly.append(
            {
                "month": ym,
                "label": dt.strftime("%b"),
                "count": monthly_map[ym],
            }
        )

    return {
        "username": username,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_contributions": total,
        "active_days": active_days,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "busiest_day": {"date": busiest["date"], "count": busiest["count"]},
        "monthly": monthly,
        "days": days,
    }


def main() -> None:
    data = fetch_contributions()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(
        f"Saved {OUT_PATH}: total={data['total_contributions']}, "
        f"active={data['active_days']}, streak={data['current_streak']}d, "
        f"longest={data['longest_streak']}d, busiest={data['busiest_day']}"
    )


if __name__ == "__main__":
    main()
