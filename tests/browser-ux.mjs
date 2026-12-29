import { chromium } from "playwright";
import assert from "node:assert/strict";
import fs from "node:fs";

// Run only against the seeded inspection_test server. Never read development credentials.
assert.equal(process.env.S6_ISOLATED, "1");
const keys = JSON.parse(fs.readFileSync(".local/test-accounts.json", "utf8"));
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage({ viewport: { width: 1512, height: 940 } });
p.setDefaultTimeout(6000);
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
const nav = (t) => p.locator("nav").getByText(t).click();
const button = (name) => p.getByRole("button", { name, exact: true });
const login = async (name) => {
  await p.getByPlaceholder("请输入账号").fill(name);
  await p.getByPlaceholder("请输入密码").fill(keys[name]);
  await p.locator("form button[type=submit]").click();
  await p.locator("nav").waitFor();
};
try {
  await p.goto("http://127.0.0.1:8127");
  await login("admin");
  await nav("模板管理");
  const upper = p
    .locator(".attributes label")
    .filter({ hasText: "上限" })
    .first()
    .locator("input")
    .first();
  await upper.fill("0.76");
  await button("异常提醒").click();
  await p.locator(".ant-drawer-content,.ant-drawer-section").first().waitFor();
  await p.keyboard.press("Escape");
  await p.locator(".ant-drawer").waitFor({ state: "hidden" });
  assert.equal(await upper.inputValue(), "0.76");
  await button("删除").click();
  await button("撤销删除").click();
  assert.equal(await upper.inputValue(), "0.76");
  await button("发布模板").click();
  await p.getByText(/与当前发布版相比/).waitFor();
  await p.keyboard.press("Escape");
  await p.locator(".ant-modal-wrap").first().waitFor({ state: "hidden" });
  await nav("巡检记录");
  await button("全部记录").click();
  await p.getByLabel("开始日期").fill("2026-10-04");
  await p.getByLabel("结束日期").fill("2026-11-09");
  await button("设备月表").click();
  await button("全部记录").click();
  assert.equal(await p.getByLabel("开始日期").inputValue(), "2026-10-04");
  assert.equal(await p.getByLabel("结束日期").inputValue(), "2026-11-09");
  await nav("模板管理");
  assert.equal(await upper.inputValue(), "0.76");
  await p.evaluate(() => window.dispatchEvent(new Event("locked")));
  await login("view");
  assert.equal(await p.locator("nav").getByText("模板管理").count(), 0);
  assert.equal(await p.getByText("未保存 · 本页面暂存").count(), 0);
  await button("退出登录").click();
  await login("admin");
  assert.equal(await upper.inputValue(), "0.76");
  await nav("终端管理");
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await p.route("**/api/v1/terminals", async (route) => {
    await gate;
    await route.fulfill({ json: { secret: "test-delayed-result" } });
  });
  await button("登记终端").click();
  await p.locator("input[name=label]").fill("TEST-LATE");
  const sent = p.waitForRequest("**/api/v1/terminals");
  await button("确认保存").click();
  await sent;
  await p.evaluate(() => window.dispatchEvent(new Event("locked")));
  await login("view");
  const received = p.waitForResponse("**/api/v1/terminals");
  release();
  await received;
  await p.waitForTimeout(350);
  assert.equal(await p.getByText("test-delayed-result").count(), 0);
  assert.equal(await p.getByText("请保存一次性凭据").count(), 0);
  // Only advance the test browser's clock. A real key event must refresh the
  // activity deadline and contact the server, then genuine inactivity locks it.
  const idle = await p.evaluate(async () =>
    (await (await fetch("/api/v1/me")).json()).idle_minutes * 60000,
  );
  const start = Date.now();
  await p.clock.setFixedTime(start + idle - 15000);
  await p.getByText(/即将闲置锁定/).waitFor();
  const heartbeat = p.waitForResponse("**/api/v1/me");
  await p.keyboard.press("Shift");
  await heartbeat;
  await p.clock.setFixedTime(start + idle + 2000);
  await p.waitForTimeout(1150);
  assert.equal(await p.locator("nav").count(), 1);
  await p.clock.setFixedTime(start + 2 * idle);
  await p.getByPlaceholder("请输入账号").waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "PASS UX drawer, delete undo, publish preview, date retention, idle renewal, lock, late response and account isolation",
  );
} finally {
  await browser.close();
}
