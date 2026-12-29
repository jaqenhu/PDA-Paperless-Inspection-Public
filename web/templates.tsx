import { useConfirm } from "./work";
import { useWork } from "./work";
import { useState, useEffect, useRef } from "react";
import {
  Button,
  Input,
  Select,
  Checkbox,
  Switch,
  Modal,
  App,
  InputNumber,
} from "antd";
import {
  GripVertical,
  Plus,
  Save,
  Send,
  History,
  Mic,
  Smartphone,
  ChevronLeft,
  Camera,
  Trash2,
  ArrowUp,
  ArrowDown,
  Copy,
} from "lucide-react";
import {
  Field,
  Context,
  Form,
  choices,
  label,
  options,
  Photo,
  Importer,
  call,
  root,
  date,
} from "./catalog";

function fresh(): Field {
  return {
    code: "f_" + crypto.randomUUID().slice(0, 8),
    label: "新检查项",
    type: "数值",
    group: "运行参数",
    unit: "",
    scale: 2,
    low: "",
    high: "",
    incLow: true,
    incHigh: true,
    options: [],
    abnormal: [],
    required: true,
    voice: true,
    instructions: "",
    na: false,
    unavailable: false,
    reason: false,
    image: "",
    count: 3,
    length: 200,
  };
}
const isChoice = (t: string) => ["单选", "多选", "下拉"].includes(t);
const readonly = (t: string) => ["说明", "参考图"].includes(t);
function range(i: Field) {
  if (isChoice(i.type)) return i.options.join(" / ");
  if (i.type !== "数值") return "";
  if (i.low && i.high && i.incLow && i.incHigh) return i.low + "–" + i.high;
  return [
    i.low && (i.incLow ? "≥" : ">") + i.low,
    i.high && (i.incHigh ? "≤" : "<") + i.high,
  ]
    .filter(Boolean)
    .join(" ");
}
function Preview({
  items,
  select,
}: {
  items: Field[];
  select: (n: number) => void;
}) {
  return (
    <div className="phone">
      <div className="phoneTitle">
        <ChevronLeft />
        {items[0]?.group || "巡检预览"}
      </div>
      {items.map((i, n) => (
        <div className="question" key={n} onClick={() => select(n)}>
          {n > 0 && items[n - 1].group !== i.group && <h3>{i.group}</h3>}
          <strong>
            {String(n + 1).padStart(2, "0")}　{i.label}
          </strong>
          {i.instructions && <p>{i.instructions}</p>}
          {i.image && <img src={root + "/image/" + i.image} alt="参考图" />}
          {i.type === "数值" && range(i) && (
            <p>
              标准：{range(i)} {i.unit}
            </p>
          )}
          {isChoice(i.type) ? (
            <div className="choice">
              {i.type === "下拉" ? (
                <Select placeholder="请选择" options={options(i.options)} />
              ) : (
                i.options.map((s) => (
                  <span key={s}>
                    {i.type === "单选" ? "◯" : "□"} {s}
                  </span>
                ))
              )}
            </div>
          ) : i.type === "图片" ? (
            <Button icon={<Camera size={18} />}>添加照片</Button>
          ) : (
            !readonly(i.type) && (
              <div className={"example " + (i.type === "长文本" ? "tall" : "")}>
                {i.type === "日期时间" ? "选择日期时间" : "请输入"}
                {i.voice && <Mic size={18} />}
              </div>
            )
          )}
          {(i.na || i.unavailable) && (
            <p>
              {i.na ? "不适用　" : ""}
              {i.unavailable ? "无法检测" : ""}
            </p>
          )}
        </div>
      ))}
    </div>
  );
}

