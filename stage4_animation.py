"""Stage 4: the animation.

Usage: python3 stage4_animation.py [--config config.toml] [--preview SECONDS [DATE] | --frames FROM TO]
Always computes the layouts first, if they are not up to date, and reports the movement.
--preview draws SECONDS around DATE (YYYY-MM-DD, "first", "quietest" or "busiest", which is
the default) and makes a video. --frames draws only those frames (counted from 0, both
included), for example to split the work.
"""
import argparse
import csv
import hashlib
import json
import shutil
import subprocess
from collections import defaultdict
from datetime import timedelta

import config
from stage3_frame import (HERE, fill, keyframes, long_date, pick_day, read_photos, read_rows,
                          read_top, widest_titles)

SPECK = 400         # px², a cell of 20 x 20
CODE = ("animation.js", "frame.js", "frame.html", "animate.mjs", "browser.mjs", "package-lock.json")


def filled(series):
    """{day number: views} as a list without holes; a hole keeps the value before it."""
    first, last = min(series), max(series)
    views, value = [], 0
    for day in range(first, last + 1):
        value = series.get(day, value)
        views.append(value)
    return {"first": first, "views": views}


def make_timeline(cfg, top, trend_rows, photos={}):
    """Everything the page needs for all frames. Days are counted from the first keyframe."""
    data, video, text = cfg["data"], cfg["video"], cfg["text"]
    frames = keyframes(top, data)
    if len(frames) < 2:
        raise SystemExit("An animation needs at least two keyframes")
    number = lambda day: (day - frames[0]).days
    order, shown = {}, []
    for day in frames:
        for row in top[day]:
            order.setdefault(row["item_id"], len(order))
        shown.append({"day": number(day), "items": [
            {"key": f"{row['item_id']}|{row['topic']}", "id": row["item_id"], "title": row["title"],
             "topic": row["topic"], "rank": rank, "views": int(row["views"])}
            for rank, row in enumerate(top[day])]})
    trends = defaultdict(dict)
    for day, item_id, views in trend_rows:
        if item_id in order:
            trends[item_id][number(day)] = views
    every_day = [frames[0] + timedelta(days=n) for n in range(number(frames[-1]) + 1)]
    before = [frames[0] - timedelta(days=n) for n in range(data["trend_days"], 0, -1)]
    return {
        "width": video["width"], "height": video["height"], "min_text": video["min_text"],
        "fonts": cfg["fonts"],
        "fps": video["fps"], "frames": round(video["fps"] * video["duration_seconds"]),
        "trend_days": data["trend_days"], "topics": cfg["topics"]["colors"],
        "text": {key: fill(cfg, value) for key, value in text.items() if key != "title"},
        "titles": [fill(cfg, text["title"], day) for day in every_day],
        "widest_titles": widest_titles(cfg),
        "months": [[number(day), f"1 {text['months'][day.month - 1]}"]
                   for day in before + every_day if day.day == 1],
        "keyframes": shown, "order": order,
        "trends": {item_id: filled(series) for item_id, series in trends.items()},
        "photos": {item_id: photos[item_id] for item_id in order if item_id in photos},
    }


def frame_of(timeline, day):
    """The frame that shows a day (counted from the first keyframe)."""
    days = [k["day"] for k in timeline["keyframes"]]
    k = max(i for i, start in enumerate(days[:-1]) if start <= day)
    u = k + (day - days[k]) / (days[k + 1] - days[k])
    return round(u / (len(days) - 1) * (timeline["frames"] - 1))


def node(*args):
    if subprocess.run(["node", HERE / "animate.mjs", *map(str, args)]).returncode:
        raise SystemExit("Stage 4 failed, see above")


