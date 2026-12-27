"""Channel input for Shopee products. Never use an imported URL as the ad destination."""
import re
from datetime import timedelta
from pathlib import Path
from time import sleep
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

import browser
import offer_store
from core import read, write

PRODUCT = re.compile(r"/(?:product/([1-9][0-9]{0,21})/([1-9][0-9]{0,21})|([^/]*)-i\.([1-9][0-9]{0,21})\.([1-9][0-9]{0,21})|i\.([1-9][0-9]{0,21})\.([1-9][0-9]{0,21}))/?")
SHORT = re.compile(r"/[a-zA-Z0-9_-]{4,64}/?")
LIMIT = 100


def parse(url):
    if not isinstance(url,str) or len(url)>2048 or re.search(r"[\s\\\x00-\x1f]",url):
        raise ValueError("ใช้ลิงก์สินค้า Shopee ประเทศไทยเท่านั้น")
    parts=urlsplit(url)
    host=parts.netloc.lower()
    if parts.scheme=="https":
        if host=="s.shopee.co.th" and SHORT.fullmatch(parts.path):
            return "", "https://s.shopee.co.th"+parts.path.rstrip("/"), ""
        if host in ("shopee.co.th","www.shopee.co.th","m.shopee.co.th"):
            match=PRODUCT.fullmatch(parts.path)
            if match:
                a,b,slug,c,d,e,f=match.groups()
                key=(a or c or e)+"-"+(b or d or f)
                title=" ".join(unquote(slug or "").replace("-"," ").split())[:100]
                return key, "https://shopee.co.th/product/"+key.replace("-","/"), title
    raise ValueError("กรุณาใช้ลิงก์หน้าสินค้า Shopee ไทย หรือลิงก์ s.shopee.co.th")


def inputs(text):
    if not isinstance(text,str) or len(text)>100000:
        raise ValueError("วางลิงก์สินค้าไม่เกิน 100 รายการ")
    items={}
    for number,line in enumerate(text.splitlines(),1):
        if not line.strip():
            continue
        try:
            key,url,title=parse(line.strip())
        except ValueError as exc:
            raise ValueError(f"ลิงก์บรรทัดที่ {number} ไม่ถูกต้อง วางลิงก์หน้าสินค้า Shopee หนึ่งลิงก์ต่อบรรทัด") from exc
        if len(items)>=LIMIT and url not in items:
            raise ValueError("เพิ่มลิงก์สินค้าได้สูงสุด 100 รายการ")
        if url not in items or title:
            items[url]=dict(url=url,key=key,title=title,source=line.strip().split("?")[0].split("#")[0])
    return list(items.values())


def inspect_product(url, work):
    """Only navigate to a normalized Thai product URL or a Shopee short link."""
    with browser.session("shopee") as page:
        page.goto(parse(url)[1],wait_until="domcontentloaded",timeout=30000)
        browser.wait_for_shopee(page,work,"products")
        key,_,slug=parse(page.url)
        if not key:
            raise ValueError("ลิงก์สั้นยังไม่เปิดหน้าสินค้า ลองใช้ลิงก์เต็ม")
        if slug:
            return key,slug
        name=page.locator("h1:visible").first
        try:
            title=name.inner_text(timeout=4000)
        except browser.PlaywrightError:
            title=page.title().split(" | ")[0]
        return key," ".join(title.split())[:100]


