// The browser side of stage 4. Usage:
//   node animate.mjs plan TIMELINE LAYOUTS MOVES        layouts, labels and movement of all frames
//   node animate.mjs draw TIMELINE LAYOUTS DIR FROM TO  frames FROM..TO as PNG, skips those in DIR
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { availableParallelism } from "node:os";
import { openPage } from "./browser.mjs";

const [mode, timelinePath, layoutsPath, target, from, to] = process.argv.slice(2);
// Large data goes to and from the page as text; as objects it would fill the memory.
const timelineText = readFileSync(timelinePath, "utf8"), timeline = JSON.parse(timelineText);
const workers = Math.max(1, Math.floor(availableParallelism() * 0.6));
const problems = [];

async function open(layouts) {
  const tab = await openPage(timeline.width, timeline.height, timeline.fonts);
  await tab.page.addScriptTag({ path: new URL("animation.js", import.meta.url).pathname });
  await tab.page.evaluate(([t, l]) => { T = JSON.parse(t); L = JSON.parse(l); }, [timelineText, layouts]);
  return tab;
}

// Runs work(tab, job) for all jobs, in several browsers.
async function share(jobs, layouts, work) {
  const queue = [...jobs];
  await Promise.all(Array.from({ length: Math.min(workers, queue.length) }, async () => {
    const tab = await open(layouts);
    try {
      while (queue.length) await work(tab, queue.shift());
      problems.push(...tab.errors);
    } finally {
      await tab.browser.close();
    }
  }));
}

function write(path, content) {
  writeFileSync(`${path}.part`, content);
  renameSync(`${path}.part`, path);
}

if (mode === "plan") {
  const tab = await open("{}");
  tab.page.on("console", message => console.log(message.text()));
  try {
    const layouts = await tab.page.evaluate(() => {
      for (const [name, plan] of Object.entries({ layouts: planLayouts, labels: planLabels, peaks: planPeaks })) {
        const start = performance.now();
        L[name] = plan();
        console.log(`${name}: ${((performance.now() - start) / 1000).toFixed(0)} s`);
      }
      console.log(`d3-voronoi-map gave up in ${skipped} of ${settled} maps`);
      // Every text that can appear, once, for the check of the fonts.
      svg.selectAll("*").remove();
      for (const value of [...T.titles.flat(), ...Object.values(T.text).flat(), ...topicNames(), ...T.months.map(m => m[1]),
        ...new Set(T.keyframes.flatMap(k => k.items.map(i => i.title)))].filter(Boolean)) svg.append("text").text(value);
      return JSON.stringify(L);
    });
    problems.push(...await tab.fontProblems());
    write(layoutsPath, layouts);
    const jobs = [], size = 300;
    for (let a = 0; a < timeline.frames - 1; a += size) jobs.push([a, Math.min(a + size, timeline.frames - 1)]);
    const rows = [];
    await share(jobs, layouts, async ({ page }, job) => { rows.push(...JSON.parse(await page.evaluate(([a, b]) => JSON.stringify(measure(a, b)), job))); });
    write(target, JSON.stringify(rows.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : 1))));
  } finally {
    await tab.browser.close();
  }
} else {
  const layouts = readFileSync(layoutsPath, "utf8");
  const png = frame => `${target}/${String(frame).padStart(6, "0")}.png`;
  const jobs = [];
  for (let frame = +from; frame <= +to; frame++) if (!existsSync(png(frame))) jobs.push(frame);
  console.log(`${jobs.length} frames to draw, ${to - from + 1 - jobs.length} already there`);
  let drawn = 0;
  await share(jobs, layouts, async ({ page }, frame) => {
    const report = await page.evaluate(async frame => { drawFrame(frame); await photosReady(); return checkFrame(); }, frame);
    if (report.problems.length) problems.push(`frame ${frame}: ${report.problems.join("; ")}`);
    write(png(frame), await page.screenshot());
    if (++drawn % 30 === 0) console.log(`${drawn}/${+to - from + 1} frames`);
  });
}
for (const problem of problems.slice(0, 40)) console.error(problem);
console.log(`${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
