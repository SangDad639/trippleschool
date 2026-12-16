from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import ads_results
import cpc
import facebook_ads
from core import now, read, write
from test_cpc import R


class AdsResultsTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/"000000000001"
        job = dict(account="123",rules=R,created=now().isoformat())
        plan = dict(name="AS-"+self.folder.name,account="123",sets=[
            dict(tag="a",name="ชุดแรก",ads=[]),dict(tag="b",name="ชุดที่สอง",ads=[])])
        record = dict(account="123",campaign="222",fingerprint=facebook_ads.fingerprint(plan),sets={
            "a":dict(id="30301",prepared=True,ads={}),"b":dict(id="30302",prepared=True,ads={})})
        receipt = dict(driver="meta-ui",account="123",campaign=plan["name"],id="222",time=now().isoformat())
        for name,value in (("job",job),("campaign",plan),("ads-draft",record),("published",receipt)):
            write(self.folder/(name+".json"),value)
        self.day = now().date().isoformat()

    def test_date_report_reads_and_preserves_inactive_sets(self):
        with patch("ads_results.Table") as table:
            ui = table.return_value.__enter__.return_value
            ui.campaign_on.return_value=True
            ui.row.side_effect=[(None,True,[]),(None,False,[])]
            ui.metrics.side_effect=[(25,10),(30,5)]
            result=ads_results.channel(self.folder,self.day,self.day,live=True)
        self.assertEqual([row["state"] for row in result[0]["rows"]],["on","off"])
        offline=ads_results.channel(self.folder,self.day,self.day)
        self.assertEqual([row["spend"] for row in offline[0]["rows"]],[25,30])
        self.assertEqual(read(self.folder/"cpc-days"/(self.day+".json"))["b"]["clicks"],5)

    def test_delete_confirmation_and_submission_record(self):
        with patch("ads_results.Table") as table:
            with self.assertRaises(ValueError):
                ads_results.delete_set(self.folder,"a","ลบ #0302")
            table.assert_not_called()
            ui=table.return_value.__enter__.return_value
            ui.metrics.return_value=(25,10)

            def remove(tag,before_submit):
                before_submit()
                self.assertIn("a",read(self.folder/"cpc.json")["deleting"])
                self.assertEqual(tag,"a")
                return "Ad set deleted"

            ui.remove_set.side_effect=remove
            ads_results.delete_set(self.folder,"a","ลบ #0301")
        state=read(self.folder/"cpc.json")
        self.assertIn("a",state["deleted"])
        self.assertNotIn("a",state["deleting"])
        with self.assertRaises(ValueError):
            cpc.manage_set(self.folder,"a",True)

    def test_failed_delete_confirmation_stays_pending(self):
        with patch("ads_results.Table") as table:
            ui=table.return_value.__enter__.return_value
            ui.metrics.return_value=(0,0)

            def remove(tag,before_submit):
                before_submit()
                raise ValueError("no receipt")

            ui.remove_set.side_effect=remove
            with self.assertRaises(ValueError):
                ads_results.delete_set(self.folder,"b","ลบ #0302")
        state=read(self.folder/"cpc.json")
        self.assertIn("b",state["deleting"])
        self.assertNotIn("deleted",state)
