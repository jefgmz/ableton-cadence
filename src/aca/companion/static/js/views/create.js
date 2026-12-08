import { api } from "../api.js";
import { formatTempo } from "../logic.js";
import { esc, loading, planBlock, resultNotice } from "../ui.js";

const STARTS = [
  { label: "Deep house loop", text: "deep house loop", genre: "house" },
  { label: "Pop song", text: "uplifting pop song", genre: "pop" },
  { label: "Lo-fi beat", text: "chill lofi hip hop beat", genre: "hiphop" },
];

export async function render(main, state) {
  main.innerHTML = `<div class="page-head"><div><h1>Create</h1><p class="muted">Describe what you want; review the plan; build it in Live when it looks right.</p></div></div>${loading()}`;
  const styles = await api("/styles");
  const fams = styles.success ? styles.data.styles : [];
  const moods = styles.success ? styles.data.moods : [];
  main.innerHTML = `<div class="page-head"><div><h1>Create</h1><p class="muted">Describe what you want; review the plan; build it in Live when it looks right.</p></div></div>
  ${styles.success ? "" : resultNotice(styles)}
  <div class="grid two">
    <form class="panel" id="idea" novalidate>
      <div class="beg"><h2>Pick a starting point</h2><div class="chips" style="margin-bottom:16px">${STARTS.map((s, i) => `<button type="button" class="chip" data-start="${i}">${esc(s.label)}</button>`).join("")}</div></div>
      <label>Your idea, in your words<textarea name="text" placeholder="dark melodic techno with a rolling bassline, or reggae en la menor"></textarea></label>
      <div class="fields" style="margin-top:16px">
        <label>Genre<select name="genre"><option value="">From my words</option>${fams.map((f) => `<option value="${esc(f.id)}">${esc(f.name)}</option>`).join("")}</select></label>
        <label class="adv">Subgenre<select name="subgenre"><option value="">Any</option></select></label>
        <label>Tempo (BPM)<input name="tempo_bpm" type="number" min="40" max="220" placeholder="Genre default"></label>
        <label>Your level<select name="level"><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></label>
        <label class="adv">Output<select name="output"><option value="">Decide for me</option><option>song</option><option>loop</option><option>section</option></select></label>
        <label class="adv">Seed<input name="seed" type="number" min="0" placeholder="Random from the words"></label>
      </div>
      <fieldset style="margin-top:16px"><legend>Mood</legend><div class="chips">${moods.map((m) => `<button type="button" class="chip" aria-pressed="false" data-mood="${esc(m)}">${esc(m)}</button>`).join("")}</div></fieldset>
      <p class="explain beg">Nothing changes in Live until you press Build and approve the plan.</p>
      <div class="actions"><button class="primary" type="submit">Plan it</button><a href="#/templates" class="muted small">or start from a template</a></div>
    </form>
    <section aria-live="polite" id="out"><div class="panel empty"><h3>Your plan appears here</h3><p>Key, chords, sections and the tracks that would be created.</p></div></section>
  </div>`;
  const form = main.querySelector("#idea");
  const lvl = state.status?.profile_level;
  if (lvl) form.level.value = lvl;
  form.genre.addEventListener("change", () => {
    const f = fams.find((x) => x.id === form.genre.value);
    form.subgenre.innerHTML = `<option value="">Any</option>` + (f ? f.subgenres.map((s) => `<option value="${esc(s)}">${esc(s.replace(/_/g, " "))}</option>`).join("") : "");
    if (f && !form.tempo_bpm.value) form.tempo_bpm.placeholder = `${formatTempo(f.tempo.typical ?? f.tempo.range?.[0])} (genre default)`;
  });
  main.querySelectorAll("[data-mood]").forEach((b) => b.addEventListener("click", () => b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"))));
  main.querySelectorAll("[data-start]").forEach((b) => b.addEventListener("click", () => {
    const s = STARTS[Number(b.dataset.start)];
    form.text.value = s.text; form.genre.value = s.genre; form.genre.dispatchEvent(new Event("change"));
  }));
  const body = () => ({
    text: form.text.value, genre: form.genre.value || null, subgenre: form.subgenre.value || null,
    moods: [...main.querySelectorAll('[data-mood][aria-pressed="true"]')].map((b) => b.dataset.mood),
    tempo_bpm: form.tempo_bpm.value ? Number(form.tempo_bpm.value) : null, level: form.level.value,
    output: form.output.value || null, seed: form.seed.value ? Number(form.seed.value) : null,
  });
  const out = main.querySelector("#out");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    out.innerHTML = loading("Planning");
    const res = await api("/ideas/plan", { method: "POST", body: body() });
    if (!res.success) { out.innerHTML = resultNotice(res); return; }
    const p = res.data;
    out.innerHTML = `<div class="panel"><h2>${esc(p.title)}</h2>
      <dl class="kv"><dt>Style</dt><dd>${esc(p.style)}</dd><dt>Tempo</dt><dd>${formatTempo(p.tempo_bpm)} BPM, ${esc(p.time_signature)}</dd>
      <dt>Key</dt><dd>${esc(p.key)}</dd><dt>Chords</dt><dd>${esc((p.chords || []).join("  "))} <span class="muted small">(${esc((p.progression || []).join(" "))})</span></dd></dl>
      <h3 style="margin-top:16px">Sections</h3><ul class="rows">${(p.sections || []).map((s) => `<li><span class="grow">${esc(s.name)} <span class="muted small">${s.bars} bars</span></span>
        <span class="meter" aria-label="energy ${Math.round(s.energy * 100)}%">${Array.from({ length: 8 }, (_, i) => `<i class="${i < Math.round(s.energy * 8) ? "on" : ""}" style="height:${6 + i * 1.5}px"></i>`).join("")}</span></li>`).join("")}</ul>
      ${(p.assumptions || []).length ? `<p class="small muted adv">Assumed: ${esc(p.assumptions.join("; "))}</p>` : ""}
      <p class="explain">Generated material is a draft: listen and change what you don't like.</p>
      <div class="actions"><button class="primary" data-build>Build in Live</button><button data-again>Try another version</button></div></div>`;
    out.querySelector("[data-again]").addEventListener("click", () => { form.seed.value = Math.floor(Math.random() * 10000); form.requestSubmit(); });
    out.querySelector("[data-build]").addEventListener("click", async () => {
      out.insertAdjacentHTML("beforeend", loading("Preparing the build"));
      const b = await api("/ideas/build", { method: "POST", body: body() });
      out.querySelector(".progress")?.remove();
      out.insertAdjacentHTML("beforeend", planBlock(b));
    });
  });
}
