"use strict"
const $ = (sel) => document.querySelector(sel)
const main = $("main"),
  dialog = $("dialog")
const names = [
  "หน้าแรก",
  "บัญชี",
  "สินค้า",
  "รูปแบบโพสต์",
  "แคปชัน",
  "ตั้งค่า Ads",
  "กฎแอด",
  "ทำงาน",
  "ผลลัพธ์",
  "เวลาทำงาน",
]
const steps = [0, 1, 9, 2, 3, 4, 5, 7, 8]
const hints = {
  1: "เลือกเพจและบัญชี",
  9: "ครั้งเดียวหรือทุกวัน",
  2: "คัดสินค้าจาก Shopee",
  3: "ภาพเดี่ยวหรือชุด 4 ภาพ",
  4: "เลือกสไตล์การเขียน",
  5: "ตั้งงบและกฎปิดแอด",
  7: "ติดตามการสร้างโพสต์",
  8: "ดูค่าแอดและยอดคลิก",
}
const formats = { square: "ภาพเดี่ยว", carousel: "ชุด 4 ภาพ", video: "วิดีโอ" }
const imageFormats = ["square", "carousel"]
function enabledFormats(saved) {
  const selected = imageFormats.filter(k => Array.isArray(saved) && saved.includes(k))
  return selected.length ? selected : [...imageFormats]
}
const services = { shopee: "Shopee Affiliate", ads: "Facebook", meta: "Meta AI" }
const states = {
  skipped:"ข้ามรอบนี้",
  draft: "ฉบับร่าง",
  choosing: "เลือกสินค้า",
  ready: "ชิ้นงานพร้อม",
  selected: "รอสร้างสื่อ",
  error: "ต้องตรวจสอบ",
  empty: "ไม่พบสินค้า",
  running: "กำลังทำงาน",
  queued: "อยู่ในคิว",
  agent: "รอเอเจนต์",
  paused: "พักงาน",
}
const paths = [
  "M3 10L12 3L21 10V21H15V14H9V21H3Z",
  "M16 8a4 4 0 1 1-8 0a4 4 0 1 1 8 0M4 21a8 6 0 0 1 16 0",
  "M4 7H20L21 21H3ZM8 10V6a4 4 0 0 1 8 0v4",
  "M3 4H21V20H3ZM3 17L9 11L15 17L18 14L21 17M16 8h.1",
  "M4 5H20M12 5V20M8 20H16",
  "M3 10L20 4V18L3 14ZM6 15L8 21H11L10 16",
  "M3 7H7M11 7H21M3 17H13M17 17H21M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  "M6 3L21 12L6 21Z",
  "M4 20V12M12 20V4M20 20V8",
  "M4 12H20M13 5L20 12L13 19",
  "M20 20L15 15M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0",
  "M12 4V20M4 12H20",
  "M4 12L10 18L21 5",
  "M9 6L15 12L9 18",
  "M4 9V4H9M15 4H20V9M4 15V20H9M15 20H20V15M3 12H21",
  "M20 20L15 15M17 10a7 7 0 1 1-14 0a7 7 0 1 1 14 0M7 10h6M10 7v6",
  "M3 6h2c5 0 9 12 14 12h2m-4-4 4 4-4 4M3 18h2c2 0 3.5-1.6 5-3.5M14 9.5C15.5 7.6 17 6 19 6h2m-4-4 4 4-4 4",
]
const ic = (i) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[i]}"/></svg>`
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  )
const money = (x) =>
  x == null
    ? "—"
    : "฿" +
      Number(x).toLocaleString("en-US", {
        maximumFractionDigits: 2,
        minimumFractionDigits: Number.isInteger(Number(x)) ? 0 : 2,
      })
