# Wikimost

A configurable animated video of the most viewed items over time.
First use: Azerbaijani Wikipedia (az.wikipedia), 1 Jan 2020 to today.

## Scalability rules

- Settings live in one config file (`config.toml`): source, language, start and
  end date, keyframe step, rolling window, top N, trend length, video size, fps,
  duration, on-screen text and topic list. Hardcode none of these elsewhere.
- Each data source is a separate adapter that outputs the same format:
  `date, item_id, title, views`. Later stages must not depend on Wikimedia.
- Changing the dates downloads only the missing days.
- Keep cache and output separate per source and language, and country (`de-DE`).

- Config files lie on top of each other: `config.toml` (all settings, Azerbaijani), then
  `languages/{language}.toml`, then `runs/{name}.toml` (each names the one below as `base`),
  then `local.toml` (own handle and contact). `config.py` merges them table by table.
- `[data] name` gives a run its own folder `output/{source}/{language}/{name}/`; without it the
  output is directly in `output/{source}/{language}/`. The cache is shared by all runs.

## Open source

- The repository is public material: never commit `local.toml`, `runs/`, `cache/`, `output/`,
  e-mail addresses or photos.
- It must work on macOS and Linux. Python has no required packages; Go is only for the app.
- `./make-video.sh [NAME]` is the one command for users: it installs missing tools after asking
  and builds `tui/` into `.bin/wikimost` (git-ignored), which asks for the settings and runs all
  stages. It stops for the user's approval before the full render.
- Tests: `python3 test_config.py` and `(cd tui && go test .)` (offline).
- CI tests on Ubuntu. GitHub often has no Mac free, so before a merge run all tests on a Mac by hand.

## The app (`tui/`)

- Go with bubbletea, huh, lipgloss and bubbles, all v2. `main.go` has the screens, `settings.go`
  the answers and the files they go to, `steps.go` starts the stages and reads their progress,
  `look.go` has the colours, the tiles and the theme of the questions. Red is only for errors.
- `settings.py` shows and changes any setting of a run for the app: it writes only `runs/NAME.toml`,
  or `local.toml` for what is personal or already there, and undoes what `config.load` refuses.
  New settings appear in the app by themselves; the comment behind them in `config.toml` is their help.
- Before a new video has a name, its settings are changed in `runs/.draft.toml`, which is removed
  afterwards. The changes are kept in the app and made again in the file of the video.
- It holds no logic of the stages. It reads progress from their output: `12/40`, `12 of 40` and
  `Part 2 of 9` (`... done`). Keep such lines in long stages, and flush them.
- All output of a run is also in `runs/NAME.log`.
- `languages.json` has the Wikipedias whose name is in Latin letters, because the fonts have no
  others.
- Countries: `[data] country` with the list `COUNTRIES` in `sources/wikimedia.py`, and the same in
  `tui/countries.json` (a test compares them). Only countries with over 400 articles of their
  Wikipedia on each of 14 sampled days from 2021 to 2026; Canada, Spain and Poland had 100 to 180,
  most others under 100. The texts about a country are written by `save` in `settings.go`, in English.
- Try the screens in a copy of the project folder, in tmux, not where finished videos are.

## Defaults

1080x1350, 30 fps, about 7 minutes, weekly keyframes, 7-day window, top 25,
90-day trend, all on-screen text in Azerbaijani.

## Stack

Python for data, D3 with d3-voronoi-treemap, Playwright, ffmpeg. Go for the app.

## Stages

Each stage saves its output to disk. Do one stage at a time, then stop and report.

1. Data
2. Cleaning and topics
3. Static frame
4. Animation
5. Images and full render

## Stage 1: data

- Run: `python3 stage1_data.py` (optional argument: another config file).
- Test: `python3 test_stage1.py` (offline).
- Wikimedia endpoint: `metrics/pageviews/top/{lang}.wikipedia/all-access/YYYY/MM/DD`, for a country
  `metrics/pageviews/top-per-country/{country}/all-access/YYYY/MM/DD`.
- The User-Agent with a contact address comes from `local.toml`; one request at a time.
- Each day is cached, a rerun resumes, and missing days are logged.
- The download start is computed, never configured:
  `start - trend_days - (window_days - 1)`. The trend's oldest point is itself a
  full rolling window.
