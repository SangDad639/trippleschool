// Opt-in contemporary business reference. Existing reference styles keep their renderer.
const businessPreviousRender=window.renderShot;
const businessClamp=x=>Math.max(0,Math.min(1,x));
const businessEase=x=>{x=businessClamp(x);return x*x*(3-2*x)};
function businessElbow(a,b,bend){
 const dx=b[0]-a[0],dy=b[1]-a[1],distance=Math.max(.01,Math.hypot(dx,dy));
 const d=Math.min(161,distance),along=(78*78-84*84+d*d)/(2*d);
 const height=Math.sqrt(Math.max(0,78*78-along*along)),nx=dx/distance,ny=dy/distance;
 return [a[0]+nx*along-ny*height*bend,a[1]+ny*along+nx*height*bend];
}
function businessArmContour(a,j,b,fill){
 function segment(p,q,w,v){
  const d=Math.max(.01,Math.hypot(q[0]-p[0],q[1]-p[1])),nx=-(q[1]-p[1])/d,ny=(q[0]-p[0])/d;
  path(`M${p[0]+nx*w} ${p[1]+ny*w}L${q[0]+nx*v} ${q[1]+ny*v}Q${q[0]+(q[0]-p[0])*.06} ${q[1]+(q[1]-p[1])*.06} ${q[0]-nx*v} ${q[1]-ny*v}L${p[0]-nx*w} ${p[1]-ny*w}Z`,fill);
 }
 segment(a,j,18,14);oval(j[0],j[1],14,14,fill);segment(j,b,14,8.5);
}
function businessHand(x,y,skin,wave=false){
 push(x,y,1,wave?-.15:.14);
 path('M-7-7Q-11-4-9 4L-4 12Q2 16 8 10L11 1L8-8Z',skin);
 if(wave){
  for(let i=0;i<4;i++)line(-6+i*4,-4,-7+i*4,-17-Math.sin(i)*3,skin,3.4);
  line(-8,3,-15,-5,skin,4);
 }else{
  for(let i=0;i<3;i++)path(`M${-4+i*4} 0q6 2 3 9`,null,'#A76A4C',.9);
  path('M-7 4q-7-3-5-8',null,skin,4);
 }
 pop();
}
function businessPerson(id,x,ground,size,dir,pose,face,phase=0,hands=null){
 const a=film.cast[id];if(!a)return null;
 const referencePortrait=Boolean(film.directionPreset==='business'||film.cast.ek&&film.shots.length>=20);
 const female=a.role==='w',walking=pose==='walk',skin='#D9A077',light='#EDB78A',shadow='#B87D5B';
 const cycle=T*5.4+phase,step=walking?Math.sin(cycle):0;
 const breathing=Math.sin(T*1.6+phase)*.55,react=businessEase(U/.32);
 const enter=walking?62*(1-businessEase(U/.65)):0;
 x-=dir*enter;
 push(x,ground+Math.abs(step)*2,size);c.scale(dir,1);
 oval(0,5,51,8,'#4D61582A');
 function leg(side){
  const stride=step*side*23,knee=stride*.4,ankle=stride;
  path(`M${side*5} -196L${side*51} -196Q${side*54+knee} -130 ${side*43+ankle} -19L${side*12+ankle} -19Q${side*13+knee} -105 ${side*5} -196Z`,side<0?'#344D66':'#405D77');
  path(`M${side*12+ankle} -25H${side*43+ankle}L${side*48+ankle} -10Q${side*48+ankle} -3 ${side*36+ankle} -3H${side*5+ankle}Z`,'#3D4048');
  path(`M${side*11} -182Q${side*11+knee} -98 ${side*12+ankle} -34`,null,'#5B718A',2);
 }
 leg(-1);leg(1);
 const tilt=face==='sad'?-.035:pose==='think'?.025:walking?.018*Math.sin(cycle):0;
 push(0,-193,1,tilt);c.translate(0,193+breathing);
 const event=businessEase(U/.35);
 let near=[45,-190],far=[-43,-186];
 if(walking){near=[44+step*18,-194-Math.abs(step)*3];far=[-42-step*18,-191]}
 if(pose==='point'){near=[108,-286+Math.sin(T*1.8)*2];far=[-43,-186]}
 if(pose==='give'){near=[113+event*20,-218+Math.sin(T*1.9)*1.5];far=[35,-209]}
 if(pose==='hold'){near=[100,-218+Math.sin(T*1.4)*1.2];far=[35,-222]}
 if(pose==='think'){near=[35,-374];far=[-38,-206]}
 if(pose==='wave'){near=[94+Math.sin(T*4)*4,-370];far=[-48,-186]}
 if(pose==='wow'){near=[78,-330-event*18];far=[-62,-321-event*17]}
 if(pose==='shrug'){near=[93,-260];far=[-79,-263]}
 if(pose==='fold'){near=[5,-297];far=[-3,-297]}
 if(pose==='sort'){near=[128,-205+Math.sin(T*2.2)*5];far=[35,-228-Math.sin(T*2.2)*4]}
 if(hands){near=hands.near||near;far=hands.far||far;}
 function arm(farSide){
  const hand=farSide?far:near,shoulder=[farSide?-58:58,-347];
  const raised=['point','wave','wow','shrug'].includes(pose),bend=raised?1:-1;
  const elbow=businessElbow(shoulder,hand,farSide?-bend:bend);
  const shirt=farSide?a.shadow:a.color;
  businessArmContour(shoulder,elbow,hand,skin);
  const cuff=[shoulder[0]+(elbow[0]-shoulder[0])*.65,shoulder[1]+(elbow[1]-shoulder[1])*.65];
  if(referencePortrait){
   const dx=elbow[0]-shoulder[0],dy=elbow[1]-shoulder[1],d=Math.max(1,Math.hypot(dx,dy)),nx=-dy/d,ny=dx/d;
   const sx=shoulder[0]+dx*.52,sy=shoulder[1]+dy*.52;
   path(`M${shoulder[0]+nx*22} ${shoulder[1]+ny*22}L${sx+nx*19} ${sy+ny*19}Q${sx+dx*.08} ${sy+dy*.08} ${sx-nx*19} ${sy-ny*19}L${shoulder[0]-nx*22} ${shoulder[1]-ny*22}Z`,shirt);
  }else businessArmContour(shoulder,cuff,cuff,shirt);
  path(`M${elbow[0]-3} ${elbow[1]-3}q6-3 12 0`,null,'#BB815B',1.1);
  businessHand(hand[0],hand[1],pose==='sort'?'#F2D9B4':light,pose==='wave'&&!farSide);
 }
 rect(-16,-410,32,53,skin,null,0,7);
 path('M-56-365Q-35-383-16-377L0-365L16-377Q42-382 57-363Q66-318 60-257L53-194Q1-179-53-194Q-62-255-63-314Z',hori(-63,63,a.shadow,a.color,a.color));
 path('M-19-376L0-357L19-376',null,'#F8DEC8',4);
 path('M-49-347Q-52-284-41-218',null,'#FFFFFF25',4);
 path('M49-349Q56-280 43-212',null,a.shadow,4);
 for(const yy of [-317,-287,-257])oval(3,yy,1.7,1.7,'#E4D7BB');
 if(id==='shop'){
  path('M-37-349H36L48-196Q0-182-48-196Z','#294F72');
  path('M-36-349L-40-373M35-349L39-372',null,'#294F72',8);
  rect(-25,-277,50,39,'#3E6685',null,0,5);path('M-19-271H19',null,'#537A96',2);
 }
 arm(true);arm(false);
 // The face uses small eyes, a defined nose and fingers rather than doll-like features.
 push(0,-446,1,pose==='think'?.04:Math.sin(T*.9+phase)*.006);
 if(female){
  path('M-31-47Q-83-83-83-31L-76 22Q-105 75-84 111Q-66 130-48 104Q-65 82-49 45L-34-3Z',a.hair);
  path('M-44-28Q-43-65 1-66Q43-67 45-25L37 33L-35 34Z',a.hair);
  oval(-37,-35,17,21,a.hair);
 }
 rect(-41,-10,82,28,skin,null,0,12);
 oval(-37,5,8,13,skin);path('M-40 1q7-6 6 8',null,shadow,1.2);
 path(referencePortrait?'M-39-35Q-29-58 4-55Q39-53 41-23L37 18Q29 44 7 46Q-21 44-35 23Z':'M-36-35Q-26-57 4-54Q34-53 38-24L34 20Q25 43 5 49Q-20 45-32 25Z',grad(-35,-20,34,25,shadow,skin,light));
 path('M-38-24Q-43-56-10-62Q21-68 39-39L37-25Q9-48-9-38Q-24-38-38-24Z',a.hair);
 if(female){
  path('M-36-31Q-25-58 5-57L33-35Q-3-48-15-25Z',a.hair);
  if(a.hat==='none')path('M-37-42Q-2-76 35-39',null,'#C94F42',7);
 }
 else path('M-35-43Q-14-63 18-52L31-38Q1-48-17-33Z',a.hair);
 if(a.hat==='cap'){
  path('M-42-40Q-43-74-3-77Q34-75 39-44L41-34L-42-34Z',a.color);
  path('M-42-39Q-5-44 49-36L64-29Q15-21-45-29Z',a.shadow);
  path('M-29-56Q-11-72 8-69',null,'#FFFFFF28',2);
 }
 const blink=((T+phase*.7)%4.7)<.12;
 const eyeY=face==='shock'?-1:2;
 for(const ex of [-14,18]){
  if(blink)line(ex-4,eyeY,ex+4,eyeY,'#3C3331',1.5);
  else if(referencePortrait){oval(ex,eyeY,3.5,face==='shock'?5.8:4.8,'#3A302E');}
  else{
   path(`M${ex-6} ${eyeY}q6-7 13 0q-6 7-13 0Z`,'#F9EDDB');
   path(`M${ex-6} ${eyeY}q6-6 13 0`,null,'#704C3B',1.2);
   oval(ex+1,eyeY,2.4,face==='shock'?3.5:2.8,'#353335');
  }
  const brow=face==='shock'?-15:face==='sad'?-5:-10;
  path(`M${ex-6} ${brow+2}q6-5 12 0`,null,a.hair,2.2);
 }
 path('M4 1l-3 12 7 2',null,'#AC7051',1.6);
 if(face==='shock')oval(8,29,4,6,'#754E43');
 else if(face==='sad')path('M-3 32q9-7 18 0',null,'#855046',2);
 else if(referencePortrait){path('M-6 26q15 12 30-1',null,'#875345',2.5);}
 else{
  path('M-6 25Q9 35 24 23Q18 42 6 37Z','#945848');
  path('M-3 27Q9 32 21 26L18 31Q8 36 0 31Z','#FFF4DE');
 }
 pop();pop();pop();
 return {x:x+dir*near[0]*size,y:ground+near[1]*size};
}
function businessText(text,x,y,size=36,color='#FFFDF4',width=640){
 if(!text)return;
 c.save();c.font=size+'px K';c.textAlign='center';c.textBaseline='middle';
 const measured=c.measureText(text).width;c.translate(x,y);c.scale(Math.min(1,width/Math.max(1,measured)),1);
 c.lineJoin='round';c.lineWidth=3;c.strokeStyle='#20303F';c.strokeText(text,0,0);c.fillStyle=color;c.fillText(text,0,0);c.restore();
}
function businessCaption(text){
 c.save();c.font='43px K';const w=Math.min(650,c.measureText(text).width+38);
 rect(360-w/2,258,w,68,'#101B2BF2',null,0,10);c.restore();
 businessText(text,360,292,43,'#FFFDF5',612);
}
function businessObject(id,x,base,width){
 const im=pictures.get(id);if(!im)return;
 c.drawImage(im,x-width/2,base-width,width,width);
}
function businessBackdrop(shot,index){
 const backdrop=pictures.get(shot.place);
 if(backdrop){
  push(360,680,1.08);c.translate(-360,-680);c.drawImage(backdrop,0,0,720,1280);pop();
 }
 if(shot.place==='store'){
  const dusk=index===0||index===film.shots.length-1;
  rect(65,370,590,600,dusk?grad(80,400,580,950,'#3F4B9D','#28336E','#1B2957'):grad(70,400,620,950,'#78D2F0','#41A4D2','#2471AC'));
  for(let y=391;y<963;y+=25)line(65,y,655,y,dusk?'#5862AB':'#2275AC',2.4);
  path('M64 370H230L470 970H300Z',dusk?'#8991DD20':'#FFFFFF25');
  path('M653 370H566L657 965Z','#122B5940');
 }
 if(shot.place!=='ledger'){
  path('M0 1120L720 970V1280H0Z','#163C6528');
  path('M0 1280L720 1125V1280Z','#15325424');
 }
}
function businessTable(y=1080){
 path(`M-50 ${y}L600 ${y-40}L780 ${y+87}L-50 ${y+136}Z`,grad(0,y,720,y+150,'#2C8ED0','#1266B2','#0B4387'));
 path(`M-50 ${y+136}L780 ${y+87}V${y+116}L-50 ${y+165}Z`,'#103D79');
 line(0,y+138,720,y+94,'#68B5E5',4);
}
function businessNote(x,y,angle=0){
 push(x,y,1,angle);
 rect(-53,-24,106,48,'#72B994','#2F765C',2,3);
 rect(-43,-16,86,32,null,'#C0D9A5',1.5,2);oval(0,0,13,17,'#AED098');
 path('M-30-8v16M30-8v16',null,'#D2E4BB',3);pop();
}
// A cropped forearm enters from the frame edge and stays attached to its hand.
function businessReach(fromX,fromY,toX,toY,shirt,glove=false,angle=0){
 const dx=toX-fromX,dy=toY-fromY,d=Math.max(1,Math.hypot(dx,dy)),nx=-dy/d,ny=dx/d;
 const cuffX=fromX+dx*.42,cuffY=fromY+dy*.42;
 path(`M${fromX+nx*53} ${fromY+ny*53}L${toX+nx*17} ${toY+ny*17}Q${toX+dx*.05} ${toY+dy*.05} ${toX-nx*17} ${toY-ny*17}L${fromX-nx*53} ${fromY-ny*53}Z`,grad(fromX,fromY,toX,toY,'#BC815B','#E7B78B','#F0C297'));
 path(`M${fromX+nx*54} ${fromY+ny*54}L${cuffX+nx*39} ${cuffY+ny*39}L${cuffX-nx*39} ${cuffY-ny*39}L${fromX-nx*54} ${fromY-ny*54}Z`,shirt);
 line(cuffX+nx*37,cuffY+ny*37,cuffX-nx*37,cuffY-ny*37,'#FFFFFF4A',3);
 push(toX,toY,2.05,Math.atan2(dy,dx)+Math.PI/2+angle);
 businessHand(0,-5,glove?'#F7D9AD':'#ECBB90');
 if(glove)path('M-10 7Q0 12 10 7',null,'#D0A77B',1.3);
 pop();
}
function businessLedger(){
 const step=businessEase(U/.65);
 line(45,1025,675,1025,'#6E225B',4);
 businessObject('receipts',280,1290,650);
 for(let i=0;i<5;i++){
  const x=92+i*28,y=1046-i*6*step;
  rect(x-22,y-7,44,8,'#8696A8');oval(x,y-7,22,7,'#D7E0E6');
 }
 for(let i=0;i<3;i++){
  const x=405+i*30,y=1046-i*15*step;
  rect(x-23,y-8,46,9,'#3A9674');oval(x,y-8,23,8,'#91D49B');
 }
 rect(44,1130,632,64,'#194E99',null,0,7);
 businessText('ส่วนต่าง − ค่าใช้จ่าย',360,1162,34,'#FFF7DE',590);
 businessText('คัดแยก • ค่าแรง • เก็บ • ขนส่ง',285,1085,25,'#FFF4E1',520);
}
window.renderShot=(frame,index)=>{
 if(film.referenceStyle!=='business-vector')return businessPreviousRender(frame,index);
 const shot=film.shots[index];T=frame/30;U=Math.max(0,T-shot.start);
 if(film.cast.ek&&film.shots.length>=20&&pictures.has('fuel'))return businessLongRender(index);
 c.lineCap=c.lineJoin='round';c.fillStyle='#BDE6EE';c.fillRect(0,0,720,1280);
 businessBackdrop(shot,index);
 const id=shot.prop,p=businessEase(U/.75),move=Math.sin(T*2.6);
 if(id==='oldbox'&&index===0){
  businessPerson(shot.left,407,1550,2.1,1,'hold','smile',.4,{near:[105,-217],far:[-12,-241]});
  businessTable(1105);businessObject(id,320,1450,620);
  businessReach(780,1155,592,1045,'#2877B8',false,-.3);
 }else if(id==='oldbox'){
  businessPerson(shot.left,-107,1650,2.3,1,'hold','shock',.4);
  businessTable(1060);businessObject(id,408,1450,740);
  businessReach(-55,1090,255+22*p,1010+20*p,'#EB8155',false,.25);
  businessReach(790,1200,561-30*p,1130-20*p,'#267EBB',false,-.3);
 }else if(id==='scale'){
  businessTable(1040);businessObject(id,365,1420,740);
  const cashX=241+211*p,cashY=765+26*Math.sin(p*Math.PI);
  businessReach(-50,905,cashX-28,cashY+12,'#2677BC',false,-.4);
  businessNote(cashX,cashY,-.08);
  businessReach(785,920,cashX+40,cashY+2,'#E77C4A',false,.15);
  rect(281,902,166,43,'#B7D8BC',null,0,2);
  // A moving indicator conveys weighing without inventing a weight or price.
  rect(299,924,Math.round(37+62*p),5,'#3D7F66',null,0,2);
 }else if(id==='pickup'){
  businessObject(id,419+25*p,1320,690);
  businessPerson(shot.left,147,1232,1.53,1,'walk','smile',.4);
 }else if(id==='sorting'){
  path('M-40 689L582 603L795 1090L103 1243Z','#1178B8');
  path('M103 1243L795 1090V1137L104 1280Z','#124D8D');
  path('M-40 689L582 603L795 1090L103 1243Z',null,'#60B3DF',6);
  push(362,942,1,-.17);
  path('M-198-164L135-164L210 145L-158 169Z','#C39156','#987147',3);
  path('M-198-164L-130-202L208-193L135-164Z','#E9C68D');
  path('M-198-164L-158 169L-204 144L-239-139Z','#AF7A44');
  path('M-19-164L21-164L65 155L24 157Z','#E9B656');
  path('M-146-123L116-123M-112 122L162 102',null,'#A67A49',3);
  for(let j=0;j<5;j++)line(-125+j*12,-190,-129+j*12,-162,'#B58A59',2);
  pop();
  const pickX=430+Math.sin(T*2.1)*20,pickY=826-55*p;
  path(`M${pickX-25} ${pickY+18}q65-80 99-2l-14 30-52-4Z`,'#BDDCE2CC','#7DAAB8',2);
  businessReach(770,1140,pickX+13,pickY+23,'#2B8C83',true,-.3);
  businessReach(-60,1135,244+move*7,1010,'#278779',true,.25);
 }else if(id==='bundle'){
  businessPerson('worker',145,1450,1.86,1,'hold','smile',.4,{near:[126,-204],far:[65,-232]});
  businessPerson('buyer',667,1470,1.65,-1,'give','smile',1.2);
  businessTable(1204);businessObject(id,432,1365,565);
 }else if(id==='paperroll'){
  businessPerson(shot.left,110,1470,1.74,1,'give','smile',.4);
  businessPerson(shot.right,658,1460,1.72,-1,'point','smile',1.2);
  businessObject(id,395,1300,570);
 }else if(id==='receipts'){
  businessPerson(shot.left,626,1470,1.66,-1,'think','shock',.4);
  businessLedger();
 }else if(id==='nextbox'){
  businessPerson(shot.left,380,1530,2.03,1,'hold','smile',.4,{near:[103,-218],far:[-10,-240]});
  businessTable(1104);businessObject(id,332,1470,640);
  businessReach(790,1050,583-22*p,970+12*p,'#2677BC',false,-.2);
 }else{
  if(shot.left)businessPerson(shot.left,205,1400,1.8,1,shot.pose,shot.face,.4);
  if(shot.right)businessPerson(shot.right,585,1400,1.8,-1,shot.otherPose,shot.otherFace,1.2);
 }
 if(shot.headline)businessText(shot.headline,360,174,shot.headline.length>24?30:40,'#FFF9E8',640);
 if(shot.source){
  rect(34,1162,652,91,'#244562EE',null,0,7);
  businessText(shot.fact,360,1189,22,'#FFFCEB',617);
  businessText(shot.source,360,1224,16,'#DCE8EA',600);
 }
 businessCaption(shot.sub||shot.say);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
};

