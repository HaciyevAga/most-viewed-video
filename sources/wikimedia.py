"""Wikimedia adapter: the 1000 most viewed pages per day, of one Wikipedia or of one country."""
import html
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
       "{lang}.wikipedia/all-access/{day:%Y/%m/%d}")
COUNTRY_URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/top-per-country/"
               "{country}/all-access/{day:%Y/%m/%d}")
ARTICLE_URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
               "{lang}.wikipedia/desktop/user/{title}/daily/{first:%Y%m%d}/{last:%Y%m%d}")
TRIES = 6
FIRST_DAY = date(2015, 7, 1)   # there are no page views before
FIRST_COUNTRY_DAY = date(2021, 1, 1)
# The countries that have enough articles every day, and their Wikipedia. Wikimedia leaves out
# pages with less than about 1000 views a day. The app has the same list in tui/countries.json.
COUNTRIES = {"DE": "de", "FR": "fr", "GB": "en", "IN": "en", "IT": "it", "US": "en"}


def _request(url, cfg, form=None):
    """Return the response body, or None for 404. Retries what may pass."""
    if not cfg["wikimedia"]["user_agent"]:
        raise SystemExit("Wikimedia wants a contact address: run ./make-video.sh, or set "
                         "[wikimedia] user_agent in local.toml")
    request = urllib.request.Request(
        url, headers={"User-Agent": cfg["wikimedia"]["user_agent"]},
        data=urllib.parse.urlencode(form).encode() if form else None)
    for attempt in range(TRIES):
        wait = 2 ** attempt
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code != 429 and error.code < 500:
                raise
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            problem = error
        except (OSError, http.client.HTTPException) as error:
            problem = error
        if attempt < TRIES - 1:
            print(f"{problem}, retrying in {wait} s: {url}", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"{url}: gave up after {TRIES} tries: {problem}")


def first_day(cfg):
    """The first day with data. Refuses a country that is not possible."""
    language, country = cfg["data"]["language"], cfg["data"]["country"]
    if not country:
        return FIRST_DAY
    if COUNTRIES.get(country) != language:
        raise SystemExit(f"There are no views for country {country} with language {language}. Possible are: "
                         + ", ".join(f"{c} with {l}" for c, l in COUNTRIES.items()))
    return FIRST_COUNTRY_DAY


def fetch_day(day, cfg):
    """Return the raw response, or None if Wikimedia has no data for the day."""
    if country := cfg["data"]["country"]:
        return _request(COUNTRY_URL.format(country=country, day=day), cfg)
    return _request(URL.format(lang=cfg["data"]["language"], day=day), cfg)


def parse_day(raw):
    # The API gives titles only, no page ids, so the title is the id.
    # The list of a country has the pages of all projects, and rounded views.
    day = json.loads(raw)["items"][0]
    project = f"{COUNTRIES[day['country']]}.wikipedia" if "country" in day else None
    return [(a["article"], a["article"].replace("_", " "), a["views_ceil"] if project else a["views"])
            for a in day["articles"] if not project or a["project"] == project]


# Stage 2: what the items are.

def _api(host, cfg, **params):
    raw = _request(f"https://{host}.org/w/api.php", cfg,
                   {"format": "json", "formatversion": 2, **params})
    answer = json.loads(raw)
    if "error" in answer:
        raise RuntimeError(f"{host}: {answer['error']}")
    return answer


def resolve(item_ids, cfg):
    """Current identity of up to 50 items: {item_id: {id, title, article}}.

    Redirects are followed. Titles that no longer exist keep their own id.
    "id" is the current item id; "article" is False for the main page, search and
    every other page that is not an article.
    """
    answer = _api(_wiki(cfg), cfg, action="query", redirects=1, meta="siteinfo",
                  titles="|".join(i.replace("|", " ") for i in item_ids))["query"]
    step = {r["from"]: r["to"] for key in ("normalized", "redirects")
            for r in answer.get(key, [])}
    pages = {p["title"]: p for p in answer.get("pages", [])}
    main = answer["general"]["mainpage"]
    found = {}
    for item_id in item_ids:
        title, seen = item_id, set()
        while title in step and title not in seen:
            seen.add(title)
            title = step[title]
        page = pages.get(title, {})
        title = title.replace("_", " ")
        found[item_id] = {
            "id": title.replace(" ", "_"), "title": title,
            "article": page.get("ns") == 0 and title != main,
            "exists": bool(page) and "missing" not in page}
    return found


def renamed(item_id, cfg):
    """Current id of a title that was moved without a redirect, or None."""
    title = item_id
    for _ in range(5):  # a page can be moved more than once
        events = _api(_wiki(cfg), cfg, action="query", list="logevents", letype="move",
                      letitle=title, lelimit=1)["query"]["logevents"]
        if not events:
            return None
        title = events[0]["params"]["target_title"]
        page = _api(_wiki(cfg), cfg, action="query", redirects=1,
                    titles=title)["query"]["pages"][0]
        if "missing" not in page:
            return page["title"].replace(" ", "_") if page["ns"] == 0 else None
    return None


def _wiki(cfg):
    return f"{cfg['data']['language']}.wikipedia"


CLAIMS = ("P31", "P279", "P106", "P641")  # what it is, its kind, occupation, sport


