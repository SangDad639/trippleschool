"""Local, single-use Affiliate links. Shared offer data never contains tracking URLs."""
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
import re
import threading
import uuid

import browser
import discovery
import offer_store
import product_queue
from core import LOCK, FORMATS, now, project, read, write, clear_verification

DAYS = 3
GAP = 5
URL = re.compile(r"https://s\.shopee\.co\.th/[a-zA-Z0-9_-]+")
TAG = re.compile(r"rs[a-f0-9]{16}")


def get(path):
    return read(path) if path.is_file() else {}


def profile(parent):
    return get(parent/"link-profile.json").get("revision", "original")


def rotate(parent):
    # Discard eligibility on account changes without storing cookies or identifiers.
    write(parent/"link-profile.json",dict(revision=uuid.uuid4().hex))


def stock(root, moment):
    data = get(root/"reserve"/"stock.json")
    scope = profile(root.parent)
    if data.get("profile") != scope:
        return dict(profile=scope,items={})
    cutoff = (moment-timedelta(days=DAYS)).isoformat()
    data["items"] = {key:entry for key,entry in data["items"].items()
                     if cutoff <= entry["created"] <= moment.isoformat()}
    return data


def ready(entry, formats):
    return all(URL.fullmatch(entry.get(kind,{}).get("link","")) and
               TAG.fullmatch(entry[kind].get("tag","")) for kind in formats)


def root_for(d, job):
    return project(job["series"]) if job.get("series") else d


def available(d, job, moment):
    root = root_for(d,job)
    data = stock(root,moment)
    if job.get("series") and data.get("token") != job.get("token"):
        return {}
    entries = data["items"]
    if not entries:
        return {}
    return {key:pair for key,pair in offer_store.recent(root.parent,moment,set()).items()
            if key in entries and ready(entries[key],job["formats"])}


def claim(d, job, plan, moment):
    """Remove before handing off. A crash can waste a link but cannot give it to a second ad."""
    if not job.get("per_ad") or job.get("mode")!="codex":
        return 0
    root = root_for(d,job)
    with LOCK:
        data = stock(root,moment)
        if job.get("series") and data.get("token")!=job.get("token"):
            return 0
        claims = get(d/"link-claims.json")
        added = 0
        for product in plan["sets"]:
            entry = data["items"].get(product["key"],{})
            for ad in product["ads"]:
                kind = ad["kind"]
                if ad.get("link") or not ready(entry,[kind]):
                    continue
                item = entry.pop(kind)
                ad.update(link=item["link"],tag=item["tag"])
                claims[ad["tag"]] = dict(key=product["key"],name=ad["name"],kind=kind,job=d.name)
                added += 1
            if not product.get("link"):
                product["link"] = product["ads"][0].get("link","")
            if not any(k in entry for k in FORMATS):
                data["items"].pop(product["key"],None)
        if added:
            if job.get("queue"):
                claimed={p["key"] for p in plan["sets"]}
                data["queue"]=[row for row in data.get("queue",[]) if row["key"] not in claimed]
                data["consumed"]=sorted(set(data.get("consumed",[]))|claimed)
            write(root/"reserve"/"stock.json",data)
            write(d/"link-claims.json",claims)
            write(d/"campaign.json",plan)
        return added


def matches_claim(d, product, ad):
    tag = ad.get("tag","")
    expected = dict(key=product["key"],name=ad["name"],kind=ad["kind"],job=d.name)
    if get(d/"link-claims.json").get(tag)!=expected:
        return False
    if TAG.fullmatch(tag):
        return True
    job=get(d/"job.json")
    source=job.get("remainder_of","")
    if not re.fullmatch(r"[a-f0-9]{12}",source) or not re.fullmatch("as"+source+r"[0-9]{3}[12]",tag):
        return False
    first=project(source)
    if not (first/"published.json").exists() or get(first/"job.json").get("token")!=job.get("token"):
        return False
    return any(p["key"]==product["key"] and a["kind"]==ad["kind"]
               and a["tag"]==tag and a.get("link")==ad.get("link")
               for p in get(first/"remainder.json").get("sets",[]) for a in p["ads"])


