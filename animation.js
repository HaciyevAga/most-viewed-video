// Animation on top of frame.js. The page gets T (the timeline, from stage4_animation.py)
// and L (the layouts, from planLayouts and planLabels). A moment `u` is a position between
// keyframes: 3.25 is a quarter of the way from keyframe 3 to 4. Everything on screen is a
// function of u, T and L alone, so any frame can be drawn on its own.
"use strict";

// A tiny tilt stops the browser from snapping text to whole pixels, which would make
// slowly moving labels shake.
const TILT = "rotate(0.03)";
const NOTHING = 1e-5;                  // a cell below this share of the map is not drawn
// Layouts are saved at every keyframe and at moments in between, STEPS in all from one
// keyframe to the next. From each to the next the sites of topics and articles go only a
// part of the way to the middle of their cells; topics are also drawn to their home.
// More pull gives rounder cells, less a calmer map.
const STEPS = 14, TOPIC_PULL = 0.05, ARTICLE_PULL = 0.15, HOME = 0.03;
const LABEL_FIRST = [0.6, 1], LABEL_LAST = [0, 0.4];   // part of a week for fading peak names
let T, L;

const lerp = (a, b, t) => a + (b - a) * t;
const ramp = (x, from, to) => Math.max(0, Math.min(1, (x - from) / (to - from)));
const smooth = t => t * t * (3 - 2 * t);
const area = polygon => Math.abs(d3.polygonArea(polygon));
const memo = fn => {
  const known = new Map();
  return key => {
    if (!known.has(key)) {
      if (known.size > 5000) known.clear();
      known.set(key, fn(key));
    }
    return known.get(key);
  };
};

// ---------------------------------------------------------------- weighted Voronoi cells

// The part of a convex polygon where nx * x + ny * y + c >= 0. The third number of a
// corner says who is behind the edge that starts there.
function cut(polygon, nx, ny, c, tag) {
  const out = [];
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    const da = nx * a[0] + ny * a[1] + c, db = nx * b[0] + ny * b[1] + c;
    if (da >= 0) out.push(a);
    if (da >= 0 !== db >= 0) {
      const t = da / (da - db);
      out.push([lerp(a[0], b[0], t), lerp(a[1], b[1], t), da >= 0 ? tag : a[2]]);
    }
  }
  return out;
}

// Sites are {x, y, w}. A point belongs to the site with the smallest distance^2 - w.
function voronoi(sites, clip) {
  const border = clip.map(p => [p[0], p[1], -1]);
  return sites.map((s, i) => {
    let polygon = border;
    for (let j = 0; j < sites.length && polygon.length; j++) if (j !== i) {
      const o = sites[j];
      polygon = cut(polygon, 2 * (s.x - o.x), 2 * (s.y - o.y),
        o.x * o.x + o.y * o.y - s.x * s.x - s.y * s.y + s.w - o.w, j);
    }
    return polygon;
  });
}

// Solves M x = b for a small symmetric positive definite matrix.
function solveLinear(M, b) {
  const n = b.length;
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
    const f = M[j][i] / M[i][i];
    if (!f) continue;
    for (let k = i; k < n; k++) M[j][k] -= f * M[i][k];
    b[j] -= f * b[i];
  }
  for (let i = n - 1; i >= 0; i--) {
    for (let k = i + 1; k < n; k++) b[i] -= M[i][k] * b[k];
    b[i] /= M[i][i];
  }
  return b;
}

// Weighted Voronoi cells whose areas are proportional to `size`. The sites stay where they
// are; the weights start at site.w and are corrected with Newton's method. For given
// positions and sizes there is exactly one such map, so it changes as smoothly as they do.
function cellsOfSize(sites, clip) {
  if (sites.length === 1) return [clip];
  const whole = area(clip), all = d3.sum(sites, s => s.size), want = sites.map(s => s.size / all * whole);
  const place = w => {
    const polygons = voronoi(sites.map((s, i) => ({ x: s.x, y: s.y, w: w[i] })), clip);
    const areas = polygons.map(p => p.length > 2 ? area(p) : 0);
    return { w, polygons, areas, error: Math.hypot(...areas.map((a, i) => a - want[i])) };
  };
  // Every cell must exist at the start. Without weights they all do.
  let now;
  for (const part of [1, 0.5, 0.25, 0]) {
    now = place(sites.map(s => s.w * part));
    if (d3.min(now.areas) > 0) break;
  }
  const least = Math.min(d3.min(now.areas), d3.min(want)) / 2;
  for (let round = 0; round < 60 && now.error > 1e-3; round++) {
    const M = sites.map(() => new Float64Array(sites.length));
    now.polygons.forEach((polygon, i) => polygon.forEach((a, k) => {
      const j = a[2];
      if (j < 0) return;
      const b = polygon[(k + 1) % polygon.length];
      const flow = Math.hypot(b[0] - a[0], b[1] - a[1]) / 2 / Math.hypot(sites[i].x - sites[j].x, sites[i].y - sites[j].y);
      // Both sides see this edge; use half from each to keep the matrix symmetric.
      M[i][i] += flow / 2; M[j][j] += flow / 2; M[i][j] -= flow / 2; M[j][i] -= flow / 2;
    }));
    const n = sites.length - 1;        // only differences of weights matter: fix the last one
    const step = [...solveLinear(M.slice(0, n), now.areas.slice(0, n).map((a, i) => want[i] - a)), 0];
    let next, part = 1;
    do {
      next = place(now.w.map((w, i) => w + step[i] * part));
      part /= 2;
    } while (part > 1e-6 && !(d3.min(next.areas) >= least && next.error < now.error));
    if (!(next.error < now.error)) break;
    now = next;
  }
  const mean = d3.mean(now.w);
  sites.forEach((s, i) => { s.w = now.w[i] - mean; });
  return now.polygons;
}

// The weight at which a new site at (x, y) is just about to get a cell in a finished map.
function birthWeight(x, y, sites, polygons) {
  return d3.min(polygons, (polygon, i) => d3.min(polygon, p =>
    (p[0] - x) ** 2 + (p[1] - y) ** 2 - (p[0] - sites[i].x) ** 2 - (p[1] - sites[i].y) ** 2 + sites[i].w));
}

