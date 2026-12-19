async ({mode,shots,cast,rhythm,levels,font,images,fps})=>{
const W=1080
const canvas=document.createElement("canvas"),g=canvas.getContext("2d")
canvas.width=W;canvas.height=W*16/9
const face=new FontFace("K","url(data:font/ttf;base64,"+font+")")
document.fonts.add(face)
const PI=Math.PI, {sin,cos,max,min,abs}=Math,navy='#1b2341',skin='#ffba82',shadow='#e98d67',blue='#5877f5',teal='#27ad9f',gold='#ffbb49',cream='#fff4de',coral='#f36d59'
const clamp=a=>max(0,min(1,a)),ease=x=>.5-.5*cos(PI*clamp(x)),spring=x=>1-Math.pow(1-clamp(x),3)*cos(5*clamp(x))
let t,talk
function group(x,y,scale,rot,f,sy=scale){g.save();g.translate(x,y);g.rotate(rot);g.scale(scale,sy);f();g.restore()}
function fill(c){g.fillStyle=c;g.fill()}
function e(x,y,w,h,c,r=0){g.beginPath();g.ellipse(x,y,w,h,r,0,PI*2);fill(c)}
function box(x,y,w,h,r,c){g.beginPath();g.roundRect(x,y,w,h,r);fill(c)}
function l(path,w,c){g.lineCap=g.lineJoin='round';g.lineWidth=w;g.strokeStyle=c;g.stroke(new Path2D(path))}
function p(path,c){g.fillStyle=c;g.fill(new Path2D(path))}

function txt(s,x,y,size,c,maxw=670){g.font=size+'px K';g.fillStyle=c;g.textAlign='center';g.textBaseline='middle';g.fillText(s,x,y,maxw)}
function ray(x,y,z,c=gold){group(x,y,z,0,()=>p('M-1 -30 Q1 -2 23 0 Q1 1 0 28 Q-2 2 -23 0 Q-2 -2 -1 -30Z',c))}
function burst(x,y,z){group(x,y,z,0,()=>{for(let j=-1;j<=1;j++)group(0,0,1,j*.52,()=>l('M0 -18 L0 -52',11,gold))})}
function light(x,y,r,c){let a=g.createRadialGradient(x,y,0,x,y,r);a.addColorStop(0,c);a.addColorStop(1,'#ffca7400');e(x,y,r,r,a)}
function hand(x,y,r,point=false){
 group(x,y,1,r,()=>{
  e(0,0,25,24,skin);l('M-14 3l-12 -15',14,skin)
  l(point?'M-9 -3V-49':'M-9 -3V-19',16,skin);l('M6 -4V-14M18 -2V-9',12,skin)
  l('M-17 -9Q-7 -7 -7 2M4 -12V-6M15 -9V-4',3,shadow)
 })
}
function actor(x,y,s,woman,mood,pose='rest',speaking=false,tilt=0,glance=1){
 const bob=sin(3*t+woman*3),dress=woman?teal:blue, dark=woman?'#473044':'#19213b', d=woman?'#167772':'#3853bd'
 group(x,y+3*bob*s,s,0,()=>{
 if(woman){e(-2,8,130,148,dark);box(-128,-3,256,178,64,dark)}
 for(let a of [-1,1]){l('M'+42*a+' 226 l'+17*a+' 125',47,navy);l('M'+55*a+' 354h'+33*a,31,'#34385d');l('M'+43*a+' 369h'+53*a,9,'#fff8e9')}
 e(0,231,74,42,navy)
 p('M-92 148 Q-93 84 -32 84 H32 Q90 82 94 148 L79 238 Q5 253 -78 238Z',d)
 p('M-90 150 Q-85 88 -30 89 H36 Q90 89 88 146 L74 222 Q0 239 -78 221Z',dress)
 e(0,102,43,30,d);e(0,97,34,26,shadow)
 e(36,157,14,14,gold);e(32,153,5,5,cream)
 function arm(a){
  let ex=114*a,ey=185,hx=119*a,hy=261+6*bob,r=3.05,pt=false
  if(pose=='think'&&a==1){ex=128;ey=175;hx=65;hy=92;r=-.55;pt=true}
  if(pose=='point'&&a==1){ex=137;ey=135;hx=214;hy=157;r=1.85;pt=true}
  if(pose=='shrug'){ex=125*a;ey=174;hx=171*a;hy=106;r=.52*a}
  if(pose=='heart'&&a==1){ex=118;ey=187;hx=23;hy=151;r=-1.1}
  if(pose=='give'&&a==-1){ex=-142;ey=163;hx=-218;hy=158;r=-1.57}

  if(pose=='hold'){ex=113*a;ey=179;hx=80*a;hy=155;r=-a*.5}
  l('M'+a*71+' 133L'+ex+' '+ey,47,d)
  l('M'+a*71+' 133L'+ex+' '+ey,37,dress)
  l('M'+ex+' '+ey+'L'+hx+' '+hy,34,skin);hand(hx,hy,r,pt)
 }
 if(pose!='carry')arm(-1)
 if(pose!='think'&&pose!='carry')arm(1)
 group(0,0,1,tilt+.025*bob,()=>{
 e(0,-5,118,110,dark)
 for(let a of [-1,1]){e(a*105,20,25,29,skin);e(a*108,22,13,16,shadow);if(woman)e(a*111,46,10,10,gold)}
 p('M-98 -44Q-89 -93 11 -92Q106 -89 104 -8L98 44Q90 104 14 111Q-79 111 -96 47Z',skin)
 if(!woman){
 p('M-92 42Q-74 79 -33 77Q8 61 51 77Q82 76 97 45Q92 108 13 112Q-76 112 -92 42Z','#d88660')
 for(let j=-3;j<4;j++)l('M'+(9+j*15)+' '+(99-j*j*1.5)+'l1 -4',3,'#985347')
 p('M-103 16Q-123 9 -116 -54L-137 -50Q-137 -85 -93 -108Q-86 -131 -37 -122Q-3 -157 46 -126Q105 -132 113 -87Q138 -75 108 15L93 15Q91 -35 66 -54Q24 -29 -39 -41L-17 -54Q-72 -49 -85 -27L-88 10Z',dark)
 p('M-119 -72Q-87 -105 -42 -100Q9 -145 57 -111Q18 -119 -13 -88Q-73 -98 -119 -72','#334369')
 l('M-94 -84Q-80 -92 -63 -91M-28 -103Q-13 -115 -1 -114',6,'#576996')
 }else{
 p('M-112 14Q-141 -113 -24 -135 Q128 -151 114 39 Q80 6 68 -71 Q15 -12 -99 -30L-103 18Z',dark)
 p('M-106 -56 Q-59 -138 56 -111 Q-7 -107 -38 -79Z','#68415a')
 l('M-86 -68l29 -14 M-78 -55l29 -14',7,'#ffae79')
 }
 const blink=clamp(abs(((t+woman*.81)%2.8)-1.5)*10)
 for(const a of [-1,1]){
  let xx=a*48+5+glance*6
  e(xx,37,17,9,'#f58a75')
  let h=(mood=='shock'?29:mood=='dry'?14:23)*blink
  if(h<3||mood=='shut')l('M'+(xx-16)+' 10q16 13 32 0',6,dark)
  else{
    e(xx,14,21,h,'#fff9ef');e(xx+glance*8,14+2*bob,12,h*.74,dark)
    e(xx+glance*8+4,14+2*bob-h*.36,4,4,'white')
    if(woman)l('M'+(xx+18*a)+' 6l'+7*a+' -6',4,dark)
  }
  let r=mood=='sorry'||mood=='think'?a*.35:mood=='dry'?-a*.16:0
  group(xx,-18-(mood=='shock'?15:0)+(a==1&&mood=='ask'?-15:0),1,r,()=>l('M-16 0Q1 -7 16 -1',7,dark))
 }
 l('M'+(7+glance*12)+' 19l'+(glance*4)+' 12h-11',5,shadow)
 const smile=mood=='smile'||mood=='shut'
 group(6+glance*10,58,1,0,()=>{
 let h=speaking?talk*18:0
 if(h>3||mood=='shock'){h=max(h,mood=='shock'?13:4);e(0,0,14,h,navy);e(0,h*.55,8,h*.32,'#fa787d')}
 else l(smile?'M-20 -3Q-1 17 20 -4':mood=='dry'?'M-14 0H14':mood=='think'?'M-19 0Q-10 -11 0 -2Q10 7 19 -4':'M-14 2Q-1 -6 14 1',6,dark)
 })
 if(mood=='think'||mood=='shock')group(-87,-23+7*sin(t*4),1,0,()=>{p('M0 -21 Q-23 15 0 15 Q21 15 0 -21','#79d5f8');e(3,3,3,5,'#fff')})
 })
 if(pose=='think')arm(1)
 })
}
function cloud(x,y,s){
 group(x,y,s,.01*sin(t*4),()=>{
 for(let a of [[-140,14,77],[-84,-58,89],[20,-77,91],[100,-31,91],[137,24,78],[50,66,75],[-47,66,75]])e(a[0],a[1],a[2],a[2],'#fff')
 e(-44,164,16,16,'#fff');e(-6,200,12,12,'#fff')
 })
}
function thought(){
 box(0,0,720,1280,0,'#f5efea');e(360,785,303,303,'#f5ead9')
 cloud(360,266,1+.019*sin(t*4))
 e(360,1106,142,20,'#c6b9a5')
}

// Layout is in a 720 x 1280 portrait coordinate system. Never evaluate a script from a plan.
await face.load()
const textures=new Map()
await Promise.all(Object.entries(images).map(async ([id,data])=>{
  const image=new Image()
  image.src=(id==='paper'?'data:image/webp;base64,':'data:image/png;base64,')+data
  await image.decode()
  textures.set(id,image)
}))
const speed={rapid:.19,calm:.42,classic:.31,brisk:.26}[rhythm]||.26
function caption(text,age){
  const clean=text.replaceAll('**','').trim()
  let size=55
  g.font=size+'px K'
  let lines=[clean]
  if(g.measureText(clean).width>564){
    const parts=Array.from(new Intl.Segmenter('th',{granularity:'word'}).segment(clean),v=>v.segment)
    if(parts.length>1){
      let split=1
      for(let i=2;i<parts.length;i++){
        if(abs(parts.slice(0,i).join('').length-clean.length/2)<abs(parts.slice(0,split).join('').length-clean.length/2))split=i
      }
      lines=[parts.slice(0,split).join('').trim(),parts.slice(split).join('').trim()]
    }
  }
  const width=max(...lines.map(line=>g.measureText(line).width))
  size*=min(1,568/max(1,width))
  const w=min(634,width+64),h=lines.length*size*1.26+36
  group(360,(isBox?987:214)+14*(1-ease(age/speed)),.94+.06*spring(age/speed),0,()=>{
    box(-w/2,-h/2+6,w,h,23,'#09102635')
    box(-w/2,-h/2,w,h,23,'#151c34f5')
    lines.forEach((s,j)=>txt(s,0,(j-(lines.length-1)/2)*size*1.26-4,size,j?'#89f4e7':'white',w-42))
  })
}
function asset(id,x,y,width,height,animation,age){
  const im=textures.get('prop_'+id)
  const motion=clamp(age/speed)
  const z=min(width/im.width,height/im.height)
  let dx=0,dy=0,angle=0,scale=1
  if(animation==='slide')dx=-(x+width)*(1-ease(motion))
  else if(animation==='drop')dy=-(y+height)*(1-ease(motion))
  else if(animation==='wiggle')angle=sin(age*16)*.24*Math.exp(-age*1.4)
  else scale=.76+.24*spring(motion)
  group(x+dx,y+dy,z*scale,angle,()=>g.drawImage(im,-im.width/2,-im.height/2))
}
// Opus sketch stage. The original projected cuboids, hatch and expression paths
// are built by the bundled rig. Only the timing and blocking come from the plan.
const isBox=mode==='OpusBoxBot'
const lead=Object.keys(cast)[0]
const poses=new Map()
const sketches=new Map()
function pencilStage(id,zoom){
  g.drawImage(textures.get('paper'),0,0,720,1280)
  if(!id)return
  if(!sketches.has(id)){
    const sketch=document.createElement('canvas')
    sketch.width=1080;sketch.height=1920
    const ctx=sketch.getContext('2d')
    ctx.drawImage(textures.get('set_'+id),0,0,1080,1920)
    // Extract linework once. Leave the original paper grain and its deckled border intact.
    const pixels=ctx.getImageData(0,0,1080,1920),data=pixels.data
    const tone=new Uint8Array(1080*1920)
    for(let i=0;i<tone.length;i++)tone[i]=(data[i*4]*3+data[i*4+1]*6+data[i*4+2])/10
    for(let y=0;y<1920;y++)for(let x=0;x<1080;x++){
      const i=y*1080+x
      const grad=abs(tone[i]-tone[i+3])+abs(tone[i]-tone[i+3240])
      const fade=clamp(min(x-70,1010-x,y-128,1310-y)/100)
      data[i*4]=65;data[i*4+1]=47;data[i*4+2]=32
      data[i*4+3]=fade*min(157,grad*1.7+(245-tone[i])*.17)
    }
    ctx.putImageData(pixels,0,0)
    sketches.set(id,sketch)
  }
  g.save()
  g.beginPath();g.rect(47,98,626,1008);g.clip()
  group(360,600,zoom,0,()=>g.drawImage(sketches.get(id),-360,-595,720,1280))
  g.restore()
}
async function cartoonBox(person,x,feet,width,dir,local,speaking){
  const second=person.who!==lead
  const tick=Math.floor((t+(second?.52:0))*12)/12
  const beat=sin(tick*4)
  const pointing=person.pose==='point'||person.pose==='give'
  const raised=person.pose==='shrug'?112:person.pose==='hold'?54:16
  const move=person.move==='shake'?14*sin(person.age*15)*clamp(1-person.age):0
  const shock=person.face==='shock'
  const expression=({shock:'surprised',think:'worried',sorry:'worried',dry:'squint',shut:'sleep',smile:'happy'})[person.face]||'dots'
  const blink=(tick%3)>2.84
  const hand=pointing?83:person.pose==='think'?125:person.pose==='heart'?55:raised
  const lift=shock?sin(PI*clamp(local/.44)):0
  const pose={
    yaw:dir*(18+4*beat)+move,pitch:16+2*cos(tick*3),look:dir*.6,
    lean:dir*(pointing?4:0)+beat*1.8,
    armL:(dir<0?hand:raised)+5*beat,armR:(dir>0?hand:raised)-5*beat,
    sy:1+.016*beat+(speaking?.036*talk:0),tuck:lift*.5
  }
  if(local<.42&&person.age>=0&&person.age<.42)pose.walk=local*2
  const key=JSON.stringify([pose,expression,blink,second])
  if(!poses.has(key)){
    const im=new Image()
    im.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(window.opusBox(pose,blink?'blink':expression,second))
    await im.decode()
    if(poses.size>=8)poses.delete(poses.keys().next().value)
    poses.set(key,im)
  }
  g.save()
  g.beginPath()
  g.ellipse(x+.08*width,feet+.02*width,width*.72,width*.144,0,0,PI*2)
  g.clip()
  for(let i=-width;i<width;i+=4)l('M'+(x+i)+' '+(feet-100)+'l380 200',1,'#38281745')
  g.restore()
  const scale=width/500
  g.drawImage(poses.get(key),x-540*scale,feet-810*scale-lift*width*.14,1080*scale,1000*scale)
  const mark=shock?'!':person.face==='ask'||person.sym==='???'?'?':''
  if(mark)txt(mark,x+dir*width*.32,max(164,feet-width*1.29)+beat*4,min(width*.33,96),'#3a302a')
}
async function boxStage(shot,local,people,items,focus,holder,elapsed){
  pencilStage(shot.set,focus?1.17:1+.025*elapsed)
  const close=focus&&!items.length
  const pair=people.length>1
  const feet=close?843:pair?827:840
  const width=close?387:pair?187:items.length?215:296
  const point=people.find(p=>p.pose==='point')
  const position=p=>close?360:pair?190+(p.cx-180)*.94:point||items.length&&!holder?p.cx>360?512:208:360
  for(const person of close?[focus]:people){
    const x=position(person),dir=person.x>.5?-1:1
    const speak=focus?person===focus:person===people[0]
    await cartoonBox(person,x,feet,width,dir,local,speak)
  }
  const receiver=holder?.pose==='give'&&people.find(p=>p!==holder)
  items.forEach((item,i)=>{
    const age=local-(item.time||0)
    const single=items.length===1
    let x=single?360:360+((i+.5)/items.length-.5)*570
    let y=603
    let size=523/items.length
    if(holder&&i===0){
      const pass=receiver?ease((elapsed-.14)/.68):0
      x=position(holder)+(receiver?position(receiver)-position(holder):0)*pass
      y=feet-width*.17-47*sin(pass*PI)
      size=width*.68
    }else if(people.length){
      x=single?(pair?360:position(people[0])>360?201:519):x
      y=pair?411:686
      size=pair?226/items.length:268/items.length
    }
    g.save()
    g.filter='saturate(0.56) sepia(0.24)'
    asset(item.id,x,y,size,size,item.anim||'pop',age)
    g.restore()
  })
}
function castFrame(person,x,y,z,glance,speaking){
  const mirror=(person.pose==='point'&&glance<0)||(person.pose==='give'&&glance>0)?-1:1
  const tilt=(person.move==='shake'?.11:.06)*sin(person.age*12)*max(0,1-person.age)
  group(x,y,mirror,0,()=>{
    actor(0,0,z,cast[person.who]==='f',person.face,person.pose,speaking,tilt,glance*mirror)
  },1)
  if(person.face==='shock'||person.sym==='!!')burst(x+85*z,y-155*z,z*.8)
  else if(person.sym==='???')txt('?',x+97*z,y-130*z,70*z,gold)
}
async function scene(shot,local,index){
  const elapsed=local/shot.length
  const cues=shot.cues.filter(q=>q.time<=local)
  const latest=(kind,who)=>cues.findLast(q=>q.t===kind&&(!who||q.who===who))
  const people=shot.chars.map(person=>{
    const who=person.who
    const pending=shot.cues.some(q=>q.t==='enter'&&q.who===who&&q.time>local)
    if(pending||latest('exit',who))return null
    const action=latest('head',who),enter=latest('enter',who)
    const dx=enter?(enter.side==='left'?-720:720)*(1-ease((local-enter.time)/.35)):0
    return {...person,pose:latest('pose',who)?.pose||person.pose,
      face:latest('expr',who)?.expr||person.face,sym:latest('face',who)?.sym,
      move:action?.move,age:local-(action?.time??-3),cx:max(150,min(570,person.x*720))+dx}
  }).filter(Boolean)
  const delayed=shot.cues.filter(q=>q.t==='prop'&&q.prop)
  const items=shot.props.filter(item=>!delayed.some(q=>q.prop.id===item.id))
  for(const q of delayed)if(q.time<=local)items.push({...q.prop,anim:q.anim,time:q.time})
  const close=latest('close')
  const focus=people.find(person=>person.who===close?.who)
  const holder=items.length&&people.find(p=>p.pose==='give'||p.pose==='hold')
  const insert=!shot.chars.length
  if(isBox)return boxStage(shot,local,people,items,focus,holder,elapsed)
  const zoom=(insert?1.05:focus&&!holder?1.2:1)+elapsed*.035
  group(360,640,zoom,0,()=>g.drawImage(textures.get('set_'+shot.set),-360,-640,720,1280))
  if(insert){
    const count=items.length
    items.forEach((item,i)=>{
      const x=count===1?360:(i+.5)*720/count
      const y=count===1?715:753
      const age=local-(item.time||0)
      asset(item.id,x,y,610/count,640,item.anim||'pop',age)
      if(count===1&&age<1.2)burst(553,400,spring(age/.32))
    })
  }else if(focus&&!holder&&!items.length){
    const eye=focus.x>.5?-1:1
    castFrame(focus,360-eye*39,691,2.07+elapsed*.12,eye,true)
    if(people.length>1){
      const listener=people.find(p=>p!==focus)
      e(360+eye*469,947,245,360,cast[listener.who]==='f'?'#473044':navy)
      e(360+eye*425,1324,290,261,cast[listener.who]==='f'?teal:blue)
    }
  }else{
    const z=people.length>1?1.09:1.32
    const y=people.length>1?652:595
    const receiver=holder?.pose==='give'&&people.find(a=>a!==holder)
    const pass=receiver?ease((elapsed-.14)/.68):0
    for(const person of people){
      const eye=person.cx>360?-1:1
      const talking=focus?person===focus:people.length===1||person===people[0]
      const pose=person===receiver&&pass>.6?'hold':person.pose
      castFrame({...person,pose},person.cx,y,z,eye,talking)
    }
    items.forEach((item,i)=>{
      const age=local-(item.time||0)
      if(i===0&&holder){
        const x=holder.cx+(receiver?receiver.cx-holder.cx:0)*pass
        const py=y+163*z-44*sin(pass*PI)+38*(1-ease(age/.4))
        asset(item.id,x,py,201*z,159*z,'pop',age)
        for(const a of [-1,1])e(x+83*z*a,py+18*z,20*z,23*z,skin)
      }else{
        const extent=min(345,max(145,item.size*965))
        const point=people.find(p=>p.pose==='point')
        const x=point&&items.length===1?(point.cx>360?188:532):min(720-extent/2,max(extent/2,item.x*720))
        const yPos=point?931:max(544,min(1110,item.y*1280-extent/2))
        asset(item.id,x,yPos,extent,extent,item.anim,age)
      }
    })
  }
  const effect=latest('pop')||latest('stamp')
  if(effect&&local-effect.time<1.03){
    const word=effect.t==='stamp'?(effect.ok?'✓':'×'):effect.text
    if(word)group(360,382,spring((local-effect.time)/speed),-.05,()=>{
      box(-122,-35,244,70,30,'#ffcd66');txt(word,0,-5,40,navy,217)
    })
  }
}
window.paint=async index=>{
  t=index/fps
  talk=levels[index]
  const i=shots.findLastIndex(shot=>t>=shot.start)
  const shot=shots[i],local=t-shot.start
  const k=max(0,shot.stamps.findLastIndex(start=>start<=local))
  g.setTransform(W/720,0,0,W/720,0,0)
  if(shot.ending&&isBox){
    pencilStage()
    await cartoonBox({who:lead,face:k?'smile':'ask',pose:k?'point':'shrug'},360,842,298,1,local,true)
  }else if(shot.ending){
    thought()
    actor(359,670,1.15,false,k?'smile':'ask',k?'point':'shrug',true,.04,0)
    for(let j=0;j<3;j++)e(316+44*j,352+6*sin(t*8-j),10,10,blue)
  }else await scene(shot,local,i)
  caption(shot.phrases[k].sub,max(0,local-shot.stamps[k]))
  return canvas.toDataURL('image/jpeg',.95).split(',')[1]
}
return true
}
