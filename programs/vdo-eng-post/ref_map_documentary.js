/* Offline photo documentary. All camera positions and cuts come from the episode's pins and speech. */
(() => {
'use strict'
const c=document.querySelector('#art'), g=c.getContext('2d')
const white='#fffdf5',orange='#ff8d3e',ink='#171716'
const clamp=x=>Math.min(1,Math.max(0,x)), mix=(a,b,t)=>a+(b-a)*t
const ease=x=>clamp(x)**2*(3-2*clamp(x))
const ramp=(a,b,t)=>ease((t-a)/(b-a))
const win=(a,b,t,l=.22)=>ramp(a,a+l,t)*ramp(b,b-l,t)
const merc=y=>Math.asinh(Math.tan(y*Math.PI/180))

const pins=Object.create(null), photos=Object.create(null), stops=Object.create(null)
const zones=[],road=[],legs=[]
let data,terrain,backing,course,view,routeLength,hero,wideView,highlights
const limit=(v,lo,hi)=>Math.max(lo,Math.min(hi,v))
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1])
const tween=(a,b,t)=>a.map((v,i)=>mix(v,b[i],t))
function point([x,y]){
 const [w,s,e,n]=data.map.bounds
 return [(x-w)/(e-w)*terrain.width,(merc(n)-merc(y))/(merc(n)-merc(s))*terrain.height]
}
async function img(uri){
 if(!/^data:image\/(jpeg|png);base64,/.test(uri))throw Error('Invalid offline map image')
 const im=new Image()
 im.src=uri
 await im.decode()
 return im
}
function path(pts){
 const line=new Path2D()
 pts.forEach(([x,y])=>line.lineTo(x,y))
 return line
}

