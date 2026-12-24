// draw(data) draws one frame; check() reports what is wrong with it.
"use strict";

const MARGIN = 14, TREE_TOP = 198, BELOW_TREE = 300;
const INK = "#1b2430", GRID = "#d5dae0";
const TOPIC_GAP = 9, ARTICLE_GAP = 2;
let SANS, SERIF; // set by useFonts

const svg = d3.select("svg");
const canvas = document.createElement("canvas").getContext("2d");
let drawn;

// Loads the fonts {title, text} from their packages. Everything is measured, so call it first.
async function useFonts({ title, text }) {
  [SANS, SERIF] = [text, title];
  const files = new Set([[text, 500], [text, 600], [title, 600]]
    .map(([name, weight]) => `node_modules/@fontsource/${name.toLowerCase().replaceAll(" ", "-")}/${weight}.css`));
  await Promise.all([...files].map(href => new Promise((resolve, reject) => {
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href, onload: resolve });
    link.onerror = () => reject(new Error(`${href} is missing, run: npm ci`));
    document.head.append(link);
  })));
  document.documentElement.style.setProperty("--text", `"${text}"`);
  document.documentElement.style.setProperty("--title", `"${title}"`);
  await Promise.all([...document.fonts].map(font => font.load()));
}

function textWidth(text, size, weight = 600, family = SANS) {
  canvas.font = `${weight} ${size}px "${family}"`;
  return canvas.measureText(text).width;
}

// The contrast of white text on a colour.
function whiteOn(color) {
  const { r, g, b } = d3.rgb(color);
  const [R, G, B] = [r, g, b].map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 1.05 / (0.2126 * R + 0.7152 * G + 0.0722 * B + 0.05);
}
// White on a topic colour where it is readable, otherwise ink.
const textOn = color => whiteOn(color) >= 3 ? "#fff" : INK;

// ---- photos in cells. A photo is {src, size: [w, h], box: [x, y, w, h], face} (box: what
// must stay visible, in parts of the image) or {hidden: true} for a grey checkerboard.

// The topic colour, dark enough for white text on top of a photo.
function shadeOf(color) {
  let shade = d3.hsl(color);
  while (whiteOn(shade) < 4.5) shade.l -= 0.01;
  return shade.formatHex();
}

// Where the whole image goes so that it covers the cell and shows its box in the upper part,
// above the label. It follows from the cell alone and changes as smoothly as the cell does.
const FOCUS_AT = 0.36;
function placePhoto(polygon, { size: [iw, ih], box: [bx, by, bw, bh], face }) {
  const [x0, x1] = d3.extent(polygon, p => p[0]), [y0, y1] = d3.extent(polygon, p => p[1]);
  const w = x1 - x0, h = y1 - y0, y = y0 + h * FOCUS_AT;
  // The middle of the cell at that height.
  const across = polygon.flatMap((a, i) => {
    const b = polygon[(i + 1) % polygon.length];
    return a[1] <= y !== b[1] <= y ? [a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])] : [];
  });
  const x = d3.mean(across) ?? (x0 + x1) / 2;
  // Small faces are brought closer, but not beyond the pixels that the image has.
  const cover = Math.max(w / iw, h / ih);
  const close = face ? Math.min(1, 0.42 * Math.min(w / (bw * iw), h / (bh * ih))) : 0;
  const scale = Math.max(cover, close), W = iw * scale, H = ih * scale;
  // Of something that is taller than the cell, the top counts: heads and roofs.
  const middle = by + Math.min(bh, h / H * 2 * FOCUS_AT) / 2;
  const within = (v, low, high) => Math.max(low, Math.min(high, v));
  return { x: within(x - (bx + bw / 2) * W, x1 - W, x0), y: within(y - middle * H, y1 - H, y0), W, H,
    cell: [x0, y0, w, h] };
}

