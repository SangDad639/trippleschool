/* Storyboard page (ลำดับภาพ): state, requests and layout.
   Uses the helpers of index.html ($, esc, api, post, toast, mmss, secName, wakeSession, copyCmd).
   The server owns the cut: every edit sends the revision on screen plus a click id and draws the answer.
   player.js plays it, board.js is the track, inspector.js + look.js the panel of the selected shot; words.js, export.js
   and check.js are the other tabs, work.js follows longer work on this computer. */
"use strict";
const Editor = {
  on: false, id: null, doc: null, sel: null, keep: "lengths", saving: 0, trial: null, view: {}, tab: "shot",
  parts: {}, // drawing functions registered by the other files: name -> (doc) => void
};
const EDITOR_POLL_MS = 6000;
const EDITOR_RETRY_MS = 800;

Editor.shot = (id = Editor.sel) => Editor.doc?.shots.find((s) => s.id === id) || null;
Editor.index = (id = Editor.sel) => Editor.doc ? Editor.doc.shots.findIndex((s) => s.id === id) : -1;
Editor.stamp = (seconds) => { // m:ss.t
  const tenths = Math.floor(seconds * 10 + 1e-6);
  return `${mmss(tenths / 10)}.${tenths % 10}`;
};
Editor.clock = (frame) => Editor.stamp(frame / Editor.doc.fps);
Editor.credits = (n) => `${Math.round(n).toLocaleString()} เครดิต (~฿${Math.round(n * Editor.doc.budget.baht).toLocaleString()})`;
Editor.path = (tail = "timeline") => `/api/jobs/${encodeURIComponent(Editor.id)}/${tail}`;

/* ---------- open / close ---------- */
let editorVisit = 0; // counts openings and closings: an answer for an earlier one is of no use
Editor.open = async (id, tab = "shot") => {
  const visit = editorVisit += 1;
  clearInterval(Editor.timer);
  Editor.tapEnd?.();
  Object.assign(Editor, { id, doc: null, sel: null, trial: null, on: true });
  Editor.back = document.activeElement;
  document.querySelectorAll("#preview video, #preview audio").forEach((m) => m.pause());
  $("#editor").hidden = false;
  $("#editor").classList.add("loading");
  document.body.classList.add("ed-open");
  try {
    const doc = await api(Editor.path());
    if (visit !== editorVisit) return;
    Editor.show(doc);
    Editor.showTab(Editor.doc.plan || tab !== "shot" ? tab : "words");
    $("#editor").classList.remove("loading");
    $("#edTitle").focus();
    Editor.timer = setInterval(() => { Editor.refresh(); Editor.reload(true); }, EDITOR_POLL_MS);
  } catch (e) {
    if (visit !== editorVisit) return;
    toast("เปิดลำดับภาพไม่ได้: " + e.message, 5000);
    Editor.close();
  }
};
Editor.close = () => {
  editorVisit += 1;
  clearInterval(Editor.timer);
  Editor.on = false;
  Editor.tapEnd?.();
  Editor.hush();
  Editor.player?.stop();
  $("#editor").hidden = true;
  document.body.classList.remove("ed-open");
  Editor.back?.focus?.();
};

/* Stops every other sound of this page (the new master in the check tab). */
Editor.hush = () => document.querySelectorAll("#editor audio:not(#edSong)").forEach((sound) => sound.pause());

