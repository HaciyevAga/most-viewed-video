# Most viewed over time

Makes an animated video of the most read Wikipedia articles over time: a moving map where
each article is as large as its share of the views, with photos, topics, a trend chart and a top 5.

You choose the Wikipedia, the dates, the length and the size.

![One frame of a video: Azerbaijani Wikipedia in the week of Novruz](docs/example.png)

## Start

You need macOS or Linux (on Windows: WSL), and:

- Python 3.11 or later
- Node.js 20 or later
- ffmpeg 5.1 or later

| System | Install |
|---|---|
| macOS | `brew install python node ffmpeg` |
| Debian, Ubuntu | `sudo apt install python3 nodejs npm ffmpeg` |

Then, in the folder of this project:

```
python3 make_video.py
```

It asks a few questions, installs the npm packages and a small browser, downloads the data and
the photos, and shows you a sheet of photos and a short test. The full video is made only
after you say yes.

Everything done so far is kept. After a stop or an error, go on with the name of the video:

```
python3 make_video.py en-2024-01-01-2024-12-31
```

### Linux

- If the browser does not start: `npx playwright install-deps chromium-headless-shell`
- To crop photos around faces, install OpenCV (in a virtual environment if your system asks
  for one): `pip install -r requirements-linux.txt`. Without it, photos are cropped to their
  upper middle. macOS finds faces by itself.

## Good to know

- **Your e-mail.** Wikimedia asks for a contact address, so yours is sent to Wikimedia with
  every request. It is stored only in `local.toml`, which git ignores.
- **Dates.** The data starts on 1 July 2015. The trend needs the 96 days before the video, so the
  first possible start is 5 October 2015.
- **Time.** Each day of data is one download, and large Wikipedias have many articles to look
  up. The test tells you how long the full video will take.
- **Alphabets.** The fonts have Latin letters only. With other alphabets the run stops at the
  first frame and names the missing letters.
- **Photos.** Only photos with a free licence are used. Most need a credit: publish
  `credits.csv` from the output folder together with your video.

## Change more

`make_video.py` writes your answers to `runs/NAME.toml`. Any setting of `config.toml` can be
added there, for example:

```toml
[data]
top_n = 15          # articles on the map
keyframe_days = 7   # days from one ranking to the next
window_days = 7     # views are added up over this many days
```

Widths below 1080 are not supported, because the texts would overlap.

| File | What it is for |
|---|---|
| `config.toml` | all settings, with the values for Azerbaijani |
| `languages/en.toml` | texts, topics and topic rules for English |
| `runs/NAME.toml` | one video |
| `local.toml` | your handle and contact address |

### Add a language

Copy `languages/en.toml` to `languages/CODE.toml`, where CODE is the one in the address of that
Wikipedia. Set `language`, translate `[text]` and the topic names, and adapt the `cat:` patterns
to the category names there. The `P31=...` patterns are Wikidata numbers and work everywhere.

### Correct topics and photos

These files are written by hand; the scripts only read them.

`corrections/wikimedia/CODE.csv` corrects articles. `review.csv` in the output folder lists all of
them with their topic and the reason for it.

```
item_id,topic,adult,died,merge_into,bot,note
Some_article,History,,,,,why
```

`corrections/wikimedia/CODE_images.csv` corrects photos. `image` is another file name on
Wikimedia Commons, `none` for no photo, or empty to keep it. `focus_x` and `focus_y` (0 to 1, from
the top left) say what must stay visible.

```
item_id,image,focus_x,focus_y,author,licence,link,note
Some_article,Better photo.jpg,0.5,0.2,,,,why
```

## How it works

Each stage saves its result, so you can also run them one by one with a config file.

| Stage | Command |
|---|---|
| Download | `python3 stage1_data.py runs/NAME.toml` |
| Clean up, find topics | `python3 stage2_clean.py runs/NAME.toml` |
| Single pictures | `python3 stage3_frame.py --config runs/NAME.toml 2024-05-01` |
| Animation preview | `python3 stage4_animation.py --config runs/NAME.toml --preview 10` |
| Photos | `python3 stage5_images.py --config runs/NAME.toml` |
| Video | `python3 stage5_render.py --config runs/NAME.toml` |

Another source of data is one file in `sources/`; `sources/wikimedia.py` shows what it must offer.

Tests, all offline: `for t in test_*.py; do python3 $t; done`

## Licence

The code is under the [MIT licence](LICENSE). Data and photos are not part of this repository;
photos keep the licences of their authors.
