import { describeResult, escapeHtml } from "./logic.js";

export const esc = escapeHtml;

export function toast(text, kind = "ok") {
  const box = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = `toast ${kind === "err" ? "err" : ""}`;
  el.textContent = text;
  box.appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 9000 : 4500);
}

/** A notice block for any result: what happened and what to do next. */
export function resultNotice(res) {
  const d = describeResult(res);
  const cls = d.kind === "ok" ? "ok" : d.kind === "err" ? "err" : "";
  const next = d.next && d.next.length ? `<ul>${d.next.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "";
  return `<div class="notice ${cls}" role="${d.kind === "err" ? "alert" : "status"}"><p>${esc(d.text)}</p>${next}</div>`;
}

export function loading(label = "Working") {
  return `<div class="progress" role="progressbar" aria-label="${esc(label)}"></div>`;
}

export function led(status) {
  const map = { ok: "ok", info: "ok", warning: "warn", todo: "warn", error: "err", blocked: "" };
  return `<span class="led ${map[status] ?? ""}" aria-hidden="true"></span>`;
}

export function empty(title, text, action = "") {
  return `<div class="empty"><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
}

/** Plan preview with an Approve button: nothing runs until the producer presses it. */
export function planBlock(res) {
  if (res.state !== "awaiting_approval") return resultNotice(res);
  const d = res.data || {};
  const items = (d.will_do || []).slice(0, 60).map((l) => `<li>${esc(l)}</li>`).join("");
  const subs = (d.substitutions || []).map((s) => `<li>${esc(s.note || `${s.requested} → ${s.resolved}`)}</li>`).join("");
  const cannot = (d.cannot_do_here || []).map((s) => `<li>${esc(s)}</li>`).join("");
  const manual = (d.manual_steps || []).map((s) => `<li>${esc(s)}</li>`).join("");
  return `<div class="panel" data-plan="${esc(res.operation_id)}">
    <h2>Review before building</h2>
    <p class="muted">Nothing has changed yet. ${d.operations ?? 0} steps; every one is checked in Live, and the whole build can be undone.</p>
    ${subs ? `<div class="notice warn"><h3>Sound substitutions</h3><ul>${subs}</ul></div>` : ""}
    ${cannot ? `<div class="notice warn"><h3>Can't be done here</h3><ul>${cannot}</ul></div>` : ""}
    ${manual ? `<div class="notice"><h3>You'll do these by hand</h3><ul>${manual}</ul></div>` : ""}
    <details class="adv" open><summary>Steps</summary><ol class="small">${items}</ol></details>
    <div class="actions"><button class="primary" data-approve="${esc(res.operation_id)}" ${d.requires_confirm ? 'data-confirm="1"' : ""}>Build in Live</button>
      <button data-discard>Discard</button></div>
  </div>`;
}
