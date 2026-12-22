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
function face(g,e,doc,mood,talk){
 const wig=e>=2,hair=actor.hair
 let skin=g?['#ffdfbe','#dfac89']:['#ebb385','#b57551']
 if(e===0)skin=g?['#f0b88c','#c8865c']:['#d49769','#9d5839']
 if(g||doc)oval(-15,-70,52,45,hair,ink)
 oval(0,-17,70,62,hair,ink)
 if(g||doc)for(let i=-1;i<=1;i+=2)for(let j=0;j<3;j++)oval(i*55,-22+21*j,17,22,hair,ink,1.3)
 for(let i of [-1,1]){
 oval(i*55,8,10,14,skin[0])
 path('M'+(i*59)+' 4q-6 3 -1 10',null,'#a05d4b80',2)
 if(g){line(59*i,17,59*i,33,gold,3);jewel(59*i,37,6,wig?ivory:gold)}}
 oval(0,2,59,58,grad(-9,-14,20,56,skin[0],skin[0],skin[1]))
 if(g||doc){
 path('M-61 -4Q-71 -81 -11 -77Q42 -82 63 -36L59 5Q28 -7 9 -40Q-2 -19 -45 -19L-58 2Z',hair)
 if(doc){rect(-45,-76,93,15,'#4aafab',ink,1,7);jewel(31,-66,7,gold)}
 else{path('M-17 -73L-42 -94Q-63 -70 -39 -63L-14 -70L13 -57L18 -88Z',rose,ink,2);jewel(-16,-72,8,gold)}
 }else{
 path('M-61 1Q-79 -58 -37 -65Q15 -97 65 -56Q78 -43 56 6L43 -22L19 -16L29 -37Q-6 -15 -48 -22Z',hair)
 for(let i=0;i<3;i++)path('M-41 '+(-39-i*8)+'q29 0 49 -16',null,'#966044',2)
 }
headwear(actor.hat);let shock=mood==='shock',sad=mood==='sad',blush=mood==='shy',closed=mood==='achoo'||mood==='laugh'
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
function person(x,y,s,role,mood='smile',pose='rest',tilt=0,talk=false,dir=0){
 let g=role==='w',doc=role==='d',e=E,walk=pose==='walk',wig=e>=2
 let skin=e===0?(g?['#f1b98c','#cb895f']:['#d69969','#b57049']):g?['#ffdcbb','#d1a17f']:['#e4ac7b','#b97c57']
  let suit=[actor.color,actor.shadow]
push(x,y,s);c.scale(dir||(g||doc?-1:1),1)
 blur(0,7,125,19,'#2817316b')
 let step=sin(T*12.6),bounce=walk?-Math.abs(step)*9:sin(T*3+(g?2:0))*2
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
 path('M-'+(L-1)+' '+(h-10)+'Q0 '+(h+7)+' '+(L-1)+' '+(h-10),null,gold,4)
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
 rect(-24,-11,10,22,wig?ivory:gold,'#865936',1,3)
 oval(1,0,15,10,skin[0]);oval(0,-8,8,4,skin[0])
 if(pose==='point'&&i===1)rect(4,-9,25,7,skin[0],null,0,4)
 pop()
 }
 if(pose==='rest'||pose==='walk')sleeve(1)
 path('M-53 -374Q0 -411 53 -374L47 -241Q0 -227 -47 -241Z',hori(-50,50,suit[0],suit[0],suit[1]))
 rect(-12,-427,24,55,hori(-12,12,...skin),null,0,8)
  if(doc){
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
rect(-51,-252,102,17,g?wine:navy,ink,1.5,3);rect(-12,-254,24,21,gold,ink,2,4)
 push(0,-385,1,tilt+.035*sin(T*4+(g?1:0)))
 push(0,-68);face(g,e,doc,mood,talk);pop();pop()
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
function act(id,x,sz,dir,pose,mood,shot){
 actor=film.cast[id]
 const moving=pose==='walk'
 const position=moving?x-dir*160*(1-smooth(0,.75,U)):x
 const tilt=(mood==='sad'?-.15:mood==='shock'?.11:0)+.06*sin(5*U)*Math.exp(-1.8*U)
 person(position,1094,sz,actor.role,mood,pose,tilt,id===shot.speaker,dir)
}
function prop(id,x,y,r){
 plate(x,y,r,()=>{
  if(id==='clock')wallclock(0,0,r/142)
  else if(id==='heart')heart(0,0,r*.68)
  else {push(0,0,1,.045*sin(4*U));c.drawImage(pictures.get(id),-.77*r,-.77*r,1.54*r,1.54*r);pop()}
 })
}
window.renderShot=(frame,index)=>{
 if(film.referenceStyle==='thai-paper')return renderPaperShot(frame,index)
 const shot=film.shots[index]
 T=frame/30;U=Math.max(0,T-shot.start);mouth=film.levels[frame]||0
 c.lineCap=c.lineJoin='round'
 c.fillStyle=navy;c.fillRect(0,0,720,1280)
 push(360,627,1+.038*smooth(0,2,U));c.translate(-360,-627)
 backdrop(shot.place)
 const both=shot.left&&shot.right
 const soloScale=shot.place==='travel'?.96:shot.prop?1.13:shot.close?1.42:1.23
 if(shot.left)act(shot.left,both?188:shot.prop?196:350,both?1.15:soloScale,1,shot.pose,shot.face,shot)
 if(shot.right)act(shot.right,both?532:shot.prop?524:370,both?1.15:soloScale,-1,shot.otherPose,shot.otherFace,shot)
 if(shot.prop){
  if(both)prop(shot.prop,360,371,112)
  else prop(shot.prop,shot.left?499:221,453,149)
 }
 if(shot.effect==='sparkle')twinkle(360,417,240,104,9)
 if(shot.effect==='shock')gasp(both?360:shot.right?234:489,shot.prop?617:449)
 sparkleDust(T);pop()
 const shade=c.createRadialGradient(360,600,284,360,600,804)
 shade.addColorStop(0,'#13082100');shade.addColorStop(.52,'#1b0c2310');shade.addColorStop(1,'#140b224d')
 rect(0,0,720,1280,shade)
 if(shot.headline)shout(shot.headline,360,202,shot.headline.length>19?51:64,index===0?-.3:.035,619,-.035)
 if(shot.source)box('ข้อมูลอ้างอิง',shot.fact,shot.source,.06)
 const sub=shot.sub||shot.say
 const fs=sub.length>24?43:51
 c.font=fs+'px K'
 const w=Math.min(c.measureText(sub).width,629)
 push(360,(shot.place==='travel'?931:854)+6*(1-smooth(0,.07,U)))
 rect(-w/2-18,-34,w+36,68,'#251227b0',null,0,21)
 txt(sub,0,0,fs,629,shot.speaker&&shot.speaker===shot.right?mint:ivory);pop()
 push();c.globalAlpha=.044;c.drawImage(texture,0,0);pop()
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1]
}

// The saved drawing opts into the reference's short bodies and large heads.
function paperPerson(id,x,y,size,dir,pose,mood){
 const a=film.cast[id],female=a.role==='w',walking=pose==='walk'
 const step=walking?sin(U*7):0,skin='#A77749',skinLight='#C79860'
 push(x-dir*(walking?45*(1-smooth(0,.8,U)):0),y+Math.abs(step)*2,size)
 c.scale(dir,1)
 const tilt=mood==='shock'?-.06:pose==='think'?.08:pose==='hold'?.08+sin(U*2)*.015:sin(T*1.2)*.012
 push(0,0,1,tilt)
 oval(0,4,49,8,'#433d3030')
 if(female){
  path('M-29 -62L-40 -8Q0 5 39 -8L28 -62Z',hori(-40,40,a.shadow,a.color,a.shadow))
  path('M-20 -49L-26 -12',null,'#F4C9A04A',2)
  line(-14,-10,-15,0,skin,9);line(17,-10,18,0,skin,9)
 }else{
  limb(-17,-42,-21+step*9,-4,16,'#584d3c','#453f34')
  limb(17,-42,22-step*9,-4,16,'#584d3c','#453f34')
 }
 path('M-20 -112Q0 -120 21 -112L29 -47Q0 -38 -29 -47Z',hori(-29,29,a.shadow,a.color,a.color,a.shadow))
 path('M-15 -102L-11 -58',null,'#F8E0B12B',4)
 path('M-9 -113L0 -103L9 -113',null,'#e0ceb0',2)
 line(-25,-47,27,-47,'#695b43',3)
 const raised=['point','wow','wave','hold','think'].includes(pose)
 const handX=pose==='think'?33:pose==='point'?62:raised?49:38+step*4
 const handY=pose==='think'?-152:pose==='point'?-118:raised?-128:-53
 limb(20,-104,35,-82,12,a.color,a.shadow)
 limb(35,-82,handX,handY,9,skinLight,skin)
 oval(handX,handY,6,7,skinLight)
 limb(-22,-104,-32,-78,12,a.color,a.shadow)
 limb(-32,-78,-39-step*5,pose==='wow'?-115:-50,9,skinLight,skin)
 oval(-39-step*5,pose==='wow'?-115:-50,6,7,skinLight)
 rect(-8,-128,17,24,skin)
 path('M-50 -184Q-54 -225 -12 -229Q33 -233 50 -202Q60 -178 54 -157Q49 -132 18 -121Q-8 -117 -29 -138Q-52 -153 -50 -184Z',grad(-53,-180,59,-155,'#97643F','#B18450','#CEA56C','#AF7C49'))
 path('M-41 -198Q-30 -216 -10 -215',null,'#E6C58A55',4)
 oval(-26,-163,9,12,'#B58350')
 path('M-27 -169q11-2 6 10',null,'#8C603D',1.5)
 path('M-50 -190Q-56 -225 -20 -233Q14 -243 43 -216L43 -205Q18 -224 -9 -213L-38 -189Z',a.hair)
 if(female){
  oval(-38,-219,17,17,a.hair)
  path('M-42 -220Q-24 -239 12 -229L30 -215Q3 -224 -17 -208Z',a.hair)
 }else{
  path('M-44 -209Q-21 -231 15 -222L34 -211Q7 -217 -16 -201Z',a.hair)
  path('M-36 -219Q-8 -234 20 -221',null,'#9C8A6333',3)
 }
 const blinking=sin(T*3.3+x)>.993
 for(const eyeX of [29]){
  const eyeY=-172
  if(blinking)line(eyeX-7,eyeY,eyeX+7,eyeY,'#514332',2)
  else{
   oval(eyeX,eyeY,mood==='shock'?13:12,mood==='shock'?15:12,'#F5F0DC')
   oval(eyeX+4,eyeY+1,3.5,4.6,'#3B3528')
   if(mood!=='shock')path(`M${eyeX-14} ${eyeY-8}Q${eyeX} ${eyeY-17} ${eyeX+14} ${eyeY-8}L${eyeX+14} ${eyeY-5}L${eyeX-14} ${eyeY-5}Z`,'#B98B54')
  }
  path(`M${eyeX-8} ${eyeY-18}Q${eyeX} ${eyeY-(mood==='shock'?25:20)} ${eyeX+8} ${eyeY-18}`,null,'#594533',2)
 }
 path('M47 -169L54 -160L47 -158',null,'#9C7043',1.5)
 if(mood==='shock')oval(32,-144,4.5,6.5,'#715030')
 else if(mood==='sad')path('M24 -142Q32 -150 41 -144',null,'#79583e',2)
 else path('M25 -147Q34 -142 42 -148',null,'#765233',2)
 pop();pop()
}

function paperElephant(second,focus){
 const walking=['to_chiangmai','to_lampang','same_way'].includes(focus)
 const left=['to_lampang','same_way','elephant_hook'].includes(focus)
 const t=T*3.5,bob=walking?sin(t*2)*1.8:sin(T*.8)*.4
 const gray=second?'#7B8581':'#89948D',dark=second?'#5B6762':'#637069',light=second?'#A2ADA1':'#AFB8A8'
 push(200+(walking?(left?-1:1)*22*smooth(0,1.7,U):0),bob)
 c.scale(left?-1:1,1);c.translate(-200,0)
 oval(196,385,157,12,'#435B3E28')
 function leg(x,phase,far){
  const k=walking?sin(t+phase):0,stride=k*11,lift=Math.max(0,k)*8
  limb(x,274,x+stride*.35,325-lift*.4,far?31:36,far?dark:gray,dark)
  limb(x+stride*.35,325-lift*.4,x+stride,377-lift,far?30:35,far?dark:gray,dark)
  oval(x+stride+2,379-lift,far?22:25,11,far?dark:gray)
  if(!far)for(let i=0;i<3;i++)oval(x+stride-9+i*9,385-lift,3.5,4,'#D0D1B8')
 }
 leg(144,PI,true);leg(246,0,true)
 path(`M85 248Q48 ${269+sin(t)*7} 41 ${301+sin(t)*6}`,null,dark,6)
 oval(40,305+sin(t)*6,4.5,12,'#414F43')
 oval(183,244,117,75,hori(65,300,dark,gray,light,gray))
 path('M92 214Q167 167 247 211',null,'#D0D9C142',6)
 leg(98,0,false);leg(265,PI,false)
 oval(291,214,64,65,hori(230,352,gray,light,gray))
 const sway=sin(T*2)*3
 path(`M332 226Q359 242 354 279L${353+sway} 308Q${365+sway} 322 382 303L392 314Q361 348 ${336+sway} 322L332 280L318 250Z`,hori(324,383,dark,gray,light))
 for(let j=0;j<3;j++)path(`M340 ${276+j*10}q6 3 11 0`,null,dark,1)
 push(262,223,1,sin(T*2)*.035)
 path('M8 -50Q-51 -44 -35 19Q-20 69 8 58Q29 30 22 -9Q24 -38 8 -50Z',hori(-37,27,dark,light,gray))
 path('M2 -31Q-27 -23 -18 22',null,'#D7DDC733',3);pop()
 oval(315,212,6,7,'#E8ECD9');oval(318,213,2.5,3.8,'#2D3F31')
 path('M306 201Q315 197 323 201',null,dark,2)
 path('M321 245Q339 253 351 247Q348 260 329 254Z','#EEE8CF')
 path('M123 176H236V255Q184 278 123 254Z',hori(123,236,'#8E3C30','#BC6746','#A44C35'))
 path('M123 180H236M126 253Q181 272 233 255',null,'#E4BE64',4)
 for(let x=136;x<233;x+=20)path(`M${x} 206l6 9l-6 9l-6-9Z`,'#DCAA5C')
 rect(132,160,106,18,metal(132,106),null,0,4)
 if(pictures.has('jadebuddha'))c.drawImage(pictures.get('jadebuddha'),126,56,120,120)
 pop()
}

function paintPaperShot(frame,index,drawCaption=true){
 const shot=film.shots[index]
 T=frame/30;U=Math.max(0,T-shot.start)
 c.lineCap=c.lineJoin='round'
 c.fillStyle='#978C71';c.fillRect(0,0,720,1280)
 const focus=shot.focus||'',detail=['surface','chipped','glint','layers'].includes(shot.prop)
 const next=film.shots[index+1],duration=Math.max(.4,(next?.start??shot.start+4)-shot.start)
 const progress=smooth(0,duration,U)
 let zoom=1,cy=650,cx=360
 if(detail){zoom=1.22+.12*progress;cy=620}
 else if(shot.close){zoom=1.45+.20*progress;cy=665}
 if(focus==='surface'){zoom=1.85+.22*progress;cy=635}
 if(focus==='hidden'){zoom=1.20-.14*progress;cy=670}
 if(focus==='truth'){zoom=1.65+.20*progress;cy=640}
 if(focus==='end'){zoom=1.28+.38*progress;cy=665}
 if(focus==='lift'){zoom=1.10+.10*progress;cy=690}
 push(360,640,zoom);c.translate(-cx,-cy)
 if(detail)rect(-400,-400,1520,2080,vert(0,1280,'#CFC7B1','#B2A88E'))
 else backdrop(shot.place)
 if(!detail&&shot.place!=='mondop'){
  for(let i=0;i<2;i++){
   const bx=((T*24+i*190+80)%1000)-100,by=265+i*54+sin(T*.9+i)*7
   path(`M${bx-12} ${by+4}Q${bx-4} ${by-7*sin(T*4)} ${bx} ${by}Q${bx+5} ${by-6*sin(T*4)} ${bx+13} ${by+3}`,null,'#526451',1.7)
  }
 }
 if(shot.prop&&pictures.has(shot.prop)){
  const elephant=['elephant_jade','elephant_jade_two'].includes(shot.prop)
  const side=detail?1180:elephant?620:500,px=(720-side)/2
  const lift=focus==='lift'?14*smooth(0,1.8,U):0
  const py=(detail?30:elephant?360:460)-lift
  oval(360,958,detail?162:204,19,'#55452f23')
  push(360,py+side/2,1,detail?0:.002*sin(U*2));c.translate(-360,-py-side/2)
  if(elephant){
   push(px,py,side/400)
   paperElephant(shot.prop==='elephant_jade_two',focus)
   pop()
  }else if(shot.prop==='transition'&&pictures.has('goldbuddha')&&pictures.has('plasterbuddha')){
   c.save();c.globalAlpha=1-smooth(.15,1.25,U)
   c.drawImage(pictures.get('goldbuddha'),px,py,side,side);c.restore()
   c.save();c.globalAlpha=smooth(.15,1.25,U)
   c.drawImage(pictures.get('plasterbuddha'),px,py,side,side);c.restore()
  }else if(shot.prop==='uncover'&&pictures.has('plasterbuddha')){
   c.drawImage(pictures.get('uncover'),px,py,side,side)
   c.save();c.globalAlpha=1-smooth(.15,1.7,U)
   c.drawImage(pictures.get('plasterbuddha'),px,py,side,side);c.restore()
  }else c.drawImage(pictures.get(shot.prop),px,py,side,side)
  pop()
  if(shot.effect==='sparkle')for(let i=0;i<3;i++)star(280+i*93,680+sin(i*3)*140,3+sin(T*4+i)*2)
 }
 if(shot.place==='lifting'){
  const tension=focus==='lift'?4*sin(U*1.7):0
  line(245,369,243+tension,944,'#B6A17B',5)
  line(475,369,477-tension,944,'#B6A17B',5)
  line(249,369,247+tension,944,'#D2BD91',1)
  line(471,369,473-tension,944,'#D2BD91',1)
 }
 const workers=shot.place==='lifting'||focus==='uncover',leftX=workers?185:112,rightX=workers?535:608
 if(shot.left&&!detail)paperPerson(shot.left,leftX,1090,1.15,1,shot.pose,shot.face)
 if(shot.right&&!detail)paperPerson(shot.right,rightX,1090,1.15,-1,shot.otherPose,shot.otherFace)
 if(focus==='crack'||focus==='uncover'){
  for(let i=0;i<5;i++){
   const fall=sat((U-i*.12)/1.4)
   if(fall>0&&fall<1){
    push(290+i*34+sin(i*9)*20,630+fall*fall*330,1,fall*(i%2?2:-2))
    path('M-8 -5L4 -8L11 4L-4 9Z','#C6BCA4','#9C937F',.7);pop()
   }
  }
 }
 if(shot.place==='mondop'&&!detail){
  for(const x of [219,501]){
   const flicker=1+.09*sin(T*9+x)
   blur(x,912,17,24,'#FCE7A04A')
   path(`M${x} ${913-13*flicker}Q${x+9} 914 ${x} 920Q${x-8} 914 ${x} ${913-13*flicker}Z`,'#FFECC0')
  }
 }
 pop()
 const shade=c.createRadialGradient(360,620,250,360,620,875)
 shade.addColorStop(0,'#29241c00');shade.addColorStop(1,'#29241c39')
 rect(0,0,720,1280,shade)
 const sub=shot.sub||shot.say
 if(shot.headline)txt(shot.headline,360,180,40,620,'#f7f1df')
 if(shot.source){txt(shot.fact,360,1137,23,620,'#f7f1df');txt(shot.source,360,1176,19,620,'#f7f1df')}
 if(drawCaption)txt(sub,360,962,sub.length>27?34:38,630,'#fffdf0')
 push();c.globalAlpha=.036;c.drawImage(texture,0,0);pop()
}

const paperOld=document.createElement('canvas'),paperNew=document.createElement('canvas')
paperOld.width=paperNew.width=720;paperOld.height=paperNew.height=1280
const paperOldContext=paperOld.getContext('2d'),paperNewContext=paperNew.getContext('2d')
const paperGrade=document.createElement('canvas')
paperGrade.width=720;paperGrade.height=1280
const paperGradeContext=paperGrade.getContext('2d')
function paperDetail(shot){return ['surface','chipped','glint','layers'].includes(shot.prop)}
function paperTransition(shot,previous){
 if(!previous)return 'none'
 if(paperDetail(shot)&&!paperDetail(previous))return 'dive'
 if(!paperDetail(shot)&&paperDetail(previous))return 'pull'
 if(shot.place!==previous.place)return 'match'
 if(shot.prop!==previous.prop)return 'material'
 return 'none'
}
function renderPaperShot(frame,index){
 const shot=film.shots[index],previous=film.shots[index-1]
 const elapsed=Math.max(0,frame/30-shot.start),kind=paperTransition(shot,previous)
 const transitionDuration=kind==='match'?.78:kind==='material'?.42:.64
 if(kind!=='none'&&elapsed<transitionDuration){
  const k=smooth(0,transitionDuration,elapsed)
  paintPaperShot(frame,index-1,false)
  paperOldContext.drawImage(c.canvas,0,0)
  paintPaperShot(frame,index,false)
  paperNewContext.drawImage(c.canvas,0,0)
  c.fillStyle='#B8AA8B';c.fillRect(0,0,720,1280)
  push(360,640,kind==='dive'?1+.7*k:1)
  c.drawImage(paperOld,-360,-640);pop()
  c.save();c.globalAlpha=k
  push(360,640,kind==='pull'?1+.65*(1-k):1)
  c.drawImage(paperNew,-360,-640);pop();c.restore()
  if(kind==='material'&&shot.focus==='gold'){
   c.save();c.globalAlpha=.10*sin(PI*k);rect(0,0,720,1280,'#F8DE99');c.restore()
  }
  const sub=shot.sub||shot.say
  txt(sub,360,962,sub.length>27?34:38,630,'#fffdf0')
 }else paintPaperShot(frame,index)
 paperGradeContext.drawImage(c.canvas,0,0)
 c.save();c.filter='saturate(1.22) contrast(1.06) brightness(1.02)'
 c.drawImage(paperGrade,0,0);c.restore()
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1]
}