def request(d, keys, formats):
    """Manual runs only prepare explicitly selected products and formats."""
    job = read(d/"job.json")
    if (job["mode"]!="codex" or job.get("series") or get(d/"status.json").get("state")!="choosing"
            or not isinstance(keys,list) or not 1<=len(keys)<=10 or len(set(keys))!=len(keys)
            or not set(keys)<={p["key"] for p in read(d/"candidates.json")}
            or not isinstance(formats,list) or not formats or not set(formats)<=set(FORMATS)):
        raise ValueError("เลือกสินค้าและรูปแบบโพสต์ก่อนเตรียมลิงก์")
    old=get(d/"reserve"/"request.json")
    if old.get("keys")!=keys or old.get("formats")!=formats:
        write(d/"reserve"/"status.json",{})
    write(d/"reserve"/"request.json",dict(keys=keys,formats=formats,profile=profile(d.parent),
          expires=(now()+timedelta(hours=1)).isoformat()))


def config(root, moment):
    cfg=get(root/"routine.json")
    if cfg.get("enabled") and cfg.get("single_batch"):
        return {}
    if cfg.get("enabled") and cfg.get("unattended") and cfg.get("fallback"):
        return cfg
    req=get(root/"reserve"/"request.json")
    if (req and req["expires"]>moment.isoformat() and req["profile"]==profile(root.parent)
            and get(root/"status.json").get("state")=="choosing"):
        return req
    return {}


def summary(root, moment):
    cfg=config(root,moment)
    if not cfg:
        return None
    status=get(root/"reserve"/"status.json")
    keys=cfg.get("keys")
    data=stock(root,moment)
    entries=data["items"] if data.get("token")==cfg.get("token") else {}
    count=sum(1 for key,item in entries.items() if (not keys or key in keys) and ready(item,cfg["formats"]))
    result=dict(ready=count,target=len(keys) if keys else cfg["count"]*DAYS,
                note=status.get("note",""),next=status.get("next"))
    if cfg.get("queue") and data.get("token")==cfg.get("token"):
        queue=data.get("queue",[])
        result.update(waiting=sum(not ready(entries.get(row["key"],{}),cfg["formats"]) for row in queue),
                      imported=data.get("imported",0),links=len(cfg.get("links",[])))
    if cfg.get("queue"):
        import daily_content
        result["content"]=daily_content.overview(root,cfg,data)
    return result


def blocked(root,cfg):
    """Avoid preparing links for active or recently used products. Rechecked at selection."""
    keys=set()
    for file in root.parent.glob("*/job.json"):
        job=read(file)
        if job.get("page")!=cfg["page"]:
            continue
        folder=file.parent
        receipt=get(folder/"published.json")
        if not receipt:
            if job.get("series") and get(folder/"status.json").get("state") not in ("empty","skipped"):
                keys.update(job.get("keys",[]))
            continue
        age=(now().date()-datetime.fromisoformat(receipt["time"]).date()).days
        if cfg["duplicates"]=="never" or (cfg["duplicates"]=="days" and age<cfg["days"]):
            keys.update(job.get("keys",[]))
        else:
            state=get(folder/"cpc.json")
            keys.update(p["key"] for p in get(folder/"campaign.json").get("sets",[])
                        if p["tag"] not in state.get("stopped",{}) and p["tag"] not in state.get("deleted",{}))
    return keys


