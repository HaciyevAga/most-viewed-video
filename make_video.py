"""Make a video, from a few questions to the finished file.

Usage: python3 make_video.py          asks for the settings of a new video
       python3 make_video.py NAME     goes on with an earlier one (runs/NAME.toml)
Every step keeps its results, so after a stop or an error just run it again with the NAME.
"""
import json
import re
import shutil
import subprocess
import sys
import tomllib
import webbrowser
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import config
from sources.wikimedia import FIRST_DAY

HERE = Path(__file__).resolve().parent
RUNS, LOCAL = HERE / "runs", HERE / "local.toml"
SIZES = {"1": (1080, 1350, "portrait post"), "2": (1080, 1920, "story, Reels, TikTok, Shorts"),
         "3": (1080, 1080, "square"), "4": (1920, 1080, "landscape, YouTube")}
SECONDS_A_WEEK = 1.15       # a calm speed: 7 minutes for 7 years


def ask(question, default="", parse=str):
    """Ask until parse accepts the answer; parse raises ValueError with the reason."""
    while True:
        answer = input(f"{question}{f' [{default}]' if default else ''}: ").strip() or str(default)
        try:
            return parse(answer)
        except ValueError as error:
            print(f"  {error}")


def matching(pattern, hint):
    def parse(answer):
        if not re.fullmatch(pattern, answer):
            raise ValueError(hint)
        return answer
    return parse


def day_between(first, last):
    def parse(answer):
        try:
            day = date.fromisoformat(answer)
        except ValueError:
            raise ValueError("Write a date as 2024-12-31") from None
        if not first <= day <= last:
            raise ValueError(f"Choose a day from {first} to {last}")
        return day
    return parse


def seconds(answer):
    if not answer.isdigit() or not 5 <= int(answer) <= 3600:
        raise ValueError("Write a number of seconds from 5 to 3600")
    return int(answer)


def toml(tables):
    """The few kinds of values used here look the same in JSON and TOML, except dates."""
    value = lambda v: str(v) if isinstance(v, date) else json.dumps(v, ensure_ascii=False)
    return "\n".join(f"[{name}]\n" + "".join(f"{k} = {value(v)}\n" for k, v in table.items())
                     for name, table in tables.items())


def ask_person():
    print("\nFirst time here: two questions about you. The answers stay in local.toml on this computer.")
    print("Wikimedia asks everyone who downloads data for a contact address and gets it with each request.")
    mail = ask("Your e-mail", parse=matching(r"[^\s@()\"]+@[^\s@()\"]+\.[^\s@()\"]+", "That is not an e-mail address"))
    handle = ask("Name or handle to show in the corner of the video (empty for none)")
    LOCAL.write_text("# Personal settings, on top of every config. Not in git.\n" + toml(
        {"text": {"handle": handle}, "wikimedia": {"user_agent": f"most-viewed-video/0.1 ({mail})"}}), encoding="utf-8")


def ask_run():
    """Ask for the settings of a new video and return its config file."""
    def new_name(answer):
        matching(r"[\w-]+", "Use only letters, digits, - and _")(answer)
        if (RUNS / f"{answer}.toml").exists():
            raise ValueError(f"There is one with this name; go on with it: python3 make_video.py {answer}")
        return answer

    print("\nThe new video. Enter takes the value in brackets.")
    language = ask("Wikipedia language code (en, az, tr, de, ...)", "en",
                   matching(r"[a-z]{2,}(-[a-z]+)*", "Write a code such as en"))
    base = {"az": "config.toml"}.get(language, f"languages/{language}.toml")
    text = {}
    if not (HERE / base).exists():
        base = "languages/en.toml"
        print(f"  There is no languages/{language}.toml, so the text on screen will be English and more\n"
              f"  articles will end up in the topic \"Other\". See the README to add a language.")
        text = {"title": ["Most read articles on",
                          f"{ask('Name of this language in English', language)} Wikipedia, {{date}}"]}
    below = config.load(HERE / base)["data"]
    step, lead = below["keyframe_days"], below["trend_days"] + below["window_days"] - 1
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = ask("First day", yesterday - timedelta(days=364),
                day_between(FIRST_DAY + timedelta(days=lead), yesterday - timedelta(days=2 * step)))
    end = ask("Last day", yesterday, day_between(start + timedelta(days=2 * step), yesterday))
    weeks = (end - start).days / 7
    length = ask("Length in seconds (shorter is faster)", max(20, round(weeks * SECONDS_A_WEEK)), seconds)
    for key, (width, height, use) in SIZES.items():
        print(f"  {key}. {width}x{height}  {use}")
    width, height, _ = SIZES[ask("Size", "1", matching("[1-4]", "Choose 1 to 4"))]
    name = ask("Name of this video", f"{language}-{start}-{end}", new_name)

    RUNS.mkdir(exist_ok=True)
    path = RUNS / f"{name}.toml"
    tables = {"data": {"language": language, "name": name, "start": start, "end": end},
              "video": {"width": width, "height": height, "duration_seconds": length}}
    path.write_text(f'# Any setting of config.toml can be added here.\nbase = "../{base}"\n\n'
                    + toml(tables | ({"text": text} if text else {})), encoding="utf-8")
    print(f"Settings -> {path}")
    return path


