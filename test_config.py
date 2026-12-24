"""Offline check of config files on top of each other: python3 test_config.py
What the app writes is checked by its own tests: cd tui && go test"""
import shutil
import tempfile
from datetime import date
from pathlib import Path

import config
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
