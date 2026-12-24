const c=document.querySelector('#art').getContext('2d'),PI=Math.PI,ink='#291729',gold='#e8bd53',black='#211320',cream='#fcf8ec';
function paint(p,a,b,w=2){if(a){c.fillStyle=a;c.fill(p)}if(b){c.lineWidth=w;c.strokeStyle=b;c.stroke(p)}}
function path(d,a,b,w){paint(new Path2D(d),a,b,w)}
function rect(x,y,w,h,a,b,l=2,r=0){let p=new Path2D();p.roundRect(x,y,w,h,r);paint(p,a,b,l)}
function oval(x,y,w,h,a,b,l=2){let p=new Path2D();p.ellipse(x,y,w,h,0,0,2*PI);paint(p,a,b,l)}
function line(x,y,X,Y,b,w=2){let p=new Path2D();p.moveTo(x,y);p.lineTo(X,Y);paint(p,null,b,w)}
function push(x=0,y=0,s=1,r=0){c.save();c.translate(x,y);c.scale(s,s);c.rotate(r)}
function pop(){c.restore()}
function stops(g,colors){colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));return g}
function grad(x,y,X,Y,...a){return stops(c.createLinearGradient(x,y,X,Y),a)}
const vert=(y,Y,...a)=>grad(0,y,0,Y,...a),hori=(x,X,...a)=>grad(x,0,X,0,...a)
const metal=(x,w)=>hori(x,x+w,'#c49643','#fff2ad','#c68d37')
function blur(x,y,w,h,color){push(x,y);c.scale(w,h);let g=stops(c.createRadialGradient(0,0,0,0,0,1),[color,color.slice(0,7)+'00']);oval(0,0,1,1,g);pop()}
function cloud(x,y,s,a){push(x,y,s);path('M-175 28Q-200 -45 -111 -43 Q-76 -105 -9 -77 Q74 -117 105 -65 Q193 -64 185 -2 Q212 64 131 56 Q54 89 -35 61 Q-86 90 -112 65 Q-175 75 -175 28Z',a);pop()}
const lerp=(a,b,k)=>a+(b-a)*k, sat=x=>Math.min(1,Math.max(0,x))
function smooth(a,b,f){let u=sat((f-a)/(b-a));return u*u*(3-2*u)}
function jewel(x,y,r,fill='#90e4e9'){oval(x,y,r,r,fill,ink,1.7);oval(x-r*.25,y-r*.25,r*.39,r*.39,'#ffffff55')}
function limb(x,y,X,Y,w,a,b){
 let d=Math.hypot(X-x,Y-y)
 push(x,y,1,Math.atan2(Y-y,X-x)-PI/2)
 rect(-w/2,-w/2,w,d+w,hori(-w/2,w/2,a,a,b,b),null,0,w/2)
 pop()
}
function words(text,x,y,size,width,color,headline=false){
 push(x,y)
 c.font=size+'px K';c.textAlign='center';c.textBaseline='middle'
 const m=c.measureText(text),dy=(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2
 c.scale(width/m.width,1)
 c.lineWidth=headline?11:3;c.strokeStyle=headline?'#1c0d2e':'#271a1d'
 c.shadowColor='#180f23a0';c.shadowOffsetY=headline?5:2;c.shadowOffsetX=headline?3:0;c.shadowBlur=headline?0:6
 c.strokeText(text,0,dy);c.shadowColor='transparent'
 c.fillStyle=color;c.fillText(text,0,dy)
 pop()
}
const texture=document.createElement('canvas')
texture.width=720;texture.height=1280
const b=texture.getContext('2d'),pixels=b.createImageData(720,1280)
let seed=54
for(let i=0;i<pixels.data.length;i+=4){
 seed=Math.imul(seed,1664525)+1013904223|0
 pixels.data[i]=pixels.data[i+1]=pixels.data[i+2]=seed>>>24;pixels.data[i+3]=255
}
b.putImageData(pixels,0,0)

const rose='#dd5365',turq='#31999d',navy='#243658',ivory='#fff8de',wine='#a7374d',mint='#77fad0',sun='#ffea40'
let T=0,U=0,E=1,actor={}
function txt(s,x,y,size,max,col=ivory,headline=false){c.font=size+'px K';words(s,x,y,size,Math.min(max,c.measureText(s).width),col,headline)}
function flat(s,x,y,size,max,col){c.textAlign='center';c.textBaseline='middle';c.font=size+'px K';c.fillStyle=col;c.fillText(s,x,y,max)}
const sin=Math.sin,cos=Math.cos
function reveal(t,d=.28){let k=sat(t/d);return smooth(0,.76,k)+sin(PI*k)*.12}
function shout(s,x=360,y=190,sz=66,delay=.1,max=605,r=-.06){
 let t=U-delay;if(t<0)return
 push(x,y+sin(T*3)*3,reveal(t),r+.09*sin(t*15)*Math.exp(-5*t));txt(s,0,0,sz,max,sun,true);pop()
}
function star(x,y,r,s=1){
 push(x,y,r/10,T*.45);path('M0 -15Q1 -1 11 0Q1 1 0 15Q-1 1 -11 0Q-1 -1 0 -15Z',ivory,'#6d4355',1.1);pop()
}
function twinkle(x,y,w,h,n=8){for(let i=0;i<n;i++){let m=.5+.5*sin(i*15+T*6);star(x+w*cos(i*2.42),y+h*sin(i*2.42),1+m*11)}}
function heart(x,y,r){
 push(x,y,r/36);path('M0 33C-71 -16 -24 -50 0 -23C25 -50 71 -16 0 33Z','#f2658c',ink,2.5)
 oval(-19,-16,5,6,'#ffd2de');pop()
}
function box(title,body,src,t=.15){
 let k=smooth(t,t+.27,U)
 push(360,1037+300*(1-k))
 rect(-306,-75,612,162,turq,null,0,24);rect(-297,-75,604,162,'#211b3bf7',null,0,22)
 flat(title,0,-41,27,544,'#ffda78');flat(body,0,4,36,563,'#fffdf2');flat(src,0,50,23,557,'#cac8e4');pop()
}
function arc(x,y,r,a,b,col,width){let p=new Path2D();p.arc(x,y,r,a,b);paint(p,null,col,width)}
function rings(x,y,r){oval(x,y,r,r,metal(x-r,2*r),ink,3);oval(x,y,r-9,r-9,ivory,ink,1.8)}
function sparkleDust(t){for(let i=1;i<=24;i++){let x=(i*353.71+cos(t+i*13)*8)%750,y=(1605+i*155.5-t*(13+i%12))%1350;oval(x,y,1.4+i%3,1.4+i%3,'#fff9dc80')}}

function houses(){
 rect(-200,-50,1200,1100,vert(0,870,'#9bc7dc','#ffe9cc','#e5b88c'))
 for(let x of [56,425,680])cloud(x,272+x%92,.76,'#fff9e996')
 for(let i=-1;i<5;i++){
 let x=i*182,y=465+sin(i*27)*66
 push(x,y)
 rect(0,0,186,485,['#c58c77','#bd705c','#e5ac7a','#d9b598'][Math.abs(i)%4],'#734648',2)
 rect(110,-136,34,102,'#9b5448',ink);rect(106,-149,43,16,'#b97150',ink)
 path('M-10 0L36 -88H140L195 0Z','#515876',ink)
 for(let j=0;j<4;j++)for(let k=0;k<2;k++){
 rect(23+79*k,27+105*j,52,74,'#465676','#ffdda8',6,3)
 line(49+k*79,28+j*105,49+k*79,101+j*105,'#f7ddb8',3)
 line(24+k*79,64+j*105,71+k*79,64+j*105,'#f7ddb8',4)}
 pop()
 }
}
function tiles(col){
 rect(-100,975,920,400,vert(975,1280,...col),ink,2)
 for(let i=-4;i<=4;i++)line(360+i*107,976,360+i*177,1310,'#71493145',2)
 for(let y of [1013,1070,1152,1262])line(-90,y,820,y,'#71493144',2)
}
function drape(x,mirror,col){
 push(x,0);c.scale(mirror,1)
 path('M-90 28H170Q179 271 37 610L118 1107Q13 1145 -87 1113Z',col,ink,2.4)
 for(let i=0;i<4;i++){path('M'+(40*i)+' 57Q'+(40*i+26)+' 294 18 607L'+(i*31)+' 1112',null,'#431c3880',6)}
 rect(-33,595,82,26,metal(-33,82),ink,2,5);line(38,613,74,717,gold,6);oval(75,717,9,17,gold,ink)
 pop()
}
function folkStyle(){return film.referenceStyle==='thai-folk-mystery'}
// Restrained human anatomy for the folk mystery renderer. Living characters
// retain natural eyes; the lighting must not turn them into the story's ghost.
function folkFace(g,doc,mood,talk){
 const contour='#49413b',skin='#B8A08B',shade='#837668',hair=actor.hair
 const afraid=mood==='shock',worried=mood==='sad',closed=mood==='laugh'||mood==='achoo'
 const blink=sin(1.31*T+(g?1.4:0))>.997
 if(g)path('M-44 -58Q-63 -111 -14 -115Q34 -114 48 -73L49 43Q26 63 -29 48Z',hair,contour,1.7)
 for(const side of [-1,1]){
  oval(side*44,5,9,17,shade,contour,1.2)
  path('M'+side*46+' -2q-8 5 -2 14',null,'#655d53',1.2)
 }
 path('M-44 -53Q-45 -101 -3 -105Q41 -105 45 -58L43 23Q36 67 8 79Q-17 76 -36 44Q-47 20 -44 -53Z',
      grad(-40,-35,43,38,skin,'#C1AF9B',shade),contour,1.8)
 path('M-40 -36Q-48 9 -29 46L-14 59Q-32 24 -27 -10Z','#615D5228')
 path('M35 -56Q25 -26 30 17L16 51Q36 42 42 17L43 -39Z','#464E4D30')
 path('M-26 47Q-9 59 12 57',null,'#776C602f',2)
 if(g){
  path('M-45 -43Q-51 -100 -7 -107Q38 -109 46 -66L42 -21Q26 -41 17 -71Q-1 -49 -40 -43Z',hair,contour,1.4)
  path('M-26 -79Q-4 -93 25 -86',null,'#ffffff12',2)
 }else{
  path('M-44 -39Q-53 -93 -12 -109Q29 -114 44 -83L47 -32L36 -51L25 -78Q-5 -65 -34 -66Z',hair,contour,1.4)
  path('M-33 -81Q-12 -97 18 -93',null,'#ffffff12',1.6)
 }
 for(const side of [-1,1]){
  const x=side*21+3,y=3
  push(x,y,1,(worried?-.12:afraid?.05:0)*side)
  // The sockets, lower lids and narrow sclera replace the old dot eyes.
  oval(0,1,17,11,'#4A49432b')
  path('M-15 -15Q-1 '+(worried?-22:-20)+' 13 -15',null,hair,2.6)
  if(blink||closed)path('M-12 1Q0 5 12 0',null,contour,1.6)
  else{
   path('M-14 0Q-2 '+(afraid?-12:-7)+' 13 0Q1 '+(afraid?10:5)+' -14 0Z','#CCC9B7',contour,1.4)
   oval(1,0,afraid?4.1:3.3,afraid?5.4:3.8,'#353B35')
   oval(1,0,1.9,afraid?4:3,'#171D1D')
   oval(2,-2,.8,.8,'#DBDDCF')
   path('M-12 9Q-1 13 10 8',null,'#6B685D80',1.4)
  }
  pop()
 }
 path('M5 4L1 27Q8 32 15 27',null,'#796F617a',1.6)
 path('M-2 29Q1 26 4 29M12 28l4 1',null,'#625B51',1)
 path('M7 35L7 39',null,'#8A7D6B70',1)
 const open=talk?mouth:0
 push(6,46)
 if(open>.18||afraid){
  oval(0,1,afraid?5.5:8,afraid?5+open*4:2+open*5,'#443B37','#857360',1)
  if(open>.45)path('M-5 -1L5 -1',null,'#C8BEA5',1.3)
 }else path('M-9 0Q0 '+(worried?-3:1)+' 9 0',null,'#625346',1.6)
 path('M-5 8Q0 9 5 7',null,'#756D5E65',1.1)
 pop()
 if(doc){
  for(const side of [-1,1])oval(side*21+3,3,18,13,'#B8D2CB0e','#4F5550',1.6)
  line(-.5,1,6,1,'#4F5550',1.6)
 }
}

// Color is graded before captions so that white Thai lettering stays legible.
const folkGrade=document.createElement('canvas')
folkGrade.width=720;folkGrade.height=1280
const folkGradeContext=folkGrade.getContext('2d')
function folkAtmosphere(shot){
 folkGradeContext.drawImage(c.canvas,0,0)
 push();c.filter='saturate(.64) contrast(1.06)'
 c.drawImage(folkGrade,0,0);pop()
 const outside=['yard','porch','stairs'].includes(shot.place)
 const dark=outside?.04:.13
 rect(0,0,720,1280,hori(0,720,'#10282B3b','#163B3B00','#111C242b'))
 push();c.globalAlpha=dark
 rect(0,0,720,1280,hori(0,720,'#08181B','#08181B00','#101D22'))
 pop()
 const edges=c.createRadialGradient(330,640,215,360,630,780)
 edges.addColorStop(0,'#10202900');edges.addColorStop(.62,'#0B1D2214');edges.addColorStop(1,'#08141D99')
 rect(0,0,720,1280,edges)
 // A faint moving cool haze is restricted to the floor and never hides clues.
 blur(250+sin(T*.32)*45,1050,460,120,'#8AA5A90a')
}

function face(g,e,doc,mood,talk){
 if(folkStyle()){folkFace(g,doc,mood,talk);return}
 const wig=e>=2,hair=actor.hair
 let skin=g?['#ffdfbe','#dfac89']:['#ebb385','#b57551']
 if(e===0)skin=g?['#f0b88c','#c8865c']:['#d49769','#9d5839']
 if(folkStyle())skin=['#B8A08B','#837668']
 if(g||doc)oval(-15,-70,52,45,hair,ink)
 oval(0,-17,70,62,hair,ink)
 if(g||doc)for(let i=-1;i<=1;i+=2)for(let j=0;j<3;j++)oval(i*55,-22+21*j,17,22,hair,ink,1.3)
 for(let i of [-1,1]){
 oval(i*55,8,10,14,skin[0])
 path('M'+(i*59)+' 4q-6 3 -1 10',null,'#a05d4b80',2)
 if(g&&!folkStyle()){line(59*i,17,59*i,33,gold,3);jewel(59*i,37,6,wig?ivory:gold)}}
 oval(0,2,59,58,grad(-9,-14,20,56,skin[0],skin[0],skin[1]))
 if(g||doc){
 path('M-61 -4Q-71 -81 -11 -77Q42 -82 63 -36L59 5Q28 -7 9 -40Q-2 -19 -45 -19L-58 2Z',hair)
 if(doc&&!folkStyle()){rect(-45,-76,93,15,'#4aafab',ink,1,7);jewel(31,-66,7,gold)}
 else if(!folkStyle()){path('M-17 -73L-42 -94Q-63 -70 -39 -63L-14 -70L13 -57L18 -88Z',rose,ink,2);jewel(-16,-72,8,gold)}
 }else{
 path('M-61 1Q-79 -58 -37 -65Q15 -97 65 -56Q78 -43 56 6L43 -22L19 -16L29 -37Q-6 -15 -48 -22Z',hair)
 for(let i=0;i<3;i++)path('M-41 '+(-39-i*8)+'q29 0 49 -16',null,'#966044',2)
 }
if(!folkStyle())headwear(actor.hat);let shock=mood==='shock',sad=mood==='sad',blush=mood==='shy',closed=mood==='achoo'||mood==='laugh'
 let blink=sin(3.17*T+(g?1.5:doc?4:0))>.989
 for(let i of [-1,1]){
 let x=i*21+10,y=6
 if(blush||g)blur(x,20,23,15,blush?'#ff4667cf':'#ef5e6561')
 push(x,y,1,(sad?.26:shock?-.1:0)*i)
 path('M-10 -16Q0 -21 10 -16',null,doc?'#806555':black,doc?6:3.3)
 if(closed||blink)path('M-8 2Q-1 '+(closed?-8:5)+' 8 1',null,ink,3)
 else{
 oval(0,0,shock?8:6,shock?9:6,black)
 oval(2,-2,1.9,1.9,'white')
 if(g||e===0){path('M-10 -4Q0 -7 8 -3',null,black,2);if(g)line(i*7,-3,i*11,-7,ink,2)}
 }
 pop()
 }
  if(doc){
 for(let i of [-1,1]){oval(i*21+10,7,18,16,'#caf7ff30',navy,2.3);line(i*21+2,0,i*21+8,-3,'#fff9dd',2)}
 line(6,5,14,5,navy,2.8)
 }
let open=talk?mouth:0
 push(10,doc?33:28)
 if(shock||open>.2||mood==='achoo'){oval(0,1,shock?5:8,shock?5+open*6:3+open*5,'#502128');oval(0,shock?5:3,4,2,'#df8081')}
 else path('M-9 1Q0 '+(sad?-7:9)+' 9 0',null,g?'#9d3841':'#462027',3)
 pop()
 if(sad){path('M-41 -20Q-63 5 -45 7Q-34 5 -41 -20Z','#82d1e1',navy,1.2)}
}
// Explicit per-plan marker; other reference styles retain their existing drawing path.
let schoolShot=null,schoolActorId='';
function schoolStyle(){return film.shots?.[0]?.focus==='school-reference-v1'}
function schoolPerson(x,y,s,role,mood,pose,tilt,talk,dir){
 const female=role==='w',hair=actor.hair,skin='#E9B78E',skinShade='#C98C65';
 const walking=pose==='walk',step=walking?sin(T*7.4):0,breath=sin(T*2.4)*1.1;
 const held=schoolShot?.prop&&(schoolShot.left===schoolActorId||schoolShot.right===schoolActorId&&(!schoolShot.left||schoolShot.otherPose==='give'));
 push(x,y+Math.abs(step)*2,s);c.scale(dir||1,1);
 oval(0,5,61,10,'#42534D35');
 for(const side of [-1,1]){
  const shift=step*side*24,ankle=side*26+shift;
  limb(side*24,female?-175:-211,ankle,-25,22,skin,skinShade);
  rect(ankle-12,-60,24,38,hori(ankle-12,ankle+12,'#F9F6E8','#DFE1D7'),null,0,5);
  path(`M${ankle-13}-25Q${ankle+1}-34 ${ankle+16}-24L${ankle+28}-12Q${ankle+32}-1 ${ankle+16}-1H${ankle-15}Z`,'#303C47','#26323B',1.3);
  line(ankle-9,-15,ankle+15,-15,'#5D6A73',1.4);
 }
 if(female){
  path('M-46-257L-75-131Q0-106 75-131L46-257Z',hori(-70,70,'#263E60','#455C7D','#233950'),null,0);
  for(let i=-3;i<=3;i++)line(i*12,-250,i*21,-128,'#172E4C77',2);
 }else{
  path('M-47-256H47L50-171H8L0-209L-8-171H-50Z',hori(-50,50,'#203751','#3C526D','#233A52'));
  line(0,-250,0,-211,'#142B43',1.8);
 }
 push(0,breath);
 // White shirt and navy bow/collar replace the old jewelry and costume trim.
 rect(-13,-405,26,48,grad(-10,-398,12,-350,skin,skin,skinShade),null,0,7);
 path('M-49-370Q0-390 49-370L45-246Q0-235-45-246Z',hori(-47,47,'#D9E0DA','#FFFDF4','#E9ECE4'), '#B3BDB3',1.1);
 path('M-24-379L0-361L-14-341L-32-365Z','#FFFDF7','#D0D7CD',1);
 path('M24-379L0-361L14-341L32-365Z','#FFFDF7','#D0D7CD',1);
 if(female){
  path('M0-361L-28-372Q-39-346-10-342L0-352L10-342Q39-346 28-372Z','#283F63');
  path('M-5-351L-13-313L0-324L13-313L5-351Z','#344D72');
 }else{
  line(0,-360,0,-251,'#B3BEB7',1.1);
  for(let i=0;i<4;i++)oval(0,-343+i*24,1.9,1.9,'#83978D');
  path('M13-334H36V-310Q25-302 13-310Z','none','#B9C4BA',1.2);
  line(18,-329,32,-329,'#7C9391',1);
 }
 rect(-46,-252,92,11,'#2D3C4C',null,0,2);rect(-7,-254,14,14,'#A9ADB0','#707B80',1,2);
 // Arms have bounded joints and retain the specified hand actions.
 for(const side of [-1,1]){
  let ex=side*63,ey=-301,hx=side*65,hy=-220;
  if(walking){ex+=step*side*7;hx+=step*side*24;hy-=Math.abs(step)*8}
  if(pose==='hold'||pose==='fold'||held&&pose!=='give'&&pose!=='point'){
   ex=side*67;ey=-299;hx=side*24;hy=pose==='fold'?-278:-313;
  }
  if(pose==='give'&&side===1){ex=81;ey=-294;hx=154;hy=-313}
  if((pose==='point'||pose==='wave')&&side===1){ex=80;ey=-321;hx=pose==='wave'?108:139;hy=-383+sin(T*6)*3}
  if((pose==='shrug'||pose==='wow')&&!held){ex=side*83;ey=-315;hx=side*105;hy=-356}
  if(pose==='think'&&side===1){ex=69;ey=-318;hx=27;hy=-421}
  if(pose==='shy'&&!held){ex=side*63;ey=-299;hx=side*19;hy=-297}
  if(schoolShot?.say.includes('เสยผม')&&side===1){ex=79;ey=-385;hx=14;hy=-501+sin(T*4)*3}
  if(pose==='fold'){hx+=sin(T*6+side)*6;hy+=sin(T*6+side)*4}
  limb(side*40,-359,ex,ey,19,skin,skinShade);limb(ex,ey,hx,hy,17,skin,skinShade);
  limb(side*40,-359,side*49+(ex-side*40)*.32,-350+(ey+359)*.32,28,'#FAFBF1','#D4DDD4');
  oval(hx,hy,11,12,skin);path(`M${hx-7} ${hy+1}q7 7 13 0`,null,'#BE875F',1);
  if(pose==='point'&&side===1)line(hx+5,hy-5,hx+23,hy-13,skin,6);
 }
 // Portrait proportion approximately 4.2 heads, with visible sclera and soft shading.
 push(0,-442,1,tilt*.35+.009*sin(T*2));
 if(female){
  path('M-54-41Q-68-102-7-104Q51-104 59-46L61 71Q30 95-43 76Z',hair);
  oval(-61,34,26,47,hair);path('M-74 11Q-91 38-65 75L-47 51Z','#171E26');
 }
 for(const side of [-1,1])oval(side*57,5,10,17,skinShade);
 path('M-57-39Q-58-87-1-91Q56-88 58-38L54 29Q42 73 5 80Q-32 77-50 39Z',grad(-46,-50,51,45,'#F5CEA7',skin,skinShade),'#B67F59',1);
 path('M37-46Q28 12 36 40L15 66Q43 53 51 22L54-26Z','#B2755128');
 if(female){
  path('M-59-29Q-63-94-9-103Q43-104 58-61L57-20Q24-32 8-65Q-5-38-48-31Z',hair);
  path('M-42-65Q-18-92 27-82',null,'#626263',2);
 }else{
  path('M-58-23Q-76-70-35-85Q-9-109 18-91Q62-92 62-41L51-12L42-45Q12-24-8-43Q-33-21-58-23Z',hair);
  path('M-43-57Q-19-57 8-77M-34-48Q-8-50 20-74',null,'#62615C',2);
 }
 const closed=mood==='laugh'||sin(T*2.9+(female?1.2:0))>.996,shocked=mood==='shock';
 for(const side of [-1,1]){
  push(side*23+3,6,1,mood==='sad'?side*.16:0);
  path('M-16-24Q0-32 15-24',null,hair,4);
  if(closed)path('M-13 2Q0-13 13 2',null,'#3D3029',3);
  else{
   oval(0,0,15,shocked?20:17,'#FFFCF2','#9D7E67',1);
   oval(3,1,9,shocked?13:12,'#4C342B');oval(4,2,5.8,8,'#201F23');oval(6,-5,3.5,4,'#FFFFFF');oval(0,7,1.5,2,'#CFB290');
  }
  if(mood==='shy')blur(0,29,22,11,'#E77E7555');
  pop();
 }
 path('M7 12L3 28Q10 33 15 27',null,'#B87D55',1.6);
 if(talk&&mouth>.1||shocked)oval(6,49,shocked?8:11,shocked?12:5+mouth*10,'#63372F');
 else path(`M-7 47Q5 ${mood==='sad'?38:58} 19 46`,null,'#6B3F30',2.7);
 if(mood==='laugh'){path('M-6 47Q7 64 21 45Q7 77-6 47Z','#733A32');line(-2,49,16,48,'#F8E8D2',4)}
 pop();pop();pop();
}
function schoolProp(shot,both,scale,ground,detail){
 if(shot.place==='worktable'){prop(shot.prop,360,820,164);return}
 if(detail||!shot.left&&!shot.right){prop(shot.prop,360,721,260);return}
 const left=!!shot.left,dir=left?1:-1,x=left?(both?188:196):(both?532:524),s=both?1.15:scale;
 let px=x+dir*26*s,py=ground-310*s+sin(T*2.4)*1.2,r=shot.prop.includes('sign')?116:shot.prop==='flower_bag'?97:75;
 if(shot.right&&shot.otherPose==='give'&&shot.left&&['folded_note','sign_back'].includes(shot.prop)){
  px=lerp(532-154*s,188+26*s,smooth(0,.55,U));
 }
 if(shot.prop==='flower_bag')py+=113;
 prop(shot.prop,px,py,r*s);
}
function schoolWorkFront(){
 path('M0 836H720V949H0Z',vert(836,949,'#D1AF82','#B68C61','#8E6748'));
 rect(0,948,720,38,'#805A40');rect(0,985,720,295,'#6B5544');
 for(let i=0;i<10;i++)path(`M${i*82-40} 846q86 17 125 1M${i*82-17} 909q61-13 118 1`,null,'#805E4935',1.6);
}
function schoolTraffic(){
 push(-145+U*77,1090);
 rect(0,0,156,65,'#D4D2B9',null,0,6);rect(0,39,156,20,'#AA4940');rect(2,9,152,29,'#405A65');
 for(let x=8;x<146;x+=22){rect(x,10,17,25,'#9FB7BB');line(x,34,x+17,12,'#C9D4C8',1)}
 for(let x of [26,128]){oval(x,66,13,13,'#303637');oval(x,66,6,6,'#A3A8A6')}
 pop();push(610-U*65,1150);
 path('M0 0L24-36H84L111 0L141 9V59H-25V13Z','#DDBA46');
 path('M18 0L35-26H76L98 0Z','#4D7F82');rect(-22,15,154,16,'#427F5A');
 oval(8,57,17,17,'#333C3D');oval(109,57,17,17,'#333C3D');pop();
}

function person(x,y,s,role,mood='smile',pose='rest',tilt=0,talk=false,dir=0){
 if(schoolStyle())return schoolPerson(x,y,s,role,mood,pose,tilt,talk,dir);
 let g=role==='w',doc=role==='d',e=E,walk=pose==='walk',wig=e>=2
 let skin=e===0?(g?['#f1b98c','#cb895f']:['#d69969','#b57049']):g?['#ffdcbb','#d1a17f']:['#e4ac7b','#b97c57']
  let suit=[actor.color,actor.shadow]
 if(folkStyle())skin=['#B8A08B','#837668']
push(x,y,s);c.scale(dir||(g||doc?-1:1),1)
 blur(0,7,125,19,'#2817316b')
 let step=sin(T*12.6),bounce=walk?-Math.abs(step)*(folkStyle()?5:9):sin(T*(folkStyle()?1.8:3)+(g?2:0))*(folkStyle()?.65:2)
 for(let i of [-1,1]){
 let X=i*(27+(walk?step*43:0)),Y=-12-(walk?Math.max(0,cos(T*12.6)*i)*27:0)
 limb(i*23,-208,X,Y,24,...(g||doc?skin:['#364b68','#212b48']))
 rect(X-14,Y-8,45,19,wig?'#3d2632':'#83472c',null,0,7)
 line(X-11,Y-16,X+10,Y-16,wig?'#d5b160':'#995536',5)
 }
 push(0,bounce)
 let L=g?91:doc?68:49,h=g?-34:doc?-89:-206
 path('M-48 -265L-'+L+' '+h+'Q0 '+(h+16)+' '+L+' '+h+'L48 -265Z',g?hori(-L,L,suit[1],suit[0],suit[0],suit[1]):doc?hori(-L,L,turq,'#9dcabd',turq):navy,'#43283a50',1.4)
 for(let i=-2;i<=2;i++)line(i*20,-256,i*(L/2.7),h-5,'#4b283128',2)
 if(!folkStyle())path('M-'+(L-1)+' '+(h-10)+'Q0 '+(h+7)+' '+(L-1)+' '+(h-10),null,gold,4)
 if(g&&wig)path('M0 -239L42 -29Q0 -19 -42 -29Z',ivory,'#dcbb98',2)
 function sleeve(i){
 let dx=i*71,dy=-286,hx=i*68,hy=-200
 if(pose==='walk'){dx+=step*23*i;hx+=step*53*i;hy-=20}
 if(pose==='shrug'||pose==='wow'){dx=i*96;dy=-302;hx=i*143;hy=-354+sin(T*8)*9}
 if(pose==='fold'||pose==='shy'){hx=i*4;hy=-249;dx=i*62;dy=-260}
 if(pose==='think'&&i===1){dx=76;dy=-302;hx=20;hy=-394+sin(T*6)*3}
 if((pose==='give'||pose==='point'||pose==='wave')&&i===1){dx=97;dy=-289;hx=161;hy=(pose==='give'?-311:-371)+sin(T*6)*6;if(pose==='wave'){hx=112+30*sin(T*10);hy=-402}}
 if(pose==='hold'){dx=i*81;dy=-267;hx=i*36;hy=-313}
 if(pose==='cradle'){dx=i*85;dy=-273;hx=i*70;hy=-221+sin(T*8)*16}
 if(pose==='nose'){dx=i*76;dy=-320;hx=15+i*14;hy=-427}
 limb(46*i,-366,dx,dy,18,...skin)
 limb(dx,dy,hx,hy,17,...skin)
 limb(i*46,-366,lerp(46*i,dx,doc||g?.97:.57),lerp(-366,dy,doc||g?.97:.57),wig?33:29,...suit)
 if(doc||g)limb(dx,dy,lerp(dx,hx,.71),lerp(dy,hy,.71),24,...suit)
 let a=Math.atan2(hy-dy,hx-dx)
 push(hx,hy,1,a)
 if(!folkStyle())rect(-24,-11,10,22,wig?ivory:gold,'#865936',1,3)
 oval(1,0,15,10,skin[0]);oval(0,-8,8,4,skin[0])
 if(pose==='point'&&i===1)rect(4,-9,25,7,skin[0],null,0,4)
 pop()
 }
 if(pose==='rest'||pose==='walk')sleeve(1)
 path('M-53 -374Q0 -411 53 -374L47 -241Q0 -227 -47 -241Z',hori(-50,50,suit[0],suit[0],suit[1]))
 rect(-12,-427,24,55,hori(-12,12,...skin),null,0,8)
  if(folkStyle()){
 path('M-19 -386L0 -374L19 -386',null,actor.shadow,1.8)
 line(0,-374,0,-249,actor.shadow,1.2)
 for(let j=0;j<3;j++)oval(0,-350+j*31,2,2,actor.shadow)
 }else if(doc){
 path('M-21 -384L0 -292L23 -384L0 -370Z',turq,ink)
 path('M-33 -383Q-52 -287 -8 -311Q28 -310 24 -348',null,navy,5)
 oval(24,-348,11,11,ivory,navy,3);jewel(24,-348,6,turq)
 rect(-46,-301,34,19,ivory,navy,1,2);line(-37,-296,-37,-286,rose,4);line(-42,-291,-32,-291,rose,4)
 }else if(g){arc(0,-387,34,.2,PI-.2,ivory,6);jewel(0,-352,9,turq)}
 else{
 path('M-27 -386L0 -370L25 -386L32 -348L0 -365L-34 -347Z',ivory,'#87412a',1.3)
 line(0,-365,0,-243,'#a2582e',1.6)
 for(let j=0;j<4;j++)jewel(0,-351+j*28,3,ivory)
 rect(12,-333,29,29,'#fdc256','#a35a33',1,5);line(12,-326,41,-326,'#a35a33',2)
 }
rect(-51,-252,102,17,g?(folkStyle()?actor.shadow:wine):navy,ink,1.5,3);if(!folkStyle())rect(-12,-254,24,21,gold,ink,2,4)
 push(0,-385,1,tilt+.035*sin(T*4+(g?1:0)))
 push(0,-68,folkStyle()?.8:1);face(g,e,doc,mood,talk);pop();pop()
 sleeve(-1)
 if(pose!=='rest'&&pose!=='walk')sleeve(1)
 pop();pop()
}
function plate(x,y,r,fn,delay=0){
 let k=reveal(U-delay)
 if(k<=0)return
 push(x,y,k)
 blur(0,15,r*1.36,r*1.36,'#602b4c55')
 rings(0,0,r);fn(0,0,r*.009);pop()
}
function clockFace(x,y,s){
 push(x,y,s)
 oval(0,-146,29,33,null,ink,14);oval(0,-146,29,33,null,gold,8)
 rings(0,0,141);oval(0,0,119,118,'#fcf0ca',ink)
 for(let i=0;i<12;i++){push(0,0,1,PI*i/6);line(0,-111,0,-95,ink,5);pop()}
 for(let i=1;i<=2;i++){push(0,0,1,-T*i*3.1);line(0,12,0,-i*42,i===1?wine:navy,8);pop()}jewel(0,0,10,gold);pop()
}
function wallclock(x,y,s=1){
 push(x,y,s);rings(0,0,119)
 for(let j=0;j<12;j++) {push(0,0,1,j*PI/6);line(0,-103,0,-95,ink,4);pop()}
 for(let j=1;j<=12;j++)flat(String(j),80*sin(j*PI/6),-80*cos(j*PI/6),21,28,navy)
 line(0,0,-27,-48,navy,9);line(0,0,0,-71,navy,6);line(0,0,65*sin(T*1.7),-65*cos(T*1.7),rose,2);jewel(0,0,7,gold);pop()
}
function room(home){
 if(home){
  houses();rect(-10,-10,748,979,vert(0,950,'#22173ddd','#251c5399','#38233ea0'))
  oval(478,280,63,63,'#fff4c6');oval(505,256,58,58,'#544670')
  for(let i=0;i<11;i++)star(100+i*55,116+i*105%286,5)
  for(let i=0;i<6;i++)rect(113+((i*81)%410),552+i*55%247,31,36,'#ffdc8a')
  for(let x of [81,362,639]){line(x,65,x,882,ink,28);line(x,65,x,882,'#e7b174',18)}
  rect(0,840,720,146,'#ac6447',ink,3);rect(0,838,720,31,'#fed2a0',ink,3)
  tiles(['#a87455','#edb980']);drape(0,1,wine);drape(720,-1,wine)
  rect(-20,-20,760,112,'#713046',ink,3)
  for(let x=0;x<=720;x+=144)path('M'+(x-88)+' 56q88 165 176 0','#9c364e',gold,6)
 }else{
  rect(-20,-20,770,1330,vert(0,915,'#6ab4b4','#c5e5d4','#f8e1ba'))
  for(let i=0;i<=720;i+=40)line(i,0,i,870,'#2764691f',2)
  rect(60,240,600,490,ivory,navy,3,10)
  rect(79,257,562,449,vert(250,681,'#7fc9da','#fff2c4','#e6b492'),ink,2,5)
  cloud(275,392,1.1,'#fff8e5cc');cloud(555,335,.78,'#fff8e797')
  for(let i=0;i<7;i++){let h=529+i*53%120;rect(82+i*80,h,77,705-h,'#91b4b1');for(let j=0;j<3;j++)rect(91+i*80+j*21,h+9,14,23,'#628b92')}
  for(let x of [242,475])line(x,246,x,709,cream,15)
  for(let i=0;i<5;i++)rect(56,246+i*16,609,15,'#f0d296','#825647',1,3)
  rect(-20,815,770,182,'#4c8785',ink);for(let j=0;j<=720;j+=63)rect(j+5,837,51,117,'#659992','#245963',2)
  rect(-20,798,770,30,'#b77a52',ink,3)
  tiles(['#9ac2ba','#fff6d7'])
  for(let j of [-1,1]){push(j<0?0:720,0);c.scale(-j,1);path("M-10 962V80H194Q179 293 55 522Q126 824 85 963Z",hori(0,135,'#165662','#49a99f','#1e615f'),ink,3);line(0,515,59,520,gold,19);pop()}
  rect(-10,0,744,72,navy,ink);line(0,69,720,69,gold,6)
  for(let i=0;i<=720;i+=48)path('M'+i+' 62l24 -44l24 44Z',turq,gold,2)
  rings(360,84,52);rect(349,52,22,65,rose);rect(328,73,65,22,rose)
 }
 oval(361,1080,318,85,home?'#924047':'#37606a',ink,3);oval(361,1080,298,75,null,gold,4);oval(361,1080,273,62,null,'#ebc390',2)
}
function gasp(x,y){for(let i=-1;i<=1;i++){push(x,y,reveal(U),i*.45);line(0,-18,0,-45,ink,11);line(0,-18,0,-45,sun,6);pop()}}

// Local, seekable Canvas stage adapted from the approved EP.02 and EP.03 drawings.
// Only validated data and decoded images cross the page boundary.
let film, mouth=0
const pictures=new Map()
function headwear(hat){
 if(hat==='crown'){
  path('M-60 -42L-72 -97L-31 -70L0 -112L32 -70L70 -97L60 -42Z',metal(-60,120),ink)
  for(let i=-2;i<=2;i++)jewel(i*24,-54,6,i%2?turq:rose)
 }else if(hat==='cap'){
  path('M-68 -46Q-55 -128 56 -84L71 -41Z',actor.shadow,ink)
  rect(-44,-51,144,14,actor.color,ink,2,6)
 }else if(hat==='laurel'){
  for(let j=-4;j<5;j++){push(j*14,-45-j*j*.83,1,j*.25);oval(0,0,6,14,gold,ink,1);pop()}
 }else if(hat==='top'){
  rect(-45,-138,90,94,navy,ink,2,9);rect(-45,-77,90,22,wine)
  rect(-79,-56,158,13,ink,null,0,5)
 }else if(hat==='turban'){
  for(let j=0;j<3;j++){push(0,-62-j*13,1,(j-1)*.22);oval(0,0,69-j*5,26,ivory,ink,1);pop()}
  jewel(10,-64,12,turq)
 }
}

window.prepare=async payload=>{
 film=payload
 const font=new FontFace('K','url(data:font/ttf;base64,'+film.font+')')
 document.fonts.add(await font.load())
 await Promise.all(Object.entries(film.art).map(async ([name,uri])=>{
  const im=new Image()
  im.src=uri
  await im.decode()
  pictures.set(name,im)
 }))
}

function backdrop(place){
 if(place==='home'||place==='clinic')return room(place==='home')
 if(place==='travel'){
  rect(-20,-20,770,1340,vert(0,1220,'#523662','#363870','#b3658b'))
  push(360,604,1,-.32*U)
  for(let i=0;i<17;i++){
   let n=(i+T*2.7)%17,r=20+3.3*n*n
   oval(0,0,r,r,null,i%2?'#e7c98f65':'#fff8e737',2+n*.42)
  }
  for(let i=0;i<36;i++){push(0,0,1,PI*i/18);line(0,315,0,847,'#ffe5a539',4);pop()}
  pop();clockFace(360,574,1.95);twinkle(360,595,315,394,16)
  return
 }
 c.drawImage(pictures.get(place),0,0,720,1280)
}
function act(id,x,sz,dir,pose,mood,shot,y=1094){
 actor=film.cast[id]
 if(schoolStyle())schoolActorId=id;
 const moving=pose==='walk'
 const position=moving?x-dir*160*(1-smooth(0,.75,U)):x
 const tilt=(mood==='sad'?-.15:mood==='shock'?.11:0)+(folkStyle()?.018:.06)*sin(5*U)*Math.exp(-1.8*U)
 person(position,y,sz,actor.role,mood,pose,tilt,id===shot.speaker,dir)
}
function prop(id,x,y,r){
 if((folkStyle()||schoolStyle())&&pictures.has(id)){c.drawImage(pictures.get(id),x-r,y-r,2*r,2*r);return}
 plate(x,y,r,()=>{
  if(id==='clock')wallclock(0,0,r/142)
  else if(id==='heart')heart(0,0,r*.68)
  else {push(0,0,1,.045*sin(4*U));c.drawImage(pictures.get(id),-.77*r,-.77*r,1.54*r,1.54*r);pop()}
 })
}
window.renderShot=(frame,index)=>{
 const shot=film.shots[index]
 if(schoolStyle())schoolShot=shot;
 T=frame/30;U=Math.max(0,T-shot.start);mouth=film.levels[frame]||0
 c.lineCap=c.lineJoin='round'
 c.fillStyle=navy;c.fillRect(0,0,720,1280)
 push(360,627,1+.038*smooth(0,2,U));c.translate(-360,-627)
 backdrop(shot.place)
 if(schoolStyle()&&shot.place==='school_gate')schoolTraffic();
 const both=shot.left&&shot.right
 const folkClose=(folkStyle()||schoolStyle())&&(shot.close||shot.view==='close')
 const folkDetail=folkClose&&shot.prop&&['prop','object','detail','clue',shot.prop].includes(shot.focus)
 const folkPortrait=folkStyle()&&folkClose&&!both&&!folkDetail&&!!(shot.left||shot.right)
 const actorY=folkPortrait?1330:schoolStyle()&&shot.place==='school_gate'?1007:1094
 const soloScale=folkPortrait?1.95:folkClose?1.42:shot.place==='travel'?.96:shot.prop?1.13:shot.close?1.42:1.23
 if(shot.left&&!folkDetail)act(shot.left,folkPortrait?350:both?188:shot.prop?196:350,both?1.15:soloScale,1,shot.pose,shot.face,shot,actorY)
 if(shot.right&&!folkDetail)act(shot.right,folkPortrait?370:both?532:shot.prop?524:370,both?1.15:soloScale,-1,shot.otherPose,shot.otherFace,shot,actorY)
 if(schoolStyle()&&shot.place==='worktable')schoolWorkFront();
 if(shot.prop){
 if(schoolStyle())schoolProp(shot,both,soloScale,actorY,folkDetail);
 else if(folkStyle()){
  const detail=folkDetail||!shot.left&&!shot.right
  const holding=shot.left&&['hold','give'].includes(shot.pose)?'left':
   shot.right&&['hold','give'].includes(shot.otherPose)?'right':null
  if(detail)prop(shot.prop,360,729,258)
  else if(holding){
   const right=holding==='right',id=right?shot.right:shot.left,pose=right?shot.otherPose:shot.pose
   const scale=both?1.15:soloScale,dir=right?-1:1,x=folkPortrait?(right?370:350):right?(both?532:524):(both?188:196)
   const bob=sin(T*3+(film.cast[id].role==='w'?2:0))*2*scale
   prop(shot.prop,x+(pose==='give'?dir*161*scale:0),actorY-313*scale+bob+24,65*scale)
  }else prop(shot.prop,folkPortrait?(shot.left?560:160):both?360:shot.left?510:210,folkPortrait?1025:994,folkPortrait?100:140)
 }else if(both)prop(shot.prop,360,371,112)
 else prop(shot.prop,shot.left?499:221,453,149)
 }
 if(!folkStyle()&&shot.effect==='sparkle')twinkle(360,417,240,104,9)
 if(!folkStyle()&&shot.effect==='shock')gasp(both?360:shot.right?234:489,shot.prop?617:449)
 if(!folkStyle()&&!schoolStyle())sparkleDust(T);pop()
 const shade=c.createRadialGradient(360,600,284,360,600,804)
 shade.addColorStop(0,'#13082100');shade.addColorStop(.52,'#1b0c2310');shade.addColorStop(1,'#140b224d')
 rect(0,0,720,1280,shade)
 if(folkStyle())folkAtmosphere(shot)
 if(shot.headline){
  if(folkStyle())txt(shot.headline,360,182,shot.headline.length>19?42:50,619,'#EFEDE2')
  else shout(shot.headline,360,202,shot.headline.length>19?51:64,index===0?-.3:.035,619,-.035)
 }
 if(shot.source)box('ข้อมูลอ้างอิง',shot.fact,shot.source,.06)
 const sub=shot.sub||shot.say
 const fs=sub.length>24?43:51
 c.font=fs+'px K'
 const w=Math.min(c.measureText(sub).width,629)
 push(360,((folkStyle()||schoolStyle())?1146:shot.place==='travel'?931:854)+6*(1-smooth(0,.07,U)))
 if(!folkStyle())rect(-w/2-18,-34,w+36,68,'#251227b0',null,0,21)
 txt(sub,0,0,fs,629,schoolStyle()?'#FFE996':folkStyle()?'#fffdf8':shot.speaker&&shot.speaker===shot.right?mint:ivory);pop()
 push();c.globalAlpha=.044;c.drawImage(texture,0,0);pop()
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1]
}
