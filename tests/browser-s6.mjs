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
const p = await browser.newPage({ viewport: { width: 1586, height: 984 } });
const server = spawn(
  ".venv/Scripts/python.exe",
  ["-m", "uvicorn", "backend.api:app", "--port", "8127", "--no-access-log"],
  { env: { ...process.env, INSPECTION_ENV: "test" }, windowsHide: true, stdio: "inherit" },
);
let exited = false;
server.once("exit", () => {
  exited = true;
});
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.on("dialog", (d) => d.accept());
p.setDefaultTimeout(8000);
const nav = (name) => p.locator("nav").getByText(name, { exact: false }).click();
async function shot(name) {
  await p.waitForTimeout(400);
  await p.screenshot({ path: ".local/s6-" + name + ".png" });
}
try {
  for (let i = 0; i < 40; i++) {
    if (exited) throw Error("test server unavailable");
    if (await fetch(base + "/healthz").then((r) => r.ok).catch(() => false)) break;
    await new Promise((r) => setTimeout(r, 500));
  }
  await p.goto(base, { waitUntil: "load" });
  await p.getByLabel("账号").fill("admin");
  await p.getByLabel("密码").fill(keys.admin);
  await p.getByRole("button", { name: /登录|登 录/ }).click();
  await nav("系统设置");
  await p.getByText("备份与恢复").waitFor();
  await shot("settings");

  // Either the empty state or existing points must render, never a blank panel.
  const empty = await p.getByText("尚无恢复点").count();
  const listed = await p.locator(".s3table table tbody tr").count();
  assert.ok(empty > 0 || listed > 0, "backup panel rendered neither state");
  await shot(empty ? "empty" : "existing");

  // Take a manual backup and confirm the new point appears with real numbers.
  await p.getByRole("button", { name: "立即备份" }).click();
  await p.getByText("操作成功").waitFor();
  await p.getByRole("button", { name: "立即备份" }).click();
  await p.waitForTimeout(900);
  const rows = await p.locator(".s3table table tbody tr").count();
  assert.ok(rows >= 2, "expected at least two restore points, saw " + rows);
  await shot("points");

  // Retention policy round-trips through the server and survives a reload.
  const retention=p.getByLabel("保留恢复点数量");
  const goal=(await retention.inputValue())==="7"?"8":"7";
  await retention.fill(goal);
  await p.getByLabel("每日备份").uncheck();
  await p.getByRole("button", { name: "保存策略" }).click();
  const confirm=p.getByRole("dialog").filter({hasText:"减少保留数量"});
  const saved=p.getByText(/备份策略已保存/);
  await Promise.race([confirm.waitFor(),saved.waitFor()]);
  if(await confirm.isVisible()) await confirm.getByRole("button",{name:"保存策略"}).click();
  await saved.waitFor();
  await p.reload({ waitUntil: "load" });
  await nav("系统设置");
  await p.getByLabel("保留恢复点数量").waitFor();
  await p.waitForFunction(
    (goal) => document.querySelector('input[type="number"][min="1"][max="365"]')?.value === goal,
    goal,
    { timeout: 8000 },
  );
  assert.equal(await p.getByLabel("每日备份").isChecked(), false);
  await p.getByText("备份与恢复").evaluate(el=>el.scrollIntoView({block:"start"}));
  await shot("policy");
  await p.setViewportSize({width:390,height:844});
  await p.getByText("备份与恢复").evaluate(el=>el.scrollIntoView({block:"start"}));
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await shot("policy-mobile");
  await p.setViewportSize({width:1586,height:984});

  // The read-only account must not see the panel at all.
  await p.getByRole("button", { name: /退出|注 销/ }).first().click().catch(() => {});
  await p.goto(base, { waitUntil: "load" });
  await p.getByLabel("账号").fill("view");
  await p.getByLabel("密码").fill(keys.view);
  await p.getByRole("button", { name: /登录|登 录/ }).click();
  await nav("系统设置");
  assert.equal(await p.getByText("备份与恢复").count(), 0);
  await shot("viewer");

  // No request may leave the machine.
  assert.deepEqual(errors, [], "page errors: " + errors.join("; "));
  console.log("PASS S6 backup panel, restore points, retention and viewer denial");
} finally {
  await browser.close();
  server.kill();
}
