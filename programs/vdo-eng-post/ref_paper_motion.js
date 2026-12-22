// Reference animation with separate scene planes and articulated characters.
const motionBaseRender=window.renderShot;
const motionClamp=x=>Math.max(0,Math.min(1,x));
const motionEase=x=>{x=motionClamp(x);return x*x*(3-2*x)};
const motionMix=(a,b,k)=>a+(b-a)*k;
function motionStep(phase,stride=16,lift=11){
 const p=((phase%1)+1)%1;
 if(p<.62)return {x:motionMix(stride,-stride,p/.62),y:0,stance:true};
 const u=(p-.62)/.38;
 return {x:motionMix(-stride,stride,motionEase(u)),y:-lift*Math.sin(PI*u),stance:false};
}
function motionJoint(a,b,l1,l2,bend){
 const dx=b[0]-a[0],dy=b[1]-a[1],d=Math.min(l1+l2-.01,Math.max(.01,Math.hypot(dx,dy)));
 const q=(l1*l1-l2*l2+d*d)/(2*d),h=Math.sqrt(Math.max(0,l1*l1-q*q));
 const nx=dx/Math.max(.01,Math.hypot(dx,dy)),ny=dy/Math.max(.01,Math.hypot(dx,dy));
 return [a[0]+nx*q-ny*h*bend,a[1]+ny*q+nx*h*bend];
}
function motionBone(a,b,width,light,dark){limb(a[0],a[1],b[0],b[1],width,light,dark)}
function motionPerson(id,x,ground,scale,dir,action,attention,local){
 const a=film.cast[id];if(!a)return;
 let nearHand=null;
 const walk=action==='walk'||action==='guide',phase=T*.95+(id==='helper'?.5:0);
 const skin='#B58A55',light='#D4AE74',shadow='#91613D',female=a.role==='w';
 const event=motionEase(local/.35),react=(motionEase((local-.12)/.22)-motionEase((local-1.05)/.35))*(action==='ceremony'?0:1);
 const l=motionStep(phase,9,8),r=motionStep(phase+.5,9,8);
 const bob=walk?2.1*Math.cos(phase*4*PI):Math.sin(T*1.4+x)*.7;
 const hipY=(walk?-52:action==='pull'?-51:-54)+bob;
 const torsoTilt=action==='pull'?-.20-.04*Math.sin(T*3):action==='ceremony'?.055*event:
  walk?.035*Math.sin(phase*2*PI):action==='point'?.08*event:action==='shock'?-.08*react:.015*Math.sin(T*1.1);
 push(x,ground,scale);c.scale(dir,1);
 oval(0,5,45,7,'#263F302B');
 function leg(base,step,far){
  const foot=[base+(walk?step.x:0)+(action==='pull'?(base<0?-4:4):0),walk?step.y:0],hip=[base*.55,hipY];
  const knee=motionJoint(hip,foot,27,28,1);
  motionBone(hip,knee,15,far?'#665943':'#817054','#514936');
  motionBone(knee,foot,13,far?'#665943':'#817054','#514936');
  oval(foot[0]+3,foot[1],12,4.8,shadow);line(foot[0]-6,foot[1]-2,foot[0]+10,foot[1]-2,'#BA9A65',2);
 }
 leg(-13,r,true);leg(13,l,false);
 push(0,hipY,1,torsoTilt);
 const armSwing=walk?Math.sin(phase*2*PI)*14:0;
 function arm(far){
  const shoulder=[far?-20:20,-61],rest=[far?-32:33,-7];
  let hand=rest;
  if(walk)hand=[(far?-33:33)+(far?-1:1)*armSwing,-8-Math.abs(armSwing)*.18];
  if(action==='guide'&&!far)hand=[48,-40+Math.sin(T*3)*3];
  if(action==='point'&&!far)hand=[motionMix(33,78,event),motionMix(-7,-72,event)];
  if(action==='shock')hand=[far?-53:61,motionMix(-8,far?-73:-90,react)];
  if(action==='shrug')hand=[far?-60:64,motionMix(-8,-43,event)+Math.sin(T*2.2)*2];
  if(action==='pull')hand=[(far?55:73)-Math.sin(T*3)*4,far?-52:-48];
  if(action==='ceremony')hand=[far?2:-2,motionMix(-8,-64,event)];
  const elbow=motionJoint(shoulder,hand,39,40,far?-1:1);
  motionBone(shoulder,elbow,12,far?a.shadow:a.color,a.shadow);
  motionBone(elbow,hand,9,light,skin);
  oval(hand[0],hand[1],6,7,light);
  if(action==='point'&&!far)line(hand[0]+2,hand[1]-2,hand[0]+12,hand[1]-6,light,3);
  if(!far)nearHand=hand;
 }
 arm(true);
 path('M-21 -69Q-4 -78 19 -69L29 -4Q0 6 -28 -4Z',hori(-30,30,a.shadow,a.color,a.color,a.shadow));
 path('M-11 -66L-2 -57L9 -68',null,'#E7D2A5',1.4);
 path('M-15 -50L-11 -16',null,'#F1D2A22D',4);
 line(-26,-5,28,-5,'#776044',3);
 if(female)path('M-27 -1L-36 37Q0 45 36 37L28 -1Z',hori(-36,36,a.shadow,a.color,a.shadow));
 arm(false);
 rect(-8,-88,17,21,skin);
 const look=Math.tanh((attention-x)/85)*dir;
 push(0,-127,1,(action==='shock'?-.10*react:action==='shrug'?.07*event:.025*Math.sin(T*1.1)));
 path('M-50 -11Q-52 -51 -14 -56Q24 -65 47 -31Q62 -11 50 17Q42 42 14 47Q-10 48-31 28Q-50 12-50-11Z',grad(-54,-18,55,15,'#94623D','#B88A53','#D2AB73','#A87746'));
 const earX=-look*30;
 oval(earX,8,9,12,'#B88753');path(`M${earX-3} 2q11-2 6 10`,null,'#90623D',1.5);
 path('M-50 -17Q-56 -53 -19 -60Q17 -67 43 -41L43 -29Q20 -48 -9 -39L-39 -15Z',a.hair);
 path('M-34 -46Q-12 -58 17 -46',null,'#BAA78033',3);
 if(female)oval(-38,-49,16,16,a.hair);
 const eyeX=look*25,eyeY=1;
 const blinkPhase=((T*1.03+x*.017)%3.7+3.7)%3.7,blink=blinkPhase<.11;
 if(blink)line(eyeX-10,eyeY+2,eyeX+10,eyeY+2,'#645032',2);
 else{
  oval(eyeX,eyeY,12+react*1.8,12+react*2.5,'#F1EDD9');
  oval(eyeX+look*3.5,eyeY+1,3.2,4.4,'#3D3829');
  if(react<.4)path(`M${eyeX-14} -9Q${eyeX} -18 ${eyeX+14} -9V-5H${eyeX-14}Z`,'#B78A53');
 }
 path(`M${eyeX-10} ${-17-react*7}Q${eyeX} ${-22-react*10} ${eyeX+10} ${-18-react*5}`,null,'#624B32',2);
 const mouth=look*27;
 if(react>.25)oval(mouth,29,4.5,6.5,'#725134');
 else if(action==='shrug')path(`M${mouth-8} 31q8-5 16 0`,null,'#755232',1.8);
 else path(`M${mouth-8} 28q8 5 16-1`,null,'#755232',1.8);
 path(`M${look*45} 9l${look*7} 7l${-look*7} 2`,null,'#A37445',1.3);
 pop();pop();pop();
 if(nearHand)return {x:x+dir*scale*(Math.cos(torsoTilt)*nearHand[0]-Math.sin(torsoTilt)*nearHand[1]),
  y:ground+scale*(hipY+Math.sin(torsoTilt)*nearHand[0]+Math.cos(torsoTilt)*nearHand[1]),scale};
}

