/* Longer work on this computer (finished files, checks, another master): start it, show how far it is.
   One at a time per project; it goes on when this page is closed. */
"use strict";
(() => {
  const POLL_MS = 1500;
  const NAMES = { sub: "MV พร้อมเนื้อร้อง", clip: "ตัดคลิป", canvas: "ลูปสั้น", lyric: "Lyric Video", visualizer: "Visualizer", review: "ไฟล์ให้ลูกค้าตรวจ", release: "ชุดปล่อยเพลง", check: "ตรวจ MV", compare: "เทียบเพลง", master: "วางภาพบนเพลงใหม่", hook_shape: "จัดเฟรมท่อนฮุก", teaser: "ตัดทีเซอร์" };
  let timer = 0, now = null, owner = null;
  const W = Editor.work = { finished: [] }; // finished: functions called with the job that just ended

  W.now = () => (owner === Editor.id ? now : null);
  W.running = () => W.now()?.state === "run";
  W.set = (job) => {
    const before = W.now();
    if (before && job && job.began < before.began) return; // an answer from before the last start
    now = job;
    owner = Editor.id;
    clearTimeout(timer);
    if (W.running()) timer = setTimeout(poll, POLL_MS);
    document.querySelectorAll("[data-work]").forEach((box) => { box.innerHTML = W.bar(box.dataset.work.split(" ")); });
    document.querySelectorAll("[data-busy]").forEach((b) => { b.disabled = W.running() || b.dataset.busy === "off"; });
    if (before?.state === "run" && job?.id === before.id && job.state !== "run") {
      if (job.state === "done") toast(`${NAMES[job.kind]} เสร็จแล้ว`, 4000);
      W.finished.forEach((fn) => fn(job));
    }
  };
  async function poll() {
    if (!Editor.on) return;
    try { W.set((await Editor.ask("work")).work); } catch (e) { timer = setTimeout(poll, POLL_MS * 4); }
  }
  W.start = async (kind, args = {}) => {
    try {
      W.set((await Editor.ask("work", { kind, args })).work);
      return true;
    } catch (e) {
      toast(e.message, 6000);
      return false;
    }
  };
  /* The state of the last job when it is one of these kinds (work of another tab is named, not shown in full). */
  W.bar = (kinds) => {
    const job = W.now();
    if (!job) return "";
    if (job.state === "run") {
      return `<div class="ed-work" role="status"><b>${kinds.includes(job.kind) ? "" : "กำลังทำอีกงาน: "}${NAMES[job.kind]}</b><span>${job.percent}%${job.step ? " · " + esc(job.step) : ""}</span><progress max="100" value="${job.percent}"></progress></div>`;
    }
    if (!kinds.includes(job.kind)) return "";
    if (job.state === "error") return `<p class="ed-warn" role="status">${NAMES[job.kind]}ไม่สำเร็จ: ${esc(job.error)}</p>`;
    return `${(job.files || []).map(W.file).join("")}${(job.notes || []).map((n) => `<p class="ed-warn">${esc(n)}</p>`).join("")}`;
  };
  const size = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
  W.file = (f) => {
    const seen = /\.(mp4|jpg)(\?|$)/.test(f.url);
    return `<div class="ed-file"><span title="${esc(f.name)}">${esc(f.name)}</span><small>${size(f.size)}</small>
      ${seen ? `<button class="btn btn-sm" data-zoom="${esc(f.url)}" aria-label="ดู ${esc(f.name)}">ดู</button>` : ""}<a class="btn btn-sm" href="${esc(f.url)}" download="${esc(f.name)}" aria-label="ดาวน์โหลด ${esc(f.name)}">⬇</a></div>`;
  };
  $("#editor").addEventListener("click", (e) => {
    const b = e.target.closest("[data-zoom]");
    if (!b) return;
    Editor.player.pause();
    zoom(b.dataset.zoom);
  });
})();
