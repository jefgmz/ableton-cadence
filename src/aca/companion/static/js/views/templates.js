import { api, download } from "../api.js";
import { filterTemplates, formatTempoRange, genresOf } from "../logic.js";
import { promptDialog } from "../dialog.js";
import { esc, empty, loading, planBlock, resultNotice, toast } from "../ui.js";

const filters = { q: "", category: "", level: "", genre: "" };

export async function render(main, state) {
  main.innerHTML = `<div class="page-head"><div><h1>Templates</h1><p class="muted">Setups for genres and workflows that adapt to your level and your devices.</p></div></div>${loading()}`;
  const res = await api("/templates");
  if (!res.success) { main.insertAdjacentHTML("beforeend", resultNotice(res)); return; }
  const all = res.data.templates;
  main.innerHTML = `<div class="page-head"><div><h1>Templates</h1><p class="muted">Setups for genres and workflows that adapt to your level and your devices.</p></div>
      <span class="spacer" style="flex:1"></span>
      <div class="actions"><label class="btn" style="display:inline-block;color:var(--text)">Import…<input type="file" accept="application/json,.json" data-import class="sr"></label></div></div>
    <div class="actions" role="search" style="margin-bottom:16px">
      <input data-search type="search" placeholder="Search (press /)" aria-label="Search templates" style="max-width:280px" value="${esc(filters.q)}">
      <div class="segmented" role="group" aria-label="Category">${[["", "All"], ["genre", "Genres"], ["workflow", "Workflows"]].map(([v, l]) =>
        `<button type="button" data-cat="${v}" aria-pressed="${filters.category === v}">${l}</button>`).join("")}</div>
      <select data-level aria-label="Level" style="width:auto"><option value="">Any level</option><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select>
      <select data-genre aria-label="Genre" style="width:auto"><option value="">Any genre</option>${genresOf(all).map((g) => `<option>${esc(g)}</option>`).join("")}</select>
    </div>
    ${res.data.errors?.length ? `<div class="notice warn adv"><h3>Some files could not be loaded</h3><ul>${res.data.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>` : ""}
    <div class="browser"><div class="panel tlist" role="listbox" aria-label="Templates" id="tlist"></div><section class="detail" id="detail" aria-live="polite"></section></div>`;
  main.querySelector("[data-level]").value = filters.level;
  main.querySelector("[data-genre]").value = filters.genre;
  const list = main.querySelector("#tlist");
  const detail = main.querySelector("#detail");
  let selected = null;

  function draw() {
    const rows = filterTemplates(all, filters);
    list.innerHTML = rows.length ? rows.map((r) => `<button class="row" role="option" data-id="${esc(r.id)}" aria-selected="${r.id === selected}">
        <strong>${esc(r.name)}</strong> <span class="tag">${esc(r.category)}</span> ${r.source !== "builtin" ? `<span class="tag">${esc(r.source)}</span>` : ""}
        <div class="meta">${esc(formatTempoRange(r.tempo))} BPM · ${r.tracks} tracks · ${esc(r.levels.join(", "))}</div></button>`).join("")
      : empty("No templates match", "Clear the search or the filters to see all of them.");
    if (!selected && rows[0]) select(rows[0].id);
    else if (!rows.length) detail.innerHTML = "";
  }

  async function select(id, options = {}) {
    selected = id;
    list.querySelectorAll("[data-id]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.id === id)));
    detail.innerHTML = `<div class="panel">${loading("Previewing")}</div>`;
    const lvl = options.level || (state.level === "beginner" ? (state.status?.profile_level || "beginner") : (state.status?.profile_level || "intermediate"));
    const pv = await api(`/templates/${id}/preview`, { method: "POST", body: { options: { level: lvl, ...options } } });
    if (!pv.success) { detail.innerHTML = resultNotice(pv); return; }
    const d = pv.data;
    const t = d.template, p = d.project, md = d.missing_dependencies;
    detail.innerHTML = `<div class="panel">
      <h2>${esc(t.name)} <span class="muted small">v${esc(t.version)}</span></h2>
      <p>${esc(d.document.description)}</p>
      <div class="fields" data-opts>
        <label>Level<select name="level">${["beginner", "intermediate", "advanced"].map((l) => `<option ${l === d.settings.level ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="adv">Complexity<select name="complexity"><option value="">From level</option><option>minimal</option><option>standard</option><option>advanced</option></select></label>
        <label class="adv">Processing<select name="processing"><option value="">From level</option><option>none</option><option>minimal</option><option>standard</option><option>advanced</option></select></label>
        <label class="adv">MIDI<select name="midi"><option value="">From level</option><option>none</option><option>basic</option><option>full</option></select></label>
        <label class="adv">Tempo<input name="tempo" type="number" min="20" max="999" placeholder="${esc(p.tempo)}"></label>
      </div>
      <p class="explain beg">${esc(d.settings.level === "beginner" ? "Beginner builds keep the essentials and explain each part. Switch to Full control for more options." : "")}</p>
      <dl class="kv" style="margin:16px 0"><dt>Tempo</dt><dd>${esc(p.tempo)} BPM, ${esc(p.time_signature.join("/"))}</dd>
        <dt>Key</dt><dd>${p.key ? esc(`${p.key.root} ${p.key.scale}`) : "Not set"}</dd>
        <dt>Builds</dt><dd>${d.track_count} tracks · ${d.sections.length} scenes · ${d.midi.length} clips</dd>
        <dt>Devices</dt><dd>${esc(d.device_check)}</dd></dl>
      ${md.blocking.length ? `<div class="notice err"><h3>Missing before you can build</h3><ul>${md.blocking.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      ${md.advisory.length ? `<div class="notice warn"><h3>Worth checking</h3><ul>${md.advisory.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      <h3>Structure</h3><div class="structure">${d.structure.map((g) => `<div class="group" style="border-left-color:var(--line)">
        <strong>${esc(g.group || "Tracks")}</strong>${g.tracks.map((tr) => `<div>${esc(tr.name)} <span class="muted small">${esc(tr.role)}${tr.type === "audio" ? ", audio" : ""}</span>
          ${tr.instrument ? ` — <span class="status-${esc(tr.instrument.status)}">${esc(tr.instrument.chosen || "nothing found")}</span>` : ""}
          <span class="adv small muted">${tr.effects.map((f) => esc(f.chosen || f.function)).join(" › ")}</span>
          ${tr.notes ? `<div class="explain beg">${esc(tr.notes)}</div>` : ""}</div>`).join("")}</div>`).join("")}</div>
      <h3 style="margin-top:16px">Sections</h3><p>${d.sections.map((s) => `${esc(s.scene)} <span class="muted small">${s.bars}</span>`).join(" · ")}</p>
      ${d.manual_steps.length ? `<details><summary>${d.manual_steps.length} step(s) you do by hand</summary><ul class="small">${d.manual_steps.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details>` : ""}
      <details class="adv"><summary>Required capabilities</summary><p class="small muted">${esc(d.required_capabilities.join(", "))}</p></details>
      ${d.left_out.length ? `<details class="adv"><summary>Left out at this level (${d.left_out.length})</summary><ul class="small">${d.left_out.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
      <div class="actions" style="margin-top:16px">
        <select name="target" aria-label="Where to build" style="width:auto"><option value="add">Add to the open set</option><option value="new">Into an empty set</option></select>
        <button class="primary" data-build ${md.blocking.length ? "disabled" : ""}>Build in Live</button>
        <button data-export>Export</button><button data-dup>Duplicate</button></div>
      <div id="plan"></div></div>`;
    const opts = () => {
      const o = {};
      detail.querySelectorAll("[data-opts] [name]").forEach((el) => { if (el.value) o[el.name] = el.name === "tempo" ? Number(el.value) : el.value; });
      return o;
    };
    detail.querySelectorAll("[data-opts] select, [data-opts] input").forEach((el) => el.addEventListener("change", () => select(id, opts())));
    detail.querySelector("[data-export]").addEventListener("click", () => download(`/templates/${id}/export`, `${id}.json`));
    detail.querySelector("[data-dup]").addEventListener("click", async () => {
      const name = await promptDialog("Duplicate template", "Name for your copy", `My ${t.name}`);
      if (!name) return;
      const r = await api(`/templates/${id}/duplicate`, { method: "POST", body: { name } });
      toast(r.message, r.success ? "ok" : "err");
      if (r.success) render(main, state);
    });
    detail.querySelector("[data-build]").addEventListener("click", async () => {
      const box = detail.querySelector("#plan");
      box.innerHTML = loading("Preparing the build");
      const target = detail.querySelector('[name="target"]').value;
      const b = await api(`/templates/${id}/build`, { method: "POST", body: { options: opts(), target } });
      box.innerHTML = planBlock(b);
    });
  }

  list.addEventListener("click", (e) => { const b = e.target.closest("[data-id]"); if (b) select(b.dataset.id); });
  list.addEventListener("keydown", (e) => {
    if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
    const items = [...list.querySelectorAll("[data-id]")];
    const i = items.indexOf(document.activeElement);
    const next = items[Math.max(0, Math.min(items.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
    if (next) { next.focus(); select(next.dataset.id); e.preventDefault(); }
  });
  main.querySelector("[data-search]").addEventListener("input", (e) => { filters.q = e.target.value; draw(); });
  main.querySelectorAll("[data-cat]").forEach((b) => b.addEventListener("click", () => {
    filters.category = b.dataset.cat;
    main.querySelectorAll("[data-cat]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    draw();
  }));
  main.querySelector("[data-level]").addEventListener("change", (e) => { filters.level = e.target.value; draw(); });
  main.querySelector("[data-genre]").addEventListener("change", (e) => { filters.genre = e.target.value; draw(); });
  main.querySelector("[data-import]").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    let doc;
    try { doc = JSON.parse(await file.text()); } catch { toast("That file is not valid JSON.", "err"); return; }
    const r = await api("/templates/import", { method: "POST", body: { document: doc } });
    toast(r.success ? r.message : (r.errors?.[0]?.message || r.message), r.success ? "ok" : "err");
    if (r.success) render(main, state);
  });
  draw();
}
