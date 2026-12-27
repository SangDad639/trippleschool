"""Recurring projects. Each refill gets its own immutable campaign and post files."""
from datetime import datetime,timedelta
from decimal import Decimal
import re
import shutil
import uuid
import base64
import io
from PIL import Image, ImageOps

import core
import cpc
import discovery
import product_queue
import templates
import workflow
from core import read,write,update,now,project,LOCK


def get(d,name):
    p=d/(name+".json")
    return read(p) if p.exists() else {}


def parent(d):
    return project(get(d,"job").get("series",d.name))


def members(d):
    yield d
    for key in get(d,"routine").get("runs",[]):
        child=project(key)
        if get(child,"job").get("series")!=d.name:
            raise ValueError("ไม่พบประวัติรอบเดิม กรุณาตรวจโปรเจกต์")
        yield child


def rename(d,name):
    if not isinstance(name,str) or len(name.strip())>80 or not d.is_dir():
        raise ValueError("ตั้งชื่อได้ไม่เกิน 80 ตัวอักษร")
    write(d/"title.json",get(d,"title") | dict(name=name.strip()))


def channel(d,name,cover,*,use_page_name=False):
    if not isinstance(name,str) or len(name.strip())>80:
        raise ValueError("ตั้งชื่อช่องได้ไม่เกิน 80 ตัวอักษร")
    # A page name is a fallback while disconnected, not a custom title.
    info=dict(name="" if use_page_name else name.strip(),channel=True)
    if cover=="keep":
        info=get(d,"title") | info
        info.pop("pageName",None)
    elif cover!="page":
        try:
            if not isinstance(cover,str) or len(cover)>15000000:
                raise ValueError
            raw=base64.b64decode(cover,validate=True)
            with Image.open(io.BytesIO(raw),formats=["PNG","JPEG","WEBP"]) as image:
                if image.width*image.height>25000000:
                    raise ValueError
                thumb=ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"),(320,320))
                buf=io.BytesIO()
                thumb.save(buf,"JPEG",quality=90)
            info.update(image=base64.b64encode(buf.getvalue()).decode(),version=uuid.uuid4().hex[:12])
        except (ValueError,OSError,Image.DecompressionBombError) as exc:
            raise ValueError("ใช้ภาพ JPG, PNG หรือ WebP ขนาดไม่เกิน 10 MB และ 25 ล้านพิกเซล") from exc
    if use_page_name and name.strip():
        info["pageName"]=name.strip()
    write(d/"title.json",info)


def cards(items,pages):
    counts={}
    for item in sorted(items.values(),key=lambda x:(x["created"],x["id"])):
        d=project(item["id"])
        job=get(d,"job")
        if job.get("series"):
            item["series"]=job["series"]
            continue
        draft=get(d,"draft").get("state",{})
        page=next((p for p in pages if (p.get("id")==job["page_id"] if job.get("page_id") else p.get("name")==job["page"] if job.get("page")
                   else p.get("id")==draft.get("page"))),{})
        title=get(d,"title")
        label=job.get("page") or page.get("name") or title.get("pageName")
        item["pageId"]=page.get("id") or draft.get("page")
        if label:
            counts[label]=counts.get(label,0)+1
            item["pageName"]=label
            item["picture"]=page.get("picture")
        item["customName"]=title.get("name","")
        if title.get("image"):
            item["cover"]="/channel-cover/"+d.name+"/"+title["version"]+".jpg"
        if title.get("channel"):
            item["channel"]=True
        if (d/"product-search.json").exists():
            item["searchSchedule"]=discovery.settings(d)
        item["name"]=title.get("name") or (
            label+(f' {counts[label]-1}' if counts[label]>1 else "") if label else item["keyword"])
        item["needsRules"]=bool(job.get("formats") and not cpc.enabled(job)
                               and (d/"ads-draft.json").exists() and (d/"publishing.lock").exists())
        cfg=get(d,"routine")
        if cfg or (d/"published.json").exists():
            item["metrics"]=history(d)
            if not cfg:
                plan=get(d,"campaign")
                item.update(limit=plan.get("initial"),target=len(plan.get("sets",[])))
        item["configured"]=bool(job.get("formats") and job.get("mode")=="codex" and cpc.enabled(job)
                                and (job.get("schedule_template") or (d/"published.json").exists()))
        if cfg:
            latest=cfg.get("latest")
            status=get(project(latest),"status") if latest else {}
            active=0
            for rd in members(d):
                if not (rd/"published.json").exists():
                    continue
                current=get(rd,"cpc")
                if current.get("campaign_active") is False:
                    continue
                rows=current.get("rows",{})
                live_tags={p["tag"] for p in get(rd,"campaign").get("sets",[])}
                remaining=live_tags - set(current.get("stopped",{})) - set(current.get("deleted",{}))
                if current.get("deleting") or any(rows.get(tag,{}).get("state") not in ("on","off") for tag in remaining):
                    active=None
                    break
                active+=sum(rows[tag]["state"]=="on" for tag in remaining)
            item.update(loop=cfg["enabled"],at=cfg["at"],latest=latest,
                        method="ตามกฎ AI" if cfg["query"]["kind"]=="rules" else cfg["query"]["keyword"],
                        target=cfg["count"],limit=cfg["budget"],last=cfg.get("last"),
                        active=active,note=items.get(latest,{}).get("search_notice") or cfg.get("note") or status.get("message",""),
                        roundState=status.get("state"))
    return items


