"""Record real Telegram audience snapshots without sending any messages."""
import csv
import datetime as dt
import json
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FIELDS = [
    "date", "telegram_subscribers", "subscriber_change", "verified_published_posts",
    "publication_stats_updated_at", "post_id", "views", "reactions", "comments",
    "notes", "github_run_id",
]


def get_subscribers(token, channel):
    if not token or not channel:
        raise RuntimeError("Telegram settings are missing")
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/getChatMemberCount",
            json={"chat_id": channel}, timeout=30, allow_redirects=False,
        )
        data = response.json()
    except (requests.RequestException, ValueError):
        # Do not print request exceptions. They may contain the bot token.
        raise RuntimeError("Telegram audience request failed") from None
    if not response.ok or not isinstance(data, dict) or data.get("ok") is not True:
        raise RuntimeError(f"Telegram audience request rejected (HTTP {response.status_code})")
    count = data.get("result")
    if type(count) is not int or count < 0:
        raise RuntimeError("Telegram returned an invalid subscriber count")
    return count


def publication_metrics(path):
    if not path.exists():
        return "", ""
    stats = json.loads(path.read_text(encoding="utf-8"))
    return stats.get("materials", {}).get("published_posts"), stats.get("updated_at")


def append_snapshot(path, subscribers, published_posts, stats_date, run_id, now=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    has_header = path.exists() and path.stat().st_size > 0
    if has_header:
        with path.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDS:
                raise RuntimeError("Unexpected audience.csv header; existing data preserved")
            rows = list(reader)
    if run_id and any(row.get("github_run_id") == run_id for row in rows):
        return False
    previous = int(rows[-1]["telegram_subscribers"]) if rows else None
    timestamp = (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds")
    row = {
        "date": timestamp,
        "telegram_subscribers": subscribers,
        "subscriber_change": "" if previous is None else subscribers - previous,
        "verified_published_posts": published_posts,
        "publication_stats_updated_at": stats_date,
        "notes": "Telegram Bot API; change since previous snapshot; per-post metrics not collected",
        "github_run_id": run_id,
    }
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        if not has_header:
            writer.writeheader()
        writer.writerow(row)
    return True


def main():
    count = get_subscribers(os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHANNEL_ID"))
    published, stats_date = publication_metrics(DATA / "stats.json")
    saved = append_snapshot(DATA / "audience.csv", count, published, stats_date, os.getenv("GITHUB_RUN_ID", ""))
    print(f"Audience snapshot: {count} subscribers. {'Saved' if saved else 'Already recorded for this run'}.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
