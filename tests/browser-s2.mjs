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
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage({ viewport: { width: 1586, height: 992 } });
const origin = process.env.S6_ISOLATED
  ? "http://127.0.0.1:8127"
  : "http://127.0.0.1:8126";
const bad = [];
await p.route("**/*", (r) => {
  if (
    !r
      .request()
      .url()
      .startsWith(origin + "/")
  ) {
    bad.push(r.request().url());
    return r.abort();
  }
  return r.continue();
});
p.on("pageerror", (e) => {
  console.log(e.message);
  bad.push(e.message);
});
p.on("response", (r) => {
  if (r.status() >= 400 && r.status() != 401) console.log(r.status(), r.url());
});
p.setDefaultTimeout(5500);
const nav = (t) => p.locator("nav").getByText(t).click();
const button = (name) => p.getByRole("button", { name, exact: true });
const shot = async (name) => {
  await p.waitForTimeout(450);
  await p.screenshot({ path: ".local/" + name + ".png" });
};
try {
  await p.goto(origin);
  await p.getByPlaceholder("请输入账号").fill("admin");
  await p.getByPlaceholder("请输入密码").fill(keys.admin);
  await p.locator("form button[type=submit]").click();
  await nav("设备台账");
  await p.getByText("设备详情").waitFor();
  await p
    .locator(".detail img")
    .last()
    .evaluate((i) => i.decode());
  await shot("s2-ledger");
  await p.getByPlaceholder("请输入设备编号或名称").fill("YH-001");
  assert.equal(await p.locator("tbody tr").count(), 1);
  await button("打印标签").click();
  await p.getByText("A4 打印").waitFor();
  await p.evaluate(() => {
    window.print = () => {
      window.labelCount = document.querySelectorAll("#printing img").length;
    };
  });
  await p.getByText("A4 打印").click();
  await p.waitForFunction(() => window.labelCount === 1);
  await p.keyboard.press("Escape");
  await nav("模板管理");
  await p.getByText("字段属性").waitFor();
  await shot("s2-form");
  await p
    .locator(".attributes label")
    .filter({ hasText: "上限" })
    .first()
    .locator("input")
    .first()
    .fill("0.76");
  await p.locator(".phone").getByText(/0.76/).waitFor();
  p.on("dialog", (d) => d.accept());
  await nav("项目档案");
  await p.getByText("项目列表", { exact: false }).waitFor();
  await nav("工序与产线");
  await p.getByText("工序列表", { exact: false }).waitFor();
  for (const route of ["设备台账", "模板管理"]) {
    await nav(route);
    await p.locator(".catalog .scroll").first().waitFor();
    for (const width of [1440, 1024, 768, 390, 360]) {
      await p.setViewportSize({ width, height: 850 });
      await p.emulateMedia({ reducedMotion: "reduce" });
      await p.getByLabel("切换主题").click();
      assert.ok(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        route + width,
      );
      await p.getByLabel("切换主题").click();
    }
    await p.setViewportSize({ width: 1586, height: 992 });
  }
  assert.deepEqual(bad, []);
  console.log(
    "PASS S2 navigation, filter, print dialog, preview, themes and width matrix",
  );
} finally {
  await p
    .evaluate(() =>
      fetch("/api/v1/logout", {
        method: "POST",
        headers: { "X-Inspection": "1" },
      }),
    )
    .catch(() => {});
  await browser.close();
}
