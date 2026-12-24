# Wikimost

Makes an animated video of the most read Wikipedia articles over time: a moving map where
each article is as large as its share of the views, with photos, topics, a trend chart and a top 5.

You choose the Wikipedia or the country, the dates, the length and the size.

Wikimost is not affiliated with the Wikimedia Foundation. Wikipedia is its trademark.

![One frame of a video: Azerbaijani Wikipedia in the week of Novruz](docs/example.png)

## Start

You need macOS with [Homebrew](https://brew.sh), or Linux (on Windows: WSL). In the folder of
this project:

```
./make-video.sh
```

It offers to install what is missing and starts an app in the terminal. The app asks a few
questions, downloads the data and the photos, and shows you a sheet of photos and a short test
clip. The full video is made only after you say yes.

Ctrl+C stops it. Everything done so far is kept: start it again and choose the video from the
list, or give its name:

```
./make-video.sh en-2024-01-01-2024-12-31
```

It needs Python 3.11, Node.js 20, Go 1.21 and ffmpeg 5.1, or later versions. Some Linux systems
offer only older ones; the script then says which one to get from its website.

## Good to know

- **Your e-mail.** Wikimedia asks for a contact address, so yours is sent to Wikimedia with
  every request. It is stored only in `local.toml`, which git ignores.
- **Dates.** The data starts on 1 July 2015. The trend needs the 96 days before the video, so the
  first possible start is 5 October 2015.
- **Countries.** You can also show what one country reads: France, Germany, India, Italy, the
  United Kingdom or the United States. Only the articles of its main Wikipedia count. There are
  few countries because Wikimedia hides pages with few readers, about 1,000 views a day or less, and it
  rounds the views. The first possible start is 7 April 2021, and the texts are in English.
- **Time.** Each day of data is one download, and large Wikipedias have many articles to look
  up. The test tells you how long the full video will take.
- **Alphabets.** The fonts have Latin letters only, so the app offers the 224 Wikipedias whose
  name is in Latin letters.
- **Photos.** Only photos with a free licence are used. Most need a credit: publish
  `credits.csv` from the output folder together with your video.

## Change more

A new video has a step "Settings" with the list of all settings. Later, choose "Change settings"
after the test clip, or go on with an earlier video and choose "Change its settings first".
The app lists all settings, checks what you type and saves it in `runs/NAME.toml`, so each video
has its own. Your name and contact go to `local.toml` and count for all videos.

The same without the app:

```
python3 settings.py runs/NAME.toml                    # show all settings
python3 settings.py runs/NAME.toml 15 data top_n      # 15 articles on the map
```

You can also edit `runs/NAME.toml` yourself. The app keeps only the comments at the top of it.
The language, country and name of a video stay as they are; make a new video for another one.
Topic rules are not in the list, edit them in the language file.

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

### Fonts

Choose them in the settings: `fonts · title` for the title and `fonts · text` for everything else.
All are free (SIL Open Font License) and installed with the other packages. To add one, install its
`@fontsource` package and add its name to `FONTS` in `config.py`. `python3 test_stage3.py` then
shows whether its letters fit.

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

The app is in `tui/`, written in Go with [Bubble Tea](https://github.com/charmbracelet/bubbletea).
It only asks, starts the commands above and shows their progress; their full output is in
`runs/NAME.log`.

Tests, all offline: `for t in test_*.py; do python3 $t; done` and `(cd tui && go test .)`

## Licence

The code is under the [MIT licence](LICENSE). Data and photos are not part of this repository;
photos keep the licences of their authors.
