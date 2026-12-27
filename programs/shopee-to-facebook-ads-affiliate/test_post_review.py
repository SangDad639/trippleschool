"""A post approval is bound to the actual media, captions, links and budget."""
from pathlib import Path
from tempfile import TemporaryDirectory
import copy
import base64
from io import BytesIO
import unittest
from unittest.mock import patch
from PIL import Image
from core import now,read,write
import post_review


class PostReview(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)/("f"*12)
        import browser
        lock_root=patch.object(browser,"ROOT",Path(self.tmp.name))
        lock_root.start()
        self.addCleanup(lock_root.stop)
        self.tag="as"+self.d.name+"001"
        self.job=dict(id=self.d.name,mode="codex",keyword="ของขวัญ",created=now().isoformat(),
            keys=["1-2"],formats=["square","carousel"],page="เพจทดสอบ",account="12345",
            budget=800,recipe_config=dict(budget_basis="ten"),start_mode="immediate",start_at=None,
            per_ad=True,review_required=True,captions=[0],custom="",fixed=False,rules=None)
        ads=[]
        for index,(kind,files) in enumerate((("square",["square.jpg"]),("carousel",["1.jpg","2.jpg","3.jpg","4.jpg"])),1):
            link="https://s.shopee.co.th/"+kind
            ads.append(dict(name=self.tag+"-"+kind,kind=kind,tag=self.tag+str(index),link=link,
                headline="โปรของขวัญ",caption="ของขวัญปีใหม่\n\nพิกัดสินค้า: "+link,
                files=[self.tag+"/"+f for f in files]))
            for i,filename in enumerate(files):
                path=self.d/self.tag/filename
                path.parent.mkdir(parents=True,exist_ok=True)
                Image.new("RGB",(1080,1080),(30+index*30,80+i*20,50)).save(path)
        self.plan=dict(name="AS-"+self.d.name,account="12345",page="เพจทดสอบ",objective="Traffic",
            initial=80,start_mode="immediate",start_at=None,sets=[dict(key="1-2",tag=self.tag,
                name="สินค้าทดสอบ",url="https://shopee.co.th/product/1/2",budget=80,ready=True,ads=ads)])
        write(self.d/"job.json",self.job)
        write(self.d/"campaign.json",self.plan)
        write(self.d/"status.json",dict(state="ready",stage="create"))

    def test_ready_posts_include_all_five_real_images_and_each_caption_link(self):
        result=post_review.snapshot(self.d)
        self.assertTrue(result["can_publish"])
        self.assertEqual((len(result["posts"]),result["images"]),(2,5))
        self.assertTrue(all(image["valid"] for p in result["posts"] for image in p["images"]))
        post_review.approve(self.d,result["digest"])
        post_review.require_approval(self.d)

    def test_changed_caption_link_budget_or_media_invalidates_the_approval(self):
        original=post_review.snapshot(self.d)["digest"]
        post_review.approve(self.d,original)
        for field,value in (("caption","เปลี่ยนแคปชัน"),("link","https://s.shopee.co.th/changed")):
            changed=copy.deepcopy(self.plan)
            changed["sets"][0]["ads"][0][field]=value
            write(self.d/"campaign.json",changed)
            with self.subTest(field=field),self.assertRaises(ValueError):
                post_review.approve(self.d,original)
            with self.assertRaises(ValueError):
                post_review.require_approval(self.d)
        write(self.d/"campaign.json",self.plan)
        Image.new("RGB",(1080,1080),"blue").save(self.d/self.tag/"square.jpg")
        with self.assertRaises(ValueError):
            post_review.require_approval(self.d)

    def test_missing_image_duplicate_link_and_unlinked_caption_cannot_be_approved(self):
        (self.d/self.tag/"1.jpg").unlink()
        self.plan["sets"][0]["ads"][1].update(link=self.plan["sets"][0]["ads"][0]["link"],caption="ไม่มีลิงก์")
        write(self.d/"campaign.json",self.plan)
        review=post_review.snapshot(self.d)
        self.assertFalse(review["can_publish"])
        self.assertGreaterEqual(len(review["issues"]),3)
        with self.assertRaises(ValueError):
            post_review.approve(self.d,review["digest"])

    def test_running_or_published_jobs_cannot_be_approved(self):
        for state in ("running","error"):
            write(self.d/"status.json",dict(state=state))
            self.assertFalse(post_review.snapshot(self.d)["can_publish"])
        write(self.d/"status.json",dict(state="ready"))
        write(self.d/"publishing.lock",{})
        self.assertFalse(post_review.snapshot(self.d)["can_publish"])

    def test_original_product_link_uses_the_same_shop_and_item_as_link_creation(self):
        self.plan["sets"][0].pop("url")
        write(self.d/"campaign.json",self.plan)
        self.assertEqual(post_review.snapshot(self.d)["posts"][0]["source"],"https://shopee.co.th/product/1/2")

    def edit_payload(self,index=0):
        review=post_review.snapshot(self.d)
        post=review["posts"][index]
        return dict(review_digest=review["digest"],name=post["name"],headline=post["headline"],
            caption=post["caption"],link=post["link"],images=[{"from":i} for i in range(len(post["images"]))])

    def test_text_edit_updates_own_link_and_invalidates_only_the_edited_remote_ad(self):
        import facebook_ads
        ads={ad["name"]:dict(id=str(i+10),prepared=True) for i,ad in enumerate(self.plan["sets"][0]["ads"])}
        record=dict(account="12345",campaign="999",fingerprint=facebook_ads.fingerprint(self.plan),
            reviewed="old",sets={self.tag:dict(id="444",prepared=True,ads=ads)})
        write(self.d/"ads-draft.json",record)
        payload=self.edit_payload()
        post_review.approve(self.d,payload["review_digest"])
        payload.update(headline="พาดหัวใหม่",link="https://s.shopee.co.th/edited")
        result=post_review.save_post(self.d,payload)
        plan=read(self.d/"campaign.json")
        self.assertIn(payload["link"],result["posts"][0]["caption"])
        self.assertNotIn('/square',result["posts"][0]["caption"])
        self.assertFalse((self.d/"post-approval.json").exists())
        saved=read(self.d/"ads-draft.json")
        self.assertEqual(saved["campaign"],record["campaign"])
        self.assertEqual(saved["fingerprint"],facebook_ads.fingerprint(plan))
        changed=saved["sets"][self.tag]["ads"][payload["name"]]
        self.assertFalse(changed["prepared"])
        self.assertTrue(changed["text_only"])
        self.assertTrue(saved["sets"][self.tag]["ads"][result["posts"][1]["name"]]["prepared"])

    def test_image_reorder_and_replacement_keep_other_post_unchanged(self):
        payload=self.edit_payload(1)
        files=self.plan["sets"][0]["ads"][1]["files"]
        original=[(self.d/f).read_bytes() for f in files]
        square=(self.d/self.tag/"square.jpg").read_bytes()
        payload["images"]=[{"from":i} for i in [3,0,1,2]]
        post_review.save_post(self.d,payload)
        self.assertEqual([(self.d/f).read_bytes() for f in files],[original[i] for i in [3,0,1,2]])
        payload=self.edit_payload(1)
        data=BytesIO()
        Image.new("RGB",(800,400),"red").save(data,format="PNG")
        payload["images"][0]["data"]="data:image/png;base64,"+base64.b64encode(data.getvalue()).decode()
        post_review.save_post(self.d,payload)
        with Image.open(self.d/files[0]) as image:
            self.assertEqual(image.size,(1080,1080))
            self.assertEqual(image.getpixel((0,0)),(255,255,255))
            self.assertGreater(image.getpixel((540,540))[0],240)
        self.assertEqual((self.d/self.tag/"square.jpg").read_bytes(),square)

    def test_bad_edit_stale_view_and_busy_job_do_not_change_the_post(self):
        payload=self.edit_payload()
        before=(self.d/"campaign.json").read_bytes()
        for changed in (dict(link="https://example.com"),dict(review_digest="stale"),dict(images=[{"from":99}])):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                post_review.save_post(self.d,dict(payload,**changed))
            self.assertEqual((self.d/"campaign.json").read_bytes(),before)
        write(self.d/"status.json",dict(state="running"))
        with self.assertRaises(ValueError):
            post_review.save_post(self.d,payload)

    def test_failed_edit_restores_images_and_plan(self):
        payload=self.edit_payload(1)
        payload["images"]=[{"from":i} for i in [1,0,2,3]]
        image=self.d/self.tag/"1.jpg"
        before=image.read_bytes()
        failed=[]
        def fail_once(path,value):
            if path.name=="campaign.json" and not failed:
                failed.append(True)
                raise OSError("write failed")
            write(path,value)
        with patch.object(post_review,"write",side_effect=fail_once),self.assertRaises(OSError):
            post_review.save_post(self.d,payload)
        self.assertEqual(image.read_bytes(),before)
        self.assertEqual(read(self.d/"campaign.json"),self.plan)
        self.assertFalse((self.d/"post-edit-pending.json").exists())

    def test_dated_names_and_hierarchy_follow_the_plan(self):
        import ad_naming
        labels=ad_naming.names(self.plan,dict(self.job,created="2026-12-15T09:30:00+07:00"))
        self.assertIn("15 ธ.ค. 2569 09:30",labels["campaign"])
        self.assertIn("ของขวัญ",labels["campaign"])
        self.assertTrue(labels["ads"][self.tag+"-carousel"].endswith("ชุด 4 ภาพ"))
        p=copy.deepcopy(self.plan)
        p["sets"][0]["campaign_key"]="gifts"
        second=copy.deepcopy(p["sets"][0])
        second.update(tag="second",campaign_key="house")
        p["sets"].append(second)
        p["campaigns"]=[dict(key="gifts",name="ของขวัญ"),dict(key="house",name="ของแต่งบ้าน")]
        self.assertEqual([c["name"] for c in ad_naming.hierarchy(p,self.job)],["ของขวัญ","ของแต่งบ้าน"])

    def test_regeneration_keeps_original_until_selected_and_targets_one_frame(self):
        import post_regeneration
        import shutil
        self.plan["sets"][0]["prompts"]=[f"Frame {i}" for i in range(5)]
        write(self.d/"campaign.json",self.plan)
        shutil.copyfile(self.d/self.tag/"square.jpg",self.d/self.tag/"reference.jpg")
        before=[(self.d/self.tag/f"{i}.jpg").read_bytes() for i in range(1,5)]
        review=post_review.snapshot(self.d)
        request=post_regeneration.request(self.d,dict(name=review["posts"][1]["name"],
            review_digest=review["digest"],indices=[1],prompt="ฉากสว่างขึ้น"))
        frames=[]
        def render(folder,row):
            frames.extend(row["frames"])
            Image.new("RGB",(1080,1080),"blue").save(folder/"2.jpg")
        import studio
        held=[]
        with patch("studio.triple",side_effect=lambda *_:held.append(studio.RENDER.locked())) as generate,patch("media.render",side_effect=render):
            post_regeneration.produce(self.d,self.job)
            generate.assert_called_once()
        self.assertEqual(held,[True],"ตัวสร้างภาพต้องถือกุญแจ Meta ร่วมกับงานสร้างชิ้นงานและคลิป")
        self.assertFalse(studio.RENDER.locked())
        self.assertEqual(frames,[2])
        self.assertEqual([(self.d/self.tag/f"{i}.jpg").read_bytes() for i in range(1,5)],before)
        self.assertFalse(post_review.snapshot(self.d)["can_publish"])
        result=post_regeneration.decide(self.d,request["revision"],True)
        self.assertTrue(result["can_publish"])
        self.assertEqual((self.d/self.tag/"1.jpg").read_bytes(),before[0])
        self.assertNotEqual((self.d/self.tag/"2.jpg").read_bytes(),before[1])

    def test_failed_regeneration_can_be_cancelled_without_changing_originals(self):
        import post_regeneration
        review=post_review.snapshot(self.d)
        request=post_regeneration.request(self.d,dict(name=review["posts"][0]["name"],
            review_digest=review["digest"],indices=[0],prompt=""))
        before=(self.d/self.tag/"square.jpg").read_bytes()
        write(self.d/"status.json",dict(state="error",stage="regenerate"))
        self.assertTrue(post_regeneration.decide(self.d,request["revision"],False)["can_publish"])
        self.assertEqual((self.d/self.tag/"square.jpg").read_bytes(),before)

    def test_bad_regeneration_targets_are_rejected_before_generation(self):
        import post_regeneration
        review=post_review.snapshot(self.d)
        for indices in ([{}],[99],[True],[0,0],[]):
            with self.subTest(indices=indices),self.assertRaises(ValueError):
                post_regeneration.request(self.d,dict(name=review["posts"][0]["name"],
                    review_digest=review["digest"],indices=indices,prompt=""))
        self.assertFalse((self.d/"regeneration.json").exists())


if __name__=="__main__":
    unittest.main()
