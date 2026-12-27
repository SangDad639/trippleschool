"""Durable per-page queue. Publication and comment receipts are separate checkpoints."""
import copy
import json
import os
import random
import re
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from folder_lock import lock_folder
from product_rules import validate_product_rules
from template_center import is_album

BKK = timezone(timedelta(hours=7))
HUMAN = {"login", "captcha", "credit"}
TERMINAL = {"done", "review", "cancelled"}
FORMATS = ("single", "album", "video")
TEMPLATE_WAIT = 20  # วินาทีระหว่างรอคลังเทมเพลตซิงก์ครั้งแรก
def uid():
    return uuid.uuid4().hex
def moment():
    return datetime.now(BKK)
def validate_schedule(s):
    times = s.get("times", [])
    if not 1 <= len(times) <= 1440 or len(set(times)) != len(times):
        raise ValueError("เวลาโพสต์ต้องไม่ซ้ำและมีอย่างน้อย 1 รอบ")
    if any(not isinstance(t, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t) for t in times):
        raise ValueError("เวลาไม่ถูกต้อง")
    for key, hi in (("lead",1440),("jitter",15)):
        if type(s.get(key)) is not int or not 0 <= s[key] <= hi:
            raise ValueError("ค่าระยะเวลาไม่ถูกต้อง")
    return {"times":sorted(times),"lead":s["lead"],"jitter":s["jitter"]}

def row_format(row):
    """หนึ่ง Row ใช้รูปแบบโพสต์เดียว"""
    formats=row.get("formats") or ["single"]
    return formats[0] if formats[0] in FORMATS else "single"
def validate_formats(value):
    if not isinstance(value,list) or len(value)!=1 or value[0] not in FORMATS:
        raise ValueError("เลือกรูปแบบโพสต์อย่างใดอย่างหนึ่ง")
    return list(value)
def format_name(kind):return {"single":"ภาพเดี่ยว","album":"ชุด 4 ภาพ","video":"วิดีโอ"}[kind]
def of_format(state,designs,kind):
    """เฉพาะเทมเพลตชนิดเดียวกับรูปแบบโพสต์ของ Row"""
    albums=set(state.get("album",[]))
    videos=set(state.get("video",[]))
    return [x for x in designs if ("video" if x in videos else "album" if x in albums else "single")==kind]

def validate_seen(value):
    if (not isinstance(value,list) or len(value)>1000
            or any(not isinstance(x,str) or len(x)>120 for x in value)):
        raise ValueError("รายการเทมเพลตไม่ถูกต้อง")
    return list(dict.fromkeys(value))

def launch_order(tasks):
    """งานโพสต์และคอมเมนต์ได้บัญชีก่อนภาพถัดไปของชุด 4 ภาพ · ไม่มีชุดค้างอยู่ = ลำดับเดิม"""
    if not any(t["stage"]=="render" and t.get("shotsDone") for t in tasks):return tasks
    return sorted(tasks,key=lambda t:t["stage"] not in {"publish","comment"})

