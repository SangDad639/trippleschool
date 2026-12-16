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
        for text in ("15 ธันวาคม 2026", "15 ธันวาคม 2569", "15/12/2026", "2026-12-15"):
            self.assertEqual(facebook_ads.calendar_date(text).isoformat(),"2026-12-15")
        with self.assertRaises(ValueError):
            facebook_ads.calendar_date("not a date")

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