function businessFlatStack(x,y,size=1,layers=8){
 push(x,y,size);
 oval(0,10,145,19,'#16385335');
 for(let i=0;i<layers;i++){
  const yy=-i*13;
  path(`M-140 ${yy-44}L-27 ${yy-84}L146 ${yy-41}L32 ${yy}Z`,i%2?'#DDB57D':'#D2A66C','#A77B4B',2);
 }
 path(`M-78 ${-layers*13-17}l23-8V-4l-23-7Z`,'#47959D');
 path(`M91 ${-layers*13-15}l21 5V-27l-21 8Z`,'#47959D');pop();
}
function businessLongScale(){
 push(360,1200,1.6);c.translate(-200,-340);
 oval(200,341,143,12,'#16385330');
 rect(66,288,257,34,'#2366A1',null,0,7);rect(185,135,17,153,'#9BBCCC');
 rect(128,105,145,60,'#174C7C',null,0,8);rect(140,116,121,36,'#C9DCC3',null,0,3);
 rect(90,273,211,16,'#B7D0D7',null,0,5);businessFlatStack(203,266,.66,7);
 businessText('1,000',200,135,25,'#356E59',109);pop();
 c.save();c.globalAlpha=.55+.25*Math.sin(T*3);oval(466,842,6,6,'#74C888');c.restore();
}
function businessLongPhone(index){
 if(index===7)businessPerson('ek',590,1500,1.8,-1,'think','smile',.4);
 const base=index===7?1310:1290,width=index===7?510:630;
 businessObject('phone',index===7?270:360,base,width);
 const cx=index===7?270:360,top=base-width;
 const lines=index===19?['ร้านปากซอย','ลังพร้อมแล้ว','รับตามนัดเดิม']:['ร้านในซอยเดียวกัน','เก็บลังไว้ให้','นัดรับรอบเดียว'];
 for(let i=0;i<3;i++)if(U>i*.13){
  c.save();c.font=(index===7?25:30)+'px K';c.textAlign='center';c.textBaseline='middle';c.fillStyle='#234E54';
  c.fillText(lines[i],cx,top+width*(.30+i*.17),width*.36);c.restore();
 }
 businessReach(785,1290,cx+width*.21,top+width*.66,'#2465C5',false,.1);
}
function businessLongTruck(index){
 const moving=[2,4,9,21].includes(index),p=businessEase(U/1.2),x=365+(moving?45*(p-.5):0),width=760,base=1340;
 businessObject('truck',x,base,width);
 if(index>=11)businessFlatStack(x-84,base-343,.95,9);
 if(moving){
  c.save();c.beginPath();c.rect(x+69,base-503,140,103);c.clip();
  businessPerson('ek',x+129,base+54,1.17,1,'rest','smile',.4);c.restore();
  for(const wheelX of [x-205,x+181]){
   push(wheelX,base-194,1,T*2.8);for(let j=0;j<3;j++){push(0,0,1,j*Math.PI/3);line(-19,0,19,0,'#CBD9DF',2);pop();}pop();
  }
 }else businessPerson('ek',125,1310,1.65,1,'hold','smile',.4);
 if(index===9){
  for(const [xx,yy] of [[115,575],[350,655],[597,580]]){
   oval(xx,yy,17,17,'#FFE08A');path(`M${xx-8} ${yy}l6 7 12-15`,null,'#417D74',4);
  }
  path('M115 575Q350 820 597 580',null,'#FFE08A',5);
 }
}
function businessLongLedger(index){
 businessTable(995);
 if(index===18){
  businessObject('ledger',330,1300,700);
  businessText('น้ำหนัก',182,788,29,'#315C70',160);businessText('ค่าใช้จ่าย',430,776,29,'#315C70',210);
  const p=businessEase(U/.9);
  businessReach(780,1250,433+45*p,953+34*p,'#2465C5',false,.05);
  line(425+45*p,928+34*p,448+45*p,1000+34*p,'#234F83',8);
 }else{
  businessPerson('ek',566,1460,1.9,-1,'think','shock',.4);
  businessObject('ledger',260,1330,610);
  businessText('รับซื้อ • น้ำมัน • ค่าเที่ยว',260,1020,27,'#284F6E',430);
 }
}
function businessLongFuel(){
 push(360,900,1.5);c.translate(-200,-220);
 rect(10,75,380,270,'#183C67',null,0,32);
 path('M48 290A152 152 0 0 1 352 290',null,'#44759A',35);
 path('M48 290A152 152 0 0 1 119 162',null,'#E17A57',24);
 path('M144 147A152 152 0 0 1 291 162',null,'#DABF68',24);
 const angle=-.35-Math.PI*.67*businessEase(U/1.7);
 line(200,290,200+130*Math.cos(angle),290+130*Math.sin(angle),'#FFF1D1',9);oval(200,290,17,17,'#DBB87F');
 businessText('น้ำมัน',200,320,24,'#DDE5DB',200);pop();
 businessText('วิ่งหลายเที่ยว • ต้นทุนเพิ่ม',360,1120,36,'#FFF2DE',620);
}
function businessLongCosts(index){
 businessText('ยอดขาย 3,500 บาท',360,475,55,'#FFE57E',650);
 const labels=['ค่าซื้อลัง','ค่าแรง','ค่ารถ'];
 line(45,925,675,925,'#6A255A',4);
 for(let i=0;i<3;i++){
  if(U<i*.16)continue;
  const x=130+i*230;
  if(i===0)businessFlatStack(x,820,.43,5);
  else if(i===1){businessReach(x-60,840,x+7,785,'#2465C5',true,.2);}
  else businessObject('truck',x,900,210);
  businessText(labels[i],x,980,34,'#FFF7E8',200);
  if(i>0)businessText('−',x-116,793,55,'#F7CF7D',60);
  for(let j=0;j<3;j++){rect(x-35+j*15,1063-j*7,36,7,'#8998A6');oval(x-17+j*15,1063-j*7,18,6,'#D7DFDF');}
 }
 businessText('ยอดขาย ≠ กำไร',360,1180,45,'#FFF4D7',650);
}
function businessLongFold(){
 businessTable(1075);const p=businessEase(U/1.05);
 c.save();c.globalAlpha=1-p;businessObject('foldbox',370,1420,700);c.restore();
 c.save();c.globalAlpha=p;businessFlatStack(360,1110,1.75,2);c.restore();
 businessReach(-40,1090,230+35*p,945+133*p,'#F28B43',false,.1);
 businessReach(780,1120,510-34*p,1000+92*p,'#2465C5',false,-.3);
}
function businessLongSort(){
 path('M-40 689L582 603L795 1090L103 1243Z','#1178B8');
 path('M103 1243L795 1090V1137L104 1280Z','#124D8D');
 push(356,951,1,-.16);path('M-198-164L135-164L210 145L-158 169Z','#C39156','#987147',3);
 path('M-19-164L21-164L65 155L24 157Z','#E9B656');
 for(let j=0;j<4;j++)line(-150+j*13,-156,-143+j*13,-122,'#A77D4D',2);pop();
 const x=430+Math.sin(T*2.1)*20,y=826-65*businessEase(U/1.3);
 path(`M${x-25} ${y+18}q65-80 99-2l-14 30-52-4Z`,'#BDDCE2CC','#7DAAB8',2);
 businessReach(770,1140,x+13,y+23,'#2465C5',true,-.3);
 businessReach(-60,1135,244+Math.sin(T*2)*7,1010,'#2465C5',true,.25);
}
function businessLongRender(index){
 const shot=film.shots[index],aliases={store:'shop',street:'alley'};
 for(const [key,source] of Object.entries(aliases))if(!pictures.has(key)&&pictures.has(source))pictures.set(key,pictures.get(source));
 c.lineCap=c.lineJoin='round';c.fillStyle='#BDE6EE';c.fillRect(0,0,720,1280);
 const place={shop:'store',desk:'store',alley:'street',costbg:'ledger'}[shot.place]||shot.place;
 if(shot.place==='costbg'){
  const background=pictures.get('costbg');if(background)c.drawImage(background,0,0,720,1280);
 }else businessBackdrop({...shot,place},index);
 if(shot.place==='desk'){
  rect(65,370,590,600,grad(65,400,600,950,'#475298','#303B79','#1B2B59'));
  for(let yy=390;yy<963;yy+=25)line(65,yy,655,yy,'#5760A0',2);
  path('M0 370L280 370L670 1280H340Z','#FFDE8430');
  path('M0 351L159 307L189 352L18 399Z','#293B66');
  path('M20 396L188 351',null,'#F5C575',8);
 }
 switch(shot.prop){
  case 'scale':
   if(index<2)businessPerson('ek',477,1530,2.05,-1,index===0?'hold':'think','smile',.4);
   else if(index===13){businessPerson('ek',110,1450,1.7,1,'give','smile',.4);businessPerson('buyer',656,1450,1.7,-1,'point','smile',1.2);}
   businessLongScale();break;
  case 'truck':businessLongTruck(index);break;
  case 'boxes':
   businessPerson('shopwoman',450,1530,2.03,1,'hold','smile',1.2);
   businessTable(1100);businessObject('boxes',330,1450,620);
   businessReach(-50,1180,190,1080,'#2465C5',false,.1);break;
  case 'ledger':businessLongLedger(index);break;
  case 'fuel':businessLongFuel();break;
  case 'phone':businessLongPhone(index);break;
  case 'foldbox':businessLongFold();break;
  case 'sorting':businessLongSort();break;
  case 'payment':{
   businessTable(1030);businessFlatStack(350,1250,1.25,7);
   const p=businessEase(U/1.1),x=247+200*p,y=799+Math.sin(p*Math.PI)*20;
   businessReach(-60,980,x-35,y+8,'#E6A43C',false,-.3);businessNote(x,y,-.08);
   businessReach(780,1000,x+42,y,'#2465C5',false,.15);break;
  }
  case 'costs':businessLongCosts(index);break;
 }
 if(index===0){
  businessText('ขายลังเก่า',360,123,53,'#FFF5E4',650);
  const value=Math.round(3500*businessEase(U/.85));
  businessText(value.toLocaleString('en-US')+' บาท',360,196,84,'#FFE17B',650);
 }else if(shot.headline)businessText(shot.headline,360,171,shot.headline.length>24?32:43,'#FFE7A0',650);
 businessCaption(shot.sub||shot.say);
 if(index===0||index===14||index===15){
  rect(24,1180,672,82,'#193C65EE',null,0,7);
  businessText(index===0?'ยอดขายตัวอย่าง 1 ตัน • เรื่องจำลอง':'ตัวอย่างเกรด A • ยอดขายก่อนหักต้นทุน',360,1207,25,'#FFF2D4',640);
  businessText('ราคาอ้างอิง วงษ์พาณิชย์ • 21 ธ.ค. 2569',360,1240,20,'#DCE7ED',640);
 }else businessText('เรื่องจำลอง',633,1240,19,'#FFF5DE',145);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
}