function drawPhoto(layer, polygon, color, photo, id) {
  const d = `M${polygon.map(p => `${p[0]},${p[1]}`).join("L")}Z`, defs = layer.append("defs");
  if (photo.hidden) {
    const [cx, cy] = d3.polygonCentroid(polygon);
    const pattern = defs.append("pattern").attr("id", `check${id}`).attr("width", 32).attr("height", 32)
      .attr("patternUnits", "userSpaceOnUse").attr("patternTransform", `translate(${cx},${cy})`);
    pattern.append("rect").attr("width", 32).attr("height", 32).attr("fill", "#707070");
    pattern.append("path").attr("d", "M0,0h16v32h16v-16h-32z").attr("fill", "#5e5e5e");
    layer.append("path").attr("d", d).attr("fill", `url(#check${id})`);
    return;
  }
  const shade = shadeOf(color), { x, y, W, H, cell } = placePhoto(polygon, photo);
  // Bottom to top: topic colour (seen through transparent images), photo, shade.
  defs.append("clipPath").attr("id", `cell${id}`).append("path").attr("d", d);
  const fade = defs.append("linearGradient").attr("id", `shade${id}`).attr("x2", 0).attr("y2", 1);
  for (const [offset, opacity] of [[0, 0.22], [0.4, 0.3], [0.68, 0.84], [1, 0.95]])
    fade.append("stop").attr("offset", offset).attr("stop-color", shade).attr("stop-opacity", opacity);
  const group = layer.append("g").attr("clip-path", `url(#cell${id})`);
  const box = (node, [x, y, w, h]) => node.attr("x", x).attr("y", y).attr("width", w).attr("height", h);
  box(group.append("rect"), cell).attr("fill", color);
  box(group.append("image"), [x, y, W, H]).attr("href", photo.src).attr("preserveAspectRatio", "none");
  box(group.append("rect"), cell).attr("fill", `url(#shade${id})`);
}

// Labels on a photo are white with a soft edge, on a plain colour as readable as possible.
const labelStyle = (group, color, photo) => photo
  ? group.attr("fill", "#fff").attr("stroke", photo.hidden ? "#444" : shadeOf(color)).attr("stroke-opacity", 0.55)
    .attr("stroke-width", 5).attr("stroke-linejoin", "round").attr("paint-order", "stroke")
  : group.attr("fill", textOn(color));

// Pictures load on their own time; a frame is finished when all of them are there.
const photosReady = () => Promise.all([...document.querySelectorAll("image")].map(image => image.decode()));

// The narrowest way to break a text into exactly n lines, or null.
function wrap(text, n) {
  const words = text.split(" ");
  if (n > words.length) return null;
  let best = null;
  (function split(from, lines) {
    if (lines.length === n - 1) {
      const all = [...lines, words.slice(from).join(" ")];
      const width = Math.max(...all.map(line => textWidth(line, 100)));
      // Of equally narrow ways, the one with the most even lines.
      const uneven = d3.sum(all, line => textWidth(line, 100) ** 2);
      if (!best || width < best.width || (width === best.width && uneven < best.uneven))
        best = { lines: all, width, uneven };
      return;
    }
    for (let to = from + 1; to <= words.length - (n - 1 - lines.length); to++)
      split(to, [...lines, words.slice(from, to).join(" ")]);
  })(0, []);
  return best.lines;
}

// The edges of a convex polygon as lines nx * x + ny * y + c, positive on the inside.
function edges(polygon) {
  const [cx, cy] = d3.polygonCentroid(polygon);
  return polygon.map((a, i) => {
    const b = polygon[(i + 1) % polygon.length];
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const inside = Math.sign((a[1] - b[1]) * (cx - a[0]) + (b[0] - a[0]) * (cy - a[1]));
    const nx = inside * (a[1] - b[1]) / length, ny = inside * (b[0] - a[0]) / length;
    return { nx, ny, c: -(nx * a[0] + ny * a[1]) };
  });
}

// The largest label (title lines, then views) that lies inside the cell.
// Returns null when nothing readable fits.
function fitLabel(polygon, title, views, minSize, low) {
  const area = Math.abs(d3.polygonArea(polygon)), [cx, cy] = d3.polygonCentroid(polygon);
  const [x0, x1] = d3.extent(polygon, p => p[0]), [y0, y1] = d3.extent(polygon, p => p[1]);
  // With a photo the label moves down, so that it leaves the upper part free.
  const goal = [cx, low ? y0 + (y1 - y0) * 0.72 : cy];
  const sides = edges(polygon), steps = 24;
  const spots = [goal];
  for (let i = 1; i < steps; i++) for (let j = 1; j < steps; j++)
    spots.push([x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * j / steps]);
  spots.sort((a, b) => Math.hypot(a[0] - goal[0], a[1] - goal[1]) - Math.hypot(b[0] - goal[0], b[1] - goal[1]));
  const wraps = d3.range(1, 5).map(n => wrap(title, n)).filter(Boolean);

  for (const withViews of [true, false]) {
    for (let size = Math.max(minSize, Math.min(60, Math.floor(Math.sqrt(area) * (low ? 0.135 : 0.17)))); size >= minSize; size--) {
      const small = Math.max(minSize, Math.round(size * 0.74)), pad = TOPIC_GAP / 2 + 3 + size * 0.12;
      for (const lines of wraps) {
        const rows = lines.map(text => ({ text, size, width: textWidth(text, size) }));
        if (withViews) rows.push({ text: views, size: small, width: textWidth(views, small, 500), views: true });
        const height = d3.sum(rows, row => row.size * 1.08);
        let y = -height / 2;
        for (const row of rows) { row.top = y; y += row.size * 1.08; row.bottom = y; }
        const spot = spots.find(([x, y]) => rows.every(row => sides.every(({ nx, ny, c }) =>
          nx * x + ny * y + c - Math.abs(nx) * row.width / 2
            + Math.min(ny * row.top, ny * row.bottom) >= pad)));
        if (spot) return { rows, x: spot[0], y: spot[1], size };
      }
    }
  }
  return null;
}

