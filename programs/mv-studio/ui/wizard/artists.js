/* AI Artist Studio: singers and bands kept for the next song (tools/artists.py). A project takes a copy of the profile, so
   changing or removing a profile here never changes an earlier song. */
"use strict";
(() => {
  const list = $("#artistList"), using = $("#artistUse");
  const MEMBER = { name: "", role: "", sings: false, face: null, hair: "", body: "", personality: "", outfits: [] };
  const blank = () => ({ kind: "solo", name: "", members: [{ ...MEMBER, sings: true }], colors: [], music: "", note: "" });
  let all = [], draft = null, used = null, saving = false; // used: {id, name, members, outfits: {member: outfit name}}

  Wizard.artist = () => (used ? { id: used.id, outfits: used.outfits } : null);
  Wizard.forgetArtist = () => { used = null; drawUse(); };
  async function load() {
    all = (await api("/api/artists")).artists;
    if (used && !all.some((a) => a.id === used.id)) used = null;
    drawUse();
    draw();
  }
  Wizard.openArtists = () => { draft = null; openModal("artistModal"); draw(); load().catch((e) => toast(e.message, 5000)); };

  /* ---------- on the cast page ---------- */
  function drawUse() {
    using.hidden = !used;
    if (!used) return;
    const dressed = used.members.filter((m) => m.outfits.length > 1);
    using.innerHTML = `<b>ใช้โปรไฟล์ ${esc(used.name)}</b>${dressed.map((m) => `<label>${esc(m.name)} ใส่ <select class="field" data-wear="${esc(m.name)}">${m.outfits.map((o) => `<option ${used.outfits[m.name] === o.name ? "selected" : ""}>${esc(o.name)}</option>`).join("")}</select></label>`).join("")}
      <span class="hint">แก้โปรไฟล์ทีหลังไม่กระทบงานนี้</span><button class="btn btn-sm" data-stop>เลิกใช้โปรไฟล์</button>`;
  }
  using.addEventListener("click", (e) => { if (e.target.closest("[data-stop]")) Wizard.forgetArtist(); });
  using.addEventListener("change", (e) => {
    const name = e.target.dataset.wear;
    if (!name) return;
    used = { ...used, outfits: { ...used.outfits, [name]: e.target.value } };
    const who = state.cast.find((c) => c.name === name);
    if (who) { who.outfit = used.members.find((m) => m.name === name).outfits.find((o) => o.name === e.target.value).img; renderCast(); }
  });
  function start(a) {
    used = { id: a.id, name: a.name, members: a.members, outfits: Object.fromEntries(a.members.filter((m) => m.outfits.length).map((m) => [m.name, m.outfits[0].name])) };
    state.cast = a.members.map((m) => ({ ...blankWho(), name: m.name, sings: m.sings, face: m.face, outfit: m.outfits[0]?.img || null,
      look: [m.role, m.hair, m.body, m.personality].filter(Boolean).join(" · ") }));
    renderCast();
    drawUse();
    renderEstimate();
    closeModal("artistModal");
    toast(`ใช้ ${a.name} กับเพลงนี้แล้ว`, 3000);
  }

  /* ---------- the list ---------- */
  const face = (m) => m.face || m.outfits[0]?.img;
  function card(a) {
    const songs = a.songs.slice(0, 4).map((s) => `<button class="link" data-song="${esc(s.id)}">${esc(s.title)}</button>`).join(" · ");
    return `<article class="artist"><div class="artist-pics">${a.members.map((m) => (face(m) ? `<img src="${esc(face(m))}" alt="${esc(m.name)}">` : `<span>${esc(m.name.slice(0, 1))}</span>`)).join("")}</div>
      <div class="artist-tx"><b>${esc(a.name)}</b><small>${a.kind === "band" ? `วง ${a.members.length} คน` : "ศิลปินเดี่ยว"}${a.music ? " · " + esc(a.music) : ""}</small>
        <div class="artist-colors">${a.colors.map((c) => `<i style="background:${esc(c)}"></i>`).join("")}</div><small>${songs ? `ทำแล้ว ${a.songs.length} เพลง: ${songs}` : "ยังไม่มีเพลง"}</small></div>
      <div class="artist-acts"><button class="btn btn-sm btn-y" data-start="${a.id}">ใช้กับเพลงนี้</button><button class="btn btn-sm" data-edit="${a.id}">แก้</button><button class="btn btn-sm" data-remove="${a.id}">ลบ</button></div></article>`;
  }
  function draw() {
    if (draft) return drawForm();
    list.innerHTML = `<div class="row"><button class="btn btn-y" data-new>+ สร้างโปรไฟล์</button><button class="btn" data-fromcast ${state.cast.some((c) => c.name) ? "" : "disabled"}>บันทึกนักแสดงที่ตั้งไว้เป็นโปรไฟล์</button></div>
      ${all.map(card).join("") || '<p class="hint">เก็บหน้า ชุด บุคลิก และแนวเพลงของศิลปินไว้ที่นี่ เพลงถัดไปเริ่มจากคนเดิมได้เลย</p>'}`;
    return undefined;
  }

  /* ---------- the form ---------- */
  const field = (n, key, label, max, area) => `<label>${label}<${area ? "textarea rows=\"2\"" : "input"} class="field" data-m="${n}" data-k="${key}" maxlength="${max}" ${area ? "" : `value="${esc(draft.members[n][key])}"`}>${area ? `${esc(draft.members[n][key])}</textarea>` : ""}</label>`;
  const slot = (img, attr, label) => `<label class="artist-slot">${img ? `<img src="${esc(img)}" alt="">` : "<b>+</b>"}<span>${label}</span><input type="file" accept="image/jpeg,image/png,image/webp" ${attr} hidden></label>`;
  function member(m, n) {
    return `<fieldset class="artist-member"><legend>${draft.kind === "band" ? `สมาชิก ${n + 1}` : "ศิลปิน"}</legend>
      <div class="artist-grid">${field(n, "name", "ชื่อ", 60)}${field(n, "role", "หน้าที่ เช่น ร้องนำ กลอง", 60)}${field(n, "hair", "ทรงผม", 200)}${field(n, "body", "รูปร่าง", 200)}</div>${field(n, "personality", "บุคลิก ท่าทาง", 300, true)}
      <div class="artist-slots">${slot(m.face, `data-face="${n}"`, "หน้า")}${m.outfits.map((o, i) => `<div class="artist-outfit">${slot(o.img, `data-outfit="${n}" data-i="${i}"`, "เปลี่ยนรูป")}<input class="field" data-m="${n}" data-o="${i}" maxlength="60" value="${esc(o.name)}" aria-label="ชื่อชุด"><button class="btn btn-sm" data-dropoutfit="${n}" data-i="${i}">ลบชุด</button></div>`).join("")}${m.outfits.length < 8 ? slot(null, `data-outfit="${n}" data-i="-1"`, "เพิ่มชุด") : ""}</div>
      <div class="row"><label class="artist-check"><input type="checkbox" data-sings="${n}" ${m.sings ? "checked" : ""}> เป็นคนร้อง</label>${draft.members.length > 1 ? `<button class="btn btn-sm" data-dropmember="${n}">เอาออกจากวง</button>` : ""}</div></fieldset>`;
  }
  function drawForm() {
    const at = list.parentElement.scrollTop;
    list.innerHTML = `<div class="row"><div class="seg" role="group" aria-label="แบบศิลปิน">${[["solo", "ศิลปินเดี่ยว"], ["band", "วง"]].map(([k, name]) => `<button data-kind="${k}" class="${draft.kind === k ? "on" : ""}" aria-pressed="${draft.kind === k}">${name}</button>`).join("")}</div></div>
      <label>${draft.kind === "band" ? "ชื่อวง" : "ชื่อศิลปิน"}<input class="field" data-top="name" maxlength="60" value="${esc(draft.name)}"></label>
      ${draft.members.map(member).join("")}${draft.kind === "band" && draft.members.length < 4 ? '<div class="row"><button class="btn btn-sm" data-addmember>+ เพิ่มสมาชิก</button></div>' : ""}
      <label>แนวเพลงและเสียงร้อง<input class="field" data-top="music" maxlength="300" value="${esc(draft.music)}" placeholder="เช่น ป็อปร็อก เสียงหม่น ร้องเบาตอนเวิร์ส"></label>
      <div><span class="lbl">สีประจำตัว</span><div class="row">${draft.colors.map((c, i) => `<input type="color" value="${esc(c)}" data-color="${i}" aria-label="สีที่ ${i + 1}">`).join("")}${draft.colors.length < 6 ? '<button class="btn btn-sm" data-addcolor>+ สี</button>' : ""}${draft.colors.length ? '<button class="btn btn-sm" data-dropcolor>ลบสีสุดท้าย</button>' : ""}</div></div>
      <label>โน้ตถึง AI<textarea class="field" rows="2" data-top="note" maxlength="1000" placeholder="เช่น ไม่ยิ้มกว้าง ไม่ถอดแว่น">${esc(draft.note)}</textarea></label>
      <div class="row"><button class="btn btn-y" data-save ${saving ? "disabled" : ""}>บันทึกโปรไฟล์</button><button class="btn" data-back>กลับ</button><span class="hint">งานที่ทำไปแล้วใช้โปรไฟล์เดิมต่อ ไม่เปลี่ยนตาม</span></div>`;
    list.parentElement.scrollTop = at;
  }
  const patch = (n, fields) => { draft = { ...draft, members: draft.members.map((m, i) => (i === n ? { ...m, ...fields } : m)) }; };
  async function save() {
    saving = true;
    drawForm();
    try {
      const { songs, ...body } = draft; // songs are counted by the server
      all = (await post("/api/artists", body)).artists;
      draft = null;
      toast("บันทึกโปรไฟล์แล้ว", 2500);
    } finally {
      saving = false;
      draw();
    }
  }
  const picture = (type, id) => libGet(type, id)?.img || null;
  const DO = {
    new: () => { draft = blank(); },
    fromcast: () => {
      const cast = state.cast.filter((c) => c.name);
      draft = { ...blank(), kind: cast.length > 1 ? "band" : "solo", name: cast.length > 1 ? "" : cast[0].name, members: cast.map((c) => ({ ...MEMBER, name: c.name, sings: c.sings, personality: c.look.slice(0, 300),
        face: picture("face", c.face), outfits: picture("outfit", c.outfit) ? [{ name: libGet("outfit", c.outfit).name || "ชุดแรก", img: picture("outfit", c.outfit) }] : [] })) };
    },
    edit: (d) => { draft = structuredClone(all.find((a) => a.id === d.edit)); },
    back: () => { draft = null; },
    kind: (d) => { draft = { ...draft, kind: d.kind, members: d.kind === "solo" ? draft.members.slice(0, 1) : draft.members }; },
    addmember: () => { draft = { ...draft, members: [...draft.members, { ...MEMBER }] }; },
    dropmember: (d) => { draft = { ...draft, members: draft.members.filter((m, i) => i !== +d.dropmember) }; },
    dropoutfit: (d) => patch(+d.dropoutfit, { outfits: draft.members[+d.dropoutfit].outfits.filter((o, i) => i !== +d.i) }),
    addcolor: () => { draft = { ...draft, colors: [...draft.colors, "#c0392b"] }; },
    dropcolor: () => { draft = { ...draft, colors: draft.colors.slice(0, -1) }; },
  };
  list.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b || b.disabled) return;
    try {
      if ("save" in d) await save();
      else if (d.start) start(all.find((a) => a.id === d.start));
      else if (d.song) { closeModal("artistModal"); openProject(d.song); }
      else if (d.remove) {
        if (!confirm(`ลบโปรไฟล์ ${all.find((a) => a.id === d.remove).name}? เพลงที่ทำไปแล้วไม่เปลี่ยน`)) return;
        all = (await post("/api/artists/remove", { id: d.remove })).artists;
        if (used?.id === d.remove) Wizard.forgetArtist();
        draw();
      } else {
        const act = Object.keys(DO).find((k) => k in d);
        if (act) { DO[act](d); draw(); }
      }
    } catch (err) { toast(err.message, 6000); }
  });
  list.addEventListener("input", (e) => {
    const d = e.target.dataset, v = e.target.value;
    if (d.top) draft = { ...draft, [d.top]: v };
    else if (d.k) patch(+d.m, { [d.k]: v });
    else if (d.o) patch(+d.m, { outfits: draft.members[+d.m].outfits.map((o, i) => (i === +d.o ? { ...o, name: v } : o)) });
    else if (d.color) draft = { ...draft, colors: draft.colors.map((c, i) => (i === +d.color ? v : c)) };
    else if (d.sings) patch(+d.sings, { sings: e.target.checked });
  });
  list.addEventListener("change", async (e) => {
    const d = e.target.dataset, file = e.target.type === "file" && e.target.files[0];
    if (!file) return;
    try {
      const { url } = await upload(file), n = +(d.face ?? d.outfit);
      if (!draft) return;
      const { outfits } = draft.members[n], i = +d.i;
      if (d.face !== undefined) patch(n, { face: url });
      else patch(n, { outfits: i < 0 ? [...outfits, { name: `ชุดที่ ${outfits.length + 1}`, img: url }] : outfits.map((o, k) => (k === i ? { ...o, img: url } : o)) });
      drawForm();
    } catch (err) { toast(err.message, 5000); }
  });
})();
