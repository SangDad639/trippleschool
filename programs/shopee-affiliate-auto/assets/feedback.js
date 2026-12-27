/* Thaimart transport only. The enclosed MV Studio component is copied verbatim. */
(() => {
 const root=document.querySelector('.desktop-feedback');
 if(!root)return;
 const $=s=>root.querySelector(s);
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const toast=message=>{const box=document.getElementById('toast');box.textContent=message;box.hidden=false;setTimeout(()=>box.hidden=true,5000)};
 async function api(path, options={}){
  const headers={'Content-Type':'application/json',...options.headers};
  if(options.method==='POST'){
   const account=await fetch('/api/account').then(r=>r.json());
   headers['X-App-Token']=account.token;
   const body=JSON.parse(options.body||'{}');
   options={...options,body:JSON.stringify({...body,scope:body.scope??fb.scope})};
  }
  const response=await fetch(path,{...options,headers});
  const data=await response.json();
  if(!response.ok)throw Error(data.error||'ติดต่อโปรแกรมไม่ได้');
  return data;
 }
 async function upload(file){
  const scope=fb.scope;
  const data=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(Error('อ่านภาพไม่ได้'));r.readAsDataURL(file)});
  return api('/api/feedback/upload',{method:'POST',body:JSON.stringify({scope,name:file.name,data})});
 }

/* BEGIN UNMODIFIED MV STUDIO */

const FB_MAX_IMAGES = 5, FB_MAX_SIDE = 1600, FB_POLL_OPEN_MS = 3000, FB_POLL_CLOSED_MS = 15000;
const FB_SEEN_KEY = "mvs.fb.seen";
const FB_MAX_BYTES = 4 * 1024 * 1024;  // the team server refuses bigger images
const fb = { scope: "", generation: 0, nextRemote: 0, remoteBusy: false, open: false, kind: "bug", files: [], msgs: [], sending: false, remote: {}, timer: 0, sig: "", teamSending: new Set() };
const fbStore = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } } };

function fbReset() {
  fb.generation++;
  fb.scope = ""; fb.msgs = []; fb.remote = {}; fb.sig = ""; fb.nextRemote = 0;
  fb.files.forEach(f => URL.revokeObjectURL(f.url));
  fb.files = []; fbAtt();
  $("#fbText").value = "";
  $("#fbZoom").classList.remove("on");
  $("#fbZoom img").removeAttribute("src");
  fbRender(false); fbBadge();
}
function fbToggle(open = !fb.open) {
  fb.open = open;
  $("#fbPanel").classList.toggle("on", open);
  $("#fbFab").style.display = open ? "none" : "";
  if (open) { fb.nextRemote = 0; fbLoad(true); setTimeout(() => $("#fbText").focus(), 50); }
  fbSchedule();
}
function fbKind(k) {
  fb.kind = k;
  document.querySelectorAll(".fb-kind button").forEach((b) => b.classList.toggle("on", b.dataset.kind === k));
  $("#fbText").placeholder = k === "bug" ? "เล่าปัญหาที่เจอ กดอะไรแล้วเป็นยังไง… (วางรูปได้)" : "อยากให้ MV Studio มีอะไรเพิ่ม หรือปรับตรงไหน…";
}
function fbSchedule() { clearTimeout(fb.timer); fb.timer = setTimeout(() => fbLoad(), fb.open ? FB_POLL_OPEN_MS : FB_POLL_CLOSED_MS); }

