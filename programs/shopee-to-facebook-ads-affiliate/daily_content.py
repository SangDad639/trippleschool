"""Build one private post bundle at a time. Only a scheduled job can consume it."""
import re
import shutil
import threading
import uuid
from datetime import datetime, timedelta

import core
import templates
import link_reserve as reserve
import post_review
import routine
import workflow
from core import LOCK, now, read, write, update

BUILDING = set()


def state(root, cfg):
    data = reserve.get(root / "reserve" / "content.json")
    profile = reserve.profile(root.parent)
    if data.get("token") != cfg["token"] or data.get("profile") != profile:
        return dict(token=cfg["token"],profile=profile,items={})
    return data


def save(root, data):
    write(root / "reserve" / "content.json", data)


def ordered(stock, cfg):
    if stock.get("token") != cfg["token"]:
        return []
    return [row for row in stock.get("queue",[])
            if reserve.ready(stock["items"].get(row["key"],{}), cfg["formats"])]


def tags(entry, cfg):
    return [entry[kind]["tag"] for kind in cfg["formats"]]


def prepared(stock, cfg, data):
    result = {}
    for row in ordered(stock,cfg):
        key=row["key"]
        item=data["items"].get(key,{})
        if item.get("digest") and item["tags"] == tags(stock["items"][key], cfg):
            result[key]=item["id"]
    return result


def due(root, cfg, instant):
    """Freeze only completed bundles. In-flight work belongs to the next round."""
    stock=reserve.stock(root,instant)
    data=state(root,cfg)
    cutoff=datetime.fromisoformat(str(instant.date())+"T"+cfg["at"]).replace(tzinfo=core.BKK)
    return {k:v for k,v in prepared(stock,cfg,data).items()
            if datetime.fromisoformat(data["items"][k]["completed"])<=cutoff}


def overview(root,cfg,stock):
    import studio
    data=state(root,cfg)
    ready=prepared(stock,cfg,data)
    active=data.get("building") if root.name in BUILDING else None
    rows=[]
    picks=stock.get("queue",[]) if stock.get("token")==cfg["token"] else []
    for row in picks:
        key=row["key"]
        item=data["items"].get(key,{})
        retry=stock["items"].get(key,{}).get("retry")
        reason=("ยังไม่ได้ลิงก์ Affiliate · ลองใหม่ "+retry[11:16]+" น.") if retry else item.get("error")
        status=("พร้อมยิง" if key in ready else "กำลังทำคอนเทนต์" if key==active else
                "รอลองใหม่" if reason else "รอทำคอนเทนต์"
                if reserve.ready(stock["items"].get(key,{}),cfg["formats"]) else "รอลิงก์")
        rows.append(dict(key=key,name=row["name"],image=row.get("image"),status=status,
                         reason=reason,manual=row.get("manual",False)))
    rows.extend(stock.get("skips",[]) if stock.get("token")==cfg["token"] else [])
    if not rows and cfg.get("links_only") and not stock.get("consumed"):
        rows=[dict(name=row["title"] or row["url"],status="รออ่านลิงก์") for row in cfg["links"]]
    return dict(done=len(ready),building=bool(active),goal=cfg["count"],at=cfg["at"],
                unit=cfg["unit"],publish=cfg["publish"],rows=rows[:100],
                fill=root.name in studio.FILLING,issue=data.get("issue",""),
                note=cfg.get("note",""),manual=cfg.get("links_only",False),
                exhausted=not any(r["status"]!="ข้าม" for r in rows),
                refill=cfg.get("refill_ai",False))


def next_product(root,cfg,instant):
    stock=reserve.stock(root,instant)
    data=state(root,cfg)
    ready=prepared(stock,cfg,data)
    if len(ready)>=cfg["count"] or data.get("retry","")>instant.isoformat():
        return
    for row in ordered(stock,cfg):
        key=row["key"]
        item=data["items"].get(key,{})
        if key not in ready and item.get("retry","")<=instant.isoformat():
            return row,stock["items"][key]


def build(root,cfg,row,entry):
    import studio
    key=row["key"]
    with LOCK:
        if not same_plan(root,cfg):
            return
        data=state(root,cfg)
        item=data["items"].get(key,{})
        if item.get("tags")!=tags(entry,cfg):
            item=dict(id=uuid.uuid4().hex[:12],tags=tags(entry,cfg))
        data["items"][key]=item
        data["building"]=key
        save(root,data)
    folder=root/"reserve"/"bundles"/item["id"]
    source,withdrawn=templates.still_available(read(root/"job.json"))
    if withdrawn:
        raise ValueError(withdrawn)
    job={k:source[k] for k in ("mode","keyword","formats","theme","theme_options","captions","custom",
         "fixed","page","account","recipe","recipe_config","rules") if k in source}
    job.update(id=folder.name,created=now().isoformat(),keys=[key],seed=folder.name,wizard=True,
               per_ad=True,review_required=True,autopublish=False,budget=cfg["unit"]*(
                   1 if job["recipe_config"]["budget_basis"]=="selected" else 10),
               start_mode="immediate",start_at=None)
    write(folder/"job.json",job)
    write(folder/"candidates.json",[row])
    update(folder,state="running",stage="create")
    if not (folder/"campaign.json").exists():
        workflow.plan_selected(folder,job,studio.agent)
    plan=read(folder/"campaign.json")
    product=plan["sets"][0]
    claims={}
    for ad in product["ads"]:
        ad.update(entry[ad["kind"]])
        claims[ad["tag"]]=dict(key=key,name=ad["name"],kind=ad["kind"],job=folder.name)
    product["link"]=product["ads"][0]["link"]
    workflow.finalize_captions(plan)
    write(folder/"link-claims.json",claims)
    write(folder/"campaign.json",plan)
    if not same_plan(root,cfg):
        return
    studio.produce(folder,job)
    check=post_review.snapshot(folder)
    if not check["can_publish"]:
        raise ValueError(" / ".join(check["issues"]) or "ภาพหรือแคปชันยังไม่พร้อม")
    with LOCK:
        if same_plan(root,cfg) and data["profile"]==reserve.profile(root.parent):
            current=state(root,cfg)
            current["items"][key]=dict(id=folder.name,tags=item["tags"],digest=check["digest"],completed=now().isoformat())
            current.update(building=None,issue="",retry="")
            save(root,current)