def report_moves(timeline, moves, start, months, path):
    """Write the largest movement of each frame, and list the worst jumps."""
    titles = {i["key"]: f"{i['title']} ({i['topic']})" for k in timeline["keyframes"] for i in k["items"]}
    days = [k["day"] for k in timeline["keyframes"]]

    def date_of(frame):
        u = frame / (timeline["frames"] - 1) * (len(days) - 1)
        k = min(int(u), len(days) - 2)
        return start + timedelta(days=int(days[k] + (u - k) * (days[k + 1] - days[k]) + 1e-6))

    by_frame = defaultdict(list)
    for row in moves:
        by_frame[row[0]].append(row)
    with open(path, "w", newline="", encoding="utf-8") as file:
        out = csv.writer(file)
        out.writerow(["frame", "date", "cell_px", "cell", "edge_px", "edge_cell", "label_px", "label",
                      "largest_area_error"])
        for frame, rows in sorted(by_frame.items()):
            cell, edge, label = (max(rows, key=lambda r: r[n]) for n in (2, 3, 4))
            out.writerow([frame, date_of(frame), f"{cell[2]:.2f}", titles[cell[1]], f"{edge[3]:.2f}",
                          titles[edge[1]], f"{label[4]:.2f}", titles[label[1]], f"{max(r[7] for r in rows):.5f}"])
    for name, n in (("cell centre", 2), ("cell edge", 3), ("label", 4)):
        largest = sorted(max(r[n] for r in rows) for rows in by_frame.values())
        at = lambda part: largest[int(part * (len(largest) - 1))]
        print(f"Largest movement of a {name} per frame: median {at(.5):.1f} px, 95% {at(.95):.1f}, "
              f"99% {at(.99):.1f}, worst {at(1):.1f}")
    specks = [r for r in moves if r[8] < SPECK]
    if specks:
        print(f"Cells below {SPECK} px² are hardly visible and jump up to {max(r[2] for r in specks):.0f} px")
    print("Worst jumps of the other cells (centre, one per article and week):")
    seen = set()
    for row in sorted((r for r in moves if r[8] >= SPECK), key=lambda r: -r[2]):
        week = int(row[0] / (timeline["frames"] - 1) * (len(days) - 1))
        if (row[1], week) in seen:
            continue
        seen.add((row[1], week))
        print(f"  {row[2]:6.1f} px, edge {row[3]:6.1f} px  frame {row[0]:5}  {long_date(date_of(row[0]), months):18} "
              f"{titles[row[1]]}, {row[9]}, {row[8] / 1000:.1f}k px²")
        if len(seen) == 12:
            break


def prepare(cfg):
    """Timeline, layouts and labels, computed if they are not up to date. Returns the top
    lists, the timeline, the folder of this version and the function that draws frames there."""
    output = cfg["output_dir"]
    top = read_top(output / "rolling.csv.gz")
    first = keyframes(top, cfg["data"])[0]
    as_date = type(first).fromisoformat
    timeline = make_timeline(cfg, top, ((as_date(r["date"]), r["item_id"], int(r["views"]))
                                        for r in read_rows(output / "trend.csv.gz")), read_photos(output))

    # Each version of data and code has its own folder, so frames are never mixed.
    content = json.dumps(timeline, ensure_ascii=False)
    digest = hashlib.sha256(content.encode())
    for path in [*CODE, *sorted({p["src"] for p in timeline["photos"].values() if "src" in p})]:
        digest.update((HERE / path).read_bytes())
    folder = output / "animation" / digest.hexdigest()[:12]
    for old in (output / "animation").glob("*/timeline.json"):
        if old.parent != folder:
            shutil.rmtree(old.parent)
    (folder / "frames").mkdir(parents=True, exist_ok=True)
    paths = [folder / "timeline.json", folder / "layouts.json"]
    if not (folder / "moves.json").exists():
        paths[0].write_text(content, encoding="utf-8")
        node("plan", *paths, folder / "moves.json")
    return top, timeline, folder, lambda *frames: node("draw", *paths, folder / "frames", *frames)


def encode(cfg, frames, start, end, video):
    """Make an H.264 video of the PNG files of the frames start..end."""
    # Without the colour matrix and its tags, players show slightly different colours.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(cfg["video"]["fps"]), "-start_number", str(start),
                    "-i", frames / "%06d.png", "-frames:v", str(end - start + 1),
                    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:v", "libx264",
                    "-crf", str(cfg["video"]["crf"]), "-preset", "slow", "-movflags", "+faststart", "-f", "mp4",
                    video], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=HERE / "config.toml")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--preview", nargs="+", metavar=("SECONDS", "DATE"))
    what.add_argument("--frames", nargs=2, type=int, metavar=("FROM", "TO"))
    args = parser.parse_args()
    cfg = config.load(args.config)
    output = cfg["output_dir"]
    top, timeline, folder, draw = prepare(cfg)
    first = keyframes(top, cfg["data"])[0]
    moves = json.loads((folder / "moves.json").read_text(encoding="utf-8"))
    report_moves(timeline, moves, first, cfg["text"]["months"], output / "animation" / "movement.csv")

    if args.frames:
        draw(*args.frames)
    if args.preview:
        seconds, name = float(args.preview[0]), (args.preview[1:] or ["busiest"])[0]
        day = pick_day(name, top, keyframes(top, cfg["data"]))
        count, last = round(seconds * timeline["fps"]), timeline["frames"] - 1
        start = max(0, min(frame_of(timeline, (day - first).days) - count // 2, last - count + 1))
        end = min(last, start + count - 1)
        draw(start, end)
        video = output / "animation" / f"preview_{day}.mp4"
        encode(cfg, folder / "frames", start, end, video)
        print(f"Frames {start} to {end} -> {video}")


if __name__ == "__main__":
    main()
