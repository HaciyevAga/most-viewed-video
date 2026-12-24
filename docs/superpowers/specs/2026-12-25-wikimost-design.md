# Wikimost: new name, new look, videos of a country

## Why

The old name, "Most viewed over time", says nothing about Wikipedia. The app looks like a plain
form, although the videos it makes are bold and colourful. And people want to see what one
country reads, not only what one language reads.

## Goals

1. The project is called **Wikimost** everywhere a user sees a name.
2. The app has look D: steps as coloured tiles on the left, one thing at a time on the right.
3. A video can show a **country** instead of a language, for the few countries with enough data.

Not goals: a change to the videos themselves, more alphabets, the large privacy-safe dataset of
Wikimedia, all languages of a country in one video.

It has failed if an earlier video, its cache or `local.toml` stops working, or if the app cannot
be used in a small window or without colours.

The three parts are built and committed in this order. Each one works without the next.

## 1. Name

- Changes: title in the app and of its window, README, CLAUDE.md, `.bin/wikimost`, the Go module
  and the name sent to Wikimedia for new users (`wikimost/0.1`).
- Stays: `./make-video.sh`, `package.json` (a change of `package-lock.json` would make all videos
  be drawn again), the folders, and the contact line already saved in `local.toml`.
- The README says that Wikimost is not affiliated with the Wikimedia Foundation.
- The GitHub repository is renamed to `wikimost` only after the owner says yes to that step.

## 2. Look

Drawings: "Wikimost app looks", look D.

    WIKIMOST ■■■■■■
    ┌──────────────┐
    │ ✔ What       │   Which country?
    │ a country    │
    │ Where        │   Germany          German Wikipedia
    │ choosing     │   France           French Wikipedia
    │ Time         │   ...
    │ Size         │
    │ Speed        │   Few countries: Wikimedia hides pages
    │ Name, start  │   with few readers. Counts are rounded.
    └──────────────┘
    ↑↓ move   enter choose   shift+tab back   ctrl+c quit

- **Questions.** Left: What, Where, Time, Size, Speed, Name and start. An answered step has its
  colour, a ✔ and the answer; the open one is bright; later ones are grey. Right: the question.
- **Settings** is a step between Speed and Name and start (asked for after the first version): the
  full list next to the tiles, with "Done, go on" as its first line. No question comes before it. Going back keeps the changes; another language drops them.
- **Work.** Left: the real steps with the time each took. Right: a tile that fills with colour from
  left to right, with a large percentage, the time left and the last line of output. A step
  without a known length shows the spinner and the time so far instead of a percentage.
- **Other screens** (going on with an earlier video, e-mail, settings, review, finished, failed)
  use the same frame, colours and key line. An error keeps its full text.
- Colours are the topic colours of the videos. Text on a tile is black or white, whichever is
  easier to read. Grey tiles and quiet text have a version for light terminals.
- **Small windows.** Under 80 columns, or too low for the tiles, the left side goes and the steps
  become the plain list of today.
- **Without colours** the marks (✔ done, ● running, · later) still tell the state.
- No new dependency: lipgloss draws the tiles and huh keeps asking the questions, with a theme.

## 3. Countries

The first question becomes "What should the video show?": a language (224 Wikipedias, readers
everywhere) or a country (6 countries, readers there only).

| Country | Wikipedia | Fewest articles in a day, of 14 days from 2021 to 2026 |
|---|---|---|
| United Kingdom | English | 980 |
| United States | English | 923 |
| India | English | 805 |
| Germany | German | 719 |
| France | French | 475 |
| Italy | Italian | 438 |

(1 January 2021 has no data for Germany and India, so it is not counted for them.) Canada (176),
Spain (128) and Poland (101) are left out: their trend charts would drop to zero too often. Japan
has the data, but the fonts lack its letters. Azerbaijan and Turkey have no data in this list.

- Data: `metrics/pageviews/top-per-country/{country}/all-access/YYYY/MM/DD`. Only articles of the
  country's main Wikipedia are used. Views are rounded up by Wikimedia (`views_ceil`), and
  pages with about 1,000 views a day or fewer are not in it.
- Start: the data begins on 1 January 2021, so the first video can start on 7 April 2021. The app
  offers only possible dates. Single missing days are averaged, as today.
- Setting: `[data] country = ""`, for example `"DE"`. It is chosen with the video and cannot be
  changed later, like the language. An unknown country, or one with the wrong language, is refused.
- The list of countries is in `sources/wikimedia.py`; the app has its copy next to
  `languages.json`, and a test compares the two. A new country is one line in each.
- Folders: `cache/wikimedia/de-DE/` and `output/wikimedia/de-DE/`, so nothing mixes with the
  videos of a language. The name of the video file has `de-DE` too.
- Corrections of a language count for its countries too.
- On screen: "Most read articles in Germany, {date}". The note says: German Wikipedia only,
  readers in Germany, counts rounded. The text is English.
- The disclosure in the app: "Few countries: Wikimedia hides pages with few readers. View counts
  are rounded."

## Approaches

- **Data.** Chosen: the daily top list per country. The privacy-safe dataset covers about 36
  countries, but one year of video needs 7 to 11 GB of downloads and a new adapter.
- **Look.** Chosen: D, the clear layout of C with the colours of A. A (tiles in
  a free arrangement) is harder to follow and needs a large window; B (like an article) is calm but
  plain; C (boxes and lines) looks like many other apps.
- **Country in the code.** Chosen: a setting of the existing adapter, because everything after the
  download is the same. A second adapter would copy almost all of it.

## Tests

- Python: reading a country response (other projects left out, rounded views), folders with and
  without a country, refusal of a wrong country, first possible day.
- Go: saved settings of a country video, the first possible dates, the two lists being equal, each
  screen at 60x20, 80x24 and 120x40 without a line that is too long, and without colours.
- By hand: the app in tmux in a copy of the project, and one short Germany video up to the test
  clip, looked at before the work is called finished.
- All existing tests, on this Mac.

## Left to the builder

Exact spacing, which colour each step has, and the wording of short labels.