// A place in a polygon as [direction from the centre, part of the way to the edge], so
// that articles move along when their topic moves or changes shape.
function reach(polygon, [cx, cy], dx, dy) {
  return d3.min(edges(polygon), ({ nx, ny, c }) => {
    const toward = -(nx * dx + ny * dy);
    return toward > 1e-12 ? (nx * cx + ny * cy + c) / toward : Infinity;
  });
}
function toLocal(polygon, x, y) {
  const c = d3.polygonCentroid(polygon), d = Math.hypot(x - c[0], y - c[1]);
  if (d < 1e-9) return [0, 0];
  return [Math.atan2(y - c[1], x - c[0]), d / reach(polygon, c, (x - c[0]) / d, (y - c[1]) / d)];
}
function toGlobal(polygon, [angle, part]) {
  const c = d3.polygonCentroid(polygon), dx = Math.cos(angle), dy = Math.sin(angle);
  const d = Math.min(part, 0.98) * reach(polygon, c, dx, dy);
  return [c[0] + dx * d, c[1] + dy * d];
}

// ---------------------------------------------------------------- what is on the map

const topicNames = () => Object.keys(T.topics);
const split = (u, count) => {
  const k = Math.min(Math.floor(u), count - 2);
  return [k, u - k];
};
const splitWeek = u => split(u, T.keyframes.length);
const dayAt = u => {
  const [k, t] = splitWeek(u);
  return lerp(T.keyframes[k].day, T.keyframes[k + 1].day, t);
};
const momentAt = frame => frame / (T.frames - 1) * (T.keyframes.length - 1);

// Rolling views of an item on a day; between two days in a straight line.
// ponytail: outside the days that stage 2 wrote (an item that left the top N, for the few
// days until the next keyframe) the nearest known value is used while the item fades.
function trendAt(id, day) {
  const { first, views } = T.trends[id];
  const at = Math.max(0, Math.min(views.length - 1, day - first)), i = Math.floor(at);
  return i === at ? views[i] : lerp(views[i], views[i + 1], at - i);
}

// Articles and topics of keyframes k and k + 1, in the order of the chart.
const week = memo(k => {
  const ends = [k, k + 1], byKey = ends.map(e => new Map(T.keyframes[e].items.map(item => [item.key, item])));
  const order = topicNames();
  const items = [...new Set(byKey.flatMap(m => [...m.keys()]))].map(key => {
    const both = byKey.map(m => m.get(key)), item = both[0] ?? both[1];
    return { ...item, here: both.map(Boolean),
      views: both.map((b, e) => b ? b.views : trendAt(item.id, T.keyframes[ends[e]].day)) };
  }).sort((a, b) => order.indexOf(a.topic) - order.indexOf(b.topic) || T.order[a.id] - T.order[b.id]);
  // An article that changes its topic is on the map twice for a while.
  const count = d3.rollup(items, v => v.length, item => item.id);
  for (const item of items) item.twice = count.get(item.id) > 1;
  const topics = d3.groups(items, item => item.topic).map(([name, own]) =>
    ({ name, here: [0, 1].map(e => own.some(item => item.here[e])) }));
  const ranks = ends.map(e => new Map(T.keyframes[e].items.map(item => [item.id, item.rank])));
  return { items, topics, ranks };
});

// How much of something is there: grows from and shrinks to nothing, and what one takes
// another gives, so that the rest of the map does not breathe.
const presence = (here, t) => here[0] && here[1] ? 1 : here[1] ? smooth(t) : 1 - smooth(t);

function contentAt(u) {
  const [k, t] = splitWeek(u), { items, topics, ranks } = week(k);
  const now = items.map(item => {
    const there = presence(item.here, t), views = lerp(...item.views, t);
    return { ...item, there, views, size: there * views };
  });
  const all = d3.sum(now, item => item.size), cells = now.filter(item => item.size / all > NOTHING);
  return { k, t, u, items: now, cells, ranks, all,
    topics: d3.groups(cells, item => item.topic).map(([name, own]) => ({ name, items: own, size: d3.sum(own, item => item.size) })),
    presence: topics.map(topic => ({ name: topic.name, there: presence(topic.here, t) })) };
}

// ---------------------------------------------------------------- layouts of the keyframes

function mapBox() {
  const o = TOPIC_GAP / 2;
  const [l, t, r, b] = [MARGIN - o, TREE_TOP - o, T.width - MARGIN + o, T.height - BELOW_TREE + o];
  return [[l, t], [l, b], [r, b], [r, t]];
}

// The spot in a polygon that is farthest from the sites and the edges.
function emptySpot(polygon, sites) {
  const [x0, x1] = d3.extent(polygon, p => p[0]), [y0, y1] = d3.extent(polygon, p => p[1]);
  const sides = edges(polygon), n = 30, spots = [];
  for (let i = 1; i < n; i++) for (let j = 1; j < n; j++) {
    const x = lerp(x0, x1, i / n), y = lerp(y0, y1, j / n);
    const edge = d3.min(sides, ({ nx, ny, c }) => nx * x + ny * y + c);
    if (edge > 0) spots.push([x, y, Math.min(edge * 1.5, d3.min(sites, s => Math.hypot(s.x - x, s.y - y)) ?? Infinity)]);
  }
  return spots.length ? d3.greatest(spots, s => s[2]).slice(0, 2) : d3.polygonCentroid(polygon);
}

