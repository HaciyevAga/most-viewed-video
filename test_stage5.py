"""Offline check of stage 5: python3 test_stage5.py (needs the npm packages, ffmpeg)"""
import csv
import json
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

import config
import stage4_animation as stage4
import stage5_images as images
import stage5_render as render

cfg = config.load(images.HERE / "config.toml", date(2020, 3, 1))
free = cfg["images"]["free"]
for licence, ok in {"CC BY-SA 4.0": 1, "CC BY 2.0": 1, "CC0": 1, "Public domain": 1, "CC BY-SA 3.0 az": 1,
                    "CC BY-NC-SA 4.0": 0, "CC BY-NC 2.0": 0, "CC BY-ND 4.0": 0, "Fair use": 0, "": 0}.items():
    assert images.is_free({"licence": licence}, free) == bool(ok), licence

# The article's image if it is free, else the next one, else the reason.
info = {"a": {"licence": ""}, "b": {"licence": "CC0"}, "c": None}
assert images.choose(["a", "b"], info, free) == ("b", "")
assert images.choose(["a", "c"], info, free) == (None, "a: not free or no licence")
assert images.choose([], info, free) == (None, "the article has no image")

# Faces: the large ones together, not the small one in the background; a correction wins.
seen = {"faces": [[.1, .2, .2, .2], [.6, .1, .2, .2], [.9, .9, .02, .02]], "focus": [0, 0, 1, 1]}
box, face = images.crop_box(seen, {})
assert face and [round(v, 3) for v in box] == [.1, .1, .7, .3]
assert images.crop_box(seen, {"focus_x": "0.5", "focus_y": "0.25"}) == ([.5, .25, 0, 0], False)

assert render.split_parts(10, 4) == [(0, 3), (4, 7), (8, 9)]


class Adapter:
    """One free image, one that is not free, no answer for a third."""
    asked = []

    def image_names(self, ids, cfg):
        return {i: {"free": ["Free.png"], "fair": ["Fair.png"], "own": ["Fair.png"]}.get(i, []) for i in ids}

    def image_info(self, names, cfg):
        return {n: {"url": f"https://x/{n}", "author": "A", "licence": "CC0" if n == "Free.png" else "",
                    "licence_url": "", "link": "L"} for n in names}

    def fetch_image(self, url, cfg):
        self.asked.append(url)
        return picture


with tempfile.TemporaryDirectory(dir=images.HERE) as tmp:
    tmp = Path(tmp)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x480", "-frames:v", "1", tmp / "p.png"],
                   check=True)
    picture = (tmp / "p.png").read_bytes()
    cfg.update(output_dir=tmp / "out", cache_dir=tmp / "cache", image_corrections=tmp / "az_images.csv")
    (tmp / "out").mkdir(), (tmp / "images").mkdir()
    (tmp / "images/own.png").write_bytes(picture)
    with open(tmp / "out/review.csv", "w") as file:
        csv.writer(file).writerows([["item_id", "adult"], ["free", "False"], ["fair", "False"], ["none", "False"],
                                    ["own", "False"], ["adult", "True"]])
    fixes = tmp / "az_images.csv"
    fixes.write_text("item_id,image,focus_x,focus_y,author,licence,link,note\n"
                     "own,images/own.png,0.9,0.1,Me,CC0,here,test\n")
    before = fixes.read_bytes()
    photos, missing, credits = images.run(cfg, Adapter())
    assert set(photos) == {"free", "own", "adult"} and photos["adult"] == {"hidden": True}
    assert photos["free"]["size"] == [640, 480] and photos["own"]["box"] == [.9, .1, 0, 0]
    assert set(missing) == {"fair", "none"} and credits["own"][:3] == ["own.png", "Me", "CC0"]
    images.run(cfg, Adapter())
    assert Adapter.asked == ["https://x/Free.png"], "an image was downloaded twice"
    assert fixes.read_bytes() == before

    # Draw and encode a video of 2 seconds in parts, interrupted once.
    cfg["video"].update(duration_seconds=2, part_seconds=0.7)
    topics, first = list(cfg["topics"]["colors"]), cfg["data"]["start"]
    names = ["free", "own", "adult", "fair"]
    top = {first + timedelta(days=7 * n): [{"item_id": i, "title": f"Əşya {i}", "topic": topics[k], "views": str(v)}
                                           for k, (i, v) in enumerate(zip(names, views))]
           for n, views in enumerate([(900, 500, 300, 200), (800, 600, 100, 300), (300, 900, 200, 500)])}
    rows = [(first + timedelta(days=n), i, 100 + n % 9) for i in names for n in range(-90, 15)]
    timeline = stage4.make_timeline(cfg, top, rows, photos)
    assert set(timeline["photos"]) == {"free", "own", "adult"}
    folder = tmp / "out/animation"
    (folder / "frames").mkdir(parents=True)
    paths = [folder / "timeline.json", folder / "layouts.json"]
    paths[0].write_text(json.dumps(timeline), encoding="utf-8")
    stage4.node("plan", *paths, folder / "moves.json")
    draw = lambda a, b: stage4.node("draw", *paths, folder / "frames", a, b)

    # A frame with photos drawn twice, alone and after others, is the same picture.
    draw(0, 5)
    kept = (folder / "frames/000005.png").read_bytes()
    (folder / "frames/000005.png").unlink()
    draw(5, 5)
    assert kept == (folder / "frames/000005.png").read_bytes(), "the same frame gave two different pictures"

    parts = render.split_parts(timeline["frames"], 21)
    assert [b - a + 1 for a, b in parts] == [21, 21, 18]
    made = [render.make_part(cfg, folder, draw, n, *part) for n, part in enumerate(parts)]
    assert not list((folder / "frames").glob("*.png"))
    age = made[0].stat().st_mtime_ns
    render.make_part(cfg, folder, draw, 0, *parts[0])
    assert made[0].stat().st_mtime_ns == age, "a finished part was made again"
    video = tmp / "out/v.mp4"
    render.join(made, video)
    assert render.check_video(cfg, timeline, folder, draw, video, samples=4) == []
    assert not render.has_sound(video)

    # Music that is too short is repeated, music that is too long is cut; the pictures stay the same.
    for length in (0.5, 5):
        song = cfg["music"] = tmp / f"my song {length}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=d={length}", song], check=True)
        render.join(made, video, song, 2)
        assert render.check_video(cfg, timeline, folder, draw, video, samples=2) == []
        sound = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-f", "s16le", "-ac", "1", "-ar", "8000", "-"],
                               check=True, capture_output=True).stdout
        sound = [abs(v) for v in memoryview(sound).cast("h")]
        assert abs(len(sound) / 8000 - 2) < 0.1, "the music is not as long as the video"
        assert max(sound[8000:8800]) > 500 and max(sound[15600:16000]) < max(sound[:800]) / 4, "no music or no fade"
    render.join(made, video)
    assert "it has no sound" in render.check_video(cfg, timeline, folder, draw, video, samples=2)

    # Parts are kept until a setting changes that the version does not know.
    render.drop_outdated_parts(cfg, folder)
    render.drop_outdated_parts(cfg, folder)
    assert all(path.exists() for path in made)
    cfg["video"]["crf"] += 1
    render.drop_outdated_parts(cfg, folder)
    assert not any(path.exists() for path in made)
print("ok")