function formats({ separators: [thousands, decimal] }) {
  return d3.formatLocale({ thousands, decimal, grouping: [3], currency: ["", ""] });
}

// The outer edge lies half a gap further out, because the white lines cover that much.
function layOut(data, topics, x, y, width, height, seed) {
  const o = TOPIC_GAP / 2, [l, t, r, b] = [x - o, y - o, x + width + o, y + height + o];
  const area = [[l, t], [l, b], [r, b], [r, t]];
  const root = d3.hierarchy({ children: topics.map(t => ({ topic: t, children: t.items })) }).sum(d => d.views || 0);
  d3.voronoiTreemap().clip(area).convergenceRatio(0.0005).maxIterationCount(500)
    .minWeightRatio(0.001).prng(d3.randomLcg(seed))(root);
  const format = formats(data.text).format(",");
  const cells = root.leaves().map(({ data: item, polygon }) => ({
    item, polygon, share: d3.polygonArea(polygon) / d3.polygonArea(area),
    label: fitLabel(polygon, item.title, format(item.views), data.min_text, item.photo),
  }));
  const all = d3.sum(cells, cell => cell.item.views);
  return {
    root, cells, hidden: cells.filter(cell => !cell.label).length,
    areaError: d3.max(cells, cell => Math.abs(cell.share / (cell.item.views / all) - 1)),
  };
}

function treemap(data, topics, ...box) {
  // Fixed seeds: the same date gives the same picture. The first seed with every label
  // and every area within 1% is used, or else the one with the fewest hidden labels.
  let best;
  for (let seed = 1; seed <= 12; seed++) {
    const layout = layOut(data, topics, ...box, seed / 100);
    layout.cost = layout.hidden + Math.max(0, layout.areaError - 0.01);
    if (!best || layout.cost < best.cost) best = layout;
    if (!best.cost) break;
  }
  const { root, cells, areaError } = best;

  const layer = svg.append("g");
  const path = polygon => `M${polygon.map(p => p.join(",")).join("L")}Z`;
  cells.forEach(({ item, polygon }, i) => {
    if (item.photo) drawPhoto(layer, polygon, data.topics[item.topic], item.photo, i);
    else layer.append("path").attr("d", path(polygon)).attr("fill", data.topics[item.topic]);
  });

  // Gaps: thin between articles, thick between topics and cut off at the outer edge.
  const gaps = (nodes, size) => layer.append("path").attr("d", nodes.map(n => path(n.polygon)).join(""))
    .attr("fill", "none").attr("stroke", "#fff").attr("stroke-width", size).attr("stroke-linejoin", "round");
  gaps(root.leaves(), ARTICLE_GAP);
  gaps(root.children, TOPIC_GAP);

  for (const cell of cells) {
    const { item, label } = cell;
    if (!label) continue;
    const text = labelStyle(layer.append("g"), data.topics[item.topic], item.photo).attr("text-anchor", "middle")
      .attr("transform", `translate(${label.x},${label.y})`);
    cell.texts = label.rows.map(row => text.append("text").attr("class", row.views ? null : "strong")
      .attr("font-size", row.size).attr("y", row.top + row.size * 0.88).text(row.text).node());
  }
  return { cells, areaError };
}