def spec(d,job=None):
    job=job or get(d,"job")
    if job.get("mode")!="codex" or job.get("series") or not job.get("formats"):
        raise ValueError("ตั้งค่าเพจ สินค้า และรูปแบบโพสต์ก่อน")
    workflow.require_images(job["formats"])
    if not cpc.enabled(job):
        raise ValueError("บันทึกกฎ CPC ให้แคมเปญนี้ก่อน")
    count=job["selection_count"]
    basis=job["recipe_config"]["budget_basis"]
    amounts=workflow.allocate(job["budget"],count,basis)
    identity = {"page_id":job["page_id"]} if job.get("page_id") else {}
    return dict(**identity,page=job["page"],account=job["account"],count=count,budget=sum(amounts),
                unit=min(amounts),formats=job["formats"],rules=job["rules"],
                keyword=job["keyword"],text=job.get("discovery_text",""),
                extra=job.get("extra",False),flash=job.get("flash",False),
                min_rate=job.get("min_rate",0),sort=job["sort"])


def settings(d):
    return dict(at="00:00",duplicates="days",days=30,publish=False,enabled=False) | get(d,"routine") | spec(d)


def save_schedule(d, previous, cfg, *, keep_queue=False):
    """Revoke previous publish permissions. Keep compatible media on pause or time edits."""
    if keep_queue and previous.get("queue") and cfg.get("queue"):
        for name in ("stock","content"):
            path=d/"reserve"/(name+".json")
            if path.is_file():
                item=read(path)
                if item.get("token")==previous["token"]:
                    write(path,dict(item,token=cfg["token"]))
    if cfg.get("queue"):
        write(d/"reserve"/"status.json",{})
    write(d/"routine.json",cfg)