def candidates(root, cfg, work, data, moment):
    """One term at most per fill. Reuse qualified local products before fetching more."""
    import studio
    spec=cfg["query"]
    params=(discovery.search_data(spec["text"],cfg["count"],moment,True,spec.get("filters"))
            if spec["kind"]=="rules" else spec)
    job=dict(params,mode="codex",id=root.name,created=moment.isoformat(),min=0,autobuild=True,
             exclude_keys=list(blocked(root,cfg)),pull_count=studio.PULL_COUNT)
    if job.get("discovery_text"):
        day=work/("rules-"+moment.date().isoformat()+"-"+cfg["token"][:8])
        day.mkdir(exist_ok=True)
        discovery.prepare(day,job,studio.agent)
        if job["discovery_plan"].get("manual"):
            return [],"กฎนี้ต้องตรวจด้วยตนเอง"
    terms=job.get("discovery_plan",{}).get("terms") or [job["keyword"]]
    words=[term.casefold() for term in terms]
    links=cfg.get("links",[])
    if cfg.get("queue") and len(data["items"])>=cfg["count"]*DAYS and all(
            ready(entry,cfg["formats"]) for entry in data["items"].values()):
        return [],"คลังพร้อมสำหรับ 3 รอบ"
    looked_up=links and product_queue.collect_one(root,work,job,links,moment,daily=True)
    manual=product_queue.keys(work,links)
    recent=offer_store.recent(root.parent,moment,set())
    data["imported"]=len(manual & recent.keys())
    pool=studio.qualifying_products([row for _,row in recent.values()],job)
    if cfg.get("links_only"):
        consumed=set(data.get("consumed",[]))
        choices=[p for p in pool if p["key"] in manual-consumed]
        data["skips"]=product_queue.statuses(work,links,recent,{p["key"] for p in choices},
                                            job["exclude_keys"],consumed)
        pending=any(row["status"]=="รออ่านลิงก์" for row in data["skips"])
        if choices or pending or not cfg.get("refill_ai") or looked_up:
            positions={entry["key"]:i for i,entry in reversed(list(enumerate(product_queue.order(work,links))))}
            choices.sort(key=lambda p:positions[p["key"]])
            data["queue"]=[dict(p,manual=True) for p in choices]
            valid={p["key"] for p in choices}
            entries=data["items"]={k:v for k,v in data["items"].items() if k in valid}
            missing=[p["key"] for p in choices if not ready(entries.get(p["key"],{}),cfg["formats"])]
            if missing or pending or looked_up:
                return missing,""
            if choices:
                return [],"เตรียมลิงก์ที่เลือกครบแล้ว"
            return [],"คิวหมดแล้ว · เพิ่มลิงก์สินค้าเพื่อเตรียมรอบใหม่"
        pool=[p for p in pool if p["key"] not in manual]
        job["exclude_keys"].extend(manual)
        manual=set()
    entries=data["items"]
    valid={p["key"] for p in pool}
    for key in list(entries):
        if key not in valid:
            entries.pop(key)
    if cfg.get("queue"):
        return prepare_queue(root,cfg,work,data,job,pool,manual,terms,looked_up)
    if sum(ready(item,cfg["formats"]) for item in entries.values())>=cfg["count"]*DAYS:
        return [],"คลังพร้อมสำหรับ 3 รอบ"
    pending=[p for p in pool if p["key"] in entries and not ready(entries[p["key"]],cfg["formats"])]
    if pending:
        return [p["key"] for p in pending],""
    pool=[p for p in pool if p["key"] not in entries and any(w in p["name"].casefold() for w in words)]
    cursor=data.get("cursor",0)
    with TemporaryDirectory(dir=work) as temp:
        folder=Path(temp)
        if not pool or data.pop("pull_next",False):
            term=terms[cursor%len(terms)]
            data["cursor"]=cursor+1
            write(folder/"keywords.json",[term])
            write(folder/"job.json",job)
            with studio.SHOP:
                if studio.ACTIVE or config(root,now())!=cfg:
                    return [],"รอรอบเติมถัดไป"
                studio.pull_term(root,folder,job,term)
            if (folder/"partial.json").exists():
                reason=read(folder/"partial.json")
                if reason in studio.RETRY_MINUTES:
                    studio.pause_search(root,reason)
                return [],"พักเติมสินค้า · Shopee ยังไม่พร้อม"
            pool=[p for p in studio.qualifying_products(read(folder/"feed.json"),job) if p["key"] not in entries]
        if pool:
            chosen=studio.relevant_products(folder,job,pool[:40],"reserve")
            if chosen:
                return [p["key"] for p in studio.ranked(chosen,job)],""
        data["pull_next"]=True
        return [],"ยังไม่พบสินค้าใหม่ที่ตรงกฎ"


