"""Stage 5, second half: the full video.

Usage: python3 stage5_render.py [--config config.toml] [--test]
The video is made in parts of [video] part_seconds. A finished part is kept, so a rerun goes
on where the last one stopped; the frames of a part are deleted once it is encoded. --test
makes only the part with the busiest date and estimates the time and disk space of the rest.
The music of [video] music is added when the parts are joined, so another song needs no new parts.
"""
import argparse
import json
import re
import shutil
import subprocess
import time

import config
from stage3_frame import HERE, keyframes, pick_day
from stage4_animation import encode, frame_of, prepare

FADE = 3  # seconds at the end of the music


def split_parts(frames, size):
    """[(first frame, last frame), ...]"""
    return [(a, min(a + size, frames) - 1) for a in range(0, frames, size)]


def probe(video):
    """What is really in a video file; counts the frames by decoding them."""
    done = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                           "stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_read_frames,duration:format=size",
                           "-of", "json", video], check=True, capture_output=True, text=True)
    found = json.loads(done.stdout)
    return {**found["streams"][0], **found["format"]}


def has_sound(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                           "-of", "csv=p=0", path], capture_output=True, text=True)
    return bool(done.stdout.strip())


def drop_outdated_parts(cfg, folder):
    """The version of the drawing does not know these settings, so the parts remember them."""
    parts = folder / "parts"
    made_with = parts / "made_with.json"
    now = json.dumps({key: cfg["video"][key] for key in ("crf", "part_seconds")})
    if made_with.exists() and made_with.read_text(encoding="utf-8") != now:
        shutil.rmtree(parts)
    parts.mkdir(exist_ok=True)
    made_with.write_text(now, encoding="utf-8")


def make_part(cfg, folder, draw, number, start, end):
    """Draw and encode one part, if it is not there yet. Returns its path."""
    path = folder / "parts" / f"{number:03}.mp4"
    if path.exists():
        return path
    path.parent.mkdir(exist_ok=True)
    draw(start, end)
    half = path.with_suffix(".tmp")
    encode(cfg, folder / "frames", start, end, half)
    count = int(probe(half)["nb_read_frames"])
    if count != end - start + 1:
        raise SystemExit(f"Part {number} has {count} frames instead of {end - start + 1}")
    half.replace(path)
    for frame in range(start, end + 1):
        (folder / "frames" / f"{frame:06}.png").unlink()
    return path


def join(paths, video, music=None, seconds=0):
    """One video of the parts. The music is repeated or cut to `seconds`, the length of the video."""
    sound, how = [], []
    if music:
        sound = ["-stream_loop", "-1", "-t", str(seconds), "-i", music]
        # Only the first sound of the file: no cover picture, no chapters.
        how = ["-map", "0:v", "-map", "1:a:0", "-map_chapters", "-1", "-c:a", "aac", "-b:a", "192k",
               "-af", f"afade=t=out:st={max(0, seconds - FADE)}:d={min(FADE, seconds)}"]
    listing = video.with_suffix(".txt")
    listing.write_text("".join(f"file '{p}'\n" for p in paths), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, *sound,
                    "-c", "copy", *how, "-movflags", "+faststart", video], check=True)
    listing.unlink()


