import { useConfirm } from "./work";
import { useState, useRef, useEffect } from "react";
import { Check, Camera, AlertCircle } from "lucide-react";
export type Row = Record<string, any>;
export type Api = (path: string, body?: unknown) => Promise<any>;
export const stamp = (date: string, zone = "Asia/Shanghai") =>
  new Date(date)
    .toLocaleString("sv-SE", { timeZone: zone, hour12: false })
    .slice(0, 16);
export const standard = (i: Row) =>
  i.low && i.high && i.incLow && i.incHigh
    ? i.low + "–" + i.high + " " + i.unit
    : [
        i.low && (i.incLow ? "≥" : ">") + i.low,
        i.high && (i.incHigh ? "≤" : "<") + i.high,
      ]
        .filter(Boolean)
        .join(" 且 ") + (i.unit || "");
function exact(s: string) {
  const [a, b = ""] = s.split(".");
  return BigInt(a + b.padEnd(8, "0"));
}
function exceed(delta: bigint, side: string, unit: string) {
  if (delta === 0n) return "异常 · " + side + "不含边界值";
  const text = delta.toString().padStart(9, "0");
  const fraction = text.slice(-8).replace(/0+$/, "");
  return (
    "异常 · " +
    side +
    " " +
    text.slice(0, -8) +
    (fraction ? "." + fraction : "") +
    " " +
    unit
  );
}
export function verdict(i: Row, a: Row = {}) {
  if (["说明", "参考图"].includes(i.type)) return "";
  if (a.status) return i.reason && !a.reason?.trim() ? "请填写原因" : "";
  const v = a.value;
  if (!v?.length || (typeof v === "string" && !v.trim()))
    return i.required ? "请填写此项" : "";
  if (i.type === "数值") {
    if (
      !/^-?[0-9]{1,14}(\.[0-9]+)?$/.test(v) ||
      (v.split(".")[1]?.length || 0) > i.scale
    )
      return "请输入有效数字，最多 " + i.scale + " 位小数";
    const num = exact(v);
    if (i.low && (num < exact(i.low) || (!i.incLow && num === exact(i.low))))
      return exceed(exact(i.low) - num, "低于下限", i.unit);
    if (
      i.high &&
      (num > exact(i.high) || (!i.incHigh && num === exact(i.high)))
    )
      return exceed(num - exact(i.high), "高于上限", i.unit);
  }
  return [v].flat().some((x) => i.abnormal.includes(x)) ? "异常 · 需关注" : "";
}
function Photo({
  v,
  change,
  max,
  maxKb = 2048,
  reading,
}: {
  v: string[];
  change: (v: string[]) => void;
  max: number;
  maxKb?: number;
  reading: (v: boolean) => void;
}) {
  const reader = useRef<FileReader | null>(null);
  useEffect(() => () => reader.current?.abort(), []);
  const ask = useConfirm();
  const [error, set] = useState("");
  return (
    <div className="s3row">
      {v.map((raw, k) => (
        <button
          key={k}
          onClick={async () => {
            if (await ask("移除这张照片？"))
              change(v.filter((_, j) => j !== k));
          }}
        >
          <img
            width="74"
            src={
              "data:image/" +
              (raw.startsWith("iV") ? "png" : "jpeg") +
              ";base64," +
              raw
            }
          />
          移除
        </button>
      ))}
      {v.length < max && (
        <label className="s3chip">
          <Camera />
          添加照片
          <input
            type="file"
            hidden
            accept="image/png,image/jpeg"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              if (
                f.size > maxKb * 1024 ||
                !["image/png", "image/jpeg"].includes(f.type)
              )
                return set(`请选择 ${maxKb} KB 以内的 PNG 或 JPEG`);
              const r = new FileReader();
              reader.current = r;
              reading(true);
              r.onloadend = () => reading(false);
              r.onerror = r.onabort = () => set("照片读取未完成，请重试");
              r.onload = () => {
                change([...v, String(r.result).split(",")[1]]);
                set("");
              };
              try {
                r.readAsDataURL(f);
              } catch {
                reading(false);
                set("照片读取失败，请重试");
              }
            }}
          />
        </label>
      )}
      {error}
    </div>
  );
}
export function Entry({
  s,
  values,
  update,
  save,
  label,
  busy = false,
  locked = false,
}: {
  s: Row;
  values: Row;
  update: (v: Row) => void;
  save: () => void;
  label: string;
  busy?: boolean;
  locked?: boolean;
}) {
  const [loadingPhoto, reading] = useState(false);
  const alternate = useRef(new Map<string, Row>());
  const [tried, attempt] = useState(false);
  const items: Row[] = s.items,
    groups = [...new Set(items.map((i) => i.group))];
  const input = items.filter((i) => !["说明", "参考图"].includes(i.type));
  const invalid = input.filter((i) => {
    const msg = verdict(i, values[i.code]);
    return msg && !msg.startsWith("异常");
  });
  const faults = input.filter((i) =>
    verdict(i, values[i.code]).startsWith("异常"),
  ).length;
  const filled = input.filter(
    (i) =>
      !invalid.includes(i) &&
      (values[i.code]?.status || values[i.code]?.value?.length),
  ).length;
  const jump = (id: string) =>
    document.getElementById(id)?.scrollIntoView({ block: "center" });
  return (
    <>
      <div className="s3row">
        填写进度 <progress value={filled} max={input.length || 1} />
        {filled}/{input.length}
      </div>
      {groups.length > 1 && (
        <div className="s3row">
          {groups.map((g, k) => (
            <button className="link" key={g} onClick={() => jump("group" + k)}>
              {g}
            </button>
          ))}
        </div>
      )}
      <fieldset
        disabled={busy || locked || loadingPhoto}
        style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
      >
        {groups.map((g, k) => (
          <div key={g}>
            <h2 id={"group" + k}>{g}</h2>
            {items
              .filter((i) => i.group === g)
              .map((i) => {
                const a = values[i.code] || {},
                  v = a.value,
                  choose = (x: Row) => update({ ...values, [i.code]: x }),
                  set = (value: any) => choose({ value });
                const msg = verdict(i, a),
                  error = msg && (tried || v?.length || msg.startsWith("异常"));
                const attrs = {
                  "aria-label": i.label,
                  value: v || "",
                  onChange: (e: any) => set(e.target.value),
                  maxLength: i.length,
                };
                return (
                  <div
                    className={"s3field " + (error ? "invalid" : "")}
                    key={i.code}
                    id={"field-" + i.code}
                  >
                    <div className="s3row">
                      <b>
                        <small>
                          {String(items.indexOf(i) + 1).padStart(2, "0")}
                        </small>{" "}
                        {i.label}
                        {!i.required && input.includes(i) ? "（选填）" : ""}
                      </b>
                      {(i.low || i.high) && <span>标准 {standard(i)}</span>}
                    </div>
                    {i.instructions && <p>{i.instructions}</p>}
                    {i.image && (
                      <img
                        width="180"
                        src={"/api/v1/catalog/image/" + i.image}
                      />
                    )}
                    {(i.na || i.unavailable) && (
                      <select
                        aria-label={i.label + "状态"}
                        value={a.status || ""}
                        onChange={(e) => {
                          const status = e.target.value;
                          alternate.current.set(
                            i.code + ":" + (a.status || ""),
                            a,
                          );
                          choose(
                            alternate.current.get(i.code + ":" + status) ?? {
                              status,
                            },
                          );
                        }}
                      >
                        <option value="">实测</option>
                        {i.na && <option>不适用</option>}
                        {i.unavailable && <option>无法检测</option>}
                      </select>
                    )}
                    {a.status ? (
                      <input
                        aria-label="原因"
                        value={a.reason || ""}
                        placeholder={i.reason ? "请填写原因" : "原因（选填）"}
                        onChange={(e) =>
                          choose({ ...a, reason: e.target.value })
                        }
                      />
                    ) : i.type === "数值" ? (
                      <div className="s3number">
                        <input {...attrs} inputMode="decimal" />
                        <span>{i.unit}</span>
                      </div>
                    ) : i.type === "单选" || i.type === "多选" ? (
                      <div className="s3choices">
                        {i.options.map((x: string) => {
                          const multi = i.type === "多选",
                            on = multi ? v?.includes(x) : v === x;
                          return (
                            <button
                              key={x}
                              aria-pressed={!!on}
                              onClick={() =>
                                set(
                                  multi
                                    ? on
                                      ? v.filter((o: string) => o !== x)
                                      : [...(v || []), x]
                                    : on
                                      ? ""
                                      : x,
                                )
                              }
                            >
                              {on && <Check size={19} />}
                              {x}
                            </button>
                          );
                        })}
                      </div>
                    ) : i.type === "下拉" ? (
                      <select {...attrs}>
                        <option value="">请选择</option>
                        {i.options.map((x: string) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                    ) : i.type === "长文本" ? (
                      <textarea {...attrs} placeholder="请输入说明" />
                    ) : i.type === "图片" ? (
                      <Photo
                        reading={reading}
                        maxKb={i.maxKb}
                        max={i.count}
                        v={v || []}
                        change={set}
                      />
                    ) : input.includes(i) ? (
                      <input
                        type={i.type === "日期时间" ? "datetime-local" : "text"}
                        {...attrs}
                      />
                    ) : null}
                    {error && (
                      <strong>
                        <AlertCircle size={16} /> {msg}
                      </strong>
                    )}
                  </div>
                );
              })}
          </div>
        ))}
      </fieldset>
      <div className="s3bottom">
        {faults > 0 && <strong>{faults} 项异常</strong>}
        <button
          disabled={busy || loadingPhoto}
          className="s3primary"
          onClick={() => {
            attempt(true);
            if (invalid.length) return jump("field-" + invalid[0].code);
            save();
          }}
        >
          {loadingPhoto ? "正在读取照片…" : busy ? "正在核对…" : label}
        </button>
      </div>
    </>
  );
}
