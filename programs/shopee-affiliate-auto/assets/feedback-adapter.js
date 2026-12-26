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
