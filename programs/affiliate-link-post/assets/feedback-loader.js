/* Host mounts .desktop-feedback with data-config containing its program slug. */
(() => {
  const root=document.querySelector('.desktop-feedback');
  if(!root)return;
  const version=new URL(document.currentScript.src).search;
  function localize(){
    const config=JSON.parse(root.dataset.config||'{}');
    const offline=root.querySelector('#fbOff');
    if(config.offline===false){
      // The original poller still toggles this element on every status update.
      offline.replaceChildren();
      offline.style.display='none';
    }else if(config.offline)offline.textContent=config.offline;
    if(!config.name)return;
    // Only touch the two built-in hints. Chat messages and reports are user data.
    const list=root.querySelector('#fbList'), box=root.querySelector('#fbText');
    const hints=new MutationObserver(()=>{
      const hint=list.querySelector(':scope > .fb-empty')?.firstChild;
      if(hint?.nodeType===Node.TEXT_NODE && hint.data.includes('MV Studio'))
        hint.data=hint.data.replace('MV Studio',()=>config.name);
      if(box.placeholder.includes('MV Studio') && config.name!=='MV Studio')
        box.placeholder=box.placeholder.replace('MV Studio',()=>config.name);
    });
    hints.observe(list,{childList:true});
    hints.observe(box,{attributes:true,attributeFilter:['placeholder']});
  }
  async function load(){
    try{
      const response=await fetch('/assets/feedback.html'+version);
      if(!response.ok)throw Error('เปิดแชทแจ้งปัญหาไม่สำเร็จ');
      root.innerHTML=await response.text();
      localize();
      const script=document.createElement('script');
      script.src='/assets/feedback.js'+version;
      script.onerror=()=>{root.textContent='เปิดแชทแจ้งปัญหาไม่สำเร็จ กรุณาโหลดโปรแกรมใหม่'};
      document.body.append(script);
    }catch{
      const retry=document.createElement('button');
      retry.textContent='เปิดแชทแจ้งปัญหาอีกครั้ง';
      retry.onclick=load;
      root.replaceChildren(retry);
    }
  }
  load();
})();
