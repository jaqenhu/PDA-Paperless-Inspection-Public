import { useWork } from "./work";
import { Status } from "./Operations";
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { stamp, type Row } from "./Entry";
export default function Plans({ data, access, api, run, reload, busy }: Row) {
  const [catalog, load] = useState<Row>(),
    [preview, set] = useState<string[][]>(),
    [d, device] = useState(""),
    [until, end] = useState(""),
    [reason, why] = useState("");
  const [draft, keep] = useWork<Row | undefined>("plan", undefined, Boolean);
  const [previous, undo] = useState<Row>();
  const [message, tell] = useState("");
  const processes =
    catalog?.catalog.filter((x: Row) => x.kind === "process" && x.enabled) ??
    [];
  const process = processes.length === 1 ? processes[0].code : "";
  const preset = data.plans.find((p: Row) => p.process === process)?.config;
  const zone = preset?.zone || data.zone || "Asia/Shanghai";
  const defaults: Row = {
    process,
    mode: "每班",
    zone,
    effective: stamp(data.now, zone).slice(0, 10),
    anchor: "00:00",
    minutes: 240,
    width: 60,
    points: ["08:00", "14:00"],
    shifts: preset?.shifts ?? [
      { name: "白班", start: "08:00", end: "20:00" },
      { name: "夜班", start: "20:00", end: "08:00" },
    ],
  };
  const form = draft ?? defaults;
  const available = (catalog?.devices ?? []).filter(
    (x: Row) => !data.pauses.some((p: Row) => p.device === x.code),
  );
  const target = available.find((x: Row) => x.code === d);
  const future = new Date(until).getTime() > Date.now();
  const eligible =
    catalog?.devices.filter(
      (v: Row) => v.process === form.process && v.state === "在用",
    ).length ?? 0;
  const [creating, create] = useState(!!draft);
  useEffect(() => {
    run(async () => load(await api("catalog")));
  }, []);
  function patch(x: Row) {
    set(undefined);
    tell("");
    keep({ ...form, ...x });
  }
  function field(k: string, type = "text") {
    return (
      <input
        type={type}
        value={form[k]}
        onChange={(e) => patch({ [k]: e.target.value })}
      />
    );
  }
  function submit(publish: boolean) {
    tell("");
    run(async () => {
      const result = await access("plan?publish=" + publish, form);
      if (publish) {
        reload();
        tell("计划已发布");
        keep(undefined);
        undo(undefined);
        set(undefined);
      } else {
        keep(form);
        set(result);
      }
    });
  }
  const stats = data.stats;
  if (
    !creating &&
    !data.plans.length &&
    !data.tasks.length &&
    !data.pauses.length
  )
    return (
      <div className="s3card">
        <h2>尚未设置巡检计划</h2>
        <p>
          设置后将自动生成任务，统计完成率和漏检设备。现在也可以直接扫码巡检。
        </p>
        <button
          className="s3primary"
          disabled={busy}
          onClick={() => create(true)}
        >
          创建第一个巡检计划
        </button>
      </div>
    );
  return (
    <>
      {message && <p role="status">{message}</p>}
      {!!data.tasks.length && (
        <>
          <div className="s3row">
            <h2>任务统计 · 全部生产日</h2>
            <button className="link" onClick={reload}>
              <RefreshCw size={18} />
              刷新
            </button>
          </div>
          <div className="s3stats">
            {Object.entries({
              due: "应检",
              done: "已完成",
              pending: "待检",
              missed: "当前漏检",
              ever: "曾漏检",
              exempt: "豁免",
              rate: "完成率",
              timely: "按时率",
            }).map(([k, v]) => (
              <div key={k} data-state={v}>
                <b>
                  {stats[k] === null
                    ? "—"
                    : stats[k] + (["rate", "timely"].includes(k) ? "%" : "")}
                </b>
                {v}
              </div>
            ))}
          </div>
        </>
      )}
      <div className="s3pair">
        <div className="s3card">
          <h2>计划配置</h2>
          {previous && (
            <button
              className="link"
              disabled={busy}
              onClick={() => {
                patch(previous);
                undo(undefined);
              }}
            >
              撤销上一步
            </button>
          )}
          {draft && (
            <button
              className="link"
              disabled={busy}
              onClick={() => {
                undo(form);
                keep(undefined);
                set(undefined);
              }}
            >
              重置配置
            </button>
          )}
          <fieldset
            disabled={busy}
            style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
          >
            <div className="s3grid">
              <label>
                适用工序
                <select
                  value={form.process}
                  onChange={(e) => {
                    const process = e.target.value;
                    const saved = data.plans.find(
                      (p: Row) => p.process === process,
                    );
                    patch({
                      process,
                      ...(saved && !draft
                        ? {
                            zone: saved.config.zone,
                            shifts: saved.config.shifts,
                            effective: stamp(data.now, saved.config.zone).slice(
                              0,
                              10,
                            ),
                          }
                        : {}),
                    });
                  }}
                >
                  <option value="">选择工序</option>
                  {catalog?.catalog
                    .filter((x: Row) => x.kind === "process" && x.enabled)
                    .map((x: Row) => (
                      <option key={x.code} value={x.code}>
                        {x.name}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                巡检周期
                <select
                  value={form.mode}
                  onChange={(e) => patch({ mode: e.target.value })}
                >
                  {["每日", "每班", "固定间隔", "固定时点", "不排班次任务"].map(
                    (v) => (
                      <option key={v}>{v}</option>
                    ),
                  )}
                </select>
              </label>
              <label>生效日期{field("effective", "date")}</label>
              <details>
                <summary>工厂时区 · {form.zone}</summary>
                <label>时区名称{field("zone")}</label>
              </details>
              {["固定间隔", "每日"].includes(form.mode) && (
                <label>开始时间{field("anchor", "time")}</label>
              )}
              {form.mode === "固定间隔" && (
                <label>间隔分钟{field("minutes", "number")}</label>
              )}
              {form.mode === "固定时点" && (
                <>
                  <label>
                    时点（逗号分隔）
                    <input
                      value={form.points.join(",")}
                      onChange={(e) =>
                        patch({ points: e.target.value.split(/[,，]/) })
                      }
                    />
                  </label>
                  <label>窗口分钟{field("width", "number")}</label>
                </>
              )}
            </div>
            <details key={form.mode} open={form.mode === "每班"}>
              <summary>班次设置 · {form.shifts.length} 个班次</summary>
              <div className="s3row">
                <button
                  className="link"
                  onClick={() =>
                    patch({
                      shifts: [
                        ...form.shifts,
                        { name: "", start: "08:00", end: "16:00" },
                      ],
                    })
                  }
                >
                  ＋ 添加班次
                </button>
              </div>
              {form.shifts.map((s: Row, i: number) => (
                <div key={i} className="s3shift">
                  {["name", "start", "end"].map((k) => (
                    <input
                      key={k}
                      aria-label={
                        k === "name"
                          ? "班次名称"
                          : k === "start"
                            ? "开始时间"
                            : "结束时间"
                      }
                      type={k === "name" ? "text" : "time"}
                      value={s[k]}
                      onChange={(e) =>
                        patch({
                          shifts: form.shifts.map((x: Row, j: number) =>
                            i === j ? { ...s, [k]: e.target.value } : x,
                          ),
                        })
                      }
                    />
                  ))}
                  <button
                    onClick={() =>
                      patch({
                        shifts: form.shifts.filter(
                          (_: Row, j: number) => i !== j,
                        ),
                      })
                    }
                  >
                    移除
                  </button>
                </div>
              ))}
            </details>
          </fieldset>
          {form.process && (
            <p>
              {processes.find((x: Row) => x.code === form.process)?.name ||
                form.process}{" "}
              · {form.mode} · 当前在用设备 {eligible} 台
            </p>
          )}
          {preview && (
            <div>
              <b>计划预览 · 当前已开始的任务保留至截止</b>
              {!preview.length && <p>无任务窗口</p>}
              {preview.map(([a, b]) => (
                <p key={a}>
                  {stamp(a, form.zone)} — {stamp(b, form.zone)}
                </p>
              ))}
            </div>
          )}
          <button
            disabled={
              busy ||
              !form.process ||
              !form.effective ||
              !form.zone ||
              (form.mode === "每班" && !form.shifts.length)
            }
            className="s3primary"
            onClick={() => submit(!!preview)}
          >
            {preview ? "确认发布" : "预览计划"}
          </button>
        </div>
        <div className="s3card">
          <h2>已发布计划</h2>
          {!data.plans.length && <p>暂未配置计划，仍可正常巡检。</p>}
          {data.plans.map((p: Row) => (
            <div key={p.id} className="s3row">
              <b>
                {p.process} · {p.config.mode}
              </b>
              {stamp(p.effective, p.config.zone)}
              <button
                className="link"
                disabled={busy}
                onClick={() => {
                  undo(form);
                  patch({
                    ...p.config,
                    effective: stamp(data.now, p.config.zone).slice(0, 10),
                  });
                }}
              >
                复制配置
              </button>
            </div>
          ))}
          <details>
            <summary>暂停任务</summary>
            <fieldset
              disabled={busy}
              style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
            >
              <select value={d} onChange={(e) => device(e.target.value)}>
                <option value="">请选择设备</option>
                {available.map((x: Row) => (
                  <option key={x.code} value={x.code}>
                    {x.code} · {x.name}
                  </option>
                ))}
              </select>
              <label>
                恢复时间（本机时间）
                <input
                  type="datetime-local"
                  value={until}
                  onChange={(e) => end(e.target.value)}
                />
              </label>
              <button
                className="link"
                onClick={() => {
                  const tomorrow = new Date();
                  tomorrow.setDate(tomorrow.getDate() + 1);
                  tomorrow.setHours(0, 0, 0, 0);
                  end(
                    stamp(
                      tomorrow.toISOString(),
                      Intl.DateTimeFormat().resolvedOptions().timeZone,
                    ).replace(" ", "T"),
                  );
                }}
              >
                至明天零点
              </button>
              {until && !future && <p role="alert">恢复时间须晚于当前时间</p>}
              <label>
                暂停原因（必填）
                <input
                  placeholder="暂停原因"
                  value={reason}
                  onChange={(e) => why(e.target.value)}
                />
              </label>
              <button
                className="s3chip"
                disabled={busy || !target || !future || !reason.trim()}
                onClick={() =>
                  run(async () => {
                    await access("pause", {
                      device: d,
                      reason,
                      until: new Date(until).toISOString(),
                    });
                    device("");
                    end("");
                    why("");
                    tell(d + " 已暂停");
                    reload();
                  })
                }
              >
                确认暂停
              </button>
            </fieldset>
          </details>
          {data.pauses.map((p: Row) => (
            <div className="s3row" key={p.id}>
              {p.device} · {p.reason} ·{" "}
              {new Date(p.ends).toLocaleString("zh-CN")} 恢复
              <button
                className="link"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await access("resume/" + p.id, {});
                    tell(p.device + " 已恢复");
                    reload();
                  })
                }
              >
                恢复
              </button>
            </div>
          ))}
        </div>
      </div>
      {!!data.tasks.length && (
        <div className="s3card">
          <h2>任务明细</h2>
          <div className="s3table">
            <table>
              <thead>
                <tr>
                  {[
                    "设备",
                    "工序",
                    "生产日",
                    "班次",
                    "开始",
                    "截止",
                    "状态",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.tasks.map((t: Row) => (
                  <tr key={t.id}>
                    <td>{t.device}</td>
                    <td>{t.process}</td>
                    <td>{t.production}</td>
                    <td>{t.shift}</td>
                    <td>{stamp(t.starts, t.zone)}</td>
                    <td>{stamp(t.ends, t.zone)}</td>
                    <td>
                      <Status v={t.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
