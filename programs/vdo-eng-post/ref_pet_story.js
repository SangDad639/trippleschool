// Reusable pet-story renderer. Species, poses and shots come from the film.
(() => {
 const pen='#242126', white='#FFFEF5';

 function mix(hex,amount){const n=parseInt(hex.slice(1),16);return 'rgb('+[n>>16,(n>>8)&255,n&255].map(v=>Math.round(v+(255-v)*amount)).join(',')+')'}
 function catDetail(a,x,y,s,dir,pose,mood){
  const t=T,u=U,fur=a.color,milk='#fff9ee',lying=pose==='lie';
  const retreat=mood==='shock'&&pose==='walk',sniff=pose==='sniff'||pose==='think',pulling=pose==='scratch'||pose==='give'||pose==='hold',beat=sin(t*11),lift=pulling?beat*6:0
  push(x,y,s);c.scale(dir,1)
  oval(0,0,95,12,'#30102044')
  const tip=115+sin(t*4)*22
  let tail='M25 -45C106 -2 110 -70 '+tip+' -128'
  path(tail,null,pen,33);path(tail,null,fur,23)
  line(tip,-127,tip-2,-109,milk,21)
  for(const d of [-1,1]){
   oval(d*24,-23,20,29,fur,pen,5);oval(d*24-7,-7,25,11,milk,pen,4)
  }
  push(0,-31,1,retreat?.25:sniff?-.32:-.12)
  oval(0,lying?-25:-55,lying?83:52,lying?30:77,vert(-100,5,mix(fur,.25),fur,a.shadow),pen,6);if(!lying)oval(-22,-57,27,61,milk)
  path('M48 -79L17 -72L50 -65M50 -56L18 -47L48 -42','#b1451d')
  for(const d of [-1,1]){
   const px=lying?d*31+30:pulling?-96+d*7:-58,py=lying?-10:pulling?-101+lift*d*3+d*12:-30+d*7
   const arm='M'+(d*18)+' -92Q-38 -50 '+px+' '+py
   path(arm,null,pen,29);path(arm,null,fur,19);oval(px,py,15,13,milk,pen,4)
  }
  push((lying?55:-17)+(sniff?9*sin(11*t):0),(lying?-73:-152)+lift,1,retreat?.3:.09*sin(t*3))
  for(const d of [-1,1]){
   push(d*51,-36,1,d*(retreat?.95:.15+.08*sin(t*7)))
   path('M-29 5L-3 -60Q0 -66 6 -58L31 6Z',fur,pen,6)
   path('M-16 -5L0 -43L18 -3Z','#ff9786');pop()
  }
  oval(0,0,88,73,vert(-67,75,mix(fur,.36),fur,a.shadow),pen,6)
  oval(-15,38,49,30,milk)
  for(const d of [-1,0,1])path('M'+(d*20-7)+' -67l9 31 6 -31','#af451e')
  for(const d of [-1,1]){
   const ex=d*35-13
   if(lying||mood==='laugh'||sin(t*3.7)>.97)path('M'+(ex-17)+' 2q17 -21 34 0',null,pen,6)
   else {
    oval(ex,2,21,24,'#fff9e6',pen,4)
    const gl=pose==='think'?8:-7
    oval(ex+gl,-1,13,18,'#b86012',pen,2);oval(ex+gl,-4,10,14,pen);oval(ex+gl-4,-12,5,5,'white')
   }
   line(d*54,31,d*98,22,pen,2);line(d*52,39,d*94,47,pen,2)
  }
  path('M-27 24L-9 24L-18 33Z','#f78986',pen,3)
  path('M-32 35Q-24 42 -18 33Q-10 42 0 34',null,pen,3)
  pop();pop();pop()
 }

function dogDetail(a,x,y,s,dir,pose,mood) {
  const t=T,gait=pose==='walk'?1:0,look=pose==='think'?-1:0,lying=pose==='lie',drink=lying?.85:pose==='sniff'?.65:0,
        paw=pose==='scratch'?.65+.2*sin(t*12):pose==='give'||pose==='hold'?.7:0,shake=mood==='shock'?.35:0,milk='#fff9ee';
  const phase=t*19, bob=-Math.abs(sin(phase))*24*gait+3*sin(6*t)
  push(x,y,s);c.scale(dir,1)
  oval(0,0,112,13,'#32122c49')
  const coat=a.color,dark=a.shadow
  function leg(front,d){
    const angle=phase+(front?Math.PI:0)+.65*d
    const k=(front?51:-54)+d*8
    const high=front&&d===1?paw:0;const toe=k+gait*45*sin(angle)+high*42
    const lift=lying?-3:Math.max(0,cos(angle))*28*gait+high*58
    const limb='M'+k+' '+(-67+bob)+' Q'+(k+(front?-1:1)*14)+' '+(-28-lift)+' '+toe+' '+(-11-lift)
    path(limb,null,pen,27);path(limb,null,d<0?dark:coat,18);oval(toe+3,-10-lift,17,10,milk,pen,4)
  }
  leg(false,-1);leg(true,-1)
  push(0,bob)
  push(-71,-82,1,.6*sin(13*t))
  path('M0 0Q-51 -16 -39 -51',null,pen,35)
  path('M0 0Q-51 -16 -39 -51',null,coat,25);oval(-39,-51,12,12,milk);pop()
  oval(0,-79,88,52,vert(-125,-27,mix(coat,.4),dark),pen,6)
  oval(49,-77,30,42,milk)
  path('M18 -125L-14 -143L4 -110L-29 -104L31 -93L55 -44L81 -120Z','#eb302b',pen,5)
  pop()
  leg(false,1);leg(true,1);if(paw>.15){push(62+42*paw,-12-58*paw,paw);oval(0,0,26,26,milk,pen,4);oval(0,5,12,9,"#eb8c88");for(const d of [-1,0,1])oval(d*11,-9,4,6,"#eb8c88");pop()}
  push(70+drink*28+shake*22,-155+drink*60+bob+4*sin(phase*.5),1,.1*sin(phase)*gait+look*.19+drink*.22+shake*.37)
  for(let d of [-1,1]){
    push(d*64,-27,1,d*(.49+gait*.48*sin(phase)))
    oval(0,17,30,48,dark,pen,6);pop()
  }
  let shape=new Path2D()
  for(let i=0;i<=144;i++){
    let a=i*Math.PI/72,r=79+3.6*sin(a*16)
    shape.lineTo(r*cos(a),r*.92*sin(a))
  }
  shape.closePath();paint(shape,vert(-58,70,mix(coat,.55),coat),pen,6)
  oval(19,34,47,31,milk)
  for(let d of [-1,1]){
   let ex=12+d*31
   if(lying||sin(t*6)>.974)path('M'+(ex-13)+' -2q13 -14 26 0',null,pen,5)
   else{
    oval(ex,-5,17,20,milk,pen,3);oval(ex+5-look*9,-4,12,16,d<0?'#7b461c':'#457baa',pen,3)
    oval(ex+6-look*9,-3,8,11,pen);oval(ex+2-look*9,-11,5,5,'white')
   }
   oval(ex,20,9,4,'#ed9d99')
  }
  oval(25,23,13,9,pen)
  {
   path('M8 36Q17 47 25 33Q36 46 46 34',null,pen,4)
   if(!look||drink>.4)path('M15 41Q19 71 33 44','#fa7691',pen,3)
  }
  pop();pop()
}


 function animal(a,x,ground,scale,dir,pose,mood){
  if(a.role==='cat'||a.role==='dog'){
   const step=pose==='walk'?dir*130*(1-smooth(0,.7,U)):0;
   const lift=pose==='jump'?Math.abs(sin(T*5))*45:0;
   return a.role==='cat'?catDetail(a,x-step,ground-lift,scale*1.2,dir,pose,mood):dogDetail(a,x-step,ground-lift,scale*1.2,dir,pose,mood);
  }
  const moving=pose==='walk',lying=pose==='lie',cycle=sin(T*7),bounce=pose==='wave'||pose==='jump'?Math.abs(sin(T*5))*24:0;
  x-=moving?dir*140*(1-smooth(0,.7,U)):0;
  push(x,ground,scale);c.scale(dir,1);
  oval(0,0,105,13,'#1D254935');
  push(0,-bounce-(moving?Math.abs(cycle)*5:sin(T*2)*2));
  const type=a.role,fur=a.color,mark=a.shadow,nose=a.hair;
  const paw=(xx,yy)=>{push(xx,yy,1,moving?sin(T*7+xx)*.22:0);oval(0,-25,17,40,mark,pen,3);oval(5,5,24,12,fur,pen,3);pop()};
  if(type==='fish'){
   path('M-150-225Q-198-79-103-20Q0 15 103-20Q198-79 150-225Z','#96DBF3A8',pen,4);
   oval(0,-225,150,29,'#C3F1FFB0',pen,3);
   push(sin(T*2)*17,-122,1,sin(T*3)*.05);
   const fan=sin(T*7)*9;
   path(`M-53-3Q-112-108 ${-137-fan}-61L-124-31L-143-6L-126 19L-141 51Q-100 90-52 10Z`,vert(-85,78,mark,fur,mark),pen,3);
   for(let i=-2;i<=2;i++)path(`M-61 0Q-95 ${i*19} ${-126-fan} ${i*25}`,null,'#FFFFFF44',2);
   oval(0,0,85,45,vert(-45,43,mix(fur,.38),fur,mark),pen,3);path('M-9 7Q-44 55-52 10',mark,pen,2);
   for(let xx=-48;xx<40;xx+=16)for(let yy=-15;yy<22;yy+=14)path(`M${xx} ${yy}q7 9 13 0`,null,'#FFFFFF33',1.5);
   oval(41,-12,17,19,white,pen,2);oval(47,-10,7,9,pen);oval(49,-14,2,3,white);
   path('M74 12q12 9 0 16',null,pen,3);pop();
   for(let i=0;i<3;i++)oval(96+i*13,-50-((T*35+i*53)%155),5,5,'#FFFFFF99',null,0);
   pop();pop();return [];
  }
  if(type==='bird'){
   line(-10,-66,-24,-7,pen,4);line(35,-66,46,-7,pen,4);
   line(-35,-5,-11,-5,pen,4);line(34,-5,60,-5,pen,4);
   path('M-40-91L-92-18L-11-67Z',mark,pen,3);
   oval(0,-133,72,89,vert(-216,-44,mix(fur,.45),fur,mark),pen,3);
   push(-32,-148,1,(pose==='wave'?sin(T*12)*.65:sin(T*3)*.08));
   oval(0,20,35,58,mark,pen,3);for(let i=0;i<4;i++)path(`M${-20+i*10} -12q-9 43 1 71`,null,'#FFFFFF44',2);pop();
  }else{
   const long=type==='dog'||type==='cat',turtle=type==='turtle';
   if(long){push(-77,lying?-60:-109,1,sin(T*5)*(type==='dog'?.4:.16));
    path('M0 22Q-103-2-70-86Q-44-119-43-71Q-70-12 8-2Z',fur,pen,4);pop();}
   else if(type==='rabbit')oval(-84,-76,25,24,white,pen,3);
   else if(type==='hamster')oval(-79,-54,17,17,fur,pen,3);
   paw(-50,-18);paw(48,-18);
   oval(0,lying?-49:-105,long?105:80,lying?47:turtle?60:long?63:84,vert(-190,-20,mix(fur,.4),fur,mark),pen,3);
   if(turtle){oval(0,-110,95,67,mark,pen,4);
    path('M-38-156L14-174L57-137L43-91L-15-73L-60-110Z',null,pen,3);}
   else oval(14,lying?-49:-105,49,lying?30:long?39:58,mark);
   if(pose==='give'||pose==='hold'||pose==='point'||pose==='scratch'){
    push(60,-142,1,-.7+sin(T*(pose==='scratch'?12:3))*(pose==='scratch'?.4:.04));oval(15,0,45,17,fur,pen,3);pop();}
  }
  const hx=type==='bird'?32:type==='turtle'?75:lying?99:type==='cat'||type==='dog'?62:27;
  const hy=type==='bird'?-226:type==='turtle'?-139:lying?-98:type==='cat'||type==='dog'?-201:-234;
  const tilt=pose==='think'||pose==='sniff'?-.19+sin(T*2)*.035:mood==='shock'?.08:sin(T*2)*.018;
  push(hx,hy,1,tilt);
  if(type==='cat'){
   path('M-69-31L-77-113L-19-73L34-77L84-112L78-23Z',fur,pen,4);
   path('M-57-51L-62-89L-32-67M47-66L70-88L67-48',null,'#E4929C',10);
  }else if(type==='rabbit'){
   for(const side of [-1,1]){push(side*39,-60,1,side*.13+sin(T*3+side)*.025);
    oval(0,-58,23,81,fur,pen,3);oval(0,-59,11,58,'#EDADB0');pop();}
  }else if(type==='dog'){
   for(const side of [-1,1]){push(side*70,-34,1,side*.3+sin(T*4+side)*.06);oval(0,10,30,65,mark,pen,3);pop();}
  }else if(type==='hamster'){
   for(const side of [-1,1]){oval(side*60,-68,29,31,fur,pen,3);oval(side*60,-68,16,18,'#E9ACAE');}
  }
  oval(0,0,type==='turtle'?45:78,type==='turtle'?44:72,vert(-70,70,mix(fur,.45),fur,mark),pen,4);
  if(type==='rabbit'||type==='hamster')for(let side of [-1,1])for(let i=0;i<4;i++)path(`M${side*(61-i*3)} ${21+i*9}l${side*12} -1l${side*-6} 8`,null,mix(fur,.5),2);
  if(type==='bird'){path('M50 12L101 25L48 37Z','#EAAA32',pen,3);}
  else if(type!=='turtle')oval(9,34,42,26,type==='cat'?mark:'#FFF1D5');
  const blink=lying||(T+Math.abs(x)*.003)%4.1<.13;
  const exs=type==='bird'?[24]:type==='turtle'?[-11,18]:[-28,32];
  for(const ex of exs){
   if(blink)path(`M${ex-10} -6q10 6 20 0`,null,pen,4);
   else {oval(ex,-7,mood==='shock'?16:13,mood==='sad'?15:19,white,pen,2);
    oval(ex+2,-5,9,13,'#996535',pen,1);oval(ex+3,-5,6,10,pen);oval(ex+5,-10,3,4,white);}
   if(mood==='sad')line(ex-10,-32,ex+10,-38,pen,3);
  }
  if(type!=='bird'&&type!=='turtle'){
   oval(9,25,9,6,nose);path('M9 31v10m0 0q-9 10-18 0m18 0q9 10 18 0',null,pen,2);
   if(type==='cat'||type==='rabbit'||type==='hamster')for(const side of [-1,1])for(const yy of [20,34])line(side*43,yy,side*88,yy-7,pen,2);
  }
  if(mood==='shock')oval(type==='bird'?39:9,49,8,10,'#6D353C');
  pop();pop();pop();return [];
 }

 function character(id,x,ground,scale,dir,pose,mood,speaker){
  const a=film.cast[id];if(!a)return;
  if(['cat','dog','rabbit','bird','fish','hamster','turtle'].includes(a.role))return animal(a,x,ground,scale,dir,pose,mood);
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
  if(false){
   path('M-42-111H42L49-65H-49Z',a.shadow,pen,3);
   for(const y of [-102,-90,-77])line(-44,y,45,y,'#D9B45E',3);
   path('M-32-200L42-135L33-119L-43-183Z','#AB494A',pen,2);
   oval(-16,-174,3,3,'#EDD69B');
  }else{
   rect(-42,-96,84,24,a.shadow,pen,2,4);rect(-9,-190,18,91,'#FFF9EC',pen,1,3);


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
  oval(0,0,81,79,vert(-70,79,'#FFFEF9','#FFFEF5','#C6C4DD'),pen,4);
  const female=a.role==='w';
  if(female){
   path('M-78 3Q-91-54-52-72Q-7-99 50-69L75-31L43-48L7-55L-21-37L-55-48L-72 7Z',a.hair,pen,3);
   oval(-59,-69,25,22,a.hair,pen,3);oval(-55,-73,10,9,'#B45166');oval(-46,-65,8,8,'#D7B366');
  }else{
   path('M-77-2Q-85-54-41-75Q6-94 51-65L75-29L40-43L12-55L-15-43L-48-47L-68 1Z',a.hair,pen,3);
   if(a.hat==='cap'){
    path('M-75-44Q-72-101-13-104Q48-102 65-49Z','#AD3C35',pen,3);
    path('M-71-49L90-43L90-31L-75-34Z','#CC5845',pen,3);
   }else if(a.hat==='turban'){
    path('M-71-57Q0-83 68-49L65-35Q-4-56-74-41Z','#5D8C6B',pen,2);
    for(let xx=-60;xx<65;xx+=14)line(xx,-62+xx*.12,xx,-43+xx*.12,'#D3D3A5',2);
   }
  }
  const blink=(T+Math.abs(x)*.003)%4.4<.13;
  for(const d of [-1,1]){
   const ex=d*30;
   line(ex-11,-13+(mood==='sad'?d*10:mood==='shock'?-12:0),ex+10,-14,pen,4);
   if(mood==='shock'&&!blink){oval(ex,10,16,19,white,pen,3);oval(ex,11,5,8,pen)}
   else if(blink)line(ex-8,10,ex+8,10,pen,3);else oval(ex,10,7,11,pen);
  }
  if(mood!=='shock'){oval(-49,29,13,5,'#D9858755');oval(49,29,13,5,'#D9858755')}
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
  const floorProp=Boolean(s.prop&&['action','clue'].includes(s.focus)&&!propOnly);
  const lx=floorProp?180:226,rx=floorProp?540:505;
  const close=Boolean((s.close||s.view==='close')&&!propOnly);
  const petSubject=[s.left,s.right].find(id=>film.cast[id]&&['cat','dog','rabbit','bird','fish','hamster','turtle'].includes(film.cast[id].role));
  const subject=(s.focus==='pet'&&petSubject)||s.speaker||(s.otherFace==='shock'?s.right:s.left)||s.right;
  const petClose=close&&petSubject===subject;
  const cx=close?((both?(subject===s.right?rx:lx):357)+(petClose?(subject===s.right?-55:55):0)):357;
  const zoom=(close?(petClose?1.5:1.72):1)+.018*smooth(0,2,U);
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
    const width=propOnly?610:285,base=propOnly?1050:1100;
    c.save();c.translate(360+sin(T*1.7)*1.5,base);c.rotate(.015*sin(T*2));
    c.drawImage(image,-width/2,-width,width,width);c.restore();
    if(floorProp)for(const hand of contacts){
     c.save();const m=hand.matrix;c.setTransform(m.a,m.b,m.c,m.d,m.e,m.f);
     oval(hand.x,hand.y,5,5,white,pen,2);c.restore();
    }
   }else if(!close)thought(s.prop);
  }
  pop();
  if(s.headline){rect(125,91,470,53,'#F04432',null,0,8);txt(s.headline,360,119,27,451,'#FFFEF5')}
  const sub=s.sub||s.say;const size=sub.length>28?36:40;
  c.font='bold '+size+'px K';const w=Math.min(642,c.measureText(sub).width+36);
  c.save();c.font=size+'px K';c.textAlign='center';c.textBaseline='middle';c.lineWidth=7;c.strokeStyle='#202139';c.strokeText(sub,360,1165,w-24);c.fillStyle='#FFFEF5';c.fillText(sub,360,1165,w-24);c.restore();
  return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
 };
})();