def describe(item_ids, cfg):
    """Facts for up to 50 current ids: {item_id: {about, labels, died}}.

    "labels" are the strings that the topic rules in the config match:
    "P31=Q5" for a Wikidata claim, "cat:..." for a category, "died=1938" (at any
    precision; "died" is set only when the day is known).
    """
    language = cfg["data"]["language"]
    pages, more = {}, {}
    while True:
        answer = _api(_wiki(cfg), cfg, action="query",
                      prop="categories|pageprops", clshow="!hidden", cllimit="max",
                      ppprop="wikibase_item|disambiguation",
                      titles="|".join(item_ids), **more)
        for page in answer["query"]["pages"]:
            entry = pages.setdefault(page["title"].replace(" ", "_"), {"cats": []})
            entry["cats"] += [c["title"].split(":", 1)[1]
                              for c in page.get("categories", [])]
            entry.update(page.get("pageprops", {}))
        more = answer.get("continue")
        if not more:
            break
    qids = sorted({p["wikibase_item"] for p in pages.values() if "wikibase_item" in p})
    entities = _api("www.wikidata", cfg, action="wbgetentities", ids="|".join(qids),
                    props="claims|descriptions", languages=f"{language}|en|tr"
                    )["entities"] if qids else {}
    found = {}
    for item_id in item_ids:
        page = pages.get(item_id, {"cats": []})
        entity = entities.get(page.get("wikibase_item"), {})
        claims = entity.get("claims", {})
        labels = [f"{prop}={value['id']}" for prop in CLAIMS
                  for value in _values(claims, prop)]
        labels += [f"cat:{cat}" for cat in page["cats"]]
        if "disambiguation" in page:
            labels.append("disambiguation")
        # Precision 11 is a full date; a year alone cannot start a 30-day period.
        died = [v["time"][1:11] for v in _values(claims, "P570") if v["precision"] == 11
                and re.match(r"\+\d{4}-", v["time"])]
        labels += [f"died={v['time'][:5].lstrip('+')}" for v in _values(claims, "P570")]
        texts = entity.get("descriptions", {})
        found[item_id] = {
            "about": next((texts[k]["value"] for k in ("en", language, "tr")
                           if k in texts), ""),
            "labels": labels, "died": died[0] if died else None}
    return found


def _values(claims, prop):
    """Values of a claim: the preferred ones if there are any."""
    usable = [c for c in claims.get(prop, []) if c["rank"] != "deprecated"
              and c["mainsnak"]["snaktype"] == "value"]
    best = [c for c in usable if c["rank"] == "preferred"] or usable
    return [c["mainsnak"]["datavalue"]["value"] for c in best]


def desktop_views(item_id, first, last, cfg):
    """{day: desktop views} of one title: scripts nearly always count as desktop."""
    raw = _request(ARTICLE_URL.format(
        lang=cfg["data"]["language"], first=first, last=last,
        title=urllib.parse.quote(item_id, safe="")), cfg)
    return {} if raw is None else {
        f"{t[:4]}-{t[4:6]}-{t[6:8]}": row["views"]
        for row in json.loads(raw)["items"] for t in [row["timestamp"]]}


# Stage 5: images. A name is the name of a file on Wikipedia or Wikimedia Commons.

def _pages(cfg, **params):
    """All pages of a query, also when the answer comes in parts, and {asked: title}."""
    pages, step, more = {}, {}, {}
    while True:
        answer = _api(_wiki(cfg), cfg, action="query", redirects=1, **params, **more)
        query = answer.get("query", {})
        for page in query.get("pages", []):
            pages.setdefault(page["title"], {}).update(page)
        step.update((r["from"], r["to"]) for key in ("normalized", "redirects")
                    for r in query.get(key, []))
        more = answer.get("continue")
        if not more:
            return pages, step


def _follow(title, step):
    seen = set()
    while title in step and title not in seen:
        seen.add(title)
        title = step[title]
    return title


def image_names(item_ids, cfg):
    """Names of the main image of up to 50 items, best first: {item_id: [name, ...]}.

    First the image that the article shows, then the one of Wikidata.
    """
    pages, step = _pages(cfg, prop="pageimages|pageprops", piprop="name", pilimit="max",
                         pilicense="any", ppprop="wikibase_item", titles="|".join(item_ids))
    page_of = {i: pages.get(_follow(i, step), {}) for i in item_ids}
    qids = {i: p.get("pageprops", {}).get("wikibase_item") for i, p in page_of.items()}
    asked = sorted({q for q in qids.values() if q})
    entities = _api("www.wikidata", cfg, action="wbgetentities", ids="|".join(asked),
                    props="claims")["entities"] if asked else {}
    found = {}
    for item_id, page in page_of.items():
        names = [page["pageimage"]] if "pageimage" in page else []
        names += _values(entities.get(qids[item_id], {}).get("claims", {}), "P18")[:1]
        found[item_id] = list(dict.fromkeys(n.replace("_", " ") for n in names))
    return found


def image_info(names, cfg):
    """{name: {url, author, licence, licence_url, link}} for up to 50 images.

    "url" is a version of about [images] width pixels. "licence" is empty when the image
    is marked as not free or has no licence. None: there is no such image.
    """
    pages, step = _pages(
        cfg, prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=cfg["images"]["width"],
        iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist|Attribution|Credit|NonFree",
        titles="|".join(f"File:{name}" for name in names))
    found = {}
    for name in names:
        info = pages.get(_follow(f"File:{name}", step), {}).get("imageinfo", [None])[0]
        if info is None or "url" not in info:
            found[name] = None
            continue
        meta = {k: _plain(v["value"]) for k, v in (info.get("extmetadata") or {}).items()}
        found[name] = {
            "url": info.get("thumburl") or info["url"],
            "author": meta.get("Attribution") or meta.get("Artist") or meta.get("Credit", ""),
            "licence": "" if meta.get("NonFree") else meta.get("LicenseShortName", ""),
            "licence_url": meta.get("LicenseUrl", ""), "link": info["descriptionurl"]}
    return found


def _plain(markup):
    markup = re.sub(r"<(style|script).*?</\1>", "", str(markup), flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", markup)).split())


def fetch_image(url, cfg):
    """The bytes of an image, or None if it is gone."""
    return _request(url, cfg)
