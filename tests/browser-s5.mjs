import { chromium } from "playwright";
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import assert from "node:assert/strict";
const base = "http://127.0.0.1:8127";
execFileSync(
  ".venv/Scripts/python.exe",
  [
    "-c",
    "import sys; sys.path.insert(0,'tests'); from test_s5 import reset_catalog, sample, login; reset_catalog(); sample(login(),True)",
  ],
  { env: { ...process.env, INSPECTION_ENV: "test" }, windowsHide: true },
);
const keys = JSON.parse(fs.readFileSync(".local/test-accounts.json", "utf8"));
const browser = await chromium.launch({ channel: "chrome" });
const p = await browser.newPage({ viewport: { width: 1586, height: 984 } });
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
const nav = (name) =>
  p.locator("nav").getByText(name, { exact: false }).click();
async function shot(name) {
  await p.waitForTimeout(380);
  await p.screenshot({ path: ".local/s5-" + name + ".png" });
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
  await p.addInitScript(() => {
    const Source = window.EventSource;
    window.EventSource = class extends Source {
      constructor(...args) {
        super(...args);
        window.s5Source = this;
      }
    };
  });
  await p.goto(base);
  await p.getByPlaceholder("请输入账号").fill("admin");
  await p.getByPlaceholder("请输入密码").fill(keys.admin);
  await p.locator("form button[type=submit]").click();
  await button("本月").waitFor();
  await p
    .locator(".op-metrics button")
    .first()
    .waitFor({ timeout: 3000 })
    .catch(() => {});
  await p.getByLabel("统计日期").fill("2026-12-25");
  await p.getByLabel("统计日期").blur();
  await shot("dashboard");
  const frames = p.evaluate(
    () =>
      new Promise((resolve) => {
        const times = [];
        function frame(t) {
          times.push(t);
          if (times.length < 91) requestAnimationFrame(frame);
          else resolve(times.slice(1).map((t, i) => t - times[i]));
        }
        requestAnimationFrame(frame);
      }),
  );
  await nav("巡检记录");
  const gaps = await frames;
  fs.writeFileSync(".local/s5-frames.json", JSON.stringify(gaps));
  console.log("frames p95/max", gaps.sort((a, b) => a - b)[85], gaps[89]);
  await p.getByLabel("月份").fill("2026-12");
  await button("详情").first().waitFor();
  await p.getByLabel("月份").blur();
  await shot("records");
  for (const name of ["设备月表", "全部记录", "工序汇总"]) {
    await button(name).click();
    if (name === "工序汇总")
      await p.getByLabel("工序", { exact: true }).selectOption("YH");
    const [d] = await Promise.all([
      p.waitForEvent("download", { timeout: 5000 }),
      button("导出 Excel").click(),
    ]);
    assert.equal(await d.failure(), null);
  }
  await nav("异常中心");
  await p.locator("#issue-note").waitFor();
  await shot("issues");
  await button("切换主题").click();
  await shot("dark");
  await button("切换主题").click();
  const headers = { "X-Inspection": "1" };
  const api = async (route, data) => {
    const res = await p.request.fetch(base + "/api/v1/inspection/" + route, {
      headers,
      method: data ? "POST" : "GET",
      data,
    });
    assert(res.ok(), await res.text());
    return res.json();
  };
  const { data } = (await api("overview")).samples.find(
    (x) => x.code === "JB-001",
  );
  const ctx = await api("scan", { data });
  await api("submit", {
    data,
    context: ctx.context,
    repeat: ctx.repeat,
    receipt: crypto.randomUUID(),
    answers: {
      pressure: { value: "0.69" },
      sound: { value: "正常" },
      hold: { value: "6" },
    },
  });
  await p
    .getByText(/新增 .*项异常/)
    .first()
    .waitFor();
  await p.getByLabel("关闭提醒").click();
  assert(await button("确认已处理").isDisabled());
  await p.locator("#issue-note").fill("已复测并检查调压阀");
  await button("确认已处理").click();
  await button("已处理").click();
  await p
    .getByText(/已复测并检查调压阀/)
    .first()
    .waitFor();
  await p.evaluate(() => window.s5Source.dispatchEvent(new Event("error")));
  const next = await api("scan", { data });
  await api("submit", {
    data,
    context: next.context,
    repeat: next.repeat,
    receipt: crypto.randomUUID(),
    answers: {
      pressure: { value: "0.75" },
      sound: { value: "正常" },
      hold: { value: "6" },
    },
  });
  await p
    .getByText(/新增 1 项异常/)
    .first()
    .waitFor({ timeout: 8500 });
  await p.getByLabel("关闭提醒").click();
  for (const name of ["异常中心", "巡检记录", "巡检概览"]) {
    await nav(name);
    for (const width of [360, 768, 1280, 1920]) {
      await p.setViewportSize({ width, height: 900 });
      await p.waitForTimeout(220);
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        name + width,
      );
    }
  }
  // Build a full page through the normal receipt path, without affecting development data.
  for (let i = 0; i < 90; i++) {
    const scan = await api("scan", { data });
    await api("submit", {
      data,
      context: scan.context,
      repeat: scan.repeat,
      receipt: crypto.randomUUID(),
      answers: {
        pressure: { value: "0.52" },
        sound: { value: "正常" },
        hold: { value: "6" },
      },
    });
  }
  await p.setViewportSize({ width: 1440, height: 860 });
  await nav("巡检记录");
  await button("全部记录").click();
  await button("详情").first().waitFor();
  await p.locator(".ant-pagination-options .ant-select").first().click();
  await p
    .locator(".ant-select-item-option")
    .filter({ hasText: /100/ })
    .first()
    .click();
  await p.locator(".op-records tbody tr").nth(99).waitFor();
  const full = !!process.env.S6_PERF;
  for (let round = 1; round <= (full ? 3 : 1); round++) {
    for (const reducedMotion of ["no-preference", "reduce"]) {
      await p.emulateMedia({ reducedMotion });
      await p.waitForTimeout(400);
      assert.equal(await p.locator(".op-records tbody tr").count(), 100);
      const samples = await p.evaluate(async (full) => {
        const table = document.querySelector(".op-records");
        const times = [];
        const long = [];
        const observer = new PerformanceObserver((l) =>
          long.push(...l.getEntries().map((x) => x.duration)),
        );
        observer.observe({ type: "longtask" });
        for (
          let i = 0;
          full ? i < 2 || times.at(-1) - times[0] < 30000 : i < 181;
          i++
        ) {
          times.push(await new Promise(requestAnimationFrame));
          table.scrollTop =
            ((table.scrollHeight - table.clientHeight) *
              (1 - Math.cos((Math.PI * i) / 90))) /
            2;
        }
        observer.disconnect();
        return {
          height: table.scrollHeight - table.clientHeight,
          long,
          intervals: times.slice(1).map((x, i) => x - times[i]),
        };
      }, full);
      assert(samples.height > 0);
      fs.writeFileSync(
        (full ? ".local/s6-" + round + "-" : ".local/s5-") +
          reducedMotion +
          ".json",
        JSON.stringify(samples),
      );
      const sorted = samples.intervals.sort((a, b) => a - b);
      console.log(
        reducedMotion,
        samples.height,
        sorted[Math.ceil((sorted.length * 50) / 100) - 1],
        sorted[Math.ceil((sorted.length * 95) / 100) - 1],
        sorted[Math.ceil((sorted.length * 99) / 100) - 1],
        sorted[Math.ceil((sorted.length * 100) / 100) - 1],
        samples.long,
      );
    }
  }
  assert.deepEqual(errors, []);
  console.log("PASS S5 reports, exports, SSE, handling, layout");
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