window.prepare=async d=>{
 data=d
 for(const [name,body] of [['K',d.font],['Small',d.small]]){
  document.fonts.add(await new FontFace(name,'url(data:font/ttf;base64,'+body+')').load())
 }
 const image=await img(d.background)
 terrain=new OffscreenCanvas(image.width,image.height)
 const bg=terrain.getContext('2d')
 bg.filter='saturate(1.27) contrast(1.08) brightness(1.06)'
 bg.drawImage(image,0,0)
 backing=new OffscreenCanvas(720,1280)
 const fill=backing.getContext('2d')
 fill.filter='blur(18px) brightness(.78)'
 fill.drawImage(terrain,-42,-42,804,1364)
 for(const [k,p] of Object.entries(d.map.pins)){
  pins[k]=point([p.lon,p.lat])
  if(Object.hasOwn(d.photos,k)){
   const row=d.photos[k]
   photos[k]=await img(row.image)
   const views=[{im:photos[k],credit:row.credit}]
   for(const a of row.angles||[])views.push({im:await img(a.image),credit:a.credit})
   angles.set(k,views)
  }
 }
 for(const shot of d.shots)if(shot.focus&&!pins[shot.focus])throw Error('Unknown map focus')
 const colors=['#2cb8b4','#d6974d','#ba80c5','#61b755','#a895e2','#f38560']
 for(const rings of d.zones){
  const poly=new Path2D()
  for(const ring of rings)poly.addPath(path(ring.map(point)))
  zones.push([poly,colors[zones.length%colors.length]])
 }
 let prev,len=0
 for(const coord of d.map.route){
  const pt=point(coord)
  if(prev)len+=dist(pt,prev)
  road.push([...pt,len]);prev=pt
 }
 routeLength=len;course=path(road)
 for(const [k,pt] of Object.entries(pins)){
  stops[k]=road.reduce((a,b)=>dist(pt,a)<dist(pt,b)?a:b)[2]/(len||1)
 }
 const order=Object.keys(photos).sort((a,b)=>stops[a]-stops[b])
 hero=d.hero||order.find(k=>d.map.pins[k].kind!=='town')||order[0]
 highlights=order.length<=3?order:[order[1],order[Math.floor(order.length/2)],order.at(-1)]
 const xs=Object.values(pins).map(p=>p[0]),ys=Object.values(pins).map(p=>p[1])
 const xr=Math.max(...xs)-Math.min(...xs),yr=Math.max(...ys)-Math.min(...ys)
 const z=Math.min(544/Math.max(xr,1),480/Math.max(yr,1),2.4*720/terrain.width)
 wideView=[Math.min(...xs)+xr/2,Math.min(...ys)+yr/2+72/z,z,.86]
 // First mentions along the road define the approach to each destination.
 // Repeated mentions in a recap must not send the car back to the start.
 let last=0,previous=0
 d.shots.forEach((shot,i)=>{
  const target=stops[shot.focus]||0
  if(target<=last)return
  const approach=order.length===2 && i-previous>=6?4:i-previous>=5?2:1
  const start=Math.max(previous,i-approach)
  if(i>start)legs.push({start,end:i,from:last,to:target})
  last=target;previous=i+1
 })
 sequenceCuts()
}
function save(a,fn){
 if(a<=0)return
 g.save();g.globalAlpha*=a;fn();g.restore()
}
function rect(x,y,w,h,r,fill){
 g.fillStyle=fill;g.beginPath();g.roundRect(x,y,w,h,r);g.fill()
}
function dot(x,y,r,col){
 g.fillStyle=col;g.beginPath();g.arc(x,y,r,0,2*Math.PI);g.fill()
}
function line(pts,col,w){
 g.lineJoin='round';g.lineCap='round';g.strokeStyle=col;g.lineWidth=w;g.stroke(path(pts))
}
function type(v,x,y,size,col=white,border=6,width=660){
 g.font=size+(size<20?'px Small':'px K');g.textAlign='center';g.textBaseline='middle';g.lineJoin='round'
 if(border){
   g.strokeStyle='rgba(0,0,0,.43)';g.lineWidth=border+2;g.strokeText(v,x,y+3,width)
   g.strokeStyle=ink;g.lineWidth=border;g.strokeText(v,x,y,width)
 }
 g.fillStyle=col;g.fillText(v,x,y,width)
}
function tag(v,x,y,size=22,fill='#161a1af2',color=white,maxWidth=270){
 v=fit(v,size,maxWidth);const w=g.measureText(v).width+size*.93,h=size*1.48
 if(x!==0)x=limit(x,w/2+20,700-w/2)
 rect(x-w/2,y-h/2+3,w,h,10,'#10151377')
 rect(x-w/2,y-h/2,w,h,10,fill)
 type(v,x,y+1,size,color,0)
}
function along(f){
 const s=clamp(f)*routeLength
 let j=1
 while(j<road.length-1 && road[j][2]<s)j++
 const a=road[j-1],b=road[j]
 return tween(a,b,(s-a[2])/(b[2]-a[2]||1))
}
function transform([x,y]){
 const [a,b,z,k]=view
 return [360+(x-a)*z,640+(y-b)*z*k]
}

function map(f,wide,moving){
 const [x,y,z,h]=view
 g.drawImage(backing,0,0)
 save(1,()=>{
  g.translate(360,640);g.scale(z,z*h);g.translate(-x,-y)
  g.drawImage(terrain,0,0)
  for(const [poly,col] of zones){
   save(.105+wide*.22,()=>{g.fillStyle=col;g.fill(poly,'evenodd')})
   g.strokeStyle='rgba(255,250,221,'+(.49+.43*wide)+')';g.lineWidth=1.65/z;g.stroke(poly)
  }
  const trace=(width,col)=>{g.lineWidth=width/z;g.strokeStyle=col;g.stroke(course)}
  g.lineJoin='round';g.lineCap='round'
  trace(8,'#2e220ea0');trace(3.8,'#ffedaa')
  g.setLineDash([Math.max(.01,f*routeLength),routeLength+10])
  if(f>0){trace(11,'#ffa83c6b');trace(7.3,'#ff8e27');trace(3,'#fff7be')}
 })
 const haze=g.createLinearGradient(0,0,0,1280)
 haze.addColorStop(0,'rgba(199,222,209,'+(.12+(.95-h)*1.4)+')')
 haze.addColorStop(.30,'#51715608');haze.addColorStop(.6,'#00000000')
 haze.addColorStop(.72,'#0a100c42');haze.addColorStop(1,'#0e160b12')
 g.fillStyle=haze;g.fillRect(0,0,720,1280)
 if(f>0&&f<1){
  const a=moving
  save(a,()=>{
   const [u,v]=transform(along(f)),p=along(f-.022),q=along(f+.022)
   g.translate(u,v);g.rotate(Math.atan2((q[1]-p[1])*h,q[0]-p[0]))
   dot(0,0,32,'#ffef9744')
   rect(-25,-15,50,30,10,white);rect(-22,-12,44,24,7,'#e53c24')
   rect(-12,-10,25,20,5,'#152834');rect(-8,-9,14,18,3,'#ff674b')
   for(const y of [-8,5])rect(17,y,5,4,2,'#fff6b2')
  })
 }
}

