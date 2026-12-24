"""Offline check of stage 4: python3 test_stage4.py (needs the npm packages)"""
import json
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

import config
import stage4_animation as stage4

cfg = config.load(stage4.HERE / "config.toml", date(2020, 3, 1))
cfg["video"]["duration_seconds"] = 5
topics = list(cfg["topics"]["colors"])
first, D = cfg["data"]["start"], timedelta

# A hole keeps the value before it.
assert stage4.filled({3: 5, 6: 7}) == {"first": 3, "views": [5, 5, 5, 7]}

# Five keyframes with everything that is difficult: articles and topics that come, go and
# come back, an article that changes its topic, a topic whose only article is replaced by
# another, many new articles in a topic that had one, and very unequal views.
weeks = [
    {"a": (0, 900), "b": (0, 300), "c": (1, 500), "d": (2, 80), "e": (3, 60)},
    {"a": (0, 700), "f": (1, 900), "d": (2, 90), "x": (3, 70), "c": (4, 400)},
    {"a": (0, 10), "f": (1, 90000), "g": (2, 50), "h": (2, 60), "i": (2, 40), "j": (2, 30), "d": (2, 20)},
    {"b": (0, 500), "f": (1, 100), "g": (2, 500), "d": (5, 300)},
    {"a": (0, 999), "b": (0, 1000), "f": (1, 1001), "g": (2, 1002), "c": (1, 9999), "e": (3, 100000)},
]
titles = {"a": "Azərbaycan Respublikasının orden və medalları", "b": "Işıq və ığ", "f": "Şağan İçərişəhər"}
top = {first + D(days=7 * n): [
    {"item_id": i, "title": titles.get(i, f"Əşya {i}"), "topic": topics[t], "views": str(v)}
    for i, (t, v) in sorted(week.items(), key=lambda x: -x[1][1])] for n, week in enumerate(weeks)}
rows = [(first + D(days=n), i, 50 + 7 * n % 90) for i in "abcdefghijx" for n in range(-90, 22)]
timeline = stage4.make_timeline(cfg, top, rows)
last = timeline["frames"] - 1
assert last == 149 and len(timeline["titles"]) == 29
assert timeline["titles"][28][1].endswith("29 yanvar 2020")
assert "{" not in str([*timeline["text"].values(), *timeline["titles"]])
assert [stage4.frame_of(timeline, day) for day in (0, 14, 28)] == [0, 74, last]


def node(*args, ok=True):
    done = subprocess.run(["node", stage4.HERE / "animate.mjs", *map(str, args)], capture_output=True, text=True)
    assert (done.returncode == 0) == ok, done.stdout + done.stderr
    return done.stdout


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    paths = tmp / "timeline.json", tmp / "layouts.json"
    paths[0].write_text(json.dumps(timeline), encoding="utf-8")
    node("plan", *paths, tmp / "moves.json")
    once = paths[1].read_bytes()
    node("plan", *paths, tmp / "moves.json")
    assert once == paths[1].read_bytes(), "the same data gave two different layouts"

    moves = json.loads((tmp / "moves.json").read_text())
    assert {r[0] for r in moves} == set(range(1, last + 1))
    assert max(r[7] for r in moves) < 0.001, "an area does not match its views"
    kinds = {(r[1], r[9]) for r in moves}
    assert ("e|" + topics[3], "leaves") in kinds and ("x|" + topics[3], "enters") in kinds

    # All frames pass the checks of the page; one drawn on its own is the same picture.
    (tmp / "all").mkdir(), (tmp / "one").mkdir()
    node("draw", *paths, tmp / "all", 0, last)
    node("draw", *paths, tmp / "one", 77, 77)
    assert (tmp / "all/000077.png").read_bytes() == (tmp / "one/000077.png").read_bytes()
    # Drawing again only fills in what is missing.
    (tmp / "all/000003.png").unlink()
    assert "1 frames to draw, 149 already there" in node("draw", *paths, tmp / "all", 0, last)
print("ok")
