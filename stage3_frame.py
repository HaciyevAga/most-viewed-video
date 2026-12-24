"""Stage 3: draw one static frame per date as a PNG.

Usage: python3 stage3_frame.py [--config config.toml] [DATE ...]
DATE is YYYY-MM-DD, "first", "quietest" or "busiest" (of the keyframes).
Without a date it draws those three. Needs `npm install` and
`npx playwright install chromium-headless-shell` once.
"""
import argparse
import csv
import gzip
import json
import subprocess
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import config

HERE = Path(__file__).parent


def read_rows(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file)


def read_top(path):
    """{day: [row, ...]} in rank order."""
    top = defaultdict(list)
    for row in read_rows(path):
        top[date.fromisoformat(row["date"])].append(row)
    return dict(top)


def keyframes(top, data):
    """The days that have data, every keyframe_days from the first keyframe on."""
    return [d for d in sorted(top) if d >= data["start"]
            and (d - data["start"]).days % data["keyframe_days"] == 0]


def pick_day(name, top, frames):
    total = lambda day: sum(int(row["views"]) for row in top[day])
    named = {"first": lambda: frames[0], "quietest": lambda: min(frames, key=total),
             "busiest": lambda: max(frames, key=total)}
    day = named[name]() if name in named else date.fromisoformat(name)
    if day not in top:
        raise SystemExit(f"No data for {day}; there is data from {min(top)} to {max(top)}")
    return day


def read_trends(path, top, days, trend_days):
    """{day: {item_id: [[date, views], ...]}} for the items shown on each day."""
    wanted = defaultdict(list)
    for day in days:
        for row in top[day]:
            wanted[row["item_id"]].append(day)
    trends = {day: defaultdict(list) for day in days}
    for row in read_rows(path):
        for day in wanted.get(row["item_id"], ()):
            at = date.fromisoformat(row["date"])
            if day - timedelta(days=trend_days) <= at <= day:
                trends[day][row["item_id"]].append([row["date"], int(row["views"])])
    return trends


def long_date(day, months):
    return f"{day.day} {months[day.month - 1]} {day.year}"


def fill(cfg, value, day=None):
    """Put the settings, and the date if there is one, into a text or a list of texts."""
    if isinstance(value, list):
        return [fill(cfg, v, day) for v in value]
    if day:
        value = value.replace("{date}", long_date(day, cfg["text"]["months"]))
    for key in ("window_days", "trend_days", "top_n"):
        value = value.replace(f"{{{key}}}", str(cfg["data"][key]))
    return value


def widest_titles(cfg):
    """The title size must suit every date, so that it never jumps between frames."""
    return [line for month in range(1, 13)
            for line in fill(cfg, cfg["text"]["title"], date(2020, month, 28))]


def read_photos(output):
    """{item_id: photo}, or nothing before stage 5 has run."""
    path = output / "photos.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def frame_data(cfg, day, rows, trend, photos={}):
    """Everything the page needs to draw one frame."""
    return {
        "date": str(day),
        "width": cfg["video"]["width"], "height": cfg["video"]["height"],
        "min_text": cfg["video"]["min_text"], "fonts": cfg["fonts"],
        "text": {key: fill(cfg, value, day) for key, value in cfg["text"].items()},
        "widest_titles": widest_titles(cfg),
        "topics": cfg["topics"]["colors"],
        "items": [{"id": row["item_id"], "title": row["title"], "topic": row["topic"],
                   "views": int(row["views"]), "trend": trend[row["item_id"]],
                   "photo": photos.get(row["item_id"])}
                  for row in rows],
    }


def render(jobs):
    """Draw jobs [{"data": ..., "png": path or None}]; None only checks the frame."""
    done = subprocess.run(["node", HERE / "render.mjs"], input=json.dumps(jobs),
                          text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit("Rendering failed, see above")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=HERE / "config.toml")
    parser.add_argument("dates", nargs="*", default=["first", "quietest", "busiest"])
    args = parser.parse_args()
    cfg = config.load(args.config)
    output = cfg["output_dir"]
    top = read_top(output / "rolling.csv.gz")
    frames = keyframes(top, cfg["data"])
    days = sorted({pick_day(name, top, frames) for name in args.dates})
    trends = read_trends(output / "trend.csv.gz", top, days, cfg["data"]["trend_days"])
    (output / "frames").mkdir(exist_ok=True)
    photos = read_photos(output)
    render([{"data": frame_data(cfg, day, top[day], trends[day], photos),
             "png": str(output / "frames" / f"{day}.png")} for day in days])


if __name__ == "__main__":
    main()
