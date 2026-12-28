/* How a shot is shown: colour, how it begins, speed, and where narrow screens crop. The section inside the shot panel
   (inspector.js draws it) and the same look on the player. The finished film gets it from tools/dressing.py. */
"use strict";
(() => {
  const NAMES = { none: "ปกติ", warm: "อุ่น", cool: "เย็น", bw: "ขาวดำ", film: "ฟิล์ม", night: "กลางคืน", vivid: "สด" };
  const AMOUNTS = [["light", "สว่าง"], ["contrast", "คอนทราสต์"], ["color", "ความสดของสี"], ["warm", "อุ่น–เย็น"]];
  const INTO = [["cut", "ตัดตรง"], ["fade_black", "เฟดดำ"], ["fade_white", "เฟดขาว"], ["dissolve", "ซ้อนภาพ"]];
  const LENGTHS = [[6, "¼ วิ"], [12, "½ วิ"], [24, "1 วิ"], [48, "2 วิ"]];
  const RATES = [0.5, 0.75, 1, 1.5, 2];
  const side = $("#edShot"), stage = $("#edStage");
  let open = false;

  /* ---------- the panel section ---------- */
  const choice = (attr, value, on, label, off = false) => `<button data-${attr}="${value}" class="${on ? "on" : ""}" aria-pressed="${!!on}" ${off ? "disabled" : ""}>${label}</button>`;
  Editor.lookBox = (s) => {
    const off = s.locked, { look = {}, into = { type: "cut", frames: 12 }, rate = 1, focus } = s.dress;
    const preset = look.preset || "none";
    const sliders = AMOUNTS.map(([key, label]) => `<label>${label}<input type="range" id="edLook-${key}" data-amount="${key}" min="-100" max="100" step="5" value="${Math.round((look[key] || 0) * 100)}" ${off ? "disabled" : ""}></label>`).join("");
    return `<details class="ed-fold" data-fold="look" ${open ? "open" : ""}><summary>สี การเปลี่ยนภาพ ความเร็ว${Object.keys(s.dress).length ? " · ปรับไว้แล้ว" : ""}</summary>
      <div class="lbl">สี</div><div class="seg">${Object.keys(NAMES).map((k) => choice("preset", k, k === preset, NAMES[k], off)).join("")}</div>
      <div class="ed-sliders">${sliders}</div>
      <div class="ed-acts"><button class="btn btn-sm" data-look="all">ใช้สีนี้กับทุกช็อต</button><button class="btn btn-sm" data-look="none" ${off || !s.dress.look ? "disabled" : ""}>ล้างสี</button></div>
      <div class="lbl">เริ่มช็อตด้วย</div><div class="seg">${INTO.map(([k, name]) => choice("into", k, k === into.type, name, off || (k === "dissolve" && !Editor.index(s.id)))).join("")}</div>
      ${into.type === "cut" ? "" : `<div class="seg" role="group" aria-label="ความยาว">${LENGTHS.map(([n, name]) => choice("frames", n, n === into.frames, name, off)).join("")}</div>`}
      ${into.type === "dissolve" ? '<p class="hint">หน้านี้ยังแสดงการซ้อนภาพไม่ได้ เห็นผลจริงหลังประกอบ MV</p>' : ""}
      <div class="lbl">ความเร็ว</div><div class="seg">${RATES.map((r) => choice("rate", r, r === rate, `${r}×`, off || s.plan)).join("")}</div>
      ${rate !== 1 && s.sung ? '<p class="ed-warn">ช็อตนี้มีคนร้อง ปรับความเร็วแล้วปากจะไม่ตรงเพลง</p>' : ""}
      <div class="lbl">ตำแหน่งครอปสำหรับจอแนวตั้ง</div>
      <div class="ed-focus"><input type="range" id="edFocus" min="0" max="100" value="${Math.round((focus ?? 0.5) * 100)}" aria-label="ตำแหน่งครอปซ้ายขวา" ${off ? "disabled" : ""}><button class="btn btn-sm" data-look="auto" ${off || focus === undefined ? "disabled" : ""}>หาใบหน้าให้</button></div>
      <span class="hint">${focus === undefined ? "ตอนนี้เครื่องหาใบหน้าให้เอง เลื่อนเพื่อกำหนดเอง" : "กำหนดเองไว้แล้ว"}</span></details>`;
  };
  const set = (changes) => Editor.edit({ type: "dress", id: Editor.sel, set: changes });
  const amounts = () => Object.fromEntries(AMOUNTS.map(([k]) => [k, +$(`#edLook-${k}`).value / 100]));
  const lookNow = () => ({ preset: side.querySelector("[data-preset].on")?.dataset.preset || "none", ...amounts() });
  side.addEventListener("click", (e) => {
    const b = e.target.closest("button"), d = b?.dataset, s = Editor.shot();
    if (!b || b.disabled || !s) return;
    if (d.preset) set({ look: { preset: d.preset, ...amounts() } });
    else if (d.into) set({ into: d.into === "cut" ? null : { type: d.into, frames: s.dress.into?.frames || 12 } });
    else if (d.frames) set({ into: { type: s.dress.into.type, frames: +d.frames } });
    else if (d.rate) set({ rate: +d.rate === 1 ? null : +d.rate });
    else if (d.look === "all") Editor.edit({ type: "dress_all", look: lookNow() });
    else if (d.look === "none") set({ look: null });
    else if (d.look === "auto") set({ focus: null });
  });
  side.addEventListener("toggle", (e) => { if (e.target.dataset.fold === "look") open = e.target.open; }, true);
  side.addEventListener("change", (e) => {
    if (e.target.dataset.amount) set({ look: lookNow() });
    if (e.target.id === "edFocus") { frame(null); set({ focus: +e.target.value / 100 }); }
  });
  side.addEventListener("input", (e) => {
    if (e.target.dataset.amount) paint(matrix(lookNow()));
    if (e.target.id === "edFocus") frame(+e.target.value / 100);
  });

  /* ---------- the same look on the player ---------- */
  const filter = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  filter.setAttribute("width", 0);
  filter.setAttribute("height", 0);
  filter.setAttribute("aria-hidden", "true");
  filter.style.position = "absolute";
  filter.innerHTML = '<filter id="edGrade" color-interpolation-filters="sRGB"><feColorMatrix type="matrix"/></filter>';
  document.body.append(filter);
  const cells = filter.querySelector("feColorMatrix");
  let shown = "";
  /* the same numbers as ffmpeg's eq and colorbalance, as one matrix; "" = as recorded */
  function matrix(look) {
    if (!look) return "";
    const base = Editor.doc.looks[look.preset || "none"] || {};
    const [light, contrast, color, warm] = AMOUNTS.map(([k]) => Math.max(-1, Math.min(1, (base[k] || 0) + (look[k] || 0))));
    if (!light && !contrast && !color && !warm) return "";
    const sat = 1 + color, con = 1 + contrast * 0.5, plus = 0.5 * (1 - con) + light * 0.3, tint = warm * 0.15;
    const grey = [0.299, 0.587, 0.114].map((k) => k * (con - sat));
    return [0, 1, 2].map((row) => [...grey.map((g, i) => (g + (i === row ? sat : 0)).toFixed(4)), 0, (plus + [tint, 0, -tint][row]).toFixed(4)].join(" ")).join(" ") + " 0 0 0 1 0";
  }
  function paint(values) {
    if (values === shown) return;
    shown = values;
    if (values) cells.setAttribute("values", values);
    stage.querySelectorAll("video").forEach((v) => { v.style.filter = values ? "url(#edGrade)" : ""; });
  }
  /* half of a fade lies before the cut and half after it */
  function cover(at) {
    const { shots } = Editor.doc, i = shots.findIndex((s) => at < s.end), here = shots[i], next = shots[i + 1];
    const half = (s) => (s?.dress.into?.type.startsWith("fade_") ? Math.floor(s.dress.into.frames / 2) : 0);
    if (here && half(here) && at - here.start < half(here)) return [here.dress.into.type, 1 - (at - here.start) / half(here)];
    if (next && half(next) && next.start - at <= half(next)) return [next.dress.into.type, 1 - (next.start - at) / half(next)];
    return ["", 0];
  }
  const veil = $("#edVeil");
  Editor.dressFrame = (shot, at) => {
    paint(shot?.url ? matrix(shot.dress.look) : "");
    const [type, amount] = cover(at);
    veil.style.opacity = amount;
    if (type) veil.style.background = type === "fade_white" ? "#fff" : "#000";
  };
  /* the part a 9:16 file would keep, while its slider moves */
  function frame(focus) {
    const box = $("#edCrop"), video = stage.querySelector("video.on");
    box.hidden = focus === null || !video?.videoWidth;
    if (box.hidden) return;
    veil.style.opacity = 0; // the shot may begin with a fade
    const { clientWidth: w, clientHeight: h } = stage, k = Math.min(w / video.videoWidth, h / video.videoHeight);
    const wide = video.videoWidth * k, high = video.videoHeight * k, width = Math.min(wide, (high * 9) / 16);
    const left = Math.max(0, Math.min(wide - width, focus * wide - width / 2));
    Object.assign(box.style, { left: `${(w - wide) / 2 + left}px`, top: `${(h - high) / 2}px`, width: `${width}px`, height: `${high}px` });
  }
})();
