"""Review the exact posts and media that the user will approve for publication."""
import hashlib
import base64
import binascii
import copy
import json
import os
import re
import time
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from PIL import Image,ImageOps
from core import MEDIA_FILES, BKK, now, read, write, money
import ad_naming
from link_reserve import matches_claim


def _image_path(d,filename):
    if not re.fullmatch("as"+d.name+r"\d{3}/(?:square|[1-4])\.jpg",filename):
        raise ValueError("ไฟล์ภาพไม่ตรงกับงานนี้")
    path=(d/filename).resolve()
    if not path.is_relative_to(d.resolve()):
        raise ValueError("ไฟล์ภาพต้องอยู่ในโปรเจกต์นี้")
    return path


def _atomic_image(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix("."+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_bytes(data)
        for attempt in range(5):
            try:
                os.replace(tmp,path)
                break
            except PermissionError:
                if attempt==4:
                    raise
                time.sleep(.025*(attempt+1))
    finally:
        tmp.unlink(missing_ok=True)


def _restore_edit(d):
    marker=d/"post-edit-pending.json"
    revision=read(marker)["revision"]
    if not re.fullmatch(r"[a-f0-9]{32}",revision):
        raise ValueError("ข้อมูลกู้คืนการแก้ไขไม่ถูกต้อง")
    folder=d/"post-edits"/revision
    backup=read(folder/"backup.json")
    for index,item in enumerate(backup["images"]):
        path=_image_path(d,item["path"])
        if item["existed"]:
            _atomic_image(path,(folder/f"{index}.jpg").read_bytes())
        else:
            path.unlink(missing_ok=True)
    write(d/"campaign.json",backup["plan"])
    if backup["record"] is not None:
        write(d/"ads-draft.json",backup["record"])
    marker.unlink()


def _replacement(data):
    if not isinstance(data,str) or len(data)>7*1024*1024:
        raise ValueError("รูปต้องมีขนาดไม่เกิน 5 MB")
    match=re.fullmatch(r"data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/=\r\n]+)",data)
    if not match:
        raise ValueError("ใช้ไฟล์ JPG, PNG หรือ WebP")
    try:
        raw=base64.b64decode(match[1],validate=True)
        if len(raw)>5*1024*1024:
            raise ValueError("รูปต้องมีขนาดไม่เกิน 5 MB")
        with Image.open(BytesIO(raw)) as source:
            if source.format not in ("JPEG","PNG","WEBP") or source.width*source.height>20000000:
                raise ValueError("รูปต้องเป็น JPG, PNG หรือ WebP ขนาดไม่เกิน 20 ล้านพิกเซล")
            image=ImageOps.contain(ImageOps.exif_transpose(source).convert("RGBA"),(1080,1080))
            canvas=Image.new("RGB",(1080,1080),"white")
            canvas.paste(image,((1080-image.width)//2,(1080-image.height)//2),image)
            result=BytesIO()
            canvas.save(result,format="JPEG",quality=95)
            return result.getvalue()
    except (OSError,binascii.Error,Image.DecompressionBombError) as error:
        raise ValueError("เปิดไฟล์ภาพไม่ได้ กรุณาเลือกรูปใหม่") from error


def save_post(d,payload):
    """Edit local posts only; preserve remote IDs and queue the changed ad for resync."""
    import facebook_ads
    from workflow import caption_with_link
    with facebook_ads.exclusive():
        if (d/"post-edit-pending.json").exists():
            _restore_edit(d)
        status=read(d/"status.json")
        if (status.get("state")!="ready" or (d/"published.json").exists() or (d/"publishing.lock").exists()):
            raise ValueError("แก้ไขได้ก่อนเริ่มยิงแอดเท่านั้น รอให้งานพร้อมก่อน")
        current=snapshot(d)
        if payload.get("review_digest")!=current["digest"]:
            raise ValueError("โพสต์เปลี่ยนแล้ว กรุณาตรวจอีกครั้งก่อนแก้ไข")
        old=read(d/"campaign.json")
        plan=copy.deepcopy(old)
        matches=[(p,a) for p in plan["sets"] for a in p["ads"] if a["name"]==payload.get("name")]
        if len(matches)!=1:
            raise ValueError("ไม่พบโพสต์ที่ต้องการแก้ไข")
        product,ad=matches[0]
        headline,caption,link=(payload.get(k) for k in ("headline","caption","link"))
        if (not isinstance(headline,str) or len(headline)>200 or not isinstance(caption,str)
                or not caption.strip() or len(caption)>4000 or not isinstance(link,str)
                or not re.fullmatch(r"https://s\.shopee\.co\.th/[\w-]+",link.strip())):
            raise ValueError("ตรวจพาดหัว แคปชัน และลิงก์ Shopee Affiliate ให้ถูกต้อง")
        link=link.strip()
        if any(a is not ad and a.get("link")==link for p in plan["sets"] for a in p["ads"]):
            raise ValueError("ลิงก์นี้ใช้กับโพสต์อื่นแล้ว กรุณาใช้ลิงก์แยกของโพสต์นี้")
        if ad.get("link") and ad["link"]!=link:
            caption=caption.replace(ad["link"],link)
        ad.update(headline=headline.strip(),caption=caption_with_link(caption,link),link=link)
        product["caption"]=product["ads"][0]["caption"]
        if product["ads"][0] is ad:
            product["link"]=link
        images=payload.get("images")
        files=ad["files"]
        if (not isinstance(images,list) or len(images)!=len(files)
                or any(not isinstance(image,dict) or type(image.get("from")) is not int for image in images)
                or sorted(image["from"] for image in images)!=list(range(len(files)))):
            raise ValueError("จำนวนและลำดับรูปไม่ถูกต้อง")
        changed_images={}
        for index,image in enumerate(images):
            if image.get("data") is not None:
                changed_images[files[index]]=_replacement(image["data"])
            elif image["from"]!=index:
                changed_images[files[index]]=_image_path(d,files[image["from"]]).read_bytes()
        if plan==old and not changed_images:
            return current
        record=read(d/"ads-draft.json") if (d/"ads-draft.json").exists() else None
        updated_record=copy.deepcopy(record)
        if record is not None:
            if record.get("fingerprint")!=facebook_ads.fingerprint(old):
                raise ValueError("แบบร่าง Meta ไม่ตรงกับงาน ต้องตรวจแบบร่างก่อนแก้ไข")
            updated_record["fingerprint"]=facebook_ads.fingerprint(plan)
            updated_record.pop("reviewed",None)
            remote_set=updated_record.get("sets",{}).get(product["tag"],{})
            remote=remote_set.get("ads",{}).get(ad["name"])
            if remote is not None:
                remote["prepared"]=False
                remote["text_only"]=not changed_images and (remote.get("text_only") or record["sets"][product["tag"]]["ads"][ad["name"]].get("prepared",False))
                remote_set["prepared"]=False
        folder=d/"post-edits"/uuid.uuid4().hex
        folder.mkdir(parents=True)
        backup_images=[]
        for index,filename in enumerate(changed_images):
            path=_image_path(d,filename)
            backup_images.append(dict(path=filename,existed=path.exists()))
            if path.exists():
                (folder/f"{index}.jpg").write_bytes(path.read_bytes())
        write(folder/"backup.json",dict(plan=old,record=record,images=backup_images))
        write(d/"post-edit-pending.json",dict(revision=folder.name))
        try:
            (d/"post-approval.json").unlink(missing_ok=True)
            for filename,data in changed_images.items():
                _atomic_image(_image_path(d,filename),data)
            write(d/"campaign.json",plan)
            if updated_record is not None:
                write(d/"ads-draft.json",updated_record)
            (d/"ads-review.json").unlink(missing_ok=True)
            (d/"post-edit-pending.json").unlink()
        except Exception:
            _restore_edit(d)
            raise
        return snapshot(d)


def snapshot(d):
    pending=d/"post-edit-pending.json"
    if pending.exists():
        import facebook_ads
        try:
            with facebook_ads.exclusive():
                if pending.exists():
                    _restore_edit(d)
        except ValueError as error:
            if "กำลังใช้หน้าต่าง" not in str(error):
                raise
    job,plan=read(d/"job.json"),read(d/"campaign.json")
    labels=ad_naming.names(plan,job)
    campaigns=ad_naming.hierarchy(plan,job)
    issues=[]
    if pending.exists():
        issues.append("กำลังบันทึกการแก้ไขโพสต์")
    posts=[]
    media=[]
    links=set()
    tags=set()
    expected_formats=job.get("formats",[])
    if (plan.get("name")!="AS-"+d.name or plan.get("account")!=job.get("account")
            or plan.get("page")!=job.get("page") or plan.get("page_id")!=job.get("page_id") or plan.get("objective")!="Traffic"
            or [p["key"] for p in plan["sets"]]!=job.get("keys")
            or plan.get("start_mode")!=job.get("start_mode") or plan.get("start_at")!=job.get("start_at")):
        issues.append("บัญชี เพจ สินค้า หรือเวลาเริ่มไม่ตรงกับที่เลือก")
    if not plan.get("sets") or sum(money(p["budget"]) for p in plan["sets"])!=money(plan["initial"]):
        issues.append("งบรวมไม่ตรงกับงบของชุดโฆษณา")
    from workflow import allocate
    amounts=allocate(job["budget"],len(job["keys"]),job.get("recipe_config",{}).get("budget_basis","ten"))
    if [p["budget"] for p in plan["sets"]]!=amounts:
        issues.append("งบของชุดโฆษณาไม่ตรงกับสูตรที่เลือก")
    if plan.get("start_mode")=="scheduled":
        start=datetime.fromisoformat(plan["start_at"])
        if (start if start.tzinfo else start.replace(tzinfo=BKK))<=now():
            issues.append("เลยเวลาเริ่มยิงที่ตั้งไว้แล้ว ต้องเลือกเวลาใหม่")
    if job.get("mode")=="sample":
        issues.append("งานตัวอย่างไม่สามารถยิงโฆษณาได้")
    for set_index,product in enumerate(plan["sets"],1):
        if [a["kind"] for a in product["ads"]]!=expected_formats:
            issues.append("รูปแบบโพสต์ไม่ตรงกับที่เลือก")
        if not product.get("ready"):
            issues.append("ยังสร้างสื่อไม่ครบทุกสินค้า")
        for ad in product["ads"]:
            problems=[]
            link=ad.get("link","")
            caption=ad.get("caption","")
            tag=ad.get("tag",product["tag"])
            valid_link=bool(re.fullmatch(r"https://s\.shopee\.co\.th/[\w-]+",link))
            if not re.fullmatch("as"+d.name+r"\d{3}[123]?",tag) and not matches_claim(d,product,ad):
                problems.append("รหัสติดตามไม่ตรงกับงานนี้")
            if not valid_link:
                problems.append("ยังไม่มีลิงก์ Affiliate จริง")
            if job.get("per_ad",True) and (link in links or tag in tags):
                problems.append("ลิงก์หรือรหัสติดตามซ้ำกับโพสต์อื่น")
            links.add(link)
            tags.add(tag)
            if not caption.strip() or not valid_link or link not in caption:
                problems.append("แคปชันยังไม่มีลิงก์ของโพสต์นี้")
            expected=[product["tag"]+"/"+f for f in MEDIA_FILES.get(ad["kind"],())]
            if ad["kind"] not in ("square","carousel","video") or ad.get("files")!=expected:
                problems.append("จำนวนหรือรูปแบบไฟล์ภาพไม่ตรงกับโพสต์")
            images=[]
            for filename in expected:
                path=(d/filename).resolve()
                valid=False
                digest=""
                if path.is_relative_to(d.resolve()):
                    try:
                        data=path.read_bytes()
                        digest=hashlib.sha256(data).hexdigest()
                        if ad["kind"]=="video":
                            from meta_clip10 import media as clip_media
                            info=clip_media.probe(clip_media.find_tools(Path(__file__).parent/"bin"/"ffmpeg"),path)
                            valid=bool(info["video"] and info["audio"] and (info["width"],info["height"])==(1080,1920)
                                       and abs(info["duration"]-30)<.07)
                        else:
                            with Image.open(BytesIO(data)) as image:
                                valid=image.format=="JPEG" and image.size==(1080,1080)
                                image.verify()
                    except (OSError,ValueError,RuntimeError):
                        valid=False
                media.append(dict(file=filename,sha256=digest))
                images.append(dict(file=filename,valid=valid))
                if not valid:
                    problems.append("วิดีโอไม่ผ่านการตรวจไฟล์" if ad["kind"]=="video" else "ภาพเปิดไม่ได้หรือขนาดไม่ใช่ 1080 × 1080")
            posts.append(dict(name=ad["name"],product=product["name"],kind=ad["kind"],
                set_tag=product["tag"],set_index=set_index,budget=product["budget"],
                campaign_key=product.get("campaign_key",plan["name"]),adset_name=labels["sets"][product["tag"]],display_name=labels["ads"][ad["name"]],
                headline=ad.get("headline",""),caption=caption,link=link if valid_link else "",
                source=product.get("url") or ("https://shopee.co.th/product/"+product["key"].replace("-","/")
                    if re.fullmatch(r"\d{1,22}-\d{1,22}",product["key"]) else ""),
                tag=tag,images=images,issues=list(dict.fromkeys(problems))))
    digest=hashlib.sha256(json.dumps(dict(plan=plan,media=media,names=labels),sort_keys=True,
        ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    for post in posts:
        issues.extend(post["issues"])
    issues=list(dict.fromkeys(issues))
    status=read(d/"status.json")
    retake=d/"regeneration.json"
    if retake.exists() and read(retake).get("state")=="ready":
        issues.append("มีภาพเจนใหม่รอเลือกใช้หรือเก็บภาพเดิม")
    return dict(digest=digest,posts=posts,campaigns=campaigns,issues=issues,checked_at=now().isoformat(),
        page=plan["page"],account=plan["account"],initial=plan["initial"],sets=len(plan["sets"]),
        images=len(media),start_mode=plan["start_mode"],start_at=plan.get("start_at"),
        can_publish=not issues and status.get("state")=="ready"
            and not (d/"published.json").exists() and not (d/"publishing.lock").exists())


def approve(d,digest):
    review=snapshot(d)
    if not isinstance(digest,str) or digest!=review["digest"]:
        raise ValueError("โพสต์หรือภาพเปลี่ยนแล้ว กรุณาตรวจชุดล่าสุดก่อนยิงแอด")
    if not review["can_publish"]:
        raise ValueError("ยังอนุมัติไม่ได้ • "+(" • ".join(review["issues"]) or "รอให้งานพร้อมก่อน"))
    write(d/"post-approval.json",dict(digest=digest,time=now().isoformat(),posts=len(review["posts"])))
    return review


def require_approval(d):
    approval=d/"post-approval.json"
    if not approval.exists() or read(approval).get("digest")!=snapshot(d)["digest"]:
        raise ValueError("ต้องตรวจโพสต์และอนุมัติชุดล่าสุดก่อนยิงแอด")