def command(*args, **options):
    # Without input: ffmpeg would take key presses, and a "q" would stop it.
    return subprocess.run(args, cwd=HERE, stdin=subprocess.DEVNULL, **options)


def check_tools():
    """Stop with an explanation if something must be installed; install the npm packages."""
    missing = [tool for tool in ("node", "npm", "ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"Please install first: {', '.join(missing)}\n  macOS:         brew install node ffmpeg\n"
                         "  Debian/Ubuntu: sudo apt install nodejs npm ffmpeg\n  Fedora:        sudo dnf install nodejs ffmpeg")
    if "-fps_mode" not in command("ffmpeg", "-v", "quiet", "-h", "long", capture_output=True, text=True).stdout:
        raise SystemExit("Your ffmpeg is too old: version 5.1 or later is needed")
    if not (HERE / "node_modules" / "playwright").exists():
        command("npm", "ci", check=True)
    # Does nothing if the browser is there already.
    command("npx", "playwright", "install", "chromium-headless-shell", check=True)
    if sys.platform != "darwin":
        import focus
        if focus.cv2 is None:
            print("Note: without OpenCV photos are cropped without looking for faces. To add it:\n"
                  "  pip install -r requirements-linux.txt")


def stage(script, *args):
    print(f"\n=== {script} {' '.join(map(str, args))}", flush=True)
    if command(sys.executable, HERE / script, *args).returncode:
        hint = ("\nIf the browser did not start: npx playwright install-deps chromium-headless-shell"
                if script.startswith("stage3") and sys.platform != "darwin" else "")
        raise SystemExit(f"{script} stopped, see above.{hint}")


def make(path):
    cfg = config.load(path)
    output, again = cfg["output_dir"], f"python3 make_video.py {path.stem}"
    print(f"To stop: Ctrl+C. To go on later: {again}")
    stage("stage1_data.py", path)
    stage("stage2_clean.py", path)
    stage("stage3_frame.py", "--config", path)      # finds problems with text early
    stage("stage5_images.py", "--config", path)
    stage("stage5_render.py", "--config", path, "--test")

    sheet = next(output.glob("contact_sheet_1-*.png"))
    webbrowser.open(sheet.as_uri())
    print(f"\nPlease look at these before the full video is made:\n  Photos:  {sheet}\n"
          f"  Test:    {output / 'video' / 'test.mp4'}\n  Topics:  {output / 'review.csv'}\n"
          f"To change a photo: {cfg['image_corrections']}\nTo change a topic: {cfg['corrections']}\n"
          f"(both are explained in the README), then run: {again}")
    if ask("Make the full video now? (y/n)", "n").lower() not in ("y", "yes"):
        return
    stage("stage5_render.py", "--config", path)
    print(f"\nDone. The video is in {output / 'video'}\nMost photos need a credit to their author: "
          f"publish {output / 'credits.csv'} together with the video.")


def main():
    if len(sys.argv) > 2 or sys.argv[1:2] in (["-h"], ["--help"]):
        raise SystemExit(__doc__)
    path = None
    if sys.argv[1:]:
        path = RUNS / f"{sys.argv[1].removesuffix('.toml')}.toml"
        if not path.exists():
            raise SystemExit(f"There is no {path}. There are: {', '.join(sorted(p.stem for p in RUNS.glob('*.toml'))) or 'none'}")
    check_tools()
    if not LOCAL.exists() or not tomllib.loads(LOCAL.read_text(encoding="utf-8")).get("wikimedia", {}).get("user_agent"):
        ask_person()
    make(path or ask_run())


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("\nStopped.")
