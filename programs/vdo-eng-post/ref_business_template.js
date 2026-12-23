// Shared business template: composition follows the shot, never a sample's IDs.
const businessTemplatePrevious = window.renderShot;

function businessTemplateProp(shot, x, base, width) {
 const image = pictures.get(shot.prop);
 if (!image) return;
 const progress = businessEase(U / .7);
 const flatten = shot.focus === 'hands' && shot.pose === 'fold' ? 1 - .22 * progress : 1;
 const drift = shot.pose === 'give' ? 26 * (progress - 1) : Math.sin(T * 1.8) * 1.5;
 c.save();c.translate(x + drift, base);c.scale(1, flatten);
 c.shadowColor='#14233845';c.shadowBlur=14;c.shadowOffsetY=12;
 c.drawImage(image, -width / 2, -width, width, width);c.restore();
}

function businessTemplateActors(shot, layout) {
 const solo = layout === 'person', evidence = Boolean(shot.fact || shot.source);
 const main = shot.left || shot.right || Object.keys(film.cast)[0];
 if (!main) return;
 if (solo) {
  businessVisualPerson(main, 379, evidence ? 1290 : 1436, evidence ? 1.85 : 2.02, 1, shot.left ? shot.pose : shot.otherPose,
                 shot.left ? shot.face : shot.otherFace, .4);
  return;
 }
 const wide = layout === 'wide';
 const size = wide ? 1.33 : evidence ? 1.65 : 1.78, ground = wide ? 1160 : evidence ? 1280 : 1385;
 if (shot.left) businessVisualPerson(shot.left, wide ? 135 : 158, ground, size, 1, shot.pose, shot.face, .4);
 if (shot.right) businessVisualPerson(shot.right, wide ? 595 : 609, ground, size, -1, shot.otherPose, shot.otherFace, 1.2);
 if (!shot.left && !shot.right) businessVisualPerson(main, 160, ground, size, 1, shot.pose, shot.face, .4);
}

function businessTemplateAmount(text) { return text; }

window.renderShot = (frame, index) => {
 if (film.directionPreset !== 'business') return businessTemplatePrevious(frame, index);
 const shot = film.shots[index];T = frame / 30;U = Math.max(0, T - shot.start);
 c.setTransform(1, 0, 0, 1, 0, 0);c.globalAlpha = 1;c.lineCap = c.lineJoin = 'round';
 c.fillStyle = '#7EC8E8';c.fillRect(0, 0, 720, 1280);
 const background = pictures.get(shot.place);
 if (background) {c.save();c.filter='saturate(1.14) contrast(1.03)';c.drawImage(background,0,0,720,1280);c.restore();}
 const layout = shot.focus || (shot.close ? 'object' : 'people');
 const progress = businessEase(U / .8);
 const left = film.cast[shot.left] || film.cast[Object.keys(film.cast)[0]];
 const right = film.cast[shot.right];
 if (layout === 'money') {
  c.fillStyle = '#09364D';c.fillRect(0, 0, 720, 1280);
  line(35, 1025, 685, 1025, '#79305F', 4);
  businessTemplateProp(shot, 360, 1075, 735);
 } else if (layout === 'phone') {
  businessTemplateProp(shot, 360, 1160, 706);
  businessVisualReach(790, 1225, 515 + 5 * Math.sin(T * 2), 986, left?.color || '#2465C5', false, .1);
 } else if (layout === 'hands') {
  businessTable(1080);
  businessTemplateProp(shot, 360, 1230, 730);
  const folded = shot.pose === 'fold' ? 80 * progress : 0;
  businessVisualReach(-70, 1140, 232 + 10 * progress, 886 + folded + Math.sin(T * 2) * 5,
                left?.color || '#2465C5', false, .2);
  businessVisualReach(790, 1160, 507 - 10 * progress, 920 + folded - Math.sin(T * 2) * 5,
                right?.color || left?.color || '#2465C5', false, -.25);
 } else if (layout === 'object') {
  businessTable(1095);businessTemplateProp(shot, 360, 1190, 740);
 } else {
  businessTemplateActors(shot, layout);
  if (layout !== 'wide') businessTable(1135);
  businessTemplateProp(shot, layout === 'wide' ? 393 : 346,
                       layout === 'wide' ? 1210 : 1340, layout === 'wide' ? 520 : 610);
 }
 if (shot.headline) {
  const rows=businessVisualLines(shot.headline,634,56);
  rows.forEach((text,i)=>businessVisualText(text,360,165+i*72,56,'#FFFFFF',644,/\d/.test(text)));
 }
 businessVisualCaption(shot.sub || shot.say,(shot.fact||shot.source)?1090:1210,layout==='hands'?38:40);
 if (shot.fact || shot.source) {
  rect(24, 1174, 672, 87, '#193C65ED', null, 0, 7);
  if (shot.fact) businessText(shot.fact, 360, 1200, 25, '#FFF1D2', 640);
  if (shot.source) businessText(shot.source, 360, 1237, 19, '#E0E8EE', 640);
 }
 return c.canvas.toDataURL('image/jpeg', .95).split(',')[1];
};

