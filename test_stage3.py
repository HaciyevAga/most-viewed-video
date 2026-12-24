"""Offline check of stage 3: python3 test_stage3.py (needs the npm packages)"""
import subprocess
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import config
import stage3_frame as stage3

cfg = config.load(stage3.HERE / "config.toml", date(2020, 3, 1))
D = date.fromisoformat

# Keyframes step from the start and skip days without data.
row = lambda views: [{"views": str(views)}]
top = {D("2020-01-01") + timedelta(days=n): row(100 + n) for n in range(30) if n != 14}
top[D("2020-01-23")] = row(1)                    # quietest day, but not a keyframe
frames = stage3.keyframes(top, cfg["data"])
assert [d.day for d in frames] == [1, 8, 22, 29]
assert [stage3.pick_day(name, top, frames).day
        for name in ("first", "quietest", "busiest", "2020-01-05")] == [1, 1, 29, 5]
assert stage3.long_date(D("2020-01-21"), cfg["text"]["months"]) == "21 yanvar 2020"

# A frame with every topic, difficult letters, a long title and a peak.
topics = list(cfg["topics"]["colors"])
titles = ["Ədəbiyyat", "Işıq və ığ", "Şağan İçərişəhər", "Əşğ", "Azərbaycan Respublikasının "
          "orden və medalları ilə təltif edilənlərin siyahıları"]
rows = [{"item_id": f"i{n}", "title": titles[n % 5], "topic": topics[n * 5 % len(topics)],
         "views": str(128363 // (n + 1))} for n in range(25)]
day = D("2020-01-21")
trend = {r["item_id"]: [[str(day - timedelta(days=90 - i)),
                         int(r["views"]) // (1 + abs(i - 30 - n))] for i in range(91)]
         for n, r in enumerate(rows)}
data = stage3.frame_data(cfg, day, rows, trend)
assert data["text"]["title"][1].endswith("21 yanvar 2020") and "{" not in str(data["text"].values())

with tempfile.TemporaryDirectory() as tmp:
    first, second = Path(tmp) / "a.png", Path(tmp) / "b.png"
    # Two browsers; the second also draws another frame before it.
    other = json.loads(json.dumps(data))
    other["items"].reverse()
    stage3.render([{"data": data, "png": str(first)}])
    stage3.render([{"data": other, "png": None}, {"data": data, "png": str(second)}])
    png = first.read_bytes()
    assert png == second.read_bytes(), "the same date gave two different pictures"
    assert (int.from_bytes(png[16:20]), int.from_bytes(png[20:24])) == (1080, 1350)

# Every font that can be chosen has the letters and the room; a wrong one would fail here.
pairs = [{"title": title, "text": config.FONTS["text"][0]} for title in config.FONTS["title"]]
pairs += [{"title": config.FONTS["title"][0], "text": text} for text in config.FONTS["text"][1:]]
with ThreadPoolExecutor(3) as pool:
    list(pool.map(lambda fonts: stage3.render([{"data": {**data, "fonts": fonts}, "png": None}]), pairs))

# A letter that the font does not have must be reported, not drawn in another font.
data["items"][0]["title"] = "中文"
bad = subprocess.run(["node", stage3.HERE / "render.mjs"], capture_output=True, text=True,
                     input=json.dumps([{"data": data, "png": None}]))
assert bad.returncode == 1 and '"中文" uses the system font' in bad.stdout, bad
print("ok")
