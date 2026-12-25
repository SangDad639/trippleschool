"""Shared template catalog for deployment behind HTTPS."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
from urllib.parse import urlsplit
from providers import read, write
APP=Path(__file__).resolve().parent
ADMIN="""<!doctype html><html lang="th"><meta charset="utf-8"><title>Template Hub</title>
<style>body{font:16px system-ui;background:#141619;color:#eee;max-width:900px;margin:40px auto}input,textarea,button,select{font:inherit;box-sizing:border-box;padding:12px;background:#22262c;color:inherit;border:1px solid #555;border-radius:8px;width:100%;margin:8px 0}button{background:#b76712}textarea{height:240px}label{display:block;margin-top:18px}img{max-width:240px}</style>
<h1>คลังเทมเพลตกลาง</h1><p>แก้ Prompt และภาพตัวอย่างที่นี่ แล้วโปรแกรมต่าง ๆ โหลดคลังเดียวกัน</p>
<label>Admin token<input id="token" type="password"></label>
<label>เลือกเทมเพลต<select id="select"></select></label><button id="new">＋ เพิ่มเทมเพลต</button>
<label>ชื่อ<input id="name"></label><label>System Prompt<textarea id="prompt"></textarea></label>
<label>ภาพตัวอย่าง JPG / PNG / WebP<input id="image" type="file" accept="image/jpeg,image/png,image/webp"></label><img id="preview" alt="ภาพตัวอย่าง">
<button id="save">บันทึก</button><p id="message" role="status"></p>
<script>
let catalog,selected;
const $=id=>document.getElementById(id);
async function load(id){catalog=await(await fetch('/catalog')).json();$('select').innerHTML=catalog.templates.map(t=>'<option value="'+t.id+'"></option>').join('');[...$('select').options].forEach((o,i)=>o.textContent=catalog.templates[i].name);$('select').value=id||catalog.templates[0]?.id||'';choose()}
function choose(){selected=catalog.templates.find(t=>t.id===$('select').value);$('name').value=selected?.name||'';$('prompt').value=selected?.prompt||'';$('preview').src=selected?.preview||''}
$('select').onchange=choose;
$('new').onclick=()=>{$('select').value='';choose()};
$('save').onclick=async()=>{try{let image='';const file=$('image').files[0];if(file){if(file.size>8*1024*1024)throw Error('ภาพใหญ่เกิน 8 MB');image=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)})}
const res=await fetch('/template',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+$('token').value},body:JSON.stringify({id:selected?.id||'',name:$('name').value,prompt:$('prompt').value,image})});const data=await res.json();if(!res.ok)throw Error(data.error);await load(data.id);$('image').value='';$('message').textContent='บันทึกแล้ว'}catch(e){$('message').textContent=e.message}};
load();
</script></html>"""
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,data,code=200,mime="application/json; charset=utf-8"):
        raw=data.encode() if isinstance(data,str) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/":return self.reply(ADMIN,mime="text/html; charset=utf-8")
        if path=="/catalog":
            data=read(self.server.root/"catalog.json")
            for t in data["templates"]:t["preview"]=self.server.public_url+"/assets/"+Path(t["preview"]).name
            return self.reply(data)
        if re.fullmatch(r"/assets/[a-zA-Z0-9_-]+\.(jpg|png|webp)",path):
            file=self.server.root/path.lstrip("/")
            if file.exists():
                raw=file.read_bytes()
                self.send_response(200);self.send_header("Content-Type","image/"+("jpeg" if file.suffix==".jpg" else file.suffix[1:]));self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw);return
        self.reply({"error":"Not found"},404)
    def do_POST(self):
        if self.path!="/template":return self.reply({"error":"Not found"},404)
        supplied=self.headers.get("Authorization","")
        if not secrets.compare_digest(supplied,"Bearer "+self.server.token):return self.reply({"error":"Admin token ไม่ถูกต้อง"},403)
        try:
            length=int(self.headers.get("Content-Length",0))
            if not 0<length<12000000:raise ValueError("ข้อมูลใหญ่เกินไป")
            v=json.loads(self.rfile.read(length))
            identifier=v.get("id") or secrets.token_hex(12)
            if not re.fullmatch("[a-zA-Z0-9_-]{1,80}",identifier):raise ValueError("รหัสไม่ถูกต้อง")
            if any(not isinstance(v.get(k),str) or not 1<=len(v[k])<=16000 for k in ("name","prompt")):raise ValueError("กรอกชื่อและ Prompt")
            with self.server.lock:
                data=read(self.server.root/"catalog.json")
                old=next((t for t in data["templates"] if t["id"]==identifier),None)
                preview=old["preview"] if old else None
                if v.get("image"):
                    from PIL import Image
                    raw=base64.b64decode(v["image"].split(",",1)[1],validate=True)
                    im=Image.open(BytesIO(raw))
                    if im.width*im.height>40000000:raise ValueError("รูปใหญ่เกินไป")
                    im=im.convert("RGB");im.thumbnail((1200,1200))
                    preview="assets/"+identifier+".jpg"
                    im.save(self.server.root/preview,quality=90)
                if not preview:raise ValueError("เพิ่มภาพตัวอย่าง")
                item=dict(id=identifier,name=v["name"],prompt=v["prompt"],preview=preview)
                data["templates"]=[t for t in data["templates"] if t["id"]!=identifier]+[item]
                write(self.server.root/"catalog.json",data)
            self.reply({"id":identifier})
        except (ValueError,KeyError,TypeError,OSError) as exc:self.reply({"error":str(exc)},400)
def main():
    import threading
    import sys
    sys.path.insert(0,str(APP/".deps"))
    p=argparse.ArgumentParser()
    p.add_argument("--root",default=str(APP/"data"/"template-hub"))
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8877)
    p.add_argument("--public-url",required=True)
    args=p.parse_args()
    root=Path(args.root);(root/"assets").mkdir(parents=True,exist_ok=True)
    if not (root/"catalog.json").exists():
        shutil.copyfile(APP/"catalog.json",root/"catalog.json")
        for file in (APP/"assets").glob("*.jpg"):shutil.copyfile(file,root/"assets"/file.name)
    keyfile=root/"admin-token.local.txt"
    if not keyfile.exists():keyfile.write_text(secrets.token_urlsafe(32),encoding="utf8")
    server=ThreadingHTTPServer((args.host,args.port),Handler)
    server.root=root;server.lock=threading.Lock();server.token=keyfile.read_text("utf8").strip();server.public_url=args.public_url.rstrip("/")
    print(f"Template Hub http://{args.host}:{args.port}/ Admin token stored in {keyfile}",flush=True)
    server.serve_forever()
if __name__=="__main__":main()

