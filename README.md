<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-name-dark.svg">
    <img src="docs/logo-name-light.svg" alt="Wikimost" width="420">
  </picture>
</h1>

**What Wikipedia reads, as a moving map.**<br>
One command turns the page views of a Wikipedia, or of a country, into an animated video.

[![Tests](https://img.shields.io/github/actions/workflow/status/HaciyevAga/wikimost/test.yml?branch=main&label=tests)](https://github.com/HaciyevAga/wikimost/actions/workflows/test.yml)
[![Runs on macOS and Linux](https://img.shields.io/badge/macOS%20%26%20Linux-2F6FDE)](#start)
[![224 Wikipedias](https://img.shields.io/badge/Wikipedias-224-1FA08A?logo=wikipedia)](#good-to-know)
[![Python 3.11 or later](https://img.shields.io/badge/Python-3.11%2B-C99A06?logo=python&logoColor=white)](#start)
[![Node.js 20 or later](https://img.shields.io/badge/Node.js-20%2B-2E9E44?logo=nodedotjs&logoColor=white)](#start)
[![Go 1.21 or later](https://img.shields.io/badge/Go-1.21%2B-1C8CA8?logo=go&logoColor=white)](#start)
[![MIT licence](https://img.shields.io/github/license/HaciyevAga/wikimost?label=licence&color=7B3FB5)](LICENSE)

[Start](#start) · [What you get](#what-you-get) · [Good to know](#good-to-know) · [Guide](#guide) · [How it works](#how-it-works)

</div>

https://github.com/user-attachments/assets/8d2229da-6174-423d-bb4e-88dc676ba1f9

## What you get

- **A map that moves.** Each article is a cell, as large as its share of the views. It grows, shrinks, comes and goes from week to week.
- **Topics in colours.** Politics, film, football, recent deaths and more, found through Wikidata and the categories.
- **Photos** in the cells, only those with a free licence, and a list of the credits. (The video above is drawn without them.)
- **A trend chart and a top 5** below the map, for every day of the video.
- **Your choice** of Wikipedia or country, dates, length, texts, fonts and size: post, story, square or landscape.
- **Your music**, if you want some: name a sound file and it plays under the video.

<table>
  <tr>
    <td width="42%"><img src="docs/example.png" alt="One frame of a video: a map of 25 articles in the colours of their topics, with a trend chart, the topics and the top 5 below."><br><b>The video</b><br>Azerbaijani Wikipedia in the week of Novruz</td>
    <td><img src="docs/app.webp" alt="The app in a terminal: the steps as coloured tiles on the left, the question for the size of the video on the right."><br><b>The app</b><br>It asks, downloads and draws. You make no files by hand.</td>
  </tr>
</table>

## Start

You need macOS with [Homebrew](https://brew.sh), or Linux (on Windows: WSL).

```
git clone https://github.com/HaciyevAga/wikimost.git
cd wikimost
./make-video.sh
```

1. It offers to install what is missing, and starts an app in the terminal.
2. The app asks a few questions, and downloads the data and the photos.
3. It shows you a sheet of photos and a short test clip. The full video is made only after you say yes.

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

## Guide

Click a line to open it.

<details>
<summary><b>Change more settings</b></summary>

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

</details>

<details>
<summary><b>Add a language</b></summary>

Copy `languages/en.toml` to `languages/CODE.toml`, where CODE is the one in the address of that
Wikipedia. Set `language`, translate `[text]` and the topic names, and adapt the `cat:` patterns
to the category names there. The `P31=...` patterns are Wikidata numbers and work everywhere.

</details>

<details>
<summary><b>Correct topics and photos</b></summary>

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

</details>

<details>
<summary><b>Music</b></summary>

Videos have no sound, and no music comes with this project. To add your own, put a sound file in the
folder `music/` (git ignores it) and write `music/song.mp3` in the setting `video · music`. The path of
a file anywhere else works too, and you can drag the file into the terminal instead of typing it.

The music is repeated or cut to the length of the video and fades out at the end; the test clip has it
as well. For another song, change the setting and make the video again: the pictures are kept, so it
is quick.

Use only music you have the rights to. Platforms may mute or block a video with other music.

</details>

<details>
<summary><b>Fonts</b></summary>

Choose them in the settings: `fonts · title` for the title and `fonts · text` for everything else.
All are free (SIL Open Font License) and installed with the other packages. To add one, install its
`@fontsource` package and add its name to `FONTS` in `config.py`. `python3 test_stage3.py` then
shows whether its letters fit.

</details>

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

The video at the top is made by `demo/demo.mjs`; how is at the top of that file. Its lettering is
[ChicagoFLF](https://fontlibrary.org/font/chicagoflf) by Robin Casady, in the public domain.

## Licence

The code is under the [MIT licence](LICENSE). Data and photos are not part of this repository;
photos keep the licences of their authors.

Wikimost is not affiliated with the Wikimedia Foundation. Wikipedia is its trademark.