/* ---------- requests ---------- */
let editorQueue = Promise.resolve(), editorAnswers = 0;
Editor.send = (tail, body) => {
  const id = Editor.id; // the project of the click, also when another one is on screen once its turn comes
  return (editorQueue = editorQueue.then(() => editorSend(id, tail, body)));
};
Editor.edit = (op) => Editor.send("timeline", { op });
/* A question of one tab. When the user went to another project meanwhile, nobody waits for the answer any more. */
Editor.ask = async (tail, body) => {
  const visit = editorVisit;
  let got = null, failed = null;
  try { got = await (body === undefined ? api(Editor.path(tail)) : post(Editor.path(tail), body)); } catch (e) { failed = e; }
  if (visit !== editorVisit) return new Promise(() => { /* stays open: the code after it must not run */ });
  if (failed) throw failed;
  return got;
};
/* A change that still waited for its turn when the user went to another project. */
Editor.dropped = () => { toast("เปลี่ยนงานก่อนบันทึกเสร็จ การแก้ล่าสุดของงานก่อนหน้ายังไม่ถูกบันทึก เปิดงานนั้นแล้วแก้อีกครั้ง", 7000); return false; };
async function editorSend(id, tail, body) {
  if (Editor.id !== id) return Editor.dropped();
  if (!Editor.doc) return false;
  const message = { rev: Editor.doc.rev, request: crypto.randomUUID(), ...body };
  Editor.saving += 1;
  Editor.paintSave();
  try {
    const doc = await editorTry(Editor.path(tail), message);
    editorAnswers += 1;
    if (Editor.on && Editor.id === id) Editor.show(doc);
    return true;
  } catch (e) {
    toast(e.message, 6000);
    if (Editor.on && Editor.id === id) await Editor.refresh(true);
    return false;
  } finally {
    Editor.saving -= 1;
    Editor.paintSave();
  }
}
async function editorTry(path, message) {
  try { return await post(path, message); } catch (e) {
    if (!(e instanceof TypeError)) throw e; // the server answered: do not repeat
    await new Promise((ok) => setTimeout(ok, EDITOR_RETRY_MS)); // no answer: the same click id is never applied twice
    return post(path, message);
  }
}
Editor.refresh = async (force = false) => {
  if (!Editor.on || (!force && (Editor.saving || Editor.dragging || document.hidden))) return;
  const visit = editorVisit, answers = editorAnswers; // an edit answered meanwhile is newer than this
  try {
    const doc = await api(Editor.path());
    if (visit === editorVisit && answers === editorAnswers && (force || !Editor.saving) && !Editor.dragging) Editor.show(doc);
  } catch (e) {
    if (force && visit === editorVisit) toast("โหลดลำดับภาพไม่ได้: " + e.message, 5000);
  }
};

/* ---------- drawing ---------- */
/* A field with letters that are not saved yet must not be drawn again. Its pane draws when the field is left. */
const EDITOR_FIELDS = "textarea, input:not([type=checkbox], [type=range], [type=color], [type=file])";
Editor.unsaved = (pane) => { const el = document.activeElement; return pane.contains(el) && el.matches(EDITOR_FIELDS) && el.value !== el.defaultValue; };
/* A button that is drawn again between press and release gets no click: a panel waits until the mouse button is up. */
const editorLater = new Map(); // panel -> draws it
let editorPressed = false;
function editorRelease() {
  if (!editorPressed) return;
  editorPressed = false;
  setTimeout(() => { // after the click
    const waiting = [...editorLater.values()];
    editorLater.clear();
    waiting.forEach((draw) => draw());
  });
}
document.addEventListener("pointerdown", (e) => { editorPressed = e.button === 0; }, true);
document.addEventListener("pointerup", editorRelease, true);
document.addEventListener("pointercancel", editorRelease, true);
document.addEventListener("pointermove", (e) => { if (!e.buttons) editorRelease(); }, true); // let go outside the window
window.addEventListener("blur", editorRelease);
/* Draws a panel again and puts the keyboard focus back on the same control. `after` runs once it is drawn. */
Editor.fill = (pane, html, after = () => {}) => {
  if (editorPressed) { editorLater.set(pane, () => Editor.fill(pane, html, after)); return; }
  editorLater.delete(pane);
  const el = pane.contains(document.activeElement) ? document.activeElement : null;
  const spot = el && (el.id ? `#${CSS.escape(el.id)}` : Object.entries(el.dataset).map(([k, v]) => `[data-${k}="${CSS.escape(v)}"]`).join(""));
  const caret = el && "selectionStart" in el ? el.selectionStart : null; // null for number fields and buttons
  pane.innerHTML = html;
  const again = spot && pane.querySelector(spot);
  again?.focus({ preventScroll: true });
  if (again && caret !== null) again.setSelectionRange(caret, caret);
  after();
};
Editor.show = ({ work, ...doc }) => {
  Editor.work.set(work);
  const same = JSON.stringify(doc) === JSON.stringify(Editor.doc);
  const at = Editor.index();
  Editor.doc = doc;
  if (same) return;
  if (!Editor.shot()) Editor.sel = doc.shots[Math.max(0, Math.min(at, doc.shots.length - 1))]?.id ?? null;
  if (Editor.trial && !doc.units.some((u) => u.id === Editor.trial.id && u.take)) Editor.trial = null;
  Editor.paint();
};
Editor.paint = () => {
  Editor.paintTop();
  Object.values(Editor.parts).forEach((draw) => draw(Editor.doc));
};
Editor.select = (id, seek = true) => {
  if (!Editor.shot(id)) return;
  Editor.sel = id;
  if (seek && !Editor.player.playing) Editor.player.seek(Editor.shot(id).start);
  Editor.parts.board(Editor.doc);
  Editor.parts.inspector(Editor.doc);
};
/* Tabs with data of their own register a loader: it runs when the tab opens and again every few seconds, because the AI
   may have added something. Nothing is loaded over a field that is being typed in. */