function motionElephant(yaw,second,walking,local,cargo=true){
 const co=Math.cos(yaw),si=Math.sin(yaw),phase=T*.63;
 const dark=second?'#586963':'#63766E',mid=second?'#87958A':'#96A69A',light=second?'#ABB4A2':'#BCC7B1';
 const project=(x,z)=>[200+x*co+z*si,.18*(z*co+x*si)];
 const bob=walking?1.8*Math.sin(phase*4*PI):.5*Math.sin(T*1.3);
 const legs=[[-79,-35,.00], [79,-35,.25], [-79,35,.50], [79,35,.75]].map(([x,z,p])=>({x,z,p,depth:z*co+x*si})).sort((a,b)=>a.depth-b.depth);
 oval(200,390,145*Math.abs(co)+72*Math.abs(si),12,'#29412D24');
 function leg(item){
  const step=motionStep(phase+item.p,18,14),base=project(item.x,item.z);
  const hip=[base[0],279+base[1]+bob];
  const shift=walking?step.x:0,footPos=project(item.x+shift,item.z);
  const foot=[footPos[0],385+base[1]+(walking?step.y:0)];
  const joint=motionJoint(hip,foot,58,61,item.x<0?-1:1);
  const far=item.depth<0;
  motionBone(hip,joint,far?30:34,far?dark:mid,dark);
  motionBone(joint,foot,far?28:33,far?dark:mid,dark);
  oval(foot[0]+3*co,foot[1],21+3*Math.abs(co),10,far?dark:mid);
  if(!far)for(let j=0;j<3;j++)oval(foot[0]-9+j*9,foot[1]+5,3,4,'#D2D5BB');
 }
 legs.slice(0,2).forEach(leg);
 const tail=project(-118,0);
 path(`M${tail[0]} ${249+tail[1]}q${-30*co} ${24+Math.sin(T*2)*6} ${-34*co} 59`,null,dark,6);
 oval(tail[0]-34*co,308+tail[1],4,12,'#455A48');
 const bodyWidth=Math.sqrt(117*117*co*co+64*64*si*si);
 oval(200,244+bob,bodyWidth,75,hori(200-bodyWidth,200+bodyWidth,dark,mid,light,mid));
 path(`M${200-bodyWidth*.77} ${214+bob}Q200 ${179+bob} ${200+bodyWidth*.69} ${212+bob}`,null,'#D8DFBF44',5);
 function drawHead(){
 const head=project(111,0),hx=head[0],hy=211+head[1]+bob;
 const headWidth=51+12*Math.abs(co);
 oval(hx,hy,headWidth,63,hori(hx-headWidth,hx+headWidth,mid,light,mid));
 const front=Math.max(0,1-Math.abs(co)*2),nose=hx+co*39;
 const sway=Math.sin(T*1.8)*4,tipx=nose+co*18+sway;
 path(`M${nose-12} ${hy+15}Q${nose+co*28} ${hy+27} ${nose+co*18} ${hy+62}L${tipx} ${hy+102}Q${tipx+co*13} ${hy+119} ${tipx+co*34} ${hy+95}L${tipx+co*44} ${hy+106}Q${tipx+co*10} ${hy+140} ${tipx-co*16} ${hy+112}L${nose-co*5} ${hy+68}L${nose-co*24} ${hy+39}Z`,hori(nose-25,nose+45,dark,mid,light));
 const ears=[-1,1].sort((a,b)=>a*co-b*co);
 ears.forEach(side=>{
  const e=project(85,side*43),visible=side*co;
  if(visible<-.45&&Math.abs(co)>.8)return;
  push(e[0],hy+15,1,side*(.045+.055*Math.sin(T*1.7+side)));
  const ew=28+17*Math.abs(co);
  path(`M0-49Q${-ew-13}-42 ${-ew+3} 20Q-17 70 7 58Q${ew*.6} 33 19-10Q20-37 0-49Z`,hori(-ew,20,dark,light,mid));
  path('M0-31Q-27-20-15 26',null,'#DEE1C23B',3);pop();
 });
 const eyes=front>.4?[-1,1]:[co>0?1:-1];
 eyes.forEach(side=>{
  const ex=hx+(front>.4?side*22:co*25),ey=hy-2;
  const blinking=((T+.2)%4.1)<.13;
  if(blinking)line(ex-6,ey,ex+6,ey,'#50664F',1.5);
  else{oval(ex,ey,6.5,7.5,'#EDF0D9');oval(ex+co*1.9,ey+1,2.5,3.9,'#2F4633')}
  path(`M${ex-8} ${ey-13}q8-5 16 0`,null,dark,1.5);
 });
 }
 legs.slice(2).forEach(leg);
 const blanketWidth=49+10*Math.abs(co);
 path(`M${200-blanketWidth} ${176+bob}H${200+blanketWidth}V${256+bob}Q200 ${277+bob} ${200-blanketWidth} ${256+bob}Z`,hori(200-blanketWidth,200+blanketWidth,'#8C4431','#C07A46','#9D4A35'));
 path(`M${200-blanketWidth} ${180+bob}H${200+blanketWidth}M${201-blanketWidth} ${254+bob}Q200 ${272+bob} ${199+blanketWidth} ${254+bob}`,null,'#E0BE6A',3.5);
 for(let j=-2;j<=2;j++){let x=200+j*19;path(`M${x} ${207+bob}l5 8l-5 8l-5-8Z`,'#DBB35E')}
 rect(143,160+bob,114,17,metal(143,114),null,0,4);
 if(cargo&&pictures.has('jadebuddha'))c.drawImage(pictures.get('jadebuddha'),140,49+bob,120,120);
 drawHead();
}

