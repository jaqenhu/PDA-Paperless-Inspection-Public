import { useConfirm } from "./work";
import { useWork } from "./work";
import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ScanLine,
  ChevronLeft,
  ClipboardList,
  House,
  UserRound,
  Factory,
} from "lucide-react";
import { Entry, stamp, type Row } from "./Entry";
export default function Simulator({ user, data, api, navigate, reload }: Row) {
  const ask = useConfirm();
  const [resume, store] = useWork<Row | undefined>(
    "simulator",
    undefined,
    Boolean,
  );
  const [ctx, open] = useState<Row>(),
    [values, change] = useState<Row>({}),
    [code, set] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [ack, success] = useState<Row>(),
    [conflict, warn] = useState<Row>(),
    [draft, keep] = useState<Row | undefined>(resume);
  const [makeup, target] = useState<number>(),
    [repeat, confirmRepeat] = useState<number>(),
    [pending, remember] = useState<Row>();
  useEffect(() => {
    store(ctx ? { ctx, values, repeat, pending, conflict } : draft);
  }, [ctx, values, repeat, pending, conflict, draft]);
  const gate = useRef(false);
  const today = stamp(data.now).slice(0, 10);
  const tasks: Row[] = data.tasks.filter(
    (x: Row) => x.production === today || ["待检", "漏检"].includes(x.status),
  );
  const samples: Row[] = data.samples || [];
  const selected = samples.find((d) => d.code === code || d.data === code);
  const s = ctx?.snapshot;
  const phone = useRef<HTMLDivElement>(null);
  useEffect(() => {
    phone.current?.scrollTo(0, 0);
  }, [ctx, ack, conflict, error, pending]);
  useEffect(() => {
    if (!ack) return;
    const timer = setTimeout(() => success(undefined), 5500);
    return () => clearTimeout(timer);
  }, [ack]);
  async function run(fn: () => Promise<void>) {
    if (gate.current) return;
    gate.current = true;
    wait(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail(String((e as Error).message));
    } finally {
      gate.current = false;
      wait(false);
    }
  }
  function scan(raw = code, task = makeup) {
    if (ctx || draft) return;
    run(async () => {
      const input = {
        data: samples.find((x) => x.code === raw)?.data || raw,
        makeup: task,
      };
      const result = await api("scan", input);
      if (
        result.repeat &&
        !(await ask("本周期已有记录 #" + result.repeat + "，确认新增复查？"))
      )
        return;
      open({ ...result, ...input });
      confirmRepeat(result.repeat);
      change({});
      target(undefined);
      set("");
    });
  }
  function leave() {
    open(undefined);
    change({});
    warn(undefined);
    remember(undefined);
    fail("");
  }
  function submit() {
    run(async () => {
      const payload = pending || {
        data: ctx!.data,
        makeup: ctx!.makeup,
        context: ctx!.context,
        receipt: crypto.randomUUID(),
        answers: values,
        repeat,
        collected: new Date().toISOString(),
      };
      remember(payload);
      let r;
      try {
        r = await api("submit", payload);
      } catch (e) {
        if ((e as Row).status >= 400 && (e as Row).status < 500) {
          remember(undefined);
          throw e;
        }
        try {
          r = await api("receipt/" + payload.receipt);
        } catch {
          throw e;
        }
      }
      if (!r.id) {
        remember(undefined);
        if (r.current) warn(r.current);
        else if (await ask(r.conflict)) {
          confirmRepeat(r.duplicate);
          fail("请再次点击提交，新增独立记录");
        }
        return;
      }
      success({
        ...r,
        ...s,
      });
      leave();
      reload();
    });
  }
  return (
    <div className="s3sim">
      <div className="s3phone" ref={phone}>
        {error && <p role="alert">{error}</p>}
        {ack ? (
          <div className="s3success">
            <CheckCircle2 size={76} />
            <h1>提交成功</h1>
            <h2>
              {ack.code}　{ack.name}
            </h2>
            <div className="s3card">
              <p>巡检时间　{stamp(ack.submitted, ack.zone)}</p>
              <p>巡检人　{user.name}</p>
              <p>
                异常项目　{ack.faults} 项 · {ack.status}
              </p>
              <p>单号　#{ack.id}</p>
            </div>
            <button className="s3primary" onClick={() => success(undefined)}>
              继续扫码
            </button>
            <button className="link" onClick={() => navigate(10)}>
              查看记录
            </button>
          </div>
        ) : s ? (
          <>
            <div className="s3row">
              <button
                aria-label="返回"
                disabled={busy || !!pending}
                onClick={async () => {
                  if (await ask("确认放弃本次填写？")) leave();
                }}
              >
                <ChevronLeft />
                设备巡检
              </button>
              <button
                className="link"
                disabled={busy || !!conflict}
                onClick={() => {
                  keep({ ctx, values, repeat, pending });
                  leave();
                }}
              >
                暂存
              </button>
            </div>
            <div className="s3card">
              <h2>
                {s.code}　{s.name} <small>{s.processName}</small>
              </h2>
              <p>
                {s.location} · 项目 {s.project || "通用"} · V{s.version}
              </p>
              <p>
                {user.name} · {s.shift} {s.substitute && " · 代检"}
              </p>
              {ctx!.last ? (
                <p>
                  上次巡检 {stamp(ctx!.last.submitted, s.zone)}{" "}
                  {ctx!.last.actor}　{ctx!.last.status}
                </p>
              ) : (
                <p>首次巡检</p>
              )}
            </div>
            {conflict && (
              <div role="alert">
                {["原稿", "当前"].map((n, k) => {
                  const x = k ? conflict.snapshot : s;
                  return (
                    <p key={n}>
                      {n} · {x.location} · 项目 {x.project || "通用"} · V
                      {x.version} · {x.production} {x.shift} · 任务{" "}
                      {x.task || "—"} · 台账 {x.rev}
                    </p>
                  );
                })}
                <button
                  className="link"
                  onClick={async () => {
                    if (await ask("清空旧输入，按最新标准重新巡检？")) {
                      open({
                        ...conflict,
                        data: ctx!.data,
                        makeup: ctx!.makeup,
                      });
                      warn(undefined);
                      change({});
                      confirmRepeat(undefined);
                    }
                  }}
                >
                  按最新标准重新填写
                </button>
              </div>
            )}
            {pending && !busy && (
              <p role="alert">结果待核实，请保持原内容重试。</p>
            )}
            <Entry
              key={ctx!.context + String(!!conflict)}
              locked={!!pending || !!conflict}
              s={s}
              values={values}
              update={(x) => {
                if (!pending) change(x);
              }}
              save={submit}
              busy={busy || !!conflict}
              label={pending ? "重试并核对回执" : "提交巡检"}
            />
          </>
        ) : (
          <>
            <div className="s3row">
              <h2>
                <ScanLine /> 设备巡检
              </h2>
              <span>● 内网已连接</span>
            </div>
            <h1>你好，{user.name}</h1>
            <p>
              {user.shop_name}　{user.duty || user.role_name}　
              {data.dutyShift || ""}
            </p>
            {draft ? (
              <button
                className="s3primary"
                onClick={() => {
                  open(draft.ctx);
                  change(draft.values);
                  confirmRepeat(draft.repeat);
                  remember(draft.pending);
                  warn(draft.conflict);
                  keep(undefined);
                }}
              >
                继续填写 {draft.ctx.snapshot.code}
              </button>
            ) : (
              <>
                <button
                  className="s3scan"
                  disabled={busy}
                  onClick={() =>
                    code ? scan() : document.getElementById("scanCode")?.focus()
                  }
                >
                  <ScanLine size={68} />
                  扫码巡检<span>扫描设备二维码或选择下方设备</span>
                </button>
                <input
                  id="scanCode"
                  placeholder="设备号或扫码链接"
                  value={code}
                  onChange={(e) => {
                    set(e.target.value);
                    target(undefined);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.repeat) scan();
                  }}
                />
                {selected && <p>{selected.name}</p>}
              </>
            )}
            <div className="s3stats">
              <div data-state="已完成">
                <b>
                  {
                    data.records.filter(
                      (r: Row) => r.mine && r.info.natural === today,
                    ).length
                  }
                </b>
                今日已检
              </div>
              {["待检", "漏检"].map((t) => (
                <div key={t} data-state={t}>
                  <b>{tasks.filter((x) => x.status === t).length}</b>
                  {t}
                </div>
              ))}
            </div>
            {tasks.some((x) => ["漏检", "待检"].includes(x.status)) && (
              <>
                <h2>待检与补检</h2>
                {tasks
                  .filter((x) => ["漏检", "待检"].includes(x.status))
                  .map((t) => (
                    <button
                      className="s3line"
                      key={t.id}
                      onClick={() =>
                        scan(t.device, t.status === "漏检" ? t.id : undefined)
                      }
                    >
                      {t.device}　{stamp(t.ends, t.zone).slice(5)}　
                      {t.status === "漏检" ? "补检" : "待检"}
                    </button>
                  ))}
              </>
            )}
            <h2>模拟扫码</h2>
            {samples.map((x) => (
              <button
                key={x.code}
                disabled={busy || !!draft}
                className="s3line"
                onClick={() => scan(x.code)}
              >
                <Factory />
                {x.code}　{x.name}
              </button>
            ))}
            <div className="s3bottom s3row">
              <button className="link" onClick={() => reload()}>
                <House />
                首页
              </button>
              <button onClick={() => navigate(10)}>
                <ClipboardList />
                我的记录
              </button>
              <button onClick={() => navigate(5)}>
                <UserRound />
                我的账号
              </button>
            </div>
          </>
        )}
      </div>
      <div className="s3help">
        <h2>浏览器联调</h2>
        <p>选择设备或输入扫码链接后按回车。提交会写入本机开发数据库。</p>
        <p>
          暂存仅限本标签页原账号，刷新或关闭后清除。拍照可使用本地图片，语音和实体按键留待真机验证。
        </p>
      </div>
    </div>
  );
}
