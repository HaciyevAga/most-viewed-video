"""Load a config file and add the values computed from it."""
import re
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Each is the package @fontsource/name-in-small-letters in package.json. The texts below the
# map have little room, so there only narrow fonts work; test_stage3.py draws with all of them.
FONTS = {
    "title": ["Brygada 1918", "Playfair Display", "Lora", "Merriweather", "Inter", "Barlow Semi Condensed"],
    "text": ["Barlow Semi Condensed", "Barlow Condensed", "Roboto Condensed", "IBM Plex Sans Condensed",
             "Fira Sans Condensed"],
}


def merge(below, above):
    """Tables are merged setting by setting; anything else, lists too, is replaced."""
    return {**below, **{key: {**below.get(key, {}), **value} if isinstance(value, dict) else value
                        for key, value in above.items()}}


def read(path):
    """(settings, project folder) of a file on top of its `base`, if it names one."""
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    if "base" not in cfg:
        return cfg, path.parent
    below, root = read((path.parent / cfg.pop("base")).resolve())
    return merge(below, cfg), root


def load(path="config.toml", today=None):
    cfg, root = read(Path(path).resolve())
    if (root / "local.toml").exists():
        cfg = merge(cfg, read(root / "local.toml")[0])
    data = cfg["data"]
    today = today or datetime.now(timezone.utc).date()

    if data["end"] == "today":
        data["end"] = today
    for key in ("keyframe_days", "window_days", "trend_days", "top_n"):
        if data[key] < 1:
            raise ValueError(f"data.{key} must be at least 1")
    video = cfg["video"]
    for key in ("fps", "duration_seconds", "part_seconds"):
        if video[key] <= 0:
            raise ValueError(f"video.{key} must be more than 0")
    if video["width"] < 1080:
        raise ValueError("video.width must be at least 1080, or the texts overlap")
    if video["width"] % 2 or video["height"] % 2 or video["height"] <= 0:
        raise ValueError("video.width and video.height must be even numbers")
    if not 0 <= video["crf"] <= 51:
        raise ValueError("video.crf must be from 0 to 51")
    cfg["music"] = root / Path(video["music"]).expanduser() if video["music"] else None
    if cfg["music"] and not cfg["music"].is_file():
        raise ValueError(f"video.music: there is no file {cfg['music']}")
    for role, names in FONTS.items():
        if cfg["fonts"][role] not in names:
            raise ValueError(f"fonts.{role} must be one of: {', '.join(names)}")
    if data["start"] > data["end"]:
        raise ValueError("data.start is after data.end")

    # The trend's oldest point is itself a full rolling window.
    lead = data["trend_days"] + data["window_days"] - 1
    data["download_start"] = data["start"] - timedelta(days=lead)
    # Today is still being counted, so the last complete day is yesterday (UTC).
    data["download_end"] = min(data["end"], today - timedelta(days=1))

    if not re.fullmatch("([A-Z]{2})?", data["country"]):
        raise ValueError(f"data.country must be empty or two capital letters: {data['country']}")
    data["place"] = data["language"] + (f"-{data['country']}" if data["country"] else "")
    for kind in ("cache", "output"):
        cfg[f"{kind}_dir"] = root / kind / data["source"] / data["place"]
    if name := data.get("name"):
        if not re.fullmatch(r"[\w-]+", name):
            raise ValueError(f"data.name may only have letters, digits, - and _: {name}")
        cfg["output_dir"] /= name
    cfg["corrections"] = (root / "corrections" / data["source"]
                          / f"{data['language']}.csv")
    cfg["image_corrections"] = cfg["corrections"].with_name(f"{data['language']}_images.csv")
    for role in ("fallback", "deaths"):
        if cfg["topics"][role] not in cfg["topics"]["colors"]:
            raise ValueError(f"topics.{role} has no colour in topics.colors")
    return cfg