Editor.loaders = {};
Editor.reload = async (quiet = false) => {
  const load = Editor.loaders[Editor.tab], pane = document.querySelector(".ed-pane:not([hidden])"), visit = editorVisit;
  if (!load || !Editor.on || !Editor.doc) return;
  if (quiet && (document.hidden || Editor.tap || (pane.contains(document.activeElement) && document.activeElement.matches("textarea, select, input:not([type=checkbox])")))) return;
  try { await load(); } catch (e) {
    if (visit !== editorVisit) return;
    if (quiet) console.warn("MV Studio: tab not refreshed", e.message);
    else pane.innerHTML = `<p class="ed-warn">${esc(e.message)}</p>`;
  }
};
const EDITOR_WIDE = ["words", "export", "check"]; // tabs with longer lists get a wider panel
Editor.showTab = (name) => {
  Editor.tapEnd?.();
  Editor.hush();
  Editor.tab = name;
  $("#editor").classList.toggle("wide", EDITOR_WIDE.includes(name));
  $("#edTabs").querySelectorAll("[data-tab]").forEach((b) => {
    const on = b.dataset.tab === name;
    b.classList.toggle("on", on);
    b.setAttribute("aria-selected", on);
    b.tabIndex = on ? 0 : -1;
    document.getElementById(b.getAttribute("aria-controls")).hidden = !on;
  });
  if (!Editor.doc) return;
  Editor.paint();
  Editor.reload();
};
Editor.paintSave = () => { $("#edSave").textContent = Editor.saving ? "กำลังบันทึก…" : Editor.doc?.edited ? "บันทึกแล้ว" : ""; };
Editor.paintTop = () => {
  const { budget: b, gate } = Editor.doc;
  $("#edName").textContent = lastSt.title || "";
  $("#editor").classList.toggle("bare", !Editor.doc.plan);
  $("#edUndo").disabled = !Editor.doc.canUndo;
  $("#edRedo").disabled = !Editor.doc.canRedo;
  $("#edBudget").innerHTML = `ใช้ไป <b>${Math.round(b.used).toLocaleString()}</b>${b.held ? ` · จองไว้ <b>${Math.round(b.held).toLocaleString()}</b>` : ""}`
    + `${b.cap ? ` · เพดาน <b>${Math.round(b.cap).toLocaleString()}</b>` : ""} เครดิต`;
  $("#edAssemble").disabled = Editor.doc.shots.some((s) => s.problem) || !!gate;
  Editor.paintSave();
  const note = $("#edNote"), [text, action, label] = editorNote();
  note.hidden = !text;
  note.innerHTML = text ? `<span>${esc(text)}</span>${action ? `<button class="btn btn-sm btn-o" data-do="${action}">${esc(label)}</button>` : ""}` : "";
};
function editorNote() {
  const { gate, shots, budget, needsAssemble, delivery, stillsMissing } = Editor.doc;
  if (stillsMissing.length && (!gate || gate.stale)) {
    const each = budget.imagePrice, cost = each === null ? "คิดราคาตามโมเดลภาพของงาน" : each ? Editor.credits(each * stillsMissing.length) : "ไม่ใช้เครดิต KIE";
    return [`ภาพนิ่ง ${stillsMissing.length} ช็อตยังไม่ได้ทำ · ${cost}`, "stills", "ให้ AI ทำภาพ"];
  }
  if (gate?.stale) return ["แผนเปลี่ยนหลังคิดราคา ต้องคิดราคาใหม่ก่อนยืนยันสร้างวิดีโอ", "reprice", "คิดราคาใหม่"];
  if (gate) return [`รอคุณตอบจุดตรวจ “${gate.title || ""}” ในหน้างาน`, "close", "ไปหน้างาน"];
  const off = shots.filter((s) => s.sung && !s.sync).length;
  if (off) return [`${off} ช็อตที่มีคนร้องถูกย้ายไปจากเวลาเดิม ปากจะไม่ตรงกับเพลง`];
  if (budget.todoClips) return [`ยังไม่ได้สร้างวิดีโอ ${budget.todoClips} คลิป ตามแผนนี้ประมาณ ${Editor.credits(budget.todo)}`];
  if (needsAssemble) return [delivery];
  return [""];
}

