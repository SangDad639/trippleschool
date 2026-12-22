// Shared legend preset: use the approved staging when available, or the new story's assets.
const legendRecordedRender=window.renderShot;
function legendAction(shot,right=false){
 const pose=right?shot.otherPose:shot.pose;
 if(shot.focus==='pull')return 'pull';
 if(shot.focus==='ceremony'||pose==='fold')return 'ceremony';
 if(pose==='walk'||shot.focus==='walk')return 'walk';
 if(pose==='shrug')return 'shrug';
 if(pose==='wow'||(right?shot.otherFace:shot.face)==='shock')return 'shock';
 if(pose==='point'||pose==='give'||pose==='wave'||shot.focus==='point')return 'point';
 return 'look';
}
function legendPaint(frame,index,caption=true){
 const shot=film.shots[index];T=frame/30;U=Math.max(0,T-shot.start);
 const end=film.shots[index+1]?.start??shot.start+3,p=motionEase(U/Math.max(.3,end-shot.start));
 const close=shot.close||shot.view==='close',zoom=close?1.13+.08*p:1.025+.035*p;
 c.fillStyle='#CABF9E';c.fillRect(0,0,720,1280);c.lineCap=c.lineJoin='round';
 push(360,640,zoom);c.translate(-360,close?-700:-640);
 const camera=Math.sin(T*.35)*3;
 motionPlane(shot.place,-camera,0);
 motionPlane(shot.place+'_mid',-camera*1.8+Math.sin(T*.8)*1.3,0);
 const image=pictures.get(shot.prop);
 if(image){
  const size=close?475:430,base=1020;
  oval(360,base+1,size*.38,12,'#403A3028');
  c.save();if(shot.focus==='reveal')c.globalAlpha=motionEase(U/.35);
  c.drawImage(image,360-size/2,base-size*.94,size,size);c.restore();
 }
 let scene=index;while(scene>0&&film.shots[scene-1].place===shot.place)scene--;
 const arrival=motionEase(Math.max(0,T-film.shots[scene].start)/1.4);
 function actor(id,right){
  if(!id)return null;
  const action=legendAction(shot,right),x=right?600:120;
  const walking=action==='walk',position=walking?motionMix(right?790:-70,x,arrival):x;
  return motionPerson(id,position,1120,1.23,right?-1:1,action,360,U);
 }
 const left=actor(shot.left,false),right=actor(shot.right,true);
 if(shot.focus==='pull'&&image){
  const target={x:320,y:985};
  riverRope(right||left,target,false,.6+.3*Math.sin(T*3));
  if(left&&right)riverRope(left,{x:right.x,y:right.y},false,.6);
 }
 motionPlane(shot.place+'_front',-camera*3+Math.sin(T*.9)*1.8,0);
 pop();
 const shade=c.createRadialGradient(360,650,350,360,650,870);
 shade.addColorStop(0,'#293B2600');shade.addColorStop(1,'#293B2630');rect(0,0,720,1280,shade);
 if(shot.headline)txt(shot.headline,360,170,29,610,'#F8EBC6');
 if(shot.fact)txt(shot.fact,360,1070,24,630,'#FFFEED');
 if(shot.source)txt(shot.source,360,1110,17,640,'#EFE8D0');
 if(caption){const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED')}
 push();c.globalAlpha=.038;c.drawImage(texture,0,0);pop();
}
function legendRender(frame,index){
 const shot=film.shots[index],previous=film.shots[index-1],u=Math.max(0,frame/30-shot.start);
 if(previous&&previous.place!==shot.place&&u<.45){
  legendPaint(frame,index-1,false);motionBufferContext.drawImage(c.canvas,0,0);
  legendPaint(frame,index,false);c.save();c.globalAlpha=1-motionEase(u/.45);c.drawImage(motionBuffer,0,0);c.restore();
  const sub=shot.sub||shot.say;txt(sub,360,972,sub.length>29?34:38,635,'#FFFEED');
 }else legendPaint(frame,index);
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1];
}
window.renderShot=(frame,index)=>{
 if(film.directionPreset!=='legend')return legendRecordedRender(frame,index);
 if((pictures.has('sothonbuddha')&&pictures.has('river_bank'))||
    (pictures.has('sothorn')&&pictures.has('river'))||
    (pictures.has('forest_mid')&&pictures.has('jadebuddha')))return legendRecordedRender(frame,index);
 return legendRender(frame,index);
};
