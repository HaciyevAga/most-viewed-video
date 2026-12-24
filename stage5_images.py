"""Stage 5, first half: the images of the articles.

Usage: python3 stage5_images.py [--config config.toml] [--from RANK]
Finds, downloads and measures the images (only what is not there yet), writes photos.json,
credits.csv and missing_images.csv, and draws a contact sheet of the most visible items.
--from starts the sheet at a lower rank, to look at the items after the first ones.
"""
import argparse
import csv
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

import config
import focus
from stage1_data import replace_file
from stage2_clean import TEXT, cached, read_corrections, write_csv
from stage3_frame import HERE, keyframes, read_top


def visibility(top, frames):
    """{item_id: how many whole maps it fills, over all keyframes}, most visible first."""
    seen = Counter()
    for day in frames:
        total = sum(int(row["views"]) for row in top[day])
        for row in top[day]:
            seen[row["item_id"]] += int(row["views"]) / total
    return dict(seen.most_common())


def is_free(info, patterns):
    return any(re.search(p, info["licence"], re.I) for p in patterns)


def choose(names, info, patterns):
    """(name, "") of the first image with a free licence, or (None, why there is none)."""
    why = "the article has no image"
    for name in names:
        if info.get(name) and is_free(info[name], patterns):
            return name, ""
        if why.startswith("the article"):
            licence = info[name]["licence"] or "not free or no licence" if info.get(name) else "not found"
            why = f"{name}: {licence}"
    return None, why


def measure(paths):
    """Size, faces and focus of images: {path: {...}}. See focus.swift, and focus.py for
    systems without it."""
    if sys.platform != "darwin" or subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:
        return {path: focus.look(path) for path in paths}
    done = subprocess.run(["swift", HERE / "focus.swift"], input="\n".join(paths), text=True,
                          stdout=subprocess.PIPE, encoding="utf-8", check=True)
    return {row.pop("path"): row for row in map(json.loads, done.stdout.splitlines())}


def crop_box(seen, fix):
    """What must stay visible, as [x, y, width, height] in parts of the image, and if it is a face."""
    if fix.get("focus_x"):
        return [float(fix["focus_x"]), float(fix["focus_y"]), 0, 0], False
    # Tiny faces are passers-by, or no faces at all.
    faces = [f for f in seen["faces"] if f[2] * f[3] >= 0.003]
    if not faces:
        return seen["focus"], False
    # The largest face and those that are nearly as large: the people the picture is about.
    largest = max(w * h for _, _, w, h in faces)
    faces = [f for f in faces if f[2] * f[3] >= largest * 0.4]
    x, y = min(f[0] for f in faces), min(f[1] for f in faces)
    return [x, y, max(f[0] + f[2] for f in faces) - x, max(f[1] + f[3] for f in faces) - y], True


