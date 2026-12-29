import { App } from "antd";
import { createContext, useContext, useLayoutEffect, useState } from "react";

// Ephemeral only. Never put inspection data into shared browser storage.
export const Owner = createContext("");
const copies = new Map<string, unknown>();
export function useWork<T>(
  name: string,
  initial: T,
  dirty: (value: T) => boolean,
) {
  const key = useContext(Owner) + ":" + name;
  const [value, set] = useState<T>(() => (copies.get(key) as T) ?? initial);
  const changed = dirty(value);
  useLayoutEffect(() => {
    if (changed) copies.set(key, value);
    else copies.delete(key);
  }, [key, changed, value]);
  return [value, set] as const;
}
export function protectWork(e: BeforeUnloadEvent) {
  if (copies.size) {
    e.preventDefault();
    e.returnValue = true;
  }
}

export function useConfirm() {
  const { modal } = App.useApp();
  return (title: string, okText = "确认") =>
    modal.confirm({
      title,
      okText,
      cancelText: "取消",
      autoFocusButton: "cancel",
      maskClosable: false,
    });
}
