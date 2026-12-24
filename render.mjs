// Draws frames in a headless browser. Reads [{data, png}] as JSON from stdin.
import { readFileSync } from "node:fs";
import { openPage } from "./browser.mjs";

const jobs = JSON.parse(readFileSync(0, "utf8"));
const { width, height, fonts } = jobs[0].data; // the same for all
const { browser, page, errors, fontProblems } = await openPage(width, height, fonts);
let failed = false;
try {
  for (const { data, png } of jobs) {
    const report = await page.evaluate(async data => { draw(data); await photosReady(); return check(); }, data);
    report.problems.push(...await fontProblems());
    if (png) await page.screenshot({ path: png });
    if (report.problems.length) failed = true;
    if (png || report.problems.length)
      console.log(`${data.date}: largest area error ${(report.areaError * 100).toFixed(1)}%, `
        + `no label: ${report.hidden.join(", ") || "none"}, `
        + `problems: ${report.problems.join("; ") || "none"}${png ? ` -> ${png}` : ""}`);
  }
} finally {
  await browser.close();
}
process.exit(failed || errors.length ? 1 : 0);
