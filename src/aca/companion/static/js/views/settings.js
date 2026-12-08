import { api } from "../api.js";
import { confirmDialog } from "../dialog.js";
import { esc, loading, resultNotice, toast } from "../ui.js";

export async function render(main) {
  main.innerHTML = `<div class="page-head"><div><h1>Settings</h1></div></div>${loading()}`;
  const [res, prof] = await Promise.all([api("/settings"), api("/profile")]);
  if (!res.success || !prof.success) { main.insertAdjacentHTML("beforeend", resultNotice(res.success ? prof : res)); return; }
  let s = res.data.settings, rev = res.data.revision, p = prof.data.profile, prev = prof.data.revision;
  const st = res.data.storage, eff = res.data.effective;
  let theme = "dark";
  try { theme = localStorage.getItem("aca-theme") || "dark"; } catch { /* ignore */ }
  main.innerHTML = `<div class="page-head"><div><h1>Settings</h1><p class="muted">Most people never need to change these.</p></div></div>
  ${(res.warnings || []).map((w) => `<div class="notice warn">${esc(w)}</div>`).join("")}
  <form class="grid" id="settings" novalidate>
    <section class="panel"><h2>How changes happen</h2>
      <div class="fields">
        <label>Default mode<select name="mode"><option value="guided">Guided: explain and ask every time</option><option value="copilot">Copilot: show the plan, then ask</option><option value="autopilot">Autopilot: run plans without asking</option></select></label>
        <label>Highest mode allowed<select name="max_mode"><option value="guided">Guided</option><option value="copilot">Copilot</option><option value="autopilot">Autopilot</option></select>
          <span class="explain">A ceiling the assistant can't go above, whatever an AI client asks.</span></label>
      </div>
      <label class="check" style="margin-top:12px"><input type="checkbox" name="preview_before_build"> Always show the plan before building</label>
      <label class="check"><input type="checkbox" checked disabled> Ask before anything is deleted or replaced <span class="muted small">(always on)</span></label>
      <label class="check adv"><input type="checkbox" name="allow_subs"> In autopilot, accept sound substitutions without asking</label>
    </section>
    <section class="panel"><h2>Connection to Live</h2>
      <dl class="kv"><dt>Integration</dt><dd>Remote Script (control surface) <span class="muted small">— the only method available today</span></dd>
        <dt>In use now</dt><dd>${esc(eff.live_host)}:${esc(eff.live_port)}</dd></dl>
      <div class="fields adv" style="margin-top:12px">
        <label>Host<input name="host" value="${esc(s.connection.host)}"></label>
        <label>Port<input name="port" type="number" min="1024" max="65535" value="${esc(s.connection.port)}"></label>
        <label>Timeout (s)<input name="timeout_s" type="number" min="1" max="120" value="${esc(s.connection.timeout_s)}"></label>
      </div>
      <p class="explain adv">Host and port apply the next time the companion starts. The MCP server reads ACA_LIVE_HOST and ACA_LIVE_PORT.</p>
    </section>
    <section class="panel"><h2>Look</h2>
      <div class="segmented" role="group" aria-label="Theme">${["dark", "light"].map((t) => `<button type="button" data-theme="${t}" aria-pressed="${theme === t}">${t === "dark" ? "Dark" : "Light"}</button>`).join("")}</div>
      <div class="fields" style="margin-top:12px"><label>Interface detail<select name="interface_level"><option value="">Follow my experience level</option><option value="beginner">Guided</option><option value="advanced">Full control</option></select></label></div>
    </section>
    <section class="panel adv"><h2>AI provider (optional)</h2>
      <p class="muted small">The assistant's music engines don't need an AI model. This only records which provider your AI client uses. Keys are never stored: give the name of the environment variable that holds one.</p>
      <div class="fields"><label>Provider<select name="provider"><option value="none">None</option><option value="anthropic">Anthropic</option><option value="openai">OpenAI</option><option value="other">Other</option></select></label>
        <label>Model<input name="model" value="${esc(s.ai.model)}"></label>
        <label>Key variable<input name="api_key_env" value="${esc(s.ai.api_key_env)}" placeholder="ANTHROPIC_API_KEY" pattern="[A-Z0-9_]*"></label></div>
    </section>
    <section class="panel adv"><h2>Storage and logging</h2>
      <dl class="kv">${Object.entries(st).map(([k, v]) => `<dt>${esc(k)}</dt><dd class="small">${esc(v)}</dd>`).join("")}</dl>
      <p class="explain">Set ACA_DATA_DIR to move everything. The operation journal keeps 30 days.</p>
      <div class="fields"><label>Log level<select name="log_level"><option>WARNING</option><option>INFO</option><option>DEBUG</option></select></label></div>
      <label class="check"><input type="checkbox" name="log_to_file"> Write logs to a file</label>
    </section>
    <div class="actions"><button class="primary" type="submit">Save settings</button><a href="#/setup">Run setup again</a></div>
    <div id="msg" aria-live="polite"></div>
  </form>`;
  const f = main.querySelector("#settings");
  f.mode.value = p.mode || "copilot"; f.max_mode.value = p.max_mode || "copilot";
  f.preview_before_build.checked = s.confirmations.preview_before_build;
  f.allow_subs.checked = Boolean(p.allow_substitutions_in_autopilot);
  f.interface_level.value = s.interface_level || "";
  f.provider.value = s.ai.provider; f.log_level.value = s.logging.level; f.log_to_file.checked = s.logging.to_file;
  main.querySelectorAll("[data-theme]").forEach((b) => b.addEventListener("click", () => {
    try { localStorage.setItem("aca-theme", b.dataset.theme); } catch { /* ignore */ }
    document.documentElement.dataset.theme = b.dataset.theme;
    main.querySelectorAll("[data-theme]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  }));
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const msg = main.querySelector("#msg");
    const next = { ...s, connection: { host: f.host.value, port: Number(f.port.value), timeout_s: Number(f.timeout_s.value) },
      confirmations: { preview_before_build: f.preview_before_build.checked, confirm_destructive: true },
      logging: { level: f.log_level.value, to_file: f.log_to_file.checked },
      ai: { provider: f.provider.value, model: f.model.value, api_key_env: f.api_key_env.value },
      interface_level: f.interface_level.value || null };
    const r1 = await api("/settings", { method: "PUT", body: { settings: next, revision: rev } });
    if (!r1.success) { msg.innerHTML = resultNotice(r1); return; }
    s = r1.data.settings; rev = r1.data.revision;
    const profile = { ...p, mode: f.mode.value, max_mode: f.max_mode.value, allow_substitutions_in_autopilot: f.allow_subs.checked };
    let confirmCeiling = false;
    if (profile.max_mode === "autopilot" && p.max_mode !== "autopilot") {
      confirmCeiling = await confirmDialog("Allow autopilot?", "Plans could then run in Live without asking you first. Deleting or replacing content still asks.", "Allow autopilot");
      if (!confirmCeiling) { profile.max_mode = p.max_mode || "copilot"; f.max_mode.value = profile.max_mode; }
    }
    const r2 = await api("/profile", { method: "PUT", body: { profile, revision: prev, confirm_ceiling: confirmCeiling } });
    if (!r2.success) { msg.innerHTML = resultNotice(r2); return; }
    p = r2.data.profile; prev = r2.data.revision;
    msg.innerHTML = ""; toast("Settings saved.");
  });
}