class Engine:
    def __init__(self, root, provider=None, *, wait_for_run=False, allowed=None, data_lock=None):
        self.allowed = allowed
        self.root = Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        # Claimed before anything below reads or rewrites saved work. start.py claims it
        # even earlier, before it takes the port, and hands the claim over.
        self.data_lock = lock_folder(self.root) if data_lock is None else data_lock
        self.lock = threading.RLock()
        self.sql = sqlite3.connect(self.root/"state.sqlite",check_same_thread=False)
        self.sql.execute("PRAGMA journal_mode=WAL")
        self.sql.execute("CREATE TABLE IF NOT EXISTS store (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.busy = set()
        self.provider = provider
        self.closed = threading.Event()
        self.paused = False  # start.py: an update is about to close the program
        self.wake = threading.Event()
        self.wait_for_run = wait_for_run
        self.started_rows = set()
        self.started_tasks = {}
        with self.lock:
            if self.get("state") is None:
                self.put("state",dict(rows=[],accounts=[],tasks=[],presets=[
                    dict(id=uid(),name=n,times=times,lead=lead,jitter=0)
                    for n,times,lead in [
                        ("ลงเบา ๆ",["08:00","13:00","19:00"],30),
                        ("มาตรฐาน",["07:00","10:00","13:00","17:00","20:00"],60),
                        ("เน้นขาย",[f"{7+i:02}:00" for i in range(10)],60)]],
                    settings={"template_url":"","thread":""},revision=0))
            state=self.get("state")
            for t in state["tasks"]:
                if t.get("running"):
                    t["running"]=False
                    t["retryAt"]=0
                elif t["stage"]=="search" and t.get("error") and t.get("retryAt"):
                    row=next((r for r in state["rows"] if r["id"]==t["row"]),None)
                    if row and not row.get("hold") and (row["active"] or t["test"]) and self.previous_rule_miss(t):
                        self.hold_rules(row,t)
            self.put("state",state)
    def previous_rule_miss(self,t):
        """Recognize pre-upgrade retries only when the stored search backs them up."""
        if not re.fullmatch(r"[a-f0-9]{32}",t["id"]):return False
        try:
            preview=json.loads((self.root/"tasks"/t["id"]/"product-preview.json").read_text(encoding="utf8"))
        except (OSError,ValueError):return False
        if not isinstance(preview,dict) or preview.get("message")!=t["error"]:return False
        items=preview.get("items")
        if not isinstance(items,list) or not items or not all(isinstance(i,dict) and i.get("reason") for i in items):return False
        return (t["error"].startswith("ยังไม่มีสินค้า Affiliate ผ่านกฎ") or
                t["error"].startswith("หน้ารายละเอียดสินค้าไม่ผ่านกฎ · ")) and any(
                    not i.get("immutableReason") or i.get("relevance") for i in items)
    def hold_rules(self,row,task):
        task["retryAt"]=0
        row.update(hold="rules",ruleHold={"taskId":task["id"],"token":uid()})
        self.event(row,"รอแก้กฎสินค้า · ไม่พบสินค้าที่ผ่านกฎ พักการค้นหาแล้ว")
    def get(self,key):
        result=self.sql.execute("SELECT value FROM store WHERE key=?",(key,)).fetchone()
        return json.loads(result[0]) if result else None
    def put(self,key,value):
        self.sql.execute("INSERT OR REPLACE INTO store VALUES (?,?)",(key,json.dumps(value,ensure_ascii=False)))
        self.sql.commit()
    def snapshot(self):
        with self.lock:
            return self.get("state")
    def waiting_for_run(self,row_id):
        """The startup execution gate is virtual and never rewrites saved work."""
        with self.lock:
            return (self.wait_for_run and row_id not in self.started_rows
                    and row_id not in self.started_tasks.values())
    def execution_enabled(self,row_id,task_id=None):
        return (not self.wait_for_run or row_id in self.started_rows
                or task_id is not None and self.started_tasks.get(task_id)==row_id)
    def event(self,r,text):
        r.setdefault("events",[]).insert(0,dict(at=moment().isoformat(),text=text))
        del r["events"][150:]
    def commit(self,s):
        s["revision"]+=1
        self.put("state",s)
    def action(self,p):
        with self.lock:
            s=self.get("state")
            act=p["action"]
            result={"ok":True}
            activation=None
            reset_activation=None
            launch_request=None
            row=next((r for r in s["rows"] if r["id"]==p.get("id")),None)
            if act=="add":
                row=dict(id=uid(),name="",photo="",tm="",fb="",ai="",page="",
                    schedule=dict(times=["09:00"],lead=60,jitter=0),rule="",commission=0,
                    repeat=30,extra=False,flash=False,designs=[],styles=[],custom="",linkPlacement="comment",
                    formats=["single"],autoTemplates=False,seenTemplates=[],active=False,events=[])
                s["rows"].append(row)
            elif act=="retryRules":
                if not row or row.get("hold")!="rules" or not row.get("ruleHold") or p.get("ruleHold")!=row["ruleHold"]:
                    raise ValueError("สถานะงานเปลี่ยนแล้ว กรุณาเปิดกฎสินค้าอีกครั้ง")
                task=next((t for t in s["tasks"] if t["row"]==row["id"] and t["id"]==row["ruleHold"]["taskId"]),None)
                if not task or task["stage"]!="search" or task["running"]:
                    raise ValueError("งานนี้ไม่อยู่ในขั้นค้นหาสินค้าแล้ว")
                rules=validate_product_rules(p.get("productRules"))
                self.ready(s,row)
                if any(row[k]!=task["config"][k] for k in ("tm","fb","ai","page")):
                    raise ValueError("บัญชีหรือเพจเปลี่ยนไป กรุณาหยุดงานเดิมก่อน")
                changes=dict(productRules=rules,repeat=rules["repeat"],commission=rules["rate"])
                row.update(changes)
                for queued in s["tasks"]:
                    if queued["row"]!=row["id"] or queued["stage"]!="search" or queued["running"]:continue
                    if queued is task or (not queued["test"] and not queued.get("attempts") and not queued.get("templateLocked")):
                        queued["config"].update(changes)
                task.update(retryAt=0,attempts=0)
                task.pop("error",None)
                row.pop("hold")
                row.pop("ruleHold")
                if task["test"]:
                    activation=("task",task["id"])
                else:
                    row["active"]=True
                    activation=("row",row["id"])
                result.update(taskId=task["id"])
                self.event(row,"บันทึกกฎแล้ว · ค้นหาสินค้าใหม่ในงานเดิม")
            elif act=="row":
                if not row: raise ValueError("ไม่พบ Row")
                if row.get("hold")=="rules" and set(p["value"]) & {"tm","fb","ai","page","rule","productRules","commission","repeat"}:
                    raise ValueError("แก้กฎผ่านหน้ารอแก้กฎสินค้า หรือหยุดงานเดิมก่อนเปลี่ยนบัญชี")
                if row["active"] or any(t.get("running") and t["row"]==row["id"] for t in s["tasks"]):
                    raise ValueError("พัก Row ก่อนแก้การตั้งค่า")
                v=p["value"]
                allowed={"name","photo","tm","fb","ai","page","schedule","rule","commission","repeat","extra","flash","designs","styles","custom","productRules","linkPlacement","formats","autoTemplates","seenTemplates"}
                for k in allowed & v.keys():
                    row[k]=v[k]
                if "productRules" in v:
                    row["productRules"]=validate_product_rules(row["productRules"])
                    row["repeat"]=row["productRules"]["repeat"]
                    row["commission"]=row["productRules"]["rate"]
                if row.get("linkPlacement","comment") not in {"comment","caption"}:
                    raise ValueError("เลือกตำแหน่งลิงก์ในโพสต์หรือคอมเมนต์แรก")
                row["formats"]=validate_formats(v["formats"]) if "formats" in v else [row_format(row)]
                row["seenTemplates"]=validate_seen(row.get("seenTemplates",[]))
                if type(row.setdefault("autoTemplates",False)) is not bool:
                    raise ValueError("ตัวเลือกเทมเพลตใหม่ไม่ถูกต้อง")
                row["schedule"]=validate_schedule(row["schedule"])
                for k in ("tm","fb","ai"):
                    if row[k] and not any(a["id"]==row[k] and a["service"]==k for a in s["accounts"]):
                        raise ValueError("บัญชีไม่ถูกต้อง")
                if row["page"]:
                    account=next((a for a in s["accounts"] if a["id"]==row["fb"]),{})
                    if not any(x["id"]==row["page"] for x in account.get("pages",[])):
                        raise ValueError("เพจไม่อยู่ในบัญชีที่เลือก")
                if any(type(row[k]) is not str or len(row[k])>12000 for k in ("name","rule","custom")):
                    raise ValueError("ข้อความไม่ถูกต้อง")
                if not isinstance(row["photo"],str) or len(row["photo"])>150000:
                    raise ValueError("รูปโปรไฟล์ใหญ่เกินไป")
                if row["photo"] and not re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+",row["photo"]):
                    raise ValueError("รูปโปรไฟล์ไม่ถูกต้อง")
                if type(row["repeat"]) is not int or not 0<=row["repeat"]<=3650:
                    raise ValueError("วันป้องกันซ้ำไม่ถูกต้อง")
                if not isinstance(row["commission"],(int,float)) or not 0<=row["commission"]<=100:
                    raise ValueError("ค่าคอมไม่ถูกต้อง")
            elif act=="preset":
                item=dict(p["value"])
                item.update(validate_schedule(item))
                if not isinstance(item.get("name"),str) or not 1<=len(item["name"].strip())<=60:
                    raise ValueError("ระบุชื่อ Preset")
                item["id"]=item.get("id") or uid()
                if any(x["name"]==item["name"] and x["id"]!=item["id"] for x in s["presets"]):
                    raise ValueError("ชื่อ Preset ซ้ำ")
                s["presets"]=[x for x in s["presets"] if x["id"]!=item["id"]]+[item]
            elif act=="deletePreset":
                s["presets"]=[x for x in s["presets"] if x["id"]!=p["id"]]
            elif act=="challenge":
                if not row: raise ValueError("ไม่พบ Row")
                code=str(random.SystemRandom().randrange(1000,10000))
                self.put("delete:"+row["id"],dict(code=code,expires=time.time()+120))
                return {"code":code}
            elif act=="delete":
                code=self.get("delete:"+p["id"]) or {}
                if code.get("code")!=p.get("code") or code.get("expires",0)<time.time():
                    raise ValueError("รหัสไม่ถูกต้องหรือหมดอายุ")
                if any(t.get("running") and t["row"]==p["id"] for t in s["tasks"]):
                    raise ValueError("กำลังจบขั้นตอนปัจจุบัน กรุณาพักก่อนลบ")
                s["rows"]=[r for r in s["rows"] if r["id"]!=p["id"]]
                s["tasks"]=[t for t in s["tasks"] if t["row"]!=p["id"] or t["stage"] in {"done","cancelled"}]
                self.put("delete:"+p["id"],{})
            elif act=="cancelTask":
                if not row:raise ValueError("ไม่พบ Row")
                task=next((t for t in s["tasks"] if t["id"]==p.get("taskId")
                           and t["row"]==row["id"]),None)
                if task is None:raise ValueError("ไม่พบงานของ Row นี้")
                if task["stage"] in {"done","review"}:raise ValueError("งานนี้จบแล้ว")
                if task["stage"]!="cancelled":
                    task.update(cancelledFrom=task["stage"],cancelledAt=moment().isoformat(),stage="cancelled")
                    self.event(row,"หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้ตรวจสอบ")
                if row.get("ruleHold",{}).get("taskId")==task["id"]:
                    row.pop("ruleHold",None)
                    row.pop("hold",None)
                row["active"]=False
                row["pausedAt"]=moment().isoformat()
                activation=("pause",row["id"])
                result.update(taskId=task["id"],stage="cancelled")
            elif act in {"run","test","resume","pause"}:
                if not row: raise ValueError("ไม่พบ Row")
                if row.get("hold")=="rules" and act!="pause":
                    raise ValueError("กรุณาแก้กฎสินค้าแล้วกดบันทึกและค้นหาใหม่")
                if act in {"run","test"} and "requestId" in p:
                    request_id=p["requestId"]
                    if not isinstance(request_id,str) or not re.fullmatch(r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}",request_id):
                        raise ValueError("รหัสคำสั่งเริ่มงานไม่ถูกต้อง")
                    intent={"action":act,"fresh":p.get("fresh") is True,"publish":act=="test" and p.get("publish") is True}
                    launch_request={"row":row["id"],"requestId":request_id.lower(),"intent":intent}
                    previous=next((entry for entry in s.get("launchRequests",[]) if entry["row"]==row["id"]
                                   and entry["requestId"]==launch_request["requestId"]),None)
                    if previous:
                        if previous["intent"]!=intent:raise ValueError("รหัสคำสั่งนี้ถูกใช้เริ่มงานอีกแบบแล้ว")
                        same_generation=previous.get("generation",previous["result"].get("flowGeneration"))==row.get("flowGeneration")
                        if same_generation and previous.get("pausedAt")==row.get("pausedAt"):
                            if act=="test":
                                accepted=next((t for t in s["tasks"] if t["id"]==previous["result"].get("taskId")
                                               and t["row"]==row["id"] and t["stage"] not in TERMINAL),None)
                                if accepted:self.started_tasks[accepted["id"]]=row["id"]
                            elif row["active"]:self.started_rows.add(row["id"])
                            self.wake.set()
                        return copy.deepcopy(previous["result"])
                if act=="pause":
                    row["active"]=False
                    row["pausedAt"]=moment().isoformat()
                    activation=("pause",row["id"])
                    self.event(row,"พักงานหลังจบขั้นตอนปัจจุบัน")
                else:
                    self.ready(s,row)
                    row.pop("hold",None)
                    if act in {"run","test"} and p.get("fresh") is True:
                        cancelled=0
                        for task in s["tasks"]:
                            if task["row"]==row["id"] and task["stage"] not in TERMINAL:
                                task.update(cancelledFrom=task["stage"],cancelledAt=moment().isoformat(),stage="cancelled")
                                cancelled+=1
                        row["active"]=False
                        row["flowGeneration"]=uid()
                        reset_activation=row["id"]
                        result.update(fresh=True,cancelledCount=cancelled,flowGeneration=row["flowGeneration"])
                        self.event(row,"เริ่ม Flow ใหม่ตั้งแต่ค้นหาสินค้า เก็บประวัติและหลักฐานงานเดิมไว้")
                    # Resuming a held one-off test must not enable daily publication.
                    if act=="run":
                        row["active"]=True
                        activation=("row",row["id"])
                    elif act=="test":
                        pending=next((t for t in s["tasks"] if t["row"]==row["id"]
                                      and t.get("test") and t["stage"] not in TERMINAL),None)
                        publish=p.get("publish") is True
                        if pending and bool(pending.get("publish"))!=publish:
                            raise ValueError("มีงานทดสอบอีกโหมดค้างอยู่ กรุณาดูผลลัพธ์หรือทำงานเดิมต่อก่อน")
                        reused=pending is not None
                        if pending:
                            pending["retryAt"]=0
                        else:
                            self.enqueue(s,row,moment(),True,publish)
                            pending=s["tasks"][-1]
                        result.update(taskId=pending["id"],reused=reused)
                        activation=("task",pending["id"])
                    elif act=="resume":
                        for t in s["tasks"]:
                            if t["row"]==row["id"]: t["retryAt"]=0
                        activation=("row",row["id"])
                    self.event(row,"ทำงานทดสอบเดิมต่อ" if result.get("reused") else
                               {"run":"ทำงานตามตาราง","test":"เริ่มทดสอบ 1 ครั้ง","resume":"ทำงานเดิมต่อ"}[act])
            elif act=="settings":
                v=p["value"]
                s["settings"]={k:str(v.get(k,""))[:2000] for k in ("template_url","thread")}
            elif act=="account":
                if p.get("service") not in {"tm","fb","ai"}: raise ValueError("บริการไม่ถูกต้อง")
                name=str(p.get("name","")).strip()
                if not name or len(name)>80: raise ValueError("ระบุชื่อบัญชี")
                a=dict(id=uid(),service=p["service"],name=name,connected=False,pages=[])
                s["accounts"].append(a)
                self.commit(s)
                return a
            elif act=="deleteAccount":
                account=next((a for a in s["accounts"] if a["id"]==p.get("id")),None)
                if not account:raise ValueError("ไม่พบบัญชี")
                if any(account["id"] in [r[k] for k in ("tm","fb","ai")] for r in s["rows"]):
                    raise ValueError("บัญชีนี้ใช้อยู่ใน Flow กรุณาเปลี่ยนบัญชีใน Row นั้นก่อนลบ")
                archive={**account,"connected":False,"error":"","removedAt":moment().isoformat()}
                s.setdefault("removedAccounts",[]).append(archive)
                s["accounts"]=[a for a in s["accounts"] if a["id"]!=account["id"]]
            elif act=="restoreAccount":
                account=next((a for a in s.get("removedAccounts",[]) if a["id"]==p.get("id")),None)
                if not account:raise ValueError("ไม่พบบัญชีที่ลบ")
                account.pop("removedAt",None)
                s["accounts"].append(account)
                s["removedAccounts"]=[a for a in s["removedAccounts"] if a["id"]!=account["id"]]
            else: raise ValueError("คำสั่งไม่ถูกต้อง")
            if launch_request:
                launch_request.update(generation=row.get("flowGeneration"),pausedAt=row.get("pausedAt"))
                launch_request["result"]=copy.deepcopy(result)
                s["launchRequests"]=(s.get("launchRequests",[])+[launch_request])[-100:]
            self.commit(s)
            if reset_activation:
                self.started_rows.discard(reset_activation)
                self.started_tasks={t:r for t,r in self.started_tasks.items() if r!=reset_activation}
            if activation:
                kind,key=activation
                if kind=="row":self.started_rows.add(key)
                elif kind=="task":self.started_tasks[key]=row["id"]
                else:
                    self.started_rows.discard(key)
                    self.started_tasks={t:r for t,r in self.started_tasks.items() if r!=key}
                self.wake.set()
            return result
    def ready(self,s,r):
        for key in ("tm","fb","ai"):
            if not any(a["id"]==r[key] and a.get("connected") for a in s["accounts"]):
                raise ValueError("เชื่อมบัญชี Thaimart, Facebook และ Meta AI ให้ครบ")
        kind=row_format(r)
        missing=[]
        if not r["page"]:missing.append("เพจ Facebook")
        if not isinstance(r.get("productRules"),dict) and not r["rule"]:missing.append("กฎสินค้า")
        if not r["designs"]:missing.append("เทมเพลต"+format_name(kind))
        if kind!="video" and not (r["styles"] or r["custom"]):missing.append("สไตล์")
        if missing:raise ValueError("ตั้งค่าก่อนเริ่มงาน · "+" · ".join(missing))
        if not hasattr(self.provider,"template_state"):return
        try:state=self.provider.template_state()
        except (OSError,ValueError):return
        synced=state.get("videoSynced",state["synced"]) if kind=="video" else state["synced"]
        if (synced or (kind=="video" and state.get("video"))) and not of_format(state,[x for x in self.template_pool(r) if x in state["ids"]],kind):
            raise ValueError("เลือกเทมเพลต"+format_name(kind)+"อย่างน้อย 1 แบบ")
    def template_pool(self,r):
        """แบบที่เลือกไว้ + แบบใหม่จากคลังกลางที่เพิ่มหลังบันทึก Row (เมื่อเปิดใช้เทมเพลตใหม่อัตโนมัติ)
        เฉพาะชนิดที่ตรงกับรูปแบบโพสต์ · Row จำแบบของอีกชนิดไว้ให้ เผื่อเปลี่ยนกลับ"""
        if not hasattr(self.provider,"template_state"):return r["designs"]
        try:state=self.provider.template_state()
        except (OSError,ValueError):return r["designs"]  # อ่านคลังไม่ได้รอบนี้: ใช้เฉพาะแบบที่เลือกไว้
        known={*r["designs"],*r.get("seenTemplates",[])}
        new=[x for x in state["central"] if x not in known] if r.get("autoTemplates") else []
        return of_format(state,r["designs"]+new,row_format(r)) or r["designs"]
    def lock_template(self,r,t):
        """ตรึงเทมเพลตรุ่นล่าสุดตอนงานเริ่มจริง แล้วไม่เปลี่ยนอีก · คืน False เมื่อไม่เหลือแบบให้ใช้และพัก Row แล้ว"""
        if t["stage"]!="search" or t.get("templateLocked") or not hasattr(self.provider,"template_state"):return True
        design,kind=t["design"],row_format(r)
        queued=t.get("templatePin") or {}
        # ชุดที่ตรึงไว้เป็นคนละชนิดกับ Row ใช้ไม่ได้ มิฉะนั้นจำนวนภาพกับเทมเพลตจะไม่ตรงกัน
        matching=("video" if queued.get("video") else "album" if is_album(queued) else "single")==kind
        try:
            state=self.provider.template_state()
            synced=state.get("videoSynced",state["synced"]) if kind=="video" else state["synced"]
            available=set(of_format(state,state["ids"],kind))
            # อ่านคลังกลางไม่ได้ชั่วคราว ไม่ใช่การถอนเทมเพลต: ใช้ชุดที่ตรึงไว้ตอนเข้าคิว
            # (แบบที่ผูกรหัสเดิมไว้ยังเห็นในคลัง แต่เป็นของที่มากับโปรแกรม ห้ามเอามาทับของกลาง)
            usable=bool(queued) and (not hasattr(self.provider,"pin_usable") or self.provider.pin_usable(queued))
            if usable and matching and not synced and (design not in available or queued.get("source")=="template-center"):
                t.update(format=kind,templateLocked=True)
                return True
            if design not in available:
                choices=([x for x in t["config"]["designs"] if x in available]
                         or [x for x in self.template_pool(r) if x in available])
                if not choices and not synced:
                    # ยังไม่เคยได้คลังจาก Server (เช่น เพิ่งอัปเดตโปรแกรม): รอซิงก์ ไม่ใช่เทมเพลตถูกถอน
                    if not t["test"] and datetime.fromisoformat(t["at"])<=moment():
                        # เลยเวลาแล้วต้องข้าม ไม่สะสมไว้โพสต์รวดเดียวตอนคลังกลับมา
                        t.update(stage="cancelled",error="ข้ามรอบนี้ เพราะยังไม่ได้เทมเพลตจาก Server")
                        t.pop("waitingTemplates",None)
                        self.event(r,"ข้ามโพสต์ที่เลยเวลา เพราะยังไม่ได้เทมเพลตจาก Server")
                        return False
                    if not t.get("waitingTemplates"):self.event(r,"รอดึงเทมเพลตจาก Server แล้วจะทำต่อเอง")
                    t.update(waitingTemplates=True,retryAt=time.time()+TEMPLATE_WAIT)
                    return False
                if not choices:
                    r.update(hold="template",active=False,pausedAt=moment().isoformat())
                    self.started_rows.discard(r["id"])
                    self.event(r,"ไม่เหลือเทมเพลต"+format_name(kind)+"ที่ใช้ได้ เลือกเทมเพลตใหม่แล้วกดเริ่มอีกครั้ง")
                    return False
                design=random.choice(choices)
            pin=self.provider.pin_template(design)
        except (OSError,ValueError):
            # ไฟล์คลังอ่านไม่ได้รอบนี้: ทำต่อด้วยชุดเดิม ไม่ให้ Row อื่นหยุดตาม
            if not queued or matching:return True
            t["retryAt"]=time.time()+TEMPLATE_WAIT
            return False
        if design!=t["design"]:t.pop("templatePin",None)
        if isinstance(pin,dict):t["templatePin"]=pin
        t.pop("waitingTemplates",None)
        t.update(design=design,format=kind,templateLocked=True)
        return True
    def enqueue(self,s,r,at,test=False,publish=False):
        key=(r["id"]+":"+at.strftime("%Y-%m-%d:%H:%M")) if not test else uid()
        if not test and r.get("flowGeneration"):key+=":"+r["flowGeneration"]
        if any(t["key"]==key for t in s["tasks"]): return
        jitter=random.randint(-r["schedule"]["jitter"],r["schedule"]["jitter"]) if not test else 0
        at+=timedelta(minutes=jitter)
        design=random.choice(self.template_pool(r))
        task=dict(id=uid(),key=key,row=r["id"],name=r["name"],at=at.isoformat(),
            start=(at-timedelta(minutes=r["schedule"]["lead"])).isoformat(),stage="search",
            test=test,publish=publish,config=copy.deepcopy(r),renderVersion=2,attempts=0,retryAt=0,running=False,
            design=design,style=random.choice(r["styles"]) if row_format(r)!="video" and r["styles"] else None)
        task["format"]=row_format(r)
        # ตรึงเทมเพลตไว้กับงาน: revision ใหม่ในคลังไม่เปลี่ยนงานที่สร้างแล้ว และ retry ได้ข้อมูลเดิม
        pin=self.provider.pin_template(design) if hasattr(self.provider,"pin_template") else None
        if isinstance(pin,dict):task["templatePin"]=pin
        s["tasks"].append(task)
    def tick(self,at=None):
        if self.allowed and not self.allowed():return
        at=at or moment()
        launch=[]
        with self.lock:
            if self.paused:return
            s=self.get("state")
            for r in s["rows"]:
                if r["active"] and r.get("hold")!="rules" and self.execution_enabled(r["id"]):
                    # Look ahead for preparation that starts on the preceding day.
                    for offset in (0,1):
                        day=(at+timedelta(days=offset)).date()
                        for text in r["schedule"]["times"]:
                            dt=datetime.fromisoformat(str(day)+"T"+text).replace(tzinfo=BKK)
                            if dt+timedelta(minutes=r["schedule"]["jitter"])>=at:
                                self.enqueue(s,r,dt)
            for t in launch_order(s["tasks"]):
                r=next((r for r in s["rows"] if r["id"]==t["row"]),None)
                if not self.execution_enabled(t["row"],t["id"]):continue
                if not r or r.get("hold") or (not r["active"] and not t["test"]):continue
                if t["stage"] in TERMINAL or t["running"] or t.get("retryAt",0)>time.time():continue
                if datetime.fromisoformat(t["start"])>at and not t["test"]:continue
                if t["stage"]=="publish" and datetime.fromisoformat(t["at"])>at and not t["test"]:continue
                # A new generation waits for its Row's in-flight step, even if
                # its account selection differs from the saved task snapshot.
                keys={t["config"][k] for k in ("tm","fb","ai")}|{"row:"+t["row"]}
                for account in s["accounts"]:
                    if account["id"] in keys and account.get("sharedProfile"):
                        keys.add("profile:"+str(Path(account["sharedProfile"]).resolve()).lower())
                if keys & self.busy:continue
                if not self.lock_template(r,t):continue
                self.busy.update(keys)
                t["running"]=True
                launch.append((copy.deepcopy(t),keys))
            self.commit(s)
        for t,keys in launch:self.pool.submit(self.execute,t,keys)
    def execute(self,t,keys):
        result=None
        error=None
        resolved_task=None
        with self.lock:
            s=self.get("state")
            live=next((x for x in s["tasks"] if x["id"]==t["id"]),None)
            # A queued step may have waited in the pool while the desktop session expired.
            if live and (live["stage"]=="cancelled" or (self.allowed and not self.allowed())):
                live["running"]=False
                self.busy.difference_update(keys)
                self.commit(s)
                return
        try:
            result=self.provider.perform(t,self.snapshot()) if self.provider else None
            if result is None:raise RuntimeError("ไม่พบตัวเชื่อมบริการ")
        except Exception as exc:
            error=exc
        with self.lock:
            s=self.get("state")
            live=next((x for x in s["tasks"] if x["id"]==t["id"]),None)
            r=next((x for x in s["rows"] if x["id"]==t["row"]),None)
            self.busy.difference_update(keys)
            if not live or not r:return
            live["running"]=False
            if live["stage"]=="cancelled":
                # A remote request may finish after cancellation. Retain its
                # evidence without scheduling another publication or comment.
                if result is not None:
                    live["cancellationResult"]=copy.deepcopy(result)
                    if result.get("post_url"):live["post_url"]=result["post_url"]
                if error is not None:live["cancellationError"]=str(error)[:500]
                self.event(r,"ขั้นตอนที่กำลังทำจบแล้ว งานนี้ยังหยุดอยู่และเก็บผลไว้ตรวจสอบ")
                self.commit(s)
                return
            if error:
                kind=getattr(error,"kind","technical")
                live["error"]=str(error)[:500]
                live["attempts"]+=1
                live["retryAt"]=time.time()+min(900,10*2**min(live["attempts"],6))
                if kind=="rules" and t["stage"]=="search":
                    self.hold_rules(r,live)
                elif kind in HUMAN:
                    r["hold"]=kind
                    self.event(r,{"login":"กรุณาเข้าสู่ระบบอีกครั้ง","captcha":"กรุณายืนยัน CAPTCHA","credit":"เครดิตหมด กรุณาเติมเครดิต"}[kind])
                else:
                    self.event(r,"กำลังแก้ไขอัตโนมัติ · "+str(error)[:180])
            else:
                live.update({k:v for k,v in result.items() if k!="note"})
                live.pop("error",None)
                live["attempts"]=0
                live["retryAt"]=result.get("retryAt",0)
                message={"search":"เลือกสินค้าและสร้างลิงก์แล้ว","creative":"คิดคำพาดหัวและแคปชันแล้ว","render":"สร้างภาพพร้อมโพสต์แล้ว","publish":"โพสต์ภาพแล้ว กำลังแปะลิงก์","comment":"แปะลิงก์สำเร็จแล้ว"}[t["stage"]]
                if result.get("stage")=="done" and t["config"].get("linkPlacement")=="caption":
                    message="โพสต์ภาพพร้อมลิงก์ Affiliate แล้ว"
                if t["stage"]=="publish" and result.get("stage")=="render":
                    message="กำลังสร้างภาพใหม่ตามเทมเพลตก่อนโพสต์"
                if result.get("stage")==t["stage"]:message=result.get("note") or "กำลังตรวจสอบผลจากบริการ"
                self.event(r,message)
            self.commit(s)
            if not error and live["stage"]=="done":resolved_task=copy.deepcopy(live)
        if resolved_task and self.provider and hasattr(self.provider,"resolve_incident"):
            self.provider.resolve_incident(resolved_task)
        if error and getattr(error,"kind","technical") not in HUMAN and not (kind=="rules" and t["stage"]=="search") and self.provider:
            self.provider.incident(t,type(error).__name__)
    def loop(self):
        while not self.closed.is_set():
            try:self.tick()
            except Exception as exc:
                (self.root/"scheduler-error.txt").write_text(str(exc),encoding="utf8")
            self.wake.wait(5)
            self.wake.clear()
    def close(self):
        self.closed.set()
        self.wake.set()
        self.pool.shutdown(wait=True)
        self.sql.close()
        # Released last, after the steps still running have finished.
        handle,self.data_lock=self.data_lock,None
        if handle is not None:os.close(handle)