function photo(id,x,y,w,h,angle,hex,zoom=1){
 const im=photos[id]
 save(1,()=>{
  g.translate(x,y);g.rotate(angle)
  const shape=new Path2D()
  if(hex){
   for(let i=0;i<6;i++)shape.lineTo(Math.sin(i*Math.PI/3)*w/1.732,-Math.cos(i*Math.PI/3)*h/2)
   shape.closePath()
  }else shape.roundRect(-w/2,-h/2,w,h,4)
  g.shadowColor='#0d150edd';g.shadowBlur=15;g.shadowOffsetY=9
  g.fillStyle=white;g.fill(shape);g.shadowColor='transparent'
  g.strokeStyle=white;g.lineWidth=hex?10:12;g.lineJoin='round';g.stroke(shape)
  g.clip(shape)
  const s=Math.max(w/im.width,h/im.height)*zoom,iw=im.width*s,ih=im.height*s
  g.drawImage(im,-w/2-(iw-w)*(data.map.pins[id].kind==='pagoda'?.34:.5),-ih/2,iw,ih)
 })
}
function pin(id,t){
 const [x,y]=transform(pins[id])
 const u=(t*1.12)%1
 save(1-u,()=>dot(x,y,15+u*34,'#ffdd9c9c'))
 dot(x,y,14,white);dot(x,y,10,'#ea4024');dot(x,y,4,white)
}

function accent(v,word,x,y,s,w=626){
 type(v,x,y,s,white,8,w)
 const i=v.indexOf(word)
 if(i<0)return
 const measure=txt=>g.measureText(txt).width
 const full=measure(v),m=Math.min(w/full,1)
 save(1,()=>{
  const left=x-m*full/2+m*measure(v.slice(0,i))
  g.beginPath();g.rect(left-1,y-s,measure(word)*m+2,s*2);g.clip()
  type(v,x,y,s,orange,0,w)
 })
}
function logo(){
 dot(73,118,39,'#101a1db0');dot(73,116,36,white);dot(73,116,33,'#133932')
 dot(82,106,10,'#ff9942')
 g.fillStyle='#98cda5';g.fill(path([[46,125],[65,98],[73,110],[78,104],[98,125]]))
 g.fillStyle='#f3f5dd';g.fill(path([[55,112],[65,98],[72,109],[64,106]]))
 line([[58,132],[83,132],[70,138]],'#fbbd6e',3)
}