// One level of the map with d3-voronoi-map, from the given positions and weights. It moves
// the sites towards the middle of their cells, which gives compact cells. The sites follow
// only partly (`pull`), so that the map stays calm.
let settled = 0, skipped = 0;
function settle(sites, clip, rounds, pull) {
  if (sites.length === 1) {
    [sites[0].x, sites[0].y] = d3.polygonCentroid(clip);
    sites[0].w = 0;
    return [clip];
  }
  // Only differences of weights matter: start low each time. The library adds 1e-10 to
  // weights, which is lost in numbers as large as squared pixels, so it gets a small map.
  const S = 0.01, known = sites.filter(s => s.w !== undefined).map(s => s.w), base = area(clip) / sites.length / 2;
  const low = d3.min(known) ?? 0, usual = d3.mean(known) ?? 0;
  const simulation = d3.voronoiMapSimulation(sites).weight(s => s.size).clip(clip.map(p => [p[0] * S, p[1] * S]))
    .initialPosition(s => [s.x * S, s.y * S]).initialWeight(s => ((s.w ?? usual) - low + base) * S * S).prng(d3.randomLcg(0.5))
    .convergenceRatio(0.005).maxIterationCount(rounds).minWeightRatio(0.001).stop();
  try {
    while (!simulation.state().ended) simulation.tick();
    for (const { site: { originalObject: { x, y, weight, data: { originalData: s } } } } of simulation.state().polygons)
      Object.assign(s, { x: lerp(s.x, x / S, pull), y: lerp(s.y, y / S, pull), w: weight / S / S });
  } catch {
    // The library gives up when a site has almost no cell yet. Then this step is left to
    // the rounds below, which cannot fail.
    skipped++;
    for (const s of sites) s.w = 0;
  }
  settled++;
  // Sites well inside their exact cells, or borders would swing around when cells change.
  for (let i = 0; i < 2; i++) cellsOfSize(sites, clip).forEach((polygon, j) => {
    const [x, y] = d3.polygonCentroid(polygon);
    Object.assign(sites[j], { x: lerp(sites[j].x, x, pull), y: lerp(sites[j].y, y, pull) });
  });
  return cellsOfSize(sites, clip);
}

// A cell can only grow out of a corner where cells meet. These are the corners of a
// finished map; `late` is how much weight a new site in the corner would get before a cell
// opens somewhere else: the less, the better.
function cornersOf({ sites, polygons }) {
  const all = polygons.flatMap((polygon, i) => polygon.map(p =>
    ({ x: p[0], y: p[1], power: (p[0] - sites[i].x) ** 2 + (p[1] - sites[i].y) ** 2 - sites[i].w })));
  for (const v of all) v.late = d3.max(all, o => o.power - (o.x - v.x) ** 2 - (o.y - v.y) ** 2) - v.power;
  return all;
}
// The corner for something new near (x, y), or that place itself if all corners are taken.
// Slightly towards that place, because the library needs sites inside the map and not
// exactly between others.
const bornNear = (map, [x, y], taken) => {
  const free = cornersOf(map).filter(v => !taken.some(s => Math.hypot(s[0] - v.x, s[1] - v.y) < 20));
  const v = d3.least(free, v => (v.x - x) ** 2 + (v.y - y) ** 2 + 4 * v.late) ?? { x, y };
  return [lerp(v.x, x, 0.03), lerp(v.y, y, 0.03)];
};

// A layout for each keyframe and STEPS - 1 moments up to the next one, each from
// the one before: {topics: {name: [x, y, weight]}, items: {key: [angle, part, weight]}}.
function planLayouts() {
  const box = mapBox(), out = [];
  // Every topic has a home: its place on a map of all topics by all their views.
  const sizes = d3.rollup(T.keyframes.flatMap(k => k.items), v => d3.sum(v, item => item.views), item => item.topic);
  const all = topicNames().filter(name => sizes.has(name)).map(name => ({ name, size: sizes.get(name) }));
  for (const topic of all) [topic.x, topic.y] = emptySpot(box, all.filter(t => t.x));
  settle(all, box, 500, 1);
  const homes = new Map(all.map(({ name, x, y }) => [name, [x, y]]));
  let topicsBefore = new Map(), itemsBefore = new Map(), mapBefore;
  for (let step = 0; step <= (T.keyframes.length - 1) * STEPS; step++) {
    const rounds = step ? 10 : 500, { topics } = contentAt(step / STEPS);
    for (const topic of topics) {
      const { x, y, w } = topicsBefore.get(topic.name) ?? {}, [hx, hy] = homes.get(topic.name);
      if (x !== undefined) Object.assign(topic, { x: lerp(x, hx, HOME), y: lerp(y, hy, HOME), w });
      else [topic.x, topic.y] = mapBefore ? bornNear(mapBefore, [hx, hy], topics.filter(t => t.x !== undefined).map(t => [t.x, t.y])) : [hx, hy];
    }
    const polygons = settle(topics, box, step ? 10 : 0, TOPIC_PULL);
    const layout = { topics: {}, items: {} }, itemsNow = new Map(), inside = {};
    topics.forEach((topic, i) => {
      const clip = polygons[i], size = area(clip), sites = [];
      layout.topics[topic.name] = [topic.x, topic.y, topic.w];
      for (const item of topic.items) if (itemsBefore.has(item.key)) {
        const { at, w, size: before } = itemsBefore.get(item.key), [x, y] = toGlobal(clip, at);
        sites.push({ key: item.key, size: item.size, x, y, w: w * size / before });
      }
      for (const item of topic.items) if (!itemsBefore.has(item.key)) {
        const old = mapBefore?.inside[topic.name], spot = emptySpot(clip, sites);
        const [toOld, toNew] = old ? [[clip, old.clip], [old.clip, clip]].map(([a, b]) => p => toGlobal(b, toLocal(a, ...p))) : [];
        const [x, y] = old ? toNew(bornNear(old, toOld(spot), sites.map(s => toOld([s.x, s.y])))) : spot;
        sites.push({ key: item.key, size: item.size, x, y });
      }
      inside[topic.name] = { clip, sites, polygons: settle(sites, clip, rounds, step ? ARTICLE_PULL : 1) };
      for (const s of sites) {
        const at = toLocal(clip, s.x, s.y);
        layout.items[s.key] = [...at, s.w];
        itemsNow.set(s.key, { at, w: s.w, size });
      }
    });
    topicsBefore = new Map(topics.map(t => [t.name, t]));
    itemsBefore = itemsNow;
    mapBefore = { sites: topics, polygons, inside };
    out.push(layout);
  }
  return out;
}

// ---------------------------------------------------------------- the map at any moment

