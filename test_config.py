"""Offline check of config files on top of each other: python3 test_config.py
What the app writes is checked by its own tests: cd tui && go test"""
import shutil
import tempfile
from datetime import date
from pathlib import Path

import config
import settings
import stage1_data

HERE = Path(__file__).resolve().parent

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp).resolve()
    shutil.copy(HERE / "config.toml", tmp)
    shutil.copytree(HERE / "languages", tmp / "languages")
    (tmp / "runs").mkdir()
    (tmp / "local.toml").write_text('[text]\nhandle = "@me"\n', encoding="utf-8")
    path = tmp / "runs/one.toml"
    path.write_text('base = "../languages/en.toml"\n[data]\nlanguage = "fr"\nname = "one"\nstart = 2024-01-01\n'
                    'end = 2024-03-01\n[video]\nwidth = 1920\n', encoding="utf-8")

    cfg = config.load(path)
    assert (cfg["data"]["start"], cfg["data"]["end"]) == (date(2024, 1, 1), date(2024, 3, 1))
    # One setting from each of the four files.
    assert (cfg["video"]["width"], cfg["video"]["fps"]) == (1920, 30)
    assert (cfg["text"]["handle"], cfg["text"]["top"]) == ("@me", "Top 5 articles")
    # Two videos never share an output folder, but they share the downloads.
    assert cfg["output_dir"] == tmp / "output/wikimedia/fr/one" and cfg["cache_dir"] == tmp / "cache/wikimedia/fr"

    # A country has folders of its own, but the corrections of its language.
    land = tmp / "runs/land.toml"
    land.write_text('base = "../languages/en.toml"\n[data]\nlanguage = "de"\ncountry = "DE"\nname = "land"\n'
                    'start = 2021-04-07\nend = 2021-05-01\n', encoding="utf-8")
    cfg = config.load(land)
    assert cfg["output_dir"] == tmp / "output/wikimedia/de-DE/land" and cfg["cache_dir"] == tmp / "cache/wikimedia/de-DE"
    assert cfg["corrections"].name == "de.csv" and cfg["data"]["download_start"] == date(2021, 1, 1)
    land.write_text(land.read_text(encoding="utf-8").replace("2021-04-07", "2021-04-06"), encoding="utf-8")
    try:
        stage1_data.run(config.load(land))
        raise AssertionError("a start before the first data of a country was accepted")
    except SystemExit as error:
        assert "2021-04-07 or later" in str(error)
    land.write_text(land.read_text(encoding="utf-8").replace('"DE"', '"../x"'), encoding="utf-8")
    try:
        config.load(land)
        raise AssertionError("a wrong country was accepted")
    except ValueError:
        pass

    # Changing settings: everything else stays, and what local.toml has is changed there.
    path.write_text("# mine\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    before = config.load(path)
    for key, text in {("data", "top_n"): "15", ("data", "end"): "2024-04-01", ("text", "top"): 'The "5" ə',
                      ("topics", "colors", "World"): "#000001", ("text", "handle"): "@you",
                      ("bots", "exclude"): '["A_b"]', ("fonts", "title"): "Lora", ("wikimedia", "user_agent"): "x (y)"}.items():
        settings.change(path, text, key)
    after = config.load(path)
    assert (after["data"]["top_n"], after["data"]["end"], after["text"]["top"]) == (15, date(2024, 4, 1), 'The "5" ə')
    assert after["fonts"] == {**before["fonts"], "title": "Lora"} and len(config.FONTS["title"]) > 1
    assert after["bots"]["exclude"] == ["A_b"] and after["topics"]["colors"]["World"] == "#000001"
    # The order of the topics is the order in the video.
    assert list(after["topics"]["colors"]) == list(before["topics"]["colors"])
    assert after["topic_rules"] == before["topic_rules"] and after["video"] == before["video"]
    assert path.read_text(encoding="utf-8").startswith('# mine\nbase = "../languages/en.toml"\n')
    local = (tmp / "local.toml").read_text(encoding="utf-8")
    assert "@you" in local and "x (y)" in local and "@you" not in path.read_text(encoding="utf-8")
    shown = {tuple(s["path"]): s for s in settings.show(path)}
    assert shown["data", "top_n"]["value"] == "15" and shown["text", "handle"]["personal"]
    assert shown["fonts", "text"]["choices"] == config.FONTS["text"] and not shown["data", "top_n"]["choices"]
    assert shown["images", "width"]["note"] == "of the downloaded images (px)" and ("data", "language") not in shown

    # Music is a file of the user, in the project folder or anywhere else.
    assert after["music"] is None
    (tmp / "music").mkdir()
    (tmp / "music/my song.mp3").touch()
    full = str(tmp / "music/my song.mp3")
    for text in ("music/my song.mp3", full, f"'{full}'", full.replace(" ", "\\ ") + " "):  # the last two: dragged
        settings.change(path, text, ("video", "music"))
        assert config.load(path)["music"] == tmp / "music/my song.mp3"
    settings.change(path, "", ("video", "music"))
    assert config.load(path)["music"] is None

    # A wrong value changes nothing.
    saved = path.read_bytes()
    for key, text in [(("data", "top_n"), "many"), (("data", "top_n"), "0"), (("data", "top_n"), "1.5"),
                      (("data", "start"), "2025-01-01"), (("data", "start"), "today"), (("video", "width"), "1000"),
                      (("video", "height"), "1351"), (("video", "music"), "music/none.mp3"), (("text", "months"), '["one"]'), (("text", "title"), "[1, 2]"),
                      (("topics", "fallback"), "No such topic"), (("topics", "colors", "World"), "blue"),
                      (("images", "free"), "['(']"), (("fonts", "text"), "Comic Sans"), (("data", "language"), "az"), (("data", "country"), "DE"),
                      (("data", "nothing"), "1")]:
        try:
            settings.change(path, text, key)
        except ValueError:
            assert path.read_bytes() == saved, key
        else:
            raise AssertionError(f"accepted: {key} = {text}")
    try:
        settings.change(tmp / "config.toml", "9", ("data", "top_n"))
    except ValueError:
        pass
    else:
        raise AssertionError("config.toml was changed")

    # Every language file has all texts, and only topics that have a colour.
    for file in [tmp / "config.toml", *(tmp / "languages").glob("*.toml")]:
        cfg = config.load(file)
        assert {rule["topic"] for rule in cfg["topic_rules"]} <= cfg["topics"]["colors"].keys(), file
        assert len(cfg["text"]["months"]) == 12, file

    cfg["data"]["download_start"] = date(2015, 6, 1)
    try:
        stage1_data.run(cfg)
        raise AssertionError("a start before the first data was accepted")
    except SystemExit as error:
        assert "or later" in str(error)
print("ok")
