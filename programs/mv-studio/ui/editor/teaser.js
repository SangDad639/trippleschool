/* Both finished-MV entry points share this cinematic editor. */
"use strict";
const Teaser = (() => {
  const FPS = 24;
  const PAGE_SIZE = 6;
  const dialog = $("#teaserDialog");
  const video = $("#teaserVideo");
  const offset = $("#teaserOffset");
  const title = $("#teaserTitle");
  const closing = $("#teaserClosing");
  const style = $("#teaserTitleStyle");
  const language = $("#teaserTitleLanguage");
  const plate = $("#teaserTitleSource");
  const titleInputs = {
    title, thaiTitle: $("#teaserTitleTh"), englishTitle: $("#teaserTitleEn"),
    customTitle: $("#teaserTitleCustom")
  };
  const scrub = $("#teaserScrub");
  const length = $("#teaserLength");
  const customLength = $("#teaserCustomLength");
  const lengthSeconds = $("#teaserLengthSeconds");
  const lengthApply = $("#teaserLengthApply");
  const preview = $("#teaserPreview");
  const back = $("#teaserBack");
  const filesPanel = $("#teaserFiles");
  const shotLane = $("#teaserShots");
  const candidateList = $("#teaserCandidateList");
  const listen = $("#teaserListenPlayer");
  let current;

  function time(value, digits = 0) {
    const ms = Math.round(Math.max(0, value) * 1000);
    const min = String(Math.floor(ms / 60000)).padStart(2, "0");
    const sec = String(Math.floor(ms / 1000) % 60).padStart(2, "0");
    const fraction = String(ms % 1000).padStart(3, "0");
    return min + ":" + sec + (digits ? "." + fraction.slice(0, digits) : "");
  }

  const clockFrame = (frame, digits) => time(frame / FPS, digits);
  const visiblePlan = (state) => state.proposal?.result?.plan ?? state.draft.plan;
  const selectedShot = (state) => visiblePlan(state).shots[state.selected];
  const secondsRange = (start, frames) => clockFrame(start, 2) + " – " + clockFrame(start + frames, 2);

  function notice(message, error = false) {
    const status = $("#teaserNotice");
    status.textContent = message;
    status.dataset.error = error;
  }

  function url(state, name, query = {}) {
    const fields = new URLSearchParams({source: state.info.source, ...query});
    return state.path + "/teaser/" + name + "?" + fields;
  }

  function seek(position) {
    if (video.readyState > 0) video.currentTime = Math.min(video.duration || 0, position);
  }

  function updateClock() {
    if (!current?.draft) return;
    const plan = visiblePlan(current);
    const end = plan.frames / FPS;
    const position = current.rendered ? video.currentTime : (selectedShot(current)?.frame ?? plan.titleFrame) / FPS;
    scrub.value = position;
    $("#teaserClock").textContent = time(position, 1) + " / " + time(end, end % 1 !== 0 ? 1 : 0);
    $("#teaserPlayhead").style.left = (100 * Math.min(1, position / end)) + "%";
    preview.textContent = video.paused || !current.rendered ? "▶ ดูตัวอย่าง" : "❚❚ หยุดตัวอย่าง";
  }

  function showSource(state) {
    state.rendered = false;
    state.previewAt = null;
    video.pause();
    if (video.getAttribute("src") !== state.info.film.url) video.src = state.info.film.url;
    const sourceFrame = selectedShot(state)?.source ?? visiblePlan(state).startFrame;
    seek(sourceFrame / FPS);
    $("#teaserScreenLabel").textContent = "ภาพต้นฉบับ";
    updateClock();
  }

  function invalidatePreview(state) {
    showSource(state);
    scrub.disabled = true;
  }

  function sampleWave(state, start, frames, count) {
    if (!state.peaks?.length) return [];
    const bins = state.peaks;
    return Array.from({length: count}, (_, i) => {
      const left = Math.floor((start + frames * i / count) * bins.length / state.info.totalFrames);
      const right = Math.ceil((start + frames * (i + 1) / count) * bins.length / state.info.totalFrames);
      let loudness = 0;
      for (let index = left; index < right; index++) loudness = Math.max(loudness, bins[index] ?? 0);
      return loudness;
    });
  }

  function silent(state, start, frames) {
    return state.peaks !== undefined && !sampleWave(state, start, frames, 50).some((level) => level > 0);
  }

  function waveData(peaks) {
    return peaks.map((height, index) => {
      const x = 500 * (index + .5) / peaks.length;
      return "M" + x.toFixed(1) + " " + (50 - height * .44).toFixed(1) + "v" + (height * .88).toFixed(1);
    }).join(" ");
  }

  function drawWave(state) {
    const {startFrame, frames} = visiblePlan(state);
    $("#teaserLaneWave").setAttribute("d", waveData(sampleWave(state, startFrame, frames, 160)));
    const marks = (state.beats || []).filter((f) => startFrame < f && f < startFrame + frames);
    $("#teaserLaneBeats").setAttribute("d", marks.map((f) => "M" + (500 * (f - startFrame) / frames).toFixed(1) + " 0v100").join(" "));
    $("#teaserWavePath").setAttribute("d", waveData(state.peaks ?? []));
  }

  async function loadWave(state) {
    try {
      const {peaks, beatFrames} = await api(url(state, "wave"));
      if (current !== state) return;
      state.peaks = peaks;
      state.beats = beatFrames;
      drawWave(state);
      sync(state);
    } catch {
      if (current === state && !$("#teaserNotice").textContent) notice("โหลดคลื่นเสียงไม่ได้ ยังใช้ตัวเลือกเวลาได้");
    }
  }

  function drainThumbs(state) {
    while (state.thumbActive < 3 && state.thumbQueue.length && state === current) {
      const {frame, ready} = state.thumbQueue.shift();
      state.thumbActive++;
      api(url(state, "thumb", {frame})).then((data) => ready(data.url)).catch(() => {
        state.thumbs.delete(frame);
        ready(null);
      }).finally(() => {
        state.thumbActive--;
        drainThumbs(state);
      });
    }
  }

  function attachThumb(state, image, frame) {
    if (!state.thumbs.has(frame)) {
      const task = new Promise((ready) => state.thumbQueue.push({frame, ready}));
      state.thumbs.set(frame, task);
      drainThumbs(state);
    }
    state.thumbs.get(frame).then((src) => {
      if (src && current === state && image.isConnected) image.src = src;
    });
  }

  function button(label, className) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = className;
    item.setAttribute("aria-label", label);
    return item;
  }

  function createShot(state, index) {
    const plan = visiblePlan(state);
    const shot = plan.shots[index];
    const endLabel = state.draft.titleStyle === "none" ? "ฉากจบ" : "ไตเติล";
    const label = shot ? "ช็อต " + (index + 1) + (shot.locked ? " ล็อกแล้ว" : "") : endLabel + "ตอนจบ";
    const item = button(label, shot ? "teaser-shot" : "teaser-shot teaser-title-shot");
    const frames = shot ? shot.end - shot.frame : plan.frames - plan.titleFrame;
    item.style.flexGrow = frames;
    item.style.flexBasis = "0";
    item.setAttribute("aria-pressed", String(index === state.selected));
    item.dataset.shotIndex = index;
    if (shot) {
      const thumbnail = new Image();
      thumbnail.alt = "";
      const badge = document.createElement("span");
      badge.textContent = (shot.locked ? "🔒 " : "") + String(index + 1);
      item.append(thumbnail, badge);
      attachThumb(state, thumbnail, shot.source + Math.floor(frames / 2));
    } else item.textContent = endLabel;
    item.onclick = () => selectShot(state, index);
    return item;
  }

  function selectShot(state, index) {
    if (state.busy) return;
    state.selected = index;
    state.candidatesOpen = false;
    Array.from(shotLane.children).forEach((shot, i) => shot.setAttribute("aria-pressed", String(i === index)));
    const shot = selectedShot(state);
    if (state.rendered) seek((shot?.frame ?? visiblePlan(state).titleFrame) / FPS);
    else if (shot) showSource(state);
    else if (!$("#teaserOutro").disabled) render("teaser_preview", visiblePlan(state).titleFrame / FPS);
    drawSelected(state);
    updateClock();
  }

  function drawTimeline(state) {
    const plan = visiblePlan(state);
    const count = plan.shots.length;
    $("#teaserShotCount").textContent = count + " ช็อต";
    if (state.selected > count) state.selected = 0;
    const group = document.createDocumentFragment();
    for (let i = 0; i <= count; i++) group.append(createShot(state, i));
    shotLane.replaceChildren(group);
    $("#teaserTicks").replaceChildren(...[0, 1, 2, 3, 4].map((step) => {
      const tick = document.createElement("span");
      tick.textContent = clockFrame(Math.round(plan.frames * step / 4), 1);
      return tick;
    }));
    const warning = $("#teaserPlanWarning");
    warning.textContent = state.proposal?.result?.warning ?? state.warning ?? "";
    warning.hidden = !warning.textContent;
    drawSelected(state);
    drawWave(state);
    sync(state);
  }

  function drawSelected(state) {
    const shot = selectedShot(state);
    const editing = !state.proposal && !state.busy;
    $("#teaserSelected").hidden = !shot || Boolean(state.proposal);
    if (!shot) return;
    $("#teaserSelectedName").textContent = "ช็อต " + (state.selected + 1);
    $("#teaserSelectedRange").textContent = "จาก MV " + secondsRange(shot.source, shot.end - shot.frame);
    const lock = $("#teaserLock");
    lock.setAttribute("aria-pressed", String(shot.locked));
    lock.textContent = shot.locked ? "🔒 ล็อกแล้ว" : "ล็อกช็อต";
    lock.disabled = !editing;
    const swap = $("#teaserSwap");
    swap.disabled = !editing || shot.locked;
    swap.setAttribute("aria-expanded", String(state.candidatesOpen && !shot.locked));
    $("#teaserCandidates").hidden = !state.candidatesOpen || shot.locked;
    if (!$("#teaserCandidates").hidden) drawCandidates(state, shot);
  }

  function drawCandidates(state, shot) {
    const duration = shot.end - shot.frame;
    const choices = state.candidates.filter((item) => item.end - item.source >= duration && item.source !== shot.source);
    const keep = choices.slice(0, state.candidatesShown);
    const previous = candidateList.dataset.key;
    const key = state.selected + ":" + duration + ":" + keep.map((item) => item.source).join("-");
    if (key !== previous) {
      candidateList.dataset.key = key;
      candidateList.replaceChildren(...keep.map((item) => {
        const label = secondsRange(item.source, duration);
        const selection = button("ใช้ช็อตจาก MV " + label, "teaser-candidate");
        const thumbnail = new Image();
        thumbnail.alt = "";
        const badge = document.createElement("span");
        badge.textContent = label;
        selection.append(thumbnail, badge);
        attachThumb(state, thumbnail, item.source + Math.floor(duration / 2));
        selection.onclick = () => replaceShot(state, item.source);
        return selection;
      }));
    }
    $("#teaserCandidateEmpty").hidden = Boolean(keep.length);
    $("#teaserMore").hidden = keep.length >= choices.length;
  }

  function changeShot(state, updates, invalidate = true) {
    const {plan} = state.draft;
    const shots = plan.shots.map((shot, i) => i === state.selected ? {...shot, ...updates} : shot);
    setDraft(state, {...state.draft, plan: {...plan, shots}}, null, invalidate);
  }

  function replaceShot(state, source) {
    if (state.busy || state.proposal || selectedShot(state)?.locked) return;
    state.candidatesOpen = false;
    changeShot(state, {source});
    drawTimeline(state);
    $("#teaserSwap").focus();
  }

  function drawAudioPicker(state) {
    const plan = visiblePlan(state);
    const busy = state.busy || state.leaving;
    const fraction = plan.frames / state.info.totalFrames;
    const sample = state.proposal?.at ?? state.draft.plan.startFrame;
    $("#teaserRange").textContent = "เพลงจาก MV " + secondsRange(plan.startFrame, plan.frames);
    $("#teaserProposedRange").textContent = secondsRange(sample, plan.frames);
    $("#teaserWindow").style.left = (100 * sample / state.info.totalFrames) + "%";
    $("#teaserWindow").style.width = (100 * fraction) + "%";
    offset.style.left = (50 * fraction) + "%";
    offset.style.width = (100 * (1 - fraction)) + "%";
    offset.value = sample;
    offset.setAttribute("aria-valuetext", secondsRange(sample, plan.frames));
    $("#teaserChangeAudio").setAttribute("aria-expanded", String(Boolean(state.proposal)));
    $("#teaserAudio").hidden = !state.proposal;
    offset.disabled = busy || +offset.max === 0;
    $("#teaserEarlier").disabled = busy || sample === 0;
    $("#teaserLater").disabled = busy || sample === +offset.max;
    $("#teaserListen").disabled = busy;
    const result = Boolean(state.proposal?.result);
    $("#teaserApplyAudio").hidden = !result;
    $("#teaserApplyAudio").disabled = busy;
    $("#teaserReviewAudio").disabled = busy || sample === state.draft.plan.startFrame || result;
    $("#teaserCancelAudio").disabled = busy;
    $("#teaserAudioHint").textContent = result
      ? "กำลังดูร่างจากท่อนใหม่ กด “ใช้ร่างนี้” เพื่อแทนภาพและเพลงของร่างเดิม"
      : "ฟังช่วงที่เลือกหรือกดดูร่างเพื่อเทียบกับร่างเดิม";
  }

  function sync(state) {
    if (!state?.draft || current !== state) return;
    const {proposal, info} = state;
    const busy = state.busy || state.leaving;
    const plan = visiblePlan(state);
    const isSilent = silent(state, plan.startFrame, plan.frames);
    $("#teaserSilent").hidden = !isSilent;
    $("#teaserFormat").textContent = "MP4 · 16:9 · " + Number((plan.frames / FPS).toFixed(2)) + " วินาที";
    $("#teaserTotal").textContent = clockFrame(info.totalFrames, 1);
    scrub.max = plan.frames / FPS;
    scrub.disabled = busy || !state.rendered;
    offset.max = Math.max(0, info.totalFrames - plan.frames);
    const editing = !busy && !proposal;
    length.disabled = !editing || info.minFrames === info.maxFrames;
    lengthSeconds.disabled = lengthApply.disabled = !editing;
    Object.values({...titleInputs, style, language, plate, closing}).forEach(input => { input.disabled = !editing; });
    $("#teaserTitleFields").hidden = state.draft.titleStyle === "none";
    const fields = {auto: ["title"], th: ["thaiTitle"], en: ["englishTitle"],
                    both: ["englishTitle", "thaiTitle"], custom: ["customTitle"]}[state.draft.titleLanguage];
    Object.entries(titleInputs).forEach(([key, input]) => {
      input.hidden = input.labels[0].hidden = !fields.includes(key);
    });
    $("#teaserUseTitleSource").disabled = !editing || !selectedShot(state);
    const missing = state.draft.titleStyle !== "none" && state.draft.titleLanguage !== "auto" &&
      fields.some(key => !state.draft[key].trim());
    $("#teaserTitleMissing").hidden = !missing;
    preview.disabled = busy || isSilent || missing;
    back.disabled = busy || state.leaving;
    $("#teaserOutro").disabled = busy || isSilent || missing;
    $("#teaserExport").disabled = !editing || isSilent || missing;
    $("#teaserChangeAudio").disabled = busy || +offset.max === 0;
    $("#teaserUndo").disabled = busy || Boolean(proposal) || !state.history.length;
    Array.from(shotLane.children).forEach((shot) => { shot.disabled = busy; });
    Array.from(candidateList.children).forEach((shot) => { shot.disabled = busy; });
    $("#teaserMore").disabled = busy;
    drawAudioPicker(state);
    const shot = selectedShot(state);
    $("#teaserLock").disabled = busy || Boolean(proposal) || !shot;
    $("#teaserSwap").disabled = busy || Boolean(proposal) || !shot || shot.locked;
    updateClock();
  }

  function showFiles(files, state) {
    filesPanel.hidden = !files.length;
    if (!files.length) { filesPanel.replaceChildren(); return; }
    const heading = document.createElement("h3");
    const list = document.createElement("ul");
    heading.textContent = "ทีเซอร์ในงานนี้";
    for (const file of files) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = file.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = file.name;
      const download = document.createElement("a");
      download.href = file.url;
      download.download = file.name;
      download.textContent = "ดาวน์โหลด";
      item.append(link, " · ", download);
      list.append(item);
    }
    const results = button("เปิดหน้าผลลัพธ์", "btn btn-sm");
    results.textContent = "เปิดหน้าผลลัพธ์";
    results.onclick = async () => {
      if (await closeEditor(state)) openProject(state.id);
    };
    filesPanel.replaceChildren(heading, list, results);
  }

  async function getPlan(state, query = {}) {
    const result = await api(url(state, "plan", query));
    if (!Array.isArray(result.plan?.shots) || result.plan.frames <= 0) throw Error("วางช็อตจาก MV นี้ไม่ได้");
    return result;
  }

  function reflectLength(state) {
    const {minFrames, maxFrames} = state.info;
    const {frames} = state.draft.plan;
    const choices = new Set([5, 10, 15, 20, 30].map(s => s * FPS)
      .filter(value => minFrames <= value && value <= maxFrames));
    choices.add(maxFrames);
    choices.add(frames);
    length.replaceChildren(...Array.from(choices).sort((a, b) => a - b).map(value =>
      new Option(Number((value / FPS).toFixed(2)) + " วินาที", value)));
    if (Math.ceil(minFrames / FPS) < Math.floor(maxFrames / FPS)) {
      length.add(new Option("กำหนดเอง", "custom"));
    }
    length.value = String(frames);
    customLength.hidden = true;
    lengthSeconds.min = Math.ceil(minFrames / FPS);
    lengthSeconds.max = Math.floor(maxFrames / FPS);
  }

  async function changeLength(state, frames) {
    if (!state?.draft || state.busy || state.proposal) return;
    if (frames === state.draft.plan.frames) {
      reflectLength(state);
      return;
    }
    const startFrame = Math.min(state.draft.plan.startFrame, state.info.totalFrames - frames);
    video.pause();
    state.busy = true;
    sync(state);
    notice("กำลังจัดช็อตตามความยาวที่เลือก…");
    try {
      const result = await getPlan(state, {frames, startFrame});
      if (current !== state || !dialog.open) return;
      if (result.plan.frames !== frames) throw Error("ความยาวของร่างไม่ตรงกับที่เลือก");
      state.selected = 0;
      state.candidatesOpen = false;
      setDraft(state, {...state.draft, plan: result.plan});
      state.candidates = result.candidates ?? [];
      state.warning = result.warning ?? "";
      notice("จัดร่างใหม่แล้ว · กดดูตัวอย่างหรือส่งออกทีเซอร์");
    } catch (err) {
      if (current === state) notice(err.message, true);
    } finally {
      if (current === state) {
        state.busy = false;
        reflectLength(state);
        drawTimeline(state);
      }
    }
  }

  function reflectDraft(state) {
    Object.entries(titleInputs).forEach(([key, input]) => { input.value = state.draft[key]; });
    closing.value = state.draft.closing;
    style.value = state.draft.titleStyle;
    language.value = state.draft.titleLanguage;
    plate.value = state.draft.titleSourceFrame === null ? "" : (state.draft.titleSourceFrame / FPS).toFixed(3);
    reflectLength(state);
    drawTimeline(state);
  }

  async function open(id, label) {
    if (dialog.open) return;
    const state = {
      id, path: "/api/jobs/" + encodeURIComponent(id), busy: false, rendered: false, selected: 0,
      history: [], candidates: [], candidatesShown: PAGE_SIZE, candidatesOpen: false,
      thumbs: new Map(), thumbQueue: [], thumbActive: 0, saveChain: Promise.resolve()
    };
    current = state;
    $("#teaserSource").textContent = label || "MV ต้นฉบับ";
    $("#teaserSetup").hidden = $("#teaserFooter").hidden = $("#teaserSilent").hidden = true;
    filesPanel.hidden = true;
    candidateList.replaceChildren();
    candidateList.dataset.key = "";
    $("#teaserRetrySave").hidden = true;
    back.disabled = false;
    notice("กำลังเปิด MV ต้นฉบับ…");
    dialog.showModal();
    try {
      const info = await api(state.path + "/teaser");
      if (current !== state || !dialog.open) return;
      if (!(info.duration > 0)) throw Error("อ่านความยาวของ MV ต้นฉบับไม่ได้");
      state.info = info;
      $("#teaserSource").textContent = (label || info.title || "MV ต้นฉบับ") + " · MV ต้นฉบับ " + time(info.total);
      const saved = info.draft ?? info.saved;
      const loaded = saved ? {plan: saved.plan} : null;
      const result = loaded ?? await getPlan(state);
      if (current !== state || !dialog.open) return;
      state.draft = {
        plan: result.plan,
        title: saved?.title ?? info.title,
        closing: saved?.closing ?? info.closing ?? "",
        titleStyle: saved?.titleStyle ?? "metal",
        titleLanguage: saved?.titleLanguage ?? "auto",
        thaiTitle: saved?.thaiTitle ?? info.thaiTitle ?? "",
        englishTitle: saved?.englishTitle ?? info.englishTitle ?? "",
        customTitle: saved?.customTitle ?? info.title ?? "",
        titleSourceFrame: saved?.titleSourceFrame ?? null
      };
      plate.max = (info.totalFrames - 1) / FPS;
      state.candidates = result.candidates ?? [];
      state.warning = result.warning ?? "";
      if (saved) state.savedKey = JSON.stringify(state.draft);
      reflectDraft(state);
      notice("");
      $("#teaserSetup").hidden = $("#teaserFooter").hidden = false;
      showFiles(info.files ?? [], state);
      showSource(state);
      updateSaveStatus(state);
      loadWave(state);
      if (saved) loadCandidates(state, saved.plan);
    } catch (err) {
      if (current === state) notice(err.message, true);
    }
  }

  async function loadCandidates(state, {startFrame, frames}) {
    try {
      const result = await getPlan(state, {startFrame, frames});
      if (current !== state || state.draft.plan.startFrame !== startFrame || state.draft.plan.frames !== frames) return;
      state.candidates = result.candidates ?? [];
      state.warning = result.warning ?? "";
      $("#teaserPlanWarning").textContent = state.warning;
      $("#teaserPlanWarning").hidden = !state.warning;
      drawSelected(state);
    } catch {
      if (current === state) notice("โหลดช็อตตัวเลือกไม่สำเร็จ ลองเปิดงานอีกครั้ง", true);
    }
  }

  function updateSaveStatus(state, status = "", error = false) {
    const node = $("#teaserDraftStatus");
    node.textContent = status || (state.savedKey ? "บันทึกร่างแล้ว" : "ใช้ภาพและเสียงจาก MV ต้นฉบับ");
    node.dataset.error = error;
    $("#teaserRetrySave").hidden = !error;
  }

  function saveDraft(state) {
    clearTimeout(state.saveTimer);
    const snapshot = state.draft;
    const key = JSON.stringify(snapshot);
    state.saveChain = state.saveChain.then(async () => {
      if (key === state.savedKey) return true;
      if (current === state) updateSaveStatus(state, "กำลังบันทึกร่าง…");
      try {
        await post(state.path + "/teaser/draft", {source: state.info.source, ...snapshot});
        state.savedKey = key;
        if (current === state) updateSaveStatus(state);
        return true;
      } catch (err) {
        if (current === state) updateSaveStatus(state, "บันทึกร่างไม่สำเร็จ · " + err.message, true);
        return false;
      }
    });
    return state.saveChain;
  }

  function scheduleSave(state) {
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => saveDraft(state), 380);
  }

  function setDraft(state, draft, group, invalidate = true) {
    if (!group || state.historyGroup !== group) {
      state.history.push({draft: state.draft, candidates: state.candidates, warning: state.warning});
      if (state.history.length > 25) state.history.shift();
    }
    state.historyGroup = group;
    state.draft = draft;
    state.dirty = true;
    if (invalidate) invalidatePreview(state);
    scheduleSave(state);
    sync(state);
  }

  function editWords(state, key, value) {
    const draft = {...state.draft, [key]: value};
    setDraft(state, draft, key);
  }

  function undo(state) {
    if (!state.history.length) return;
    const previous = state.history.pop();
    state.historyGroup = null;
    Object.assign(state, previous);
    invalidatePreview(state);
    scheduleSave(state);
    reflectDraft(state);
  }

  function stopListening() {
    listen.pause();
    $("#teaserListen").textContent = "ฟังท่อนนี้";
  }

  function moveAudio(state, frame) {
    if (!state.proposal || state.busy) return;
    const next = Math.min(+offset.max, Math.max(0, Math.round(frame)));
    const hadResult = Boolean(state.proposal.result);
    state.proposal = {at: next, selected: state.proposal.selected};
    stopListening();
    if (hadResult) {
      state.selected = 0;
      invalidatePreview(state);
      drawTimeline(state);
    }
    drawAudioPicker(state);
  }

  async function hearAudio(state) {
    if (!state.proposal || state.busy) return;
    if (!listen.paused) { stopListening(); return; }
    video.pause();
    listen.volume = video.volume;
    listen.muted = video.muted;
    const position = state.proposal.at / FPS;
    if (listen.getAttribute("src") !== state.info.film.url) listen.src = state.info.film.url;
    listen.currentTime = position;
    try {
      await listen.play();
      $("#teaserListen").textContent = "หยุดฟัง";
    } catch {
      if (state.proposal) notice("เล่นเสียงท่อนนี้ไม่ได้ กรุณาลองดูร่าง", true);
    }
  }

  function openAudio(state) {
    if (state.busy) return;
    if (state.proposal) { cancelAudio(state); return; }
    state.proposal = {at: state.draft.plan.startFrame, selected: state.selected};
    state.candidatesOpen = false;
    video.pause();
    drawSelected(state);
    sync(state);
    offset.focus();
  }

  function cancelAudio(state) {
    stopListening();
    const proposal = state.proposal;
    state.proposal = null;
    state.selected = proposal?.selected ?? 0;
    if (proposal?.result) invalidatePreview(state);
    drawTimeline(state);
    $("#teaserChangeAudio").focus();
  }

  async function reviewAudio(state) {
    if (!state.proposal || state.busy) return;
    const proposal = state.proposal;
    stopListening();
    state.busy = true;
    sync(state);
    notice("กำลังวางช็อตให้เข้ากับท่อนใหม่…");
    try {
      const result = await getPlan(state, {startFrame: proposal.at, frames: state.draft.plan.frames});
      if (current !== state || state.proposal !== proposal) return;
      state.proposal.result = result;
      state.selected = 0;
      invalidatePreview(state);
      drawTimeline(state);
      notice("ลองกดดูตัวอย่างก่อนเลือก “ใช้ร่างนี้”");
    } catch (err) {
      if (current === state) notice(err.message, true);
    } finally {
      if (current === state) { state.busy = false; sync(state); }
    }
  }

  function applyAudio(state) {
    const result = state.proposal?.result;
    if (!result || state.busy || state.leaving) return;
    const wasRendered = state.rendered;
    state.proposal = null;
    setDraft(state, {...state.draft, plan: result.plan}, null, !wasRendered);
    state.candidates = result.candidates ?? [];
    state.warning = result.warning ?? "";
    state.candidatesOpen = false;
    if (wasRendered) $("#teaserScreenLabel").textContent = "ตัวอย่างทีเซอร์";
    drawTimeline(state);
    notice("ใช้ร่างจากท่อนใหม่แล้ว");
    $("#teaserChangeAudio").focus();
  }

  async function waitForWork(state, work) {
    while (work.state === "run" && current === state) {
      notice((work.step || "กำลังสร้างไฟล์") + " · " + work.percent + "%");
      await new Promise((resolve) => setTimeout(resolve, 650));
      const next = (await api(state.path + "/work")).work;
      if (next?.id !== work.id) throw Error("เปิดติดตามงานนี้ไม่ได้ กรุณาดูไฟล์ในหน้าผลลัพธ์");
      work = next;
    }
    if (work.state !== "done") throw Error(work.error || "สร้างไฟล์ไม่สำเร็จ");
    return work.files[0];
  }

  async function render(kind, at) {
    const state = current;
    if (!state?.draft || state.busy) return;
    const exporting = kind === "teaser_export";
    if (exporting && state.proposal) return;
    stopListening();
    if (!exporting && state.rendered) { playPreview(at); return; }
    state.busy = true;
    video.pause();
    sync(state);
    notice(exporting ? "กำลังส่งออกทีเซอร์…" : "กำลังเตรียมตัวอย่าง…");
    try {
      const args = {source: state.info.source, ...state.draft, plan: visiblePlan(state)};
      if (exporting) await saveDraft(state);
      const {work} = await post(state.path + "/work", {kind, args});
      const file = await waitForWork(state, work);
      if (current !== state) return;
      if (exporting) {
        state.info.files = [file, ...(state.info.files ?? [])];
        showFiles(state.info.files, state);
        notice("บันทึกแล้ว · " + file.name);
      } else {
        state.rendered = true;
        state.previewAt = at;
        video.src = file.url + "&work=" + encodeURIComponent(work.id);
        $("#teaserScreenLabel").textContent = state.proposal?.result ? "ตัวอย่างร่างจากท่อนใหม่" : "ตัวอย่างทีเซอร์";
        notice("");
      }
    } catch (err) {
      if (current === state) notice(err.message, true);
    } finally {
      if (current === state) { state.busy = false; sync(state); }
    }
  }

  function playPreview(at) {
    if (typeof at === "number") seek(at);
    else if (!video.paused) { video.pause(); return; }
    else if (video.ended) seek(0);
    video.play().catch((err) => {
      if (err.name !== "AbortError") notice("กดดูตัวอย่างเพื่อเล่นวิดีโอ", true);
    });
  }

  async function closeEditor(state) {
    if (!state || state.busy || state.leaving) return false;
    state.leaving = true;
    stopListening();
    if (state.dirty) {
      sync(state);
      if (!await saveDraft(state)) {
        state.leaving = false;
        sync(state);
        notice("ร่างยังไม่ได้บันทึก ลองบันทึกอีกครั้ง หรือกลับโดยทิ้งเฉพาะการแก้ครั้งนี้", true);
        $("#teaserDiscard").hidden = false;
        return false;
      }
    }
    if (current !== state) return false;
    dialog.close();
    return true;
  }

  back.onclick = () => closeEditor(current);
  $("#teaserDiscard").onclick = () => dialog.close();
  dialog.oncancel = (e) => { e.preventDefault(); closeEditor(current); };
  dialog.onclose = () => {
    const state = current;
    current = null;
    clearTimeout(state?.saveTimer);
    stopListening();
    listen.removeAttribute("src");
    listen.load();
    video.pause();
    video.removeAttribute("src");
    video.load();
    $("#teaserDiscard").hidden = true;
  };

  video.onloadedmetadata = () => {
    if (!current?.draft) return;
    if (current.rendered) {
      playPreview(current.previewAt ?? 0);
      current.previewAt = null;
    } else seek((selectedShot(current)?.source ?? visiblePlan(current).startFrame) / FPS);
  };
  video.ontimeupdate = video.onplay = video.onpause = updateClock;
  video.onvolumechange = () => { listen.volume = video.volume; listen.muted = video.muted; };
  video.onerror = () => { if (current?.draft) notice("เปิดวิดีโอไม่ได้ กรุณาตรวจไฟล์ MV แล้วลองใหม่", true); };
  listen.ontimeupdate = () => {
    if (!current?.proposal || listen.currentTime >= (current.proposal.at + visiblePlan(current).frames) / FPS) stopListening();
  };
  listen.onended = stopListening;
  scrub.oninput = () => seek(+scrub.value);
  length.onchange = () => {
    if (length.value === "custom") {
      customLength.hidden = false;
      lengthSeconds.value = Math.min(+lengthSeconds.max, Math.round(current.draft.plan.frames / FPS));
      lengthSeconds.focus();
    } else {
      changeLength(current, Number(length.value));
    }
  };
  lengthApply.onclick = () => {
    if (lengthSeconds.reportValidity()) changeLength(current, Number(lengthSeconds.value) * FPS);
  };
  lengthSeconds.onkeydown = (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    lengthApply.click();
  };
  offset.oninput = () => moveAudio(current, +offset.value);
  $("#teaserEarlier").onclick = () => moveAudio(current, current.proposal.at - FPS);
  $("#teaserLater").onclick = () => moveAudio(current, current.proposal.at + FPS);
  $("#teaserChangeAudio").onclick = () => openAudio(current);
  $("#teaserCancelAudio").onclick = () => cancelAudio(current);
  $("#teaserListen").onclick = () => hearAudio(current);
  $("#teaserReviewAudio").onclick = () => reviewAudio(current);
  $("#teaserApplyAudio").onclick = () => applyAudio(current);
  $("#teaserUndo").onclick = () => undo(current);
  $("#teaserRetrySave").onclick = () => saveDraft(current);
  $("#teaserLock").onclick = () => {
    const shot = selectedShot(current);
    if (shot) {
      current.candidatesOpen = false;
      changeShot(current, {locked: !shot.locked}, false);
      drawTimeline(current);
    }
  };
  $("#teaserSwap").onclick = () => {
    current.candidatesOpen = !current.candidatesOpen;
    current.candidatesShown = PAGE_SIZE;
    drawSelected(current);
  };
  $("#teaserMore").onclick = () => { current.candidatesShown += PAGE_SIZE; drawSelected(current); };
  Object.entries(titleInputs).forEach(([key, input]) => {
    input.oninput = () => editWords(current, key, input.value);
    input.onblur = () => { if (current) current.historyGroup = null; };
  });
  closing.oninput = () => editWords(current, "closing", closing.value);
  closing.onblur = () => { if (current) current.historyGroup = null; };
  style.onchange = () => {
    setDraft(current, {...current.draft, titleStyle: style.value});
    drawTimeline(current);
  };
  language.onchange = () => {
    setDraft(current, {...current.draft, titleLanguage: language.value});
  };
  function setTitleSource(frame) {
    if (frame !== current.draft.titleSourceFrame) {
      setDraft(current, {...current.draft, titleSourceFrame: frame});
    }
    plate.value = frame === null ? "" : (frame / FPS).toFixed(3);
  }
  plate.onchange = () => {
    if (plate.validity.badInput) return;
    const frames = current.info.totalFrames;
    setTitleSource(plate.value === "" ? null : Math.max(0, Math.min(frames - 1, Math.round(plate.value * FPS))));
  };
  $("#teaserUseTitleSource").onclick = () => {
    const shot = selectedShot(current);
    if (shot) {
      setTitleSource(shot.source);
      notice("ใช้ภาพจาก MV ที่ " + clockFrame(shot.source, 1) + " เป็นฉากหลังไตเติล");
    }
  };
  preview.onclick = () => render("teaser_preview");
  $("#teaserOutro").onclick = () => render("teaser_preview", visiblePlan(current).titleFrame / FPS);
  $("#teaserExport").onclick = () => render("teaser_export");
  return {open};
})();