// Start and end places of things that are only in one of two layouts. Each thing has
// `here`, its `places` in both maps (moved along with the map) and its size `r`. The
// missing place is a corner near the place it has, and one that keeps it clear of all others
// on its way: where two sites pass close to each other, the border between them swings.
function births(things, maps) {
  const corners = maps.map(cornersOf);
  const change = things.filter(o => !(o.here[0] && o.here[1])).sort((a, b) => b.r - a.r);
  for (const thing of change) {
    const end = thing.here[0] ? 1 : 0, [x, y] = thing.places[end];
    const best = d3.least(corners[end], v => {
      const way = thing.places.map((p, e) => e === end ? [v.x, v.y] : p);
      return (v.x - x) ** 2 + (v.y - y) ** 2 + 4 * v.late + 20 * d3.sum(things, o => {
        if (o === thing) return 0;
        const [a, b] = way.map((p, e) => [p[0] - o.places[e][0], p[1] - o.places[e][1]]);
        const dx = b[0] - a[0], dy = b[1] - a[1], t = ramp(-(a[0] * dx + a[1] * dy) / (dx * dx + dy * dy || 1), 0, 1);
        const need = 0.8 * Math.max(thing.r, o.r);
        return Math.max(0, need - Math.hypot(a[0] + dx * t, a[1] + dy * t)) ** 2;
      });
    });
    thing.places = thing.places.map((p, e) => e === end ? [best.x, best.y] : p);
    thing.spot = thing.places[end];
  }
}

// The finished map of a layout, for the weights at which cells appear and disappear.
const mapOf = memo(n => {
  const { topics: spots, items } = L.layouts[n], { topics } = contentAt(n / STEPS);
  const sites = topics.map(({ name, size }) => ({ name, size, x: spots[name][0], y: spots[name][1], w: spots[name][2] }));
  const polygons = cellsOfSize(sites, mapBox()), inside = {};
  topics.forEach((topic, i) => {
    const leaves = topic.items.map(({ key, size }) => {
      const [x, y] = toGlobal(polygons[i], items[key]);
      return { key, x, y, w: items[key][2], size };
    });
    inside[topic.name] = { clip: polygons[i], sites: leaves, polygons: cellsOfSize(leaves, polygons[i]) };
  });
  return { sites, polygons, inside };
});

// The places [x, y, weight] of all topics and articles in layouts n and n + 1. What is
// only in one of them has a place in the other too, and a weight at which it has no cell.
const placesBetween = memo(n => {
  const layouts = [n, n + 1].map(e => L.layouts[e]), maps = [n, n + 1].map(mapOf);
  const cellSize = polygon => Math.sqrt(area(polygon)) / 2, first = here => here[0] ? 0 : 1;
  const names = field => [...new Set(layouts.flatMap(layout => Object.keys(layout[field])))];
  const places = { topics: {}, items: {} };
  const topics = names("topics").map(name => {
    const here = layouts.map(layout => name in layout.topics), e = first(here), spot = layouts[e].topics[name];
    return { name, here, places: [spot, spot], r: cellSize(maps[e].inside[name].clip), items: [] };
  });
  births(topics, maps);
  const topicOf = new Map(topics.map(topic => [topic.name, topic]));
  for (const key of names("items")) topicOf.get(key.slice(key.lastIndexOf("|") + 1)).items.push(key);
  for (const { name, here, spot, items } of topics) {
    places.topics[name] = layouts.map((layout, e) => here[e] ? layout.topics[name]
      : [...spot, birthWeight(...spot, maps[e].sites, maps[e].polygons)]);
    const own = maps.map(map => map.inside[name]);
    const things = items.map(key => {
      const here = layouts.map(layout => key in layout.items), e = first(here), local = layouts[e].items[key];
      return { key, here, places: own.map(map => map ? toGlobal(map.clip, local) : null),
        r: cellSize(own[e].polygons[own[e].sites.findIndex(s => s.key === key)]) };
    });
    if (own[0] && own[1]) births(things, own);
    for (const { key, here, spot } of things) places.items[key] = here.map((there, e) => {
      if (there || !own[e]) return layouts[there ? e : 1 - e].items[key];
      return [...toLocal(own[e].clip, ...spot), birthWeight(...spot, own[e].sites, own[e].polygons)];
    });
  }
  return places;
});

// Positions and weights are interpolated and the cells computed from them. With `plain`
// that is all; otherwise the weights are corrected until every area matches its views.
function mapAt(u, plain) {
  const map = contentAt(u), cells = plain ? voronoi : cellsOfSize;
  const [n, t] = split(u * STEPS, L.layouts.length), places = placesBetween(n);
  for (const topic of map.topics) {
    const [a, b] = places.topics[topic.name];
    Object.assign(topic, { x: lerp(a[0], b[0], t), y: lerp(a[1], b[1], t), w: lerp(a[2], b[2], t) });
  }
  cells(map.topics, mapBox()).forEach((polygon, i) => { map.topics[i].polygon = polygon; });
  for (const { items, polygon } of map.topics) {
    if (polygon.length < 3) { items.forEach(item => { item.polygon = []; }); continue; }
    for (const item of items) {
      const spots = places.items[item.key], [a, b] = spots.map(spot => toGlobal(polygon, spot));
      Object.assign(item, { x: lerp(a[0], b[0], t), y: lerp(a[1], b[1], t), w: lerp(spots[0][2], spots[1][2], t) });
    }
    cells(items, polygon).forEach((cell, i) => { items[i].polygon = cell; });
  }
  return map;
}

// ---------------------------------------------------------------- labels in the cells

// Line breaks, with and without the views. Widths are for size 1.
const variants = memo(title => d3.range(1, 5).map(n => wrap(title, n)).filter(Boolean)
  .flatMap(lines => [true, false].map(views => ({ lines, views, widths: lines.map(line => textWidth(line, 100) / 100) }))));

// The width of a number grows evenly before it gets another digit, instead of all at once.
const digitWidth = memo(n => textWidth(formats(T.text).format(",")(10 ** (n - 1)).replace(/\d/g, "0"), 100, 500) / 100);
function numberWidth(views) {
  const digits = Math.log10(Math.max(1, views)), n = Math.floor(digits);
  return lerp(digitWidth(n + 1), digitWidth(n + 2), smooth(ramp(digits - n, 0.85, 1)));
}

