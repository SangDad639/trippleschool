/* Finished files: single clips, the release pack, the calendar around the release day, and the cut for other programs.
   Everything here is made on this computer; only the two pictures under "ภาพใหม่จาก AI" cost credits, after asking. */
"use strict";
(() => {
  const pane = $("#edExport");
  const SHAPES = [["9:16", "แนวตั้ง 9:16"], ["1:1", "จัตุรัส 1:1"], ["4:5", "ฟีด 4:5"], ["16:9", "แนวนอน 16:9"]];
  const CLIP_KINDS = ["clip", "canvas", "lyric", "visualizer", "review", "teaser"];
  const TEXTS = [["youtube", "คำบรรยาย YouTube", 6, 5000], ["short", "โพสต์สั้น", 3, 2200], ["tags", "แฮชแท็ก", 2, 500]];
  let owner = null, data = null, calendar = null, drawn = "", queue = Promise.resolve();
  const open = new Set(["pack"]), form = { shape: "9:16", fit: "crop", lyrics: true, picture: "", title: "" }, chosen = new Set();

  /* ---------- requests ---------- */
  async function load() {
    const id = Editor.id;
    const [got, days] = await Promise.all([api(Editor.path("release")), api(Editor.path("promo"))]);
    if (Editor.id !== id) return;
    if (owner !== id) {
      if (!Editor.doc.plan) { form.shape = got.aspect; open.add("picture").delete("pack"); }
      Object.assign(form, { from: null, to: null, picture: got.pictures[0]?.path || "", title: "" });
      chosen.clear();
      got.items.filter((i) => !i.ready).forEach((i) => chosen.add(i.id));
    }
    [owner, data, calendar] = [id, got, days];
    draw();
  }
  function save(changes) { // changes: (newest data) => fields
    const id = Editor.id;
    queue = queue.then(async () => {
      if (Editor.id !== id || owner !== id) return void Editor.dropped();
      if (!data) return;
      try { await post(Editor.path("release"), { rev: data.rev, changes: changes(data) }); } catch (e) { toast(e.message, 6000); }
      await load().catch((e) => toast(e.message, 6000));
    });
    return queue;
  }
  Editor.loaders.export = load;
  Editor.work.finished.push(() => Editor.reload(true));

  /* ---------- pieces ---------- */
  const button = (act, label, extra = "") => `<button class="btn btn-sm" data-act="${act}" ${extra}>${label}</button>`;
  const fold = (id, title, body) => `<details class="ed-fold" data-fold="${id}" ${open.has(id) ? "open" : ""}><summary>${title}</summary>${body}</details>`;
  const pick = (key, list) => `<div class="seg" role="group">${list.map(([v, n]) => `<button data-set="${key}" data-value="${v}" class="${form[key] === v ? "on" : ""}" aria-pressed="${form[key] === v}">${n}</button>`).join("")}</div>`;
  const busy = (off) => `data-busy="${off ? "off" : ""}" ${off || Editor.work.running() ? "disabled" : ""}`;

  function clips() {
    const [from, to] = [form.from ?? data.best[0]?.[0] ?? 0, form.to ?? data.best[0]?.[1] ?? data.total];
    return `${pick("shape", SHAPES)}
      <div class="ed-range"><label>ตั้งแต่วินาที<input class="field" id="exFrom" type="number" min="0" step="0.5" value="${from.toFixed(1)}"></label><label>ถึงวินาที<input class="field" id="exTo" type="number" min="1" step="0.5" value="${to.toFixed(1)}"></label></div>
      <div class="ed-acts">${data.best.map((b, i) => button("best", `ท่อนเด่น ${[15, 30][i]} วิ`, `data-n="${i}"`)).join("")}${button("all", "ทั้งเพลง")}${button("hear", "▶ ฟัง")}</div>
      ${pick("fit", [["crop", "ครอปตามตัวละคร"], ["blur", "เห็นเต็มภาพ ขอบเบลอ"]])}
      <label class="ed-check"><input type="checkbox" id="exWords" ${form.lyrics ? "checked" : ""}> ใส่เนื้อร้อง</label>
      <input class="field" id="exTitle" maxlength="80" value="${esc(form.title)}" placeholder="ข้อความตอนต้นคลิป (ไม่ใส่ก็ได้)" aria-label="ข้อความตอนต้นคลิป">
      <div class="ed-acts"><button class="btn btn-sm btn-y" data-act="clip" ${busy(data.film)}>ทำคลิปนี้</button><button class="btn btn-sm" data-act="canvas" ${busy(data.film)}>ทำลูปสั้นไม่มีเสียง</button></div>`;
  }
  function pictures() {
    if (!data.pictures.length) return '<p class="hint">งานนี้ยังไม่มีภาพฉากหรือภาพตัวละคร</p>';
    return `${Editor.doc.plan ? "" : pick("shape", SHAPES)}<p class="hint">ใช้ภาพที่มีอยู่แล้ว ไม่สร้างวิดีโอใหม่ ไม่ใช้เครดิต</p><div class="ed-chips">${data.pictures.map((p) => `<button class="ed-pic ${p.path === form.picture ? "on" : ""}" data-picture="${esc(p.path)}" aria-pressed="${p.path === form.picture}" aria-label="${esc(p.name)}"><img src="${esc(p.url)}" alt=""></button>`).join("")}</div>
      <div class="ed-acts"><button class="btn btn-sm" data-act="lyric" ${busy(!form.picture)}>ทำ Lyric Video</button><button class="btn btn-sm" data-act="visualizer" ${busy(!form.picture)}>ทำ Visualizer</button></div>${Editor.doc.plan ? `<span class="hint">ขนาดตามที่เลือกในหัวข้อตัดคลิป (${esc(form.shape)})</span>` : ""}`;
  }
  function pack() {
    return `<div class="ed-range"><label>ชื่อเพลง<input class="field" data-save="title" id="exSong" maxlength="80" value="${esc(data.title)}"></label><label>ศิลปิน<input class="field" data-save="artist" id="exArtist" maxlength="60" value="${esc(data.artist)}"></label></div>
      <label class="ed-day">วันปล่อยเพลง<input class="field" type="date" data-save="date" id="exDate" value="${esc(data.date)}"></label>
      <div class="ed-items">${data.items.map((i) => `<label class="ed-check"><input type="checkbox" data-item="${i.id}" ${chosen.has(i.id) ? "checked" : ""}><span><b>${esc(i.name)}</b> <small>${esc(i.what)}</small></span>${i.ready ? '<i class="ok">พร้อมแล้ว</i>' : ""}</label>`).join("")}</div>
      <div class="ed-acts"><button class="btn btn-sm btn-y" data-act="pack" ${busy(data.film)}>ทำไฟล์ที่เลือกและรวม ZIP</button><span class="hint">ทำในเครื่อง ไม่ใช้เครดิต</span></div>
      <div class="lbl">ภาพใหม่จาก AI ใช้เครดิต</div>${data.extras.map((x) => `<div class="ed-offer"><div><b>${esc(x.name)}</b><span>${x.credits === null ? "คิดราคาตามโมเดลภาพของงาน" : x.credits ? Editor.credits(x.credits) : "ไม่ใช้เครดิต KIE"}</span></div>${button("extra", "ให้ AI ทำ", `data-n="${x.id}"`)}</div>`).join("")}`;
  }

  function texts() {
    return `${TEXTS.map(([k, name, rows, max]) => `<label class="lbl" for="exText-${k}">${name}</label><textarea class="field" id="exText-${k}" data-text="${k}" rows="${rows}" maxlength="${max}">${esc(data.texts[k] || "")}</textarea>`).join("")}
      <div class="ed-acts">${button("captions", "ให้ AI เขียนให้ดีขึ้น")}<span class="hint">${data.own.length ? "แก้เองแล้ว" : "ร่างจากชื่อเพลงและเนื้อร้อง แก้ได้"}</span></div>`;
  }
  function dates() {
    if (!calendar.date) return '<p class="hint">เลือกวันปล่อยเพลงในชุดปล่อยเพลงก่อน ตารางก่อนและหลังวันปล่อยจะขึ้นให้</p>';
    const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("th-TH", { weekday: "short", day: "numeric", month: "short" });
    return `<div class="ed-days">${calendar.days.map((x) => `<div class="ed-dayrow ${x.done ? "done" : ""} ${x.id === "release" ? "main" : ""}"><label class="ed-check"><input type="checkbox" data-done="${x.id}" ${x.done ? "checked" : ""} aria-label="ทำแล้ว"><time>${day(x.date)} ${x.time}</time></label>
      <div><b>${esc(x.what)}</b><small>${esc(x.where)}</small>${x.missing.map((m) => `<small class="miss">ยังไม่มี ${esc(m.name)}</small>`).join("")}${x.late ? '<small class="miss">เลยวันแล้ว</small>' : ""}${x.film.length ? `<ol>${x.film.map((f) => `<li>${esc(f)}</li>`).join("")}</ol>` : ""}
      <input class="field" data-note="${x.id}" id="exNote-${x.id}" maxlength="1000" value="${esc(x.note)}" placeholder="โน้ต" aria-label="โน้ตของ ${esc(x.what)}"></div>
      <div class="ed-move">${button("sooner", "−1 วัน", `data-n="${x.id}" aria-label="เร็วขึ้นหนึ่งวัน"`)}${button("later", "+1 วัน", `data-n="${x.id}" aria-label="ช้าลงหนึ่งวัน"`)}</div></div>`).join("")}</div>
      <div class="ed-acts">${button("calendar", "บันทึกตารางเป็น CSV และ ICS")}<span class="hint">โปรแกรมไม่โพสต์แทนคุณ</span></div>`;
  }
  function review() {
    return `<p class="hint">วิดีโอขนาดเล็กที่มีเลขช็อตและเวลาอยู่บนภาพ ลูกค้าบอกจุดแก้ตามเลขได้ ไม่มีข้อมูลราคาและเครดิต</p><div class="ed-acts"><button class="btn btn-sm" data-act="review" ${busy(data.film)}>ทำไฟล์ตรวจงาน</button></div>`;
  }
  function other() {
    return `<p class="hint">จุดตัด การซ้อนภาพ และความเร็ว ในรูปแบบ FCP7 XML และ EDL ยังไม่ได้ทดสอบเปิดในโปรแกรมตัดต่อทุกตัว ลองเปิดดูก่อนใช้งานจริง</p><div class="ed-acts">${button("timeline", "ส่งออกไทม์ไลน์")}</div>`;
  }

  /* ---------- drawing ---------- */
  function draw() {
    if (Editor.tab !== "export" || !data || owner !== Editor.id || !Editor.doc) return;
    const film = data.film ? `<p class="ed-warn">${esc(data.film)}</p>` : "";
    const html = `<div data-work="release sub ${CLIP_KINDS.join(" ")}">${Editor.work.bar(["release", "sub", ...CLIP_KINDS])}</div>${film}
      ${Editor.doc.plan ? "" : fold("picture", "ทำวิดีโอของงานนี้", pictures())}${fold("pack", "ชุดปล่อยเพลง", pack())}${Editor.doc.plan || !data.film ? fold("clip", "ตัดคลิปสั้น", clips()) : ""}
      ${Editor.doc.plan ? fold("picture", "Lyric Video และ Visualizer", pictures()) : ""}
      ${fold("texts", "ข้อความโพสต์", texts())}${fold("days", "ตารางโปรโมต", dates())}${Editor.doc.plan ? fold("review", "ส่งให้ลูกค้าตรวจ", review()) + fold("other", "เปิดต่อในโปรแกรมตัดต่ออื่น", other()) : ""}
      ${fold("files", `ไฟล์ที่ทำแล้ว ${data.files.length}`, data.files.map(Editor.work.file).join("") || '<p class="hint">ยังไม่มีไฟล์</p>')}`;
    if ((html === drawn && pane.childElementCount) || Editor.unsaved(pane)) return;
    drawn = html;
    Editor.fill(pane, html);
  }
  Editor.parts.export = () => {
    if (Editor.tab !== "export" || (owner === Editor.id && data)) return;
    data = null;
    drawn = "";
    pane.innerHTML = '<p class="hint">กำลังโหลด…</p>';
  };

  /* ---------- actions ---------- */
  const range = () => ({ start: Math.max(0, +$("#exFrom").value || 0), end: Math.min(data.total, +$("#exTo").value || data.total) });
  const spot = (from, to) => { Object.assign(form, { from, to }); draw(); };
  const show = (files) => { data = { ...data, files: [...files, ...data.files.filter((f) => !files.some((n) => n.name === f.name))] }; open.add("files"); draw(); pane.querySelector("[data-fold=files]").scrollIntoView({ block: "nearest" }); };
  const move = (id, by) => save((now) => ({ moved: { [id]: (now.moved[id] || 0) + by } }));
  const ACT = {
    best: (b) => spot(...data.best[+b.dataset.n]), all: () => spot(0, data.total),
    hear: () => { Editor.player.seek(range().start * Editor.doc.fps); Editor.player.play(); },
    clip: () => Editor.work.start("clip", { shape: form.shape, fit: form.fit, lyrics: form.lyrics, title: form.title, fades: true, ...range() }),
    canvas: () => Editor.work.start("canvas", { fit: form.fit }),
    lyric: () => Editor.work.start("lyric", { shape: form.shape, picture: form.picture }),
    visualizer: () => Editor.work.start("visualizer", { shape: form.shape, picture: form.picture, title: data.title, lyrics: form.lyrics }),
    review: () => Editor.work.start("review"),
    teaser: async () => { await queue; return Editor.work.start("teaser"); },
    pack: () => (chosen.size ? Editor.work.start("release", { items: [...chosen] }) : toast("เลือกไฟล์ที่ต้องการก่อน", 3000)),
    extra: async (b) => {
      const x = data.extras.find((e) => e.id === b.dataset.n);
      if (!confirm(`ให้ AI ทำ${x.name} · ${x.credits === null ? "คิดราคาตามโมเดลภาพของงาน" : Editor.credits(x.credits)}`)) return;
      await post(Editor.path("release/extra"), { id: x.id, credits: x.credits, request: crypto.randomUUID() });
      toast("ส่งให้ AI แล้ว ภาพใหม่จะขึ้นในไฟล์ที่ทำแล้ว", 5000);
      wakeSession();
    },
    captions: async () => { await post(Editor.path("release/texts"), { request: crypto.randomUUID() }); toast("ส่งให้ AI แล้ว ข้อความใหม่จะขึ้นที่นี่", 5000); wakeSession(); },
    sooner: (b) => move(b.dataset.n, -1), later: (b) => move(b.dataset.n, 1),
    calendar: async () => show((await Editor.ask("promo/export", {})).files),
    timeline: async () => { const made = await Editor.ask("timeline/export", {}); show(made.files); made.notes.forEach((n) => toast(n, 6000)); },
  };
  pane.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b || b.disabled) return;
    try {
      if (d.act) await ACT[d.act](b);
      else if (d.set) { form[d.set] = d.value; draw(); }
      else if (d.picture) { form.picture = d.picture; draw(); }
    } catch (err) { toast(err.message, 6000); }
  });
  pane.addEventListener("change", (e) => {
    const el = e.target, d = el.dataset;
    const { value, checked } = el;
    if (d.save) save(() => ({ [d.save]: value }));
    else if (d.text) save(() => ({ texts: { [d.text]: value } }));
    else if (d.note) save(() => ({ notes: { [d.note]: value } }));
    else if (d.done) save((now) => ({ done: [...now.done.filter((x) => x !== d.done), ...(checked ? [d.done] : [])] }));
    else if (d.item) { if (el.checked) chosen.add(d.item); else chosen.delete(d.item); }
    else if (el.id === "exWords") form.lyrics = el.checked;
    else if (el.id === "exTitle") form.title = el.value.trim();
    else if (el.id === "exFrom") form.from = +el.value || 0;
    else if (el.id === "exTo") form.to = +el.value || data.total;
  });
  pane.addEventListener("focusout", () => setTimeout(draw)); // what had to wait while a field was being typed in
  pane.addEventListener("toggle", (e) => { const id = e.target.dataset.fold; if (id) open[e.target.open ? "add" : "delete"](id); }, true);
})();