async function fbLoad(scroll = false) {
  try {
    const generation = fb.generation;
    const r = await api("/api/feedback");
    if (generation !== fb.generation) return;
    if (fb.scope && fb.scope !== r.scope) fbReset();
    fb.scope = r.scope;
    fb.msgs = r.messages || [];
    $("#fbOff").classList.toggle("on", !r.aiOnline);
    $("#fbStatus").textContent = r.aiOnline ? "● AI ของคุณออนไลน์ ช่วยตอบได้เลย" : "○ AI ยังไม่ได้เปิด";
    $("#fbTyping").classList.toggle("on", !!r.aiOnline && !r.handled);
    const sig = JSON.stringify(fb.msgs.map((m) => [m.n, m.sent])) + JSON.stringify(fb.remote);
    if (sig !== fb.sig) { fb.sig = sig; fbRender(scroll || fb.open); }
    fbBadge();
    if (fb.open && Date.now() >= fb.nextRemote && fb.msgs.some(m => m.sent)) fbRemote();
  } catch (e) { /* server restarting: try again next tick */ }
  fbSchedule();
}
function fbBadge() {
  const key = FB_SEEN_KEY + "." + fb.scope;
  const seen = Number(fbStore.get(key) || 0);
  const aiMsgs = fb.msgs.filter((m) => m.from === "ai");
  if (fb.open && aiMsgs.length) fbStore.set(key, String(aiMsgs[aiMsgs.length - 1].n));
  const unread = fb.open ? 0 : aiMsgs.filter((m) => m.n > seen).length;
  const b = $("#fbBadge");
  b.textContent = unread > 9 ? "9+" : unread;
  b.classList.toggle("on", unread > 0);
}
const fbTime = (at) => (at || "").slice(11, 16);
function fbRender(scroll) {
  const list = $("#fbList");
  if (!fb.msgs.length) {
    list.innerHTML = `<div class="fb-empty">เจอปัญหา หรือมีไอเดียอยากให้ MV Studio ดีขึ้น พิมพ์บอกได้เลย<br>แนบรูปหน้าจอได้ 5 รูป AI ของคุณจะช่วยดูให้ก่อน<br>ถ้าเป็นที่โปรแกรม จะสรุปส่งให้ทีมงานแก้ให้</div>`;
    return;
  }
  list.innerHTML = fb.msgs.map((m) => {
    const imgs = (m.images || []).length
      ? `<div class="fb-imgs">${m.images.map((i) => `<img src="${esc(i.url)}" alt="${esc(i.name || "รูปแนบ")}" onclick="fbZoom(this.src)">`).join("")}</div>` : "";
    const tag = m.from === "user" ? `<span class="fb-tag">${m.kind === "idea" ? "💡 ความคิดเห็น" : "🐞 แจ้งปัญหา"}</span>` : "";
    const rep = m.report ? fbReportCard(m) : "";
    const bubble = `<div class="fb-msg">${tag}${esc(m.text)}${imgs}${rep}</div>`;
    return m.from === "user"
      ? `<div class="fb-row me"><span class="fb-time">${fbTime(m.at)}</span>${bubble}</div>`
      : `<div class="fb-row ai"><span class="fb-mini">🤖</span>${bubble}<span class="fb-time">${fbTime(m.at)}</span></div>`;
  }).join("");
  if (scroll) list.scrollTop = list.scrollHeight;
}
const FB_REMOTE_TEXT = { new: "ทีมงานได้รับแล้ว", approved: "ทีมงานรับเรื่อง กำลังจะแก้", fixing: "กำลังแก้อยู่",
                         fixed: "แก้แล้ว รอปล่อยอัพเดท", released: "แก้แล้ว อัพเดทโปรแกรมได้เลย", rejected: "ทีมงานดูแล้ว ยังไม่แก้ในตอนนี้" };
function fbReportCard(m) {
  const r = m.report;
  if (m.sent) {
    const st = fb.remote[m.sent];
    const line = st ? `${FB_REMOTE_TEXT[st.status] || esc(st.status)}${st.fixed_version ? ` · รุ่น ${esc(st.fixed_version)}` : ""}` : "ส่งแล้ว";
    return `<div class="fb-report"><b>${esc(r.title)}</b><span class="fb-sent">✓ ${line} · เลขที่ #${esc(m.sent)}</span></div>`;
  }
  return `<div class="fb-report"><b>${esc(r.title)}</b><p>${esc(r.summary)}</p>
    <p>ส่งข้อความ รูปแนบ และข้อมูลรุ่นโปรแกรมให้ทีมงาน</p>
    <label><input type="checkbox" class="fb-log"> แนบบันทึกระบบ 80 บรรทัดล่าสุด (อาจมีข้อมูลส่วนตัวจากเครื่องนี้)</label>
    <button class="fb-send-team" onclick="fbSendTeam(${Number(m.n)}, this)" ${fb.teamSending.has(m.n) ? "disabled" : ""}>${fb.teamSending.has(m.n) ? "กำลังส่ง…" : "📨 ส่งให้ทีมงาน"}</button></div>`;
}
function fbZoom(src) { const z = $("#fbZoom"); z.querySelector("img").src = src; z.classList.add("on"); }