// The label at its best place: as large as fits, as near to the middle as possible.
// Both follow from the polygon alone and change as smoothly as it does.
// On a photo it is smaller and as low as possible, so that it leaves the picture free.
function placeLabel(polygon, views, variant, photo) {
  const sides = edges(polygon), cap = Math.max(T.min_text + 1, Math.min(60, Math.sqrt(area(polygon)) * (photo ? 0.135 : 0.17)));
  const wide = numberWidth(views);
  const rowsAt = size => {
    const small = Math.max(T.min_text, size * 0.74);
    const rows = variant.lines.map((text, i) => ({ text, size, width: variant.widths[i] * size }));
    if (variant.views) rows.push({ size: small, width: wide * small, views: true });
    let y = -d3.sum(rows, row => row.size * 1.08) / 2;
    for (const row of rows) { row.top = y; y += row.size * 1.08; row.bottom = y; }
    return rows;
  };
  // Where the middle of the label can be.
  const room = size => {
    const rows = rowsAt(size), pad = TOPIC_GAP / 2 + 3 + size * 0.12;
    let left = polygon;
    for (const { nx, ny, c } of sides) {
      left = cut(left, nx, ny, c - pad - d3.max(rows, row =>
        Math.abs(nx) * row.width / 2 - Math.min(ny * row.top, ny * row.bottom)));
      if (!left.length) return null;
    }
    return left;
  };
  if (!room(1)) return { size: 0 };
  let low = 1, high = cap / 0.94;
  if (room(high)) low = high;
  else for (let i = 0; i < 22; i++) {
    const middle = (low + high) / 2;
    if (room(middle)) low = middle; else high = middle;
  }
  const size = low * 0.94, free = room(size), [cx, middle] = d3.polygonCentroid(polygon);
  if (!free) return { size: 0 };
  const [y0, y1] = d3.extent(polygon, p => p[1]), cy = photo ? lerp(y0, y1, 0.74) : middle;
  let x = cx, y = cy;
  if (!d3.polygonContains(free, [cx, cy])) {
    let best = Infinity;
    free.forEach((a, i) => {
      const b = free[(i + 1) % free.length], dx = b[0] - a[0], dy = b[1] - a[1];
      const t = ramp(((cx - a[0]) * dx + (cy - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
      const px = a[0] + dx * t, py = a[1] + dy * t, d = (px - cx) ** 2 + (py - cy) ** 2;
      if (d < best) [best, x, y] = [d, px, py];
    });
  }
  return { size, x, y, rows: rowsAt(size) };
}

// Chooses the line breaks of each article, and if its views are shown, for its whole stay.
// New line breaks cost a short fade, so they must be worth it for a while; the views can
// come and go without disturbing the title. Returns {key: {steps: [[from u, variant], ...],
// mute: [[from u, to u], ...]}}; `mute` is where a label would only flash up.
const sameLines = (a, b) => a.lines.length === b.lines.length;
function planLabels() {
  const perWeek = 7, plan = {}, open = new Map();
  const close = key => {
    const { from, scores, all } = open.get(key), back = [];
    let total = scores[0];
    for (const row of scores.slice(1)) {
      const best = all.map((now, i) => d3.maxIndex(total, (v, j) =>
        v - (i === j ? 0 : sameLines(all[j], now) ? 2 : 12)));
      back.push(best);
      total = row.map((s, i) => s + total[best[i]] - (best[i] === i ? 0 : sameLines(all[best[i]], all[i]) ? 2 : 12));
    }
    const path = [d3.maxIndex(total)];
    for (const row of back.reverse()) path.unshift(row[path[0]]);
    const now = plan[key] ??= { steps: [], mute: [] }, day = i => from + i / perWeek;
    path.forEach((variant, i) => {
      if (!i || variant !== path[i - 1]) now.steps.push([i ? day(i - 0.5) : from, variant]);
    });
    const readable = path.map((variant, i) => scores[i][variant] > 4);
    for (let i = 0, start; i < path.length; i++) if (readable[i]) {
      for (start = i; readable[i + 1];) i++;
      // On the first and last frame it is no flash: those are seen longest.
      const atEdge = day(start) <= 0 || day(i) >= T.keyframes.length - 1;
      if (i - start + 1 < 5 && !atEdge) now.mute.push([day(start - 1), day(i + 1)]);
    }
    open.delete(key);
  };
  for (let i = 0; i <= (T.keyframes.length - 1) * perWeek; i++) {
    const u = i / perWeek, seen = new Set();
    for (const { key, id, title, polygon, views } of mapAt(u).cells) {
      seen.add(key);
      const scores = variants(title).map(variant => {
        const { size } = placeLabel(polygon, views, variant, T.photos[id]);
        // Below the smallest readable size nothing is shown, which is worst.
        return Math.log(Math.max(size, 1)) + (size > T.min_text ? 2 + (variant.views ? 0.7 : 0) : 0);
      });
      if (!open.has(key)) open.set(key, { from: u, scores: [], all: variants(title) });
      open.get(key).scores.push(scores);
    }
    for (const key of [...open.keys()]) if (!seen.has(key)) close(key);
  }
  for (const key of [...open.keys()]) close(key);
  return plan;
}

function labelAt(cell, u, t) {
  const { steps: plan, mute } = L.labels[cell.key], all = variants(cell.title);
  if (mute.some(([from, to]) => u > from && u < to)) return null;
  const i = Math.max(0, d3.bisector(step => step[0]).right(plan, u) - 1), now = all[plan[i][1]];
  const photo = T.photos[cell.id], label = placeLabel(cell.polygon, cell.views, now, photo);
  if (!label.size) return null;
  const fade = 0.17 * T.fps * (T.keyframes.length - 1) / (T.frames - 1);
  label.opacity = ramp(label.size, T.min_text, T.min_text + 1);
  label.views = now.views ? 1 : 0;
  // The change nearest to this moment, if there is one within the time of a fade.
  const j = d3.least([i, i + 1].filter(j => j && j < plan.length && plan[j][1] !== plan[j - 1][1]), j => Math.abs(plan[j][0] - u));
  if (j && Math.abs(plan[j][0] - u) < fade) {
    const other = all[plan[j === i ? j - 1 : j][1]], after = (u - plan[j][0]) / fade;
    const second = sameLines(now, other) && placeLabel(cell.polygon, cell.views, other, photo);
    if (second && second.size > T.min_text) {
      // Only the views come or go: the title glides from one place to the other.
      const part = smooth((1 - Math.abs(after)) / 2), shown = now.views ? label : second;
      const rows = label.rows.filter(row => !row.views).map((row, k) => {
        const o = second.rows[k];
        return { ...row, size: lerp(row.size, o.size, part), top: lerp(row.top, o.top, part), bottom: lerp(row.bottom, o.bottom, part) };
      });
      const views = shown.rows.at(-1), below = rows.at(-1).bottom;
      label.rows = [...rows, { ...views, top: below, bottom: below + views.bottom - views.top }];
      label.views = now.views ? ramp(Math.abs(after), 0, 1) : 0;
      for (const what of ["x", "y", "size"]) label[what] = lerp(label[what], second[what], part);
      label.opacity = ramp(label.size, T.min_text, T.min_text + 1);
    } else label.opacity *= Math.abs(after);
  }
  // A number that has all but faded out may stand outside the cell, where nobody sees it.
  if (label.views <= 0.02) label.rows = label.rows.filter(row => !row.views);
  if (cell.twice) label.opacity *= cell.here[0] ? ramp(t, 0.5, 0.3) : ramp(t, 0.5, 0.7);
  return label.opacity > 0.02 ? label : null;
}

// ---------------------------------------------------------------- the chart at any moment

const CHART = { width: 520, height: 226, top: 26, left: 56 };

function chartAt(map) {
  const { width, height, top, left } = CHART, bottom = height - 22;
  const last = dayAt(map.u), first = last - T.trend_days;
  const days = [first, ...d3.range(Math.floor(first) + 1, Math.ceil(last)), last];
  const floor = days.map(() => 0);
  const layers = map.items.filter(item => item.there > 0).map(item => {
    const values = days.map(day => item.there * trendAt(item.id, day));
    const low = [...floor];
    values.forEach((v, i) => { floor[i] += v; });
    return { item, values, low, high: [...floor] };
  });
  const highest = d3.max(floor);
  return { days, layers, total: floor, highest, bottom, first, last,
    X: d3.scaleLinear([first, last], [left, width]), Y: d3.scaleLinear([0, highest * 1.3], [bottom, top]) };
}

// The value of a list at a day of the chart that is not in the list of days.
function valueAt(chart, list, day) {
  const i = Math.max(1, Math.min(chart.days.length - 1, d3.bisectLeft(chart.days, day)));
  const [a, b] = [chart.days[i - 1], chart.days[i]];
  return lerp(list[i - 1], list[i], ramp(day, a, b));
}

const peakText = (title, x) => {
  const w = textWidth(title, 15);
  return [Math.max(CHART.left, Math.min(CHART.width - w, x - w / 2)), w];
};

// Which peaks are named at each keyframe and how high: [{key, day, base}]. A name keeps its
// height as long as possible and is only shown when it stays for a few keyframes.
function planPeaks() {
  const stay = 3, plan = [];
  const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  T.keyframes.forEach((_, k) => {
    const chart = chartAt(mapAt(k)), { X, Y, days, total, highest, bottom } = chart;
    const before = new Map((plan[k - 1] ?? []).map(p => [`${p.key}@${p.day}`, p]));
    const peaks = chart.layers.flatMap(({ item, values, low, high }) => {
      const usual = d3.median(values), known = plan[k - 1]?.find(p => p.key === item.key && p.day > chart.first + 2);
      // A named peak stays named until it is clearly no longer one.
      let at = d3.maxIndex(values);
      if (known) {
        const i = days.indexOf(known.day);
        if (i >= 0 && values[i] >= values[at] * 0.8) at = i;
      }
      const kept = before.get(`${item.key}@${days[at]}`);
      if (values[at] < highest * (kept ? 0.04 : 0.07) || values[at] < usual * (kept ? 1.25 : 1.5)) return [];
      if (textWidth(item.title, 15) > CHART.width * 0.6) return [];
      return [{ key: item.key, title: item.title, day: days[at], views: values[at], kept,
        x: X(days[at]), y: Y((low[at] + high[at]) / 2) }];
    }).sort((a, b) => !!b.kept - !!a.kept || b.views - a.views);
    const named = [], boxes = [];
    for (const peak of peaks) {
      if (named.length === 4) break;
      const [start, w] = peakText(peak.title, peak.x);
      const under = d3.min(days, (day, i) => X(day) >= start - 4 && X(day) <= start + w + 4 ? Y(total[i]) : bottom);
      const free = d3.range(under - 8, CHART.top + 9, -3);
      if (peak.kept) free.sort((a, b) => Math.abs(a - peak.kept.base) - Math.abs(b - peak.kept.base));
      for (const base of free) {
        const box = [start - 8, base - 15, start + w + 8, base + 5], line = [peak.x - 3, base + 5, peak.x + 3, peak.y];
        if (boxes.some(b => hits(box, b) || hits(line, b))) continue;
        boxes.push(box, line);
        named.push({ key: peak.key, title: peak.title, day: peak.day, base });
        break;
      }
    }
    plan.push(named);
  });
  const id = p => `${p.key}@${p.day}`, has = (k, p) => plan[k]?.some(q => id(q) === id(p));
  return plan.map((named, k) => named.filter(p => {
    let a = k, b = k;
    while (has(a - 1, p)) a--;
    while (has(b + 1, p)) b++;
    return b - a + 1 >= stay;
  }));
}

// ---------------------------------------------------------------- drawing

const text = (layer, value, size, x, y, anchor, cls) => layer.append("text").attr("class", cls).attr("font-size", size)
  .attr("x", x).attr("y", y).attr("text-anchor", anchor).text(value);
const path = polygon => `M${polygon.map(p => `${p[0]},${p[1]}`).join("L")}Z`;

function drawMap(map) {
  const layer = svg.append("g");
  map.cells.forEach(({ id, polygon, topic }, i) => {
    if (T.photos[id] && polygon.length > 2) drawPhoto(layer, polygon, T.topics[topic], T.photos[id], i);
    else layer.append("path").attr("d", path(polygon)).attr("fill", T.topics[topic]);
  });
  // The gap around something tiny is thinner, or it would appear as a white spot.
  const gaps = (shapes, size) => {
    for (const { polygon } of shapes) layer.append("path").attr("d", path(polygon)).attr("fill", "none").attr("stroke", "#fff")
      .attr("stroke-width", size * Math.min(1, Math.sqrt(area(polygon)) / 60)).attr("stroke-linejoin", "round");
  };
  gaps(map.cells, ARTICLE_GAP);
  gaps(map.topics, TOPIC_GAP);
  layer.append("path").attr("d", path(mapBox())).attr("fill", "none").attr("stroke", "#fff").attr("stroke-width", TOPIC_GAP);
  const format = formats(T.text).format(",");
  return map.cells.map(cell => {
    const label = labelAt(cell, map.u, map.t);
    if (!label) return { item: cell, polygon: cell.polygon };
    const group = labelStyle(layer.append("g"), T.topics[cell.topic], T.photos[cell.id]).attr("opacity", label.opacity)
      .attr("transform", `translate(${label.x},${label.y}) ${TILT}`);
    return { item: cell, polygon: cell.polygon, label, texts: label.rows.map(row =>
      text(group, row.views ? format(Math.round(cell.views)) : row.text, row.size, 0, row.top + row.size * 0.88, "middle", row.views ? null : "strong")
        .attr("opacity", row.views ? label.views : null).node()) };
  });
}

function drawChart(map, x, y) {
  const { width, top, left } = CHART, chart = chartAt(map), { X, Y, days, layers, highest, bottom } = chart;
  const layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  text(layer, T.text.trend, 18, 0, 15, "start", "strong");

  // Grid lines at every 1 or 5 times a power of ten; they fade when they get too close.
  const ticks = new Map();
  for (let power = Math.floor(Math.log10(highest)) + 1; power >= 0; power--) for (const step of [5 * 10 ** power, 10 ** power]) {
    const opacity = ramp(bottom - Y(step), 22, 32);
    if (opacity) for (let v = step; v <= highest * 1.3; v += step) if (!ticks.has(v)) ticks.set(v, opacity * ramp(Y(v), top, top + 10));
  }
  const format = formats(T.text).format(",~r");
  for (const [v, opacity] of ticks) if (opacity > 0.02) {
    const tick = layer.append("g").attr("opacity", opacity).attr("transform", `translate(0,${Y(v)})`);
    tick.append("path").attr("stroke", GRID).attr("d", `M${left},0H${width}`);
    text(tick.append("g").attr("transform", TILT), `${format(v / 1000)} ${T.text.thousand}`, 14, left - 6, 5, "end", "quiet");
  }

  const shape = d3.area().x((_, i) => X(days[i])).y0(d => Y(d[0])).y1(d => Y(d[1]));
  for (const { item, low, high } of layers)
    layer.append("path").attr("d", shape(low.map((v, i) => [v, high[i]]))).attr("fill", T.topics[item.topic])
      .attr("stroke", "#fff").attr("stroke-width", 0.4);
  layer.append("path").attr("stroke", INK).attr("d", `M${left},${bottom + 0.5}H${width}`);

  for (const [day, name] of T.months) if (day >= chart.first && day <= chart.last) {
    const half = textWidth(name, 14, 500) / 2, at = X(day);
    const opacity = Math.min(ramp(at, half, half + 14), ramp(at, width - half, width - half - 14));
    layer.append("path").attr("stroke", INK).attr("opacity", Math.min(ramp(at, left, left + 10), ramp(at, width, width - 10))).attr("d", `M${at},${bottom}v5`);
    if (opacity > 0.02) text(layer.append("g").attr("opacity", opacity), name, 14, at, bottom + 18, "middle", "quiet");
  }

  // Names of peaks: old ones fade out in the first part of the week, new ones in at the end.
  const [before, after] = [L.peaks[map.k], L.peaks[map.k + 1]], id = p => `${p.key}@${p.day}`;
  const next = new Map(after.map(p => [id(p), p])), names = [];
  for (const p of before) {
    const q = next.get(id(p));
    names.push({ ...p, base: q ? lerp(p.base, q.base, smooth(map.t)) : p.base, opacity: q ? 1 : 1 - ramp(map.t, ...LABEL_LAST) });
    next.delete(id(p));
  }
  for (const p of next.values()) names.push({ ...p, opacity: ramp(map.t, ...LABEL_FIRST) });
  const drawnNames = [];
  for (const { key, title, day, base, opacity: planned } of names) {
    const own = layers.find(l => l.item.key === key);
    if (!own || day < chart.first || day > chart.last) continue;
    const at = X(day), mid = Y((valueAt(chart, own.low, day) + valueAt(chart, own.high, day)) / 2), [start, w] = peakText(title, at);
    // While two names pass each other, the later one is out of the way.
    let opacity = planned;
    for (const o of drawnNames) opacity *= 1 - Math.min(1, o.opacity * 8)
      * (1 - ramp(Math.max(o.start - start - w, start - o.start - o.w, Math.abs(o.base - base) - 15), 1, 5));
    if (opacity < 0.02) continue;
    drawnNames.push({ start, w, base, opacity });
    const group = layer.append("g").attr("opacity", opacity);
    group.append("path").attr("stroke", INK).attr("d", `M${at},${base + 5}V${mid}`);
    group.append("circle").attr("cx", at).attr("cy", mid).attr("r", 3.5).attr("stroke", "#fff");
    text(group.append("g").attr("transform", `translate(${start},${base}) ${TILT}`), title, 15, 0, 0, "start", "strong")
      .attr("stroke", "#fff").attr("stroke-width", 4).attr("stroke-linejoin", "round").attr("paint-order", "stroke");
  }
}

function drawLegend(map, x, y, height) {
  const step = Math.min(21, height / d3.sum(map.presence, topic => topic.there));
  const layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  let top = 0;
  for (const { name, there } of [...map.presence].reverse()) {
    layer.append("rect").attr("y", top + 2).attr("width", 12).attr("height", 12 * there).attr("fill", T.topics[name]);
    const opacity = ramp(there, 0.8, 1);
    if (opacity > 0.02) text(layer.append("g").attr("opacity", opacity).attr("transform", `translate(18,${top + 13}) ${TILT}`), name, 15, 0, 0, "start");
    top += step * there;
  }
}

function drawTopFive(map, x, y, width, height) {
  const layer = svg.append("g").attr("transform", `translate(${x},${y})`);
  text(layer, T.text.top, 18, 0, 15, "start", "strong");
  text(layer, T.text.top_share, 15, width, 15, "end", "quiet");
  const step = (height - 26) / 5, percent = formats(T.text).format(".1%"), move = smooth(ramp(map.t, 0.35, 0.65));
  const room = width - textWidth(percent(0.888), 20) - 12;
  // Rows come from and go to places below the fifth, in their order, so that they never
  // start from the same spot.
  const rank = (id, e) => map.ranks[e].get(id) ?? Infinity;
  const place = (id, e) => rank(id, e) < 5 ? rank(id, e)
    : 5 + [...map.ranks[1 - e]].filter(([other, r]) => r < rank(id, 1 - e) && rank(other, e) >= 5).length;
  const items = d3.groups(map.items, item => item.id).filter(([id]) => Math.min(rank(id, 0), rank(id, 1)) < 5).map(([id, same]) => {
    const ends = [place(id, 0), place(id, 1)];
    const [from, to] = [same.find(i => i.here[0]) ?? same[0], same.find(i => i.here[1]) ?? same[0]];
    return { ...same[0], ends, at: lerp(...ends, move), color: d3.interpolateRgb(T.topics[from.topic], T.topics[to.topic])(move) };
  });
  const bar = d3.scaleLinear([0, d3.max(items, item => item.views)], [0, width]);
  for (const item of items) {
    let opacity = ramp(item.at, 4.5, 4);
    // While a row rises past this one, this one is out of the way.
    for (const o of items) if (o.ends[0] > item.ends[0] && o.ends[1] < item.ends[1]) opacity *= ramp(Math.abs(o.at - item.at), 0.85, 1);
    if (opacity < 0.02) continue;
    let lines = [item.title], size = 18;
    while (size > 15 && textWidth(lines[0], size) > room) size--;
    if (textWidth(lines[0], size) > room) {
      lines = wrap(item.title, 2) || lines;
      size = 15;
      while (size > 9 && Math.max(...lines.map(line => textWidth(line, size))) > room) size--;
    }
    const place = layer.append("g").attr("opacity", opacity).attr("transform", `translate(0,${26 + item.at * step})`);
    const row = place.append("g").attr("transform", TILT);
    lines.forEach((line, k) => text(row, line, size, 0, step - 12 - (lines.length - 1 - k) * size, "start", "strong"));
    text(row, percent(item.views / map.all), 20, width, step - 12, "end", "strong");
    place.append("rect").attr("y", step - 6).attr("width", bar(item.views)).attr("height", 5).attr("fill", item.color);
  }
}

function drawFrame(frame) {
  const { width, height } = T, inner = width - 2 * MARGIN, map = mapAt(momentAt(frame));
  svg.attr("width", width).attr("height", height).style("text-rendering", "geometricPrecision")
    .style("font-variant-numeric", "tabular-nums").selectAll("*").remove();
  const titleSize = Math.min(66, Math.floor(100 * inner / d3.max(T.widest_titles, t => textWidth(t, 100, 600, SERIF))));
  T.titles[Math.floor(dayAt(map.u) + 1e-6)].forEach((line, i) => text(svg, line, titleSize, MARGIN, 64 + i * titleSize * 1.04, "start", "title"));
  text(svg, T.text.subtitle, 25, MARGIN, TREE_TOP - 18, "start", "quiet");
  const cells = drawMap(map), below = height - BELOW_TREE + 18, panel = 226;
  drawChart(map, MARGIN, below);
  drawLegend(map, MARGIN + 538, below + 1, panel);
  drawTopFive(map, width - MARGIN - 318, below, 318, panel);
  text(svg, T.text.note, 15, MARGIN, height - 28, "start", "quiet");
  text(svg, T.text.credit, 15, MARGIN, height - 9, "start", "quiet");
  text(svg, T.text.handle, 18, width - MARGIN, height - 9, "end", "strong");
  drawn = { data: T, cells, areaError: areaError(map) };
}

// check() of the static frame, and: the lines of a label must be the title, once.
function checkFrame() {
  const report = check();
  for (const { item, label } of drawn.cells)
    if (label && label.rows.filter(row => !row.views).map(row => row.text).join(" ") !== item.title)
      report.problems.push(`the label of ${item.title} is not its title`);
  return report;
}

const areaError = map => d3.max(map.cells, cell =>
  Math.abs((cell.polygon.length > 2 ? area(cell.polygon) : 0) / area(mapBox()) / (cell.size / map.all) - 1));

// ---------------------------------------------------------------- measuring

// The largest distance from a corner of one shape to the other shape.
function edgeMove(a, b) {
  const away = (points, polygon) => d3.max(points, p => d3.polygonContains(polygon, p) ? 0
    : d3.min(polygon, (q, i) => {
      const r = polygon[(i + 1) % polygon.length], dx = r[0] - q[0], dy = r[1] - q[1];
      const t = ramp(((p[0] - q[0]) * dx + (p[1] - q[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
      return Math.hypot(p[0] - q[0] - dx * t, p[1] - q[1] - dy * t);
    }));
  return Math.max(away(a, b), away(b, a));
}

// Movement of every cell and label from each frame to the next, for frames from..to.
function measure(from, to) {
  const at = frame => {
    const map = mapAt(momentAt(frame));
    return new Map(map.cells.map(cell => [cell.key, { ...cell, u: map.u, error: areaError(map),
      middle: d3.polygonCentroid(cell.polygon), label: labelAt(cell, map.u, map.t) }]));
  };
  const rows = [];
  let before = at(from);
  for (let frame = from + 1; frame <= to; frame++) {
    const now = at(frame);
    for (const [key, b] of now) {
      const a = before.get(key);
      if (!a) continue;
      const labels = a.label && b.label;
      rows.push([frame, key, Math.hypot(a.middle[0] - b.middle[0], a.middle[1] - b.middle[1]), edgeMove(a.polygon, b.polygon),
        labels ? Math.hypot(a.label.x - b.label.x, a.label.y - b.label.y) : 0, labels ? Math.abs(a.label.size - b.label.size) : 0,
        Math.abs((a.label?.opacity ?? 0) - (b.label?.opacity ?? 0)), b.error, area(b.polygon), b.here[0] ? b.here[1] ? "stays" : "leaves" : "enters"]);
    }
    before = now;
  }
  return rows;
}
