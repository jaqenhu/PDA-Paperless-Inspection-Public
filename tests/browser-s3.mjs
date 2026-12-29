import { chromium } from "playwright";
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import assert from "node:assert/strict";
const base = "http://127.0.0.1:8127";
execFileSync(
  ".venv/Scripts/python.exe",
  [
    "-c",
    "import sys; sys.path.insert(0,'tests'); from test_s2 import reset_catalog; reset_catalog()",
  ],
  { env: { ...process.env, INSPECTION_ENV: "test" }, windowsHide: true },
);
const keys = JSON.parse(fs.readFileSync(".local/test-accounts.json", "utf8"));
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage({ viewport: { width: 1512, height: 984 } });
const server = spawn(
  ".venv/Scripts/python.exe",
  ["-m", "uvicorn", "backend.api:app", "--port", "8127", "--no-access-log"],
  {
    env: { ...process.env, INSPECTION_ENV: "test" },
    windowsHide: true,
    stdio: "inherit",
  },
);
let exited = false;
server.once("exit", () => {
  exited = true;
});
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.on("dialog", (d) => d.accept());
p.setDefaultTimeout(5500);
const button = (name) => p.getByRole("button", { name, exact: true });
const nav = (name) => p.locator("nav").getByText(name, { exact: true }).click();
async function shot(name) {
  await p.waitForTimeout(380);
  await p.screenshot({ path: ".local/s3-" + name + ".png" });
}
try {
  for (let i = 0; i < 40; i++) {
    if (exited) throw Error("test server unavailable");
    if (
      await fetch(base + "/healthz")
        .then((r) => r.ok)
        .catch(() => false)
    )
      break;
    await p.waitForTimeout(250);
  }
  assert(!exited);
  await p.goto(base);
  await p.getByPlaceholder("请输入账号").fill("admin");
  await p.getByPlaceholder("请输入密码").fill(keys.admin);
  await p.locator("form button[type=submit]").click();
  await nav("PDA 模拟");
  await p.locator("#scanCode").waitFor();
  await shot("home");
  await p.locator("#scanCode").fill("YH-001");
  await p.locator("#scanCode").press("Enter");
  const number = p.getByLabel("设备气压", { exact: true });
  await button("提交巡检").click();
  await p.getByText("请填写此项").first().waitFor();
  for (const [v, msg] of [
    ["0.39", "低于"],
    ["0.40", ""],
    ["0.60", ""],
    ["0.61", "高于"],
    ["0", "低于"],
    ["abc", "有效数字"],
    ["0.411", "有效数字"],
  ]) {
    await number.fill(v);
    const hint = await p.locator("#field-pressure strong").allTextContents();
    assert(msg ? hint.join("").includes(msg) : !hint.length);
  }
  await number.fill("0.68");
  await p.getByLabel("保压时间", { exact: true }).fill("6");
  await button("正常").click();
  await p.locator(".s3phone").evaluate((e) => (e.scrollTop = 0));
  await p.getByText("异常 · 高于上限 0.08 MPa").waitFor();
  await shot("entry");
  await button("暂存").click();
  await p.getByText("继续填写 YH-001").click();
  assert.equal(await number.inputValue(), "0.68");
  await p.route(
    "**/inspection/submit",
    async (route) => {
      const res = await route.fetch();
      assert.equal(res.status(), 200);
      await route.abort();
    },
    { times: 1 },
  );
  await button("提交巡检").click();
  await p.getByText("提交成功").waitFor();
  await shot("receipt");
  await button("查看记录").click();
  await button("详情").first().click();
  await button("更正记录").click();
  await p.getByPlaceholder("更正原因（必填）").fill("复测");
  await number.fill("0.52");
  await button("确认更正").click();
  await p.getByText("更正撤销", { exact: false }).first().waitFor();
  await p.keyboard.press("Escape");
  await p.getByText("已更正", { exact: false }).first().waitFor();
  await shot("records");
  await nav("巡检计划");
  await button("创建第一个巡检计划").click();
  await p.locator(".s3grid select").first().selectOption("YH");
  await button("预览计划").click();
  await button("确认发布").click();
  await p.getByText("复制配置").first().waitFor();
  await shot("plans");
  for (const tab of ["巡检记录", "巡检计划", "PDA 模拟"]) {
    await nav(tab);
    await p.locator(".s3card,.s3phone").first().waitFor();
    for (const width of [1280, 768, 390, 360]) {
      await p.setViewportSize({ width, height: 830 });
      await p.emulateMedia({ reducedMotion: "reduce" });
      await p.getByLabel("切换主题").click();
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        tab + width,
      );
    }
    await p.setViewportSize({ width: 1512, height: 984 });
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS browser S3 scan, numeric contract, draft, lost receipt, correction, plan and width matrix",
  );
} catch (e) {
  console.log(
    (
      await p
        .locator(".s3")
        .innerText()
        .catch(() => "")
    ).slice(0, 350),
    errors,
  );
  await shot("error");
  throw e;
} finally {
  server.kill();
  await browser.close();
}
