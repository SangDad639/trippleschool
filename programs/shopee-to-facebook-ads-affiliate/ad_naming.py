"""Human readable names and campaign grouping derived from the saved advertising plan."""
from datetime import datetime
from core import BKK,now

FORMATS={"square":"ภาพเดี่ยว","carousel":"ชุด 4 ภาพ","video":"วิดีโอ"}
MONTHS="ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.".split()


def names(plan,job):
    date=datetime.fromisoformat(job["created"]).astimezone(BKK) if job.get("created") else now()
    stamp=f"{date.day} {MONTHS[date.month-1]} {date.year+543} {date:%H:%M}"
    short=f"{date.day:02}/{date.month:02}/{date.year+543}"
    campaign=plan.get("display_name") or f"{stamp} | {job.get('keyword','งานโฆษณา')[:40]} | คนเข้าเว็บ"
    sets={}
    ads={}
    for index,product in enumerate(plan["sets"],1):
        title=" ".join(str(product.get("name") or product.get("key") or product["tag"]).split())[:55]
        sets[product["tag"]]=product.get("adset_name") or f"{short} | {index:02} | {title}"
        for ad in product["ads"]:
            ads[ad["name"]]=ad.get("display_name") or f"{short} | {index:02} | {title} · {FORMATS[ad['kind']]}"
    return dict(campaign=campaign,sets=sets,ads=ads)


def hierarchy(plan,job):
    labels=names(plan,job)
    metadata={c.get("key",c.get("name")):c for c in plan.get("campaigns",[])}
    groups={}
    for product in plan["sets"]:
        key=product.get("campaign_key",plan["name"])
        if key not in groups:
            campaign=metadata.get(key,{})
            groups[key]=dict(key=key,name=campaign.get("display_name") or campaign.get("name") or labels["campaign"],sets=[],budget=0)
        groups[key]["sets"].append(product["tag"])
        groups[key]["budget"]+=product["budget"]
    return list(groups.values())
