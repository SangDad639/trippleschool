// Opt-in white-faced rural family characters; existing renderers stay unchanged.
(() => {
 const pen='#242126', white='#FFFEF5';
 function character(id,x,ground,scale,dir,pose,mood,speaker){
  const a=film.cast[id];if(!a)return;
  const contacts=[];
  const walking=pose==='walk',beat=sin(T*6),bob=walking?Math.abs(beat)*4:sin(T*2)*1.1;
  x-=walking?dir*130*(1-smooth(0,.7,U)):0;
  push(x,ground+bob,scale);c.scale(dir,1);
  oval(0,3,55,10,'#251A2540');
  for(const d of [-1,1]){const step=walking?beat*d*18:0;
   path(`M${d*18} -74L${d*23+step*.5} -36L${d*27+step} -3`,null,pen,5);
   oval(d*27+step,0,12,5,pen);
  }
  const lean=mood==='sad'?-.065:pose==='shy'?.065:pose==='think'?-.045:0;
  push(0,-80,1,lean+sin(T*1.8)*.009);c.translate(0,80);
  path('M-33-202Q-51-195-45-168L-41-99Q-20-82 40-91L44-156Q49-192 28-202Q0-214-33-202Z',a.color,pen,3);
  path('M30-190Q40-150 32-105',null,a.shadow,4);
  if(a.role==='w'){
   path('M-42-111H42L49-65H-49Z',a.shadow,pen,3);
   for(const y of [-102,-90,-77])line(-44,y,45,y,'#D9B45E',3);
   path('M-32-200L42-135L33-119L-43-183Z','#AB494A',pen,2);
   oval(-16,-174,3,3,'#EDD69B');
  }else{
   rect(-42,-96,84,24,a.shadow,pen,2,4);
   for(const y of [-183,-159,-135])line(-38,y,38,y,'#FFFFFF3B',3);
   for(const xx of [-23,0,24])line(xx,-195,xx,-102,'#24334245',2);
  }
  let hx=65,hy=-104;
  if(pose==='point'){hx=105;hy=-199}
  if(pose==='give'||pose==='hold'){hx=91;hy=-126}
  if(pose==='think'){hx=48;hy=-257}
  if(pose==='wave'){hx=77;hy=-253+sin(T*6)*7}
  if(pose==='shy'){hx=10;hy=-129}
  if(pose==='wow'){hx=81;hy=-238}
  if(mood==='shock'){hx=83;hy=-224}
  for(const d of [-1,1]){
   let tx=d<0?-57:hx,ty=d<0?-106:hy;
   if(walking){tx+=d*beat*12;ty+=d*beat*9}
   ty+=sin(T*2.5+d)*2;
   path(`M${d*39} -182Q${d*62} ${Math.max(-177,ty+12)} ${tx} ${ty}`,null,pen,5);
   oval(tx,ty,5,5,white,pen,2);
   if(d>0&&pose==='hold')contacts.push({matrix:c.getTransform(),x:tx,y:ty});
  }
  push(0,-281+sin(T*2)*1.2,1,mood==='shock'?.035:pose==='think'?-.05:0);
  oval(0,0,81,79,white,pen,4);
  const female=a.role==='w';
  if(female){
   path('M-78 3Q-91-54-52-72Q-7-99 50-69L75-31L43-48L7-55L-21-37L-55-48L-72 7Z',a.hair,pen,3);
   oval(-59,-69,25,22,a.hair,pen,3);oval(-55,-73,10,9,'#B45166');oval(-46,-65,8,8,'#D7B366');
  }else{
   path('M-77-2Q-85-54-41-75Q6-94 51-65L75-29L40-43L12-55L-15-43L-48-47L-68 1Z',a.hair,pen,3);
   if(a.hat==='cap'){
    path('M-75-44Q-72-101-13-104Q48-102 65-49Z','#AD3C35',pen,3);
    path('M-71-49L90-43L90-31L-75-34Z','#CC5845',pen,3);
   }else{
    path('M-71-57Q0-83 68-49L65-35Q-4-56-74-41Z','#5D8C6B',pen,2);
    for(let xx=-60;xx<65;xx+=14)line(xx,-62+xx*.12,xx,-43+xx*.12,'#D3D3A5',2);
   }
  }
  const blink=(T+Math.abs(x)*.003)%4.4<.13;
  for(const d of [-1,1]){
   const ex=d*30;
   line(ex-11,-13+(mood==='sad'?d*10:mood==='shock'?-12:0),ex+10,-14,pen,4);
   if(mood==='shock'&&!blink){oval(ex,10,16,19,white,pen,3);oval(ex,11,5,8,pen)}
   else path(`M${ex-10} 10q10 ${blink?3:-1} 20 0`,null,pen,4);
  }
  if(mood==='shy'){oval(-49,29,13,5,'#D9858755');oval(49,29,13,5,'#D9858755')}
  const speaking=id===speaker&&(film.levels[Math.round(T*30)]||0)>.035;
  if(speaking||mood==='shock')oval(0,43,7,speaking?5+9*(film.levels[Math.round(T*30)]||0):10,'#5B3A3E');
  else path(mood==='sad'?'M-13 47q13-12 26 0':mood==='smile'?'M-12 40q12 10 24 0':'M-9 44h18',null,pen,3);
  if(mood==='shock')path('M66-5Q50 19 62 23Q79 24 66-5Z','#82C9DC',pen,2);
  pop();pop();pop();return contacts;
 }
 function thought(id){
  const image=pictures.get(id);if(!image)return;
  const lift=5*sin(T*1.7),k=smooth(0,.28,U);
  push(360,359+lift,Math.max(.02,k));
  rect(-226,-159,452,318,'#FFFAE4',pen,4,27);
  c.drawImage(image,-215,-149,430,298);
  pop();
  for(const [x,y,r] of [[317,557,12],[289,591,8],[268,615,5]])oval(x,y,r,r,white,pen,2);
 }
 window.renderShot=(frame,index)=>{
  const s=film.shots[index];T=frame/30;U=Math.max(0,T-s.start);
  const both=s.left&&s.right,propOnly=Boolean(s.prop&&!s.left&&!s.right);
  const floorProp=Boolean(s.prop&&s.focus==='object'&&!propOnly);
  const lx=floorProp?180:226,rx=floorProp?540:505;
  const close=Boolean((s.close||s.view==='close')&&!propOnly);
  const subject=s.speaker||(s.otherFace==='shock'?s.right:s.left)||s.right;
  const cx=close&&both?(subject===s.right?rx:lx):357;
  const zoom=(close?1.72:1)+.018*smooth(0,2,U);
  const centerX=close?Math.max(360/zoom,Math.min(720-360/zoom,cx)):360;
  c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.lineCap=c.lineJoin='round';
  rect(0,0,720,1280,'#7C6B51');
  push(360,640,zoom);c.translate(-centerX,close? -830:-640);
  const background=pictures.get(s.place),cover=Math.max(720/background.naturalWidth,1280/background.naturalHeight);
  const bw=background.naturalWidth*cover,bh=background.naturalHeight*cover;
  c.drawImage(background,(720-bw)/2,(1280-bh)/2,bw,bh);
  const light=c.createRadialGradient(340,203,40,340,430,1000);
  light.addColorStop(0,'#FFF0BB32');light.addColorStop(.5,'#FFE3A20A');light.addColorStop(1,'#20182D55');rect(0,0,720,1280,light);
  const scale=both?1.13:1.24;
  const contacts=[];
  if(s.left)contacts.push(...(character(s.left,both?lx:357,1088,scale,1,s.pose,s.face,s.speaker)||[]));
  if(s.right)contacts.push(...(character(s.right,both?rx:357,1088,scale,-1,s.otherPose,s.otherFace,s.speaker)||[]));
  if(s.prop){
   const image=pictures.get(s.prop);
   if(image&&(propOnly||floorProp)){
    const width=propOnly?610:420,base=propOnly?1050:1100;
    c.save();c.translate(360+sin(T*1.7)*1.5,base);c.rotate(.015*sin(T*2));
    c.drawImage(image,-width/2,-width,width,width);c.restore();
    if(floorProp)for(const hand of contacts){
     c.save();const m=hand.matrix;c.setTransform(m.a,m.b,m.c,m.d,m.e,m.f);
     oval(hand.x,hand.y,5,5,white,pen,2);c.restore();
    }
   }else if(!close)thought(s.prop);
  }
  pop();
  if(s.headline){rect(125,91,470,53,'#21212C99',null,0,8);txt(s.headline,360,119,27,451,'#FFFEF5')}
  const sub=s.sub||s.say;const size=sub.length>28?36:40;
  c.font='bold '+size+'px K';const w=Math.min(642,c.measureText(sub).width+36);
  rect(360-w/2,1130,w,67,'#242029D9',null,0,10);txt(sub,360,1165,size,w-24,'#FFFEF5');
  return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
 };
})();
