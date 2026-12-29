import { readJson } from "./response";
import { useState, useEffect, useRef } from "react";
import {
  Button,
  Modal,
  Input,
  Select,
  Checkbox,
  Switch,
  InputNumber,
  Pagination,
  App as AntApp,
} from "antd";
import {
  Plus,
  Search,
  Download,
  Printer,
  ArrowLeftRight,
  PencilLine,
  History,
  FileSpreadsheet,
  ImagePlus,
  Factory,
  RefreshCw,
} from "lucide-react";
import { TemplateEditor } from "./templates";
import "./catalog.css";

export function Credential({ value }: { value: string }) {
  const [note, tell] = useState("");
  return (
    <>
      <pre>{value}</pre>
      <Button
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            tell("已复制，请妥善保管");
          } catch {
            tell("请选中上方凭据手动复制");
          }
        }}
      >
        复制凭据
      </Button>
      <p aria-live="polite">{note}</p>
    </>
  );
}

export type Kind = "device" | "line" | "project" | "process";
export type Entry = {
  kind: Kind;
  code: string;
  name: string;
  rev: number;
  attrs: Record<string, string>;
  enabled: boolean;
  process?: string;
  line?: string;
  location?: string;
  state?: string;
  project?: string;
  qr?: string;
};
export type Field = {
  code: string;
  label: string;
  type: string;
  group: string;
  unit: string;
  scale: number;
  low: string;
  high: string;
  incLow: boolean;
  incHigh: boolean;
  options: string[];
  abnormal: string[];
  required: boolean;
  voice: boolean;
  instructions: string;
  na: boolean;
  unavailable: boolean;
  reason: boolean;
  image: string;
  count: number;
  length: number;
};
export type Form = {
  base: Field[];
  generic: boolean;
  variants: Record<string, Field[] | null>;
};
export type Data = {
  shop: string;
  name: string;
  catalog: Entry[];
  devices: Entry[];
  templates: { process: string; rev: number; version: number; draft: Form }[];
  history: {
    device: string;
    actor: string;
    batch: string;
    at: string;
    previous: string;
    project: string;
    mode: string;
  }[];
  versions: {
    process: string;
    version: number;
    actor: string;
    at: string;
    restored_from?: number;
  }[];
  units: string[];
  types: string[];
};
export type Context = {
  d: Data;
  save: (path: string, data: unknown) => Promise<boolean>;
  reload: () => Promise<void>;
  notify: (s: string) => void;
};
export const root = "/api/v1/catalog";
export const options = (a: string[]) =>
  a.map((value) => ({ value, label: value }));
export const choices = (d: Data, k: Kind) =>
  d.catalog
    .filter((r) => r.kind === k && r.enabled)
    .map((x) => ({ value: x.code, label: x.name }));
export const label = (d: Data, k: Kind, c?: string) =>
  d.catalog.find((r) => r.kind === k && r.code === c)?.name || c || "—";
