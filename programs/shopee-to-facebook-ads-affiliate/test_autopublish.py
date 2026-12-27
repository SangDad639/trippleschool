"""Publication authority and remote-draft identity checks; no live account mutations."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import core
import facebook_ads
import studio
import workflow


class Publication(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.d = self.root / ("a" * 12)
        self.d.mkdir()
        self.tag = "as" + self.d.name + "001"
        self.job = dict(id=self.d.name, mode="codex", account="12345", page="selected",
                        keys=["1-2"], formats=["square"], budget=800, recipe="traffic",
                        recipe_config=dict(budget_basis="ten"), start_mode="immediate",
                        start_at=None, rules=None)
        self.plan = dict(name="AS-" + self.d.name, account="12345", page="selected",
                         objective="Traffic", initial=80, start_mode="immediate", start_at=None,
                         sets=[dict(key="1-2", tag=self.tag, budget=80, ready=True,
                                    link="https://s.shopee.co.th/example",
                                    ads=[dict(kind="square", name=self.tag+"-square", files=[self.tag + "/square.jpg"])])])
        media = self.d / self.tag / "square.jpg"
        media.parent.mkdir()
        media.write_bytes(b"fixture")
        core.write(self.d / "job.json", self.job)

    def authorize(self):
        return workflow.authorize_publish(self.d)

    def authority(self, job=None, plan=None):
        with patch.object(studio, "ROOT", self.root):
            return studio.authority(self.d, job or self.authorize(), plan or self.plan)

    def test_lifetime_waits_for_end_and_timezone(self):
        import browser
        moment=core.now().replace(hour=10,minute=30,second=0,microsecond=0)
        fp=facebook_ads.fingerprint(self.plan)
        core.write(self.d/"ads-draft.json",dict(account="12345",campaign="12",sets={self.tag:dict(id="34")},fingerprint=fp))
        core.write(self.d/"run-limit.json",dict(account="12345",campaign="12",adset="34",total="80.00",net="74.76",
            tax_percent="7",plan=fp,currency="THB",day=str(moment.date()),end="23:59"))
        def date(hour,minute):
            return (f'<input aria-label="เลือกวันที่และเวลา ตัวเลือกวันที่" value="{moment:%d/%m/%Y}">'
                    f'<span role="spinbutton" aria-label="ชั่วโมง" aria-valuenow="{hour}"></span>'
                    f'<span role="spinbutton" aria-label="นาที" aria-valuenow="{minute}"></span>')
        with browser.session() as page, patch("facebook_ads.now",return_value=moment):
            page.set_content('เป็นฉบับร่าง THB คุณจะต้องใช้จ่ายไม่เกิน ฿74.76 ตลอดอายุการใช้งานของชุดโฆษณาของคุณ'
                '<span role="combobox" aria-label="งบประมาณตลอดอายุการใช้งาน โหมดงบประมาณ งบประมาณตลอดอายุการใช้งาน">งบรวม</span>'
                '<input aria-label="งบประมาณตลอดอายุการใช้งาน daily" value="74.76">'+date(6,15)+
                '<div id="end" hidden>GMT+7'+date(23,59)+'</div><script>setTimeout(()=>document.getElementById("end").hidden=false,300)</script>')
            editor=facebook_ads.Editor(page,self.d,self.plan)
            editor.verify_lifetime()
            page.locator("#end [role=spinbutton]").last.evaluate("(e)=>e.setAttribute('aria-valuenow','58')")
            with self.assertRaises(ValueError):
                editor.verify_lifetime()

    def test_lifetime_is_stricter_than_single_approved_set(self):
        fp=facebook_ads.fingerprint(self.plan)
        record=dict(account=self.plan["account"],campaign="12",sets={self.tag:dict(id="34")},fingerprint=fp)
        cap=dict(account=record["account"],campaign="12",adset="34",total="80.00",net="74.76",
                 tax_percent="7",plan=fp,currency="THB",day=str(core.now().date()),end="23:59")
        core.write(self.d/"ads-draft.json",record)
        for changes in (dict(day="2000-01-01"),dict(total=81),dict(net="74.77"),dict(adset="35"),
                        dict(account="456"),dict(currency="USD"),dict(campaign="13")):
            core.write(self.d/"run-limit.json",dict(cap,**changes))
            with self.assertRaises(ValueError):
                facebook_ads.Editor(None,self.d,self.plan)
        core.write(self.d/"run-limit.json",cap)
        editor=facebook_ads.Editor(None,self.d,self.plan)
        editor.save()
        self.assertEqual(editor.limit,cap)
        core.write(self.d/"run-limit.json",dict(cap,net="74.00"))
        with self.assertRaises(ValueError):
            facebook_ads.Editor(None,self.d,self.plan)
        (self.d/"run-limit.json").unlink()
        with self.assertRaises(ValueError):
            facebook_ads.Editor(None,self.d,self.plan)

    def test_exact_user_selection_authorizes_only_this_job(self):
        _, approval = self.authority()
        self.assertEqual((approval["account"], approval["initial"]), ("12345", 80))
        for field, value in (("account", "other"), ("page", "other"),
                             ("objective", "Sales"), ("initial", 800)):
            changed = copy.deepcopy(self.plan)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.authority(plan=changed)
        changed = copy.deepcopy(self.plan)
        changed["sets"][0]["key"] = "wrong-product"
        with self.assertRaises(ValueError):
            self.authority(plan=changed)

    def test_changed_job_settings_do_not_inherit_approval(self):
        job = self.authorize()
        job["page"] = "other"
        with patch.object(studio.browser, "config", return_value=dict(
                approved={}, ads=dict(account="12345"))), self.assertRaises(ValueError):
            studio.authority(self.d, job, self.plan)

    def test_publication_request_does_not_change_when_nested_settings_are_edited(self):
        job=self.authorize()
        job["keys"].append("3-4")
        job["recipe_config"]["budget_basis"]="selected"
        self.assertEqual(job["publish_request"]["keys"],["1-2"])
        self.assertEqual(job["publish_request"]["recipe_config"]["budget_basis"],"ten")

    def test_never_repeat_an_uncertain_publication(self):
        for name in ("published.json", "publishing.lock"):
            path = self.d / name
            path.write_text("{}")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.authorize()
            path.unlink()

    def test_remote_draft_cannot_move_accounts_or_accept_untrusted_url(self):
        url = facebook_ads.editor_url("12345", "333", "444", ["555", "666"], "adsets")
        self.assertEqual(facebook_ads.selected_ids(url, "12345"),
                         dict(campaign=["333"], adset=["444"], ad=["555", "666"]))
        for bad in (url.replace("12345", "54321"), url.replace("adsmanager.facebook.com", "example.com"),
                    url.replace("selected_campaign_ids=333", "selected_campaign_ids=333%2C334")):
            with self.subTest(url=bad), self.assertRaises(ValueError):
                facebook_ads.selected_ids(bad, "12345")
        with self.assertRaises(ValueError):
            facebook_ads.editor_url("12345&evil=true", "333")

    def test_edited_plan_cannot_reuse_remote_draft(self):
        record = dict(account="12345", fingerprint=facebook_ads.fingerprint(self.plan), sets={})
        core.write(self.d / "ads-draft.json", record)
        self.plan["initial"] = 999
        with self.assertRaises(ValueError):
            facebook_ads.Editor(None, self.d, self.plan)

    def test_draft_journal_must_cover_exactly_the_planned_objects(self):
        record = dict(account="12345", fingerprint=facebook_ads.fingerprint(self.plan),campaign="333",
                      sets={self.tag: dict(id="444",prepared=True,ads={})})
        self.plan["sets"][0]["ads"][0]["name"] = "ad-square"
        record["fingerprint"] = facebook_ads.fingerprint(self.plan)
        record["sets"][self.tag]["ads"]["ad-square"] = dict(id="555",prepared=True)
        facebook_ads.validate_record(record,self.plan)
        for change in ("extra", "duplicate", "pending"):
            bad=copy.deepcopy(record)
            if change=="extra":
                bad["sets"][self.tag]["ads"]["unrelated"] = dict(id="556",prepared=True)
            elif change=="duplicate":
                bad["sets"][self.tag]["ads"]["ad-square"]["id"]="444"
            else:
                bad["pending_duplicate"]=dict(source="444")
            with self.subTest(change=change),self.assertRaises(ValueError):
                facebook_ads.validate_record(bad,self.plan)

    def test_commit_requires_owned_editor_and_receipt_and_never_clicks_twice(self):
        page=Mock()
        editor=facebook_ads.Editor(page,self.d,self.plan)
        ad=self.plan["sets"][0]["ads"][0]
        editor.record.update(campaign="333", reviewed=facebook_ads.fingerprint(self.plan),
            sets={self.tag:dict(id="444",prepared=True,ads={ad["name"]:dict(id="555",prepared=True)})})
        url=facebook_ads.editor_url("12345","333",level="campaigns")
        with patch.object(facebook_ads.browser,"expect"):
            for wrong in [url.replace("adsmanager.facebook.com","example.test"),
                          url.replace("333","331"),url.replace("/campaigns/","/ads/")]:
                page.url=wrong
                with self.assertRaises(ValueError):
                    editor.commit()
            button=page.get_by_role.return_value
            button.click.assert_not_called()
            page.url=url
            receipt=page.get_by_text.return_value.first
            receipt.wait_for.side_effect=TimeoutError()
            with self.assertRaises(TimeoutError):
                editor.commit()
            self.assertTrue((self.d/"publishing.lock").exists())
            self.assertFalse((self.d/"published.json").exists())
            with self.assertRaises(ValueError):
                editor.commit()
            button.click.assert_called_once()

    def test_live_editor_lock_releases_after_failure(self):
        with patch.object(studio.browser,"ROOT",self.root):
            with self.assertRaisesRegex(RuntimeError,"worker"):
                with facebook_ads.exclusive():
                    with self.assertRaises(ValueError):
                        with facebook_ads.exclusive():
                            pass
                    raise RuntimeError("worker stopped")
            with facebook_ads.exclusive():
                pass

    def test_thai_calendar_is_checked_including_buddhist_year(self):
        for text in ("15 ธันวาคม 2026", "15 ธันวาคม 2569", "15/12/2026", "15/12/2569", "2026-12-15"):
            self.assertEqual(facebook_ads.calendar_date(text).isoformat(),"2026-12-15")
        with self.assertRaises(ValueError):
            facebook_ads.calendar_date("not a date")

    def test_existing_campaign_budget_already_selected_needs_no_click(self):
        with studio.browser.session() as page:
            page.set_default_timeout(1200)
            page.set_content("""
                <button aria-expanded="true">กลยุทธ์ด้านงบประมาณ</button>
                <div role="radiogroup" aria-label="กลยุทธ์ด้านงบประมาณ">
                  <div role="radio" aria-label="งบประมาณแคมเปญ" aria-checked="false"></div>
                  <div role="radio" aria-label="งบประมาณของชุดโฆษณา" aria-checked="true"></div>
                </div>
                <input type="checkbox" aria-label="แบ่งงบประมาณบางส่วนไปยังชุดโฆษณาอื่นๆ">
                <button>ใช้เลย</button><button>ถัดไป</button>
                <script>window.clicks=0;document.onclick=()=>window.clicks++</script>""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            with patch.object(editor, "go"), patch.object(editor, "reveal"), patch.object(editor, "saved"):
                editor.campaign_budget()
            self.assertEqual(page.evaluate("window.clicks"), 0)

    def test_collapsed_strategy_and_sharing_confirmation_are_handled_once(self):
        with studio.browser.session() as page:
            page.set_content("""
                <button aria-expanded="false" onclick="this.setAttribute('aria-expanded','true');group.hidden=false">กลยุทธ์ด้านงบประมาณ</button>
                <div id="group" role="radiogroup" aria-label="กลยุทธ์ด้านงบประมาณ" hidden>
                  <input type="radio" name="type" aria-label="งบประมาณแคมเปญ" checked>
                  <input type="radio" name="type" aria-label="งบประมาณของชุดโฆษณา">
                </div>
                <input type="checkbox" checked aria-label="แบ่งงบประมาณบางส่วนไปยังชุดโฆษณาอื่นๆ"
                    onclick="confirmPanel.hidden=false">
                <div id="confirmPanel" role="dialog" hidden>
                  <button onclick="confirmPanel.hidden=true">ปิดการแชร์งบประมาณ</button>
                </div>""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            with patch.object(editor, "saved"):
                editor.ensure_adset_budget()
                editor.ensure_adset_budget()
            self.assertTrue(page.get_by_label("งบประมาณของชุดโฆษณา").is_checked())
            self.assertFalse(page.get_by_role("checkbox").is_checked())
            self.assertFalse(page.get_by_role("dialog").count())

    def test_legacy_budget_button_with_dialog(self):
        with studio.browser.session() as page:
            page.set_content("""
                <button onclick="confirmPanel.hidden=false">งบประมาณของชุดโฆษณา เลือกแล้ว</button>
                <div id="confirmPanel" role="dialog" hidden>
                  <button onclick="confirmPanel.hidden=true;document.title='confirmed'">ปิดการแชร์งบประมาณ</button>
                </div>""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            with patch.object(editor, "saved"):
                editor.ensure_adset_budget()
            self.assertEqual(page.title(), "confirmed")

    def test_ambiguous_budget_does_not_change_any_option(self):
        with studio.browser.session() as page:
            page.set_content("""
                <input type="radio" aria-label="งบประมาณของชุดโฆษณา">
                <input type="radio" aria-label="งบประมาณของชุดโฆษณา">
                <button>งบประมาณของชุดโฆษณาอื่นๆ</button>
                <script>window.clicks=0;document.onclick=()=>window.clicks++</script>""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            with self.assertRaisesRegex(ValueError, "งบประมาณ"):
                editor.ensure_adset_budget()
            self.assertEqual(page.evaluate("window.clicks"), 0)

    def test_immediate_draft_after_midnight_uses_today_but_keeps_explicit_schedule(self):
        from datetime import datetime
        morning = datetime(2026, 12, 17, 5, 2, tzinfo=core.BKK)
        with studio.browser.session() as page:
            page.set_content("""
                <input aria-label="เลือกวันที่และเวลา ตัวเลือกวันที่" value="16/12/2026">
                <input type="number" aria-label="ชั่วโมง" aria-valuenow="16" value="16">
                <input type="number" aria-label="นาที" aria-valuenow="57" value="57">
                <script>document.oninput=e=>e.target.setAttribute("aria-valuenow",e.target.value)</script>""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            with patch.object(facebook_ads, "now", return_value=morning), patch.object(editor, "saved"):
                editor.set_start()
                self.assertEqual(page.get_by_role("textbox").input_value(), "17/12/2026")
                self.assertEqual(page.get_by_label("ชั่วโมง").input_value(), "5")
                self.assertEqual(page.get_by_label("นาที").input_value(), "2")
                self.plan.update(start_mode="scheduled",start_at="2026-12-18T07:15:00+07:00")
                editor.set_start()
                self.assertEqual(page.get_by_role("textbox").input_value(), "18/12/2026")
                self.assertEqual(page.get_by_label("ชั่วโมง").input_value(), "7")
                self.assertEqual(page.get_by_label("นาที").input_value(), "15")
                self.plan.update(start_at="2026-12-16T07:15:00+07:00")
                with self.assertRaisesRegex(ValueError, "พ้นเวลา"):
                    editor.set_start()
                self.assertEqual(page.get_by_role("textbox").input_value(), "18/12/2026")

    def test_prepared_draft_crossing_midnight_refreshes_only_start_once(self):
        editor = facebook_ads.Editor(Mock(), self.d, self.plan)
        ad = self.plan["sets"][0]["ads"][0]
        item = dict(id="444", prepared=True, prepared_on="2020-01-01",
                    ads={ad["name"]:dict(id="555", prepared=True)})
        editor.record.update(campaign="333", sets={self.tag:item},
                             names_version=facebook_ads.fingerprint(editor.labels))
        with patch.object(editor,"go") as go, patch.object(editor,"reveal"), \
                patch.object(editor,"set_start") as set_start, patch.object(editor,"set_budget") as budget, \
                patch.object(editor,"configure_ad") as configure:
            editor.prepare()
            editor.prepare()
            set_start.assert_called_once()
            go.assert_called_once_with("adsets",item)
            budget.assert_not_called()
            configure.assert_not_called()
        self.assertEqual(item["prepared_on"],core.now().date().isoformat())

    def test_all_four_cards_survive_header_changes_and_keep_their_links(self):
        with studio.browser.session() as page:
            page.set_content("""
              <div data-surface="/am/editor_drawer/editor:ad/ad_creative_section/carousel_cards_field">
                <div role="list" id="cards"></div>
              </div><textarea aria-label=""></textarea>
              <script>
              for(let i=0;i<4;i++){
                const outer=document.createElement('div');
                outer.innerHTML='<div role="listitem"><div role="button" tabindex="0" aria-expanded="false">image-'+i+'.jpg</div>'+
                  '<section role="region" hidden><input aria-label="ข้อความพาดหัว"><input aria-label="คำอธิบาย">'+
                  '<input value="https://s.shopee.co.th/old"></section></div>';
                const button=outer.querySelector('[role=button]'), region=outer.querySelector('section');
                button.onclick=()=>{
                  document.querySelectorAll('#cards section').forEach(r=>r.hidden=true);
                  document.querySelectorAll('#cards [role=button]').forEach(b=>b.setAttribute('aria-expanded','false'));
                  button.setAttribute('aria-expanded','true');region.hidden=false;
                };
                region.querySelector('input').oninput=e=>button.textContent=e.target.value;
                document.querySelector('#cards').append(outer);
              }
              </script>""")
            editor=facebook_ads.Editor(page,self.d,self.plan)
            ad=dict(headline="โปรของขวัญ",link="https://s.shopee.co.th/correct",caption="caption")
            with patch.object(editor,"saved"):
                editor.fill_carousel(ad)
            self.assertEqual(page.locator('#cards > div').count(),4)
            self.assertEqual(page.locator('#cards input[aria-label="ข้อความพาดหัว"]').evaluate_all(
                "nodes=>nodes.map(n=>n.value)"),["โปรของขวัญ"]*4)
            self.assertEqual(page.locator('#cards input:not([aria-label])').evaluate_all(
                "nodes=>nodes.map(n=>n.value)"),[ad["link"]]*4)
            self.assertEqual(page.locator('textarea').input_value(),"caption")

    def test_upload_cannot_escape_the_project_or_use_a_path_as_its_name(self):
        editor=facebook_ads.Editor(None,self.d,self.plan)
        for name,filename in (("../../outside",self.tag+"/square.jpg"),
                              (self.tag+"-square","../../outside.jpg")):
            with self.subTest(name=name),self.assertRaises(ValueError):
                editor.upload(dict(name=name,files=[filename]))

    def test_status_read_retries_a_transient_windows_sharing_violation(self):
        from core import read
        with patch.object(Path,"read_text",side_effect=[PermissionError(),'{"state":"running"}']), patch("core.time.sleep"):
            self.assertEqual(read(self.d/"status.json"),dict(state="running"))
        with patch.object(Path,"read_text",side_effect=PermissionError()), patch("core.time.sleep") as sleep:
            with self.assertRaises(PermissionError):
                read(self.d/"status.json")
            self.assertEqual(sleep.call_count,4)

    def test_atomic_write_survives_a_reader_and_cleans_failed_temp_files(self):
        path=self.d/"status.json"
        core.write(path,dict(state="ready"))
        replace=core.os.replace
        attempts=[]
        def busy_once(source,target):
            attempts.append(1)
            if len(attempts)==1:
                raise PermissionError("Windows reader sharing violation")
            replace(source,target)
        with patch("core.os.replace",side_effect=busy_once),patch("core.time.sleep"):
            core.write(path,dict(state="running"))
        self.assertEqual(core.read(path),dict(state="running"))
        with patch("core.os.replace",side_effect=PermissionError()),patch("core.time.sleep"):
            with self.assertRaises(PermissionError):
                core.write(path,dict(state="error"))
        self.assertEqual(core.read(path),dict(state="running"))
        self.assertFalse(list(self.d.glob('status.*.tmp')))

    def test_virtual_tree_only_maps_children_of_the_target_set(self):
        with studio.browser.session() as page:
            page.set_content('<div role="grid" aria-label="grid" id="tree"></div>')
            page.locator('#tree').evaluate("""tree=>{
                const rows=[['ADGROUP','999',230],['CAMPAIGN','100',0],['ADGROUP','201',138],
                    ['CAMPAIGN','300',184],['ADGROUP','101',46],['CAMPAIGN','200',92]];
                for(const [type,id,top] of rows){
                    const r=document.createElement('div');r.setAttribute('role','row');r.style.top=top+'px';
                    r.innerHTML='<div role="rowheader" data-objecttype="'+type+'" data-id="'+id+'"></div>';
                    tree.append(r);
                }
            }""")
            grid=page.get_by_role('grid',name='grid',exact=True)
            self.assertEqual(facebook_ads.tree_children(grid,'200'),['201'])
            self.assertEqual(facebook_ads.tree_children(grid,'100'),['101'])
            self.assertEqual(facebook_ads.tree_children(grid,'404'),[])

    def test_square_text_restores_a_headline_missing_after_media_setup(self):
        with studio.browser.session() as page:
            page.set_content('<h3>ชิ้นงานโฆษณา</h3><textarea>caption</textarea><input><input>')
            editor=facebook_ads.Editor(page,self.d,self.plan)
            with patch.object(editor,"reveal"),patch.object(editor,"saved"):
                editor.square_text(dict(caption="caption",headline="โปรของขวัญปีใหม่"))
            self.assertEqual(page.locator('input').first.input_value(),"โปรของขวัญปีใหม่")
            self.assertEqual(page.locator('textarea').input_value(),"caption")

    def test_named_meta_fields_dont_use_unrelated_unnamed_boxes(self):
        with studio.browser.session() as page:
            page.set_content("""
              <h3>ชิ้นงานโฆษณา</h3>
              <input value="do not change"><input><input>
              <div role="combobox" aria-label="ข้อความหลัก" contenteditable="true">old</div>
              <input aria-label="ข้อความพาดหัว" placeholder="เขียนหัวเรื่องสั้นๆ">
              <input aria-label="คำอธิบาย" value="keep">
            """)
            editor=facebook_ads.Editor(page,self.d,self.plan)
            ad=dict(caption="โปรพัดลม\n\nพิกัดสินค้า: https://s.shopee.co.th/test",headline="โปรรับปีใหม่")
            with patch.object(editor,"saved"):
                editor.square_text(ad)
                editor.check_square_text(ad)
                page.get_by_role("textbox",name="ข้อความพาดหัว").fill("หัวข้อที่ไม่ได้อนุมัติ")
                with self.assertRaisesRegex(ValueError,"พาดหัว"):
                    editor.check_square_text(ad)
            self.assertEqual(page.get_by_role("combobox").inner_text(),ad["caption"])
            self.assertEqual(page.locator("input").first.input_value(),"do not change")
            self.assertEqual(page.get_by_label("คำอธิบาย").input_value(),"keep")

    def test_duplicate_carousel_replaces_entire_rich_caption_and_checks_save(self):
        with studio.browser.session() as page:
            page.set_content("""
              <div role="combobox" aria-label="ข้อความหลัก" contenteditable="true">
              <div><span>ของเก่า</span></div><div><br></div><div>https://s.shopee.co.th/old</div></div>
              <input value="keep">
            """)
            editor = facebook_ads.Editor(page,self.d,self.plan)
            ad = dict(caption="โปรพัดลม\n\nพิกัดสินค้า: https://s.shopee.co.th/new")
            cap = editor.carousel_caption()
            with patch.object(editor, "saved"):
                editor.write_carousel_caption(ad)
            self.assertEqual(cap.inner_text().split(),ad["caption"].split())
            self.assertEqual(page.locator("input").input_value(),"keep")
            with patch.object(editor, "saved",side_effect=lambda:cap.fill("old")):
                with self.assertRaises(facebook_ads.EditorFieldsError):
                    editor.write_carousel_caption(ad)

    def test_caption_paragraphs_round_trip_without_rewriting_the_post(self):
        with studio.browser.session() as page:
            page.set_content("""<div role="combobox" aria-label="ข้อความหลัก" contenteditable="true"><div>ชี้เป้า&nbsp;พัดลม</div><div><br></div><div>พิกัดสินค้า: https://s.shopee.co.th/test</div></div>
              <input aria-label="ข้อความพาดหัว" value="โปรรับปีใหม่">""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            caption = page.get_by_role("combobox")
            html = caption.inner_html()
            ad = dict(caption="ชี้เป้า พัดลม\n\nพิกัดสินค้า: https://s.shopee.co.th/test", headline="โปรรับปีใหม่")
            self.assertNotEqual(caption.inner_text(), ad["caption"])
            editor.check_square_text(ad)
            with patch.object(editor, "saved"):
                editor.square_text(ad)
            self.assertEqual(caption.inner_html(), html)
            caption.fill(ad["caption"].replace("\n\n", " "))
            editor.check_square_text(ad)

    def test_caption_rejects_changed_words_numbers_and_links(self):
        with studio.browser.session() as page:
            page.set_content("""<textarea aria-label="ข้อความหลัก"></textarea>
                <input aria-label="ข้อความพาดหัว" value="โปรรับปีใหม่">""")
            editor = facebook_ads.Editor(page, self.d, self.plan)
            url = "https://s.shopee.co.th/test"
            expected = "แจก 10 ชิ้น\n\nพิกัดสินค้า: " + url
            for bad in (expected.replace("แจก", "ขาย"), expected.replace("10", "1 0"),
                        expected.replace("test", "Test"), expected.replace("test", "te st"),
                        expected.replace(url, ""), expected + " " + url, expected + " เพิ่มเติม"):
                with self.subTest(value=bad):
                    page.get_by_label("ข้อความหลัก").fill(bad)
                    with self.assertRaisesRegex(facebook_ads.EditorFieldsError, "ข้อความหลัก"):
                        editor.check_square_text(dict(caption=expected, headline="โปรรับปีใหม่"))

    def test_square_editor_handles_combobox_with_editable_child(self):
        with studio.browser.session() as page:
            page.set_content("""<div aria-label="ข้อความหลัก" role="combobox">
                <div contenteditable="true">เก่า</div></div>
                <input aria-label="ข้อความพาดหัว"><input aria-label="คำอธิบาย">""")
            editor=facebook_ads.Editor(page,self.d,self.plan)
            with patch.object(editor,"saved"):
                editor.square_text(dict(caption="ใหม่\n\nลิงก์", headline="โปร"))
            self.assertEqual(page.locator("[contenteditable]").inner_text(), "ใหม่\n\nลิงก์")

    def test_square_editor_waits_for_both_named_fields_before_writing(self):
        with studio.browser.session() as page:
            page.set_content("""
              <h3>ชิ้นงานโฆษณา</h3>
              <textarea aria-label="ข้อความหลัก">caption</textarea>
              <input aria-label="URL เว็บไซต์" value="keep">
              <input><input><input>
            """)
            editor=facebook_ads.Editor(page,self.d,self.plan)
            def reveal(*args):
                page.evaluate("""()=>document.body.insertAdjacentHTML('beforeend',
                    '<input aria-label="ข้อความพาดหัว">')""")
            with patch.object(editor,"reveal",side_effect=reveal),patch.object(editor,"saved"):
                editor.square_text(dict(caption="caption",headline="ดีลวันนี้"))
            self.assertEqual(page.get_by_label("ข้อความพาดหัว").input_value(),"ดีลวันนี้")
            self.assertEqual(page.get_by_label("URL เว็บไซต์").input_value(),"keep")

    def test_ambiguous_field_mapping_stops_before_any_write(self):
        with studio.browser.session() as page:
            page.set_content("""<h3>ชิ้นงานโฆษณา</h3><input aria-label="ข้อความหลัก">
                <input aria-label="ข้อความหลัก"><input aria-label="ข้อความพาดหัว">
                <input><input><input>""")
            editor=facebook_ads.Editor(page,self.d,self.plan)
            with patch.object(editor,"reveal"),patch.object(page,"wait_for_timeout"),patch.object(page.mouse,"wheel"):
                with self.assertRaises(facebook_ads.EditorFieldsError):
                    editor.square_text(dict(caption="caption",headline="title"))
            self.assertFalse(any(page.locator("input").evaluate_all("nodes=>nodes.map(n=>n.value)")))

    def test_connection_cache_keeps_verified_metadata_without_session_data(self):
        import connections
        cache=self.root/"connections.json"
        with patch.object(connections,"CACHE",cache),patch.object(connections,"STATES",{
            "ads":dict(connected=True,label="เชื่อมแล้ว",accounts=["12345"],pages=[],secret="excluded")
        }):
            connections.remember()
            self.assertEqual(core.read(cache),{"ads":dict(connected=True,label="เชื่อมแล้ว",accounts=["12345"],pages=[])})

    def test_captions_use_each_ads_actual_link_without_disclosure_or_duplicates(self):
        plan=dict(sets=[dict(caption="โปรของขวัญ",ads=[
            dict(caption="โปรของขวัญ\n"+workflow.LEGACY_DISCLOSURE,link="https://s.shopee.co.th/square"),
            dict(caption="โปรชุดภาพ",link="https://s.shopee.co.th/carousel")])])
        self.assertTrue(workflow.finalize_captions(plan))
        for ad in plan["sets"][0]["ads"]:
            self.assertNotIn(workflow.LEGACY_DISCLOSURE,ad["caption"])
            self.assertEqual(ad["caption"].count(ad["link"]),1)
        self.assertNotIn('/carousel',plan["sets"][0]["ads"][0]["caption"])
        self.assertFalse(workflow.finalize_captions(plan))
        with self.assertRaises(ValueError):
            workflow.caption_with_link("โปร","https://example.com")


if __name__ == "__main__":
    unittest.main()