def run(cfg, adapter=None):
    """Bring the images up to date. Returns {item_id: photo} as in photos.json."""
    adapter = adapter or importlib.import_module(f"sources.{cfg['data']['source']}")
    output, items_cache, folder = cfg["output_dir"], cfg["cache_dir"] / "items", cfg["cache_dir"] / "images"
    folder.mkdir(parents=True, exist_ok=True)
    fixes = read_corrections(cfg["image_corrections"])
    with open(output / "review.csv", **TEXT) as file:
        review = {row["item_id"]: row for row in csv.DictReader(file)}
    wanted = [i for i, row in review.items() if row["adult"] != "True"]

    # 1. Which image. A correction names another one, a file next to it, or "none".
    names = cached(items_cache / "image_names.json", wanted, lambda b: adapter.image_names(b, cfg))
    names = {i: names[i] for i in wanted}
    own = {}
    for item_id, fix in fixes.items():
        if item_id not in names:
            if item_id in review:
                raise ValueError(f"{cfg['image_corrections']}: {item_id} is adult and gets no image")
            print(f"{cfg['image_corrections'].name}: {item_id} is not in the review file")
        elif fix["image"] == "none":
            names[item_id] = []
        elif fix["image"].startswith("images/"):
            if not (fix["author"] and fix["licence"] and fix["link"]):
                raise ValueError(f"{cfg['image_corrections']}: {item_id}: own files need author, licence and link")
            own[item_id] = cfg["image_corrections"].parent / fix["image"]
        elif fix["image"]:
            names[item_id] = [fix["image"].removeprefix("File:").replace("_", " ")]
    info = cached(items_cache / "image_info.json", sorted({n for ns in names.values() for n in ns}),
                  lambda b: adapter.image_info(b, cfg))

    # 2. Download, one at a time. A file that is there is complete.
    path_of, credits, missing = {}, {}, {}
    todo = 0
    for item_id in wanted:
        fix = fixes.get(item_id, {})
        if item_id in own:
            path_of[item_id] = own[item_id]
            credits[item_id] = [own[item_id].name, fix["author"], fix["licence"], "", fix["link"]]
            continue
        name, why = choose(names[item_id], info, cfg["images"]["free"])
        if name is None:
            missing[item_id] = "removed by hand" if fix.get("image") == "none" else why
            continue
        found = info[name]
        suffix = Path(unquote(urlsplit(found["url"]).path)).suffix.lower()
        path = folder / f"{hashlib.sha256(found['url'].encode()).hexdigest()[:16]}{suffix}"
        if not path.exists():
            raw = adapter.fetch_image(found["url"], cfg)
            todo += 1
            if todo % 100 == 0:
                print(f"{todo} images downloaded, at item {len(path_of) + len(missing)} of {len(wanted)}", flush=True)
            if not raw:
                missing[item_id] = f"{name}: could not be downloaded"
                continue
            replace_file(path, lambda f: f.write(raw), mode="wb")
        path_of[item_id] = path
        credits[item_id] = [name, found["author"] or "not stated, see the link", found["licence"], found["licence_url"], found["link"]]

    # 3. Where the faces are.
    relative = {i: os.path.relpath(p, HERE) for i, p in path_of.items()}
    seen = cached(items_cache / "image_focus.json", sorted(set(relative.values())), measure, batch=200)
    photos = {i: {"hidden": True} for i, row in review.items() if row["adult"] == "True"}
    for item_id, path in relative.items():
        if not seen[path].get("size"):
            missing[item_id] = f"{credits.pop(item_id)[0]}: unreadable"
            continue
        box, face = crop_box(seen[path], fixes.get(item_id, {}))
        photos[item_id] = {"src": path, "size": seen[path]["size"], "box": box, "face": face}

    replace_file(output / "photos.json", lambda f: json.dump(photos, f, ensure_ascii=False), **TEXT)
    write_csv(output / "credits.csv", ["item_id", "image", "author", "licence", "licence_url", "link"],
              ([i, *credits[i]] for i in wanted if i in credits))
    write_csv(output / "missing_images.csv", ["item_id", "reason"], ([i, missing[i]] for i in wanted if i in missing))
    print(f"{len(credits)} items with a free image, {len(missing)} without, "
          f"{len(photos) - len(credits)} adult (checkerboard), {todo} downloaded")
    return photos, missing, credits


def sheet(cfg, photos, missing, credits, start):
    """Draw the contact sheet: the cells as in the video, with rank and licence."""
    output, topics = cfg["output_dir"], cfg["topics"]["colors"]
    top = read_top(output / "rolling.csv.gz")
    frames = keyframes(top, cfg["data"])
    count = cfg["images"]["sheet_items"]
    ranks = list(visibility(top, frames))[start - 1:start - 1 + count]
    last, most = {}, Counter()
    for row in (row for day in frames for row in top[day]):
        last[row["item_id"]] = row
        most[row["item_id"]] = max(most[row["item_id"]], int(row["views"]))
    thousands = cfg["text"]["separators"][0]
    cells = [{"title": last[i]["title"], "topic": last[i]["topic"], "photo": photos.get(i),
              "views": f"{most[i]:,}".replace(",", thousands),
              "caption": f"{n}. " + ("adult" if photos.get(i, {}).get("hidden") else credits[i][2] if i in credits
                                     else "no free image")}
             for n, i in enumerate(ranks, start)]
    path = output / f"contact_sheet_{start}-{start + len(cells) - 1}.png"
    subprocess.run(["node", HERE / "sheet.mjs", path], check=True, text=True, encoding="utf-8",
                   input=json.dumps({"topics": topics, "cells": cells, "min_text": cfg["video"]["min_text"]}))
    print(f"Contact sheet -> {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=HERE / "config.toml")
    parser.add_argument("--from", type=int, default=1, dest="start", metavar="RANK")
    args = parser.parse_args()
    cfg = config.load(args.config)
    sheet(cfg, *run(cfg), args.start)


if __name__ == "__main__":
    main()
