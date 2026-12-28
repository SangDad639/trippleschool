/* Budget and hook: what this song can look like for the money, and making 15-30 seconds first. Nothing here sends work. */
"use strict";
(() => {
  const pane = $("#edMoney");
  let found = null, hooks = null, asked = "", drawn = "", quoteRequest = 0, quoteTimer;
  let aspect = null, aspectRequest = 0, history = null;
  const baht = (n) => Math.round(n * Editor.doc.budget.baht);
  const number = (id) => Math.max(0, parseFloat($(id).value) || 0);

  /* ---------- budget ---------- */
  function budgetBox() {
    const b = Editor.doc.budget;
    if (!b.todoClips) return `<h3>งบของงานนี้</h3>${numbers(b)}<p class="hint">สร้างวิดีโอครบทุกคลิปแล้ว ส่วนที่เหลือใช้กับการสร้างช็อตใหม่ได้</p>`;
    return `<h3>จัดงบของเพลงนี้</h3>${numbers(b)}
      <div class="ed-range"><label>งบทั้งงาน (บาท)<input class="field" id="edMoneyAll" type="number" min="1" step="10" value="${baht(b.cap)}"></label>
        <label>กันไว้แก้งาน (บาท)<input class="field" id="edMoneyKeep" type="number" min="0" step="10" value="${baht(b.reserve)}"></label></div>
      <div class="ed-acts"><button class="btn btn-sm btn-y" data-act="quote">ดูว่าทำได้แบบไหน</button><span class="hint">ค่าสร้างของ KIE หักจากบัญชี KIE ของคุณ</span></div>
      <div id="edQuote" aria-live="polite"></div>`;
  }
  function numbers(b) {
    const rows = [["ใช้ไปแล้ว", b.used], b.held && ["จองไว้ระหว่างสร้าง", b.held], b.todoClips && [`วิดีโอที่ยังไม่ได้สร้าง ${b.todoClips - b.stills} คลิป · ${b.res || ""}`, b.todo],
      b.stills && [`ภาพนิ่ง ${b.stills} ช็อต`, b.images], b.reserveLeft && ["กันไว้แก้งาน", b.reserveLeft], b.cap && ["เพดาน", b.cap],
      b.cap && ["งบที่ใช้สร้างเพิ่มได้", Math.max(0, b.cap - b.used - b.held - b.reserveLeft)]].filter(Boolean);
    return `<table class="ed-sum">${rows.map(([t, n]) => `<tr><td>${esc(t)}</td><td>${esc(Editor.credits(n))}</td></tr>`).join("")}</table>`;
  }
  function proposals() {
    return `<p class="${found.best ? "hint" : "ed-warn"}">${esc(found.advice)}</p><div class="ed-offers">${found.options.map((o, i) => `
      <div class="ed-offer ${o.fits ? "" : "off"}"><div><b>${esc(o.res)} · ${esc(Editor.credits(o.credits))}</b>
        <span>${o.stills.length ? `เปลี่ยนเป็นภาพนิ่ง ${o.stills.length} ช็อต` : "ใช้แผนช็อตปัจจุบัน"} · ${o.fits ? "เหลือ " + Editor.credits(found.spendable - o.credits) : "ใช้แผนนี้ไม่ได้"}</span></div>
        ${o.fits ? `<button class="btn btn-sm ${o.res === found.best ? "btn-y" : ""}" data-apply="${i}">ใช้แบบนี้</button>` : ""}</div>`).join("")}
      ${found.best ? '<span class="hint">กดแล้วแผนจะเปลี่ยนตามนี้ ย้อนกลับได้ และต้องยืนยันราคาอีกครั้งก่อนสร้าง</span>' : ""}</div>`;
  }

  /* ---------- hook ---------- */
  function hookBox() {
    const { hook, shots, hookCredits } = Editor.doc;
    if (hook) {
      const made = !shots.some((s) => s.start < hook[1] && s.end > hook[0] && !s.take);
      const review = Editor.doc.aspectVariant && Editor.doc.state === "running" && !Editor.doc.hasDecision && shots.some((s) => s.plan);
      return `<h3>ท่อนฮุก</h3><div class="ed-offer"><div><b>${Editor.clock(hook[0])}–${Editor.clock(hook[1])}</b><span>${made ? "สร้างแล้ว" : "สร้างช่วงนี้ก่อน " + Editor.credits(hookCredits)}</span></div>
        <button class="btn btn-sm" data-play="${hook[0]}">▶ ฟัง</button>${made ? "" : '<button class="btn btn-sm" data-act="unhook">ยกเลิก</button>'}</div>
        <p class="hint">${made ? "ส่วนที่เหลือของเพลงใช้ภาพชุดนี้ต่อ" : "ระบบจะถามราคาเฉพาะท่อนนี้ก่อน พอใจแล้วค่อยสร้างส่วนที่เหลือ"}</p>
        ${review ? '<button class="btn btn-y btn-sm" data-act="reviewVariant">ตรวจราคาก่อนสร้าง</button>' : ""}
        ${made ? aspectBox() : ""}`;
    }
    if (!shots.some((s) => s.plan)) return "";
    if (Editor.doc.budget.started) return "";
    const own = `<div class="ed-range"><label>ตั้งแต่วินาที<input class="field" id="edHookFrom" type="number" min="0" step="0.5" value="${(Editor.shot().start / Editor.doc.fps).toFixed(1)}"></label>
      <label>ถึงวินาที<input class="field" id="edHookTo" type="number" min="0" step="0.5" value="${(Editor.shot().start / Editor.doc.fps + 20).toFixed(1)}"></label></div><div class="ed-acts"><button class="btn btn-sm" data-act="own">ใช้ช่วงที่กำหนดเอง</button></div>`;
    return `<h3>ลองทำท่อนฮุกก่อน</h3><p class="hint">สร้าง 15–30 วินาทีก่อน ดูแล้วชอบค่อยทำทั้งเพลง ภาพชุดนี้ใช้ต่อได้</p>${hooks ? hooks.map((h, i) => `
      <div class="ed-offer"><div><b>${Editor.clock(h.start)}–${Editor.clock(h.end)} · ${esc(Editor.credits(h.credits))}</b><span>${esc(h.why)}${h.words ? ` · “${esc(h.words)}”` : ""}</span></div>
        <button class="btn btn-sm" data-play="${h.start}" aria-label="ฟังช่วงนี้">▶</button><button class="btn btn-sm" data-hook="${i}">ใช้ช่วงนี้</button></div>`).join("") : '<div class="ed-acts"><button class="btn btn-sm" data-act="hooks">หาช่วงที่น่าใช้</button></div>'}${own}`;
  }

  function aspectBox() {
    const shape = aspect?.target || (Editor.doc.aspect === "9:16" ? "16:9" : "9:16");
    const original = Editor.doc.hookFile;
    return `<div class="ed-acts">${original ? `<button class="btn btn-sm" data-zoom="${esc(original)}">ดูฮุกต้นฉบับ</button>` : ""}
      <label>สัดส่วนท่อนฮุก <select id="edHookShape" class="field">${["16:9", "9:16", "1:1"].map((s) => `<option ${s === shape ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      <button class="btn btn-sm" data-act="aspect">ดูแผนจัดเฟรมและราคา</button></div>
      ${aspect ? aspectDetails() : ""}<div data-work="hook_shape">${Editor.work.bar(["hook_shape"])}</div>`;
  }

  function aspectDetails() {
    const kind = { reuse: "ใช้เฟรมเดิม", crop: "ลองครอปตามใบหน้า", inspect: "ควรดูตัวอย่างก่อนเลือก" };
    const shots = aspect.shots.map((s) => `<tr><td>${Editor.clock(s.start)}–${Editor.clock(s.end)}</td><td>${esc(s.clip)} · ${kind[s.kind]}${s.locked ? " · ล็อกแล้ว" : ""}</td></tr>`).join("");
    const choices = Object.entries(aspect.choices);
    return `<table class="ed-sum" aria-label="วิธีจัดเฟรมแต่ละช็อต"><tbody>${shots}</tbody></table>
      <div class="ed-acts"><button class="btn btn-sm" data-act="fitHook" data-busy="">เก็บภาพครบ · 0 เครดิต</button>
      <button class="btn btn-sm" data-act="cropHook" data-busy="">ครอปเต็มเฟรม · 0 เครดิต</button></div>
      ${choices.length ? `<fieldset><legend>เลือกคลิปสร้างใหม่ในสำเนางาน</legend>
        ${choices.map(([cid, price]) => `<label class="ed-check"><input type="checkbox" data-remake="${esc(cid)}">${esc(cid)} · ${Editor.credits(price)}</label>`).join("")}
        <p id="edShapeTotal" class="hint" aria-live="polite">${Editor.credits(0)}</p>
        <button class="btn btn-sm" data-act="allVariant">เลือกทุกคลิปที่สร้างใหม่ได้</button>
        <button class="btn btn-sm btn-y" data-act="variant" disabled>เปิดสำเนาเพื่อตรวจราคา</button>
        <p class="hint">คลิปที่ใช้ซ้ำจะเก็บภาพครบในเฟรมใหม่ คลิปที่เลือกจะรอการยืนยันราคาก่อนสร้าง</p>
      </fieldset>` : ""}`;
  }

  function historyBox() {
    if (!Editor.doc.plan || !(Editor.doc.canUndo || Editor.doc.canRedo)) return "";
    const rows = history?.map((row) => {
      const format = row.budget, settings = format ? [format.res, format.limits.capCredits == null ? "" : Editor.credits(format.limits.capCredits)].filter(Boolean).join(" · ") : "";
      const window = row.hook ? ` · ฮุก ${Editor.clock(row.hook[0])}–${Editor.clock(row.hook[1])}` : "";
      return `<li>เวอร์ชัน ${row.rev}${settings ? " · " + esc(settings) : ""}${window}
        ${row.rev === Editor.doc.rev ? " · ปัจจุบัน" : ` <button class="btn btn-sm" data-restore="${row.rev}">คืนค่า</button>`}</li>`;
    }).join("");
    return `<section><h3>ประวัติแผน</h3>${rows ? `<ul>${rows}</ul>` : '<button class="btn btn-sm" data-act="history">ดูประวัติแผน</button>'}</section>`;
  }

  /* ---------- drawing and actions ---------- */
  function draw() {
    if (Editor.tab !== "money") return;
    const scope = JSON.stringify([Editor.id, Editor.doc.rev, Editor.doc.budget]);
    const changed = asked !== scope;
    if (changed) {
      asked = scope;
      hooks = null;
      aspect = history = null;
      aspectRequest++;
      clearQuote("");
    }
    const html = `<section>${budgetBox()}</section><section>${hookBox()}</section>${historyBox()}`;
    if (!changed && (html === drawn || (pane.contains(document.activeElement) && document.activeElement.matches("input")))) return;
    drawn = html;
    const draft = !changed && amounts();
    Editor.fill(pane, html, () => {
      if (draft && $("#edMoneyAll")) {
        $("#edMoneyAll").value = draft.all;
        $("#edMoneyKeep").value = draft.keep;
      }
      if (found && $("#edQuote")) Editor.fill($("#edQuote"), proposals());
    });
  }
  Editor.parts.money = draw;
  const redraw = () => {
    drawn = "";
    document.activeElement?.blur?.();
    draw();
  };
  function amounts() {
    if (!$("#edMoneyAll")) return null;
    return { all: $("#edMoneyAll").value, keep: $("#edMoneyKeep").value };
  }
  function clearQuote(message) {
    clearTimeout(quoteTimer);
    quoteRequest++;
    found = null;
    const box = $("#edQuote");
    if (box) {
      box.querySelectorAll("button").forEach((button) => { button.disabled = true; });
      Editor.fill(box, message ? `<p class="hint">${esc(message)}</p>` : "");
    }
  }
  async function quote() {
    const draft = amounts(), project = Editor.id, revision = Editor.doc.rev, scope = asked, rate = Editor.doc.budget.baht;
    clearQuote("กำลังคำนวณงบ…");
    if (!draft?.all || Number(draft.all) <= 0 || Number(draft.keep) < 0 || Number(draft.keep) >= Number(draft.all)) {
      clearQuote("ใส่งบมากกว่า 0 และเงินสำรองน้อยกว่างบ");
      return;
    }
    const request = quoteRequest;
    try {
      const got = await Editor.ask(`budget?credits=${Math.floor(Number(draft.all) / rate)}&reserve=${Math.ceil(Number(draft.keep) / rate)}`);
      if (request !== quoteRequest || Editor.id !== project || Editor.doc.rev !== revision || asked !== scope) return;
      if (got.rev !== revision) {
        clearQuote("แผนเปลี่ยนแล้ว กรุณาคำนวณงบใหม่");
        await Editor.refresh(true);
        return;
      }
      found = { ...got, draft };
      Editor.fill($("#edQuote"), proposals());
    } catch (err) {
      if (request === quoteRequest && Editor.id === project) clearQuote(err.message);
    }
  }
  const ACT = {
    quote,
    history: async () => {
      const scope = asked, got = await Editor.ask("history");
      if (asked === scope) { history = got.history; redraw(); }
    },
    aspect: async () => {
      const req = ++aspectRequest, scope = asked, shape = $("#edHookShape").value;
      const got = await Editor.ask(`hook/shape?shape=${encodeURIComponent(shape)}`);
      if (req !== aspectRequest || scope !== asked || got.rev !== Editor.doc.rev) return;
      aspect = got;
      redraw();
    },
    fitHook: () => Editor.work.start("hook_shape", { shape: aspect.target, fit: "blur", quote: aspect.quote }),
    cropHook: () => Editor.work.start("hook_shape", { shape: aspect.target, fit: "crop", quote: aspect.quote }),
    allVariant: () => {
      pane.querySelectorAll("[data-remake]").forEach((c) => { c.checked = true; });
      updateRemakes();
    },
    variant: async () => {
      const chosen = selectedRemakes();
      if (!aspect || !chosen.length || remakeCost(chosen) > aspect.remaining - aspect.reserve) return;
      const id = Editor.id;
      const result = await Editor.ask("hook/variant", { shape: aspect.target, quote: aspect.quote, rev: aspect.rev,
        request: crypto.randomUUID(), clips: chosen });
      if (Editor.id !== id) return;
      Editor.close();
      openProject(result.id);
      await Editor.open(result.id, "money");
    },
    reviewVariant: async () => {
      if (await Editor.send("hook/review", {})) {
        Editor.close();
        pollNow();
      }
    },
    hooks: async () => {
      const plan = asked, got = await Editor.ask("hooks");
      if (asked !== plan) return;
      hooks = got.hooks;
      redraw();
    },
    own: () => pick(Math.round(number("#edHookFrom") * Editor.doc.fps), Math.round(number("#edHookTo") * Editor.doc.fps)),
    unhook: () => Editor.edit({ type: "unhook" }),
  };
  const pick = (start, end) => { document.activeElement?.blur?.(); return Editor.edit({ type: "hook", start, end }); };
  const selectedRemakes = () => [...pane.querySelectorAll("[data-remake]:checked")].map((c) => c.dataset.remake);
  const remakeCost = (items) => items.reduce((total, cid) => total + aspect.choices[cid], 0);
  function updateRemakes() {
    const chosen = selectedRemakes(), cost = remakeCost(chosen), left = aspect.remaining - aspect.reserve;
    $("#edShapeTotal").textContent = `${Editor.credits(cost)} จากงบส่วนนั้น ${Editor.credits(left)}${cost > left ? " · เกินงบ" : ""}`;
    pane.querySelector('[data-act="variant"]').disabled = !chosen.length || cost > left;
  }
  async function use(index) {
    const offer = found, draft = amounts(), o = offer?.options[index];
    if (!o?.fits || offer.rev !== Editor.doc.rev || draft?.all !== offer.draft.all || draft?.keep !== offer.draft.keep) return;
    clearQuote("กำลังบันทึกแผน…");
    const sent = await Editor.send("budget", { res: o.res, stills: o.stills, credits: offer.credits, reserve: offer.reserve, quote: offer.quote });
    if (sent) toast(o.stills.length ? "จัดแผนตามงบแล้ว AI จะทำภาพนิ่งให้ก่อนสร้างวิดีโอ" : "ตั้งงบแล้ว", 4000);
    else if (!found) clearQuote("กรุณาคำนวณงบใหม่");
  }
  pane.addEventListener("input", (e) => {
    if (!e.target.matches("#edMoneyAll, #edMoneyKeep")) return;
    clearQuote("กำลังรอคำนวณงบใหม่…");
    quoteTimer = setTimeout(() => { if (Editor.on && Editor.tab === "money") quote(); }, 500);
  });
  pane.addEventListener("change", (e) => {
    if (e.target.matches("[data-remake]")) updateRemakes();
    if (e.target.id !== "edHookShape") return;
    const shape = e.target.value;
    aspectRequest++;
    aspect = null;
    redraw();
    $("#edHookShape").value = shape;
  });
  pane.addEventListener("click", async (e) => {
    const b = e.target.closest("button"), d = b?.dataset;
    if (!b || b.disabled) return;
    try {
      if (d.act) await ACT[d.act]();
      else if (d.apply !== undefined) await use(+d.apply);
      else if (d.restore !== undefined) await Editor.edit({ type: "restore", revision: +d.restore });
      else if (d.hook) await pick(hooks[+d.hook].start, hooks[+d.hook].end);
      else if (d.play) { Editor.player.seek(+d.play); Editor.player.play(); }
    } catch (err) { toast(err.message, 6000); }
  });
})();
