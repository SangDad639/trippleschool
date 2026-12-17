"""Test the exact campaign/ad set controls in an isolated, offline Chrome page."""
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_cpc import R,when
import browser,cpc,cpc_table

record={"account":"123","campaign":"456","sets":{"a":{"id":"789"},"b":{"id":"790"}}}
plan={"display_name":"Demo campaign","sets":[{"adset_name":name,"tag":name,"ads":[]} for name in ["a","b"]]}
states={"456":True,"789":True,"790":True}
changes=[]
def record_change(key,value):
    states[key]=value
    changes.append((key,value))

def html(route):
    if route.request.resource_type!="document":
        return route.abort()
    rows=[("456","Demo campaign",0)] if "/campaigns?" in route.request.url else [("789","a",3),("790","b",15)]
    body="<div>16 ธ.ค. 2026</div><div>จำนวนเงินที่ใช้จ่ายไป</div><div>การคลิกลิงก์แบบอินไลน์ในโฆษณา</div>"
    for key,name,count in rows:
        checked="checked" if states[key] else ""
        body+=f"""<section><a href="#">{name}</a><input type="checkbox" role="switch" {checked}
            aria-checked="{str(states[key]).lower()}" onchange="this.setAttribute('aria-checked',this.checked);window.saveChange('{key}',this.checked)">
            <div>{key}</div><div>฿30.00</div><div>{count}</div></section>"""
    route.fulfill(content_type="text/html; charset=utf-8",body=body)

with browser.session() as p:
    p.route("**/*",html)
    p.context.set_offline(True)
    p.expose_function("saveChange",record_change)
    state={}
    for clock in ("10:00","20:00","00:00"):
        instant=when(clock)
        ui=cpc_table.Table(plan,record,{"rules":R},instant)
        ui.page=p
        with patch("cpc_table.now",return_value=instant):
            print(cpc.apply(R,instant,state,ui,lambda:None))
    assert changes==[("789",False),("456",False),("456",True)],changes
    assert not states["789"] and states["790"]
    print("Offline campaign and ad set toggles verified")