def check_video(cfg, timeline, folder, draw, video, samples=10):
    """Compare the file with the settings, and sample frames of it with freshly drawn ones."""
    found, want = probe(video), cfg["video"]
    frames, fps = timeline["frames"], want["fps"]
    problems = [f"{name} is {found[name]}, not {value}" for name, value in {
        "codec_name": "h264", "pix_fmt": "yuv420p", "width": want["width"], "height": want["height"],
        "r_frame_rate": f"{fps}/1", "nb_read_frames": str(frames)}.items() if found[name] != value]
    if abs(float(found["duration"]) - frames / fps) > 0.5 / fps:
        problems.append(f"it lasts {found['duration']} s, not {frames / fps} s")
    if cfg["music"] and not has_sound(video):
        problems.append("it has no sound")

    chosen = [round(i * (frames - 1) / (samples - 1)) for i in range(samples)]
    out = video.with_name("samples")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    pick = "+".join(f"eq(n,{n})" for n in chosen)
    subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vf",
                    f"select='{pick}',scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24",
                    "-fps_mode", "passthrough", out / "%02d.png"], check=True)
    for i, n in enumerate(chosen, 1):
        draw(n, n)
        fresh = folder / "frames" / f"{n:06}.png"
        done = subprocess.run(["ffmpeg", "-i", out / f"{i:02}.png", "-i", fresh, "-lavfi",
                               "[0]format=rgb24[a];[1]format=rgb24[b];[a][b]psnr", "-f", "null", "-"],
                              capture_output=True, text=True, check=True)
        quality = float(re.search(r"average:(\S+)", done.stderr)[1])
        fresh.unlink()
        (out / f"{i:02}.png").rename(out / f"{n:06}.png")
        print(f"  frame {n}: {quality:.1f} dB compared with the drawn frame")
        if quality < 30:
            problems.append(f"frame {n} differs from the drawn one ({quality:.1f} dB)")
    print(f"{video}: {float(found['duration']):.2f} s, {found['nb_read_frames']} frames, "
          f"{int(found['size']) / 1e6:.0f} MB, {found['width']}x{found['height']}, {found['pix_fmt']}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=HERE / "config.toml")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    cfg = config.load(args.config)
    if cfg["music"] and not has_sound(cfg["music"]):
        raise SystemExit(f"video.music: there is no sound in {cfg['music']}")
    top, timeline, folder, draw = prepare(cfg)
    if not timeline["photos"]:
        raise SystemExit("No images yet: run stage5_images.py first")
    drop_outdated_parts(cfg, folder)
    days = keyframes(top, cfg["data"])
    parts = split_parts(timeline["frames"], round(cfg["video"]["fps"] * cfg["video"]["part_seconds"]))
    out = cfg["output_dir"] / "video"
    out.mkdir(exist_ok=True)

    if args.test:
        middle = frame_of(timeline, (pick_day("busiest", top, days) - days[0]).days)
        number = next(n for n, (a, b) in enumerate(parts) if a <= middle <= b)
        (folder / "parts" / f"{number:03}.mp4").unlink(missing_ok=True)
        (start, end), begun = parts[number], time.time()
        # A few frames first, to see how large they are before they are deleted.
        draw(start, start + 9)
        png = sum((folder / "frames" / f"{n:06}.png").stat().st_size for n in range(start, start + 10)) / 10
        part = make_part(cfg, folder, draw, number, start, end)
        seconds, scale = time.time() - begun, timeline["frames"] / (end - start + 1)
        join([part], out / "test.mp4", cfg["music"], (end - start + 1) / cfg["video"]["fps"])
        size = part.stat().st_size
        print(f"Test: frames {start} to {end} in {seconds:.0f} s, {size / 1e6:.0f} MB -> {out / 'test.mp4'}\n"
              f"Whole video: about {max(1, round(seconds * scale / 60))} min and {size * scale / 1e6:.0f} MB; on the way "
              f"{(2 * size * scale + png * (end - start + 1)) / 1e9:.1f} GB of disk, "
              f"free are {shutil.disk_usage(out).free / 1e9:.0f} GB")
        return

    paths = []
    for number, (start, end) in enumerate(parts):
        begun = time.time()
        print(f"Part {number + 1} of {len(parts)}", flush=True)
        paths.append(make_part(cfg, folder, draw, number, start, end))
        print(f"Part {number + 1} of {len(parts)} done: {time.time() - begun:.0f} s", flush=True)
    video = out / f"{cfg['data']['source']}_{cfg['data']['place']}_{days[0]}_{days[-1]}.mp4"
    join(paths, video, cfg["music"], timeline["frames"] / cfg["video"]["fps"])
    problems = check_video(cfg, timeline, folder, draw, video)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
