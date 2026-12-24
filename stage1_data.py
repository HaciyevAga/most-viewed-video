"""Stage 1: download daily views, one cached file per day, into views.csv.gz.

Usage: python3 stage1_data.py [config.toml]
"""
import csv
import gzip
import importlib
import os
import sys
from datetime import timedelta

import config


def replace_file(path, write, opener=open, mode="w", **kwargs):
    """Write through a temporary file, so an interrupted run leaves no half file."""
    tmp = path.with_name(path.name + ".tmp")
    with opener(tmp, mode, **kwargs) as file:
        write(file)
    os.replace(tmp, path)


def run(cfg, adapter=None):
    data = cfg["data"]
    adapter = adapter or importlib.import_module(f"sources.{data['source']}")
    earliest = adapter.first_day(cfg) if hasattr(adapter, "first_day") else None
    if earliest and data["download_start"] < earliest:
        lead = data["start"] - data["download_start"]
        raise SystemExit(f"{data['source']} has data from {earliest} on, and the trend needs "
                         f"{lead.days} days before the start: start on {earliest + lead} or later")
    cache, output = cfg["cache_dir"], cfg["output_dir"]
    cache.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    first, last = data["download_start"], data["download_end"]
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    todo = [day for day in days if not (cache / f"{day}.json").exists()]
    print(f"{first} to {last}: {len(days)} days, "
          f"{len(days) - len(todo)} cached, {len(todo)} to download", flush=True)

    # Missing days are not cached: a rerun asks again, in case they were late.
    missing = []
    for number, day in enumerate(todo, 1):
        raw = adapter.fetch_day(day, cfg)
        if raw is None:
            missing.append(day)
            print(f"{day}: missing", flush=True)
        else:
            adapter.parse_day(raw)  # raises before a broken response is cached
            replace_file(cache / f"{day}.json", lambda f: f.write(raw), mode="wb")
        if number % 5 == 0:
            print(f"{number}/{len(todo)} done, at {day}", flush=True)

    count = 0

    def write_views(file):
        nonlocal count
        writer = csv.writer(file)
        writer.writerow(["date", "item_id", "title", "views"])
        for day in days:
            if day in missing:
                continue
            for row in adapter.parse_day((cache / f"{day}.json").read_bytes()):
                writer.writerow([day, *row])
                count += 1

    text = {"encoding": "utf-8", "newline": ""}
    replace_file(output / "missing_days.csv", lambda f: csv.writer(f).writerows(
        [["date"], *([day] for day in missing)]), **text)
    replace_file(output / "views.csv.gz", write_views, gzip.open, "wt", **text)
    print(f"{count} rows from {len(days) - len(missing)} days, {len(missing)} missing "
          f"-> {output}", flush=True)


if __name__ == "__main__":
    run(config.load(*sys.argv[1:2]))
