"""Offline check of the questions and of config files on top of each other: python3 test_make_video.py"""
import builtins
import shutil
import tempfile
from datetime import date
from pathlib import Path

import config
import make_video
import stage1_data

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp).resolve()
    shutil.copy(make_video.HERE / "config.toml", tmp)
    shutil.copytree(make_video.HERE / "languages", tmp / "languages")
    make_video.HERE, make_video.RUNS, make_video.LOCAL = tmp, tmp / "runs", tmp / "local.toml"

    def answers(*given):
        left = list(given)
        builtins.input = lambda question: left.pop(0)
        return left

    left = answers("no mail", "me@example.com", '@"me"')
    make_video.ask_person()
    assert not left
    left = answers("fr", "French", "2010-01-01", "2024-01-01", "2024-01-05", "2024-03-01", "2", "30", "4", "../x", "one")
    path = make_video.ask_run()
    assert not left

    cfg = config.load(path)
    assert cfg["text"]["handle"] == '@"me"' and "me@example.com" in cfg["wikimedia"]["user_agent"]
    assert (cfg["data"]["start"], cfg["data"]["end"]) == (date(2024, 1, 1), date(2024, 3, 1))
    assert (cfg["video"]["width"], cfg["video"]["duration_seconds"], cfg["video"]["fps"]) == (1920, 30, 30)
    assert cfg["text"]["title"][1] == "French Wikipedia, {date}" and cfg["text"]["top"] == "Top 5 articles"
    # Two videos never share an output folder, but they share the downloads.
    assert cfg["output_dir"] == tmp / "output/wikimedia/fr/one" and cfg["cache_dir"] == tmp / "cache/wikimedia/fr"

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
