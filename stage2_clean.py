"""Stage 2: clean the daily views, merge renamed items, assign topics.

Usage: python3 stage2_clean.py [config.toml]
"""
import csv
import gzip
import heapq
import importlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

import config
from stage1_data import replace_file

TEXT = {"encoding": "utf-8", "newline": ""}
BATCH = 50


def read_views(path):
    """{day: {item_id: views}}"""
    views = defaultdict(dict)
    with gzip.open(path, "rt", **TEXT) as file:
        for row in csv.DictReader(file):
            views[date.fromisoformat(row["date"])][row["item_id"]] = int(row["views"])
    return dict(views)


def read_corrections(path):
    """{item_id: row}. This file is written by hand: only ever read it."""
    if not path.exists():
        return {}
    with open(path, **TEXT) as file:
        return {row["item_id"]: row for row in csv.DictReader(file)}


def cached(path, keys, fetch, batch=BATCH, usable=lambda key, value: True):
    """Ask fetch only for the keys that the cache file does not have yet."""
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [key for key in keys if key not in known or not usable(key, known[key])]
    save = lambda: replace_file(path, lambda f: json.dump(known, f, ensure_ascii=False),
                                **TEXT)
    path.parent.mkdir(parents=True, exist_ok=True)
    for start in range(0, len(todo), batch):
        known.update(fetch(todo[start:start + batch]))
        if start // batch % 20 == 19:
            save()
            print(f"{path.name}: {start + batch}/{len(todo)}", flush=True)
    if todo:
        save()
    return known


def merge(views, target):
    """Rename every item to target[item_id] and add up; None drops the item."""
    merged = {}
    for day, items in views.items():
        total = Counter()
        for item_id, count in items.items():
            if target[item_id] is not None:
                total[target[item_id]] += count
        merged[day] = total
    return merged


def rolling(views, first, last, window):
    """Yield (day, {item_id: views in the window}) for each day that has data.

    A missing day is never a 0: the average of the days that are present stands in.
    """
    total, present = Counter(), 0
    day = min(views)
    while day <= last:
        if day in views:
            total.update(views[day])
            present += 1
        old = views.get(day - timedelta(days=window))
        if old is not None:
            present -= 1
            for item_id, count in old.items():
                total[item_id] -= count
                if not total[item_id]:
                    del total[item_id]
        if day >= first and present:
            yield day, {i: round(n / present * window) for i, n in total.items()}
        day += timedelta(days=1)


def ranked(values, n):
    """The n highest; equal values are ordered by id, so reruns agree."""
    return heapq.nsmallest(n, values.items(), key=lambda pair: (-pair[1], pair[0]))


def pick_topic(labels, rules):
    """(topic, matching labels) of the first rule that matches, or (None, "").

    A rule matches when each of its patterns is found in some label.
    """
    for rule in rules:
        hits = [next((label for label in labels if re.search(pattern, label)), None)
                for pattern in rule["match"]]
        if None not in hits:
            return rule["topic"], "; ".join(hits)
    return None, ""


def topic_on(day, topic, died, topics):
    """The topic of an item on one day: the death topic lasts death_days days."""
    if died and died <= day < died + timedelta(days=topics["death_days"]):
        return topics["deaths"]
    return topic


def masked(title, adult):
    return title[:adult["keep_letters"]] + adult["mask"]


def desktop_shares(cfg, adapter, raw, aliases, top_days):
    """{item_id: desktop share of the views that put the item in the top N}.

    Measured on the item's most viewed title in those days. Readers in this data are
    mostly on phones, while scripts count as desktop.
    """
    window = range(cfg["data"]["window_days"])
    needed, title_of = {}, {}
    for item_id, days in top_days.items():
        days = {d - timedelta(days=i) for d in days for i in window} & raw.keys()
        title = max(aliases[item_id], key=lambda a: sum(raw[d].get(a, 0) for d in days))
        title_of[item_id] = title
        needed[title] = sorted(d for d in days if title in raw[d])

    def fetch(batch):
        found = {}
        for title in batch:
            days = needed[title]
            got = adapter.desktop_views(title, days[0], days[-1], cfg)
            found[title] = {str(d): got.get(str(d), 0) for d in days}
        return found

    known = cached(cfg["cache_dir"] / "items" / "desktop.json", sorted(needed), fetch,
                   usable=lambda t, got: all(str(d) in got for d in needed[t]))
    return {item_id: sum(known[t][str(d)] for d in needed[t])
            / sum(raw[d][t] for d in needed[t]) for item_id, t in title_of.items()}


def write_csv(path, header, rows):
    opener = gzip.open if path.suffix == ".gz" else open
    replace_file(path, lambda f: csv.writer(f).writerows([header, *rows]),
                 opener, "wt", **TEXT)


