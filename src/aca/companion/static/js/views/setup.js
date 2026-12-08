import { api } from "../api.js";
import { onboardingProgress } from "../logic.js";
import { confirmDialog } from "../dialog.js";
import { esc, led, loading, resultNotice, toast } from "../ui.js";

export async function render(main) {
  main.innerHTML = `<div class="page-head"><div><h1>Set up</h1><p class="muted">Checks your computer, connects to Live and runs a safe test. Nothing is installed or changed without asking.</p></div></div>${loading("Checking")}`;
  const res = await api("/onboarding");
  if (!res.success) { main.insertAdjacentHTML("beforeend", resultNotice(res)); return; }
  const checks = res.data.checks;
  const prog = onboardingProgress(checks);
  const extra = (c) => {
    if (c.id === "integrations") return `<ul class="small muted">${c.methods.map((m) => `<li>${esc(m.name)}: ${esc(m.status)} — ${esc(m.requires)}</li>`).join("")}</ul>`;
    if (c.id === "install" && c.plan?.length) return `<ul class="small muted">${c.plan.map((p) => `<li>${esc(p.path)}: ${esc(p.will)}${p.backup ? ` (backup to ${esc(p.backup)})` : ""}</li>`).join("")}</ul>`;
    if (c.id === "ableton" && c.status !== "ok") return `<p class="explain">Live can live anywhere; what matters is the connection step.</p>`;
    return "";
  };
  const action = (c) => {
    if (c.id === "install" && c.action) return `<button class="primary" data-install>Install</button>`;
    if (c.id === "connection" && c.status !== "ok") return `<button data-recheck>Check again</button>`;
    if (c.id === "profile" && c.status !== "ok") return `<a class="btn" href="#/studio">Set up profile</a>`;
    if (c.id === "test" && c.status !== "blocked") return `<div class="actions"><button data-test-read>Read test</button><button data-test-write class="adv">Write test</button></div>`;
    return "";
  };
  main.innerHTML = `<div class="page-head"><div><h1>Set up</h1><p class="muted">Checks your computer, connects to Live and runs a safe test. Nothing is installed or changed without asking.</p></div>
      <span style="flex:1"></span><span class="muted">${prog.done} of ${prog.total} done</span></div>
    <section class="panel"><ol class="steps">${checks.map((c) => `<li class="${esc(c.status)}" data-check="${esc(c.id)}">
        <div><h3>${led(c.status)} ${esc(c.title)}</h3><p class="muted">${esc(c.detail)}</p>${extra(c)}<div class="out" aria-live="polite"></div></div>
        <span></span><div>${action(c)}</div></li>`).join("")}</ol>
      <div class="actions" style="margin-top:16px"><button class="primary" data-finish>${prog.ready ? "Finish setup" : "Finish later"}</button>
        <span class="muted small">You can come back here from Settings.</span></div></section>`;
  const out = (id) => main.querySelector(`[data-check="${id}"] .out`);
  main.querySelector("[data-recheck]")?.addEventListener("click", () => render(main));
  main.querySelector("[data-install]")?.addEventListener("click", async () => {
    const plan = checks.find((c) => c.id === "install").plan.filter((p) => p.will !== "nothing (already up to date)");
    const ok = await confirmDialog("Install the Remote Script?", `This writes ${plan.map((p) => p.path).join(", ")}. A different existing file is backed up first.`, "Install");
    if (!ok) return;
    const r = await api("/onboarding/install", { method: "POST", body: { confirm: true } });
    out("install").innerHTML = resultNotice({ success: r.data?.status === "ok", message: `${r.data?.detail} ${r.data?.next || ""}`, errors: [{ message: r.data?.detail }] });
  });
  main.querySelector("[data-test-read]")?.addEventListener("click", async () => {
    const r = await api("/onboarding/test", { method: "POST", body: {} });
    out("test").innerHTML = r.success ? `<ul class="small">${r.data.steps.map((s) => `<li>${led(s.status)} ${esc(s.step)}: ${esc(s.detail)}</li>`).join("")}</ul>` : resultNotice(r);
  });
  main.querySelector("[data-test-write]")?.addEventListener("click", async () => {
    const ok = await confirmDialog("Run the write test?", "It creates a track called 'ACA Connection Test' in the open set, removes it again and checks the set is as before.", "Run test");
    if (!ok) return;
    out("test").innerHTML = loading("Testing");
    const r = await api("/onboarding/test", { method: "POST", body: { write: true, confirm: true } });
    out("test").innerHTML = r.success ? `<ul class="small">${r.data.steps.map((s) => `<li>${led(s.status)} ${esc(s.step)}: ${esc(s.detail)}</li>`).join("")}</ul>` : resultNotice(r);
  });
  main.querySelector("[data-finish]").addEventListener("click", async () => {
    const cur = await api("/settings");
    if (!cur.success) { toast(cur.message, "err"); return; }
    const r = await api("/settings", { method: "PUT", body: { settings: { ...cur.data.settings, onboarding_done: prog.ready }, revision: cur.data.revision } });
    toast(r.success ? (prog.ready ? "Setup finished." : "Saved; finish setup any time from Settings.") : r.message, r.success ? "ok" : "err");
    location.hash = "#/home";
  });
}