function motionPlane(name,dx=0,dy=0){
 const im=pictures.get(name);if(im)c.drawImage(im,-72+dx,-74+dy,864,1536);
}
function motionLandscape(shot,distance,previous,local){
 const temple=shot.place==='lanna_temple';
 if(temple&&pictures.has(shot.place))c.drawImage(pictures.get(shot.place),0,0,720,1280);
 else if(previous?.place==='forest_road'&&shot.place==='fork_road'&&local<.6){
  motionPlane('forest_road',-distance*.09,0);
  c.save();c.globalAlpha=motionEase(local/.6);motionPlane(shot.place,-distance*.09,0);c.restore();
 }else motionPlane(shot.place,-distance*.09,0);
 motionPlane(temple?'temple_mid':'forest_mid',-distance*.29,Math.sin(T*.7)*.9);
 if(!temple){
  // Shallow water along the path reflects the vegetation above its bank.
  for(const [x,y,rx] of [[18,1189,130],[706,1226,148]]){
   c.save();c.beginPath();c.ellipse(x,y,rx,25,0,0,2*PI);c.clip();
   rect(x-rx,y-26,rx*2,52,'#93A99B');
   c.translate(0,2240);c.scale(1,-1);c.globalAlpha=.21;
   motionPlane('forest_mid',-distance*.29,0);c.restore();
   line(x-rx*.65,y+Math.sin(T*1.3+x)*2,x+rx*.6,y+Math.sin(T*1.3+x)*2,'#CDD3B34D',1);
  }
 }
 // Air and leaves move independently of the camera and the story's actors.
 for(let j=0;j<7;j++){
  const x=(j*139+T*(9+j%3))%800-40,y=315+j*103+Math.sin(T*.7+j)*14;
  if(j%2===0){push(x,y,1,Math.sin(T+j)*.5);oval(0,0,2.4,5,'#819A5B66');pop()}
 }
}
function motionForeground(distance){
 push(360,1080,1,Math.sin(T*.75)*.0025);c.translate(-360,-1080);
 motionPlane('forest_front',-distance*.5,0);pop();
 for(const x of [25,48,674,697]){
  const sway=Math.sin(T*1.4+x)*6;
  path(`M${x} 1268Q${x+sway} 1222 ${x+12+sway} 1193`,null,'#9CAA6F',2);
 }
}
function motionLabel(text,x,y){
 c.save();c.font='25px K';c.textAlign='center';c.textBaseline='middle';c.lineWidth=4;c.strokeStyle='#414A3ED0';c.strokeText(text,x,y);c.fillStyle='#F5EBD0';c.fillText(text,x,y);c.restore();
}
function motionPaint(frame,index,caption=true){
 const shot=film.shots[index];T=frame/30;U=Math.max(0,T-shot.start);
 const start=film.shots[1]?.start||0,forestTime=Math.max(0,T-start);
 const duration=Math.max(.3,(film.shots[index+1]?.start??shot.start+2.4)-shot.start),p=motionEase(U/duration);
 const temple=shot.place==='lanna_temple',turn=shot.focus==='to_lampang',replacement=shot.focus==='same_way';
 const travel=temple?0:Math.min(115,forestTime*18);
 let zoom=temple?1.13+.35*p:1.07+.045*Math.sin(Math.min(2,forestTime)*.6),cx=360,cy=680;
 if(turn){zoom=1.11+.10*motionEase(U/.9);cx=360-23*motionEase(U/1.6);cy=680+25*motionEase(U/.6)}
 if(replacement){zoom=1.16-.09*p;cy=704}
 if(shot.focus==='end'){zoom=1.45-.28*p;cy=683}
 c.fillStyle='#B3B89B';c.fillRect(0,0,720,1280);
 c.lineCap=c.lineJoin='round';push(360,640,zoom);c.translate(-cx,-cy);
 motionLandscape(shot,travel,film.shots[index-1],U);
 if(temple){
  if(pictures.has('jadebuddha')){
   oval(360,982,176,16,'#36473322');
   c.drawImage(pictures.get('jadebuddha'),110,510,500,500);
   const sheen=.04+.035*Math.sin(T*1.1);
   c.save();c.globalAlpha=sheen;path('M313 601L337 602L401 908L372 912Z','#ECF7CD');c.restore();
  }
  motionPerson(shot.left||'elder',127,1113,1.22,1,'point',360,U);
  if(shot.right)motionPerson(shot.right,600,1110,1.19,-1,'look',360,U);
 }else{
  let center=335+Math.min(48,forestTime*10),ground=1033,yaw=.03,walking=true,scale=1.49;
  if(turn){const q=motionEase((U-.20)/1.35);yaw=PI*q;center=383-74*q;ground=1033-18*q;scale=1.49-.035*q;walking=U>.15}
  if(replacement){yaw=PI;center=337+89*(1-motionEase(U/1.15));ground=1021;scale=1.46}
  const drawElephant=(x,g,s,y,second,walk,cargo)=>{push(x-200*s,g-390*s,s);motionElephant(y,second,walk,U,cargo);pop()};
  if(replacement&&U<.8){
   const q=motionEase(U/.8);drawElephant(125-320*q,1010,1.35,PI,false,true,false);
  }
  drawElephant(center,ground,scale,yaw,replacement,walking,true);
  const crew=motionEase((forestTime-.1)/.7),reaction=turn?motionEase((U-.25)/.4):replacement?1:0;
  const leftX=motionMix(-50,147+Math.min(29,forestTime*5),crew)-reaction*16;
  const rightX=motionMix(755,570+Math.min(12,forestTime*2),crew)+reaction*13;
  const leftAction=replacement?'shrug':turn?(U<.55?'guide':U<1.35?'shock':'point'):'guide';
  const rightAction=replacement?'shrug':turn?(U<.7?'walk':'shock'):'walk';
  motionPerson(shot.left||'worker',leftX,1117,1.27,1,leftAction,turn?center+110*Math.cos(yaw):center,U);
  if(shot.right)motionPerson(shot.right,rightX,1114,1.25,-1,rightAction,center,U);
  if(shot.place==='fork_road'){
   motionLabel('ลำปาง',156,817);motionLabel('เชียงใหม่',575,780);
  }
 }
 motionForeground(travel);pop();
 const vignette=c.createRadialGradient(360,650,320,360,650,840);
 vignette.addColorStop(0,'#172A2100');vignette.addColorStop(1,'#172A2139');rect(0,0,720,1280,vignette);
 if(caption){
  const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED');
 }
 push();c.globalAlpha=.038;c.drawImage(texture,0,0);pop();
}
const motionBuffer=document.createElement('canvas');motionBuffer.width=720;motionBuffer.height=1280;
const motionBufferContext=motionBuffer.getContext('2d');
function motionRender(frame,index){
 const shot=film.shots[index],previous=film.shots[index-1],u=Math.max(0,frame/30-shot.start);
 const establishing=previous&&previous.place!==shot.place&&
  (previous.place==='lanna_temple'||shot.place==='lanna_temple')&&u<.50;
 if(establishing){
  motionPaint(frame,index-1,false);motionBufferContext.drawImage(c.canvas,0,0);
  motionPaint(frame,index,false);
  c.save();c.globalAlpha=1-motionEase(u/.5);c.drawImage(motionBuffer,0,0);c.restore();
  const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED');
 }else motionPaint(frame,index);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
}
window.renderShot=(frame,index)=>{
 if(film.referenceStyle==='thai-paper-motion'){
  if((pictures.has('sothonbuddha')&&pictures.has('river_bank'))||
     (pictures.has('sothorn')&&pictures.has('river')))return motionRiverRender(frame,index);
  if(pictures.has('forest_mid')&&pictures.has('jadebuddha'))return motionRender(frame,index);
  return renderPaperShot(frame,index);
 }
 return motionBaseRender(frame,index);
};

