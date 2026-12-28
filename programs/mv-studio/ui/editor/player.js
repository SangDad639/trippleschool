/* Plays the cut with the song: the song is the clock, two <video> elements take turns so cuts do not blink. */
"use strict";
(() => {
  const DRIFT_S = 0.15, STILL_S = 0.02, AHEAD_S = 1.5;
  const P = Editor.player = { frame: 0, playing: false };
  let front, back, song, raf = 0;

  /* {shot, url, time, rate} of the picture for one song frame; a reshoot on trial covers its own range */
  function picture(frame) {
    const { doc, trial } = Editor;
    const shot = doc.shots.find((s) => frame < s.end) || doc.shots[doc.shots.length - 1];
    if (!shot) return { shot: null, url: "", time: 0, rate: 1 };
    const unit = trial?.after ? doc.units.find((u) => u.id === trial.id) : null;
    const take = unit && frame >= unit.start && frame < unit.end ? doc.takes[unit.take] : null;
    if (take) return { shot, url: take.url, time: take.head + (frame - take.start) / doc.fps, rate: 1 };
    const own = doc.takes[shot.take], rate = shot.dress.rate || 1;
    return { shot, url: shot.url, time: own ? own.head + (shot.in + (frame - shot.start) * rate) / doc.fps : 0, rate };
  }
  function cue(video, want) {
    if (video.dataset.url !== want.url) { video.dataset.url = want.url; video.src = want.url; }
    video.currentTime = want.time;
  }
  const shows = (video, want, slack) => video.dataset.url === want.url && Math.abs(video.currentTime - want.time) <= slack;
  function swap() {
    [front, back] = [back, front];
    front.classList.add("on");
    back.classList.remove("on");
    back.pause();
  }
  function draw() {
    const want = picture(P.frame);
    card(want);
    Editor.dressFrame?.(want.shot, P.frame);
    if (!want.url || shows(front, want, P.playing ? DRIFT_S : STILL_S)) return keepPlaying(want);
    if (P.playing && shows(back, want, 0.3)) { swap(); return keepPlaying(want); }
    if (P.playing || front.dataset.url === want.url) cue(front, want);
    else {
      cue(back, want);
      const video = back;
      const ready = () => { if (Editor.on && back === video && video.dataset.url === want.url && shows(video, picture(P.frame), STILL_S)) swap(); };
      video.onseeked = video.onloadeddata = ready; // a file that starts at its first frame never "seeks"
    }
    keepPlaying(want);
  }
  function keepPlaying(want) {
    if (front.playbackRate !== want.rate) front.playbackRate = want.rate;
    if (P.playing && want.url && front.paused) front.play().catch(() => { /* still loading: tried again next frame */ });
    if (!P.playing || !want.url) front.pause();
  }
  function prepare() {
    const { doc } = Editor, now = picture(P.frame);
    const next = doc.shots.find((s) => s.start > P.frame);
    if (!next || (next.start - P.frame) / doc.fps > AHEAD_S) return;
    const want = picture(next.start);
    const goesOn = want.url === now.url && want.rate === now.rate && Math.abs(want.time - now.time - ((next.start - P.frame) * now.rate) / doc.fps) < STILL_S;
    if (want.url && !goesOn && !shows(back, want, STILL_S)) { back.pause(); cue(back, want); }
  }
  function card({ shot, url }) {
    const box = $("#edCard");
    box.hidden = !!url;
    front.classList.toggle("on", !!url);
    const id = shot ? shot.id + shot.text : "none";
    if (url || box.dataset.id === id) return;
    box.dataset.id = id;
    if (!shot) {
      const known = Editor.doc.known, src = Object.values(known.location)[0] || Object.values(known.chars)[0];
      box.innerHTML = `${src ? `<img src="${esc(src)}" alt="">` : ""}<div><b>${esc(Editor.doc.mode.name)}</b><p>งานแบบนี้ใช้ภาพเดียวทั้งเพลง ฟังเพลงและแก้เนื้อร้องได้ที่นี่ แล้วทำวิดีโอในแท็บส่งออก</p></div>`;
      return;
    }
    const face = Editor.doc.known.chars[shot.chars[0]] || Editor.doc.known.location[shot.location];
    box.innerHTML = `${face ? `<img src="${esc(face)}" alt="">` : ""}<div><b>${esc(shot.camera || "ยังไม่มีภาพ")}</b><p>${esc(shot.action)}</p></div>`;
  }
  function words() {
    const t = P.frame / Editor.doc.fps, line = Editor.doc.lines.find((l) => l.start <= t && t < l.end);
    $("#edLyric").textContent = line ? line.text : "";
    $("#edTime").textContent = `${Editor.clock(P.frame)} / ${Editor.clock(Editor.doc.frames)}`;
    const seek = $("#edSeek");
    seek.max = Editor.doc.frames - 1;
    if (document.activeElement !== seek || P.playing) seek.value = P.frame;
  }
  function tick() {
    if (!P.playing) return;
    P.frame = Math.min(Editor.doc.frames - 1, Math.floor(song.currentTime * Editor.doc.fps + 1e-3));
    draw();
    prepare();
    words();
    Editor.follow?.(P.frame);
    raf = requestAnimationFrame(tick);
  }
  P.seek = (frame) => {
    P.frame = Math.max(0, Math.min(Editor.doc.frames - 1, Math.round(frame)));
    song.currentTime = P.frame / Editor.doc.fps;
    draw();
    words();
    Editor.follow?.(P.frame);
  };
  P.play = async () => {
    Editor.hush();
    if (P.frame >= Editor.doc.frames - 1) P.seek(0);
    try { await song.play(); } catch (e) { return toast("เล่นเพลงไม่ได้: " + e.message, 4000); }
    P.playing = true;
    $("#edPlay").textContent = "❚❚";
    $("#edPlay").setAttribute("aria-label", "หยุด");
    raf = requestAnimationFrame(tick);
  };
  P.pause = () => {
    P.playing = false; // first: pausing the song below calls this again
    cancelAnimationFrame(raf);
    song.pause();
    front.pause();
    back.pause();
    $("#edPlay").textContent = "▶";
    $("#edPlay").setAttribute("aria-label", "เล่น");
  };
  P.toggle = () => (P.playing ? P.pause() : P.play());
  P.stop = () => {
    P.pause();
    [front, back].forEach((v) => { v.removeAttribute("src"); delete v.dataset.url; v.load(); });
    song.removeAttribute("src");
    delete song.dataset.url;
    delete $("#edCard").dataset.id; // the next project may have a shot of the same name
    P.frame = 0;
  };
  Editor.parts.player = (doc) => {
    if (song.dataset.url !== doc.song.url) { song.dataset.url = doc.song.url; song.src = doc.song.url; }
    P.frame = Math.min(P.frame, doc.frames - 1);
    if (!P.playing) draw();
    words();
  };
  P.mount = () => {
    [front, back] = document.querySelectorAll("#edStage video");
    song = $("#edSong");
    song.onended = P.pause;
    song.onpause = () => { if (P.playing) P.pause(); };
    $("#edSeek").oninput = (e) => P.seek(+e.target.value);
  };
  P.mount();
})();
