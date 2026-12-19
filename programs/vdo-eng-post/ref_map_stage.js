/* Offline, georeferenced documentary map stage. No network or generated geography. */
(() => {
  'use strict'
  const canvas = document.querySelector('#art')
  const ctx = canvas.getContext('2d')
  const W = 720, H = 1280, FPS = 30
  const orange = '#ff9d35', cream = '#fffbed', dark = '#0b1414'
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
  const mix = (a, b, t) => a + (b-a)*t
  const ease = t => { t=clamp(t, 0, 1); return t*t*(3-2*t) }
  const mercator = lat => Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))
  const segmenter = new Intl.Segmenter('th', {granularity:'word'})
  const graphemes = new Intl.Segmenter('th', {granularity:'grapheme'})
  let film, map, image, shadedImage, softBacking, pins, route, cameras, reveals, pinFirst, routeLength

  function rounded(x, y, w, h, r, fill, stroke, lineWidth=1) {
    ctx.beginPath(); ctx.roundRect(x,y,w,h,r)
    if (fill) { ctx.fillStyle=fill; ctx.fill() }
    if (stroke) { ctx.strokeStyle=stroke; ctx.lineWidth=lineWidth; ctx.stroke() }
  }
  function text(value, x, y, size, color=cream, align='left', outline=0) {
    ctx.font=`${size}px K`; ctx.textAlign=align; ctx.textBaseline='middle'
    ctx.lineJoin='round'
    if (outline) { ctx.lineWidth=outline; ctx.strokeStyle='#07100f'; ctx.strokeText(value,x,y) }
    ctx.fillStyle=color; ctx.fillText(value,x,y)
  }
  function wrap(value, size, width, limit=3) {
    ctx.font=`${size}px K`
    const result=[]
    let current=''
    for (const {segment} of segmenter.segment(String(value || ''))) {
      if (current && ctx.measureText(current+segment).width > width) {
        result.push(current.trim()); current=''
      }
      if (ctx.measureText(segment).width > width) {
        for (const {segment:ch} of graphemes.segment(segment)) {
          if (current && ctx.measureText(current+ch).width>width) { result.push(current.trim()); current='' }
          current+=ch
        }
      } else current+=segment
    }
    if (current.trim()) result.push(current.trim())
    if (result.length>limit) {
      const tail=result.slice(limit-1).join(' ')
      result.splice(limit-1,result.length,tail)
    }
    // Unknown Thai place names can be split into tiny dictionary fragments.
    // Move a whole preceding fragment rather than leave a mark/short tail alone.
    if(result.length>1){
      const last=result.length-1
      for(let attempts=0;attempts<5&&ctx.measureText(result[last]).width<width*.23;attempts++){
        const previous=result[last-1]
        const chunks=Array.from(segmenter.segment(previous)).filter(part=>part.segment.trim())
        const ending=chunks[chunks.length-1]
        if(!ending||ending.index===0)break
        const moved=previous.slice(ending.index).trim()
        const prefix=previous.slice(0,ending.index).trim()
        const joiner=/[A-Za-z0-9]$/.test(moved)&&/^[A-Za-z0-9]/.test(result[last])?' ':''
        const tail=moved+joiner+result[last]
        if(ctx.measureText(tail).width>width)break
        result[last-1]=prefix;result[last]=tail
      }
    }
    return result
  }
  function fitText(value, size, width) {
    ctx.font=`${size}px K`
    const original=String(value || '')
    if(ctx.measureText(original).width<=width)return original
    const chars=Array.from(original)
    while(chars.length&&ctx.measureText(chars.join('')+'…').width>width)chars.pop()
    return chars.join('').trimEnd()+'…'
  }
  function fittedLines(value, size, width, limit, minimum=15) {
    let lines=wrap(value,size,width,limit)
    while(lines.some(line=>{ctx.font=`${size}px K`;return ctx.measureText(line).width>width})&&size>minimum){
      size--;lines=wrap(value,size,width,limit)
    }
    return {lines:lines.map(line=>fitText(line,size,width)),size}
  }
  function point(lon, lat) {
    const [west,south,east,north]=map.bounds
    return {x:(lon-west)/(east-west)*image.width,
      y:(mercator(north)-mercator(lat))/(mercator(north)-mercator(south))*image.height}
  }
  function wideCamera() {
    const values=Object.values(pins)
    const xs=values.map(p=>p.x), ys=values.map(p=>p.y)
    const loX=Math.min(...xs), hiX=Math.max(...xs), loY=Math.min(...ys), hiY=Math.max(...ys)
    const width=Math.max(hiX-loX,image.width*.24), height=Math.max(hiY-loY,image.height*.24)
    const scale=Math.min(560/width,650/height,720/image.width*2.8)
    return {x:(loX+hiX)/2, y:(loY+hiY)/2, scale, tilt:0}
  }
  function cameraFor(shot, wide) {
    const focus=pins[shot.focus]
    if (!focus || shot.view==='wide') return {...wide}
    const scale=Math.min(wide.scale*(shot.view==='tilt'?1.65:2.25),
      Math.max(720/image.width,1280/image.height)*4.8)
    return {x:focus.x,y:focus.y,scale,tilt:shot.view==='tilt'?1:0}
  }
  function cameraAt(index, elapsed) {
    const target=cameras[index], previous=cameras[Math.max(0,index-1)]
    const t=ease(elapsed/.58)
    return {x:mix(previous.x,target.x,t),y:mix(previous.y,target.y,t),
      scale:mix(previous.scale,target.scale,t)*(1+.006*ease(elapsed/3)),
      tilt:mix(previous.tilt,target.tilt,t)}
  }
  function screen(p, camera) {
    const x=(p.x-camera.x)*camera.scale, y=(p.y-camera.y)*camera.scale
    return {x:360+x+camera.tilt*.12*y,y:660+y*(1-camera.tilt*.18)}
  }
  function drawRoute(length, camera) {
    if (!route.length || length<=0) return
    const draw = (color,width) => {
      ctx.beginPath()
      const first=screen(route[0],camera); ctx.moveTo(first.x,first.y)
      for (let i=1;i<route.length;i++) {
        const a=route[i-1],b=route[i]
        if (a.distance>=length) break
        const t=clamp((length-a.distance)/Math.max(.00001,b.distance-a.distance),0,1)
        const at=screen({x:mix(a.x,b.x,t),y:mix(a.y,b.y,t)},camera)
        ctx.lineTo(at.x,at.y)
        if (t<1) break
      }
      ctx.lineWidth=width; ctx.strokeStyle=color; ctx.lineCap=ctx.lineJoin='round'; ctx.stroke()
    }
    ctx.save(); ctx.shadowColor='#000'; ctx.shadowBlur=8
    draw('#07120ce6',11); ctx.shadowBlur=0; draw('#f7cf63',4.4)
    ctx.restore()
  }
  function pinIcon(pin, x, y, active, time) {
    const color=pin.kind==='waterfall'?'#7cdeee':pin.kind==='pagoda'?orange:
      pin.kind==='summit'?'#fff5bc':'#f9fbf3'
    if (active) {
      const pulse=(time*.65)%1
      ctx.beginPath();ctx.arc(x,y,17+20*pulse,0,2*Math.PI)
      ctx.strokeStyle=`rgba(255,171,68,${.55*(1-pulse)})`;ctx.lineWidth=2;ctx.stroke()
    }
    ctx.beginPath();ctx.arc(x,y,active?15:11,0,2*Math.PI)
    ctx.fillStyle=dark;ctx.fill();ctx.strokeStyle=color;ctx.lineWidth=active?3:2;ctx.stroke()
    ctx.beginPath()
    if(pin.kind==='summit') {
      ctx.moveTo(x-6,y+4);ctx.lineTo(x,y-6);ctx.lineTo(x+6,y+4);ctx.closePath()
      ctx.fillStyle=color;ctx.fill()
    } else if (pin.kind==='pagoda') {
      ctx.moveTo(x,y-7);ctx.lineTo(x-5,y+4);ctx.lineTo(x+5,y+4);ctx.closePath()
      ctx.fillStyle=color;ctx.fill()
      ctx.fillRect(x-7,y+5,14,2)
    } else if(pin.kind==='waterfall') {
      ctx.strokeStyle=color;ctx.lineWidth=1.8
      for(let d=-4;d<=4;d+=4){ctx.moveTo(x+d,y-5);ctx.lineTo(x+d-1,y+4)}ctx.stroke()
    } else {ctx.arc(x,y,4,0,2*Math.PI);ctx.fillStyle=color;ctx.fill()}
  }
  function overlaps(a,b) {return a.x<b.x+b.w+8&&a.x+a.w+8>b.x&&a.y<b.y+b.h+8&&a.y+a.h+8>b.y}
  function drawPins(index, camera, elapsed, time) {
    const active=film.shots[index].focus
    const visible=Object.values(pins).filter(pin=>pinFirst[pin.id]<=index)
      .map(pin=>({...pin,screen:screen(pin,camera)}))
      .filter(pin=>pin.screen.x>-25&&pin.screen.x<W+25&&pin.screen.y>265&&pin.screen.y<1030)
      .sort((a,b)=>Number(b.id===active)-Number(a.id===active))
    const boxes=[]
    for (const pin of visible) {
      const p=pin.screen, selected=pin.id===active
      pinIcon(pin,p.x,p.y,selected,time)
      const {lines,size:labelSize}=fittedLines(pin.label,selected?24:21,234,2,16)
      const altitude=selected&&Number.isFinite(pin.elevation)?`${pin.elevation.toLocaleString('en-US')} ม. เหนือระดับทะเล`:''
      const widths=lines.map(line=>{ctx.font=`${labelSize}px K`;return ctx.measureText(line).width})
      if(altitude){ctx.font='17px K';widths.push(ctx.measureText(altitude).width)}
      const boxW=Math.min(260,Math.max(...widths)+24), boxH=lines.length*29+14+(altitude?25:0)
      const choices=[[25,-boxH/2],[-boxW-25,-boxH/2],[-boxW/2,-boxH-25],[-boxW/2,25],
        [25,-boxH-40],[-boxW-25,40],[25,45],[-boxW-25,-boxH-45]]
      const candidates=choices.map(([dx,dy])=>({x:clamp(p.x+dx,30,690-boxW),
        y:clamp(p.y+dy,284,1000-boxH),w:boxW,h:boxH}))
      const box=candidates.find(candidate=>!boxes.some(other=>overlaps(candidate,other)))||candidates[0]
      boxes.push(box)
      const leaderX=clamp(p.x,box.x,box.x+box.w),leaderY=clamp(p.y,box.y,box.y+box.h)
      ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(leaderX,leaderY)
      ctx.strokeStyle=selected?'#f5c778':'#d4dfd4b3';ctx.lineWidth=1.3;ctx.stroke()
      rounded(box.x,box.y,box.w,box.h,7,'#071311eb',selected?'#e0a64f':'#82998a80',selected?1.5:1)
      lines.forEach((line,i)=>text(line,box.x+12,box.y+22+i*29,labelSize,selected?'#ffd77f':'#edf4e9'))
      if(altitude)text(altitude,box.x+12,box.y+22+lines.length*29,17,'#d3e2d1')
    }
  }
  function elevationProfile(index) {
    const known=Object.values(pins).filter(pin=>pinFirst[pin.id]<=index&&Number.isFinite(pin.elevation))
    if(known.length<2)return
    const shown=known.slice(-4)
    const maximum=Math.max(...shown.map(pin=>pin.elevation),0)
    const minimum=Math.min(...shown.map(pin=>pin.elevation),0)
    const span=Math.max(maximum-minimum,1)
    const yFor=value=>885+(maximum-value)/span*81
    const zero=yFor(0)
    rounded(36,833,648,170,13,'#07120fee','#c5d5bb35',1)
    text('ระดับความสูง · เมตรเหนือระดับทะเล',53,855,18,'#e2e9d8')
    ctx.beginPath();ctx.moveTo(56,zero);ctx.lineTo(664,zero)
    ctx.lineWidth=1;ctx.strokeStyle='#b6c7b54d';ctx.stroke()
    const spacing=600/shown.length
    shown.forEach((pin,i)=>{
      const x=60+spacing*(i+.5),at=yFor(pin.elevation),height=Math.max(3,Math.abs(zero-at))
      rounded(x-18,Math.min(zero,at),36,height,Math.min(4,height/2),pin.id===film.shots[index].focus?orange:'#76997b')
      text(pin.elevation.toLocaleString('en-US'),x,at-12,20,'#fff3cb','center',3)
      const label=pin.kind==='waterfall'?'น้ำตก':pin.kind==='pagoda'?'พระมหาธาตุ':pin.kind==='summit'?'ยอดดอย':pin.label
      text(fitText(label,17,spacing-12),x,986,17,'#d9e3d4','center')
    })
  }
  function captionLine(value, x, y, size, focusLabel) {
    ctx.font=`${size}px K`;ctx.textAlign='left';ctx.textBaseline='middle'
    const offset=value.indexOf(focusLabel), width=ctx.measureText(value).width
    const start=x-width/2
    ctx.strokeStyle='#06110d';ctx.lineWidth=7;ctx.lineJoin='round';ctx.strokeText(value,start,y)
    ctx.fillStyle=cream;ctx.fillText(value,start,y)
    if (focusLabel && offset>=0) {
      const before=value.slice(0,offset)
      ctx.fillStyle=orange;ctx.fillText(focusLabel,start+ctx.measureText(before).width,y)
    }
  }
  function furniture(shot, index) {
    const top=ctx.createLinearGradient(0,0,0,330)
    top.addColorStop(0,'#06100ff2');top.addColorStop(.48,'#06100fd9');top.addColorStop(1,'#06100f00')
    ctx.fillStyle=top;ctx.fillRect(0,0,W,340)
    const bottom=ctx.createLinearGradient(0,950,0,1280)
    bottom.addColorStop(0,'#06100f00');bottom.addColorStop(.35,'#06100fc9');bottom.addColorStop(1,'#06100ff5')
    ctx.fillStyle=bottom;ctx.fillRect(0,950,W,330)
    rounded(36,37,47,47,24,'#142d22','#a9c8a07a',1)
    ctx.beginPath();ctx.moveTo(48,70);ctx.lineTo(59,51);ctx.lineTo(73,70);ctx.closePath()
    ctx.fillStyle=orange;ctx.fill()
    text('เรื่องเล่าจากแผนที่',98,61,20,'#d5e1d2')
    text(`${String(index+1).padStart(2,'0')} / ${String(film.shots.length).padStart(2,'0')}`,681,61,17,'#c6d5c5','right')
    const {lines:heading,size:headingSize}=fittedLines(map.title,39,622,2,22)
    heading.forEach((line,i)=>text(line,36,121+i*48,headingSize,cream,'left',2))
    const chapter=shot.headline || pins[shot.focus]?.label || 'ดูเส้นทางไปด้วยกัน'
    const label=fitText(chapter,24,573)
    ctx.font='24px K'; const labelW=Math.min(630,ctx.measureText(label).width+30)
    rounded(35,222,labelW,48,5,'#07110fdd')
    ctx.fillStyle=orange;ctx.fillRect(35,222,4,48)
    text(label,51,246,24,'#f4f3e8')
    const sub=shot.sub || shot.say
    let size=sub.length>32?37:42
    let lines=wrap(sub,size,625,2)
    while(lines.some(line=>{ctx.font=`${size}px K`;return ctx.measureText(line).width>625})&&size>25) {
      size-=1;lines=wrap(sub,size,625,2)
    }
    const startY=lines.length>1?1071:1090
    lines.forEach((line,i)=>captionLine(line,360,startY+i*(size+13),size,pins[shot.focus]?.label || ''))
    const {lines:english,size:englishSize}=fittedLines(shot.en || '',21,620,2,16)
    english.forEach((line,i)=>text(line,360,(lines.length>1?1155:1142)+i*28,englishSize,'#e7ede2','center',3))
    text(fitText(map.attribution,13,642),36,1250,13,'#c8d4c4')
  }

  window.prepare=async payload=>{
    if (!payload || !Array.isArray(payload.shots) || !payload.shots.length || !payload.map ||
        !Array.isArray(payload.map.bounds) || payload.map.bounds.length!==4 ||
        typeof payload.background!=='string' || !/^data:image\/(jpeg|png);base64,/.test(payload.background))
      throw new Error('Invalid offline map payload')
    const [west,south,east,north]=payload.map.bounds
    if (![west,south,east,north].every(Number.isFinite) || west>=east || south>=north ||
        west < -180 || east > 180 || south < -85.05113 || north > 85.05113)
      throw new Error('Invalid map bounds')
    film=payload;map=payload.map
    const font=new FontFace('K','url(data:font/ttf;base64,'+film.font+')')
    document.fonts.add(await font.load())
    image=new Image();image.src=payload.background;await image.decode()
    if (!image.width || !image.height) throw new Error('Empty map image')
    shadedImage=document.createElement('canvas');shadedImage.width=image.width;shadedImage.height=image.height
    const shaded=shadedImage.getContext('2d');shaded.filter='brightness(.78) saturate(.84)';shaded.drawImage(image,0,0)
    softBacking=document.createElement('canvas');softBacking.width=W;softBacking.height=H
    const backing=softBacking.getContext('2d'),cover=Math.max(W/image.width,H/image.height)*1.1
    backing.filter='blur(23px) brightness(.47)'
    backing.drawImage(image,(W-image.width*cover)/2,(H-image.height*cover)/2,image.width*cover,image.height*cover)
    pins=Object.fromEntries(Object.entries(map.pins).map(([id,pin])=>[id,{...pin,id,...point(pin.lon,pin.lat)}]))
    if (!Object.keys(pins).length || Object.values(pins).some(pin=>
      !Number.isFinite(pin.x) || !Number.isFinite(pin.y) || pin.x<0 || pin.x>image.width || pin.y<0 || pin.y>image.height))
      throw new Error('Map pin is outside basemap')
    routeLength=0
    route=(map.route || []).map(([lon,lat],index)=>{
      const p=point(lon,lat)
      if (index) {const prev=point(map.route[index-1][0],map.route[index-1][1]);routeLength+=Math.hypot(p.x-prev.x,p.y-prev.y)}
      return {...p,distance:routeLength}
    })
    pinFirst=Object.fromEntries(Object.keys(pins).map(id=>[id,Infinity]))
    let revealed=0
    reveals=film.shots.map((shot,index)=>{
      if (shot.focus && !pins[shot.focus]) throw new Error('Unknown map focus')
      if (shot.focus) {
        pinFirst[shot.focus]=Math.min(pinFirst[shot.focus],index)
        const pin=pins[shot.focus]
        let nearest=0,best=Infinity
        route.forEach((p,i)=>{const d=(p.x-pin.x)**2+(p.y-pin.y)**2;if(d<best){best=d;nearest=i}})
        revealed=Math.max(revealed,route[nearest]?.distance || 0)
      }
      return revealed
    })
    const wide=wideCamera()
    cameras=film.shots.map(shot=>cameraFor(shot,wide))
  }

  window.renderShot=(frame,index)=>{
    if (!film || !Number.isInteger(frame) || frame<0 || !Number.isInteger(index) || !film.shots[index])
      throw new Error('Invalid map frame')
    const shot=film.shots[index], time=frame/FPS, elapsed=Math.max(0,time-shot.start)
    const camera=cameraAt(index,elapsed)
    ctx.setTransform(1,0,0,1,0,0);ctx.globalAlpha=1
    ctx.fillStyle=dark;ctx.fillRect(0,0,W,H)
    // The soft backing extends only the same image; all positioned data uses the exact projection below.
    ctx.drawImage(softBacking,0,0)
    ctx.save();ctx.translate(360,660)
    ctx.transform(camera.scale,0,camera.scale*camera.tilt*.12,camera.scale*(1-camera.tilt*.18),0,0)
    ctx.translate(-camera.x,-camera.y)
    ctx.drawImage(shadedImage,0,0)
    ctx.restore()
    const previous=index?reveals[index-1]:0
    drawRoute(mix(previous,reveals[index],ease(elapsed/1.1)),camera)
    drawPins(index,camera,elapsed,time)
    if(shot.view==='tilt'||index===film.shots.length-1)elevationProfile(index)
    furniture(shot,index)
    return canvas.toDataURL('image/jpeg',.94).split(',')[1]
  }
})()
