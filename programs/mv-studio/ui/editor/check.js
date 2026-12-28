/* AI Quality Control: what the computer measured, what the AI saw, and a way to the shot of every finding. Nothing is made
   again from here without its own price. Below it: another master of the song (tools/new_master.py). */
"use strict";
(() => {
  const pane = $("#edCheck");
  const LEVEL = { error: "ต้องแก้", warn: "ควรดู", info: "รู้ไว้" };
  const SOUNDS = ".mp3,.wav,.m4a,.flac,.aac,.ogg";
  let owner = null, data = null, master = null, drawn = "", sending = "";
  const leave = new Set(); // numbers of unsure parts whose old pictures are not wanted
  const clock = Editor.stamp;

  async function load() {
    const id = Editor.id;
    const [got, other] = await Promise.all([api(Editor.path("quality")), api(Editor.path("master"))]);
    if (Editor.id !== id) return;
    if (owner !== id || other.found?.key !== master?.key) leave.clear();
    [owner, data, master] = [id, got, other.found];
    draw();
  }

  /* ---------- the report ---------- */
  function report() {
    const busy = Editor.work.running() ? "disabled" : "";
    const start = `<div class="ed-acts"><button class="btn btn-sm btn-y" data-act="check" data-busy="" ${busy}>${data.at ? "ตรวจใหม่" : "ตรวจ MV ในเครื่อง"}</button>${data.at ? '<button class="btn btn-sm" data-act="look">ให้ AI ดูภาพ</button>' : ""}<span class="hint">ตรวจอย่างเดียว ไม่แก้และไม่สร้างใหม่เอง</span></div>`;
    if (!data.at) return `<h3>ตรวจคุณภาพ</h3><p class="hint">หาภาพเสีย ภาพกระตุก เสียงหาย ซับซ้อนกัน และช็อตร้องที่ไม่ตรงเพลง ใช้เวลาประมาณครึ่งหนึ่งของความยาวเพลง</p>${start}<div data-work="check">${Editor.work.bar(["check"])}</div>`;
    const left = data.items.filter((i) => !i.ignored), gone = data.items.filter((i) => i.ignored);
    return `<h3>ตรวจคุณภาพ</h3>${start}<div data-work="check">${Editor.work.bar(["check"])}</div>
      ${data.old ? '<p class="ed-warn">ผลนี้เป็นของไฟล์เก่า MV ถูกประกอบใหม่แล้ว ตรวจใหม่อีกครั้ง</p>' : ""}<p class="hint">${esc(data.film)} · ${esc(data.at.replace("T", " ").slice(0, 16))}</p>
      ${left.map(item).join("") || '<p class="hint">ไม่พบปัญหาในสิ่งที่ตรวจแล้ว</p>'}
      ${gone.length ? `<details class="ed-fold"><summary>ปล่อยผ่านแล้ว ${gone.length}</summary>${gone.map(item).join("")}</details>` : ""}
      <table class="ed-sum">${data.checks.map((c) => `<tr><td>${esc(c.name)}</td><td>${c.by === "app" ? "เครื่องตรวจแล้ว" : c.by === "ai" ? "AI ดูแล้ว" : '<span class="miss">ยังไม่ได้ตรวจ</span>'}</td></tr>`).join("")}</table>
      <details class="ed-fold"><summary>สิ่งที่โปรแกรมตรวจไม่ได้</summary><ul class="ed-cannot">${data.cannot.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></details>`;
  }
  function item(i) {
    const made = i.shot && Editor.shot(i.shot) && !["file", "subtitle"].includes(i.group);
    return `<div class="ed-find ${esc(i.level)}"><button data-at="${i.start}" data-shot="${esc(i.shot || "")}"><b>${clock(i.start)}</b><span>${esc(i.text)}</span><small>${LEVEL[i.level]} · ${i.by === "ai" ? "AI เห็น" : "เครื่องวัด"}</small></button>
      <div class="ed-acts">${made && !i.ignored ? `<button class="btn btn-sm" data-fix="${esc(i.shot)}">แก้ช็อตนี้</button>` : ""}${i.group === "subtitle" && !i.ignored ? '<button class="btn btn-sm" data-tabto="words">แก้เนื้อร้อง</button>' : ""}<button class="btn btn-sm" data-let="${esc(i.id)}" data-on="${i.ignored ? "" : "1"}">${i.ignored ? "เอากลับมา" : "ปล่อยผ่าน"}</button></div></div>`;
  }

  /* ---------- another master ---------- */
  function other() {
    if (!Editor.doc.plan) return "";
    const job = Editor.work.now(), done = job?.kind === "master" && job.state === "done" ? job.result?.job : "";
    return `<h3>เปลี่ยนเป็นเพลงเวอร์ชันใหม่</h3><p class="hint">เทียบเพลงใหม่กับเพลงเดิม แล้ววางภาพเดิมให้ตรงช่วงที่ตรงกัน ทำเป็นงานใหม่ งานเดิมไม่ถูกแก้</p>
      <div class="ed-acts"><label class="btn btn-sm">${sending || "เลือกไฟล์เพลงใหม่"}<input type="file" id="edMaster" accept="${SOUNDS}" hidden></label></div>
      <div data-work="compare master">${Editor.work.bar(["compare", "master"])}</div>
      ${done ? `<div class="ed-acts"><button class="btn btn-sm btn-y" data-goto="${esc(done)}">เปิดงานเพลงใหม่</button></div>` : ""}${master ? parts() : ""}`;
  }
  function parts() {
    const fps = Editor.doc.fps, at = (f) => clock(f / fps), usable = master.parts.some((p, n) => p.from !== null && !leave.has(n));
    const rows = master.parts.map((p, n) => {
      if (p.from === null) return `<div class="ed-part new"><b>${at(p.start)}–${at(p.end)}</b><span>ไม่มีในเพลงเดิม ต้องสร้างภาพใหม่ช่วงนี้</span></div>`;
      const shift = (p.start - p.from) / fps, where = Math.abs(shift) < 0.05 ? "ตำแหน่งเดิม" : `เลื่อน ${shift > 0 ? "+" : ""}${shift.toFixed(1)} วิ`;
      return `<div class="ed-part ${p.sure ? "" : "unsure"}"><b>${at(p.start)}–${at(p.end)}</b><span>${where} · ${p.shots} ช็อต · เหมือน ${Math.round(p.alike * 100)}%</span>
        ${p.sure ? "" : `<label class="ed-check"><input type="checkbox" data-leave="${n}" ${leave.has(n) ? "" : "checked"}> ไม่แน่ใจ ฟังแล้วใช้ภาพเดิม</label><button class="btn btn-sm" data-hear="${p.start / fps}">▶ ฟังเพลงใหม่</button>`}</div>`;
    }).join("");
    return `<div class="lbl">${esc(master.name)}</div>${rows}${master.lost.length ? `<p class="ed-warn">ช่วงของเพลงเดิมที่ไม่มีในเพลงใหม่ ${master.lost.map((p) => `${at(p.start)}–${at(p.end)}`).join(", ")}</p>` : ""}
      <audio id="edMasterSong" src="${esc(master.song)}" controls preload="none"></audio>
      ${usable ? `<div class="ed-acts"><button class="btn btn-sm btn-y" data-act="replace" data-busy="" ${Editor.work.running() ? "disabled" : ""}>วางภาพเดิมบนเพลงใหม่</button><span class="hint">ไม่ใช้เครดิต ช่วงที่ขาดจะบอกราคาก่อนสร้าง</span></div>` : '<p class="ed-warn">เพลงนี้ไม่ตรงกับเพลงเดิมพอที่จะใช้ภาพเดิมได้</p>'}`;
  }

  /* ---------- drawing and actions ---------- */
  function draw() {
    if (Editor.tab !== "check" || !data) return;
    const html = `<section>${report()}</section><section>${other()}</section>`;
    if (html === drawn && pane.childElementCount) return;
    drawn = html;
    Editor.fill(pane, html);
  }
  Editor.loaders.check = load;
  Editor.work.finished.push(() => Editor.reload(true));
  Editor.parts.check = () => {
    if (Editor.tab !== "check") return;
    if (owner === Editor.id && data) return draw();
    data = null;
    drawn = "";
    pane.innerHTML = '<p class="hint">กำลังโหลด…</p>';
  };
  const ACT = {
    check: () => Editor.work.start("check"),
    look: async () => {
      await post(Editor.path("quality/look"), { request: crypto.randomUUID() });
      toast("ส่งให้ AI แล้ว สิ่งที่เห็นจะขึ้นในรายการนี้ ไม่สร้างอะไรใหม่", 5000);
      wakeSession();
    },
    replace: () => Editor.work.start("master", { key: master.key, leave: [...leave] }),
  };
  function jump(second, shot) {
    if (shot && Editor.shot(shot)) Editor.select(shot, false);
    Editor.player.pause();
    Editor.player.seek(second * Editor.doc.fps);
  }
  pane.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b || b.disabled) return;
    try {
      if (d.act) await ACT[d.act]();
      else if (d.at) jump(+d.at, d.shot);
      else if (d.fix) { Editor.select(d.fix); Editor.showTab("shot"); $("#edNoteText")?.scrollIntoView({ block: "center" }); }
      else if (d.tabto) Editor.showTab(d.tabto);
      else if (d.let) { data = await Editor.ask("quality/ignore", { id: d.let, on: !!d.on }); draw(); }
      else if (d.hear) { const song = $("#edMasterSong"); song.currentTime = +d.hear; await song.play(); }
      else if (d.goto) { Editor.close(); openProject(d.goto); }
    } catch (err) { toast(err.message, 6000); }
  });
  pane.addEventListener("play", () => Editor.player.pause(), true); // one song at a time
  pane.addEventListener("change", async (e) => {
    const el = e.target;
    if (el.dataset.leave) return leave[el.checked ? "delete" : "add"](+el.dataset.leave);
    if (el.id !== "edMaster" || !el.files[0]) return undefined;
    const id = Editor.id;
    sending = "กำลังรับไฟล์…";
    draw();
    try {
      const song = (await upload(el.files[0])).url;
      sending = "";
      if (Editor.on && Editor.id === id) await Editor.work.start("compare", { song }); // never in the project opened meanwhile
    } catch (err) { toast(err.message, 6000); }
    sending = "";
    return draw();
  });
})();