/* ---------- buttons ---------- */
const EDITOR_DO = {
  close: () => Editor.close(),
  undo: () => Editor.edit({ type: "undo" }),
  redo: () => Editor.edit({ type: "redo" }),
  play: () => Editor.player.toggle(),
  prev: () => Editor.step(-1),
  next: () => Editor.step(1),
  reprice: async () => { if (await Editor.send("reprice", {})) { toast("คิดราคาใหม่แล้ว ดูและยืนยันได้ในหน้างาน", 5000); pollNow(); } },
  stills: async () => { if (await Editor.send("stills", {})) { toast("ส่งให้ AI แล้ว ทำภาพเสร็จจะคิดราคาให้ดูอีกครั้ง", 5000); wakeSession(); pollNow(); } },
  assemble: async () => {
    if (!(await Editor.send("assemble", {}))) return;
    toast("ยืนยันลำดับภาพแล้ว AI จะประกอบ MV ใหม่ให้ (ไม่ใช้เครดิต KIE)", 6000);
    wakeSession();
    Editor.close();
    pollNow();
  },
};
Editor.step = (by) => {
  const to = Editor.doc.shots[Editor.index() + by];
  if (to) Editor.select(to.id);
};
Editor.shift = (by) => {
  const to = Editor.index() + by;
  if (to >= 0 && to < Editor.doc.shots.length) Editor.edit({ type: "move", id: Editor.sel, to, keep: Editor.keep });
};
/* Arrow keys inside the tab bar move between tabs, not between shots. */
Editor.tabKey = (e) => {
  const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key], tabs = [...$("#edTabs").querySelectorAll("[data-tab]")];
  if (!by) return;
  e.preventDefault();
  const next = tabs[(tabs.indexOf(e.target) + by + tabs.length) % tabs.length];
  Editor.showTab(next.dataset.tab);
  next.focus();
};
document.addEventListener("click", (e) => {
  const tab = e.target.closest("#edTabs [data-tab]");
  if (tab) return Editor.showTab(tab.dataset.tab);
  const button = e.target.closest("#editor [data-do]");
  return button && !button.disabled ? EDITOR_DO[button.dataset.do]?.(button) : undefined;
});

const EDITOR_KEYS = {
  " ": () => Editor.player.toggle(),
  ArrowLeft: (e) => (e.altKey ? Editor.shift(-1) : Editor.step(-1)),
  ArrowRight: (e) => (e.altKey ? Editor.shift(1) : Editor.step(1)),
  l: () => Editor.shot() && Editor.edit({ type: "lock", ids: [Editor.sel], locked: !Editor.shot().locked }),
  s: () => Editor.splitHere(),
  z: (e) => (e.ctrlKey || e.metaKey) && EDITOR_DO[e.shiftKey ? "redo" : "undo"](),
  y: (e) => (e.ctrlKey || e.metaKey) && EDITOR_DO.redo(),
};
Editor.splitHere = () => {
  const frame = Editor.player.frame, s = Editor.doc.shots.find((x) => x.start < frame && frame < x.end);
  if (!s) return toast("เลื่อนเส้นเวลาไปอยู่กลางช็อตที่ต้องการแบ่งก่อน", 3500);
  return Editor.edit({ type: "split", id: s.id, frame });
};
document.addEventListener("keydown", (e) => {
  if (!Editor.on || !Editor.doc || document.querySelector(".modal.on")) return;
  if (Editor.tap && [" ", "Escape"].includes(e.key)) {
    e.preventDefault();
    if (e.repeat) return undefined;
    return e.key === " " ? Editor.tap() : Editor.tapEnd();
  }
  if (e.key === "Escape") return Editor.close();
  if (e.target.closest("#edTabs")) return Editor.tabKey(e);
  if (e.target.closest("input, textarea, select") || (e.key === " " && e.target.closest("button"))) return;
  const act = EDITOR_KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (!act || (/^[ls]$/i.test(e.key) && (e.ctrlKey || e.metaKey))) return;
  e.preventDefault();
  act(e);
});
