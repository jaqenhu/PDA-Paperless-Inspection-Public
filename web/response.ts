// Servers and proxies can return plain text or HTML on failure.
export async function readJson(response: Response) {
  if (response.status === 401) window.dispatchEvent(new Event("locked"));
  const fail = (message: string): never => {
    throw Object.assign(new Error(message), { status: response.status });
  };
  const fallback = response.ok
    ? "服务返回的数据格式异常，请刷新后重试"
    : response.status === 401
      ? "请重新登录"
      : `请求失败（HTTP ${response.status}），请稍后重试`;
  let data;
  try {
    data = await response.json();
  } catch {
    return fail(fallback);
  }
  if (!response.ok) {
    return fail(typeof data?.detail === "string" && data.detail ? data.detail : fallback);
  }
  return data;
}