export function TemplateEditor({ d, save, reload, notify }: Context) {
  const { modal } = App.useApp();
  const ask = useConfirm();
  const processes = choices(d, "process");
  type Copy = {
    proc: string;
    project: string;
    index: number;
    draft: Form;
    rev: number;
  };
  const [copy, keep] = useWork<Copy | undefined>(
    "template",
    undefined,
    Boolean,
  );
  const [proc, setProc] = useState(
    copy?.proc ??
      (processes.find((p) => p.value === "YH")?.value ||
        processes[0]?.value ||
        ""),
  );
  const record = d.templates.find((t) => t.process === proc);
  const empty: Form = { generic: false, base: [], variants: {} };
  const draft = copy?.draft ?? record?.draft ?? empty;
  const [project, choose] = useState(
    copy?.project ?? (record?.draft.variants.X !== undefined ? "X" : ""),
  );
  const [index, select] = useState(copy?.index ?? 0);
  const [history, show] = useState(false);
  const [snapshot, view] = useState<{ content: Form; version: number }>();
  const dirty = !!copy;
  const [removed, remember] = useState<{
    field: Field;
    index: number;
    project: string;
  }>();
  useEffect(() => remember(undefined), [proc, project, record?.rev]);
  const drag = useRef<number | null>(null);
  const stale = copy && copy.rev !== (record?.rev || 0);
  useEffect(() => {
    if (copy && (copy.index !== index || copy.project !== project))
      keep({ ...copy, index, project });
  }, [project, index, copy]);
  const matched = !project || Object.hasOwn(draft.variants, project);
  const items = project ? (draft.variants[project] ?? draft.base) : draft.base;
  const i = items[index];
  const update = (v: Form) => {
    keep({
      proc,
      project,
      index,
      draft: v,
      rev: copy?.rev ?? (record?.rev || 0),
    });
  };
  const apply = (next: Field[]) =>
    update(
      project
        ? { ...draft, variants: { ...draft.variants, [project]: next } }
        : { ...draft, base: next },
    );
  const patch = (v: Partial<Field>, at = index) =>
    apply(items.map((f, n) => (n === at ? { ...f, ...v } : f)));
  function move(a: number, b: number) {
    if (b < 0 || b >= items.length) return;
    const next = [...items];
    next.splice(b, 0, next.splice(a, 1)[0]);
    apply(next);
    select(b);
  }
  const [working, wait] = useState(false);
  const latest = useRef(copy);
  useEffect(() => {
    latest.current = copy;
  }, [copy]);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  async function submit(publish: boolean, restore?: number) {
    if (!proc || !alive.current || latest.current !== copy) return;
    if (!restore && !matched) {
      notify("请先沿用基础模板或编辑当前项目的检查项");
      return;
    }
    wait(true);
    try {
      if (
        await save("/form", {
          process: proc,
          rev: copy?.rev ?? (record?.rev || 0),
          form: restore ? empty : draft,
          publish,
          restore,
        })
      ) {
        if (latest.current !== copy) return;
        keep(undefined);
        show(false);
        view(undefined);
      }
    } finally {
      wait(false);
    }
  }
  async function publish(restore?: number) {
    if (working) return;
    wait(true);
    try {
      const target = restore ? snapshot!.content : draft;
      let prior: Form = empty;
      if (record?.version) {
        try {
          prior = (await call("/version/" + proc + "/" + record.version))
            .content;
        } catch {
          notify("无法核对当前发布版本，请重试");
          return;
        }
      }
      const describe = (form: Form) => {
        const fields = new Map<string, string>();
        for (const [group, list] of Object.entries({
          "": form.base,
          ...form.variants,
        })) {
          list?.forEach((field, index) =>
            fields.set(
              JSON.stringify([group, field.code]),
              JSON.stringify([
                index,
                Object.entries(field).sort(([a], [b]) => a.localeCompare(b)),
              ]),
            ),
          );
        }
        return fields;
      };
      const before = describe(prior),
        after = describe(target);
      const added = [...after.keys()].filter((k) => !before.has(k)).length;
      const changed = [...after.keys()].filter(
        (k) => before.has(k) && before.get(k) !== after.get(k),
      ).length;
      const removed = [...before.keys()].filter((k) => !after.has(k)).length;
      if (!alive.current || latest.current !== copy) return;
      await modal.confirm({
        title: restore ? "将历史内容发布为新版本？" : "确认发布模板？",
        content: (
          <>
            <p>
              {label(d, "process", proc)} · V{record?.version || 0} → V
              {(record?.version || 0) + 1}
            </p>
            <p>
              与当前发布版相比 · 新增 {added} 项 · 调整（含排序）{changed} 项 ·
              移除 {removed} 项
            </p>
            <p>
              基础模板 {target.base.length} 项 ·{" "}
              {target.generic ? "允许" : "禁用"}通用巡检
            </p>
            {Object.entries(target.variants).map(([k, a]) => (
              <p key={k}>
                {label(d, "project", k)}　
                {a ? a.length + " 项 · 独立配置" : "沿用基础"}
              </p>
            ))}
            <p>将更新当前草稿。历史发布版本保留。</p>
          </>
        ),
        onOk: () => submit(true, restore),
      });
    } finally {
      wait(false);
    }
  }
  if (!proc)
    return (
      <div className="card panel empty">请先在「工序与产线」中新建工序。</div>
    );
  const versions = d.versions.filter((v) => v.process === proc);
  return (
    <>
      {working && <span role="status">正在核对模板…</span>}
      <div
        ref={(node) => {
          if (node) node.inert = working;
        }}
        style={{ display: "contents" }}
      >
        <div className="card tools actions">
          <Select
            aria-label="工序"
            value={proc}
            options={processes.map((x) => ({ ...x, label: x.label + "工序" }))}
            onChange={async (v) => {
              if (!dirty || (await ask("放弃当前未保存更改？"))) {
                keep(undefined);
                select(0);
                setProc(v);
                choose("");
              }
            }}
          />
          <Select
            aria-label="适用项目"
            value={project}
            options={[
              { label: "基础模板", value: "" },
              ...choices(d, "project"),
            ]}
            onChange={(v) => {
              choose(v);
              select(0);
            }}
          />
          <b>V{record?.version || 0}</b>
          <span className="tag amber">
            {dirty ? "未保存 · 本页面暂存" : "草稿"}
          </span>
          {dirty &&
            removed &&
            removed.project === project &&
            !items.some((v) => v.code === removed.field.code) && (
              <Button
                onClick={() => {
                  const next = [...items];
                  const at = Math.min(removed.index, items.length);
                  next.splice(at, 0, removed.field);
                  apply(next);
                  select(at);
                  remember(undefined);
                }}
              >
                撤销删除
              </Button>
            )}
          {dirty && (
            <Button
              onClick={async () => {
                if (await ask("放弃本页修改并重新加载已保存模板？")) {
                  keep(undefined);
                  remember(undefined);
                  select(0);
                  reload();
                }
              }}
            >
              放弃修改
            </Button>
          )}
          {stale && <span role="alert">模板已更新，请先核对已保存版本</span>}
          <span className="flex" />
          <Button
            icon={<History size={18} />}
            onClick={() => {
              view(undefined);
              show(true);
            }}
          >
            版本历史
          </Button>
          <Button onClick={() => submit(false)} icon={<Save size={18} />}>
            保存草稿
          </Button>
          <Button
            type="primary"
            icon={<Send size={18} />}
            onClick={() => publish()}
          >
            发布模板
          </Button>
        </div>
        <div className="split template">
          <div className="stack">
            <div className="card panel">
              <div className="actions title">
                <h2>检查项目</h2>
                <Button
                  type="link"
                  icon={<Plus size={17} />}
                  onClick={() => {
                    apply([...items, fresh()]);
                    select(items.length);
                  }}
                >
                  添加项目
                </Button>
                {!dirty && <Importer kind="form" reload={reload} />}
              </div>
              <div className="mode">
                {!project ? (
                  <Checkbox
                    checked={draft.generic}
                    onChange={(e) =>
                      update({ ...draft, generic: e.target.checked })
                    }
                  >
                    允许无项目设备使用通用模板
                  </Checkbox>
                ) : (
                  <>
                    <span>
                      {!matched
                        ? "未适配 · 仅预览基础项"
                        : draft.variants[project]
                          ? "项目独立配置"
                          : "沿用基础 · 编辑后转为独立配置"}
                    </span>
                    {(!matched || draft.variants[project]) && (
                      <button
                        className="link"
                        onClick={async () => {
                          if (
                            !draft.variants[project] ||
                            (await ask("替换为基础模板？"))
                          ) {
                            update({
                              ...draft,
                              variants: { ...draft.variants, [project]: null },
                            });
                            select(0);
                          }
                        }}
                      >
                        沿用基础
                      </button>
                    )}
                    {matched && (
                      <button
                        className="link"
                        onClick={async () => {
                          if (await ask("移除此项目的模板配置？")) {
                            const variants = { ...draft.variants };
                            delete variants[project];
                            update({ ...draft, variants });
                            select(0);
                          }
                        }}
                      >
                        移除适配
                      </button>
                    )}
                  </>
                )}
              </div>
              <div className="scroll">
                <table className="items">
                  <thead>
                    <tr>
                      {["", "检查项目", "类型", "单位", "标准范围", "必填"].map(
                        (h) => (
                          <th key={h}>{h}</th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((f, n) => (
                      <tr
                        key={n}
                        className={index === n ? "selected" : ""}
                        onClick={() => select(n)}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={() => {
                          if (drag.current !== null) move(drag.current, n);
                          drag.current = null;
                        }}
                      >
                        <td>
                          <span
                            draggable
                            onDragStart={() => (drag.current = n)}
                            onDragEnd={() => (drag.current = null)}
                          >
                            <GripVertical size={18} />
                          </span>
                        </td>
                        <td>
                          <button className="cell" title={f.label}>
                            {f.label || "未命名"}
                          </button>
                        </td>
                        <td>
                          <Select
                            aria-label={"类型" + n}
                            value={f.type}
                            options={options(d.types)}
                            onChange={(type) => {
                              select(n);
                              patch(
                                {
                                  ...fresh(),
                                  group: f.group,
                                  label: f.label,
                                  code: f.code,
                                  type,
                                  required: !readonly(type),
                                  voice: ["数值", "长文本", "短文本"].includes(
                                    type,
                                  ),
                                },
                                n,
                              );
                            }}
                          />
                        </td>
                        <td>
                          {f.type === "数值" ? (
                            <Select
                              showSearch
                              aria-label={"单位" + n}
                              value={f.unit || "—"}
                              options={options(["—", ...d.units])}
                              onChange={(unit) =>
                                patch({ unit: unit === "—" ? "" : unit }, n)
                              }
                            />
                          ) : (
                            "—"
                          )}
                        </td>
                        <td title={range(f)}>{range(f) || "—"}</td>
                        <td>
                          <Switch
                            aria-label={"必填" + n}
                            disabled={readonly(f.type)}
                            checked={f.required}
                            onChange={(required) => patch({ required }, n)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!items.length && (
                <p className="empty">添加检查项目，或从 Excel 导入标准模板</p>
              )}
            </div>
            {i && (
              <div className="card panel">
                <div className="actions title">
                  <h2>字段属性</h2>
                  <Button
                    aria-label="上移"
                    disabled={!index}
                    icon={<ArrowUp size={16} />}
                    onClick={() => move(index, index - 1)}
                  />
                  <Button
                    aria-label="下移"
                    disabled={index === items.length - 1}
                    icon={<ArrowDown size={16} />}
                    onClick={() => move(index, index + 1)}
                  />
                  <Button
                    aria-label="复制"
                    icon={<Copy size={16} />}
                    onClick={() => {
                      apply([
                        ...items,
                        { ...i, code: fresh().code, label: i.label + " 副本" },
                      ]);
                      select(items.length);
                    }}
                  />
                  <Button
                    aria-label="删除"
                    danger
                    icon={<Trash2 size={16} />}
                    onClick={() => {
                      remember({ field: i, index, project });
                      apply(items.filter((_, n) => n !== index));
                      select(Math.max(index - 1, 0));
                    }}
                  />
                </div>
                <div className="attributes">
                  <label>
                    检查项目
                    <Input
                      value={i.label}
                      onChange={(e) => patch({ label: e.target.value })}
                    />
                  </label>
                  {i.type === "数值" && (
                    <div className="actions bounds">
                      <label>
                        下限
                        <Input
                          value={i.low}
                          onChange={(e) => patch({ low: e.target.value })}
                        />
                      </label>
                      <label>
                        上限
                        <Input
                          value={i.high}
                          onChange={(e) => patch({ high: e.target.value })}
                        />
                      </label>
                      <label>
                        小数位
                        <InputNumber
                          value={i.scale}
                          min={0}
                          max={8}
                          onChange={(v) => patch({ scale: v ?? 0 })}
                        />
                      </label>
                    </div>
                  )}
                  {isChoice(i.type) && (
                    <>
                      <label>
                        选项
                        <Select
                          mode="tags"
                          placeholder="输入后回车"
                          value={i.options}
                          onChange={(options) =>
                            patch({
                              options,
                              abnormal: i.abnormal.filter((x) =>
                                options.includes(x),
                              ),
                            })
                          }
                        />
                      </label>
                      <label>
                        异常选项
                        <Select
                          mode="multiple"
                          value={i.abnormal}
                          options={options(i.options)}
                          onChange={(abnormal) => patch({ abnormal })}
                        />
                      </label>
                    </>
                  )}
                  {i.type === "图片" && (
                    <label>
                      最多张数
                      <InputNumber
                        min={1}
                        max={20}
                        value={i.count}
                        onChange={(v) => patch({ count: v || 1 })}
                      />
                    </label>
                  )}
                  {i.type.endsWith("文本") && (
                    <label>
                      最大字数
                      <InputNumber
                        min={1}
                        max={5000}
                        value={i.length}
                        onChange={(v) => patch({ length: v || 1 })}
                      />
                    </label>
                  )}
                  <div className="actions">
                    {["数值", "短文本", "长文本"].includes(i.type) && (
                      <Checkbox
                        checked={i.voice}
                        onChange={(e) => patch({ voice: e.target.checked })}
                      >
                        允许语音输入
                      </Checkbox>
                    )}
                    {i.type === "数值" && (
                      <>
                        <Checkbox
                          checked={i.incLow}
                          onChange={(e) => patch({ incLow: e.target.checked })}
                        >
                          包含下限
                        </Checkbox>
                        <Checkbox
                          checked={i.incHigh}
                          onChange={(e) => patch({ incHigh: e.target.checked })}
                        >
                          包含上限
                        </Checkbox>
                      </>
                    )}
                  </div>
                  <div className="actions bounds">
                    <label>
                      字段编码
                      <Input
                        value={i.code}
                        onChange={(e) => patch({ code: e.target.value })}
                      />
                    </label>
                    <label>
                      分组
                      <Input
                        value={i.group}
                        onChange={(e) => patch({ group: e.target.value })}
                      />
                    </label>
                  </div>
                  <label>
                    检查说明
                    <Input
                      value={i.instructions}
                      onChange={(e) => patch({ instructions: e.target.value })}
                    />
                  </label>
                  {!readonly(i.type) && (
                    <div className="actions">
                      <Checkbox
                        checked={i.na}
                        onChange={(e) => patch({ na: e.target.checked })}
                      >
                        允许不适用
                      </Checkbox>
                      <Checkbox
                        checked={i.unavailable}
                        onChange={(e) =>
                          patch({ unavailable: e.target.checked })
                        }
                      >
                        允许无法检测
                      </Checkbox>
                      <Checkbox
                        checked={i.reason}
                        onChange={(e) => patch({ reason: e.target.checked })}
                      >
                        特殊状态需说明
                      </Checkbox>
                    </div>
                  )}
                  <Photo
                    key={proc + project + index}
                    value={i.image}
                    onChange={(image) => patch({ image })}
                  />
                </div>
              </div>
            )}
          </div>
          <div className="card panel preview">
            <h2>
              <Smartphone /> PDA 预览
            </h2>
            <Preview items={items} select={select} />
          </div>
        </div>
      </div>
      <Modal
        title="版本历史"
        open={history}
        width={660}
        onCancel={() => show(false)}
        footer={null}
      >
        {!versions.length && <p>尚未发布</p>}
        {versions.map((v) => (
          <div className="actions history" key={v.version}>
            <b>V{v.version}</b>{" "}
            {v.restored_from ? "回滚自 V" + v.restored_from : ""} {v.actor} ·{" "}
            {date(v.at)}
            <span className="flex" />
            <Button
              onClick={() =>
                call("/version/" + proc + "/" + v.version)
                  .then(view)
                  .catch((e) => notify(e.message))
              }
            >
              查看
            </Button>
          </div>
        ))}
        {snapshot && (
          <>
            <div className="actions title">
              <h3>
                V{snapshot.version} · {label(d, "project", project) || "基础"}
              </h3>
              <Button
                disabled={working}
                onClick={() => publish(snapshot.version)}
              >
                回滚并发布
              </Button>
            </div>
            {project && !Object.hasOwn(snapshot.content.variants, project) ? (
              <p>此版本不含当前项目</p>
            ) : (
              <Preview
                items={
                  snapshot.content.variants[project] || snapshot.content.base
                }
                select={() => {}}
              />
            )}
          </>
        )}
      </Modal>
    </>
  );
}