def same_plan(root,cfg):
    current=routine.get(root,"routine")
    return current.get("enabled") and current.get("token")==cfg["token"]


def worker(root,cfg,row,entry):
    try:
        build(root,cfg,row,entry)
    except Exception as exc:
        with LOCK:
            if same_plan(root,cfg):
                data=state(root,cfg)
                item=data["items"].get(row["key"])
                message=str(exc)[:160] if isinstance(exc,ValueError) else "ทำคอนเทนต์ไม่สำเร็จ · "+type(exc).__name__
                retry=(now()+timedelta(minutes=30)).isoformat()
                if item:
                    item.update(error=message,retry=retry)
                if getattr(exc,"code","")=="meta_quota_exhausted" or not item:
                    data["retry"]=retry
                data.update(issue=message,building=None)
                save(root,data)
    finally:
        with LOCK:
            BUILDING.discard(root.name)


def schedule(parent,instant):
    """Independent of SHOP. A verification window must not block finished links."""
    import studio
    if BUILDING or studio.ACTIVE:
        return
    candidates=[]
    for path in parent.glob("*/routine.json"):
        cfg=read(path)
        if cfg.get("enabled") and cfg.get("queue"):
            root=path.parent
            pair=next_product(root,cfg,instant)
            if pair:
                candidates.append((state(root,cfg).get("last",""),root,cfg,pair))
    if candidates:
        _,root,cfg,(row,entry)=min(candidates)
        data=state(root,cfg)
        data["last"]=instant.isoformat()
        save(root,data)
        BUILDING.add(root.name)
        threading.Thread(target=worker,args=(root,cfg,row,entry),daemon=True).start()


def release(d,job):
    """Assemble this run from verified media. Never generate images or visit Shopee here."""
    import studio
    root,cfg=routine.policy(job)
    if (d/"campaign.json").exists():
        return studio.produce(d,job)
    stock=reserve.stock(root,now())
    data=state(root,cfg)
    available=prepared(stock,cfg,data)
    valid={}
    seen=set()
    for key,identity in job["due_content"].items():
        if available.get(key)!=identity or key in job["exclude_keys"] or not re.fullmatch("[a-f0-9]{12}",identity):
            continue
        folder=root/"reserve"/"bundles"/identity
        try:
            check=post_review.snapshot(folder)
            source=read(folder/"campaign.json")
        except (KeyError,OSError,ValueError):
            continue
        product=source["sets"][0]
        links={ad["link"] for ad in product["ads"]}
        if (not check["can_publish"] or check["digest"]!=data["items"][key]["digest"] or
                product["key"]!=key or source["page"]!=job["page"] or source["account"]!=job["account"] or
                source.get("page_id")!=job.get("page_id") or
                links & seen or any(ad["link"]!=stock["items"][key][ad["kind"]]["link"] for ad in product["ads"])):
            continue
        seen.update(links)
        valid[key]=(folder,product)
        if len(valid)>=job["count"]:
            break
    rows={row["key"]:row for row in stock.get("queue",[])}
    pool=[rows[key] for key in valid]
    if not routine.select(d,job,pool):
        return
    write(d/"candidates.json",pool)
    plan=core.campaign(d,pool,job["formats"])
    if job.get("page_id"):
        plan["page_id"]=job["page_id"]
    plan.update(page=cfg["page"],account=cfg["account"],objective="Traffic",recipe=job["recipe"],
                scale_recipe=None,start_mode="immediate",start_at=None,initial=len(pool)*cfg["unit"])
    for target in plan["sets"]:
        folder,product=valid[target["key"]]
        target.update({k:v for k,v in product.items() if k not in ("tag","ads","link","budget")})
        target["budget"]=cfg["unit"]
        (d/target["tag"]).mkdir(exist_ok=True)
        for ad,original in zip(target["ads"],product["ads"],strict=True):
            ad.update({k:v for k,v in original.items() if k not in ("name","tag","files","link")})
            for old,new in zip(original["files"],ad["files"],strict=True):
                shutil.copyfile(folder/old,d/new)
    with LOCK:
        routine.policy(job)
        current=reserve.stock(root,now())
        if current.get("token")!=cfg["token"] or any(
                current["items"].get(k)!=stock["items"][k] for k in valid):
            raise ValueError("คลังสินค้าหรือบัญชีเปลี่ยนก่อนส่งงาน")
        if reserve.claim(d,job,plan,now())!=len(pool)*len(job["formats"]):
            raise ValueError("ลิงก์ไม่ครบตามโพสต์ที่เตรียมไว้")
        update(d,qualified=len(pool),found=len(pool),message=f"พร้อมส่ง {len(pool)} ชุด · งบ {plan['initial']} บาท")
    studio.produce(d,job)
