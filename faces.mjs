// Where to look in a picture. Reads image paths from stdin, one per line, and prints
// {"path", "size": [width, height], "faces": [[x, y, w, h], ...], "focus": [x, y, w, h]} per
// line; the boxes are parts of the width and height from the top left. "focus" is for pictures
// without a face: all of it. "size" is missing when the file is unreadable.
import { existsSync, readFileSync } from "node:fs";
import { availableParallelism } from "node:os";
import { chromium } from "playwright";

const paths = readFileSync(0, "utf8").split("\n").filter(Boolean);
const lib = new URL("node_modules/@vladmandic/face-api/", import.meta.url).pathname;
const queue = [...paths.keys()];

async function worker() {
  const browser = await chromium.launch(), page = await browser.newPage();
  // A page from a file may not read pixels of other files, so everything gets one made-up address.
  await page.route("http://local/**", route => {
    const [, kind, name] = new URL(route.request().url()).pathname.split("/");
    if (!kind) return route.fulfill({ contentType: "text/html", body: "" });
    const file = kind === "model" ? `${lib}model/${name}` : paths[name];
    return existsSync(file) ? route.fulfill({ body: readFileSync(file) }) : route.fulfill({ status: 404 });
  });
  await page.goto("http://local/");
  await page.addScriptTag({ path: `${lib}dist/face-api.js` });
  await page.evaluate(() => faceapi.nets.ssdMobilenetv1.loadFromUri("/model"));
  while (queue.length) {
    const number = queue.shift();
    const seen = await page.evaluate(async number => {
      const image = new Image();
      image.src = `/image/${number}`;
      try { await image.decode(); } catch { return { faces: [] }; }
      const { naturalWidth: w, naturalHeight: h } = image;
      const found = await faceapi.detectAllFaces(image, new faceapi.SsdMobilenetv1Options({ minConfidence: 0.5 }));
      const part = v => Math.round(Math.max(0, Math.min(1, v)) * 1e4) / 1e4;
      return { size: [w, h], faces: found.map(({ box }) => [box.x / w, box.y / h, box.width / w, box.height / h].map(part)) };
    }, number);
    console.log(JSON.stringify({ path: paths[number], focus: [0, 0, 1, 1], ...seen }));
  }
  await browser.close();
}

await Promise.all(Array.from({ length: Math.min(4, availableParallelism(), paths.length) }, worker));