function businessVisualText(text,x,y,size=48,color='#FFFFFF',width=642,gold=false){
 if(!text)return;
 c.save();c.font='bold '+size+'px K';c.textAlign='center';c.textBaseline='middle';
 c.translate(x,y);c.scale(Math.min(1,width/Math.max(1,c.measureText(text).width)),1);
 c.lineJoin='round';c.lineWidth=gold?8:6;c.strokeStyle='#18213C';
 c.shadowColor='#02091DA0';c.shadowBlur=5;c.shadowOffsetY=5;c.strokeText(text,0,0);
 c.shadowBlur=0;c.shadowOffsetY=0;
 c.fillStyle=gold?vert(-size/2,size/2,'#FFF0A4','#FFD260','#E4A03C'):color;
 c.fillText(text,0,0);c.restore();
}
function businessVisualLines(text,width,size){
 c.save();c.font='bold '+size+'px K';
 const words=typeof Intl.Segmenter==='function'?[...new Intl.Segmenter('th',{granularity:'word'}).segment(text)].map(s=>s.segment):Array.from(text);
 const rows=[];let row='';
 for(const word of words){if(row&&!/^[!?.,ฯๆ”’]+$/.test(word)&&c.measureText(row+word).width>width){rows.push(row.trim());row=word}else row+=word}
 if(row.trim())rows.push(row.trim());c.restore();return rows;
}
function businessVisualCaption(text,y=1090,fontSize=43){
 let size=fontSize,rows=businessVisualLines(text,620,size);
 while(rows.length>2&&size>29){size-=2;rows=businessVisualLines(text,620,size)}
 const spacing=size*1.35,height=spacing*rows.length+14;
 c.save();c.font='bold '+size+'px K';const width=Math.min(666,34+Math.max(...rows.map(s=>c.measureText(s).width)));
 rect(360-width/2,y-height/2,width,height,'#101F2DEB',null,0,11);c.restore();
 rows.forEach((row,i)=>businessVisualText(row,360,y+(i-(rows.length-1)/2)*spacing,size,'#FFFFFF',width-24));
}
function businessVisualReach(fromX,fromY,toX,toY,shirt,glove=false,angle=0){
 const dx=toX-fromX,dy=toY-fromY,d=Math.max(1,Math.hypot(dx,dy)),nx=-dy/d,ny=dx/d;
 const cuffX=fromX+dx*.42,cuffY=fromY+dy*.42;
 path(`M${fromX+nx*53} ${fromY+ny*53}L${toX+nx*19} ${toY+ny*19}Q${toX+dx*.05} ${toY+dy*.05} ${toX-nx*19} ${toY-ny*19}L${fromX-nx*53} ${fromY-ny*53}Z`,grad(fromX,fromY,toX,toY,'#BD7956','#E9A77A','#FBC493'));
 path(`M${fromX+nx*54} ${fromY+ny*54}L${cuffX+nx*39} ${cuffY+ny*39}L${cuffX-nx*39} ${cuffY-ny*39}L${fromX-nx*54} ${fromY-ny*54}Z`,shirt);
 line(cuffX+nx*37,cuffY+ny*37,cuffX-nx*37,cuffY-ny*37,'#FFFFFF4A',3);
 push(toX,toY,2.9,Math.atan2(dy,dx)+Math.PI/2+angle);
 businessHand(0,-5,glove?'#F7D9AD':'#F1B989');pop();
}
function businessVisualPerson(id,x,ground,size,dir,pose,face,phase=0){
 const result=businessPerson(id,x,ground,size,dir,pose,face,phase),a=film.cast[id];if(!a)return result;
 const walking=pose==='walk',cycle=T*5.4+phase,step=walking?Math.sin(cycle):0;
 const enter=walking?62*(1-businessEase(U/.65)):0;
 const tilt=face==='sad'?-.035:pose==='think'?.025:walking?.018*Math.sin(cycle):0;
 push(x-dir*enter,ground+Math.abs(step)*2,size);c.scale(dir,1);
 push(0,-193,1,tilt);c.translate(0,193+Math.sin(T*1.6+phase)*.55);
 push(0,-446,1,pose==='think'?.04:Math.sin(T*.9+phase)*.006);
 const skin='#E9A77A',shade='#BE7956',light='#FBC493',female=a.role==='w';
 if(female){path('M-44-40Q-43-76 5-74Q55-71 51-26L45 43L-40 41Z',a.hair)}
 oval(-43,7,9,15,skin);oval(44,7,9,15,skin);
 path('M-44-34Q-34-65 7-62Q44-59 46-29L43 20Q33 49 9 53Q-19 50-36 28Z',grad(-44,-20,39,28,shade,skin,light));
 path('M-35-17Q-37 15-23 30Q-8 46 10 46',null,'#C3866033',5);
 path('M21-46Q37-38 37-18',null,'#FFD3A18C',3);
 if(female){
  path('M-44-23Q-53-64-4-71Q34-71 48-37L44-22Q12-45-3-50Q-18-29-44-23Z',a.hair);
  if(a.hat==='none')path('M-43-44Q-6-77 42-42',null,'#DB4E41',7);
 }else{
  path('M-44-25Q-47-63-9-71Q27-76 47-44L44-28Q15-52-4-45Q-25-29-44-25Z',a.hair);
  path('M-29-47Q-6-65 18-57',null,'#FFFFFF18',3);
 }
 if(a.hat==='cap'){
  path('M-46-41Q-45-83-3-84Q39-81 43-46L44-34L-46-34Z',grad(-44,-76,39,-28,a.shadow,a.color,a.color));
  path('M-46-42Q-7-45 52-36L68-27Q17-19-48-29Z',a.shadow);
  path('M-31-64Q-15-80 9-75',null,'#FFFFFF35',3);
 }
 const blink=((T+phase*.7)%4.7)<.12;
 for(const ex of [-17,21]){
  const brow=face==='shock'?-18:face==='sad'?-7:-13;
  path(`M${ex-8} ${brow+3}q8-5 17 0`,null,a.hair,3.3);
  if(blink)path(`M${ex-5} 3q5 5 11 0`,null,'#49352C',2.3);
  else{oval(ex,4,4.1,face==='shock'?7.7:6.2,'#3A2C29');oval(ex-1,2,1,1.4,'#FFF2D9')}
 }
 oval(-30,22,10,4,'#D7755A22');oval(32,22,11,4,'#D7755A22');
 path('M4 4l-2 14q6 5 13 0',null,'#B77452',2);path('M4 4l-2 11',null,'#FDD1A0',2);
 const level=film.levels[Math.round(T*30)]||0;
 push(11,34,.8);c.translate(-11,-34);
 if(face==='shock')oval(11,35,6,9,'#8A433A');
 else if(face==='sad')path('M-5 37q15-12 30 0',null,'#9E5847',2.8);
 else{
  path(`M-9 29Q9 38 32 26Q23 ${45+level*9} 8 44Q-3 42-9 29Z`,'#9C4F41');
  path('M-5 30Q10 35 28 28L23 34Q9 38-2 34Z','#FFF5DF');
  path('M4 41Q11 37 20 40',null,'#D77D6E',2);
 }
 pop();pop();pop();pop();return result;
}
function businessVisualOpening(shot){
 rect(0,0,720,1280,vert(0,1280,'#10102B','#1D2048','#244361'));
 const glow=c.createRadialGradient(376,780,20,376,780,435);
 glow.addColorStop(0,'#FFE49ACF');glow.addColorStop(.46,'#D0A44A70');glow.addColorStop(1,'#F4C45200');
 rect(0,340,720,940,glow);oval(362,1210,290,34,'#050C2490');
 const main=shot.left||shot.right||Object.keys(film.cast)[0];
 businessVisualPerson(main,450,1290,1.7,1,shot.left?shot.pose:shot.otherPose,shot.left?shot.face:shot.otherFace,.4);
 businessTemplateProp(shot,225,1050,440);
 const amounts=[...(shot.headline||'').matchAll(/[-−]?\d[\d,]*(?:\.\d+)?/g)];
 const only=amounts.length===1?amounts[0]:null;
 const suffix=only?shot.headline.slice(only.index+only[0].length):'';
 const unit=suffix.match(/^\s*(?:(?:ล้าน|แสน|หมื่น|พัน|ร้อย)\s*)?บาท/);
 const amount=unit?only:null;
 const title=amount?(shot.headline.slice(0,amount.index)+suffix.slice(unit[0].length)).trim():shot.headline;
 const label=title||shot.sub||shot.say,rows=businessVisualLines(label,632,57);
 rows.forEach((line,i)=>businessVisualText(line,360,152+i*78,57));
 if(amount){
  const y=183+rows.length*78;
  businessVisualText(businessTemplateAmount(amount[0]),360,y,111,'#FFD466',646,true);
  businessVisualText(unit[0].trim(),360,y+86,42,'#FFD976',600,true);
 }
 const caption=shot.sub||shot.say;
 const normalized=text=>(text||'').replace(/[\s!?ฯๆ]/g,'');
 if(normalized(caption)!==normalized(shot.headline))businessVisualCaption(caption,1093);
 if(shot.fact||shot.source){
  rect(23,1168,674,94,'#091632EE',null,0,10);
  businessVisualText(shot.fact,360,1195,25,'#FFF4D4',642);
  businessVisualText(shot.source,360,1234,19,'#D9E6F1',642);
 }
}
const businessVisualPrevious=window.renderShot;
window.renderShot=(frame,index)=>{
 if(film.directionPreset!=='business'||index!==0)return businessVisualPrevious(frame,index);
 const shot=film.shots[index];T=frame/30;U=Math.max(0,T-shot.start);
 c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.lineCap=c.lineJoin='round';
 businessVisualOpening(shot);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
};