async function fbShrink(file) {  // big screenshots -> ≤1600px JPEG so the report stays small (GIFs kept as they are)
  if (file.type === "image/gif" || !file.type.startsWith("image/")) return file;
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, FB_MAX_SIDE / Math.max(bmp.width, bmp.height));
    if (k === 1 && file.size < 1.5e6) return file;
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.85));
    return blob ? new File([blob], (file.name || "screenshot").replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : file;
  } catch (e) { return file; }
}
function fbPick(files) {
  const imgs = [...files].filter((f) => /^image\/(png|jpeg|webp|gif)$/.test(f.type));
  if (imgs.length < files.length) toast("แนบได้เฉพาะรูปภาพ");
  const okSize = imgs.filter((f) => f.type !== "image/gif" || f.size <= FB_MAX_BYTES);  // other images get shrunk
  if (okSize.length < imgs.length) toast("ไฟล์ GIF ใหญ่เกิน 4 MB", 2500);
  imgs.splice(0, imgs.length, ...okSize);
  const room = FB_MAX_IMAGES - fb.files.length;
  if (imgs.length > room) toast(`แนบรูปได้ไม่เกิน ${FB_MAX_IMAGES} รูป`, 2500);
  fb.files.push(...imgs.slice(0, Math.max(0, room)).map((f) => ({ file: f, url: URL.createObjectURL(f) })));
  fbAtt();
}
function fbAtt() {
  const el = $("#fbAtt");
  el.classList.toggle("on", fb.files.length > 0);
  el.innerHTML = fb.files.map((f, i) => `<span><img src="${f.url}" alt=""><button onclick="fbUnpick(${i})" aria-label="เอาออก">×</button></span>`).join("");
}
function fbUnpick(i) { URL.revokeObjectURL(fb.files[i].url); fb.files.splice(i, 1); fbAtt(); }

async function fbSend() {
  const box = $("#fbText"), text = box.value.trim();
  if (fb.sending || (!text && !fb.files.length)) return;
  const scope = fb.scope;
  fb.sending = true; $("#fbGo").disabled = true;
  try {
    const images = [];
    for (const f of fb.files) {
      const up = await upload(await fbShrink(f.file));
      images.push({ url: up.url, path: up.path, name: f.file.name });
    }
    await api("/api/feedback", { method: "POST", body: JSON.stringify({ scope, kind: fb.kind, text, images }) });
    box.value = ""; fbGrow();
    fb.files.forEach((f) => URL.revokeObjectURL(f.url)); fb.files = []; fbAtt();
    await fbLoad(true);
  } catch (e) { toast("ส่งไม่สำเร็จ: " + e.message, 4000); }
  finally { fb.sending = false; $("#fbGo").disabled = false; }
}
async function fbSendTeam(n, btn) {
  if (fb.teamSending.has(n)) return;  // a re-render while sending must not allow a second click
  fb.teamSending.add(n);
  btn.disabled = true; btn.textContent = "กำลังส่ง…";
  try {
    const includeLog = btn.closest(".fb-report").querySelector(".fb-log").checked;
    const r = await api("/api/feedback/send", { method: "POST", body: JSON.stringify({ n, includeLog }) });
    toast(`ส่งให้ทีมงานแล้ว · เลขที่ #${r.id}`, 3000);
    await fbRemote(); await fbLoad(true);
  } catch (e) { toast("ส่งไม่สำเร็จ: " + e.message, 5000); }
  finally { fb.teamSending.delete(n); fb.sig = ""; fbRender(false); }
}
async function fbRemote() {  // what the team did with the reports sent from this account
  if (fb.remoteBusy || !fb.scope) return;
  const generation = fb.generation;
  fb.remoteBusy = true;
  fb.nextRemote = Date.now() + 15000;
  try {
    const rows = await api("/api/feedback/remote");
    if (fb.generation !== generation) return;
    fb.remote = Object.fromEntries((rows || []).map((x) => [x.id, x]));
    fb.sig = ""; fbRender(false);
  } catch (e) { /* retry after the next interval */ }
  finally { fb.remoteBusy = false; }
}
function fbGrow() { const t = $("#fbText"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 110) + "px"; }
$("#fbText").addEventListener("input", fbGrow);
$("#fbText").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); fbSend(); } });
$("#fbText").addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); fbPick(files); }
});
$("#fbPanel").addEventListener("dragover", (e) => e.preventDefault());
$("#fbPanel").addEventListener("drop", (e) => { e.preventDefault(); fbPick(e.dataTransfer.files); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && fb.open) fbToggle(false); });
fbLoad();

/* END UNMODIFIED MV STUDIO */

 Object.assign(window,{fbToggle,fbKind,fbZoom,fbPick,fbUnpick,fbSend,fbSendTeam});
})();