const words=new Intl.Segmenter('th',{granularity:'word'})
const letters=new Intl.Segmenter('th',{granularity:'grapheme'})
function fit(value,size,width){
 g.font=size+'px K'
 if(g.measureText(value).width<=width)return value
 const chars=Array.from(letters.segment(value),c=>c.segment)
 while(chars.length&&g.measureText(chars.join('')+'…').width>width)chars.pop()
 return chars.join('')+'…'
}
function split(value){
 if(value.length<=12)return [value]
 const tokens=Array.from(words.segment(value))
 const protectedWords=Object.keys(pins).flatMap(k=>displayName(k).split(' ')).concat(['พระมหาธาตุ','ยอดดอย','อินทนนท์','ระดับทะเล','ตรงไหน'])
 const cuts=tokens.map(s=>s.index).filter(i=>i>3&&i<value.length-3&&!protectedWords.some(word=>{
  const pos=value.indexOf(word)
  return pos>=0&&pos<i&&i<pos+word.length
 }))
 const cost=i=>Math.abs(i-value.length/2)-(/\s/.test(value.slice(i-1,i+1))?6:0)
 const i=cuts.sort((a,b)=>cost(a)-cost(b))[0]
 return i?[value.slice(0,i).trim(),value.slice(i).trim()]:[value]
}
function displayName(k){
 return data.map.pins[k].label.split(' · ').at(-1)
}
function elevation(k){
 const n=data.map.pins[k].elevation
 return Number.isFinite(n)?n.toLocaleString('en-US')+' ม.':''
}
function overview(t,focus){
 const occupied=[]
 const order=Object.keys(pins).sort((a,b)=>Number(b===focus)-Number(a===focus))
 for(const k of order){
  const [x,y]=transform(pins[k])
  if(x<15||x>705||y<300||y>816)continue
  pin(k,t)
  const v=fit(data.map.pins[k].label.split(' · ')[0],21,176)
  const w=g.measureText(v).width+24
  for(const [dx,dy] of [[0,-41],[0,42],[w/2+24,0],[-w/2-24,0]]){
   const u=limit(x+dx,22+w/2,698-w/2),b=y+dy
   if(b<314||b>793||occupied.some(([a,c,r])=>Math.abs(u-a)<(w+r)/2&&Math.abs(b-c)<39))continue
   occupied.push([u,b,w]);tag(v,u,b,21,k===focus?'#ca511e':ink);break
  }
 }
}
function gallery(progress,compare){
 highlights.forEach((id,i)=>{
  const offset=i-(highlights.length-1)/2
  const a=ramp(i*.055,i*.055+.14,progress)
  const pop=win(i/highlights.length,(i+1)/highlights.length,progress,.10)
  save(a,()=>{
   g.translate(360+offset*202,530+Math.abs(offset)*25+(1-a)*65-pop*15)
   g.scale(1+pop*.065,1+pop*.065)
   photo(id,0,0,179,219,offset*.08,false,1.02+.06*progress)
   tag(fit(displayName(id),21,158),0,117,21,pop>.5?orange:ink)
   if(compare&&elevation(id))tag(elevation(id),0,166,24,'#fff8e7','#ae4115')
  })
 })
}
function locationCard(id,t,progress,opening){
 const [x,y]=transform(pins[id])
 const py=opening?604:548+6*Math.sin(t*1.6)
 if(x<25||x>314||y<320||y>750)return
 line([[x,y],[x+66,y-55],[460,py]],'#15251ab0',6)
 line([[x,y],[x+66,y-55],[460,py]],white,3)
 pin(id,t)
 if(opening){
  tag(fit(displayName(id),22,230),x,y+42,22)
  photo(id,477,617,334,226,.055-progress*.05,false,1.04+progress*.09)
  tag(fit(data.heading||data.map.title,23,248),477,752,23,'#ea722e')
 }else{
  photo(id,481,py,274,308,0,true,1+progress*.1)
  tag(displayName(id),481,py+161,23)
  if(elevation(id))tag(elevation(id),481,py-191,27,'#fff9ef','#bd491a')
 }
}
// A photo beat can span several narration lines. Keep the camera moving
// across subtitle boundaries instead of snapping back at each new phrase.
const angles=new Map(), cutAt=[]
function sequenceCuts(){
 const shots=data.shots
 for(const cut of data.cutaways||[]){
  for(let i=cut.start;i<cut.end;i++)cutAt[i]=cut
 }
 if(data.referenceEdit){
  // Keep the source's loop even when a repaired cut list spans the last shot.
  cutAt[0]=cutAt[shots.length-1]=undefined
  return
 }
 if(data.cutaways?.length)return
 // Older projects only have one photo per pin. Vary the scale on long stays
 // without changing the route, or cutting away while approaching a stop.
 for(let first=0;first<shots.length;){
  const pin=shots[first].focus
  let last=first+1
  while(last<shots.length&&shots[last].focus===pin)last++
  if(photos[pin]&&last-first>=6){
   for(let start=first+2,beat=0;start<last-1;start+=4,beat++){
    const end=Math.min(start+2,last-1)
    if(cutAt.slice(start,end).some(Boolean)||legs.some(l=>l.start<end&&l.end>start))continue
    const layout=['wide','print','detail'][beat%3]
    const angle=beat%angles.get(pin).length
    const cut={start,end,pin,angle,layout,label:displayName(pin)}
    for(let j=start;j<end;j++)cutAt[j]=cut
   }
  }
  first=last
 }
}
function wash(top,bottom,stops){
 const gradient=g.createLinearGradient(0,top,0,bottom)
 for(const [at,color] of stops)gradient.addColorStop(at,color)
 g.fillStyle=gradient;g.fillRect(0,top,720,bottom-top)
}
function photograph(im,x,y,w,h,p,zoom,drift){
 const scale=Math.max(w/im.width,h/im.height)*(1+zoom)
 const iw=scale*im.width,ih=scale*im.height
 const left=x-(iw-w)*(.5+drift*(p-.5)),top=y-(ih-h)*(.55-.18*p)
 save(1,()=>{
  g.beginPath();g.rect(x,y,w,h);g.clip()
  g.drawImage(im,left,top,iw,ih)
 })
}
function feature(cut,index,t){
 const {start,end,angle,layout,pin:place,label}=cut
 const from=data.shots[start].start,to=data.shots[end]?.start??data.levels.length/30
 const p=to>from?clamp((t-from)/(to-from)):(index-start+.5)/(end-start)
 const {im,credit}=angles.get(place)[angle]
 const reverse=start%2===0,travel=reverse?1-p:p
 const zoom=.015+.105*travel
 const enter=to>from?ramp(0,.32,t-from):1
 const framed=layout==='print'||layout==='panorama'
 if(framed){
  rect(0,0,720,1280,0,'#04111456')
  const panoramic=layout==='panorama'
  const w=panoramic?674:585,h=panoramic?366:462
  save(1,()=>{
   g.translate(360,546+26*(1-enter))
   g.rotate(panoramic?0:(reverse?1:-1)*(.055-.045*p))
   g.shadowColor='#000a';g.shadowBlur=24;g.shadowOffsetY=13
   rect(-w/2-7,-h/2-7,w+14,h+14,6,white)
   g.shadowColor='transparent'
   photograph(im,-w/2,-h/2,w,h,travel,zoom,panoramic?.93:.55)
  })
  if(label)tag(label,360,panoramic?740:782,27,ink,white,590)
 }else{
  const fact=layout==='fact'
  if(im.width>im.height && layout==='wide'){
   // Keep the full horizon in a vertical composition, with a map behind it.
   rect(0,0,720,1280,0,'#06212477')
   const y=225-10*enter
   rect(0,y-3,720,632,0,white)
   photograph(im,0,y,720,626,travel,zoom,.67)
  }else photograph(im,0,0,720,1280,travel,zoom+(layout==='detail'?.17:0),.45)
  wash(0,1280,[[0,'#081716b8'],[.21,'#07131160'],[.4,'#08181600'],[.55,'#09171500'],[.86,'#071515bd'],[1,'#071515e8']])
  if(fact){
   const y=622+(1-enter)*24
   wash(320,864,[[0,'#07191800'],[.5,'#071412ad'],[1,'#07141200']])
   rect(360-50*enter,y-72,100*enter,6,3,orange)
   type(label,360,y,59,white,8,646)
  }else if(label)tag(label,360,753,25,ink,white,554)
 }
 return credit
}

