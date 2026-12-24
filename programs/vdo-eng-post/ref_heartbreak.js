// Offline canvas stage for the two visual registers of วิชาคนอกหัก.
(() => {
  const c = document.querySelector('#art').getContext('2d')
  const W='#fffefa', R='#ff254b', K='#121215'
  const {sin,cos,PI}=Math
  let film
  window.prepare=async data=>{
    film=data
    const font=await new FontFace('HB','url(data:font/ttf;base64,'+data.font+')').load()
    document.fonts.add(font)
  }
  function group(x,y,s,angle,fn){
    c.save(); c.translate(x,y); c.rotate(angle); c.scale(s,s); fn(); c.restore()
  }
  function paint(p,f,l,w=5){
    if(f){c.fillStyle=f;c.fill(p)}
    if(l){c.strokeStyle=l;c.lineWidth=w;c.stroke(p)}
  }
  function box(x,y,w,h,r,f,l,size){
    const p=new Path2D();p.roundRect(x,y,w,h,r);paint(p,f,l,size)
  }
  function oval(x,y,w,h,f,l,size){
    const p=new Path2D();p.ellipse(x,y,w,h,0,0,2*PI);paint(p,f,l,size)
  }
  function path(d,f,l,w){paint(new Path2D(d),f,l,w)}
  function stroke(d,l=W,w=5){path(d,null,l,w)}
  function grad(x,y,a,b,...colors){
    const g=c.createLinearGradient(x,y,a,b)
    colors.forEach((col,i)=>g.addColorStop(i/(colors.length-1),col))
    return g
  }
  function text(str,x,y,size,col,max=624,outline=0){
    if(!str)return
    c.save(); c.font=size+'px HB'; c.textAlign='center'; c.textBaseline='middle'
    if(outline){c.lineWidth=outline;c.strokeStyle='#08080b';c.strokeText(str,x,y,max)}
    c.fillStyle=col;c.fillText(str,x,y,max);c.restore()
  }
  function heart(x,y,s,crack){
    group(x,y,s,0,()=>{
      path('M0 49 C-10 35 -58 3 -46 -24 Q-32 -56 0 -29 Q32 -56 46 -24 C58 3 10 35 0 49Z',R)
      if(crack)stroke('M0 -29 L-10 -8 7 2 -3 17 0 45',K,5)
    })
  }
  function lab(){
    box(0,0,720,1280,0,grad(0,0,0,1280,'#031719','#104046','#396360','#174047'))
    box(0,819,720,461,0,grad(0,819,0,1280,'#e4ebe6','#b7c7c8','#4e676b'))
    for(let i=0;i<22;i++)oval(360,889,305-i*9,55-i*1.9,'rgba(0,15,18,.033)')
  }
  function night(){
    box(0,0,720,1280,0,'#030305')
    for(let i=0;i<28;i++){
      const x=160+i*4
      path('M'+x+' 0 H'+(720-x)+' L'+(1210-x*2)+' 1280 H'+(x*2-490)+'Z','#4141440d')
    }
    box(0,0,720,1280,0,grad(0,0,0,1280,'#0000005c','#28282808','#303030de'))
    stroke('M45 972 H675',W,3)
  }
  const silver=()=>grad(-70,-85,50,80,'#818c99','#fff','#b1c4cd','#687587','#eee')
  function object(key,q,t,detail){
    const lift=detail?(1-q)*70:0,metal=silver()
    if(key==='plaster'){
      box(-255,-73,510,166,70,'#935f39')
      box(-255,-81,510,164,70,grad(0,-81,0,83,'#f7d5ad','#e1af7e','#f6d1a4'),'#fadfb9',3)
      for(let x=116;x<=230;x+=19)for(let y=-45;y<=45;y+=18)for(const dir of [-1,1]){
        oval(dir*x,y,3,3,'#966236');oval(dir*x,y+2,2,1,'#fffff0')
      }
      group(0,-lift,1,0,()=>{
        box(-100,-69,200,152,14,'#c6ab8e')
        box(-100,-76,200,149,13,grad(-90,-75,76,70,'#e1dad0','#fff','#f2e9d6'),W,3)
        for(let i=-90;i<=90;i+=5)stroke('M'+i+' -69 v134','#b5a98d60',1)
        for(let i=-65;i<68;i+=5)stroke('M-92 '+i+' h184','#ffffffc0',1)
      })
    }else if(key==='key'){
      group(75,0,1,0,()=>{
        box(0,-82,154,199,26,grad(0,-82,100,114,'#647784','#222f38'),W,4)
        oval(70,8,50,50,metal,K);oval(70,8,20,31,K)
      })
      group(-192+q*111,10,1,0,()=>{
        box(26,-12,205,26,6,'#ffda81')
        path('M174 1 v38 h21 V22 h14 v12 h17 V0Z','#e2aa44')
        oval(0,0,62,62,'#ffc552','#fff0bb',5);oval(0,0,30,30,'#174047')
      })
    }else if(key==='eraser'){
      for(let i=0;i<6;i++)stroke('M-225 '+(70+i*8)+' q120 7 '+(440-300*q)+' 1','#172829',4)
      group(99-190*q,-8,1,-.15,()=>{
        box(-140,-80,280,120,20,'#b39d84');box(-140,-96,280,112,18,'#ffefda')
        box(-33,-95,170,110,10,'#ed655c');box(-33,12,170,24,5,'#a74542')
      })
      for(let i=0;i<15;i++)oval(30+11*i,70+8*(i%5)+lift*(i%3)/2,6,4,'#f7e1c9')
    }else if(key==='switch'){
      box(-153,-167,306,350,32,metal);box(-106,-119,212,251,20,'#25363e')
      box(-91,-102+q*18,182,205,16,grad(0,-110,0,110,q>.5?'#9eadae':W,q>.5?W:'#9eadae'))
      oval(0,-56+18*q,12,12,q>.5?'#80888c':R)
      stroke('M0 30 v37','#657475',6)
    }else if(key==='tape'){
      group(-96,0,1,0,()=>{
        box(0,79,228+lift,49,4,'#efba5e');box(0,83,226+lift,10,2,'#ffe099')
        oval(0,0,131,131,'#d99730');oval(-8,-10,127,127,'#ffcd75')
        oval(-8,-10,72,72,'#123438',W,13)
        for(let i=80;i<124;i+=5)oval(-8,-10,i,i,null,'#cc873b',1)
      })
    }else{
      for(const side of [-1,1])group(side*(163-77*q),0,1,0,()=>{
        box(-84,-75,168,150,16,side===1?'#5081bd':'#e52246',W,4)
        box(-85,-70,170,19,8,'#ffffff4c');text(side===1?'S':'N',0,8,72,W)
      })
    }
    if(detail && key==='plaster'){
      const span=176
      for(const side of [-1,1])group(side*span,-186+sin(8*t)*7,.87,0,()=>{
        stroke('M0 -45 V25 M-19 4 L0 25 19 4',R,9)
      })
    }
  }
  function person(x,y,k,t,calm){
    group(x,y,k,0,()=>{
      stroke('M0 42 V213 M0 201 L-21 325 M0 201 L21 325 M0 88 L-28 172')
      const hand=calm?177:115+sin(t*4)*11
      stroke('M0 88 L32 153 62 '+hand)
      if(!calm)group(65,hand-10,.8,.35,()=>box(-13,-29,26,58,6,K,W,4))
      group(0,sin(3*t)*2,1,calm?0:.12,()=>{
        oval(0,0,46,46,'#222225',W,6)
        for(const d of [-1,1])oval(17*d,-6,5,cos(4*t)>.985?1:5,W)
        stroke(calm?'M-16 12 Q0 31 16 12':'M-16 21 Q0 3 16 21')
        if(!calm)oval(-19,12+(t*90)%80,3,6,'#81d8ff')
      })
    })
  }
  function phone(){
    box(-206,-288,412,572,42,K,W,5)
    box(-44,-272,88,8,4,'#4a4a4c')
    box(-47,260,94,6,3,W)
    stroke('M-203 -176 H203','#424247',2)
    oval(-155,-218,21,21,R)
  }
  function screen(cue,q,t,shot){
    phone()
    const labels={search:'ค้นหา',delete:'ค้นหา',empty:'ข้อความ',call:'สายล่าสุด',chat:'แชต',photo:'รูปภาพ',meal:'โพสต์',mirror:'โพสต์'}
    text(labels[cue],0,-218,29,W,220)
    if(cue==='empty'){
      text('0',0,16,178,R,260);heart(0,153,.52,true)
    }else if(cue==='search'||cue==='delete'){
      box(-185,-117,370,78,27,W);oval(-148,-81,12,12,null,K,4);stroke('M-139 -72 l10 10',K,4)
      const count=Math.floor(3*(cue==='search'?q:1-q))
      for(let i=0;i<count;i++)oval(-89+i*26,-79,6,6,K)
      stroke('M130 -93 l28 28 M158 -93 l-28 28',R,6)
      if(cue==='delete')group(144,-45+(1-q)*164,1,0,()=>path('M-17 130 V0 Q0 -27 17 0 V40 L64 67 V145',K,W,6))
      else heart(0,87,1.3,true)
    }else if(cue==='meal'||cue==='mirror'){
      box(-189,-149,378,342,12,'#50372c')
      oval(-46,23,120,99,'#f3efdd');oval(-46,26,80,62,'#d8b57f')
      group(cue==='meal'?118:99-99*q,0,cue==='meal'?1:1+1.16*q,-.1,()=>{
        stroke('M0 0 V157','#c3d3d8',14)
        oval(0,-36,38,59,metallic(),W,2);oval(0,-36,32,52,'#55636e')
        oval(5,-51,9,10,'#212730');oval(5,-27,16,12,'#212730')
        stroke('M-29 -23 L17 -77','#eaf5ff',2)
      })
    }else if(cue==='photo'){
      box(-180,-145,360,349,5,'#323238')
      person(-78,-51,.65,t,true);person(80,-51,.65,t,true);heart(0,-3,.62,false)
    }else{
      for(let i=0;i<3;i++){
        const y=-127+i*107+30*(1-q)
        box(i===1?-55:-175,y,225,72,23,i===1?R:'#38383d')
        if(cue==='call')oval(-144,y+36,9,9,'#4bd884')
        stroke('M'+(i===1?-24:-118)+' '+(y+30)+' h122 M'+(i===1?-24:-118)+' '+(y+44)+' h74',W,4)
      }
    }
  }
  function metallic(){return grad(-38,-70,38,20,'#edf6f8','#8594a4','#e5edef')}
  window.renderShot=(frame,i)=>{
    const shot=film.shots[i], f=film.layout.frames[i], t=frame/30
    const u=Math.max(0,t-shot.start), span=(film.shots[i+1]?.start||0)-shot.start
    const q=1-Math.pow(1-Math.min(1,u/(span>0?Math.min(1.35,span*.92):1.18)),3)
    c.lineCap=c.lineJoin='round'
    const opening=f.part<2
    if(opening){
      lab()
      group(360,636+Math.sin(3*t)*5,1.03+.12*q+.14*(i%2),f.part===0?-.17+.07*q:.04*sin(u*3),()=>object(film.layout.object,q,t,f.part===1))
    }else{
      night()
      if(f.cue==='loop'){
        heart(360,541,2.72,true)
        group(360,730-115*q,.39+.28*q,-.24,()=>object(film.layout.object,q,t,false))
      }else if(['turn','mute','heal'].includes(f.cue)){
        const calm=f.cue==='heal'
        person(183,612,1.10,t,calm)
        heart(475,674,1.64+.07*sin(7*t),!calm)
        if(f.cue==='mute')group(474,451,1+.05*sin(t*4),0,()=>{
          stroke('M-70 51 Q-46 27 -46 -15 A46 46 0 0 1 46 -15 Q46 27 70 51 Z M-14 66 Q0 94 14 66',W,8)
          stroke('M-73 -72 L'+(-73+q*146)+' '+(-72+q*144),R,12)
        })
      }else group(360,653+39*(1-q),.96+.04*q,0,()=>screen(f.cue,q,t,shot))
    }
    const sub=shot.sub||shot.say
    if(shot.headline && shot.headline!==sub)text(shot.headline,360,221+8*(1-q),64,f.part===4?R:W,620,8)
    else if(opening && i===0)text('เคยสงสัยไหม?',360,218,60,W,620,8)
    text(sub,360,1094,sub.length>24?43:51,W,632,9)
    return c.canvas.toDataURL('image/jpeg',.94).split(',')[1]
  }
})()