function areaChart(data, topics, x, y, width, height) {
  const layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  layer.append("text").attr("class", "strong").attr("font-size", 18).attr("y", 15).text(data.text.trend);
  const top = 26, bottom = height - 22, left = 56;
  const items = topics.flatMap(t => t.items);
  const days = items[0].trend.map(([day]) => new Date(day));
  const table = days.map((_, i) => Object.fromEntries(items.map(item => [item.id, item.trend[i][1]])));
  const series = d3.stack().keys(items.map(item => item.id))(table);
  const total = i => series.at(-1)[i][1];
  const highest = d3.max(days, (_, i) => total(i));

  const X = d3.scaleUtc([days[0], days.at(-1)], [left, width]);
  const Y = d3.scaleLinear([0, highest * 1.3], [bottom, top]);
  const ticks = Y.ticks(4).filter(tick => tick > 0);
  layer.append("path").attr("stroke", GRID).attr("d", ticks.map(t => `M${left},${Y(t)}H${width}`).join(""));

  const area = d3.area().x((_, i) => X(days[i])).y0(d => Y(d[0])).y1(d => Y(d[1]));
  layer.selectAll(null).data(series).join("path").attr("d", area)
    .attr("fill", (_, i) => data.topics[items[i].topic]).attr("stroke", "#fff").attr("stroke-width", 0.4);
  layer.append("path").attr("stroke", INK).attr("d", `M${left},${bottom + 0.5}H${width}`);

  const format = formats(data.text).format(",~r");
  const halo = text => text.attr("stroke", "#fff").attr("stroke-width", 4).attr("stroke-linejoin", "round")
    .attr("paint-order", "stroke");
  const boxes = [];
  for (const tick of ticks)
    layer.append("text").attr("class", "quiet").attr("font-size", 14).attr("x", left - 6).attr("y", Y(tick) + 5)
      .attr("text-anchor", "end").text(`${format(tick / 1000)} ${data.text.thousand}`);
  for (const day of days.filter(day => day.getUTCDate() === 1)) {
    const text = `1 ${data.text.months[day.getUTCMonth()]}`, half = textWidth(text, 14, 500) / 2;
    layer.append("path").attr("stroke", INK).attr("d", `M${X(day)},${bottom}v5`);
    layer.append("text").attr("class", "quiet").attr("font-size", 14).attr("text-anchor", "middle")
      .attr("x", Math.min(width - half, Math.max(half, X(day)))).attr("y", bottom + 18).text(text);
  }

  // A peak is well above what is usual for the article. Name the largest ones above the
  // areas, with a line down to the layer.
  const peaks = items.map((item, k) => {
    const at = d3.maxIndex(item.trend, d => d[1]);
    return { item, at, views: item.trend[at][1], x: X(days[at]), y: Y((series[k][at][0] + series[k][at][1]) / 2) };
  }).filter(p => p.views >= highest * 0.07 && p.views >= 1.5 * d3.median(p.item.trend, d => d[1])).sort((a, b) => b.views - a.views);
  let named = 0;
  for (const peak of peaks) {
    if (named === 4) break;
    const size = 15, w = textWidth(peak.item.title, size);
    if (w > width * 0.6) continue;
    const start = Math.max(left, Math.min(width - w, peak.x - w / 2));
    const under = d3.min(days, (day, i) => X(day) >= start - 4 && X(day) <= start + w + 4 ? Y(total(i)) : bottom);
    // Lowest free row above the areas.
    for (let base = under - 8; base - size >= top - 6; base -= 3) {
      const box = [start - 5, base - size, start + w + 5, base + 5];
      const line = [peak.x - 3, base + 5, peak.x + 3, peak.y];
      const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
      if (boxes.some(b => hits(box, b) || hits(line, b))) continue;
      boxes.push(box, line);
      layer.append("path").attr("stroke", INK).attr("d", `M${peak.x},${base + 5}V${peak.y}`);
      layer.append("circle").attr("cx", peak.x).attr("cy", peak.y).attr("r", 3.5).attr("stroke", "#fff");
      halo(layer.append("text").attr("class", "strong peak").attr("font-size", size).attr("x", start).attr("y", base))
        .text(peak.item.title);
      named++;
      break;
    }
  }
}

// Topic names in the order of the layers of the chart, top to bottom.
function legend(data, topics, x, y, height) {
  const step = Math.min(21, height / topics.length), layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  [...topics].reverse().forEach((topic, i) => {
    layer.append("rect").attr("y", i * step + 2).attr("width", 12).attr("height", 12).attr("fill", data.topics[topic.name]);
    layer.append("text").attr("x", 18).attr("y", i * step + 13).attr("font-size", 15).text(topic.name);
  });
}

