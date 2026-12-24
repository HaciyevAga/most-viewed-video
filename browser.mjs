// What both renderers need: a page with our fonts loaded, and a check of those fonts.
import { chromium } from "playwright";

export async function openPage(width, height) {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width, height } });
  const errors = [];
  page.on("pageerror", error => { errors.push(String(error)); console.error(String(error)); });
  await page.goto(new URL("frame.html", import.meta.url).href);
  await page.evaluate(() => Promise.all([...document.fonts].map(font => font.load())));
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("DOM.enable");
  await cdp.send("CSS.enable");
  const { root } = await cdp.send("DOM.getDocument");

  // A glyph that our fonts lack would silently come from a system font. The browser
  // only answers for the text directly inside a node, so ask for each text.
  async function fontProblems() {
    const { nodeIds } = await cdp.send("DOM.querySelectorAll", { nodeId: root.nodeId, selector: "text" });
    const texts = await page.evaluate(() => [...document.querySelectorAll("text")].map(node => node.textContent));
    const answers = await Promise.all(nodeIds.map(nodeId => cdp.send("CSS.getPlatformFontsForNode", { nodeId })));
    return answers.flatMap(({ fonts }, i) => fonts.filter(font => !font.isCustomFont)
      .map(font => `"${texts[i]}" uses the system font ${font.familyName}`));
  }
  return { browser, page, errors, fontProblems };
}
