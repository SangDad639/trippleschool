"""Exercise setup, the home cover and ad results with a local browser fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect

import ads_results
import browser
import core
import start
import studio


def verify():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        accounts = {service: dict(connected=True, label="เชื่อมแล้ว") for service in browser.SERVICES}
        accounts["ads"].update(pages=[dict(id="p1",name="Fixture Page")],accounts=["100001"])
        campaign = dict(id="000000000001",name="ชุดทดสอบ 1",account="100001",meta_id="123",
                        issue="",checked=None,rows=[dict(tag="asfixture01",name="สินค้าทดสอบ",
                        state="off",spend=30,clicks=5,confirmation="ลบ #0001")])
        with (
            patch.object(core,"DATA",root/"projects"),
            patch.object(studio,"DATA",root/"projects"),
            patch.object(start,"ROOT",root),
            patch.object(start.connections,"status",return_value=accounts),
            patch.object(start.connections,"STATES",accounts),
            patch.object(ads_results,"channel",return_value=[campaign]),
            patch.object(ads_results,"delete_set") as deleted,
            patch.object(start.cpc,"manage_set") as changed,
            start.StudioServer(("127.0.0.1",0),start.Handler) as server,
            browser.session() as page,
        ):
            Thread(target=server.serve_forever,daemon=True).start()
            page.route("https://**/*",lambda route: route.abort())
            errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))

            def click(action,scope=""):
                page.locator(scope+f'[data-do="{action}"]').click()

            try:
                page.set_viewport_size(dict(width=1366,height=768))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                hero=page.locator(".affiliate-intro")
                expect(hero).to_be_visible()
                expect(hero.locator(".hero-bg img")).to_have_count(4)
                expect(hero.locator(".hero-steps button")).to_have_count(8)
                hero.evaluate("el => Promise.all([...el.querySelectorAll('img')].map(img=>img.decode()))")
                click("examples")
                expect(page.locator("#viewer")).to_be_visible()
                page.locator('[data-view="next"]').click()
                expect(page.locator("#previewCount")).to_contain_text("ชุด 4 ภาพ")
                page.locator('[data-view="close"]').click()
                click("new")
                expect(page.locator("main #projectName")).to_be_visible()
                expect(page.locator(".page-list")).to_be_visible()
                expect(page.locator('[data-do="createChannel"]')).to_have_count(0)
                page.locator("#projectName").fill("Fixture Channel")
                click("page:0")
                page.locator('[data-field="account"]').select_option("100001")
                expect(page.locator("#projectName")).to_have_value("Fixture Channel")
                click("go:9","footer ")
                page.locator('[data-check="dailyRun"]').check()
                # A draft saved by the previous UI used a ten-way total and allowed "03.00".
                page.evaluate("""() => {
                  delete s.unitBudget
                  Object.assign(s, {budget:800, dailyLaunch:'03.00'})
                  store()
                  return flushDraft()
                }""")
                page.reload()
                expect(page.locator('[data-field="dailyLaunch"]')).to_have_value("03:00")
                assert page.evaluate("s.unitBudget") == 80
                page.locator('[data-field="dailyAt"]').click()
                hours,minutes=page.locator(".clock-wheel").all()
                hours.press("PageDown")
                hours.press("ArrowDown")
                for _ in range(6):
                    minutes.press("PageDown")
                page.locator("[data-accept]").click()
                expect(page.locator('[data-field="dailyAt"]')).to_have_value("06:30")
                launch=page.locator('[data-field="dailyLaunch"]')
                launch.click()
                page.locator(".clock-wheel").first.press("Home")
                page.locator(".clock-wheel").first.press("ArrowDown")
                page.locator("[data-accept]").click()
                expect(launch).to_have_value("01:00")
                launch.click()
                page.locator(".clock-pop [data-clear]").click()
                expect(launch).to_have_value("")
                launch.fill("08.00")
                page.locator('[data-choice="reviewPosts"][value="false"]').check()
                page.locator('[data-field="keyword"]').fill("gift")
                page.locator('[data-field="selection_count"]').fill("3")
                expect(page.locator('[data-choice="autoPick"][value="true"]')).to_be_checked()
                page.locator('[data-field="selection_count"]').press("Tab")
                expect(page.locator(".day-summary")).to_contain_text("Fixture Page")
                expect(page.locator("#allocation")).to_contain_text("฿240")
                page.locator('[data-field="unitBudget"]').fill("90")
                expect(page.locator("#budget")).to_have_text("฿270")
                click("hours:on")
                page.locator('[data-field="campaignOpen"]').fill("09:00")
                expect(page.locator("#hoursError")).to_contain_text("อยู่ในช่วงพัก")
                page.locator('[data-field="campaignOpen"]').fill("07:00")
                expect(page.locator("#hoursError")).to_be_hidden()
                page.locator('[data-check="cpcNoMin"]').check()
                page.reload()
                expect(page.locator('[data-field="unitBudget"]')).to_have_value("90")
                expect(page.locator('[data-field="campaignOpen"]')).to_have_value("07:00")
                expect(page.locator('[data-check="cpcNoMin"]')).to_be_checked()
                expect(page.locator("#dayTotal")).to_contain_text("฿270")
                page.locator('[data-field="campaignClose"]').fill("09:00")
                expect(page.locator("#hoursError")).to_contain_text("ไม่มีรอบตรวจ")
                click("allHours")
                expect(page.locator("#cpcReads")).to_contain_text("8 รอบ")
                page.locator('[data-field="campaignClose"]').fill("20:00")
                with page.expect_response(lambda r: r.url.endswith("/action") and
                        (r.request.post_data_json or {}).get("op")=="enableDaily") as scheduled:
                    click("enableDaily")
                assert scheduled.value.ok,scheduled.value.text()
                expect(page.locator(".daily-batch")).to_contain_text("06:30")
                expect(page.locator(".daily-batch")).to_contain_text("08:00")
                click("go:8","nav ")
                expect(page.locator(".channel-metrics")).to_have_count(1)
                config=core.read(next((root/"projects").glob("*/routine.json")))
                assert config["publish"] and config["at"]=="06:30" and config["query"]["keyword"]=="gift"
                assert config["launch_at"]=="08:00" and config["rules"]["minimum"] is None
                assert config["rules"]["open"]=="07:00" and config["rules"]["close"]=="20:00"
                assert (config["count"],config["unit"],config["budget"])==(3,90,270)
                assert not list((root/"projects").glob("*/candidates.json"))
                page.locator("#resultChannel").select_option(index=1)
                expect(page.locator(".ads-results-table")).to_contain_text("สินค้าทดสอบ")
                page.locator("#resultRange").select_option("7")
                expect(page.locator(".ads-results-table")).to_contain_text("฿30.00")
                click("setOn:000000000001:asfixture01")
                expect(page.locator(".ads-results-table")).to_be_visible()
                assert changed.call_args.args[1:]==("asfixture01",True)
                click("askDeleteSet:000000000001:asfixture01")
                page.locator("#deleteAdSetText").fill("ลบ #0001")
                click("confirmDeleteSet")
                expect(page.locator("#deleteAdSetText")).to_have_count(0)
                assert deleted.call_args.args[1:]==("asfixture01","ลบ #0001")
                click("go:0","footer ")
                expect(hero).to_be_visible()
                click("new")
                expect(page.locator("#projectName")).to_have_value("")
                expect(page.locator('[data-field="account"]')).to_have_value("")
                click("page:0")
                expect(page.locator("#projectName")).to_have_value("Fixture Page")
                page.locator("#projectName").fill("Temporary name")
                page.get_by_role("radio", name="ดึงข้อมูลเพจ").click()
                expect(page.locator("#projectName")).to_have_value("Fixture Page")
                page.locator('[data-field="account"]').select_option("100001")
                with page.expect_response(lambda r: r.url.endswith("/action") and
                                          "channel" in (r.request.post_data_json or {})) as saved:
                    click("go:9","footer ")
                assert saved.value.ok
                channel = saved.value.request.post_data_json["channel"]
                # Servers already running before an update still require a nonempty name.
                assert channel["name"] == "Fixture Page", channel
                expect(page.locator('[data-check="dailyRun"]')).to_be_visible()
                expect(page.locator('[data-check="dailyRun"]')).not_to_be_checked()
                page.locator('[data-check="dailyRun"]').check()
                page.set_viewport_size(dict(width=430,height=800))
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.locator(".day-extras summary").click()
                page.locator("#copyPlan").select_option(index=1)
                expect(page.locator('[data-field="campaignOpen"]')).to_have_value("07:00")
                expect(page.locator('[data-field="unitBudget"]')).to_have_value("80")
                expect(page.locator('[data-choice="reviewPosts"][value="true"]')).to_be_checked()
                expect(page.locator('[data-field="keyword"]')).to_have_value("")
                page.set_viewport_size(dict(width=1366,height=850))
                page.locator('[data-check="dailyRun"]').uncheck()
                click("go:0","nav ")
                expect(page.locator(".job-tile")).to_have_count(2)
                expect(page.locator(".work")).to_contain_text("Fixture Page")
                expect(page.locator(".channel-metrics")).to_have_count(0)
                click("go:1",".hero-steps ")
                page.locator(".job",has_text="Fixture Page").click()
                expect(page.locator("#projectName")).to_have_value("Fixture Page")
                expect(page.locator('[data-do="page:0"]')).to_have_attribute("aria-pressed","true")
                expect(page.locator('[data-field="account"]')).to_have_value("100001")
                page.set_viewport_size(dict(width=430,height=800))
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                click("go:0","nav ")
                expect(hero).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert len(list((root/"projects").glob("*/draft.json")))==2
                assert not errors, errors
            finally:
                server.shutdown()
    print("Home, scheduled setup and results browser checks passed")


if __name__=="__main__":
    verify()
