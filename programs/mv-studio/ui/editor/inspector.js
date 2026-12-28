/* The panel of the selected shot: words, people, recorded versions, and making a few seconds again. */
"use strict";
(() => {
  const side = $("#edShot");
  const CAST = [["chars", "นักแสดง"], ["location", "ฉาก"], ["props", "พร็อพ"]];
  const WHY = { no_take: "ยังไม่มีภาพของช็อตนี้", missing: "ไฟล์ภาพของช็อตนี้หาย เลือกเวอร์ชันอื่นหรือสร้างใหม่", short: "ภาพสั้นกว่าช่วงเพลงนี้ ย้ายจุดตัดหรือเลือกเวอร์ชันอื่น" };
  const UNIT = { todo: "รอ AI สร้าง", run: "กำลังสร้าง", done: "เสร็จแล้ว", error: "สร้างไม่สำเร็จ", cancelled: "ยกเลิกแล้ว" };
  const NOTHING = '<p class="hint">งานนี้ไม่มีช็อตวิดีโอ แก้เนื้อร้องได้ในแท็บเนื้อร้อง แล้วทำไฟล์ในแท็บส่งออก</p>';
  let drawn = "", offer = null, ordering = false; // offer: {project, rev, shot, start, end, options}
  const drafts = new Map(); // what was typed for a shot and not saved yet: {text, note, from, to, range}
  Editor.typing = () => side.contains(document.activeElement) && document.activeElement.matches("textarea, input:not([type=range])");

  const button = (act, label, extra = "") => `<button class="btn btn-sm" data-act="${act}" ${extra}>${label}</button>`;
  const seconds = (frames) => (frames / Editor.doc.fps).toFixed(2);

  /* ---------- what is typed stays with its shot ---------- */
  const place = (s) => `${Editor.id}/${s.id}`, range = (s) => `${s.start}-${s.end}`;
  const draft = (s) => drafts.get(place(s)) || {};
  const jot = (s, fields) => drafts.set(place(s), { ...draft(s), ...fields });
  const offered = (s) => (offer && offer.project === Editor.id && offer.rev === Editor.doc.rev && offer.shot === s.id ? offer : null);

  /* ---------- sections ---------- */
  function heading(s, i) {
    const state = s.plan ? "ยังไม่สร้าง" : { run: "กำลังสร้าง", error: "สร้างไม่สำเร็จ" }[s.state] || "";
    return `<div class="ed-sh"><h3>ช็อต ${i + 1}</h3><span>${Editor.clock(s.start)}–${Editor.clock(s.end)} · ${seconds(s.end - s.start)} วิ · ${esc(s.clip)}${state ? " · " + state : ""}</span></div>
      <div class="ed-acts">${button("lock", s.locked ? "🔒 ปลดล็อก" : "🔓 ล็อก", `aria-pressed="${s.locked}"`)}
        ${button("left", "‹ เลื่อนมาก่อน", `${i === 0 || s.locked ? "disabled" : ""}`)}${button("right", "เลื่อนไปหลัง ›", `${i === Editor.doc.shots.length - 1 || s.locked ? "disabled" : ""}`)}
        ${button("split", "แบ่งตรงเส้นเวลา", s.locked ? "disabled" : "")}${button("join", "รวมกับช็อตก่อนหน้า", canJoin(s, i) ? "" : "disabled")}
        ${s.plan ? button("still", s.still ? "เปลี่ยนกลับเป็นวิดีโอ" : "ใช้ภาพนิ่งเคลื่อนช้า", s.locked || (s.sung && !s.still) ? "disabled" : "") : ""}</div>
      ${s.still ? '<p class="hint">ช็อตนี้ใช้ภาพนิ่งแล้วเคลื่อนกล้องช้า ๆ ทำในเครื่อง ไม่ใช้เครดิตวิดีโอ</p>' : ""}`;
  }
  function canJoin(s, i) {
    const b = Editor.doc.shots[i - 1];
    return !!b && !b.locked && !s.locked && b.clip === s.clip && b.take === s.take && b.in + b.end - b.start === s.in;
  }
  function warnings(s) {
    const list = [!s.plan && s.problem && WHY[s.problem], s.sung && !s.sync && "ช็อตนี้มีคนร้อง และถูกย้ายจากเวลาเดิม ปากจะไม่ตรงกับเพลง ย้ายกลับ หรือสร้างช่วงนี้ใหม่",
      s.state === "error" && (s.error || "สร้างไม่สำเร็จ")].filter(Boolean);
    return list.map((t) => `<p class="ed-warn">${esc(t)}</p>`).join("");
  }
  function words(s) {
    return `<label class="lbl" for="edText">สิ่งที่เกิดขึ้นในช็อต</label>
      <textarea class="field" id="edText" rows="4" maxlength="4000" ${s.locked ? "disabled" : ""}>${esc(draft(s).text ?? s.text)}</textarea>
      <div class="ed-acts">${button("describe", "บันทึกข้อความ", canSave(s) ? "" : "disabled")}<span class="hint">${s.plan ? "ใช้ตอนสร้างคลิป" : "ภาพที่มีอยู่ไม่เปลี่ยน ใช้ตอนสร้างช็อตนี้ใหม่"}</span></div>`;
  }
  function canSave(s) {
    const { text } = draft(s);
    return !s.locked && !!text?.trim() && text !== s.text;
  }
  function people(s) {
    const locked = !s.plan || Editor.doc.shots.some((x) => x.clip === s.clip && x.locked);
    const groups = CAST.map(([key, label]) => {
      const names = Object.entries(Editor.doc.known[key]);
      if (!names.length) return "";
      const has = (name) => (key === "location" ? s.location === name : s[key].includes(name));
      const chips = names.filter(([name]) => s.plan || has(name)).map(([name, url]) =>
        `<button class="ed-chip ${has(name) ? "on" : ""}" data-cast="${key}" data-name="${esc(name)}" aria-pressed="${has(name)}" ${locked ? "disabled" : ""}><img src="${esc(url)}" alt="">${esc(name)}</button>`).join("");
      return chips && `<div class="lbl">${label}</div><div class="ed-chips">${chips}</div>`;
    }).join("");
    return groups && `<div class="ed-people">${groups}${s.plan ? '<span class="hint">ใช้กับทุกช็อตในคลิปเดียวกัน</span>' : ""}</div>`;
  }
  function versions(s) {
    const list = Object.entries(Editor.doc.takes).filter(([id, t]) => t.url && (t.clip === s.clip || (t.kind === "patch" && fits(t, s, id))));
    if (list.length < 2) return "";
    return `<div class="lbl">ภาพที่เคยสร้าง</div><div class="ed-takes">${list.map(([id, t]) =>
      `<button class="ed-take ${id === s.take ? "on" : ""}" data-take="${esc(id)}" aria-pressed="${id === s.take}" ${s.locked ? "disabled" : ""}>${t.kind === "patch" ? "สร้างเฉพาะช่วง" : "ครั้งที่ " + t.version}</button>`).join("")}</div>`;
  }
  function fits(t, s) {
    const first = t.head * Editor.doc.fps + s.start - t.start;
    return first >= 0 && first + s.end - s.start <= t.secs * Editor.doc.fps;
  }

  /* ---------- making a few seconds again ---------- */
  function reshoot(s) {
    if (s.plan) return "";
    const o = offered(s), typed = draft(s), own = typed.range === range(s) ? typed : {}; // times typed for another cut are of no use
    const field = (id, label, value) => `<label>${label}<input class="field" id="${id}" type="number" step="0.1" min="0" max="${Editor.doc.frames / Editor.doc.fps}" value="${esc(value)}"></label>`;
    return `<div class="ed-again"><div class="lbl">สร้างช่วงนี้ใหม่</div>
      <div class="ed-range">${field("edFrom", "ตั้งแต่วินาที", own.from ?? seconds(s.start))}${field("edTo", "ถึงวินาที", own.to ?? seconds(s.end))}</div>
      <textarea class="field" id="edNoteText" rows="2" maxlength="2000" placeholder="อยากให้เปลี่ยนอะไร เช่น ให้ยิ้มแล้วหันมามองกล้อง">${esc(typed.note ?? "")}</textarea>
      <div class="ed-acts">${button("price", "ดูราคา", ordering ? "disabled" : "")}</div>${o ? offers(o) : ""}</div>`;
  }
  const OFFER = {
    range: (o) => `เฉพาะช่วงนี้ ${seconds(o.end - o.start)} วิ`, pieces: (o) => `แบ่งเป็น ${o.windows.length} ช่วงต่อกัน`,
    shots: (o) => `ทั้งช็อตที่เกี่ยวข้อง ${seconds(o.end - o.start)} วิ`, clip: (o) => `ทั้งคลิป ${o.clips.join(", ")}`,
  };
  function offers(o) {
    return `<div class="ed-offers">${o.options.map((x, i) => `<div class="ed-offer ${x.ok ? "" : "off"}"><div><b>${esc(OFFER[x.key](x))}</b><span>${x.ok ? `คิดเงิน ${x.seconds} วิ รวมหัวท้ายคลิป` : esc(x.why)}</span></div>
      ${x.ok ? `<button class="btn btn-sm ${i ? "" : "btn-y"}" data-offer="${i}" ${ordering ? "disabled" : ""}>${x.key === "clip" ? "คัดลอกคำสั่ง" : "สร้าง"} · ${Editor.credits(x.credits)}</button>` : ""}</div>`).join("")}
      <span class="hint">กดแล้ว AI จะส่งสร้างตามราคานี้ · ภาพเดิมยังอยู่จนกว่าคุณจะกดใช้ภาพใหม่</span></div>`;
  }
  function orders() {
    const list = Editor.doc.units.filter((u) => u.state !== "cancelled" && !u.used);
    return list.length ? `<div class="lbl">ช่วงที่สั่งสร้างใหม่</div>${list.map(order).join("")}` : "";
  }
  function order(u) {
    const trying = Editor.trial?.id === u.id;
    const acts = u.take && u.state === "done"
      ? `<div class="seg" role="group" aria-label="เทียบภาพ"><button data-try="${u.id}" data-after="" class="${trying && !Editor.trial.after ? "on" : ""}">ก่อน</button><button data-try="${u.id}" data-after="1" class="${trying && Editor.trial.after ? "on" : ""}">หลัง</button></div>${button("use", "ใช้ภาพใหม่", `data-unit="${u.id}"`)}`
      : u.state === "todo" || (u.state === "error" && !u.unsure) ? button("cancel", "ยกเลิกคำสั่ง", `data-unit="${u.id}"`)
        : u.unsure ? button("giveup", "ตรวจแล้วไม่พบงานนี้", `data-unit="${u.id}"`) : "";
    return `<div class="ed-order ${esc(u.state)}"><div><b>${Editor.clock(u.start)}–${Editor.clock(u.end)}</b><span>${UNIT[u.state] || esc(u.state)} · ${Editor.credits(u.credits)}</span>${u.note ? `<span>“${esc(u.note)}”</span>` : ""}
      ${u.unsure ? '<span class="ed-warn">ส่งไปแล้วแต่ไม่ได้รับคำตอบ AI จะตรวจประวัติที่ KIE ก่อน ไม่ส่งซ้ำเอง</span>' : u.error ? `<span class="ed-warn">${esc(u.error)}</span>` : ""}</div><div class="ed-acts">${acts}</div></div>`;
  }

  /* ---------- drawing ---------- */
  function draw() {
    const s = Editor.shot();
    if (Editor.tab !== "shot") return;
    if (!s) { drawn = NOTHING; Editor.fill(side, NOTHING); return; }
    const html = heading(s, Editor.index()) + warnings(s) + words(s) + versions(s) + people(s) + Editor.lookBox(s) + reshoot(s) + orders();
    if (html === drawn) return;
    const keep = Editor.typing() && side.dataset.shot === place(s) ? { id: document.activeElement.id, value: document.activeElement.value, at: document.activeElement.selectionStart } : null;
    drawn = html;
    Editor.fill(side, html, () => {
      side.dataset.shot = place(s);
      const field = keep && document.getElementById(keep.id);
      if (!field) return;
      field.value = keep.value;
      field.focus();
      if (field.tagName === "TEXTAREA") field.setSelectionRange(keep.at, keep.at);
    });
  }
  Editor.parts.inspector = draw;
  const redraw = () => { drawn = ""; draw(); };
  function typed(e) {
    const s = Editor.shot(), { id, value } = e.target;
    if (!s) return;
    if (id === "edText") {
      jot(s, { text: value });
      side.querySelector('[data-act="describe"]').disabled = !canSave(s);
    } else if (id === "edNoteText") jot(s, { note: value });
    else if (id === "edFrom" || id === "edTo") {
      jot(s, { from: $("#edFrom").value, to: $("#edTo").value, range: range(s) });
      offer = null; // that price was for other seconds
      side.querySelector(".ed-offers")?.remove();
    }
  }

  /* ---------- actions ---------- */
  const at = (id) => Math.round(parseFloat($(id).value) * Editor.doc.fps);
  const ACT = {
    lock: (s) => Editor.edit({ type: "lock", ids: [s.id], locked: !s.locked }),
    left: () => Editor.shift(-1),
    right: () => Editor.shift(1),
    split: () => Editor.splitHere(),
    still: (s) => Editor.edit({ type: "still", id: s.id, on: !s.still }),
    join: (s) => { Editor.sel = Editor.doc.shots[Editor.index() - 1].id; return Editor.edit({ type: "join", id: s.id }); },
    describe: async (s) => {
      const text = $("#edText").value, key = place(s);
      if (!(await Editor.edit({ type: "describe", id: s.id, text })) || drafts.get(key)?.text !== text) return;
      drafts.set(key, { ...drafts.get(key), text: undefined });
      redraw();
    },
    price: async (s) => {
      const ask = { project: Editor.id, rev: Editor.doc.rev, shot: s.id, start: at("#edFrom"), end: at("#edTo") }, before = range(s) + $("#edFrom").value + $("#edTo").value;
      try {
        const got = await Editor.ask(`reshoot?start=${ask.start}&end=${ask.end}`);
        if (Editor.sel === s.id && range(s) + $("#edFrom")?.value + $("#edTo")?.value !== before) return; // other seconds were typed meanwhile
        offer = { ...ask, ...got };
        redraw();
      } catch (e) { toast(e.message, 5000); }
    },
    use: (s, b) => { Editor.trial = null; return Editor.edit({ type: "patch", unit: b.dataset.unit }); },
    cancel: (s, b) => Editor.send("reshoot/cancel", { id: b.dataset.unit }),
    giveup: (s, b) => confirm("เปิดประวัติที่ kie.ai/logs แล้วไม่พบงานของช่วงนี้ใช่ไหม\nกดตกลงเพื่อยกเลิกคำสั่งและคืนเครดิตที่จองไว้ในงบ")
      && Editor.send("reshoot/cancel", { id: b.dataset.unit, checked: true }),
  };
  async function accept(s, o) {
    const note = $("#edNoteText").value;
    if (o.key === "clip") return copyCmd(`แก้คลิป ${o.clips.join(", ")}: ${note}`);
    ordering = true; // one press is one order
    redraw();
    let sent = 0;
    const each = o.credits / o.seconds, key = place(s);
    for (const w of o.windows) {
      if (!(await Editor.send("reshoot", { start: w.start, end: w.end, note, credits: w.seconds * each }))) break;
      sent += 1;
    }
    [ordering, offer] = [false, null];
    if (sent === o.windows.length) drafts.delete(key);
    redraw();
    if (!sent) return undefined;
    wakeSession();
    return toast(sent === o.windows.length ? "ส่งให้ AI แล้ว เสร็จแล้วจะขึ้นให้เทียบก่อนและหลังตรงนี้" : `สั่งได้ ${sent} จาก ${o.windows.length} ช่วง ดูราคาของช่วงที่เหลืออีกครั้ง`, 6000);
  }
  function compare(id, after) {
    Editor.trial = { id, after };
    const u = Editor.doc.units.find((x) => x.id === id);
    redraw();
    Editor.player.seek(Math.max(0, u.start - Editor.doc.fps));
    Editor.player.play();
  }
  function recast(s, key, name) {
    if (key === "location") return Editor.edit({ type: "cast", id: s.id, location: s.location === name ? "" : name });
    return Editor.edit({ type: "cast", id: s.id, [key]: s[key].includes(name) ? s[key].filter((n) => n !== name) : [...s[key], name] });
  }
  side.addEventListener("click", (e) => {
    const b = e.target.closest("button"), s = Editor.shot();
    if (!b || !s || b.disabled) return;
    const d = b.dataset;
    if (d.act) ACT[d.act](s, b);
    else if (d.offer) { if (offered(s) && !ordering) accept(s, offer.options[+d.offer]); }
    else if (d.take && d.take !== s.take) Editor.edit({ type: "use_take", id: s.id, take: d.take });
    else if (d.cast) recast(s, d.cast, d.name);
    else if (d.try) compare(d.try, !!d.after);
  });
  side.addEventListener("input", typed);
})();
