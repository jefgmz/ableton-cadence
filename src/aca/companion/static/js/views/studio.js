import { api } from "../api.js";
import { mergeProfile, parseList } from "../logic.js";
import { esc, loading, resultNotice, toast } from "../ui.js";

const WORKFLOWS = ["songwriting", "beatmaking", "vocal production", "live performance", "sound design", "mixing", "recording", "remixing"];
const KINDS = [["instrument", "Instruments", "Keyboards, synths, guitars you play"],
               ["audio", "Audio interfaces", "Whatever your computer records through"],
               ["midi", "MIDI controllers", "Keyboards, pads and control surfaces"]];

function split(equipment) {
  const out = { instrument: [], audio: [], midi: [], other: [] };
  for (const e of equipment || []) {
    const m = /^(instrument|audio|midi):\s*(.+)$/.exec(e);
    (m ? out[m[1]] : out.other).push(m ? m[2] : e);
  }
  return out;
}

export async function render(main) {
  main.innerHTML = `<div class="page-head"><div><h1>My studio</h1><p class="muted">Optional. Tell the assistant what you have so its suggestions fit your setup.</p></div></div>${loading()}`;
  const [prof, styles] = await Promise.all([api("/profile"), api("/styles")]);
  if (!prof.success) { main.insertAdjacentHTML("beforeend", resultNotice(prof)); return; }
  let current = prof.data.profile;
  let revision = prof.data.revision;
  const eq = split(current.equipment);
  const fams = styles.success ? styles.data.styles : [];
  const soundMap = Object.entries(current.sound_map || {}).map(([k, v]) => `${k}: ${v.join(", ")}`).join("\n");
  main.innerHTML = `<div class="page-head"><div><h1>My studio</h1><p class="muted">Optional. Tell the assistant what you have so its suggestions fit your setup.</p></div></div>
  ${(prof.warnings || []).map((w) => `<div class="notice warn">${esc(w)}</div>`).join("")}
  <form class="grid" id="studio" novalidate>
    <section class="panel"><h2>About you</h2>
      <div class="fields"><label>Experience level<select name="level"><option value="">Not set</option><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select>
        <span class="explain">Changes how much the assistant explains and how much detail you see.</span></label></div>
      <fieldset style="margin-top:16px"><legend>Genres you make</legend><div class="chips">${fams.map((f) =>
        `<button type="button" class="chip" data-genre="${esc(f.id)}" aria-pressed="${(current.favourite_genres || []).includes(f.id)}">${esc(f.name)}</button>`).join("")}</div></fieldset>
      <fieldset><legend>How you like to work</legend><div class="chips">${WORKFLOWS.map((w) =>
        `<button type="button" class="chip" data-workflow="${esc(w)}" aria-pressed="${(current.workflows || []).includes(w)}">${esc(w)}</button>`).join("")}</div></fieldset>
    </section>
    <section class="panel"><h2>Your gear</h2><p class="muted small">Any brand, any model, or nothing at all. One per line.</p>
      <div class="fields">${KINDS.map(([k, label, hint]) => `<label>${label}<textarea name="eq_${k}" placeholder="${esc(hint)}">${esc(eq[k].join("\n"))}</textarea></label>`).join("")}
        <label>Plugins you own<textarea name="plugins" placeholder="Names as they appear in Live's browser">${esc((current.plugins || []).join("\n"))}</textarea>
        <span class="explain">Templates try these first when they fit; nothing is assumed installed.</span></label></div>
      <label class="adv" style="margin-top:16px">Preferred sounds by role (role: device, device)<textarea name="sound_map" placeholder="bass: Drift, My Bass Synth">${esc(soundMap)}</textarea></label>
    </section>
    <div class="actions"><button class="primary" type="submit">Save my studio</button><span class="muted small" id="saved">${revision ? "Saved profile loaded." : "No profile yet: saving creates one."}</span></div>
    <div id="msg" aria-live="polite"></div>
  </form>`;
  const form = main.querySelector("#studio");
  form.level.value = current.level || "";
  main.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"))));
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const soundMapOut = {};
    for (const line of form.sound_map.value.split("\n")) {
      const [role, rest] = line.split(":");
      if (role && rest && parseList(rest).length) soundMapOut[role.trim()] = parseList(rest);
    }
    const equipment = [...KINDS.flatMap(([k]) => parseList(form[`eq_${k}`].value).map((v) => `${k}: ${v}`)), ...eq.other];
    const data = mergeProfile(current, {
      level: form.level.value || null,
      favourite_genres: [...main.querySelectorAll('[data-genre][aria-pressed="true"]')].map((b) => b.dataset.genre),
      workflows: [...main.querySelectorAll('[data-workflow][aria-pressed="true"]')].map((b) => b.dataset.workflow),
      plugins: parseList(form.plugins.value), equipment, sound_map: soundMapOut,
    });
    const res = await api("/profile", { method: "PUT", body: { profile: data, revision } });
    const msg = main.querySelector("#msg");
    if (res.success) {
      current = res.data.profile; revision = res.data.revision;
      msg.innerHTML = ""; toast("Studio saved.");
      main.querySelector("#saved").textContent = "Saved.";
    } else if (res.errors?.[0]?.code?.startsWith("conflict")) {
      msg.innerHTML = `<div class="notice warn" role="alert"><h3>Your profile changed somewhere else</h3><p>${esc(res.errors[0].message)}. Nothing was overwritten.</p>
        <div class="actions"><button type="button" data-reload>Load the newer version</button></div></div>`;
      msg.querySelector("[data-reload]").addEventListener("click", () => render(main));
    } else {
      msg.innerHTML = resultNotice(res);
    }
  });
}
