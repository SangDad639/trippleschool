/* What the new project makes: a story MV or one of the other outputs (tools/modes.py), with the settings of that kind.
   index.html asks Wizard.output() for the choice; the price table, the job and the summary follow it. */
"use strict";
(() => {
  const box = $("#outputCard");
  let kinds = [], chosen = "story", picture = null, sending = false, shapeBefore = 0;
  const values = {}; // mode id -> {setting: value}
  const mode = () => kinds.find((m) => m.id === chosen);
  const setting = (m, key) => values[m.id]?.[key] ?? m.settings[key].options[0][0];

  Wizard.sending = () => sending;
  Wizard.output = () => {
    const m = mode();
    if (!m) return { id: "story", kind: "video", name: "", settings: {}, picture: null };
    return { id: m.id, kind: m.kind, name: m.name, settings: Object.fromEntries(Object.keys(m.settings).map((k) => [k, setting(m, k)])), picture: m.kind === "pictures" ? picture : null };
  };
  Wizard.forgetOutput = () => { choose("story"); picture = null; draw(); };

  function draw() {
    const m = mode();
    if (!m) return;
    const options = Object.entries(m.settings).map(([key, s]) => `<div><span class="lbl">${esc(s.label)}</span><div class="seg" role="group" aria-label="${esc(s.label)}">${s.options.map(([v, name]) =>
      `<button data-setting="${key}" data-value="${esc(v)}" class="${setting(m, key) === v ? "on" : ""}" aria-pressed="${setting(m, key) === v}">${esc(name)}</button>`).join("")}</div></div>`).join("");
    box.innerHTML = `<h3>ประเภทผลงาน</h3><div class="out-kinds">${kinds.map((k) => `<button class="opt ${k.id === chosen ? "on" : ""}" data-kind="${k.id}" aria-pressed="${k.id === chosen}"><span class="tx"><b>${esc(k.name)}</b><span title="${esc(k.what)}">${esc(k.what)}</span></span></button>`).join("")}</div>
      ${options || m.kind === "pictures" ? `<div class="out-set">${options}${m.kind === "pictures" ? background() : ""}</div>` : ""}`;
    document.body.classList.toggle("pictures", m.kind === "pictures");
    renderEstimate();
  }
  function background() {
    return `<div><span class="lbl">รูปพื้นหลัง</span><div class="row">${picture ? `<img class="out-pic" src="${esc(picture)}" alt="รูปพื้นหลังที่เลือก"><button class="btn btn-sm" data-nopic>เอาออก</button>` : `<label class="btn btn-sm">${sending ? "กำลังรับรูป…" : "ใช้รูปของฉัน"}<input type="file" id="outPic" accept="image/jpeg,image/png,image/webp" hidden></label><span class="hint">ไม่ใส่รูป AI จะทำให้ 1 ภาพ</span>`}</div></div>`;
  }
  /* a short clip is upright; going back to another kind brings the old shape back */
  function choose(id) {
    const upright = (kind) => kind === "short", shapes = [...document.querySelectorAll('.seg[data-k="aspect"] button')], on = shapes.findIndex((b) => b.classList.contains("on"));
    if (upright(id) && !upright(chosen)) { shapeBefore = on; shapes[1].click(); } else if (upright(chosen) && !upright(id) && on === 1) shapes[shapeBefore].click();
    chosen = id;
  }
  box.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b) return;
    if (d.kind) choose(d.kind);
    else if (d.setting) values[chosen] = { ...values[chosen], [d.setting]: mode().settings[d.setting].options.find(([v]) => String(v) === d.value)[0] };
    else if ("nopic" in d) picture = null;
    else return;
    draw();
  });
  box.addEventListener("change", async (e) => {
    const file = e.target.id === "outPic" && e.target.files[0];
    if (!file) return;
    sending = true;
    draw();
    try { picture = (await upload(file)).url; } catch (err) { toast(err.message, 5000); }
    sending = false;
    draw();
  });
  api("/api/modes").then((r) => { kinds = r.modes.filter((m) => m.id === "story"); draw(); }).catch((e) => { box.innerHTML = `<p class="hint">โหลดประเภทผลงานไม่ได้ (${esc(e.message)}) งานใหม่จะเป็น MV เล่าเรื่อง</p>`; });
})();
