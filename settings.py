"""Show or change the settings of one video. The app (tui/) uses this too.

  python3 settings.py runs/NAME.toml                         all settings, as JSON
  python3 settings.py runs/NAME.toml VALUE TABLE KEY [KEY]   change one, for example: 15 data top_n
"""
import json
import re
import sys
import tomllib
from datetime import date
from pathlib import Path

import config

# Chosen when the video is made: its folder and the files below it depend on them.
FIXED = {("data", "source"), ("data", "language"), ("data", "country"), ("data", "name")}
DAYS = {("data", "start"), ("data", "end")}


def toml(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return "{" + ", ".join(f"{name(k)} = {toml(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        between = ",\n  " if value and isinstance(value[0], dict) else ", "
        return "[" + between.join(map(toml, value)) + "]"
    return json.dumps(value, ensure_ascii=False)  # the same in TOML


def name(key):
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else toml(key)


def render(table, path=()):
    """A table as the text of a config file, in the order it has."""
    text = "".join(f"{name(k)} = {toml(v)}\n" for k, v in table.items() if not isinstance(v, dict))
    if path and text:
        text = f"\n[{'.'.join(map(name, path))}]\n{text}"
    return text + "".join(render(v, (*path, k)) for k, v in table.items() if isinstance(v, dict))


def flat(table, path=()):
    for key, value in table.items():
        if isinstance(value, dict):
            yield from flat(value, (*path, key))
        elif (*path, key) not in FIXED and key != "topic_rules":  # rules are for an editor
            yield (*path, key), value


def notes(path):
    """{setting: the comment behind it in config.toml}"""
    found, table = {}, ()
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := re.fullmatch(r"\[([\w.]+)\]", line.strip()):
            table = tuple(m[1].split("."))
        elif m := re.fullmatch(r'"?([^"=#]+?)"? *= .*\s# +(.*)', line):
            found[(*table, m[1])] = m[2]
    return found


def read(path):
    """(settings of a video as written, project folder, content of local.toml)"""
    cfg, root = config.read(path)
    local = root / "local.toml"
    own = config.read(local)[0] if local.exists() else {}
    return config.merge(cfg, own), root, own


def is_personal(path, own):
    """local.toml lies on top, so what it has can only be changed there."""
    return path[0] == "wikimedia" or path[1] in own.get(path[0], {})


def show(path):
    cfg, root, own = read(path)
    comments = notes(root / "config.toml")
    return [{"path": key, "value": value if isinstance(value, str) else toml(value),
             "choices": config.FONTS.get(key[1], []) if key[0] == "fonts" else [],
             "note": comments.get(key, ""), "personal": is_personal(key, own)}
            for key, value in flat(cfg)]


def parse(text, old, path):
    if path in DAYS:
        if text == "today" and path[1] == "end":
            return text
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise ValueError("write it as 2024-12-31" + " or today" * (path[1] == "end")) from None
    if path == ("video", "music"):  # a file dragged into a terminal has quotes or backslashes
        text = text.strip()
        return text[1:-1] if re.fullmatch(r"'.*'|\".*\"", text) else re.sub(r"\\(.)", r"\1", text)
    if isinstance(old, str):
        if path[:2] == ("topics", "colors") and not re.fullmatch("#[0-9A-Fa-f]{6}", text):
            raise ValueError("write the colour as #2F6FDE")
        return text
    try:
        value = tomllib.loads(f"value = {text}")["value"]
    except tomllib.TOMLDecodeError:
        value = None
    if type(value) is not type(old):
        raise ValueError(f"write it like this: {toml(old)}")
    if isinstance(old, list):
        kinds = (int, float) if old and isinstance(old[0], float) else str
        if not all(isinstance(part, kinds) for part in value):
            raise ValueError(f"write it like this: {toml(old)}")
        # The drawing has room for exactly these.
        if (path[0] == "text" or path[1] == "desktop_share") and len(value) != len(old):
            raise ValueError(f"it needs {len(old)} values")
        if path in {("images", "free"), ("adult", "match"), ("cleaning", "drop_labels")}:
            for pattern in value:
                try:
                    re.compile(pattern)
                except re.error as error:
                    raise ValueError(f"{pattern} is not a regular expression: {error}") from None
    return value


def change(path, text, key):
    cfg, root, own = read(path)
    if path.parent != root / "runs":
        raise ValueError("only the files in runs/ can be changed")
    old = dict(flat(cfg))
    if key not in old:
        raise ValueError(f"there is no setting {'.'.join(key)}")
    value = parse(text, old[key], key)
    if value == old[key]:
        return
    file = root / "local.toml" if is_personal(key, own) else path
    if not file.exists():
        file.touch(0o600)
    before = file.read_text(encoding="utf-8")
    settings = tomllib.loads(before)
    table = settings.setdefault(key[0], {})
    if len(key) == 3:  # config.py replaces an inner table as a whole
        table[key[1]] = dict(cfg[key[0]][key[1]])
        table = table[key[1]]
    table[key[-1]] = value
    # ponytail: only the comments at the top survive; a TOML editing package would keep all.
    head = re.match(r"(#.*\n)*", before)[0]
    file.write_text(head + render(settings), encoding="utf-8")
    try:
        config.load(path)
    except Exception:
        file.write_text(before, encoding="utf-8")
        raise


if __name__ == "__main__":
    if len(sys.argv) not in (2, 5, 6):
        sys.exit(__doc__)
    run = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 2:
        print(json.dumps(show(run), ensure_ascii=False))
    else:
        try:
            change(run, sys.argv[2], tuple(sys.argv[3:]))
        except ValueError as error:
            sys.exit(str(error))
