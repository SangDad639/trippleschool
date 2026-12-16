from datetime import datetime
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock
import cpc
from core import BKK
from cpc_table import parse_metrics

R=dict(kind="cpc",scheduled=True,open="00:00",close="20:00",start_time="10:00",
       interval_minutes=15,minimum=20,maximum=3)


def when(clock):
    return datetime.fromisoformat("2026-12-16T"+clock).replace(tzinfo=BKK)


class Rules(TestCase):
    def test_edges(self):
        for clock, expected in [("00:00","10:00"),("09:59","10:00"),("10:00","10:15"),
                                ("19:58","20:00"),("20:00","00:00"),("23:59","00:00")]:
            t=datetime.fromisoformat(cpc.next_run(R,when(clock)))
            self.assertEqual(t.strftime("%H:%M"),expected)
            self.assertGreater(t,when(clock))
        self.assertTrue(cpc.within(R,when("00:00")))
        self.assertFalse(cpc.within(R,when("20:00")))
        self.assertTrue(cpc.within(dict(R,open="21:00",close="06:00"),when("03:00")))

    def test_cost(self):
        self.assertEqual(cpc.reason(R,19,0),"รอถึงงบขั้นต่ำ")
        self.assertEqual(cpc.reason(R,20,0),"ไม่มีคลิกลิงก์")
        self.assertEqual(cpc.reason(R,30,10),"ผ่านเกณฑ์")
        self.assertEqual(cpc.reason(R,Decimal("30.01"),10),"CPC เกินเกณฑ์")
        self.assertEqual(cpc.reason(R,30,None),"รอข้อมูล")
        self.assertEqual(parse_metrics(["฿1,234.00","—"]),(1234,0))
        with self.assertRaises(ValueError):
            parse_metrics(["฿20.00",""])

    def test_daily(self):
        state={}
        ui=Mock(tags=["a","b","c","d"])
        ui.metrics.side_effect=[(30,10),(20,0),False,ValueError("missing")]
        cpc.apply(R,when("10:00"),state,ui,Mock())
        ui.pause.assert_called_once_with("b")
        ui.campaign_on.return_value=True
        cpc.apply(R,when("20:00"),state,ui,Mock())
        ui.campaign.assert_called_once_with(False)
        ui.campaign_on.return_value=False
        cpc.apply(R,when("00:00"),state,ui,Mock())
        ui.campaign.assert_called_with(True)
        self.assertIn("b",state["stopped"])
        self.assertEqual(ui.pause.call_count,1)
        self.assertEqual(ui.metrics.call_count,4)

    def test_no_manual_reopen(self):
        ui=Mock(tags=[])
        ui.campaign_on.return_value=False
        state={}
        for clock in ["20:00","00:00","10:00"]:
            cpc.apply(R,when(clock),state,ui,Mock())
        ui.campaign.assert_not_called()

    def test_continuous(self):
        ui=Mock(tags=[])
        for clock in ["19:59","20:00","00:00"]:
            cpc.apply(dict(R,scheduled=False),when(clock),{},ui,Mock())
        ui.campaign.assert_not_called()
        ui.campaign_on.assert_not_called()

    def test_invalid(self):
        for change in [dict(minimum=0),dict(maximum=-1),dict(interval_minutes=0),dict(close="00:00"),dict(open="24:00")]:
            with self.assertRaises(ValueError):
                cpc.validate(dict(R,**change))

    def test_wait(self):
        with self.assertRaises(cpc.WaitForOpen):
            cpc.before_publish(dict(rules=R,start_mode="immediate"),when("21:00"))

    def test_opt_in_existing_and_monitor(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        import facebook_ads,workflow
        from core import read,write
        with TemporaryDirectory() as root,patch("cpc_table.Table") as table:
            d=Path(root)/"abc123"
            job=dict(account="123",rules=None,start_mode="immediate")
            job["publish_request"]=workflow.publish_scope(job)
            plan=dict(name="AS-"+d.name,account="123",sets=[dict(tag="a",ads=[])])
            fp=facebook_ads.fingerprint(plan)
            record=dict(account="123",campaign="456",fingerprint=fp,reviewed=fp,
                        sets=dict(a=dict(id="789",prepared=True,ads={})))
            for key,value in [("job",job),("campaign",plan),("ads-draft",record)]:
                write(d/(key+".json"),value)
            (d/"publishing.lock").touch()
            ui=table.return_value.__enter__.return_value
            ui.tags=["a"]
            ui.row.return_value=(None,True,["฿0.00","—"])
            with self.assertRaises(ValueError):
                cpc.attach(d,R,"456")
            self.assertFalse((d/"published.json").exists())
            ui.row.return_value=(None,True,["฿20.00","4"])
            with self.assertRaises(ValueError):
                cpc.attach(d,R,"999")
            cpc.attach(d,R,"456")
            self.assertTrue(read(d/"status.json")["watch"])
            ui.metrics.return_value=(Decimal("20"),4)
            with patch("cpc.now",return_value=when("11:00")):
                cpc.monitor(d,read(d/"job.json"))
                cpc.monitor(d,read(d/"job.json"))
            ui.pause.assert_called_once_with("a")
            self.assertIn("a",read(d/"cpc.json")["stopped"])
            self.assertTrue((d/"publishing.lock").exists())
