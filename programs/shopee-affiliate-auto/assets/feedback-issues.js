/* Problems the program wrote down by itself (issue_report.py), offered inside the feedback chat.
   The person reads the exact text, may shorten it, and puts it into the chat; nothing goes anywhere before that.
   The shared widget (feedback.js) is copied unchanged, so this only adds a card and a pill beside its button. */
(() => {
 const root=document.querySelector('.desktop-feedback');
 if(!root)return;
 const POLL_MS=15000, WAIT_MS=1000;
 let issues=[], scope='', shown='', busy=false, card, pill, timer;
 const make=(tag,cls,text='')=>{const el=document.createElement(tag);el.className=cls;el.textContent=text;return el};
 function say(message){
  const box=document.getElementById('toast');
  box.textContent=message;box.hidden=false;setTimeout(()=>box.hidden=true,5000);
 }
 async function answer(response){
  const data=await response.json();
  if(!response.ok)throw Error(data.error||'ติดต่อโปรแกรมไม่ได้');
  return data;
 }
 async function act(action,extra){
  const {token}=await answer(await fetch('/api/account'));
  return answer(await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},
                                           body:JSON.stringify({action,...extra})}));
 }
 function build(panel){
  card=make('section','fb-issue');card.hidden=true;card.setAttribute('aria-label','ปัญหาที่โปรแกรมพบเอง');
  panel.querySelector('#fbAtt').before(card);
  pill=make('button','fb-issue-pill');pill.type='button';pill.hidden=true;pill.onclick=()=>window.fbToggle(true);
  panel.after(pill);
 }
 function render(){
  const issue=issues[0];
  card.hidden=pill.hidden=!issue;
  if(!issue){shown='';card.replaceChildren();return}
  pill.textContent='พบปัญหา '+issues.length+' เรื่อง';
  const count=issues.length>1?' (เหลือ '+issues.length+' เรื่อง)':'';
  if(shown===issue.id){card.querySelector('b').textContent='โปรแกรมพบปัญหา'+count;return}  // keep what is being typed
  shown=issue.id;
  const text=make('textarea','fb-issue-text');
  text.value=issue.text;text.rows=4;text.maxLength=4000;text.setAttribute('aria-label','ข้อความที่จะใส่ในแชท');
  const put=make('button','fb-issue-put','ใส่ในแชท'), drop=make('button','fb-issue-drop','ไม่ต้องแจ้ง');
  put.onclick=()=>run(()=>add(issue,text));
  drop.onclick=()=>run(()=>act('issueDiscard',{id:issue.id}));
  const line=make('div','fb-issue-line');line.append(put,drop);
  card.replaceChildren(make('b','','โปรแกรมพบปัญหา'+count),
   make('p','','ตัดข้อมูลส่วนตัวออกแล้ว อ่านและแก้ได้ก่อน ข้อความอยู่ในเครื่องนี้จนกว่าคุณจะกดส่งให้ทีมงาน'),text,line);
 }
 async function add(issue,box){
  const text=box.value.trim();
  if(text!==issue.text){
   const saved=await act('issueEdit',{id:issue.id,text});
   issue.text=box.value=saved.text;issue.reviewed=saved.reviewed;
   if(saved.text!==text)return say('ตัดข้อมูลส่วนตัวเพิ่มแล้ว อ่านอีกครั้งก่อนกดใส่ในแชท');
  }
  await act('issueSend',{id:issue.id,reviewed:issue.reviewed,scope});
  say('ใส่ในแชทแล้ว');
 }
 async function run(work){
  if(busy)return;
  busy=true;card.querySelectorAll('button').forEach(b=>b.disabled=true);
  try{await work()}catch(error){say(error.message)}
  finally{busy=false;card.querySelectorAll('button').forEach(b=>b.disabled=false);load()}
 }
 async function load(){
  clearTimeout(timer);
  const panel=root.querySelector('#fbPanel');
  if(!panel||!panel.querySelector('#fbAtt')){timer=setTimeout(load,WAIT_MS);return}   // feedback-loader.js is still at it
  if(!card||!root.contains(card)){build(panel);shown=''}
  if(!busy){
   try{
    const data=await answer(await fetch('/api/feedback/issues'));
    if(!busy){issues=data.issues||[];scope=data.scope;render()}
   }catch{/* signed out or restarting: ask again at the next turn */}
  }
  clearTimeout(timer);timer=setTimeout(load,POLL_MS);
 }
 load();
})();
