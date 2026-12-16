"""Daily Bangkok campaign hours and one-way, link-CPC ad set stops."""
from datetime import datetime, timedelta
from decimal import Decimal
import re

from core import BKK, now, read, write, update


def enabled(job):
    return (job.get("rules") or {}).get("kind") == "cpc"


def validate(r):
    if not isinstance(r, dict) or r.get("kind") != "cpc" or type(r.get("scheduled")) is not bool:
        raise ValueError("เลือกวิธีเปิดแคมเปญ")
    for key in ("open", "close", "start_time"):
        if not isinstance(r.get(key), str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", r[key]):
            raise ValueError("กรอกเวลาให้ครบ")
    if r["scheduled"] and r["open"] == r["close"]:
        raise ValueError("เวลาเปิดและปิดต้องต่างกัน")
    if type(r.get("interval_minutes")) is not int or not 1 <= r["interval_minutes"] <= 1440:
        raise ValueError("ระบุรอบตรวจ 1–1,440 นาที")
    for key in ("minimum", "maximum"):
        if key=="minimum" and key in r and r[key] is None:
            continue
        n = r.get(key)
        if type(n) not in (int, float) or not 0 < n <= 1000000 or Decimal(str(n)).as_tuple().exponent < -2:
            raise ValueError("ระบุจำนวนเงินบาทมากกว่า 0 ทศนิยมไม่เกิน 2 ตำแหน่ง")
    return {k:r[k] for k in ("kind","scheduled","open","close","start_time","interval_minutes","minimum","maximum")}


def within(r, t):
    if not r["scheduled"]:
        return True
    a, b, clock = r["open"], r["close"], t.strftime("%H:%M")
    return a <= clock < b if a < b else clock >= a or clock < b


def at(t, clock):
    return datetime.combine(t.date(), datetime.strptime(clock,"%H:%M").time(), BKK)


class WaitForOpen(Exception):
    pass


def before_publish(job, t):
    if enabled(job) and job.get("start_mode") == "immediate" and not within(job["rules"],t):
        raise WaitForOpen


def next_run(r, t, launch=None, initial=False):
    if launch and datetime.fromisoformat(launch) > t:
        t = datetime.fromisoformat(launch).astimezone(BKK)
        initial = True
    if initial and (r["scheduled"] or t >= at(t,r["start_time"])):
        return t.isoformat()
    tomorrow = t + timedelta(days=1)
    first = at(t, r["start_time"])
    step = timedelta(minutes=r["interval_minutes"])
    times = [at(tomorrow,r["start_time"])]
    if within(r,t):
        times.append(first if t < first else first + ((t-first)//step+1)*step)
    if r["scheduled"]:
        for key in ("open","close"):
            edge = at(t,r[key])
            times.append(edge if edge > t else edge+timedelta(days=1))
    return min(times).isoformat()


def reason(r, spend, clicks):
    if spend is None or type(clicks) is not int or clicks < 0:
        return "รอข้อมูล"
    if r["minimum"] is None and clicks == 0:
        return "รอคลิกแรก"
    if r["minimum"] is not None and spend < Decimal(str(r["minimum"])):
        return "รอถึงงบขั้นต่ำ"
    if clicks == 0:
        return "ไม่มีคลิกลิงก์"
    if spend > Decimal(str(r["maximum"])) * clicks:
        return "CPC เกินเกณฑ์"
    return "ผ่านเกณฑ์"


def apply(r, t, state, ui, save):
    if not within(r,t):
        if ui.campaign_on():
            ui.campaign(False)
            state["paused_by_schedule"] = True
            save()
        return "พักแคมเปญตามเวลา" if state.get("paused_by_schedule") else "แคมเปญปิดอยู่แล้ว"
    if r["scheduled"] and state.get("paused_by_schedule"):
        if not ui.campaign_on():
            ui.campaign(True)
        state["paused_by_schedule"] = False
        save()
    if t < at(t,r["start_time"]):
        return "รอตรวจ CPC เวลา " + r["start_time"]
    rows = {}
    state["rows"] = rows
    state["day"]=str(t.date())
    for tag in ui.tags:
        if tag in state.get("deleted",{}) or tag in state.get("deleting",{}):
            continue
        if tag in state.get("stopped",{}):
            rows[tag] = dict(result="เคยปิดตามกฎ")
            continue
        try:
            metrics = ui.metrics(tag)
            if metrics is False:
                rows[tag] = dict(result="ปิดอยู่แล้ว",state="off")
                continue
            spend, clicks = metrics
            result = reason(r,spend,clicks)
            rows[tag] = dict(spend=str(spend), clicks=clicks, result=result,state="on")
            if result in ("ไม่มีคลิกลิงก์","CPC เกินเกณฑ์"):
                ui.pause(tag)
                rows[tag]["state"]="off"
                state.setdefault("stopped",{})[tag] = dict(time=t.isoformat(), **rows[tag])
                save()
        except ValueError as error:
            rows[tag] = dict(result="รอข้อมูล", note=str(error)[:120])
    missing = sum(x["result"] in ("รอข้อมูล","รอคลิกแรก") for x in rows.values())
    return f"ปิดตามกฎสะสม {len(state.get('stopped',{}))}/{len(ui.tags)} ชุด · รอข้อมูล {missing} ชุด"


def monitor(d, job):
    import workflow, facebook_ads
    from cpc_table import Table
    r = validate(job["rules"])
    receipt = read(d/"published.json")
    plan = read(d/"campaign.json")
    record = read(d/"ads-draft.json")
    if (receipt.get("driver") != "meta-ui" or receipt.get("id") != record["campaign"]
            or receipt.get("account") != job["account"] or plan["account"] != job["account"]
            or receipt.get("campaign") != plan["name"] or plan["name"] != "AS-"+d.name
            or job.get("cpc_request",job.get("publish_request")) != workflow.publish_scope(job)):
        raise ValueError("ไม่พบคำอนุมัติที่ตรงกับแคมเปญและกฎนี้")
    facebook_ads.validate_record(record,plan)
    path = d/"cpc.json"
    state = read(path) if path.exists() else dict(campaign=receipt["id"], account=job["account"])
    if state["campaign"] != receipt["id"] or state["account"] != job["account"]:
        raise ValueError("ประวัติกฎไม่ตรงกับแคมเปญ")
    t = now()
    def save():
        write(path,state)
        if state.get("day")==str(t.date()):
            history=d/"cpc-days"/(state["day"]+".json")
            daily=read(history) if history.exists() else {}
            daily.update({tag:row for tag,row in state["rows"].items() if "clicks" in row})
            write(history,daily)
    retry = False
    try:
        with Table(plan,record,job,t) as ui:
            message = apply(r,t,state,ui,save)
            state["campaign_active"] = bool(ui.campaign_on())
    except Exception as exc:
        retry = True
        message = "รอตรวจรอบถัดไป · " + (str(exc)[:160] if isinstance(exc,ValueError) else "อ่าน Ads Manager ไม่สำเร็จ")
    state.update(checked=t.isoformat(),message=message)
    save()
    finished = now()
    due = finished.isoformat() if within(r,t)!=within(r,finished) else next_run(r,finished)
    if retry:
        due = min(due,(finished+timedelta(minutes=r["interval_minutes"])).isoformat())
    update(d,state="ready",phase="sent",watch=True,message=message,next=due)


def manage_set(d, tag, target):
    from ads_results import scope
    from cpc_table import Table
    job, plan, record, receipt = scope(d)
    path = d/"cpc.json"
    state = read(path) if path.exists() else dict(campaign=receipt["id"],account=job["account"])
    if (not isinstance(tag,str) or tag not in record["sets"] or type(target) is not bool
            or tag in state.get("deleted",{}) or tag in state.get("deleting",{})):
        raise ValueError("ไม่พบชุดโฆษณาที่ตรงกับบัญชีและแคมเปญนี้")
    t = now()
    with Table(plan,record,job,t) as ui:
        switch, active, _ = ui.row(tag)
        if active!=target:
            ui.set_switch(tag,switch,target)
    if target:
        state.get("stopped",{}).pop(tag,None)
    state.setdefault("rows",{})[tag]=dict(result="เปิดด้วยตนเอง" if target else "ปิดอยู่แล้ว",
                                        state="on" if target else "off")
    state.setdefault("manual",{})[tag]=dict(time=t.isoformat(),active=target)
    write(path,state)


def attach(d, rules, ident):
    """Explicit opt-in for an existing published job. Never resubmit a draft."""
    import workflow, facebook_ads
    from cpc_table import Table, parse_metrics
    r = validate(rules)
    job = read(d/"job.json")
    plan = read(d/"campaign.json")
    record = read(d/"ads-draft.json")
    scope = workflow.publish_scope(job)
    if (ident != record.get("campaign") or plan["account"] != job["account"]
            or plan["name"] != "AS-"+d.name or record.get("reviewed") != facebook_ads.fingerprint(plan)
            or job.get("cpc_request",job.get("publish_request")) != scope):
        raise ValueError("แผนหรือรหัสแคมเปญไม่ตรงกับงานที่อนุมัติ")
    facebook_ads.validate_record(record,plan)
    path = d/"published.json"
    if path.exists():
        receipt = read(path)
        if (receipt.get("id")!=ident or receipt.get("driver")!="meta-ui"
                or receipt.get("account")!=job["account"] or receipt.get("campaign")!=plan["name"]):
            raise ValueError("ไม่พบผลเผยแพร่ที่ตรงกับแคมเปญ")
    elif (d/"publishing.lock").exists():
        moment = now()
        try:
            sent_day = datetime.fromisoformat((d/"publishing.lock").read_text()).astimezone(BKK).date()
        except ValueError:
            sent_day = moment.date()
        since = min(sent_day,moment.date())
        with Table(plan,record,job,moment,period=(since,moment.date())) as ui:
            _,_,lines = ui.row()
            if parse_metrics(lines)[0] <= 0:
                raise ValueError("ยังไม่พบยอดใช้จ่ายของแคมเปญนี้วันนี้ จึงยังยืนยันการเผยแพร่ไม่ได้")
            for tag in ui.tags:
                ui.row(tag)
        write(path,dict(driver="meta-ui",account=job["account"],campaign=plan["name"],id=ident,
                        time=now().isoformat(),receipt="ตรวจพบยอดใช้จ่ายและรหัสชุดครบใน Ads Manager"))
    else:
        raise ValueError("ยังไม่ได้ส่งแคมเปญนี้")
    job.update(rules=r,scale_recipe=None)
    job["cpc_request"]=workflow.publish_scope(job)
    write(d/"job.json",job)
    update(d,state="ready",stage="monitor",phase="sent",watch=True,error_code=None,
           next=next_run(r,now(),job.get("start_at"),initial=True),message="เปิดกฎ CPC แล้ว")


def reconcile(d, job):
    """Recover a confirmed Meta submission without ever submitting again."""
    try:
        record = read(d/"ads-draft.json")
        attach(d,job["rules"],record["campaign"])
        update(d,reconcile_at=None,message="ยืนยันผลจาก Meta แล้ว · เปิดกฎ CPC")
    except Exception as error:
        note = str(error)[:140] if isinstance(error,ValueError) else "อ่าน Ads Manager ไม่สำเร็จ"
        update(d,state="error",stage="publish",phase="submit",watch=False,
               reconcile_at=(now()+timedelta(minutes=15)).isoformat(),
               message="รอยืนยันผลจาก Meta · "+note)
