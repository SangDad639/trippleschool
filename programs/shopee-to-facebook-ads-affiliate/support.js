"use strict";
(() => {
  const root = document.getElementById("supportRoot");
  const escape = value => String(value ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const icon = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 3C6.48 3 2 6.6 2 11.05c0 3.98 3.55 7.32 8.35 7.95.33.07.77.22.88.5.1.25.07.65.03.9l-.14.85c-.04.25-.2.98.86.53 1.06-.45 5.72-3.37 7.8-5.77C21.2 14.43 22 12.83 22 11.05 22 6.6 17.52 3 12 3z"/></svg>';
  root.innerHTML = '<button class="support-fab" aria-label="แจ้งปัญหา / เสนอความคิดเห็น" title="แจ้งปัญหา / เสนอความคิดเห็น">'+icon+'</button>'+
    '<section class="support-panel" role="dialog" aria-labelledby="supportHeading" hidden>'+
    '<div class="support-head">'+icon+'<div><h3 id="supportHeading">แจ้งปัญหา · เสนอความคิดเห็น</h3><small>Shopee to Facebook Ads Affiliate</small></div>'+
    '<button type="button" class="support-close" aria-label="ปิดแจ้งปัญหา">×</button></div>'+
    '<form class="support-form"><div class="support-kinds" role="group" aria-label="ประเภทรายงาน">'+
    '<button type="button" data-kind="bug" aria-pressed="true">🐞 แจ้งปัญหา</button><button type="button" data-kind="idea" aria-pressed="false">💡 เสนอความคิดเห็น</button></div>'+
    '<small id="supportConnection" role="status">ส่งให้ทีมงานเดียวกับ MV Studio</small>'+
    '<label>หัวข้อ<input id="supportTitle" maxlength="160" required placeholder="เช่น กดสร้างภาพแล้วค้าง"></label>'+
    '<label>รายละเอียด<textarea id="supportText" rows="4" maxlength="3500" required placeholder="เล่าว่ากดอะไร เกิดอะไรขึ้น และอยากให้เป็นอย่างไร…"></textarea></label>'+
    '<div class="support-attachments"></div><label class="support-attach">＋ แนบรูป <small>ไม่เกิน 5 ภาพ · ภาพละ 4 MB</small>'+
    '<input id="supportFiles" type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple hidden></label>'+
    '<label class="support-log"><input id="supportIncludeLog" type="checkbox">แนบประวัติการทำงานของงานนี้</label>'+
    '<small>ชื่อ Shopee to Facebook Ads Affiliate และหน้าที่พบปัญหาจะติดไปกับรายงานอัตโนมัติ ภาพที่แนบจะส่งให้ทีมงานด้วย</small>'+
    '<p id="supportResult" role="status" aria-live="polite"></p>'+
    '<button type="submit" class="support-send">ส่งให้ทีมงาน</button>'+
    '<details class="support-history"><summary>รายงานที่ส่งจากโปรแกรมนี้</summary><div></div></details></form></section>';
  const q = selector => root.querySelector(selector);
  const panel = q(".support-panel"), fab = q(".support-fab"), form = q("form");
  let connected = false, kind = "bug", files = [], requestId = crypto.randomUUID(), busy = false, frozen = null;
  function saved() { try { localStorage.setItem("affiliate.support.draft",JSON.stringify({kind,title:q("#supportTitle").value,text:q("#supportText").value})); } catch {} }
  try {
    const draft = JSON.parse(localStorage.getItem("affiliate.support.draft") || "null");
    if (draft) { kind = draft.kind === "idea" ? "idea" : "bug"; q("#supportTitle").value=draft.title || ""; q("#supportText").value=draft.text || ""; }
  } catch {}
  function result(text,error=false) { q("#supportResult").textContent=text; q("#supportResult").className=error ? "support-error" : "support-success"; }
  function setKind(value) {
    kind=value;
    root.querySelectorAll("[data-kind]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.kind===kind)));
    saved();
  }
  setKind(kind);
  function attachments() {
    q(".support-attachments").innerHTML=files.map((f,i)=>'<span><img src="'+f.url+'" alt="'+escape(f.file.name)+'"><button type="button" data-remove="'+i+'" aria-label="เอารูป '+(i+1)+' ออก">×</button></span>').join("");
  }
  function addFiles(list) {
    for (const file of [...list]) {
      if (!/^image\/(png|jpeg|webp|gif)$/.test(file.type)) { result("แนบได้เฉพาะภาพ PNG, JPG, WebP และ GIF",true);continue; }
      if (file.size>4*1024*1024) {result("ภาพละไม่เกิน 4 MB",true);continue;}
      if (files.length===5) {result("แนบได้ไม่เกิน 5 ภาพ",true);break;}
      files.push({file,url:URL.createObjectURL(file)});
    }
    attachments();
  }
  async function status() {
    try {
      const state = await api("/action",{op:"supportStatus"});
      connected=state.connected;
      q("#supportConnection").textContent=state.note;
      q(".support-send").disabled=!connected || busy;
      q(".support-history > div").innerHTML=state.reports.length ? state.reports.map(row=>
        '<p><b>'+escape(row.title)+'</b><br><small>'+escape(row.id ? "ส่งแล้ว · #"+row.id : "รอส่งอีกครั้ง")+' · '+
        escape(new Date(row.time).toLocaleString("th-TH"))+'</small>'+
        (!row.id ? '<button type="button" data-retry="'+escape(row.requestId)+'">ส่งรายงานเดิมอีกครั้ง</button>' : '')+'</p>').join("") : '<small>ยังไม่มีรายงาน</small>';
    } catch { q("#supportConnection").textContent="ยังเชื่อมต่อโปรแกรมไม่ได้ ลองเปิดอีกครั้ง"; }
  }
  function toggle(open) {
    panel.hidden=!open;
    fab.hidden=open;
    if(open) {status();q("#supportTitle").focus();} else fab.focus();
  }
  fab.addEventListener("click",()=>toggle(true));
  q(".support-close").addEventListener("click",()=>toggle(false));
  panel.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();toggle(false);}});
  root.addEventListener("click",async e=>{
    const tab=e.target.closest("[data-kind]");
    if(tab && !busy && !frozen) setKind(tab.dataset.kind);
    const remove=e.target.closest("[data-remove]");
    if(remove && !busy && !frozen) {const [old]=files.splice(+remove.dataset.remove,1);URL.revokeObjectURL(old.url);attachments();}
    const retry=e.target.closest("[data-retry]");
    if(retry && !busy) {
      busy=true;retry.disabled=true;q(".support-send").disabled=true;
      try {
        const reply=await api("/action",{op:"retrySupport",requestId:retry.dataset.retry});
        result("ส่งให้ทีมงานแล้ว ✓ เลขรายงาน #"+reply.id);
        await status();
      } catch(error) {result(error.message,true);retry.disabled=false;}
      finally {busy=false;q(".support-send").disabled=!connected;}
    }
  });
  q("#supportFiles").addEventListener("change",e=>{if(!frozen) addFiles(e.target.files);e.target.value="";});
  q("#supportText").addEventListener("paste",e=>{
    const pasted=[...e.clipboardData.items].filter(i=>i.kind==="file").map(i=>i.getAsFile()).filter(Boolean);
    if(pasted.length && !busy && !frozen){e.preventDefault();addFiles(pasted);}
  });
  form.addEventListener("input",saved);
  const encode = file => new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({type:file.type,data:reader.result.split(",")[1]});
    reader.onerror=()=>reject(Error("อ่านภาพไม่สำเร็จ"));
    reader.readAsDataURL(file);
  });
  function fields(lock) {
    form.querySelectorAll("input,textarea,[data-kind],[data-remove]").forEach(n=>n.disabled=lock);
  }
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    if(busy || !connected || !form.reportValidity()) return;
    busy=true;fields(true);q(".support-send").disabled=true;q(".support-send").textContent="กำลังส่ง…";
    result("กำลังส่งรายงานของ Shopee to Facebook Ads Affiliate ให้ทีมงาน");
    try {
      if(!frozen) frozen={requestId,kind,title:q("#supportTitle").value.trim(),text:q("#supportText").value.trim(),
        images:await Promise.all(files.map(f=>encode(f.file))),includeLog:q("#supportIncludeLog").checked,
        project:s.id || null,screen:names[s.n]};
      const reply=await api("/action",{op:"sendSupport",report:frozen});
      result("ส่งให้ทีมงานแล้ว ✓ เลขรายงาน #"+reply.id);
      frozen=null;requestId=crypto.randomUUID();q("#supportTitle").value="";q("#supportText").value="";
      q("#supportIncludeLog").checked=false;
      files.forEach(f=>URL.revokeObjectURL(f.url));files=[];attachments();
      try{localStorage.removeItem("affiliate.support.draft");}catch{}
      fields(false);await status();
    } catch(error) {
      result(error.message,true);
      // Preserve the exact request on retry so a timeout cannot send duplicate mail.
      if(frozen) result(error.message+" · กดส่งอีกครั้งเพื่อส่งรายงานเดิม",true);
      else fields(false);
    } finally {
      busy=false;q(".support-send").disabled=!connected;
      q(".support-send").textContent=frozen ? "ส่งรายงานเดิมอีกครั้ง" : "ส่งให้ทีมงาน";
    }
  });
})();
