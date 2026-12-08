// Companion API client. The per-launch token arrives in the URL fragment and is kept for this tab only.
let token = null;

export function initToken() {
  const m = location.hash.match(/token=([\w-]+)/);
  if (m) {
    token = m[1];
    try { sessionStorage.setItem("aca-token", token); } catch { /* private mode */ }
    history.replaceState(null, "", location.pathname + "#/home");
  } else {
    try { token = sessionStorage.getItem("aca-token"); } catch { token = null; }
  }
  return Boolean(token);
}

export async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { "X-ACA-Token": token || "", ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    return { success: false, state: "failed", message: "The companion is not running. Start it again with aca-companion.", errors: [{ message: "The companion is not running. Start it again with aca-companion.", alternatives: [] }] };
  }
  if (res.status === 401) {
    return { success: false, state: "rejected", message: "This tab is not authorized. Open the link the companion printed when it started.", errors: [{ message: "This tab is not authorized. Open the link the companion printed when it started.", alternatives: [] }] };
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("json") ? res.json() : { success: res.ok, message: await res.text() };
}

export async function download(path, filename) {
  const res = await fetch(`/api${path}`, { headers: { "X-ACA-Token": token || "" } });
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}
