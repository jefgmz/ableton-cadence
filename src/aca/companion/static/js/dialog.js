// Accessible confirmation built on <dialog>: focus moves in, Escape cancels, focus returns.
export function confirmDialog(title, text, okLabel = "Continue", cancelLabel = "Cancel") {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "panel";
    d.setAttribute("aria-labelledby", "dlg-title");
    d.innerHTML = `<h2 id="dlg-title"></h2><p></p><div class="actions"><button class="primary" value="ok"></button><button value="cancel"></button></div>`;
    d.querySelector("h2").textContent = title;
    d.querySelector("p").textContent = text;
    d.querySelector('[value="ok"]').textContent = okLabel;
    d.querySelector('[value="cancel"]').textContent = cancelLabel;
    const back = document.activeElement;
    document.body.appendChild(d);
    d.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) d.close(b.value); });
    d.addEventListener("close", () => { resolve(d.returnValue === "ok"); d.remove(); back?.focus?.(); });
    d.showModal();
    d.querySelector('[value="cancel"]').focus();
  });
}

export function promptDialog(title, label, value = "") {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "panel";
    d.innerHTML = `<form method="dialog"><h2></h2><label><span></span><input name="v" required></label>
      <div class="actions" style="margin-top:12px"><button class="primary" value="ok">Save</button><button value="cancel" formnovalidate>Cancel</button></div></form>`;
    d.querySelector("h2").textContent = title;
    d.querySelector("span").textContent = label;
    const input = d.querySelector("input");
    input.value = value;
    document.body.appendChild(d);
    d.addEventListener("close", () => { resolve(d.returnValue === "ok" ? input.value.trim() : null); d.remove(); });
    d.showModal();
    input.select();
  });
}