- Cache: `cache/{source}/{language}/YYYY-MM-DD.json` (raw responses).
- Output: `output/{source}/{language}/views.csv.gz` and `missing_days.csv`.
- An adapter is `sources/{source}.py` with `fetch_day(day, cfg) -> bytes | None`
  (None = the source has no data for that day), optionally `first_day(cfg)`, and
  `parse_day(raw) -> [(item_id, title, views), ...]`. Caching, resume, logging and
  the output file are shared, in `stage1_data.py`.

## Stage 2: cleaning and topics

- Run: `python3 stage2_clean.py` (optional argument: another config file).
- Test: `python3 test_stage2.py` (offline).

Cleaning rules:

- Remove the main page (all spellings), search, and all non-article pages.
- Merge renamed articles and redirects into one item with the current title.
- Missing days: use the average of the days present in the window x `window_days`.
  Never count a missing day as 0.
- Suspected bot traffic: flag articles with high, flat or sudden views that no
  event explains, and list them with reasons. Exclude only what the user has
  approved, through `[bots] exclude` in the config. Never add to that list
  without the user's approval.
- Adult articles: keep them, but mark them so the title is masked (Po***) and no
  photo is shown.

Topic rules:

- The topics and their colours are the list in `[topics]` in the config.
- Assign topics from Wikidata and categories, then review unclear ones by hand.
- A person is in "Vəfat edənlər" only for `death_days` (30) days after death,
  otherwise in their normal topic. So the topic belongs to an item and a day.
- Manual corrections live in `corrections/{source}/{language}.csv`. Scripts only
  read that file; no rerun may write to it.

Output, in `output/{source}/{language}/`:

- `rolling.csv.gz`: the top N of every day with rank, title (masked if adult), the
  topic on that day and the rolling views.
- `trend.csv.gz`: rolling views of those items for the `trend_days` before each day.
- `review.csv`: every item that was ever in the top N, sorted by views, with its topic,
  why it got it, adult mark, death date, bot flag and merged titles.

How it works:

- Topic rules are `[[topic_rules]]` in the config; the first match decides. An item with
  no rule and no correction is marked `unclear` and gets the fallback topic.
- Corrections columns: `item_id, topic, adult (yes/no), died, merge_into, bot, note`.
  `merge_into` also works on an old title that is now a disambiguation page.
  `bot` starting with "ok" clears a flag; any other text is a flag with its reason.
- Disambiguation pages are not articles (`[cleaning] drop_labels`).
- Lookups are cached in `cache/{source}/{language}/items/`. Delete a file there to ask
  again, for example `pages.json` after new renames.
- An adapter also has `resolve(ids, cfg)`, `renamed(id, cfg)`, `describe(ids, cfg)` and
  `desktop_views(id, first, last, cfg)`; see `sources/wikimedia.py`.

## Stage 3: static frame

- Once: `npm install && npx playwright install chromium-headless-shell`.
- Run: `python3 stage3_frame.py [--config FILE] [DATE ...]`. DATE is `YYYY-MM-DD`,
  `first`, `quietest` or `busiest` (of the keyframes); without a date it draws those three.
- Test: `python3 test_stage3.py` (offline, needs the npm packages).
- Output: `output/{source}/{language}/frames/YYYY-MM-DD.png`.

How it works:

- `stage3_frame.py` reads the stage 2 output and makes the data of a frame, `render.mjs`
  opens `frame.html` in a headless browser, `frame.js` has `draw(data)` and `check()`.
- All on-screen text, separators and the handle are `[text]` in the config; labels below
  `[video] min_text` are hidden.
- The fonts are `[fonts]` in the config; `FONTS` in `config.py` lists the possible ones, each tested on
  real frames. `useFonts()` in `frame.js` loads them before anything is measured.
- The same date must give the same image: fixed seeds, fonts and browser pinned through
  npm. The first seed with all labels shown and areas within 1% wins.
- `check()` runs on every frame. Overlaps, labels outside their cell and letters missing
  from the fonts make the run fail.
- Photos: `drawPhoto()` and `placePhoto()` in `frame.js`, used by stages 3, 4 and 5.

## Stage 4: animation

- Run: `python3 stage4_animation.py` computes the layouts and reports the movement (about
  25 s). `--preview SECONDS [DATE]` also makes a video around a date (default `busiest`),
  `--frames FROM TO` draws only those frames.
