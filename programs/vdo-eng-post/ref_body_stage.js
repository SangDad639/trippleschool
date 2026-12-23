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
const lightCanvas=document.createElement('canvas')
lightCanvas.width=lightCanvas.height=400
const lightContext=lightCanvas.getContext('2d')
function figurePath(d,fill){path(d,fill,white,9);path(d,null,ink,3)}
function anatomyPerson(){
 // A clothed adult teaching figure, independent of the mechanism's actor layer.
 figurePath('M244 584Q212 598 194 657L174 858Q163 936 193 986Q207 1007 225 985L244 817L273 670Z','#E9B58E')
 figurePath('M476 584Q508 598 526 657L546 858Q557 936 527 986Q513 1007 495 985L476 817L447 670Z','#E9B58E')
 figurePath('M331 512H389V596Q360 626 331 596Z','#E5AD84')
 path('M331 516H389V552Q360 575 331 550Z','#B67C65')
 const shirt=vert(570,1050,'#66B8C4','#39889E','#24596F')
 figurePath('M249 576L329 562Q360 600 391 562L471 576Q510 611 525 691L469 716L489 1034Q360 1065 231 1034L251 716L195 691Q210 610 249 576Z',shirt)
 path('M251 716L266 669L264 1028L238 1033Z','#23566B77')
 path('M469 716L454 669L456 1028L482 1033Z','#183D5D70')
 path('M324 566Q360 610 396 566',null,'#D9F0EB',9)
 path('M231 624L252 596M468 596L490 624',null,'#A6DAD8',5)
 oval(275,435,14,24,'#E7B68F',white,7);oval(445,435,14,24,'#E7B68F',white,7)
 const skin=vert(328,542,'#F8D7B5','#E8B18A')
 oval(360,429,84,108,skin,white,8)
 path('M282 404Q259 333 304 315Q320 286 357 305Q416 278 442 333Q462 369 439 407L424 372Q371 391 335 354Q322 384 285 389Z','#21384F',white,8)
 path('M300 342Q344 308 389 326',null,'#53697C',7)
 path('M309 421Q328 409 344 418M376 418Q393 411 410 426',null,'#6E4A3E',4)
 oval(328,439,12,9,white,ink,1.5);oval(392,439,12,9,white,ink,1.5)
 oval(331,439,4.5,6,ink);oval(389,439,4.5,6,ink)
 path('M361 440L355 461Q361 466 367 460',null,'#B67D63',3)
 path('M343 480Q360 491 378 478',null,'#865342',3.5)
 path('M315 497Q360 529 405 497',null,'#D59B7B66',4)
}
function organWindow(shot,region,t){
 const location=({head:[360,376,128,94,88],chest:[360,714,270,226,217],abdomen:[360,866,270,216,207]})[region]
 const [x,y,w,h,size]=location,picture=pictures.get(shot.prop)
 if(!picture)throw new Error('Missing anatomy icon: '+shot.prop)
 const pane=new Path2D();pane.roundRect(x-w/2,y-h/2,w,h,region==='head'?20:33)
 push();c.shadowColor='#90DDD6a0';c.shadowBlur=18
 c.fillStyle=vert(y-h/2,y+h/2,'#D6EFEBed','#78B3BCdb');c.fill(pane)
 c.shadowBlur=0;c.strokeStyle=white;c.lineWidth=4;c.stroke(pane)
 c.clip(pane)
 c.drawImage(picture,x-size/2,y-size/2,size,size)
 lightContext.clearRect(0,0,400,400)
 lightContext.globalCompositeOperation='source-over';lightContext.drawImage(picture,0,0,400,400)
 lightContext.globalCompositeOperation='source-in'
 const shine=lightContext.createLinearGradient(20+sin(t*.6)*22,0,355,400)
 shine.addColorStop(0,'#FFF2CCa0');shine.addColorStop(.4,'#FFFFFF08');shine.addColorStop(1,'#07152E65')
 lightContext.fillStyle=shine;lightContext.fillRect(0,0,400,400)
 lightContext.globalCompositeOperation='source-over'
 c.globalAlpha=.45;c.drawImage(lightCanvas,x-size/2,y-size/2,size,size)
 pop()
}
function anatomyScene(shot,t){
 const region=shot.focus.slice('hook_'.length)
 const labels=shot.fact.split('|').map(x=>x.trim())
 const mainLabel=labels[shot.left?1:0]
 if(shot.left){icon(shot.left,100,region==='head'?927:665,142);write(labels[0],100,region==='head'?1023:767,24,white,175)}
 if(shot.right){icon(shot.right,620,region==='head'?927:665,142);write(labels[labels.length-1],620,region==='head'?1023:767,24,white,175)}
 push()
 const crop=new Path2D();crop.rect(0,318,720,766);c.clip(crop)
 if(region==='head'){c.translate(360,670);c.scale(1.65,1.65);c.translate(-360,-430)}
 else c.translate(0,20+sin(t*.9)*2)
 anatomyPerson();organWindow(shot,region,t)
 pop()
 c.font='31px K';const width=Math.min(610,c.measureText(mainLabel).width+44)
 rect((720-width)/2,1010,width,59,'#0B253Ddf','#A9DEDB77',1,17)
 write(mainLabel,360,1039,31,white,width-28)
}
function opening(shot,t){
 rect(0,0,720,1280,vert(0,1280,'#07152E','#102F47','#153F4C'))
 const bloom=c.createRadialGradient(350,660,45,350,660,590)
 bloom.addColorStop(0,'#43C6B54d');bloom.addColorStop(.55,'#187B892c');bloom.addColorStop(1,'#143F4C00')
 rect(0,0,720,1280,bloom)
 const warmth=c.createRadialGradient(610,120,0,610,120,560)
 warmth.addColorStop(0,'#F6D99A26');warmth.addColorStop(1,'#F6D99A00')
 rect(0,0,720,1280,warmth)
 path('M-80 0H115L720 1040V1280Z','#7CE8D208')
 push();c.globalAlpha=.035
 for(let x=0;x<720;x+=60)line(x,0,x,1280,white,1)
 for(let y=0;y<1280;y+=60)line(0,y,720,y,white,1)
 pop()
 const heading=shot.headline||'',cue=heading.search(/ทำไม|ไปไหน|มาจากไหน|ใคร|อยู่ไหน/)
 let lines=cue>2?[heading.slice(0,cue).trim(),heading.slice(cue).trim()]:[heading]
 if(lines.length===1&&heading.length>22&&heading.includes(' ')){
  const spaces=[...heading.matchAll(/ /g)].map(m=>m.index)
  const split=spaces.reduce((a,b)=>Math.abs(b-heading.length/2)<Math.abs(a-heading.length/2)?b:a)
  lines=[heading.slice(0,split).trim(),heading.slice(split+1).trim()]
 }
 line(319,91,401,91,'#C8A96A',4)
 if(lines.length===2){
  write(lines[0],360,169,58,white,646)
  write(lines[1],360,267,78,gold,660)
 }else if(heading)write(heading,360,221,76,gold,660)
 anatomyScene(shot,t)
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
 if(shot.focus.startsWith('hook_'))opening(shot,t)
 else{
  background()
  const heading=shot.headline||''
  if(heading)write(heading,360,183,heading.length>26?45:58,gold,650)
  pictureScene(shot,t,local)
 }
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