def prepare_queue(root,cfg,work,data,job,pool,manual,terms,looked_up):
    """Keep an ordered shortlist. Classify each new title once per rule plan."""
    import studio
    entries=data["items"]
    target=cfg["count"]*DAYS
    words=[w.casefold() for w in terms]
    only=cfg.get("links_only") and not cfg.get("refill_ai")
    decisions=data.setdefault("decisions",{})
    if data.get("plan")!=job.get("discovery_plan"):
        decisions.clear()
        data["plan"]=job.get("discovery_plan")
    def matching(products):
        return [p for p in products if p["key"] in manual or
                (not only and any(w in p["name"].casefold() for w in words))]
    def shortlist(products):
        result=[]
        for p in products:
            decision=decisions.get(p["key"],{})
            if decision.get("name")==p["name"] and decision.get("ok"):
                result.append(dict(p,priority=decision["priority"]))
        return studio.ranked(result,job)
    products=matching(pool)
    known={p["key"]:p["name"] for p in products}
    for key in list(decisions):
        if decisions[key]["name"]!=known.get(key):
            decisions.pop(key)
    batch=[p for p in products if p["key"] not in decisions]
    batch.sort(key=lambda p:p["key"] not in manual)
    with TemporaryDirectory(dir=work) as temp:
        folder=Path(temp)
        if not only and not looked_up and not batch and not any(
                not ready(entries.get(p["key"],{}),cfg["formats"]) for p in shortlist(products)):
            if len(entries)>=target:
                return [],"คลังพร้อมสำหรับ 3 รอบ"
            cursor=data.get("cursor",0)
            term=terms[cursor%len(terms)]
            data["cursor"]=cursor+1
            write(folder/"keywords.json",[term])
            write(folder/"job.json",job)
            with studio.SHOP:
                if studio.ACTIVE or config(root,now())!=cfg:
                    return [],"รอรอบเติมถัดไป"
                studio.pull_term(root,folder,job,term)
            if (folder/"partial.json").exists():
                reason=read(folder/"partial.json")
                if reason in studio.RETRY_MINUTES:
                    studio.pause_search(root,reason)
                return [],"พักเติมสินค้า · Shopee ยังไม่พร้อม"
            recent=offer_store.recent(root.parent,now(),set())
            products=matching(studio.qualifying_products([row for _,row in recent.values()],job))
            batch=[p for p in products if decisions.get(p["key"],{}).get("name")!=p["name"]]
        if batch:
            batch=batch[:60]
            matches=batch if only else studio.relevant_products(folder,job,batch,"queue")
            accepted={p["key"]:p.get("priority",99) for p in matches}
            for p in batch:
                key=p["key"]
                decisions[key]=dict(name=p["name"],ok=key in accepted,priority=accepted.get(key,99))
    ranked=shortlist(products)
    data["queue"]=ranked
    valid={row["key"] for row in data["queue"]}
    for key in list(entries):
        if key not in valid:
            entries.pop(key)
    if len(entries)>=target and all(ready(row,cfg["formats"]) for row in entries.values()):
        return [],"คลังพร้อมสำหรับ 3 รอบ"
    missing=[p["key"] for p in ranked if not ready(entries.get(p["key"],{}),cfg["formats"])]
    if not missing:
        return [],"" if looked_up else "รอสินค้าที่ผ่านกฎเพิ่ม"
    return missing,""


