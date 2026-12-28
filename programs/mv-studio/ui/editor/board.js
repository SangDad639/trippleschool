/* The track: every shot in its place on the song. Drag a shot to reorder, drag its left edge to move the cut. */
"use strict";
(() => {
  const DRAG_PX = 6, SNAP_PX = 9, MIN_PX_S = 4, MAX_PX_S = 160, STEP = 1.5, START_PX_S = 34;
  const board = $("#edTrack"), scroll = $("#edScroll");
  let scale = START_PX_S; // pixels per second
  const x = (frame) => (frame / Editor.doc.fps) * scale;
  const frameAt = (clientX) => Math.round(((clientX - board.getBoundingClientRect().left) / scale) * Editor.doc.fps);

  /* ---------- drawing ---------- */
  const WHY = { no_take: "ยังไม่มีภาพ", missing: "ไฟล์ภาพหาย", short: "ภาพสั้นไป" };
  function flags(s) {
    return [s.dress.into && ["◐", "มีการเปลี่ยนภาพ"], s.dress.look && ["🎨", "ปรับสีไว้"], s.dress.rate && [`${s.dress.rate}×`, `ความเร็ว ${s.dress.rate} เท่า`], s.still && ["นิ่ง ", "ภาพนิ่งเคลื่อนช้า"], s.locked && ["🔒", "ล็อกอยู่"], s.sung && !s.sync && ["👄", "ปากไม่ตรงเพลง"], s.problem && !s.plan && ["⚠", WHY[s.problem]],
      s.state === "error" && ["✕", "สร้างไม่สำเร็จ"], s.review && ["●", "แก้หลังตรวจครั้งล่าสุด"]].filter(Boolean);
  }
  function tile(s, i) {
    const marks = flags(s), secs = ((s.end - s.start) / Editor.doc.fps).toFixed(1);
    const name = `ช็อต ${i + 1} ${Editor.clock(s.start)} ยาว ${secs} วินาที ${s.action || s.camera} ${marks.map((m) => m[1]).join(" ")}`;
    const kind = s.plan ? "plan" : s.state === "run" ? "run" : s.url ? "done" : "none";
    return `<div class="ed-shot ${kind} ${s.id === Editor.sel ? "sel" : ""}" role="option" aria-selected="${s.id === Editor.sel}" tabindex="${s.id === Editor.sel ? 0 : -1}"
      data-id="${esc(s.id)}" style="left:${x(s.start)}px;width:${x(s.end) - x(s.start)}px" aria-label="${esc(name)}" title="${esc(name)}">
      ${i ? '<i class="ed-cut" title="ลากเพื่อย้ายจุดตัด"></i>' : ""}<img alt="" draggable="false" data-thumb="${esc(s.id)}"><span class="ed-n">${i + 1}</span>
      <span class="ed-flags">${marks.map((m) => m[0]).join("")}</span><span class="ed-words">${esc(s.action || s.camera || "")}</span></div>`;
  }
  function draw(doc) {
    if (doc.frames !== frames || Editor.id !== song) { frames = doc.frames; song = Editor.id; hear(); }
    const end = doc.frames / doc.fps, bar = (t) => `left:${t * scale}px`;
    board.style.width = `${end * scale}px`;
    const sections = doc.sections.map((s, i) => {
      const to = doc.sections[i + 1]?.start ?? end;
      return `<span style="${bar(s.start)};width:${(to - s.start) * scale}px">${esc(secName(s.name))}</span>`;
    }).join("");
    const beats = scale >= 24 ? doc.downbeats.map((t) => `<i style="${bar(t)}"></i>`).join("") : "";
    const lines = doc.lines.map((l) => `<span style="${bar(l.start)};width:${Math.max(0, l.end - l.start) * scale}px" title="${esc(l.text)}">${esc(l.text)}</span>`).join("");
    const hook = doc.hook ? `<span class="ed-hook" style="left:${x(doc.hook[0])}px;width:${x(doc.hook[1]) - x(doc.hook[0])}px" title="ท่อนฮุกที่ทำก่อน"></span>` : "";
    const units = doc.units.filter((u) => u.state !== "cancelled" && !u.used).map((u) => `<span class="${esc(u.state)}" style="left:${x(u.start)}px;width:${x(u.end) - x(u.start)}px" title="สร้างใหม่ ${esc(u.id)}"></span>`).join("");
    board.innerHTML = `<div class="ed-secs">${sections}${hook}</div><canvas class="ed-wave" aria-hidden="true"></canvas><div class="ed-beats">${beats}</div>
      <div class="ed-shots" role="listbox" aria-label="ช็อตทั้งหมด" aria-orientation="horizontal">${doc.shots.map(tile).join("")}</div>
      <div class="ed-units">${units}</div><div class="ed-lines">${lines}</div><div class="ed-drop" hidden></div><div class="ed-head" style="left:${x(Editor.player.frame)}px"></div>`;
    Editor.thumbs(board);
    drawWave();
  }
  Editor.parts.board = draw;

  /* ---------- waveform ---------- */
  const WAVE_PX = 8000; // a wider canvas is stretched: browsers refuse very wide ones
  let wave = null, frames = 0, song = null;
  async function hear() {
    wave = null;
    const id = Editor.id;
    try {
      const got = await api(Editor.path("wave"));
      if (Editor.id === id) { wave = got; drawWave(); }
    } catch (e) { console.warn("MV Studio: no waveform", e.message); }
  }
  function drawWave() {
    const cv = board.querySelector(".ed-wave");
    if (!cv || !wave?.peaks.length) return;
    const width = (cv.width = Math.max(1, Math.min(WAVE_PX, Math.round(board.clientWidth * devicePixelRatio)))), high = (cv.height = Math.round(28 * devicePixelRatio));
    const g = cv.getContext("2d"), shown = (Editor.doc.frames / Editor.doc.fps) * wave.per;
    g.fillStyle = getComputedStyle(board).getPropertyValue("--ink-3");
    for (let px = 0; px < width; px += 1) {
      const from = Math.floor((px / width) * shown), to = Math.max(from + 1, Math.floor(((px + 1) / width) * shown));
      let top = 0;
      for (let i = from; i < to; i += 1) top = Math.max(top, wave.peaks[i] || 0);
      const tall = Math.max(1, (top / 100) * high);
      g.fillRect(px, (high - tall) / 2, 1, tall);
    }
  }
  Editor.follow = (frame) => {
    const head = board.querySelector(".ed-head");
    if (!head) return;
    head.style.left = `${x(frame)}px`;
    const at = x(frame) - scroll.scrollLeft;
    if (Editor.player.playing ? at > scroll.clientWidth * 0.8 : at < 0 || at > scroll.clientWidth) scroll.scrollLeft = x(frame) - scroll.clientWidth * 0.3;
    if (!Editor.player.playing) return;
    const now = Editor.doc.shots.find((s) => frame < s.end);
    if (now && now.id !== Editor.sel && !Editor.typing?.()) Editor.select(now.id, false);
  };

  /* ---------- zoom ---------- */
  function zoom(to) {
    const middle = (scroll.scrollLeft + scroll.clientWidth / 2) / scale;
    scale = Math.max(MIN_PX_S, Math.min(MAX_PX_S, to));
    draw(Editor.doc);
    scroll.scrollLeft = middle * scale - scroll.clientWidth / 2;
  }
  const ZOOM = { in: () => zoom(scale * STEP), out: () => zoom(scale / STEP), fit: () => zoom((scroll.clientWidth - 2) / (Editor.doc.frames / Editor.doc.fps)) };
  $("#edZoom").onclick = (e) => ZOOM[e.target.closest("button")?.dataset.z]?.();
  addEventListener("resize", () => { if (Editor.on && Editor.doc) drawWave(); });
  $("#edKeep").onclick = (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    Editor.keep = button.dataset.k;
    $("#edKeep").querySelectorAll("button").forEach((b) => { b.classList.toggle("on", b === button); b.setAttribute("aria-pressed", b === button); });
  };

  /* ---------- drag ---------- */
  function snap(frame, free) {
    if (free) return frame;
    const near = Editor.doc.beats.map((t) => Math.round(t * Editor.doc.fps)).sort((a, b) => Math.abs(a - frame) - Math.abs(b - frame))[0];
    return near !== undefined && Math.abs(x(near) - x(frame)) <= SNAP_PX ? near : frame;
  }
  function gapAt(clientX) { // number of the gap between shots under the pointer: 0 = before the first
    const frame = frameAt(clientX);
    return Editor.doc.shots.filter((s) => (s.start + s.end) / 2 < frame).length;
  }
  const LIFT = {
    begin: (d) => d.tile.classList.add("lifted"),
    move: (d, e) => {
      d.gap = gapAt(e.clientX);
      const at = Editor.doc.shots[d.gap]?.start ?? Editor.doc.frames;
      Object.assign(board.querySelector(".ed-drop"), { hidden: false }).style.left = `${x(at)}px`;
      d.tile.style.transform = `translateX(${e.clientX - d.x}px)`;
    },
    end: (d) => {
      const from = Editor.index(d.id), to = d.gap > from ? d.gap - 1 : d.gap;
      return to === from ? null : { type: "move", id: d.id, to, keep: Editor.keep };
    },
  };
  const TRIM = {
    begin: () => board.classList.add("trimming"),
    move: (d, e) => {
      d.frame = snap(frameAt(e.clientX), e.shiftKey);
      Object.assign(board.querySelector(".ed-drop"), { hidden: false }).style.left = `${x(d.frame)}px`;
      $("#edTime").textContent = `จุดตัด ${Editor.clock(Math.max(0, d.frame))}`;
    },
    end: (d) => (d.frame === Editor.shot(d.id).start ? null : { type: "roll", id: d.id, frame: d.frame }),
  };
  let drag = null;
  board.addEventListener("pointerdown", (e) => {
    const tileEl = e.target.closest(".ed-shot");
    if (e.button) return;
    if (!tileEl) return Editor.player.seek(frameAt(e.clientX));
    const edge = e.target.classList.contains("ed-cut");
    if (!edge && e.pointerType === "touch") return; // a finger scrolls the track; the panel has move buttons
    drag = { id: tileEl.dataset.id, tile: tileEl, x: e.clientX, kind: edge ? TRIM : LIFT, live: false };
  });
  document.addEventListener("pointermove", (e) => {
    if (!drag) return;
    if (!drag.live) {
      if (Math.abs(e.clientX - drag.x) < DRAG_PX) return;
      drag.live = Editor.dragging = true;
      drag.kind.begin(drag);
    }
    drag.kind.move(drag, e);
  });
  function drop(e) {
    if (!drag) return;
    const done = drag;
    drag = null;
    if (!done.live) return;
    Editor.dragging = false;
    board.classList.remove("trimming");
    justDragged = true;
    setTimeout(() => { justDragged = false; }, 0);
    const op = e.type === "pointerup" ? done.kind.end(done) : null;
    draw(Editor.doc);
    if (op) Editor.edit(op);
  }
  let justDragged = false;
  document.addEventListener("pointerup", drop);
  document.addEventListener("pointercancel", drop);
  board.addEventListener("click", (e) => {
    const tileEl = e.target.closest(".ed-shot");
    if (!tileEl || justDragged) return;
    Editor.select(tileEl.dataset.id);
    board.querySelector(".ed-shot.sel")?.focus({ preventScroll: true });
  });

  /* ---------- thumbnails: one hidden video looks up the pictures one after another ---------- */
  const seen = new Map(), waiting = new Set();
  const lens = document.createElement("video"), canvas = document.createElement("canvas");
  lens.muted = true;
  lens.preload = "auto";
  let looking = false;
  const keyOf = (s) => `${s.url}@${s.seek}`;
  function still(s) { return Editor.doc.known.location[s.location] || Editor.doc.known.chars[s.chars[0]] || ""; }
  Editor.thumbs = (root) => {
    root.querySelectorAll("[data-thumb]").forEach((img) => {
      const s = Editor.shot(img.dataset.thumb), ready = s.url ? seen.get(keyOf(s)) : still(s);
      if (ready) img.src = ready;
      else if (s.url) { waiting.add(s.id); img.removeAttribute("src"); }
      img.hidden = !ready;
    });
    look();
  };
  async function look() {
    if (looking) return;
    looking = true;
    while (waiting.size && Editor.on) {
      const [id] = waiting, s = Editor.shot(id);
      waiting.delete(id);
      if (!s?.url || seen.has(keyOf(s))) continue;
      try { seen.set(keyOf(s), await grab(s)); } catch (e) { seen.set(keyOf(s), still(s)); }
      board.querySelectorAll(`[data-thumb="${CSS.escape(id)}"]`).forEach((img) => { img.src = seen.get(keyOf(s)); img.hidden = !img.src; });
    }
    lens.removeAttribute("src");
    looking = false;
  }
  function grab(s) {
    return new Promise((ok, fail) => {
      const timer = setTimeout(() => fail(new Error("timeout")), 8000);
      const end = (fn, value) => { clearTimeout(timer); lens.onseeked = lens.onerror = null; fn(value); };
      lens.onerror = () => end(fail, new Error("video"));
      lens.onseeked = () => {
        canvas.width = 160;
        canvas.height = Math.round((160 * lens.videoHeight) / lens.videoWidth) || 90;
        canvas.getContext("2d").drawImage(lens, 0, 0, canvas.width, canvas.height);
        end(ok, canvas.toDataURL("image/jpeg", 0.7));
      };
      if (lens.dataset.url !== s.url || !lens.src) { lens.dataset.url = s.url; lens.src = s.url; }
      lens.currentTime = s.seek + 0.05;
    });
  }
})();