function riverWaterMask(){
 c.beginPath();c.moveTo(0,850);c.lineTo(720,850);c.lineTo(720,1280);c.lineTo(411,1280);
 c.lineTo(456,1120);c.quadraticCurveTo(440,1035,329,981);c.quadraticCurveTo(168,920,0,940);c.closePath();
}
function riverMovingWater(){
 c.save();riverWaterMask();c.clip();
 for(let j=0;j<22;j++){
  const x=(j*151+T*(19+j%4*3))%930-180,y=867+j*19+Math.sin(T*.7+j)*1.7;
  path(`M${x} ${y}q36-4 79 0q41 4 79 0`,null,j%3?'#C5D1B23E':'#456F672E',j%3?1:2);
 }
 c.restore();
}
function riverRope(anchor,target,white,tension){
 if(!anchor)return;
 const sag=white?9:13*(1-tension)+3;
 path(`M${anchor.x} ${anchor.y}Q${(anchor.x+target.x)/2} ${(anchor.y+target.y)/2+sag} ${target.x} ${target.y}`,
  null,white?'#F4EED8':'#8D7049',white?2.7:5.5);
 if(!white)path(`M${anchor.x} ${anchor.y-1}Q${(anchor.x+target.x)/2} ${(anchor.y+target.y)/2+sag-1} ${target.x} ${target.y-1}`,
  null,'#C0A36B',1);
 oval(anchor.x,anchor.y,5.5*anchor.scale,6*anchor.scale,'#D4AE74');
}
function riverStatue(x,base,width,reflection,key='sothonbuddha'){
 const image=pictures.get(key);if(!image)return;
 const height=width,top=base-width*.935,left=x-width/2;
 if(reflection>0){
  c.save();riverWaterMask();c.clip();c.translate(0,base*2);c.scale(1,-1);
  c.globalAlpha=.14*reflection;c.filter='blur(2px)';c.drawImage(image,left,top,width,height);c.restore();
 }
 oval(x,base+3,width*.40,9,'#3F635137');
 c.drawImage(image,left,top,width,height);
 if(reflection>0)for(let j=0;j<3;j++){
  const p=((T*.24+j/3)%1),rx=width*(.38+p*.16);
  c.save();c.globalAlpha=(1-p)*.22*reflection;oval(x,base+6+p*12,rx,9+p*7,null,'#E8E0AF',1.5);c.restore();
 }
}
function riverOffering(){
 oval(282,1083,32,7,'#8B783F');path('M250 1074Q282 1090 314 1074L305 1086H259Z','#C6A45C');
 for(let i=-1;i<=1;i++){
  line(282+i*9,1077,282+i*11,1054,'#73844E',2);
  oval(282+i*11,1053,7,10,'#E3C39A');oval(282+i*11,1051,3,6,'#F4E3BF');
 }
}
function riverPaint(frame,index,caption=true){
 const shot=film.shots[index];T=frame/30;U=Math.max(0,T-shot.start);
 const namedAssets=pictures.has('sothorn')&&pictures.has('river');
 const next=film.shots[index+1],duration=Math.max(.4,(next?.start??(namedAssets?shot.start+3:15))-shot.start);
 const p=motionEase(U/duration),temple=shot.place==='sothon_temple'||(namedAssets&&shot.place==='ordinationhall');
 const zoom=temple?(shot.focus==='sothon_end'?1.38-.18*p:1.15+.28*p):1.04+.045*p;
 c.fillStyle='#7B9F92';c.fillRect(0,0,720,1280);c.lineCap=c.lineJoin='round';
 push(360,640,zoom);c.translate(-360,temple?-685:-720);
 if(temple){
  c.drawImage(pictures.get(namedAssets?'ordinationhall':'sothon_temple'),0,0,720,1280);motionPlane('temple_mid',Math.sin(T*.7)*1.5,0);
  riverStatue(360,985,500,0,namedAssets?'sothorn':'sothonbuddha');
  motionPerson(shot.left||'worker',125,1107,1.22,1,'ceremony',360,U);
  if(shot.right)motionPerson(shot.right,599,1107,1.22,-1,'ceremony',360,U);
 }else{
  c.drawImage(pictures.get(namedAssets?shot.place:'river_bank'),0,0,720,1280);
  if(pictures.has('river_mid'))c.drawImage(pictures.get('river_mid'),-9+Math.sin(T*.7)*1.2,0,740,1280);
  riverMovingWater();
  let center=500,base=946+Math.sin(T*1.8)*1.6,size=331,reflect=1;
  const focus=shot.focus;
  if(focus==='sothon_arrival')center=540-40*motionEase(U/1.1);
  if(focus==='sothon_pull')center=500-Math.sin(T*3)*1.7;
  if(focus==='sothon_ashore'){
   const advance=motionEase((U-.18)/1.3);center=500-200*advance;base=946+144*advance;size=331+59*advance;reflect=1-advance;
  }
  if(namedAssets&&['sothon_landed','sothon_plaster'].includes(focus)){center=300;base=1090;size=390;reflect=0}
  const statue=namedAssets?(focus==='sothon_plaster'?'transition':
   ['floating','stillwater','arrival'].includes(shot.prop)?shot.prop:'floating'):'sothonbuddha';
  riverStatue(center,base,size,reflect,statue);
  const pulling=focus==='sothon_pull',ceremony=focus==='sothon_ceremony';
  const action=pulling?'pull':ceremony?'ceremony':focus==='sothon_ashore'?(U<1.2?'shock':'point'):'point';
  const left=motionPerson(shot.left||'worker',65,1120,1.24,1,action,center,U);
  const right=(!namedAssets||shot.right)?motionPerson(shot.right||'helper',180,1122,1.20,1,action,center,U+.1):null;
  if(pulling||ceremony){
   const target={x:center-size*.19,y:base-size*.095};
   const tension=pulling?.5+.5*Math.sin(T*3):.5;
   riverRope(right,target,ceremony,tension);
   if(pulling&&right)riverRope(left,{x:right.x-4,y:right.y+4},false,tension);
  }
  if(ceremony||focus==='sothon_ashore'){push(-27,77);riverOffering();pop()}
  if(pictures.has('river_front'))c.drawImage(pictures.get('river_front'),-7+Math.sin(T*.9)*1.5,0,735,1280);
  for(const x of [19,44,84]){
   const sway=Math.sin(T*1.5+x)*5;
   path(`M${x} 1260Q${x+sway} 1212 ${x+11+sway} 1186`,null,'#A9B87D',1.8);
  }
 }
 pop();
 const shade=c.createRadialGradient(360,650,310,360,650,850);shade.addColorStop(0,'#19322600');shade.addColorStop(1,'#19322632');rect(0,0,720,1280,shade);
 if(caption){const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED')}
 push();c.globalAlpha=.038;c.drawImage(texture,0,0);pop();
}
function motionRiverRender(frame,index){
 const shot=film.shots[index],previous=film.shots[index-1],u=Math.max(0,frame/30-shot.start);
 if(previous&&previous.place!==shot.place&&u<.48){
  riverPaint(frame,index-1,false);motionBufferContext.drawImage(c.canvas,0,0);
  riverPaint(frame,index,false);c.save();c.globalAlpha=1-motionEase(u/.48);c.drawImage(motionBuffer,0,0);c.restore();
  const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED');
 }else riverPaint(frame,index);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
}
