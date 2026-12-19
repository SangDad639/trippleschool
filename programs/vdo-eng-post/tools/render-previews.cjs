// Rebuild the offline GIF files from the canvas scenes in motion.html.
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const { pathToFileURL } = require('node:url')
const path = require('node:path')
const fs = require('node:fs')
const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright')
const ids = [1,2,3,5,9,10,11,12,15,16,19,20,21,22,23,24,25,26,27,28,31,32]
async function render(){
 const browser = await chromium.launch({channel:'chrome',headless:true})
 try{
  const page = await browser.newPage()
  page.on('pageerror',err=>console.error(err))
  await page.goto(pathToFileURL(path.join(__dirname,'motion.html')).href)
  await page.evaluate(()=>document.fonts.load('26px Kanit'))
  const dir=path.join(__dirname,'../previews')
  fs.mkdirSync(dir,{recursive:true})
  for (const id of ids) {
   if(process.argv[2]&&!process.argv.slice(2).includes(String(id)))continue
   const file=path.join(dir,id+'.gif')
   const p=spawn(process.env.FFMPEG || 'ffmpeg',['-v','error','-y','-f','image2pipe','-framerate','10','-i','pipe:0','-filter_complex','split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle','-loop','0',file],{stdio:['pipe','inherit','inherit']})
   const done=once(p,'exit')
   for(let i=0;i<60;i++){
    const data=await page.evaluate(([id,t])=>{draw(id,t);return can.toDataURL().split(',')[1]},[id,i/10])
    if(!p.stdin.write(Buffer.from(data,'base64')))await once(p.stdin,'drain')
   }
   p.stdin.end()
   if((await done)[0]!==0)throw new Error('Render failed '+id)
   console.log(id,fs.statSync(file).size)
  }
 }finally{await browser.close()}
}
render().catch(e=>{console.error(e);process.exitCode=1})
