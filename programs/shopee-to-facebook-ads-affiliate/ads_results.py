"""Reporting and user-initiated changes for campaigns published by this Studio."""

from datetime import date, timedelta

import facebook_ads
import routine
from ad_naming import names
from core import now, read, write
from cpc_table import Table


def scope(folder):
    job = routine.get(folder, "job")
    plan = routine.get(folder, "campaign")
    record = routine.get(folder, "ads-draft")
    receipt = routine.get(folder, "published")
    if (receipt.get("driver") != "meta-ui"
            or not receipt.get("id") or receipt["id"] != record.get("campaign")
            or receipt.get("account") != job.get("account") or plan.get("account") != job.get("account")
            or receipt.get("campaign") != plan.get("name") or plan.get("name") != "AS-" + folder.name):
        raise ValueError("ไม่พบแคมเปญที่ตรงกับบัญชีนี้")
    facebook_ads.validate_record(record, plan)
    return job, plan, record, receipt


def dates(first, last):
    try:
        start, end = date.fromisoformat(first), date.fromisoformat(last)
    except (TypeError, ValueError) as error:
        raise ValueError("เลือกช่วงวันที่ให้ครบ") from error
    if not timedelta() <= end-start <= timedelta(days=365) or end > now().date():
        raise ValueError("เลือกช่วงวันที่ย้อนหลังได้สูงสุด 366 วัน")
    return start, end


def report_path(folder, first, last):
    return folder / "ad-reports" / f"{first}_{last}.json"


def saved_rows(folder, first, last):
    rows = {}
    for file in (folder/"cpc-days").glob("*.json"):
        if str(first) <= file.stem <= str(last):
            for tag, row in read(file).items():
                total = rows.setdefault(tag, dict(spend=0, clicks=0))
                total["spend"] += float(row["spend"])
                total["clicks"] += row["clicks"]
    return rows


def refresh(folder, job, plan, record, first, last):
    state = routine.get(folder, "cpc")
    previous = saved_rows(folder, first, last)
    with Table(plan, record, job, now(), period=(first, last)) as ui:
        campaign_on = ui.campaign_on()
        current = {}
        for product in plan["sets"]:
            tag = product["tag"]
            if tag in state.get("deleted", {}):
                current[tag] = dict(previous.get(tag, {}), state="deleted")
                continue
            try:
                _, active, _ = ui.row(tag)
            except ValueError:
                current[tag] = dict(previous.get(tag, {}), state="unknown", cached=True)
                continue
            status = "on" if active and campaign_on else "campaign_off" if active else "off"
            current[tag] = dict(state=status)
            try:
                spend, clicks = ui.metrics(tag, include_inactive=True)
                current[tag].update(spend=float(spend), clicks=clicks)
            except ValueError:
                current[tag].update(previous.get(tag, {}), cached=True)
    report = dict(checked=now().isoformat(), rows=current, active=campaign_on)
    write(report_path(folder, first, last), report)
    if first == last:
        history = folder/"cpc-days"/(str(first)+".json")
        saved = read(history) if history.exists() else {}
        saved.update({tag:{"spend": row["spend"],"clicks": row["clicks"]} for tag,row in current.items()
                      if "spend" in row and not row.get("cached")})
        if saved:
            write(history,saved)
    return report


def channel(root, first, last, *, live=False):
    first, last = dates(first, last)
    campaigns = []
    for folder in reversed(list(routine.members(root))):
        receipt = routine.get(folder, "published")
        if not receipt or receipt.get("driver") != "meta-ui":
            continue
        try:
            job, plan, record, receipt = scope(folder)
        except (KeyError, ValueError):
            continue
        if date.fromisoformat(receipt["time"][:10]) > last:
            continue
        state = routine.get(folder, "cpc")
        path = report_path(folder, first, last)
        report = read(path) if path.is_file() else {}
        issue = ""
        if live:
            try:
                report = refresh(folder, job, plan, record, first, last)
            except Exception as error:
                issue = str(error)[:130] if isinstance(error, ValueError) else "โหลด Ads Manager ไม่สำเร็จ"
        totals = report.get("rows") if report else saved_rows(folder, first, last)
        labels = names(plan, job)
        rows = []
        for product in plan["sets"]:
            tag = product["tag"]
            metrics = totals.get(tag, {})
            stopped = state.get("stopped", {}).get(tag)
            manual = state.get("manual", {}).get(tag)
            deleted = state.get("deleted", {}).get(tag)
            row = state.get("rows", {}).get(tag, {})
            status = metrics.get("state", row.get("state", "unknown"))
            if manual and manual["time"] > (report.get("checked") or state.get("checked") or ""):
                status = "on" if manual["active"] else "off"
            if stopped and stopped["time"] > (report.get("checked") or ""):
                status = "off"
            if deleted:
                status = "deleted"
            elif tag in state.get("deleting", {}):
                status = "delete_pending"
            rows.append(dict(tag=tag, name=product["name"], state=status, spend=metrics.get("spend"),
                             clicks=metrics.get("clicks"), stopped=stopped, manual=manual,
                             deleted=deleted, cached=metrics.get("cached",not report),
                             confirmation=confirmation(record,tag)))
        campaigns.append(dict(id=folder.name, name=labels["campaign"], account=record["account"],
                              meta_id=record["campaign"], checked=report.get("checked") or state.get("checked"),
                              last_success=state.get("last_success"), alert_since=state.get("alert_since"),
                              read_count=state.get("read_count"), expected_count=state.get("expected_count"),
                              issue=issue, rows=rows))
    return campaigns


def confirmation(record, tag):
    return "ลบ #" + record["sets"][tag]["id"][-4:]


def delete_set(folder, tag, typed):
    job, plan, record, receipt = scope(folder)
    if not isinstance(tag,str) or tag not in record["sets"] or typed != confirmation(record,tag):
        raise ValueError("พิมพ์คำยืนยันให้ตรงกับชุดโฆษณาที่เลือก")
    state = routine.get(folder, "cpc") or dict(campaign=receipt["id"],account=receipt["account"])
    if tag in state.get("deleted", {}):
        return
    if tag in state.get("deleting", {}):
        raise ValueError("ยังยืนยันผลการลบไม่ได้ ให้ตรวจสถานะใน Ads Manager")
    t = now()
    with Table(plan, record, job, t) as ui:
        path = folder/"cpc-days"/(str(t.date())+".json")
        history = read(path) if path.exists() else {}
        try:
            spend, clicks = ui.metrics(tag, include_inactive=True)
            history[tag] = dict(spend=str(spend),clicks=clicks)
            write(path,history)
        except ValueError:
            pass

        def submitted():
            state.setdefault("deleting", {})[tag] = t.isoformat()
            write(folder/"cpc.json",state)

        receipt_text = ui.remove_set(tag, before_submit=submitted)
    state.setdefault("deleting", {}).pop(tag,None)
    state.setdefault("deleted", {})[tag] = dict(time=now().isoformat(), receipt=receipt_text, measured=tag in history)
    write(folder/"cpc.json",state)
