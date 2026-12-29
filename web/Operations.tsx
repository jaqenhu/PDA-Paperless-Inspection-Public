import { useWork, useConfirm } from "./work";

import { readJson } from "./response";
import { useState, useEffect, useRef } from "react";
import { Modal, Pagination, Select, Switch } from "antd";
import {
  RefreshCw,
  Download,
  TriangleAlert,
  CalendarDays,
  Clock3,
  ClipboardCheck,
  ChevronRight,
  Bell,
} from "lucide-react";
import type { Row, Api } from "./Entry";
import "./operations.css";

export function useInbox(api: Api, session?: string) {
  const [pulse, set] = useState<Row>({ ids: [] }),
    [news, alert] = useState(0),
    [stale, mark] = useState(false);
  useEffect(() => {
    set({ ids: [] });
    alert(0);
    mark(false);
    if (!session) return;
    let active = true,
      previous: Set<number> | undefined,
      timer = 0,
      source: EventSource | undefined;
    function take(p: Row) {
      if (!active) return;
      if (previous) {
        const n = p.ids.filter((id: number) => !previous!.has(id)).length;
        if (n) alert((x) => x + n);
      }
      previous = new Set(p.ids);
      set((old) => (JSON.stringify(old) === JSON.stringify(p) ? old : p));
      mark(false);
    }
    async function poll() {
      try {
        take(await api("ops/pulse"));
      } catch {
        if (active) mark(true);
      }
      if (active) timer = window.setTimeout(poll, 5000);
    }
    if (typeof EventSource === "undefined") poll();
    else {
      source = new EventSource("/api/v1/ops/events");
      source.onmessage = (e) => take(JSON.parse(e.data));
      source.addEventListener("locked", () => {
        source?.close();
        if (active) window.dispatchEvent(new Event("locked"));
      });
      source.onerror = () => {
        source?.close();
        if (active) {
          mark(true);
          poll();
        }
      };
    }
    return () => {
      active = false;
      source?.close();
      clearTimeout(timer);
    };
  }, [session]);
  return { pulse, news, alert, stale };
}
export function Inbox({ inbox, navigate }: Row) {
  const { pulse, news, alert, stale } = inbox;
  function open() {
    alert(0);
    navigate(13);
  }
  return (
    <>
      <button className="icon s5bell" aria-label="异常提醒" onClick={open}>
        <Bell />
        {pulse.ids.length > 0 && <em>{pulse.ids.length}</em>}
      </button>
      {(news > 0 || stale) && (
        <div className="s5notice" aria-live="polite">
          {stale ? (
            "提醒连接中断 · 正在重试"
          ) : (
            <>
              新增 {news} 项异常{" "}
              <button className="link" onClick={open}>
                查看异常
              </button>
              <button aria-label="关闭提醒" onClick={() => alert(0)}>
                ×
              </button>
            </>
          )}
        </div>
      )}
    </>
  );
}
async function download(kind: string, q: Row) {
  const r = await fetch("/api/v1/ops/export/" + kind, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Inspection": "1" },
    body: JSON.stringify(q),
  });
  if (!r.ok) await readJson(r);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download =
    (
      {
        A: "设备月表",
        B: "多设备月表",
        C: "工序汇总",
        D: "筛选结果",
        E: "异常处理",
        F: "基础档案",
      } as Row
    )[kind] +
    "-" +
    (q.start || day()) +
    ".xlsx";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const day = (d = new Date()) =>
  d.toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
