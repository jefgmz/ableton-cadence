import { test } from "node:test";
import assert from "node:assert/strict";
import * as L from "../../src/aca/companion/static/js/logic.js";

const rows = [
  { id: "house", name: "House", description: "Classic house groove", category: "genre", genre: "house", subgenre: "deep_house", mood: ["groovy"], levels: ["beginner", "intermediate", "advanced"] },
  { id: "recording", name: "Recording", description: "Mic and instrument inputs", category: "workflow", genre: null, subgenre: null, mood: ["live"], levels: ["intermediate", "advanced"] },
  { id: "techno", name: "Techno", description: "Hypnotic techno", category: "genre", genre: "techno", subgenre: null, mood: ["dark"], levels: ["beginner"] },
];

test("filters by text, category, level and genre", () => {
  assert.deepEqual(L.filterTemplates(rows, { q: "house" }).map((r) => r.id), ["house"]);
  assert.deepEqual(L.filterTemplates(rows, { q: "deep groove" }).map((r) => r.id), ["house"]);
  assert.deepEqual(L.filterTemplates(rows, { category: "workflow" }).map((r) => r.id), ["recording"]);
  assert.deepEqual(L.filterTemplates(rows, { level: "beginner" }).map((r) => r.id), ["house", "techno"]);
  assert.deepEqual(L.filterTemplates(rows, { genre: "deep_house" }).map((r) => r.id), ["house"]);
  assert.equal(L.filterTemplates(rows, { q: "nothing like this" }).length, 0);
  assert.deepEqual(L.genresOf(rows), ["house", "techno"]);
});

test("view level follows an explicit choice, then the profile", () => {
  assert.equal(L.viewLevel(null, null), "beginner");
  assert.equal(L.viewLevel(null, "intermediate"), "advanced");
  assert.equal(L.viewLevel("beginner", "advanced"), "beginner");
});

test("escapes html", () => {
  assert.equal(L.escapeHtml('<b a="1">&\'</b>'), "&lt;b a=&quot;1&quot;&gt;&amp;&#39;&lt;/b&gt;");
  assert.equal(L.escapeHtml(null), "");
});

test("formats tempo", () => {
  assert.equal(L.formatTempo(124), "124");
  assert.equal(L.formatTempo(92.5), "92.5");
  assert.equal(L.formatTempo(undefined), "–");
  assert.equal(L.formatTempoRange([118, 128]), "118–128");
});

test("connection state", () => {
  assert.equal(L.connectionState(null).led, "busy");
  assert.equal(L.connectionState({ connected: false }).led, "err");
  assert.deepEqual(L.connectionState({ connected: true, daw: { version: "11.3.22" } }), { led: "ok", text: "Live 11.3.22" });
});

test("describes results with next steps", () => {
  const e = L.describeResult({ success: false, errors: [{ message: "Live is not reachable", alternatives: ["Open Live"] }] });
  assert.equal(e.kind, "err");
  assert.deepEqual(e.next, ["Open Live"]);
  assert.equal(L.describeResult({ success: false, state: "awaiting_approval", message: "Review" }).kind, "info");
  assert.equal(L.describeResult(null).kind, "err");
});

test("parses lists and merges profiles without losing fields", () => {
  assert.deepEqual(L.parseList("a, b\n\nb\n c "), ["a", "b", "c"]);
  assert.deepEqual(L.mergeProfile({ level: "beginner", language: "es" }, { level: "advanced" }), { level: "advanced", language: "es" });
});

test("onboarding progress and shortcuts", () => {
  const p = L.onboardingProgress([{ status: "ok" }, { status: "info" }, { status: "todo" }]);
  assert.deepEqual(p, { done: 2, total: 3, ready: true });
  assert.equal(L.onboardingProgress([{ status: "error" }]).ready, false);
  assert.equal(L.shortcutRoute("3"), "templates");
  assert.equal(L.shortcutRoute("x"), null);
});
