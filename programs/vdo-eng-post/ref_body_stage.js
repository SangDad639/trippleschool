// Reusable mechanism diagrams. The plan supplies every icon, label and connection.
;(()=>{
const priorPrepare=window.prepare,priorRender=window.renderShot
let bodyData
const ink='#172A3D',white='#FFFDF3',gold='#F5D268',cyan='#8ED1D2'
window.prepare=async data=>{await priorPrepare(data);bodyData=data}
const write=(text,x,y,size=36,col=white,max=650)=>txt(text,x,y,size,max,col)
function background(){
 rect(0,0,720,1280,vert(0,1280,'#326B7E','#16354F'))
 push();c.globalAlpha=.08
 for(let x=0;x<720;x+=48)line(x,0,x,1280,white,1)
 for(let y=0;y<1280;y+=48)line(0,y,720,y,white,1)
 pop()
 const shade=c.createRadialGradient(360,630,150,360,630,850)
 shade.addColorStop(0,'#10203000');shade.addColorStop(1,'#081C3775')
 rect(0,0,720,1280,shade)
}
function icon(id,x,y,size=270,alpha=1,angle=0){
 const picture=pictures.get(id)
 if(!picture)throw new Error('Missing mechanism icon: '+id)
 push(x,y,1,angle);c.globalAlpha*=alpha
 c.shadowColor='#07192F90';c.shadowBlur=12;c.shadowOffsetY=8
 c.drawImage(picture,-size/2,-size/2,size,size)
 pop()
}
function arrangement(shot){
 const ids=[shot.left,shot.prop,shot.right].filter(Boolean)
 const labels=shot.fact.split('|').map(x=>x.trim())
 const positions=shot.focus==='factors'?
  ids.map((_,i)=>[360+(i-(ids.length-1)/2)*215,645,ids.length===1?330:190]):
  ids.length===1?[[360,650,350]]:ids.length===2?[[205,485,255],[515,855,255]]:
  [[170,405,205],[360,665,245],[555,920,205]]
 return ids.map((id,i)=>({id,label:labels[i],x:positions[i][0],y:positions[i][1],size:positions[i][2]}))
}
function edge(a,b,t,blocked,col){
 const dx=b.x-a.x,dy=b.y-a.y,distance=Math.hypot(dx,dy),ux=dx/distance,uy=dy/distance
 const start=[a.x+ux*a.size*.45,a.y+uy*a.size*.45]
 const end=[b.x-ux*b.size*.45,b.y-uy*b.size*.45]
 line(...start,...end,white,14);line(...start,...end,ink,6)
 const ax=end[0]-ux*16,ay=end[1]-uy*16
 path(`M${ax-uy*12} ${ay+ux*12}L${end[0]} ${end[1]}L${ax+uy*12} ${ay-ux*12}`,null,col,5)
 for(let i=0;i<4;i++){
  let k=(t*.46+i/4)%1
  if(blocked)k*=.43
  oval(lerp(start[0],end[0],k),lerp(start[1],end[1],k),7,7,col,white,2)
 }
 if(blocked){
  const x=lerp(start[0],end[0],.5),y=lerp(start[1],end[1],.5)
  line(x-uy*22,y+ux*22,x+uy*22,y-ux*22,'#F28B76',10)
 }
}
function nodeLabel(node){
 // Labels sit beside the diagonal route, leaving particles and arrows visible.
 const three=node.size<=245
 const side=three?(node.x<280?1:node.x>480?-1:1):0
 const x=side?node.x+side*(node.size*.57+75):node.x
 const y=side?node.y:node.y+node.size*.61
 write(node.label,x,y,three?28:33,white,side?190:300)
}
function pictureScene(shot,t,local){
 const nodes=arrangement(shot)
 if(shot.focus==='change'){
  const k=smooth(.15,1.05,local)
  icon(shot.left,360,650,355,1-k)
  icon(shot.prop,360,650,355,k)
  write(k<.5?nodes[0].label:nodes[1].label,360,912,39,gold,640)
 }else if(shot.focus==='split'){
  const k=smooth(.15,1.15,local)
  icon(shot.prop,360,650,320*(1-k),1-k)
  for(let i=0;i<8;i++){
   const a=i*PI/4,r=170*k
   icon(shot.right,360+cos(a)*r,650+sin(a)*r,90*k,k)
  }
  write(nodes[0].label+' → '+nodes[1].label,360,1002,36,gold,650)
 }else{
  const connected=['flow','blocked','recap'].includes(shot.focus)
  const color=({diagram_blue:cyan,diagram_green:'#A8D965',diagram_purple:'#B2A8E2'})[shot.place]||gold
  if(connected)for(let i=0;i<nodes.length-1;i++)edge(nodes[i],nodes[i+1],t,shot.focus==='blocked',color)
  nodes.forEach(node=>{
   const pulse=['hook','object'].includes(shot.focus)?1+.016*sin(t*2):1
   icon(node.id,node.x,node.y,node.size*pulse)
   if(shot.focus==='factors')write(node.label,node.x,node.y+node.size*.70,30,white,205)
   else nodeLabel(node)
  })
 }
}
window.renderShot=(frame,index)=>{
 if(bodyData?.referenceStyle!=='body-infographic')return priorRender(frame,index)
 const shot=bodyData.shots[index],t=frame/30,local=Math.max(0,t-shot.start)
 c.lineCap=c.lineJoin='round';c.globalAlpha=1;c.filter='none'
 background()
 const heading=shot.headline||''
 if(heading)write(heading,360,183,heading.length>26?45:58,gold,650)
 pictureScene(shot,t,local)
 const caption=shot.sub||shot.say
 c.font='43px K';const width=Math.min(660,c.measureText(caption).width+40)
 rect((720-width)/2,1104,width,88,'#102332e0',null,0,13)
 write(caption,360,1146,caption.length>27?35:43,white,width-28)
 if(shot.source){
  const host=shot.source.slice(8).split(/[/?#]/,1)[0].replace(/^www\./,'')
  write('ที่มา: '+host,360,1235,17,'#E1E8E3',670)
 }
 push();c.globalAlpha=.022;c.drawImage(texture,0,0);pop()
 return c.canvas.toDataURL('image/jpeg',.95).split(',')[1]
}
})()