def fill(root,cfg):
    import studio
    work=root/"reserve"
    work.mkdir(exist_ok=True)
    moment=now()
    with LOCK:
        data=stock(root,moment)
        previous=get(work/"stock.json")
    if data.get("token")!=cfg.get("token"):
        data=dict(profile=profile(root.parent),items={},token=cfg.get("token"))
    if "keys" in cfg:
        keys,note=cfg["keys"],""
    else:
        keys,note=candidates(root,cfg,work,data,moment)
    with studio.SHOP:
        with LOCK:
            if (config(root,now())!=cfg or profile(root.parent)!=data["profile"] or previous!=get(work/"stock.json")
                    or studio.search_pause(root.parent) or studio.ACTIVE):
                return "รอรอบเติมถัดไป"
            write(work/"stock.json",data)
        item=next((key for key in keys if not ready(data["items"].get(key,{}),cfg["formats"])
                   and data["items"].get(key,{}).get("retry","")<=moment.isoformat()),None)
        if not item:
            return note or ("รอลองสร้างลิงก์อีกครั้ง" if cfg.get("queue") and keys else "เตรียมลิงก์ครบแล้ว")
        entry=data["items"].setdefault(item,dict(created=now().isoformat()))
        with browser.session("shopee") as page:
            for kind in cfg["formats"]:
                if ready(entry,[kind]):
                    continue
                if config(root,now())!=cfg or profile(root.parent)!=data["profile"]:
                    break
                tag="rs"+uuid.uuid4().hex[:16]
                try:
                    url=browser.custom_link(page,dict(key=item,tag=tag),work)
                    if not URL.fullmatch(url) or any(url==row.get(k,{}).get("link")
                            for row in data["items"].values() for k in FORMATS):
                        raise browser.MissingAffiliateLink("Shopee ส่งลิงก์ซ้ำหรือไม่สมบูรณ์")
                except browser.MissingAffiliateLink:
                    if not cfg.get("queue"):
                        raise
                    entry["retry"]=(now()+timedelta(minutes=30)).isoformat()
                else:
                    entry.pop("retry",None)
                    entry[kind]=dict(tag=tag,link=url)
                with LOCK:
                    if config(root,now())!=cfg or profile(root.parent)!=data["profile"]:
                        return "รอรอบเติมถัดไป"
                    latest=get(work/"stock.json")
                    latest["items"][item]=entry
                    write(work/"stock.json",latest)
                if entry.get("retry"):
                    break
    return ""


def worker(root,cfg):
    import studio
    work=root/"reserve"
    seconds=15 if "keys" in cfg else GAP*60
    note="พักเติมคลังชั่วคราว"
    try:
        note=fill(root,cfg)
        if note and note!="รอรอบเติมถัดไป":
            seconds=30*60
    except browser.ShopeeLimited:
        studio.pause_search(root,"verify_traffic")
        note="Shopee จำกัดการสร้างลิงก์ · ระบบจะลองใหม่"
        seconds=20*60
    except Exception as exc:
        seconds=30*60
        note=str(exc)[:140] if isinstance(exc,ValueError) else "เติมคลังไม่สำเร็จ · รอลองใหม่"
    finally:
        with LOCK:
            studio.FILLING.discard(root.name)
            clear_verification(work)
            write(work/"status.json",dict(note=note,next=(now()+timedelta(seconds=seconds)).isoformat()))
            if "keys" not in cfg:
                write(root.parent/"reserve-next.json",(now()+timedelta(minutes=GAP)).isoformat())


def schedule(parent,moment):
    """Called under LOCK on an idle scheduler tick. Never enqueue a campaign."""
    import studio
    if studio.ACTIVE or studio.FILLING or studio.search_pause(parent):
        return
    roots={path.parent.parent for path in parent.glob("*/reserve/request.json")}
    roots.update(path.parent for path in parent.glob("*/routine.json"))
    due=[]
    next_daily=get(parent/"reserve-next.json") or ""
    for root in roots:
        cfg=config(root,moment)
        # Legacy keyword/rule schedules also wait for their daily round.
        if not cfg.get("queue") and "keys" not in cfg:
            continue
        if not cfg or ("keys" not in cfg and next_daily>moment.isoformat()):
            continue
        status=get(root/"reserve"/"status.json")
        at=status.get("next","")
        if at<=moment.isoformat():
            due.append((at,root.name,root,cfg))
    if not due:
        return
    _,_,root,cfg=min(due)
    studio.FILLING.add(root.name)
    threading.Thread(target=worker,args=(root,cfg),daemon=True).start()
