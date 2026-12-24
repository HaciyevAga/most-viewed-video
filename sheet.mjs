// Draws the contact sheet. Usage: node sheet.mjs PNG, with {topics, cells, min_text, fonts} as JSON on stdin.
import { readFileSync } from "node:fs";
import { openPage } from "./browser.mjs";

const data = JSON.parse(readFileSync(0, "utf8")), size = 210, step = [220, 236], columns = 10;
const width = columns * step[0] + 10, height = Math.ceil(data.cells.length / columns) * step[1] + 10;
const { browser, page, errors } = await openPage(width, height, data.fonts);
try {
  await page.evaluate(async ({ data, size, step, columns, width, height }) => {
    svg.attr("width", width).attr("height", height);
    data.cells.forEach(({ title, views, topic, photo, caption }, i) => {
      const x = 10 + i % columns * step[0], y = 10 + Math.floor(i / columns) * step[1], color = data.topics[topic];
      const cell = [[x, y], [x, y + size], [x + size, y + size], [x + size, y]];
      if (photo) drawPhoto(svg, cell, color, photo, i);
      else svg.append("rect").attr("x", x).attr("y", y).attr("width", size).attr("height", size).attr("fill", color);
      const label = fitLabel(cell, title, views, data.min_text, photo);
      if (label) {
        const group = labelStyle(svg.append("g"), color, photo).attr("text-anchor", "middle")
          .attr("transform", `translate(${label.x},${label.y})`);
        for (const row of label.rows) group.append("text").attr("class", row.views ? null : "strong").attr("font-size", row.size)
          .attr("y", row.top + row.size * 0.88).text(row.text);
      }
      svg.append("text").attr("font-size", 14).attr("x", x).attr("y", y + size + 15).text(caption);
    });
    await photosReady();
  }, { data, size, step, columns, width, height });
  await page.screenshot({ path: process.argv[2] });
} finally {
  await browser.close();
}
process.exit(errors.length ? 1 : 0);