- Test: `python3 test_stage4.py` (offline, needs the npm packages).
- Output, in `output/{source}/{language}/animation/`: `preview_DATE.mp4`, `movement.csv`
  (largest movement of every frame) and a folder per version of data and code with
  `timeline.json`, `layouts.json`, `moves.json` and `frames/`. A new version deletes the
  folder of the old one.

How it works:

- `stage4_animation.py` makes the timeline, `animate.mjs` runs the browsers, `animation.js`
  does the rest on top of `frame.js`. `browser.mjs` is shared with stage 3.
- A frame is a function of its number, the timeline and the layouts. Never keep state from
  one frame to the next.
- Layouts are saved at each keyframe and at 13 moments up to the next one, each started
  from the one before with d3-voronoi-map. Between two of them positions and weights are
  interpolated, then the weights are corrected (Newton) until every area matches its views.
- Every topic has a fixed home that pulls it back; the pulls at the top of `animation.js`
  trade calm against round cells.
- Cells are born from and die into corners of the neighbouring cells.
- Views are interpolated between keyframes, so on the days between they are not the exact
  views of that day. The chart uses the exact daily values.
- Line breaks of labels are planned for the whole stay of an article (`planLabels`), size
  and place follow from the cell. Text is tilted by 0.03 degrees, or the browser would snap
  it to whole pixels and slow labels would shake.
- `checkFrame()` runs on every drawn frame and makes the run fail, as in stage 3.

## Stage 5: images and full render

- Images: `python3 stage5_images.py` downloads what is missing and draws a contact sheet of the
  most visible items (`--from RANK` for the next ones). Faces are found by `faces.mjs`
  (face-api in the browser that also draws the frames).
- Video: `python3 stage5_render.py --test` makes one part and estimates the rest; without
  `--test` it makes everything that is not there yet, joins it and checks the file.
- Never start the full render before the user has approved the contact sheet.
- Test: `python3 test_stage5.py` (offline).
- Output, in `output/{source}/{language}/`: `photos.json` (read by stages 3 and 4),
  `credits.csv`, `missing_images.csv`, `contact_sheet_*.png`, `video/`.

How it works:

- An adapter also has `image_names(ids, cfg)`, `image_info(names, cfg)` and
  `fetch_image(url, cfg)`.
- Only licences in `[images] free` are used. Without a free image the cell keeps its plain topic
  colour. Adult items never get an image but a grey checkerboard; the script enforces it.
- Manual choices live in `corrections/{source}/{language}_images.csv`, which scripts only read:
  `item_id, image, focus_x, focus_y, author, licence, link, note`. `image` is another file name of
  the source, `images/NAME` (own file in a folder next to the CSV; needs author, licence and
  link), `none`, or empty to keep the image. `focus_x` and `focus_y` are parts (0 to 1) from the
  top left.
- `placePhoto()` depends on the cell alone, so the picture moves as smoothly as the cell.
- Finished parts are in `animation/{version}/parts/`. Changing data, images or drawing code gives
  a new version, which deletes them. `[video] music` (the user's own file, never one in the repository)
  is added by `join()` and touches no part. `crf` and `part_seconds` are not in the version, so
  `parts/made_with.json` remembers them.

## The video of the README (`demo/`)

- Made by `node demo/demo.mjs`; the commands before it are at the top of that file. `demo.html` has
  the scenes, labels and stickers, in ChicagoFLF. Seconds as arguments make single pictures only.
- It draws the map with `frame.js` and `animation.js`, without photos, as nothing public may have them.
- `screens.json` has real screens of the app (`tmux capture-pane -e`, as HTML). Capture them again when
  the app looks different; `docs/app.webp` is one of them.
- The README plays the MP4. GitHub does that only for a file attached in its editor (up to 10 MB): attach
  the new `readme.mp4` in a comment box, and put the address that appears alone on a line of the README.
- `docs/demo.webp` is the same video as an animated picture, for places that cannot play it. From `readme.mp4`:
  `ffmpeg -i readme.mp4 -vf fps=10,scale=830:-1:flags=lanczos w/%04d.png`, then
  `img2webp -loop 0 -kmin 30 -kmax 120 -d 100 -lossy -q 20 -m 4 w/*.png -o docs/demo.webp`.
