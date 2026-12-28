/* Thai Lyric Studio: the words on the song, their times, how the letters look. The server keeps them (tools/lyric_edit.py)
   and checks spelling and reading time; tapping along with the song sets the times. */
"use strict";
(() => {
  const pane = $("#edWords");
  const PLACES = [["bottom", "ล่าง"], ["middle", "กลาง"], ["top", "บน"]];
  const LEAD_S = 1.5, LATE_S = 0.08, // a finger comes a little after the ear
    NEW_LINE_S = 3, SAME_NOTE = "ท่อนนี้ร้องซ้ำ";
  let owner = null, data = null, sel = null, queue = Promise.resolve(), look = "", paste = null, taps = null, drawn = "";
  const line = (id = sel) => data?.lines.find((x) => x.id === id) || null;
  const now = () => Editor.player.frame / Editor.doc.fps;

  /* ---------- requests: one after another, each on the newest version ---------- */
  async function load() {
    const id = Editor.id;
    const got = await api(Editor.path("lyrics"));
    if (Editor.id !== id) return;
    if (owner !== id) { sel = paste = null; look = ""; }
    owner = id;
    take(got);
  }
  function take(got) {
    data = got;
    if (!line()) sel = null;
    draw();
  }
  function send(tail, body) {
    const id = Editor.id;
    queue = queue.then(async () => {
      if (Editor.id !== id || owner !== id) return void Editor.dropped();
      if (!data) return;
      try {
        const got = await post(Editor.path(tail), { ...body(data), rev: data.rev });
        if (Editor.id !== id) return; // saved, and another project is on screen now
        take(got);
        Editor.refresh();
      } catch (e) {
        toast(e.message, 6000);
        if (Editor.id === id) await load().catch(() => { /* the message above already says it */ });
      }
    });
    return queue;
  }
  const keep = (d) => ({ lines: d.lines, style: d.style, names: d.names });
  const save = (fn) => send("lyrics", (d) => ({ ...keep(d), ...fn(d) }));
  const change = (id, fields) => save((d) => ({ lines: d.lines.map((x) => (x.id === id ? { ...x, ...fields(x) } : x)) }));
  const moved = (x, start) => ({ ...x, start, end: start + x.end - x.start, words: x.words.map((w) => ({ ...w, start: w.start + start - x.start, end: w.end + start - x.start })) });

  /* ---------- the list ---------- */
  const button = (act, label, extra = "") => `<button class="btn btn-sm" data-act="${act}" ${extra}>${label}</button>`;
  function row(x) {
    const wrong = data.checks.filter((c) => c.id === x.id), on = x.id === sel;
    return `<div class="ed-line ${on ? "on" : ""}"><button class="ed-line-main" data-line="${esc(x.id)}" aria-expanded="${on}"><time>${Editor.stamp(x.start)}</time><span>${esc(x.text)}</span>
      ${wrong.length ? `<i title="${esc(wrong.map((c) => c.text).join(" · "))}">⚠</i>` : ""}</button>${on ? details(x, wrong) : ""}</div>`;
  }
  function details(x, wrong) {
    const twins = data.lines.filter((o) => o.id !== x.id && o.text === x.text).length;
    return `<div class="ed-line-edit"><textarea class="field" id="edLineText" rows="2" maxlength="300" aria-label="เนื้อบรรทัดนี้">${esc(x.text)}</textarea>
      ${twins ? `<label class="ed-check"><input type="checkbox" id="edTwins" checked> ${SAME_NOTE} แก้อีก ${twins} บรรทัดที่เหมือนกันด้วย</label>` : ""}
      ${wrong.map((c) => `<p class="ed-warn">${esc(c.text)}</p>`).join("")}
      <div class="ed-range"><label>เริ่ม (วินาที)<input class="field" id="edLineStart" type="number" step="0.05" min="0" value="${x.start.toFixed(2)}"></label>
        <label>จบ (วินาที)<input class="field" id="edLineEnd" type="number" step="0.05" min="0" value="${x.end.toFixed(2)}"></label></div>
      <div class="ed-acts">${button("start", "เริ่มที่เส้นเวลา")}${button("end", "จบที่เส้นเวลา")}${button("hear", "▶ ฟัง")}${button("words", "เคาะทีละคำ")}${button("remove", "ลบบรรทัด")}</div>
      <span class="hint">${x.words.length ? `มีเวลาแยก ${x.words.length} คำ คาราโอเกะจะวิ่งตามคำร้อง` : "ยังไม่มีเวลาแยกคำ คาราโอเกะจะวิ่งเท่ากันทั้งบรรทัด"}</span>
      <input class="field" id="edLineSub" maxlength="300" value="${esc(x.sub || "")}" placeholder="บรรทัดที่สอง เช่น คำแปล (ไม่ใส่ก็ได้)" aria-label="บรรทัดที่สอง"></div>`;
  }
  function list() {
    const { lines, checks } = data;
    return `<div class="ed-acts">${button("tap", "เคาะเวลาทั้งเพลง", lines.length ? "" : "disabled")}${button("paste", "วางเนื้อต้นฉบับ")}${button("undo", "↶ ย้อนเนื้อร้อง", data.canUndo ? "" : "disabled")}</div>
      ${paste ? pasteBox() : ""}${checks.length ? `<p class="ed-warn">มี ${new Set(checks.map((c) => c.id)).size} บรรทัดที่ควรดู (เครื่องหมาย ⚠)</p>` : lines.length ? '<p class="hint">ไม่พบสระหรือวรรณยุกต์ซ้อน เวลาไม่ทับกัน และอ่านทันทุกบรรทัด</p>' : '<p class="hint">ยังไม่มีเนื้อร้องที่ถอดไว้ วางเนื้อแล้วเคาะเวลาได้</p>'}
      <div class="ed-lines-list">${lines.map(row).join("")}</div><div class="ed-acts">${button("add", "+ เพิ่มบรรทัดที่เส้นเวลา")}</div>`;
  }
  function pasteBox() {
    const found = paste.found;
    return `<div class="ed-box"><label class="lbl" for="edPaste">เนื้อเพลงต้นฉบับ บรรทัดละวรรค</label><textarea class="field" id="edPaste" rows="6" maxlength="20000">${esc(paste.text)}</textarea>
      ${found ? `<p class="hint">จะแก้ ${found.changed} บรรทัด เวลาเดิมยังอยู่${found.missing.length ? ` · หาเวลาไม่เจอ ${found.missing.length} บรรทัด` : ""}</p>${found.missing.map((t) => `<p class="ed-warn">${esc(t)}</p>`).join("")}` : ""}
      <div class="ed-acts">${button("match", "เทียบกับที่ร้อง")}${found ? button("accept", "ใช้เนื้อนี้") : ""}${data.lines.length ? "" : button("fresh", "ใช้เนื้อนี้แล้วเคาะเวลาเอง")}${button("nopaste", "ปิด")}</div></div>`;
  }

  /* ---------- letters, names, files ---------- */
  function letters() {
    const s = data.style;
    return `<h3>รูปแบบตัวหนังสือ</h3><div class="seg">${data.presets.map((p) => `<button data-preset="${p.id}" class="${p.id === s.preset ? "on" : ""}" aria-pressed="${p.id === s.preset}">${esc(p.name)}</button>`).join("")}</div>
      <div class="ed-sliders"><label>ขนาด<input type="range" id="edSize" min="60" max="160" step="5" value="${Math.round(s.size * 100)}"></label>
        <label>สีเน้น<input type="color" id="edAccent" value="${s.accent || "#ffb020"}"></label></div>
      <div class="ed-acts"><div class="seg" role="group" aria-label="ตำแหน่ง">${PLACES.map(([k, n]) => `<button data-place="${k}" class="${k === s.place ? "on" : ""}" aria-pressed="${k === s.place}">${n}</button>`).join("")}</div>${button("look", "ดูตัวอย่างที่เส้นเวลา")}</div>
      ${look ? `<img class="ed-look" src="${look}" alt="ตัวอย่างตัวหนังสือบนภาพ">` : ""}`;
  }
  function names() {
    return `<h3>ชื่อและคำที่ห้ามสะกดผิด</h3><div class="ed-chips">${data.names.map((n) => `<button class="ed-take on" data-name="${esc(n)}" aria-label="ลบ ${esc(n)}">${esc(n)} ✕</button>`).join("")}</div>
      <div class="ed-inline"><input class="field" id="edName1" maxlength="60" placeholder="เช่น ชื่อคน ชื่อเมือง" aria-label="คำที่ล็อกการสะกด">${button("name", "ล็อกคำนี้")}</div>`;
  }
  function files() {
    const film = Editor.doc.plan && Editor.doc.state === "done";
    return `<h3>ไฟล์</h3><div class="ed-acts">${film ? '<button class="btn btn-sm btn-y" data-act="film" data-busy="">ทำ MV พร้อมเนื้อร้อง</button>' : ""}${button("files", "ไฟล์ซับ SRT LRC ASS")}</div>
      <div data-work="sub">${Editor.work.bar(["sub"])}</div><div id="edWordFiles"></div>`;
  }

  /* ---------- tapping: the song plays and every tap is a time ---------- */
  const pieces = (text) => {
    if (!("Segmenter" in Intl)) return text.match(/\S+\s*/g) || [];
    const out = [];
    for (const { segment, isWordLike } of new Intl.Segmenter("th", { granularity: "word" }).segment(text)) {
      if (isWordLike || !out.length) out.push(segment); else out[out.length - 1] += segment;
    }
    return out;
  };
  function tapBox() {
    const next = taps.items[taps.at];
    return `<div class="ed-tap"><p>${taps.words ? "เคาะเมื่อเริ่มร้องแต่ละคำ" : "เคาะเมื่อเริ่มร้องแต่ละบรรทัด"}</p><b>${next ? esc(next) : "ครบแล้ว รอบันทึก"}</b>
      <span class="hint">${taps.at} / ${taps.items.length}${taps.items[taps.at + 1] ? ` · ต่อไป ${esc(taps.items[taps.at + 1])}` : ""}</span>
      <button class="btn btn-y" data-act="hit">เคาะ (Space)</button><div class="ed-acts">${button("done", "บันทึกเวลา", taps.at ? "" : "disabled")}${button("cancel", "ยกเลิก")}</div></div>`;
  }
  function tapping(state, from) {
    taps = { ...state, at: 0, times: [] };
    Editor.tap = hit;
    Editor.tapEnd = () => { Editor.tap = Editor.tapEnd = taps = null; Editor.player.pause(); draw(); };
    Editor.player.seek(Math.max(0, from - LEAD_S) * Editor.doc.fps);
    Editor.player.play();
    draw();
  }
  function hit() {
    if (!taps || taps.at >= taps.items.length) return;
    taps.times.push(Math.max(0, $("#edSong").currentTime - LATE_S));
    taps.at += 1;
    if (taps.at === taps.items.length) finish(); else draw();
  }
  function finish() {
    const { times, ids, words, items } = taps;
    Editor.tapEnd();
    if (words) return change(words, (x) => wordTimes(x, items, times));
    return save((d) => {
      const at = Object.fromEntries(ids.slice(0, times.length).map((id, i) => [id, times[i]]));
      const lines = d.lines.map((x) => (at[x.id] === undefined ? x : moved(x, at[x.id])));
      return { lines: lines.map((x, i) => (at[x.id] !== undefined && lines[i + 1]?.start > x.start && lines[i + 1].start < x.end ? { ...x, end: lines[i + 1].start, words: [] } : x)) };
    });
  }
  function wordTimes(x, items, times) {
    const end = Math.max(x.end, times[times.length - 1] + 0.3), rest = items.slice(times.length).join("");
    const words = times.map((t, i) => ({ text: items[i] + (i === times.length - 1 ? rest : ""), start: t, end: times[i + 1] ?? end }));
    return { start: times[0], end, words };
  }

  /* ---------- drawing and actions ---------- */
  function draw() {
    if (Editor.tab !== "words" || !data || owner !== Editor.id || !Editor.doc) return;
    const html = taps ? tapBox() : `<section>${list()}</section><section>${letters()}</section><section>${names()}</section><section>${files()}</section>`;
    if ((html === drawn && pane.childElementCount) || Editor.unsaved(pane)) return;
    drawn = html;
    Editor.fill(pane, html);
  }
  Editor.loaders.words = load;
  Editor.parts.words = () => {
    if (Editor.tab !== "words") return;
    if (owner !== Editor.id) { data = null; drawn = ""; pane.innerHTML = '<p class="hint">กำลังโหลดเนื้อร้อง…</p>'; }
    else draw();
  };
  const style = (fields) => { look = ""; return save((d) => ({ style: { ...d.style, ...fields } })); };
  const ACT = {
    tap: () => { const from = line() ? data.lines.indexOf(line()) : 0, rest = data.lines.slice(from); tapping({ items: rest.map((x) => x.text), ids: rest.map((x) => x.id) }, rest[0].start); },
    words: () => tapping({ items: pieces(line().text), words: sel }, line().start),
    hit, done: finish, cancel: () => Editor.tapEnd(),
    undo: () => send("lyrics/undo", () => ({})),
    start: () => { const t = now(); return change(sel, (x) => moved(x, t)); },
    end: () => { const t = now(); return change(sel, () => ({ end: t })); },
    hear: () => { Editor.player.seek(line().start * Editor.doc.fps); Editor.player.play(); },
    remove: () => { const id = sel; return save((d) => ({ lines: d.lines.filter((x) => x.id !== id) })); },
    add: () => { const id = `n${crypto.randomUUID().slice(0, 8)}`; sel = id; return save((d) => ({ lines: [...d.lines, { id, start: now(), end: Math.min(now() + NEW_LINE_S, data.total), text: "เนื้อใหม่", words: [] }] })); },
    paste: () => { paste = { text: "" }; draw(); $("#edPaste").focus(); },
    nopaste: () => { paste = null; draw(); },
    match: async () => {
      const text = $("#edPaste").value, found = await Editor.ask("lyrics/original", { text });
      const before = Object.fromEntries(data.lines.map((x) => [x.id, x.text]));
      paste = { text, found: { ...found, changed: found.lines.filter((x) => before[x.id] !== x.text).length } };
      draw();
    },
    accept: () => { const { lines } = paste.found; paste = null; return save(() => ({ lines })); },
    fresh: () => {
      const rows = $("#edPaste").value.split("\n").map((t) => t.trim()).filter((t) => t && !/^\[.*\]$/.test(t));
      if (!rows.length) return toast("วางเนื้อเพลงก่อน", 3000);
      const each = Math.min(4, data.total / rows.length);
      paste = null;
      return save(() => ({ lines: rows.map((text, i) => ({ id: `p${String(i + 1).padStart(3, "0")}`, start: i * each, end: (i + 1) * each, text, words: [] })) }));
    },
    look: async () => { look = (await Editor.ask("lyrics/look", { style: data.style, at: now(), vertical: false })).image; draw(); },
    name: () => { const v = $("#edName1").value.trim(); if (v) { $("#edName1").value = ""; save((d) => ({ names: [...d.names, v] })); } },
    film: () => Editor.work.start("sub"),
    files: async () => { $("#edWordFiles").innerHTML = (await Editor.ask("lyrics/export", {})).files.map(Editor.work.file).join(""); },
  };
  pane.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b || b.disabled) return;
    try {
      if (d.act) await ACT[d.act]();
      else if (d.line) { sel = sel === d.line ? null : d.line; draw(); if (sel && !Editor.player.playing) Editor.player.seek(line().start * Editor.doc.fps); }
      else if (d.preset) await style({ preset: d.preset, accent: "" });
      else if (d.place) await style({ place: d.place });
      else if (d.name) await save((x) => ({ names: x.names.filter((n) => n !== d.name) }));
    } catch (err) { toast(err.message, 6000); }
  });
  const FIELD = {
    edLineText: (v) => {
      const id = sel, old = line().text, all = $("#edTwins")?.checked;
      if (!v.trim()) return toast("ถ้าไม่ต้องการบรรทัดนี้ให้กดลบบรรทัด", 3500);
      return save((d) => ({ lines: d.lines.map((x) => (x.id === id || (all && x.text === old) ? { ...x, text: v } : x)) }));
    },
    edLineStart: (v) => change(sel, (x) => moved(x, Math.max(0, +v || 0))),
    edLineEnd: (v) => change(sel, () => ({ end: +v || 0 })),
    edLineSub: (v) => change(sel, () => ({ sub: v })),
    edSize: (v) => style({ size: +v / 100 }),
    edAccent: (v) => style({ accent: v }),
  };
  pane.addEventListener("change", (e) => FIELD[e.target.id]?.(e.target.value));
  pane.addEventListener("focusout", () => setTimeout(draw)); // what had to wait while a field was being typed in
  pane.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.id === "edName1") ACT.name(); });
  pane.addEventListener("input", (e) => { if (e.target.id === "edPaste") paste.text = e.target.value; });
})();
