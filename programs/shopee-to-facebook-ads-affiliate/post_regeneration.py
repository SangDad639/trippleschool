"""Generate selected post images into a separate candidate; apply only after selection."""
import base64
import copy
import re
import shutil
import uuid
from core import read,write,update
import post_review


def request(d,payload):
    import facebook_ads
    with facebook_ads.exclusive():
        return _request(d,payload)


def _request(d,payload):
    current=post_review.snapshot(d)
    if (read(d/"status.json").get("state")!="ready" or (d/"published.json").exists()
            or (d/"publishing.lock").exists() or payload.get("review_digest")!=current["digest"]):
        raise ValueError("ตรวจโพสต์ล่าสุดและรอให้งานพร้อมก่อนเจนใหม่")
    post=next((p for p in current["posts"] if p["name"]==payload.get("name")),None)
    prompt=payload.get("prompt","")
    indices=payload.get("indices")
    if (post is None or not isinstance(prompt,str) or len(prompt)>1000
            or not isinstance(indices,list) or not indices
            or any(type(i) is not int or not 0<=i<len(post["images"]) for i in indices)
            or len(indices)!=len(set(indices))):
        raise ValueError("เลือกรูปที่ต้องการเจนใหม่ให้ถูกต้อง")
    data=dict(revision=uuid.uuid4().hex,state="queued",name=post["name"],product=post["product"],
        kind=post["kind"],indices=sorted(indices),prompt=prompt.strip(),base_digest=current["digest"])
    write(d/"regeneration.json",data)
    (d/"post-approval.json").unlink(missing_ok=True)
    return data


def view(d):
    path=d/"regeneration.json"
    if not path.exists():
        return None
    request=read(path)
    if not re.fullmatch(r"[a-f0-9]{32}",request["revision"]):
        raise ValueError("รหัสภาพเจนใหม่ไม่ถูกต้อง")
    result={k:request[k] for k in ("revision","state","name","product","kind","indices")}
    result["images"]=[dict(index=i,file="square.jpg" if request["kind"]=="square" else f"{i+1}.jpg") for i in request["indices"]]
    return result


def produce(d,job):
    import facebook_ads
    with facebook_ads.exclusive():
        _produce(d,job)


def _produce(d,job):
    import studio
    import media
    request=read(d/"regeneration.json")
    if request["state"]=="ready":
        if request["base_digest"]!=post_review.snapshot(d)["digest"]:
            raise ValueError("โพสต์เปลี่ยนแล้ว กรุณาตรวจภาพชุดล่าสุด")
        candidate=view(d)
        if all((d/"retakes"/request["revision"]/image["file"]).is_file() for image in candidate["images"]):
            update(d,state="ready",stage="review",watch=False,message="กู้ภาพที่เจนไว้แล้ว • เปรียบเทียบก่อนเลือกใช้")
            return
    if request["state"] not in ("queued","running"):
        raise ValueError("ไม่มีคำขอเจนภาพใหม่ที่กำลังรอ")
    if request["base_digest"]!=post_review.snapshot(d)["digest"]:
        raise ValueError("โพสต์เปลี่ยนแล้ว กรุณาเลือกเจนใหม่จากโพสต์ล่าสุด")
    plan=read(d/"campaign.json")
    product,ad=next((p,a) for p in plan["sets"] for a in p["ads"] if a["name"]==request["name"])
    folder=d/"retakes"/request["revision"]
    folder.mkdir(parents=True,exist_ok=True)
    row=copy.deepcopy(product)
    row.update(owner=d.name,frames=[0 if ad["kind"]=="square" else i+1 for i in request["indices"]],ads=[ad],motion=False)
    row["prompts"]=[p+"\nCreate a fresh visual variation of this same product. "+request["prompt"] for p in row["prompts"]]
    write(folder/"product.json",row)
    reference=(d/product["tag"]/"reference.jpg").resolve()
    if reference.is_relative_to(d.resolve()) and reference.exists():
        shutil.copyfile(reference,folder/"reference.jpg")
    elif not (folder/"reference.jpg").exists():
        media.reference(product,folder)
    request["state"]="running"
    write(d/"regeneration.json",request)
    update(d,message="Meta AI กำลังเจนภาพใหม่ • เก็บรูปเดิมไว้จนกว่าจะเลือกใช้")
    with studio.RENDER:     # โปรไฟล์ Meta AI ใช้ได้ทีละงาน (ร่วมกับการสร้างชิ้นงานและวิดีโอ 10 วิ)
        studio.triple("render",folder)
    media.render(folder,row)
    for frame in row["frames"]:
        name="square.jpg" if frame==0 else f"{frame}.jpg"
        if not (folder/name).is_file():
            raise ValueError("Meta AI ยังสร้างภาพใหม่ไม่ครบ")
    request["state"]="ready"
    write(d/"regeneration.json",request)
    update(d,state="ready",stage="review",watch=False,message="เจนภาพใหม่แล้ว • เปรียบเทียบและเลือกใช้ภาพก่อนยิง")


def decide(d,revision,use):
    request=read(d/"regeneration.json")
    state=read(d/"status.json").get("state")
    if (request["revision"]!=revision or state not in ("ready","error")
            or (use and (request["state"]!="ready" or state!="ready"))):
        raise ValueError("ภาพชุดนี้ยังไม่พร้อมให้เลือกใช้")
    if use:
        current=post_review.snapshot(d)
        post=next(p for p in current["posts"] if p["name"]==request["name"])
        images=[]
        for index,image in enumerate(post["images"]):
            entry={"from":index}
            if index in request["indices"]:
                filename="square.jpg" if post["kind"]=="square" else f"{index+1}.jpg"
                data=(d/"retakes"/revision/filename).read_bytes()
                entry["data"]="data:image/jpeg;base64,"+base64.b64encode(data).decode()
            images.append(entry)
        post_review.save_post(d,dict(name=post["name"],review_digest=request["base_digest"],
            headline=post["headline"],caption=post["caption"],link=post["link"],images=images))
    request["state"]="applied" if use else "discarded"
    write(d/"regeneration.json",request)
    update(d,state="ready",stage="review",watch=False,error_code=None,message="ใช้ภาพใหม่แล้ว • ตรวจโพสต์ก่อนยิง" if use else "เก็บภาพเดิมแล้ว • ตรวจโพสต์ก่อนยิง")
    return post_review.snapshot(d)
