// Makes the video of the README, below the 10 MB that GitHub takes. It shows screens of the app (screens.json) and draws the map with
// the drawing code of the project. In the project folder:
//   mkdir -p runs && cp demo/demo.toml runs/ && python3 stage1_data.py runs/demo.toml
//   python3 stage2_clean.py runs/demo.toml && python3 stage4_animation.py --config runs/demo.toml
//   node demo/demo.mjs                 makes output/wikimedia/en/demo/readme.mp4
//   node demo/demo.mjs 5 12.5 20       only pictures of these seconds, to look at
import { spawnSync } from "node:child_process";
import { globSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { chromium } from "playwright";

const FPS = 30, out = "output/wikimedia/en/demo", frames = `${out}/readme`;
const stills = process.argv.slice(2).map(Number);
const [folder] = globSync(`${out}/animation/*/moves.json`).map(path => path.replace("/moves.json", ""));
if (!folder) throw new Error("Run stage 4 first, see the top of this file");
const timeline = readFileSync(`${folder}/timeline.json`, "utf8"), layouts = readFileSync(`${folder}/layouts.json`, "utf8");
const screens = JSON.parse(readFileSync("demo/screens.json", "utf8")), { fonts, frames: count } = JSON.parse(timeline);
rmSync(frames, { recursive: true, force: true });
mkdirSync(frames, { recursive: true });

async function open() {
  const browser = await chromium.launch(), page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on("pageerror", error => { throw error; });
  await page.goto(new URL("demo.html", import.meta.url).href);
  await page.evaluate(async screens => { setup(screens); await Promise.all([...document.fonts].map(font => font.load())); }, screens);
  const maps = ["map", "part"].map(name => page.frame(name));
  for (const map of maps) {
    await map.evaluate(fonts => useFonts(fonts), fonts);
    await map.addScriptTag({ path: new URL("../animation.js", import.meta.url).pathname });
    await map.evaluate(([t, l]) => { T = JSON.parse(t); L = JSON.parse(l); }, [timeline, layouts]);
  }
  return { browser, page, maps };
}

const probe = await open(), end = await probe.page.evaluate(() => END);
await probe.browser.close();
const queue = stills.length ? stills.map(s => Math.round(s * FPS)) : Array.from({ length: end * FPS }, (_, n) => n);
const total = queue.length;
await Promise.all(Array.from({ length: Math.min(5, total) }, async () => {
  const { browser, page, maps } = await open();
  while (queue.length) {
    const frame = queue.shift(), t = frame / FPS;
    const at = Math.round(await page.evaluate(t => mapPart(t), t) * (count - 1));
    const [{ date, problems }] = await Promise.all(maps.map(map => map.evaluate(at => {
      drawFrame(at);
      return { date: document.querySelectorAll("text.title")[1].textContent.split(", ").at(-1), problems: checkFrame().problems };
    }, at)));
    if (problems.length) throw new Error(`map frame ${at}: ${problems.join("; ")}`);
    await page.evaluate(([t, date]) => show(t, date), [t, date]);
    await page.screenshot({ path: `${frames}/${String(frame).padStart(5, "0")}.png` });
    if (frame % 60 === 0) console.log(`${frame}/${total}`);
  }
  await browser.close();
}));
if (!stills.length) {
  const done = spawnSync("ffmpeg", ["-v", "error", "-y", "-framerate", FPS, "-i", `${frames}/%05d.png`,
    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
    "-color_trc", "bt709", "-c:v", "libx264", "-crf", "29", "-preset", "slow", "-movflags", "+faststart", `${out}/readme.mp4`].map(String), { stdio: "inherit" });
  if (done.status) process.exit(1);
  rmSync(frames, { recursive: true });
}
console.log(stills.length ? frames : `${out}/readme.mp4`);
