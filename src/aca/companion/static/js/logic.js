// Pure helpers shared by the views (no DOM, no network): tested with `node --test`.

export const LEVELS = ["beginner", "intermediate", "advanced"];

/** The interface detail to show: an explicit choice wins, then the producer's level. */
export function viewLevel(settingsLevel, profileLevel) {
  const lvl = settingsLevel || profileLevel || "beginner";
  return lvl === "beginner" ? "beginner" : "advanced";
}

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export function formatTempo(bpm) {
  if (bpm === null || bpm === undefined || Number.isNaN(Number(bpm))) return "–";
  const n = Number(bpm);
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

export function formatTempoRange(tempo) {
  if (Array.isArray(tempo)) return tempo.length === 2 ? `${formatTempo(tempo[0])}–${formatTempo(tempo[1])}` : "–";
  return formatTempo(tempo);
}

/** Template rows filtered by free text and facets (category, level, genre). */
export function filterTemplates(rows, { q = "", category = "", level = "", genre = "" } = {}) {
  const needle = q.trim().toLowerCase();
  return rows.filter((r) => {
    if (category && r.category !== category) return false;
    if (level && !(r.levels || []).includes(level)) return false;
    if (genre && r.genre !== genre && r.subgenre !== genre) return false;
    if (!needle) return true;
    const hay = [r.name, r.description, r.genre, r.subgenre, ...(r.mood || [])].join(" ").toLowerCase();
    return needle.split(/\s+/).every((w) => hay.includes(w));
  });
}

export function genresOf(rows) {
  return [...new Set(rows.map((r) => r.genre).filter(Boolean))].sort();
}

/** Status of the connection as an LED class and a short text. */
export function connectionState(status) {
  if (!status) return { led: "busy", text: "Checking…" };
  if (!status.connected) return { led: "err", text: "Not connected" };
  if (status.project_error) return { led: "warn", text: `Live ${status.daw?.version ?? ""}`.trim() };
  return { led: "ok", text: `Live ${status.daw?.version ?? ""}`.trim() };
}

/** Result envelope -> one human message (errors explain what to do next). */
export function describeResult(res) {
  if (!res) return { kind: "err", text: "No answer from the companion." };
  if (res.success) return { kind: "ok", text: res.message };
  if (res.state === "awaiting_approval") return { kind: "info", text: res.message };
  const e = (res.errors || [])[0] || {};
  const next = (e.alternatives || []).filter(Boolean);
  return { kind: "err", text: e.message || res.message || "Something went wrong.", next };
}

/** Parse a comma or newline separated list (studio fields), dropping blanks and duplicates. */
export function parseList(text) {
  const out = [];
  for (const raw of String(text || "").split(/[\n,]/)) {
    const v = raw.trim();
    if (v && !out.includes(v)) out.push(v);
  }
  return out;
}

/** The parts of a profile the form edits, keeping everything else (fields this screen doesn't know). */
export function mergeProfile(current, form) {
  return { ...current, ...form };
}

export function onboardingProgress(checks) {
  const done = checks.filter((c) => c.status === "ok" || c.status === "info").length;
  return { done, total: checks.length, ready: checks.every((c) => !["error", "blocked"].includes(c.status)) };
}

export function shortcutRoute(key) {
  return { "1": "home", "2": "create", "3": "templates", "4": "studio", "5": "settings" }[key] || null;
}
