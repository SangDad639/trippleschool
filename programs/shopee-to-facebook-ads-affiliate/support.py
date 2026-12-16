"""Shopee to Facebook Ads Affiliate reports through MV Studio's existing team feedback service."""
import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import threading
import urllib.error
import urllib.request
import uuid

from PIL import Image
from core import ROOT, now, project, read, write

NAME = "Shopee to Facebook Ads Affiliate"
MV_ROOT = Path(os.environ.get("MV_STUDIO_ROOT",
    str(Path.home()/"Downloads"/"MV studio"/"MV Studio")))
API = "https://be-production-0eef4.up.railway.app/api/mvstudio/feedback"
STORE = ROOT/"feedback"
SEND_LOCK = threading.Lock()
MAX_BYTES = 4*1024*1024
TYPES = {"image/png":"PNG","image/jpeg":"JPEG","image/webp":"WEBP","image/gif":"GIF"}


def account():
    try:
        value = read(MV_ROOT/".account.json")
    except (OSError,ValueError):
        value = {}
    if not all(isinstance(value.get(k),str) and value[k].strip()
               for k in ("email","token","device_id")):
        raise ValueError("เข้าสู่ระบบ Triple School ใน MV Studio ก่อน แล้วกลับมาส่งรายงานได้เลย")
    return value


def scope(acc):
    return hashlib.sha256(acc["email"].strip().casefold().encode()).hexdigest()


def scrub(text, acc=None):
    value = str(text)
    if acc and acc.get("token"):
        value = value.replace(acc["token"],"<hidden>")
    value = re.sub(r"(?i)bearer\s+[a-z0-9._~+/=-]+","Bearer <hidden>",value)
    value = re.sub(r"\beyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+","<hidden>",value)
    value = re.sub(r"(?i)(password|token|cookie|secret|authorization|api[_-]?key)([\s\"'=:\\]+)[^\s\"',}]+",
                   r"\1\2<hidden>",value)
    for home in (str(Path.home()),Path.home().as_posix()):
        value=value.replace(home,"~").replace(home.replace("\\","\\\\"),"~")
    return value


def context(key, step):
    info={"program":NAME,"screen":str(step)[:60]}
    if isinstance(key,str) and re.fullmatch("[a-f0-9]{12}",key):
        try:
            d=project(key)
            status=read(d/"status.json") if (d/"status.json").exists() else {}
            info.update(project=key,state=status.get("state",""),stage=status.get("stage",""),
                        message=str(status.get("message",""))[:500])
        except (OSError,ValueError):
            pass
    return info


def logs(key):
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{12}",key):
        return ""
    try:
        return "\n".join((project(key)/"events.jsonl").read_text(encoding="utf8").splitlines()[-30:])[-15000:]
    except (OSError,ValueError):
        return ""


def images(raw):
    if not isinstance(raw,list) or len(raw)>5:
        raise ValueError("แนบภาพได้ไม่เกิน 5 ภาพ")
    result=[]
    for item in raw:
        if not isinstance(item,dict) or item.get("type") not in TYPES or not isinstance(item.get("data"),str):
            raise ValueError("รองรับภาพ PNG, JPG, WebP และ GIF")
        if len(item["data"]) > (MAX_BYTES+2)//3*4:
            raise ValueError("ภาพละไม่เกิน 4 MB")
        try:
            data=base64.b64decode(item["data"],validate=True)
            if not data or len(data)>MAX_BYTES:
                raise ValueError("ภาพละไม่เกิน 4 MB")
            with Image.open(BytesIO(data)) as im:
                if im.format!=TYPES[item["type"]] or im.width*im.height>20_000_000:
                    raise ValueError("ไฟล์ภาพไม่ถูกต้องหรือมีขนาดใหญ่เกินไป")
                im.verify()
        except (OSError,SyntaxError,ValueError,Image.DecompressionBombError) as error:
            raise ValueError("อ่านไฟล์ภาพไม่ได้") from error
        result.append(dict(type=item["type"],data=item["data"]))
    return result