function topFive(data, x, y, width, height) {
  const layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  layer.append("text").attr("class", "strong").attr("font-size", 18).attr("y", 15).text(data.text.top);
  layer.append("text").attr("class", "quiet").attr("font-size", 15).attr("x", width).attr("y", 15)
    .attr("text-anchor", "end").text(data.text.top_share);
  const all = d3.sum(data.items, item => item.views), rows = data.items.slice(0, 5);
  const percent = formats(data.text).format(".1%");
  const step = (height - 26) / 5, bar = d3.scaleLinear([0, rows[0].views], [0, width]);
  rows.forEach((item, i) => {
    const row = layer.append("g").attr("transform", `translate(0,${26 + i * step})`);
    const share = percent(item.views / all), room = width - textWidth(share, 20) - 12;
    let lines = [item.title], size = 18;
    while (size > 15 && textWidth(lines[0], size) > room) size--;
    if (textWidth(lines[0], size) > room) {
      lines = wrap(item.title, 2) || lines;
      size = 15;
      while (size > 9 && Math.max(...lines.map(line => textWidth(line, size))) > room) size--;
    }
    lines.forEach((line, k) => row.append("text").attr("class", "strong").attr("font-size", size)
      .attr("y", step - 12 - (lines.length - 1 - k) * size).text(line));
    row.append("text").attr("class", "strong").attr("font-size", 20).attr("x", width).attr("y", step - 12)
      .attr("text-anchor", "end").text(share);
    row.append("rect").attr("y", step - 6).attr("width", bar(item.views)).attr("height", 5)
      .attr("fill", data.topics[item.topic]);
  });
}

function draw(data) {
  const { width, height, text } = data, inner = width - 2 * MARGIN;
  svg.attr("width", width).attr("height", height).selectAll("*").remove();

  const titleSize = Math.min(66, Math.floor(100 * inner / d3.max(data.widest_titles, t => textWidth(t, 100, 600, SERIF))));
  text.title.forEach((line, i) => svg.append("text").attr("class", "title").attr("font-size", titleSize)
    .attr("x", MARGIN).attr("y", 64 + i * titleSize * 1.04).text(line));
  svg.append("text").attr("class", "quiet").attr("font-size", 25).attr("x", MARGIN).attr("y", TREE_TOP - 18).text(text.subtitle);

  // Topics keep the order of the config, so a topic never changes its place in the chart.
  const topics = Object.keys(data.topics)
    .map(name => ({ name, items: data.items.filter(item => item.topic === name) })).filter(t => t.items.length);
  const treeHeight = height - TREE_TOP - BELOW_TREE, below = height - BELOW_TREE + 18, panel = 226;
  const map = treemap(data, topics, MARGIN, TREE_TOP, inner, treeHeight);
  areaChart(data, topics, MARGIN, below, 520, panel);
  legend(data, topics, MARGIN + 538, below + 1, panel);
  topFive(data, width - MARGIN - 318, below, 318, panel);

  const foot = (x, y, anchor, value) => svg.append("text").attr("class", "quiet").attr("font-size", 15)
    .attr("x", x).attr("y", y).attr("text-anchor", anchor).text(value);
  foot(MARGIN, height - 28, "start", text.note);
  foot(MARGIN, height - 9, "start", text.credit);
  foot(width - MARGIN, height - 9, "end", text.handle).attr("class", "strong").attr("font-size", 18);
  drawn = { data, ...map };
}

// Measures the finished picture, independently of the fitting above.
function check() {
  const { data, cells, areaError } = drawn, problems = [];
  const hits = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
  // The line box is taller than the letters; compare what is visible.
  const box = node => {
    const { left, right, top, height } = node.getBoundingClientRect();
    return { node, left, right, top: top + height * 0.17, bottom: top + height * 0.9 };
  };
  for (const { item, polygon, texts } of cells) for (const node of texts || []) {
    const b = box(node);
    if (![[b.left, b.top], [b.right, b.top], [b.left, b.bottom], [b.right, b.bottom]].every(p => d3.polygonContains(polygon, p)))
      problems.push(`"${node.textContent}" leaves the cell of ${item.title}`);
  }
  const boxes = [...document.querySelectorAll("text")].map(box);
  boxes.forEach((a, i) => {
    if (a.left < 0 || a.top < 0 || a.right > data.width || a.bottom > data.height)
      problems.push(`"${a.node.textContent}" leaves the picture`);
    for (const b of boxes.slice(i + 1))
      if (hits(a, b)) problems.push(`"${a.node.textContent}" overlaps "${b.node.textContent}"`);
  });
  return {
    problems, hidden: cells.filter(cell => !cell.label).map(cell => cell.item.title), areaError,
  };
}
