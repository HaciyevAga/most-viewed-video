"""Offline check of stage 1: python3 test_stage1.py"""
import csv
import gzip
import json
import shutil
import tempfile
from datetime import date
from pathlib import Path

import config
import stage1_data
from sources import wikimedia

HERE = Path(__file__).parent


class FakeAdapter:
    """Same functions as a real adapter; records which days are requested."""
    def __init__(self, gaps=(), crash_on=None):
        self.asked, self.gaps, self.crash_on = [], gaps, crash_on

    def fetch_day(self, day, cfg):
        if day == self.crash_on:
            raise RuntimeError("network down")
        self.asked.append(day)
        return None if day in self.gaps else json.dumps([["a_b", "a b", day.day]]).encode()

    def parse_day(self, raw):
        return json.loads(raw)


def read_views(cfg):
    with gzip.open(cfg["output_dir"] / "views.csv.gz", "rt", encoding="utf-8") as file:
        return list(csv.reader(file))


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "config.toml"
    shutil.copy(HERE / "config.toml", path)
    today = date(2020, 1, 10)
    cfg = config.load(path, today)
    data = cfg["data"]

    # 90-day trend + 7-day window before 1 Jan 2020; today itself is excluded.
    assert data["download_start"] == date(2019, 9, 27)
    assert data["download_end"] == date(2020, 1, 9)
    assert cfg["cache_dir"].parts[-3:] == ("cache", "wikimedia", "az")

    # An interrupted run resumes at the day where it stopped.
    gap, crash = date(2019, 10, 1), date(2019, 12, 1)
    first = FakeAdapter([gap], crash)
    try:
        stage1_data.run(cfg, first)
        raise AssertionError("the crash was swallowed")
    except RuntimeError:
        pass
    second = FakeAdapter([gap])
    stage1_data.run(cfg, second)
    assert second.asked == [gap] + [d for d in second.asked if d >= crash]
    assert len(set(first.asked + second.asked)) == 105

    # The missing day is logged and left out of the output.
    log = (cfg["output_dir"] / "missing_days.csv").read_text().split()
    assert log == ["date", "2019-10-01"]
    rows = read_views(cfg)
    assert rows[0] == ["date", "item_id", "title", "views"]
    assert rows[1] == ["2019-09-27", "a_b", "a b", "27"] and len(rows) == 1 + 104

    # Moving the end date asks only for the new days (and the missing one).
    third = FakeAdapter([gap])
    stage1_data.run(config.load(path, date(2020, 1, 13)), third)
    assert third.asked == [gap, date(2020, 1, 10), date(2020, 1, 11), date(2020, 1, 12)]

raw = '{"items":[{"articles":[{"article":"Yeni_il_bayramı","views":1339,"rank":3}]}]}'
assert wikimedia.parse_day(raw) == [("Yeni_il_bayramı", "Yeni il bayramı", 1339)]

# A country: only the articles of its Wikipedia, with the rounded views.
raw = json.dumps({"items": [{"country": "DE", "articles": [
    {"article": "Bad_Homburg", "project": "de.wikipedia", "views_ceil": 1300, "rank": 1},
    {"article": "Main_Page", "project": "en.wikipedia", "views_ceil": 1200, "rank": 2}]}]})
assert wikimedia.parse_day(raw) == [("Bad_Homburg", "Bad Homburg", 1300)]
raw = json.dumps({"items": [{"project": "de.wikipedia", "articles": [{"article": "A", "views": 7, "rank": 1}]}]})
assert wikimedia.parse_day(raw) == [("A", "A", 7)]
asked = []
real, wikimedia._request = wikimedia._request, lambda url, cfg, form=None: asked.append(url)
for country in ("DE", ""):
    wikimedia.fetch_day(date(2024, 1, 2), {"data": {"language": "de", "country": country}})
wikimedia._request = real
assert asked[0].endswith("/top-per-country/DE/all-access/2024/01/02"), asked
assert asked[1].endswith("/top/de.wikipedia/all-access/2024/01/02"), asked
assert wikimedia.first_day({"data": {"language": "de", "country": "DE"}}) == date(2021, 1, 1)
assert wikimedia.first_day({"data": {"language": "de", "country": ""}}) == date(2015, 7, 1)
for language, country in (("az", "AZ"), ("en", "DE")):
    try:
        wikimedia.first_day({"data": {"language": language, "country": country}})
        raise AssertionError(f"{country} in {language} was accepted")
    except SystemExit as error:
        assert country in str(error)
print("ok")
