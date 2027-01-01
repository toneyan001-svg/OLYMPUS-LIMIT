// SPDX-License-Identifier: MPL-2.0
// Run with Node and Playwright. This test uses only local static files.
import assert from "node:assert/strict";
import { chromium, webkit } from "playwright";

const url = new URL("../docs/index.html", import.meta.url);
const engines = process.argv.includes("--webkit") ? [chromium, webkit] : [chromium];
for (const engine of engines) {
  const browser = await engine.launch(
    engine === chromium && process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {},
  );
  try {
    for (const width of [320, 390, 768, 1440]) {
      for (const lang of ["en", "ru", "hy"]) {
        const page = await browser.newPage({
          locale: lang,
          viewport: { width, height: 860 },
          reducedMotion: "reduce",
        });
        const errors = [];
        page.on("pageerror", (e) => errors.push(e.message));
        page.on("request", (req) => {
          if (!req.url().startsWith("file:")) errors.push(req.url());
        });
        page.setDefaultTimeout(5000);
        const el = (s) => page.locator(s);
        const click = (s) => el(s).click();
        const info = async () => el("#content").innerText();
        const layout = async () => {
          assert(
            await page.evaluate(
              () =>
                document.documentElement.scrollWidth <= innerWidth &&
                Array.from(document.querySelectorAll("button,h1,.panel")).every(
                  (x) => x.scrollWidth <= x.clientWidth + 1,
                ),
            ),
            lang + " at " + width,
          );
          assert(!/undefined|\[object/.test(await el("body").innerText()));
        };
        await page.goto(url.href + "?lang=" + lang);
        assert.equal(await el("html").getAttribute("lang"), lang);
        assert(await el("#folder").evaluate((img) => img.naturalWidth > 0));
        assert(await el("#empty").isVisible());
        const draft = await info();
        await layout();
        await el("#next").focus();
        await page.keyboard.press("Enter");
        assert(await el('[data-version="1"]').isDisabled());
        await layout();
        await click("#next");
        const approved = await info();
        assert.notEqual(draft, approved);
        await layout();
        await click("#next");
        const overwritten = await info();
        assert.notEqual(approved, overwritten);
        await layout();
        await click('[data-version="0"]');
        await click("#next");
        assert.equal(await info(), draft);
        assert.equal(await el("#path").innerText(), "Restored/0900");
        await layout();
        await click('[data-version="1"]');
        await click("#next");
        assert.equal(await info(), approved);
        assert.equal(await el("#path").innerText(), "Restored/1015");
        await layout();
        await click('[data-version="2"]');
        assert.equal(await info(), overwritten);
        assert.equal(await el("#path").innerText(), "Projects/");
        await click("#next");
        assert.equal(await info(), approved);
        await el("#lang").selectOption(lang === "en" ? "ru" : "en");
        assert.equal(await el("#path").innerText(), "Restored/1015");
        await click("#next");
        assert(await el("#empty").isVisible());
        for (let step = 0; step < 5; step++) await click("#next");
        assert.equal(await el("#path").innerText(), "Restored/1015");
        await click("#reset");
        assert(await el("#empty").isVisible());
        assert.deepEqual(errors, []);
        console.log("OK", engine.name(), lang, width);
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
}