export const date = (s: string) => new Date(s).toLocaleString("sv-SE");
const names = {
  device: "设备",
  line: "产线",
  project: "项目",
  process: "工序",
};
const states = ["在用", "停机", "维修", "报废"];
const blank = (kind: Kind): Entry => ({
  kind,
  code: "",
  name: "",
  rev: 0,
  enabled: true,
  attrs: {},
  ...(kind === "device" ? { state: "在用" } : {}),
});
export async function call(path: string, body?: unknown) {
  const r = await fetch(root + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "X-Inspection": "1", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (r.ok && path === "/zip") {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "设备二维码.zip";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    return;
  }
  return readJson(r);
}
function FilePick({
  image = false,
  load,
}: {
  image?: boolean;
  load: (data: string) => Promise<void>;
}) {
  const { message } = AntApp.useApp(),
    ref = useRef<HTMLInputElement>(null);
  const [busy, set] = useState(false);
  return (
    <>
      <input
        hidden
        ref={ref}
        type="file"
        accept={image ? "image/png,image/jpeg,image/webp" : ".xlsx"}
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (!f) return;
          if (f.size > 3000000) {
            message.error("文件不能超过 3 MB");
            return;
          }
          const reader = new FileReader();
          set(true);
          reader.onload = () =>
            load(String(reader.result).split(",")[1])
              .catch((e) => message.error(e.message))
              .finally(() => set(false));
          reader.onerror = () => {
            set(false);
            message.error("无法读取文件");
          };
          reader.readAsDataURL(f);
        }}
      />
      <Button
        loading={busy}
        icon={image ? <ImagePlus size={18} /> : <FileSpreadsheet size={18} />}
        onClick={() => ref.current?.click()}
      >
        {image ? "上传图片" : "选择 Excel"}
      </Button>
    </>
  );
}
export function Photo({
  value,
  onChange,
}: {
  value?: string;
  onChange: (s: string) => void;
}) {
  return (
    <div className="actions">
      {value && <img className="thumb" src={root + "/image/" + value} />}
      <FilePick
        image
        load={async (data) => onChange((await call("/image", { data })).id)}
      />
      {value && (
        <Button type="text" onClick={() => onChange("")}>
          移除
        </Button>
      )}
    </div>
  );
}
export function Importer({
  kind,
  reload,
}: {
  kind: string;
  reload: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false),
    [busy, setBusy] = useState(false);
  const [preview, set] = useState<{
    rows: string[][];
    headers: string[];
    errors: string[];
    updates: string[];
    token: string;
  }>();
  const { message, modal } = AntApp.useApp();
  return (
    <>
      <Button
        icon={<FileSpreadsheet size={18} />}
        onClick={() => {
          set(undefined);
          setOpen(true);
        }}
      >
        Excel 导入
      </Button>
      <Modal
        width={840}
        title="标准 Excel 导入"
        open={open}
        onCancel={() => setOpen(false)}
        okText="确认写入"
        okButtonProps={{ disabled: !preview?.token }}
        confirmLoading={busy}
        onOk={async () => {
          setBusy(true);
          try {
            const r = await call("/confirm/" + preview?.token, {});
            setOpen(false);
            if (r.secret)
              modal.info({
                title: "请保存一次性凭据",
                keyboard: false,
                maskClosable: false,
                closable: false,
                okText: "已保存，关闭",
                content: <Credential value={r.secret} />,
              });
            message.success(
              kind === "form" ? "已导入草稿，请核对后发布" : "导入成功",
            );
            await reload();
          } catch (e) {
            message.error(String(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="actions">
          <Button href={root + "/sample/" + kind} icon={<Download size={16} />}>
            下载标准模板
          </Button>
          <FilePick
            load={async (data) => {
              set(undefined);
              set(await call("/preview/" + kind, { data }));
            }}
          />
        </div>
        <p className="help">
          请替换示例行。
          {kind === "form"
            ? "按工序和项目替换对应组草稿，不影响正式版本。"
            : "仅新增，不覆盖已有档案。"}
        </p>
        {preview && (
          <>
            <strong>
              共 {preview.rows.length} 行 · {preview.errors.length} 项错误
            </strong>
            {preview.updates.length > 0 && (
              <p>将更新已有草稿：{preview.updates.join("、")}</p>
            )}
            {!!preview.errors.length && (
              <p>
                按下方单元格编号修改原文件，再重新选择文件预览。当前未写入数据。
              </p>
            )}
            <div className="scroll limits">
              {preview.errors.map((t, i) => (
                <p key={i} role="alert">
                  {t}
                </p>
              ))}
              <table>
                <thead>
                  <tr>
                    {preview.headers.map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((r, i) => (
                    <tr key={i}>
                      {r.map((v, j) => (
                        <td key={j}>{v}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Modal>
    </>
  );
}

export default function Catalog({
  tab,
  refresh,
  owner,
}: {
  tab: number;
  refresh: () => Promise<void>;
  owner: boolean;
}) {
  const { message, modal } = AntApp.useApp();
  const [d, set] = useState<Data>(),
    [error, fail] = useState("");
  const seq = useRef(0),
    pending = useRef(false);
  async function reload() {
    const id = ++seq.current;
    try {
      const data = await call("");
      if (seq.current === id) {
        set(data);
        fail("");
      }
    } catch (e) {
      fail(String(e));
    }
  }
  useEffect(() => {
    reload();
  }, []);
  async function save(path: string, data: unknown) {
    if (pending.current) return false;
    pending.current = true;
    try {
      const r = await call(path, data);
      await reload();
      if (r.secret)
        modal.info({
          title: "请保存新车间管理员的初始密码",
          keyboard: false,
          maskClosable: false,
          closable: false,
          okText: "已保存，关闭",
          content: <Credential value={r.secret} />,
        });
      message.success("已保存");
      refresh().catch(() => fail("账号信息刷新失败"));
      return true;
    } catch (e) {
      message.error(String(e));
      return false;
    } finally {
      pending.current = false;
    }
  }
  if (error || !d)
    return (
      <div className="card panel">
        {error || "正在加载…"}
        {error && <Button onClick={reload}>重新加载</Button>}
      </div>
    );
  const props = { d, reload, save, notify: (s: string) => message.error(s) };
  return (
    <div className="catalog">
      {tab === 9 ? (
        <TemplateEditor {...props} />
      ) : (
        <Ledger {...props} tab={tab} owner={owner} />
      )}
    </div>
  );
}

function Ledger({
  d,
  save,
  reload,
  notify,
  tab,
  owner,
}: Context & { tab: number; owner: boolean }) {
  const [kind, setKind] = useState<Kind>(
    tab === 6 ? "device" : tab === 7 ? "project" : "process",
  );
  const [q, search] = useState(""),
    [process, filter] = useState(""),
    [state, status] = useState(""),
    [page, go] = useState(1);
  const [selected, choose] = useState<string[]>([]),
    [focusPoint, focus] = useState("YH-001");
  const [edit, form] = useState<Entry>(),
    [popup, show] = useState("");
  const [shop, setShop] = useState({ name: d.name, code: d.shop, login: "" });
  const device = kind === "device",
    name = names[kind];
  const records = (
    device ? d.devices : d.catalog.filter((r) => r.kind === kind)
  ).filter(
    (r) =>
      (r.code + r.name).toLowerCase().includes(q.trim().toLowerCase()) &&
      (!process || process === r.process) &&
      (!state || state === r.state),
  );
  const visible = records.slice((page - 1) * 10, page * 10);
  const active = visible.find((r) => r.code === focusPoint) || visible[0];
  const ids = selected.length ? selected : active ? [active.code] : [];
  const change = (e: Partial<Entry>) => form({ ...edit!, ...e });
  const attr = (key: string, value: string) =>
    change({ attrs: { ...edit!.attrs, [key]: value } });
  function reset() {
    go(1);
    choose([]);
  }
  const extra: Record<string, string> = device
    ? { model: "设备型号", maker: "设备厂家", owner: "负责人", notes: "备注" }
    : kind === "project"
      ? { customer: "委托方", model: "产品型号" }
      : { notes: "备注" };
  return (
    <>
      <div className="card tools actions">
        {tab === 8 && (
          <Select
            value={kind}
            options={[
              { label: "工序", value: "process" },
              { label: "产线", value: "line" },
            ]}
            onChange={(v) => {
              setKind(v);
              search("");
              reset();
            }}
          />
        )}
        <Input
          prefix={<Search size={17} />}
          placeholder={"请输入" + name + "编号或名称"}
          value={q}
          allowClear
          onChange={(e) => {
            search(e.target.value);
            reset();
          }}
        />
        {device && (
          <>
            <span>工序</span>
            <Select
              value={process}
              options={[
                { value: "", label: "全部工序" },
                ...choices(d, "process"),
              ]}
              onChange={(s) => {
                filter(s);
                reset();
              }}
            />
            <span>设备状态</span>
            <Select
              value={state}
              options={[{ value: "", label: "全部状态" }, ...options(states)]}
              onChange={(s) => {
                status(s);
                reset();
              }}
            />
          </>
        )}
        <span className="flex" />
        {tab === 8 && (
          <Button onClick={() => show("车间设置")}>车间设置</Button>
        )}
        {(device || kind === "project") && (
          <Importer kind={kind} reload={reload} />
        )}
        <Button
          type="primary"
          icon={<Plus size={18} />}
          onClick={() => form(blank(kind))}
        >
          新增{name}
        </Button>
      </div>
      <div className={"split " + (device ? "" : "single")}>
        <div className="card panel">
          <div className="actions title">
            <h2>
              {name}列表 ({records.length})
            </h2>
            {device && (
              <>
                <Button
                  disabled={!ids.length}
                  icon={<ArrowLeftRight size={18} />}
                  onClick={() => show("批量换产")}
                >
                  {selected.length
                    ? "批量换产（" + ids.length + "）"
                    : "当前设备换产"}
                </Button>
                <Button
                  disabled={!ids.length}
                  icon={<Printer size={18} />}
                  onClick={() => show("打印标签")}
                >
                  {selected.length
                    ? "打印标签（" + ids.length + "）"
                    : "打印标签"}
                </Button>
              </>
            )}
          </div>
          {device && !selected.length && active && (
            <div className="selection">
              当前操作设备 · {active.code}　{active.name}
            </div>
          )}
          {selected.length > 0 && (
            <div className="selection">
              {selected.length === records.length ? "已选全部筛选结果" : "已选"}{" "}
              {selected.length} 台
              {selected.length >
              visible.filter((v) => selected.includes(v.code)).length
                ? "（含其他页）"
                : ""}{" "}
              <Button type="link" onClick={() => choose([])}>
                清空
              </Button>
            </div>
          )}
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {device && (
                    <th>
                      <Checkbox
                        aria-label="全选筛选结果"
                        checked={
                          !!selected.length &&
                          selected.length === records.length
                        }
                        indeterminate={
                          selected.length > 0 &&
                          selected.length < records.length
                        }
                        onChange={(e) =>
                          choose(
                            e.target.checked ? records.map((x) => x.code) : [],
                          )
                        }
                      />
                    </th>
                  )}
                  <th>{name}编号</th>
                  <th>{name}名称</th>
                  {device ? (
                    <>
                      <th>工序</th>
                      <th>当前项目</th>
                    </>
                  ) : (
                    Object.values(extra).map((x) => <th key={x}>{x}</th>)
                  )}
                  <th>状态</th>
                  {!device && <th>操作</th>}
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr
                    key={r.code}
                    className={device && active === r ? "selected" : ""}
                    onClick={() => focus(r.code)}
                  >
                    {device && (
                      <td>
                        <Checkbox
                          aria-label={"选择" + r.code}
                          checked={selected.includes(r.code)}
                          onChange={(e) =>
                            choose(
                              e.target.checked
                                ? [...selected, r.code]
                                : selected.filter((c) => c !== r.code),
                            )
                          }
                        />
                      </td>
                    )}
                    <td>
                      {device ? (
                        <button className="cell" onClick={() => focus(r.code)}>
                          {r.code}
                        </button>
                      ) : (
                        r.code
                      )}
                    </td>
                    <td>{r.name}</td>
                    {device ? (
                      <>
                        <td>{label(d, "process", r.process)}</td>
                        <td>{label(d, "project", r.project)}</td>
                      </>
                    ) : (
                      Object.keys(extra).map((k) => (
                        <td key={k}>{r.attrs[k] || "—"}</td>
                      ))
                    )}
                    <td>
                      <span
                        className={
                          (device ? r.state === "在用" : r.enabled)
                            ? "tag"
                            : "tag amber"
                        }
                      >
                        {device ? r.state : r.enabled ? "启用" : "停用"}
                      </span>
                    </td>
                    {!device && (
                      <td>
                        <Button
                          type="link"
                          onClick={() => form({ ...r, kind })}
                        >
                          编辑
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!visible.length && <p className="empty">暂无匹配的{name}</p>}
          <div className="actions pages">
            <small>共 {records.length} 条</small>
            <Pagination
              current={page}
              pageSize={10}
              showSizeChanger={false}
              total={records.length}
              onChange={go}
            />
          </div>
        </div>
        {device && active && (
          <div className="card panel detail" key={active.code}>
            <div className="actions title">
              <h2>设备详情</h2>
              <Button
                type="link"
                icon={<PencilLine size={18} />}
                onClick={() => {
                  const { qr, ...r } = active;
                  form({ ...r, kind, enabled: true });
                }}
              >
                编辑
              </Button>
            </div>
            <div className="illustration">
              {active.attrs.photo ? (
                <img
                  alt={active.name}
                  src={root + "/image/" + active.attrs.photo}
                />
              ) : (
                <Factory size={90} />
              )}
              <div>
                <img src={root + "/qr/" + active.code} alt="二维码" />
                <strong>{active.code}</strong>
              </div>
            </div>
            <dl>
              {Object.entries({
                名称: active.name,
                所属工序: label(d, "process", active.process),
                位置: d.name + " " + active.location,
                产线: label(d, "line", active.line),
                当前项目: label(d, "project", active.project),
                负责人: active.attrs.owner,
                型号: active.attrs.model,
                厂家: active.attrs.maker,
                备注: active.attrs.notes,
              })
                .filter(([, v]) => v)
                .map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
            </dl>
            <Button
              block
              type="primary"
              ghost
              href={root + "/qr/" + active.code}
              download={active.code + ".png"}
              icon={<Download size={18} />}
            >
              下载二维码
            </Button>
            <Button
              block
              type="text"
              icon={<History size={16} />}
              onClick={() => show("换产历史")}
            >
              换产历史
            </Button>
          </div>
        )}
      </div>
      <Modal
        width={680}
        title={(edit?.rev ? "编辑" : "新增") + name}
        open={!!edit}
        onCancel={() => form(undefined)}
        onOk={async () => {
          if (edit && (await save("/entity", edit))) {
            form(undefined);
            focus(edit.code);
            reset();
            search("");
            filter("");
            status("");
          }
        }}
      >
        {edit && (
          <div className="editor">
            <label>
              {name}编号
              <Input
                value={edit.code}
                disabled={!!edit.rev}
                onChange={(e) => change({ code: e.target.value })}
              />
            </label>
            <label>
              {name}名称
              <Input
                value={edit.name}
                onChange={(e) => change({ name: e.target.value })}
              />
            </label>
            {device ? (
              <>
                {(["process", "line", "project"] as const).map((k) => (
                  <label key={k}>
                    {names[k]}
                    <Select
                      allowClear
                      value={edit[k] || undefined}
                      placeholder={k === "process" ? "必选" : "请选择"}
                      disabled={k === "project" && !!edit.rev}
                      options={choices(d, k)}
                      onChange={(v) => change({ [k]: v || "" })}
                    />
                  </label>
                ))}
                <label>
                  设备位置
                  <Input
                    value={edit.location}
                    onChange={(e) => change({ location: e.target.value })}
                  />
                </label>
                <label>
                  设备状态
                  <Select
                    value={edit.state}
                    options={options(states)}
                    onChange={(v) => change({ state: v })}
                  />
                </label>
              </>
            ) : (
              <label>
                启用
                <Switch
                  checked={edit.enabled}
                  onChange={(v) => change({ enabled: v })}
                />
              </label>
            )}
            {Object.entries(extra).map(([k, n]) => (
              <label key={k}>
                {n}
                <Input
                  value={edit.attrs[k]}
                  onChange={(e) => attr(k, e.target.value)}
                />
              </label>
            ))}
            {device && (
              <Photo
                value={edit.attrs.photo}
                onChange={(v) => attr("photo", v)}
              />
            )}
          </div>
        )}
      </Modal>
      <Modal
        title="车间设置"
        open={popup === "车间设置"}
        onCancel={() => show("")}
        onOk={async () => {
          if (await save("/shop", shop)) show("");
        }}
      >
        <div className="fields">
          <Input
            disabled={!owner}
            value={shop.code}
            onChange={(e) => setShop({ ...shop, code: e.target.value })}
          />
          <Input
            value={shop.name}
            onChange={(e) => setShop({ ...shop, name: e.target.value })}
          />
          {shop.code !== d.shop && (
            <Input
              placeholder="新车间管理员账号"
              value={shop.login}
              onChange={(e) => setShop({ ...shop, login: e.target.value })}
            />
          )}
          {owner && <p>修改编号将新建独立车间并创建该车间的管理员。</p>}
        </div>
      </Modal>
      <Modal
        title={active?.code + " · 换产历史"}
        open={popup === "换产历史"}
        onCancel={() => show("")}
        footer={null}
      >
        <div className="limits">
          {d.history
            .filter((h) => h.device === active?.code)
            .map((h) => (
              <div className="history" key={h.batch}>
                <b>
                  {h.previous || "—"} → {h.project || "通用"}
                </b>
                　{h.actor} · {h.mode}
                <p>{date(h.at)}</p>
                <small>{h.batch}</small>
              </div>
            ))}
        </div>
      </Modal>
      {popup === "批量换产" && (
        <Change
          d={d}
          ids={ids}
          save={save}
          close={() => {
            show("");
            choose([]);
          }}
          notify={notify}
        />
      )}
      {popup === "打印标签" && (
        <Labels d={d} ids={ids} notify={notify} close={() => show("")} />
      )}
    </>
  );
}

type Dialog = {
  d: Data;
  ids: string[];
  notify: (s: string) => void;
  close: () => void;
};
function Change({
  d,
  ids,
  save,
  close,
  notify,
}: Dialog & Pick<Context, "save">) {
  const [mode, setMode] = useState("设备"),
    [scope, group] = useState(""),
    [target, project] = useState<string>();
  const [result, preview] = useState<{
    token: string;
    changes: {
      code: string;
      project: string;
      error: string;
      version: number;
    }[];
  }>();
  const [pending, wait] = useState(false);
  const data = { mode, keys: mode === "设备" ? ids : [scope], project: target };
  return (
    <Modal
      open
      width={680}
      title="批量换产"
      onCancel={close}
      confirmLoading={pending}
      okText={result ? "确认换产" : "预览影响"}
      okButtonProps={{
        disabled:
          target === undefined ||
          (mode !== "设备" && !scope) ||
          !!result?.changes.some((r) => r.error),
      }}
      onOk={async () => {
        wait(true);
        try {
          if (!result) preview(await call("/switch", data));
          else if (await save("/switch", { ...data, token: result.token }))
            close();
          else preview(undefined);
        } catch (e) {
          notify(String(e));
        } finally {
          wait(false);
        }
      }}
    >
      <fieldset disabled={pending} style={{ border: 0, margin: 0, padding: 0 }}>
        <div className="actions">
          <Select
            disabled={pending}
            value={mode}
            options={options(["设备", "工序", "产线"])}
            onChange={(v) => {
              setMode(v);
              group("");
              preview(undefined);
            }}
          />
          {mode === "设备" ? (
            <span>
              {ids.length === 1
                ? "设备 " + ids[0]
                : "已选 " + ids.length + " 台"}
            </span>
          ) : (
            <Select
              disabled={pending}
              placeholder={"选择" + mode}
              options={choices(d, mode === "工序" ? "process" : "line")}
              value={scope || undefined}
              onChange={(v) => {
                group(v);
                preview(undefined);
              }}
            />
          )}
          <Select
            disabled={pending}
            placeholder="目标项目"
            value={target}
            options={[
              { value: "", label: "通用（无项目）" },
              ...choices(d, "project"),
            ]}
            onChange={(v) => {
              project(v);
              preview(undefined);
            }}
          />
        </div>
      </fieldset>
      {result && (
        <div className="limits">
          <p>
            范围内 {result.changes.length} 台，本次变更{" "}
            {result.changes.filter((r) => r.project !== target).length} 台
          </p>
          {result.changes.map((r) => (
            <p key={r.code} className="history">
              {r.code}　{label(d, "project", r.project)} →{" "}
              {label(d, "project", target)}　
              {r.error || "V" + r.version + " 已匹配"}
            </p>
          ))}
        </div>
      )}
    </Modal>
  );
}

function Labels({ d, ids, notify, close }: Dialog) {
  const [width, w] = useState(85),
    [height, h] = useState(45),
    [fields, set] = useState(["设备编号", "设备名称", "工序"]);
  const records = d.devices.filter((r) => ids.includes(r.code));
  const grid = (
    <div className="labels">
      {records.map((r) => (
        <div
          key={r.code}
          style={{ width: width + "mm", height: height + "mm" }}
        >
          <img src={root + "/qr/" + r.code} alt={r.code} />
          <div>
            {Object.entries({
              设备编号: r.code,
              设备名称: r.name,
              工序: label(d, "process", r.process),
              位置: r.location,
            })
              .filter(([k]) => fields.includes(k))
              .map(([k, v]) => (
                <div key={k}>{v}</div>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
  async function print() {
    const area = document
      .querySelector(".labels")!
      .cloneNode(true) as HTMLDivElement;
    area.id = "printing";
    document.body.append(area);
    try {
      await Promise.all(
        [...area.querySelectorAll("img")].map((img) => img.decode()),
      );
      await document.fonts.ready;
    } catch {
      area.remove();
      notify("二维码加载失败，请重试");
      return;
    }
    if (
      [...area.querySelectorAll("img")].some(
        (i) => !i.complete || !i.naturalWidth,
      ) ||
      [...area.querySelectorAll<HTMLElement>(":scope > div")].some(
        (el) =>
          el.scrollHeight > el.clientHeight + 1 ||
          el.scrollWidth > el.clientWidth + 1,
      )
    ) {
      area.remove();
      notify("二维码尚未加载或标签内容过长，请扩大尺寸或减少字段");
      return;
    }
    window.print();
    area.remove();
  }
  return (
    <Modal
      open
      width={900}
      title={"打印标签 · " + ids.length + " 台"}
      onCancel={close}
      footer={
        <div className="actions">
          <Button
            onClick={() =>
              call("/zip", { codes: ids }).catch((e) => notify(e.message))
            }
          >
            下载二维码 ZIP
          </Button>
          <Button type="primary" onClick={print}>
            A4 打印
          </Button>
        </div>
      }
    >
      <div className="actions">
        宽 mm
        <InputNumber
          min={55}
          max={188}
          value={width}
          onChange={(n) => w(n || 85)}
        />
        高 mm
        <InputNumber
          min={30}
          max={100}
          value={height}
          onChange={(n) => h(n || 45)}
        />
      </div>
      <Checkbox.Group
        options={["设备编号", "设备名称", "工序", "位置"]}
        value={fields}
        onChange={set}
      />
      <div className="scroll limits">{grid}</div>
    </Modal>
  );
}
