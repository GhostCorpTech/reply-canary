// Walk the running stack in a real browser and take the screenshots used in the README.
// node scripts/browser.cjs <access link> [output folder]
// Needs Playwright. Expects the offline stack: every reply is synthetic.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const [link, out] = process.argv.slice(2);
if (!link) throw Error("usage: node scripts/browser.cjs <access link> [folder]");
const { origin, hash } = new URL(link);
const secret = hash.split("key=")[1];

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1360, height: 900 },
    deviceScaleFactor: 2,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const problems = [];
  page.on("pageerror", (e) => problems.push(`script: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && problems.push(`console: ${m.text()}`));
  page.on("request", (r) => {
    if (!r.url().startsWith(origin)) problems.push(`foreign request: ${r.url()}`);
    if (r.url().includes(secret)) problems.push("the key left the fragment");
  });
  let frame = 0;
  async function shot(name) {
    await page.evaluate(() => document.fonts.ready);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(wide <= 1, `${name} scrolls sideways by ${wide}px`);
    if (out) await page.screenshot({ path: path.join(out, `${name}.png`), animations: "disabled" });
  }
  async function film() {
    if (!out) return;
    const file = path.join(out, "frames", `${String(frame++).padStart(3, "0")}.png`);
    await page.screenshot({ path: file, animations: "disabled", scale: "css" });
  }
  async function run(during) {
    await page.locator(".settings .primary").click();
    while (!(await page.locator(".revealed").isVisible())) await (during ?? (() => page.waitForTimeout(40)))();
  }
  if (out) fs.mkdirSync(path.join(out, "frames"), { recursive: true });

  await page.goto(origin);
  await page.locator("#access").waitFor();
  await shot("landing");
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await shot(`landing-${width}`);
  }

  await page.setViewportSize({ width: 1360, height: 900 });
  await page.goto(link);
  await page.reload();
  await page.locator(".settings").waitFor();
  assert.ok(!page.url().includes("key="), "the key stays in the address bar");

  // Remove the system prompt in 30% of requests: several batches, then a reveal.
  await page.getByRole("button", { name: "30%" }).click();
  await film();
  await run(film);
  await page.locator(".evidence").scrollIntoViewIfNeeded();
  await film();
  await shot("lab");
  await page.locator(".rows button").first().click();
  await page.locator("dialog[open]").waitFor();
  assert.ok((await page.locator("dialog pre").count()) >= 2);
  await shot("pair");
  await page.keyboard.press("Escape");

  // Leave the channel alone: the whole plan runs and nothing is reported.
  await page.locator(".choices button").first().click();
  await run();
  assert.match(await page.locator(".evidence h2").innerText(), /No difference/);
  assert.match(await page.locator(".pairs .cap").innerText(), /60 \/ 60/);

  // A visitor's own hidden prompt, in Russian, on a phone, in the dark theme.
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await page.getByRole("button", { name: "Сменить тему" }).click();
  await shot("lab-dark");
  await page.setViewportSize({ width: 390, height: 850 });
  await page.locator(".choices button").nth(2).click();
  await page.locator(".examples button").first().click();
  assert.ok(await page.locator("textarea").inputValue());
  await run();
  assert.match(await page.locator(".evidence h2").innerText(), /изменилось/);
  await page.locator(".evidence").scrollIntoViewIfNeeded();
  await shot("lab-mobile-ru");

  await browser.close();
  assert.deepEqual(problems, []);
  console.log("Checked: control, partial fault, custom prompt, reveal, phone, dark, Russian.");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
