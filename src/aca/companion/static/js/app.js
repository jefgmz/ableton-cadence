import { api, initToken } from "./api.js";
import { connectionState, formatTempo, shortcutRoute, viewLevel } from "./logic.js";
import { confirmDialog } from "./dialog.js";
import { resultNotice, toast } from "./ui.js";
import * as home from "./views/home.js";
import * as create from "./views/create.js";
import * as templates from "./views/templates.js";
import * as studio from "./views/studio.js";
import * as settings from "./views/settings.js";
import * as setup from "./views/setup.js";

const VIEWS = { home, create, templates, studio, settings, setup };
export const state = { status: null, level: "beginner", route: "home" };
const main = document.getElementById("main");

function setLevel(level, persist = true) {
  state.level = level;
  document.body.dataset.level = level;
  document.querySelectorAll("[data-view-level]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.viewLevel === level)));
  if (persist) { try { localStorage.setItem("aca-view-level", level); } catch { /* ignore */ } }
}

function applyTheme() {
  let theme = "dark";
  try { theme = localStorage.getItem("aca-theme") || "dark"; } catch { /* ignore */ }
  document.documentElement.dataset.theme = theme;
}

export async function refreshStatus() {
  const res = await api("/status");
  state.status = res.success ? res.data : { connected: false, reason: res.message };
  const c = connectionState(state.status);
  document.getElementById("conn-led").className = `led ${c.led}`;
  document.getElementById("conn-text").textContent = c.text;
  const p = state.status.project;
  document.getElementById("project-name").textContent = p ? (p.name || "Unsaved set") : "–";
  document.getElementById("project-tempo").textContent = p ? formatTempo(p.tempo) : "–";
  document.getElementById("mode").textContent = state.status.mode || "–";
  return state.status;
}

async function render() {
  const route = (location.hash.replace(/^#\/?/, "").split("?")[0] || "home");
  state.route = VIEWS[route] ? route : "home";
  document.querySelectorAll(".rail a").forEach((a) => {
    if (a.dataset.route === state.route) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  main.innerHTML = "";
  try {
    await VIEWS[state.route].render(main, state);
  } catch (e) {
    main.innerHTML = resultNotice({ success: false, message: `This screen failed to load: ${e.message}`, errors: [] });
  }
  main.focus({ preventScroll: true });
}

// Approve / discard any plan shown on any screen.
document.addEventListener("click", async (ev) => {
  const approve = ev.target.closest("[data-approve]");
  if (approve) {
    const id = approve.dataset.approve;
    const destructive = approve.dataset.confirm === "1";
    if (destructive && !(await confirmDialog("This replaces or deletes content", "Build anyway? You can undo it from Home.", "Build"))) return;
    approve.disabled = true;
    approve.textContent = "Building…";
    const res = await api(`/plans/${id}/execute`, { method: "POST", body: { confirm: destructive } });
    const box = approve.closest("[data-plan]");
    box.outerHTML = resultNotice(res);
    toast(res.message, res.success ? "ok" : "err");
    refreshStatus();
  }
  if (ev.target.closest("[data-discard]")) {
    ev.target.closest("[data-plan]").outerHTML = `<p class="muted">Discarded. Nothing was changed.</p>`;
  }
  const lvl = ev.target.closest("[data-view-level]");
  if (lvl) setLevel(lvl.dataset.viewLevel);
});

document.addEventListener("keydown", (ev) => {
  if (ev.target.closest("input, textarea, select, [contenteditable]") || ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const r = shortcutRoute(ev.key);
  if (r) { location.hash = `#/${r}`; ev.preventDefault(); }
  if (ev.key === "v" || ev.key === "V") setLevel(state.level === "beginner" ? "advanced" : "beginner");
  if (ev.key === "/") { const s = document.querySelector("[data-search]"); if (s) { s.focus(); ev.preventDefault(); } }
});

window.addEventListener("hashchange", render);

async function start() {
  applyTheme();
  if (!initToken()) {
    main.innerHTML = resultNotice({ success: false, errors: [{ message: "Open the companion from the link it printed when it started (it includes a one-time key).", alternatives: ["Run aca-companion in a terminal"] }] });
    return;
  }
  const status = await refreshStatus();
  let saved = null;
  try { saved = localStorage.getItem("aca-view-level"); } catch { /* ignore */ }
  setLevel(saved || viewLevel(status.level, status.profile_level), false);
  if (status && status.onboarding_done === false && !sessionStorage.getItem("aca-setup-seen")) {
    sessionStorage.setItem("aca-setup-seen", "1");
    location.hash = "#/setup";
  }
  await render();
  setInterval(refreshStatus, 6000);
}
start();