const when = (x) =>
  new Date(x).toLocaleString("th-TH", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Bangkok" })
const btn = (label, action, cl = "", disabled = false) =>
  `<button type="button" class="${cl}" data-do="${esc(action)}" ${disabled ? "disabled" : ""}>${label}</button>`
const pair = (a, b) => `<div class="pair">${a}${b}</div>`
const line = (a) => `<div class="line">${a}</div>`
const stack = (a) => `<div class="stack">${a}</div>`
const box = (a) => `<div class="block">${a}</div>`
const grid = (a, cl = "grid") => `<div class="${cl}">${a}</div>`
const title = (a, b = "") => `<div><h2>${a}</h2><small>${b}</small></div>`
const chip = (a) => `<span class="tag">${a}</span>`
const pick = (on) => (on ? '<span class="orange">✓ </span>' : "")
const pagePicture = p => /^(?:https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\/|\/page-avatar\/[a-f0-9]{20}\.jpg$)/i.test(p?.picture || "") ? p.picture : ""
const pageOption = (p, i) => {
  const selected = p.id === s.page
  const picture = pagePicture(p)
    ? `<img src="${esc(p.picture)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : ""
  return `<button type="button" class="${selected ? "on" : ""}" data-do="page:${i}" aria-pressed="${selected}"><span class="page-avatar" aria-hidden="true"><span>${esc(Array.from(p.name || "?")[0])}</span>${picture}</span><span class="page-name">${esc(p.name)}</span><span class="page-check orange" aria-hidden="true">${selected ? "✓" : ""}</span></button>`
}
main.addEventListener("error", (event) => {
  if (event.target.matches?.(".page-avatar img")) event.target.hidden = true
  if (event.target.matches?.("#channelPreview img")) event.target.remove()
}, true)
const field = (text, key, placeholder = "", type = "text", cl = "") =>
  `<label class="field">${text}<input class="${cl}" type="${type}" data-field="${key}" value="${esc(s[key])}" placeholder="${esc(placeholder)}" ${type === "number" ? 'min="1" step="1"' : ""}></label>`
const check = (label, k) =>
  `<label class="line"><input type="checkbox" data-check="${k}" ${s[k] ? "checked" : ""}>${label}</label>`
const select = (label, k, values) =>
  `<label class="field">${label}<select data-field="${k}">${values.map(([a, b]) => `<option value="${esc(a)}" ${s[k] === a ? "selected" : ""}>${esc(b)}</option>`).join("")}</select></label>`
const defaults = () => ({
  n: 0,
  mode: "codex",
  id: "",
  keyword: "เครื่องใช้ไฟฟ้า",
  searchTab: "keyword",
  extra: false,
  flash: false,
  min_rate: "",
  sort: "estimate",
  selection_count: 10,
  more_keywords: "",
  links: {},
  pages: [],
  accounts: [],
  page: "",
  account: "",
  keys: [],
  formats: [...imageFormats],
  styles: { square: ["c0aee1000004"], carousel: ["c0aee1000001"] },
  captions: [0, 4],
  custom: "",
  fixed: false,
  unitBudget: 80,
  recipe: "traffic",
  start_mode: "scheduled",
  start_date: bangkokDay(1),
  start_time: "00:00",
  scale_recipe: "daily",
  campaignHours: false, campaignOpen: "00:00", campaignClose: "20:00",
  cpcStart: "10:00", cpcInterval: 15, cpcMin: 20, cpcNoMin: false, cpcMax: 3,
  dailyRun: false, dailyAt: "00:00", dailyLaunch: "", dailyFallback: true,
  dailyDuplicates: "days", dailyDays: 30, dailyToday: false,
  compare: true,
  review: false,
  reviewFormat: "all",
})
let s = defaults(),
  accountState = {},
  connectionPolling = false,
  data = { items: [], styles: [], captions: [], recipes: [], scale_recipes: [], daily: {} },
  job = null,
  modal = "",
  kind = "square",
  source = "URL",
  toastTimer,
  loading = false
let postReview = null
let postEdit = null, postEditImage = 0
let deleteTarget = null
let regenerationPost = 0
const count = () => s.keys.length
const selectionLimit = () => {
  const value = Number(s.selection_count)
  return Number.isFinite(value) ? Math.max(1, Math.min(10, Math.round(value))) : 10
}
const productSorts = [
  ["estimate", "ค่าคอมต่อชิ้นสูงสุด (บาท)"],
  ["rate", "อัตราคอมสูงสุด (%)"],
  ["sold", "ขายดีสุด"],
  ["price_asc", "ราคาต่ำไปสูง"],
  ["price_desc", "ราคาสูงไปต่ำ"],
]
function sortedProducts() {
  const rows = [...(job?.candidates || [])]
  if (s.sort === "priority") return rows.sort((a,b) => a.priority - b.priority ||
    b.estimate - a.estimate || b.sold - a.sold)
  const key = s.sort === "price_asc" || s.sort === "price_desc" ? "price" : s.sort
  return rows.sort((a, b) => (Number(a[key]) - Number(b[key])) * (s.sort === "price_asc" ? 1 : -1))
}
const numAds = () => adSetGoal() * s.formats.length
const currentRecipe = () => data.recipes?.find(r => r.id === s.recipe) || {id:"traffic", budget_basis:"ten"}
const adSetGoal = () => s.dailyRun ? selectionLimit() : count()
const planned = () => +s.unitBudget * adSetGoal()
function budgetError() {
  if (!Number.isInteger(+s.unitBudget) || +s.unitBudget <= 0) return "กรอกงบต่อสินค้าเป็นจำนวนเต็มบวก"
  if (planned() < 10 || planned() > 100000) return "งบรวมต่อวันต้องอยู่ระหว่าง 10–100,000 บาท"
  return ""
}
function restoreUnitBudget(total, basis, size) {
  const unit = +total / (basis === "selected" ? size : 10)
  // Never round an older uneven split into a different daily spend.
  return Number.isInteger(unit) && unit > 0 ? unit : ""
}
const stylesFor = (k) => data.styles.filter(x => !x.formats || x.formats.includes(k))
function selectedStyles(k) {
  const available = stylesFor(k)
  const previews = available.filter(style => style.preview)
  const options = previews.length ? previews : available
  const selected = [...new Set([s.styles[k]].flat())]
    .map(id => options.find(style => style.id === id)).filter(Boolean)
  if (selected.length) return selected
  const preferred = options.find(style => defaults().styles[k].includes(style.id))
  return [preferred || options[0]]
}
const projectKey = id => "affiliate.project." + id
const cursorKey = "affiliate.current3"
const newId = () => crypto.randomUUID().replaceAll("-", "").slice(0, 12)
function readStorage(storage, key) {
  try { return JSON.parse(storage.getItem(key)) } catch { return null }
}
let lastSaved = "", lastStamp = 0, saveTimer, queuedDraft, saving
function flushDraft() {
  clearTimeout(saveTimer)
  if (!queuedDraft) return saving
  const record = queuedDraft
  queuedDraft = null
  saving = api("/action", { op: "saveDraft", ...record }, true)
    .catch(() => {
      lastSaved = ""
      notify("บันทึกไว้ในเบราว์เซอร์แล้ว แต่ยังบันทึกลงโฟลเดอร์โปรเจกต์ไม่ได้")
    })
  return saving
}
function store() {
  if (s.creatingChannel) return
  if (s.n && !s.projectId) s.projectId = s.id || newId()
  const cursor = { id: s.projectId, home: !s.n }
  sessionStorage.setItem(cursorKey, JSON.stringify(cursor))
  localStorage.setItem(cursorKey, JSON.stringify(cursor))
  if (!s.n) return
  const { links, pages, accounts, ...fields } = s
  const state = { ...fields, productScope, newSearch }
  const signature = JSON.stringify(state)
  if (lastSaved === signature) return
  lastSaved = signature
  lastStamp = Math.max(Date.now(), lastStamp + 1)
  const record = { id: s.projectId, modified: lastStamp, state }
  localStorage.setItem(projectKey(record.id), JSON.stringify(record))
  if (queuedDraft && queuedDraft.id !== record.id) flushDraft()
  queuedDraft = record
  clearTimeout(saveTimer)
  saveTimer = setTimeout(flushDraft, 200)
}
window.addEventListener("pagehide", () => {
  flushDraft()
  if (!s.projectId) return
  sessionStorage.setItem("affiliate.position", JSON.stringify({
    id: s.projectId, step: s.n, top: window.scrollY, pages: $(".page-list")?.scrollTop,
    picker: dialog.scrollTop, preview: viewer.open ? previewList[previewIndex]?.id : null,
    zoom: !!viewer.querySelector(".zoomed"),
  }))
})
document.addEventListener("visibilitychange", () => { if (document.hidden) flushDraft() })
function notify(text) {
  const node = dialog.open ? $("#notice") : $("#toast")
  if (!node) return
  node.hidden = false
  node.textContent = text
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (node.hidden = true), 5500)
}
async function api(path, payload, keepalive = false) {
  const res = await fetch(
    path,
    payload
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), keepalive }
      : {},
  )
  const value = await res.json()
  if (!res.ok) throw Error(value.error || "ไม่พบข้อมูลงาน")
  return value
}
const post = (op, fields = {}) => api("/action", { op, id: s.id, ...fields })
async function refresh() {
  data = await api("/jobs")
}
async function loadJob() {
  const id = s.id
  if (id) {
    const result = await api("/job/" + id)
    if (id === s.id) job = result
  }
}
const busy = () => ["queued", "running"].includes(job?.status.state)
function popup(name, body) {
  $("#popup").innerHTML =
    pair(`<h2 id="dialogTitle">${name}</h2>`, btn("ปิด", "close")) +
    body +
    '<div id="notice" class="orange" role="alert" hidden></div>'
  if (!dialog.open) dialog.showModal()
}
dialog.onclose = () => {
  sessionStorage.removeItem("affiliate.picker")
  modal = ""
  postEdit = null
  deleteTarget = null
  $("#popup").replaceChildren()
}
const thumb = (p, cl = "thumb") => {
  let url = p?.image
  if (!/^https:\/\/[a-z0-9.-]+\.susercontent\.com\//i.test(url || ""))
    return '<span class="' + cl + '">ไม่พบภาพสินค้า</span>'
  return `<img class="${cl}" loading="lazy" referrerpolicy="no-referrer" alt="" src="${esc(url)}">`
}
const cover = st =>
  st.preview
    ? `<span class="cover"><img alt="" src="/reference/${st.id}.jpg"></span>`
    : `<span class="cover" style="--shine:${st.palette[1]}"><img src="/hero.svg" style="transform:rotate(${st.angle}deg)" alt=""></span>`
let routineDraft
function projectTile(j, results = false) {
  const page=s.pages.find(x=>j.pageId ? x.id===j.pageId : j.pageName && x.name===j.pageName)
  const pic=j.cover || page?.picture || j.picture || ""
  const avatar=/^\/channel-cover\/[a-f0-9]{12}\/[a-f0-9]{12}\.jpg$/.test(pic) || /^(?:https:\/\/(?:[a-z0-9-]+\.)*(?:fbcdn\.net|facebook\.com)\/|\/page-avatar\/[a-f0-9]{20}\.jpg$)/i.test(pic)
    ? '<img src="'+esc(pic)+'" alt="" loading="lazy" referrerpolicy="no-referrer">' : ""
  const label=j.name || j.keyword
  const text=j.search_notice || (j.loop!=null ? (j.note || (j.loop?"รอรอบถัดไป":"พักรายวัน")) :
    (states[j.state] || j.state)+(j.step?" · "+names[j.step]:""))
  const head='<span class="page-avatar"><span>'+esc(Array.from(label)[0])+'</span>'+avatar+'</span>'+
    '<span class="job-copy"><b>'+esc(label)+'</b>'+
    '<small class="orange">'+esc(text)+'</small></span>'
  return '<article class="job-tile">'+btn(head,results?"resultJob:"+j.id:"open:"+(j.latest||j.id),"job")+
    '<button type="button" aria-label="จัดการ '+esc(label)+'" class="job-menu" data-do="manage:'+j.id+'">⋯</button>'+
    (!results?'':resultMetrics(j)+
    (j.searchSchedule?.enabled?'<div class="routine-strip"><small>ค้นสินค้า · '+esc(j.searchSchedule.at)+' น.</small>'+btn("หยุดค้น","stopChannel:"+j.id)+'</div>':"")+
    (j.needsRules?'<div class="routine-strip"><small>แคมเปญเดิม</small>'+btn("ตั้งกฎแอด","oldRules:"+j.id)+'</div>':"")+
    (j.configured?'<div class="routine-strip"><small>'+ (j.loop!=null?money(j.limit)+'/วัน · ล่าสุด '+j.active+'/'+j.target+' ชุด':'ตั้งรอบค้นหาและเติมแอด')+'</small>'+
    (j.loop?btn('● ทุกวัน '+esc(j.at),'routine:'+j.id,'loop-on'):btn(j.loop===false?'พักอยู่ · ตั้งค่า':'ตั้งรายวัน','routine:'+j.id))+'</div>':'')+
    "")+'</article>'
}
function dailyHistory(info) {
  if (!info) return ""
  const rows=info.days.map(x=>'<tr><td>'+esc(x.date)+'</td><td>฿'+x.spend.toFixed(2)+'</td><td>'+x.clicks+'</td><td>'+(x.clicks?'฿'+(x.spend/x.clicks).toFixed(2):'—')+'</td><td>'+x.closed+'</td></tr>').join("")
  return (rows?'<div class="daily-scroll"><table><thead><tr><th>วันที่</th><th>ใช้ไป</th><th>คลิก</th><th>CPC</th><th>ปิดตามกฎ</th></tr></thead><tbody>'+rows+'</tbody></table></div><small>รวมทุกแคมเปญในงานจากยอดสะสมล่าสุดที่อ่านได้ในแต่ละวัน</small>':'')+
    (info.runs.length>1?'<details class="round-list"><summary>ประวัติ '+info.runs.length+' รายการ</summary>'+
    info.runs.map(r=>btn(esc(r.date)+' · '+(r.published?'ส่งแล้ว':esc(states[r.state]||r.state))+' · '+r.sets+' ชุด','round:'+r.id,'widebtn')).join("")+'</details>':'')
}
function routinePanel(id,result) {
  routineDraft={id,...result}
  const c=result.config, q=c.query||c, byRule=q.kind?q.kind==="rules":!!c.text
  const times=[channelSearch(id),data.discovery].filter(x=>x?.enabled).map(x=>x.at)
  modal="routine"
  popup("งานรายวัน · "+esc(c.page),'<div class="routine-panel">'+
    pair('<b>บัญชี '+esc(c.account)+'</b>',chip(c.count+' ชุด · '+money(c.unit)+'/ชุด · '+money(c.budget)+'/วัน'))+
    '<small>เก็บชุดเดิมที่ยังเปิดอยู่ แล้วเติมเฉพาะที่ว่างตามงบของโปรเจกต์นี้ หากหาไม่ครบจะใช้เท่าที่ผ่านกฎ</small>'+
    grid(clockField("เริ่มค้นหา · เวลาไทย","loopAt",{id:true,value:c.at})+
    '<label class="field">วิธีค้นหา<select id="loopMethod"><option value="keyword">คีย์เวิร์ด</option><option value="rules" '+(byRule?'selected':'')+'>กฎ AI</option></select></label>')+
    (c.unattended ? clockField("เริ่มยิง","loopLaunch",{id:true,value:c.launch_at||"",optional:true})+
      '<label class="line"><input type="checkbox" id="loopFallback" '+(c.fallback?'checked':'')+'>ใช้คลังสำรอง</label>' : "")+
    (times.length?'<small class="orange" id="loopConflict" data-times="'+esc(times.join(","))+'" '+(times.includes(c.at)?'':'hidden')+'>มีรอบค้นหาอย่างเดียวเวลาเดียวกัน ระบบจะค้นสองรอบ หากต้องการรอบเดียวให้หยุดรอบค้นหาแยกในแท็บสินค้าหรือการค้นหาเดิมของเครื่อง</small>':'')+
    '<div id="loopKeyBox" '+(byRule?'hidden':'')+'><label class="field">คีย์เวิร์ด<input id="loopKey" maxlength="100" value="'+esc(q.keyword||c.keyword)+'"></label><small>ใช้ตัวกรองและการเรียงของงานเดิม · คอมขั้นต่ำ '+esc(c.min_rate)+'%'+(c.flash?' · Flash Sale':'')+(c.extra?' · Extra Comm':'')+'</small></div>'+
    '<div id="loopTextBox" '+(byRule?'':'hidden')+'><label class="field">กฎการเลือกสินค้า<textarea id="loopText" rows="4" maxlength="12000">'+esc(q.text||c.text||channelSearch(id).text||"")+'</textarea></label></div>'+
    grid('<label class="field">สินค้าเคยยิงในเพจนี้<select id="loopDup">'+[["days","ข้ามตามจำนวนวัน"],["never","ไม่ใช้ซ้ำอีก"],["allow","ใช้ซ้ำได้"]].map(([k,v])=>'<option value="'+k+'" '+(c.duplicates===k?'selected':'')+'>'+v+'</option>').join("")+'</select></label>'+
    '<div id="loopPeriod" '+(c.duplicates==="days"?'':'hidden')+'><label class="field">ย้อนหลัง (วัน)<input id="loopDays" type="number" min="1" max="3650" value="'+c.days+'"></label></div>')+
    '<small>ข้ามสินค้าที่กำลังยิงเสมอ · ใช้เทมเพลตและแคปชันที่เลือกไว้</small>'+ruleSummary(c.rules)+
    '<label class="line"><input id="loopPublish" type="checkbox" '+(c.publish?'checked':'')+'>อนุมัติให้เผยแพร่แอดจริงทุกวันตามงบนี้</label>'+
    '<small>หากไม่เลือก จะรอให้ตรวจโพสต์ก่อนยิง เริ่มรอบถัดไปตามเวลาเมื่อเปิด Studio ไว้ การพักหยุดการเติมรอบใหม่ แอดเดิมและกฎ CPC ยังทำงาน</small>'+
    line((c.enabled?btn("พักงานรายวัน","pauseRoutine:"+id):"")+btn(c.enabled?"บันทึกการเปลี่ยนแปลง":"เปิดงานรายวัน","saveRoutine","hot"))+
    dailyHistory(result.history)+'</div>')
}
document.addEventListener("change",e=>{
  if (e.target.id==="loopAt" && $("#loopConflict")) $("#loopConflict").hidden=!$("#loopConflict").dataset.times.split(",").includes(e.target.value)
  if (e.target.id==="loopMethod") {
    $("#loopKeyBox").hidden=e.target.value==="rules"
    $("#loopTextBox").hidden=e.target.value!=="rules"
  }
  if (e.target.id==="loopDup") $("#loopPeriod").hidden=e.target.value!=="days"
})

function channelForm(row) {
  const cover = row?.cover
  return `<div class="channel-form" data-channel="${esc(s.projectId || "")}">
    <span id="channelPreview"></span>
    <label class="field">ชื่อช่อง<input id="projectName" maxlength="80" autocomplete="off" placeholder="เว้นว่างเพื่อใช้ชื่อเพจ" value="${esc(row?.customName || "")}"></label>
    <div class="cover-row" role="group" aria-label="ชื่อและรูปโปรไฟล์">
      <b>ชื่อและรูปโปรไฟล์</b>
      <label><input type="radio" name="coverType" value="page" ${cover?"":"checked"}> ดึงข้อมูลเพจ</label>
      <label><input type="radio" name="coverType" value="file" ${cover?"checked":""}> อัปโหลดภาพเอง</label>
      <input id="channelFile" aria-label="เลือกรูปโปรไฟล์ช่อง" type="file" accept="image/jpeg,image/png,image/webp" ${cover?"":"hidden"}>
    </div>
    ${row ? '<button type="button" data-do="saveProfile" class="profile-save" hidden>บันทึกชื่อและรูป</button>' : ""}
  </div>`
}
function customChannelName() {
  const input = $("#projectName")
  return input.value === input.dataset.pageName ? "" : input.value.trim()
}
function updateProfileSave() {
  const button = $(".profile-save")
  if (!button) return
  const row = data.items.find(x=>x.id===s.projectId)
  const file = $("#channelFile")
  button.hidden = customChannelName() === (row?.customName || "") &&
    (file.hidden ? !row?.cover : Boolean(row?.cover && !file.files.length))
}
function updateChannelPreview(pullPage = false) {
  const row = data.items.find(x=>x.id===s.projectId)
  const page = s.pages.find(p=>p.id===s.page)
  const file = $("#channelFile"), preview = $("#channelPreview")
  const input = $("#projectName")
  file.hidden = $('input[name="coverType"]:checked').value === "page"
  if (page && (pullPage || !customChannelName())) {
    input.value = input.dataset.pageName = page.name
  } else if (!s.page && input.value === input.dataset.pageName) {
    input.value = input.dataset.pageName = ""
  }
  const source = file.hidden ? pagePicture(page) : file.previewURL || row?.cover
  preview.innerHTML = (file.hidden && page?.name ? esc(Array.from(page.name)[0]) : ic(3)) +
    (source ? '<img alt="" referrerpolicy="no-referrer" src="'+esc(source)+'">' : "")
  updateProfileSave()
}
// A click also works when the default radio is already checked.
main.addEventListener("click", event => {
  if (event.target.matches('input[name="coverType"][value="page"]')) updateChannelPreview(true)
})
main.addEventListener("change", event => {
  const file = event.target
  if (file.name === "coverType") updateChannelPreview()
  if (file.id !== "channelFile") return
  const image = file.files[0]
  if (!image) return
  if (file.previewURL) URL.revokeObjectURL(file.previewURL)
  file.previewURL = ""
  if (image.size > 10485760 || !["image/png","image/jpeg","image/webp"].includes(image.type)) {
    file.value = ""
    notify("เลือก JPG, PNG หรือ WebP ไม่เกิน 10 MB")
  } else file.previewURL = URL.createObjectURL(image)
  updateChannelPreview()
})
async function channelValues(id){
  const customName = customChannelName()
  const page = s.pages.find(p=>p.id===s.page)
  // A running server can predate usePageName and still require an actual name.
  const name = customName || Array.from(page?.name?.trim() || "").slice(0,80).join("")
  const profile = {name, usePageName: !customName}
  if($("#channelFile").hidden) return {...profile,cover:"page"}
  const file=$("#channelFile").files[0]
  if(!file){
    if(data.items.find(x=>x.id===id)?.cover) return {...profile,cover:"keep"}
    throw Error("เลือกรูปก่อน หรือกดดึงข้อมูลเพจ")
  }
  const cover=await new Promise((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>resolve(reader.result.split(",")[1])
    reader.onerror=()=>reject(Error("อ่านไฟล์ไม่ได้"))
    reader.readAsDataURL(file)
  })
  return {...profile,cover}
}
function accountProblem() {
  const missing = Object.keys(services).find(key=>!s.links[key])
  if (missing) return "เชื่อมต่อ " + services[missing] + " ก่อน"
  if (!s.pages.some(page=>page.id===s.page)) return "เลือกเพจ Facebook ก่อน"
  if (!s.account.trim() || (s.accounts.length && !s.accounts.includes(s.account))) return "เลือกบัญชีโฆษณาก่อน"
  return ""
}
async function saveChannel() {
  const channel = await channelValues(s.projectId)
  if (s.creatingChannel) {
    const {links, pages, accounts, creatingChannel, ...state} = s
    state.projectId = newId()
    lastStamp = Math.max(Date.now(),lastStamp+1)
    await api("/action",{op:"saveDraft",id:state.projectId,state,modified:lastStamp,channel})
    s.projectId = state.projectId
    delete s.creatingChannel
    lastSaved = ""
  } else {
    const row = data.items.find(item=>item.id===s.projectId)
    const customName = channel.usePageName ? "" : channel.name
    if (!row || (customName === (row.customName || "") && channel.cover === (row.cover ? "keep" : "page"))) return
    await api("/action",{op:"renameProject",id:s.projectId,...channel})
  }
  await refresh()
}
// Keep the square and four-photo examples together in the preview gallery.
const homeExamples = [
  ["c0aee3000020","c0aee3000021"],
  ["c0aee3000050","c0aee3000051"],
  ["c0aee3000080","c0aee3000081"],
  ["c0aee3000040","c0aee3000041"],
]
function exampleStyles() {
  return homeExamples.flat().map(id=>data.styles.find(style=>style.id===id && style.preview)).filter(Boolean)
}
function homeHero() {
  const examples = exampleStyles()
  const photos = examples.filter(style=>style.formats?.includes("square"))
  const slides = photos.map((style,index)=>
    `<img alt="" class="${index===0?"visible":""}" src="/reference/${style.id}.jpg">`).join("")
  const map = steps.slice(1).map((step,index)=>btn(
    `<span class="num">${String(index+1).padStart(2,"0")}</span><b>${names[step]}</b><small>${hints[step]}</small>`,
    "go:"+step)).join("")
  return `<section class="hero affiliate-intro" aria-label="Shopee to Facebook Ads Affiliate">
    <div class="hero-bg">${slides || '<img class="visible fallback" src="/hero.svg" alt="">'}</div>
    <div class="hero-in">
      <span class="badge">ใหม่ · Shopee to Facebook Ads Affiliate</span>
      <h1>ตั้งค่าครั้งเดียว<br>ยิง<span class="orange">แอด</span>ได้ทุกวัน</h1>
      <p>เลือกสินค้าจาก Shopee ด้วยคีย์เวิร์ดหรือกฎของคุณ ให้ AI สร้างภาพและแคปชัน แล้วลงโฆษณา Facebook ตามเวลาและงบที่ตั้งไว้</p>
      <div class="line">${btn("→ เริ่มสร้างช่อง","new","hot")}${examples.length?btn("▶ ดูตัวอย่างโพสต์","examples","glass"):""}</div>
    </div>
    <div class="hero-steps">${map}</div>
  </section>`
}
function home() {
  const saved = data.discovery
  const latest = data.items.find(item => item.id === saved?.latest)
  const channels = data.items.filter(j=>!j.series)
  return (
    homeHero() +
    '<div class="pair channels-head">'+title("ช่องของฉัน",channels.length?"เลือกช่องเพื่อทำต่อจากขั้นเดิม":"ยังไม่มีช่อง")+btn("＋ สร้างช่องใหม่","addChannel","outline")+'</div>' +
    grid(channels.map(j=>projectTile(j)).join(""),"work") +
    (saved?.enabled || latest || saved?.text ? '<details class="legacy-search"><summary>การค้นหาเดิมของเครื่อง</summary><div class="discovery-bar">'+
      (saved.enabled ? '<small>ค้นทุกวัน · '+esc(saved.at)+' น. · '+esc(loopLabel(saved.query))+'</small>'+btn("หยุดค้นรายวัน","stopDiscovery:legacy"):"")+
      (latest ? btn("เปิดผลล่าสุด","open:"+latest.id):"")+(saved.text?'<p>'+esc(saved.text)+'</p>':"")+'</div></details>' : "") +
    (data.daily.enabled
      ? pair(
          chip("งานประจำวัน · " + esc(data.daily.job.keyword) + " " + esc(data.daily.at) + " น."),
          btn("หยุดงานประจำวัน", "stopdaily"),
        )
      : "")
  )
}
function dailySetup() {
  return title("เวลาทำงาน") + box(
    check("ทำงานทุกวัน", "dailyRun") + (s.dailyRun ? stack(
      grid(clockField("เริ่มหาสินค้า · เวลาไทย", "dailyAt") +
        clockField("เริ่มยิง · เวลาไทย", "dailyLaunch", {optional:true})) +
      select("สินค้าเคยยิงในช่องนี้", "dailyDuplicates",
        [["days","เว้นตามจำนวนวัน"],["never","ไม่ใช้ซ้ำ"],["allow","ใช้ซ้ำได้"]]) +
      (s.dailyDuplicates === "days" ? field("เว้น (วัน)", "dailyDays", "30", "number") : "") +
      check("ใช้คลังสำรองเมื่อค้นไม่สำเร็จหรือได้ไม่ครบ", "dailyFallback") +
      check("เริ่มรอบแรกทันทีเมื่อเปิดระบบ", "dailyToday")
    ) : "")
  )
}
const validTime = value => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value)
const twoDigits = n => String(n).padStart(2,"0")
function clockField(label, key, {value=s[key], optional=false, id=false, scale=false}={}) {
  const attribute = id ? "id" : scale ? "data-scale" : "data-field"
  return `<label class="field">${label}<span class="clock-input">
    <input type="text" maxlength="5" ${attribute}="${key}" data-clock aria-haspopup="dialog"
      autocomplete="off" aria-label="${esc(label)}" value="${esc(value)}" ${optional?'data-optional placeholder="เมื่อพร้อม"':'placeholder="00:00"'}>
    <svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/></svg>
  </span></label>`
}
function openClock(input) {
  const pop = document.createElement("div")
  pop.className = "clock-pop"
  pop.popover = "auto"
  pop.setAttribute("role","dialog")
  pop.setAttribute("aria-label",input.getAttribute("aria-label"))
  const column = (label,size) => `<div><small>${label}</small>
    <div class="clock-wheel" role="spinbutton" tabindex="0" aria-label="${label}" aria-valuemin="0" aria-valuemax="${size-1}">
      ${Array.from({length:size},(_,n)=>'<span aria-hidden="true">'+twoDigits(n)+'</span>').join("")}
    </div></div>`
  pop.innerHTML = `<div class="clock-wheels">${column("ชั่วโมง",24)}${column("นาที",60)}</div>
    <div class="clock-actions">${input.hasAttribute("data-optional")?'<button type="button" data-clear>เมื่อพร้อม</button>':""}
    <button type="button" class="hot" data-accept>ตกลง</button></div>`
  const parent = input.closest("dialog") || $("#aff9")
  parent.append(pop)
  pop.addEventListener("beforetoggle",event=>{
    if(event.newState==="closed") {
      input.setAttribute("aria-expanded","false")
      queueMicrotask(()=>pop.remove())
    }
  })
  pop.showPopover()
  input.setAttribute("aria-expanded","true")
  const rect=input.getBoundingClientRect()
  const top=rect.bottom+pop.offsetHeight+12 <= innerHeight ? rect.bottom+6 : rect.top-pop.offsetHeight-6
  pop.style.top=Math.max(6,Math.min(top,innerHeight-pop.offsetHeight-6))+"px"
  pop.style.left=Math.max(6,Math.min(rect.left,innerWidth-pop.offsetWidth-6))+"px"
  const wheels=[...pop.querySelectorAll(".clock-wheel")]
  const initial=(validTime(input.value) ? input.value : "00:00").split(":").map(Number)
  const index=wheel=>Math.max(0,Math.min(wheel.children.length-1,Math.round(wheel.scrollTop/wheel.firstElementChild.offsetHeight)))
  function finish(value) {
    pop.hidePopover()
    input.value=value
    input.focus({preventScroll:true})
    for (const type of ["input","change"]) input.dispatchEvent(new Event(type,{bubbles:true}))
  }
  const accept=()=>finish(wheels.map(w=>twoDigits(index(w))).join(":"))
  wheels.forEach((wheel,i)=>{
    function highlight() {
      const position=index(wheel)
      wheel.setAttribute("aria-valuenow",position)
      wheel.querySelector(".current")?.classList.remove("current")
      wheel.children[position].classList.add("current")
    }
    function selectRow(n) {
      wheel.scrollTop=n*wheel.firstElementChild.offsetHeight
      highlight()
    }
    selectRow(initial[i])
    wheel.onscroll=highlight
    wheel.onclick=e=>{if(e.target.tagName==="SPAN") selectRow(+e.target.textContent)}
    wheel.onkeydown=e=>{
      const n=index(wheel)
      const positions={ArrowUp:n-1,ArrowDown:n+1,Home:0,End:wheel.children.length-1,PageUp:n-5,PageDown:n+5}
      if (Object.hasOwn(positions,e.key)) selectRow(positions[e.key])
      else if (e.key==="ArrowLeft" || e.key==="ArrowRight") wheels[1-i].focus({preventScroll:true})
      else if (e.key==="Enter") accept()
      else return
      e.preventDefault()
    }
  })
  pop.querySelector("[data-accept]").onclick=accept
  const clear=pop.querySelector("[data-clear]")
  if(clear) clear.onclick=()=>finish("")
  wheels[0].focus({preventScroll:true})
}
document.addEventListener("click",e=>{
  if (e.target.matches("input[data-clock]")) openClock(e.target)
})
document.addEventListener("keydown",e=>{
  if(e.target.matches("input[data-clock]") && ["ArrowDown","Enter"].includes(e.key)){
    e.preventDefault()
    openClock(e.target)
  }
})
document.addEventListener("change",e=>{
  if(e.target.matches("input[data-clock]") && /^\d{1,2}[.:]\d\d$/.test(e.target.value)){
    const value=e.target.value.replace(".",":").padStart(5,"0")
    if (e.target.value!==value) {
      e.target.value=value
      e.target.dispatchEvent(new Event("input",{bubbles:true}))
    }
  }
},true)
function accounts() {
  const row=data.items.find(x=>x.id===s.projectId)
  return (
    '<div class="pair account-heading">'+
      title(
        esc(row?.name || "สร้างช่องใหม่"),
        "เลือกเพจและบัญชีโฆษณาสำหรับช่องนี้",
      ) + modeSelect() + '</div>' +
    channelForm(row) +
    grid(
      stack(box(
        "<h3>บัญชีของฉัน</h3>" +
          Object.entries(services)
            .map(([k, label]) =>
              pair(
                `<div><b>${label}</b><br><small class="${accountState[k]?.connected ? "green" : ""}" data-status="${k}">${esc(accountState[k]?.label || "ยังไม่เชื่อมต่อ")}</small>${accountState[k]?.detail ? "<br><small>" + esc(accountState[k].detail) + "</small>" : ""}</div>`,
                accountState[k]?.connected
                  ? btn("ยกเลิก", "disconnect:"+k, "subtle")
                  : btn(
                      k === "meta" && !accountState.ads?.connected ? "เชื่อม Facebook ก่อน" : "เข้าสู่ระบบ",
                      "login:" + k,
                      "",
                      k === "meta" && !accountState.ads?.connected,
                    ),
              ),
            )
            .join(""),
      ) + box(
        "<h3>บัญชีโฆษณา</h3>" +
          (s.accounts.length
            ? select(
                "เลือกบัญชีโฆษณา",
                "account",
                [["","เลือกบัญชีโฆษณา"], ...s.accounts.map((id) => [id, id])],
              )
            : field("เลือกบัญชีโฆษณา", "account", "ชื่อหรือรหัสบัญชี THB")),
      )) +
        box(
          pair("<h3>เลือก 1 เพจ · "+s.pages.length+"</h3>", line(btn("โหลดเพจใหม่","reloadPages","",!accountState.ads?.connected)+btn("＋ สร้างเพจด้วย AI", "newPage"))) +
            (s.pages.length
              ? '<div class="page-list" role="group" aria-label="เพจที่คุณดูแล">' + s.pages.map(pageOption).join("") + '</div>'
              : "<small>" +
                (accountState.ads?.connected
                  ? esc(accountState.ads.note || "ยังไม่พบเพจที่คุณดูแล")
                  : "รอเชื่อม Facebook เพื่อดึงเพจที่ดูแล") +
                "</small>"),
        ),
      "grid account-layout",
    )
  )
}
const modeSelect = () =>
  select("แหล่งข้อมูล", "mode", [
    ["codex", "Shopee + Codex"],
    ["agent", "Shopee + เอเจนต์ภายนอก"],
  ])
let shownVerification = ""
let dismissedRepair = ""
const failureKey = () => s.id + ":" + job?.status.updated + ":" + job?.status.message
const showRepair = () => job?.status.state === "error" && s.n === 2 && dismissedRepair !== failureKey()
function repairPage() {
  const status = job.status
  const service = status.service
  const quotaIssue = service === "meta" && status.error_code === "meta_quota_exhausted"
  const services = {meta:"Meta AI", shopee:"Shopee Affiliate", ads:"Facebook Ads Manager", agent:"เอเจนต์"}
  const name = services[service] || "ระบบ"
  const guide = {
    meta: [
      "เปิด Meta AI ในหน้าต่างของ Studio แล้วตรวจว่าล็อกอินสำเร็จและพิมพ์ข้อความได้",
      "ตรวจข้อความแจ้งเตือนของ Meta AI และแก้ตามสาเหตุที่ระบุ",
      "กลับมาที่หน้านี้แล้วกดทำต่อ ระบบจะใช้ภาพที่สร้างสำเร็จไว้แล้ว",
    ],
    shopee: [
      "เปิด Shopee Affiliate แล้วตรวจว่าล็อกอินสำเร็จและหน้าที่ใช้งานโหลดครบ",
      "ถ้ามี CAPTCHA ให้ยืนยันเองในหน้าต่าง Shopee หากถูกจำกัดการใช้งาน ให้พักก่อน",
      "กลับมาที่หน้านี้แล้วกดทำต่อ ระบบจะใช้ลิงก์ที่สร้างสำเร็จไว้แล้ว",
    ],
    ads: [
      "เปิด Ads Manager แล้วตรวจบัญชี เพจ และข้อความแจ้งเตือนของ Meta",
      "ตรวจงบและสถานะโฆษณาในบัญชี โดยเฉพาะกรณีที่ส่งคำขอเผยแพร่ไปแล้ว",
      status.stage === "publish" ? "ตรวจผลการเผยแพร่ก่อนดำเนินการเพิ่มเติม" : "เมื่อแก้ไขแล้วกลับมากดทำต่อ",
    ],
    agent: [
      "ตรวจว่าเอเจนต์ที่เลือกพร้อมใช้งาน และบัญชียังมีโควตา",
      "ถ้าใช้ Codex ให้ตรวจการลงชื่อเข้าใช้ CLI ถ้าใช้เอเจนต์ภายนอก ให้ตรวจว่าตัวรับงานยังทำงานอยู่",
      "เมื่อพร้อมแล้วกดทำต่อ",
    ],
  }
  const steps = quotaIssue ? [
    "Meta AI แจ้งว่าโควตาหรือเครดิตไม่เพียงพอ ให้กดจัดการโควตา Meta AI",
    "ตรวจแพ็กเกจและโควตาในหน้า Meta One ของบัญชีที่ใช้สร้างภาพ",
    "เมื่อใช้งานได้แล้ว กลับมากดแก้แล้ว ทำต่อ",
  ] : guide[service] || ["อ่านรายละเอียดข้อผิดพลาดและ Log ด้านล่าง", "ตรวจการเชื่อมต่อและข้อมูลที่กรอก แล้วกดทำต่อเมื่อพร้อม"]
  const saved = job.saved_work || {}
  return title("แก้ไขปัญหา", esc(job.job.keyword) + " · งานหยุดรอให้ตรวจสอบ") +
    '<div class="repair-page">' +
      box('<div class="repair-head">' + ic(6) + '<div><h3>' + esc(name) + ' ต้องตรวจสอบ</h3>' +
        '<p role="alert">' + esc(status.message) + '</p></div></div>' +
        '<ol class="repair-steps">' + steps.map(text => '<li>' + text + '</li>').join("") + '</ol>' +
        line((quotaIssue
          ? '<a class="repair-quota" href="https://accountscenter.meta.com/meta_one" target="_blank" rel="noopener noreferrer">จัดการโควตา Meta AI</a>' : "") +
          (["meta","ads","shopee"].includes(service)
          ? btn("เปิด " + name + " เพื่อแก้ไข", "openRepair", quotaIssue ? "" : "hot") : "") +
          (status.stage !== "publish" || job.can_retry_publish ? btn("แก้แล้ว ทำต่อ", "repairRetry") : "") +
          (status.stage === "regenerate" && job.retake ? btn("เก็บภาพเดิม","chooseRetake:keep") : "")) +
        '<small>หน้าต่างแก้ปัญหาจะเปิดค้างไว้จนกดทำต่อ หากยังยืนยันตัวตนไม่ผ่านจะเก็บหน้าต่างนั้นไว้</small>') +
      box('<h3>งานที่บันทึกไว้</h3>' +
        pair("ลิงก์ Shopee", '<b>' + (saved.links || 0) + ' ลิงก์</b>') +
        pair("ภาพที่สร้างแล้ว", '<b>' + (saved.frames || 0) + ' ภาพ</b>') +
        pair("สินค้าที่ทำครบ", '<b>' + (saved.products || 0) + ' / ' + (job.campaign?.sets.length || job.job.count) + '</b>') +
        '<small>ทำต่อจากส่วนที่ค้างไว้ในโปรเจกต์นี้</small>') +
    '</div>' +
    '<details class="repair-log"><summary>ดู Log ล่าสุด</summary><div>' +
      (job.events || []).slice(-8).reverse().map(e => '<p><small>' + esc(when(e.time)) + '</small><br>' + esc(e.message) + '</p>').join("") +
    '</div></details>'
}
function syncVerification() {
  if (s.n >= 7) {
    if (dialog.open && modal === "verification") dialog.close()
    return
  }
  const request = [2, 7, 8].includes(s.n) && job?.status.verification
  if (!request) {
    if (modal === "verification" && dialog.open) dialog.close()
    // A search can return partial results after the provider has closed its tab.
    const status = job?.status
    if (s.n === 2 && !dialog.open && !newSearch && status?.partial_reason === "captcha" &&
        ["search", "extend"].includes(status.stage) && ["empty", "choosing"].includes(status.state)) {
      const key = "affiliate.shopee.notice." + s.id
      if (sessionStorage.getItem(key) !== status.updated) {
        sessionStorage.setItem(key, status.updated)
        modal = "searchVerification"
        popup("Shopee ขอให้ยืนยัน CAPTCHA",
          "<p>การค้นหาหยุดแล้ว ระบบเก็บผลที่ได้ไว้ให้ เปิด Shopee เพื่อยืนยันตัวตนแล้วกลับมาค้นหาเพิ่มได้</p>" +
          btn("เปิด Shopee", "verifySearch", "hot"))
      }
    }
    return
  }
  if (dialog.open && modal !== "verification" || shownVerification === request.id) return
  shownVerification = request.id
  modal = "verification"
  const links = request.source === "links"
  popup("Shopee ขอให้ยืนยัน CAPTCHA",
    '<div class="verification-note">' + ic(1) +
      '<div><b>' + (links ? "พักการสร้างลิงก์ชั่วคราว" : "พักการค้นหาสินค้าชั่วคราว") + '</b>' +
      '<p>ยืนยันตัวตนในหน้าต่าง Shopee ที่เปิดไว้ แล้วระบบจะทำงานต่ออัตโนมัติ</p></div></div>' +
    (links ? btn("ไปที่หน้าต่าง Shopee", "focusShopee", "hot") : btn("รับทราบ", "close", "hot")) +
    '<small role="status">กำลังรอการยืนยัน · กรุณาเปิดหน้าต่าง Shopee ค้างไว้</small>')
}
function feedback() {
  const t = job?.status
  if (!t) return ""
  if (t.verification) return pair('<b class="orange">รอยืนยัน CAPTCHA ในหน้าต่าง Shopee</b>',
    btn("ดูวิธียืนยัน", "showVerification"))
  return pair(
    `<div role="status" class="${t.state === "error" ? "error" : "dim"}">${esc(t.message)}${t.partial && ["search","extend"].includes(t.stage) ? " · ได้ข้อมูลเพียงบางส่วน" : ""}</div>`,
    t.state === "error" ? btn("แก้ไขปัญหา", "repair") :
      t.state === "agent" && t.stage !== "publish" ? btn("ทำต่อ", "retry") : "",
  )
}
let productScope = "all"
let newSearch = false
function productRows() {
  const pool = sortedProducts()
  if (productScope === "picked") return pool.filter(p => s.keys.includes(p.key))
  if (productScope === "recent" && job?.status.added) {
    const recent = new Set(job.candidates.slice(-job.status.added).map(p => p.key))
    return pool.filter(p => recent.has(p.key))
  }
  return pool
}
function productSearch(adding, waiting) {
  const fieldName = adding ? "more_keywords" : "keyword"
  const prompt = adding ? "ค้นสินค้าเพิ่ม คั่นหลายคำด้วยจุลภาค" : "ค้นหาหมวดหมู่หรือชื่อสินค้า"
  const options = [
    s.extra ? "Extra Comm" : "", s.flash ? "Flash Sale" : "",
    +s.min_rate > 0 ? "คอมขั้นต่ำ " + esc(s.min_rate) + "%" : "",
  ].filter(Boolean)
  const filters = adding
    ? options.map(chip).join("")
    : check("Extra Comm", "extra") + check("Flash Sale", "flash") +
      `<label class="commission-filter">คอมขั้นต่ำ <input type="number" data-field="min_rate" value="${esc(s.min_rate)}" placeholder="0" min="0" max="100" step="0.01"> %</label>`
  const both = s.extra && s.flash ? "<small>สินค้าต้องมีทั้งสองโปร</small>" : ""
  return `<section class="catalog-search">
    <div class="query-bar">
      <label>${ic(10)}<input type="search" data-field="${fieldName}" value="${esc(s[fieldName])}" aria-label="${prompt}" placeholder="${prompt}" ${waiting ? "disabled" : ""}></label>
      ${adding ? btn("ค้นเพิ่ม", "extend", "", waiting) : ""}
    </div>
    ${filters ? '<div class="query-options">' + filters + both + '</div>' : ""}
  </section>`
}
function channelSearch(id=s.projectId){
  return data.items.find(x=>x.id===id)?.searchSchedule || {}
}
async function updateSearch(op,fields={}){
  await flushDraft()
  const channelId=s.projectId
  const saved=await post(op,{...fields,channelId})
  let item=data.items.find(x=>x.id===channelId)
  if(!item){
    await refresh()
    item=data.items.find(x=>x.id===channelId)
  }
  if(item) item.searchSchedule=saved
}
function discoveryText() {
  return s.discoveryText ?? (!newSearch && job?.job.discovery_text || channelSearch()?.text || "")
}
function ruleFilters(validate=false) {
  const saved = channelSearch()?.rule_filters || job?.job.discovery_filters || {}
  const filters = {extra:s.rule_extra ?? saved.extra ?? false, flash:s.rule_flash ?? saved.flash ?? false,
    min_rate:Number(s.rule_min_rate ?? saved.min_rate ?? 0)}
  if (validate && (!Number.isFinite(filters.min_rate) || filters.min_rate < 0 || filters.min_rate > 100))
    throw Error("กรอกค่าคอมขั้นต่ำระหว่าง 0–100%")
  return filters
}
function loopLabel(query) {
  return query?.kind === "keyword" ? "คีย์เวิร์ด · " + query.keyword : "ตามกฎ AI"
}
function keywordQuery() {
  const keyword = s.keyword.trim()
  const minimum = Number(s.min_rate)
  if (!keyword || keyword.length > 100) throw Error("กรอกคีย์เวิร์ด 1–100 ตัวอักษร")
  if (!Number.isFinite(minimum) || minimum < 0 || minimum > 100)
    throw Error("กรอกค่าคอมขั้นต่ำระหว่าง 0–100%")
  return {keyword, count:selectionLimit(), min_rate:minimum, sort:s.sort, extra:s.extra, flash:s.flash}
}
function searchControls(waiting, adding) {
  if (s.dailyRun) return ""
  const saved = channelSearch() || {}
  const active = saved.enabled
  const byRule = s.searchTab === "rules"
  const selected = byRule ? "ตามกฎ AI" : "คีย์เวิร์ด"
  const action = byRule ? "discoverNow" : "search"
  const catalog = job?.catalog || data.catalog
  const latest = data.items.find(item => item.id === saved.latest && item.id !== s.id)
  const spec = saved.query
  const savedFilters = spec?.kind === "keyword" ? [
    spec.extra && "Extra Comm", spec.flash && "Flash Sale", spec.min_rate && "คอม ≥ "+spec.min_rate+"%",
    productSorts.find(([id]) => id === spec.sort)?.[1]
  ].filter(Boolean).join(" · ") : spec?.text
  const schedule = s.showDiscoveryTime ? `<div class="discovery-time">
    ${spec ? `<details><summary>${active ? "ลูปที่ใช้อยู่" : "ลูปล่าสุด"} · ${esc(loopLabel(spec))} · ${esc(saved.at)} น.</summary>
      <p>เลือก ${esc(spec.count)} ตัว · ${esc(savedFilters)}</p></details>` : ""}
    <div class="discovery-bar">
      ${clockField("เวลาค้นหาทุกวัน","discoveryTime",{value:s.discoveryTime ?? saved.at ?? "08:00"})}
      ${active ? btn("เปลี่ยนเฉพาะเวลา", "rescheduleDiscovery") : ""}
      ${btn(active ? "อัปเดตลูปจากแท็บนี้" : "เริ่มลูปรายวัน", "scheduleDiscovery", "", waiting)}
      ${active ? btn("หยุดค้นรายวัน", "stopDiscovery", "subtle") : ""}
    </div>
    <small>${active ? "อัปเดตลูปจะเปลี่ยนไปใช้" : "ทุกวันจะใช้"}${byRule ? "กฎที่กรอกไว้" : "คีย์เวิร์ด “<b data-query-label>"+esc(s.keyword)+"</b>” และตัวกรองที่เลือก"} · เปิด Studio ไว้ให้ Codex ค้นหา แล้วดูผลในงานของฉัน</small>
  </div>` : ""
  return `<section class="catalog-search search-controls" aria-label="รอบค้นหาสินค้า">
    <div class="discovery-bar">
      <div class="loop-info"><b>${active ? "↻ ค้นทุกวัน "+esc(saved.at)+" น." : "รอบค้นหา"}</b>
        <small>${active ? esc(loopLabel(spec))+" · เวลาไทย" : "ค้นครั้งเดียว หรือตั้งให้ค้นทุกวันจากแท็บที่เลือก"}</small></div>
      ${active?btn("จัดการลูปเดิม", "toggleDiscoveryTime", "time-rule"):""}
      ${btn(ic(10)+(waiting ? "กำลังค้นหา…" : "หาเลย"), action, "hot", waiting)}
    </div>
    ${schedule}
    ${active ? "<small>ถ้า Shopee จำกัดการค้นหา ระบบจะเก็บผล คัดจากคลัง และพักก่อนค้นต่อ หากพบ CAPTCHA ต้องยืนยันเอง</small>" : ""}
    ${active && !byRule ? "<small>“หาเลย” ทดสอบ"+selected+"ครั้งเดียว ไม่เปลี่ยนลูปรายวัน</small>" : ""}
    ${adding && !byRule ? "<small>หาเลยค้นคำเดิมในงานใหม่ · ใช้ช่องค้นเพิ่มเพื่อรวมสินค้าในงานนี้</small>" : ""}
    ${latest ? btn("เปิดผลรายวันล่าสุด · " + esc(saved.last) + " · " + esc(latest.search_notice || states[latest.state]), "open:"+latest.id, "subtle") : ""}
  </section>`
}
function discoveryPanel(waiting) {
  const text = discoveryText()
  const filters = ruleFilters()
  const saved=channelSearch()
  const preview=saved.preview?.text===saved.text ? saved.preview?.plan : null
  const plan = !newSearch && job?.job.discovery_plan
  const current=plan && job.job.discovery_text===saved.text && ["extra","flash","min_rate"].every(k=>job.job.discovery_filters?.[k]===saved.rule_filters?.[k])
  const editor = `<label class="discovery-label">กฎการเลือกสินค้า
      <textarea data-field="discoveryText" rows="7" maxlength="12000" placeholder="เพิ่มกฎการเลือกสินค้า" ${waiting ? "disabled" : ""}>${esc(text)}</textarea></label>
    <div class="rule-toolbar"><div class="query-options">
      <label class="line"><input type="checkbox" data-check="rule_extra" ${filters.extra ? "checked" : ""} ${waiting ? "disabled" : ""}>Extra Comm</label>
      <label class="line"><input type="checkbox" data-check="rule_flash" ${filters.flash ? "checked" : ""} ${waiting ? "disabled" : ""}>Flash Sale</label>
      <label class="commission-filter">คอมขั้นต่ำ <input type="number" data-field="rule_min_rate" value="${esc(s.rule_min_rate ?? filters.min_rate)}" min="0" max="100" step="0.01" ${waiting ? "disabled" : ""}> %</label>
    </div>
      ${s.dailyRun?"":btn("บันทึกกฎ", "saveDiscovery", "hot save-rule", waiting)}
    </div>`
  return `<section class="catalog-search discovery">
    ${editor}
    ${preview && !current ? discoverySummary(preview,saved.rule_filters,"กฎที่บันทึกไว้") : plan ? discoverySummary(plan,{min_rate:job.job.min_rate},"กฎของผลรอบนี้") : ""}
  </section>`
}
function discoverySummary(p,filters={},label="กฎของผลรอบนี้") {
  const comm = [p.rate && p.rate+"%", p.baht && "≈ "+money(p.baht)+"/ชิ้น"].filter(Boolean)
  const limits = [
    p.min_price && "เริ่ม "+money(p.min_price), p.max_price && "ไม่เกิน "+money(p.max_price),
    p.sold_total && "ขายสะสม ≥ "+p.sold_total.toLocaleString("th-TH"),
    p.sold_month && "ต่อเดือน ≥ "+p.sold_month.toLocaleString("th-TH"),
    p.rating && "★ ≥ "+p.rating, comm.length && "คอม ≥ "+comm.join(p.commission === "or" ? " หรือ ≥ " : " และ ≥ "),
    (p.extra || filters.extra) && "Extra Comm", (p.flash || filters.flash) && "Flash Sale",
    filters.min_rate && "คอมขั้นต่ำ "+filters.min_rate+"%",
  ].filter(Boolean)
  return `<div class="discovery-summary">
    <div class="line" role="status"><b>${label}</b>${limits.map(x=>chip(esc(x))).join("")}</div>
    ${p.groups?.length?'<small>หมวดสินค้า · '+esc(p.groups.join(" → "))+'</small>':""}
    ${p.manual?.length?'<small>ต้องดูเพิ่มเอง · '+esc(p.manual.join(" · "))+'</small>':""}
  </div>`
}
function selectionPanel(pool, waiting) {
  const goal = selectionLimit()
  const selected = s.keys.map(key => pool.find(p => p.key === key)).filter(Boolean)
  const remaining = goal - selected.length
  const fill = Math.min(remaining, pool.length - selected.length)
  const action = !remaining ? "เลือกครบแล้ว" : fill > 0
    ? (count() ? "เติมอีก " : "เลือก ") + fill + " ตัวตามลำดับ"
    : s.searchTab === "rules" ? "แก้กฎเพื่อค้นใหม่" : pool.length ? "ค้นสินค้าเพิ่ม" : "ค้นหาสินค้า"
  return `<aside class="basket">
    ${pair('<h3>สินค้าที่เลือก</h3>', '<b class="basket-count" aria-live="polite">' + count() + ' / ' + goal + '</b>')}
    <div class="goal-line">จำนวนที่ต้องการ
      <div class="goal-step">
        ${btn("−", "quantity:down", "", goal <= 1)}
        <input type="number" data-field="selection_count" min="1" max="10" step="1" value="${goal}" aria-label="จำนวนสินค้าที่ต้องการ 1 ถึง 10 ตัว">
        ${btn("+", "quantity:up", "", goal >= 10)}
      </div>
    </div>
    ${pool.length ? btn(ic(fill || !remaining ? 12 : 10) + action, fill ? "best" : "focusSearch", "fill-picks", !remaining || waiting || newSearch) : ""}
    ${selected.length ? `<div class="basket-items">${selected.map((p, i) =>
      `<div>${thumb(p, "mini-photo")}<span>${esc(p.name)}<small>${money(p.estimate)} / ชิ้น</small></span><button type="button" data-do="remove:${i}" aria-label="เอา ${esc(p.name)} ออก">×</button></div>`
    ).join("")}</div>` + pair('<small>ยังเลือกได้อีก ' + remaining + ' ตัว</small>', btn("ล้างทั้งหมด", "clear", "subtle"))
    : '<div class="basket-empty">' + ic(2) + '<span>แตะสินค้าเพื่อเลือก</span><small>รายการที่เลือกจะอยู่ตรงนี้</small></div>'}
  </aside>`
}
function productCard(p, i) {
  const on = s.keys.includes(p.key)
  const tags = [p.extra ? "Extra" : "", p.flash ? "Flash" : ""].filter(Boolean)
  return `<button type="button" data-do="item:${i}" class="offer${on ? " on" : ""}" aria-pressed="${on}">
    <span class="offer-image">${thumb(p, "photo")}<span class="tick">${on ? ic(12) : ""}</span>
      ${tags.length ? '<span class="offer-tags">' + tags.join(" · ") + '</span>' : ""}</span>
    <span class="offer-copy">
      <span class="title" title="${esc(p.name)}">${esc(p.name)}</span>
      ${p.catalog_at ? '<small class="orange">จากคลัง · '+esc(when(p.catalog_at))+'</small>' : ""}
      ${p.group ? '<small class="orange">'+esc(p.group)+'</small>' : ""}
      ${p.group && !p.stock_known ? "<small>ต้องเช็กสต็อก</small>" : ""}
      <span class="offer-stats"><b>${money(p.price)}</b><small>${p.group ? "★ "+esc(p.rating ?? "—")+" · สะสม "+(p.sold_total?.toLocaleString("th-TH") ?? "—") : "ขาย "+Number(p.sold).toLocaleString("th-TH")}</small></span>
      <span class="offer-commission"><b>คอม ${esc(p.rate)}%</b><span>≈ ${money(p.estimate)}</span></span>
    </span>
  </button>`
}
function products() {
  const pool = sortedProducts()
  const state = job?.status.state
  const waiting = busy() || state === "agent"
  const adding = !newSearch && job && (["choosing", "empty"].includes(state) || job.status.stage === "extend")
  const rows = productRows()
  const byRule = s.searchTab === "rules"
  const methods = '<div class="result-tabs discovery-tabs" role="group" aria-label="วิธีค้นหาสินค้า">' +
    [["keyword","คีย์เวิร์ด"],["rules","ค้นหาตามกฎ"]].map(([key,label]) =>
      `<button type="button" data-do="searchTab:${key}" aria-pressed="${s.searchTab === key}" class="${s.searchTab === key ? "current" : ""}" ${waiting ? "disabled" : ""}>${label}</button>`).join("") + '</div>'
  if (s.dailyRun) return title("ตั้งค่าสินค้า") + methods +
    (byRule?discoveryPanel(false):productSearch(false,false)) +
    box(grid(field("จำนวนสินค้าต่อรอบ · สูงสุด 10", "selection_count", "10", "number") +
      (!byRule?select("เรียงสินค้า", "sort", productSorts):"")))
  const heading = adding ? esc(job.job.keyword) : newSearch ? "เริ่มค้นหาใหม่" : "ค้นหาสินค้า"
  const top = pair('<h2>' + heading + '</h2>', waiting ? "" : newSearch
    ? btn("กลับไปผลเดิม", "cancelSearch", "subtle")
    : adding ? btn("เริ่มค้นใหม่", "freshSearch", "subtle") : "")
  const notices = []
  if (adding && !waiting) {
    const archived = pool.filter(p=>p.catalog_at).length
    if (archived || job.job.catalog_only)
      notices.push("จากคลัง "+archived+" รายการ · เช็กราคา สต็อก และค่าคอมอีกครั้งก่อนใช้")
    if (job.status.catalog_error) notices.push("คัดจากคลังไม่สำเร็จ · "+job.status.catalog_error)
    if (job.status.stage === "extend" && job.status.added === 0) notices.push(job.status.message)
    else if (state === "empty" && !job.status.partial) notices.push(byRule ? "ยังไม่พบสินค้าที่ตรงกฎ ลองปรับกฎแล้วกดหาเลย" : "ยังไม่พบสินค้า ลองเพิ่มคำค้นอื่น")
    if (job.status.retry_at) {
      notices.push("Shopee จำกัดคำขอ · เก็บผลแล้ว จะค้นต่อ " + when(job.status.retry_at))
    } else if (job.status.partial_reason === "captcha" || job.status.partial_reason === "not_logged_in") {
      notices.push("กรุณายืนยันตัวตนใน Shopee แล้วเริ่มค้นใหม่")
    } else if (["antibot","http_429","verify_traffic"].includes(job.status.partial_reason)) {
      notices.push("Shopee จำกัดคำขอ · หยุดค้นรอบนี้แล้ว เก็บผลที่ได้ไว้ให้")
    } else if (job.status.partial_reason === "unavailable") notices.push("เชื่อมต่อ Shopee ไม่สำเร็จ · "+(job.status.search_note || "ตรวจการเข้าสู่ระบบ"))
    else if (job.status.partial) notices.push("Shopee ส่งผลมาเพียงบางส่วน")
  }
  const status = waiting || state === "error" ? feedback()
    : notices.length ? '<small role="status">' + esc(notices.join(" · ")) + '</small>' +
      (["captcha","not_logged_in"].includes(job.status.partial_reason) ? btn("เปิด Shopee เพื่อยืนยัน","verifySearch") : "") : ""
  const tabs = btn("ทั้งหมด " + pool.length, "scope:all", productScope === "all" ? "current" : "") +
    (job?.status.added > 0 ? btn("เพิ่มล่าสุด " + job.status.added, "scope:recent", productScope === "recent" ? "current" : "") : "") +
    btn("เลือกแล้ว " + count(), "scope:picked", productScope === "picked" ? "current" : "")
  const toolbar = `<div class="list-tools"><div class="result-tabs">${tabs}</div>
    <div class="list-actions">${select("เรียงตาม", "sort", byRule ? [["priority","ตามลำดับหมวดในกฎ"], ...productSorts] : productSorts)}
      ${btn("เลือกทั้งหมด " + Math.min(pool.length, selectionLimit()) + " ตัว", "selectAll", "hot", waiting || count() >= Math.min(pool.length, selectionLimit()))}</div></div>`
  const results = pool.length && adding
    ? toolbar + (rows.length ? grid(rows.map(productCard).join(""), "product")
      : '<div class="catalog-empty">ยังไม่ได้เลือกสินค้า' + btn("ดูสินค้าทั้งหมด", "scope:all") + '</div>')
    : waiting || state === "error" ? ""
    : adding || byRule ? "" : `<div class="search-start">${select("เรียงสินค้าตาม", "sort", productSorts)}
      ${newSearch ? "<small>ผลเดิมจะเก็บไว้ในงานของฉัน</small>" : ""}</div>`
  return `<div class="catalog-layout"><div class="catalog-main">${top}${searchControls(waiting, adding)}${methods}${byRule ? discoveryPanel(waiting, adding) : productSearch(adding, waiting)}${status}${results}</div>
    ${selectionPanel(pool, waiting)}</div>`
}
function creative() {
  const cards = imageFormats.map(k => {
    const on = s.formats.includes(k)
    const description = k === "square" ? "1 ภาพสี่เหลี่ยมต่อโพสต์" : "สร้างภาพแยก 4 ใบ ลงพร้อมกันในโพสต์เดียว"
    const chosen = selectedStyles(k)
    const label = chosen.length > 1 ? "สุ่มจาก " + chosen.length + " เทมเพลต" : esc(chosen[0].name)
    return box(
      pair("<h3>" + formats[k] + "</h3>", btn(on ? "✓ เปิด" : "ปิด", "toggle:" + k, on ? "on" : "")) +
      (on
        ? btn(cover(chosen[0]) + "<b>" + label + "</b><small>" + description +
              '</small><span class="orange">เลือกเทมเพลต ' + ic(13) + '</span>', "pick:" + k, "pick-cover")
        : "<small>ปิดรูปแบบนี้อยู่</small>")
    )
  })
  return (
    pair(title("เลือกรูปแบบโพสต์", "เลือกได้หลายเทมเพลต ระบบจะสุ่มให้แต่ละสินค้าเมื่อเริ่มสร้าง"), chip(numAds() + " โฆษณา")) +
    grid(cards.join(""), "creative-cards") +
    '<div class="locked-video" aria-disabled="true"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/></svg>วิดีโอ <small>ยังไม่เปิดใช้งาน</small></div>'
  )
}
function captions() {
  const p = job?.candidates?.find((p) => s.keys.includes(p.key)) || {name:"สินค้า",price:"ราคาจาก Shopee"}
  return (
    pair(
      title("เลือกสไตล์แคปชัน", "สุ่มแยกแต่ละโพสต์"),
      chip(s.captions.length + " แบบ"),
    ) +
    grid(
      data.captions
        .map(([n, t], i) =>
          btn(
            "<b>" +
              pick(s.captions.includes(i)) +
              n +
              "</b><small>" +
              esc(t.replace("{สินค้า}", p.name).replace("{ราคา}", p.price)) +
              "</small>",
            "cap:" + i,
            "tile " + (s.captions.includes(i) ? "on" : ""),
          ),
        )
        .join(""),
    ) +
    box(
      `<label>เขียนเอง<textarea data-field="custom" rows="2" maxlength="1200" placeholder="ใส่ {สินค้า} หรือ {ราคา} เพื่อแทนค่าตามรายการ">${esc(s.custom)}</textarea></label>` +
        check("ใช้ข้อความนี้ทุกโพสต์แทนการสุ่ม", "fixed"),
    )
  )
}
let exposure = null
let recipeDraft = {}, recipePrompt = ""
function bangkokDay(offset = 0) {
  return new Date(Date.now() + (7 + offset * 24) * 3600000).toISOString().slice(0, 10)
}
function startValue() {
  return s.start_mode === "immediate" ? null : s.start_date + "T" + s.start_time
}
function startError() {
  if (s.start_mode === "immediate") return ""
  if (!validTime(s.start_time)) return "เลือกเวลาเริ่มยิงแบบ 24 ชั่วโมง"
  const value = Date.parse(startValue() + ":00+07:00")
  if (!Number.isFinite(value)) return "ระบุวันที่และเวลาเริ่มยิงแอดให้ครบ"
  return value <= Date.now() ? "เลือกวันและเวลาหลังเวลาปัจจุบันตามเวลาไทย" : ""
}
function startLabel(mode, at) {
  if (mode === "immediate") return "เริ่มทันทีเมื่อเผยแพร่"
  if (!at) return ""
  const date = new Date(at.length === 16 ? at + ":00+07:00" : at)
  if (Number.isNaN(date.getTime())) return "กรุณาระบุเวลาใหม่"
  return date.toLocaleString("th-TH", {
    dateStyle: "medium", timeStyle: "short", hourCycle: "h23", timeZone: "Asia/Bangkok",
  }) + " น. (ไทย)"
}
function recipeCard(recipe = currentRecipe(), inPicker = false) {
  const numbers = [[1, "แคมเปญ"], [adSetGoal(), "ชุดโฆษณา"], [numAds(), "โฆษณา"]]
  const standard = recipe.id === "traffic"
  return btn(
    `<span class="recipe-title"><span>${ic(5)} ${standard ? "ทดสอบสินค้า" : esc(recipe.name)}</span>${inPicker ? (recipe.id === s.recipe ? "✓ เลือกอยู่" : "เลือก") : ic(13)}</span>
     <span class="recipe-diagram">${numbers.map(([number, label]) =>
       `<span><b>${number}</b>${label}</span>`).join(ic(9))}</span>
     <span class="recipe-note">${standard ? "จำนวนผู้เข้าชม" : esc(recipe.description)} · 1 ชุดต่อสินค้า · ${s.formats.length} คอนเทนต์ต่อชุด</span>`,
    inPicker ? "recipe:" + recipe.id : "adrecipe", "recipe-card" + (inPicker && recipe.id === s.recipe ? " on" : ""),
  )
}
function schedulePanel() {
  const scheduled = s.start_mode === "scheduled"
  const modes = [["immediate", "เริ่มทันที"], ["scheduled", "กำหนดวันและเวลา"]]
  return `<div class="block ad-schedule">
    <div class="schedule-left">
      <h3>เวลาเริ่มยิงแอด <small id="start-summary">${scheduled && !startError() ? startLabel(s.start_mode, startValue()) : "เวลาไทย"}</small></h3>
      <div class="schedule-switch" role="group" aria-label="เวลาเริ่มยิงแอด">
        ${modes.map(([id,label]) => `<button type="button" aria-pressed="${id === s.start_mode}" data-do="timing:${id}">${label}</button>`).join("")}
      </div>
    </div>
    ${scheduled ? `<div class="schedule-fields">
        <label class="field">วันที่เริ่ม<input type="date" data-field="start_date" min="${bangkokDay()}" value="${esc(s.start_date)}" required></label>
        ${clockField("เวลาเริ่ม", "start_time")}
        <small id="schedule-error" role="alert" class="error">${startError()}</small>
      </div>` : "<small>เริ่มทันทีเมื่อเผยแพร่และโฆษณาผ่านการตรวจของ Meta</small>"}
  </div>`
}
function ads() {
  return (
    title("สูตรยิงแอดและงบประมาณ", "เลือกสูตรและตั้งงบต่อสินค้า") +
    grid(
      box(
        pair("<h3>สูตรการยิง</h3>", btn("เลือกสูตร", "adrecipe")) +
        recipeCard() +
        '<small>✓ แยก Sub ID ตามชิ้นงานอัตโนมัติ</small>',
      ) +
      box(
        field("งบต่อสินค้า / วัน (บาท)", "unitBudget", "ระบุงบต่อสินค้า", "number", "big") +
        '<div id="allocation" aria-live="polite">' + allocation() + "</div>" +
        "<small>ยอดใช้จริงใน Meta อาจสูงหรือต่ำกว่างบรายวัน</small>" +
        btn("ตรวจงบชุดที่เปิดอยู่ใน Ads Manager", "exposure"),
      ), "grid ad-settings",
    ) +
    (s.dailyRun
      ? "<small>เมื่อเปิดระบบ จะเผยแพร่อัตโนมัติตามเพจ บัญชี งบ และเวลาที่ตั้งไว้</small>"
      : schedulePanel()) + rules()
  )
}
function allocation() {
  if (budgetError()) return '<small class="error">'+budgetError()+'</small>'
  return stack(
    pair("งบรวมต่อวัน", '<b class="numbers orange">' + money(planned()) + '</b>') +
      '<small>'+adSetGoal()+' สินค้า × '+money(s.unitBudget)+' ต่อสินค้า · ทุกรูปแบบโพสต์ใช้งบชุดเดียวกัน</small>' +
      (exposure?.account === s.account
        ? pair("งบเดิมที่เปิด · " + when(exposure.stamp), "<b>" + money(exposure.total) + "</b>") +
          pair("รวมหลังเพิ่มรอบนี้", "<b>" + money(exposure.total + planned()) + "</b>") +
          (exposure.limit == null
            ? ""
            : pair("เพดานรวมบัญชี", "<b>" + money(exposure.limit) + "</b>") +
              (exposure.total + planned() > exposure.limit
                ? '<b class="error">เกินเพดานรวม จะไม่เผยแพร่</b>'
                : ""))
        : ""),
  )
}
let scalePrompt = "", scaleDraft = null
function scaleCard(r, picker = false) {
  const selected = r.id === s.scale_recipe
  const metrics = [[r.start_time, "เริ่มตรวจ"], [r.interval_minutes + " นาที", "ตรวจทุก"], ["+" + money(r.increment), "ทุก " + r.step_units + " ชิ้น"]]
  const pause = r.zero_checks === 1 ? "ไม่มียอด ปิดทันที" : "ไม่มียอด " + r.zero_checks + " รอบติดกัน ปิดชุด"
  return btn(
    `<span class="recipe-title"><span>${ic(6)} ${esc(r.name)}</span>${picker ? (selected ? "✓ เลือกอยู่" : "เลือก") : ic(13)}</span>
     <span class="recipe-diagram scale-metrics">${metrics.map(([number, label]) =>
       `<span><b>${esc(number)}</b>${label}</span>`).join(ic(9))}</span>
     <span class="recipe-note">${pause} · ${r.limit ? "เพดาน " + money(r.limit) + " ต่อชุด" : "ไม่จำกัดงบต่อชุด"}</span>`,
    picker ? "scale:" + r.id : "rulerecipe", "recipe-card" + (picker && selected ? " on" : ""),
  )
}
function cpcRules() {
  const r = {kind:"cpc", scheduled:!!s.campaignHours, open:s.campaignOpen, close:s.campaignClose,
    start_time:s.cpcStart, interval_minutes:+s.cpcInterval, minimum:s.cpcNoMin ? null : +s.cpcMin, maximum:+s.cpcMax}
  if (!validTime(r.start_time) || (r.scheduled && (!validTime(r.open) || !validTime(r.close) || r.open===r.close)))
    throw Error("กรอกเวลาให้ครบและตั้งเวลาเปิดกับปิดให้ต่างกัน")
  if (!r.scheduled) Object.assign(r,{open:"00:00",close:"20:00"})
  if (!Number.isInteger(r.interval_minutes) || r.interval_minutes<1 || r.interval_minutes>1440)
    throw Error("ระบุรอบตรวจ 1–1,440 นาที")
  if (![r.minimum,r.maximum].every(n=>n===null || (n>0 && n<=1000000 && +n.toFixed(2)===n)))
    throw Error("กรอกจำนวนเงินบาทมากกว่า 0 ทศนิยมไม่เกิน 2 ตำแหน่ง")
  return r
}
function ruleSummary(r) {
  if (r?.kind !== "cpc") return ""
  return '<small>แคมเปญ '+(r.scheduled ? "พัก "+esc(r.close)+" น. เปิดกลับ "+esc(r.open)+" น." : "ไม่พัก")+
    ' · ตรวจทุก '+esc(r.interval_minutes)+' นาที ตั้งแต่ '+esc(r.start_time)+' น. · '+
    (r.minimum === null ? "เริ่มตรวจเมื่อมีคลิก ปิดชุดที่ " : "ใช้ครบ ฿"+esc(r.minimum)+" ปิดชุดที่ไม่มีคลิกลิงก์หรือ ")+
    'CPC เกิน ฿'+esc(r.maximum)+'</small>'
}
function launchConflict() {
  if (!s.campaignHours || existingAds()) return ""
  const launch=s.dailyRun ? s.dailyLaunch : s.start_mode==="scheduled" ? s.start_time : ""
  const {campaignOpen:open,campaignClose:close}=s
  if (!validTime(launch) || !validTime(open) || !validTime(close) || open===close) return ""
  const active=open<close ? open<=launch && launch<close : launch>=open || launch<close
  return active ? "" : "เวลาเริ่มยิง "+launch+" น. อยู่ในช่วงพัก เลือกเวลาในช่วง "+open+" น. ถึงก่อน "+close+" น."
}
function hoursNote() {
  if (!s.campaignHours) return "แคมเปญทำงานข้ามวัน กฎปิดรายชุดยังทำงานตามปกติ"
  if (!validTime(s.campaignOpen) || !validTime(s.campaignClose)) return "เลือกเวลาพักและเวลาเปิดอีกครั้ง"
  if (s.campaignOpen === s.campaignClose) return "เลือกเวลาเปิดและเวลาพักให้ต่างกัน"
  const day = s.campaignOpen < s.campaignClose ? "วันถัดไป" : "วันเดียวกัน"
  return "พัก "+s.campaignClose+" น. เปิดกลับอัตโนมัติ"+day+" "+s.campaignOpen+" น. เฉพาะแคมเปญที่ระบบพักไว้"
}
const existingAds = () => !!(job?.ads_draft?.campaign && (job.published || job.publish_pending))
function rules() {
  const hours = '<div class="schedule-switch" role="group" aria-label="การพักแคมเปญ">'+
    '<button type="button" data-do="hours:off" aria-pressed="'+!s.campaignHours+'">ไม่พัก</button>'+
    '<button type="button" data-do="hours:on" aria-pressed="'+!!s.campaignHours+'">พักตามเวลา</button></div>'
  const minimum = '<div class="field spend-limit"><div class="pair"><label for="minSpend">ใช้ครบ (บาท/ชุด)</label>'+
    check("ไม่กำหนด","cpcNoMin")+'</div><input type="number" step="0.01" min="0.01" id="minSpend" data-field="cpcMin" '+
    (s.cpcNoMin ? 'disabled placeholder="ไม่กำหนด"' : 'value="'+esc(s.cpcMin)+'"')+'></div>'
  const launch = s.dailyRun ? (s.dailyLaunch ? esc(s.dailyLaunch)+" น." : "เมื่อพร้อม") : esc(startLabel(s.start_mode,startValue()))
  return title("เวลาแคมเปญและกฎปิดแอด","ทำงานทุกวันตามเวลาไทย · เปิด Studio ทิ้งไว้เพื่อให้กฎทำงาน") +
    grid(box(pair("<h3>เวลาแคมเปญ</h3>",hours) +
      (s.campaignHours ? grid(clockField("เวลาพัก","campaignClose")+clockField("เปิดอีกครั้ง","campaignOpen")) : "")+
      '<small id="hoursNote" aria-live="polite">'+hoursNote()+'</small>'+
      '<small id="hoursError" role="alert" class="error">'+launchConflict()+'</small>'+
      pair("งบรวมต่อวัน",existingAds()?chip(money(job.campaign.initial)):'<span id="campaignBudget" class="tag">'+money(budgetError()?null:planned())+'</span>')+
      (existingAds() ? pair("แคมเปญเดิม",chip(esc(job.ads_draft.campaign))) : pair(s.dailyRun?"เริ่มยิงแต่ละรอบ":"เริ่มยิงครั้งแรก",'<span class="tag" id="firstLaunch">'+launch+'</span>')))+
    box(pair("<h3>ปิดรายชุดโฆษณา</h3>",chip("CPC ลิงก์"))+
      grid(clockField("เริ่มตรวจทุกวัน","cpcStart")+field("ตรวจทุก (นาที)","cpcInterval","","number")+
      minimum+'<label class="field">ปิดเมื่อเกิน (บาท/คลิก)<input type="number" step="0.01" min="0.01" data-field="cpcMax" value="'+esc(s.cpcMax)+'"></label>',"grid cpc-fields")+
      "<small>"+(s.cpcNoMin ? "เริ่มตรวจ CPC เมื่อมีคลิกแรก หากไม่มีคลิกให้รอข้อมูล" :
      "เมื่อใช้ครบงบขั้นต่ำ ปิดเฉพาะชุดที่ไม่มีคลิกลิงก์หรือค่าคลิกเกินเกณฑ์")+" ถ้าอ่านข้อมูลไม่ได้จะรอรอบถัดไป</small>"),"grid ad-settings")+
    box(pair("แผนโฆษณา",chip(adSetGoal()+" ชุด · "+numAds()+" โฆษณา"))+
      "<small>เที่ยงคืนเริ่มนับยอดใช้และคลิกของวันใหม่ ชุดที่ปิดแล้วจะไม่เปิดกลับอัตโนมัติ กฎเริ่มหลังยืนยันการเผยแพร่</small>"+
      (existingAds() ? '<small class="orange">เมื่อเปิดกฎ ระบบจะตรวจแคมเปญนี้และอาจพักแคมเปญหรือปิดชุดทันทีตามเกณฑ์ โดยไม่สร้างแอดใหม่</small>' : ""))
}
function reviewPage() {
  if (!postReview) return title("ตรวจโพสต์ก่อนยิงแอด", "กำลังตรวจไฟล์และลิงก์…")
  const r = postReview
  const visible = r.posts.map((p,i) => ({...p,index:i})).filter(p => !s.reviewFormat || s.reviewFormat === "all" || p.kind === s.reviewFormat)
  const groups = [...new Set(visible.map(p=>p.set_tag))].map(tag=>({tag,posts:visible.filter(p=>p.set_tag===tag)}))
  const sourceLink = url => /^https:\/\/(?:[a-z0-9-]+\.)*shopee\.co\.th\//i.test(url || "")
  return pair(title("ตรวจโพสต์ก่อนยิงแอด", r.campaigns.length+" แคมเปญ · "+r.sets+" Ad set · "+r.posts.length+" โพสต์"),
    btn("ตรวจอีกครั้ง", "review", "")) +
    (job.status.stage === "regenerate" && busy() ? box('<b class="orange">กำลังเจนภาพใหม่</b><p>'+esc(job.status.message)+'</p><small>รูปเดิมยังอยู่ รอเปรียบเทียบก่อนเลือกใช้</small>') : "") +
    (job.retake?.state === "ready" ? box(pair('<div><b>ภาพใหม่พร้อมให้เปรียบเทียบ</b><small>'+esc(job.retake.product)+'</small></div>',btn("เปรียบเทียบภาพ","showRetake","hot"))) : "") +
    '<div class="review-page"><section><div class="review-filters">' +
    [["all","ทั้งหมด"],...imageFormats.map(k => [k,formats[k]])].map(([k,label]) =>
      btn(label + " " + r.posts.filter(p => k === "all" || p.kind === k).length,"reviewFilter:"+k,(s.reviewFormat || "all") === k ? "active" : "")).join("") +
    '</div><div class="campaign-list">' + r.campaigns.map(campaign => '<section class="planned-campaign"><div class="campaign-heading"><div><small>แคมเปญ</small><h3>'+esc(campaign.name)+'</h3></div><span>'+campaign.sets.length+' Ad set · '+money(campaign.budget)+'/วัน</span></div><div class="adset-list">'+groups.filter(group=>group.posts[0].campaign_key===campaign.key).map(group => {
      const first=group.posts[0], all=r.posts.filter(p=>p.set_tag===group.tag)
      return `<details class="adset-card" data-review-set="${esc(group.tag)}" ${group.tag===(s.reviewSet || groups[0]?.tag) ? "open" : ""}>
        <summary><span class="adset-number">ชุด ${first.set_index}</span><img src="/media/${s.id}/${encodeURI(all[0].images[0].file)}" alt=""><span class="adset-title"><b>${esc(first.adset_name)}</b><span class="adset-meta"><small>${all.length} โพสต์ · ${all.reduce((n,p)=>n+p.images.length,0)} ภาพ</small>${sourceLink(first.source) ? `<a class="adset-source" href="${esc(first.source)}" target="_blank" rel="noopener noreferrer" aria-label="ดูสินค้าต้นฉบับ ชุด ${first.set_index}">ดูสินค้าต้นฉบับ ↗</a>` : ""}</span></span><span class="adset-budget">${money(first.budget)}<small>ต่อวัน</small></span></summary>
        <div class="adset-posts">` + group.posts.map(p =>
      `<article class="review-card">
        <div class="pair"><b>${formats[p.kind]}</b><small>${p.images.length} ${p.kind === "carousel" ? "ไฟล์ · โพสต์เดียว" : "ไฟล์"}</small></div>
        <div class="review-images ${p.kind === "carousel" ? "multi" : ""}">${p.images.map((image,i) =>
          `<button type="button" data-do="reviewImage:${p.index},${i}" aria-label="ดูภาพ ${i+1} ขยาย ${esc(p.product)}"><img loading="lazy" src="/media/${s.id}/${encodeURI(image.file)}" alt="${esc(p.product)} ภาพ ${i+1}"><span>${i+1}</span></button>`).join("")}</div>
        <div class="post-copy">${p.headline ? '<b class="review-headline">'+esc(p.headline)+'</b>' : ""}
        <small class="review-caption-label">แคปชัน</small>
        <div class="review-caption">${esc(p.caption)}</div>
        <div class="review-link"><small>ลิงก์ของโพสต์นี้</small>${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener noreferrer">${esc(p.link)} ↗</a>` : '<span class="red">ยังไม่มีลิงก์</span>'}</div>
        </div>
        <details class="post-name"><summary>ชื่อโฆษณาใน Meta</summary><small>${esc(p.display_name)}</small></details>
        <div class="line post-actions">${btn("แก้ไขโพสต์","editPost:"+p.index,"",job.status.state !== "ready" || job.published || job.publish_pending)}${btn("เจนใหม่","regenPost:"+p.index,"",job.status.state !== "ready" || job.published || job.publish_pending)}</div>
        ${p.issues.length ? '<p class="red">'+p.issues.map(esc).join(" · ")+'</p>' : ""}
      </article>`).join("")+'</div></details>' }).join("")+'</div></section>').join('') + '</div></section>' +
    box('<div class="review-summary"><h3>สรุปก่อนยิง</h3>' +
      pair('<small>เพจ</small>','<b>'+esc(r.page)+'</b>') +
      pair('<small>บัญชีโฆษณา</small>','<span>'+esc(r.account)+'</span>') +
      pair('<small>วัตถุประสงค์</small>','<span>จำนวนผู้เข้าชม</span>') +
      pair('<small>เริ่มยิง</small>','<span>'+esc(startLabel(r.start_mode,r.start_at))+'</span>') +
      '<hr>' + pair('<small>แคมเปญ / ชุดโฆษณา</small>','<b>'+r.campaigns.length+' / '+r.sets+'</b>') +
      pair('<small>โพสต์ / รูป</small>','<b>'+r.posts.length+' โพสต์ · '+r.images+' ภาพ</b>') +
      pair('<small>งบตั้งต้นต่อวัน</small>','<b class="orange">'+money(r.initial)+'</b>') +
      '<small>Meta อาจใช้จ่ายมากหรือน้อยกว่างบรายวันที่ตั้งไว้ งบนี้ยังไม่รวมการสเกล</small><hr>' +
      '<b class="'+(r.issues.length ? 'red' : 'green')+'">'+(r.issues.length ? 'ต้องแก้ไขก่อนยิง' : 'ไฟล์ภาพ แคปชัน และลิงก์ครบ')+'</b>' +
      (r.issues.length ? '<ul>'+r.issues.map(v=>'<li>'+esc(v)+'</li>').join('')+'</ul>' : '<small>ตรวจขนาดและจำนวนภาพ ลิงก์ในแคปชัน รหัสติดตาม และแผนโฆษณาแล้ว กดเปิดลิงก์เพื่อตรวจหน้าสินค้าจริงได้</small>') +
      '<small>หลังอนุมัติ ระบบจะ'+(job.ads_draft?.campaign ? 'ใช้แบบร่างเดิม อัปเดตโพสต์ แล้วเผยแพร่ให้อัตโนมัติ' : 'สร้างโฆษณาใน Meta แล้วเผยแพร่ให้อัตโนมัติ')+'</small>' +
      (ruleSummary(job.job.rules) || (!job.monitor_available ? '<small>ยังไม่ได้เปิดการปิดและสเกลอัตโนมัติ</small>' : ''))+'</div>') + '</div>'
}
function readPostEditor() {
  if (!postEdit) return
  postEdit.headline = $("#postHeadline").value
  postEdit.caption = $("#postCaption").value
  postEdit.link = $("#postLink").value
}
function drawPostEditor() {
  const edit = postEdit
  modal = "postEdit"
  popup("แก้ไขโพสต์ · "+formats[edit.kind],
    '<p>'+esc(edit.product)+'</p><div class="post-edit-images">' + edit.images.map((image,i) =>
      '<div><img src="'+esc(image.src)+'" alt="ภาพ '+(i+1)+'"><div class="line">'+
      btn("เปลี่ยนรูป","replaceReviewImage:"+i) +
      (edit.images.length > 1 ? `<button type="button" data-do="moveReviewImage:${i},-1" aria-label="ย้ายภาพ ${i+1} ไปก่อนหน้า" ${i===0 ? "disabled" : ""}>←</button><button type="button" data-do="moveReviewImage:${i},1" aria-label="ย้ายภาพ ${i+1} ไปถัดไป" ${i===edit.images.length-1 ? "disabled" : ""}>→</button>` : "")+
      '</div></div>').join('')+'</div><input id="postImageFile" type="file" accept="image/jpeg,image/png,image/webp" hidden>'+
    '<small>เลือก JPG, PNG หรือ WebP ไม่เกิน 5 MB ต่อภาพ ระบบปรับเป็นสี่เหลี่ยมโดยเก็บเนื้อภาพครบ</small>'+
    `<label class="field">พาดหัวโฆษณา<input id="postHeadline" maxlength="200" value="${esc(edit.headline)}"></label>`+
    '<small>ถ้าต้องการเปลี่ยนตัวหนังสือในภาพ ให้บันทึกพาดหัวแล้วเจนภาพใหม่</small>'+
    `<label class="field">แคปชัน<textarea id="postCaption" rows="7" maxlength="4000" required>${esc(edit.caption)}</textarea></label>`+
    `<label class="field">ลิงก์ Shopee Affiliate<input id="postLink" type="url" maxlength="160" required value="${esc(edit.link)}"></label>`+
    '<small>ลิงก์ที่แก้จะถูกอัปเดตในแคปชันให้อัตโนมัติ บันทึกแล้วต้องตรวจชุดล่าสุดก่อนยิง</small>'+
    '<div class="picker-actions">'+btn("ยกเลิก","close")+btn("บันทึกโพสต์","saveReviewPost","hot")+'</div>')
}
function workStep() {
  const t = job.status
  if (job.published) return 5
  if (job.job.schedule_template) return 0
  if (job.publish_pending || t.phase === "submit") return 4
  if (t.stage === "publish" && (t.state !== "ready" || ["wait_open","wait_time"].includes(t.phase))) return 3
  if (t.state === "ready") return 2
  if (t.stage === "regenerate" || t.service === "meta") return 1
  const ads = job.campaign?.sets.flatMap(p => p.ads) || []
  return ads.length && ads.every(ad => ad.link) ? 1 : 0
}

function workNotice(step, total, budget) {
  const t = job.status, v = t.verification
  const retry = btn("แก้แล้ว ทำต่อ","repairRetry", t.error_code === "meta_quota_exhausted" ? "" : "hot")
  const inspect = btn("ตรวจโพสต์ก่อนยิง","review","hot")
  if (t.phase==="wait_open") return ["รอเวลาเปิดแคมเปญ",t.message,btn("ยกเลิกการรอ","cancelWait")]
  if (t.phase==="wait_time") return ["รอเวลาเริ่มยิง",t.message,""]
  if (job.publish_pending && !job.published && !busy())
    return ["ยังยืนยันผลจาก Meta ไม่ได้","ระบบหยุดส่งซ้ำ หากแอดวิ่งแล้ว ตั้งกฎเพื่อตรวจรหัสชุดและยอดใช้จ่ายใน Ads Manager",btn("เปิด Ads Manager","openRepair")+(existingAds()?btn("ตั้งกฎแอด","go:6","hot"):"")]
  if (v) return ["รอยืนยันตัวตนที่ Shopee",
    (v.source === "links" ? "พักการสร้างลิงก์" : "พักการค้นหา") +
      "ชั่วคราว ยืนยัน CAPTCHA ในหน้าต่าง Shopee แล้วระบบจะทำต่อเอง",
    v.source === "search" ? "" : btn("ไปที่หน้าต่าง Shopee","focusShopee","hot")]
  if (t.state === "error") {
    const service = {meta:"Meta AI",ads:"Ads Manager",shopee:"Shopee",agent:"เอเจนต์"}[t.service]
    const quota = t.error_code === "meta_quota_exhausted" && t.service === "meta"
    const open = quota ? '<a class="repair-quota" href="https://accountscenter.meta.com/meta_one" target="_blank" rel="noopener noreferrer">จัดการโควตา Meta AI</a>'
      : service && t.service !== "agent" ? btn("เปิด "+service+" เพื่อแก้ไข","openRepair") : ""
    const proceed = t.stage === "publish" ? (job.can_retry_publish ? btn("กลับไปตรวจโพสต์","backToReview","hot") : "") : retry
    return [service ? "รอแก้ไขที่ "+service : "งานหยุดชั่วคราว", t.message, open + proceed +
      (t.stage === "regenerate" && job.retake ? btn("เก็บภาพเดิม","chooseRetake:keep") : "")]
  }
  if (t.state === "paused") return ["พักการสร้างโพสต์แล้ว",t.message,btn("ทำต่อ","resume","hot")]
  if (t.state === "agent") return ["รอคำตอบจากเอเจนต์",t.message,btn("ทำต่อ","retry","hot")]
  if (t.state === "selected") return ["เลือกสินค้าแล้ว",t.message,btn("เริ่มสร้างโพสต์","build","hot")]
  if (busy()) {
    const labels = ["กำลังเตรียมโพสต์","กำลังสร้างภาพ","กำลังเตรียมโพสต์",
      t.phase === "audit" ? "กำลังเตรียมเผยแพร่โฆษณา" :
        job.ads_draft?.campaign ? "กำลังอัปเดตโฆษณาใน Meta" : "กำลังสร้างโฆษณาใน Meta",
      "รอ Meta ยืนยันการเผยแพร่",job.job.rules?.kind==="cpc" ? "กำลังตรวจเวลาและค่าคลิก" : "กำลังตรวจยอดขาย"]
    return [t.state === "queued" ? "รอคิวทำงาน" : labels[step],
      t.state === "queued" ? "ระบบจะเริ่มขั้นตอนถัดไปให้อัตโนมัติ" :
        t.phase === "audit" ? "เตรียมเผยแพร่ "+(t.audited || 0)+" / "+total+" ชุด · เสร็จแล้วระบบจะส่งให้ Meta อัตโนมัติ" : t.message,
      t.stage === "create" ? btn("พักงาน","pause") : ""]
  }
  if (job.published && job.job.rules?.kind==="cpc") return [t.watch?"กำลังติดตามโฆษณา":"พักกฎอัตโนมัติ",
    t.message+(t.watch && t.next?" · รอบถัดไป "+when(t.next):""),btn("ดูผลลัพธ์","go:8","hot")+btn(t.watch?"พักกฎ":"เปิดกฎ","watch")]
  if (job.published) return ["ส่งโฆษณาให้ Meta แล้ว","ตรวจสถานะอนุมัติและการเริ่มแสดงใน Ads Manager",
    btn("ดูผลลัพธ์","go:8","hot") + (job.monitor_available ? btn(t.watch ? "หยุดตรวจยอด" : "เริ่มตรวจยอด","watch") : "")]
  if (job.retake?.state === "ready") return ["มีภาพใหม่รอให้เลือก","เปรียบเทียบกับภาพเดิมก่อนอนุมัติ",btn("ดูภาพใหม่","review","hot")]
  return ["โพสต์พร้อมให้ตรวจแล้ว",job.job.series?t.message:"ตรวจรูป แคปชัน และลิงก์ของทั้ง "+total+" ชุด ก่อนอนุมัติงบ "+money(budget)+" ต่อวัน",inspect]
}

function work() {
  const t = job.status, sets = job.campaign?.sets || [], ads = sets.flatMap(p => p.ads)
  const total = sets.length || job.job.keys?.length || count()
  const done = sets.filter(p => p.ready).length, links = ads.filter(ad => ad.link).length
  const budget = job.campaign?.initial ?? planned()
  if (job.job.schedule_template || (job.job.series && ["empty","skipped"].includes(t.state))) {
    const info=job.seriesInfo
    return title(esc(job.job.page),esc(job.job.keyword))+
      box(stack(pair("<h3>"+(info.enabled?"ทุกวัน "+esc(info.at)+" น.":"พักงานรายวัน")+"</h3>",btn("จัดการรายวัน","routine:"+info.id))+
      '<p>'+esc(t.message)+'</p>'+ruleSummary(job.job.rules)+dailyHistory(info)))
  }
  const step = workStep(), blocked = t.state === "error" || !!t.verification
  const [heading, detail, actions] = workNotice(step,total,budget)
  const published = job.published ? "ส่งให้ Meta แล้ว" : job.publish_pending || t.phase === "submit" ? "รอยืนยันผล" : "ยังไม่เผยแพร่"
  const rows = [
    ["วางแผนและสร้างลิงก์",ads.length ? links+" / "+ads.length+" ลิงก์" : ""],
    ["สร้างภาพและแคปชัน",done+" / "+total+" สินค้า"],
    ["ตรวจโพสต์และอนุมัติ",step === 2 ? "รอคุณตรวจ" : ""],
    [job.ads_draft?.campaign ? "อัปเดตโฆษณาใน Meta" : "สร้างโฆษณาใน Meta",
      step === 3 && t.phase === "audit" ? "เตรียมเผยแพร่ "+(t.audited || 0)+" / "+total+" ชุด" :
        job.ads_draft?.campaign && step <= 3 ? "ใช้แบบร่างเดิม" : ""],
    ["ส่งโฆษณาให้ Meta",""],
  ]
  const active = step
  const eventTime = time => new Date(time).toLocaleTimeString("th-TH",{timeZone:"Asia/Bangkok"})
  const history = (job.events || []).slice(-15).reverse()
  const info = (label,value) => pair("<small>"+label+"</small>","<b>"+esc(value)+"</b>")
  const log = history.length ? '<details class="repair-log run-log"><summary>ประวัติการทำงาน</summary><div>' +
    history.map(e => '<p><small>'+esc(eventTime(e.time))+'</small> '+esc(e.message)+'</p>').join("")+'</div></details>' : ""
  return '<section class="run-page">'+ pair(title(esc(job.job.keyword),t.updated ? "อัปเดตล่าสุด "+eventTime(t.updated)+" น." : ""),chip(published)) +
    '<div class="run-notice '+(blocked ? "blocked" : busy() ? "running" : "ready")+'">' +
    '<div class="'+(t.verification ? "verification-note" : "")+'" role="'+(blocked ? "alert" : "status")+'"><h2>'+esc(heading)+'</h2><p>'+esc(detail)+'</p></div>'+
    (actions ? line(actions) : "")+'</div><div class="run-columns">'+
    box(pair("<h3>ขั้นตอนการทำงาน</h3>",'<small>'+(active === rows.length ? "ส่งแล้ว" : "ขั้นที่ "+(active+1)+" จาก "+rows.length)+'</small>') +
    '<ol class="run-list">'+rows.map(([label,detail],i)=>{
      const past = i < active, current = i === active
      return '<li class="'+(past ? "complete" : current ? "current" : "")+'" '+(current ? 'aria-current="step"' : '')+'><span>'+(past ? "✓" : i+1)+'</span><b>'+label+'</b><small>'+
        esc(detail || (past ? "เสร็จแล้ว" : current ? (blocked ? "รอแก้ไข" : busy() ? "กำลังทำงาน" : "รอดำเนินการ") : "รอ"))+'</small></li>'
    }).join("")+'</ol>')+
    box('<div class="run-plan"><h3>แผนโฆษณา</h3>'+info("เพจ",job.job.page || "—")+
      info("ชุดโฆษณา",total+" ชุด") + info("โพสต์", (ads.length || total*(job.job.formats?.length || 0))+" โพสต์")+
      info("งบตั้งต้น",money(budget)+" / วัน") + info("เริ่มยิง",startLabel(job.job.start_mode,job.job.start_at))+
      (job.ads_draft && !job.published ? info("บันทึกแบบร่างใน Meta แล้ว",job.ads_draft.ads+" โพสต์") : "")+
      (ruleSummary(job.job.rules) || (job.monitor_available ? "" : "<small>ยังไม่ได้เชื่อมรายงานยอดขาย ระบบจึงยังไม่ปิดหรือเพิ่มงบอัตโนมัติ</small>"))+
      (job.published && job.job.rules?.kind==="cpc" ? btn("ตั้งรายวัน","routine:"+(job.job.series||job.job.id)):"")+
      (job.job.series && !job.publish_pending && !job.published && !busy() && !["empty","skipped"].includes(t.state) ? btn("ข้ามรอบนี้","skipRound"):"")+
      '</div>')+'</div>'+log+'</section>'
}
let resultRange = 1
let resultChannel = ""
let resultStart = bangkokDay(0), resultEnd = bangkokDay(0)
let resultDetails = null, resultLoading = false, resultRequest = 0, deletingSet = null
function resultPeriod() {
  return resultRange===0?{from:resultStart,to:resultEnd}:{from:bangkokDay(1-resultRange),to:bangkokDay(0)}
}
function periodHistory(item) {
  const {from,to} = resultPeriod()
  if (resultDetails?.id===item.id && resultDetails.from===from && resultDetails.to===to) {
    const rows=resultDetails.campaigns.flatMap(c=>c.rows)
    const found=rows.filter(row=>row.spend!=null && row.clicks!=null)
    if (found.length) return found
  }
  return (item.metrics?.days || []).filter(day => day.date >= from && day.date <= to)
}
function stats(days) {
  const spent = days.reduce((total,day) => total + day.spend,0)
  const clicks = days.reduce((total,day) => total + day.clicks,0)
  const currency = n => "฿"+n.toLocaleString("th-TH",{minimumFractionDigits:2,maximumFractionDigits:2})
  return {spent:days.length?currency(spent):"—",clicks:days.length?clicks.toLocaleString("th-TH"):"—",
    cpc:clicks?currency(spent/clicks):"—"}
}
function resultMetrics(item) {
  const m = stats(periodHistory(item))
  const rows = resultDetails?.id===item.id ? resultDetails.campaigns.flatMap(c=>c.rows) : []
  const known = rows.length && rows.every(row=>!["unknown","delete_pending"].includes(row.state))
  const active = known ? rows.filter(row=>row.state==="on").length : item.active
  return '<div class="channel-metrics">'+
    pair("งบต่อวัน",item.limit==null?"—":money(item.limit)) +
    pair("ค่าโฆษณา",m.spent) + pair("คลิกลิงก์",m.clicks) +
    pair("ชุดที่เปิด",active==null?"—":active+" / "+(item.target||"—")+" ชุด") +
    pair("CPC เฉลี่ย",m.cpc) +
    (item.metrics?.checked?"<small>ตรวจล่าสุด "+esc(when(item.metrics.checked))+"</small>":"")+'</div>'
}
function resultsOverview() {
  const channels=data.items.filter(item=>!item.series && (item.channel || item.configured || item.metrics?.runs?.some(r=>r.published)))
  const selected=channels.filter(item=>!resultChannel || item.id===resultChannel)
  const t=stats(selected.flatMap(periodHistory))
  return pair(title("ผลลัพธ์โฆษณา"),line(
    '<select id="resultChannel" aria-label="เลือกช่อง"><option value="">ทุกช่อง</option>'+
    channels.map(item=>'<option value="'+item.id+'" '+(item.id===resultChannel?"selected":"")+'>'+esc(item.name)+'</option>').join("")+'</select>'+
    '<select id="resultRange" aria-label="ช่วงเวลา">'+[[1,"วันนี้"],[7,"7 วัน"],[30,"30 วัน"],[90,"90 วัน"],[0,"เลือกวันที่"]].map(([n,label])=>
      '<option value="'+n+'" '+(n===resultRange?"selected":"")+'>'+label+'</option>').join("")+'</select>'
  ))+(resultRange===0?'<div class="line"><label>จาก <input type="date" id="resultStart" value="'+esc(resultStart)+'"></label>'+
      '<label>ถึง <input type="date" id="resultEnd" value="'+esc(resultEnd)+'"></label></div>':"")+
  box(grid(pair("<span>ค่าโฆษณารวม</span>","<b>"+t.spent+"</b>")+pair("<span>คลิกลิงก์</span>","<b>"+t.clicks+"</b>")+
    pair("<span>CPC เฉลี่ย</span>","<b>"+t.cpc+"</b>"),"result-totals"))+
  (selected.length?grid(selected.map(item=>projectTile(item,true)).join(""),"work"):box("ยังไม่มีข้อมูลช่องในช่วงนี้"))+
  (resultChannel?channelResults(selected[0]):"")
}
function channelResults(item) {
  if (!item) return ""
  const loadingLabel=resultLoading?'<span class="spinner" aria-hidden="true"></span>กำลังอ่าน Ads Manager…':"อัปเดตจาก Meta"
  const heading=pair(title(esc(item.name),"แคมเปญและชุดโฆษณา"),line(
    (item.latest?btn("ดูรอบล่าสุด","round:"+item.latest):"")+btn(loadingLabel,"refreshResults", "",resultLoading)))
  const result=resultDetails?.id===item.id?resultDetails:null
  if (!result) return heading+(resultLoading?"":box("ยังไม่มีรายงานในช่วงที่เลือก"))
  const states={on:"เปิดอยู่",off:"ปิด",campaign_off:"พักที่แคมเปญ",deleted:"ลบแล้ว",delete_pending:"รอยืนยันการลบ",unknown:"รอข้อมูล"}
  return heading+(result.campaigns.length?result.campaigns.map(campaign=>{
    const link='<a href="https://adsmanager.facebook.com/adsmanager/manage/adsets?act='+esc(campaign.account)+
      '&amp;selected_campaign_ids='+esc(campaign.meta_id)+'" target="_blank" rel="noopener noreferrer">Ads Manager ↗</a>'
    return box(pair('<h3>'+esc(campaign.name)+'</h3>',link)+
      (campaign.issue?'<small class="orange">'+esc(campaign.issue)+'</small>':"")+
      (campaign.checked?'<small>ตรวจล่าสุด '+esc(when(campaign.checked))+'</small>':"")+
      '<div class="daily-scroll"><table class="ads-results-table"><thead><tr><th>ชุดโฆษณา</th><th>สถานะ</th><th>ใช้ไป</th>'+
      '<th>คลิกลิงก์</th><th>CPC</th><th>จัดการ</th></tr></thead><tbody>'+campaign.rows.map(row=>{
        const key=campaign.id+":"+row.tag
        const spent=row.spend==null?"—":"฿"+row.spend.toFixed(2)
        const cpc=row.clicks?"฿"+(row.spend/row.clicks).toFixed(2):"—"
        const event=row.stopped?'ปิดโดยกฎ '+when(row.stopped.time)+' · '+row.stopped.result:
          row.deleted?'ลบเมื่อ '+when(row.deleted.time):row.manual?(row.manual.active?"เปิด":"ปิด")+"ด้วยตนเอง "+when(row.manual.time):""
        const toggle=["on","off","campaign_off"].includes(row.state)
          ? btn(row.state==="off"?"เปิด":"ปิด",(row.state==="off"?"setOn:":"setOff:")+key,"subtle",resultLoading):""
        const remove=!["deleted","delete_pending"].includes(row.state)?btn("ลบ","askDeleteSet:"+key,"subtle",resultLoading):""
        return '<tr><th>'+esc(row.name)+'</th><td>'+states[row.state]+(event?'<small>'+esc(event)+'</small>':"")+
          '</td><td>'+spent+(row.cached && row.spend!=null?'<small>บันทึกไว้</small>':"")+'</td><td>'+(row.clicks??"—")+
          '</td><td>'+cpc+'</td><td>'+line(toggle+remove)+'</td></tr>'
      }).join("")+'</tbody></table></div>')
  }).join(""):box("ยังไม่มีแคมเปญที่ยืนยันการเผยแพร่ในช่วงนี้"))
}
async function selectResults(id,live=false) {
  resultChannel=id
  const request=++resultRequest
  const period=resultPeriod()
  if (!live) resultDetails=null
  resultLoading=!!id
  render(false)
  try {
    if (id) {
      const {campaigns}=await api("/action",{op:live?"refreshResults":"channelResults",id,...period})
      if (request===resultRequest) resultDetails={id,...period,campaigns}
    }
  } finally {
    if (request===resultRequest) {
      resultLoading=false
      if (s.n===8) render(false)
    }
  }
}
document.addEventListener("change",event=>{
  const id=event.target.id
  if (id==="resultRange") resultRange=Number(event.target.value)
  else if (id==="resultStart") resultStart=event.target.value
  else if (id==="resultEnd") resultEnd=event.target.value
  else if (id!=="resultChannel") return
  selectResults(id==="resultChannel"?event.target.value:resultChannel).catch(error=>notify(error.message))
})
function dashboard() {
  if (!job || !s.id || s.resultsOverview) return resultsOverview()
  const days = job.days || []
  const header = pair(
    title("ผลลัพธ์โฆษณา", "รายการยืนยันแล้ว • รายงานตามเวลาไทย"),
    line(
      btn("รายวัน", "day", s.compare ? "" : "active") +
        btn("เทียบหลายวัน", "compare", s.compare ? "active" : ""),
    ),
  )
  if (!days.length) {
    const campaign = job.ads_draft?.campaign
    const account = job.job.account
    const link = job.published && /^\d+$/.test(campaign) && /^\d+$/.test(account)
      ? '<a href="https://adsmanager.facebook.com/adsmanager/manage/campaigns?act='+account+'&selected_campaign_ids='+campaign+'" target="_blank" rel="noopener noreferrer">ดูแคมเปญใน Ads Manager ↗</a>' : ""
    if (job.job.rules?.kind==="cpc" && job.published) {
      const c=job.cpc || {}
      return pair(title("ผลลัพธ์ · "+esc(job.job.keyword),job.status.watch?"กำลังติดตาม":"พักกฎอยู่"),btn("ดูทุกช่อง","resultsOverview"))+
        dailyHistory(job.seriesInfo)+
        box(stack(ruleSummary(job.job.rules)+ "<p>"+esc(c.message || job.status.message)+"</p>"+
          (c.checked? "<small>ตรวจล่าสุด "+esc(when(c.checked))+"</small>":"")+link))+
        box((job.campaign?.sets || []).map((p,i)=>{
          const row=c.stopped?.[p.tag] || c.rows?.[p.tag]
          const stopped=c.stopped?.[p.tag]
          const metric=row?.clicks!=null ? "฿"+esc(row.spend)+" · "+esc(row.clicks)+" คลิก · " : ""
          const off=stopped || row?.result==="ปิดอยู่แล้ว"
          return pair('<div>'+esc((i+1)+". "+p.name)+'<small>'+
            metric+(stopped?"ปิด "+esc(when(stopped.time))+" · ":"")+esc(row?.result || "รอตรวจ")+
            '</small></div>',btn(off?"เปิดชุด":"ปิดชุด","manageSet:"+i,"subtle"))
        }).join(""))
    }
    return title("ผลลัพธ์ · "+esc(job.job.keyword)) + box(stack("<h3>ส่งให้ Meta แล้ว · ยังไม่มีรายงาน</h3>" +
      "<p>การส่งสำเร็จยังไม่ยืนยันว่าโฆษณาเริ่มแสดงแล้ว ตรวจสถานะอนุมัติและค่าใช้จ่ายใน Ads Manager</p>" +
      (job.monitor_available ? feedback() : "<small>ยังไม่ได้เชื่อมรายงานยอดขาย จึงยังไม่มีการปิดหรือเพิ่มงบอัตโนมัติ</small>")+link))
  }
  const day = days.find((x) => x.day === s.day) || days[0]
  const selected = s.compare
    ? days.filter((x) => (!s.from || x.day >= s.from) && (!s.to || x.day <= s.to))
    : [day]
  const sum = (items, k) =>
    items.some((p) => p[k] == null) ? null : Math.round(items.reduce((v, p) => v + p[k], 0) * 100) / 100
  const total = (items) => {
    let fee = sum(items, "fee"),
      spent = sum(items, "spent")
    return {
      qty: sum(items, "qty"),
      spent,
      fee,
      pending: sum(items, "pending"),
      net: fee == null || spent == null ? null : Math.round((fee - spent) * 100) / 100,
    }
  }
  const summary = total(selected.flatMap((x) => x.items))
  const records = s.compare
    ? selected.map((d) => [d.day, total(d.items)])
    : day.items.map((p) => [p.name, total([p]), p])
  return (
    header +
    line(
      s.compare
        ? field("จาก", "from", "", "date") + field("ถึง", "to", "", "date")
        : select(
            "วันที่",
            "day",
            days.map((d) => [d.day, d.day]),
          ),
    ) +
    (records.length
      ? grid(
          ["ขายได้", "ค่าโฆษณา", "ค่าคอม", "หลังหักค่าแอด"]
            .map((l, i) =>
              box(
                "<small>" +
                  l +
                  '</small><span class="numbers ' +
                  (i === 3 ? "orange" : "") +
                  '">' +
                  [summary.qty + " ชิ้น", money(summary.spent), money(summary.fee), money(summary.net)][i] +
                  "</span>",
              ),
            )
            .join(""),
          "four",
        ) +
        box(
          pair(
            "<h3>" + (s.compare ? "เทียบผลรายวัน" : "ผลรายสินค้า") + "</h3>",
            chip("รอยืนยัน " + summary.pending + " ชิ้น"),
          ) +
            '<div class="scroll"><table class="data table"><thead><tr><th>' +
            (s.compare ? "วันที่" : "สินค้า") +
            "</th><th>ชิ้น</th><th>ค่าแอด</th><th>ค่าคอม</th><th>ส่วนต่าง</th></tr></thead><tbody>" +
            records
              .map(
                ([name, v, p]) =>
                  `<tr><td>${s.compare ? btn(esc(name), "date:" + name) : esc(name) + (p.ads.length ? "<br><small>" + p.ads.map((a) => formats[a.kind] + " " + a.qty).join(" · ") + "</small>" : "")}</td><td>${v.qty}</td><td>${money(v.spent)}</td><td>${money(v.fee)}</td><td class="${v.net > 0 ? "green" : v.net < 0 ? "error" : ""}">${money(v.net)}</td></tr>`,
              )
              .join("") +
            "</tbody></table></div><small>ข้อมูลล่าสุด " +
            when(days[0].stamp) +
            " · ส่วนต่างยังไม่หักต้นทุนผลิตสื่อ</small>",
        )
      : "<small>ไม่พบข้อมูลในช่วงนี้</small>") +
    (job.report
      ? box(
          "<h3>ผลตรวจรอบล่าสุด</h3>" +
            job.campaign.sets
              .map((p) => {
                const a = job.report.decisions[p.tag]
                return pair(
                  esc(p.name),
                  esc(a.reason) +
                    (a.action === "scale" ? " → " + money(a.target) : "") +
                    (a.applied
                      ? " • ดำเนินการแล้ว"
                      : a.action === "scale" || a.action === "pause"
                        ? " • คำแนะนำ"
                        : ""),
                )
              })
              .join(""),
        )
      : "")
  )
}
function render(save = true, reuseProfile = true) {
  const k = s.n
  const profile = main.querySelector(".channel-form")
  const focusName = document.activeElement?.id === "projectName"
  const selection = focusName && [document.activeElement.selectionStart,document.activeElement.selectionEnd]
  const historyOpen = $(".run-log")?.open
  const historyScroll = $(".run-log > div")?.scrollTop || 0
  if (k === 7 && (job?.status.state === "error" || job?.published ||
      job?.publish_pending || (busy() && job.status.stage !== "regenerate"))) s.review = false
  const pageScroll = $(".page-list")?.scrollTop || 0
  $("header").innerHTML =
    btn('<span class="logo">SF</span><h3>Shopee to Facebook Ads Affiliate</h3>', "go:0", "brand") +
    (!k || k===1?"":line(
      chip(s.mode === "codex" ? "Shopee + Codex" : "เอเจนต์ภายนอก") +
        chip('งบต่อวัน <b class="orange" id="budget">' + money(job?.campaign?.initial ?? (budgetError() ? null : planned())) + "</b>"),
    ))
  $("nav").innerHTML = steps
    .map(i => btn(ic(i===9?6:i) + names[i], "go:" + i, i === k || (i===5 && k===6) ? "active" :
      steps.indexOf(i) < steps.indexOf(k) ? "past" : ""))
    .join("")
  const rail = $("nav"), active = $("nav .active")
  active?.setAttribute("aria-current", "step")
  if (active && rail.scrollWidth>rail.clientWidth)
    rail.scrollLeft = active.offsetLeft-rail.offsetLeft-(rail.clientWidth-active.offsetWidth)/2
  const repairing = showRepair()
  if (repairing || (k === 7 && job?.status.state === "error")) {
    if (dialog.open) dialog.close()
    if (viewer.open) viewer.close()
  }
  main.innerHTML = repairing ? repairPage() : k === 7 && s.review ? reviewPage() : [home, accounts, products, creative, captions, ads, rules, work, dashboard,dailySetup][k]()
  // Reuse the form so account polling, page clicks and selects never discard a chosen file.
  const nextProfile = main.querySelector(".channel-form")
  if (reuseProfile && profile && profile.dataset.channel === nextProfile?.dataset.channel) {
    nextProfile.replaceWith(profile)
    if (focusName) {
      $("#projectName").focus({preventScroll:true})
      $("#projectName").setSelectionRange(...selection)
    }
  } else if (profile) {
    const url = profile.querySelector("#channelFile").previewURL
    if (url) URL.revokeObjectURL(url)
  }
  if (nextProfile) updateChannelPreview()
  if ($(".page-list")) $(".page-list").scrollTop = pageScroll
  if (historyOpen && $(".run-log")) {
    $(".run-log").open = true
    $(".run-log > div").scrollTop = historyScroll
  }
  const foot = $("footer")
  foot.hidden = !k || (k === 7 && !s.review)
  foot.innerHTML = foot.hidden ? "" :
    btn("‹ ย้อนกลับ", "go:" + (k === 7 && job?.status.state !== "choosing" ? 0 : steps[steps.indexOf(k)-1] ?? 5)) +
    (k === 2 && !s.dailyRun ? '<span class="chosen-count">เลือกแล้ว ' + count() + ' / ' + selectionLimit() + '</span>' : "<small>ขั้นที่ " +
    (k===6?steps.indexOf(5):steps.indexOf(k)) +
    " จาก 8 · " +
    names[k] +
    "</small>") +
    (k === 6
      ? btn(ic(7) + " เริ่มสร้างโพสต์", "start", "hot")
      : k === 8
        ? btn("กลับหน้าแรก", "go:0", "hot")
        : btn(k === 7 ? "ดูผลลัพธ์ ›" : "ถัดไป ›", "go:" + steps[steps.indexOf(k)+1], "hot",
          (k === 7 && busy()) || (!s.dailyRun && k === 2 && (newSearch || !count() || job?.status.state !== "choosing"))))
  if (repairing) foot.innerHTML = btn("กลับหน้าแรก", "go:0") + btn("ดูสถานะงาน", "dismissRepair")
  if (k===1 && s.creatingChannel) foot.innerHTML = btn("‹ ย้อนกลับ","go:0") +
    '<small>ขั้นที่ 1 จาก 8 · บัญชี</small>' + btn("สร้างช่องและถัดไป ›","go:9","hot")
  if (k === 8) foot.innerHTML = (job && !s.resultsOverview?btn("‹ ดูสถานะงาน","go:7"):"") + btn("กลับหน้าแรก","go:0")
  if (k === 5 && !existingAds()) foot.innerHTML = btn("‹ ย้อนกลับ","go:4") +
    (s.dailyRun?btn("บันทึกและเปิดระบบอัตโนมัติ","enableDaily","hot"):btn("เริ่มสร้างโพสต์","start","hot"))
  if (k === 5 && existingAds()) foot.innerHTML = btn("‹ กลับสถานะงาน","go:7")+btn("บันทึกและเปิดกฎแอด","attachCpc","hot",busy())
  if (k === 6 && existingAds()) foot.innerHTML = btn("‹ กลับสถานะงาน","go:7")+btn("บันทึกและเปิดกฎแอด","attachCpc","hot",busy())
  else if(k===6 && s.mode==="codex") foot.innerHTML=btn("‹ ย้อนกลับ","go:5")+line(btn("ตั้งรายวัน","planRoutine")+btn("เริ่มสร้างโพสต์","start","hot"))
  if (!repairing && k === 7 && s.review) foot.innerHTML = btn("‹ กลับสถานะงาน","closeReview") +
    '<small>'+ (postReview ? postReview.posts.length+' โพสต์ · '+postReview.images+' ภาพ' : '') +'</small>' +
    btn('อนุมัติและยิงแอด'+(postReview ? ' · '+money(postReview.initial)+'/วัน' : ''),"approveReview","hot",!postReview?.can_publish || busy())
  syncVerification()
  if (save) store()
}
function go(k) {
  if (k===0) delete s.creatingChannel
  if (k===6 && existingAds()) {
    if (busy()) return notify("รอให้ระบบตรวจรอบนี้เสร็จก่อน")
    s.n=6
    s.review=false
    render()
    window.scrollTo(0,0)
    return
  }
  if (k === 8) s.resultsOverview = !job?.published && !job?.days?.length
  if (k !== 7) s.review = false
  if (newSearch && k !== 2) restoreSearch()
  if ((k === 9 || k >= 2 && k <= 6) && accountProblem()) {
    k = 1
    notify(accountProblem())
  }
  if (!s.dailyRun && k >= 3 && k <= 6 && (!count() || !job || job.status.state !== "choosing")) {
    k = 2
    notify("ค้นหาและเลือกสินค้าก่อน")
  }
  if (k >= 5 && k <= 6 && !s.captions.length && !s.custom.trim()) {
    k = 4
    notify("เลือกแคปชันอย่างน้อยหนึ่งแบบ")
  }
  if (k === 6 && !existingAds() && budgetError()) {
    k = 5
    notify(budgetError())
  }
  if (k === 6 && startError()) {
    k = 5
  }
  if (k === 7 && (!job || (!job.job.series && (job.status.state === "choosing" || job.status.state === "empty")))) {
    notify("กดเริ่มสร้างชิ้นงานที่หน้าตั้งค่า Ads ก่อน")
    return
  }
  s.n = k
  render()
  window.scrollTo(0, 0)
}
const viewer = $("#viewer")
let previewIndex = 0, previewList = []
function zoomPreview(on) {
  const frame = viewer.querySelector(".preview-frame")
  const toggleZoom = viewer.querySelector('[data-view="zoom"]')
  toggleZoom.setAttribute("aria-pressed", String(on))
  toggleZoom.textContent = on ? "ย่อภาพ" : "ขยาย 2×"
  frame.classList.toggle("zoomed", on)
  frame.scrollTo((frame.scrollWidth - frame.clientWidth) / 2, (frame.scrollHeight - frame.clientHeight) / 2)
}
function showPreview(index) {
  previewIndex = (index + previewList.length) % previewList.length
  const style = previewList[previewIndex]
  const img = $("#previewImage")
  img.src = style.src || "/reference/" + style.id + ".jpg"
  img.alt = style.name
  $("#previewTitle").textContent = style.name
  $("#previewCount").textContent = formats[style.formats?.[0] || kind] + " · " + (previewIndex + 1) + " / " + previewList.length
  if (!viewer.open) viewer.showModal()
  zoomPreview(false)
}
viewer.addEventListener("click", e => {
  const action = e.target.closest("[data-view]")?.dataset.view
  if (action === "close") viewer.close()
  if (action === "prev" || action === "next") showPreview(previewIndex + (action === "prev" ? -1 : 1))
  if (action === "zoom" || e.target.id === "previewImage")
    zoomPreview(!viewer.querySelector(".zoomed"))
})
viewer.addEventListener("keydown", e => {
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault()
    showPreview(previewIndex + (e.key === "ArrowLeft" ? -1 : 1))
  }
})
function drawStyles(amount) {
  const ids = previewList.map(t => t.id)
  for (let i = 0; i < amount; i++) {
    const j = i + Math.floor(Math.random() * (ids.length - i))
    const previous = ids[i]
    ids[i] = ids[j]
    ids[j] = previous
  }
  return ids.slice(0, amount)
}
function openModal(type) {
  modal = type
  if (type === "pick") {
    sessionStorage.setItem("affiliate.picker", JSON.stringify({ id: s.projectId, kind }))
    previewList = []
    const choices = stylesFor(kind).filter(st => st.preview)
    const groups = [["christmas", "คริสต์มาส"], ["newyear", "ปีใหม่"], [undefined, "เทมเพลตของฉัน"]]
    const selected = new Set(s.styles[kind])
    const sections = groups.map(([season, label]) => {
      const options = choices.filter(st => st.season === season).sort((a,b) => a.order - b.order)
      if (!options.length) return ""
      const tiles = options.map(st => {
        const active = selected.has(st.id)
        const index = previewList.push(st) - 1
        return `<div class="style-card">
          <button type="button" data-do="style:${esc(st.id)}" aria-pressed="${active}" class="tile${active ? " on" : ""}">
            ${cover(st)}<span>${pick(active)}${esc(st.name)}</span>
          </button>
          <button type="button" class="magnify" data-do="preview:${index}" title="ดูภาพขยาย" aria-label="ดูภาพขยาย ${esc(st.name)}">${ic(15)}</button>
        </div>`
      }).join("")
      return '<section class="style-group"><h3>' + label + '</h3>' + grid(tiles, "style-options") + '</section>'
    })
    popup(
      "เลือกเทมเพลต • " + formats[kind],
      btn(ic(14) + " แกะเทมเพลต <small>จาก URL · รูป · วิดีโอ</small>", "clone", "clone-style") +
      (kind === "carousel" ? "<small>ภาพตารางเป็นตัวอย่าง เมื่อสร้างจริงจะได้ 4 ไฟล์ในโพสต์เดียว</small>" : "") +
      sections.join("") +
      `<div class="picker-actions">
        <div class="picker-count">
          <label for="styleCount">จำนวน</label>
          <input id="styleCount" type="number" inputmode="numeric" min="1" step="1" max="${previewList.length}" required value="${selected.size}" aria-label="จำนวนเทมเพลตที่ต้องการสุ่ม">
          <small>จาก ${previewList.length} แบบ</small>
          ${btn(ic(16) + " สุ่มเลือก", "drawStyles")}
        </div>
        ${btn("เลือกทั้งหมด", "allStyles")}
        ${btn("ใช้ " + selected.size + " เทมเพลต", "useStyles", "hot")}
      </div>`,
    )
  }
  if (type === "clone")
    popup(
      "แกะเป็นเทมเพลตของฉัน",
      line(
        ["URL", "รูป", "วิดีโอ"].map((v) => btn(v, "source:" + v, v === source ? "active" : "")).join(""),
      ) +
        (source === "URL"
          ? '<label>ลิงก์รูป วิดีโอ หรือหน้าเว็บที่มีภาพปกสาธารณะ<input id="url" type="url" placeholder="https://…"></label>'
          : `<label>เลือก${source}จากเครื่อง<input id="file" type="file" accept="${source === "รูป" ? "image/png,image/jpeg,image/webp" : "video/mp4,video/webm,video/quicktime"}"></label>`) +
        "<small>วิเคราะห์โทนสี แสง และการเปลี่ยนเฟรมในเครื่อง เก็บภาพปกในคลัง · ไม่เกิน 24 MB</small>" +
        (s.mode === "codex"
          ? '<label class="line"><input id="analyze" type="checkbox" checked> ส่งภาพตัวอย่างไม่เกิน 5 เฟรมให้ Codex วิเคราะห์องค์ประกอบและสไตล์</label>'
          : "") +
        btn("แกะ", "extract", "hot"),
    )
  if (type === "newPage")
    popup(
      "สร้างเพจด้วย Meta AI",
      field("แนวเพจ", "topic", "เช่น รีวิวแก็ดเจ็ต") +
        btn("คิดชื่อและคำอธิบาย", "brand") +
        field("ชื่อเพจ", "newName") +
        field("หมวดหมู่ Facebook", "category", "เช่น สินค้า/บริการ") +
        field("คำอธิบาย", "bio") +
        "<small>Meta AI จะสร้างรูปโปรไฟล์และภาพปกให้เพจนี้</small>" +
        btn("ตรวจข้อมูลก่อนสร้างเพจจริง", "createPage", "hot"),
    )
  if (type === "adrecipe")
    popup(
      "เลือกสูตรยิงแอด",
      btn(ic(11) + " เพิ่มสูตรด้วย AI", "newRecipe", "clone-style") +
      '<div class="recipe-list">' + (data.recipes || []).map(r => recipeCard(r, true)).join("") + '</div>',
    )
  if (type === "newRecipe")
    popup(
      "เพิ่มสูตรด้วย AI",
      '<small>อธิบายสูตรที่ต้องการ AI จะสรุปให้ตรวจก่อนบันทึก</small>' +
      '<label>รายละเอียดสูตร<textarea id="recipePrompt" rows="4" maxlength="1600" placeholder="เช่น จัดสินค้าแยกชุด ใช้งบต่อสินค้าเท่ากัน"></textarea></label>' +
      '<small>รองรับ 1 แคมเปญ และ 1 ชุดต่อสินค้า แต่ละชุดใช้คอนเทนต์ตามรูปแบบที่เลือก</small>' +
      btn("สร้างสูตร", "generateRecipe", "hot") + btn("กลับไปเลือกสูตร", "adrecipe"),
    )
  if (type === "reviewRecipe")
    popup(
      "ตรวจสูตรก่อนบันทึก",
      '<label>ชื่อสูตร<input id="recipeName" maxlength="60" value="' + esc(recipeDraft.name) + '"></label>' +
      '<label>คำอธิบาย<textarea id="recipeDescription" rows="3" maxlength="200">' + esc(recipeDraft.description) + '</textarea></label>' +
      '<small>ใช้จำนวนเงินต่อสินค้าที่ตั้งไว้ในหน้า Ads</small>' +
      '<small>1 แคมเปญ · 1 ชุดต่อสินค้า · 1 โฆษณาต่อรูปแบบโพสต์ · วัตถุประสงค์จำนวนผู้เข้าชม</small>' +
      btn("บันทึกและใช้สูตร", "saveRecipe", "hot") + btn("กลับไปแก้คำสั่ง", "newRecipe"),
    )
  if (type === "rulerecipe")
    popup("เลือกสูตรสเกลแอด",
      btn(ic(11) + " เพิ่มสูตรด้วย AI", "newScale", "clone-style") +
      '<div class="recipe-list">' + data.scale_recipes.map(r => scaleCard(r, true)).join("") + '</div>' +
      '<small>ทุกสูตรเริ่มนับยอดและคืนงบใหม่เวลา 00:00 น. ตามเวลาไทย</small>')
  if (type === "newScale")
    popup("เพิ่มสูตรสเกลด้วย AI",
      '<label>อธิบายสูตรสเกล<textarea id="scalePrompt" rows="4" maxlength="1600" placeholder="เช่น เริ่ม 09:30 ตรวจทุก 30 นาที ไม่มียอด 2 รอบให้ปิด ขายได้ทุก 2 ชิ้นเพิ่ม 50 บาท สูงสุด 500 บาทต่อชุด">' + esc(scalePrompt) + '</textarea></label>' +
      '<small>AI จะสรุปสูตรให้ตรวจและแก้ก่อนบันทึก ทุกสูตรเริ่มรอบใหม่ตอนเที่ยงคืน</small>' +
      btn("สร้างสูตร", "generateScale", "hot") + btn("กลับไปเลือกสูตร", "rulerecipe"))
  if (type === "reviewScale") {
    const fields = [
      ["start_time","เริ่มตรวจ (เวลาไทย)"], ["interval_minutes","ตรวจทุก (นาที)"],
      ["step_units","ขายครบ (ชิ้น)"], ["increment","เพิ่มงบ (บาท)"],
      ["zero_checks","ไม่มียอดกี่รอบจึงปิด"], ["limit","เพดานต่อชุด (บาท)"],
    ]
    popup("ตรวจสูตรสเกลก่อนบันทึก",
      '<label>ชื่อสูตร<input id="scaleName" maxlength="60" value="' + esc(scaleDraft.name) + '"></label>' +
      grid(fields.map(([key,label]) => key === "start_time" ? clockField(label,key,{scale:true,value:scaleDraft[key]}) :
        `<label class="field">${label}<input data-scale="${key}" type="number" min="1" step="1" placeholder="${key === "limit" ? "ไม่จำกัด" : ""}" value="${esc(scaleDraft[key])}"></label>`).join("")) +
      "<small>เริ่มนับยอดใหม่และคืนงบตั้งต้นทุกวันตอน 00:00 น. เปิดเฉพาะชุดที่สูตรปิดไว้</small>" +
      btn("บันทึกและใช้สูตร", "saveScale", "hot") + btn("กลับไปแก้คำสั่ง", "newScale"))
  }
  if (type === "daily")
    popup(
      "ตั้งเวลาทุกวัน",
      "<small>" + (job.job.start_mode === "immediate" ? "เริ่มยิงทันทีเมื่อเผยแพร่" :
        "เริ่มยิงรอบถัดไปเวลา " + esc(job.job.start_at?.slice(11,16) || "00:00") + " น. ตามเวลาไทย") + "</small>" +
      clockField("เวลาเตรียมสื่อ เริ่มพรุ่งนี้ตามเวลาไทย","at",{id:true,value:"18:00"})+'<small>ต้องเปิดโปรแกรมค้างไว้ ใช้คีย์เวิร์ดและสูตรเดิม คัดใหม่สูงสุด 10 สินค้า และใช้โควตา Meta AI แทนกำหนดการเดิม</small>' +
        (job.allowDaily
          ? '<label><input id="publish" type="checkbox">สร้างแคมเปญจริงทุกวันตามสิทธิ์ที่ตั้งไว้ ใช้งบเพิ่มจากแคมเปญเก่า</label>'
          : "<small>ยังไม่อนุมัติการเผยแพร่รายวัน จะสร้างเฉพาะสื่อ</small>") +
        btn("บันทึกตาราง", "saveDaily", "hot"),
    )
}
function toggle(list, v) {
  return list.includes(v) ? list.filter((x) => x !== v) : [...list, v]
}
function restoreSearch() {
  if (job) {
    const j = job.job
    Object.assign(s, { keyword: j.keyword, flash: !!j.flash, extra: !!j.extra, min_rate: j.min_rate || "" })
    s.searchTab = j.discovery_text ? "rules" : "keyword"
    if (newSearch) s.sort = s.previousSort || j.sort || "estimate"
    delete s.previousSort
  }
  newSearch = false
}
function reset(mode) {
  newSearch = false
  productScope = "all"
  const { links, pages, accounts } = s
  s = { ...defaults(), mode, links, pages, accounts }
  exposure = postReview = routineDraft = null
  job = null
}
async function openJob(id, legacy = null, initial = false) {
  if (!/^[a-f0-9]{12}$/.test(id)) return false
  if (!initial) {
    await flushDraft()
    await refresh()
  }
  const row = data.items.find(item => item.id === id)
  const local = readStorage(localStorage, projectKey(id))
  const remote = row?.modified ? await api("/draft/" + id) : null
  const record = (remote?.modified || 0) > (local?.modified || 0) ? remote : local
  const draft = record?.state || legacy
  const result = row && row.state !== "draft" ? await api("/job/" + id) : null
  if (!result && !draft) return false
  const j = result?.job
  reset(j?.mode || draft.mode)
  lastSaved = ""
  lastStamp = Math.max(lastStamp, record?.modified || 0)
  job = result
  if (j) {
    Object.assign(s, {
      searchTab: j.discovery_text ? "rules" : "keyword",
      keyword: j.keyword, extra: !!j.extra, flash: !!j.flash, min_rate: j.min_rate || "",
      sort: j.sort || (j.by_rate ? "rate" : "estimate"),
      selection_count: j.selection_count || Math.min(j.count || 10, 10),
      unitBudget: j.budget ? restoreUnitBudget(j.budget, j.recipe_config?.budget_basis, j.keys?.length || j.selection_count) : 80,
      keys: j.keys || [],
    })
    if (j.formats) {
      const r=j.rules
      if(r?.kind==="cpc") Object.assign(s,{campaignHours:r.scheduled,campaignOpen:r.open,campaignClose:r.close,
        cpcStart:r.start_time,cpcInterval:r.interval_minutes,cpcMin:r.minimum ?? 20,cpcNoMin:r.minimum === null,cpcMax:r.maximum})
      Object.assign(s, {
        start_mode: j.start_mode || "scheduled",
        start_date: j.start_at?.slice(0, 10) || s.start_date,
        start_time: j.start_at?.slice(11, 16) || s.start_time,
        formats: j.formats, captions: j.captions, custom: j.custom, fixed: j.fixed,
        recipe: j.recipe || "traffic", scale_recipe: j.scale_recipe?.id || "daily",
      })
      for (const [k, style] of Object.entries(j.theme || {}))
        s.styles[k] = j.theme_options?.[k]?.map(t => t.id) || [style.id]
    }
    if (j.page) {
      s.page = s.pages.find(p => p.name === j.page)?.id || ""
      s.account = j.account
    }
    const saved = !draft && readStorage(localStorage, "affiliate.picks." + id)
    if (saved && Array.isArray(saved.keys))
      Object.assign(s, { keys: saved.keys, sort: saved.sort, selection_count: saved.selection_count })
  }
  if (draft) {
    const { links, pages, accounts, ...fields } = draft
    Object.assign(s, fields)
    if (draft.unitBudget == null && draft.budget != null) {
      s.unitBudget = restoreUnitBudget(draft.budget, currentRecipe().budget_basis, adSetGoal() || selectionLimit())
    }
    delete s.budget
    for (const key of ["dailyAt","dailyLaunch","start_time","campaignOpen","campaignClose","cpcStart"]) {
      if (typeof s[key]==="string") s[key]=s[key].replace(/^(\d{1,2})\.(\d{2})$/,(_,h,m)=>twoDigits(+h)+":"+m)
    }
    productScope = draft.productScope || "all"
    newSearch = !!draft.newSearch && !!j
  }
  if (j && !newSearch) {
    s.searchTab = j.discovery_text ? "rules" : "keyword"
    if (j.discovery_text) restoreSearch()
  }
  s.projectId = id
  s.id = j ? id : ""
  postReview = s.review && j && result.campaign ? await api("/review/"+id) : null
  s.formats = enabledFormats(s.formats)
  s.styles = { ...defaults().styles, ...s.styles }
  for (const k of imageFormats) s.styles[k] = selectedStyles(k).map(t => t.id)
  delete s.motion
  if (!j) {
    s.keys = []
    s.n = [1,9,2,3,4,5].includes(draft.n) ? draft.n : 1
  } else {
    const { state, stage } = result.status
    const searching = !j.series && !j.schedule_template && (["choosing", "empty"].includes(state) ||
      (["search", "extend"].includes(stage) && !result.campaign))
    if (state === "choosing" && result.candidates) {
      const available = new Set(result.candidates.map(p => p.key))
      s.keys = s.keys.filter(key => available.has(key)).slice(0, selectionLimit())
    }
    if (!searching) s.n = draft?.n === 8 && (result.published || result.days?.length) ? 8 : 7
    else if (!s.n || s.n > 6 || (s.n > 2 && (!count() || state !== "choosing"))) s.n = 2
  }
  render()
  if (!initial) window.scrollTo(0, 0)
  return true
}
async function act(action) {
  const [cmd, arg, sub] = action.split(":")
  const i = Number(arg)
  if(cmd==="stopChannel"){
    await post("stopDiscovery",{channelId:arg})
    await refresh()
    render(false)
    return
  }
  if(cmd==="manage"){
    const row=data.items.find(x=>x.id===arg)
    if (!row) return
    popup(esc(row.name),line(btn("แก้ชื่อและรูป","editChannel:"+arg)+btn("ลบงาน","deleteProject:"+arg,"danger")))
    return
  }
  if(cmd==="editChannel"){
    dialog.close()
    if (await openJob(arg)) {
      go(1)
      $("#projectName")?.focus()
    }
    return
  }
  if(cmd==="examples"){
    previewList=exampleStyles()
    showPreview(0)
    return
  }
  if (cmd==="saveProfile") {
    await saveChannel()
    render(true,false)
    notify("บันทึกชื่อและรูปแล้ว")
    return
  }
  if(cmd==="round"){
    dialog.close()
    await openJob(arg)
    return
  }
  if(cmd==="resultJob"){
    await selectResults(arg)
    return
  }
  if (cmd==="refreshResults") {
    await selectResults(resultChannel,true)
    return
  }
  if (["setOn","setOff","askDeleteSet"].includes(cmd)) {
    const campaign=resultDetails?.campaigns.find(c=>c.id===arg)
    const row=campaign?.rows.find(r=>r.tag===sub)
    if (!row) return
    if (cmd==="askDeleteSet") {
      deletingSet={id:arg,tag:sub}
      popup("ลบชุดโฆษณา",'<p>'+esc(row.name)+'</p><label class="field">พิมพ์ <b>'+
        esc(row.confirmation)+'</b> เพื่อยืนยัน<input id="deleteAdSetText" autocomplete="off"></label>'+
        btn("ลบชุดโฆษณา","confirmDeleteSet","danger"))
      $("#deleteAdSetText").focus()
    } else {
      await api("/action",{op:"manageAdSet",id:arg,tag:sub,enabled:cmd==="setOn"})
      await selectResults(resultChannel)
    }
    return
  }
  if(cmd==="confirmDeleteSet" && deletingSet){
    const confirmation=$("#deleteAdSetText").value.trim()
    try {
      await api("/action",{op:"deleteAdSet",...deletingSet,confirmation})
      notify("Meta ยืนยันว่าลบชุดแล้ว")
    } finally {
      dialog.close()
      deletingSet=null
      await selectResults(resultChannel)
    }
    return
  }
  if (cmd==="manageSet" && job?.published) {
    const set=job.campaign?.sets?.[i]
    if (!set) return
    const current=job.cpc || {}
    const enable=!!(current.stopped?.[set.tag] || current.rows?.[set.tag]?.result==="ปิดอยู่แล้ว")
    if (enable && !window.confirm("เปิดชุด "+set.name+" ใน Ads Manager ชุดนี้อาจเริ่มใช้งบตามที่ตั้งไว้")) return
    await post("manageAdSet",{tag:set.tag,enabled:enable})
    await loadJob()
    render(false)
    return
  }
  if(cmd==="routine"){
    const result=await api("/action",{op:"routineSettings",id:arg})
    routinePanel(arg,result)
    return
  }
  if(cmd==="oldRules"){
    if(await openJob(arg)) go(6)
    return
  }
  if(cmd==="saveRoutine" || cmd==="pauseRoutine"){
    const {id,confirm}=routineDraft
    await api("/action",{op:"saveRoutine",id,confirm,template:routineDraft.template,enabled:cmd==="saveRoutine",at:$("#loopAt").value,
      publish:$("#loopPublish").checked,kind:$("#loopMethod").value,keyword:$("#loopKey").value,
      text:$("#loopText").value,days:$("#loopDup").value==="days"?+$("#loopDays").value:30,duplicates:$("#loopDup").value,
      launch_at:$("#loopLaunch")?$("#loopLaunch").value||null:undefined,fallback:$("#loopFallback")?.checked})
    dialog.close()
    await flushDraft()
    await refresh()
    if (s.n===8) await selectResults(id)
    else go(0)
    notify(cmd==="saveRoutine"?"บันทึกรอบรายวันแล้ว":"พักรอบใหม่แล้ว แอดเดิมยังทำงานตามกฎ")
    return
  }
  if(cmd==="skipRound"){
    await post("skipRound")
    await refresh()
    go(0)
    return
  }
  if (["toggleDiscoveryTime","saveDiscovery","scheduleDiscovery","rescheduleDiscovery","stopDiscovery","discoverNow"].includes(cmd)
      && !data.search_loop) {
    throw Error("เซิร์ฟเวอร์ Studio ยังเป็นรุ่นเดิม ปิดแล้วเปิดโปรแกรมใหม่ จากนั้นรีเฟรชหน้านี้")
  }
  if (cmd === "deleteProject") {
    const target = await api("/action",{op:"deleteProjectInfo",id:arg})
    deleteTarget = target
    modal = "deleteProject"
    popup("ลบงาน “"+esc(target.name)+"”",
      '<div class="delete-project-dialog"><p>งานนี้จะถูกนำออกจาก Studio โดยเก็บสำเนากู้คืนไว้ในเครื่อง</p>'+
      '<p>ลบพร้อมประวัติรายวันและหยุดติดตามกฎ แอดที่เปิดอยู่บน Facebook จะยังใช้เงินต่อ</p>'+
      (target.busy ? '<p role="alert" class="orange">งานนี้กำลังทำงาน รอให้จบหรือพักงานก่อนลบ</p>' : '')+
      '<label class="field">พิมพ์ <strong class="delete-challenge">'+esc(target.confirmation)+'</strong> เพื่อยืนยัน'+
      '<input id="deleteConfirmation" type="text" autocomplete="off" spellcheck="false" placeholder="'+esc(target.confirmation)+'" '+(target.busy ? 'disabled' : 'autofocus')+'></label>'+
      line(btn("ยกเลิก","close")+btn("ยืนยันลบงาน","confirmDeleteProject","danger",true))+'</div>')
    if (!target.busy) $("#deleteConfirmation").focus()
    return
  }
  if (cmd === "confirmDeleteProject") {
    const target = deleteTarget
    const confirmation = $("#deleteConfirmation")?.value.trim()
    if (!target || target.busy || confirmation !== target.confirmation) return
    await flushDraft()
    if (saving) await saving
    await api("/action",{op:"deleteProject",id:target.id,confirmation})
    localStorage.removeItem(projectKey(target.id))
    localStorage.removeItem("affiliate.picks."+target.id)
    if (s.projectId === target.id || s.id === target.id) {
      clearTimeout(saveTimer)
      if (queuedDraft?.id === target.id) queuedDraft = null
      sessionStorage.removeItem(cursorKey)
      localStorage.removeItem(cursorKey)
      sessionStorage.removeItem("affiliate.position")
      reset(s.mode)
      lastSaved = ""
    }
    dialog.close()
    await refresh()
    go(0)
    notify("ลบงานแล้ว")
    return
  }
  if (cmd === "editPost") {
    const p = postReview.posts[i]
    postEdit = {...p,images:p.images.map((image,index)=>({from:index,src:"/media/"+s.id+"/"+encodeURI(image.file)+"?v="+postReview.digest.slice(0,12)}))}
    drawPostEditor()
    return
  }
  if (cmd === "regenPost") {
    regenerationPost = i
    const p = postReview.posts[i]
    modal = "regenerate"
    popup("เจนภาพใหม่",'<p>'+esc(p.product)+'</p><label class="field">เลือกภาพ<select id="regenerationScope"><option value="all">ทั้งโพสต์ · '+p.images.length+' ภาพ</option>'+p.images.map((_,j)=>'<option value="'+j+'">เฉพาะภาพ '+(j+1)+'</option>').join('')+'</select></label><label class="field">อยากปรับอะไร<textarea id="regenerationPrompt" maxlength="1000" rows="3" placeholder="เช่น เปลี่ยนฉากให้สว่างขึ้น ให้สินค้าเด่นกว่าเดิม"></textarea></label><small>ใช้ Meta AI ที่เชื่อมไว้ รูปเดิมยังอยู่จนกว่าจะเลือกใช้ภาพใหม่</small>'+line(btn("ยกเลิก","close")+btn("เริ่มเจนใหม่","startRegeneration","hot")))
    return
  }
  if (cmd === "startRegeneration") {
    const p = postReview.posts[regenerationPost], selected = $("#regenerationScope").value
    await post("regeneratePost",{review_digest:postReview.digest,name:p.name,prompt:$("#regenerationPrompt").value,
      indices:selected === "all" ? p.images.map((_,j)=>j) : [Number(selected)]})
    dialog.close()
    await loadJob()
    if (job.status.state === "ready") postReview = await api("/review/"+s.id)
    render()
    return
  }
  if (cmd === "showRetake") {
    const r = job.retake, p = postReview.posts.find(p=>p.name===r.name)
    modal = "compareRetake"
    popup("เปรียบเทียบภาพใหม่",'<p>'+esc(r.product)+'</p><div class="retake-comparison">'+r.images.map(image=>'<section><b>ภาพ '+(image.index+1)+'</b><div class="retake-pair"><div><small>ภาพเดิม</small><img src="/media/'+s.id+'/'+encodeURI(p.images[image.index].file)+'"></div><div><small>ภาพใหม่</small><img src="/retake/'+s.id+'/'+r.revision+'/'+image.file+'"></div></div></section>').join('')+'</div>'+line(btn("เก็บภาพเดิม","chooseRetake:keep")+btn("ใช้ภาพใหม่","chooseRetake:use","hot")))
    return
  }
  if (cmd === "chooseRetake") {
    postReview = await post("chooseRetake",{revision:job.retake.revision,use:arg === "use"})
    if (dialog.open) dialog.close()
    await loadJob()
    render()
    return
  }
  if (cmd === "replaceReviewImage") {
    postEditImage = i
    $("#postImageFile").click()
    return
  }
  if (cmd === "moveReviewImage") {
    readPostEditor()
    const [from,delta] = arg.split(",").map(Number), to = from+delta
    if (to >= 0 && to < postEdit.images.length) [postEdit.images[from],postEdit.images[to]] = [postEdit.images[to],postEdit.images[from]]
    drawPostEditor()
    return
  }
  if (cmd === "saveReviewPost") {
    if (!["#postHeadline","#postCaption","#postLink"].every(id=>$(id).reportValidity())) return
    readPostEditor()
    const edit = postEdit
    postReview = await post("savePost",{review_digest:postReview.digest,name:edit.name,
      headline:edit.headline,caption:edit.caption,link:edit.link,
      images:edit.images.map(image=>({from:image.from,...(image.data ? {data:image.data} : {})}))})
    dialog.close()
    await loadJob()
    render()
    notify("บันทึกโพสต์แล้ว ตรวจชุดล่าสุดก่อนอนุมัติยิงแอด")
    return
  }
  if (cmd === "review" || cmd === "backToReview") {
    if (cmd === "backToReview") await post(cmd)
    const entering = !s.review
    await loadJob()
    postReview = await api("/review/"+s.id)
    s.review = true
    s.n = 7
    render()
    if (entering) window.scrollTo(0,0)
    return
  }
  if (cmd === "closeReview") { s.review = false; go(7); return }
  if (cmd === "reviewFilter") { s.reviewFormat = arg; render(); return }
  if (cmd === "reviewImage") {
    const [postIndex,imageIndex] = arg.split(",").map(Number)
    const p = postReview.posts[postIndex]
    kind = p.kind
    previewList = p.images.map((image,j)=>({name:p.product+" · ภาพ "+(j+1),src:"/media/"+s.id+"/"+encodeURI(image.file)}))
    showPreview(imageIndex)
    return
  }
  if (cmd === "approveReview") {
    if (!postReview?.can_publish || busy()) return
    await post("publish",{review_digest:postReview.digest})
    s.review = false
    await loadJob()
    go(7)
    return
  }
  if (cmd === "repair" || cmd === "dismissRepair") {
    dismissedRepair = cmd === "repair" ? "" : failureKey()
    render(false)
    return
  }
  if (cmd === "openRepair") {
    await post("openRepair")
    notify("ตรวจและแก้ไขในหน้าต่างที่เปิดไว้ แล้วกลับมากดทำต่อ")
    return
  }
  if (cmd === "repairRetry") {
    dismissedRepair = ""
    await post("retry")
    await loadJob()
    s.review = false
    render(false)
    window.scrollTo(0,0)
    return
  }
  if (cmd==="resultsOverview" || (cmd==="go" && !s.n && i===8)) {
    await refresh()
    s.resultsOverview=true
    s.n=8
    render(false)
    window.scrollTo(0,0)
    return
  }
  if (cmd==="go" && !s.n && i>0 && $(".work .job")) {
    // A shortcut must keep the chosen channel instead of starting another draft.
    const heading = $(".channels-head")
    heading.dataset.target = i
    heading.querySelector("small").textContent = "เลือกช่องเพื่อเปิดหน้า" + names[i]
    heading.scrollIntoView({block:"start"})
    $(".work .job").focus({preventScroll:true})
    return
  }
  if (cmd==="new" || cmd==="addChannel" || (cmd==="go" && !s.n && i>0)) {
    await flushDraft()
    reset("codex")
    s.n=1
    s.keyword=""
    s.creatingChannel=true
    render(false)
    window.scrollTo(0,0)
    $("#projectName").focus({preventScroll:true})
    return
  }
  if (cmd === "go") {
    if (s.n===8 && !s.projectId && i!==0 && i!==8) return act("new")
    if (s.n===1 && i!==1 && $(".channel-form")) {
      if (s.creatingChannel && i!==0 && (i===7 || i===8)) return notify("สร้างช่องก่อนเปิดดูงานของช่องนี้")
      if (i!==0 && i!==7 && i!==8 && accountProblem()) return notify(accountProblem())
      if (!s.creatingChannel || i!==0) await saveChannel()
    }
    if (!i) {
      await flushDraft()
      await refresh()
    }
    go(i)
    return
  }
  if (cmd === "open") {
    const target = Number($(".channels-head")?.dataset.target)
    const channel = data.items.find(item=>item.id===arg || item.latest===arg)
    const id = target && target!==7 && channel ? channel.id : arg
    if (await openJob(id)) {
      if (target) go(target)
      else if (data.items.some(x=>x.id===arg && x.configured)) go(8)
    }
    return
  }
  if (cmd === "close") {
    dialog.close()
    return
  }
  if (cmd === "showVerification") {
    shownVerification = ""
    syncVerification()
    return
  }
  if (cmd === "focusShopee") {
    await post("focusShopee", {verification: job.status.verification.id})
    notify("ยืนยันในหน้าต่าง Shopee แล้วระบบจะทำต่อเอง")
    return
  }
  if (cmd === "verifySearch") {
    await post("login", {service: "shopee"})
    dialog.close()
    return
  }
  if(cmd==="disconnect"){
    const result=await post("disconnect",{service:arg})
    for(const key of result.services){
      accountState[key]={connected:false,label:"ยกเลิกการเชื่อมต่อแล้ว"}
      delete s.links[key]
    }
    if(result.services.includes("ads")){
      s.page=s.account=""
      s.pages=[];s.accounts=[]
    }
    render()
    notify("ยกเลิกแล้ว กดเข้าสู่ระบบเพื่อเลือกบัญชีใหม่"+(result.services.length>1?" · Facebook และ Meta AI ต้องเชื่อมใหม่":""))
    return
  }
  if(cmd==="reloadPages"){
    const result=await post("reloadPages")
    s.pages=result.pages
    s.accounts=result.accounts
    accountState.ads={...accountState.ads,...result}
    if(!s.pages.some(p=>p.id===s.page)) s.page=""
    if(!s.accounts.includes(s.account)) s.account=""
    render()
    notify("โหลดได้ "+s.pages.length+" เพจ"+(result.note?" · "+result.note:""))
    return
  }
  if (cmd === "login") {
    delete s.links[arg]
    accountState[arg] = { connected: false, label: "รอเข้าสู่ระบบ" }
    render()
    await post("login", { service: arg })
    notify("เข้าสู่ระบบในหน้าต่างที่เปิดขึ้น ระบบจะเชื่อมให้อัตโนมัติ")
  }
  if (cmd === "exposure") {
    exposure = null
    $("#allocation").innerHTML = allocation()
    exposure = await post("budget", { account: s.account })
  }
  if (cmd === "page") s.page = s.pages[i].id
  if (cmd === "recipe" && data.recipes.some(r => r.id === arg)) {
    s.recipe = arg
    dialog.close()
  }
  if (cmd === "newRecipe") {
    openModal("newRecipe")
    if (recipePrompt) $("#recipePrompt").value = recipePrompt
    return
  }
  if (cmd === "adrecipe") {
    openModal("adrecipe")
    return
  }
  if (cmd === "generateRecipe") {
    recipePrompt = $("#recipePrompt").value.trim()
    if (!recipePrompt) throw Error("อธิบายสูตรที่ต้องการก่อน")
    recipeDraft = await post("draftRecipe", { description: recipePrompt })
    openModal("reviewRecipe")
    return
  }
  if (cmd === "saveRecipe") {
    const recipe = await post("saveRecipe", {recipe: {
      name: $("#recipeName").value.trim(),
      description: $("#recipeDescription").value.trim(),
      budget_basis: "selected",
    }})
    data.recipes.push(recipe)
    s.recipe = recipe.id
    dialog.close()
  }
  if (cmd === "hours") {
    s.campaignHours = arg === "on"
    render()
    $('[data-do="hours:' + arg + '"]').focus({preventScroll:true})
    return
  }
  if (cmd === "timing") {
    s.start_mode = arg
    render()
    $('[data-do="timing:' + arg + '"]').focus({preventScroll:true})
    return
  }
  if (cmd === "scale" && data.scale_recipes.some(r => r.id === arg)) {
    s.scale_recipe = arg
    dialog.close()
  }
  if (cmd === "generateScale") {
    scalePrompt = $("#scalePrompt").value.trim()
    if (!scalePrompt) throw Error("อธิบายสูตรสเกลที่ต้องการก่อน")
    scaleDraft = await post("draftScaleRecipe", { description: scalePrompt })
    if (dialog.open && modal === "newScale") openModal("reviewScale")
    return
  }
  if (cmd === "saveScale") {
    const recipe = { name: $("#scaleName").value.trim() }
    for (const input of dialog.querySelectorAll("[data-scale]")) {
      const key = input.dataset.scale
      recipe[key] = key === "start_time" ? input.value : (input.value ? Number(input.value) : null)
    }
    const saved = await post("saveScaleRecipe", { recipe })
    data.scale_recipes.push(saved)
    s.scale_recipe = saved.id
    scalePrompt = ""
    dialog.close()
  }
  if (["newPage", "rulerecipe", "newScale", "daily"].includes(cmd)) {
    openModal(cmd)
    return
  }
  if (cmd === "brand") {
    const topic = s.topic || s.keyword
    const result = await post("brand", { topic })
    Object.assign(s, { newName: result.name, bio: result.bio, category: s.category || "สินค้า/บริการ" })
    openModal("newPage")
    return
  }
  if (cmd === "createPage") {
    if (!s.newName?.trim() || !s.bio?.trim() || !s.category?.trim()) throw Error("กรอกข้อมูลเพจให้ครบ")
    popup(
      "ยืนยันสร้างเพจจริง",
      box("<h3>" + esc(s.newName) + "</h3>" + esc(s.category) + "<p>" + esc(s.bio) + "</p>") +
        "<small>โปรแกรมจะสร้างภาพ 2 ภาพด้วย Meta AI ตั้งค่าเพจ แล้วปิดหน้าต่างที่ใช้ทำงาน</small>" +
        btn("สร้างเพจพร้อมรูปโปรไฟล์และภาพปก", "confirmPage", "hot"),
    )
    return
  }
  if (cmd === "confirmPage") {
    const progress = setInterval(async () => {
      try {
        const { message } = await api("/page-status")
        if (message && dialog.open && $("#notice")) {
          $("#notice").hidden = false
          $("#notice").textContent = message
        }
      } catch {
        clearInterval(progress)
      }
    }, 1500)
    let result
    try {
      result = await post("makePage", {
        confirm: true,
        name: s.newName,
        bio: s.bio,
        category: s.category,
      })
    } finally {
      clearInterval(progress)
    }
    dialog.close()
    s.pages = [result.page, ...s.pages.filter((p) => p.id !== result.page.id)]
    s.page = result.page.id
    s.lastCreated = s.page
    notify(result.label)
  }
  if (cmd === "searchTab" && arg !== s.searchTab) {
    if (arg === "rules" && s.mode !== "codex") throw Error("เลือก Shopee + Codex ที่หน้าบัญชีเพื่อค้นตามกฎ")
    s.searchTab = arg
    if (job) {
      if (Boolean(job.job.discovery_text) === (arg === "rules")) restoreSearch()
      else {
        if (!newSearch) s.previousSort = s.sort
        newSearch = true
        if (arg === "keyword") Object.assign(s, {keyword:"", extra:false, flash:false, min_rate:"", sort:"estimate"})
      }
    }
    if (arg === "rules" && !job && channelSearch()?.count) s.selection_count = channelSearch().count
  }
  if (cmd === "toggleDiscoveryTime") s.showDiscoveryTime = !s.showDiscoveryTime
  if (cmd === "saveDiscovery") {
    const text = discoveryText().trim()
    if (!text) throw Error("กรอกกฎการเลือกสินค้าก่อน")
    await updateSearch("saveRule", {text, filters:ruleFilters(true),summarize:true})
    const error=channelSearch().summaryError
    notify(error?"บันทึกแล้ว แต่ยังสรุปไม่ได้ · "+error:"บันทึกกฎแล้ว")
    requestAnimationFrame(()=>$(".discovery-summary")?.scrollIntoView({block:"nearest"}))
  }
  if (cmd === "scheduleDiscovery" || cmd === "rescheduleDiscovery") {
    const onlyTime = cmd === "rescheduleDiscovery"
    const query = onlyTime ? {time_only:true} : s.searchTab === "rules"
      ? {kind:"rules", text:discoveryText(), count:selectionLimit(), filters:ruleFilters(true)}
      : {kind:"keyword", ...keywordQuery()}
    await updateSearch("saveDiscovery", {
      ...query, at: s.discoveryTime ?? channelSearch()?.at ?? "08:00", enabled:true,
    })
    if (!onlyTime && query.kind === "rules") s.discoveryText = channelSearch().text
    delete s.discoveryTime
    s.showDiscoveryTime = false
    notify("เปิดลูปแล้ว · ค้นทุกวันเวลา " + channelSearch().at + " น. เริ่ม " + channelSearch().start)
  }
  if (cmd === "stopDiscovery") {
    if(arg==="legacy") data.discovery=await post("stopDiscovery")
    else await updateSearch("stopDiscovery")
    s.showDiscoveryTime = false
    notify("หยุดลูปรายวันแล้ว ยังใช้หาเลยได้")
  }
  if (cmd === "discoverNow") {
    const text = discoveryText().trim()
    if (!text) throw Error("กรอกกฎการเลือกสินค้าก่อน")
    const filters = ruleFilters(true)
    const result = await post("discoverNow", {text, filters, count:selectionLimit(), catalog_only:arg==="catalog", draftId:s.id ? undefined : s.projectId})
    if (s.id) {
      restoreSearch()
      store()
      await flushDraft()
    }
    s.id = s.projectId = result.id
    newSearch = false
    productScope = "all"
    Object.assign(s, {searchTab:"rules", discoveryText:text, showDiscoveryTime:false, editDiscovery:false,
      rule_extra:filters.extra, rule_flash:filters.flash, rule_min_rate:filters.min_rate,
      keys:[], sort:"priority", more_keywords:"", min_rate:"", extra:false, flash:false})
    await loadJob()
    s.keyword = job.job.keyword
  }
  if (cmd === "freshSearch" || cmd === "cancelSearch" || cmd === "focusSearch") {
    if (cmd === "freshSearch") {
      s.previousSort = s.sort
      newSearch = true
      s.keyword = ""
      if (s.searchTab === "rules") s.discoveryText = channelSearch()?.text || job.job.discovery_text
    }
    if (cmd === "cancelSearch") restoreSearch()
    if (cmd === "focusSearch" && s.searchTab === "rules") s.editDiscovery = true
    render()
    $(".query-bar input, .discovery textarea")?.focus()
    return
  }
  if (cmd === "scope") productScope = arg
  if (cmd === "remove") s.keys.splice(i, 1)
  if (cmd === "quantity") {
    s.selection_count = selectionLimit() + (arg === "up" ? 1 : -1)
    s.keys = s.keys.slice(0, selectionLimit())
  }
  if (cmd === "search") {
    const result = await post("new", {
      ...keywordQuery(),
      catalog_only:arg==="catalog",
      draftId: s.id ? undefined : s.projectId,
      mode: s.mode,
      wizard: true,
    })
    if (s.id && newSearch) {
      const query = {keyword: s.keyword, flash: s.flash, extra: s.extra, min_rate: s.min_rate,
        searchTab:"keyword", sort:s.sort}
      restoreSearch()
      store()
      await flushDraft()
      Object.assign(s, query)
    }
    if (result.pending) {
      await openJob(result.id)
      return
    }
    s.id = s.projectId = result.id
    newSearch = false
    s.showDiscoveryTime = false
    productScope = "all"
    s.more_keywords = ""
    s.keys = []
    store()
    await loadJob()
  }
  if (cmd === "best" || cmd === "selectAll") {
    const available = sortedProducts().filter(p => !s.keys.includes(p.key))
    s.keys.push(...available.slice(0, selectionLimit() - count()).map(p => p.key))
    productScope = "all"
  }
  if (cmd === "extend") {
    const keywords = s.more_keywords.split(/[,，\n]+/).map(w => w.trim()).filter(Boolean)
    if (!keywords.length || keywords.length > 5) throw Error("กรอกคีย์เวิร์ดเพิ่มเติมครั้งละ 1–5 คำ")
    await post("extend", { keywords })
    productScope = "all"
    s.more_keywords = ""
    await loadJob()
  }
  if (cmd === "clear") s.keys = []
  if (cmd === "item") {
    const key = productRows()[i].key
    if (!s.keys.includes(key) && count() >= selectionLimit()) throw Error("เลือกครบแล้ว ยกเลิกหนึ่งรายการก่อนสลับ")
    s.keys = toggle(s.keys, key)
  }
  if ((cmd === "toggle" || cmd === "pick") && !imageFormats.includes(arg)) return
  if (cmd === "toggle") {
    if (s.formats.includes(arg) && s.formats.length === 1) throw Error("ต้องเปิดอย่างน้อยหนึ่งแบบ")
    s.formats = toggle(s.formats, arg)
    if (s.formats.includes(arg)) {
      kind = arg
      openModal("pick")
    }
  }
  if (cmd === "pick") {
    kind = arg
    openModal("pick")
    return
  }
  if (cmd === "clone") {
    source = "URL"
    openModal("clone")
    return
  }
  if (cmd === "source") {
    source = arg
    openModal("clone")
    return
  }
  if (cmd === "extract") {
    let input = {}
    if (source === "URL") {
      input.url = $("#url").value.trim()
      if (!input.url.startsWith("https://")) throw Error("กรอก URL แบบ https://")
    } else {
      const file = $("#file").files[0]
      if (!file || file.size > 24 * 1024 * 1024) throw Error("เลือกไฟล์ขนาดไม่เกิน 24 MB")
      const value = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result)
        reader.onerror = reject
        reader.readAsDataURL(file)
      })
      input = { mime: file.type, data: value.split(",")[1] }
    }
    const result = await post("extract", { ...input, analyze: Boolean($("#analyze")?.checked) })
    data.styles.push(result)
    s.styles[kind] = [...new Set([...s.styles[kind], result.id])]
    store()
    openModal("pick")
    render()
    return
  }
  if (cmd === "preview") {
    showPreview(i)
    return
  }
  if (["style", "allStyles", "drawStyles", "useStyles"].includes(cmd)) {
    let selected
    if (cmd === "style") selected = toggle(s.styles[kind], arg)
    else if (cmd === "allStyles") selected = previewList.map(t => t.id)
    else {
      const input = $("#styleCount")
      if (!input.validity.valid) {
        input.setCustomValidity("กรอกจำนวนเต็มตั้งแต่ 1 ถึง " + previewList.length)
        input.reportValidity()
        return
      }
      const amount = input.valueAsNumber
      if (cmd === "useStyles" && amount === s.styles[kind].length) {
        dialog.close()
        return
      }
      selected = drawStyles(amount)
    }
    if (!selected.length) throw Error("เลือกอย่างน้อย 1 เทมเพลต")
    s.styles[kind] = selected
    if (cmd === "useStyles") {
      dialog.close()
      render()
      return
    }
    const scroll = dialog.scrollTop
    openModal("pick")
    dialog.scrollTop = scroll
    dialog.querySelector(`[data-do="${CSS.escape(action)}"]`)?.focus({preventScroll:true})
  }
  if (cmd === "cap") s.captions = toggle(s.captions, i)
  if (cmd==="attachCpc" && existingAds()) {
    const rules=cpcRules()
    notify("กำลังตรวจแคมเปญเดิมใน Ads Manager")
    await post("attachCpc",{rules,campaign:job.ads_draft.campaign})
    await loadJob()
    go(7)
    return
  }
  if (cmd === "start" || cmd==="planRoutine" || cmd==="enableDaily") {
    const recurring=cmd==="planRoutine"
    const daily=cmd==="enableDaily"
    if (budgetError()) throw Error(budgetError())
    if (!recurring && launchConflict()) throw Error(launchConflict())
    if (!recurring && !daily && startError()) {
      go(5)
      throw Error(startError())
    }
    const rules = cpcRules()
    const page = s.pages.find((p) => p.id === s.page)
    if (!page) throw Error("เลือกเพจก่อน")
    if (!daily &&
      !job.job.discovery_text && (job.job.keyword !== s.keyword.trim() ||
      job.job.flash !== s.flash ||
      job.job.extra !== s.extra ||
      +s.min_rate !== (job.job.min_rate || 0))
    )
      throw Error("เงื่อนไขเปลี่ยนไป กรุณาค้นหาสินค้าใหม่")
    const template={
      keys: s.keys,
      selection_count: adSetGoal(),
      sort: s.sort,
      formats: s.formats,
      styles: s.styles,
      custom: s.custom,
      fixed: s.fixed,
      captions: s.captions,
      page: page.name,
      account: s.account,
      budget: planned(),
      budget_per_item: +s.unitBudget,
      recipe: s.recipe,
      start_mode: recurring||daily?"immediate":s.start_mode,
      start_at: recurring||daily?null:startValue(),
      rules,
      autopublish: false,
    }
    if (daily) {
      const query=s.searchTab==="rules"
        ? {kind:"rules",text:discoveryText(),count:selectionLimit(),filters:ruleFilters(true)}
        : {kind:"keyword",...keywordQuery()}
      if (!validTime(s.dailyAt) || (s.dailyLaunch && !validTime(s.dailyLaunch)))
        throw Error("กรอกเวลาแบบ 24 ชั่วโมง เช่น 06:00")
      await flushDraft()
      await api("/action",{op:"enableDaily",id:s.projectId,template,query,at:s.dailyAt,
        launch_at:s.dailyLaunch||null,duplicates:s.dailyDuplicates,
        days:s.dailyDuplicates==="days"?+s.dailyDays:30,fallback:s.dailyFallback,
        start_today:s.dailyToday,publish:true})
      await refresh()
      await openJob(s.projectId)
      go(8)
      notify("เปิดระบบอัตโนมัติแล้ว")
      return
    }
    if(recurring) {
      const result=await post("planRoutine",{template})
      routinePanel(s.id,{...result,template})
      return
    }
    await post("create",template)
    await loadJob()
    go(7)
    return
  }
  if (["pause", "resume", "retry", "build", "watch", "cancelWait"].includes(cmd)) {
    await post(cmd, cmd === "watch" ? { enabled: !job.status.watch } : {})
    await loadJob()
  }
  if (cmd === "day" || cmd === "compare") s.compare = cmd === "compare"
  if (cmd === "date") {
    s.day = arg
    s.compare = false
  }
  if (cmd === "saveDaily") {
    await post("daily", { at: $("#at").value, build: true, publish: Boolean($("#publish")?.checked) })
    dialog.close()
    await refresh()
    notify("บันทึกตารางแล้ว")
  }
  if (cmd === "stopdaily") {
    await post("stopdaily")
    await refresh()
  }
  render()
}
document.addEventListener("click", async (e) => {
  const button = e.target.closest("[data-do]")
  if (!button || loading) return
  loading = true
  button.disabled = true
  const original = button.innerHTML
  const action = button.dataset.do
  const pending = {saveDiscovery:"กำลังสรุปกฎ…", reloadPages:"กำลังโหลดเพจ…", login:"กำลังเปิด…", search:"กำลังค้นหา…", discoverNow:"กำลังค้นหา…", refreshResults:"กำลังอ่าน Ads Manager…", confirmDeleteSet:"รอ Meta ยืนยัน…"}[action.split(":")[0]]
  if (pending || /^(scan|brand|extract|confirmPage|generateRecipe|generateScale|approveReview|openRepair|backToReview|repairRetry|focusShopee|confirmDeleteProject)/.test(action)) {
    button.setAttribute("aria-busy","true")
    button.textContent = pending || "กำลังดำเนินการ…"
  }
  try {
    await act(action)
  } catch (err) {
    notify(err.message)
  } finally {
    if (button.isConnected) {
      button.disabled = false
      button.removeAttribute("aria-busy")
      button.innerHTML = original
    }
    loading = false
  }
})
document.addEventListener("input", (e) => {
  if (e.target.id==="projectName") updateProfileSave()
  if (e.target.id === "deleteConfirmation") {
    $('[data-do="confirmDeleteProject"]').disabled = !deleteTarget || deleteTarget.busy ||
      e.target.value.trim() !== deleteTarget.confirmation
    return
  }
  if (e.target.id === "styleCount") {
    const input = e.target
    input.setCustomValidity("")
    const count = s.styles[kind].length
    $('[data-do="useStyles"]').textContent = input.validity.valid && input.valueAsNumber !== count
      ? "สุ่มและใช้ " + input.valueAsNumber + " แบบ" : "ใช้ " + count + " เทมเพลต"
    return
  }
  const k = e.target.dataset.field
  if (!k || e.target.tagName === "SELECT") return
  s[k] = e.target.value
  if (k === "keyword" && $("[data-query-label]")) $("[data-query-label]").textContent = s.keyword
  if (k === "start_date" || k === "start_time") {
    const error = startError()
    $("#schedule-error").textContent = error
    $("#start-summary").textContent = error ? "เวลาไทย" : startLabel(s.start_mode, startValue())
    if ($("#firstLaunch")) $("#firstLaunch").textContent = error || startLabel(s.start_mode, startValue())
  }
  if (k === "campaignOpen" || k === "campaignClose") $("#hoursNote").textContent = hoursNote()
  if (["start_time","campaignOpen","campaignClose"].includes(k) && $("#hoursError")) $("#hoursError").textContent = launchConflict()
  if (k === "unitBudget") {
    $("#allocation").innerHTML = allocation()
    $("#budget").textContent = money(budgetError() ? null : planned())
    if ($("#campaignBudget")) $("#campaignBudget").textContent = $("#budget").textContent
  }
  store()
})
document.addEventListener("change", async (event) => {
  if (event.target.id !== "postImageFile" || !postEdit) return
  const file = event.target.files[0], edit = postEdit, index = postEditImage
  if (!file) return
  if (file.size > 5*1024*1024 || !["image/jpeg","image/png","image/webp"].includes(file.type)) {
    notify("เลือก JPG, PNG หรือ WebP ไม่เกิน 5 MB")
    return
  }
  readPostEditor()
  try {
    const data = await new Promise((resolve,reject)=>{
      const reader = new FileReader()
      reader.onload = ()=>resolve(reader.result)
      reader.onerror = ()=>reject(Error("เปิดไฟล์ภาพไม่ได้"))
      reader.readAsDataURL(file)
    })
    if (postEdit !== edit) return
    edit.images[index] = {...edit.images[index],data,src:data}
    drawPostEditor()
  } catch (error) { notify(error.message) }
})
document.addEventListener("toggle",event=>{
  if (!event.target.matches?.('.adset-card') || !event.target.open) return
  s.reviewSet = event.target.dataset.reviewSet
  document.querySelectorAll('.adset-card[open]').forEach(card=>{if(card!==event.target) card.open=false})
  store()
},true)
document.addEventListener("keydown", (e) => {
  if (e.isComposing) return
  if (e.key === "Enter" && e.target.id === "styleCount") {
    e.preventDefault()
    $('[data-do="drawStyles"]').click()
  }
  if (e.key === "Enter" && e.target.dataset.field === "keyword") $('[data-do="search"]')?.click()
  if (e.key === "Enter" && e.target.dataset.field === "more_keywords") $('[data-do="extend"]')?.click()
})
document.addEventListener("change", (e) => {
  const k = e.target.dataset.field,
    c = e.target.dataset.check
  if (k === "mode") {
    if (s.n===1 && !s.id) {
      s.mode=e.target.value
      render()
      return
    }
    const id = !s.id && s.projectId
    reset(e.target.value)
    if (id) s.projectId = id
    go(1)
    syncConnections()
    return
  }
  if (c) s[c] = e.target.checked
  if (k) s[k] = e.target.value
  if (k === "selection_count") {
    s.selection_count = Math.round(selectionLimit())
    s.keys = s.keys.slice(0, s.selection_count)
    // Replacing the footer during blur would swallow the user's Next click.
    if (s.dailyRun) {
      e.target.value = s.selection_count
      $("#budget").textContent = money(budgetError() ? null : planned())
    } else render()
  }
  if (c || e.target.tagName === "SELECT" || ["from", "to"].includes(k)) render()
  store()
})
async function syncConnections() {
  if (connectionPolling || loading || dialog.open) return
  connectionPolling = true
  try {
    const latest = await api("/connections")
    const changed = JSON.stringify(latest) !== JSON.stringify(accountState)
    accountState = latest
    for (const k of Object.keys(services)) {
      if (latest[k]?.connected) s.links[k] = "เชื่อมแล้ว"
      else delete s.links[k]
    }
    const facebook = latest.ads
    if (facebook?.connected) {
      s.pages = [...(facebook.pages || [])]
      if (facebook.newPage) {
        const index = s.pages.findIndex((p) => p.id === facebook.newPage)
        if (index >= 0) {
          const [created] = s.pages.splice(index, 1)
          s.pages.unshift(created)
          if (s.n === 1 && s.lastCreated !== created.id && s.newName?.trim() === created.name) {
            s.page = created.id
            s.lastCreated = created.id
          }
        }
      }
      s.accounts = facebook.accounts || []
      if (s.pages.length && !s.pages.some((p) => p.id === s.page)) s.page = ""
      if (s.accounts.length && !s.accounts.includes(s.account)) s.account = ""
    } else if (s.n === 1) {
      s.pages = []
      s.accounts = []
    }
    if (changed && s.n === 1 && !loading && !dialog.open) render(false)
  } catch {
    if (s.n === 1) notify("กำลังเชื่อมต่อกับโปรแกรมอีกครั้ง")
  } finally {
    connectionPolling = false
  }
}
async function init() {
  await refresh()
  const cursor = readStorage(sessionStorage, cursorKey) || readStorage(localStorage, cursorKey)
  const legacy = !cursor && readStorage(localStorage, "affiliate.wizard2")
  await syncConnections()
  let restored = false
  if (cursor?.id && !cursor.home) restored = await openJob(cursor.id, null, true)
  else if (legacy?.n && ["codex", "agent"].includes(legacy.mode))
    restored = await openJob(legacy.id || newId(), legacy, true)
  if (!restored) render(false)
  const picker = readStorage(sessionStorage, "affiliate.picker")
  const position = readStorage(sessionStorage, "affiliate.position")
  sessionStorage.removeItem("affiliate.position")
  const sameStep = position && position.id === s.projectId && position.step === s.n
  if (sameStep) {
    window.scrollTo(0, position.top)
    if ($(".page-list")) $(".page-list").scrollTop = position.pages || 0
  }
  if (s.n === 3 && picker?.id === s.projectId && imageFormats.includes(picker.kind)) {
    kind = picker.kind
    openModal("pick")
    if (sameStep) {
      dialog.scrollTop = position.picker
      const index = previewList.findIndex(t => t.id === position.preview)
      if (index >= 0) {
        showPreview(index)
        zoomPreview(position.zoom)
      }
    }
  }
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)")
  setInterval(() => {
    if (s.n || document.hidden || viewer.open || dialog.open || reduceMotion.matches) return
    const current = $(".hero-bg .visible")
    if (!current) return
    const next = current.nextElementSibling || current.parentElement.firstElementChild
    if (next === current || !next.naturalWidth) return
    current.classList.remove("visible")
    next.classList.add("visible")
  }, 5000)
  setInterval(syncConnections, 3000)
  setInterval(async () => {
    if ((s.n && !(s.n===8 && s.resultsOverview)) || (!s.n && !data.discovery?.enabled && !data.items.some(x=>x.loop || x.searchSchedule?.enabled)) || loading || dialog.open) return
    try {
      const latest = await api("/jobs")
      if ((s.n && !(s.n===8 && s.resultsOverview)) || loading || dialog.open) return
      if (JSON.stringify(latest.items) !== JSON.stringify(data.items) ||
          JSON.stringify(latest.discovery) !== JSON.stringify(data.discovery)) {
        data = latest
        render(false)
      }
    } catch {
      notify("กำลังรอเชื่อมต่อเพื่ออัปเดตผลค้นหารายวัน")
    }
  }, 30000)
  let jobPollTime = 0
  setInterval(async () => {
    if (
      loading ||
      (dialog.open && modal !== "verification") ||
      !job ||
      ![2, 7, 8].includes(s.n) ||
      (job.status.state === "error" && Date.now() - jobPollTime < 5000) ||
      (!busy() && !job.status.watch && !["wait_open","wait_time"].includes(job.status.phase) && job.status.state !== "agent" &&
        job.status.state !== "error" &&
        !(job.status.retry_at && Date.now() >= Date.parse(job.status.retry_at)))
    )
      return
    jobPollTime = Date.now()
    loading = true
    try {
      const prev = job
      await loadJob()
      if (JSON.stringify(prev) !== JSON.stringify(job)) {
        if (s.n === 2 && job.status.stage === "search" && ["choosing", "empty"].includes(job.status.state)) {
          const available = new Set(job.candidates?.map(p => p.key))
          const kept = s.keys.filter(key => available.has(key))
          if (kept.length < s.keys.length) notify("สินค้าที่เลือกบางรายการไม่มีในผลล่าสุด กรุณาเลือกเพิ่ม")
          s.keys = kept
        }
        if (s.n === 2 && job.campaign && job.status.state !== "choosing") s.n = 7
        if (s.review && job.status.state === "ready" && prev.status.state !== "ready") postReview = await api("/review/"+s.id)
        render(false)
        if (s.n === 7 && (job.status.state === "error" && prev.status.state !== "error" ||
            job.status.verification && !prev.status.verification)) window.scrollTo(0,0)
      }
    } catch {
      notify("ขาดการเชื่อมต่อ กำลังลองอีกครั้ง")
    } finally {
      loading = false
    }
  }, 1500)
}
init().catch((e) => {
  main.textContent = e.message
  main.appendChild(
    Object.assign(document.createElement("button"), {
      textContent: "ลองอีกครั้ง",
      onclick: () => location.reload(),
    }),
  )
})
