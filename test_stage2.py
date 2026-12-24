"""Offline check of stage 2: python3 test_stage2.py"""
import csv
import gzip
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

import config
import stage2_clean as stage2

HERE = Path(__file__).parent
D = date.fromisoformat

# Rolling: 3 present days of 7 with 10 each is 70, not 30.
days = {D("2020-01-01"): {"a": 10}, D("2020-01-04"): {"a": 10}, D("2020-01-07"): {"a": 10}}
result = dict(stage2.rolling(days, D("2020-01-01"), D("2020-01-20"), 7))
assert result[D("2020-01-07")] == {"a": 70}
assert result[D("2020-01-02")] == {"a": 70}      # one day present, times 7
assert result[D("2020-01-08")] == {"a": 70}      # 1 Jan has left the window
assert max(result) == D("2020-01-13")            # no day present: no value, not a 0
# A present day without the item does count.
days[D("2020-01-05")] = {"b": 4}
assert dict(stage2.rolling(days, D("2020-01-07"), D("2020-01-07"), 7)) == {
    D("2020-01-07"): {"a": 52, "b": 7}}

# The death topic lasts exactly death_days days, then the normal topic returns.
topics = {"deaths": "X", "death_days": 30}
died = D("2022-03-10")
assert [stage2.topic_on(died + timedelta(days=n), "T", died, topics)
        for n in (-1, 0, 29, 30)] == ["T", "X", "X", "T"]
assert stage2.topic_on(died, "T", None, topics) == "T"


class FakeAdapter:
    def resolve(self, ids, cfg):
        current = {"Old": "New", "main page": "Main_Page"}
        return {i: {"id": current.get(i, i), "title": i, "exists": i != "Gone",
                    "article": current.get(i, i) not in ("Main_Page", "Special:Search")}
                for i in ids}

    def renamed(self, item_id, cfg):
        return "New"

    def describe(self, ids, cfg):
        assert not {"Old", "Gone", "Main_Page"} & set(ids)
        labels = {"New": ["P31=Q5", "P106=Q937857"], "Porn": ["cat:Pornoqrafiya"],
                  "Hub": ["disambiguation"]}
        return {i: {"about": "", "labels": labels.get(i, []),
                    "died": "2020-01-05" if i == "New" else None} for i in ids}

    def desktop_views(self, item_id, first, last, cfg):
        return {str(first + timedelta(days=n)): 40 if item_id == "Bot" else 2
                for n in range((last - first).days + 1)}


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "config.toml"
    shutil.copy(HERE / "config.toml", path)
    cfg = config.load(path, D("2020-02-20"))
    cfg["output_dir"].mkdir(parents=True)
    with gzip.open(cfg["output_dir"] / "views.csv.gz", "wt", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["date", "item_id", "title", "views"])
        for n in range((data := cfg["data"])["download_end"].toordinal()
                       - data["download_start"].toordinal() + 1):
            for item, views in (("Main_Page", 900), ("main page", 5), ("Special:Search", 9),
                                ("Old", 100), ("New", 100), ("Gone", 100), ("Porn", 50),
                                ("Bot", 40), ("Wrong", 20), ("Renamed", 10), ("Banned", 500), ("Hub", 60)):
                writer.writerow([data["download_start"] + timedelta(days=n), item, item, views])

    corrections = cfg["corrections"]
    corrections.parent.mkdir(parents=True)
    corrections.write_text("item_id,topic,adult,died,merge_into,bot,note\n"
                           "Wrong,Tarix,,,,,by hand\n"
                           "Renamed,,,,Wrong,,old title is a disambiguation page\n", encoding="utf-8")
    before = corrections.read_bytes()
    cfg["bots"]["exclude"] = ["Banned"]
    stage2.run(cfg, FakeAdapter())

    with gzip.open(cfg["output_dir"] / "rolling.csv.gz", "rt", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    first = [r for r in rows if r["date"] == "2020-01-01"]
    assert [(r["item_id"], r["views"]) for r in first] == [
        ("New", "2100"), ("Porn", "350"), ("Bot", "280"), ("Wrong", "210")]
    assert first[1]["title"] == "Po***" and first[3]["topic"] == "Tarix"
    on = {r["date"]: r["topic"] for r in rows if r["item_id"] == "New"}
    assert (on["2020-01-04"], on["2020-01-05"], on["2020-02-03"], on["2020-02-04"]) == (
        "Futbol", "Vəfat edənlər", "Vəfat edənlər", "Futbol")

    with open(cfg["output_dir"] / "review.csv", encoding="utf-8") as file:
        review = {r["item_id"]: r for r in csv.DictReader(file)}
    assert list(review) == ["New", "Porn", "Bot", "Wrong"]
    assert review["New"]["merged_from"] == "Old | Gone"
    assert review["Bot"]["bot"] == "not reviewed" and review["Porn"]["bot"] == ""
    assert corrections.read_bytes() == before
print("ok")