def collect_one(root, work, job, links, moment, *, daily=False):
    """Try one pending input. Resolve against the local catalog by both IDs first."""
    import studio
    path=work/"imports.json"
    state=read(path) if path.is_file() else {}
    recent=offer_store.recent(root.parent,moment,set())
    pending=[]
    for item in links:
        url=item["url"]
        record=state.setdefault(url,dict(key=item["key"],title=item["title"]))
        if item["title"]:
            record["title"]=item["title"]
        if record["key"] in recent:
            record.pop("retry",None)
            record.pop("error",None)
        elif record.get("retry","")<=moment.isoformat():
            pending.append(url)
    state={row["url"]:state[row["url"]] for row in links}
    write(path,state)
    if not pending or studio.search_pause(root.parent):
        return False
    url=pending[0]
    record=state[url]
    record["retry"]=(moment+timedelta(hours=6)).isoformat()
    try:
        with studio.SHOP:
            if daily and studio.ACTIVE:
                record.pop("retry",None)
                return False
            if not record["key"] or not record["title"]:
                key,title=inspect_product(url,work)
                if record["key"] and record["key"]!=key:
                    raise ValueError("รหัสสินค้าไม่ตรงกับลิงก์")
                record.update(key=key,title=title)
            if record["key"] in recent or not record["title"]:
                return True
            with TemporaryDirectory(dir=work) as temp:
                folder=Path(temp)
                write(folder/"keywords.json",[record["title"]])
                write(folder/"job.json",job)
                studio.pull_term(root,folder,job,record["title"])
                if (folder/"partial.json").exists():
                    reason=read(folder/"partial.json")
                    if reason in studio.RETRY_MINUTES:
                        studio.pause_search(root,reason)
                    record["retry"]=(moment+timedelta(minutes=30)).isoformat()
        return True
    except browser.ShopeeLimited:
        studio.pause_search(root,"verify_traffic")
        record["retry"]=(moment+timedelta(minutes=20)).isoformat()
        return True
    except (ValueError,browser.PlaywrightError) as exc:
        record["error"]=str(exc)[:140] if isinstance(exc,ValueError) else "อ่านหน้าสินค้าไม่ได้"
        return True
    finally:
        write(path,state)


def keys(work, links):
    path=work/"imports.json"
    state=read(path) if path.is_file() else {}
    return {state.get(row["url"],row)["key"] for row in links}-{""}


def order(work,links):
    path=work/"imports.json"
    state=read(path) if path.is_file() else {}
    return [state.get(row["url"],row) for row in links]


def statuses(work,links,recent,eligible,blocked,consumed):
    rows=[]
    seen=set()
    for i,entry in enumerate(order(work,links),1):
        key=entry["key"]
        name=recent.get(key,(None,{}))[1].get("name") or entry.get("title") or f"ลิงก์ที่ {i}"
        if key in seen:
            reason="ลิงก์ซ้ำ"
        elif key in consumed:
            reason="ใช้ไปแล้ว"
        elif key in blocked:
            reason="กำลังยิงหรืออยู่ในช่วงเว้นซ้ำ"
        elif key in eligible:
            seen.add(key)
            continue
        elif key in recent:
            reason="ไม่ผ่านตัวกรองหรือโปรไม่พร้อม"
        elif entry.get("retry"):
            reason=entry.get("error") or "ยังไม่พบสินค้าตรงร้านใน Affiliate"
        else:
            rows.append(dict(name=name,status="รออ่านลิงก์"))
            continue
        if key:
            seen.add(key)
        rows.append(dict(name=name,status="ข้าม",reason=reason))
    return rows


def import_now(d,job):
    """A single manual batch only ever offers the exact requested products for selection."""
    import studio
    from core import now,update
    links=job["product_links"]
    for i in range(len(links)):
        existing=offer_store.recent(d.parent,now(),set())
        if studio.search_pause(d.parent) or len(keys(d,links) & existing.keys())==len(links):
            break
        if i:
            sleep(5)
        update(d,message=f"กำลังอ่านลิงก์สินค้า {i+1} / {len(links)}")
        if not collect_one(d,d,job,links,now()):
            break
    recent=offer_store.recent(d.parent,now(),set())
    raw=[recent[key][1] for key in sorted(keys(d,links)) if key in recent]
    pool=studio.qualifying_products(raw,job)
    positions={r["key"]:i for i,r in reversed(list(enumerate(order(d,links))))}
    pool.sort(key=lambda p:positions[p["key"]])
    write(d/"candidates.json",pool)
    update(d,state="choosing" if pool else "empty",stage="search",found=len(raw),qualified=len(pool),
           message=f"ผ่านกฎ {len(pool)} จาก {len(links)} ลิงก์ · ยังไม่พบใน Affiliate {len(links)-len(raw)} · ไม่ผ่านตัวกรอง {len(raw)-len(pool)}")
