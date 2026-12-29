import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs";
const keys = JSON.parse(
  fs.readFileSync(
    process.env.S6_ISOLATED
      ? ".local/test-accounts.json"
      : ".local/development-accounts.json",
    "utf8",
  ),
);
const browser = await chromium.launch({
  channel: process.platform === "win32" ? "chrome" : undefined,
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const origin = process.env.S6_ISOLATED
  ? "http://127.0.0.1:8127"
  : "http://127.0.0.1:8126";
const external = [],
  errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("request", (r) => {
  if (!r.url().startsWith(origin + "/")) external.push(r.url());
});
await page.route("**/*", (r) =>
  r
    .request()
    .url()
    .startsWith(origin + "/")
    ? r.continue()
    : r.abort(),
);
page.setDefaultTimeout(6000);
try {
  await page.goto(origin);
  for (const login of ["admin", "inspect", "view"]) {
    await page.getByPlaceholder("请输入账号").fill(login);
    await page.getByPlaceholder("请输入密码").fill(keys[login]);
    const t = Date.now();
    await page.locator("form button[type=submit]").click();
    await page.locator("h1").getByText("巡检概览").waitFor();
    console.log(login, "login ms", Date.now() - t);
    if (login === "admin") {
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(300);
      await page.screenshot({ path: ".local/overview.png" });
      await page.locator("nav").getByText("人员管理").click();
      await page.getByText("新增人员").waitFor();
      assert.equal(await page.locator("tbody tr").count(), 4);
      assert.equal(
        await page
          .locator("td")
          .first()
          .evaluate((el) => getComputedStyle(el).fontWeight),
        "400",
      );
      await page.locator("nav").getByText("终端管理").click();
      await page.getByText("PDA-01").waitFor();
      await page.locator("nav").getByText("巡检概览").click();
      await page.waitForTimeout(300);
      const metrics = await page.evaluate(async () => {
        const samples = [];
        let prev = await new Promise(requestAnimationFrame);
        for (let i = 0; i < 90; i++) {
          if (i % 15 === 0)
            document.querySelectorAll("nav button")[(i / 15) % 2].click();
          const t = await new Promise(requestAnimationFrame);
          samples.push(t - prev);
          prev = t;
        }
        return samples.sort((a, b) => a - b);
      });
      console.log("90 frames p95/max", metrics[85], metrics[89]);
      for (const width of [1920, 1440, 1024, 768, 390, 360]) {
        await page.setViewportSize({ width, height: 844 });
        for (const reducedMotion of ["reduce", "no-preference"]) {
          await page.emulateMedia({ reducedMotion });
          for (let i = 0; i < 2; i++) {
            await page.getByLabel("切换主题").click();
            assert.ok(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
              ),
              String(width),
            );
            if (width === 390 && i === 0) {
              await page.waitForTimeout(400);
              await page.screenshot({ path: ".local/mobile.png" });
            }
          }
        }
      }
      await page.getByLabel("打开菜单").click();
      await page.keyboard.press("Escape");
      assert.ok(
        await page
          .getByLabel("打开菜单")
          .evaluate((e) => e === document.activeElement),
      );
      await page.getByLabel("打开菜单").click();
      await page.locator("nav").getByText("系统设置").click();
      await page.getByText("显示与安全").waitFor();
      await page.setViewportSize({ width: 1440, height: 900 });
    } else assert.equal(await page.locator("nav button").count(), 4);
    await page.getByLabel("退出登录").click();
    await page.getByPlaceholder("请输入账号").waitFor();
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(
    "PASS roles, logout, 6 widths, themes, motion settings, no external requests",
  );
} finally {
  await browser.close();
}
