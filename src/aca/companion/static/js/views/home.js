import { api } from "../api.js";
import { formatTempo } from "../logic.js";
import { confirmDialog } from "../dialog.js";
import { esc, empty, loading, resultNotice, toast } from "../ui.js";

function meter(available, total) {
  const bars = 8, on = total ? Math.round((available / total) * bars) : 0;
  return `<span class="meter" aria-hidden="true">${Array.from({ length: bars }, (_, i) => `<i class="${i < on ? "on" : ""}" style="height:${6 + i * 1.5}px"></i>`).join("")}</span>`;
}

export async function render(main, state) {
  main.innerHTML = `<div class="page-head"><div><h1>Home</h1><p class="muted">Your connection to Live and what you did recently.</p></div></div>${loading("Loading")}`;
  const [status, history] = [state.status, await api("/history?limit=12")];
  const s = status || {};
  const conn = s.connected
    ? `<dl class="kv"><dt>Live</dt><dd>${esc(s.daw?.version)} on ${esc(s.daw?.platform)}</dd>
        <dt>Bridge</dt><dd>${esc(s.daw?.bridge || "–")}</dd>
        <dt>Project</dt><dd>${esc(s.project?.name || "Unsaved set")}</dd>
        <dt>Contents</dt><dd>${s.project?.tracks ?? 0} tracks · ${s.project?.clips ?? 0} clips · ${s.project?.scenes ?? 0} scenes</dd>
        <dt>Tempo</dt><dd>${formatTempo(s.project?.tempo)} BPM, ${esc((s.project?.time_signature || []).join("/"))}</dd>
        <dt>Mode</dt><dd>${esc(s.mode)} <span class="explain beg">Plans wait for your approval before anything changes in Live.</span></dd></dl>`
    : `<div class="notice err" role="alert"><h3>Live is not connected</h3><p>${esc(s.reason || "No answer from Live.")}</p>
        <ul>${(s.alternatives || []).map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>
        <div class="actions"><a class="btn" href="#/setup">Run setup</a><button data-recheck>Check again</button></div>`;
  const caps = s.capabilities
    ? `<ul class="rows">${Object.entries(s.capabilities).filter(([a]) => a !== "not_available").map(([area, c]) =>
        `<li>${meter(c.available, c.available + c.unavailable)}<span class="grow">${esc(area.replace(/_/g, " "))}</span>
         <span class="muted small">${c.available}/${c.available + c.unavailable}</span></li>`).join("")}</ul>
       ${s.unverified?.length ? `<p class="small muted adv">Not yet verified on this Live version: ${esc(s.unverified.join(", "))}</p>` : ""}`
    : `<p class="muted">Connect to Live to see what this setup supports.</p>`;
  const ops = history.success ? history.data.operations : [];
  const rows = ops.length
    ? `<ul class="rows">${ops.map((o) => `<li><span class="led ${o.status === "completed" ? "ok" : o.status === "running" ? "busy" : "warn"}" aria-hidden="true"></span>
        <span class="grow">${esc(o.title || o.plan_id)}<br><span class="small muted">${esc((o.started || "").replace("T", " ").slice(0, 16))} · ${esc(o.status)}${o.undone ? " · undone" : ""}
        <span class="adv"> · ${o.operations} steps, ${o.verified ?? 0} verified</span></span></span></li>`).join("")}</ul>
        <div class="actions"><button data-undo>Undo last build</button></div>`
    : empty("No operations yet", "Builds you run from here or from your AI client appear in this list.");
  main.innerHTML = `<div class="page-head"><div><h1>Home</h1><p class="muted">Your connection to Live and what you did recently.</p></div></div>
    <div class="grid two">
      <section class="panel" aria-labelledby="h-conn"><h2 id="h-conn">Connection</h2>${conn}</section>
      <section class="panel" aria-labelledby="h-quick"><h2 id="h-quick">Start something</h2>
        <ul class="rows">
          <li><span class="grow"><a href="#/create">Describe an idea</a><br><span class="small muted">Genre, mood and tempo in, a plan out.</span></span></li>
          <li><span class="grow"><a href="#/templates">Start from a template</a><br><span class="small muted">16 setups for genres and workflows.</span></span></li>
          <li><span class="grow"><a href="#/setup">Run setup again</a><br><span class="small muted">Check the installation and connection.</span></span></li>
        </ul></section>
      <section class="panel" aria-labelledby="h-caps"><h2 id="h-caps">What this setup can do</h2>${caps}</section>
      <section class="panel" aria-labelledby="h-ops"><h2 id="h-ops">Recent operations</h2><div id="ops">${rows}</div></section>
    </div>`;
  main.querySelector("[data-recheck]")?.addEventListener("click", async () => { const { refreshStatus } = await import("../app.js"); await refreshStatus(); render(main, state); });
  main.querySelector("[data-undo]")?.addEventListener("click", async () => {
    if (!(await confirmDialog("Undo the last build?", "Everything that build created or changed is removed or restored. Only builds from this companion session can be undone here.", "Undo"))) return;
    const res = await api("/undo", { method: "POST", body: { confirm: true } });
    toast(res.message, res.success ? "ok" : "err");
    main.querySelector("#ops").insertAdjacentHTML("afterbegin", resultNotice(res));
  });
}