def configure(d,body,t,template=None):
    cfg=get(d,"routine")
    previous=cfg.copy()
    if body.get("enabled") is False:
        if cfg:
            save_schedule(d,previous,dict(cfg,enabled=False,token=uuid.uuid4().hex,note="พักงานรายวัน"),keep_queue=True)
        return
    base=spec(d,template)
    cpc.require_coverage(base["rules"])
    if cfg.get("runs") and (base["account"]!=cfg.get("account") or
            base["page"]!=cfg.get("page") or cfg.get("page_id") and base.get("page_id")!=cfg["page_id"]):
        raise ValueError("ช่องนี้มีประวัติแล้ว กรุณาสร้างช่องใหม่เมื่อเปลี่ยนเพจหรือบัญชี")
    if (body.get("enabled") is not True or type(body.get("publish")) is not bool
            or body.get("confirm")!=base or body.get("duplicates") not in ("days","never","allow")
            or type(body.get("days")) is not int or not 1<=body["days"]<=3650
            or not isinstance(body.get("at"),str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",body["at"])):
        raise ValueError("ตรวจเวลา จำนวนวัน และแผนอีกครั้ง")
    if (d/"publishing.lock").exists() and not (d/"published.json").exists():
        raise ValueError("กรุณายืนยันแคมเปญเดิมที่หน้ากฎแอดก่อน")
    if (d/"published.json").exists() and not get(d,"status").get("watch"):
        raise ValueError("เปิดกฎแอดให้แคมเปญเดิมก่อน")
    if not template and not (d/"published.json").exists() and not get(d,"job").get("schedule_template"):
        raise ValueError("เผยแพร่รอบแรกก่อนเปิดงานรายวัน หรือใช้ตั้งรายวันในหน้ากฎแอด")
    query=discovery.query(dict(kind=body.get("kind"),keyword=body.get("keyword"),text=body.get("text"),
        count=base["count"],filters=dict(extra=base["extra"],flash=base["flash"],min_rate=base["min_rate"]),extra=base["extra"],flash=base["flash"],min_rate=base["min_rate"],
        sort="estimate" if base["sort"]=="priority" else base["sort"]))
    at=body["at"]
    start=t.date()+timedelta(days=int(t.strftime("%H:%M")>=at or cfg.get("last")==str(t.date())))
    launch_at=body.get("launch_at",cfg.get("launch_at"))
    if launch_at and (not isinstance(launch_at,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",launch_at)):
        raise ValueError("กรอกเวลาเริ่มยิงแบบ 24 ชั่วโมง")
    if launch_at and not cpc.within(base["rules"],cpc.at(t,launch_at)):
        raise ValueError("เวลาเริ่มยิงอยู่นอกเวลาเปิดแคมเปญ")
    single_batch=body.get("single_batch",cfg.get("single_batch",False)) is True
    if not single_batch and body.get("unattended") and body.get("start_today") and not body.get("queue") and cfg.get("last")!=str(t.date()):
        start=t.date()
    links=product_queue.inputs(body["product_links"]) if "product_links" in body else cfg.get("links",[])
    queue=body.get("queue",cfg.get("queue",False)) is True
    auto_pick=body.get("auto_pick", cfg.get("auto_pick", True))
    if type(auto_pick) is not bool or (not auto_pick and (queue or not single_batch)):
        raise ValueError("เลือกสินค้าเองได้ในรอบค้นหาตามคีย์เวิร์ดหรือกฎรายวัน")
    links_only=body.get("links_only",cfg.get("links_only",False)) is True
    refill=links_only and body.get("refill_ai",cfg.get("refill_ai",False)) is True
    if single_batch and (queue or links_only or links):
        raise ValueError("เลือกค้นวันละครั้งหรือใช้คิวลิงก์อย่างใดอย่างหนึ่ง")
    if single_batch:
        if not launch_at:
            launch_at = at if cpc.within(base["rules"],cpc.at(t,at)) else base["rules"]["open"]
        if launch_at < at:
            raise ValueError("รอบนี้ต้องเริ่มยิงหลังค้นหาและก่อนเที่ยงคืน เลือกเวลาค้นหาให้เร็วขึ้น")
    if queue:
        launch_at=at
        if not cpc.within(base["rules"],cpc.at(t,at)):
            raise ValueError("เวลาเริ่มยิงอยู่นอกเวลาเปิดแคมเปญ")
        if links_only and not refill:
            query=discovery.query(dict(kind="keyword",keyword="ลิงก์สินค้า",count=base["count"],
                                 extra=base["extra"],flash=base["flash"],min_rate=base["min_rate"]))
    if links_only and not links:
        raise ValueError("เพิ่มลิงก์สินค้าอย่างน้อย 1 ลิงก์")
    if (links or queue) and not (body.get("unattended",cfg.get("unattended")) and body.get("fallback",cfg.get("fallback"))):
        raise ValueError("เปิดทยอยเติมคลังเพื่อใช้คิวสินค้า")
    cfg.update(base,links=links,queue=queue,single_batch=single_batch,links_only=links_only,refill_ai=refill,auto_pick=auto_pick,
               finish_pending=single_batch and body.get("finish_pending",cfg.get("finish_pending")) is True)
    cfg.update(enabled=True,at=at,start=str(start),publish=body["publish"],query=query,
               duplicates=body["duplicates"],days=body["days"],token=uuid.uuid4().hex,note="",
               launch_at=launch_at,fallback=bool(body.get("fallback",cfg.get("fallback"))),
               unattended=bool(body.get("unattended",cfg.get("unattended"))),
               start_now=bool(not (queue or single_batch) and body.get("unattended") and body.get("start_today")))
    if template:
        write(d/"job.json",dict(template,schedule_template=True))
        update(d,state="ready",stage="schedule",message="บันทึกแผนรายวันแล้ว")
    keys=("query","links","formats","page","account","links_only","refill_ai","duplicates","days")
    reusable=not template and all(previous.get(k)==cfg.get(k) for k in keys)
    save_schedule(d,previous,cfg,keep_queue=reusable)


def tick(d,t,create,enqueue,active):
    cfg=get(d,"routine")
    today=str(t.date())
    if (cfg.get("enabled") and cfg.get("last")==today and cfg.get("finish_pending")
            and cfg.get("publish") and cfg.get("latest") and d.name not in active):
        return finish_pending(d,cfg,t,enqueue,active)
    if (not cfg.get("enabled") or cfg["start"]>today or cfg.get("last")==today or
            (cfg["at"]>t.strftime("%H:%M") and not cfg.get("start_now")) or d.name in active):
        return
    if cfg.get("queue"):
        import daily_content
        bundles=daily_content.due(d,cfg,t)
        if not bundles:
            write(d/"routine.json",dict(cfg,last=today,note="รอบนี้ไม่มีโพสต์พร้อมยิง · เก็บงานไว้รอบถัดไป"))
            return
    for old in members(d):
        status=get(old,"status")
        if old.name in active:
            return
        if (old/"publishing.lock").exists() and not (old/"published.json").exists():
            raise ValueError("รอยืนยันการส่งโฆษณารอบก่อน")
        if old!=d and not (old/"published.json").exists() and status.get("state") not in ("empty","skipped"):
            previous=get(old,"job")
            expired = cfg.get("unattended") and previous.get("run_date","") < today
            if previous.get("token")!=cfg["token"] or expired or (
                    t-datetime.fromisoformat(previous["created"])>=timedelta(days=1)
                    and status.get("state")=="ready" and not (old/"ads-draft.json").exists()):
                update(old,state="skipped",phase=None,message="หมดรอบหรือเปลี่ยนแผนแล้ว เก็บงานไว้โดยไม่ส่งแอด")
            else:
                raise ValueError("รอบก่อนยังไม่เสร็จ เปิดรอบล่าสุดเพื่อทำต่อ")
    src,withdrawn=templates.still_available(get(d,"job"))
    if withdrawn:
        raise ValueError(withdrawn)
    if any(cfg[k]!=v for k,v in spec(d).items()):
        raise ValueError("แผนเปลี่ยน กรุณาบันทึกงานรายวันใหม่")
    query=cfg["query"]
    params=discovery.search_data(query["text"],cfg["count"],t,True,query.get("filters")) if query["kind"]=="rules" else dict(query)
    params.update(mode="codex",wizard=True,rules=cfg["rules"],scheduled_search=True)
    child=create(params)
    job=get(child,"job")
    for k in ("formats","theme","theme_options","captions","custom","fixed","page","page_id","account","recipe","recipe_config"):
        if k in src:
            job[k]=src[k]
    job.update(series=d.name,token=cfg["token"],run_date=today,autobuild=True,per_ad=True,
               auto_pick=cfg.get("auto_pick",True),unit=cfg["unit"],
               review_required=True,autopublish=False,start_mode="immediate",start_at=None,
               budget=src["budget"],scale_recipe=None,source=d.name,
               unattended=cfg.get("unattended",False),catalog_fallback=cfg.get("fallback",False),
               queue=cfg.get("queue",False),links_only=cfg.get("links_only",False),
               single_batch=not cfg.get("queue"))
    if cfg.get("queue"):
        job["due_content"]=bundles
    if cfg.get("launch_at"):
        launch = cpc.at(t,cfg["launch_at"])
        if launch > t:
            job["daily_not_before"]=launch.isoformat()
    write(child/"job.json",job)
    cfg.update(last=today,latest=child.name,runs=cfg.get("runs",[])+[child.name],note="",start_now=False)
    write(d/"routine.json",cfg)
    enqueue(child,"search")


def finish_pending(root,cfg,t,enqueue,active):
    """At most one follow-up per search, only after a confirmed first campaign."""
    import link_reserve
    first=project(cfg["latest"])
    if first.name in active or not (first/"remainder.json").is_file():
        return
    source=get(first,"job")
    if (not source.get("automatic_round") or source.get("remainder_of")
            or source["token"]!=cfg["token"] or source.get("series")!=root.name
            or source["run_date"]!=str(t.date()) or not get(first,"status").get("watch")
            or not cpc.within(cfg["rules"],t) or not (first/"published.json").is_file()):
        return
    pending=get(first,"remainder")
    published=get(first,"published")
    if (published.get("driver")!="meta-ui" or published.get("account")!=cfg["account"]
            or not published.get("id") or published["id"]!=get(first,"ads-draft").get("campaign")
            or pending["profile"]!=link_reserve.profile(root.parent)
            or t < datetime.fromisoformat(published["time"])+timedelta(minutes=15)):
        return
    # Only retry the original unsent products. Recheck budget on this worker
    # before creating any links or media and again immediately before submit.
    keys=[row["key"] for row in pending["sets"]]
    if (not keys or set(keys)&set(source["keys"]) or not set(keys)<=set(source["original_keys"])
            or len(set(keys))!=len(keys) or len(keys)+len(source["keys"])>cfg["count"]):
        raise ValueError("รายการค้างไม่ตรงกับแผนเดิม")
    d=project(uuid.uuid4().hex[:12])
    job={k:v for k,v in source.items() if k not in ("automatic_round","publish_request","daily_not_before")}
    job.update(id=d.name,created=t.isoformat(),remainder_of=first.name,keys=keys,original_keys=keys,
               autopublish=False,count=len(keys),budget=cfg["unit"]*(len(keys) if job["recipe_config"]["budget_basis"]=="selected" else 10))
    write(d/"job.json",job)
    update(d,state="queued",stage="create",message="ทำต่อเฉพาะชุดที่ยังไม่ส่งจากรอบเดิม")
    cfg.update(latest=d.name,runs=cfg["runs"]+[d.name])
    write(root/"routine.json",cfg)
    enqueue(d,"create")


def restore_pending(d,job):
    import link_reserve
    root,cfg=policy(job)
    first=project(job["remainder_of"])
    pending=get(first,"remainder")
    if (not cfg.get("finish_pending") or pending["profile"]!=link_reserve.profile(d.parent)
            or not (first/"published.json").exists() or get(first,"job").get("token")!=job["token"]):
        raise ValueError("แผนหรือบัญชีเดิมเปลี่ยนแล้ว")
    room,blocked,_=inventory(root,cfg,d)
    if len(job["keys"])>room or blocked.intersection(job["keys"]):
        update(d,state="skipped",message="ชุดที่ค้างเกินงบหรือซ้ำกับชุดที่เปิดอยู่")
        return False
    if (d/"campaign.json").exists():
        return True
    plan=get(first,"campaign")
    sent_tags={ad["tag"] for item in plan["sets"] for ad in item["ads"]}
    sent_links={ad["link"] for item in plan["sets"] for ad in item["ads"]}
    plan.update(name="AS-"+d.name,sets=pending["sets"],initial=len(job["keys"])*cfg["unit"])
    if [row["key"] for row in plan["sets"]]!=job["keys"]:
        raise ValueError("สินค้าค้างเปลี่ยนแล้ว")
    claims={}
    for i,row in enumerate(plan["sets"],1):
        old=row["tag"]
        if not re.fullmatch("as"+first.name+r"[0-9]{3}",old):
            raise ValueError("รหัสชุดค้างไม่ถูกต้อง")
        new=row["tag"]=f"as{d.name}{i:03}"
        for ad in row["ads"]:
            kind=ad["kind"]
            ad.update(name=new+"-"+kind,files=[new+"/"+name for name in core.MEDIA_FILES[kind]])
            if ad.get("link"):
                if ad["tag"] in sent_tags or ad["link"] in sent_links:
                    raise ValueError("รหัสหรือลิงก์ซ้ำกับชุดที่ส่งไปแล้ว")
                claims[ad["tag"]]=dict(key=row["key"],name=ad["name"],kind=kind,job=d.name)
            else:
                ad["tag"]=new+str(list(core.FORMATS).index(kind)+1)
        (d/new).mkdir(exist_ok=True)
        for path in (first/old).glob("*"):
            if (re.fullmatch(r"reference\.jpg|video\.mp4|raw[0-4]\.(?:png|frame\.json|request\.json)",path.name)
                    and path.is_file() and path.resolve().is_relative_to(first.resolve())):
                shutil.copyfile(path,d/new/path.name)
    write(d/"link-claims.json",claims)
    write(d/"campaign.json",plan)
    return True


def policy(job):
    root=project(job["series"])
    cfg=get(root,"routine")
    if (not cfg.get("enabled") or cfg.get("token")!=job["token"] or cfg.get("latest")!=job["id"]
            or job["run_date"]!=cfg["last"] or now()-datetime.fromisoformat(job["created"])>=timedelta(days=1)
            or (job.get("unattended") and job["run_date"]!=str(now().date()))):
        raise ValueError("รอบนี้หมดเวลา ถูกพัก หรือเปลี่ยนการตั้งค่าแล้ว")
    return root,cfg


def inventory(root,cfg,skip,*,reopen=None):
    """Count only the Studio project's sets. Reserve active products across the page."""
    import facebook_ads
    from cpc_table import Table
    owned={d.name for d in members(root)}
    blocked=set()
    used=slots=0
    found=False
    live_keys=set()
    for file in core.DATA.glob("*/job.json"):
        d=file.parent
        if d==skip:
            continue
        job=read(file)
        same_page = (job["page_id"]==cfg["page_id"] if job.get("page_id") and cfg.get("page_id")
                     else job.get("page")==cfg["page"])
        if (not same_page and d.name not in owned) or job.get("mode")=="sample":
            continue
        receipt=get(d,"published")
        if not receipt:
            if (d/"publishing.lock").exists() or job.get("series") and get(d,"status").get("state") not in ("empty","skipped"):
                blocked.update(job.get("keys",[]))
            continue
        plan=get(d,"campaign")
        record=get(d,"ads-draft")
        age=(now().date()-datetime.fromisoformat(receipt["time"]).astimezone(core.BKK).date()).days
        if cfg["duplicates"]=="never" or (cfg["duplicates"]=="days" and age<cfg["days"]):
            blocked.update(job["keys"])
        if d.name not in owned:
            stopped=get(d,"cpc").get("stopped",{})
            blocked.update(p["key"] for p in plan["sets"] if p["tag"] not in stopped)
            continue
        if (receipt.get("id")!=record.get("campaign") or receipt.get("account")!=cfg["account"]
                or plan["account"]!=cfg["account"] or not get(d,"status").get("watch")):
            raise ValueError("ต้องตรวจบัญชีและเปิดกฎของรอบเดิมก่อนเติมชุด")
        facebook_ads.validate_record(record,plan)
        instant = now()
        state = get(d,"cpc")
        deleted = state.get("deleted",{})
        if state.get("deleting"):
            raise ValueError("รอยืนยันการลบชุดจาก Meta ก่อนเติมชุด")
        with Table(plan,record,job,instant) as ui:
            for p in plan["sets"]:
                if p["tag"] in deleted:
                    path = d/"cpc-days"/(str(instant.date())+".json")
                    measured = read(path).get(p["tag"],{}) if path.exists() else {}
                    if deleted[p["tag"]]["time"][:10] == str(instant.date()):
                        spent = Decimal(str(measured.get("spend",0)))
                        used += spent if deleted[p["tag"]].get("measured") else max(spent,p["budget"])
                    continue
                _,on,_=ui.row(p["tag"])
                if reopen == (d.name,p["tag"]):
                    found = True
                    if not on and p["key"] in live_keys:
                        raise ValueError("มีสินค้านี้เปิดอยู่แล้ว")
                    on = True
                if cfg.get("unattended") or reopen:
                    spend,_=ui.metrics(p["tag"],include_inactive=True)
                    used+=max(spend,p["budget"] if on else 0)
                elif on:
                    used+=p["budget"]
                if on:
                    if reopen and p["key"] in live_keys:
                        raise ValueError("มีสินค้านี้เปิดอยู่แล้ว")
                    live_keys.add(p["key"])
                    blocked.add(p["key"])
                    slots+=1
    if reopen and (not found or slots>cfg["count"] or used>cfg["budget"]):
        raise ValueError("เปิดชุดนี้ไม่ได้ จำนวนชุดหรืองบวันนี้เกินแผน หรืออ่านข้อมูลไม่ครบ")
    room=max(0,min(cfg["count"]-slots,int((cfg["budget"]-used)//cfg["unit"])))
    return room,blocked,slots


def check_reopen(d,job,plan,tag,t):
    root=parent(d)
    cfg=get(root,"routine")
    if not cfg:
        if job.get("series"):
            raise ValueError("ไม่พบแผนรายวันของชุดเดิม")
        return
    if not cfg.get("enabled") or not cpc.within(cfg["rules"],t):
        raise ValueError("ตารางของช่องนี้กำลังพักอยู่")
    if any((rd/"publishing.lock").exists() and not (rd/"published.json").exists() for rd in members(root)):
        raise ValueError("รอยืนยันยอดของรอบก่อน")
    inventory(root,cfg,None,reopen=(d.name,tag))


def prepare(d,job):
    root,cfg=policy(job)
    update(d,message="ตรวจจำนวนชุดเดิมและงบที่เหลือ")
    room,blocked,slots=inventory(root,cfg,d)
    with LOCK:
        _,cfg=policy(job)
        write(root/"routine.json",dict(cfg,active=slots,note=""))
    if not room:
        update(d,state="empty",message="ชุดเดิมครบเป้าหมายหรือไม่มีงบเหลือ · วันนี้ไม่เพิ่มแอด")
        return False
    job.update(count=room,exclude_keys=sorted(blocked))
    write(d/"job.json",job)
    return True


def select(d,job,pool):
    _,cfg=policy(job)
    picks=list(dict.fromkeys(p["key"] for p in pool if p["key"] not in job["exclude_keys"]))[:job["count"]]
    if not picks:
        update(d,state="empty",message="วันนี้ไม่มีสินค้าใหม่ที่ผ่านกฎ")
        return
    basis=job["recipe_config"]["budget_basis"]
    job.update(keys=picks,original_keys=picks.copy(),seed=uuid.uuid4().hex,budget=cfg["unit"]*(len(picks) if basis=="selected" else 10))
    write(d/"job.json",job)
    update(d,state="running",stage="create",message=f"เติม {len(picks)} ชุด · ชุดละ {cfg['unit']} บาท")
    return True


def confirm_selection(d, keys, active):
    """Apply a user's picks without replacing the channel's budget, creatives or approval policy."""
    job=get(d,"job")
    if (not job.get("series") or job.get("auto_pick") is not False or d.name in active
            or get(d,"status").get("state")!="choosing" or job.get("keys")
            or any((d/f).exists() for f in ("campaign.json","publishing.lock","published.json","ads-draft.json"))):
        raise ValueError("รอบนี้ไม่ได้รอเลือกสินค้า")
    _,cfg=policy(job)
    pool={p["key"]:p for p in read(d/"candidates.json") if p["key"] not in job["exclude_keys"]}
    if (cfg.get("auto_pick") is not False or not isinstance(keys,list)
            or not 1<=len(keys)<=min(job["count"],cfg["count"])
            or any(not isinstance(k,str) or k not in pool for k in keys)
            or len(set(keys))!=len(keys)):
        raise ValueError("ตรวจจำนวนและรายการสินค้าที่เลือกอีกครั้ง")
    select(d,job,[pool[k] for k in keys])


def authorize(d,job):
    import post_review
    _,cfg=policy(job)
    manual=job.get("discovery_plan",{}).get("manual",[])
    if cfg.get("unattended") and manual and not cfg.get("single_batch"):
        update(d,state="skipped",stage="review",message="ข้ามรอบนี้ · กฎนี้ยังตรวจอัตโนมัติไม่ได้: "+" / ".join(manual))
        return False
    if not cfg["publish"] or manual or ((d/"partial.json").exists() and not cfg.get("unattended")):
        update(d,state="ready",stage="review",message="รอตรวจโพสต์ · "+(" / ".join(manual) or ("ได้ผลค้นหาเพียงบางส่วน" if (d/"partial.json").exists() else "ตรวจภาพและลิงก์ก่อนเผยแพร่")))
        return False
    review=post_review.snapshot(d)
    if cfg.get("unattended") and not review["can_publish"]:
        plan = get(d,"campaign")
        incomplete = {post["set_tag"] for post in review["posts"] if post["issues"]}
        keep = [product for product in plan["sets"] if product["ready"] and product["tag"] not in incomplete]
        if keep and len(keep)<len(plan["sets"]):
            skipped = len(plan["sets"])-len(keep)
            plan.update(sets=keep,initial=sum(product["budget"] for product in keep))
            if cfg.get("finish_pending") and not job.get("remainder_of") and not get(d,"status").get("media_hold"):
                import link_reserve
                missing=[p for p in get(d,"campaign")["sets"] if not p["ready"]]
                if missing:
                    write(d/"remainder.json",dict(sets=missing,profile=link_reserve.profile(d.parent)))
            job["keys"]=[product["key"] for product in keep]
            if job["recipe_config"]["budget_basis"]=="selected":
                job["budget"]=plan["initial"]
            with LOCK:
                policy(job)
                write(d/"job.json",job)
                write(d/"campaign.json",plan)
                update(d,message=f"ใช้เฉพาะ {len(keep)} ชุดที่พร้อม · ข้าม {skipped} ชุดที่ไม่ครบ")
            review=post_review.snapshot(d)
    if not review["can_publish"]:
        update(d,state="ready",stage="review",message="รอตรวจโพสต์ · "+" / ".join(review["issues"]))
        return False
    with LOCK:
        policy(job)
        post_review.approve(d,review["digest"])
        job["automatic_round"]=True
        write(d/"job.json",job)
        job.update(workflow.authorize_publish(d))
    return True


def resume_identity(d, job):
    """Only a recorded, unsubmitted draft can keep its existing approval."""
    import facebook_ads, post_review
    if ((d/"publishing.lock").exists() or (d/"published.json").exists()
            or not job.get("review_required") or not job.get("autopublish")
            or job.get("publish_request") != workflow.publish_scope(job)):
        raise ValueError("ต้องตรวจแผนหรือสถานะส่งก่อน")
    record = get(d,"ads-draft")
    plan = get(d,"campaign")
    campaign = record.get("campaign")
    if (not isinstance(campaign,str) or not re.fullmatch(r"[0-9]+",campaign)
            or record.get("creating") or record.get("pending_duplicate")
            or record.get("account") != job["account"]
            or record.get("fingerprint") != facebook_ads.fingerprint(plan)
            or not record.get("sets") or not set(record["sets"]) <= {p["tag"] for p in plan["sets"]}):
        raise ValueError("ไม่พบแบบร่างเดิมที่ตรวจสอบได้")
    if job.get("series"):
        policy(job)
    if job.get("start_at") and datetime.fromisoformat(job["start_at"]) <= now():
        raise ValueError("เลยเวลาเริ่มยิงที่อนุมัติแล้ว")
    post_review.require_approval(d)
    return facebook_ads.fingerprint(record)


def resumable(d, job, status):
    if status.get("stage") != "publish" or status.get("phase") not in ("draft","audit"):
        return False
    try:
        return status.get("resume_identity") == resume_identity(d,job)
    except (ValueError, KeyError, TypeError, OSError):
        return False


def recoverable_round(d, job, status):
    """Recover once, within this day's saved scope and before any ad draft."""
    if (not job.get("series") or not job.get("unattended") or not job.get("single_batch")
            or status.get("recovered") or status.get("state") not in ("running", "queued")
            or job.get("autopublish") or job.get("publish_request")
            or any((d/file).exists() for file in ("pause","shopee-check.json","ads-draft.json",
                                                   "publishing.lock","published.json"))):
        return False
    try:
        policy(job)
    except (KeyError, ValueError):
        return False
    if status["stage"] == "search":
        return not (d/"campaign.json").exists()
    if status["stage"] == "create":
        # Do not automatically reissue a possibly submitted link request.
        plan = get(d, "campaign")
        return bool(plan.get("sets")) and all(p.get("ads") and all(a.get("link") for a in p["ads"])
                                              for p in plan["sets"])
    return False


def retry(d, stage, active):
    """Resume only the current round and never repeat an uncertain ad submission."""
    job = get(d, "job")
    if not job.get("unattended") or d.name in active or stage not in ("search", "create", "publish"):
        return False
    if (d/"publishing.lock").exists() or (d/"published.json").exists():
        return False
    import repair_chat
    status = get(d, "status")
    if (core.pending_verification(d) or (d/"pause").exists()
            or repair_chat.human_required(status.get("error_code"),status.get("message",""))):
        return False
    if stage == "publish" and (status.get("failure_type")!="TimeoutError" or not resumable(d,job,status)):
        return False
    count = status.get("daily_attempts", {}).get(stage, 0)
    if count >= 3:
        return False
    try:
        policy(job)
    except ValueError:
        return False
    update(d, daily_retry=(now()+timedelta(minutes=5 * (count+1))).isoformat(),
           daily_attempts={**status.get("daily_attempts", {}), stage:count+1})
    return True


def guard(d,job):
    if not job.get("series"):
        return
    root,cfg=policy(job)
    if job.get("automatic_round") and not cfg["publish"]:
        raise ValueError("ยังไม่ได้เปิดเผยแพร่รายวัน")
    if any(cfg[k]!=v for k,v in spec(root).items()):
        raise ValueError("ตั้งค่าแผนเปลี่ยน กรุณายืนยันงานรายวันอีกครั้ง")
    room,blocked,_=inventory(root,cfg,d)
    plan=get(d,"campaign")
    if (len(job["keys"])>room or blocked.intersection(job["keys"]) or
            any(job.get(k)!=cfg.get(k) for k in ("page","page_id","account","formats","rules")) or
            any(p["budget"]!=cfg["unit"] for p in plan["sets"])):
        raise ValueError("จำนวนชุด สินค้าซ้ำ หรืองบเปลี่ยน กรุณาตรวจอีกครั้ง")


def skip(d,active):
    job=get(d,"job")
    root=parent(d)
    with LOCK:
        if (not job.get("series") or d.name in active or (d/"publishing.lock").exists()
                or (d/"published.json").exists() or get(root,"routine").get("latest")!=d.name):
            raise ValueError("ไม่สามารถข้ามรอบที่กำลังส่งหรือเผยแพร่แล้ว")
        job.update(autopublish=False)
        job.pop("publish_request",None)
        write(d/"job.json",job)
        update(d,state="skipped",phase=None,watch=False,message="ข้ามรอบนี้แล้ว")


def history(root):
    cfg=get(root,"routine")
    days={}
    runs=[]
    last_check=None
    for d in members(root):
        job=get(d,"job")
        st=get(d,"status")
        published=(d/"published.json").exists()
        runs.append(dict(id=d.name,date=job.get("run_date",job.get("created","")[:10]),state=st.get("state"),
                         selection=st.get("selection_summary"),phase=st.get("phase"),
                         retry_at=st.get("daily_retry") or st.get("link_retry_at"),
                         verifying=bool(core.pending_verification(d)),repair_chat=st.get("repair_chat"),
                         publish_pending=not published and (d/"publishing.lock").exists(),
                         awaiting_review=st.get("state")=="ready" and st.get("stage")=="review",
                         published=published,sets=len(job.get("keys",[])),message=st.get("message","")))
        for file in (d/"cpc-days").glob("*.json"):
            rows=read(file)
            day=days.setdefault(file.stem,dict(date=file.stem,spend=0,clicks=0,closed=0,sets=0))
            day["spend"]=round(day["spend"]+sum(float(r["spend"]) for r in rows.values()),2)
            day["clicks"]+=sum(r["clicks"] for r in rows.values())
            day["sets"]+=len(rows)
        current = get(d,"cpc")
        if current.get("checked"):
            last_check=max(last_check or "",current["checked"])
        for row in current.get("stopped",{}).values():
            date=row["time"][:10]
            if date in days:
                days[date]["closed"]+=1
    today=now().date()
    next_date=max(cfg.get("start") or str(today),str(today+timedelta(days=int(cfg.get("last")==str(today)))))
    return dict(id=root.name,enabled=cfg.get("enabled",False),at=cfg.get("at"),latest=cfg.get("latest"),checked=last_check,
                next_date=next_date,launch_at=cfg.get("launch_at"),
                single_batch=cfg.get("single_batch",False),count=cfg.get("count"),note=cfg.get("note",""),
                auto_pick=cfg.get("auto_pick",True),publish=cfg.get("publish",False),start=cfg.get("start"),last=cfg.get("last"),
                runs=list(reversed(runs)),days=sorted(days.values(),key=lambda x:x["date"],reverse=True))