def request(acc, body):
    payload=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
    version=(MV_ROOT/"VERSION").read_text(encoding="utf8").strip() if (MV_ROOT/"VERSION").exists() else ""
    req=urllib.request.Request(API,data=payload,method="POST",
        headers={"Content-Type":"application/json","Authorization":"Bearer "+acc["token"],
                 "X-Device-Id":acc["device_id"],"X-App-Version":version})
    try:
        with urllib.request.urlopen(req,timeout=25) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as error:
        if error.code==401:
            raise ValueError("บัญชีทีมงานหมดอายุ เข้าสู่ระบบ MV Studio อีกครั้งแล้วกดส่งใหม่") from error
        raise ValueError("ทีมงานยังรับรายงานไม่สำเร็จ ลองส่งรายงานเดิมอีกครั้ง") from error
    except (urllib.error.URLError,OSError,ValueError) as error:
        raise ValueError("ยังไม่ได้รับเลขรายงาน ตรวจอินเทอร์เน็ตแล้วกดส่งรายงานเดิมอีกครั้ง") from error


def status():
    try:
        acc=account()
    except ValueError as error:
        return dict(connected=False,note=str(error),reports=[])
    reports=[]
    for path in (STORE/scope(acc)).glob("*.json"):
        row=read(path)
        reports.append(dict(title=row["title"],time=row["time"],id=row.get("remote_id"),
                            requestId=path.stem,state="sent" if row.get("remote_id") else "pending"))
    reports.sort(key=lambda r:r["time"],reverse=True)
    return dict(connected=True,note="ใช้ช่องทางทีมงานเดียวกับ MV Studio",reports=reports[:20])


def deliver(acc, file, record):
    if record.get("remote_id"):
        return dict(ok=True,id=record["remote_id"])
    result=request(acc,record["payload"])
    remote_id=result.get("id") if isinstance(result,dict) else None
    if isinstance(remote_id,bool) or not isinstance(remote_id,(int,str)) or not str(remote_id).isdigit():
        raise ValueError("ทีมงานยังไม่ส่งเลขรายงานกลับมา กดส่งรายงานเดิมอีกครั้งได้")
    record["remote_id"]=remote_id
    write(file,record)
    return dict(ok=True,id=remote_id)


def retry(key):
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",key):
        raise ValueError("รหัสรายงานไม่ถูกต้อง")
    with SEND_LOCK:
        acc=account()
        file=STORE/scope(acc)/(key+".json")
        if not file.exists():
            raise ValueError("ไม่พบรายงานของบัญชีนี้")
        return deliver(acc,file,read(file))


def send(value):
    if not isinstance(value,dict):
        raise ValueError("ข้อมูลรายงานไม่ถูกต้อง")
    key=value.get("requestId")
    try:
        if str(uuid.UUID(key))!=key:
            raise ValueError()
    except (TypeError,ValueError,AttributeError):
        raise ValueError("รหัสรายงานไม่ถูกต้อง")
    kind=value.get("kind")
    title=value.get("title","")
    text=value.get("text","")
    if kind not in ("bug","idea") or not isinstance(title,str) or not 1<=len(title.strip())<=160:
        raise ValueError("กรอกหัวข้อ 1–160 ตัวอักษร")
    if not isinstance(text,str) or not 1<=len(text.strip())<=3500:
        raise ValueError("กรอกรายละเอียด 1–3,500 ตัวอักษร")
    if type(value.get("includeLog",False)) is not bool:
        raise ValueError("เลือกว่าต้องการแนบประวัติการทำงานหรือไม่")
    attached=images(value.get("images",[]))
    with SEND_LOCK:
        acc=account()
        file=STORE/scope(acc)/(key+".json")
        digest=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
        if file.exists():
            record=read(file)
            if digest!=record["digest"]:
                raise ValueError("รายงานนี้เริ่มส่งแล้ว กรุณาส่งข้อมูลเดิมซ้ำก่อนสร้างรายงานใหม่")
            if record.get("remote_id"):
                return dict(ok=True,id=record["remote_id"])
        else:
            info=context(value.get("project"),value.get("screen",""))
            report_title="["+NAME+"] "+scrub(title.strip(),acc)
            summary=NAME+"\n"+scrub(json.dumps(info,ensure_ascii=False),acc)
            payload=dict(requestId=key,kind=kind,title=report_title,summary=summary,
                userMessage=scrub(text.strip(),acc),steps="",tried="",
                images=attached,log=scrub(logs(value.get("project")),acc) if value.get("includeLog") else "",
                app=dict(version=NAME+" dev",os=platform.system()+" "+platform.release(),agent=""))
            record=dict(time=now().isoformat(),title=report_title,digest=digest,payload=payload)
            write(file,record)
        return deliver(acc,file,record)