function range(date: string, mode: string) {
  const d = new Date(date + "T12:00:00+08:00");
  if (mode === "本月") {
    const next = new Date(date.slice(0, 7) + "-01T12:00:00Z");
    next.setUTCMonth(next.getUTCMonth() + 1);
    next.setUTCDate(0);
    return { start: date.slice(0, 7) + "-01", end: day(next) };
  }
  if (mode === "本周") {
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
    const start = day(d);
    d.setUTCDate(d.getUTCDate() + 6);
    return { start, end: day(d) };
  }
  return { start: date, end: date };
}
function useFetch(api: Api, kind: string, q: Row, tick: number) {
  const [data, set] = useState<Row>(),
    [err, fail] = useState(""),
    [busy, wait] = useState(false);
  const value = JSON.stringify(q);
  useEffect(() => {
    let ok = true;
    wait(true);
    fail("");
    api("ops/reports/" + kind, JSON.parse(value))
      .then((r) => {
        if (ok) set(r);
      })
      .catch((e) => {
        if (ok) fail(e.message);
      })
      .finally(() => {
        if (ok) wait(false);
      });
    return () => {
      ok = false;
    };
  }, [kind, value, tick]);
  return { data, err, busy };
}
function Tabs({ names, current, select }: Row) {
  return (
    <div className="op-tabs">
      {names.map((n: string) => (
        <button key={n} aria-pressed={n === current} onClick={() => select(n)}>
          {n}
        </button>
      ))}
    </div>
  );
}
export function IssueEditor({
  id,
  note,
  change,
  save,
  busy,
  blocked,
  dialog = false,
}: Row) {
  const [collapsed, fold] = useState(dialog && !note);
  const inputId = dialog ? "detail-note-" + id : "issue-note";
  if (collapsed)
    return (
      <button className="link" onClick={() => fold(false)}>
        {note ? "继续填写处理说明" : "填写处理说明"}
      </button>
    );
  return (
    <div className="ops">
      <label htmlFor={inputId}>处理说明（必填）</label>
      <textarea
        id={inputId}
        value={note}
        disabled={busy}
        rows={4}
        maxLength={500}
        placeholder="记录处理过程和复测结果"
        onChange={(e) => change(e.target.value)}
      />
      <div className="op-actions">
        <button disabled={busy} onClick={() => fold(true)}>
          收起
        </button>
        <button
          className="op-blue"
          disabled={busy || blocked || !note.trim()}
          onClick={save}
        >
          {busy ? "正在处理…" : "确认已处理"}
        </button>
      </div>
    </div>
  );
}
export function Status({ v }: { v: string }) {
  return (
    <span
      className={
        "op-status " +
        (["正常", "已处理", "按时完成", "已补检"].includes(v)
          ? "positive"
          : ["异常", "漏检"].includes(v)
            ? "negative"
            : ["豁免", "更正撤销", "停用"].includes(v)
              ? "neutral"
              : "")
      }
    >
      {v}
    </span>
  );
}
function NoData({ busy, err }: Row) {
  return (
    <div className="empty">{busy ? "正在加载…" : err || "暂无匹配数据"}</div>
  );
}
function DeviceTime({ v }: { v: string }) {
  return (
    <span>
      {v.slice(5, 10)}　{v.slice(11, 16)}
    </span>
  );
}
function Filters({ q, set, meta, issue, month, mode }: Row) {
  const select = (
    key: string,
    name: string,
    items: Row[],
    id: string,
    label: string,
  ) => (
    <select
      aria-label={name}
      value={q[key] || ""}
      onChange={(e) => set({ [key]: e.target.value })}
    >
      <option value="">全部{name}</option>
      {items.map((x) => (
        <option key={x[id]} value={x[id]}>
          {x[label]}
        </option>
      ))}
    </select>
  );
  const cat = (kind: string) =>
    meta.catalog.filter((x: Row) => x.kind === kind);
  return (
    <>
      {month ? (
        <input
          type="month"
          aria-label="月份"
          required
          value={q.start?.slice(0, 7) || ""}
          onChange={(e) => {
            if (e.target.value) set(range(e.target.value + "-01", "本月"));
          }}
        />
      ) : (
        <>
          <input
            type="date"
            aria-label="开始日期"
            title={issue ? "发现日期起" : "开始日期"}
            value={q.start || ""}
            onChange={(e) => set({ start: e.target.value || null })}
          />
          至
          <input
            type="date"
            aria-label="结束日期"
            value={q.end || ""}
            onChange={(e) => set({ end: e.target.value || null })}
          />
        </>
      )}
      {!issue && (
        <select
          aria-label="日期口径"
          value={Number(!!q.natural)}
          onChange={(e) => set({ natural: e.target.value === "1" })}
        >
          <option value="0">生产日</option>
          <option value="1">自然日</option>
        </select>
      )}
      {mode === "设备月表" ? (
        <Select
          mode="multiple"
          aria-label="选择设备"
          style={{ minWidth: 185, maxWidth: "100%" }}
          placeholder="全部设备"
          maxTagCount={1}
          allowClear
          value={q.devices || []}
          options={meta.devices.map((d: Row) => ({
            value: d.code,
            label: d.code,
          }))}
          onChange={(v) => set({ devices: v })}
        />
      ) : (
        <input
          aria-label="设备搜索"
          placeholder="搜索设备编号或名称"
          value={q.search || ""}
          onChange={(e) => set({ search: e.target.value })}
        />
      )}
      {mode !== "设备月表" &&
        select("process", "工序", cat("process"), "code", "name")}
      {!issue &&
        select(
          "shift",
          "班次",
          meta.shifts.map((s: string) => ({ s })),
          "s",
          "s",
        )}
      {mode !== "设备月表" && (
        <>
          {select("project", "项目", cat("project"), "code", "name")}
          {select("actor", "人员", meta.users, "id", "name")}
        </>
      )}
      {mode === "全部记录" &&
        select(
          "status",
          "判定",
          ["正常", "异常", "含未检测项", "待核对"].map((s) => ({ s })),
          "s",
          "s",
        )}
    </>
  );
}
function RecordTable({ data, read, mode }: Row) {
  const fields: Row[] = mode === "设备月表" ? data.fields : [];
  const labels = [
    "日期",
    "时间",
    "设备",
    "班次",
    "工序",
    "项目",
    ...fields.map((f) => f.label + (f.unit ? " (" + f.unit + ")" : "")),
    "判定",
    "巡检人",
    "操作",
  ];
  return (
    <div className="s3table op-records">
      <table>
        <thead>
          <tr>
            {labels.map((v, i) => (
              <th key={i}>{v}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r: Row) => (
            <tr key={r.id} className={r.status === "异常" ? "s3fault" : ""}>
              <td title={"生产日 " + r.production}>{r.time.slice(5, 10)}</td>
              <td title={r.time}>{r.time.slice(11, 16)}</td>
              <td>{r.device}</td>
              <td>{r.shift}</td>
              <td>{r.processName}</td>
              <td>{r.project || "通用"}</td>
              {fields.map((f) => (
                <td
                  key={f.key}
                  className={f.type === "数值" ? "op-number" : ""}
                  title={f.code}
                >
                  {r.values[f.key] ?? "—"}
                </td>
              ))}
              <td>
                <Status v={r.status} />
              </td>
              <td>
                {r.actor}
                {r.substitute ? " · 代检" : ""}
              </td>
              <td>
                {r.rev > 1 && <small>已更正</small>}
                <button className="link" onClick={() => read(r.id)}>
                  详情
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Reports({
  api,
  user,
  issue = false,
  read,
  tick = 0,
  initialId,
  issueRefresh,
  onSelect,
  notes,
  write,
}: Row) {
  const monthChanged = useRef(false);
  const filters = useRef<Record<string, Row>>({});
  const [mode, select] = useState(issue ? "待处理" : "设备月表"),
    [meta, metaSet] = useState<Row>(),
    [q, query] = useState<Row>(
      issue ? { status: "待处理" } : range(day(), "本月"),
    );
  const [page, paginate] = useState(1),
    [size, limit] = useState(20),
    [n, bump] = useState(0),
    [error, fail] = useState(""),
    [saving, save] = useState(false),
    [focus, pick] = useState<number>(initialId);
  const ask = useConfirm();
  const [accepted, accept] = useState(tick);
  const reloadIssues = () => {
    accept(tick);
    bump(n + 1);
  };
  const [searchText, search] = useState("");
  useEffect(() => {
    if (mode === "设备月表" || searchText === (q.search || "")) return;
    const timer = setTimeout(() => set({ search: searchText }), 280);
    return () => clearTimeout(timer);
  }, [searchText, mode, q.search]);
  const searching = mode !== "设备月表" && searchText !== (q.search || "");
  const { data, busy, err } = useFetch(
    api,
    issue ? "issues" : "records",
    { ...q, page, size },
    issue ? accepted + n : tick + n,
  );
  useEffect(() => {
    api("ops/filters")
      .then(metaSet)
      .catch((e: Error) => fail(e.message));
  }, [n]);
  const names = issue
    ? ["待处理", "已处理", "全部"]
    : ["设备月表", "全部记录", "工序汇总"];
  function set(o: Row) {
    if (mode === "设备月表" && "start" in o) monthChanged.current = true;
    query((old: Row) => ({ ...old, ...o }));
    paginate(1);
    pick(0);
    fail("");
  }
  async function action(fn: () => Promise<void>) {
    save(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      save(false);
    }
  }
  const x = focus
    ? data?.rows.find((r: Row) => r.fid === focus)
    : data?.rows[0];

  const lastRefresh = useRef(issueRefresh);
  useEffect(() => {
    if (issue && issueRefresh !== lastRefresh.current) {
      lastRefresh.current = issueRefresh;
      if (x) pick(x.fid);
      reloadIssues();
    }
  }, [issueRefresh]);
  const kind = issue
    ? "E"
    : mode === "设备月表"
      ? q.devices?.length === 1
        ? "A"
        : "B"
      : mode === "工序汇总"
        ? "C"
        : "D";
  const note = notes[x?.fid] || "";
  const permitted = user.role === "admin" || user.can_export;
  return (
    <div className="s3 ops">
      <Tabs
        names={names}
        current={mode}
        select={(m: string) => {
          if (m === mode) return;
          const current =
            mode === "设备月表" ? q : { ...q, search: searchText };
          filters.current[mode] = current;
          const shared: Row = { natural: q.natural, shift: q.shift };
          if (m !== "设备月表") {
            if (
              mode !== "设备月表" ||
              monthChanged.current ||
              !filters.current[m]
            )
              Object.assign(shared, { start: q.start, end: q.end });
            if (mode !== "设备月表")
              for (const key of ["process", "actor", "project", "search"])
                shared[key] = current[key];
          } else if (
            q.start &&
            q.end &&
            q.start.slice(0, 7) === q.end.slice(0, 7)
          ) {
            Object.assign(shared, range(q.start, "本月"));
          }
          const next: Row = issue
            ? { ...current, status: m === "全部" ? "" : m }
            : {
                ...(filters.current[m] ??
                  (m === "设备月表" ? range(day(), "本月") : {})),
                ...shared,
              };
          monthChanged.current = false;
          search(next.search || "");
          select(m);
          query(next);
          paginate(1);
          pick(0);
          fail("");
        }}
      />
      <div className="s3bar">
        {meta && (
          <Filters
            {...{
              q: { ...q, search: searchText },
              set: (v: Row) => ("search" in v ? search(v.search) : set(v)),
              meta,
              mode,
              issue,
              month: mode === "设备月表",
            }}
          />
        )}
        <button
          aria-label="刷新数据"
          className="link"
          onClick={() => {
            if (issue && x) pick(x.fid);
            reloadIssues();
          }}
        >
          <RefreshCw size={18} />
        </button>
        {permitted && !issue && mode === "全部记录" && (
          <button
            className="link"
            disabled={saving}
            onClick={() => action(() => download("F", {}))}
          >
            导出档案
          </button>
        )}
        {permitted && (
          <button
            className="op-blue"
            title={kind === "C" && !q.process ? "请先选择工序" : undefined}
            disabled={
              searching ||
              busy ||
              saving ||
              !!err ||
              (kind === "C" && !q.process)
            }
            onClick={() => action(() => download(kind, q))}
          >
            <Download size={17} />
            {kind === "C" && !q.process ? "请先选择工序" : "导出 Excel"}
          </button>
        )}
      </div>
      {issue &&
        Object.entries(notes).some(([id, v]) => v && Number(id) !== x?.fid) && (
          <details>
            <summary>其他未提交的处理说明</summary>
            {Object.entries(notes)
              .filter(([id, v]) => v && Number(id) !== x?.fid)
              .map(([id, v]) => (
                <p key={id}>
                  异常 #{id} · {String(v)}{" "}
                  <button
                    className="link"
                    onClick={async () => {
                      if (await ask("删除这条未提交的处理说明？"))
                        write({ ...notes, [id]: "" });
                    }}
                  >
                    删除草稿
                  </button>
                </p>
              ))}
          </details>
        )}
      {issue && tick !== accepted && (
        <button
          className="link"
          onClick={() => {
            if (x) pick(x.fid);
            reloadIssues();
          }}
        >
          异常列表已更新，点击刷新
        </button>
      )}
      {(error || err) && (
        <p role="alert">{error || err + " · 结果可能已过期"}</p>
      )}
      {(busy || searching) && data && <small>正在更新…</small>}
      {data && !busy && !searching && !err && !issue && (
        <small>
          当前筛选结果 · {data.total} 条 · {data.devices} 台设备
          {permitted ? " · 导出包含所有分页" : ""}
        </small>
      )}
      {issue && data && !busy && focus && !x ? (
        <div className="s3card" role="status">
          当前异常已不在本页，请重新选择。
          {notes[focus] && <p>原处理说明（本页暂存） {notes[focus]}</p>}
          <button
            className="link"
            onClick={() => {
              pick(0);
              paginate(1);
            }}
          >
            返回异常列表
          </button>
        </div>
      ) : !data?.rows.length || (issue && !x) ? (
        <div className="s3card">
          <NoData {...{ busy, err }} />
        </div>
      ) : issue ? (
        <div className="op-issues">
          <div className="s3card op-list">
            {data.rows.map((v: Row) => (
              <button
                key={v.fid}
                aria-pressed={v.fid === x.fid}
                onClick={() => {
                  pick(v.fid);
                  onSelect?.(v.fid);
                  fail("");
                }}
              >
                <TriangleAlert />
                <span>
                  <b>
                    {v.device}　{v.name}
                  </b>
                  <small>
                    {v.label} · {v.direction}
                  </small>
                </span>
                <span title={v.time}>{v.time.slice(5, 16)}</span>
                <ChevronRight size={16} />
              </button>
            ))}
          </div>
          <div className="s3card op-detail" key={x.fid}>
            <div className="s3row">
              <h2>
                异常处理　
                <Status v={x.status} />
              </h2>
              <button className="link" onClick={() => read(x.id)}>
                原始记录 #{x.id}
              </button>
            </div>
            <h2>
              {x.device}　{x.name}
            </h2>
            <p>
              {x.processName} · 项目 {x.project || "通用"} · {x.actor}　{x.time}
            </p>
            <div className="op-measure">
              <div>
                {x.label}
                <b>
                  {x.value} {x.unit}
                </b>
              </div>
              <div>
                标准范围<b>{x.standard}</b>
              </div>
              <div>
                异常原因<b>{x.direction}</b>
              </div>
            </div>
            <p>现场说明　{x.description || "未填写"}</p>
            {x.handled_by && (
              <>
                <p>
                  处理人　{x.handled_by}　{x.handled}
                </p>
                <p>处理说明　{x.note}</p>
              </>
            )}
            {x.status === "待处理" && user.role === "admin" && (
              <IssueEditor
                id={x.fid}
                note={note}
                busy={saving}
                blocked={busy || searching || !!err}
                change={(value: string) => {
                  pick(x.fid);
                  write({ ...notes, [x.fid]: value });
                }}
                save={() =>
                  action(async () => {
                    await api("inspection/handle/" + x.fid, { reason: note });
                    write((current: Row) => ({ ...current, [x.fid]: "" }));
                    pick(0);
                    reloadIssues();
                    if (data.rows.length === 1 && page > 1) paginate(page - 1);
                  })
                }
              />
            )}
          </div>
        </div>
      ) : (
        <div className="s3card">
          <h2>
            {mode === "设备月表"
              ? (q.devices?.length === 1
                  ? q.devices[0] + " " + data.rows[0].name
                  : q.devices?.length
                    ? "已选 " + q.devices.length + " 台设备"
                    : "全部设备") + " · 月度巡检记录"
              : mode}
          </h2>
          <RecordTable {...{ data, read, mode }} />
        </div>
      )}
      {data && (
        <div className="s3row">
          <span>
            共 {data.total} 条 · {data.devices} 台设备
          </span>
          <Pagination
            current={page}
            pageSize={size}
            size="small"
            total={data.total}
            showSizeChanger
            onChange={(p, s) => {
              pick(0);
              limit(s);
              paginate(p);
            }}
          />
        </div>
      )}
    </div>
  );
}

export function Policy({ user, api, refresh }: Row) {
  const [draft, set] = useWork<Row | undefined>("settings", undefined, Boolean);
  const prefs: Row = draft ?? {
    minutes: 10,
    photos: 20,
    photoKb: 2048,
    title: "设备巡检",
    company: "",
    voice: false,
    logo: "",
    ...user.options,
  };
  const [users, load] = useState<Row[]>([]),
    [info, tell] = useState(""),
    [busy, wait] = useState(false);
  const fetchUsers = () =>
    api("ops/filters").then((x: Row) =>
      load(x.users.filter((y: Row) => y.role === "viewer")),
    );
  useEffect(() => {
    fetchUsers().catch((e: Error) => tell(e.message));
  }, []);
  async function run(fn: () => Promise<any>, message = "导出权限已更新") {
    wait(true);
    tell("");
    try {
      await fn();
      tell(message);
    } catch (e) {
      tell((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="s3 ops">
      <div className="s3card">
        <h2>车间业务设置</h2>
        {draft && (
          <p>
            有未保存的设置 ·{" "}
            <button
              className="link"
              disabled={busy}
              onClick={() => set(undefined)}
            >
              恢复已保存设置
            </button>
          </p>
        )}
        <fieldset
          disabled={busy}
          style={{ margin: 0, padding: 0, border: 0, minWidth: 0 }}
        >
          <div className="s3grid">
            {Object.entries({
              company: "组织名称",
              title: "系统名称",
              minutes: "更正时限（分钟）",
              photos: "每项照片上限",
              photoKb: "单张上限（KB）",
            }).map(([k, v]) => (
              <label key={k}>
                {v}
                <input
                  type={["title", "company"].includes(k) ? "text" : "number"}
                  value={prefs[k]}
                  onChange={(e) => set({ ...prefs, [k]: e.target.value })}
                />
              </label>
            ))}
            <label>
              系统 Logo
              <input
                type="file"
                accept="image/jpeg,image/png"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (!f) return;
                  if (f.size > 1000000) return tell("请选择 1 MB 以内图片");
                  const r = new FileReader();
                  wait(true);
                  r.onloadend = () => wait(false);
                  r.onerror = () => tell("Logo 读取失败，请重试");
                  r.onload = () =>
                    set({ ...prefs, logo: String(r.result).split(",")[1] });
                  r.readAsDataURL(f);
                }}
              />
            </label>
          </div>
          {prefs.logo && (
            <div>
              <img width={44} src={"data:image/png;base64," + prefs.logo} />
              <button onClick={() => set({ ...prefs, logo: "" })}>移除</button>
            </div>
          )}
          <div className="s3row">
            PDA 离线语音试用（新开表生效）
            <Switch
              aria-label="启用语音"
              checked={prefs.voice}
              onChange={(v) => set({ ...prefs, voice: v })}
            />
          </div>
          <button
            className="op-blue"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("ops/settings", prefs);
                await refresh();
                set(undefined);
              }, "车间设置已保存")
            }
          >
            保存车间设置
          </button>
        </fieldset>
        <h2>只读账号导出权限</h2>
        <p>开关即时生效，关闭后该账号不能再导出。</p>
        {users.map((u) => (
          <div key={u.id} className="s3row">
            {u.name} · {u.login}
            <Switch
              disabled={busy}
              aria-label={"导出权限 " + u.login}
              checked={u.can_export}
              onChange={(enabled) =>
                run(async () => {
                  await api("ops/grant", { login: u.login, enabled });
                  await fetchUsers();
                })
              }
            />
          </div>
        ))}
        <button
          disabled={busy}
          className="link"
          onClick={() => run(() => download("F", {}), "已开始下载档案")}
        >
          导出档案 · 设备、项目、模板
        </button>
        {info && <p aria-live="polite">{info}</p>}
      </div>
    </div>
  );
}

export function Backup({ api, refresh }: Row) {
  const [draft, set] = useWork<Row | undefined>("backup", undefined, Boolean);
  const [data, load] = useState<Row>({}),
    [info, tell] = useState(""),
    [busy, wait] = useState(false);
  const prefs: Row = draft ?? {
    keep: data.policy?.keep ?? 30,
    daily: data.policy?.daily ?? true,
  };
  const valid =
    Number.isInteger(Number(prefs.keep)) &&
    Number(prefs.keep) >= 1 &&
    Number(prefs.keep) <= 365;
  const ask = useConfirm();
  const fetchPoints = () =>
    api("ops/backups").then((x: Row) => {
      load(x);
    });
  useEffect(() => {
    fetchPoints().catch((e: Error) => tell(e.message));
  }, []);
  const points: Row[] = data.points || [];
  const jobs: Row[] = data.jobs || [];
  const failed = points.filter((p: Row) => !p.ok).length;
  async function run(fn: () => Promise<any>, policy = false) {
    wait(true);
    tell("");
    try {
      await fn();
      if (policy) set(undefined);
      tell(policy ? "操作成功 · 备份策略已保存" : "操作成功 · 已创建恢复点");
      try {
        await fetchPoints();
        await refresh?.();
      } catch {
        tell("操作已完成，列表刷新失败，请重新加载。");
      }
    } catch (e) {
      tell((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const time = (v: string) =>
    v ? new Date(v).toLocaleString("zh-CN", { hour12: false }) : "—";
  return (
    <div className="s3card s3 ops">
      <h2>备份与恢复</h2>
      <p>
        恢复点包含数据库快照、附件清单与统计口径。恢复演练在隔离数据库执行，
        不覆盖现有数据。备份失败会保留原因，已登记的恢复点不受影响。
      </p>
      {data.effective && (
        <p>
          系统实际策略 · 每日备份{data.effective.daily ? "已开启" : "已关闭"} ·
          保留 {data.effective.keep} 个恢复点
          {data.latest &&
            " · 最近成功 " + new Date(data.latest).toLocaleString("zh-CN")}
        </p>
      )}
      <p>
        下方设置适用于本车间。全系统采用各车间最大的保留数量，任一车间开启即启用每日备份。
      </p>
      {data.policy === undefined ? (
        <p role="status">
          {info ? (
            <button
              className="link"
              onClick={() => fetchPoints().catch((e: Error) => tell(e.message))}
            >
              重新加载
            </button>
          ) : (
            "正在读取备份策略…"
          )}
        </p>
      ) : (
        <>
          {draft && (
            <p>
              策略尚未保存 ·{" "}
              <button
                disabled={busy}
                className="link"
                onClick={() => set(undefined)}
              >
                恢复原设置
              </button>
            </p>
          )}
          <div className="s3bar op-backupbar">
            <label>
              保留恢复点数量
              <input
                type="number"
                min={1}
                max={365}
                disabled={busy}
                value={prefs.keep}
                onChange={(e) => set({ ...prefs, keep: e.target.value })}
              />
            </label>
            <label>
              <input
                disabled={busy}
                type="checkbox"
                checked={prefs.daily ?? true}
                onChange={(e) => set({ ...prefs, daily: e.target.checked })}
              />
              每日备份
            </label>
            <button
              disabled={busy || !valid || !draft}
              onClick={async () => {
                const keep = Number(prefs.keep);
                if (
                  keep < (data.policy?.keep ?? 30) &&
                  data.successful > keep &&
                  !(await ask(
                    "减少保留数量后，下次清理最多可能移除 " +
                      (data.successful - keep) +
                      " 个旧恢复点。继续保存？",
                    "保存策略",
                  ))
                )
                  return;
                await run(
                  () =>
                    api("ops/backup/policy", {
                      keep,
                      daily: prefs.daily ?? true,
                    }),
                  true,
                );
              }}
            >
              保存策略
            </button>
            <button
              className="op-blue"
              disabled={busy}
              onClick={() => run(() => api("ops/backup", {}))}
            >
              立即备份
            </button>
          </div>
          {!valid && <p role="alert">保留数量须为 1 到 365 之间的整数</p>}
          {busy && <p role="status">正在执行，请稍候…</p>}
        </>
      )}
      {data.policy !== undefined && (
        <>
          {points.length ? (
            <div className="s3table">
              <table>
                <thead>
                  <tr>
                    {[
                      "恢复点",
                      "方式",
                      "时间",
                      "记录",
                      "大小",
                      "耗时",
                      "结果",
                    ].map((v) => (
                      <th key={v}>{v}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {points.map((p: Row) => (
                    <tr key={p.label}>
                      <td title={p.label}>{p.label}</td>
                      <td>{p.kind === "daily" ? "每日" : "手动"}</td>
                      <td>{time(p.started)}</td>
                      <td className="op-number">
                        {p.counts ? p.counts.inspections : "—"}
                      </td>
                      <td className="op-number">
                        {Math.round((p.bytes || 0) / 1024)} KB
                      </td>
                      <td className="op-number">
                        {p.duration
                          ? Number(p.duration).toFixed(2) + " s"
                          : "—"}
                      </td>
                      <td className={p.ok ? "" : "op-status negative"}>
                        {p.ok ? "成功" : "失败 · " + (p.error || "原因已记录")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty">尚无恢复点，请先执行一次手动备份</div>
          )}
          <h2>定时作业</h2>
          {jobs.length ? (
            <div className="s3table">
              <table>
                <thead>
                  <tr>
                    {["作业", "开始", "耗时", "结果"].map((v) => (
                      <th key={v}>{v}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((j: Row, i: number) => (
                    <tr key={i}>
                      <td>{j.name}</td>
                      <td>{time(j.started)}</td>
                      <td className="op-number">
                        {j.duration
                          ? Number(j.duration).toFixed(2) + " s"
                          : "—"}
                      </td>
                      <td className={j.ok ? "" : "op-status negative"}>
                        {j.ok ? j.detail : "失败 · " + j.detail}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty">尚未运行定时作业</div>
          )}
          {failed > 0 && (
            <p className="op-status negative">{failed} 个恢复点登记失败</p>
          )}
        </>
      )}
      {info && <p aria-live="polite">{info}</p>}
    </div>
  );
}

function Progress({ data, q }: Row) {
  const t: Row[] = data.tasks.filter((x: Row) => x.status !== "豁免");
  if (!t.length) return <div className="empty">此期间没有应检任务</div>;
  const n =
    q.start === q.end
      ? 12
      : Math.round((Date.parse(q.end) - Date.parse(q.start)) / 86400000) + 1;
  const ticks = Array.from({ length: n + 1 }, (_, j) => j);
  const start = Date.parse(q.start + "T00:00:00+08:00");
  const coords = (done: boolean) =>
    ticks.map((j) => [
      38 + (512 * j) / n,
      156 -
        (133 *
          t.filter((x) => {
            const time = done ? x.completed : x.starts;
            return (
              time &&
              Date.parse(time) <= start + j * (n === 12 ? 7200000 : 86400000)
            );
          }).length) /
          t.length,
    ]);
  const points = (done: boolean) =>
    coords(done)
      .map((p) => p.join(","))
      .join(" ");
  return (
    <svg
      className="op-chart"
      viewBox="0 0 565 190"
      role="img"
      aria-label="实际完成与计划进度"
    >
      <defs>
        <linearGradient id="progress-fill" x2="0" y2="1">
          <stop stopColor="var(--blue)" stopOpacity=".24" />
          <stop offset="1" stopColor="var(--blue)" stopOpacity=".01" />
        </linearGradient>
      </defs>
      {[0, 0.25, 0.5, 0.75, 1].map((a) => (
        <g key={a}>
          <path d={"M38 " + (156 - a * 133) + "h512"} stroke="var(--line)" />
          <text x="31" y={161 - a * 133} textAnchor="end">
            {Math.round(t.length * a)}
          </text>
        </g>
      ))}
      <polygon
        points={"38,156 " + points(true) + " 550,156"}
        fill="url(#progress-fill)"
      />
      <polyline
        points={points(false)}
        strokeDasharray="6 5"
        stroke="var(--muted)"
        strokeWidth="2"
        fill="none"
      />
      <polyline
        points={points(true)}
        stroke="var(--blue)"
        strokeWidth="3"
        fill="none"
      />
      {coords(true).map(([x, y], i) => (
        <g key={i}>
          <circle cx={x} cy={y} r="3" fill="var(--blue)">
            <title>{Math.round(((156 - y) * t.length) / 133)} 已完成</title>
          </circle>
          {i % Math.ceil(n / 6) === 0 && (
            <text x={x} y="181" textAnchor="middle">
              {n === 12
                ? i * 2 + ":00"
                : i === n
                  ? "截止"
                  : day(new Date(start + i * 86400000)).slice(5)}
            </text>
          )}
        </g>
      ))}
    </svg>
  );
}

export function Board({ api, tick, navigate, read, openIssue }: Row) {
  const [mode, select] = useState("今日"),
    [date, set] = useState(day()),
    [natural, dayMode] = useState(false),
    [refresh, bump] = useState(0);
  const [dialog, drill] = useState<Row>();
  const q = { ...range(date, mode), natural };
  const { data, err, busy } = useFetch(api, "dashboard", q, tick + refresh);

  const [expired, expire] = useState(false);
  useEffect(() => {
    expire(false);
    const timer = setTimeout(() => expire(true), 60000);
    return () => clearTimeout(timer);
  }, [data]);
  const st = data?.stats;
  const tasks = (title: string, match: (x: Row) => boolean) =>
    drill({
      title,
      rows: data!.tasks
        .filter(match)
        .map((x: Row) => [
          x.device,
          x.name,
          x.production,
          new Date(x.ends).toLocaleString("zh-CN"),
          x.status,
        ]),
      head: ["设备号", "工序", "生产日", "截止", "状态"],
    });
  const records = (title: string, match: (x: Row) => boolean) =>
    drill({
      title,
      head: ["设备号", "工序", "巡检人", "时间", "判定", "操作"],
      rows: data!.records.filter(match).map((x: Row) => [
        x.device,
        x.process,
        x.actor,
        new Date(x.submitted).toLocaleString("zh-CN"),
        x.status,
        <button
          className="link"
          onClick={() => {
            drill(undefined);
            read(x.id);
          }}
        >
          详情
        </button>,
      ]),
    });
  const devices = (title: string, fn: (x: Row) => boolean) =>
    drill({
      title,
      head: ["设备号", "名称", "状态"],
      rows: data!.devices.filter(fn).map((x: Row) => [x.code, x.name, x.state]),
    });
  return (
    <div className="s3 ops">
      <div className="op-switch">
        <Tabs
          names={["今日", "本周", "本月"]}
          current={mode}
          select={(m: string) => {
            select(m);
            set(day());
          }}
        />
        <input
          type="date"
          aria-label="统计日期"
          value={date}
          onChange={(e) => {
            if (e.target.value) set(e.target.value);
          }}
        />
        <select
          aria-label="统计口径"
          value={Number(natural)}
          onChange={(e) => dayMode(e.target.value === "1")}
        >
          <option value="0">生产日</option>
          <option value="1">自然日</option>
        </select>
        <button className="link" onClick={() => bump(refresh + 1)}>
          <RefreshCw size={16} />
          {busy
            ? "更新中"
            : data
              ? (expired ? "数据已过期，点击刷新 · " : "更新于 ") +
                new Date(data.now).toLocaleTimeString("zh-CN")
              : "刷新"}
        </button>
      </div>
      {err && <p role="alert">{err} · 数据可能已过期</p>}
      {data ? (
        <>
          <div className="op-metrics">
            {[
              [
                mode + "应检",
                st.due,
                CalendarDays,
                "blue",
                (x: Row) => x.status !== "豁免",
              ],
              [
                "已完成",
                st.done,
                ClipboardCheck,
                "green",
                (x: Row) => !!x.completed,
              ],
              [
                "待检",
                st.pending,
                Clock3,
                "amber",
                (x: Row) => x.status === "待检",
              ],
              [
                "漏检",
                st.missed,
                TriangleAlert,
                "red",
                (x: Row) => x.status === "漏检",
              ],
            ].map(([title, v, Icon, color, fn]) => (
              <button
                className="s3card"
                key={title}
                style={{ color: "var(--" + color + ")" }}
                onClick={() => tasks(title, fn)}
              >
                <span>
                  {title}
                  <b>{v}</b>
                </span>
                <Icon size={43} />
              </button>
            ))}
          </div>
          <div className="op-pair">
            <div className="s3card">
              <div className="s3row">
                <h2>巡检进度</h2>
                <small>━━ 实际完成　┄┄ 计划进度</small>
              </div>
              <Progress {...{ data, q }} />
            </div>
            <div className="s3card">
              <div className="s3row">
                <h2>工序完成率</h2>
                <span>{st.rate === null ? "—" : st.rate + "%"}</span>
              </div>
              {data.processes.map((g: Row) => (
                <button
                  key={g.name}
                  className="op-rate"
                  onClick={() =>
                    tasks(
                      g.name,
                      (x) => x.name === g.name && x.status !== "豁免",
                    )
                  }
                >
                  {g.name}
                  <progress value={g.rate || 0} max="100" />
                  <b>{g.rate === null ? "—" : g.rate + "%"}</b>
                </button>
              ))}
              {!data.processes.length && <NoData />}
            </div>
          </div>
          <div className="s3card">
            <div className="s3row">
              <h2>
                待处理异常 <em>{data.pending.total}</em>
              </h2>
              <button className="link" onClick={() => navigate(13)}>
                查看全部 <ChevronRight size={16} />
              </button>
            </div>
            {data.pending.total ? (
              <div className="s3table">
                <table>
                  <thead>
                    <tr>
                      {[
                        "发现时间",
                        "设备编号",
                        "工序",
                        "异常项目",
                        "实测值",
                        "标准范围",
                        "状态",
                        "操作",
                      ].map((x) => (
                        <th key={x}>{x}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.pending.rows.map((x: Row) => (
                      <tr key={x.fid}>
                        <td>
                          <DeviceTime v={x.time} />
                        </td>
                        <td>{x.device}</td>
                        <td>{x.processName}</td>
                        <td>{x.label}</td>
                        <td className="op-fault">
                          {x.value} {x.unit}
                        </td>
                        <td>{x.standard}</td>
                        <td>
                          <Status v={x.status} />
                        </td>
                        <td>
                          <button
                            className="link"
                            onClick={() => openIssue(x.fid)}
                          >
                            查看
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty">暂无待处理异常</div>
            )}
          </div>
          <div className="s3card">
            <h2>设备与巡检工作量</h2>
            <div className="op-links">
              <button onClick={() => devices("设备总数", () => true)}>
                设备总数 {data.devices.length}
              </button>
              <button
                onClick={() => devices("在用设备", (x) => x.state === "在用")}
              >
                在用设备{" "}
                {data.devices.filter((x: Row) => x.state === "在用").length}
              </button>
              <button onClick={() => records("巡检次数", () => true)}>
                巡检次数 {data.records.length}
              </button>
              <button
                onClick={() =>
                  devices("异常设备", (x) => data.abnormal.includes(x.code))
                }
              >
                异常设备 {data.abnormal.length}
              </button>
            </div>
            <div className="op-links">
              {data.processes.map((x: Row) => (
                <button
                  key={x.name}
                  onClick={() => records(x.name, (r) => r.process === x.name)}
                >
                  {x.name} · {x.count} 次
                </button>
              ))}
              {data.people.map((x: Row) => (
                <button
                  key={x.id}
                  onClick={() => records(x.name, (r) => r.inspector === x.id)}
                >
                  {x.name} · {x.count} 次
                </button>
              ))}
            </div>
          </div>
        </>
      ) : (
        <NoData busy={busy} err={err} />
      )}
      <Modal
        title={dialog?.title + " · " + (dialog?.rows.length || 0)}
        open={!!dialog}
        onCancel={() => drill(undefined)}
        footer={null}
        width={780}
      >
        <div className="s3table">
          <table>
            <thead>
              <tr>
                {dialog?.head.map((h: string) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {dialog?.rows.map((row: any[], i: number) => (
                <tr key={i}>
                  {row.map((v, k) => (
                    <td key={k}>{v}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Modal>
    </div>
  );
}