def run(cfg, adapter=None):
    data, topics = cfg["data"], cfg["topics"]
    adapter = adapter or importlib.import_module(f"sources.{data['source']}")
    output, items_cache = cfg["output_dir"], cfg["cache_dir"] / "items"
    fixes = read_corrections(cfg["corrections"])
    for item_id, fix in fixes.items():
        if fix["topic"] and fix["topic"] not in topics["colors"]:
            raise ValueError(f"{cfg['corrections']}: {item_id}: "
                             f"unknown topic {fix['topic']}")

    raw = read_views(output / "views.csv.gz")
    totals, peak = Counter(), Counter()
    for items in raw.values():
        totals.update(items)
        peak |= Counter(items)

    # 1. What each title is today: article or not, and its current id.
    pages = cached(items_cache / "pages.json", [i for i, _ in totals.most_common()],
                   lambda batch: adapter.resolve(batch, cfg))
    gone = [i for i in totals if pages[i]["article"] and not pages[i]["exists"]
            and peak[i] >= cfg["cleaning"]["rename_min_views"]]
    moves = cached(items_cache / "moves.json", gone,
                   lambda batch: {i: adapter.renamed(i, cfg) for i in batch})

    target, dropped = {}, Counter()
    for item_id in totals:
        page = pages[item_id]
        # merge_into works on an old title as well as on a current id.
        current = (fixes.get(item_id, {}).get("merge_into") or moves.get(item_id)
                   or page["id"])
        current = fixes.get(current, {}).get("merge_into") or current
        if not page["article"]:
            current, reason = None, "not an article"
        elif current in cfg["bots"]["exclude"]:
            current, reason = None, "excluded as bot traffic"
        if current is None:
            dropped[reason] += 1
        target[item_id] = current
    views = merge(raw, target)
    aliases = defaultdict(list)
    for item_id, _ in totals.most_common():
        if target[item_id]:
            aliases[target[item_id]].append(item_id)

    # 2. The top N of every day, then what those items are. Pages that turn out not to
    # be articles (disambiguation pages) are dropped and the ranking is done again.
    window, last = data["window_days"], data["download_end"]
    while True:
        top = {day: ranked(values, data["top_n"])
               for day, values in rolling(views, data["start"], last, window)}
        top_days = defaultdict(list)
        for day, rows in top.items():
            for item_id, _ in rows:
                top_days[item_id].append(day)
        facts = cached(items_cache / "facts.json", sorted(top_days),
                       lambda batch: adapter.describe(batch, cfg))
        drop = {i for i in top_days for label in facts[i]["labels"]
                for pattern in cfg["cleaning"]["drop_labels"] if re.search(pattern, label)}
        if not drop:
            break
        dropped["a disambiguation page"] += len(drop)
        views = {day: Counter({i: n for i, n in counts.items() if i not in drop})
                 for day, counts in views.items()}
    items = {}
    for item_id, days in top_days.items():
        fact, fix = facts[item_id], fixes.get(item_id, {})
        topic, why = pick_topic(fact["labels"], cfg["topic_rules"])
        unclear = topic is None
        if fix.get("topic"):
            topic, why, unclear = fix["topic"], f"correction: {fix['note']}", False
        adult = any(re.search(p, label) for p in cfg["adult"]["match"]
                    for label in [f"title:{item_id}", *fact["labels"]])
        adult = {"yes": True, "no": False}.get(fix.get("adult"), adult)
        died = fix.get("died") or fact["died"]
        title = item_id.replace("_", " ")
        items[item_id] = {
            "title": title, "display_title": masked(title, cfg["adult"]) if adult else title,
            "topic": topic or topics["fallback"], "unclear": unclear, "why": why,
            "adult": adult, "died": date.fromisoformat(died) if died else None}

    # 3. Suspected bots. A reviewed "ok: ..." in the corrections clears a flag, any
    # other text there raises one. Flagged items stay in until the config excludes them.
    shares = desktop_shares(cfg, adapter, raw, aliases, top_days)
    for item_id, item in items.items():
        note = fixes.get(item_id, {}).get("bot", "")
        item["desktop"] = f"{shares[item_id]:.2f}"
        low, high = cfg["bots"]["desktop_share"]
        item["bot"] = note or ("" if low < shares[item_id] < high else "not reviewed")

    # 4. Output.
    write_csv(output / "rolling.csv.gz",
              ["date", "rank", "item_id", "title", "topic", "views"],
              ([day, rank, i, items[i]["display_title"],
                topic_on(day, items[i]["topic"], items[i]["died"], topics), count]
               for day, rows in top.items() for rank, (i, count) in enumerate(rows, 1)))

    # The trend line of an item that is shown on a day reaches back trend_days.
    trend_days = {i: {d - timedelta(days=n) for d in days
                      for n in range(data["trend_days"] + 1)}
                  for i, days in top_days.items()}
    first = data["start"] - timedelta(days=data["trend_days"])
    write_csv(output / "trend.csv.gz", ["date", "item_id", "views"],
              ([day, i, values.get(i, 0)]
               for day, values in rolling(views, first, last, window)
               for i in sorted(items) if day in trend_days[i]))

    clean_totals = Counter()
    for counts in views.values():
        clean_totals.update({i: counts[i] for i in counts.keys() & items.keys()})
    best = {i: min((rank, day) for day in days
                   for rank, (j, _) in enumerate(top[day], 1) if j == i)
            for i, days in top_days.items()}
    columns = ["title", "display_title", "topic", "unclear", "why", "adult", "died",
               "desktop", "bot"]
    write_csv(output / "review.csv",
              ["item_id", "total_views", "days_in_top", "best_rank", "best_day",
               *columns, "about", "merged_from"],
              ([i, total, len(top_days[i]), *best[i], *(items[i][c] for c in columns),
                facts[i]["about"], " | ".join(a for a in aliases[i] if a != i)]
               for i, total in clean_totals.most_common()))

    shown = Counter(item["topic"] for item in items.values())
    print(f"{len(totals)} titles, "
          + ", ".join(f"{n} {reason}" for reason, n in dropped.items())
          + f", {len(aliases)} items after merging")
    print(f"{len(top)} days, {len(items)} items in the top {data['top_n']}: "
          + ", ".join(f"{topic} {shown[topic]}" for topic in topics["colors"]))
    print(f"{sum(i['unclear'] for i in items.values())} without a topic, "
          f"{sum(i['adult'] for i in items.values())} adult, "
          f"{sum(i['bot'] != '' and not i['bot'].startswith('ok') for i in items.values())}"
          f" flagged as bots -> {output}")


if __name__ == "__main__":
    run(config.load(*sys.argv[1:2]))