function furniture(shot,i,t,progress,shown,credit){
 wash(791,1280,[[0,'#06120e00'],[.24,'#071714a6'],[1,'#06110fdf']])
 if(!i)wash(0,502,[[0,'#09151066'],[.75,'#0c171474'],[1,'#09151000']])
 logo()
 const a=data.referenceEdit&&i===data.shots.length-1?1-ramp(0,.42,progress):i?1:ramp(.78,1,progress)
 const [prefix,...rest]=data.map.title.split(' · ')
 const heading=data.heading||prefix
 const question=data.question||rest.join(' · ')||(i===0?shot.headline:'')
 type(heading,360,mix(372,164,a),mix(90,34,a),orange,mix(13,7,a),622)
 if(question)type(question,360,mix(452,202,a),mix(46,31,a),white,mix(10,7,a),640)
 const cut=cutAt[i]
 const chapter=shot.headline||''
 if(i && chapter && chapter!==cut?.label && chapter!==heading){
  const short=fit(chapter,25,565)
  const w=g.measureText(short).width
  rect(40,247,w+37,43,8,'#161719ed');rect(40,247,5,43,2,orange)
  type(short,59+w/2,270,25,white,0)
 }
 const value=shot.sub||shot.say
 g.font='46px K'
 const lines=g.measureText(value).width<=614?[value]:split(value)
 const token=Array.from(words.segment(value)).filter(x=>x.isWordLike).sort((a,b)=>b.segment.length-a.segment.length)[0]
 const emphasis=[shot.focus&&displayName(shot.focus),value.match(/[\d,]+/)?.[0],token?.segment].find(v=>v&&value.includes(v))
 const dy=7*(1-ramp(0,.08,progress))
 lines.forEach((s,j)=>accent(s,emphasis||'',360,(lines.length===1?903:873)+dy+57*j,46))
 if(shot.en)type(shot.en,360,997,24,white,4,620)
 if(credit)type('Photo © '+credit,360,1176,16,white,3)
 else if(shown.length)type('Photo © '+[...new Set(shown.map(k=>data.photos[k].credit))].join(' · '),360,1176,16,white,3)
 type(data.map.attribution,360,1200,15,white,3)
 if(data.zoneCredit)type(data.zoneCredit,360,1248,14,white,3)
}
function scene(i,p){
 const shot=data.shots[i],count=data.shots.length
 const recap=i===count-1,intro=i===0||(data.referenceEdit&&recap)
 const gallery=(i===2&&count>=10||recap||i===count-3&&count>=12)&&highlights.length>1
 const leg=legs.find(l=>i>=l.start&&i<l.end)
 let elapsed=0
 if(leg){
  const a=data.shots[leg.start].start,b=data.shots[leg.end].start
  const now=shot.start+p*(data.shots[i+1].start-shot.start)
  elapsed=b>a?clamp((now-a)/(b-a)):(i+p-leg.start)/(leg.end-leg.start)
 }
 const f=leg?mix(leg.from,leg.to,ease(elapsed)):legs.filter(l=>l.end<=i).at(-1)?.to||0
 const focus=intro?hero:shot.focus
 const close=photos[focus]&&shot.view!=='wide'&&i!==1
 const mode=cutAt[i]?'feature':intro?'intro':gallery?'gallery':leg?'drive':close?'photo':'overview'
 const z=wideView[2]*(mode==='drive'?1.68*(.95+.105*elapsed):2.50*(.95+.105*p))
 const h=mode==='drive'?.83:shot.view==='tilt'?.73:.83
 let target=wideView.slice()
 if(mode==='drive'){
  const [x,y]=along(f)
  target=[x,y+55/(z*h),z,h]
 }else if(intro||mode==='photo'){
  const [x,y]=pins[focus]
  target=[x+(172+19*p)/z,y+12/(z*h),z,h]
 }else target[2]*=.98+.034*p
 return {target,mode,focus,f}
}
window.renderShot=(frame,index)=>{
 if(!Number.isInteger(frame)||frame<0||!Number.isInteger(index)||!data.shots[index])throw Error('Invalid map frame')
 const shot=data.shots[index],next=data.shots[index+1],t=frame/30
 const length=(next?.start??data.levels.length/30)-shot.start
 const elapsed=Math.max(0,t-shot.start)
 const p=clamp(elapsed/(length>0?length:2.6))
 const current=scene(index,p)
 const previous=index?scene(index-1,1):current
 const same=previous.mode===current.mode&&(previous.focus===current.focus||current.mode==='drive')
 const change=index?ramp(0,Math.min(.58,length>0?length*.28:.58),elapsed):1
 const {mode,focus,f}=current
 view=current.mode==='drive'&&same?current.target:tween(previous.target,current.target,change)
 const cut=cutAt[index]
 if(!cut||cut.layout==='print'||cut.layout==='panorama'||cut.layout==='wide'){
  map(f,mode==='overview'||mode==='gallery'?1:0,mode==='drive'?(same?1:change):0)
 }
 const credit=cut?feature(cut,index,t):null
 const shown=[]
 save(same?1:change,()=>{
  if(mode==='feature')return
  if(mode==='intro'||mode==='photo'){
   locationCard(focus,t,p,mode==='intro')
   shown.push(focus)
  }else if(mode==='gallery'){
   gallery(p,index>2)
   shown.push(...highlights)

  }else if(mode==='overview')overview(t,focus)

 })
 furniture(shot,index,t,p,shown,credit)
 return c.toDataURL('image/jpeg',.95).split(',')[1]
}
})()
