import { Credential } from "./catalog";
import { Owner, protectWork } from "./work";
import { readJson } from "./response";
import { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Button,
  ConfigProvider,
  Drawer,
  Input,
  Modal,
  Select,
  Switch,
  theme,
} from "antd";
import zhCN from "antd/locale/zh_CN";
import {
  Activity,
  Building2,
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  History,
  KeyRound,
  LayoutDashboard,
  LockKeyhole,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Plus,
  RefreshCw,
  ScanLine,
  Search,
  Settings,
  ShieldCheck,
  Smartphone,
  Sun,
  UserRound,
  UsersRound,
  X,
} from "lucide-react";
import "./style.css";
import Catalog, { Importer } from "./catalog";
import { App as AntApp } from "antd";
import { Backup, Inbox, useInbox, Policy } from "./Operations";
import { TriangleAlert } from "lucide-react";
import Inspection, { NotesProvider } from "./Inspection";
import {
  CalendarDays,
  Database,
  Folder,
  Workflow,
  PanelsTopLeft,
} from "lucide-react";

type Row = Record<string, string | boolean>;
type User = {
  workshop: string;
  name: string;
  login: string;
  id: string;
  role: string;
  role_name: string;
  shop_name: string;
  session_id: string;
  idle_minutes: number;
  must_change: boolean;
  manage_shops: boolean;
  options: any;
  can_export: boolean;
  duty: string;
};
type Workspace = {
  self: User;
  people?: Row[];
  devices?: Row[];
  sessions?: Row[];
  audit: Row[];
};
const tabs = [
  ["巡检概览", LayoutDashboard],
  ["人员管理", UsersRound],
  ["终端管理", Smartphone],
  ["在线会话", Monitor],
  ["操作日志", ClipboardList],
  ["系统设置", Settings],
  ["设备台账", Database],
  ["项目档案", Folder],
  ["工序与产线", Workflow],
  ["巡检模板配置", PanelsTopLeft],
  ["巡检记录", ClipboardList],
  ["巡检计划", CalendarDays],
  [import.meta.env.VITE_RELEASE === "1" ? "" : "PDA 模拟", ScanLine],
  ["异常中心", TriangleAlert],
] as const;
const roles = [
  { value: "inspector", label: "巡检员" },
  { value: "viewer", label: "只读用户" },
  { value: "admin", label: "管理员" },
];
function Brand({ options = {} }: { options?: any }) {
  return (
    <div className="brand">
      {options.logo ? (
        <img width={38} src={"data:image/png;base64," + options.logo} />
      ) : (
        <span>
          <ScanLine size={39} />
          <Check size={22} strokeWidth={3} />
        </span>
      )}
      <span className="brandname">{options.title || "设备巡检"}</span>
    </div>
  );
}
function time(v: unknown) {
  return new Date(String(v)).toLocaleString("sv-SE", { hour12: false });
}
async function api(path: string, body?: unknown) {
  const r = await fetch("/api/v1/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Inspection": "1", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return readJson(r);
}
function App() {
  const [dark, setDark] = useState(localStorage.dark === "1");
  const [reduce, setReduce] = useState(localStorage.reduce === "1");
  const [os, setOs] = useState(
    matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [ws, setWs] = useState<Workspace>(),
    [change, setChange] = useState(false);
  const [loading, load] = useState(true),
    [busy, setBusy] = useState(false),
    [err, error] = useState("");
  const [tab, select] = useState(0),
    [drawer, show] = useState(false),
    [query, search] = useState("");
  const [modal, open] = useState(""),
    [secret, save] = useState(""),
    [role, pick] = useState("inspector");
  const [confirm, setConfirm] = useState<{ label: string; path: string }>();
  const [notice, notify] = useState(""),
    [online, connect] = useState(false);
  const [date, setDate] = useState(new Date());
  const [loginName, setLogin] = useState(""),
    [pw, password] = useState("");
  const seq = useRef(0);
  const epoch = useRef(0);
  const generation = epoch.current;
  const expired = () => generation !== epoch.current;
  const menuButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!drawer) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        show(false);
        menuButton.current?.focus();
      }
    };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [drawer]);
  const me = ws?.self,
    admin = !!ws?.people;
  const pc = me?.role === "admin" || me?.role === "viewer";
  const inbox = useInbox(api, pc ? me?.session_id : undefined);
  const [issueRefresh, refreshIssues] = useState(0);
  const [peek, setPeek] = useState(false);
  const [issueId, focusIssue] = useState<number>();
  const [warning, warn] = useState(false);
  const previous = useRef(new Map<string, number>());
  const owner = me
    ? JSON.stringify([me.workshop, me.id, me.login, me.role])
    : "";
  useEffect(() => {
    if (owner) previous.current.set(owner, tab);
  }, [tab, owner]);
  function clear() {
    epoch.current++;
    setBusy(false);
    pick("inspector");
    warn(false);
    setPeek(false);
    focusIssue(undefined);
    seq.current++;
    setWs(undefined);
    setChange(false);
    password("");
    select(0);
    show(false);
    search("");
    open("");
    save("");
    setConfirm(undefined);
    notify("");
  }
  async function refresh() {
    if (expired()) return;
    const n = ++seq.current;
    const u = await api("me");
    if (n !== seq.current) return;
    if (me && me.session_id !== u.session_id) {
      window.dispatchEvent(new Event("locked"));
      return;
    }
    if (u.must_change) {
      setChange(true);
      return;
    }
    const data = await api("workspace");
    if (n === seq.current) {
      if (data.self.session_id !== u.session_id) {
        window.dispatchEvent(new Event("locked"));
        return;
      }
      if (!me) {
        const u = data.self;
        select(
          previous.current.get(
            JSON.stringify([u.workshop, u.id, u.login, u.role]),
          ) ?? 0,
        );
      }
      setWs(data);
      setDate(new Date());
      connect(true);
      setChange(false);
    }
  }
  async function task(fn: () => Promise<void>) {
    setBusy(true);
    error("");
    try {
      await fn();
    } catch (e) {
      if (expired()) return;
      if (e instanceof TypeError) {
        connect(false);
        error("无法连接内网服务，请检查网络");
      } else error((e as Error).message);
    } finally {
      if (!expired()) setBusy(false);
    }
  }
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    media.onchange = () => setOs(media.matches);
    const lock = () => {
      clear();
      error("会话已结束，请重新登录");
    };
    window.addEventListener("locked", lock);
    task(refresh).finally(() => load(false));
    return () => {
      window.removeEventListener("locked", lock);
      media.onchange = null;
    };
  }, []);
  useEffect(() => {
    if (!me) return;
    const duration = me.idle_minutes * 60000;
    let last = Date.now(),
      synced = last,
      sending = false;
    const check = () => {
      const remaining = duration - (Date.now() - last);
      if (remaining <= 0) {
        clear();
        error("会话已锁定，请重新登录");
        return false;
      }
      warn(remaining <= 30000);
      return true;
    };
    const active = () => {
      if (!check()) return;
      last = Date.now();
      warn(false);
      if (!sending && last - synced >= 15000) {
        sending = true;
        api("me")
          .then((current) => {
            if (!expired() && current.session_id !== me.session_id)
              window.dispatchEvent(new Event("locked"));
            synced = Date.now();
          })
          .catch(() => {})
          .finally(() => {
            sending = false;
          });
      }
    };
    const events = [
      "keydown",
      "pointerdown",
      "input",
      "wheel",
      "touchmove",
      "pointermove",
    ];
    events.forEach((k) =>
      window.addEventListener(k, active, { passive: true }),
    );
    const timer = window.setInterval(check, 1000);
    return () => {
      window.clearInterval(timer);
      events.forEach((k) => window.removeEventListener(k, active));
    };
  }, [me?.session_id, me?.idle_minutes]);
  useEffect(() => {
    window.addEventListener("beforeunload", protectWork);
    return () => window.removeEventListener("beforeunload", protectWork);
  }, []);
  useEffect(() => {
    if (notice) {
      const timer = setTimeout(() => notify(""), 2900);
      return () => clearTimeout(timer);
    }
  }, [notice]);
  useEffect(() => {
    document.documentElement.dataset.dark = String(dark);
    document.documentElement.dataset.reduced = String(os || reduce);
    localStorage.dark = dark ? "1" : "0";
    localStorage.reduce = reduce ? "1" : "0";
  }, [dark, reduce, os]);
  function navigate(i: number) {
    setPeek(false);
    focusIssue(undefined);
    if (i === 13) inbox.alert(0);
    select(i);
    search("");
    show(false);
    error("");
  }
  function close() {
    open("");
    save("");
    error("");
    pick("inspector");
    setConfirm(undefined);
  }
  function create(path: string, data: unknown) {
    return task(async () => {
      const result = await api(path, data);
      if (expired()) return;
      close();
      if (result.secret) {
        save(result.secret);
        open("请保存一次性凭据");
      } else notify("已保存");
      await refresh();
    });
  }
  const darkToggle = (
    <button
      className="icon"
      aria-label="切换主题"
      onClick={() => setDark(!dark)}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
  const failure = err && <div role="alert">{err}</div>;
  const logTable = (logs: Row[]) => (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {["操作时间", "操作账号", "事件", "对象", "结果"].map((t) => (
              <th key={t}>{t}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {logs.map((l, i) => (
            <tr key={i}>
              <td>{time(l.at)}</td>
              <td>{l.actor}</td>
              <td>{l.action}</td>
              <td>{l.target || "—"}</td>
              <td>
                <span className={l.ok ? "tag" : "tag off"}>
                  {l.ok ? "成功" : "拒绝"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  const pageTitle = tabs[tab][0];
  const list = ws
    ? [[], ws.people, ws.devices, ws.sessions, ws.audit, []][tab] || []
    : [];
  const filtered = list.filter((row) =>
    Object.values(row)
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: dark ? "#679aff" : "#1555f5",
          borderRadius: 9,
          controlHeight: 42,
          fontSize: 16,
          fontFamily: "var(--font)",
          // style.css handles reduced motion without remounting the provider tree.
        },
      }}
    >
      <AntApp key={owner}>
        {loading ? (
          <div className="center">正在连接…</div>
        ) : !ws ? (
          <main className="center">
            <div className="topTheme">{darkToggle}</div>
            <form
              className="card login"
              onSubmit={(e) => {
                e.preventDefault();
                task(async () => {
                  if (change) await api("password", { password: pw });
                  else await api("login", { login: loginName, password: pw });
                  password("");
                  await refresh();
                });
              }}
            >
              <Brand />
              <h1>{change ? "设置新密码" : "账号登录"}</h1>
              {!change && (
                <label>
                  账号
                  <Input
                    autoFocus
                    autoComplete="username"
                    prefix={<UserRound />}
                    placeholder="请输入账号"
                    value={loginName}
                    required
                    onChange={(e) => setLogin(e.target.value)}
                  />
                </label>
              )}
              <label>
                {change ? "新密码（至少 10 位）" : "密码"}
                <Input.Password
                  prefix={<LockKeyhole />}
                  required
                  autoComplete={change ? "new-password" : "current-password"}
                  placeholder="请输入密码"
                  value={pw}
                  onChange={(e) => password(e.target.value)}
                />
              </label>
              {err !== "请重新登录" && failure}
              <Button type="primary" loading={busy} block htmlType="submit">
                {change ? "确认修改" : "登录"}
              </Button>
              {change && (
                <Button
                  type="link"
                  onClick={() =>
                    task(async () => {
                      await api("logout", {});
                      clear();
                    })
                  }
                >
                  退出登录
                </Button>
              )}
            </form>
          </main>
        ) : (
          <div className="app">
            {drawer && (
              <button
                className="shade"
                aria-label="收起菜单"
                onClick={() => show(false)}
              />
            )}
            <aside className={drawer ? "expanded" : ""}>
              <Brand options={me?.options} />
              <nav>
                {[0, 10, 13, 12, 6, 7, 8, 9, 11, 1, 2, 3, 4, 5].map((i) => {
                  const [name, Icon] = tabs[i];
                  return (
                    (i === 12
                      ? !!name && me?.role !== "viewer"
                      : admin ||
                        (pc && i === 13) ||
                        i === 10 ||
                        i === 0 ||
                        i === 5) && (
                      <button
                        key={name}
                        aria-current={tab === i ? "page" : undefined}
                        onClick={() => navigate(i)}
                      >
                        <Icon />
                        {i === 9 ? "模板管理" : name}
                        {i === 13 && inbox.pulse.ids.length > 0 && (
                          <em className="s5badge">{inbox.pulse.ids.length}</em>
                        )}
                      </button>
                    )
                  );
                })}
              </nav>
              <footer>
                <span className={online ? "dot" : "dot red"} />
                {online ? "内网已连接" : "连接中断"}
              </footer>
            </aside>
            <main className="work">
              <header>
                <button
                  ref={menuButton}
                  className="icon menu"
                  aria-expanded={drawer}
                  aria-label="打开菜单"
                  onClick={() => show(true)}
                >
                  <Menu />
                </button>
                <h1>{pageTitle}</h1>
                <span className="shop">
                  <Building2 />
                  {me?.options?.company} {ws.self.shop_name}
                </span>
                {darkToggle}
                {pc && (
                  <Inbox
                    inbox={inbox}
                    navigate={() => {
                      if (tab !== 13) setPeek(true);
                      else refreshIssues((n) => n + 1);
                    }}
                  />
                )}
                <button className="account" onClick={() => navigate(5)}>
                  <b>{ws.self.name[0]}</b>
                  <span>{ws.self.name}</span>
                  <ChevronDown size={16} />
                </button>
                <button
                  className="icon"
                  aria-label="退出登录"
                  title="退出登录"
                  onClick={() =>
                    task(async () => {
                      await api("logout", {});
                      clear();
                    })
                  }
                >
                  <LogOut />
                </button>
              </header>
              {!modal && !confirm && failure}
              {!secret && notice && <div role="status">{notice}</div>}
              {warning && (
                <div role="status">即将闲置锁定，继续操作可保持登录</div>
              )}
              <Owner.Provider value={owner}>
                <NotesProvider>
                  {pc && me && (
                    <Drawer
                      title="异常中心"
                      open={peek}
                      size="min(100vw, 1080px)"
                      destroyOnHidden
                      onClose={() => setPeek(false)}
                    >
                      {peek && (
                        <Inspection
                          pulse={JSON.stringify(inbox.pulse)}
                          tab={13}
                          user={me}
                          api={api}
                          navigate={navigate}
                          openIssue={(id) => focusIssue(id)}
                        />
                      )}
                    </Drawer>
                  )}
                  <section key={owner + tab} className="page">
                    {(tab >= 10 || (pc && tab === 0)) && me && (
                      <Inspection
                        pulse={JSON.stringify(inbox.pulse)}
                        issueRefresh={issueRefresh}
                        initialId={issueId}
                        openIssue={(id: number) => {
                          navigate(13);
                          focusIssue(id);
                        }}
                        tab={tab}
                        user={me}
                        api={api}
                        navigate={navigate}
                      />
                    )}
                    {admin && tab >= 6 && tab < 10 && (
                      <Catalog
                        tab={tab}
                        refresh={refresh}
                        owner={!!me?.manage_shops}
                      />
                    )}
                    {tab === 0 && !pc && (
                      <>
                        <div className="bar">
                          <strong>{admin ? "访问概览" : "我的账号"}</strong>
                          <span className="muted">
                            更新于 {date.toLocaleTimeString("zh-CN")}
                          </span>
                          <button
                            className="icon"
                            aria-label="刷新"
                            disabled={busy}
                            onClick={() => task(refresh)}
                          >
                            <RefreshCw size={19} />
                          </button>
                        </div>
                        {admin ? (
                          <div className="metrics">
                            {(
                              [
                                ["人员总数", ws.people!.length, UsersRound, 1],
                                [
                                  "已启用账号",
                                  ws.people!.filter((p) => p.enabled).length,
                                  ShieldCheck,
                                  1,
                                ],
                                [
                                  "登记终端",
                                  ws.devices!.filter((d) => !d.unbound).length,
                                  Smartphone,
                                  2,
                                ],
                                ["在线会话", ws.sessions!.length, Activity, 3],
                              ] as const
                            ).map(([name, n, Icon, i]) => (
                              <button
                                key={name}
                                className="card metric"
                                onClick={() => navigate(i)}
                              >
                                <span>
                                  {name}
                                  <strong>{n}</strong>
                                </span>
                                <i>
                                  <Icon size={29} />
                                </i>
                              </button>
                            ))}
                          </div>
                        ) : (
                          <div className="card panel">
                            <h2>
                              {ws.self.name} · {ws.self.role_name}
                            </h2>
                            {me?.options?.company} {ws.self.shop_name}　
                            {ws.self.duty || "全车间"}　{ws.self.login}
                          </div>
                        )}
                        <div className="card panel">
                          <div className="bar">
                            <h2>{admin ? "近期操作" : "我的登录与操作"}</h2>
                            {admin && (
                              <button
                                className="link"
                                onClick={() => navigate(4)}
                              >
                                查看全部 <ChevronRight size={16} />
                              </button>
                            )}
                          </div>
                          {logTable(ws.audit.slice(0, 8))}
                        </div>
                      </>
                    )}
                    {tab > 0 && tab < 5 && (
                      <div className="card panel">
                        <div className="bar wrap">
                          <Input
                            allowClear
                            className="search"
                            value={query}
                            onChange={(e) => search(e.target.value)}
                            prefix={<Search size={18} />}
                            placeholder="搜索当前列表"
                          />
                          <span className="muted">共 {filtered.length} 条</span>
                          <button
                            className="icon"
                            aria-label="刷新"
                            onClick={() => task(refresh)}
                          >
                            <RefreshCw size={19} />
                          </button>
                          {tab === 1 && (
                            <>
                              <Importer kind="people" reload={refresh} />
                              <Button onClick={() => open("批量创建")}>
                                批量创建
                              </Button>
                            </>
                          )}
                          {tab < 3 && (
                            <Button
                              type="primary"
                              icon={<Plus size={17} />}
                              onClick={() =>
                                open(tab === 1 ? "新增人员" : "登记终端")
                              }
                            >
                              {tab === 1 ? "新增人员" : "登记终端"}
                            </Button>
                          )}
                        </div>
                        {tab === 4 ? (
                          logTable(filtered)
                        ) : (
                          <div className="scroll">
                            <table>
                              <thead>
                                <tr>
                                  {(tab === 1
                                    ? [
                                        "账号",
                                        "姓名",
                                        "角色",
                                        "主责工序",
                                        "状态",
                                        "操作",
                                      ]
                                    : tab === 2
                                      ? ["终端编号", "状态", "操作"]
                                      : [
                                          "姓名",
                                          "终端",
                                          "登录时间",
                                          "最后访问",
                                          "操作",
                                        ]
                                  ).map((h) => (
                                    <th key={h}>{h}</th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {filtered.map((r) => {
                                  const resource = [
                                    "",
                                    "users",
                                    "terminals",
                                    "sessions",
                                  ][tab];
                                  const action = (
                                    label: string,
                                    act: string,
                                  ) => (
                                    <button
                                      className="link"
                                      onClick={() =>
                                        setConfirm({
                                          label:
                                            label +
                                            " · " +
                                            (r.login || r.label || r.name),
                                          path:
                                            resource + "/" + r.id + "/" + act,
                                        })
                                      }
                                    >
                                      {label}
                                    </button>
                                  );
                                  return (
                                    <tr key={String(r.id)}>
                                      {tab === 1 ? (
                                        <>
                                          <td>{r.login}</td>
                                          <td>{r.name}</td>
                                          <td>{r.role}</td>
                                          <td>{r.duty || "—"}</td>
                                        </>
                                      ) : tab === 2 ? (
                                        <td>{r.label}</td>
                                      ) : (
                                        <>
                                          <td>{r.name}</td>
                                          <td>{r.device}</td>
                                          <td>{time(r.created_at)}</td>
                                          <td>{time(r.last_seen)}</td>
                                        </>
                                      )}
                                      {tab !== 3 && (
                                        <td>
                                          <span
                                            className={
                                              r.enabled ? "tag" : "tag off"
                                            }
                                          >
                                            {r.unbound
                                              ? "已解绑"
                                              : r.enabled
                                                ? "启用"
                                                : "禁用"}
                                          </span>
                                        </td>
                                      )}
                                      <td>
                                        {r.id === me?.id ||
                                        r.id === me?.session_id ? (
                                          "当前账号"
                                        ) : tab === 3 ? (
                                          action("强制下线", "revoke")
                                        ) : r.unbound ? (
                                          "—"
                                        ) : (
                                          <>
                                            {r.enabled
                                              ? action("禁用", "disable")
                                              : action("启用", "enable")}{" "}
                                            {tab === 2 &&
                                              action("解绑", "unbind")}
                                          </>
                                        )}
                                      </td>
                                    </tr>
                                  );
                                })}
                              </tbody>
                            </table>
                          </div>
                        )}
                        {!filtered.length && (
                          <p className="empty">没有匹配的记录</p>
                        )}
                      </div>
                    )}
                    {tab === 5 && (
                      <div className="card panel settings">
                        <h2>显示与安全</h2>
                        <div>
                          深色模式
                          <Switch checked={dark} onChange={setDark} />
                        </div>
                        <div>
                          减少动态效果{os && "（系统已开启）"}
                          <Switch
                            disabled={os}
                            checked={os || reduce}
                            onChange={setReduce}
                          />
                        </div>
                        <div>
                          当前账号　{ws.self.login} · {ws.self.role_name}
                          <Button onClick={() => open("修改密码")}>
                            修改密码
                          </Button>
                        </div>
                        {admin && (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              create("settings", {
                                idle_minutes: Number(
                                  new FormData(e.currentTarget).get("idle"),
                                ),
                              });
                            }}
                          >
                            闲置锁定（分钟）
                            <Input
                              key={me?.idle_minutes}
                              name="idle"
                              required
                              type="number"
                              min={1}
                              max={480}
                              defaultValue={me?.idle_minutes}
                            />
                            <Button
                              type="primary"
                              loading={busy}
                              htmlType="submit"
                            >
                              保存
                            </Button>
                          </form>
                        )}
                      </div>
                    )}
                    {tab === 5 && admin && (
                      <Policy user={me} api={api} refresh={refresh} />
                    )}
                    {tab === 5 && admin && (
                      <Backup api={api} refresh={refresh} />
                    )}
                  </section>
                </NotesProvider>
              </Owner.Provider>
            </main>
          </div>
        )}
        <Modal
          title={confirm?.label || modal}
          open={!!me && (!!modal || !!confirm)}
          destroyOnHidden
          footer={null}
          onCancel={close}
          keyboard={!busy && !secret}
          maskClosable={!busy && !secret}
          closable={!busy && !secret}
        >
          {confirm ? (
            <>
              <p>
                {confirm.path.endsWith("/unbind")
                  ? "解绑会永久撤销当前凭据，再次登记需使用新编号。"
                  : "请确认本次操作，变更将立即生效。"}
              </p>
              <Button
                loading={busy}
                type="primary"
                onClick={() => create(confirm.path, {})}
              >
                确认
              </Button>
            </>
          ) : secret ? (
            <>
              <p>仅显示一次，请通过安全渠道交付。</p>
              <Credential value={secret} />
              <Button type="primary" onClick={close}>
                已保存，关闭
              </Button>
            </>
          ) : (
            <form
              className="fields"
              onSubmit={(e) => {
                e.preventDefault();
                const data = Object.fromEntries(new FormData(e.currentTarget));
                if (tab === 5) create("password", data);
                else if (tab === 2) create("terminals", data);
                else if (modal === "批量创建") {
                  const entries = String(data.batch)
                    .trim()
                    .split(/\r?\n/)
                    .map((line) => {
                      const [login, name, title, duty] = line
                        .trim()
                        .split(/[,，\t]/)
                        .map((x) => x.trim());
                      return {
                        login,
                        name,
                        role: roles.find((r) => r.label === title)?.value,
                        duty,
                      };
                    });
                  create("users", entries);
                } else create("users", [{ ...data, role }]);
              }}
            >
              {tab === 5 ? (
                <Input.Password
                  name="password"
                  required
                  minLength={10}
                  placeholder="新密码，至少 10 位"
                />
              ) : tab === 2 ? (
                <Input
                  name="label"
                  placeholder="终端编号，如 PDA-02"
                  required
                />
              ) : modal === "批量创建" ? (
                <>
                  <p>每行一人，粘贴表格或使用逗号分隔，最多 50 人。</p>
                  <Input.TextArea
                    rows={6}
                    required
                    name="batch"
                    placeholder="账号,姓名,角色,主责工序"
                  />
                </>
              ) : (
                <>
                  <Input
                    name="login"
                    placeholder="账号（字母、数字等）"
                    required
                  />
                  <Input name="name" placeholder="姓名" required />
                  <Select options={roles} value={role} onChange={pick} />
                  <Input name="duty" placeholder="主责工序（可选）" />
                </>
              )}
              <Button type="primary" htmlType="submit" loading={busy}>
                确认保存
              </Button>
            </form>
          )}
          {failure}
        </Modal>
      </AntApp>
    </ConfigProvider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
