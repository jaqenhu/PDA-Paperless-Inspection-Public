import { useConfirm } from "./work";
import { useWork } from "./work";
import {
  createContext,
  useContext,
  type ReactNode,
  type Dispatch,
  type SetStateAction,
  lazy,
  Suspense,
  useEffect,
  useState,
} from "react";
import { Reports, Board, IssueEditor } from "./Operations";
import { Modal } from "antd";
import { RefreshCw } from "lucide-react";
import { Entry, stamp, standard, type Row, type Api } from "./Entry";
import Plans from "./Plans";
import "./inspection.css";
const Simulator =
  import.meta.env.VITE_RELEASE === "1"
    ? null
    : lazy(() => import("./Simulator"));

const Notes = createContext<[Row, Dispatch<SetStateAction<Row>>] | null>(null);
export function NotesProvider({ children }: { children: ReactNode }) {
  const state = useWork<Row>("notes", {}, (v) =>
    Object.values(v).some(Boolean),
  );
  return (
    <Notes.Provider value={[state[0], state[1]]}>{children}</Notes.Provider>
  );
}
export default function Inspection({
  tab,
  user,
  api,
  navigate,
  pulse,
  issueRefresh,
  initialId,
  openIssue,
}: {
  tab: number;
  pulse: string;
  issueRefresh?: number;
  initialId?: number;
  openIssue: (id: number) => void;
  user: Row;
  api: Api;
  navigate: (n: number) => void;
}) {
  const ask = useConfirm();
  const [notes, write] = useContext(Notes)!;
  const [correction, cache] = useWork<Row | undefined>(
    "correction-" + tab,
    undefined,
    Boolean,
  );
  const [data, load] = useState<Row>(),
    [month, set] = useState(""),
    [natural, day] = useState(false),
    [tick, update] = useState(0),
    [error, fail] = useState("");
  const [filter, device] = useState(""),
    [detail, show] = useState<Row | undefined>(correction?.detail),
    [index, pick] = useState(0),
    [editing, edit] = useState(!!correction),
    [answers, change] = useState<Row>(correction?.answers ?? {}),
    [reason, why] = useState(correction?.reason ?? ""),
    [busy, wait] = useState(false);
  useEffect(() => {
    cache(editing ? { detail, answers, reason } : undefined);
  }, [editing, detail, answers, reason]);
  const access: Api = (path, body) => api("inspection/" + path, body);
  function reload() {
    update((x) => x + 1);
  }
  const management = user.role !== "inspector" && [0, 10, 13].includes(tab);
  const updates = pulse;
  useEffect(() => {
    if (management) return;
    let active = true;
    fail("");
    access("overview?month=" + month + "&natural=" + natural)
      .then((x) => {
        if (active) load(x);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [month, natural, tick]);
  async function run(fn: () => Promise<void>) {
    fail("");
    wait(true);
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function read(id: number) {
    const x = await access("records/" + id);
    show(x);
    pick(0);
    edit(false);
    why("");
  }
  const r = detail?.revisions[index],
    s = detail?.snapshot;
  const records: Row[] = data?.records || [],
    visible = records.filter((x) => !filter || x.device === filter);
  return (
    <div className="s3">
      {error && !detail && (
        <p role="alert">
          {error}
          <button className="link" onClick={reload}>
            刷新
          </button>
        </p>
      )}
      {management ? (
        tab === 0 ? (
          <Board
            api={api}
            navigate={navigate}
            openIssue={openIssue}
            tick={tick + updates}
            read={(id: number) => run(() => read(id))}
          />
        ) : (
          <Reports
            issueRefresh={issueRefresh}
            notes={notes}
            write={write}
            user={user}
            api={api}
            issue={tab === 13}
            initialId={initialId}
            tick={tick + updates}
            read={(id: number) => run(() => read(id))}
          />
        )
      ) : !data ? (
        <>正在加载…</>
      ) : tab === 12 && Simulator ? (
        <Suspense fallback="正在载入…">
          <Simulator {...{ user, data, api: access, navigate, reload }} />
        </Suspense>
      ) : tab === 11 ? (
        <Plans {...{ data, access, api, reload, run, busy }} />
      ) : (
        <>
          <div className="s3tabs">
            <b>{user.role === "inspector" ? "我的记录" : "全部记录"}</b>
          </div>
          <div className="s3bar">
            <input
              aria-label="月份"
              type="month"
              value={month}
              onChange={(e) => {
                set(e.target.value);
                device("");
              }}
            />
            <select
              aria-label="日期口径"
              value={Number(natural)}
              onChange={(e) => day(e.target.value === "1")}
            >
              <option value="0">生产日</option>
              <option value="1">自然日</option>
            </select>
            <select
              aria-label="设备"
              value={filter}
              onChange={(e) => device(e.target.value)}
            >
              <option value="">全部设备</option>
              {[...new Set(records.map((x) => x.device))].map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
            <button className="link" onClick={reload}>
              <RefreshCw size={18} />
              刷新
            </button>
          </div>
          <div className="s3card">
            <div className="s3row">
              <h2>{filter || "设备"} · 巡检流水</h2>
              <span>共 {visible.length} 条</span>
            </div>
            <div className="s3table">
              <table>
                <thead>
                  <tr>
                    {[
                      "单号",
                      "设备",
                      "巡检时间",
                      "生产日",
                      "班次",
                      "项目",
                      "版本",
                      "判定",
                      "巡检人",
                      "操作",
                    ].map((x) => (
                      <th key={x}>{x}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visible.map((x) => (
                    <tr
                      key={x.id}
                      className={x.status === "异常" ? "s3fault" : ""}
                    >
                      <td>
                        #{x.id}
                        {x.repeat_of ? " 复查" : ""}
                      </td>
                      <td>{x.device}</td>
                      <td>{stamp(x.submitted, x.info.zone)}</td>
                      <td>{x.production}</td>
                      <td>{x.info.shift}</td>
                      <td>{x.info.project || "通用"}</td>
                      <td>
                        V{x.info.version}
                        {x.rev > 1 ? " · 已更正" : ""}
                      </td>
                      <td>
                        <span className={x.status === "正常" ? "tag" : ""}>
                          {x.status}
                        </span>
                      </td>
                      <td>
                        {x.actor}
                        {x.info.substitute ? " · 代检" : ""}
                      </td>
                      <td>
                        <button
                          className="link"
                          onClick={() => run(() => read(x.id))}
                        >
                          详情
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!visible.length && <div className="empty">暂无巡检记录</div>}
          </div>
        </>
      )}
      {detail && (
        <Modal
          open
          title={"巡检详情　#" + detail.id}
          footer={null}
          width={620}
          onCancel={async () => {
            if (
              busy ||
              (editing && !(await ask("放弃本次更正和未提交的照片？")))
            )
              return;
            edit(false);
            show(undefined);
            fail("");
          }}
        >
          <div className="s3">
            {error && <p role="alert">{error}</p>}
            <h2>
              {s.code}　{s.name}
            </h2>
            <p>
              {s.location} · {s.processName} · 项目 {s.project || "通用"} · 模板
              V{s.version}
            </p>
            <p>
              {detail.actor}　{stamp(detail.submitted, s.zone)}　{s.shift}　
              {r.result.status}
            </p>
            {editing ? (
              <>
                <input
                  placeholder="更正原因（必填）"
                  value={reason}
                  onChange={(e) => why(e.target.value)}
                />
                <Entry
                  s={s}
                  values={answers}
                  update={change}
                  busy={busy}
                  label="确认更正"
                  save={() =>
                    run(async () => {
                      await access("records/" + detail.id + "/edit", {
                        reason,
                        rev: detail.rev,
                        answers,
                      });
                      edit(false);
                      show(undefined);
                      await read(detail.id);
                      reload();
                    })
                  }
                />
              </>
            ) : (
              <>
                <div className="s3row">
                  <select
                    aria-label="修订历史"
                    value={index}
                    onChange={(e) => pick(+e.target.value)}
                  >
                    {detail.revisions.map((v: Row, k: number) => (
                      <option key={k} value={k}>
                        修订 {v.rev} · {stamp(v.at, s.zone)} · {v.actor}
                      </option>
                    ))}
                  </select>
                  {detail.editable && index === 0 && (
                    <button
                      className="link"
                      onClick={() => {
                        change(r.result.values);
                        edit(true);
                      }}
                    >
                      更正记录
                    </button>
                  )}
                </div>
                <p>{r.reason}</p>
                {detail.revisions[index + 1] && (
                  <div className="s3card">
                    <b>与上一修订相比</b>
                    {s.items.map((i: Row) => {
                      const prev =
                          detail.revisions[index + 1].result.values[i.code],
                        now = r.result.values[i.code];
                      const fmt = (v: Row) =>
                        v?.status
                          ? v.status + " " + v.reason
                          : i.type === "图片"
                            ? (v?.value?.length || 0) + " 张"
                            : String(v?.value ?? "空");
                      return (
                        JSON.stringify(prev) !== JSON.stringify(now) && (
                          <p key={i.code}>
                            {i.label}　{fmt(prev)} → {fmt(now)}
                          </p>
                        )
                      );
                    })}
                  </div>
                )}
                {s.items.map((i: Row) => {
                  const v = r.result.values[i.code];
                  return (
                    v && (
                      <div
                        key={i.code}
                        className={
                          "s3row " +
                          (i.code in r.result.faults ? "s3fault" : "")
                        }
                      >
                        <b>{i.label}</b>
                        <span>{standard(i)}</span>
                        {v.status
                          ? v.status + " " + v.reason
                          : i.type === "图片"
                            ? v.value?.map((raw: string, k: number) => (
                                <img
                                  key={k}
                                  width="100"
                                  src={
                                    "data:image/" +
                                    (raw.startsWith("iV") ? "png" : "jpeg") +
                                    ";base64," +
                                    raw
                                  }
                                />
                              ))
                            : String(v.value ?? "—")}
                      </div>
                    )
                  );
                })}
                {detail.findings.map((x: Row) => (
                  <div className="s3card" key={x.id}>
                    <p>
                      {s.items.find((i: Row) => i.code === x.code)?.label}　
                      {x.value.toString()}　
                      {x.retired
                        ? "更正撤销"
                        : x.handled_by
                          ? "已处理"
                          : "待处理"}
                    </p>
                    {x.handled_by && (
                      <p>
                        {x.handled_by}　{stamp(x.handled_at, s.zone)}　{x.note}
                      </p>
                    )}
                    {user.role === "admin" && !x.retired && !x.handled_by && (
                      <IssueEditor
                        dialog
                        id={x.id}
                        note={notes[x.id] || ""}
                        busy={busy}
                        change={(value: string) =>
                          write({ ...notes, [x.id]: value })
                        }
                        save={() =>
                          run(async () => {
                            await access("handle/" + x.id, {
                              reason: notes[x.id],
                            });
                            write((current) => ({ ...current, [x.id]: "" }));
                            await read(detail.id);
                            reload();
                          })
                        }
                      />
                    )}
                  </div>
                ))}
              </>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
