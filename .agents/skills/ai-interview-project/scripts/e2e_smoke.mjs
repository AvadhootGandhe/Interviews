// Browser smoke test of the behavioral flow against the stand-in stack (see SKILL.md).
// Setup once: mkdir /tmp/pp && cd /tmp/pp && npm i puppeteer-core ; then run with
//   NODE_PATH=/tmp/pp/node_modules node e2e_smoke.mjs <screenshot-dir>
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const require = createRequire(import.meta.url);
const puppeteer = require(require.resolve("puppeteer-core", { paths: [process.env.NODE_PATH || "/tmp/pp/node_modules", process.cwd()] }));
const OUT = process.argv[2] || "/tmp/ai-interview-shots";
mkdirSync(OUT, { recursive: true });
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const DG = process.env.DG_URL || "http://127.0.0.1:9123", BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:8765";
const APP = process.env.APP_URL || "http://localhost:5173/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const setFlags = (o) => fetch(`${DG}/_set`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(o) });
const ARGS = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"];
const PLANS = { good: [[30, -24]], zones: [[3, null], [4, -50], [4, -24], [4, "clip"], [2, null]] };

async function launch(viewport, { plan = "good", reduced = false, denyMic = false } = {}) {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ARGS });
  const page = await browser.newPage();
  await page.setViewport(viewport);
  if (reduced) await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
  await page.evaluateOnNewDocument((planSteps, deny) => {
    window.__raf = 0;
    const orig = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => { window.__raf++; return orig(cb); };
    window.__band = () => {
      const c = document.querySelector(".waveform"); if (!c) return -1;
      const ctx = c.getContext("2d"); const w = c.width, h = c.height; const d = ctx.getImageData(0, 0, w, h).data;
      let top = h, bot = -1;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x += 3) if (d[(y * w + x) * 4 + 3] > 60) { top = Math.min(top, y); bot = Math.max(bot, y); break; }
      return bot < 0 ? 0 : +((bot - top) / h).toFixed(3);
    };
    if (deny) { navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("denied", "NotAllowedError")); return; }
    navigator.mediaDevices.getUserMedia = async () => { // voice-like test microphone
      const ctx = new AudioContext(); await ctx.resume();
      const dest = ctx.createMediaStreamDestination(); const out = ctx.createGain(); out.gain.value = 0; out.connect(dest);
      for (let k = 1; k <= 12; k++) { const o = ctx.createOscillator(); o.frequency.value = 140 * k; const g = ctx.createGain(); g.gain.value = 1 / k; o.connect(g); g.connect(out); o.start(); }
      const gainFor = (db) => (db === "clip" ? 0.6 : 10 ** (db / 20) / 0.871);
      let t = ctx.currentTime + 0.05;
      for (let loop = 0; loop < 10; loop++) for (const [secs, db] of planSteps) {
        const end = t + secs;
        if (db === null) { out.gain.setValueAtTime(0, t); t = end; continue; }
        for (; t < end; t += 0.25) { out.gain.setValueAtTime(gainFor(db), t); out.gain.setValueAtTime(0, t + 0.15); }
        t = end;
      }
      return dest.stream;
    };
  }, PLANS[plan], denyMic);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/status of (503|500|404)/.test(m.text()) && errors.push(m.text()));
  return { browser, page, errors };
}

const status = (p) => p.$eval(".status span", (e) => e.textContent.trim()).catch(() => null);
const waitStatus = (p, t, timeout = 25000) => p.waitForFunction((x) => document.querySelector(".status span")?.textContent.trim() === x, { timeout }, t);
const click = (p, sel) => p.evaluate((s) => document.querySelector(s).click(), sel);

async function openStart(page) {
  await page.goto(APP, { waitUntil: "networkidle0" });
  await page.evaluate(() => sessionStorage.clear());
  await page.reload({ waitUntil: "networkidle0" });
  await clickText(page, "button", "Skip for now"); // the profile welcome comes first
  await page.waitForSelector("#company:not([disabled])");
}
// Click the first matching element whose text is exactly `text`.
async function clickText(page, sel, text, timeout = 10000) {
  await page.waitForFunction((s, t) => [...document.querySelectorAll(s)].some((e) => e.textContent.trim() === t), { timeout }, sel, text);
  await page.evaluate((s, t) => [...document.querySelectorAll(s)].find((e) => e.textContent.trim() === t).click(), sel, text);
}
async function fill(page, company = "Google") {
  await page.type("#name", "Asha Rao"); await page.type("#company", company);
  await page.waitForFunction(() => !document.querySelector("#role").disabled);
  await page.select("#role", "Backend");
  await page.waitForSelector("button[type=submit]:not([disabled])");
}


const { browser, page, errors } = await launch({ width: 1440, height: 900 });
await openStart(page);
console.log("start title:", await page.$eval(".display", (e) => e.textContent));
await fill(page); await click(page, "button[type=submit]");
const said = []; let lastCaption = "";
const track = async () => {
  const c = await page.$eval(".caption-q__text", (e) => e.textContent).catch(() => "");
  if (c && c !== lastCaption) { lastCaption = c; said.push(c); }
};
const t0 = Date.now(); let advanced = false; let shotQ = false;
while (Date.now() - t0 < 120000) {
  await track();
  if (!advanced && said.length >= 5) { await fetch(`${BACKEND}/api/_debug/advance?minutes=23`, { method: "POST" }); advanced = true; }
  if (!shotQ && lastCaption.includes("any questions for me")) { await sleep(500); await page.screenshot({ path: `${OUT}/behavioral-any-questions.png` }); shotQ = true; }
  if (await page.$(".stage__bottom .pill--primary")) break;
  await sleep(250);
}
await track();
console.log("Alex's turns, in order:");
said.forEach((t, i) => console.log(`  ${i + 1}. ${t.slice(0, 95)}`));
await page.screenshot({ path: `${OUT}/behavioral-finished.png` });
await click(page, ".stage__bottom .pill--primary"); await page.waitForSelector(".card__reason");
console.log("report heading:", await page.$eval("#topics-title", (e) => e.textContent.trim()));
await page.waitForSelector(".journey__canvas");
console.log("interview path:", await page.$$eval(".journey__row .journey__label", (els) => els.map((e) => e.textContent).join(" > ")));
await page.$eval("#path-title", (e) => e.scrollIntoView({ block: "start" })); await sleep(900);
await page.screenshot({ path: `${OUT}/report-path.png` });
console.log("errors:", errors.length ? errors : "none");
await browser.close();
